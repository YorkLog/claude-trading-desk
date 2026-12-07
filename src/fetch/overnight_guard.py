"""尾盘买单隔夜止损腿 · 0 LLM(DEC-171 设计 `overnight_guard` 写方补齐 · DEC-278 ⑦ · 2026-10-09 用户拍板)

⚠️ DEC-278 ⑦ 钦定(2026-10-09)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-278-checkup-officer-1009-intraday-exec-cap-buy-only-2026-10-09.md

## 治什么

DEC-171(`design_C_trigger` §3.1)写定:「`tail_entry` 腿成交当晚,eod job 自动武装次日腿 `leg='overnight_stop'`,
type=below,value = 成交价 ×(1 + gap_stop_pct/100),valid_window='t+1_auction',armed_by='overnight_guard'
→ 次日 09:26 扳机自动核对 —— 尾盘买入从此机器全程护送到次日出场判定」。白名单(`overnight_guard`)、腿名闭集
(`overnight_stop`)、09:26 竞价扳机的读腿代码(`auction_trigger` 「ledger t+1_auction 腿」段)都在,**唯独没有写方**
⇒ 全库从没有过一条 `overnight_stop` 腿,卡三上的「🌙 隔夜止损 −6%」只印不核(2026-10-09 子代理施工 ⑥(c) 时查出)。
成交钩子挂的止损腿是**收盘口径**,次日竞价跳空 −6% 不会在 09:27 响(只有近跌停的灾难闸)。

## 规则

当日 trade_date 的买入单里带 `tail_entry` 腿、且该单已成交(持仓成本史有同决策、当日的买入行)⇒ 在该票**活着的卖出单**
名下挂一条 executable `overnight_stop` 腿:线 = 当日成交均价 ×(1 − |gap_stop_pct| / 100)· 只活次日竞价一档
(`valid_window='t+1_auction'` · 到期 = 下一交易日 · 盘中扫描跳过这一窗)· 09:26 竞价价 ≤ 线 ⇒ 卡二「🔴 卖出激活」+ 腿翻单。

🔴 **`gap_stop_pct` 一律按「低开幅度」读 = −|值|**:pm 槽写入的符号不统一(实测 −6 与 +5.8 都有);它的语义只有一个
(次日低开到哪就该走),正数按字面读会变成「开盘 ≤ +5.8% 就卖」—— 几乎任何开盘都触发。归一函数 `gap_stop_down_pct`
是全仓唯一读法(`plan_triggers` 竞价卖腿判据同用)。

挂点:`position_guard` 19:05 job 收尾(与 R1 收盘补挂同一处 · 成交通常 15:00 前已回报)。
没有活卖出单 / 当日无成交 / 读不到 gap ⇒ 不挂,如实回执。

## 🪦 排队单成交段已删(低项 N7 · 2026-11-12 · 台账 #1167)

原 DEC-289 P5 / P7-6 · W13:剧本 `entry_mode='queue_limit'` 的买入当日成交 ⇒ 次日竞价离场腿 + 持仓止损抬到成交日最低。
一字板隔夜排队单 2026-11-12 停用(DEC-334 I · 夜里写口拒 `queue_limit`)。删之前现查:回封排队 / 梯队走强 `seal_queue` 的单
`price_trace.entry_mode` 取自剧本(`zone`)· 快核的 `queue_limit` 是另一面旗、不进 `price_trace.entry_mode`;生产库
`desk_directives` / `battle_plan_daily`(清单 + 梯队)/ `trade_plans` / `trigger_ledger` 里 `queue_limit` 全史 0 条 ⇒ 无活路径、无未了结的单。
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db import trigger_ledger as tl_db

logger = get_logger("fetch")

ARMED_BY = "overnight_guard"
LEG = "overnight_stop"


def gap_stop_down_pct(v: Any) -> float | None:
    """`gap_stop_pct` → 低开幅度(恒 ≤ 0 的百分数)· 读不出 / 0 ⇒ None · 纯函数.

    写方符号不统一(−6 / +5.8 并存)而语义唯一(次日低开到哪就该走)⇒ 读侧一律 −|值|。
    """
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f == 0:  # NaN / 0 = 没有这条线
        return None
    return -abs(f)


def overnight_line(fill_price: float, gap_stop_pct: Any) -> float | None:
    """隔夜止损线 = 成交价 ×(1 + 低开幅度 / 100)· 纯函数."""
    g = gap_stop_down_pct(gap_stop_pct)
    if g is None or fill_price is None or fill_price <= 0:
        return None
    return round(fill_price * (1.0 + g / 100.0), 2)


_TAIL_PLANS_SQL = """
SELECT p.plan_id::text AS plan_id, p.code, p.account_id, p.source_decision_id::text AS sdid, p.track,
       (SELECT l->'overnight_risk'->>'gap_stop_pct' FROM jsonb_array_elements(p.legs) l
         WHERE l->>'leg' = 'tail_entry' LIMIT 1) AS gap
FROM trade_plans p
WHERE p.trade_date = %(d)s AND p.side IN ('buy', 'add') AND p.pipeline = 'main'
  AND p.status IN ('executed', 'partial', 'triggered')
  AND p.legs @> '[{"leg": "tail_entry"}]'::jsonb
"""

_LIVE_SELL_PLAN_SQL = """
SELECT plan_id::text AS plan_id, status, expiry, source_decision_id::text AS sdid, track, legs
FROM trade_plans
WHERE account_id = %(a)s AND code = %(c)s AND side = 'sell' AND pipeline = 'main'
  AND status IN ('armed', 'triggered', 'partial')
ORDER BY trade_date DESC LIMIT 1
"""


def _today_fill(
    conn: psycopg.Connection[Any], code: str, acct: str, sdid: str, d: date
) -> tuple[float, float] | None:
    """持仓成本史里「当日 · 同决策」的买入行 → (成交均价, 股数)· 无 ⇒ None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT cost_basis_history AS h FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, acct),
        )
        row = cur.fetchone()
    if row is None:
        return None
    amt = qty = 0.0
    for e in row.get("h") or []:
        if not isinstance(e, dict) or str(e.get("date") or "")[:10] != d.isoformat():
            continue
        if str(e.get("decision_id") or "") != sdid:
            continue
        try:
            px, sh = float(e.get("price") or 0), float(e.get("quantity_shares") or 0)
        except (TypeError, ValueError):
            continue
        if px > 0 and sh > 0 and float(e.get("qty_pct") or 0) >= 0:
            amt += px * sh
            qty += sh
    return (round(amt / qty, 4), qty) if qty > 0 else None


def arm_overnight_stops(
    conn: psycopg.Connection[Any], *, today: date | None = None
) -> dict[str, Any]:
    """当日成交的尾盘买单 ⇒ 次日竞价隔夜止损腿 · 返如实回执(单票失败隔离 · 不抛)."""
    d = today or today_cn()
    # 下一交易日:与台账到期上限同一算法(trade_calendar 精确 · 读不到退跳周末 · 更早 = 更保守的一侧)
    nxt = tl_db._add_trading_days(d, 1, conn)  # noqa: SLF001
    out: dict[str, Any] = {"date": d.isoformat(), "armed": [], "skipped": []}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_TAIL_PLANS_SQL, {"d": d})
        plans = [dict(r) for r in cur.fetchall()]
    for p in plans:
        code, acct = str(p["code"]), str(p.get("account_id") or "main")
        try:
            with conn.transaction():
                fill = _today_fill(conn, code, acct, str(p["sdid"]), d)
                if fill is None:
                    out["skipped"].append({"code": code, "why": "no_fill_today"})
                    continue
                line = overnight_line(fill[0], p.get("gap"))
                if line is None:
                    out["skipped"].append({"code": code, "why": f"no_gap_stop({p.get('gap')})"})
                    continue
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(_LIVE_SELL_PLAN_SQL, {"a": acct, "c": code})
                    sell = cur.fetchone()
                if sell is None:
                    out["skipped"].append({"code": code, "why": "no_sell_plan", "line": line})
                    continue
                g = gap_stop_down_pct(p.get("gap"))
                tid = tl_db._arm_one(  # noqa: SLF001 · 与 record_trade_plan 落预案腿同一咽喉
                    conn,
                    code=code,
                    trigger_type="below",
                    value=line,
                    confirm=(
                        f"🌙 隔夜止损(尾盘买单 · DEC-171 / DEC-278 ⑦):今日尾盘成交均价 {fill[0]} × {fill[1]:,.0f} 股 · "
                        f"次日 09:26 竞价价 ≤ {line}(低开 {g:.1f}%)⇒ 卖出这笔尾盘买入 · 只核次日竞价一档,未破即到期"
                    ),
                    expiry=nxt.isoformat(),
                    action_on_fire="sell",
                    armed_by=ARMED_BY,
                    source_decision_id=str(p["sdid"]),
                    tier="executable",
                    suggested_position_pct=None,
                    stop_price=line,
                    valid_window="t+1_auction",
                    mechanical_checks={
                        "exit_structure": {
                            "role": LEG,
                            "gap_down_pct": g,
                            "fill_price": fill[0],
                            "shares": fill[1],
                            "buy_plan_id": p["plan_id"],
                        }
                    },
                    track=p.get("track") or sell.get("track") or "swing",
                    leg=LEG,
                    plan_governed=True,
                )
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE trigger_ledger SET playbook_id = %s, leg = %s, pipeline = 'v3' WHERE trigger_id = %s",
                        (sell["plan_id"], LEG, tid),
                    )
                    legs = [
                        x
                        for x in (sell.get("legs") or [])
                        if isinstance(x, dict) and str(x.get("leg")) != LEG
                    ]
                    legs.append({"leg": LEG, "trigger_id": tid, "position_split_pct": None})
                    cur.execute(
                        "UPDATE trade_plans SET legs = %s, updated_at = now() WHERE plan_id = %s",
                        (Jsonb(legs), sell["plan_id"]),
                    )
                tl_db.sync_mirror(conn, code)
                out["armed"].append(
                    {"code": code, "trigger_id": tid, "line": line, "shares": fill[1]}
                )
        except Exception as e:  # noqa: BLE001 · 单票失败隔离
            # 🔴 2026-10-11 全量复审 ⑩:warning 不进 errors.db ⇒ 尾盘买单的隔夜止损静默没挂、18:20 日报看不见 ⇒ 升 error
            logger.error(f"overnight_guard · {code} 挂腿失败 · {type(e).__name__}: {e!s:.160}")
            out["skipped"].append({"code": code, "why": f"error:{type(e).__name__}"})
    if plans:
        logger.info(f"overnight_guard · armed={out['armed']} skipped={out['skipped']}")
    return out


_NEXT_DAY_PLAN_FILLS_SQL = """
SELECT dd.decision_id::text AS sdid, dd.code, COALESCE(h.account_id, 'main') AS account_id,
       dd.price_trace->'next_day_plan'->>'gap_stop_pct' AS gap
FROM desk_directives dd
JOIN decisions dv ON dv.decision_id = dd.decision_id AND dv.voided_at IS NULL
LEFT JOIN LATERAL (
    SELECT account_id FROM holdings WHERE code = dd.code AND closed_at IS NULL LIMIT 1
) h ON true
WHERE dd.trade_date = %(d)s AND dd.action IN ('buy', 'add', 'add_50', 'add_100', 'conditional_buy')
  AND dd.price_trace->'next_day_plan'->>'gap_stop_pct' IS NOT NULL
"""


def arm_next_day_plan_guards(
    conn: psycopg.Connection[Any], *, today: date | None = None, skip_codes: set[str] | None = None
) -> dict[str, Any]:
    """当日成交的执行官盘中买单(带 DEC-309 ③ 次日剧本)⇒ 次日竞价隔夜止损腿 · 线 = 成交均价 ×(1 − |gap_stop_pct|/100).

    🔴 DEC-309 ③(2026-10-27 · `#1019`):此前只有尾盘买单(`tail_entry`)有次日竞价护送(排队单那一路 2026-11-12 随停用删),梯队转正 / 新主线首笔 / 盘中加仓
    成交后只有收盘口径止损腿 —— 次日低开跳空不会在竞价响。同一条 `overnight_stop` 腿形(与尾盘买单同一判据 · `gap_stop_down_pct`)。
    `skip_codes` = 本轮已由尾盘路径挂过的票(同一张卖出单只挂一条 overnight_stop)。
    """
    d = today or today_cn()
    nxt = tl_db._add_trading_days(d, 1, conn)  # noqa: SLF001
    out: dict[str, Any] = {"date": d.isoformat(), "armed": [], "skipped": []}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_NEXT_DAY_PLAN_FILLS_SQL, {"d": d})
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        code, acct, sdid = str(r["code"]), str(r["account_id"]), str(r["sdid"])
        if code in (skip_codes or set()):
            out["skipped"].append({"code": code, "why": "already_armed_by_tail_or_queue"})
            continue
        try:
            with conn.transaction():
                fill = _today_fill(conn, code, acct, sdid, d)
                if fill is None:
                    out["skipped"].append({"code": code, "why": "no_fill_today"})
                    continue
                line = overnight_line(fill[0], r.get("gap"))
                if line is None:
                    out["skipped"].append({"code": code, "why": f"no_gap_stop({r.get('gap')})"})
                    continue
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(_LIVE_SELL_PLAN_SQL, {"a": acct, "c": code})
                    sell = cur.fetchone()
                if sell is None:
                    out["skipped"].append({"code": code, "why": "no_sell_plan", "line": line})
                    continue
                g = gap_stop_down_pct(r.get("gap"))
                tid = tl_db._arm_one(  # noqa: SLF001 · 与 record_trade_plan 落预案腿同一咽喉
                    conn,
                    code=code,
                    trigger_type="below",
                    value=line,
                    confirm=(
                        f"🌙 隔夜止损(盘中买单次日剧本 · DEC-309 ③):今日成交均价 {fill[0]} × {fill[1]:,.0f} 股 · "
                        f"次日 09:26 竞价价 ≤ {line}(低开 {g:.1f}%)⇒ 卖出这笔买入 · 只核次日竞价一档,未破即到期"
                    ),
                    expiry=nxt.isoformat(),
                    action_on_fire="sell",
                    armed_by=ARMED_BY,
                    source_decision_id=sdid,
                    tier="executable",
                    suggested_position_pct=None,
                    stop_price=line,
                    valid_window="t+1_auction",
                    mechanical_checks={
                        "exit_structure": {
                            "role": LEG,
                            "gap_down_pct": g,
                            "fill_price": fill[0],
                            "shares": fill[1],
                            "next_day_plan": True,
                        }
                    },
                    track=sell.get("track") or "swing",
                    leg=LEG,
                    plan_governed=True,
                )
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE trigger_ledger SET playbook_id = %s, leg = %s, pipeline = 'v3' WHERE trigger_id = %s",
                        (sell["plan_id"], LEG, tid),
                    )
                    legs = [
                        x
                        for x in (sell.get("legs") or [])
                        if isinstance(x, dict) and str(x.get("leg")) != LEG
                    ]
                    legs.append({"leg": LEG, "trigger_id": tid, "position_split_pct": None})
                    cur.execute(
                        "UPDATE trade_plans SET legs = %s, updated_at = now() WHERE plan_id = %s",
                        (Jsonb(legs), sell["plan_id"]),
                    )
                tl_db.sync_mirror(conn, code)
                out["armed"].append(
                    {"code": code, "trigger_id": tid, "line": line, "shares": fill[1]}
                )
        except Exception as e:  # noqa: BLE001 · 单票失败隔离
            logger.error(
                f"overnight_guard · 次日剧本 {code} 挂腿失败 · {type(e).__name__}: {e!s:.160}"
            )
            out["skipped"].append({"code": code, "why": f"error:{type(e).__name__}"})
    if rows:
        logger.info(f"overnight_guard · 次日剧本 armed={out['armed']} skipped={out['skipped']}")
    return out


def run_overnight_guard_eod() -> dict[str, Any]:
    from src.db.pool import db_session

    with db_session() as conn:
        out = arm_overnight_stops(conn)
        done = {str(x["code"]) for x in out.get("armed") or []}
        out["next_day_plan"] = arm_next_day_plan_guards(conn, skip_codes=done)
        return out
