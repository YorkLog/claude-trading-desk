"""接线体检 job(0-LLM · 治本件三出口之一 · 用户 2026-08-29 拍板)

## 它在这条链上的位置

`wiring_registry`(表 · 0173/0174)存的是**声明**;本模块每天把每条声明**跑一遍探针**,
机械重定状态。三个出口缺一个就会重蹈覆辙:

| 出口 | 载体 | 治什么 |
|---|---|---|
| ① 每日 0-LLM job | **本模块**(挂 `ops_digest` 18:20 之前串行) | 状态每天刷新,不靠人想起来跑 |
| ② 上卡面一行 | `ops_digest` 读 `read_summary` | 🔴 治「写了找不到 = 没写」(铁律 39.3) |
| ③ 实况硬闸 | `scripts/check_wiring_gate.py` 读 `read_gate_violations`(ship 前 / pre-push 由人跑 · exit 1 = 违规) | 新增断线**当场**红,零容忍 |

⚠️ 实况闸**不是 pytest**:`guard_not_prod_during_pytest` 硬拦 pytest 连生产库 ⇒ 只跑测试库的断言恒绿;
机制归 `tests/integration/test_wiring_registry.py`,实况归脚本(`SYSTEM_SELF_CHECKS`「接线硬闸」行)。

## 为什么不挂独立 cron

红线 9 禁的是**时段静默**,不是禁新 job;但本项目已有 177 个 jobstore 条目,
再加一个 cron 时刻 = 多一个要对账的时刻(`schedule_reconcile` 的负担)。
串在 `ops_digest` 之前是**零新时刻**的挂法,且天然保证「体检结果一定比卡面新」。

## 边界(刻意不做)

- **不自动修**:检出 `dead_consumer` 不会去停生产方,检出 `never_wired` 不会去建消费方。
  修是判断,归人;核对是机械,归它(哲学第 3 条:判断归 LLM,核对归机器)。
- **不发独立告警**:合并进 18:20 运维日报(DEC-171 决议 7:载体收敛非静默)。
  实况硬闸(`check_wiring_gate.py`)才是「必须立刻处置」的那一路。
"""

from __future__ import annotations

from datetime import date as _date
from typing import Any

from src.core.logging import get_logger
from src.db.code_facts import scan_code_facts
from src.db.pool import db_session
from src.db.wiring import audit_all, read_summary
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


def run_wiring_audit(today: _date | None = None) -> dict[str, Any]:
    """跑一遍全部 wire 的探针 · 返回 {n, counts, errors, facts, summary}.

    🔴 **顺序不可换**:先扫代码事实,再跑探针。
    `rule` / `promise` 类的探针查的是 `code_facts`,而那张表的新鲜度由本步保证 ——
    先跑探针会读到昨天的事实,于是「今天刚被删掉的那个闸」要到明天才看得见。
    """
    day = today or _date.today()
    with db_session() as conn:
        facts = scan_code_facts(conn)
        result = audit_all(conn, today=day)
        result["facts"] = facts
        result["summary"] = read_summary(conn, today=day)
    counts = result["summary"]["counts"]
    viol = result["summary"]["violation_n"]
    if viol:
        # 🔴 CRITICAL 而非 warning:`pending_work#266` 的病正是「检出了只写日志没人看」——
        #    本条同时进 18:20 卡面(出口②)与实况硬闸(出口③ check_wiring_gate.py),日志只是第三份留痕。
        logger.critical(
            f"wiring_audit · **{viol} 条接线违规**(新增断线或存量豁免到期)· "
            f"分布 {counts} · 明细见 ops_digest 18:20 卡与 scripts/check_wiring_gate.py"
        )
    else:
        logger.info(f"wiring_audit · 全部接线在册且无违规 · 分布 {counts}")
    if result["facts"]["absent"]:
        logger.warning(
            f"wiring_audit · 代码事实缺 {len(result['facts']['absent'])} 条"
            f"(接线的一端载体没了)· 首条 {result['facts']['absent'][0][:140]}"
        )
    if result["errors"]:
        logger.warning(
            f"wiring_audit · {len(result['errors'])} 条探针自身报错(已按「状态不可知不许当绿」"
            f"计入判红)· 首条 {result['errors'][0][:160]}"
        )
    return result


def render_digest_section(today: _date) -> tuple[list[str], bool]:
    """18:20 运维日报的接线段(出口② · 返 (行, 是否升 urgent)).

    🔴 **只读不跑探针** —— 读 18:15 job 刚写下的状态。
    刻意不在这里现跑:卡面渲染失败不许拖垮日报,而探针要连库跑 N 条 SQL。
    """
    from src.db.wiring import read_summary

    with db_session() as conn:
        s = read_summary(conn, today=today)
    if not s["total"]:
        return ([], False)
    c = s["counts"]
    due = s["next_waiver_due"]
    head = (
        f"──────────\n【接线体检】在册 {s['total']} · active {c.get('active', 0)} · "
        f"never_wired {c.get('never_wired', 0)} · 断流 "
        f"{c.get('dead_producer', 0) + c.get('dead_consumer', 0)} · "
        f"存量豁免 {c.get('grandfathered', 0)}" + (f"(最近到期 {due})" if due else "")
    )
    lines = [head]
    for v in s["violations"]:
        why = v.get("probe_error") or f"{v['producer_ref']} → {v['consumer_ref']}"
        lines.append(f"🔴 {v['status']}:{v['wire_id']} · {str(why)[:130]}")
    if s["violation_n"] > len(s["violations"]):
        lines.append(
            f"　…另有 {s['violation_n'] - len(s['violations'])} 条,走 wiring_registry 查全"
        )
    return (lines, bool(s["violation_n"]))


@scheduled_job(trigger="cron", operation="wiring_audit", hour=18, minute=15)
def job_wiring_audit() -> dict[str, Any]:
    """北京 18:15 · 接线体检(**含周末** —— 接线断了不挑交易日).

    18:15 的理由:紧挨在 `ops_digest` 18:20 之前 ⇒ 卡面读到的一定是当天刚跑的状态,
    不会出现「卡上写着昨天的接线数」。
    """
    return run_wiring_audit()


__all__ = ["job_wiring_audit", "render_digest_section", "run_wiring_audit"]
