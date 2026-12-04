"""线的延续档 · 新爆线 · 前排(整链 1.5 / 1.9 · DEC-331 · 2026-11-09)· 纯函数 + 一个读库入口.

## 判的是什么(铁律 51 · 判一个面就量那个面)

判的对象是**一条线**(主线页一行 · `cluster_key`),量的全是这条线自己的读数:当天归属涨停家数 vs 自身前 20 个交易日均值、
连续在主线页前五的天数、龙头开板次数。单只票只出现在「谁是龙头 / 前排」这一格(那是线内高度的读数)。

## 新爆线(`is_new_burst`)

- ① 定义:今天归属涨停家数 ≥ 自身前 `NEW_BURST_BASELINE_TD` 个交易日均值 × `NEW_BURST_RATIO` ∧ 今天 ≥ `NEW_BURST_MIN_UP` 家。
- ② 口径:均值 = 前 N 个主线页日里这条线的 `n_up` 之和 ÷ 天数(那天不在页上 = 0 · 页上只收归属涨停 ≥2 家的线 ⇒ 不在页上的日子真值 0~1,
  按 0 算会略偏宽);只认 `KEY_REGIME_START` 之后的页日(10-26 起线身份换成题材键 `reason:<词>`,之前的键是概念码,跨口径比 = 身份漂移);
  前置页日不足 `NEW_BURST_MIN_HISTORY_TD` 天 ⇒ None(判不出 · 不当新爆线)。
- ③ 初值来源:`tomorrow-strength-evidence.md` Q1(2026-11-09 · 代理线 reason 词族 · 2024-01 ~ 2026-11 · 今天前三名线日):
  ≥6 倍档 n=267 · 明天家数 ÷ 今天中位 **0.31**(常驻线 0.67)· 龙头明天中位 **+9.94%**(>0 76.8%)· 前后两段同向
  (广度比 0.32 / 0.30 · 龙头中位 +9.94 / +8.03)⇒「跟风塌、龙头独活」;`NEW_BURST_MIN_UP` = 3(与线席第 4 / 5 席门槛同值,
  一两家的冷线一天两家就够 6 倍,不该算一次冲击)。
- ④ 修正触发:18:20 日报「用没用」账 `new_burst_prior_hit` / `_overridden` 连续 4 周推翻占比 > 50% ⇒ 复审倍数。
- ⑤ 变更日志:`constant_registry`(`line_burst.NEW_BURST_RATIO` 等 · `scripts/register_constant_change.py`)。

## 延续档(`streak_tier`)

连续在主线页前五(`rank ≤ TOP5`)的交易日数 → 「第 1 天 / 2~3 天 / 4~6 天 / ≥7 天」(同一份 Q1:P(明天仍前三)29% / 45% / 63% / 74% ·
≥7 天老线龙头溢价最低)。🔴 只作线判断的先验与读数(DEC-316 群体基率只作背景),不进任何闸。

## 前排(`front_codes`)

龙头(`leader_code` · 研判场裁过的以裁定为准)∪ 归属涨停里板数 ≥ max(2, 最高板 − 1) 的 ∪ 领同波簇的(`wave_rank` 非空)。
最高板只有 1 板的线,前排 = 龙头 ∪ 同波龙头。跟风 = 不在这里的归属票(新爆线跟风默认先验读它 · `prior.new_burst_follower`)。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")

#: 新爆线倍数(判据五件见模块头 · constant_registry `line_burst.NEW_BURST_RATIO`)
NEW_BURST_RATIO = 6.0
#: 新爆线当天最少家数(`line_burst.NEW_BURST_MIN_UP`)
NEW_BURST_MIN_UP = 3
#: 自身基线回看几个主线页日
NEW_BURST_BASELINE_TD = 20
#: 前置页日少于它 ⇒ 判不出(None)
NEW_BURST_MIN_HISTORY_TD = 5
#: 线身份口径起点(DEC-307 · 2026-10-26 起题材键 `reason:<词>` · 之前是概念码)
KEY_REGIME_START = date(2026, 10, 26)
#: 「在榜」= 主线页前几名
TOP5 = 5
#: 延续档(下界含)
STREAK_TIERS: tuple[tuple[int, str], ...] = (
    (7, "≥7 天"),
    (4, "4~6 天"),
    (2, "2~3 天"),
    (1, "第 1 天"),
)


#: 延续档的历史背景比例(明天仍前三 · `tomorrow-strength-evidence.md` Q1 代理线 2024-01 ~ 2026-11 · 只作背景 · DEC-316)
STREAK_TIER_BACKGROUND: dict[str, float] = {
    "第 1 天": 0.29,
    "2~3 天": 0.45,
    "4~6 天": 0.63,
    "≥7 天": 0.74,
}
#: 延续档校准:近几个页日 · 每档 n 少于几只标「样本小」
STREAK_CALIB_TD = 20
STREAK_CALIB_MIN_N = 5


def streak_calibration(
    rows: Sequence[tuple[Any, str, int | None]], *, window: int = STREAK_CALIB_TD
) -> dict[str, tuple[int, int]]:
    """延续档校准(纯函数 · 整链 §4.7):近 `window` 个有次日的页日里,当天在前五的每条线按连续在前五天数分档,
    次日仍在前三的条数 / 该档条数 ⇒ {档: (仍前三, n)}。`rows` = [(页日, 线 key, 名次)](只给 KEY_REGIME_START 起的页日)。"""
    days = sorted({d for d, _k, _r in rows})
    rank: dict[tuple[Any, str], int] = {(d, k): int(r) for d, k, r in rows if r is not None}
    keys = {k for _d, k, _r in rows}
    out: dict[str, tuple[int, int]] = {name: (0, 0) for _lo, name in STREAK_TIERS}
    scored = days[:-1][-window:]  # 最后一个页日没有次日
    for i_day in scored:
        i = days.index(i_day)
        nxt = days[i + 1]
        for k in keys:
            if rank.get((i_day, k), 99) > TOP5:
                continue
            streak = top5_streak([rank.get((days[j], k)) for j in range(i, -1, -1)])
            tier = streak_tier(streak)
            if tier is None:
                continue
            hit, n = out[tier]
            out[tier] = (hit + int(rank.get((nxt, k), 99) <= 3), n + 1)
    return out


def is_new_burst(
    n_up_today: int | None,
    history: Sequence[int],
    *,
    ratio: float = NEW_BURST_RATIO,
    min_up: int = NEW_BURST_MIN_UP,
    min_history: int = NEW_BURST_MIN_HISTORY_TD,
) -> tuple[bool | None, float | None]:
    """(是不是新爆线, 自身基线均值)· 纯函数 · 前置页日不足 ⇒ (None, None)."""
    if n_up_today is None:
        return None, None
    hist = [int(x or 0) for x in history]
    if len(hist) < min_history:
        return None, None
    avg = sum(hist) / len(hist)
    n = int(n_up_today)
    return (n >= min_up and n >= ratio * avg), round(avg, 2)


def streak_tier(days: int | None) -> str | None:
    """连续在前五天数 → 档名(0 / None ⇒ None = 今天不在前五)."""
    if not days or days < 1:
        return None
    for lo, name in STREAK_TIERS:
        if days >= lo:
            return name
    return None


def top5_streak(ranks_newest_first: Sequence[int | None]) -> int:
    """从今天往回数连续在前五的页日数(纯函数 · `ranks_newest_first[0]` = 今天;None = 那天不在页上)."""
    n = 0
    for r in ranks_newest_first:
        if r is not None and int(r) <= TOP5:
            n += 1
        else:
            break
    return n


def _own_hits(row: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    key = str(row.get("cluster_key") or "")
    out: list[Mapping[str, Any]] = []
    for h in row.get("hit_codes") or []:
        if not isinstance(h, Mapping) or h.get("member_only"):
            continue
        home = h.get("home")
        if home is not None and str(home) != key:
            continue
        out.append(h)
    return out


def front_codes(row: Mapping[str, Any], leader_code: str | None = None) -> set[str]:
    """这条线的龙头 + 前排(纯函数 · 判据见模块头)."""
    hits = _own_hits(row)
    out: set[str] = set()
    lc = leader_code or row.get("leader_code")
    if lc:
        out.add(str(lc))
    mx = max((int(h.get("boards") or 1) for h in hits), default=0)
    for h in hits:
        b = int(h.get("boards") or 1)
        if mx >= 2 and b >= max(2, mx - 1):
            out.add(str(h.get("code")))
        if h.get("wave_rank") is not None:
            out.add(str(h.get("code")))
    return out


def own_hit_codes(row: Mapping[str, Any]) -> set[str]:
    """归属本线的当日涨停票(挂名的不算 · 纯函数)."""
    return {str(h.get("code")) for h in _own_hits(row) if h.get("code")}


_SQL_DAYS = """
SELECT DISTINCT trade_date FROM market_mainline_daily
WHERE trade_date < %(d)s AND trade_date >= %(start)s ORDER BY trade_date DESC LIMIT %(n)s
"""
_SQL_ROWS_DAY = """
SELECT trade_date, rank, cluster_id, cluster_key, cluster_name, n_up, max_board, leader_code, leader_open_times,
       hit_codes, surge_codes
FROM market_mainline_daily WHERE trade_date = %(d)s
"""
_SQL_HIST = """
SELECT trade_date, cluster_key, rank, n_up FROM market_mainline_daily
WHERE trade_date = ANY(%(days)s) AND cluster_key = ANY(%(keys)s)
"""


def load_line_burst(
    cur: Any,
    d: date,
    keys: Iterable[str] | None = None,
    *,
    rows: list[dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """数据日 `d` 每条线(或只 `keys`)的读数:{key: {name, rank, cluster_id, n_up, baseline_avg, new_burst, top5_days, streak_tier,
    leader_code, leader_open_times, fronts}}(`cur` = dict_row 游标 · 读失败抛给调用方)."""
    if rows is None:
        cur.execute(_SQL_ROWS_DAY, {"d": d})
        rows = [dict(r) for r in cur.fetchall()]
    want = set(keys) if keys is not None else None
    rows = [r for r in rows if want is None or str(r.get("cluster_key")) in want]
    if not rows:
        return {}
    cur.execute(
        _SQL_DAYS,
        {"d": d, "start": KEY_REGIME_START, "n": max(NEW_BURST_BASELINE_TD, 30)},
    )
    days = [r["trade_date"] for r in cur.fetchall()]
    ks = sorted({str(r["cluster_key"]) for r in rows})
    hist: dict[str, dict[Any, dict[str, Any]]] = {}
    if days:
        cur.execute(_SQL_HIST, {"days": days, "keys": ks})
        for h in cur.fetchall():
            hist.setdefault(str(h["cluster_key"]), {})[h["trade_date"]] = dict(h)
    base_days = days[:NEW_BURST_BASELINE_TD]
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        k = str(r["cluster_key"])
        hk = hist.get(k) or {}
        series = [int((hk.get(x) or {}).get("n_up") or 0) for x in base_days]
        nb, avg = is_new_burst(int(r.get("n_up") or 0), series)
        ranks = [r.get("rank")] + [(hk.get(x) or {}).get("rank") for x in days]
        streak = top5_streak(ranks)
        out[k] = {
            "name": r.get("cluster_name"),
            "rank": r.get("rank"),
            "cluster_id": r.get("cluster_id"),
            "n_up": int(r.get("n_up") or 0),
            "max_board": r.get("max_board"),
            "baseline_avg": avg,
            "baseline_days": len(series),
            "new_burst": nb,
            "top5_days": streak,
            "streak_tier": streak_tier(streak),
            "leader_code": r.get("leader_code"),
            "leader_open_times": r.get("leader_open_times"),
            "fronts": sorted(front_codes(r)),
            "own_hits": sorted(own_hit_codes(r)),
        }
    return out


def new_burst_follower_facts(cur: Any, code: str, as_of: date) -> dict[str, Any] | None:
    """这只票是不是「新爆线的跟风」(读库 · 新爆线跟风默认先验读它 · `prior.new_burst_follower`).

    数据日 = ≤ `as_of` 最近一个主线页日;归属线按一票一源(`home_line.load_homes` · 与主线页同一入口)·
    龙头以研判场裁定为准(`line_leader_ruling` 当天该线最新一条)· 返 None = 没有归属线 / 没有主线页。
    """
    from src.fetch.home_line import LINE_ROW_COLUMNS, load_homes

    cur.execute(
        "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %(t)s",
        {"t": as_of},
    )
    d = (cur.fetchone() or {}).get("d")
    if d is None:
        return None
    cur.execute(
        f"SELECT {LINE_ROW_COLUMNS}, trade_date, max_board, leader_open_times FROM market_mainline_daily "
        "WHERE trade_date = %(d)s",
        {"d": d},
    )
    rows = [dict(r) for r in cur.fetchall()]
    homes = load_homes(cur, rows, [str(code)], d)
    h = homes.get(str(code))
    if h is None or not h.cluster_key:
        return None
    key = str(h.cluster_key)
    info = load_line_burst(cur, d, [key], rows=rows).get(key)
    if not info:
        return None
    ruled: str | None = None
    try:
        with cur.connection.transaction():
            cur.execute(
                "SELECT leader_code FROM line_leader_ruling WHERE trade_date = %(d)s AND cluster_key = %(k)s "
                "ORDER BY created_at DESC LIMIT 1",
                {"d": d, "k": key},
            )
            got = cur.fetchone()
            ruled = str(got["leader_code"]) if got else None
    except Exception as e:  # noqa: BLE001 · 裁定表读不到 ⇒ 用机器龙头
        logger.warning(
            f"line_burst · {key} 庭裁龙头(line_leader_ruling)读失败 ⇒ 前排 / 跟风口径退回机器龙头 · "
            f"{type(e).__name__}: {e!s:.100}"
        )
        ruled = None
    row = next((r for r in rows if str(r.get("cluster_key")) == key), {})
    fronts = front_codes(row, ruled) | set(info.get("fronts") or [])
    return {
        **info,
        "data_day": str(d),
        "line_key": key,
        "line_name": info.get("name"),
        "fronts": sorted(fronts),
        "follower": bool(info.get("new_burst")) and str(code) not in fronts,
    }


def burst_line(info: Mapping[str, Any]) -> str:
    """一行人话读数(纯函数 · 证据包 / 线席共用)."""
    nb = info.get("new_burst")
    tag = (
        f"🆕 新爆线(今天 {info.get('n_up')} 家 ≥ 自身 {info.get('baseline_days')} 日均 {info.get('baseline_avg')} × {NEW_BURST_RATIO:g})"
        if nb
        else (
            "新爆线判不出(前置页日不足)"
            if nb is None
            else f"非新爆线(今天 {info.get('n_up')} 家 · 自身均 {info.get('baseline_avg')})"
        )
    )
    tier = info.get("streak_tier") or "今天不在前五"
    ot = info.get("leader_open_times")
    return f"在榜 {tier}(连续前五 {info.get('top5_days')} 天)· 龙头开板 {ot if ot is not None else '—'} 次 · {tag}"


CHIP_HIGH_WINNER = 80.0
CHIP_LOW_WINNER = 20.0
#: 少于这么多只有筹码读数 ⇒ 不印分布(样本太小)
CHIP_MIN_N = 3


def chip_distribution(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """成员筹码分布(纯函数)· `rows` = [{code, winner_rate(%), close, cost_50pct}]."""
    wr = sorted(float(r["winner_rate"]) for r in rows if r.get("winner_rate") is not None)
    if len(wr) < CHIP_MIN_N:
        return None
    pos = sorted(
        float(r["close"]) / float(r["cost_50pct"]) - 1.0
        for r in rows
        if r.get("close") and r.get("cost_50pct") and float(r["cost_50pct"]) > 0
    )

    def _q(xs: list[float], q: float) -> float:
        i = (len(xs) - 1) * q
        lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
        return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)

    return {
        "n": len(wr),
        "winner_p25": round(_q(wr, 0.25), 1),
        "winner_p50": round(_q(wr, 0.5), 1),
        "winner_p75": round(_q(wr, 0.75), 1),
        "high_share": round(sum(1 for x in wr if x >= CHIP_HIGH_WINNER) / len(wr), 2),
        "low_share": round(sum(1 for x in wr if x <= CHIP_LOW_WINNER) / len(wr), 2),
        "pos_vs_cost50_p50": round(_q(pos, 0.5) * 100, 1) if pos else None,
    }


def load_line_chip_dist(
    cur: Any, d: date, members: Mapping[str, Iterable[str]]
) -> dict[str, dict[str, Any] | None]:
    """{线 key: 成员筹码分布}(dict_row 游标 · 筹码取 ≤ d 最近一日 `chip_cost_tushare_daily` · 收盘取 d 的 `daily_quotes`)."""
    codes = sorted({str(c) for v in members.values() for c in v})
    if not codes:
        return dict.fromkeys(members)
    cur.execute(
        "SELECT DISTINCT ON (c.code) c.code, c.winner_rate::float8 AS winner_rate, c.cost_50pct::float8 AS cost_50pct, "
        "q.close::float8 AS close FROM chip_cost_tushare_daily c "
        "LEFT JOIN daily_quotes q ON q.code = c.code AND q.trade_date = %(d)s "
        "WHERE c.code = ANY(%(codes)s) AND c.trade_date <= %(d)s AND c.trade_date >= %(d)s::date - 10 "
        "ORDER BY c.code, c.trade_date DESC",
        {"d": d, "codes": codes},
    )
    by = {str(r["code"]): dict(r) for r in cur.fetchall()}
    return {k: chip_distribution([by[c] for c in v if c in by]) for k, v in members.items()}


def chip_dist_line(dist: Mapping[str, Any] | None) -> str:
    """一行人话(纯函数 · 标签「线内成员位置与获利盘」= 「用没用」账数研判场引用的那个字)."""
    if not dist:
        return f"线内成员位置与获利盘:有筹码读数的成员 <{CHIP_MIN_N} 只 · 不印分布"
    pos = dist.get("pos_vs_cost50_p50")
    return (
        f"线内成员位置与获利盘(n={dist['n']}):获利盘 p25/p50/p75 = {dist['winner_p25']} / {dist['winner_p50']} / {dist['winner_p75']}% · "
        f"≥{CHIP_HIGH_WINNER:.0f}% 高获利 {dist['high_share']:.0%} · ≤{CHIP_LOW_WINNER:.0f}% 低位 {dist['low_share']:.0%}"
        + (f" · 现价相对成本中位 {pos:+.1f}%" if pos is not None else "")
        + "(读法提示:缩量期低位票更容易被拉、放量期强势高获利盘更容易被拉 · 只有一个 24 天缩量段样本 · 只作判断输入)"
    )


__all__ = [
    "STREAK_CALIB_MIN_N",
    "STREAK_CALIB_TD",
    "STREAK_TIER_BACKGROUND",
    "streak_calibration",
    "CHIP_HIGH_WINNER",
    "CHIP_LOW_WINNER",
    "chip_dist_line",
    "chip_distribution",
    "load_line_chip_dist",
    "KEY_REGIME_START",
    "NEW_BURST_BASELINE_TD",
    "NEW_BURST_MIN_HISTORY_TD",
    "NEW_BURST_MIN_UP",
    "NEW_BURST_RATIO",
    "STREAK_TIERS",
    "TOP5",
    "burst_line",
    "front_codes",
    "is_new_burst",
    "load_line_burst",
    "new_burst_follower_facts",
    "own_hit_codes",
    "streak_tier",
    "top5_streak",
]
