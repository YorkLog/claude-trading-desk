"""持仓账本七项数据体检(DEC-173 · 0 LLM · 纯 SQL 规则)

⚠️ DEC-173 §4 钦定(2026-08-08 · 用户拍板(略))· 重大变更需当场拍板
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md §4 +
     var/cowork_outputs/SYSTEM_FIX_PLAN-20260804.md「新增数据体检项」

## 为什么是这七条

08-04 那轮审计里,**每一条缺陷都是被人肉逐表勾稽才发现的**(pnl 口径 / 周期截断 /
轨道漂移 / 论点缺行 / 触发器方向矛盾 / 裁决悬空 / 流水倍数异常)。工作单原文:
「**这七条体检本身就是本轮修复的验收脚本** —— 修完应全部零命中。」
把它们变成每日机械跑的规则,才叫治本;否则下一次同类缺陷仍然只能靠人碰巧发现。

## 七条(与 SYSTEM_FIX_PLAN 逐条同名 · 改动必须两处同步)

| # | key | 规则 | 08-04 当时命中 |
|---|---|---|---|
| 1 | cycle_truncated   | `first_added_at < min(cost_basis_history.date)` 且无对应归档周期 | XXXXXX · XXXXXX |
| 2 | ledger_ratio      | 单周期 `total_recovered / total_invested` > 3 或 < N | XXXXXX |
| 3 | sell_no_shares    | 卖出侧 cost_basis_history 缺 quantity_shares | XXXXXX 全 N 笔 |
| 4 | horizon_drift     | `holdings.holding_horizon` ≠ thesis / trigger_ledger.track | XXXXXX |
| 5 | thesis_missing    | active 持仓无 `status='active'` 的 holding_thesis 行 | XXXXXX |
| 6 | trigger_contra    | 条件写反:kill 侧方向权重条款挂买入腿 · 或触发与确认方向相反(判据 = `src/db/trigger_lint.py` · 与写入侧闸同源) | #1291 · #1292 · #1293 |
| 7 | ruling_orphaned   | 卖出侧裁决 ∧ 无 trade_plan ∧ 无 trigger ∧ holdings 未变 | b6b9e0ae · 7d164c20 |

⚠️ **命中不等于故障**:①②③ 对 0115 之前的存量本来就会亮(历史不可重建是事实,不是 bug)。
本模块只**如实报**,不自动修数(ISSUE-D 的病根就是「用推导值冒充真值」)。
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pending_rulings import (
    DEAD_LEG_LEDGER_SQL,
    DEAD_LEG_PLANS_SQL,
    LEDGER_CHECKS,
    PENDING_RULINGS_SQL,
    PLAN_NON_TERMINAL_STATUS,
    PLAN_SELL_SIDES,
    SELL_SIDE_ACTIONS,
    STUCK_PLANS_SQL,
    is_ruling_discharged,
    ledger_check_sql,
)
from src.db.pool import transactional
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_CHECKS: dict[str, tuple[str, str]] = {
    key: (str(meta["desc"]), ledger_check_sql(key)) for key, meta in LEDGER_CHECKS.items()
}

# ⑦ 裁决悬空:**判据不在本文件** —— 与 MCP `query_pending_rulings` 共用
# `src/db/pending_rulings.py` 的单一真相(两处各写一套 = 本 DEC 全批在治的病)。
# 这里只负责跑它 + 过滤掉「有载体」的行(载体计数在 SQL 里,判定在 Python 侧,同工具口径)。
_RULING_DESC = "裁决悬空:卖出侧裁决无载体(含 T+1 降级面 hold+目标权重下调)· 违「决议必达终态」"

# ⑧ 预案悬空(DEC-173 批4)· 同源 pending_rulings · 载体**有**但卡住的那一面
_PLAN_STUCK_DESC = (
    "预案悬空:triggered 卡 ≥1 交易日未成交(机械层不碰 · 新单被同标同向唯一挡住)· "
    "或卖出侧预案挂在已无持仓的票上(客观不可执行 + 拖住哨兵监控集)· 走 court_dispose 收口"
)

# ⑨ 空转腿(DEC-173 收尾批)· metric 名不在枚举 ⇒ 永远 data_missing ⇒ 挂了等于没挂
_DEAD_LEG_DESC = (
    "空转腿:机械条件的 metric 名不在枚举 ⇒ 每次核对都 data_missing ⇒ **该腿永远不会触发**,"
    "而台账上看着「有保护」· 改用正确 metric 名重挂(判据同写入侧闸 lint_tail_metrics)"
)


@transactional(operation="ledger_health_run")
def run_ledger_health(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """跑七项体检 · 返 {check: [{code, details}]} · 每条 SQL 独立失败隔离(一条挂不拖垮其余)."""
    out: dict[str, Any] = {"date": today_cn().isoformat(), "checks": {}, "errors": {}}
    total = 0
    for key, (desc, sql) in _CHECKS.items():
        try:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql)
                hits = [
                    {"code": str(r.get("code") or ""), "details": str(r.get("details") or "")}
                    for r in cur.fetchall()
                ]
        except Exception as e:  # noqa: BLE001 · 单条体检失败隔离 · 如实登记不静默
            out["errors"][key] = f"{type(e).__name__}: {e}"
            logger.warning(f"ledger_health · {key} 体检 SQL 失败 · {type(e).__name__}: {e}")
            continue
        out["checks"][key] = {"desc": desc, "n": len(hits), "hits": hits}
        total += len(hits)
    # ⑦ 裁决悬空 · 走共用判据(过滤有载体的行 = 与 query_pending_rulings 同口径)
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                PENDING_RULINGS_SQL, {"days": 7, "limit": 100, "sell_actions": SELL_SIDE_ACTIONS}
            )
            rows = [dict(r) for r in cur.fetchall()]
        hits = [
            {
                "code": str(r.get("code") or ""),
                "details": (
                    f"{str(r.get('decision_id'))[:8]} {r.get('action_type')} "
                    f"@{str(r.get('created_at'))[:16]}"
                ),
            }
            for r in rows
            # 🔴 2026-08-31 · 判据走 `is_ruling_discharged` 单一实现(不再在此另写一份)。
            #    原来这里只减载体,而 MCP 侧 2026-08-30 已加了「已被成交/清仓了结」——
            #    两边分叉后,同一条被券商端卖掉的裁决在工具侧消失、在本体检里照报,
            #    最长可并存 7 天(本检查窗 days=7)。`pending_rulings` 抬头写死的
            #    「两处各写一份 = DEC-173 全批要治的病」说的就是这个。
            if not is_ruling_discharged(r)
        ]
        out["checks"]["ruling_orphaned"] = {"desc": _RULING_DESC, "n": len(hits), "hits": hits}
        total += len(hits)
    except Exception as e:  # noqa: BLE001 · 单条体检失败隔离
        out["errors"]["ruling_orphaned"] = f"{type(e).__name__}: {e}"
        logger.warning(f"ledger_health · ruling_orphaned 体检失败 · {type(e).__name__}: {e}")
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                STUCK_PLANS_SQL,
                {
                    "today": today_cn(),
                    "sell_sides": PLAN_SELL_SIDES,
                    "non_terminal": PLAN_NON_TERMINAL_STATUS,
                    "limit": 100,
                },
            )
            prows = [dict(r) for r in cur.fetchall()]
        hits = [
            {
                "code": str(r.get("code") or ""),
                "details": (
                    f"{str(r.get('plan_id'))[:8]} {r.get('side')} {r.get('status')} "
                    f"{r.get('stuck_kind')} 卡{int(r.get('stuck_days') or 0)}天 exp={r.get('expiry')}"
                ),
            }
            for r in prows
        ]
        out["checks"]["plan_stuck"] = {"desc": _PLAN_STUCK_DESC, "n": len(hits), "hits": hits}
        total += len(hits)
    except Exception as e:  # noqa: BLE001 · 单条体检失败隔离
        out["errors"]["plan_stuck"] = f"{type(e).__name__}: {e}"
        logger.warning(f"ledger_health · plan_stuck 体检失败 · {type(e).__name__}: {e}")
    try:
        from src.fetch.plan_triggers import lint_tail_metrics

        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                DEAD_LEG_PLANS_SQL,
                {"non_terminal": PLAN_NON_TERMINAL_STATUS, "limit": 500},
            )
            lrows = [dict(r) for r in cur.fetchall()]
        hits = [
            {
                "code": str(r.get("code") or ""),
                "details": (
                    f"{str(r.get('plan_id'))[:8]} {r.get('side')} {r.get('status')} "
                    f"leg={leg.get('leg')} · {'; '.join(problems)}"
                ),
            }
            for r in lrows
            for leg in (r.get("legs") or [])
            if (problems := lint_tail_metrics(leg.get("mechanical_checks"), leg.get("leg")))
        ]
        # ⚠️ 批2 B-3(2026-08-09)· 补 ledger 腿:P0-1 分流后盘中价格腿的 `mechanical_checks`
        #   住 trigger_ledger,plan.legs 里只剩 trigger_id 引用 ⇒ 上面那段**从设计上看不见它们**。
        #   只扫 armed(终态腿不是「永远不会响」· 判据见 pending_rulings.DEAD_LEG_LEDGER_SQL 注释)。
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(DEAD_LEG_LEDGER_SQL, {"limit": 500})
            grows = [dict(r) for r in cur.fetchall()]
        hits += [
            {
                "code": str(r.get("code") or ""),
                "details": (
                    f"ledger#{r.get('trigger_id')} {r.get('side')} {r.get('status')} "
                    f"leg={r.get('leg') or r.get('valid_window')} · {'; '.join(problems)}"
                ),
            }
            for r in grows
            if (
                problems := lint_tail_metrics(
                    r.get("mechanical_checks"),
                    "auction"
                    if str(r.get("valid_window") or "") == "t+1_auction"
                    else r.get("leg"),
                )
            )
        ]
        out["checks"]["leg_never_fires"] = {"desc": _DEAD_LEG_DESC, "n": len(hits), "hits": hits}
        total += len(hits)
    except Exception as e:  # noqa: BLE001 · 单条体检失败隔离
        out["errors"]["leg_never_fires"] = f"{type(e).__name__}: {e}"
        logger.warning(f"ledger_health · leg_never_fires 体检失败 · {type(e).__name__}: {e}")
    out["total_hits"] = total
    return out


@scheduled_job(
    trigger="cron",
    operation="ledger_health",
    trading_day_only=True,
    hour=19,
    minute=15,
    day_of_week="mon-fri",
)
def job_ledger_health() -> dict[str, Any]:
    """每交易日 19:15 账本七项体检(19:05 position_guard 之后 · 20:08 证据包之前).

    命中只报不改(红线9 不静默 · 也不自动修数)· 命中项进日志 + job 回执,
    持仓法庭/复盘官可据此核。0 命中 = 本轮修复验收通过(FIX_PLAN 原文)。
    """
    result = run_ledger_health()
    lines = [
        f"{k}={v['n']}"
        for k, v in result["checks"].items()  # type: ignore[union-attr]
    ]
    msg = f"ledger_health · 总命中 {result['total_hits']} · " + " ".join(lines)
    if result["errors"]:
        logger.warning(msg + f" · 体检 SQL 失败 {list(result['errors'])}")
    elif result["total_hits"]:
        logger.warning(
            msg + " · 明细见回执(⚠️ ①②③ 对 0115 前存量本就会亮 = 历史不可重建的事实,不是新故障)"
        )
    else:
        logger.info(msg + " · 全零命中 ✅")
    return result
