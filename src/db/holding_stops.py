"""持仓的两条止损腿:开盘前核在位 · 夜里剧本改价同步到腿(派工单 C 组 C1.3 / C2.4 · DEC-341 · 0-LLM).

## 它管什么

一仓两条止损(规则 `stop.two_kinds` · `desk.stop_one_effective`):**结构止损**(`conditional_exit` · 执行官写 / 庭剧本写 ·
口径 `hold_15m` / `close` / `touch`)与**灾难止损**(`disaster_stop` · 成交价 − k × ATR20(k = 止损下限系数) · 盘中一碰)。
两件事:

1. `ensure_two_stops`(交易日 08:50 那一班 · `trigger_scan_job.job_held_protection_roll_am` 调):每只持仓开盘前有一条**生效的**
   结构止损与一条**生效的**灾难止损;缺 ⇒ 按最近一份持仓剧本(`desk_floors.holding_scripts_asof` · 5 个交易日回退)/ 这段持仓
   最近一笔买入指令补挂,并推一张卡写明「补挂了哪条 · 依据哪份剧本 / 指令」(规则 `holding.protection_rolls_daily`)。
2. `sync_structure_stops_from_scripts`(19:05 守护作业与 08:50 同调):庭写了新的 `stop` / `stop_basis` ⇒ 把结构止损腿改到剧本的价与口径,
   **只收紧** —— 剧本价低于腿上的价 ⇒ 不动,在卡上点名(夜里止损棘轮 `holding.night_stop_ratchet` 的写口校验不变)。
   夜里剧本 `stop` 与台账腿原是两套互不联动的数(地图 M3 §9.3),本函数是它们之间唯一的联动。

不产新判断:价与口径全部照剧本 / 指令抄;读不到依据就不挂并在卡上说「缺什么」。
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.db import trigger_ledger as tl

logger = get_logger("db")

#: 两条止损腿的武装身份(与成交钩子同一个写方 · 出场单 origin=position_court ⇒ armer research_court)
STOP_ARMER = "research_court"
#: 结构止损在位认这两个腿名(`trade_plan_tools._LIVE_STOP_LEG_NAMES` 同一组 · 庭写的 `intraday_stop` 也是结构止损)
STRUCTURE_LEG_NAMES: tuple[str, ...] = ("conditional_exit", "intraday_stop")

_SQL_OPEN_HOLDINGS = """
SELECT code, cost_price, quantity_shares, COALESCE(cycle_opened_at, first_added_at) AS since
FROM holdings
WHERE account_id = 'main' AND closed_at IS NULL AND COALESCE(quantity_shares, 0) > 0
  AND COALESCE(direction, 'long') = 'long'
ORDER BY code
"""

#: 🔴 派工单 CFIX 第 3 条:「在位」只认 `tier='executable'` —— 信息档(advisory)的止损腿到价只推信息卡、永不代卖,
#:   算它在位 = 08:50 再也不补(老仓 / 手录仓补出的腿缺血缘降成信息档后正是这样「永远在位、永不卖」)
_SQL_LIVE_STOP_LEGS = """
SELECT trigger_id, leg, value, stop_price, effective_from, expiry, playbook_id::text AS playbook_id,
       mechanical_checks
FROM trigger_ledger t
WHERE t.code = %(c)s AND t.status = 'armed' AND t.trigger_type = 'below' AND t.arm_side = 'sell'
  AND t.tier = 'executable'
  AND t.leg = ANY(%(legs)s)
  AND (t.expiry IS NULL OR t.expiry >= %(d)s::date)
  AND (t.effective_from IS NULL OR t.effective_from <= %(d)s::date)
  AND (%(since)s::timestamptz IS NULL OR t.armed_at >= %(since)s::timestamptz - interval '1 day')
ORDER BY t.value DESC
"""

#: 这段持仓最近一笔已成交的买入指令(补挂的第二依据:结构止损 = 指令的 stop_loss_trigger · 灾难止损 = 成交价 + 快核那份 ATR)
_SQL_LAST_BUY_DIRECTIVE = """
SELECT d.decision_id::text AS did, d.stop_loss_trigger, d.source_chain->>'stop_loss_basis' AS stop_loss_basis,
       d.source_chain->>'stop_basis' AS stop_basis_input, dd.fill_price, dd.basis_readings, dd.price_trace,
       dd.trade_date
FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id
WHERE dd.code = %(c)s AND dd.fill_status = 'filled' AND d.voided_at IS NULL
  AND d.action_type::text IN ('buy', 'conditional_buy')
  AND (%(since)s::timestamptz IS NULL OR dd.filled_at >= %(since)s::timestamptz - interval '1 day')
ORDER BY dd.filled_at DESC NULLS LAST LIMIT 1
"""

#: 补挂腿的血缘第二依据(派工单 CFIX 第 3 条):这一轮持仓最近一笔买入成交的决策号(持仓成本流水 `cost_basis_history` ·
#: 只认开仓之后的 · 决策行在且没作废)
_SQL_CYCLE_LAST_BUY_DID = """
SELECT d.decision_id::text AS did
FROM holdings h
CROSS JOIN LATERAL jsonb_array_elements(
    CASE WHEN jsonb_typeof(h.cost_basis_history) = 'array' THEN h.cost_basis_history ELSE '[]'::jsonb END
) WITH ORDINALITY AS t(e, ord)
JOIN decisions d ON d.decision_id::text = t.e->>'decision_id' AND d.voided_at IS NULL
WHERE h.account_id = 'main' AND h.code = %(c)s AND h.closed_at IS NULL
  AND COALESCE(t.e->>'action', '') LIKE '%%buy%%'
  AND (%(since)s::timestamptz IS NULL OR COALESCE(t.e->>'date', '9999-12-31') >= (%(since)s::timestamptz AT TIME ZONE 'Asia/Shanghai')::date::text)
ORDER BY t.ord DESC LIMIT 1
"""

#: 第三依据:这只票活着的持仓论点行的决策号(`holding_thesis.source_decision_id` · 决策行在且没作废)
_SQL_THESIS_DID = """
SELECT ht.source_decision_id::text AS did
FROM holding_thesis ht JOIN decisions d ON d.decision_id = ht.source_decision_id AND d.voided_at IS NULL
WHERE ht.account_id = 'main' AND ht.code = %(c)s AND ht.status = 'active'
ORDER BY ht.updated_at DESC NULLS LAST LIMIT 1
"""

_SQL_LIVE_SELL_PLAN = """
SELECT plan_id::text AS plan_id, expiry, legs FROM trade_plans
WHERE code = %(c)s AND side = 'sell' AND pipeline = 'main' AND status = ANY(%(live)s)
ORDER BY trade_date DESC, created_at DESC LIMIT 1
"""


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def _js(v: Any) -> dict[str, Any]:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return {}
    return v if isinstance(v, dict) else {}


def _rows(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def live_stop_legs(conn: Any, code: str, d: date, since: Any) -> dict[str, dict[str, Any] | None]:
    """这只持仓此刻生效的两条止损腿 → {'structure': 最紧那条 | None, 'disaster': 那一条 | None}."""
    rows = _rows(
        conn,
        _SQL_LIVE_STOP_LEGS,
        {
            "c": code,
            "d": d.isoformat(),
            "since": since,
            "legs": [*STRUCTURE_LEG_NAMES, tl.DISASTER_STOP_LEG],
        },
    )
    return {
        "structure": next((r for r in rows if r["leg"] in STRUCTURE_LEG_NAMES), None),
        "disaster": next((r for r in rows if r["leg"] == tl.DISASTER_STOP_LEG), None),
    }


# rule:night.missing_forms
def _script_of(conn: Any, code: str, d: date) -> dict[str, Any] | None:
    """最近一份带这只票的持仓剧本(只认开仓之后 · 5 个交易日回退 · `desk_floors.holding_scripts_asof` 单一真相)."""
    from src.db.desk_floors import holding_scripts_asof

    try:
        with conn.transaction():
            got, _ok = holding_scripts_asof(conn, [code], d)
    except Exception as e:  # noqa: BLE001 · 剧本读不到 ⇒ 退指令依据(不阻断)
        logger.warning(f"holding_stops · {code} 持仓剧本读取失败 · {type(e).__name__}: {e!s:.100}")
        return None
    return got.get(code)


# rule:holding.protection_rolls_daily
def _lineage_for(
    conn: Any, code: str, since: Any, directive: dict[str, Any] | None
) -> tuple[str | None, str]:
    """补挂腿的血缘(`source_decision_id`)→ (决策号 | None, 来源一句) · 派工单 CFIX 第 3 条.

    取序:这段持仓最近一笔已成交买入指令 → 这一轮持仓最近一笔买入成交的决策号(成本流水)→ 活着的持仓论点行的决策号。
    都拿不到 ⇒ (None, …)(腿会落成信息档 · 调用方回读 tier 后推 P0)。
    """
    if directive is not None and directive.get("did"):
        return str(directive["did"]), "买入指令"
    got = _rows(conn, _SQL_CYCLE_LAST_BUY_DID, {"c": code, "since": since})
    if got and got[0].get("did"):
        return str(got[0]["did"]), "这一轮持仓最近一笔买入成交"
    got = _rows(conn, _SQL_THESIS_DID, {"c": code})
    if got and got[0].get("did"):
        return str(got[0]["did"]), "持仓论点行"
    return None, "买入指令 / 成本流水 / 持仓论点行都没有可用的决策号"


def _leg_tier(conn: Any, trigger_id: int) -> str | None:
    got = _rows(conn, "SELECT tier FROM trigger_ledger WHERE trigger_id = %(t)s", {"t": trigger_id})
    return str(got[0]["tier"]) if got else None


def _plan_for(conn: Any, code: str) -> dict[str, Any] | None:
    from src.db.trade_plans import LIVE_STATUS

    got = _rows(conn, _SQL_LIVE_SELL_PLAN, {"c": code, "live": list(LIVE_STATUS)})
    return got[0] if got else None


# rule:holding.protection_rolls_daily
def arm_stop_leg(
    conn: Any,
    *,
    code: str,
    leg: str,
    price: float,
    leg_basis: str,
    confirm: str,
    exit_structure: dict[str, Any],
    source_decision_id: str | None,
    today: date,
) -> int:
    """补挂一条止损腿(挂在该票活着的卖出单名下 · 没有单 ⇒ 无主腿 · 到期次一交易日 · 持有期保护腿 16:20 逐日顺延)· 返 trigger_id."""
    plan = _plan_for(conn, code)
    mc: dict[str, Any] = {
        "all": [{"metric": "price", "op": "<=", "value": float(price)}],
        "stop_basis": leg_basis,
        "exit_structure": exit_structure,
    }
    if leg_basis == "hold_15m":
        mc["hold_min"] = tl.STRUCT_STOP_HOLD_MIN
    if plan is not None:
        expiry = plan.get("expiry")
        expiry_s = expiry.isoformat() if isinstance(expiry, date) else str(expiry)[:10]
    else:
        expiry_s = tl._add_trading_days(today, 1, conn).isoformat()
    tid = tl._arm_one(
        conn,
        code=code,
        trigger_type="below",
        value=float(price),
        confirm=confirm[:2000],
        expiry=expiry_s,
        action_on_fire="sell",
        armed_by=STOP_ARMER,
        source_decision_id=source_decision_id,
        tier="executable",
        suggested_position_pct=None,
        stop_price=float(price),
        valid_window="session",
        mechanical_checks=mc,
        track="swing",
        leg=leg,
        plan_governed=plan is not None,
    )
    if plan is not None:
        legs = plan.get("legs")
        legs = json.loads(legs) if isinstance(legs, str) else (legs or [])
        legs = [x for x in legs if not (isinstance(x, dict) and x.get("leg") == leg)]
        legs.append({"leg": leg, "trigger_id": tid, "position_split_pct": None})
        conn.execute(
            "UPDATE trigger_ledger SET playbook_id = %s::uuid, pipeline = 'v3' WHERE trigger_id = %s",
            (plan["plan_id"], tid),
        )
        conn.execute(
            "UPDATE trade_plans SET legs = %s::jsonb, updated_at = now() WHERE plan_id = %s::uuid",
            (json.dumps(legs, ensure_ascii=False), plan["plan_id"]),
        )
    tl.sync_mirror(conn, code)
    return tid


def _structure_from(
    script: dict[str, Any] | None, directive: dict[str, Any] | None
) -> tuple[float | None, str, str]:
    """补挂结构止损的价与口径 → (价, 输入口径, 依据一句) · 剧本优先、指令其次 · 都没有 ⇒ (None, …)."""
    from src.mcp_servers.trade_plan_tools import structure_stop_basis

    s = (script or {}).get("script") or {}
    px = _num(s.get("stop"))
    if px is not None and px > 0:
        b, _src = structure_stop_basis(s.get("stop_basis"))
        return px, b, f"持仓剧本 {(script or {}).get('plan_date')} 的 stop"
    if directive is not None:
        px = _num(directive.get("stop_loss_trigger"))
        if px is not None and px > 0:
            risk = _js(_js(directive.get("basis_readings")).get("risk"))
            pt = _js(directive.get("price_trace"))
            b, _src = structure_stop_basis(
                risk.get("stop_basis"),
                pt.get("stop_basis"),
                directive.get("stop_basis_input"),
                legacy=directive.get("stop_loss_basis"),
            )
            return (
                px,
                b,
                f"买入指令 {str(directive.get('did'))[:8]}({directive.get('trade_date')})的 stop_loss_trigger",
            )
    return None, tl.STOP_BASIS_DEFAULT_STRUCTURE, "剧本与买入指令都没写结构止损"


def _disaster_from(
    conn: Any,
    code: str,
    script: dict[str, Any] | None,
    directive: dict[str, Any] | None,
    cost: float | None,
) -> tuple[float | None, dict[str, Any], str]:
    """补挂灾难止损的价 → (价, 留痕, 依据一句) · 剧本 `disaster_stop` 优先 · 其次指令成交价 × 快核那份 ATR · 再次成本 × 现算 ATR."""
    from src.mcp_servers.trade_plan_tools import _atr20_for, disaster_stop_price

    s = (script or {}).get("script") or {}
    spx = _structure_from(script, directive)[
        0
    ]  # 灾难止损永远在结构止损下方留余量(`volatility.disaster_width_pct` · 同一个风险宽度)
    px = _num(s.get("disaster_stop"))
    if px is not None and px > 0:
        return (
            px,
            {"source": "battle_plan"},
            f"持仓剧本 {(script or {}).get('plan_date')} 的 disaster_stop",
        )
    if directive is not None and _num(directive.get("fill_price")):
        atr = _num(_js(_js(directive.get("price_trace")).get("sizing")).get("atr20_pct"))
        src = "quick_check"
        if atr is None:
            atr, src = _atr20_for(conn, code), "daily_quotes"
        dpx, tr = disaster_stop_price(_num(directive.get("fill_price")), atr, structure_stop=spx)
        return (
            dpx,
            {**tr, "atr_source": src if atr is not None else "fallback_width"},
            (
                f"买入指令 {str(directive.get('did'))[:8]} 的成交价 {directive.get('fill_price')} − k × ATR20"
            ),
        )
    if cost:
        atr = _atr20_for(conn, code)
        dpx, tr = disaster_stop_price(cost, atr, structure_stop=spx)
        return (
            dpx,
            {**tr, "atr_source": "daily_quotes" if atr is not None else "fallback_width"},
            (f"持仓成本 {cost} − k × ATR20(剧本与买入指令都没有成交价可依)"),
        )
    return None, {}, "剧本 / 指令 / 成本都没有可依的价"


# rule:holding.protection_rolls_daily
def ensure_two_stops(
    conn: Any, *, today: date, push: bool = True, codes: Iterable[str] | None = None
) -> dict[str, Any]:
    """开盘前核每只持仓有一条生效的结构止损与一条生效的灾难止损;缺 ⇒ 按最近一份剧本 / 指令补挂并推卡(不提交 · 调用方提交).

    `codes` 给了 ⇒ 只核这几只(派工单 CFIX 第 4 条:成交冲正让持仓重新出现时同一事务调 · 只管那一只)。
    返 `{checked, backfilled: [{code, leg, price, basis, why}], missing: [{code, leg, why}]}`。
    """
    only = {str(c) for c in codes} if codes is not None else None
    out: dict[str, Any] = {"checked": 0, "backfilled": [], "missing": [], "failed": []}
    for h in _rows(conn, _SQL_OPEN_HOLDINGS, {}):
        code = str(h["code"])
        if only is not None and code not in only:
            continue
        out["checked"] += 1
        # 🔴 派工单 CFIX 第 9 条:逐票保存点 —— 一只票补腿抛错只回滚它自己(原先同一事务没有保存点 ⇒ 整笔回滚、所有票都没补)·
        #    失败的进 `failed`(调用方提交之后推 P0 点名)· 其余照做
        part: dict[str, Any] = {"backfilled": [], "missing": []}
        try:
            with conn.transaction():
                _ensure_one(conn, h, today, part)
        except Exception as e:  # noqa: BLE001 · 一只票失败不拖垮其余(失败如实进 failed · P0 点名)
            logger.error(
                f"holding_stops · {code} 补止损腿失败(只回滚这一只)· {type(e).__name__}: {e!s:.160}"
            )
            out["failed"].append(
                {"code": code, "step": "ensure", "error": f"{type(e).__name__}: {e!s:.160}"}
            )
            continue
        out["backfilled"] += part["backfilled"]
        out["missing"] += part["missing"]
    if push and (out["backfilled"] or out["missing"]):
        _push_card(
            title=(
                f"🛡️ 开盘前补挂止损腿 · {len(out['backfilled'])} 条"
                + (f" · 缺依据 {len(out['missing'])} 条" if out["missing"] else "")
            ),
            lines=[
                f"{x['code']} · 补挂{'结构' if x['leg'] == 'structure' else '灾难'}止损 {x['price']:g}"
                f"({tl.stop_clause_text(x['price'], x['basis'])})· 依据 {x['why']} · #{x['trigger_id']}"
                for x in out["backfilled"]
            ]
            + [
                f"⚠️ {x['code']} · {'结构' if x['leg'] == 'structure' else '灾难'}止损缺且没补上:{x['why']}"
                for x in out["missing"]
            ],
            key=f"holding_stops_backfill:{today.isoformat()}",
            urgent=bool(out["missing"]),
        )
    # 🔴 派工单 CFIX 第 3 条:补完回读仍是信息档 / 依据缺而没补上 ⇒ 这只仓此刻缺会执行的止损腿 ⇒ 一票一张 P0(不静默)
    if push:
        push_no_exec_stop_p0(out["missing"], today)
    return out


# rule:holding.protection_rolls_daily
def _ensure_one(conn: Any, h: dict[str, Any], today: date, out: dict[str, Any]) -> None:
    """一只持仓的开盘前两条止损(`ensure_two_stops` 逐票调 · 在调用方的保存点里 · 结果进 `out` 的 backfilled / missing)."""
    code = str(h["code"])
    legs = live_stop_legs(conn, code, today, h.get("since"))
    if legs["structure"] is not None and legs["disaster"] is not None:
        return
    script = _script_of(conn, code, today)
    dirs = _rows(conn, _SQL_LAST_BUY_DIRECTIVE, {"c": code, "since": h.get("since")})
    directive = dirs[0] if dirs else None
    # 🔴 派工单 CFIX 第 3 条:指令拿不到(老仓 / 手录仓 / 指令在窗外)⇒ 血缘退这一轮最近一笔买入成交 → 持仓论点行;
    #    原先 `source_decision_id=None` ⇒ `_arm_one` 把 executable 降成信息档 ⇒ 卡上「已补挂」、再跑判在位、永不代卖
    sdid, lineage = _lineage_for(conn, code, h.get("since"), directive)
    if legs["structure"] is None:
        px, b, why = _structure_from(script, directive)
        if px is None:
            out["missing"].append({"code": code, "leg": "structure", "why": why})
        else:
            lb = tl.STOP_BASIS_TO_LEG[b]
            tid = arm_stop_leg(
                conn,
                code=code,
                leg=tl.STRUCTURE_STOP_LEG,
                price=px,
                leg_basis=lb,
                confirm=(
                    f"开盘前补挂结构止损 {px:g}({tl.stop_clause_text(px, b)} · 依据 {why} · 派工单 C 组 C1.3)"
                ),
                exit_structure={
                    "role": "stop",
                    "stop_kind": "structure",
                    "stop_basis_input": b,
                    "backfilled_by": "held_protection_roll_am",
                    "basis_of": why,
                },
                source_decision_id=sdid,
                today=today,
            )
            _record(out, code, "structure", px, b, why, tid, lineage, conn)
    if legs["disaster"] is None:
        dpx, dtr, why = _disaster_from(conn, code, script, directive, _num(h.get("cost_price")))
        if dpx is None:
            out["missing"].append({"code": code, "leg": "disaster", "why": why})
        else:
            tid = arm_stop_leg(
                conn,
                code=code,
                leg=tl.DISASTER_STOP_LEG,
                price=dpx,
                leg_basis="intraday",
                confirm=f"开盘前补挂灾难止损 {dpx:g}(盘中一碰 · 依据 {why} · 派工单 C 组 C1.3)",
                exit_structure={
                    "role": tl.DISASTER_ROLE,
                    "backfilled_by": "held_protection_roll_am",
                    "basis_of": why,
                    **dtr,
                },
                source_decision_id=sdid,
                today=today,
            )
            _record(out, code, "disaster", dpx, "touch", why, tid, lineage, conn)


# rule:holding.protection_rolls_daily
def push_no_exec_stop_p0(missing: list[dict[str, Any]], day: date) -> None:
    """「这只仓没有会执行的(结构 / 灾难)止损腿」P0 卡 · 一票一张(派工单 CFIX 第 3 / 4 条 · 08:50 补腿与成交冲正共用)."""
    for code in sorted({str(x["code"]) for x in missing}):
        rows = [x for x in missing if str(x["code"]) == code]
        kinds = {x["leg"] for x in rows}
        what = (
            "止损腿"
            if kinds >= {"structure", "disaster"}
            else ("结构止损腿" if "structure" in kinds else "灾难止损腿")
        )
        _push_card(
            title=f"🚨 P0 · {code} 没有会执行的{what} · {day.isoformat()}",
            lines=[
                f"{'结构' if x['leg'] == 'structure' else '灾难'}止损:{x['why']}"
                + (
                    f" · #{x['trigger_id']} 是信息档(到价只推信息卡 · 永不代卖)"
                    if x.get("trigger_id")
                    else ""
                )
                for x in rows
            ]
            + [
                "这只仓今天到价不会有机器代卖兜底(仓位是按止损一定执行算的)",
                "要做:作战台执行官按读数直接下卖出指令保护,或今晚庭补持仓剧本 stop / 开发会话补这只仓的买入血缘",
            ],
            key=f"holding_stops_no_exec_stop:{code}:{day.isoformat()}",
            urgent=True,
            p0=True,
        )


# rule:holding.protection_rolls_daily
def _record(
    out: dict[str, Any],
    code: str,
    leg: str,
    price: float,
    basis: str,
    why: str,
    tid: int,
    lineage: str,
    conn: Any,
) -> None:
    """补挂之后回读档位:executable ⇒ 进「已补挂」;仍是信息档(缺血缘)⇒ 进「没补上」(派工单 CFIX 第 3 条 · 卡上不许说已补挂)."""
    tier = _leg_tier(conn, tid)
    if tier == "executable":
        out["backfilled"].append(
            {
                "code": code,
                "leg": leg,
                "price": price,
                "basis": basis,
                "why": f"{why} · 血缘 {lineage}",
                "trigger_id": tid,
            }
        )
        return
    logger.critical(
        f"holding_stops · {code} 补挂的{leg}止损 #{tid} 落成 {tier}(血缘:{lineage})⇒ 这只仓没有会执行的止损腿"
    )
    out["missing"].append(
        {
            "code": code,
            "leg": leg,
            "why": f"补挂的腿落成{tier or '未知档'}(血缘:{lineage})· 价 {price:g}",
            "trigger_id": tid,
        }
    )


# rule:holding.protection_rolls_daily
def sync_structure_stops_from_scripts(
    conn: Any, *, service_date: date, push: bool = True
) -> dict[str, Any]:
    """庭剧本的结构止损(`stop` / `stop_basis`)同步到台账结构止损腿 · **只收紧**(不提交 · 调用方提交).

    剧本价 > 腿价 ⇒ 改腿的价(与机器核对价同步)并照剧本改口径;剧本价 = 腿价而口径不同 ⇒ 改口径;
    剧本价 < 腿价 ⇒ 不动,卡上点名(腿只收紧 · 夜里止损棘轮的写口校验不变)。返 `{applied, refused, skipped}`。
    """

    out: dict[str, Any] = {"applied": [], "refused": [], "skipped": 0, "failed": []}
    holds = _rows(conn, _SQL_OPEN_HOLDINGS, {})
    for h in holds:
        code = str(h["code"])
        # 🔴 派工单 CFIX 第 9 条:逐票保存点(一只票同步抛错只回滚它自己 · 失败进 `failed` · 其余照做)
        part: dict[str, Any] = {"applied": [], "refused": [], "skipped": 0}
        try:
            with conn.transaction():
                _sync_one(conn, h, service_date, part)
        except Exception as e:  # noqa: BLE001 · 一只票失败不拖垮其余(失败如实进 failed · P0 点名)
            logger.error(
                f"holding_stops · {code} 剧本止损同步失败(只回滚这一只)· {type(e).__name__}: {e!s:.160}"
            )
            out["failed"].append(
                {"code": code, "step": "sync", "error": f"{type(e).__name__}: {e!s:.160}"}
            )
            continue
        out["applied"] += part["applied"]
        out["refused"] += part["refused"]
        out["skipped"] += part["skipped"]
    if push and (out["applied"] or out["refused"]):
        _push_card(
            title=(
                f"🧱 持仓剧本止损同步到腿 · 改 {len(out['applied'])} 条"
                + (f" · 剧本比腿松没改 {len(out['refused'])} 条" if out["refused"] else "")
            ),
            lines=[
                f"{x['code']} #{x['trigger_id']} · {' · '.join(x['changed'])}(剧本 {x['plan_date']})"
                for x in out["applied"]
            ]
            + [
                f"⚠️ {x['code']} #{x['trigger_id']} · 剧本 {x['plan_date']} 的结构止损 {x['script_px']:g} 低于腿上的 "
                f"{x['leg_px']:g} ⇒ 腿不放宽(只收紧)· 要放宽走庭 court_dispose / 用户坚持"
                for x in out["refused"]
            ],
            key=f"holding_stops_sync:{service_date.isoformat()}",
            urgent=False,
        )
    return out


# rule:holding.protection_rolls_daily
def _sync_one(conn: Any, h: dict[str, Any], service_date: date, out: dict[str, Any]) -> None:
    """一只持仓的剧本结构止损 → 腿(`sync_structure_stops_from_scripts` 逐票调 · 在调用方的保存点里)."""
    from src.mcp_servers.trade_plan_tools import structure_stop_basis

    code = str(h["code"])
    script = _script_of(conn, code, service_date)
    s = (script or {}).get("script") or {}
    spx = _num(s.get("stop"))
    if spx is None or spx <= 0:
        out["skipped"] += 1
        return
    # 腿当下在位(含明天才生效的成交日腿 —— 夜里同步要管到它)
    rows = _rows(
        conn,
        "SELECT trigger_id, leg, value, mechanical_checks FROM trigger_ledger t "
        "WHERE t.code = %(c)s AND t.status = 'armed' AND t.trigger_type = 'below' AND t.arm_side = 'sell' "
        "AND t.leg = ANY(%(legs)s) AND (t.expiry IS NULL OR t.expiry >= %(d)s::date) "
        "AND (%(since)s::timestamptz IS NULL OR t.armed_at >= %(since)s::timestamptz - interval '1 day') "
        "ORDER BY t.value DESC LIMIT 1",
        {
            "c": code,
            "legs": list(STRUCTURE_LEG_NAMES),
            "d": service_date.isoformat(),
            "since": h.get("since"),
        },
    )
    if not rows:
        out["skipped"] += 1
        return
    leg = rows[0]
    old = float(leg["value"])
    mc = _js(leg.get("mechanical_checks"))
    old_basis = str(mc.get("stop_basis") or "")
    want_b = None
    if s.get("stop_basis"):
        b_in, _src = structure_stop_basis(s.get("stop_basis"))
        want_b = tl.STOP_BASIS_TO_LEG[b_in]
    pd_ = (script or {}).get("plan_date")
    if spx + 1e-9 < old:
        out["refused"].append(
            {
                "code": code,
                "trigger_id": int(leg["trigger_id"]),
                "leg_px": old,
                "script_px": spx,
                "plan_date": str(pd_),
            }
        )
        return
    changed: list[str] = []
    if spx > old + 1e-9:
        tl.update_armed_field(
            conn,
            trigger_id=int(leg["trigger_id"]),
            reason=f"持仓剧本 {pd_} 的结构止损 {spx:g} 比腿上的 {old:g} 紧 ⇒ 腿改到剧本的价(只收紧 · 派工单 C 组 C2.4)",
            new_value=spx,
        )
        conn.execute(
            "UPDATE trigger_ledger SET stop_price = %s WHERE trigger_id = %s",
            (spx, int(leg["trigger_id"])),
        )
        changed.append(f"价 {old:g} → {spx:g}")
    if want_b and want_b != old_basis:
        conn.execute(
            "UPDATE trigger_ledger SET mechanical_checks = jsonb_set(jsonb_set(COALESCE(mechanical_checks, "
            "'{}'::jsonb), '{stop_basis}', to_jsonb(%(b)s::text), true), '{hold_min}', to_jsonb(%(hm)s::int), true) "
            "- CASE WHEN %(b)s = 'hold_15m' THEN '' ELSE 'hold_min' END "
            "WHERE trigger_id = %(tid)s",
            {"b": want_b, "hm": tl.STRUCT_STOP_HOLD_MIN, "tid": int(leg["trigger_id"])},
        )
        # 派工单 CFIX 第 10 条:夜里庭改口径是它的权限(照收 · 灾难止损那条一碰即走的底始终在)· 卡上印「口径从 X 改成 Y」
        changed.append(f"口径从「{_basis_label(old_basis)}」改成「{_basis_label(want_b)}」")
    if changed:
        tl.sync_mirror(conn, code)
        out["applied"].append(
            {
                "code": code,
                "trigger_id": int(leg["trigger_id"]),
                "changed": changed,
                "plan_date": str(pd_),
            }
        )


# rule:holding.protection_rolls_daily
def push_failed_p0(failed: list[dict[str, Any]], day: date) -> None:
    """08:50 那一班逐票隔离后失败的票 ⇒ 一张 P0 点名(派工单 CFIX 第 9 条 · 调用方提交之后调 · 失败只日志)."""
    if not failed:
        return
    codes = sorted({str(x["code"]) for x in failed})
    _push_card(
        title=f"🚨 P0 · 开盘前止损腿核对失败 · {' / '.join(codes)} · {day.isoformat()}",
        lines=[
            f"{x['code']} · {'补两条止损腿' if x.get('step') == 'ensure' else '剧本止损同步到腿'}失败:{x.get('error')}"
            for x in failed
        ]
        + [
            "失败的这几只只回滚了它们自己(逐票保存点)· 其余持仓照常补腿 / 同步",
            "要做:作战台执行官核这几只此刻有没有会执行的止损腿(没有 ⇒ 按读数直接下卖出指令保护)· 开发会话查错因",
        ],
        key=f"holding_stops_failed:{day.isoformat()}",
        urgent=True,
        p0=True,
    )


#: 腿上 `stop_basis` 的人话(卡面 · 派工单 CFIX 第 10 条)
_BASIS_LABELS: dict[str, str] = {
    "hold_15m": "跌破后 15 分钟没收回",
    "close": "收盘在其下",
    "intraday": "盘中一碰",
    "touch": "盘中一碰",
}


def _basis_label(b: str | None) -> str:
    return _BASIS_LABELS.get(str(b or "").strip().lower(), "未声明(卖出下穿腿按盘中一碰)")


def _push_card(*, title: str, lines: list[str], key: str, urgent: bool, p0: bool = False) -> None:
    """推一张运维卡(失败只日志 · 不拖垮作业)."""
    try:
        from src.feishu.alerts import _safe_send, _should_send
        from src.feishu.cards import CardPayload

        if not _should_send(key):
            return
        payload = CardPayload(
            template="D",
            urgency="urgent" if urgent else "normal",
            title=title[:200],
            info_lines=lines[:20] or ["(无)"],
            guidance=[
                "机器照剧本 / 指令抄价与口径 · 不产新判断(红线 8)",
                "要改:今晚庭写持仓剧本 · 盘中只收紧(review_trade_plan tighten)",
            ],
            project_action_block="ℹ️ 台账维护留痕 · 不用你下单(系统不下真实委托)",
            priority="urgent" if p0 else "normal",
        )
        _safe_send(payload, key)
    except Exception as e:  # noqa: BLE001 · 卡推不出只日志
        logger.warning(f"holding_stops · 卡推送失败 {key} · {type(e).__name__}: {e!s:.100}")


__all__ = [
    "STOP_ARMER",
    "STRUCTURE_LEG_NAMES",
    "arm_stop_leg",
    "ensure_two_stops",
    "live_stop_legs",
    "push_failed_p0",
    "push_no_exec_stop_p0",
    "sync_structure_stops_from_scripts",
]
