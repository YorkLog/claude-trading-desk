"""线内封板门槛跟线自己的规模比(2026-10-26 用户(略)).

## 为什么

线确认(DEC-303 S3)、冰点放行 ③(DEC-303 M2)、梯队转正家数(`conversion_rule.line_up_min` · 梯队转正已随 DEC-338 退役)原来都是绝对家数(≥8 / ≥6 / 庭写 N):
大线(机器人 · 近 5 日归属涨停峰值 41)封 6 家只是它自己的 15%,小线(峰值 2~5)次日封 6 家的 0/42(近一个月回放)——
量的其实是「这条线今天够不够强」,强不强要跟这条线自己比。

## 门槛

`need(峰值, 此刻, 比例) = max(LINE_SCALE_FLOOR, ⌈比例 × 峰值 × 累积系数(此刻)⌉)`
- 峰值 = 这条线近 `LINE_SCALE_PEAK_DAYS` 个数据日**归属涨停家数**的最大值(一票一源 · 挂名不算 · `line_peaks`)·
  「这条线」跨日按**线的身份**认(`line_identity`):词簇线认词族(机器人词簇每天并进当天重合最多的概念行,宿主簇号跟着换 ——
  10-23 在 #631、10-26 在 #603,而 #603 前两天是「燃料电池」),其余认簇码;按簇号回看会漏掉线换宿主之前的那几天
- 累积系数 = 一天里此刻已封板占当天收盘涨停的中位(`ACCUM_CURVE` · 近一个月 18 个交易日盘中快照)—— 早盘家数还在累积
- 比例 `LINE_SCALE_RATIO` = 0.3(用户 10-26 选(略)· 次日还活着的线一般在峰值的三到五成)· 最低 2 家防「一只票就算一条线」
- 峰值算不出(没有页史的线 / 庭写名字的线)⇒ 调用方退回原绝对兜底(`LINE_CONFIRM_UP_DEFAULT`)
"""

from __future__ import annotations

import math
import time as _time
from collections.abc import Iterable, Mapping, Sequence
from datetime import date as date_type
from datetime import datetime, time
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

LINE_SCALE_RATIO = 0.3
#: 门槛最低几家(防「一只票就算一条线」)
LINE_SCALE_FLOOR = 2
#: 峰值回看几个数据日
LINE_SCALE_PEAK_DAYS = 5
#: 一天里此刻已封板 ÷ 当天收盘涨停(中位 · 2026-09-22 ~ 10-26 · 18 个交易日 · `intraday_limit_watch` 快照 vs `limit_list_daily`)·
#: 09:40 前按 09:40 · 中间线性插值 · 11:25 那点(0.77)比 11:00 低是午前炸板,取不降的包络
ACCUM_CURVE: tuple[tuple[time, float], ...] = (
    (time(9, 40), 0.34),
    (time(9, 50), 0.49),
    (time(10, 0), 0.56),
    (time(10, 15), 0.63),
    (time(10, 30), 0.67),
    (time(11, 0), 0.78),
    (time(11, 30), 0.78),
    (time(13, 15), 0.85),
    (time(13, 45), 0.88),
    (time(14, 15), 0.92),
    (time(14, 45), 0.96),
    (time(15, 0), 1.0),
)


def _mins(t: time) -> int:
    return t.hour * 60 + t.minute


def accum_factor(t: time) -> float:
    """此刻的累积系数(纯函数 · 午休按 11:30 那点 · 线性插值)."""
    m = _mins(t)
    if m <= _mins(ACCUM_CURVE[0][0]):
        return ACCUM_CURVE[0][1]
    for (t0, v0), (t1, v1) in zip(ACCUM_CURVE, ACCUM_CURVE[1:], strict=False):
        a, b = _mins(t0), _mins(t1)
        if m <= b:
            if t0 == time(11, 30):  # 午休:13:00 前按上午收盘
                return v0 if m < 13 * 60 else v0 + (v1 - v0) * (m - 13 * 60) / max(1, b - 13 * 60)
            return v0 + (v1 - v0) * (m - a) / max(1, b - a)
    return 1.0


def need(peak: int | None, now: time, ratio: float | None = None) -> int | None:
    """此刻这条线要多少家封板(纯函数)· 峰值缺 ⇒ None(调用方退回绝对兜底)."""
    if peak is None or peak <= 0:
        return None
    r = LINE_SCALE_RATIO if ratio is None else float(ratio)
    return max(LINE_SCALE_FLOOR, math.ceil(r * int(peak) * accum_factor(now) - 1e-9))


def need_text(peak: int | None, now: time, ratio: float | None = None) -> str:
    """门槛一句(卡面 / 事件行):「须 ≥ 7 家(峰值 41 × 0.3 × 此刻 0.56)」."""
    n = need(peak, now, ratio)
    if n is None:
        return "峰值未知"
    r = LINE_SCALE_RATIO if ratio is None else float(ratio)
    return f"须 ≥ {n} 家(近 {LINE_SCALE_PEAK_DAYS} 日峰值 {peak} × {r:g} × 此刻 {accum_factor(now):.2f} · 最低 {LINE_SCALE_FLOOR})"


# ════════════════════ 峰值(读库 · 进程内按日记忆) ════════════════════

_DAY_MEMO: dict[date_type, tuple[float, list[tuple[int | None, str, int]]]] = {}
_DAY_MEMO_TTL_S = 3600.0


def line_identity(row: Mapping[str, Any]) -> str:
    """跨日认同一条线(纯函数)= **题材键**(🔴 DEC-307 · `market_theme.theme_key_of_row`:新页行就是题材键;旧页的概念行按
    同一规则换算 —— 并入了词簇 `reason:<词>` ⇒ 那个词,其余按真名的题材词);算不出题材(包装行)⇒ 簇码."""
    from src.fetch.market_theme import theme_key_of_row

    return theme_key_of_row(row) or str(row.get("cluster_key") or "")


def home_up_counts(cur: Any, day: date_type) -> dict[int, int]:
    """那一天每条线(簇 id)的归属涨停家数 ⇒ {cluster_id: n}(`day_line_counts` 的簇 id 视图)."""
    return {cid: n for cid, _idt, n in day_line_counts(cur, day) if cid is not None}


def day_line_counts(cur: Any, day: date_type) -> list[tuple[int | None, str, int]]:
    """那一天每一行 ⇒ (簇 id, 线的身份 `line_identity`, 归属涨停家数):页行 `hit_codes[].home` 有归属键就直接数;旧行(DEC-306 前)
    ⇒ 同一把 `home_line.load_homes` 现算(那天的页 + 那天的涨停)· 进程内按日记忆一小时."""
    got = _DAY_MEMO.get(day)
    if got is not None and _time.monotonic() - got[0] <= _DAY_MEMO_TTL_S:
        return list(got[1])
    from src.fetch.home_line import _fetch, load_homes

    rows = _fetch(
        cur,
        "SELECT cluster_id, cluster_key, cluster_name, labels, n_up, hit_codes FROM market_mainline_daily "
        "WHERE trade_date = %(d)s",
        {"d": day},
    )
    n_by_key: dict[str, int] = {}
    keyed = any(
        isinstance(e, dict) and "home" in e for r in rows for e in (r.get("hit_codes") or [])
    )
    if keyed:
        for r in rows:
            ck = str(r.get("cluster_key") or "")
            n_by_key[ck] = sum(
                1
                for e in r.get("hit_codes") or []
                if isinstance(e, dict) and str(e.get("home") or "") == ck
            )
    else:
        ups = [
            str(x["code"])
            for x in _fetch(
                cur,
                "SELECT code FROM limit_list_daily WHERE trade_date = %(d)s AND limit_status = 'U'",
                {"d": day},
            )
        ]
        homes = load_homes(cur, rows, ups, day)
        for c in ups:
            h = homes.get(c)
            if h is not None and h.cluster_key:
                n_by_key[str(h.cluster_key)] = n_by_key.get(str(h.cluster_key), 0) + 1
    res: list[tuple[int | None, str, int]] = [
        (
            int(r["cluster_id"]) if r.get("cluster_id") is not None else None,
            line_identity(r),
            n_by_key.get(str(r.get("cluster_key") or ""), 0),
        )
        for r in rows
    ]
    _DAY_MEMO[day] = (_time.monotonic(), list(res))
    return res


def peaks_by_identity(
    ids: Iterable[int], per_day: Sequence[Sequence[tuple[int | None, str, int]]]
) -> dict[int, int]:
    """纯函数:`per_day` = 新 → 旧每个页日的 `day_line_counts` ⇒ {簇 id: 这条线(按 `line_identity` 跨日认)各页日归属涨停家数的最大值}.
    簇 id 的身份取它最近一次出现的那天;同一天同一身份有几行取最大。"""
    want = {int(x) for x in ids}
    ident: dict[int, str] = {}
    for rows in per_day:
        for cid, idt, _n in rows:
            if cid is not None and cid in want and cid not in ident:
                ident[cid] = idt
    out: dict[int, int] = {}
    for cid, idt in ident.items():
        vals = [n for rows in per_day for _c, i2, n in rows if i2 == idt]
        if vals:
            out[cid] = max(vals)
    return out


def line_peaks(cur: Any, cluster_ids: Iterable[int], d: date_type) -> dict[int, int]:
    """{簇 id: 这条线近 `LINE_SCALE_PEAK_DAYS` 个页日(≤ d)归属涨停家数的最大值}(线跨日按 `line_identity` 认 ·
    读失败 ⇒ 缺键 · 调用方退回绝对兜底)."""
    from src.fetch.home_line import _fetch

    ids = sorted({int(x) for x in cluster_ids if x is not None})
    if not ids:
        return {}
    days = [
        r["trade_date"]
        for r in _fetch(
            cur,
            "SELECT DISTINCT trade_date FROM market_mainline_daily WHERE trade_date <= %(d)s "
            "ORDER BY trade_date DESC LIMIT %(n)s",
            {"d": d, "n": LINE_SCALE_PEAK_DAYS},
        )
    ]
    return peaks_by_identity(ids, [day_line_counts(cur, day) for day in days])


def cluster_id_of(line_key: str | None) -> int | None:
    """授权线 key `mainline:<簇 id>` ⇒ 簇 id(庭写名字的线 `court:<名>` / 盘中新线 ⇒ None)."""
    k = str(line_key or "")
    if k.startswith("mainline:"):
        try:
            return int(k.split(":", 1)[1])
        except ValueError:
            return None
    return None


def now_time(now: datetime | time) -> time:
    return now if isinstance(now, time) else now.time()


def peaks_for_keys(cur: Any, keys: Sequence[str], d: date_type) -> dict[str, int]:
    """{线 key: 峰值}(旧口径入口 · 只认线键里那个号 · 有簇号组的读方用 `peaks_for_lines`)."""
    return peaks_for_lines(cur, {k: line_cluster_ids(k) for k in keys}, d)


def line_cluster_ids(line_key: str | None, cluster_ids: Iterable[Any] | None = None) -> list[int]:
    """一条线的簇号组(纯函数):旧作战计划行写了 `lines[].cluster_ids`(授权线 · 已随 DEC-338 退役)⇒ 用它;旧计划没有 ⇒ 线键里那个号(`mainline:<id>`);都没有 ⇒ []."""
    got: list[int] = []
    for x in cluster_ids or []:
        try:
            got.append(int(x))
        except (TypeError, ValueError):
            continue
    if got:
        return sorted(set(got))
    cid = cluster_id_of(line_key)
    return [cid] if cid is not None else []


def line_identity_from_items(
    ln: Mapping[str, Any], items: Sequence[Mapping[str, Any]]
) -> tuple[str | None, list[int]]:
    """旧作战计划行里一条授权线(已随 DEC-338 退役 · 历史行照读)的 (line_key, 簇号组) —— 写口推出空时从这条线的清单首选补认(纯函数).

    作战计划 `lines[]` 的 `line_key` / `cluster_ids` 写口原只按梯队 `bench` 推(`battle_plan.line_cluster_ids_of`);
    梯队为空的线 ⇒ 都是空 ⇒ 线脉搏认不领盘中簇、线前提复盘判 no_data。🔴 10-29 实证(庭日 10-28):段 B 梯队备料撞额度后重派,
    机器人线清单首选 XXXXXX(`line_key=mainline:492 · cluster_id=N`)而 `lines` 那条 `line_key=null · cluster_ids=[]`。
    已有就原样返回;否则取 `ln.items` 里那几只清单票(清单已随 DEC-338 退役)自带的 `line_key`(多数)与 `cluster_id`(并起来)。
    """
    lk = ln.get("line_key")
    cids = [int(x) for x in ln.get("cluster_ids") or [] if str(x).lstrip("-").isdigit()]
    if lk and cids:
        return str(lk), sorted(set(cids))
    listed = {str(c) for c in ln.get("items") or []}
    mine = [it for it in items if str(it.get("code") or "") in listed]
    keys = [str(it["line_key"]) for it in mine if it.get("line_key")]
    if not lk and keys:
        lk = max(set(keys), key=keys.count)
    if not cids:
        cids = [
            int(it["cluster_id"])
            for it in mine
            if str(it.get("cluster_id") or "").lstrip("-").isdigit()
            and (not lk or str(it.get("line_key") or "") == str(lk))
        ]
    return (str(lk) if lk else None), sorted(set(cids))


def peaks_by_line(
    line_cids: Mapping[str, Sequence[int]], per_day: Sequence[Sequence[tuple[int | None, str, int]]]
) -> dict[str, int]:
    """纯函数:{线: 簇号组} × 新 → 旧每个页日的 `day_line_counts` ⇒ {线: 各页日「这条线的归属涨停家数」的最大值}.
    每个簇号的身份取它最近一次出现的那天(`line_identity`);一天里这条线 = 身份落在这组里的各行之和(一票一源 ⇒ 不重复数)."""
    ident: dict[int, str] = {}
    for rows in per_day:
        for cid, idt, _n in rows:
            if cid is not None and cid not in ident:
                ident[cid] = idt
    out: dict[str, int] = {}
    for key, cids in line_cids.items():
        ids = {ident[c] for c in cids if c in ident}
        if ids:
            out[key] = max(sum(n for _c, i2, n in rows if i2 in ids) for rows in per_day)
    return out


def peaks_for_lines(
    cur: Any, line_cids: Mapping[str, Sequence[int]], d: date_type
) -> dict[str, int]:
    """读库版 `peaks_by_line`(近 `LINE_SCALE_PEAK_DAYS` 个页日 ≤ d)· 读失败 ⇒ 缺键 · 调用方退回绝对兜底."""
    from src.fetch.home_line import _fetch

    if not any(line_cids.values()):
        return {}
    days = [
        r["trade_date"]
        for r in _fetch(
            cur,
            "SELECT DISTINCT trade_date FROM market_mainline_daily WHERE trade_date <= %(d)s "
            "ORDER BY trade_date DESC LIMIT %(n)s",
            {"d": d, "n": LINE_SCALE_PEAK_DAYS},
        )
    ]
    return peaks_by_line(line_cids, [day_line_counts(cur, day) for day in days])


def ratio_of(rule: Mapping[str, Any] | None) -> float | None:
    """转正条件里庭写的比例(`line_up_ratio`)· 没写 ⇒ None."""
    if not isinstance(rule, Mapping) or rule.get("line_up_ratio") is None:
        return None
    try:
        return float(rule["line_up_ratio"])
    except (TypeError, ValueError):
        return None


__all__ = [
    "ACCUM_CURVE",
    "LINE_SCALE_FLOOR",
    "LINE_SCALE_PEAK_DAYS",
    "LINE_SCALE_RATIO",
    "accum_factor",
    "cluster_id_of",
    "day_line_counts",
    "home_up_counts",
    "line_cluster_ids",
    "line_identity",
    "line_peaks",
    "need",
    "need_text",
    "now_time",
    "peaks_by_identity",
    "peaks_by_line",
    "peaks_for_keys",
    "peaks_for_lines",
    "ratio_of",
]
