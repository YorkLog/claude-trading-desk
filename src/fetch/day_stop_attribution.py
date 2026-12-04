"""停手线触发来源(`#991` ⓑ · 2026-10-22 · 0-LLM · 只读算 + 落一行 · 读数不是闸).

## 为什么

10-22 回放(报告 `INTRADAY-REPORT-2026-10-22.md` ⑥-9):停手线(DEC-283 K9 · 当日权益 −5% 停新开仓 · DEC-314 A-4 起也拦加仓)按全账户算,
10-22 亏损全来自两只自主仓、系统仓 0,它照样把系统新仓锁了一整天。回放结论 = **维持全账户口径**:
两只 20cm 票组合 −5% 的日子六成落在快闸日,之后「收盘买到次日收」非快闸日 −0.09%(基线 +0.19%)——
它拦掉的买入期望本来就在 0 附近。**唯一会错拦**的情形 = 市场不弱、只有持仓自己暴跌(全市场等权 ≥ +0.5% 的日子
组合 −5% 概率 0.3% · 之后买入 +0.41%)—— 太少见,靠回放数不出来,只能让它出现时机器自己报。

## 做什么

每个交易日 16:20(15:30 收盘行情 · 15:45 日终权益之后)判今天停手线有没有触发,触发了就落一行
(`intraday_analysis` · task_id=`day_stop_attribution` · 不加新表):当日权益涨跌 · 按持仓来源拆的贡献(系统仓 / 自主仓 /
其他 · 按 `v_holding_origin` 现值)· 被拦的单 · 全市场等权涨跌 · 快闸锁没锁 · `market_not_weak`。
18:20 日报印一行;`recheck_eval` 数 `market_not_weak` 的天数,≥3 ⇒【判据到复审】提请复审「这种情形改只印不拦」(用户拍)。

- 触发 = 当日有快核 `day_stop` 拒单 ∨ 日终权益 ≤ 停手线(盘中碰线又收回、没拦到单的日子不计 —— 没拦到东西就没有代价)
- 市场不弱 = 全市场等权日涨跌 ≥ 0 ∧ 快闸当天未锁
- 来源按持仓现值的来源标签归(当天清掉的仓查不到来源 ⇒ 记「其他」· 如实标)
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "day_stop_attribution"

_SQL_EQUITY = (
    "SELECT trade_date, equity::float8 AS equity, COALESCE(capital_flow, 0)::float8 AS flow, detail "
    "FROM account_equity_daily WHERE account_id = 'main' AND trade_date <= %(d)s ORDER BY trade_date DESC LIMIT 2"
)
#: 本金流与停手线同口径:上一行日期之后、到 d 为止(周末 / 假日记的流也剔 · `desk_floors.equity_baselines` · 合入评审 2026-11-05)
_SQL_FLOW_SINCE = (
    "SELECT COALESCE(sum(amount), 0)::float8 AS s FROM capital_flows WHERE account_id = 'main' "
    "AND flow_date > %(p)s AND flow_date <= %(d)s"
)
_SQL_REJECTS = (
    "SELECT count(*) AS n, min(created_at) AS first_at, array_agg(DISTINCT code) AS codes "
    "FROM desk_quick_check_rejections WHERE trade_date = %(d)s AND reasons::text LIKE '%%day_stop%%'"
)
_SQL_MARKET = """
WITH p AS (SELECT max(trade_date) AS d FROM daily_quotes WHERE trade_date < %(d)s),
     a AS (SELECT code, close * COALESCE(adj_factor, 1) AS c FROM daily_quotes WHERE trade_date = %(d)s AND close > 0),
     b AS (SELECT q.code, q.close * COALESCE(q.adj_factor, 1) AS c FROM daily_quotes q, p
           WHERE q.trade_date = p.d AND q.close > 0)
SELECT avg(a.c / b.c - 1) AS r, count(*) AS n FROM a JOIN b USING (code) WHERE abs(a.c / b.c - 1) < 0.35
"""
_SQL_GATE = "SELECT quick_gate_hit, quick_gate_at, last_loss_n FROM env_intraday_state WHERE trade_date = %(d)s"
_SQL_ORIGIN = "SELECT code, origin, system_share::float8 AS ss FROM v_holding_origin WHERE account_id = 'main'"
_SQL_CLOSE = "SELECT close::float8 AS c FROM daily_quotes WHERE code = %(c)s AND trade_date = %(d)s"


def _positions(detail: Any) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for p in detail or []:
        if isinstance(p, dict) and p.get("code"):
            try:
                out[str(p["code"])] = {
                    "shares": float(p.get("shares") or 0),
                    "price": float(p.get("price") or 0),
                }
            except (TypeError, ValueError):
                continue
    return out


def attribute(
    prev_pos: dict[str, dict[str, float]],
    today_price: dict[str, float | None],
    prev_equity: float,
    origin: dict[str, tuple[str, float]],
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """当日盈亏按来源拆(纯函数):每只 = 昨日股数 × (今收 − 昨收) ÷ 昨日权益 · 来源 owner / system / mixed 按系统份额拆 / 其他."""
    by_origin = {"system": 0.0, "owner": 0.0, "other": 0.0}
    by_code: list[dict[str, Any]] = []
    for code, p in prev_pos.items():
        px = today_price.get(code)
        if px is None or prev_equity <= 0:
            continue
        contrib = p["shares"] * (px - p["price"]) / prev_equity
        org, ss = origin.get(code, ("other", 0.0))
        if org == "owner":
            by_origin["owner"] += contrib
        elif org == "system":
            by_origin["system"] += contrib
        elif org == "mixed":
            by_origin["system"] += contrib * ss
            by_origin["owner"] += contrib * (1 - ss)
        else:
            by_origin["other"] += contrib
        by_code.append({"code": code, "origin": org, "pp": round(contrib * 100, 2)})
    by_code.sort(key=lambda x: x["pp"])
    return {k: round(v * 100, 2) for k, v in by_origin.items()}, by_code


# rule:floors.new_exposure
def compute(conn: Any, d: _dt.date) -> dict[str, Any]:
    """当日停手线触发来源(只读)· 未触发也返回(fired=False · 不落行)."""
    from src.core.quick_check import DAY_STOP_PCT
    from src.db.desk_floors import pnl_vs

    with conn.cursor(row_factory=dict_row) as cur:
        eq = cur.execute(_SQL_EQUITY, {"d": d}).fetchall()
        if not eq or eq[0]["trade_date"] != d or len(eq) < 2:
            return {
                "date": d.isoformat(),
                "fired": False,
                "note": "日终权益缺(今天或上一交易日)⇒ 判不出",
            }
        today, prev = eq[0], eq[1]
        fl = cur.execute(_SQL_FLOW_SINCE, {"p": prev["trade_date"], "d": d}).fetchone() or {}
        day_pnl = pnl_vs(prev["equity"], today["equity"], float(fl.get("s") or 0.0))
        rj = cur.execute(_SQL_REJECTS, {"d": d}).fetchone() or {}
        n_rej = int(rj.get("n") or 0)
        fired = n_rej > 0 or (day_pnl is not None and day_pnl <= DAY_STOP_PCT)
        res: dict[str, Any] = {
            "date": d.isoformat(),
            "fired": fired,
            "day_pnl_pct": round(day_pnl * 100, 2) if day_pnl is not None else None,
            "stop_pct": DAY_STOP_PCT * 100,
            "n_rejected": n_rej,
            "first_reject_at": rj["first_at"].astimezone(now_cn().tzinfo).strftime("%H:%M")
            if rj.get("first_at")
            else None,
            "rejected_codes": sorted(rj.get("codes") or []) if n_rej else [],
        }
        if not fired:
            return res
        origin = {
            str(r["code"]): (str(r["origin"]), float(r["ss"] or 0))
            for r in cur.execute(_SQL_ORIGIN).fetchall()
        }
        prev_pos = _positions(prev["detail"])
        today_pos = _positions(today["detail"])
        prices: dict[str, float | None] = {}
        for c in prev_pos:
            if c in today_pos:
                prices[c] = today_pos[c]["price"]
            else:  # 当天清掉的仓 ⇒ 用收盘价近似
                r = cur.execute(_SQL_CLOSE, {"c": c, "d": d}).fetchone()
                prices[c] = float(r["c"]) if r and r.get("c") else None
        res["by_origin_pp"], res["by_code"] = attribute(prev_pos, prices, prev["equity"], origin)
        mk = cur.execute(_SQL_MARKET, {"d": d}).fetchone() or {}
        res["market_eqw_pct"] = round(float(mk["r"]) * 100, 2) if mk.get("r") is not None else None
        g = cur.execute(_SQL_GATE, {"d": d}).fetchone() or {}
        # 🔴 DEC-303 M3 起快闸可被机器解锁(`quick_gate_hit` 收盘可能是 false)⇒「当天锁过」= 现在锁着 ∨ 有锁存时刻
        #    (解锁不清 `quick_gate_at`)· 否则「锁过又解」的日子被当成快闸未锁、算进「市场不弱而触发」(收尾审阅 C4)
        res["quick_gate_hit"] = bool(g.get("quick_gate_hit")) or g.get("quick_gate_at") is not None
        res["quick_gate_released"] = (
            not bool(g.get("quick_gate_hit")) and g.get("quick_gate_at") is not None
        )
        res["quick_gate_at"] = (
            g["quick_gate_at"].astimezone(now_cn().tzinfo).strftime("%H:%M")
            if g.get("quick_gate_at")
            else None
        )
        res["loss_n_last"] = g.get("last_loss_n")
        res["market_not_weak"] = (
            res["market_eqw_pct"] is not None
            and res["market_eqw_pct"] >= 0
            and not res["quick_gate_hit"]
        )
    return res


def run(d: _dt.date | None = None) -> dict[str, Any]:
    d = d or today_cn()
    with db_session() as conn:
        res = compute(conn, d)
    if res.get("fired"):
        from src.fetch.intel_jobs import _build_meta_layer, insert_local_fetch

        insert_local_fetch(
            date=d,
            task_id=TASK_ID,
            category="summary",
            scope="global",
            stock_codes=[str(x["code"]) for x in res.get("by_code") or []],
            data_layer={
                "source": "mcp_real",
                "fetched_at": now_cn().isoformat(),
                "table": "account_equity_daily",
            },
            analysis_layer=res,
            meta_layer=_build_meta_layer(
                reasoning="停手线今日触发 · 按持仓来源拆当日盈亏 · 并排全市场等权与快闸状态(只记不闸)",
                falsification=(
                    "日终权益 / 收盘行情 / 快闸状态任一缺 ⇒ 对应格为空不猜 · 来源按持仓现值标签归,当天清掉的仓记其他 · "
                    "本 job 永不改停手线、不拦单、不产生判断(复审由用户拍)"
                ),
                citations={
                    "account_equity_daily": 2,
                    "desk_quick_check_rejections": int(res.get("n_rejected") or 0),
                },
            ),
            data_freshness="L1",
        )
    logger.info(
        f"{TASK_ID} · {d} · fired={res.get('fired')} · {render_line(res) if res.get('fired') else res.get('note', '')}"
    )
    return res


@scheduled_job(
    trigger="cron",
    operation="day_stop_attribution",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=16,
    minute=20,
)
def job_day_stop_attribution() -> dict[str, Any]:
    """交易日 16:20 · 停手线触发来源(15:45 日终权益之后 · 18:20 日报读)."""
    return run()


def read_day(conn: Any, d: _dt.date) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        r = cur.execute(
            "SELECT analysis_layer FROM intraday_analysis WHERE task_id = %(t)s AND date = %(d)s "
            "ORDER BY created_at DESC LIMIT 1",
            {"t": TASK_ID, "d": d},
        ).fetchone()
    return dict(r["analysis_layer"]) if r and isinstance(r.get("analysis_layer"), dict) else None


def render_line(res: dict[str, Any] | None) -> str:
    """日报一行(纯函数)· 没触发 ⇒ 空串."""
    if not res or not res.get("fired"):
        return ""
    bo = res.get("by_origin_pp") or {}
    top = " · ".join(f"{x['code']} {x['pp']:+.1f}pp" for x in (res.get("by_code") or [])[:3])
    gate = (
        f"快闸 {res.get('quick_gate_at')} 锁"
        + (" · 盘中机器解锁过" if res.get("quick_gate_released") else "")
        if res.get("quick_gate_hit")
        else f"快闸未锁(收盘 {res.get('loss_n_last')} 信号)"
    )
    mk = res.get("market_eqw_pct")
    verdict = (
        "⚠️ **市场不弱而触发**(这类才是错拦 · 累计 3 次进【判据到复审】)"
        if res.get("market_not_weak")
        else "市场弱日(回放:这类日子之后买入期望约 0 · 拦得对的那类)"
    )
    rej = (
        f"拦 {res.get('n_rejected')} 单(首拒 {res.get('first_reject_at')} · {' '.join(res.get('rejected_codes') or [])})"
        if res.get("n_rejected")
        else "没拦到单"
    )
    from src.core.exec_era import AUTO_FILL_FIRST_TRADE_DAY

    # 🔴 DEC-332 ③:直接成交期起全部持仓都是系统管的仓 ⇒ 来源三栏里「自主仓 / 其他」恒 0 —— 收成一句,只按票看(不印恒零栏)
    direct_era = str(res.get("date") or "") >= AUTO_FILL_FIRST_TRADE_DAY.isoformat()
    src_txt = (
        "来源:全部持仓都算系统(DEC-332 起不再分来源)"
        if direct_era
        else f"来源:自主仓 {bo.get('owner', 0):+.1f}pp / 系统仓 {bo.get('system', 0):+.1f}pp / 其他 {bo.get('other', 0):+.1f}pp"
    )
    head = (
        f"🛑 停手线今日触发 · 当日权益 {res.get('day_pnl_pct')}%(线 {res.get('stop_pct'):.0f}%)· {rej} · "
        f"{src_txt}({top})· "
    )
    if mk is None:
        return head + f"全市场等权取不到 · {gate}"
    return head + f"全市场等权 {mk:+.2f}% · {gate} ⇒ {verdict}"


__all__ = [
    "TASK_ID",
    "attribute",
    "compute",
    "job_day_stop_attribution",
    "read_day",
    "render_line",
    "run",
]
