"""板块派发确认之后 5 日超额(全盘复盘 12-03 · 路 G · DEC-342 A-10 · 规则 `phase.line_state`)—— 每日对账读数 · 0-LLM 只读.

## 为什么有这条读数

用户 12-03 17:44(略):板块对象(`board:`)的派发确认不再默认拦买入,改成必答读数(题材簇 / 原因词线照旧默认拦)。
依据 = 路 A 板块 60 天重放 `docs/audits/review-1203/evidence/board_state_replay.md`:派发确认之后 5 个交易日,成分等权对中证1000
超额去后视 −0.52% [−1.64, +0.61] · 全部跟踪 +0.09% [−0.64, +0.81],两种样本 95% CI 都跨 0。同意时一并定:
**派发确认之后 5 日超额进每日对账读数**,让以后每天都看得见这条规矩放开以后实际怎样。

## 怎么算(读数口径照回放 ② 那一套)

- **事件** = 一个板块对象(线表 `line_tick_5min.object_kind='board'`)**进入**派发确认的那一天:那天收盘那一拍(当天最后一个常规拍)
  的机器初判 `machine_state='distribution'`,且上一交易日收盘那一拍不是(上一交易日这个对象没有行 ⇒ 不是)。维持日不重复算;
  掉出去再进来 = 新的一次。
  - 用机器初判、不用生效状态 `state`:要看的是「派发确认」这把尺本身(回放量的也是它 · 机器初判跨日的记忆就是取线表那天最后一拍 ·
    `direction_phase_leg_guard.prior_memos_of`);模型改写另有记分卡 ② 的事后裁判(`scorecards_cards.state_after_facts`)。
    事件照记收盘那一拍的生效状态,「模型改判过」的次数并排印。
- **读数** = 事件日收盘 → 之后第 `AFTER_TD` 个交易日收盘:该板块**全部成分**(`ths_concept_member` · 板块名 ⇒ 板块码与
  `board_objects._code_of_board` 同一个取法)前复权(收盘 × 复权因子)等权涨跌 − 中证1000(`BENCH_CODE` · `benchmark_quotes`)同期涨跌。
  两端都有价(收盘 > 0 · 有复权因子)的成分才算。事件日后还不满 `AFTER_TD` 个交易日 ⇒ 先不算(印「未满」几次)。
- **均值**按事件等权;区间按事件日聚类(同一天几块板一起进派发确认算一个簇 · 簇稳健方差 · G/(G−1) 校正 · 正态 95% ·
  与回放 `analyze.py::cl_mean` 同一个算法)· 事件日 <2 个不印区间。
- **并排**:这些事件当天(派发确认那一拍起)五行第 ① 行认它(`basis_readings.line.line_key` 或 `line.distribution_ack.object_key`
  = 这块板)、照买了的笔数 —— 买入侧成交与机会账 `opportunity_ledger_classes.day_buys` 同一个口径;读不到写读不到(不印成 0)。

## 为什么现算、不落表

输入全是留存的历史(线表 · 日线 · 复权因子 · 中证1000 · 指令账都不删行),一晚一算 = 几条 SQL;不建表就没有写方 / 作业 / 部署顺序要管,
口径以后要改,改一处全部事件一起按新口径重算(落表要回补)。代价同回放 §7.3:成分取**现在的**成分表(成分表没有历史),
老事件的成分会随成分表更新慢慢漂 —— 读数行印每次用了几只成分。

🔴 **只是读数**:不进任何闸、不改任何状态、不推单独的卡(进 18:20 日报「记分与对账」段 · `scorecards_job.render_digest_section`)。
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from psycopg.rows import dict_row

AFTER_TD = 5
#: 读数行逐条念最近几次
RECENT_N = 5
#: 对照基准 = 中证1000 日线(`benchmark_quotes.code` · 与 `scorecards_cards._BENCH_D` 同一个码)
BENCH_CODE = "000852"
#: 机器初判里的派发确认(`line_state.MACHINE_STATES` 闭集里的值)
DIST = "distribution"
#: 区间 = 正态 95%
_Z95 = 1.96

#: 每个(日 · 板块)收盘那一拍 —— 只取「曾经收在派发确认」的板块(别的板块不可能有事件)
_SQL_CLOSE_TICKS = """
WITH last AS (
  SELECT DISTINCT ON (trade_date, line_key) trade_date, line_key, line_name, tick_ts, machine_state, state, state_source
    FROM line_tick_5min
   WHERE object_kind = 'board' AND tick_kind = 'regular' AND trade_date <= %(d)s
   ORDER BY trade_date, line_key, tick_ts DESC)
SELECT * FROM last
 WHERE line_key IN (SELECT line_key FROM last WHERE machine_state = 'distribution')
 ORDER BY line_key, trade_date
"""
_SQL_DAYS = (
    "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date BETWEEN %s AND %s "
    "ORDER BY trade_date"
)
#: 成分两端的前复权收盘(回放 `query_base.sql` 的 q:收盘 × 复权因子 · 收盘 > 0 · 有复权因子)
_SQL_PAIRS = """
SELECT m.code, (q0.close * q0.adj_factor)::float8 AS c0, (q1.close * q1.adj_factor)::float8 AS c1
  FROM (SELECT DISTINCT code FROM ths_concept_member WHERE concept_code = %(b)s) m
  JOIN daily_quotes q0 ON q0.code = m.code AND q0.trade_date = %(d0)s AND q0.close > 0 AND q0.adj_factor IS NOT NULL
  JOIN daily_quotes q1 ON q1.code = m.code AND q1.trade_date = %(d1)s AND q1.close > 0 AND q1.adj_factor IS NOT NULL
"""
_SQL_BENCH = (
    "SELECT trade_date, close FROM benchmark_quotes WHERE code = %s AND trade_date = ANY(%s)"
)
_SQL_FIRST_DIST = (
    "SELECT min(tick_ts) AS t FROM line_tick_5min WHERE trade_date = %s AND line_key = %s "
    "AND object_kind = 'board' AND tick_kind = 'regular' AND machine_state = 'distribution'"
)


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


# ══ 纯函数 ══════════════════════════════════════════════════════════════════════


def entry_events(
    rows: Sequence[Mapping[str, Any]], prev_td: Mapping[date, date | None]
) -> list[dict[str, Any]]:
    """收盘那一拍的行(每个 日 × 板块 一行)⇒ 进入派发确认的事件(纯函数 · 按 事件日, 板块键 升序).

    进入 = 这天收盘机器初判是派发确认 ∧ 上一交易日(`prev_td[这天]`)收盘那一拍不是(没有行 ⇒ 不是)· 维持日不算。"""
    closed: dict[tuple[str, date], Mapping[str, Any]] = {
        (str(r["line_key"]), r["trade_date"]): r for r in rows
    }
    out: list[dict[str, Any]] = []
    for (key, d), r in closed.items():
        if r.get("machine_state") != DIST:
            continue
        p = prev_td.get(d)
        before = closed.get((key, p)) if p is not None else None
        if before is not None and before.get("machine_state") == DIST:
            continue
        out.append(
            {
                "board_key": key,
                #: 板块码按对象键里的名字找(`board_objects` 建对象时同样从键取名 · `line_name` 只作显示)
                "lookup_name": key.split(":", 1)[-1],
                "name": str(r.get("line_name") or key.split(":", 1)[-1]),
                "day": d,
                "close_tick": r.get("tick_ts"),
                "prev_state": (before or {}).get("machine_state"),
                "state": r.get("state"),
                "state_source": r.get("state_source"),
            }
        )
    out.sort(key=lambda e: (e["day"], e["board_key"]))
    return out


def nth_after(days: Sequence[date], d: date, n: int) -> date | None:
    """升序交易日里 `d` 之后第 n 个交易日(纯函数 · 不够 ⇒ None · `d` 不在表里按它之后的交易日数)."""
    later = [x for x in days if x > d]
    return later[n - 1] if n >= 1 and len(later) >= n else None


def eq_excess(
    pairs: Sequence[tuple[float | None, float | None]], b0: float | None, b1: float | None
) -> dict[str, Any] | None:
    """成分两端前复权收盘 + 中证1000 两端收盘 ⇒ {n, eq, bench, excess}(小数 · 纯函数)· 没有成分 / 基准缺 ⇒ None."""
    xs = [c1 / c0 - 1.0 for c0, c1 in pairs if c0 and c1 and c0 > 0 and c1 > 0]
    if not xs or not b0 or not b1:
        return None
    eq = sum(xs) / len(xs)
    bench = b1 / b0 - 1.0
    return {"n": len(xs), "eq": eq, "bench": bench, "excess": eq - bench}


def cluster_mean(by_day: Mapping[Any, Sequence[float]]) -> dict[str, Any]:
    """按日聚类的均值与 95% 区间(纯函数 · 回放 `analyze.py::cl_mean` 同一个算法):同一天的几次是一个簇 · 簇稳健方差 ·
    G/(G−1) 校正 ⇒ {n, mean, lo, hi, days};没样本 ⇒ mean None;簇 <2 ⇒ lo / hi None."""
    n = sum(len(v) for v in by_day.values())
    g = sum(1 for v in by_day.values() if v)
    if n == 0:
        return {"n": 0, "mean": None, "lo": None, "hi": None, "days": 0}
    m = sum(sum(v) for v in by_day.values()) / n
    if g < 2:
        return {"n": n, "mean": m, "lo": None, "hi": None, "days": g}
    var = sum((sum(v) - len(v) * m) ** 2 for v in by_day.values() if v) / n**2 * g / (g - 1)
    se = math.sqrt(var)
    return {"n": n, "mean": m, "lo": m - _Z95 * se, "hi": m + _Z95 * se, "days": g}


def cites_board(basis_readings: Any, board_key: str) -> bool:
    """五行第 ① 行认不认这块板(纯函数):`line.line_key` 或 `line.distribution_ack.object_key` = 板块键."""
    line = _json(_json(basis_readings).get("line"))
    if str(line.get("line_key") or "").strip() == board_key:
        return True
    ack = _json(line.get("distribution_ack"))
    return str(ack.get("object_key") or "").strip() == board_key


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v * 100:+.2f}%"


def _md(d: Any) -> str:
    return d.strftime("%m-%d") if isinstance(d, date) else str(d)


def digest_lines(s: Mapping[str, Any]) -> list[str]:
    """读数几行(纯函数 · 日报「记分与对账」段 · 外层每行再加一个全角空格)."""
    head = f"📉 板块派发确认之后 {AFTER_TD} 日(只是读数 · 不进闸 · 照回放 ② 口径)"
    if s.get("_missing"):
        return [f"{head}:{s['_missing']} —— 不是 0"]
    done = list(s.get("matured") or [])
    agg = s.get("agg") or {}
    tail = (
        f" · 未满 {AFTER_TD} 天 {s.get('n_pending', 0)} 次"
        + (f" · 价读不到 {s['n_unread']} 次" if s.get("n_unread") else "")
        + (
            f" · 模型改判过 {s['n_model_rewritten']} 次(按机器初判算)"
            if s.get("n_model_rewritten")
            else ""
        )
    )
    if not done:
        return [
            f"{head}:累计 0 次(线表里的板块对象还没有满 {AFTER_TD} 天的派发确认事件 · 进入过 {s.get('n_events', 0)} 次){tail}"
        ]
    ci = (
        f"(按日聚类 95% [{_pct(agg.get('lo'))}, {_pct(agg.get('hi'))}])"
        if agg.get("lo") is not None
        else "(事件日 <2 个 · 不印区间)"
    )
    out = [
        f"{head}:累计 {agg.get('n', 0)} 次({agg.get('days', 0)} 个事件日)· 超额均值 {_pct(agg.get('mean'))}{ci}"
        f" · 板块等权 {_pct(s.get('eq_mean'))} / 中证1000 {_pct(s.get('bench_mean'))}{tail}"
    ]
    b = s.get("buys")
    if isinstance(b, int):
        out.append(f"　· 这些事件当天(派发确认那一拍起)第 ① 行认它、照买了 {b} 笔")
    else:
        out.append(f"　· 这些事件当天第 ① 行认它、照买了几笔:读不到({b or '指令账没读'})—— 不是 0")
    recent = sorted(done, key=lambda e: (e["day"], e["board_key"]), reverse=True)[:RECENT_N]
    parts = []
    for e in recent:
        bb = e.get("buys")
        parts.append(
            f"{e['name']} {_md(e['day'])} {_pct(e['excess'])}(成分 {e['n_members']} · 认它买 "
            f"{bb if isinstance(bb, int) else '读不到'} 笔)"
        )
    out.append("　· 最近:" + " ∣ ".join(parts))
    return out


# ══ 读库 ════════════════════════════════════════════════════════════════════════


def _board_code(cur: Any, name: str) -> str | None:
    """板块名 ⇒ 板块码(与 `board_objects._code_of_board` 同一条 SQL · 读不到 ⇒ None)."""
    from src.fetch.board_objects import _SQL_CODE_OF_NAME  # noqa: PLC2701 · 同一个取法只写一份

    got = _all(cur, _SQL_CODE_OF_NAME, (name,))
    return str(got[0]["code"]) if got else None


def _buys_citing(
    cur: Any, d: date, key: str, since: datetime | None, day_buys: Callable[..., Any]
) -> int:
    """事件日(派发确认那一拍起)第 ① 行认这块板的买入侧成交笔数."""
    from src.core.time_utils import _CN_TZ  # noqa: PLC2701

    n = 0
    for b in day_buys(cur, d, datetime.combine(d, time(23, 59), tzinfo=_CN_TZ)):
        t = b.get("filled_at") or b.get("created_at")
        if since is not None and t is not None and t < since:
            continue
        if cites_board(b.get("basis_readings"), key):
            n += 1
    return n


# rule:phase.line_state
def board_dist_after(conn: Any, calc: date) -> dict[str, Any]:
    """截到 calc(含)的板块派发确认事件与之后 `AFTER_TD` 日超额 ⇒ {n_events, matured[], n_pending, n_unread,
    n_model_rewritten, agg{n, mean, lo, hi, days}, eq_mean, bench_mean, buys}(只读 · 不落表 · 不改任何状态)."""
    from src.fetch.opportunity_ledger_classes import day_buys

    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        rows = _all(cur, _SQL_CLOSE_TICKS, {"d": calc})
        if not rows:
            return {"n_events": 0, "matured": [], "n_pending": 0, "agg": {}, "buys": 0}
        lo = min(r["trade_date"] for r in rows) - timedelta(days=20)
        days = [r["trade_date"] for r in _all(cur, _SQL_DAYS, (lo, calc))]
        prev_td = {d: (days[i - 1] if i else None) for i, d in enumerate(days)}
        events = entry_events(rows, prev_td)
        matured: list[dict[str, Any]] = []
        n_pending = n_unread = 0
        for e in events:
            end = nth_after(days, e["day"], AFTER_TD)
            if end is None or end > calc:
                n_pending += 1
                continue
            code = _board_code(cur, e["lookup_name"])
            pairs = (
                [
                    (_f(r["c0"]), _f(r["c1"]))
                    for r in _all(cur, _SQL_PAIRS, {"b": code, "d0": e["day"], "d1": end})
                ]
                if code
                else []
            )
            bq = {
                r["trade_date"]: _f(r["close"])
                for r in _all(cur, _SQL_BENCH, (BENCH_CODE, [e["day"], end]))
            }
            fx = eq_excess(pairs, bq.get(e["day"]), bq.get(end))
            if fx is None:
                n_unread += 1
                continue
            matured.append(
                {
                    **e,
                    "board_code": code,
                    "end": end,
                    "n_members": fx["n"],
                    "eq": fx["eq"],
                    "bench": fx["bench"],
                    "excess": fx["excess"],
                }
            )
        buys: int | str = 0
        try:
            with conn.transaction():
                for m in matured:
                    t0 = _all(cur, _SQL_FIRST_DIST, (m["day"], m["board_key"]))
                    m["buys"] = _buys_citing(
                        cur, m["day"], m["board_key"], (t0[0]["t"] if t0 else None), day_buys
                    )
                buys = sum(int(m["buys"]) for m in matured)
        except Exception as e:  # noqa: BLE001 · 指令账读不到 ⇒ 那一格写读不到(不印成 0)
            for m in matured:
                m["buys"] = None
            buys = f"{type(e).__name__}"
    by_day: dict[date, list[float]] = {}
    for m in matured:
        by_day.setdefault(m["day"], []).append(float(m["excess"]))
    k = len(matured)
    return {
        "n_events": len(events),
        "matured": matured,
        "n_pending": n_pending,
        "n_unread": n_unread,
        "n_model_rewritten": sum(1 for e in events if e.get("state_source") == "model"),
        "agg": cluster_mean(by_day),
        "eq_mean": (sum(m["eq"] for m in matured) / k) if k else None,
        "bench_mean": (sum(m["bench"] for m in matured) / k) if k else None,
        "buys": buys,
    }


def board_dist_after_lines(conn: Any, d: date) -> list[str]:
    """日报「记分与对账」段的这一条读数(读不到由外层降级成「读取失败 —— 不是 0」)."""
    return digest_lines(board_dist_after(conn, d))


__all__ = [
    "AFTER_TD",
    "BENCH_CODE",
    "RECENT_N",
    "board_dist_after",
    "board_dist_after_lines",
    "cites_board",
    "cluster_mean",
    "digest_lines",
    "entry_events",
    "eq_excess",
    "nth_after",
]
