"""除权日盘前机械平移 · 持仓股数 / 成本 + 活价格腿(2026-10-04 · 情况矩阵 · 用户(略))· 0-LLM

## 为什么存在

送股 / 转增 / 派息那天,交易所把价格整体平移:`P' = (P − 每股现金红利[税前]) / (1 + 每股送转)`。
系统里**按旧坐标写着的数**不会自己动:

| 对象 | 之前谁管 | 不管的后果(10 转 4 那天价格机械跌约 29%) |
|---|---|---|
| 研究方向 key_stocks 四价 | `ignition_watch_materialize` 06:30 已平移 | — |
| 竞价腿 | `plan_triggers` 防呆 #5 偏离 >1.5 板幅判 `exright_suspect` 作废当天 | 安全(只是当天不响) |
| **盘中价格腿**(止损 / 兑现 / 回踩买 / 保护位) | **无** | 止损线在新价之上 ⇒ 开盘误发卖出卡;回踩买腿在新价之上 ⇒ 开盘误触发 |
| **持仓股数 / 成本** | **无** | 券商 N 股、系统 N 股 ⇒ 卖 1400 被判超卖拒收(登记不进去) |
| **持仓论点里的价格 kill 阈值**(如「日收盘 < 178」) | **无** | `kill_materialize` 19:20 / 06:20 按论点原文重挂腿 ⇒ 只平移腿会在当晚被旧阈值覆盖回去 |

2026-04-01 ~ 10-03 现查:跨除权日仍活着的价格腿 84 条全是小额派息(偏移 <0.5%),送转 0 次 —— 是没炸过的雷。

## 做什么(交易日 06:55 · 在 `ignition_watch_materialize` 06:30 之后、06:57 预核包与哨兵 07:30 之前 · 原 06:50 回踩腿重定价已随 W5j〔DEC-338〕退役)

1. 今日除权事件 = `dividend_events.div_proc='实施' ∧ ex_date = 今日`(2026 年疑似送转日 397 次里 395 次有该表行)。
2. **持仓**(open · long):`stk_div > 0` ⇒ 股数 ×(1+送转)取整、成本 ÷(1+送转)、`high_price` 按全式平移;
   `cost_basis_history` 旧条目按同一比例换算(股数 ×、价 ÷ —— 均价 / 全史重算股数在新坐标下自洽),
   追加一条 `action='corporate_action'` 元事件(读方按 `_META_HISTORY_ACTIONS` 跳过)。
   **现金分红不自动入现金账**(税率按持有期 0 / 10% / 20% 且卖出时补扣 ⇒ 机器算不准),出一行「派息待对账」。
3. **持仓论点**:`holding_thesis.kill_conditions` 里 metric ∈ close_price / price / low_price 的数值阈值按全式平移,
   条目 note 追加一句平移留痕(幂等看 `exright_as_of`)—— 否则 kill 物化当晚就把腿按旧阈值重挂回去。
4. **活价格腿**(`armed` / `pending_arm` · above / below):触发价、`stop_price`、`mechanical_checks.all` 里的
   `price` / `low_price` 护栏条款按全式平移,腿上落 `exright_as_of` 防重复;
   跳过 `ignition_watch_materialize` 的腿(它 06:30 已从平移后的 key_stocks 重建)。
5. **活预案的 price 型证伪线**(`falsifier.value` · 2026-10-09 `#854` 同族):与腿同一公式平移,`falsifier.exright_as_of` 防重复
   —— 否则除权当天收盘价机械下移就可能「触发」收盘跌破类证伪,买价下沿也错位。

## 🔴 红线 8

平移是交易所公式下的**机械事实**,不是新判断(与 `position_guard` 除权重置、key_stocks 平移同款);不下单、不改预案状态。
幂等:持仓看元事件的 `ex_date`,腿看 `exright_as_of`。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db import trigger_ledger as tl_db
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = _ROOT / "var" / "outputs"

#: 元事件 action(`holdings._META_HISTORY_ACTIONS` / `exit_quality._META_ACTIONS` 登记 · 读方跳过)
CORPORATE_ACTION = "corporate_action"
#: 已从平移后的 key_stocks 重建的武装方(06:30)· 再平移一次 = 双重折算
_SKIP_ARMERS = ("ignition_watch_materialize",)
#: 护栏条款里会随除权平移的价位 metric
_PRICE_METRICS = ("price", "low_price")
#: 持仓论点 kill 条目里按价位比较的 metric(比值型 metric_ref / 仓位 / 事件型不动)
_THESIS_PRICE_METRICS = ("close_price", "price", "low_price")

_SQL_EX_TODAY = """
SELECT DISTINCT ON (code) code, COALESCE(cash_div_tax, cash_div, 0)::float8 AS cash,
       COALESCE(stk_div, 0)::float8 AS stk
FROM dividend_events
WHERE ex_date = %(d)s AND div_proc = '实施'
ORDER BY code, ann_date DESC NULLS LAST
"""


def shift_price(p: float | None, *, cash: float, stk: float) -> float | None:
    """交易所除权公式 · 两位小数 · 折算后 ≤0(脏数据)⇒ None(调用方不写)."""
    if p is None:
        return None
    new = round((float(p) - cash) / (1.0 + stk), 2)
    return new if new > 0 else None


def rescale_history(
    entries: list[dict[str, Any]], *, stk: float, ex_date: str
) -> tuple[list[dict[str, Any]], bool]:
    """旧流水换到新坐标(股数 ×、价 ÷)· 已有同 ex_date 元事件 ⇒ 原样返 (entries, False)."""
    for e in entries:
        if (
            isinstance(e, dict)
            and str(e.get("action") or "") == CORPORATE_ACTION
            and e.get("ex_date") == ex_date
        ):
            return entries, False
    out: list[dict[str, Any]] = []
    for e in entries:
        if not isinstance(e, dict) or str(e.get("action") or "") == CORPORATE_ACTION:
            out.append(e)
            continue
        n = dict(e)
        if n.get("quantity_shares") is not None:
            n["quantity_shares"] = round(float(n["quantity_shares"]) * (1.0 + stk), 4)
        if n.get("price") is not None:
            n["price"] = round(float(n["price"]) / (1.0 + stk), 4)
        out.append(n)
    return out, True


def shift_checks(checks: dict[str, Any] | None, *, cash: float, stk: float) -> dict[str, Any]:
    """`mechanical_checks.all` 里的 price / low_price 护栏条款按全式平移(其余原样)."""
    c = dict(checks or {})
    clauses = c.get("all")
    if isinstance(clauses, list):
        new_clauses = []
        for cl in clauses:
            if isinstance(cl, dict) and cl.get("metric") in _PRICE_METRICS:
                v = shift_price(_f(cl.get("value")), cash=cash, stk=stk)
                if v is not None:
                    cl = {**cl, "value": v}
            new_clauses.append(cl)
        c["all"] = new_clauses
    return c


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _shift_holdings(conn: Any, ev: dict[str, Any], d: date) -> list[str]:
    code, cash, stk = str(ev["code"]), float(ev["cash"]), float(ev["stk"])
    ex_iso = d.isoformat()
    lines: list[str] = []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT account_id, quantity_shares, cost_price, high_price, cost_basis_history "
            "FROM holdings WHERE code = %s AND closed_at IS NULL "
            "AND COALESCE(direction, 'long') = 'long' FOR UPDATE",
            (code,),
        )
        rows = cur.fetchall()
    for h in rows:
        acct = str(h["account_id"])
        shares = _f(h.get("quantity_shares"))
        if cash > 0 and shares:
            lines.append(
                f"💰 {code}({acct})派息 {cash:g} 元/股 × {shares:,.0f} 股 ≈ {cash * shares:,.0f} 元(税前)"
                " · 现金账未自动入(税按持有期)· 下次核券商现金时一并对"
            )
        if stk <= 0:
            continue
        hist, changed = rescale_history(
            list(h.get("cost_basis_history") or []), stk=stk, ex_date=ex_iso
        )
        if not changed:
            continue
        cost = _f(h.get("cost_price"))
        new_shares = round(shares * (1.0 + stk)) if shares is not None else None
        new_cost = round(cost / (1.0 + stk), 4) if cost is not None else None
        hist.append(
            {
                "date": ex_iso,
                "action": CORPORATE_ACTION,
                "ex_date": ex_iso,
                "stk_div": stk,
                "cash_div": cash,
                "shares_before": shares,
                "shares_after": new_shares,
                "cost_before": cost,
                "cost_after": new_cost,
                "note": "除权平移(交易所公式 · 机械事实)· 旧流水已换到新坐标",
            }
        )
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE holdings SET quantity_shares = COALESCE(%s, quantity_shares), "
                "cost_price = COALESCE(%s, cost_price), "
                "high_price = COALESCE(%s, high_price), cost_basis_history = %s::jsonb, "
                "last_updated_at = now() WHERE code = %s AND account_id = %s",
                (
                    new_shares,
                    new_cost,
                    shift_price(_f(h.get("high_price")), cash=cash, stk=stk),
                    json.dumps(hist, ensure_ascii=False, default=str),
                    code,
                    acct,
                ),
            )
        lines.append(
            f"📐 {code}({acct})送转 {stk:g}/股:股数 {shares:,.0f} → {new_shares:,.0f} · "
            f"成本 {cost} → {new_cost}"
        )
    return lines


def shift_kill_conditions(
    conds: list[Any] | None, *, cash: float, stk: float, ex_date: str
) -> tuple[list[Any], int]:
    """论点 kill 条目里的价位阈值平移(纯函数)· 返 (新列表, 改了几条) · 已带同日 `exright_as_of` 的不再动."""
    out: list[Any] = []
    n = 0
    for k in conds or []:
        if (
            isinstance(k, dict)
            and k.get("metric") in _THESIS_PRICE_METRICS
            and _f(k.get("threshold")) is not None
            and k.get("exright_as_of") != ex_date
        ):
            old = _f(k.get("threshold"))
            new = shift_price(old, cash=cash, stk=stk)
            if new is not None and new != old:
                k = {
                    **k,
                    "threshold": new,
                    "exright_as_of": ex_date,
                    "note": f"{k.get('note') or ''} ‖ {ex_date} 除权平移 {old:g}→{new:g}(现金 {cash:g} · 送转 {stk:g})".strip(
                        " ‖"
                    ),
                }
                n += 1
        out.append(k)
    return out, n


def _shift_thesis(conn: Any, ev: dict[str, Any], d: date) -> list[str]:
    code, cash, stk = str(ev["code"]), float(ev["cash"]), float(ev["stk"])
    lines: list[str] = []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT account_id, kill_conditions FROM holding_thesis WHERE code = %s FOR UPDATE",
            (code,),
        )
        rows = cur.fetchall()
    for r in rows:
        new, n = shift_kill_conditions(
            list(r.get("kill_conditions") or []), cash=cash, stk=stk, ex_date=d.isoformat()
        )
        if not n:
            continue
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE holding_thesis SET kill_conditions = %s::jsonb, updated_at = now() "
                "WHERE code = %s AND account_id = %s",
                (json.dumps(new, ensure_ascii=False, default=str), code, r["account_id"]),
            )
        lines.append(f"🧷 {code}({r['account_id']})论点价位 kill 阈值平移 {n} 条")
    return lines


def _shift_legs(conn: Any, ev: dict[str, Any], d: date) -> list[str]:
    code, cash, stk = str(ev["code"]), float(ev["cash"]), float(ev["stk"])
    ex_iso = d.isoformat()
    lines: list[str] = []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT trigger_id, armed_by, trigger_type, value, stop_price, mechanical_checks "
            f"FROM trigger_ledger WHERE code = %s AND {tl_db.LIVE_OR_PENDING_SQL} "
            "AND trigger_type IN ('above', 'below') AND NOT (armed_by = ANY(%s)) "
            "AND COALESCE(mechanical_checks->>'exright_as_of', '') <> %s FOR UPDATE",
            (code, list(_SKIP_ARMERS), ex_iso),
        )
        legs = cur.fetchall()
    for lg in legs:
        old_v = _f(lg.get("value"))
        new_v = shift_price(old_v, cash=cash, stk=stk)
        if new_v is None:
            continue
        checks = shift_checks(lg.get("mechanical_checks"), cash=cash, stk=stk)
        checks["exright_as_of"] = ex_iso
        checks["exright_note"] = (
            f"{ex_iso} 除权平移 · 现金 {cash:g} · 送转 {stk:g} · 触发价 {old_v:g}→{new_v:g}"
        )
        with conn.cursor() as cur:
            # ① 先落整份平移后的条件(含反向护栏 · 如突破腿的追高上限)+ stop_price + 平移标记
            cur.execute(
                "UPDATE trigger_ledger SET mechanical_checks = %(mc)s::jsonb, stop_price = %(sp)s "
                "WHERE trigger_id = %(id)s",
                {
                    "mc": json.dumps(checks, ensure_ascii=False, default=str),
                    "sp": shift_price(_f(lg.get("stop_price")), cash=cash, stk=stk)
                    if lg.get("stop_price") is not None
                    else None,
                    "id": lg["trigger_id"],
                },
            )
            # ② 再改触发价,走全仓唯一的同向触发线同步写法(ISSUE-0820H:value 与 all[] 里同向 price 条件必须相等)
            cur.execute(
                "UPDATE trigger_ledger SET value = %(v)s, mechanical_checks = "
                f"{tl_db.mc_trigger_price_sync_sql('v')} WHERE trigger_id = %(id)s",
                {"v": new_v, "id": lg["trigger_id"]},
            )
        lines.append(
            f"🎯 {code} #{lg['trigger_id']}({lg['armed_by']} · {lg['trigger_type']})触发价 {old_v:g} → {new_v:g}"
        )
    if legs:
        tl_db.sync_mirror(conn, code)
    return lines


def _shift_plan_falsifiers(conn: Any, ev: dict[str, Any], d: date) -> list[str]:
    """活预案 price 型证伪线(「收盘跌破 / 站上 X」)按全式平移(`#854` 同族 · 2026-10-09).

    🔴 为什么:第 4 步把腿的触发价与 `stop_price` 平移了,预案 `falsifier.value` 却还在旧坐标 ——
    除权当天收盘价机械下移,`plan_falsifier.judge_falsifier` 拿新坐标收盘比旧坐标线 ⇒ 「收盘跌破」类证伪
    可能被除权本身触发(派息越大越容易),而买入价下沿(`buy_entry_floor` = max(止损, 证伪线))也会错位。
    幂等:`falsifier.exright_as_of` = 今日 ⇒ 跳过。只动活单(`LIVE_STATUS`),终态单的证伪线是历史不改。
    """
    from src.db.trade_plans import LIVE_STATUS

    code, cash, stk = str(ev["code"]), float(ev["cash"]), float(ev["stk"])
    ex_iso = d.isoformat()
    lines: list[str] = []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT plan_id, falsifier FROM trade_plans WHERE code = %s AND status = ANY(%s) "
            "AND falsifier->>'kind' = 'price' AND COALESCE(falsifier->>'exright_as_of', '') <> %s FOR UPDATE",
            (code, list(LIVE_STATUS), ex_iso),
        )
        plans = cur.fetchall()
    for p in plans:
        f = dict(p["falsifier"] or {})
        old_v = _f(f.get("value"))
        new_v = shift_price(old_v, cash=cash, stk=stk)
        if old_v is None or new_v is None:
            continue
        f.update({"value": new_v, "exright_as_of": ex_iso, "exright_from": old_v})
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE trade_plans SET falsifier = %s::jsonb, updated_at = now() WHERE plan_id = %s",
                (json.dumps(f, ensure_ascii=False, default=str), p["plan_id"]),
            )
        lines.append(
            f"🧪 {code} 预案 {str(p['plan_id'])[:8]} 证伪线 {old_v:g} → {new_v:g}(除权平移)"
        )
    return lines


def run_exright_shift(d: date | None = None, *, write_file: bool = True) -> dict[str, Any]:
    d = d or today_cn()
    lines: list[str] = []
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_EX_TODAY, {"d": d.strftime("%Y%m%d")})
            events = [e for e in cur.fetchall() if (e["cash"] or 0) > 0 or (e["stk"] or 0) > 0]
        n_hold = n_legs = 0
        for ev in events:
            hl = _shift_holdings(conn, ev, d)
            tl = _shift_thesis(conn, ev, d)
            ll = _shift_legs(conn, ev, d)
            fl = _shift_plan_falsifiers(conn, ev, d)  # `#854` 同族:证伪线与腿同坐标
            n_hold += sum(1 for x in hl if x.startswith("📐"))
            n_legs += len(ll)
            lines += hl + tl + ll + fl
        conn.commit()
    res: dict[str, Any] = {
        "trade_date": d.isoformat(),
        "ex_events": len(events),
        "holdings_rescaled": n_hold,
        "legs_shifted": n_legs,
        "dividend_reminders": sum(1 for x in lines if x.startswith("💰")),
        "thesis_rows_shifted": sum(1 for x in lines if x.startswith("🧷")),
        "falsifiers_shifted": sum(1 for x in lines if x.startswith("🧪")),
    }
    if write_file and lines:
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUTS_DIR / f"exright_shift-{d.strftime('%Y%m%d')}.md").write_text(
            f"# 除权日机械平移 · {d.isoformat()}\n\n" + "\n".join(f"- {x}" for x in lines) + "\n",
            encoding="utf-8",
        )
    logger.info(f"exright_shift · {res}")
    return res


@scheduled_job(
    trigger="cron",
    operation="exright_shift",
    trading_day_only=True,
    hour=6,
    minute=55,
    day_of_week="mon-fri",
)
def job_exright_shift() -> dict[str, Any]:
    """交易日 06:55 · 今日除权票:持仓股数 / 成本 + 活价格腿按交易所公式机械平移(派息只出对账提醒)."""
    return run_exright_shift()


__all__ = [
    "CORPORATE_ACTION",
    "rescale_history",
    "run_exright_shift",
    "shift_checks",
    "shift_kill_conditions",
    "shift_price",
]
