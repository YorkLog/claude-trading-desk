"""记分卡 ① 买法 × 买入那一刻的主线度档(全盘复盘 12-03 C-2 · 原「市场状态」列退出)· ② 机器初判对模型改写 · ④ 规律记分卡 · 滚动门槛并排(派工单 E2 第二段 · 规则 `score.four_scorecards` ·
`meta.rolling_thresholds` · `judge.machine_initial_model_final` · DEC-341 · 0-LLM).

🔴 **读数,不是开关**:这里写的任何一格都不被任何闸、档位、仓位公式读;样本少就印 n 少;每个比率带分子分母与交易日数;
记分只用 calc_date 之前到期的前向收益(没到期的格记进 `pending` · 不印 0)。纯函数在 `src/analytics/scorecards.py`。

落表 `scorecard_cells_daily`(一卡一格一行 · 两窗 20 / 120 个交易日)与 `ruling_judgement_daily`(一次改写一行)·
由 `scorecards_job.run_scorecards`(作业 `scorecards_eod` 交易日 18:05)调 `build_cards`。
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

logger = get_logger("fetch")

#: 记分卡的两窗(交易日 · 与尺子记分卡同一对)
WINDOWS: tuple[int, ...] = sc.WINDOWS_TD
#: 改判后多少分钟内的同对象买入单列(= `line_state_ruling.REJUDGED_RECENT_MIN`)
REJUDGE_BUY_MIN = 30
#: 规律卡「跷跷板方向这周变没变」对照的是几个交易日之前那一份
SEESAW_LOOKBACK_TD = 5
#: 收盘那一刻(盘中改写的「次日」= 改写之后第一个完整交易日)
_OPEN = time(9, 30)


def _cn_tz() -> Any:
    from src.core.time_utils import _CN_TZ  # noqa: PLC2701

    return _CN_TZ


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _jd(x: Any) -> str:
    def _d(v: Any) -> Any:
        if isinstance(v, Decimal):
            return float(v)
        if isinstance(v, datetime | date):
            return v.isoformat()
        return str(v)

    return json.dumps(x, ensure_ascii=False, default=_d)


def _json(x: Any) -> dict[str, Any]:
    if isinstance(x, dict):
        return x
    if isinstance(x, str) and x.strip():
        try:
            v = json.loads(x)
        except ValueError:
            return {}
        return v if isinstance(v, dict) else {}
    return {}


def _aware(t: datetime) -> datetime:
    tz = _cn_tz()
    return t.replace(tzinfo=tz) if t.tzinfo is None else t.astimezone(tz)


def _end_of(d: date) -> datetime:
    return datetime.combine(d, time(23, 59), tzinfo=_cn_tz())


def window_days(cur: Any, calc: date, n: int) -> list[date]:
    """截到 calc(含)的近 n 个交易日(升序)."""
    rs = _all(
        cur,
        "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT %s",
        (calc, n),
    )
    return sorted(r["trade_date"] for r in rs)


def next_session(cur: Any, at: datetime) -> date | None:
    """`at` 之后第一个完整交易日(那天 09:30 晚于 at)· 夜里改写 ⇒ 第二天 · 盘中改写 ⇒ 下一个交易日."""
    a = _aware(at)
    d0 = a.date() if a.time() < _OPEN else a.date() + timedelta(days=1)
    rs = _all(
        cur,
        "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date >= %s ORDER BY trade_date LIMIT 1",
        (d0,),
    )
    return rs[0]["trade_date"] if rs else None


def write_cells(cur: Any, calc: date, card: str, cells: Sequence[Mapping[str, Any]]) -> int:
    """一张卡当晚整卡替换(同 calc_date 同 card 先删后写 · 不提交)."""
    cur.execute(
        "DELETE FROM scorecard_cells_daily WHERE calc_date = %s AND card = %s", (calc, card)
    )
    for c in cells:
        cur.execute(
            "INSERT INTO scorecard_cells_daily (calc_date, card, row_key, col_key, window_td, n, n_days, cells, flag, note) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)",
            (
                calc,
                card,
                str(c["row_key"]),
                str(c.get("col_key") or "all"),
                int(c.get("window_td") or 0),
                int(c.get("n") or 0),
                int(c.get("n_days") or 0),
                _jd(c.get("cells") or {}),
                c.get("flag"),
                c.get("note"),
            ),
        )
    return len(cells)


# ══ 记分卡 ① · 买法 × 买入那一刻的主线度档(C-2)══════════════════════════════


def _bar(cur: Any, code: str, d: date) -> tuple[float | None, float | None, float | None]:
    """(前收折到当日口径, 当日最高, 当日最低)· 读不到 ⇒ None."""
    rs = _all(
        cur,
        "SELECT trade_date, high, low, close, adj_factor FROM daily_quotes WHERE code = %s AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT 2",
        (code, d),
    )
    if not rs or rs[0]["trade_date"] != d:
        return None, None, None
    hi, lo = _f(rs[0].get("high")), _f(rs[0].get("low"))
    pc = None
    if len(rs) > 1 and _f(rs[1].get("close")):
        pc = float(rs[1]["close"])
        af, paf = _f(rs[0].get("adj_factor")), _f(rs[1].get("adj_factor"))
        if af and paf:
            pc = pc * paf / af
    return pc, hi, lo


def _item(
    conn: Any, cur: Any, d: date, code: str, px: float | None, as_of: datetime, **kw: Any
) -> dict[str, Any]:
    from src.fetch.opportunity_ledger import _returns

    pc, hi, lo = _bar(cur, code, d)
    vals, _m = _returns(conn, code, d, px, as_of)
    it = {
        "trade_date": d,
        "code": code,
        "px": px,
        "gain_at_buy": None if px is None or not pc else round(px / pc - 1.0, 6),
        "range_pos": sc.range_pos(px, lo, hi),
        **kw,
    }
    for h, col in (
        ("close", "ret_to_close"),
        ("o1", "ret_to_o1"),
        ("c1", "ret_to_c1"),
        ("c3", "ret_to_c3"),
    ):
        it[h] = vals.get(col)
        it[f"{h}_matured"] = vals.get(col) is not None
    return it


def tier_at(cur: Any, d: date, at: datetime | None) -> str:
    """那一刻的主线度档(`market_mainline_degree` 当天 `at` 之前最近一拍 · 路 A)· 没有那一拍 / 表读不到 ⇒ `sc.TIER_MISSING`."""
    if at is None:
        return sc.TIER_MISSING
    try:
        rs = _all(
            cur,
            "SELECT tier FROM market_mainline_degree WHERE trade_date = %s AND kind = 'tick' AND tick_ts <= %s "
            "ORDER BY tick_ts DESC LIMIT 1",
            (d, _aware(at)),
        )
    except Exception:  # noqa: BLE001 · 表还没建 ⇒ 缺(不当「无主线」)
        cur.connection.rollback()
        return sc.TIER_MISSING
    return str(rs[0]["tier"]) if rs and rs[0].get("tier") else sc.TIER_MISSING


def _hold_of(cur: Any, decision_id: Any) -> tuple[float | None, bool]:
    """这笔买入是一个持仓周期的首笔 ⇒ 第一把尺那一笔的收益(比值 · 了结才算到期)· 加仓 / 还没算 ⇒ (None, False)."""
    if not decision_id:
        return None, False
    try:
        rs = _all(
            cur,
            "SELECT ret_pct, row_kind FROM trade_ruler_daily WHERE first_buy_decision_id = %s::uuid "
            "AND row_kind IN ('open', 'closed') AND status = 'ok' "
            "ORDER BY (row_kind = 'closed') DESC, as_of_date DESC, computed_at DESC LIMIT 1",
            (str(decision_id),),
        )
    except Exception:  # noqa: BLE001 · 第一把尺表没建 ⇒ 这一格缺
        cur.connection.rollback()
        return None, False
    if not rs or rs[0].get("ret_pct") is None:
        return None, False
    return round(float(rs[0]["ret_pct"]) / 100.0, 6), rs[0]["row_kind"] == "closed"


def entry_state_items(
    conn: Any, days: Sequence[date], as_of: datetime
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """窗口里的买入笔(行 = 入场类别)与放过 / 被拦那几只(机会账 · 同一档并排)⇒ (买入, 放过与被拦).

    🔴 全盘复盘 12-03 C-2:列 = **买入那一刻的主线度档**(`tier_at` · 原市场状态标签退出这张卡);买入笔多一格「持有到出场」
    (第一把尺那一笔 · `hold` · 了结才算到期 · 在持的进 pending)。原来的那一刻 / 当日收 / 次日开 / 次日收 / 第 3 日收照留。"""
    from src.fetch.opportunity_ledger_classes import day_buys, sealed_close_map

    buys: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []
    with conn.cursor(row_factory=dict_row) as cur:
        for d in days:
            cut = min(_end_of(d), as_of)
            bs = day_buys(cur, d, cut)
            seal = sealed_close_map(cur, d, [str(b["code"]) for b in bs], as_of)
            for b in bs:
                pt = _json(b.get("price_trace"))
                px = _f(b.get("fill_price")) or _f(pt.get("used"))
                hold, hold_done = _hold_of(cur, b.get("decision_id"))
                it = _item(
                    conn,
                    cur,
                    d,
                    str(b["code"]),
                    px,
                    as_of,
                    state=tier_at(cur, d, b.get("filled_at") or b.get("created_at")),
                    entry_class=str(pt.get("entry_class") or "unknown"),
                    decision_id=b.get("decision_id"),
                    sealed_close=seal.get(str(b["code"]), (None, "none"))[0],
                )
                it["hold"], it["hold_matured"] = hold, hold_done
                buys.append(it)
            for r in _all(
                cur,
                "SELECT code, desk_outcome, min(moment_price) AS px, bool_or(sealed_close) AS sealed_close, "
                "min(moment_ts) AS at FROM opportunity_ledger_daily WHERE trade_date = %s "
                "AND desk_outcome IN ('passed', 'blocked') GROUP BY code, desk_outcome",
                (d,),
            ):
                it = _item(
                    conn,
                    cur,
                    d,
                    str(r["code"]),
                    _f(r.get("px")),
                    as_of,
                    state=tier_at(cur, d, r.get("at")),
                    entry_class=f"_{r['desk_outcome']}",
                    sealed_close=r.get("sealed_close"),
                )
                it["hold"], it["hold_matured"] = None, False
                others.append(it)
    return buys, others


def entry_state_cells(
    items: Sequence[Mapping[str, Any]],
    calc: date,
    windows: Sequence[int],
    day_rank: Mapping[date, int],
) -> list[dict[str, Any]]:
    """纯函数:按 (入场类别, 状态, 窗) 分格 ⇒ 记分卡行(一格一行 · n = 1 也单独一格 · 不藏、不并)."""
    out: list[dict[str, Any]] = []
    for w in windows:
        inw = [x for x in items if day_rank.get(x["trade_date"], 10**6) < w]
        keys = sorted({(str(x["entry_class"]), str(x["state"])) for x in inw})
        for ec, st in keys:
            g = [x for x in inw if str(x["entry_class"]) == ec and str(x["state"]) == st]
            cell = sc.entry_state_cell(g)
            out.append(
                {
                    "row_key": ec,
                    "col_key": st,
                    "window_td": w,
                    "n": cell["n"],
                    "n_days": cell["n_days"],
                    "cells": {
                        **cell,
                        "state_zh": sc.TIER_ZH.get(st, sc.STATE_ZH.get(st, st)),
                        "col_basis": "mainline_tier_at_buy",
                        "calc_date": calc.isoformat(),
                    },
                }
            )
    return out


# rule:score.four_scorecards
def build_entry_state(conn: Any, calc: date, as_of: datetime) -> dict[str, Any]:
    with conn.cursor(row_factory=dict_row) as cur:
        days = window_days(cur, calc, max(WINDOWS))
    rank = {d: i for i, d in enumerate(reversed(days))}
    buys, others = entry_state_items(conn, days, as_of)
    cells = entry_state_cells([*buys, *others], calc, WINDOWS, rank)
    with conn.cursor() as cur:
        n = write_cells(cur, calc, "entry_state", cells)
    return {"cells": n, "buys": len(buys), "passed_blocked": len(others)}


# ══ 记分卡 ② · 机器初判对模型改写(次日各判一次对错 · 判法写死在 sc.*_METHOD)══════════════════════

_SQL_STATE_RULINGS = (
    "SELECT id, object_key, object_kind, trade_date, ruled_by, ruled_at, state, machine_state FROM line_state_ruling "
    "WHERE ruled_at >= %s AND ruled_at < %s ORDER BY id"
)
_SQL_ROLE_RULINGS = (
    "SELECT id, object_key, object_kind, code, trade_date, ruled_by, ruled_at, role, machine_role FROM object_role_ruling "
    "WHERE ruled_at >= %s AND ruled_at < %s ORDER BY id"
)
_SQL_HOME_RULINGS = (
    "SELECT id, trade_date, code, source_task, cluster_key, prev_cluster_key, prev_basis, is_none, created_at "
    "FROM stock_line_ruling WHERE created_at >= %s AND created_at < %s ORDER BY id"
)
_SQL_LAST_STATE = (
    "SELECT machine_state, member_pct_median FROM line_tick_5min WHERE trade_date = %s AND line_key = %s "
    "AND tick_kind = 'regular' ORDER BY tick_ts DESC LIMIT 1"
)


def _member_filter(kind: str) -> str:
    if kind == "cluster":
        return "cluster_key = %s"
    if kind == "board":
        return "%s = ANY(board_keys)"
    return "line_key = %s"


def _last_role(cur: Any, d: date, kind: str, key: str, code: str) -> str | None:
    rs = _all(
        cur,
        "SELECT role FROM line_member_tick WHERE trade_date = %s AND code = %s AND "
        + _member_filter(kind)
        + " ORDER BY tick_ts DESC LIMIT 1",
        (d, code, key),
    )
    return (str(rs[0].get("role") or "") or None) if rs else None


def _members_of(cur: Any, d: date, kind: str, key: str, until: datetime) -> set[str]:
    if kind == "stock":
        return {key}
    rs = _all(
        cur,
        "SELECT DISTINCT code FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s AND "
        + _member_filter(kind),
        (d, until, key),
    )
    return {str(r["code"]) for r in rs}


def buys_after(
    conn: Any,
    cur: Any,
    ruled_at: datetime,
    codes: set[str],
    *,
    object_key: str | None,
    as_of: datetime,
) -> list[dict[str, Any]]:
    """改判后 REJUDGE_BUY_MIN 分钟内、这些票的买入侧成交(成交时刻 · 价 · 到收盘 / 次日收)· 状态改判另记 B1 的
    `rejudged_recently`(派发确认被改判后 30 分钟内)。盘外的改写 ⇒ []."""
    from src.db.line_state_ruling import rejudged_recently
    from src.fetch.opportunity_ledger import _returns
    from src.fetch.opportunity_ledger_classes import day_buys

    t0 = _aware(ruled_at)
    if not codes:
        return []
    out: list[dict[str, Any]] = []
    for b in day_buys(cur, t0.date(), min(_end_of(t0.date()), as_of)):
        ft = b.get("filled_at") or b.get("created_at")
        if ft is None or str(b["code"]) not in codes:
            continue
        ft = _aware(ft)
        if not (t0 < ft <= t0 + timedelta(minutes=REJUDGE_BUY_MIN)):
            continue
        px = _f(b.get("fill_price")) or _f(_json(b.get("price_trace")).get("used"))
        vals, _m = _returns(conn, str(b["code"]), t0.date(), px, as_of)
        item: dict[str, Any] = {
            "decision_id": b.get("decision_id"),
            "code": b["code"],
            "filled_at": ft.isoformat(timespec="minutes"),
            "fill_price": px,
            "ret_to_close": vals.get("ret_to_close"),
            "ret_to_c1": vals.get("ret_to_c1"),
        }
        if object_key:
            item["rejudged_recently"] = rejudged_recently(conn, object_key, ft)
        out.append(item)
    return out


def _row(kind: str, r: Mapping[str, Any], **kw: Any) -> dict[str, Any]:
    return {"ruling_kind": kind, "ruling_id": r["id"], "trade_date": r["trade_date"], **kw}


#: 状态改写的事后裁判(C-2):改写那一刻 → 第 1 / 第 3 个完整交易日收盘 · 中证1000(日线 / 1 分钟线两套写法)
STATE_JUDGE_TD: tuple[int, ...] = (1, 3)
_BENCH_D, _BENCH_M = "000852", "000852.SH"
_CLOSE_T = time(15, 0)


def _close_day_before(cur: Any, at: datetime) -> date | None:
    """`at` 那一刻之前最近一个**已收盘**的交易日(15:00 之后 ⇒ 当天 · 之前 ⇒ 前一个交易日)."""
    a = _aware(at)
    lim = a.date() if a.time() >= _CLOSE_T else a.date() - timedelta(days=1)
    rs = _all(
        cur,
        "SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date <= %s",
        (lim,),
    )
    return rs[0]["d"] if rs else None


def _members_at_tick(cur: Any, kind: str, key: str, at: datetime) -> tuple[list[str], Any]:
    """改写那一拍(`at` 之前最近一拍 · 近 7 天内)这个对象的全部成员 ⇒ (成员, 那一拍)."""
    a = _aware(at)
    rs = _all(
        cur,
        "SELECT max(tick_ts) AS ts FROM line_member_tick WHERE trade_date BETWEEN %s AND %s AND tick_ts <= %s AND "
        + _member_filter(kind),
        (a.date() - timedelta(days=7), a.date(), a, key),
    )
    ts = rs[0]["ts"] if rs else None
    if ts is None:
        return [], None
    mem = _all(
        cur,
        "SELECT DISTINCT code FROM line_member_tick WHERE tick_ts = %s AND " + _member_filter(kind),
        (ts, key),
    )
    return sorted(str(r["code"]) for r in mem), ts


def state_after_facts(cur: Any, kind: str, key: str, at: datetime, calc: date) -> dict[str, Any]:
    """状态改写的事后事实(C-2 · 不读机器初判):成员等权从改写那一刻 → 第 1 / 3 个完整交易日收盘 − 中证1000 同窗.

    起点:成员价 = 5 分钟全市场快照 `at` 之前最近一拍(盘中改写)· 没有 ⇒ `at` 之前最近一个已收盘交易日的收盘(夜里改写);
    中证1000 = 1 分钟线 `at` 之前最近一根 · 没有 ⇒ 同一个收盘。终点没到(> calc)⇒ 那一格空。复权按 `daily_quotes.adj_factor`。"""
    mem, tick = _members_at_tick(cur, kind, key, at)
    out: dict[str, Any] = {"members_n": len(mem), "member_tick": tick.isoformat() if tick else None}
    if not mem:
        out["why"] = "改写那一拍成员表没有这个对象"
        return out
    a = _aware(at)
    j1 = next_session(cur, a)
    ends: dict[int, date | None] = {}
    if j1 is not None:
        rs = _all(
            cur,
            "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date >= %s ORDER BY trade_date LIMIT %s",
            (j1, max(STATE_JUDGE_TD)),
        )
        days = [r["trade_date"] for r in rs]
        ends = {k: (days[k - 1] if len(days) >= k else None) for k in STATE_JUDGE_TD}
    snap = {
        str(r["code"]): (_f(r.get("price")), r["trade_date"])
        for r in _all(
            cur,
            "SELECT DISTINCT ON (code) code, price, trade_date FROM market_snapshot_5min WHERE trade_date = %s "
            "AND tick_ts <= %s AND tick_kind = 'regular' AND code = ANY(%s) AND price > 0 ORDER BY code, tick_ts DESC",
            (a.date(), a, mem),
        )
    }
    c0 = _close_day_before(cur, a)
    want = [d for d in (c0, *ends.values()) if d is not None and d <= calc]
    q = {
        (str(r["code"]), r["trade_date"]): r
        for r in _all(
            cur,
            "SELECT code, trade_date, close, adj_factor, volume FROM daily_quotes WHERE code = ANY(%s) AND trade_date = ANY(%s)",
            (mem, want),
        )
    }

    def px(c: str, d: date | None) -> float | None:
        r = q.get((c, d)) if d else None
        if not r or not _f(r.get("close")) or not _f(r.get("volume")):
            return None
        return float(r["close"]) * (_f(r.get("adj_factor")) or 1.0)

    start: dict[str, float] = {}
    for c in mem:
        sp, sd = snap.get(c, (None, None))
        if sp:
            r = q.get((c, sd)) or {}
            start[c] = sp * (
                _f(r.get("adj_factor")) or _f((q.get((c, c0)) or {}).get("adj_factor")) or 1.0
            )
        elif px(c, c0) is not None:
            start[c] = px(c, c0)  # type: ignore[assignment]
    bm = _all(
        cur,
        "SELECT close FROM intraday_bars_daily WHERE code = %s AND trade_date = %s AND granularity = '1min' "
        "AND bar_time <= %s ORDER BY bar_time DESC LIMIT 1",
        (_BENCH_M, a.date(), a.time()),
    )
    bclose = {
        r["trade_date"]: _f(r.get("close"))
        for r in _all(
            cur,
            "SELECT trade_date, close FROM benchmark_quotes WHERE code = %s AND trade_date = ANY(%s)",
            (_BENCH_D, want),
        )
    }
    b0 = _f(bm[0]["close"]) if bm else bclose.get(c0) if c0 else None
    out["start_basis"] = "snapshot" if snap else "close"
    for k, ed in ends.items():
        if ed is None or ed > calc:
            out[f"d{k}"] = None
            continue
        xs = [px(c, ed) / v - 1.0 for c, v in start.items() if px(c, ed) is not None and v]  # type: ignore[operator]
        b1 = bclose.get(ed)
        if not xs or not b0 or not b1:
            out[f"d{k}"] = None
            continue
        eq = sum(xs) / len(xs) * 100.0
        bench = (b1 / b0 - 1.0) * 100.0
        out[f"d{k}"] = {
            "end": ed.isoformat(),
            "n": len(xs),
            "eq_pct": round(eq, 4),
            "bench_pct": round(bench, 4),
            "excess": round(eq - bench, 4),
        }
    return out


def _judge_state_rows(
    conn: Any, cur: Any, calc: date, as_of: datetime, lo: datetime, hi: datetime
) -> list[dict[str, Any]]:
    """🔴 全盘复盘 12-03 C-2:状态改写的裁判 = 之后的事实(对象成员等权相对中证1000 · `state_after_facts`),
    不再用次日机器初判(那是机器自己判自己)。主判 1 日 · 3 日另记 `detail.d3`。"""
    out = []
    for r in _all(cur, _SQL_STATE_RULINGS, (lo, hi)):
        kind = str(r.get("object_kind") or "reason")
        ra = _aware(r["ruled_at"])
        facts = state_after_facts(cur, kind, str(r["object_key"]), ra, calc)
        d1 = facts.get("d1") or {}
        mr, cr, act = sc.state_right_by_excess(
            r.get("state"), r.get("machine_state"), d1.get("excess")
        )
        d3 = facts.get("d3") or {}
        m3, c3, a3 = sc.state_right_by_excess(
            r.get("state"), r.get("machine_state"), d3.get("excess")
        )
        jd = date.fromisoformat(d1["end"]) if (act is not None and d1.get("end")) else None
        codes = _members_of(
            cur, ra.date(), kind, str(r["object_key"]), ra + timedelta(minutes=REJUDGE_BUY_MIN)
        )
        out.append(
            _row(
                "state",
                r,
                judged_on=jd,
                object_key=r["object_key"],
                object_kind=kind,
                code=None,
                ruled_by=r.get("ruled_by"),
                ruled_at=r["ruled_at"],
                model_value=r.get("state"),
                machine_value=r.get("machine_state"),
                actual_value=act,
                model_right=mr,
                machine_right=cr,
                method=sc.STATE_METHOD,
                detail={
                    **facts,
                    "d3_judge": {"actual": a3, "model_right": m3, "machine_right": c3},
                },
                buys_30m=buys_after(
                    conn, cur, r["ruled_at"], codes, object_key=str(r["object_key"]), as_of=as_of
                ),
            )
        )
    return out


def _judge_role_rows(
    conn: Any, cur: Any, calc: date, as_of: datetime, lo: datetime, hi: datetime
) -> list[dict[str, Any]]:
    out = []
    for r in _all(cur, _SQL_ROLE_RULINGS, (lo, hi)):
        jd = next_session(cur, r["ruled_at"])
        kind = str(r.get("object_kind") or "reason")
        act = (
            _last_role(cur, jd, kind, str(r["object_key"]), str(r["code"]))
            if jd is not None and jd <= calc
            else None
        )
        mr, cr = sc.judge_role(r.get("role"), r.get("machine_role"), act)
        out.append(
            _row(
                "role",
                r,
                judged_on=jd if act is not None else None,
                object_key=r["object_key"],
                object_kind=kind,
                code=r["code"],
                ruled_by=r.get("ruled_by"),
                ruled_at=r["ruled_at"],
                model_value=r.get("role"),
                machine_value=r.get("machine_role"),
                actual_value=act,
                model_right=mr,
                machine_right=cr,
                method=sc.ROLE_METHOD,
                detail={"next_session": str(jd) if jd else None},
                buys_30m=buys_after(
                    conn, cur, r["ruled_at"], {str(r["code"])}, object_key=None, as_of=as_of
                ),
            )
        )
    return out


def _judge_home_rows(
    conn: Any, cur: Any, calc: date, as_of: datetime, lo: datetime, hi: datetime
) -> list[dict[str, Any]]:
    out = []
    for r in _all(cur, _SQL_HOME_RULINGS, (lo, hi)):
        jd = next_session(cur, r["created_at"])
        model = None if r.get("is_none") else (r.get("cluster_key") or None)
        machine = r.get("prev_cluster_key") or None
        actual: Any = None
        mr: bool | None = None
        cr: bool | None = None
        det: dict[str, Any] = {
            "next_session": str(jd) if jd else None,
            "machine_basis": r.get("prev_basis"),
        }
        if jd is not None and jd <= calc and model and machine:
            pc, _h, _l = _bar(cur, str(r["code"]), jd)
            cl = _all(
                cur,
                "SELECT close FROM daily_quotes WHERE code = %s AND trade_date = %s",
                (r["code"], jd),
            )
            sret = (
                (float(cl[0]["close"]) / pc - 1.0) * 100.0
                if cl and _f(cl[0].get("close")) and pc
                else None
            )
            mm = _all(cur, _SQL_LAST_STATE, (jd, model))
            cm = _all(cur, _SQL_LAST_STATE, (jd, machine))
            m_ret = _f(mm[0].get("member_pct_median")) if mm else None
            c_ret = _f(cm[0].get("member_pct_median")) if cm else None
            if model == machine:
                if sret is not None and m_ret is not None:
                    actual, mr, cr = model, True, True
            else:
                who, mr, cr = sc.judge_home(sret, m_ret, c_ret)
                actual = {"model": model, "machine": machine, "tie": model}.get(str(who))
            det.update({"stock_ret": sret, "model_median": m_ret, "machine_median": c_ret})
        out.append(
            _row(
                "home",
                r,
                judged_on=jd if (mr is not None or cr is not None) else None,
                object_key=str(model or machine or "none"),
                object_kind="stock",
                code=r["code"],
                ruled_by=r.get("source_task"),
                ruled_at=r["created_at"],
                model_value=model or ("none" if r.get("is_none") else None),
                machine_value=machine,
                actual_value=actual,
                model_right=mr,
                machine_right=cr,
                method=sc.HOME_METHOD,
                detail=det,
                buys_30m=buys_after(
                    conn, cur, r["created_at"], {str(r["code"])}, object_key=None, as_of=as_of
                ),
            )
        )
    return out


_SQL_UPSERT_JUDGE = (
    "INSERT INTO ruling_judgement_daily (ruling_kind, ruling_id, trade_date, judged_on, object_key, object_kind, code, "
    "ruled_by, ruled_at, model_value, machine_value, actual_value, model_right, machine_right, method, detail, buys_30m, built_at) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, now()) "
    "ON CONFLICT (ruling_kind, ruling_id) DO UPDATE SET judged_on = EXCLUDED.judged_on, actual_value = EXCLUDED.actual_value, "
    "model_right = EXCLUDED.model_right, machine_right = EXCLUDED.machine_right, method = EXCLUDED.method, "
    "detail = EXCLUDED.detail, buys_30m = EXCLUDED.buys_30m, built_at = now()"
)


# rule:score.four_scorecards
# rule:judge.machine_initial_model_final
# rule:lookback.append_only
def judge_rulings(
    conn: Any, calc: date, as_of: datetime, *, lookback_days: int = 200
) -> list[dict[str, Any]]:
    """窗口里的每一次归属 / 状态 / 角色裁定 ⇒ 次日对错一行(落 `ruling_judgement_daily` · 整行覆盖 · 不提交)."""
    lo, hi = _end_of(calc - timedelta(days=lookback_days)), _end_of(calc)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = [
            *_judge_state_rows(conn, cur, calc, as_of, lo, hi),
            *_judge_role_rows(conn, cur, calc, as_of, lo, hi),
            *_judge_home_rows(conn, cur, calc, as_of, lo, hi),
        ]
        for x in rows:
            cur.execute(
                _SQL_UPSERT_JUDGE,
                (
                    x["ruling_kind"],
                    x["ruling_id"],
                    x["trade_date"],
                    x["judged_on"],
                    x["object_key"],
                    x["object_kind"],
                    x["code"],
                    x["ruled_by"],
                    x["ruled_at"],
                    x["model_value"],
                    x["machine_value"],
                    None if x["actual_value"] is None else str(x["actual_value"]),
                    x["model_right"],
                    x["machine_right"],
                    x["method"],
                    _jd(x["detail"]),
                    _jd(x["buys_30m"]),
                ),
            )
    # 🔴 全盘复盘 12-03 C-3:整窗重算照旧覆盖现行行(读方不动),每一版**追加**进版本库(内容没变不追加 · 读口 rows_asof)
    from src.db.ledger_versions import append_versions

    by_day: dict[date, list[tuple[str, dict[str, Any]]]] = {}
    for x in rows:
        by_day.setdefault(x["trade_date"], []).append(
            (f"{x['ruling_kind']}:{x['ruling_id']}", dict(x))
        )
    for td, items in by_day.items():
        append_versions(conn, "ruling_judgement_daily", td, items, source="judge_rulings")
    return rows


def rewrite_cells(
    judged: Sequence[Mapping[str, Any]], windows: Sequence[int], day_rank: Mapping[date, int]
) -> list[dict[str, Any]]:
    """纯函数(补 3):按 对象类别:改写种类 × 改写 / 认同 × 窗 分格 · 模型对 / 机器对各一格(判不出的不进分母)·
    改判后 30 分钟内的买入单列一格(笔数 · 到收盘 / 次日收)."""
    out: list[dict[str, Any]] = []
    for w in windows:
        inw = [x for x in judged if day_rank.get(_aware(x["ruled_at"]).date(), 10**6) < w]
        for row in sorted({f"{x['object_kind']}:{x['ruling_kind']}" for x in inw}):
            for col in ("rewrite", "agree"):
                g = [
                    {**x, "trade_date": _aware(x["ruled_at"]).date()}
                    for x in inw
                    if f"{x['object_kind']}:{x['ruling_kind']}" == row
                    and ((x.get("model_value") != x.get("machine_value")) == (col == "rewrite"))
                ]
                if not g:
                    continue
                b30 = [b for x in g for b in (x.get("buys_30m") or [])]
                out.append(
                    {
                        "row_key": row,
                        "col_key": col,
                        "window_td": w,
                        "n": len(g),
                        "n_days": len({str(x["trade_date"]) for x in g}),
                        "cells": {
                            "model": sc.rate_cell(g, "model_right"),
                            "machine": sc.rate_cell(g, "machine_right"),
                            "pending": sum(1 for x in g if x.get("judged_on") is None),
                            "buys_30m": {
                                "n": len(b30),
                                "ret_to_close": sc.dist(b.get("ret_to_close") for b in b30),
                                "ret_to_c1": sc.dist(b.get("ret_to_c1") for b in b30),
                                "codes": sorted({str(b["code"]) for b in b30}),
                            },
                        },
                    }
                )
    return out


# rule:score.four_scorecards
def build_rewrite(conn: Any, calc: date, as_of: datetime) -> dict[str, Any]:
    judged = judge_rulings(conn, calc, as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        days = window_days(cur, calc, max(WINDOWS))
        rank = {d: i for i, d in enumerate(reversed(days))}
        cells = rewrite_cells(judged, WINDOWS, rank)
        # 簇的认定只计次数(并 / 拆 / 改名 / 不认 / 增删池 · 判不出对错 · 照印次数)
        for w in WINDOWS:
            lo = days[-w] if len(days) >= w else (days[0] if days else calc)
            for r in _all(
                cur,
                "SELECT op, count(*) AS n, count(DISTINCT service_date) AS nd FROM theme_cluster_ruling_log "
                "WHERE service_date BETWEEN %s AND %s GROUP BY op ORDER BY op",
                (lo, calc),
            ):
                cells.append(
                    {
                        "row_key": "cluster:ruling_log",
                        "col_key": str(r["op"]),
                        "window_td": w,
                        "n": int(r["n"]),
                        "n_days": int(r["nd"]),
                        "cells": {"note": "簇的认定只计次数 · 判不出对错"},
                    }
                )
        n = write_cells(cur, calc, "rewrite", cells)
    return {"judged": len(judged), "cells": n}


# ══ 记分卡 ④ · 规律记分卡(路径预案命中 · 打法表行级对错 · 逐字相同占比 · 跷跷板方向 · 外盘联动 · 各条发现)═════════


def _lo(days: Sequence[date], w: int, calc: date) -> date:
    return days[-w] if len(days) >= w else (days[0] if days else calc)


def _rows_same_share(body: Any, same: Any) -> tuple[int, int]:
    from src.db.playbook import rows_of

    b = _json(body)
    rows = [k for k, (_kd, v) in rows_of(b).items() if v not in ([], {}, "", None)]
    s = same if isinstance(same, list) else []
    return len([k for k in s if k in rows]), len(rows)


# rule:playbook.path_plan
def regularity_cells(conn: Any, cur: Any, calc: date, days: Sequence[date]) -> list[dict[str, Any]]:
    from src.db.playbook import row_settlements, settled_paths

    out: list[dict[str, Any]] = []
    for w in WINDOWS:
        lo = _lo(days, w, calc)
        paths = settled_paths(conn, lo, calc)
        hits = [p for p in paths if p.get("hit") not in (None, "", "none")]
        by_hit: dict[str, int] = {}
        for p in paths:
            by_hit[str(p.get("hit"))] = by_hit.get(str(p.get("hit")), 0) + 1
        out.append(
            {
                "row_key": "path_hit",
                "window_td": w,
                "n": len(paths),
                "n_days": len({p["plan_date"] for p in paths}),
                "cells": {"hit": {"num": len(hits), "den": len(paths)}, "by_hit": by_hit},
            }
        )
        rs = row_settlements(conn, lo, calc)
        for kind in sorted({str(r.get("row_kind")) for r in rs}):
            g = [r for r in rs if str(r.get("row_kind")) == kind]
            cnt = {
                v: sum(1 for r in g if r.get("verdict") == v)
                for v in ("right", "wrong", "unknown", "not_scored")
            }
            out.append(
                {
                    "row_key": "row_settle",
                    "col_key": kind,
                    "window_td": w,
                    "n": len(g),
                    "n_days": len({r["plan_date"] for r in g}),
                    "cells": {
                        **cnt,
                        "right_rate": {"num": cnt["right"], "den": cnt["right"] + cnt["wrong"]},
                    },
                }
            )
        vs = _all(
            cur,
            "SELECT DISTINCT ON (plan_date) plan_date, body, rows_same_as_prev FROM playbook_versions "
            "WHERE plan_date BETWEEN %s AND %s ORDER BY plan_date, version DESC",
            (lo, calc),
        )
        pairs = [_rows_same_share(v.get("body"), v.get("rows_same_as_prev")) for v in vs]
        num, den = sum(a for a, _b in pairs), sum(b for _a, b in pairs)
        out.append(
            {
                "row_key": "rows_same",
                "window_td": w,
                "n": den,
                "n_days": len(vs),
                "cells": {
                    "same": {"num": num, "den": den},
                    "by_day": sc.dist(a / b for a, b in pairs if b),
                    "note": "每天最后一版与前一天最后一版逐字相同的行 ÷ 非空行(去读数比 · 打法表 same_rows)",
                },
            }
        )
    return out


def seesaw_cell(cur: Any, calc: date, days: Sequence[date]) -> dict[str, Any]:
    """跷跷板对这周变没变:最近一份对 SEESAW_LOOKBACK_TD 个交易日之前那一份(同一对 · 方向 opposite / together)."""
    now = _all(
        cur, "SELECT max(trade_date) AS d FROM seesaw_pairs_daily WHERE trade_date <= %s", (calc,)
    )
    d1 = (now[0] if now else {}).get("d")
    then_day = days[-SEESAW_LOOKBACK_TD - 1] if len(days) > SEESAW_LOOKBACK_TD else None
    old = (
        _all(
            cur,
            "SELECT max(trade_date) AS d FROM seesaw_pairs_daily WHERE trade_date <= %s",
            (then_day,),
        )
        if then_day
        else []
    )
    d0 = (old[0] if old else {}).get("d")
    a = {
        (r["a_key"], r["b_key"]): r
        for r in (
            _all(cur, "SELECT * FROM seesaw_pairs_daily WHERE trade_date = %s", (d1,)) if d1 else []
        )
    }
    b = {
        (r["a_key"], r["b_key"]): r
        for r in (
            _all(cur, "SELECT * FROM seesaw_pairs_daily WHERE trade_date = %s", (d0,)) if d0 else []
        )
    }
    both = [k for k in a if k in b]
    changed = [k for k in both if a[k].get("direction") != b[k].get("direction")]
    sign_gap = [
        k
        for k in a
        if _f(a[k].get("corr20")) is not None
        and _f(a[k].get("corr120")) is not None
        and (float(a[k]["corr20"]) >= 0) != (float(a[k]["corr120"]) >= 0)
    ]
    return {
        "row_key": "seesaw_dir",
        "window_td": SEESAW_LOOKBACK_TD,
        "n": len(a),
        "n_days": len({x for x in (d1, d0) if x}),
        "cells": {
            "now": str(d1) if d1 else None,
            "then": str(d0) if d0 else None,
            "changed": {"num": len(changed), "den": len(both)},
            "short_long_sign_differ": {"num": len(sign_gap), "den": len(a)},
            "changed_pairs": [
                f"{a[k].get('a_name') or k[0]} ↔ {a[k].get('b_name') or k[1]}" for k in changed
            ][:10],
        },
    }


def external_cell(cur: Any, calc: date, days: Sequence[date]) -> dict[str, Any]:
    """外盘映射的联动:最近一份联动表里强联动(|超额开盘缺口相关| ≥ LINK_STRONG_CORR)有几对 · 一周前强的还剩几对 · 短窗长窗同号占比."""
    from src.fetch.external_map import LINK_STRONG_CORR

    def _strong(d: Any) -> dict[tuple[str, str], dict[str, Any]]:
        if not d:
            return {}
        return {
            (str(r["ext_key"]), str(r["board_code"])): r
            for r in _all(cur, "SELECT * FROM external_link_daily WHERE calc_date = %s", (d,))
            if _f(r.get("gap_corr20")) is not None
            and abs(float(r["gap_corr20"])) >= LINK_STRONG_CORR
        }

    n1 = _all(
        cur, "SELECT max(calc_date) AS d FROM external_link_daily WHERE calc_date <= %s", (calc,)
    )
    d1 = (n1[0] if n1 else {}).get("d")
    then_day = days[-SEESAW_LOOKBACK_TD - 1] if len(days) > SEESAW_LOOKBACK_TD else None
    n0 = (
        _all(
            cur,
            "SELECT max(calc_date) AS d FROM external_link_daily WHERE calc_date <= %s",
            (then_day,),
        )
        if then_day
        else []
    )
    d0 = (n0[0] if n0 else {}).get("d")
    s1, s0 = _strong(d1), _strong(d0)
    same_sign = [
        k
        for k, r in s1.items()
        if _f(r.get("gap_corr120")) is not None
        and (float(r["gap_corr20"]) >= 0) == (float(r["gap_corr120"]) >= 0)
    ]
    return {
        "row_key": "external_link",
        "window_td": SEESAW_LOOKBACK_TD,
        "n": len(s1),
        "n_days": len({x for x in (d1, d0) if x}),
        "cells": {
            "now": str(d1) if d1 else None,
            "then": str(d0) if d0 else None,
            "strong_now": len(s1),
            "still_strong": {"num": len([k for k in s0 if k in s1]), "den": len(s0)},
            "short_long_same_sign": {"num": len(same_sign), "den": len(s1)},
            "n20_median": sc.dist(r.get("n20") for r in s1.values()).get("median"),
        },
    }


def discovery_values(cur: Any, calc: date) -> dict[str, tuple[list[float], int, int]]:
    """各条发现自采用日以来的实际(值 · 样本 · 交易日数)· 期望见 `sc.DISCOVERIES`."""
    since = date.fromisoformat(sc.DISCOVERY_ADOPTED_ON)
    out: dict[str, tuple[list[float], int, int]] = {}
    buys = _all(
        cur,
        "SELECT trade_date, b FROM book_ledger_daily, jsonb_array_elements(buys) AS b WHERE trade_date BETWEEN %s AND %s",
        (since, calc),
    )
    for k in ("panic_index_etf", "line_basket_etf"):
        g = [
            (r["trade_date"], _f(r["b"].get("ret_to_c1")))
            for r in buys
            if (r["b"] or {}).get("entry_class") == k
        ]
        vals = [v for _d, v in g if v is not None]
        out[k] = (vals, len(g), len({d for d, v in g if v is not None}))
    sealed = _all(
        cur,
        "SELECT trade_date, ret_to_o1 FROM opportunity_ledger_daily WHERE trade_date BETWEEN %s AND %s "
        "AND sealed_close IS TRUE AND ret_to_o1 IS NOT NULL",
        (since, calc),
    )
    out["sealed_next_open"] = (
        sc.day_means(sealed, "ret_to_o1"),
        len(sealed),
        len({r["trade_date"] for r in sealed}),
    )
    core = _all(
        cur,
        "SELECT trade_date, avg(CASE WHEN sealed_close THEN 1.0 ELSE 0.0 END) AS share, count(*) AS n "
        "FROM opportunity_ledger_daily WHERE trade_date BETWEEN %s AND %s AND role = 'core' AND sealed_close IS NOT NULL "
        "GROUP BY trade_date",
        (since, calc),
    )
    out["core_not_sealing"] = (
        [float(r["share"]) for r in core],
        sum(int(r["n"]) for r in core),
        len(core),
    )
    ab = _all(
        cur,
        "SELECT trade_date, ret_to_close FROM ruler_event_daily WHERE ruler = 'stock.form_absorb' "
        "AND trade_date BETWEEN %s AND %s AND ret_to_close IS NOT NULL",
        (since, calc),
    )
    out["absorb_close"] = (
        sc.day_means(ab, "ret_to_close"),
        len(ab),
        len({r["trade_date"] for r in ab}),
    )
    return out


def discovery_cells(
    vals: Mapping[str, tuple[list[float], int, int]], calc: date
) -> list[dict[str, Any]]:
    """纯函数(补 5):每条发现一行 · 实际对期望 · 效果消失时 flag = effect_gone(只是读数)."""
    out = []
    for k, (zh, kind, expect) in sc.DISCOVERIES.items():
        v, n, nd = vals.get(k, ([], 0, 0))
        flag = sc.discovery_flag(kind, v, nd)
        out.append(
            {
                "row_key": f"discovery:{k}",
                "window_td": 0,
                "n": n,
                "n_days": nd,
                "flag": flag,
                "cells": {
                    "name": zh,
                    "expect": expect,
                    "kind": kind,
                    "since": sc.DISCOVERY_ADOPTED_ON,
                    "observed": sc.dist(v),
                    "calc_date": calc.isoformat(),
                },
            }
        )
    return out


# rule:score.four_scorecards
def build_regularity(conn: Any, calc: date) -> dict[str, Any]:
    with conn.cursor(row_factory=dict_row) as cur:
        days = window_days(cur, calc, max(WINDOWS))
        cells = regularity_cells(conn, cur, calc, days)
        cells.append(seesaw_cell(cur, calc, days))
        cells.append(external_cell(cur, calc, days))
        cells.extend(discovery_cells(discovery_values(cur, calc), calc))
        n = write_cells(cur, calc, "regularity", cells)
    return {"cells": n}


# ══ 滚动门槛并排(E2-4 第 2 条 · 补 4)══════════════════════════════════════════════

#: 按时刻分桶的键夜里并排印哪一桶(亏钱闸 = 收盘那一桶 · 早盘高度 = 10:00)
SHOWN_BUCKET: dict[str, str] = {"line_state.height_reach_share": "10:00"}


# rule:meta.rolling_thresholds
def build_rolling(conn: Any, calc: date) -> dict[str, Any]:
    from src.analytics import rolling_thresholds as rt

    cells = []
    for key in sorted(rt.REGISTRY):
        spec = rt.REGISTRY[key]
        b = SHOWN_BUCKET.get(key, rt.CLOSE_BUCKET) if spec.bucket else ""
        s = rt.side_by_side(conn, key, calc, bucket=b)
        cells.append(
            {
                "row_key": key,
                "col_key": b or "all",
                "window_td": spec.short_td or rt.SHORT_TD,
                "n": int(s.get("n_short") or 0),
                "n_days": 0,
                "flag": "big_gap" if s.get("big_gap") else None,
                "cells": {**s, "reading": spec.reading, "side": spec.side},
            }
        )
    with conn.cursor() as cur:
        n = write_cells(cur, calc, "rolling", cells)
    return {"cells": n, "big_gap": [c["row_key"] for c in cells if c.get("flag")]}


# ══ 标签类尺子(补 2 · 补 1:分得开 / 分不开)═══════════════════════════════════════

#: 标签尺取样的票:当天涨幅 ≥ 它(%)的票(画像 / 筹码类尺子的场合 · 与 RULER_COVERAGE 同一句)
LABEL_UNIVERSE_MIN_PCT = 5.0


def _next_day_rets(cur: Any, d: date, nd: date, codes: Sequence[str]) -> dict[str, float]:
    if not codes:
        return {}
    rs = _all(
        cur,
        "SELECT a.code, b.close / NULLIF(a.close, 0) * COALESCE(b.adj_factor / NULLIF(a.adj_factor, 0), 1) - 1 AS r "
        "FROM daily_quotes a JOIN daily_quotes b ON b.code = a.code AND b.trade_date = %s "
        "WHERE a.trade_date = %s AND a.code = ANY(%s)",
        (nd, d, list(codes)),
    )
    return {str(r["code"]): float(r["r"]) for r in rs if _f(r.get("r")) is not None}


def label_events(cur: Any, d: date, nd: date) -> list[dict[str, Any]]:
    """一天的标签尺样本 [{ruler, value, code, trade_date, ret_c1}](次日收 · 前复权比)."""
    out: list[dict[str, Any]] = []
    up = _all(
        cur,
        "SELECT a.code FROM daily_quotes a JOIN daily_quotes p ON p.code = a.code AND p.trade_date = "
        "(SELECT max(trade_date) FROM trade_calendar WHERE is_trading_day AND trade_date < %s) "
        "WHERE a.trade_date = %s AND a.close / NULLIF(p.close, 0) * COALESCE(a.adj_factor / NULLIF(p.adj_factor, 0), 1) - 1 >= %s",
        (d, d, LABEL_UNIVERSE_MIN_PCT / 100.0),
    )
    uni = [str(r["code"]) for r in up]
    last = _all(
        cur,
        "SELECT DISTINCT ON (code) code, role FROM line_member_tick m WHERE trade_date = %s AND EXISTS ("
        "SELECT 1 FROM line_tick_5min l WHERE l.trade_date = m.trade_date AND l.line_key = m.line_key AND l.object_kind = 'reason') "
        "ORDER BY code, tick_ts DESC",
        (d,),
    )
    codes = sorted(set(uni) | {str(r["code"]) for r in last})
    rets = _next_day_rets(cur, d, nd, codes)

    def _add(ruler: str, value: Any, code: str) -> None:
        if value is None or code not in rets:
            return
        out.append(
            {
                "ruler": ruler,
                "value": str(value),
                "code": code,
                "trade_date": d,
                "ret_c1": rets[code],
            }
        )

    for r in last:
        _add("stock.role", r.get("role") or None, str(r["code"]))
    if uni:
        for r in _all(
            cur,
            "SELECT code, label FROM chip_persona_daily WHERE trade_date = %s AND code = ANY(%s)",
            (d, uni),
        ):
            _add("stock.persona_label", r.get("label") or None, str(r["code"]))
        gs = _all(
            cur,
            "SELECT code, px_vs_strong_cost_pct, overhead_chip_pct_5, retail_absorb_pctile_60d, quant_participation "
            "FROM stock_game_state_daily WHERE trade_date = %s AND code = ANY(%s)",
            (d, uni),
        )
        for col, ruler in (
            ("overhead_chip_pct_5", "stock.overhead_chip"),
            ("quant_participation", "stock.quant_participation"),
        ):
            xs = sorted(float(g[col]) for g in gs if _f(g.get(col)) is not None)
            med = xs[len(xs) // 2] if xs else None
            for g in gs:
                v = _f(g.get(col))
                _add(
                    ruler,
                    None if v is None or med is None else ("high" if v >= med else "low"),
                    str(g["code"]),
                )
        for g in gs:
            v = _f(g.get("px_vs_strong_cost_pct"))
            _add(
                "stock.px_vs_strong_cost",
                None if v is None else ("above" if v >= 0 else "below"),
                str(g["code"]),
            )
            p = _f(g.get("retail_absorb_pctile_60d"))
            _add(
                "stock.retail_absorb",
                None if p is None else ("high" if p >= 0.5 else "low"),
                str(g["code"]),
            )
    lines = _all(
        cur,
        "SELECT DISTINCT ON (line_key) line_key, leader_code, machine_state FROM line_tick_5min "
        "WHERE trade_date = %s AND tick_kind = 'regular' AND object_kind = 'reason' ORDER BY line_key, tick_ts DESC",
        (d,),
    )
    nxt = {
        str(r["line_key"]): _f(r.get("member_pct_median"))
        for r in _all(
            cur,
            "SELECT DISTINCT ON (line_key) line_key, member_pct_median FROM line_tick_5min "
            "WHERE trade_date = %s AND tick_kind = 'regular' AND object_kind = 'reason' ORDER BY line_key, tick_ts DESC",
            (nd,),
        )
    }
    roles = {str(r["code"]): r.get("role") for r in last}
    for ln in lines:
        v = nxt.get(str(ln["line_key"]))
        if ln.get("machine_state") and v is not None:
            out.append(
                {
                    "ruler": "line.machine_state",
                    "value": str(ln["machine_state"]),
                    "code": str(ln["line_key"]),
                    "trade_date": d,
                    "ret_c1": v / 100.0,
                }
            )
        lc = str(ln.get("leader_code") or "")
        if lc:
            _add("line.leader", "leader", lc)
    for c, ro in roles.items():
        if ro == "front" and c not in {str(x.get("leader_code") or "") for x in lines}:
            _add("line.leader", "other_front", c)
    return out


# rule:meta.no_observation_no_backstop
# rule:meta.readings_not_verdicts
def label_cells(
    events: Sequence[Mapping[str, Any]], windows: Sequence[int], day_rank: Mapping[date, int]
) -> list[dict[str, Any]]:
    """纯函数:尺 × 标签值 × 窗 · 次日收分布 · 与同尺其余标签按交易日聚类比(分得开 / 分不开 · flag)."""
    out = []
    for w in windows:
        inw = [e for e in events if day_rank.get(e["trade_date"], 10**6) < w]
        for ruler in sorted({e["ruler"] for e in inw}):
            g = [e for e in inw if e["ruler"] == ruler]
            for v in sorted({e["value"] for e in g}):
                a = [e for e in g if e["value"] == v]
                b = [e for e in g if e["value"] != v]
                sep = sc.separable(sc.day_means(a, "ret_c1"), sc.day_means(b, "ret_c1"))
                out.append(
                    {
                        "row_key": ruler,
                        "col_key": v,
                        "window_td": w,
                        "n": len(a),
                        "n_days": len({e["trade_date"] for e in a}),
                        "flag": None if sep["verdict"] == "separable" else "not_separable",
                        "cells": {"ret_c1": sc.dist(e["ret_c1"] for e in a), "vs_rest": sep},
                    }
                )
    return out


# rule:meta.no_observation_no_backstop
# rule:meta.readings_not_verdicts
def form_separable_cells(cur: Any, days: Sequence[date], calc: date) -> list[dict[str, Any]]:
    """补 1:五把形态尺发出 vs 同场合的对照(机会账核心池那几只当天的次日收)· 按交易日聚类比 ⇒ 分得开 / 分不开."""
    out = []
    for w in WINDOWS:
        lo = _lo(days, w, calc)
        ctrl = _all(
            cur,
            "SELECT trade_date, ret_to_c1 FROM opportunity_ledger_daily WHERE trade_date BETWEEN %s AND %s "
            "AND source_class = 'core_pool' AND ret_to_c1 IS NOT NULL",
            (lo, calc),
        )
        cm = sc.day_means(ctrl, "ret_to_c1")
        for ruler in sc.RULERS:
            ev = _all(
                cur,
                "SELECT trade_date, ret_to_c1 FROM ruler_event_daily WHERE ruler = %s AND trade_date BETWEEN %s AND %s "
                "AND ret_to_c1 IS NOT NULL",
                (ruler, lo, calc),
            )
            sep = sc.separable(sc.day_means(ev, "ret_to_c1"), cm)
            out.append(
                {
                    "row_key": ruler,
                    "col_key": "_sep",
                    "window_td": w,
                    "n": len(ev),
                    "n_days": len({r["trade_date"] for r in ev}),
                    "flag": None if sep["verdict"] == "separable" else "not_separable",
                    "cells": {"vs_core_pool": sep, "control_n": len(ctrl)},
                }
            )
    return out


# rule:score.four_scorecards
def build_ruler_labels(conn: Any, calc: date) -> dict[str, Any]:
    with conn.cursor(row_factory=dict_row) as cur:
        days = window_days(cur, calc, max(WINDOWS) + 1)
        rank = {d: i for i, d in enumerate(reversed(days[:-1]))}
        events: list[dict[str, Any]] = []
        for d, nd in zip(days, days[1:], strict=False):
            events.extend(label_events(cur, d, nd))
        cells = label_cells(events, WINDOWS, rank)
        cells.extend(form_separable_cells(cur, days[1:], calc))
        n = write_cells(cur, calc, "ruler_label", cells)
    return {"cells": n, "events": len(events)}


def label_recent(
    conn: Any, ruler: str, value: str, as_of: date, *, window_td: int = 20
) -> str | None:
    """补 2 读口:对象卡上画像 · 筹码 · 角色 · 龙头 · 状态初判旁边那一句「这把尺最近准不准」(包 F 印 · 读不到 ⇒ None)."""
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            rs = _all(
                cur,
                "SELECT calc_date, n, n_days, cells, flag FROM scorecard_cells_daily WHERE card = 'ruler_label' "
                "AND row_key = %s AND col_key = %s AND window_td = %s AND calc_date < %s ORDER BY calc_date DESC LIMIT 1",
                (ruler, value, window_td, as_of),
            )
    except Exception:  # noqa: BLE001 · 只是读数旁的一句 · 读不到不印
        return None
    if not rs:
        return None
    r = rs[0]
    c = _json(r.get("cells"))
    p50 = (c.get("ret_c1") or {}).get("median")
    sep = sc.SEPARABLE_ZH.get(str((c.get("vs_rest") or {}).get("verdict")), "")
    p = "—" if p50 is None else f"{float(p50) * 100:+.2f}%"
    return f"近 {window_td} 日这个标签 {r['n']} 次({r['n_days']} 天)· 次日收中位 {p} · {sep}"


# ══ 一晚全算 ══════════════════════════════════════════════════════════════════════


# rule:score.four_scorecards
def build_cards(conn: Any, calc: date, as_of: datetime) -> dict[str, Any]:
    """记分卡 ① ② ④ · 滚动门槛并排 · 标签类尺子 —— 各自保存点(一张失败不连累别的 · 回执如实记)· 不提交."""
    out: dict[str, Any] = {}
    for name, fn in (
        ("entry_state", lambda: build_entry_state(conn, calc, as_of)),
        ("rewrite", lambda: build_rewrite(conn, calc, as_of)),
        ("regularity", lambda: build_regularity(conn, calc)),
        ("rolling", lambda: build_rolling(conn, calc)),
        ("ruler_label", lambda: build_ruler_labels(conn, calc)),
    ):
        try:
            with conn.transaction():
                out[name] = fn()
        except Exception as e:  # noqa: BLE001 · 一张卡失败不连累别的(回执报降级)
            out[name] = {"error": f"{type(e).__name__}: {e!s:.160}"}
            logger.error(f"scorecards_cards · {calc} {name} · {type(e).__name__}: {e!s:.160}")
    return out


# ══ 日报 / 「昨天的记分」页的行(读落好的表 · 读不到如实说 · 不印成 0)══════════════════════════════


def _pct(v: Any) -> str:
    x = _f(v)
    return "—" if x is None else f"{x * 100:+.2f}%"


def _n(v: Any, nd: int = 2) -> str:
    """读数印法:None ⇒ 「—」(不印 None · 不印 0)."""
    x = _f(v)
    return "—" if x is None else f"{round(x, nd):g}"


def _rate(c: Mapping[str, Any] | None) -> str:
    c = c or {}
    num, den = c.get("num", c.get("right")), c.get("den", c.get("judged"))
    if not den:
        return f"{num or 0}/0"
    return f"{num}/{den}({float(num) / float(den) * 100:.0f}%)"


def _cells(cur: Any, d: date, card: str) -> tuple[date | None, list[dict[str, Any]]]:
    r = _all(
        cur,
        "SELECT max(calc_date) AS d FROM scorecard_cells_daily WHERE card = %s AND calc_date <= %s",
        (card, d),
    )
    cd = (r[0] if r else {}).get("d")
    if not cd:
        return None, []
    return cd, _all(
        cur,
        "SELECT * FROM scorecard_cells_daily WHERE card = %s AND calc_date = %s ORDER BY row_key, col_key, window_td",
        (card, cd),
    )


# rule:score.four_scorecards
def card_lines(conn: Any, d: date) -> list[str]:
    """记分卡 ① ② ④ · 滚动门槛 · 标签尺 · 打法表行级对错(每张一小段 · 近 20 日那一窗 · 样本数照印)."""
    from src.analytics import rolling_thresholds as rt

    out: list[str] = []
    with conn.cursor(row_factory=dict_row) as cur:
        cd, rows = _cells(cur, d, "entry_state")
        out.append(
            f"① 买法 × 买入那一刻的主线度档(截到 {cd or '—'} · 近 20 日 · 一格一行 · n=1 照列 · 持有到出场 = 第一把尺)"
        )
        es = [r for r in rows if r["window_td"] == 20]
        for r in es or []:
            c = _json(r["cells"])
            out.append(
                f"　· {r['row_key']} × {c.get('state_zh') or r['col_key']}:{r['n']} 笔 / {r['n_days']} 天 · "
                f"持有到出场中位 {_pct((c.get('hold') or {}).get('median'))}(在持 / 未算 {(c.get('pending') or {}).get('hold', 0)})· "
                f"次日收中位 {_pct((c.get('c1') or {}).get('median'))}(未到期 {(c.get('pending') or {}).get('c1', 0)})· "
                f"读数:封板 {_rate(c.get('sealed'))} · 买时已涨中位 {_pct((c.get('gain_at_buy') or {}).get('median'))} · "
                f"区间位置中位 {_n((c.get('range_pos') or {}).get('median'))}"
            )
        if not es:
            out.append("　· 还没有格(18:05 作业没跑 / 窗口里没有买入)")
        cd, rows = _cells(cur, d, "rewrite")
        out.append(f"② 机器初判对模型改写(截到 {cd or '—'} · 近 20 日 · 次日判 · 判不出的不进分母)")
        rw = [r for r in rows if r["window_td"] == 20]
        for r in rw:
            c = _json(r["cells"])
            if r["row_key"] == "cluster:ruling_log":
                out.append(f"　· 簇的认定 {r['col_key']}:{r['n']} 次(只计次数)")
                continue
            b30 = c.get("buys_30m") or {}
            out.append(
                f"　· {r['row_key']} · {'改写' if r['col_key'] == 'rewrite' else '认同'} {r['n']} 次:模型对 {_rate(c.get('model'))} · "
                f"机器对 {_rate(c.get('machine'))} · 未到期 {c.get('pending', 0)}"
                + (
                    f" · 改判后 30 分钟内买入 {b30.get('n')} 笔 次日收中位 {_pct((b30.get('ret_to_c1') or {}).get('median'))}"
                    if b30.get("n")
                    else ""
                )
            )
        if not rw:
            out.append("　· 还没有改写记录(裁定表空 / 作业没跑)")
        cd, rows = _cells(cur, d, "regularity")
        out.append(f"④ 规律记分卡(截到 {cd or '—'})")
        for r in rows:
            c = _json(r["cells"])
            k = r["row_key"]
            if r["window_td"] not in (0, 20, SEESAW_LOOKBACK_TD):
                continue
            if k == "path_hit":
                out.append(f"　· 路径预案命中:{_rate(c.get('hit'))}(近 20 日 {r['n']} 版)")
            elif k == "row_settle":
                out.append(
                    f"　· 打法表 {r['col_key']} 行:对 {c.get('right', 0)} · 错 {c.get('wrong', 0)} · 判不出 {c.get('unknown', 0)} · 不记分 {c.get('not_scored', 0)}"
                )
            elif k == "rows_same":
                out.append(
                    f"　· 打法表与前一天逐字相同的行:{_rate(c.get('same'))}({r['n_days']} 天)"
                )
            elif k == "seesaw_dir":
                out.append(
                    f"　· 跷跷板对方向这周变了:{_rate(c.get('changed'))}({c.get('then') or '—'} → {c.get('now') or '—'})· 短窗长窗异号 {_rate(c.get('short_long_sign_differ'))}"
                )
            elif k == "external_link":
                out.append(
                    f"　· 外盘强联动 {c.get('strong_now')} 对 · 一周前强的还强 {_rate(c.get('still_strong'))} · 短长窗同号 {_rate(c.get('short_long_same_sign'))}"
                )
            elif k.startswith("discovery:"):
                obs = c.get("observed") or {}
                out.append(
                    f"　· 发现「{c.get('name')}」自 {c.get('since')}:{r['n']} 个样本 / {r['n_days']} 天 · 均值 {_n(obs.get('mean'), 4)} · 期望 {c.get('expect')}"
                    + (" · ⚠️ 效果消失(只是读数)" if r.get("flag") == "effect_gone" else "")
                )
        cd, rows = _cells(cur, d, "rolling")
        out.append(
            f"🎚️ 滚动门槛并排(截到 {cd or '—'} · 现值 · 分位 · 短窗长窗差 · 原写死值 · 上次变动)"
        )
        for r in rows:
            c = _json(r["cells"])
            if c.get("value") is None:
                out.append(f"　· {r['row_key']}:还没有滚动行 ⇒ 用原写死值 {c.get('orig')}")
                continue
            lc = c.get("last_change") or {}
            out.append(
                f"　· {r['row_key']}{'@' + r['col_key'] if r['col_key'] not in ('all', '') else ''}:现值 {c['value']:.4g}({c.get('basis')} · 分位 {c.get('pctile')})"
                f" · 原写死值 {c.get('orig')}(现在落在 {c.get('orig_pctile')} 分位)· 短 {c.get('short')} / 长 {c.get('long')}"
                + (
                    f" · 上次变动 {lc.get('on')} {lc.get('from')}→{lc.get('to')}"
                    if lc
                    else " · 没变过"
                )
                + (" · ⚠️ 与原写死值差得远" if r.get("flag") == "big_gap" else "")
            )
        if not rows:
            out.append(f"　· 还没有并排行(登记 {len(rt.REGISTRY)} 个键)")
        cd, rows = _cells(cur, d, "ruler_label")
        ns = [r for r in rows if r["window_td"] == 20 and r.get("flag") == "not_separable"]
        out.append(
            f"📐 标签类尺子 · 形态尺分得开吗(截到 {cd or '—'} · 近 20 日):{len([r for r in rows if r['window_td'] == 20])} 格 · 分不开 {len(ns)} 格(只作背景)"
        )
    return out


def unexplained_line(conn: Any, d: date, as_of: datetime) -> str:
    """补 7:收盘一页「未解释」那一格(包 B2 的必答台账 · 读不到 ⇒「未建」)."""
    try:
        from src.fetch.attention_budget import wake_ledger

        with conn.transaction():
            rows = wake_ledger(conn, d, as_of)
    except Exception as e:  # noqa: BLE001 · B2 的读口没并入 / 表没建 ⇒ 未建(不印成 0)
        return f"未解释:未建(必答台账读不到 · {type(e).__name__})"
    by: dict[str, int] = {}
    for r in rows:
        by[str(r.get("status"))] = by.get(str(r.get("status")), 0) + 1
    return (
        f"必答 {len(rows)} 条:已答 {by.get('answered', 0)} · 未解释 {by.get('unexplained', 0)} · "
        f"交下一场 {by.get('handover', 0)} · 还没到期 {by.get('pending', 0)}"
    )


def fact_dispute_lines(conn: Any, d: date) -> list[str]:
    """包 D 留的:「这个数取错了」登记进日报(只登记、不改数)."""
    from src.db.fact_disputes import of_day

    try:
        with conn.transaction():
            rows = of_day(conn, d)
    except Exception as e:  # noqa: BLE001 · 读不到如实说
        return [f"🔴 「这个数取错了」登记读不到({type(e).__name__})—— 不是 0"]
    out = [f"🧾 「这个数取错了」登记 {len(rows)} 条(只登记、不改数 · 主会话核)"]
    for r in rows[:12]:
        o = r.get("object") or {}
        out.append(
            f"　· {o.get('kind')}:{o.get('key')} · {r.get('reading_key')}:机器 {r.get('machine_value')} · 模型 {r.get('model_value')}"
            f" · {r.get('task_id')} · 出处 {str(r.get('source') or '')[:60]}"
        )
    return out


#: 红旗闸(写口闸 18 · `redflag.hard_no_bet`)回执里的判定结果 ⇒ 分组子键(按回执原文认 · 顺序即优先级)
REDFLAG_RECEIPT_KINDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("unreadable", ("读不到", "读失败")),
    ("hard_flag", ("hard_flag", "走不掉类硬旗", "硬旗命中")),
    ("no_rows_for_code", ("no_rows_for_code", "当日批无")),
    ("data_stale", ("data_stale", "过期")),
    ("hard_no_data", ("hard_no_data", "缺位")),
)


def is_redflag_gate(key: str) -> bool:
    k = str(key or "")
    return k in ("redflag.hard_no_bet", "gate_18") or "redflag" in k or "red_flag" in k


def redflag_kind(text: str) -> str:
    """红旗闸回执原文 ⇒ 当时的判定结果(纯函数 · 认不出 ⇒ other)."""
    t = str(text or "")
    for kind, words in REDFLAG_RECEIPT_KINDS:
        if any(w in t for w in words):
            return kind
    return "other"


# rule:score.opportunity_ledger
def blocked_by_gate(conn: Any, d: date) -> dict[str, dict[str, Any]]:
    """被拦三路(快核拒表 · 写口闸拒表 · 放过账 kind='blocked')按闸的键分组 ⇒ {键: {n, codes, sources, ret_to_close, ret_to_c1}}·
    红旗那一组按拦下那一刻 `redflag_verdict` 的结果再分(写口闸 18 的回执原文:走不掉类硬旗 / 当日批无该票 / 批次过期 / 硬旗缺数 / 红旗表读不到)——
    不拿今天的红旗表现判过去的拦(退市 / ST 按当时简称判 · 主会话 11-27 改成按当前简称现判之后的拦,回执里就是新判法的结果)。之后表现取机会账「被拦」那几行."""
    from src.db.desk_rejections import rejections_of

    items: list[tuple[str, str, str, str]] = []
    with conn.transaction():
        for r in rejections_of(conn, d):
            raw = r.get("reasons")
            rs: list[Any] = raw if isinstance(raw, list) else []
            key = str((rs[0] or {}).get("key") if rs else r.get("gate_key") or "unknown")
            text = " ".join(str((x or {}).get("msg") or "") for x in rs) or str(
                r.get("receipt") or ""
            )
            items.append((key, str(r.get("code") or ""), str(r.get("source")), text))
    with conn.cursor(row_factory=dict_row) as cur:
        for r in _all(
            cur,
            "SELECT codes, blocked_by FROM desk_pass_ledger WHERE trade_date = %s AND kind = 'blocked'",
            (d,),
        ):
            for c in r.get("codes") or []:
                items.append((str(r.get("blocked_by") or "unknown"), str(c), "pass_blocked", ""))
        perf = {
            str(r["code"]): r
            for r in _all(
                cur,
                "SELECT DISTINCT ON (code) code, ret_to_close, ret_to_c1 FROM opportunity_ledger_daily "
                "WHERE trade_date = %s ORDER BY code, (desk_outcome = 'blocked') DESC",
                (d,),
            )
        }
    out: dict[str, dict[str, Any]] = {}
    for key, code, src, text in items:
        k = f"{key}:{redflag_kind(text)}" if is_redflag_gate(key) else key
        g = out.setdefault(k, {"n": 0, "codes": set(), "sources": {}, "c0": [], "c1": []})
        g["n"] += 1
        g["sources"][src] = g["sources"].get(src, 0) + 1
        if code and code not in g["codes"]:
            g["codes"].add(code)
            p = perf.get(code) or {}
            g["c0"].append(p.get("ret_to_close"))
            g["c1"].append(p.get("ret_to_c1"))
    return {
        k: {
            "n": g["n"],
            "codes": sorted(g["codes"]),
            "sources": g["sources"],
            "ret_to_close": sc.dist(g["c0"]),
            "ret_to_c1": sc.dist(g["c1"]),
        }
        for k, g in out.items()
    }


def blocked_lines(conn: Any, d: date) -> list[str]:
    try:
        g = blocked_by_gate(conn, d)
    except Exception as e:  # noqa: BLE001 · 读不到如实说
        return [f"🔴 被拦买点按闸分组读不到({type(e).__name__})—— 不是 0"]
    out = [
        f"🚧 被拦买点的之后表现(按闸的键 · 三路:快核 · 写口闸 · 放过账 blocked · {sum(x['n'] for x in g.values())} 条)"
    ]
    for k, x in sorted(g.items(), key=lambda kv: -kv[1]["n"]):
        out.append(
            f"　· {k}:{x['n']} 条 / {len(x['codes'])} 只({' · '.join(f'{s} {n}' for s, n in x['sources'].items())})· "
            f"到收盘中位 {_pct(x['ret_to_close'].get('median'))} · 次日收中位 {_pct(x['ret_to_c1'].get('median'))}"
        )
    return out


# ══ 补 8 · 日报六个数(各有出处 · 读不到如实说)═════════════════════════════════════


def _median(xs: Sequence[float]) -> float | None:
    v = sorted(float(x) for x in xs if x is not None)
    if not v:
        return None
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2


def home_changes(cur: Any, d: date) -> dict[str, Any]:
    """① 归属变动次数:服务这一天的归属裁定里,目标与机器原归属不同的几次(`stock_line_ruling.service_date = d`)."""
    r = _all(
        cur,
        "SELECT count(*) AS n, count(*) FILTER (WHERE cluster_key IS DISTINCT FROM prev_cluster_key OR is_none) AS changed "
        "FROM stock_line_ruling WHERE service_date = %s",
        (d,),
    )
    x = r[0] if r else {}
    return {"n": int(x.get("n") or 0), "changed": int(x.get("changed") or 0)}


def strength_recognized(conn: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """② 板块强度榜前列从走强到被认出的分钟数:对象第一次进强度榜那一拍 → 第一条关于它的必答推出 / 答复(包 B2 必答台账)."""
    from src.fetch.attention_budget import wake_ledger
    from src.fetch.line_facts import strength_board

    with conn.cursor(row_factory=dict_row) as cur:
        ticks = [
            r["tick_ts"]
            for r in _all(
                cur,
                "SELECT DISTINCT tick_ts FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' AND tick_ts <= %s "
                "ORDER BY tick_ts",
                (d, as_of),
            )
        ]
    first: dict[str, datetime] = {}
    for t in ticks:
        with conn.transaction():
            for row in strength_board(conn, _aware(t)).get("rows") or []:
                first.setdefault(str(row.get("object_key")), _aware(t))
    with conn.transaction():
        wl = wake_ledger(conn, d, as_of)
    pushed: dict[str, datetime] = {}
    answered: dict[str, datetime] = {}
    for w in wl:
        obj = w.get("object") if isinstance(w.get("object"), dict) else {}
        for k in {str(w.get("line_key") or ""), str((obj or {}).get("key") or "")} - {""}:
            if w.get("pushed_at"):
                p = _aware(w["pushed_at"])
                pushed[k] = min(pushed.get(k, p), p)
            if w.get("answered_at"):
                a = _aware(w["answered_at"])
                answered[k] = min(answered.get(k, a), a)
    to_push = [
        (pushed[k] - t).total_seconds() / 60
        for k, t in first.items()
        if k in pushed and pushed[k] >= t
    ]
    to_ans = [
        (answered[k] - t).total_seconds() / 60
        for k, t in first.items()
        if k in answered and answered[k] >= t
    ]
    return {
        "objects": len(first),
        "pushed": len(to_push),
        "answered": len(to_ans),
        "min_to_push_median": _median(to_push),
        "min_to_answer_median": _median(to_ans),
        "never_pushed": sorted(k for k in first if k not in pushed)[:8],
    }


def mcap_match(cur: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """③ 买入的市值段与当天涨停池是否相配:买入票的总市值中位 vs 当天涨停池(`limit_list_daily`)的四分位 · 落在池子 p25~p75 的笔数."""
    from src.fetch.opportunity_ledger_classes import day_buys

    codes = [str(b["code"]) for b in day_buys(cur, d, as_of)]
    mc = {
        str(r["code"]): float(r["mcap_yi"])
        for r in _all(
            cur,
            "SELECT code, mcap_yi FROM daily_quotes WHERE trade_date = %s AND code = ANY(%s)",
            (d, codes),
        )
        if _f(r.get("mcap_yi")) is not None
    }
    pool = sorted(
        float(r["mcap_yi"])
        for r in _all(
            cur,
            "SELECT q.mcap_yi FROM limit_list_daily l JOIN daily_quotes q ON q.code = l.code AND q.trade_date = l.trade_date "
            "WHERE l.trade_date = %s AND q.mcap_yi IS NOT NULL",
            (d,),
        )
    )
    p25 = pool[len(pool) // 4] if pool else None
    p75 = pool[(3 * len(pool)) // 4] if pool else None
    inside = [
        c for c in codes if c in mc and p25 is not None and p75 is not None and p25 <= mc[c] <= p75
    ]
    return {
        "buys": len(codes),
        "buy_mcap_median": _median(list(mc.values())),
        "pool_n": len(pool),
        "pool_p25": p25,
        "pool_median": _median(pool),
        "pool_p75": p75,
        "inside": {"num": len(inside), "den": len([c for c in codes if c in mc])},
    }


def exposure_vs_cap(cur: Any, d: date) -> dict[str, Any]:
    """④ 实际仓位 ÷ 档位上限:收盘市值 ÷(收盘市值 + 现金)对作战计划生效档的上限(持仓表只有现值 ⇒ 只在当天算)."""
    from src.analytics.env_gear import gear_cap

    hs = _all(
        cur,
        "SELECT h.code, h.quantity_shares, COALESCE(q.close, h.current_price) AS px FROM holdings h "
        "LEFT JOIN daily_quotes q ON q.code = h.code AND q.trade_date = %s "
        "WHERE h.account_id = 'main' AND h.closed_at IS NULL AND COALESCE(h.quantity_shares, 0) > 0",
        (d,),
    )
    mv = sum(
        float(h["quantity_shares"] or 0) * float(h["px"]) for h in hs if _f(h.get("px")) is not None
    )
    cash = _all(cur, "SELECT cash FROM accounts WHERE account_id = 'main'", ())
    c = _f((cash[0] if cash else {}).get("cash"))
    bp = _all(
        cur,
        "SELECT gear, gear_effective, machine_gear FROM battle_plan_daily WHERE plan_date = %s",
        (d,),
    )
    g = (bp[0] if bp else {}) or {}
    gear = g.get("gear_effective") or g.get("gear") or g.get("machine_gear")
    cap = gear_cap(str(gear) if gear else None)
    expo = None if c is None or (mv + c) <= 0 else mv / (mv + c)
    return {
        "exposure": expo,
        "gear": gear,
        "cap_pct": cap,
        "ratio": None
        if expo is None or not cap
        else expo / (float(cap) / 100.0 if cap > 1 else float(cap)),
        "n_holdings": len(hs),
    }


def adds_count(cur: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """⑤ 加仓次数(买入侧成交里 action ∈ add / add_50 / add_100)."""
    from src.fetch.opportunity_ledger_classes import day_buys

    bs = day_buys(cur, d, as_of)
    adds = [b for b in bs if str(b.get("action")) in ("add", "add_50", "add_100")]
    return {"adds": len(adds), "buys": len(bs), "codes": sorted({str(b["code"]) for b in adds})}


def catalyst_to_watch(conn: Any, cur: Any, d: date) -> dict[str, Any]:
    """⑥ 催化指向的票开盘后多久进盯盘面(`catalyst_disposals.of_day` 的票 → `desk_watch_names` 当天第一次出现 · 开盘前就在 = 0)."""
    from src.db.catalyst_disposals import of_day

    with conn.transaction():
        disp = of_day(conn, d)
    codes = sorted({str(c) for x in disp for c in (x.get("codes") or [])})
    first = {
        str(r["code"]): _aware(r["t"])
        for r in _all(
            cur,
            "SELECT code, min(created_at) AS t FROM desk_watch_names WHERE trade_date = %s AND code = ANY(%s) GROUP BY code",
            (d, codes),
        )
    }
    op = datetime.combine(d, _OPEN, tzinfo=_cn_tz())
    mins = [max(0.0, (t - op).total_seconds() / 60) for t in first.values()]
    return {
        "codes": len(codes),
        "entered": len(first),
        "minutes_median": _median(mins),
        "never": [c for c in codes if c not in first][:8],
    }


# rule:score.four_scorecards
def six_numbers(conn: Any, d: date, as_of: datetime) -> list[str]:
    """补 8 · 日报六个数各一行(每个数一个函数 · 一个读不到只少那一行并如实说)."""
    from src.core.time_utils import today_cn

    out = ["🔢 每天对的六个数"]

    def _try(name: str, fn: Any) -> dict[str, Any] | None:
        try:
            with conn.transaction():
                return fn()
        except Exception as e:  # noqa: BLE001 · 一个数读不到只少那一行
            out.append(f"　· {name}:读不到({type(e).__name__})—— 不是 0")
            return None

    with conn.cursor(row_factory=dict_row) as cur:
        x = _try("归属变动次数", lambda: home_changes(cur, d))
        if x is not None:
            out.append(f"　· 归属变动:服务今天的归属裁定 {x['n']} 条 · 改了归属 {x['changed']} 条")
        try:
            y = strength_recognized(conn, d, as_of)
            out.append(
                f"　· 强度榜前列从走强到被认出:{y['objects']} 个对象进过榜 · 推出必答 {y['pushed']} 个(中位 {_n(y['min_to_push_median'], 1)} 分钟)"
                f" · 执行官答了 {y['answered']} 个(中位 {_n(y['min_to_answer_median'], 1)} 分钟)"
                + (f" · 没推过:{'、'.join(y['never_pushed'])}" if y["never_pushed"] else "")
            )
        except Exception as e:  # noqa: BLE001 · B2 必答台账没并入 ⇒ 未建
            out.append(
                f"　· 强度榜前列从走强到被认出:未建(必答台账 / 强度榜读不到 · {type(e).__name__})"
            )
        m = _try("市值段相配", lambda: mcap_match(cur, d, as_of))
        if m is not None:
            out.append(
                f"　· 买入的市值段:{m['buys']} 笔 · 中位 {_n(m['buy_mcap_median'], 1)} 亿 vs 涨停池 {m['pool_n']} 只 "
                f"p25 {_n(m['pool_p25'], 1)} / 中位 {_n(m['pool_median'], 1)} / p75 {_n(m['pool_p75'], 1)} 亿 · 落在池子中段 {_rate(m['inside'])}"
            )
        if d == today_cn():
            ex = _try("实际仓位 ÷ 档位上限", lambda: exposure_vs_cap(cur, d))
            if ex is not None:
                out.append(
                    f"　· 实际仓位 ÷ 档位上限:{_pct(ex['exposure']).lstrip('+')} ÷ {_pct(ex['cap_pct']).lstrip('+')}({ex['gear']})= "
                    f"{'—' if ex['ratio'] is None else round(ex['ratio'], 2)}"
                )
        else:
            out.append("　· 实际仓位 ÷ 档位上限:历史日不重算(持仓表只有现值)")
        a = _try("加仓次数", lambda: adds_count(cur, d, as_of))
        if a is not None:
            out.append(f"　· 加仓:{a['adds']} 次(买入侧共 {a['buys']} 笔)")
        c = _try("催化进盯盘面", lambda: catalyst_to_watch(conn, cur, d))
        if c is not None:
            out.append(
                f"　· 催化指向的票进盯盘面:{c['codes']} 只里 {c['entered']} 只进了 · 开盘后中位 {_n(c['minutes_median'], 1)} 分钟"
                + (f" · 没进:{'、'.join(c['never'])}" if c["never"] else "")
            )
    return out


# ══ 读口:`query_scorecards`(账本读口服务 · 只读 · 派工单 E2 收尾)══════════════════════════════

#: 读口的块 ⇒ 一句人话(工具说明照抄这一份)
SCORE_BLOCKS: dict[str, str] = {
    # 🔴 全盘复盘 12-03 C-1:第一把尺排第一(每笔从买到卖按实际成交价 · 并排篮子与中证1000 · 三种分组小计)
    "ruler": "第一把尺:每笔(持仓周期)从买到卖按实际成交价赚了多少(未扣费)· 篮子同窗 · 中证1000 同窗 · 右尾捕获 · 卖后 5 日 · 按三本账 / 主线度档 / 入场类别小计(trade_ruler_daily)",
    "rulers": "五把形态尺(承接 · 突破 · 弱转强 · 回封 · 尾盘确认)近 N 日发出几次与之后表现 · 执行官用没用(ruler_scorecard_daily)",
    "books": "三本账各自的账(买入笔数 · 当天封板 · 实现 / 浮盈 · 持有天数 · 复核点裁了什么 · 两种止损之后走势 · 若按上限买)+ 放过按账分(book_ledger_daily · desk_pass_ledger.book)",
    "entry_state": "记分卡 ① 买法 × 买入那一刻的主线度档(行 = 入场类别 · 列 = 那一拍主线度 wide / rotating / none / unknown / missing · 格里多「持有到出场」= 第一把尺 · _passed / _blocked 并排)",
    "rewrite": "记分卡 ② 机器初判对模型改写(次日对错 · 按对象类别 × 改写种类 · 改判后 30 分钟内买入单列)+ 逐次判定行",
    "regularity": "记分卡 ④ 规律(路径预案命中 · 打法表行级对错 · 逐字相同占比 · 跷跷板方向 · 外盘联动 · 各条发现自采用以来实际对预期)",
    "rolling": "滚动门槛并排(现值 · 分位 · 原写死值所在分位 · 短长窗差 · 上次变动)",
    "ruler_label": "标签类尺子(画像 · 筹码 · 角色 · 龙头 · 线状态初判)与形态尺分得开 / 分不开",
}
_CARD_OF: dict[str, str] = {
    k: k for k in ("entry_state", "rewrite", "regularity", "rolling", "ruler_label")
}


def _latest_calc(
    cur: Any, table: str, col: str, d: date, extra: str = "", params: tuple[Any, ...] = ()
) -> Any:
    rs = _all(cur, f"SELECT max({col}) AS d FROM {table} WHERE {col} <= %s {extra}", (d, *params))  # noqa: S608 · 表名列名来自本模块常量
    return (rs[0] if rs else {}).get("d")


def _read_block(
    conn: Any, cur: Any, block: str, d: date, window_td: int, code: str | None
) -> dict[str, Any]:
    if block == "rulers":
        cd = _latest_calc(cur, "ruler_scorecard_daily", "calc_date", d)
        if not cd:
            return {
                "calc_date": None,
                "rows": [],
                "missing": "还没有尺子记分卡(scorecards_eod 18:05 没跑 / 底账还没有)",
            }
        rows = _all(
            cur,
            "SELECT * FROM ruler_scorecard_daily WHERE calc_date = %s AND window_td = %s ORDER BY ruler",
            (cd, window_td),
        )
        return {"calc_date": cd, "rows": rows}
    if block == "books":
        from src.fetch.scorecards_job import passes_by_book

        # 🔴 全盘复盘 12-03 C-4(#1392 ②):与其余六块一样回退到 d 之前最近一版(非交易日 / 当晚还没跑 ⇒ 上一交易日那一版),
        #    不再把「那天不是交易日」报成「18:05 没跑」
        cd = _latest_calc(cur, "book_ledger_daily", "trade_date", d)
        rows = (
            _all(cur, "SELECT * FROM book_ledger_daily WHERE trade_date = %s ORDER BY book", (cd,))
            if cd
            else []
        )
        if code:
            for r in rows:
                r["buys"] = [b for b in (r.get("buys") or []) if str(b.get("code")) == code]
        out: dict[str, Any] = {
            "calc_date": cd,
            "rows": rows,
            "passes_by_book": passes_by_book(conn, cd or d),
        }
        if not rows:
            out["missing"] = "还没有三本账的行(scorecards_eod 18:05 没跑 / 纪元起还没有记账)"
        return out
    if block == "ruler":
        from src.fetch import trade_ruler as tr

        rows = tr.latest_rows(conn, as_of=d)
        if code:
            rows = [r for r in rows if str(r.get("code")) == code]
        return {
            "calc_date": max((r["as_of_date"] for r in rows), default=None),
            "rows": rows,
            "subtotals": {by: tr.subtotals(rows, by) for by in tr.GROUP_BYS},
            **({} if rows else {"missing": "第一把尺还没有行(纪元起没有持仓周期 / 18:05 没跑)"}),
        }
    card = _CARD_OF[block]
    cd = _latest_calc(cur, "scorecard_cells_daily", "calc_date", d, "AND card = %s", (card,))
    if not cd:
        return {
            "calc_date": None,
            "rows": [],
            "missing": f"还没有这张卡({card} · scorecards_eod 18:05 没跑 / 窗口里没有样本)",
        }
    rows = _all(
        cur,
        "SELECT row_key, col_key, window_td, n, n_days, cells, flag, note FROM scorecard_cells_daily "
        "WHERE calc_date = %s AND card = %s ORDER BY row_key, col_key, window_td",
        (cd, card),
    )
    if block != "rolling":
        rows = [r for r in rows if int(r["window_td"]) in (int(window_td), 0, SEESAW_LOOKBACK_TD)]
    out = {"calc_date": cd, "rows": rows}
    if block == "rewrite":
        lo = _end_of(d - timedelta(days=max(1, int(window_td)) * 2))
        sql = (
            "SELECT ruling_kind, ruling_id, trade_date, judged_on, object_kind, object_key, code, ruled_by, ruled_at, "
            "model_value, machine_value, actual_value, model_right, machine_right, method, buys_30m FROM ruling_judgement_daily "
            "WHERE ruled_at > %s AND ruled_at <= %s"
        )
        params: tuple[Any, ...] = (lo, _end_of(d))
        if code:
            sql += " AND code = %s"
            params = (*params, code)
        out["judgements"] = _all(cur, sql + " ORDER BY ruled_at DESC LIMIT 120", params)
    return out


# rule:score.four_scorecards
def read_scorecards(
    conn: Any, d: date, *, block: str | None = None, window_td: int = 20, code: str | None = None
) -> dict[str, Any]:
    """`query_scorecards` 的实现(只读)⇒ {trade_date, window_td, note, blocks{块: {calc_date, rows, missing?, …}}} ·
    一块读不到只那一块写 `missing`(不印成 0 · 不连累别的块)."""
    want = [block] if block else list(SCORE_BLOCKS)
    out: dict[str, Any] = {
        "trade_date": d,
        "window_td": int(window_td),
        "code": code,
        "note": "记分读数 · 只是读数不是开关(不被任何闸 / 档位 / 仓位读)· 样本数照印 · 没到期的格不是 0",
        "blocks": {},
    }
    for b in want:
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                out["blocks"][b] = _read_block(conn, cur, b, d, int(window_td), code)
        except Exception as e:  # noqa: BLE001 · 一块读不到只那一块写缺
            out["blocks"][b] = {
                "calc_date": None,
                "rows": [],
                "missing": f"读不到({type(e).__name__}: {e!s:.80})",
            }
    return out
