"""跷跷板对(派工单 B1 组 B8 · 0-LLM · 每晚滚动 · 规则 `seesaw.rolling_pairs`)

板块(同花顺行业 / 概念指数日收益)与有效题材簇(成员篮子等权日收益)两两之间近 20 日与近 120 日的日收益相关;
取短窗反向最明显的 `TOP_OPPOSITE_N` 对(`direction='opposite'`)与同向最紧的 `TOP_TOGETHER_N` 组(`direction='together'`),
落 `seesaw_pairs_daily`(对 · 短窗相关 · 长窗相关 · 方向 · 两窗差)。**两窗并排印,不把哪一对写死成规律、不合成一个结论**。

盘中读函数 `live_spread(conn, as_of)`:每一对此刻两边的强弱差(成员涨幅中位之差 · 线表那一拍)与较上一拍的变化。
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.scheduler.registry import scheduled_job

#: 短窗 / 长窗(交易日)
SHORT_TD = 20
LONG_TD = 120
#: 短窗至少几个配对日才算(不足不进表)
MIN_N_SHORT = 15
#: 反向最明显几对 · 同向最紧几组
TOP_OPPOSITE_N = 10
TOP_TOGETHER_N = 10
#: 板块面:同花顺行业(881)与概念(885 / 886)里成分 ≥ 这么多只的
MIN_BOARD_MEMBERS = 10
#: 作业名
JOB_ID = "seesaw_pairs"


_CN = timezone(timedelta(hours=8))

_SQL_DAYS = (
    "SELECT trade_date FROM trade_calendar WHERE trade_date <= %(d)s AND is_trading_day "
    "ORDER BY trade_date DESC LIMIT %(n)s"
)
_SQL_BOARD_RETS = """
SELECT q.ts_code, i.name, q.trade_date, q.pct_change FROM ths_concept_daily q
  JOIN ths_concept_index i ON i.ts_code = q.ts_code
 WHERE q.trade_date = ANY(%(days)s) AND left(q.ts_code, 3) = '881' AND q.pct_change IS NOT NULL
   AND COALESCE(i.count, 0) >= %(minm)s
"""
_SQL_CLOSES = """
SELECT code, trade_date, close FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date = ANY(%(days)s)
"""


def _all(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _corr(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 5:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 0 or vy <= 0:
        return None
    return round(
        sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=False)) / math.sqrt(vx * vy), 4
    )


def pair_corrs(series: dict[str, dict[date, float]], days: list[date]) -> list[dict[str, Any]]:
    """各对象日收益序列 ⇒ 两两 `{a, b, corr20, corr120, n20, n120, gap}`(纯函数 · `days` 升序 · 短窗 = 最后 `SHORT_TD` 天 ·
    配对日不足 ⇒ 相关 None)."""
    short = set(days[-SHORT_TD:])
    keys = sorted(series)
    out: list[dict[str, Any]] = []
    for i, a in enumerate(keys):
        sa = series[a]
        for b in keys[i + 1 :]:
            sb = series[b]
            common = [d for d in days if d in sa and d in sb]
            cs = [d for d in common if d in short]
            c20 = (
                _corr([sa[d] for d in cs], [sb[d] for d in cs]) if len(cs) >= MIN_N_SHORT else None
            )
            c120 = _corr([sa[d] for d in common], [sb[d] for d in common])
            out.append(
                {
                    "a": a,
                    "b": b,
                    "corr20": c20,
                    "corr120": c120,
                    "n20": len(cs),
                    "n120": len(common),
                    "gap": round(c20 - c120, 4) if c20 is not None and c120 is not None else None,
                }
            )
    return out


def pick_pairs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """反向最明显 `TOP_OPPOSITE_N` 对(短窗相关最低且 <0)· 同向最紧 `TOP_TOGETHER_N` 组(短窗相关最高)(纯函数)⇒ 行加 direction · rank."""
    ok = [r for r in rows if r.get("corr20") is not None]
    opp = sorted(
        (r for r in ok if float(r["corr20"]) < 0),
        key=lambda r: (float(r["corr20"]), r["a"], r["b"]),
    )
    tog = sorted(ok, key=lambda r: (-float(r["corr20"]), r["a"], r["b"]))
    out = [
        {**r, "direction": "opposite", "rank": i}
        for i, r in enumerate(opp[:TOP_OPPOSITE_N], start=1)
    ]
    seen = {(r["a"], r["b"]) for r in out}
    n = 0
    for r in tog:
        if (r["a"], r["b"]) in seen or n >= TOP_TOGETHER_N:
            continue
        n += 1
        out.append({**r, "direction": "together", "rank": n})
    return out


def object_series(
    conn: Any, d: date
) -> tuple[dict[str, dict[date, float]], dict[str, str], list[date]]:
    """对象日收益序列(行业板块指数日涨跌 · 有效簇成员篮子等权)⇒ (序列, 名字, 交易日升序)."""
    from src.db import theme_cluster as tc

    days = sorted(r["trade_date"] for r in _all(conn, _SQL_DAYS, {"d": d, "n": LONG_TD + 1}))
    series: dict[str, dict[date, float]] = {}
    names: dict[str, str] = {}
    for r in _all(conn, _SQL_BOARD_RETS, {"days": days, "minm": MIN_BOARD_MEMBERS}):
        k = f"board:{r['name']}"
        series.setdefault(k, {})[r["trade_date"]] = float(r["pct_change"]) / 100.0
        names[k] = str(r["name"])
    at = datetime.combine(d, time(20, 0), tzinfo=_CN)
    for c in tc.valid_clusters(conn, at):
        codes = sorted({str(p["code"]) for p in tc.pool_of(conn, c["cluster_code"], at)})
        if len(codes) < 2:
            continue
        px: dict[str, dict[date, float]] = {}
        for r in _all(conn, _SQL_CLOSES, {"codes": codes, "days": days}):
            if r.get("close"):
                px.setdefault(str(r["code"]), {})[r["trade_date"]] = float(r["close"])
        s: dict[date, float] = {}
        for i in range(1, len(days)):
            rs = [
                v[days[i]] / v[days[i - 1]] - 1.0
                for v in px.values()
                if v.get(days[i]) and v.get(days[i - 1])
            ]
            if len(rs) >= 2:
                s[days[i]] = sum(rs) / len(rs)
        if s:
            series[c["cluster_key"]] = s
            names[c["cluster_key"]] = str(c["name"])
    return series, names, days


_SQL_INSERT = """
INSERT INTO seesaw_pairs_daily (trade_date, a_key, b_key, a_name, b_name, direction, corr20, corr120, gap, n20, n120, rank, built_at)
VALUES (%(d)s, %(a)s, %(b)s, %(an)s, %(bn)s, %(dir)s, %(c20)s, %(c120)s, %(gap)s, %(n20)s, %(n120)s, %(rank)s, now())
"""


# rule:seesaw.rolling_pairs
def run_seesaw_pairs(conn: Any, d: date) -> dict[str, Any]:
    """落 `seesaw_pairs_daily`(同日整日重写 · 幂等)⇒ 回执 {n_objects, n_pairs, opposite, together}. 不 commit."""
    series, names, days = object_series(conn, d)
    picked = pick_pairs(pair_corrs(series, days))
    with conn.cursor() as cur:
        cur.execute("DELETE FROM seesaw_pairs_daily WHERE trade_date = %s", (d,))
        for r in picked:
            cur.execute(
                _SQL_INSERT,
                {
                    "d": d,
                    "a": r["a"],
                    "b": r["b"],
                    "an": names.get(r["a"]),
                    "bn": names.get(r["b"]),
                    "dir": r["direction"],
                    "c20": r["corr20"],
                    "c120": r["corr120"],
                    "gap": r["gap"],
                    "n20": r["n20"],
                    "n120": r["n120"],
                    "rank": r["rank"],
                },
            )
    return {
        "trade_date": d.isoformat(),
        "n_objects": len(series),
        "n_pairs": len(picked),
        "opposite": sum(1 for r in picked if r["direction"] == "opposite"),
        "together": sum(1 for r in picked if r["direction"] == "together"),
    }


def latest_pairs(conn: Any, d: date) -> list[dict[str, Any]]:
    """≤ d 最近一晚的对 ⇒ 表行列表(读不到 ⇒ [])."""
    return _all(
        conn,
        "SELECT * FROM seesaw_pairs_daily WHERE trade_date = (SELECT max(trade_date) FROM seesaw_pairs_daily "
        "WHERE trade_date <= %(d)s) ORDER BY direction, rank",
        {"d": d},
    )


_SQL_TICKS2 = """
SELECT line_key, tick_ts, member_pct_median FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND line_key = ANY(%(keys)s)
   AND tick_ts IN (SELECT DISTINCT tick_ts FROM line_tick_5min WHERE trade_date = %(d)s AND tick_kind = 'regular'
                    AND tick_ts <= %(t)s ORDER BY tick_ts DESC LIMIT 2)
"""


# rule:seesaw.rolling_pairs
def live_spread(conn: Any, as_of: datetime) -> list[dict[str, Any]]:
    """每一对此刻两边的强弱差与较上一拍的变化(见模块说明 · 强弱 = 线表那一拍成员涨幅中位 · 板块对象这一拍没建 ⇒ 读 S0 榜上的中位)."""
    from src.db.desk_floors import s0_round_at

    t = as_of if as_of.tzinfo is not None else as_of.replace(tzinfo=_CN)
    d = t.astimezone(_CN).date()
    pairs = latest_pairs(conn, d)
    if not pairs:
        return []
    keys = sorted({p["a_key"] for p in pairs} | {p["b_key"] for p in pairs})
    rows = _all(conn, _SQL_TICKS2, {"d": d, "keys": keys, "t": t})
    ticks = sorted({r["tick_ts"] for r in rows}, reverse=True)
    now_t = ticks[0] if ticks else None
    prev_t = ticks[1] if len(ticks) > 1 else None
    val: dict[tuple[Any, str], float] = {
        (r["tick_ts"], str(r["line_key"])): float(r["member_pct_median"])
        for r in rows
        if r.get("member_pct_median") is not None
    }
    _ts, tops = s0_round_at(conn, d, t)
    out = []
    for p in pairs:
        a, b = str(p["a_key"]), str(p["b_key"])

        def _v(tick: Any, k: str) -> float | None:
            if (tick, k) in val:
                return val[(tick, k)]
            if tick == now_t and k.startswith("board:"):
                hit = tops.get(k.split(":", 1)[1])
                if hit and hit.get("med_pct") is not None:
                    return float(hit["med_pct"])
            return None

        ap, bp = _v(now_t, a), _v(now_t, b)
        spread = round(ap - bp, 4) if ap is not None and bp is not None else None
        pa, pb = _v(prev_t, a), _v(prev_t, b)
        prev_spread = round(pa - pb, 4) if pa is not None and pb is not None else None
        out.append(
            {
                "a_key": a,
                "b_key": b,
                "a_name": p.get("a_name"),
                "b_name": p.get("b_name"),
                "direction": p["direction"],
                "corr20": p.get("corr20"),
                "corr120": p.get("corr120"),
                "tick_ts": now_t,
                "a_pct": ap,
                "b_pct": bp,
                "spread": spread,
                "prev_tick_ts": prev_t,
                "prev_spread": prev_spread,
                "change": round(spread - prev_spread, 4)
                if spread is not None and prev_spread is not None
                else None,
                "flipped": (
                    spread is not None and prev_spread is not None and spread * prev_spread < 0
                ),
                "missing": [k for k, v in ((a, ap), (b, bp)) if v is None],
            }
        )
    return out


@scheduled_job(
    trigger="cron",
    operation="seesaw_pairs",  # 字面量:作业漏登检查器按源码静态认 operation(= JOB_ID)
    trading_day_only=True,
    hour=20,
    minute=32,  # 派工单 R3 §3:与 tushare_backup_reconcile_late 20:20(补板块日线)隔 12 分钟 · 依赖表登 gap
    day_of_week="mon-fri",
    misfire_grace_time=1800,
)
def job_seesaw_pairs() -> dict[str, Any]:
    """交易日 20:32 · 跷跷板对(0-LLM · 板块 / 簇两两近 20 / 120 日相关 · 幂等)."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    with db_session() as conn:
        res = run_seesaw_pairs(conn, today_cn())
        conn.commit()
    return res


@scheduled_job(
    trigger="cron",
    operation="rolling_thresholds",
    trading_day_only=True,
    hour=20,
    minute=45,  # 派工单 R3 §3:排在跷跷板 20:32 之后(跷跷板滚动键读当晚的对)· 依赖表登 gap
    day_of_week="mon-fri",
    misfire_grace_time=1800,
)
def job_rolling_thresholds() -> dict[str, Any]:
    """交易日 20:45 · 滚动门槛现值(0-LLM · `rolling_thresholds.run_rolling_thresholds` · 簇提议与跷跷板之后 · 幂等)."""
    from src.analytics.rolling_thresholds import job_body

    return job_body()


__all__ = [
    "job_rolling_thresholds",
    "job_seesaw_pairs",
    "object_series",
    "JOB_ID",
    "LONG_TD",
    "MIN_BOARD_MEMBERS",
    "MIN_N_SHORT",
    "SHORT_TD",
    "TOP_OPPOSITE_N",
    "TOP_TOGETHER_N",
    "latest_pairs",
    "live_spread",
    "pair_corrs",
    "pick_pairs",
    "run_seesaw_pairs",
]
