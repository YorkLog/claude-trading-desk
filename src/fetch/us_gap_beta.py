"""方向 β · 美股隔夜 → A 股个股预期开盘跳空(DEC-277 ③′ · 2026-10-09 用户拍板(略))

🔴 为什么不再用单值 β 0.25:同样 1% 美股跌幅,个股开盘 gap 的 β 中位 全市场 0.21 / 半导体 0.41 /
AI 硬件链 0.35(n=4,908 / 162 / 389 只);滚动 60 日 β 全市场半年均值从 −0.03(2024H2)到 0.36
(2026H1),半导体对 worst 从 0.08 到 0.78 —— **该浮动的是方向 β,不是阈值**
(回测 `docs/audits/evidence/2026-10-09-us-shock-gate/README.md` §0 ⑤ · 表 5)。

口径(判据五件 A · `constant_registry` 键 `us_gap_beta.US_GAP_BETA`):
- 方向 = 申万 L2 现成员(`sw_industry_member.out_date IS NULL`):半导体 / AI 硬件链
  (元件 · 通信设备 · 计算机设备 · 光学光电子 · 消费电子)/ 其它;
- 自变量:半导体用费城半导体(SOX)上一常规交易日涨跌;其余用 worst = min(标普 500, 纳指 100);
- 因变量:该方向日级等权开盘跳空 gap = 开 / 昨收 − 1(%)· 复权因子当日变了的行剔除(除权日)·
  |gap| ≥ 35% 剔除 · 北交所剔除;
- 对齐:A 股日 t 的美股自变量 = 上一 A 股日 ≤ d < t 的**最后一个**美股日涨跌(last 口径 · 长假取假期内最后一日);
- β = 最近 60 个 A 股交易日里有效日的 OLS 斜率(cov / var),夹在 [0.10, 0.80];有效日 < 40 ⇒ 回落 0.25。
⚠️ 本模块只做**价格映射**,不做放行判据 —— 放不放行看预期开盘落没落出腿自己的带(`readiness_sentinel_job`)。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 判据五件 A · 滚动窗(A 股交易日)/ 有效日下限 / 夹值 / 回落值
US_GAP_BETA_WINDOW = 60
US_GAP_BETA_MIN_VALID = 40
US_GAP_BETA_CLIP = (0.10, 0.80)
US_GAP_BETA_FALLBACK = 0.25  # 与哨兵旧单值 `_DEFAULT_BETA` 同数(全市场全窗中位 0.21 附近)
#: 方向划分(申万 L2 名 · 现成员)
SEMI_L2: tuple[str, ...] = ("半导体",)
AIHW_L2: tuple[str, ...] = ("元件", "通信设备", "计算机设备", "光学光电子", "消费电子")
DIRECTIONS: tuple[str, ...] = ("semi", "aihw", "other")
DIRECTION_LABEL = {"semi": "半导体", "aihw": "AI 硬件链", "other": "其它"}
#: 各方向的美股自变量键(`x_by_key` 里的键)
DIRECTION_X = {"semi": "sox", "aihw": "worst", "other": "worst"}
X_LABEL = {"sox": "费城半导体", "worst": "worst(标普 / 纳指更差者)"}

#: 回看日历天数(覆盖 60 个交易日 + 长假)
_LOOKBACK_CAL_DAYS = 130
_US_TICKERS = (("^GSPC", "spx"), ("^NDX", "ndx"), ("^SOX", "sox"))


def direction_of_l2(l2_name: str | None) -> str:
    """申万 L2 名 → 方向键(纯函数)."""
    if l2_name in SEMI_L2:
        return "semi"
    if l2_name in AIHW_L2:
        return "aihw"
    return "other"


def directions_for_codes(conn: psycopg.Connection[Any], codes: Sequence[str]) -> dict[str, str]:
    """一批票的方向键(无申万现成员行 ⇒ other)."""
    out = {str(c): "other" for c in codes}
    if not codes:
        return out
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT DISTINCT ON (code) code, l2_name FROM sw_industry_member "
                "WHERE out_date IS NULL AND code = ANY(%s) ORDER BY code, in_date DESC",
                (list(out),),
            )
            for r in cur.fetchall():
                out[str(r["code"])] = direction_of_l2(r["l2_name"])
    except Exception as e:  # noqa: BLE001 · 读不到行业 ⇒ 按「其它」β 映射(不拖垮预核包)
        logger.warning(f"us_gap_beta · 方向读取失败 · 全按其它 · {type(e).__name__}: {e!s:.100}")
    return out


_SQL_DIRECTION_GAPS = """
WITH q AS (
    SELECT code, trade_date, open, adj_factor,
           LAG(close) OVER w AS pc, LAG(adj_factor) OVER w AS pf
    FROM daily_quotes
    WHERE trade_date >= %(since)s AND trade_date < %(asof)s AND code !~ '^(8|4|92)'
    WINDOW w AS (PARTITION BY code ORDER BY trade_date)
), m AS (
    SELECT DISTINCT ON (code) code, l2_name FROM sw_industry_member
    WHERE out_date IS NULL ORDER BY code, in_date DESC
)
SELECT q.trade_date,
       CASE WHEN m.l2_name = ANY(%(semi)s) THEN 'semi'
            WHEN m.l2_name = ANY(%(aihw)s) THEN 'aihw' ELSE 'other' END AS dir,
       avg(q.open / q.pc - 1) * 100 AS gap_pct,
       count(*) AS n
FROM q LEFT JOIN m USING (code)
WHERE q.pc > 0 AND q.open > 0 AND q.adj_factor IS NOT DISTINCT FROM q.pf
  AND abs(q.open / q.pc - 1) < 0.35
GROUP BY 1, 2
"""


def direction_daily_gaps(conn: psycopg.Connection[Any], asof: date) -> dict[str, dict[date, float]]:
    """各方向 A 股日级等权开盘跳空(%)· 只读 asof 之前(不含当日)."""
    out: dict[str, dict[date, float]] = {d: {} for d in DIRECTIONS}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_DIRECTION_GAPS,
            {
                "since": asof - timedelta(days=_LOOKBACK_CAL_DAYS),
                "asof": asof,
                "semi": list(SEMI_L2),
                "aihw": list(AIHW_L2),
            },
        )
        for r in cur.fetchall():
            if int(r["n"] or 0) >= 5 and r["gap_pct"] is not None:
                out[str(r["dir"])][r["trade_date"]] = float(r["gap_pct"])
    return out


def us_daily_pcts(
    fetch: Callable[[str, str], list[dict[str, Any]]] | None = None,
) -> dict[str, dict[date, float]]:
    """美股三指数日涨跌(%)· {spx, ndx, sox, worst} · worst = min(spx, ndx) 同日都有才算."""
    if fetch is None:
        from src.mcp_servers.us_market import ifind_us_daily

        fetch = ifind_us_daily
    out: dict[str, dict[date, float]] = {}
    for ticker, key in _US_TICKERS:
        series: dict[date, float] = {}
        try:
            for b in fetch(ticker, "6mo") or []:
                pct = b.get("pct_change")
                ds = str(b.get("date") or "")[:10]
                if pct is None or not ds:
                    continue
                series[date.fromisoformat(ds)] = float(pct)
        except Exception as e:  # noqa: BLE001 · 单个指数缺 ⇒ 该自变量无 · 方向回落 0.25
            logger.warning(f"us_gap_beta · {ticker} 日线取数失败 · {type(e).__name__}: {e!s:.100}")
        out[key] = series
    spx, ndx = out.get("spx", {}), out.get("ndx", {})
    out["worst"] = {d: min(spx[d], ndx[d]) for d in spx if d in ndx}
    return out


def align_us_to_ashare(a_days: Sequence[date], us: dict[date, float]) -> dict[date, float]:
    """A 股日 t ← 上一 A 股日 ≤ d < t 的最后一个美股日涨跌(纯函数 · last 口径).

    第一天没有「上一 A 股日」⇒ 不对齐;窗内美股休市 ⇒ 该 A 股日无自变量。
    """
    days = sorted(a_days)
    us_days = sorted(us)
    out: dict[date, float] = {}
    j = 0
    for i in range(1, len(days)):
        prev, t = days[i - 1], days[i]
        last: date | None = None
        while j < len(us_days) and us_days[j] < t:
            if us_days[j] >= prev:
                last = us_days[j]
            j += 1
        if last is not None:
            out[t] = us[last]
    return out


def rolling_beta(
    ys: dict[date, float],
    xs: dict[date, float],
    *,
    window: int = US_GAP_BETA_WINDOW,
    min_valid: int = US_GAP_BETA_MIN_VALID,
    clip: tuple[float, float] = US_GAP_BETA_CLIP,
    fallback: float = US_GAP_BETA_FALLBACK,
) -> dict[str, Any]:
    """最近 `window` 个 A 股日里有效日的 OLS 斜率 · 夹值 · 不足回落(纯函数).

    返 {beta, raw, n, clipped, fallback, window_from, window_to}。
    """
    days = sorted(ys)[-window:]
    pts = [(xs[d], ys[d]) for d in days if d in xs]
    res: dict[str, Any] = {
        "n": len(pts),
        "window_from": days[0].isoformat() if days else None,
        "window_to": days[-1].isoformat() if days else None,
    }
    if len(pts) < min_valid:
        return {**res, "beta": fallback, "raw": None, "clipped": False, "fallback": True}
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    var = sum((p[0] - mx) ** 2 for p in pts)
    if var <= 0:
        return {**res, "beta": fallback, "raw": None, "clipped": False, "fallback": True}
    raw = sum((p[0] - mx) * (p[1] - my) for p in pts) / var
    lo, hi = clip
    beta = min(max(raw, lo), hi)
    return {
        **res,
        "beta": round(beta, 4),
        "raw": round(raw, 4),
        "clipped": beta != raw,
        "fallback": False,
    }


def compute_direction_betas(
    conn: psycopg.Connection[Any],
    asof: date,
    *,
    us_fetch: Callable[[str, str], list[dict[str, Any]]] | None = None,
) -> dict[str, dict[str, Any]]:
    """三方向当日 β(读失败的方向回落 0.25 并写明原因 · 绝不抛)."""
    out: dict[str, dict[str, Any]] = {}
    try:
        gaps = direction_daily_gaps(conn, asof)
        us = us_daily_pcts(us_fetch)
    except Exception as e:  # noqa: BLE001 · β 读不出 ⇒ 全部回落,不拖垮预核包
        why = f"{type(e).__name__}: {e!s:.120}"
        logger.warning(f"us_gap_beta · β 计算失败 · 全部回落 {US_GAP_BETA_FALLBACK} · {why}")
        return {
            d: {"beta": US_GAP_BETA_FALLBACK, "fallback": True, "why": why, "x": DIRECTION_X[d]}
            for d in DIRECTIONS
        }
    for d in DIRECTIONS:
        xk = DIRECTION_X[d]
        ys = gaps.get(d, {})
        xs = align_us_to_ashare(list(ys), us.get(xk, {}))
        out[d] = {**rolling_beta(ys, xs), "x": xk}
    return out


def expected_gap_pct(beta: float, x_pct: float | None) -> float | None:
    """预期开盘跳空(%)= β × 美股自变量(纯函数)."""
    return None if x_pct is None else round(beta * x_pct, 3)


__all__ = [
    "AIHW_L2",
    "DIRECTIONS",
    "DIRECTION_LABEL",
    "DIRECTION_X",
    "SEMI_L2",
    "US_GAP_BETA_CLIP",
    "US_GAP_BETA_FALLBACK",
    "US_GAP_BETA_MIN_VALID",
    "US_GAP_BETA_WINDOW",
    "X_LABEL",
    "align_us_to_ashare",
    "compute_direction_betas",
    "direction_daily_gaps",
    "direction_of_l2",
    "directions_for_codes",
    "expected_gap_pct",
    "rolling_beta",
    "us_daily_pcts",
]
