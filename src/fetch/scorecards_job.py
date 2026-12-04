"""记分作业(派工单 E2 · 第一段:尺子记分卡 · 三本账各记自己的账 · 三本账读得到吗 · DEC-341).

## 管什么(都是读数 · 不当任何开关)

| 组 | 落哪 | 规则键 |
|---|---|---|
| E2-2 ③ 尺子记分卡(第一段 = 成员表里现有的五把形态尺)| `ruler_event_daily`(每次发出一行)· `ruler_scorecard_daily`(近 20 / 120 日)· `ruler_recent(form)`(事件行旁边那一句)| `score.four_scorecards` |
| E2-3 每本账各记自己的账 · 补 9 若按上限买 | `book_ledger_daily`(一天每本账一行)| `score.four_scorecards`(各本账的盈亏)· `book.three_books` |
| E2-5 三本账读不到要有机器面(台账 #1317)| 回执 `detail.books_health` · 日报记分段第一行 | `score.opportunity_ledger` |

🔴 记分卡是读数不是开关:这里的每一个数都不被任何闸、档位、仓位公式读;不设自动缩放、不设连亏兜底;样本少就印 n 少。
同一天多只票的比率按交易日聚类(`n_days`)· 某天的卡只用那天之前到期的前向收益(没到期印「未到期」不印 0)。

## 作业

`scorecards_eod` 交易日 18:05(收盘行 15:30 · 复权因子 17:00 补数班 ~17:20 之后 · 18:20 日报之前 ⇒ 日报读得到当天这一版)· 0-LLM · 回看近 `REFILL_TD` 个交易日:
尺子底账与三本账逐日重建(到期的格补上)· 记分卡按今天重算;持仓快照(浮盈 · 在持只数 · 持有天数)只在当天那一班拍,回补的旧日子沿用当时拍的。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row

from src.analytics import scorecards as sc
from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 回看几个交易日补到期的格(与机会账补算班同一个数 · 次日收最晚 D+1 落 · 多留几天给某一班失败)
REFILL_TD = 7
#: 三本账(+ 0345 之前没有账的旧指令)
BOOKS: tuple[str, ...] = ("trend", "contra", "event")
UNBOOKED = "unbooked"
BOOK_ZH: dict[str, str] = {
    "trend": "顺势账",
    "contra": "逆向账",
    "event": "事件账",
    UNBOOKED: "没记账(0345 之前的旧指令)",
}
#: 三本账读得到吗(E2-5)· 每一本一条计数 SQL(用例会把某一本换成不存在的表来钉「读不到」)
BOOK_SQL: dict[str, str] = {
    "directives": "SELECT count(*) AS n FROM desk_directives WHERE trade_date = %s",
    "passes": "SELECT count(*) AS n FROM desk_pass_ledger WHERE trade_date = %s",
    "initiative": "SELECT count(*) AS n FROM desk_initiative_answers WHERE trade_date = %s",
    "conditions": "SELECT count(*) AS n FROM desk_conditions WHERE trade_date = %s",
}
#: 机器代卖指令的任务名(与 `desk_fill.UNRULED_SELL_TASK_ID` 同一个)
UNRULED_SELL_TASK = "desk_unruled_auto_sell"
#: `ruler_recent` 进程内缓存(记分卡一晚一算 ⇒ 按「尺 · 日」缓存 · 盘中每拍事件行读它不再每次连库)
_RECENT_CACHE: dict[tuple[str, date, int], str | None] = {}


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _cn(x: datetime) -> datetime:
    from src.core.time_utils import _CN_TZ  # noqa: PLC2701

    return x.replace(tzinfo=_CN_TZ) if x.tzinfo is None else x.astimezone(_CN_TZ)


def _jd(x: Any) -> str:
    def _d(v: Any) -> Any:
        if isinstance(v, Decimal):
            return float(v)
        if isinstance(v, datetime | date):
            return v.isoformat()
        return str(v)

    return json.dumps(x, ensure_ascii=False, default=_d)


def _jm(x: Any) -> dict[str, Any]:
    """jsonb 列(字典或 JSON 串)⇒ 字典(读不出 ⇒ {})."""
    return _json(x)


def _json(x: Any) -> dict[str, Any]:
    if isinstance(x, Mapping):
        return dict(x)
    if isinstance(x, str):
        try:
            v = json.loads(x)
        except (TypeError, ValueError):
            return {}
        return v if isinstance(v, dict) else {}
    return {}


# ══ E2-5 · 三本账读得到吗 ═══════════════════════════════════════════════════════


def books_health(conn: Any, d: date) -> dict[str, dict[str, Any]]:
    """四本(指令账 · 放过账 · 主动出手答复 · 登记条件)当天各几行 · 每本各自存档点(一本读不到不连累别的)⇒
    {键: {name, n | None, error | None}} —— 读不到 = n None + 错误一句(不是 0)."""
    names = {k: name for k, name, _u in sc.BOOKS_ORDER}
    out: dict[str, dict[str, Any]] = {}
    for k, sql in BOOK_SQL.items():
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql, (d,))
                r = cur.fetchone()
            out[k] = {"name": names.get(k, k), "n": int((r or {}).get("n") or 0), "error": None}
        except Exception as e:  # noqa: BLE001 · 读不到如实记(日报第一行标红点名)
            out[k] = {
                "name": names.get(k, k),
                "n": None,
                "error": f"{type(e).__name__}: {e!s:.120}",
            }
    return out


# ══ E2-2 ③ · 尺子记分卡 ═══════════════════════════════════════════════════════


def _fire_rows(cur: Any, d: date, as_of: datetime) -> list[dict[str, Any]]:
    cols = ", ".join(c for c, _z, _s in sc.RULERS.values())
    cond = " OR ".join(f"{c} = 'yes'" for c, _z, _s in sc.RULERS.values())
    return _all(
        cur,
        f"SELECT code, line_key, tick_ts, role, buyability, {cols} FROM line_member_tick "
        f"WHERE trade_date = %s AND tick_ts <= %s AND buyability = ANY(%s) AND ({cond}) ORDER BY tick_ts, code",
        (d, as_of, list(sc.BUYABLE_STATES)),
    )


def _snap_ticks(cur: Any, d: date, as_of: datetime) -> list[datetime]:
    return [
        _cn(r["tick_ts"])
        for r in _all(
            cur,
            "SELECT DISTINCT tick_ts FROM market_snapshot_5min WHERE trade_date = %s AND tick_ts <= %s "
            "AND tick_kind = 'regular' ORDER BY tick_ts",
            (d, as_of),
        )
    ]


def _snap_px(cur: Any, d: date, code: str, at: datetime) -> dict[str, Any] | None:
    rs = _all(
        cur,
        "SELECT tick_ts, price, limit_up FROM market_snapshot_5min WHERE trade_date = %s AND code = %s AND tick_ts <= %s "
        "AND tick_ts >= %s AND price IS NOT NULL ORDER BY tick_ts DESC LIMIT 1",
        (d, code, at + timedelta(minutes=1), at - timedelta(minutes=6)),
    )
    return rs[0] if rs else None


# rule:score.four_scorecards
def build_ruler_events(conn: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """一天的尺子底账(整天替换 · 不提交):每把尺每只票第一次发出一行 · 那一拍的价 → 之后 N 拍 / 到收盘 / 次日开 / 次日收."""
    from src.fetch.opportunity_ledger import _returns
    from src.fetch.opportunity_ledger_classes import sealed_close_map

    with conn.cursor(row_factory=dict_row) as cur:
        fires = sc.first_fires(_fire_rows(cur, d, as_of))
        ticks = _snap_ticks(cur, d, as_of)
        seal = sealed_close_map(cur, d, sorted({c for _k, c in fires}), as_of) if fires else {}
        rows: list[dict[str, Any]] = []
        for (key, code), r in sorted(
            fires.items(), key=lambda kv: (kv[0][0], _cn(kv[1]["tick_ts"]), kv[0][1])
        ):
            ts = _cn(r["tick_ts"])
            s = _snap_px(cur, d, code, ts) or {}
            reseal = str(r.get("buyability") or "") == "reseal_window"
            px = _f(s.get("limit_up")) if reseal else _f(s.get("price"))
            miss: dict[str, Any] = {}
            later = [t for t in ticks if t > ts]
            after_n = None
            p_after = None
            if px is None:
                miss["price"] = "not_collected"
            if len(later) >= sc.AFTER_N_TICKS:
                sa = _snap_px(cur, d, code, later[sc.AFTER_N_TICKS - 1]) or {}
                p_after = _f(sa.get("price"))
                if p_after is not None and px:
                    after_n = round(p_after / px - 1.0, 6)
                else:
                    miss["ret_after_n"] = "not_collected"
            else:
                miss["ret_after_n"] = (
                    "not_applicable"
                    if as_of.date() > d or as_of.time() >= time(15, 0)
                    else "not_collected"
                )
                miss.setdefault("_why", {})["ret_after_n"] = (
                    f"那一拍之后不到 {sc.AFTER_N_TICKS} 拍就收盘了"
                    if miss["ret_after_n"] == "not_applicable"
                    else "not_yet"
                )
            vals, m2 = _returns(conn, code, d, px, as_of)
            miss.update(
                {k: v for k, v in m2.items() if k in ("ret_to_close", "ret_to_o1", "ret_to_c1")}
            )
            if "_why" in m2:
                miss.setdefault("_why", {}).update(
                    {
                        k: v
                        for k, v in m2["_why"].items()
                        if k in ("ret_to_close", "ret_to_o1", "ret_to_c1")
                    }
                )
            rows.append(
                {
                    "trade_date": d,
                    "ruler": key,
                    "code": code,
                    "fired_at": ts,
                    "line_key": r.get("line_key"),
                    "role": r.get("role"),
                    "buyability": r.get("buyability"),
                    "price": px,
                    "n_ticks": sc.AFTER_N_TICKS,
                    "price_after_n": p_after,
                    "ret_after_n": after_n,
                    "ret_to_close": vals.get("ret_to_close"),
                    "ret_to_o1": vals.get("ret_to_o1"),
                    "ret_to_c1": vals.get("ret_to_c1"),
                    "sealed_close": seal.get(code, (None, "none"))[0],
                    "cell_missing": miss,
                }
            )
        cur.execute("DELETE FROM ruler_event_daily WHERE trade_date = %s", (d,))
        for x in rows:
            cur.execute(
                "INSERT INTO ruler_event_daily (trade_date, ruler, code, fired_at, line_key, role, buyability, price, n_ticks, "
                "price_after_n, ret_after_n, ret_to_close, ret_to_o1, ret_to_c1, sealed_close, cell_missing) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)",
                (
                    x["trade_date"],
                    x["ruler"],
                    x["code"],
                    x["fired_at"],
                    x["line_key"],
                    x["role"],
                    x["buyability"],
                    x["price"],
                    x["n_ticks"],
                    x["price_after_n"],
                    x["ret_after_n"],
                    x["ret_to_close"],
                    x["ret_to_o1"],
                    x["ret_to_c1"],
                    x["sealed_close"],
                    _jd(x["cell_missing"]),
                ),
            )
    return {"trade_date": d.isoformat(), "events": len(rows)}


def _window_days(cur: Any, calc: date, n: int) -> list[date]:
    return sorted(
        r["trade_date"]
        for r in _all(
            cur,
            "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %s ORDER BY trade_date DESC LIMIT %s",
            (calc, n),
        )
    )


def _next_td(cur: Any, days: list[date]) -> dict[date, date | None]:
    out: dict[date, date | None] = {}
    for d0 in days:
        rs = _all(
            cur,
            "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date > %s ORDER BY trade_date LIMIT 1",
            (d0,),
        )
        out[d0] = rs[0]["trade_date"] if rs else None
    return out


def _cited_counts(cur: Any, days: list[date], key: str) -> tuple[int | None, int | None]:
    """窗内执行官用没用这把尺 ⇒ (买入五行引过几张指令, 放过账引过几行)· 读不到 ⇒ None."""
    nb = np_ = None
    try:
        with cur.connection.transaction():
            r = _all(
                cur,
                "SELECT count(DISTINCT dd.decision_id) AS n FROM desk_directives dd "
                "CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN jsonb_typeof(dd.price_trace->'cited') = 'array' "
                "THEN dd.price_trace->'cited' ELSE '[]'::jsonb END) x WHERE dd.trade_date = ANY(%s) AND x->>'key' = %s",
                (days, key),
            )
            nb = int(r[0]["n"] or 0) if r else 0
    except Exception as e:  # noqa: BLE001 · 只少「用没用」那一格
        logger.warning(f"scorecards · 指令账引用计数读不到 · {type(e).__name__}: {e!s:.120}")
    try:
        with cur.connection.transaction():
            r = _all(
                cur,
                "SELECT count(DISTINCT p.id) AS n FROM desk_pass_ledger p "
                "CROSS JOIN LATERAL jsonb_array_elements(CASE WHEN jsonb_typeof(p.readings) = 'array' "
                "THEN p.readings ELSE '[]'::jsonb END) x WHERE p.trade_date = ANY(%s) AND x->>'key' = %s",
                (days, key),
            )
            np_ = int(r[0]["n"] or 0) if r else 0
    except Exception as e:  # noqa: BLE001
        logger.warning(f"scorecards · 放过账引用计数读不到 · {type(e).__name__}: {e!s:.120}")
    return nb, np_


# rule:score.four_scorecards
def build_ruler_scorecard(conn: Any, calc: date) -> dict[str, Any]:
    """截到 calc 的尺子记分卡(整天替换 · 不提交)· 每把尺 × 两个窗 · 只用 calc 之前到期的格."""
    out_n = 0
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("DELETE FROM ruler_scorecard_daily WHERE calc_date = %s", (calc,))
        for w in sc.WINDOWS_TD:
            days = _window_days(cur, calc, w)
            if not days:
                continue
            nxt = _next_td(cur, days)
            evs = _all(
                cur,
                "SELECT trade_date, ruler, code, ret_after_n, ret_to_close, ret_to_o1, ret_to_c1 FROM ruler_event_daily "
                "WHERE trade_date = ANY(%s)",
                (days,),
            )
            for key, (_col, _zh, scene) in sc.RULERS.items():
                mine = [e for e in evs if e["ruler"] == key]
                hz: dict[str, Any] = {}
                for name, col, _label in sc.HORIZONS:
                    if name in ("o1", "c1"):
                        mat = [
                            (nd := nxt.get(e["trade_date"])) is not None and nd <= calc
                            for e in mine
                        ]
                    else:
                        mat = [e["trade_date"] <= calc for e in mine]
                    # 到期而格仍空(停牌 / 没数)不算待补:照「到期样本 n」少一个
                    hz[name] = sc.horizon_block(mine, col, mat)
                nb, np_ = _cited_counts(cur, days, key)
                cur.execute(
                    "INSERT INTO ruler_scorecard_daily (calc_date, ruler, window_td, scene, n_fired, n_days, n_codes, horizons, "
                    "n_cited_buy, n_cited_pass, window_from, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)",
                    (
                        calc,
                        key,
                        w,
                        scene,
                        len(mine),
                        len({e["trade_date"] for e in mine}),
                        len({e["code"] for e in mine}),
                        _jd(hz),
                        nb,
                        np_,
                        days[0],
                        f"窗内有底账的交易日 {len({e['trade_date'] for e in evs})} / {len(days)}(底账自迁移 0351 起才有 · 不足窗长照印)",
                    ),
                )
                out_n += 1
    _RECENT_CACHE.clear()
    return {"calc_date": calc.isoformat(), "rows": out_n}


# rule:meta.no_observation_no_backstop
# rule:meta.readings_not_verdicts
# rule:score.four_scorecards
def ruler_recent(
    form: Any,
    *,
    conn: Any | None = None,
    as_of: datetime | None = None,
    window_td: int = sc.WINDOWS_TD[0],
) -> str | None:
    """事件行 / 读数旁边那一句「这把尺最近准不准」(包 B2 留的接口 `ruler_recent(form) -> str | None`).

    `form` 认读数字典键(`stock.form_absorb`)· 成员表列名(`form_absorb`)· 事件名 / 入场类别短名(`absorb` · `breakout` ·
    `weak_to_strong` · `reseal` · `tail_confirm`)· 认不出 / 还没有记分行 / 读不到 ⇒ None(不印)。
    取截到 `as_of` 之前最近一次算的那一行(盘中读的是昨晚那一版 · 不偷看今天)。"""
    from src.core.time_utils import now_cn

    key = sc.ruler_key(form)
    if key is None:
        return None
    n = as_of or now_cn()
    day = n.date()
    ck = (key, day, int(window_td))
    if ck in _RECENT_CACHE:
        return _RECENT_CACHE[ck]

    def _read(c: Any) -> str | None:
        with c.cursor(row_factory=dict_row) as cur:
            rs = _all(
                cur,
                "SELECT ruler, window_td, n_fired, n_days, n_codes, horizons FROM ruler_scorecard_daily "
                "WHERE ruler = %s AND window_td = %s AND calc_date < %s ORDER BY calc_date DESC LIMIT 1",
                (key, int(window_td), day),
            )
            if not rs:
                return None
            # 补 1:分得开 / 分不开(对照 = 机会账核心池 · 按交易日聚类)· 分不开 ⇒ 这一句明说只作背景
            sep = _all(
                cur,
                "SELECT flag, cells FROM scorecard_cells_daily WHERE card = 'ruler_label' AND row_key = %s AND col_key = '_sep' "
                "AND window_td = %s AND calc_date < %s ORDER BY calc_date DESC LIMIT 1",
                (key, int(window_td), day),
            )
        txt = sc.recent_text(rs[0])
        if txt and sep:
            v = str((_json(sep[0].get("cells")).get("vs_core_pool") or {}).get("verdict") or "")
            txt += " · " + sc.SEPARABLE_ZH.get(v, v)
        return txt

    try:
        if conn is not None:
            txt = _read(conn)
        else:
            from src.db.pool import db_session

            with db_session() as c:
                txt = _read(c)
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 不印那一句(事件照推)
        logger.warning(f"scorecards · ruler_recent 读不到 · {type(e).__name__}: {e!s:.120}")
        return None
    _RECENT_CACHE[ck] = txt
    return txt


# ══ E2-3 · 每本账各记自己的账 ═════════════════════════════════════════════════════


def _book_of_position(cur: Any, code: str, at: datetime) -> str:
    """这只票在 at 那一刻持着的那一段仓是哪本账开的:at 之前最近一笔买入侧成交的 book_effective · 没有 / 旧指令 ⇒ unbooked."""
    from src.fetch.opportunity_ledger import BUY_ACTIONS

    rs = _all(
        cur,
        "SELECT to_jsonb(dd) ->> 'book_effective' AS book FROM desk_directives dd LEFT JOIN decisions dv "
        "ON dv.decision_id = dd.decision_id WHERE dd.code = %s AND dd.action = ANY(%s) AND dv.voided_at IS NULL "
        "AND (dd.fill_status = 'filled' OR dv.actually_executed IS TRUE) AND COALESCE(dd.filled_at, dd.created_at) <= %s "
        "ORDER BY COALESCE(dd.filled_at, dd.created_at) DESC LIMIT 1",
        (code, list(BUY_ACTIONS), at),
    )
    b = str((rs[0] if rs else {}).get("book") or "")
    return b if b in BOOKS else UNBOOKED


def _trade_days_between(cur: Any, a: date, b: date) -> int | None:
    """a 之后到 b(含)有几个交易日(当天买 ⇒ 0)."""
    rs = _all(
        cur,
        "SELECT count(*) AS n FROM trade_calendar WHERE is_trading_day AND trade_date > %s AND trade_date <= %s",
        (a, b),
    )
    return int(rs[0]["n"]) if rs else None


def _arrival_rows(cur: Any, d: date) -> list[dict[str, Any]]:
    return _all(
        cur,
        "SELECT a.arrival_id, a.code, a.leg, a.leg_kind, a.fired_at, a.fired_price, a.status, a.verdict, a.verdict_by, "
        "a.facts, a.decision_id::text AS decision_id, dd.action AS directive_action FROM desk_arrival_pending a "
        "LEFT JOIN desk_directives dd ON dd.decision_id = a.decision_id WHERE a.trade_date = %s AND a.side = 'sell' "
        "ORDER BY a.fired_at",
        (d,),
    )


def _auto_sold(cur: Any, d: date, code: str, after: datetime) -> bool:
    rs = _all(
        cur,
        "SELECT 1 FROM desk_directives WHERE trade_date = %s AND code = %s AND task_id = %s AND created_at >= %s LIMIT 1",
        (d, code, UNRULED_SELL_TASK, after),
    )
    return bool(rs)


def _empty_book() -> dict[str, Any]:
    return {
        "buys": [],
        "review": dict.fromkeys(sc.REVIEW_OUTCOMES, 0) | {"items": []},
        "stops": {"structure": {"n": 0, "items": []}, "disaster": {"n": 0, "items": []}},
        "realized_pnl": 0.0,
        "n_closed": 0,
        "closed_days": [],
    }


# rule:score.four_scorecards
# rule:lookback.append_only
def build_book_ledger(conn: Any, d: date, as_of: datetime, *, snapshot: bool) -> dict[str, Any]:
    """一天三本账各自的账(整天替换 · 不提交)· `snapshot=True` 才拍持仓快照(浮盈 · 在持只数 · 持有天数);否则沿用旧行拍的."""
    from src.fetch.opportunity_ledger import _returns
    from src.fetch.opportunity_ledger_classes import day_buys, sealed_close_map

    books: dict[str, dict[str, Any]] = {b: _empty_book() for b in (*BOOKS, UNBOOKED)}
    with conn.cursor(row_factory=dict_row) as cur:
        buys = day_buys(cur, d, as_of)
        seal = sealed_close_map(cur, d, [str(b["code"]) for b in buys], as_of)
        for b in buys:
            book = str(b.get("book_effective") or "")
            book = book if book in BOOKS else UNBOOKED
            qc = _json(b.get("quick_check"))
            facts = _json(qc.get("facts"))
            sizing = _json(facts.get("sizing"))
            pt = _json(b.get("price_trace"))
            px = _f(b.get("fill_price")) or _f(pt.get("used"))
            vals, _m = _returns(conn, str(b["code"]), d, px, as_of)
            books[book]["buys"].append(
                {
                    "decision_id": b["decision_id"],
                    "code": b["code"],
                    "action": b.get("action"),
                    "entry_class": pt.get("entry_class"),
                    "fill_price": px,
                    "shares": facts.get("shares"),
                    "cap_shares": sizing.get("max_shares"),
                    "cap_binding": sizing.get("binding"),
                    "sealed_close": seal.get(str(b["code"]), (None, "none"))[0],
                    "ret_to_close": vals.get("ret_to_close"),
                    "ret_to_c1": vals.get("ret_to_c1"),
                }
            )
        for a in _arrival_rows(cur, d):
            facts = _json(a.get("facts"))
            cat, legacy = sc.exit_category(facts, a.get("leg"), a.get("leg_kind"))
            if cat is None:
                continue
            fired = _cn(a["fired_at"])
            book = _book_of_position(cur, str(a["code"]), fired)
            item: dict[str, Any] = {
                "arrival_id": a["arrival_id"],
                "code": a["code"],
                "fired_at": fired.isoformat(),
                "price": _f(a.get("fired_price")),
                "verdict": a.get("verdict"),
                "legacy_leg": legacy,
            }
            if cat == "review_point":
                o = sc.review_outcome(
                    a.get("verdict"),
                    a.get("directive_action"),
                    _auto_sold(cur, d, str(a["code"]), fired),
                )
                item["outcome"] = o
                books[book]["review"][o] += 1
                books[book]["review"]["items"].append(item)
                continue
            vals, _m = _returns(conn, str(a["code"]), d, _f(a.get("fired_price")), as_of)
            item.update({k: vals.get(k) for k in ("ret_to_close", "ret_to_o1", "ret_to_c1")})
            k2 = "structure" if cat == "structure_stop" else "disaster"
            books[book]["stops"][k2]["n"] += 1
            books[book]["stops"][k2]["items"].append(item)
        for c in _all(
            cur,
            "SELECT code, opened_at, closed_at, realized_pnl FROM holding_cycles WHERE closed_at IS NOT NULL "
            "AND (closed_at AT TIME ZONE 'Asia/Shanghai')::date = %s AND closed_at <= %s",
            (d, as_of),
        ):
            book = _book_of_position(
                cur, str(c["code"]), _cn(c["opened_at"]) + timedelta(minutes=1)
            )
            books[book]["realized_pnl"] += float(c.get("realized_pnl") or 0.0)
            books[book]["n_closed"] += 1
            days = _trade_days_between(cur, _cn(c["opened_at"]).date(), d)
            books[book]["closed_days"].append({"code": c["code"], "days": days})
        prev = {
            str(r["book"]): r
            for r in _all(cur, "SELECT * FROM book_ledger_daily WHERE trade_date = %s", (d,))
        }
        snap: dict[str, dict[str, Any]] = {}
        if snapshot:
            for h in _all(
                cur,
                "SELECT h.code, h.quantity_shares, h.cost_price, h.current_price, h.cycle_opened_at, q.close FROM holdings h "
                "LEFT JOIN daily_quotes q ON q.code = h.code AND q.trade_date = %s "
                "WHERE h.closed_at IS NULL AND COALESCE(h.quantity_shares, 0) > 0",
                (d,),
            ):
                opened = _cn(h["cycle_opened_at"]) if h.get("cycle_opened_at") else as_of
                book = _book_of_position(cur, str(h["code"]), opened + timedelta(minutes=1))
                px = _f(h.get("close")) or _f(h.get("current_price"))
                g = snap.setdefault(
                    book, {"float_pnl": 0.0, "n_open": 0, "open": [], "px_missing": []}
                )
                g["n_open"] += 1
                if px is None or _f(h.get("cost_price")) is None:
                    g["px_missing"].append(h["code"])
                else:
                    g["float_pnl"] += (px - float(h["cost_price"])) * float(
                        h["quantity_shares"] or 0
                    )
                g["open"].append(
                    {"code": h["code"], "days": _trade_days_between(cur, opened.date(), d)}
                )
        cur.execute("DELETE FROM book_ledger_daily WHERE trade_date = %s", (d,))
        written = 0
        for book, g in books.items():
            active = (
                g["buys"]
                or g["review"]["items"]
                or g["stops"]["structure"]["n"]
                or g["stops"]["disaster"]["n"]
                or g["n_closed"]
                or book in snap
            )
            if book == UNBOOKED and not active:
                continue
            old = prev.get(book) or {}
            miss: dict[str, Any] = {}
            if snapshot:
                s = snap.get(book) or {"float_pnl": 0.0, "n_open": 0, "open": [], "px_missing": []}
                float_pnl = round(s["float_pnl"], 2)
                n_open = s["n_open"]
                open_days = s["open"]
                snap_at: datetime | None = as_of
                if s["px_missing"]:
                    miss["float_pnl"] = {"price_missing": s["px_missing"]}
            else:
                float_pnl = _f(old.get("float_pnl"))
                n_open = old.get("n_open")
                open_days = (_json(old.get("hold_days")) or {}).get("open", [])
                snap_at = old.get("snapshot_at")  # type: ignore[assignment]  # 沿用旧行拍的那一刻(可能 NULL)
                if not old:
                    miss["float_pnl"] = "not_collected"
                    miss["_why"] = {"float_pnl": "持仓快照只在当天那一班拍 · 这一天那一班没拍到"}
            all_days = [
                x["days"] for x in (*open_days, *g["closed_days"]) if x.get("days") is not None
            ]
            hd = {
                "open": open_days,
                "closed": g["closed_days"],
                **(sc.dist(all_days) if all_days else {"n": 0}),
            }
            n_known = sum(1 for x in g["buys"] if x.get("sealed_close") is not None)
            cur.execute(
                "INSERT INTO book_ledger_daily (trade_date, book, n_buys, n_buys_sealed, n_buys_seal_known, realized_pnl, n_closed, "
                "float_pnl, n_open, hold_days, review_points, stops, cap_compare, buys, snapshot_at, cell_missing) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s::jsonb)",
                (
                    d,
                    book,
                    len(g["buys"]),
                    sum(1 for x in g["buys"] if x.get("sealed_close") is True),
                    n_known,
                    round(g["realized_pnl"], 2),
                    g["n_closed"],
                    float_pnl,
                    n_open,
                    _jd(hd),
                    _jd(g["review"]),
                    _jd(g["stops"]),
                    _jd(sc.cap_compare(g["buys"])),
                    _jd(g["buys"]),
                    snap_at,
                    _jd(miss),
                ),
            )
            written += 1
    # 🔴 全盘复盘 12-03 C-3:每晚整窗重算照旧整天替换(读方不动),这一版**追加**进版本库(内容没变不追加 · 读口 rows_asof)
    from src.db.ledger_versions import append_versions, snapshot_table_rows

    append_versions(
        conn,
        "book_ledger_daily",
        d,
        [
            (str(r["book"]), r)
            for r in snapshot_table_rows(conn, "book_ledger_daily", "trade_date", d)
        ],
        source="scorecards_eod",
        ignore_keys=("built_at",),
    )
    return {"trade_date": d.isoformat(), "books": written}


# ══ 作业 ══════════════════════════════════════════════════════════════════════


def run_scorecards(
    days: list[date], *, today: date, as_of: datetime | None = None
) -> dict[str, Any]:
    """回看几天:尺子底账 + 三本账逐日重建(当天才拍持仓快照)· 记分卡按 today 重算 · 三本账读得到吗记进回执."""
    from src.core.time_utils import now_cn
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    as_of = as_of or now_cn()
    out: dict[str, Any] = {}
    ruler_partial: dict[str, Any] = {}
    with db_session() as conn:
        health = books_health(conn, today)
        for d in days:
            for name, fn in (
                ("rulers", lambda c, dd: build_ruler_events(c, dd, as_of)),
                ("books", lambda c, dd: build_book_ledger(c, dd, as_of, snapshot=dd == today)),
            ):
                try:
                    r = fn(conn, d)
                    conn.commit()
                    out[f"{d.isoformat()}:{name}"] = r
                except Exception as e:  # noqa: BLE001 · 一天一组失败不连累别的(回执报降级)
                    conn.rollback()
                    out[f"{d.isoformat()}:{name}"] = {"error": f"{type(e).__name__}: {e!s:.160}"}
                    logger.error(f"scorecards · {d} {name} · {type(e).__name__}: {e!s:.160}")
        try:
            out["scorecard"] = build_ruler_scorecard(conn, today)
            conn.commit()
        except Exception as e:  # noqa: BLE001
            conn.rollback()
            out["scorecard"] = {"error": f"{type(e).__name__}: {e!s:.160}"}
            logger.error(f"scorecards · 记分卡 · {type(e).__name__}: {e!s:.160}")
        # 🔴 全盘复盘 12-03 C-1 · 第一把尺(每笔从买到卖 · 在持每晚一行 · 只追加):今天必算;回看窗里的旧日子按
        #    (cycle_key, row_kind) 逐个核缺补缺(评审必改 3 · 原按「这一天有没有任何行」整天跳过 ⇒ 某笔了结那晚单笔算错、次日起
        #    永远补不上)· 已有 ok 行的不重算(历史永不改写)· 记分卡 ① 的「持有到出场」那一格读它 ⇒ 排在 build_cards 之前
        from src.fetch.trade_ruler import build_ruler

        for d in days:
            try:
                res = build_ruler(conn, d, only_missing=d != today)
                out[f"{d.isoformat()}:ruler"] = res
                if res.get("errors"):
                    ruler_partial[d.isoformat()] = res["errors"]
                conn.commit()
            except Exception as e:  # noqa: BLE001 · 第一把尺失败不连累记分卡(回执报降级)
                conn.rollback()
                out[f"{d.isoformat()}:ruler"] = {"error": f"{type(e).__name__}: {e!s:.160}"}
                logger.error(f"scorecards · {d} 第一把尺 · {type(e).__name__}: {e!s:.160}")
        # 第二段:记分卡 ① ② ④ · 滚动门槛并排 · 标签类尺子(各自保存点 · 一张失败只记那一张)
        from src.fetch.scorecards_cards import build_cards

        cards = build_cards(conn, today, as_of)
        conn.commit()
        for k, v in cards.items():
            out[f"card:{k}"] = v
    bad = {k: v["error"] for k, v in out.items() if isinstance(v, Mapping) and "error" in v}
    health_bad = [v["name"] for v in health.values() if v.get("n") is None]
    note_receipt(
        rows_written=sum(
            int(
                (v or {}).get("events")
                or (v or {}).get("books")
                or (v or {}).get("rows")
                or (v or {}).get("cells")
                or 0
            )
            for v in out.values()
            if isinstance(v, Mapping)
        ),
        covers_date=today if not bad else None,
        # 评审必改 3:第一把尺有笔没算成(其余笔照写)⇒ 标降级并点名 · covers_date 照记 · 次晚补算班按键重试那一笔
        degraded=bool(bad or health_bad or ruler_partial),
        source="line_member_tick · market_snapshot_5min · forward_from_price · desk_directives · desk_arrival_pending · holdings · holding_cycles · market_state_daily · line_state_ruling · object_role_ruling · stock_line_ruling · playbook_versions · playbook_row_settlement · seesaw_pairs_daily · external_link_daily · rolling_threshold_daily · stock_game_state_daily · chip_persona_daily",
        books_health=health,
        **(
            {
                "reason": {
                    **bad,
                    **({"books_unreadable": health_bad} if health_bad else {}),
                    **({"ruler_partial": ruler_partial} if ruler_partial else {}),
                }
            }
            if bad or health_bad or ruler_partial
            else {}
        ),
    )
    out["books_health"] = health
    return out


def _recent_trading_days(n: int, today: date) -> list[date]:
    from src.db.pool import db_session

    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        return sorted(
            r["trade_date"]
            for r in _all(
                cur,
                "SELECT trade_date FROM trade_calendar WHERE trade_date <= %s AND is_trading_day ORDER BY trade_date DESC LIMIT %s",
                (today, n),
            )
        )


@scheduled_job(
    trigger="cron",
    operation="scorecards_eod",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=18,
    minute=5,
)
def job_scorecards_eod() -> dict[str, Any]:
    """交易日 18:05(收盘行与复权因子之后 · 18:20 日报之前)· 尺子记分卡 + 三本账各记自己的账 · 0-LLM · 读数不是开关;
    次日格在之后几晚回补(回看近 REFILL_TD 个交易日)."""
    from src.core.time_utils import today_cn

    today = today_cn()
    return run_scorecards(_recent_trading_days(REFILL_TD, today), today=today)


# ══ 日报记分段 · 证据包「昨天的记分」页 ══════════════════════════════════════════════


def _pct(v: Any) -> str:
    return "—" if v is None else f"{float(v) * 100:+.2f}%"


def _yuan(v: Any) -> str:
    return "—" if v is None else f"{float(v):+,.0f} 元"


def ruler_lines(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """尺子记分卡几行(纯函数 · 每把尺一行 · 两个窗并排 · 执行官用没用)."""
    by: dict[str, dict[int, Mapping[str, Any]]] = {}
    for r in rows:
        by.setdefault(str(r["ruler"]), {})[int(r["window_td"])] = r
    out: list[str] = []
    for key, (_col, zh, _scene) in sc.RULERS.items():
        ws = by.get(key) or {}
        if not ws:
            out.append(f"　· {zh}:还没有记分行")
            continue
        short = ws.get(sc.WINDOWS_TD[0])
        long_ = ws.get(sc.WINDOWS_TD[1])
        txt = sc.recent_text(short) or f"近 {sc.WINDOWS_TD[0]} 日 {zh}:—"
        lw = ""
        if long_:
            hz = long_.get("horizons")
            hc = (hz if isinstance(hz, Mapping) else _json(hz)).get("close") or {}
            lw = f" ‖ 近 {sc.WINDOWS_TD[1]} 日 发出 {long_.get('n_fired', 0)} 次 · 到收盘中位 {_pct(hc.get('median'))}(n {hc.get('n', 0)})"
        used = short or long_ or {}
        cited = (
            f" · 执行官用没用:五行引 {used.get('n_cited_buy') if used.get('n_cited_buy') is not None else '读不到'} 张 · "
            f"放过账引 {used.get('n_cited_pass') if used.get('n_cited_pass') is not None else '读不到'} 行"
        )
        out.append(f"　· {txt.removesuffix(' · 读数不是闸')}{lw}{cited}")
    return out


#: 放过账没标哪本账的那一格(0353 之前的历史行 · 写口推不出)
PASS_UNMARKED = "unmarked"


# rule:score.opportunity_ledger
def passes_by_book(conn: Any, d: date) -> dict[str, Any]:
    """当天放过账按「哪本账」分(派工单 E2 收尾 · 迁移 0353)⇒ {book: {rows, codes, by_kind{explained, unexplained, blocked}}} ·
    没标的(历史行 · 推不出)归 `unmarked`;列还没有(迁移前)⇒ {'_missing': 原因}(不印成 0)."""
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            rows = _all(
                cur,
                "SELECT COALESCE(book, %s) AS b, kind, codes FROM desk_pass_ledger WHERE trade_date = %s",
                (PASS_UNMARKED, d),
            )
    except Exception as e:  # noqa: BLE001 · 列 / 表读不到 ⇒ 如实写缺
        return {
            "_missing": f"放过账读不到「哪本账」({type(e).__name__} · 迁移 0353 之前没有这一列)"
        }
    out: dict[str, Any] = {}
    for r in rows:
        g = out.setdefault(str(r["b"]), {"rows": 0, "codes": set(), "by_kind": {}})
        g["rows"] += 1
        g["codes"].update(str(c) for c in (r.get("codes") or []) if c)
        k = str(r.get("kind") or "")
        g["by_kind"][k] = g["by_kind"].get(k, 0) + 1
    return {k: {**v, "codes": len(v["codes"])} for k, v in out.items()}


def passes_line(pb: Mapping[str, Any]) -> str:
    """放过按账一行(纯函数)."""
    if pb.get("_missing"):
        return f"放过按账:{pb['_missing']} —— 不是 0"
    if not pb:
        return "放过按账:当天放过账 0 行"
    parts = []
    for k in (*BOOKS, PASS_UNMARKED):
        g = pb.get(k)
        if not g:
            continue
        kinds = " · ".join(f"{kk} {vv}" for kk, vv in sorted(g["by_kind"].items()))
        parts.append(f"{BOOK_ZH.get(k, '没标')} {g['rows']} 行 / {g['codes']} 只({kinds})")
    return "放过按账:" + " ∣ ".join(parts)


def book_lines(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """三本账几行(纯函数 · 每本账一行 + 若按上限买一行)."""
    out: list[str] = []
    for r in rows:
        b = str(r["book"])
        rv = _jm(r.get("review_points"))
        st = _jm(r.get("stops"))
        hd = _jm(r.get("hold_days"))
        known = r.get("n_buys_seal_known") or 0
        seal = f"{r.get('n_buys_sealed') or 0}/{known}" + (
            "" if known == (r.get("n_buys") or 0) else f"(判不出 {(r.get('n_buys') or 0) - known})"
        )
        rv_txt = " · ".join(
            f"{sc.REVIEW_OUTCOME_ZH[k]} {int(rv.get(k) or 0)}"
            for k in sc.REVIEW_OUTCOMES
            if rv.get(k)
        )
        s_txt = []
        for k, zh in (("structure", "结构止损"), ("disaster", "灾难止损")):
            g = st.get(k) or {}
            n = int(g.get("n") or 0)
            if n:
                after = sc.dist(x.get("ret_to_c1") for x in g.get("items") or [])
                s_txt.append(
                    f"{zh} {n} 次(触发价 → 次日收中位 {_pct(after.get('median'))} · n {after.get('n', 0)})"
                )
            else:
                s_txt.append(f"{zh} 0 次")
        out.append(
            f"　· {BOOK_ZH.get(b, b)}:买入 {r.get('n_buys', 0)} 笔 · 当天封板 {seal} · 实现 {_yuan(r.get('realized_pnl'))}(清仓 {r.get('n_closed') or 0} 段)"
            f" · 浮盈 {_yuan(r.get('float_pnl'))}(在持 {r.get('n_open') if r.get('n_open') is not None else '—'} 只)"
            f" · 持有天数中位 {hd.get('median') if hd.get('median') is not None else '—'}(n {hd.get('n', 0)})"
            f" · 复核点 {rv_txt or '0 次'} · {' · '.join(s_txt)}"
        )
        cc = _jm(r.get("cap_compare"))
        if int(cc.get("n") or 0):
            out.append(
                f"　　· 若按上限买(次日收口径):实际 {_yuan(cc.get('actual_pnl'))} · 按上限 {_yuan(cc.get('cap_pnl'))}"
                f"(上限读得到 {cc.get('n_cap_known', 0)}/{cc.get('n', 0)} 笔 · 已到期 {cc.get('n_matured', 0)} · 实际 ÷ 上限中位 "
                f"{'—' if cc.get('ratio_median') is None else f'{float(cc["ratio_median"]):.0%}'})"
            )
    return out


def rejections_line(conn: Any, d: date) -> str:
    """被拦留痕一行(主稿 §8.0 批 1「被拒的指令有留痕」· 包 A 的读口 `desk_rejections.rejections_of` 两表并一列)· 读不到 ⇒ 🔴 点名."""
    from src.db.desk_rejections import rejections_of

    try:
        with conn.transaction():
            rs = rejections_of(conn, d)
    except Exception as e:  # noqa: BLE001 · 读不到如实说(不印成 0)
        return f"🔴 被拦留痕读不到({type(e).__name__})—— 不是 0"
    by = {"quick_check": 0, "write_gate": 0}
    for r in rs:
        by[str(r.get("source") or "")] = by.get(str(r.get("source") or ""), 0) + 1
    codes = len({str(r.get("code")) for r in rs if r.get("code")})
    return f"被拦留痕:快核拒 {by.get('quick_check', 0)} 行 · 写口闸拒 {by.get('write_gate', 0)} 行({codes} 只票)"


# rule:phase.line_state
def render_digest_section(day: date) -> list[str]:
    """18:20 日报「记分与对账」段:第一行 = 第一把尺小计(全盘复盘 12-03 C-4)· 三本账读得到吗(读不到标红点名 · 不印成 0)· 机会账七类 · 在视野里没人答 ·
    尺子记分卡 · 三本账各记自己的账 · 第二段记分卡 · 板块派发确认之后 5 日超额(`board_dist_after` · 都是读数 · 不当开关)."""
    from src.db.pool import db_session
    from src.fetch.close_page_ledger import ledger_lines, ledger_summary

    lines: list[str] = ["", "**🧮 记分与对账(派工单 E2 · 读数不是开关)**"]
    try:
        with db_session() as conn:
            # 🔴 全盘复盘 12-03 C-4:第一把尺小计一行排第一(每笔从买到卖 · 并排篮子与中证1000 · 读 trade_ruler_daily)
            from src.fetch.trade_ruler import digest_line

            try:
                with conn.transaction():
                    lines.append("　📐 " + digest_line(conn, day))
            except Exception as e:  # noqa: BLE001 · 只少这一行
                lines.append(f"　🔴 第一把尺读取失败({type(e).__name__})—— 不是 0")
            health = books_health(conn, day)
            lines.append("　" + sc.books_health_line(health, who="三本账 · "))
            lines.append("　" + rejections_line(conn, day))
            try:
                lines.extend("　" + x for x in ledger_lines(ledger_summary(conn, day)))
            except Exception as e:  # noqa: BLE001 · 只少机会账几行
                conn.rollback()
                lines.append(f"　机会账:读取失败({type(e).__name__})—— 不是 0")
            with conn.cursor(row_factory=dict_row) as cur:
                calc = _all(
                    cur,
                    "SELECT max(calc_date) AS d FROM ruler_scorecard_daily WHERE calc_date <= %s",
                    (day,),
                )
                cd = (calc[0] if calc else {}).get("d")
                rows = (
                    _all(cur, "SELECT * FROM ruler_scorecard_daily WHERE calc_date = %s", (cd,))
                    if cd
                    else []
                )
                books = _all(
                    cur,
                    "SELECT * FROM book_ledger_daily WHERE trade_date = %s ORDER BY book",
                    (day,),
                )
            lines.append(
                f"　📏 尺子记分卡(截到 {cd or '—'} · 第一段 {len(sc.RULERS)} 把形态尺 · 场合 = 这一拍成立且买得到)"
                + ("" if cd == day else " · ⚠️ 今天这一版还没算(18:05 作业)")
            )
            lines.extend(ruler_lines(rows) if rows else ["　· 还没有记分行(作业没跑 / 底账还没有)"])
            lines.append(f"　📒 三本账各记自己的账({day} · 不设自动缩放 · 不设连亏兜底)")
            lines.extend(
                book_lines(books) if books else ["　· 那天还没有三本账的行(18:05 作业没跑)"]
            )
            lines.append("　· " + passes_line(passes_by_book(conn, day)))
            # 第二段:记分卡 ① ② ④ · 滚动门槛并排 · 标签尺 · 被拦按闸分组 · 「这个数取错了」· 六个数 ·
            # 板块派发确认之后 5 日(各自降级)
            from src.core.time_utils import now_cn
            from src.fetch import board_dist_after as bda
            from src.fetch import scorecards_cards as scc

            for name, fn in (
                ("记分卡 ① ② ④", lambda: scc.card_lines(conn, day)),
                ("被拦按闸分组", lambda: scc.blocked_lines(conn, day)),
                ("这个数取错了", lambda: scc.fact_dispute_lines(conn, day)),
                ("六个数", lambda: scc.six_numbers(conn, day, now_cn())),
                ("板块派发确认之后 5 日", lambda: bda.board_dist_after_lines(conn, day)),
            ):
                try:
                    lines.extend("　" + x for x in fn())
                except Exception as e:  # noqa: BLE001 · 一段读不到只少那一段
                    conn.rollback()
                    lines.append(f"　🔴 {name}读取失败({type(e).__name__})—— 不是 0")
    except Exception as e:  # noqa: BLE001 · 段降级不毁整卡(ops_digest 同款纪律)
        lines.append(f"　🔴 记分段读取失败(降级):{type(e).__name__} —— 不是全 0")
        logger.warning(f"scorecards digest 段失败 · {type(e).__name__}: {e!s:.160}")
    return lines


def render_score_page(conn: Any, d: date) -> list[str]:
    """证据包「昨天的记分」页(研判场与庭开场读 · d = 那个数据日):三本账读得到吗 · 机会账七类 · 尺子记分卡 · 三本账 ·
    其余三张记分卡第二段接(印「还没出」· 不印成 0)."""
    from src.fetch.close_page_ledger import ledger_lines, ledger_summary

    out = [f"## 🧮 昨天的记分({d} · 都是读数 · 不当开关 · 样本数照印)", ""]
    out.append("- " + sc.books_health_line(books_health(conn, d), who="三本账 · "))
    out.append("- " + rejections_line(conn, d))
    try:
        out.extend("- " + x.strip("　") for x in ledger_lines(ledger_summary(conn, d)))
    except Exception as e:  # noqa: BLE001
        conn.rollback()
        out.append(f"- 机会账读取失败({type(e).__name__})· 现查 opportunity_ledger_daily")
    with conn.cursor(row_factory=dict_row) as cur:
        rows = _all(cur, "SELECT * FROM ruler_scorecard_daily WHERE calc_date = %s", (d,))
        books = _all(
            cur, "SELECT * FROM book_ledger_daily WHERE trade_date = %s ORDER BY book", (d,)
        )
    out.append("- ③ 尺子记分卡:" + ("" if rows else f"{d} 这一版还没算(scorecards_eod 18:05)"))
    if rows:
        out.extend("  " + x.strip("　") for x in ruler_lines(rows))
    out.append("- 三本账各记自己的账:" + ("" if books else f"{d} 还没有行"))
    if books:
        out.extend("  " + x.strip("　") for x in book_lines(books))
    out.append("  · " + passes_line(passes_by_book(conn, d)))
    from src.fetch import scorecards_cards as scc

    for name, fn in (
        ("记分卡 ① ② ④", lambda: scc.card_lines(conn, d)),
        ("被拦按闸分组", lambda: scc.blocked_lines(conn, d)),
    ):
        try:
            out.extend(
                "- " + x.strip("　") if not x.startswith("　") else "  " + x.strip("　")
                for x in fn()
            )
        except Exception as e:  # noqa: BLE001 · 一段读不到只少那一段
            conn.rollback()
            out.append(f"- {name}读取失败({type(e).__name__})· 现查 scorecard_cells_daily")
    out.append("")
    return out


__all__ = [
    "BOOK_SQL",
    "BOOKS",
    "BOOK_ZH",
    "PASS_UNMARKED",
    "passes_by_book",
    "passes_line",
    "REFILL_TD",
    "book_lines",
    "books_health",
    "build_book_ledger",
    "build_ruler_events",
    "build_ruler_scorecard",
    "job_scorecards_eod",
    "render_digest_section",
    "render_score_page",
    "ruler_lines",
    "ruler_recent",
    "run_scorecards",
]
