"""票与板块的跨日读数(全盘复盘 12-03 · 批 1 路 A · 行为表 C1 · C3 · B2 · A1 · 0-LLM · 收盘后全市场一次 · 只追加).

## 它治的病

跨日价格读数(5 / 20 / 60 日涨幅 · 新高 · 位阶 · 均线)夜里证据包与全景页都算了,但不在对象卡、不在成员表,执行官引了写口不认
(设计稿第 1 层「现在怎么做的」)。本模块夜里对全市场算一次落 `stock_cross_day_daily`,白天成员表只把当日部分拼上
(`rel_obj_now_pct` 当拍相对所属对象 · 距离类按此刻价对夜里的锚重算 · 不逐只取 1 分钟线 · M145 · M085);板块的 5 / 20 日成分
等权涨幅落 `board_cross_day_daily`(给 B2 跨日强势板块与 A1 板块趋势度)。

## 口径(前复权 `daily_quotes_qfq` · 上市不足 N 日 ⇒ 对应列空 · 不按已有天数算)

| 列 | 算法 |
|---|---|
| `ret5_pct` / `ret20_pct` | 收盘 ÷ 5 / 20 个交易日前收盘 − 1 |
| `rs5_obj` / `rs20_obj` | 本票 − 所属对象成员等权同窗(对象 = 一票一源归属线 · 没有 ⇒ 主驱动板块 · 成员 <3 ⇒ 空) |
| `rs5_bench` / `rs20_bench` | 本票 − 中证1000 同窗 |
| `new_high20` / `new_high60` | 收盘 ≥ 近 20 / 60 个交易日(含当天)最高收盘 |
| `above_rising_ma20` | 收盘 > MA20 ∧ MA20 > 5 个交易日前的 MA20 |
| `dist_wave_start_pct` | 锚 = 近 20 日最低收盘之后第一个「收盘突破前 20 日最高收盘」的那天收盘 · 没有 ⇒ 近 20 日最低收盘 · 近 20 日点火过的涨停票 = 点火位 |
| `dist_ma20_pct` · `pos20` | 收盘距 MA20 · (收盘 − 20 日最低)÷(20 日最高 − 最低) |
| `elastic_tags` | `20cm`(板幅 ≥20%)· `small_cap`(总市值 < 80 亿)· `atr_high`(自身 ATR% 在全市场上尾 20%)—— 只印 · 不当排序键 |

⚠️ 读数不是闸(红线 8)。
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

STOCK_TABLE = "stock_cross_day_daily"
BOARD_TABLE = "board_cross_day_daily"
#: 锚的三种(迁移 0355 CHECK 同一份)
WAVE_ANCHOR_KINDS: tuple[str, ...] = ("breakout", "low20", "ignition")
#: 跨日读数白天最多沿用几个交易日(行为表 C1「最多沿用 1 个交易日 · 再旧 ⇒ 空」)
CARRY_MAX_TD = 1
#: 夜里读多少根日线(60 日新高要 60 根 · 波段锚要 40 根 · 留余量)
WINDOW_TD = 61
#: 窗口长度(A 类方法句)
N_SHORT = 5
N_MID = 20
N_LONG = 60
#: 波段锚:近 N_MID 日最低之后第一个收盘突破「前 N_MID 日最高收盘」的那天(行为表 C3)
#: 涨停票用点火位:点火日在近 N_MID 个交易日内(`stock_structure_price.ignition_date`)
#: 对象成员少于它 ⇒ rs*_obj 空(行为表 C1 边界 · 与线成员 <3 同一个数)
OBJ_MIN_MEMBERS = 3
#: 弹性读数:小市值线(亿 · 与 `cluster.core_pool` 弹性「小市值 <80 亿」同一个数)· ATR% 全市场上尾分位(B 类起步值)
SMALL_CAP_YI = 80.0
ATR_HIGH_PCTILE = 0.80
#: 当日涨幅过线(A1 宽度 · B1 · 板块过线占比 · B 类起步值 · 10cm ≥5% · 20cm / 30cm ≥8%)
OVER_LINE_PCT_10CM = 5.0
OVER_LINE_PCT_20CM = 8.0
#: 板块跨日强势:5 日与 20 日成分等权涨幅都在全部板块的前这一比例(B 类起步值 · 行为表 B2 ④「前 10%」)
BOARD_STRONG_TOP_SHARE = 0.10
#: 板块趋势度:当日过线占比 ≥ 全部板块当日过线占比的这一分位(B 类起步值 · 行为表 A1「起步值 p80」)
BOARD_TREND_OVER_PCTILE = 0.80
#: 板块成分至少几只才算(与 S0 板块强度榜「成分 ≥10」同一个数)
BOARD_MIN_MEMBERS = 10
#: 中证1000(benchmark_quotes 码)
BENCH_CODE = "000852"

_CN_CLOSE = time(15, 30)


# ═════════════════════ 纯函数 ═════════════════════


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def over_line_pct(code: str, name: str = "", on: date | None = None) -> float:
    """这只票的「涨幅过线」门槛(%):板幅 ≥20% ⇒ 8 · 其余 ⇒ 5(纯函数 · 板幅认不出按 10cm)."""
    from src.db.ignition import board_limit_pct_from_code

    bp = board_limit_pct_from_code(str(code), name or "", on)
    return OVER_LINE_PCT_20CM if (bp is not None and bp >= 0.2 - 1e-9) else OVER_LINE_PCT_10CM


def ret_n(closes: Sequence[float], n: int) -> float | None:
    """收盘序列(旧 → 新)的 n 日涨幅 %(纯函数 · 不足 n + 1 根 ⇒ None)."""
    if len(closes) < n + 1 or closes[-(n + 1)] <= 0:
        return None
    return round((closes[-1] / closes[-(n + 1)] - 1.0) * 100.0, 4)


def wave_anchor(
    closes: Sequence[float], *, ignition: float | None = None
) -> tuple[float | None, str | None, int | None]:
    """这一波起点(纯函数 · 收盘按时间正序)⇒ (锚价, 锚类别, 锚下标).

    涨停票(`ignition` 给了)⇒ 点火位;否则:近 20 日最低收盘那天之后,第一个收盘高于它之前 20 日最高收盘的那天 = 突破日 ⇒ 它的收盘;
    没有突破日 ⇒ 近 20 日最低收盘;不足 20 根 ⇒ (None, None, None)。"""
    if ignition is not None and ignition > 0:
        return float(ignition), "ignition", None
    n = len(closes)
    if n < N_MID:
        return None, None, None
    lo_i = min(range(n - N_MID, n), key=lambda i: (closes[i], -i))
    for j in range(lo_i + 1, n):
        if j - N_MID < 0:
            continue
        prev_hi = max(closes[j - N_MID : j])
        if closes[j] > prev_hi:
            return float(closes[j]), "breakout", j
    return float(closes[lo_i]), "low20", lo_i


def stock_readings(
    bars: Sequence[Mapping[str, Any]],
    *,
    ignition: float | None = None,
) -> dict[str, Any]:
    """一只票的跨日读数(纯函数 · bars 按日期正序 · 每根 {high, low, close})."""
    closes = [float(b["close"]) for b in bars if _f(b.get("close")) is not None]
    out: dict[str, Any] = {
        "ret5_pct": ret_n(closes, N_SHORT),
        "ret20_pct": ret_n(closes, N_MID),
        "new_high20": None,
        "new_high60": None,
        "above_rising_ma20": None,
        "dist_ma20_pct": None,
        "pos20": None,
        "dist_wave_start_pct": None,
        "wave_anchor_kind": None,
        "close": closes[-1] if closes else None,
        "ma20": None,
        "low20": None,
        "high20": None,
        "wave_anchor_price": None,
    }
    if not closes:
        return out
    c = closes[-1]
    if len(closes) >= N_MID:
        out["new_high20"] = c >= max(closes[-N_MID:])
        ma20 = sum(closes[-N_MID:]) / N_MID
        out["ma20"] = round(ma20, 4)
        out["dist_ma20_pct"] = round((c / ma20 - 1.0) * 100.0, 4) if ma20 > 0 else None
        tail = [b for b in bars if _f(b.get("close")) is not None][-N_MID:]
        hi = max(_f(b.get("high")) or float(b["close"]) for b in tail)
        lo = min(_f(b.get("low")) or float(b["close"]) for b in tail)
        out["high20"], out["low20"] = round(hi, 4), round(lo, 4)
        out["pos20"] = round((c - lo) / (hi - lo), 4) if hi > lo else None
    if len(closes) >= N_MID + N_SHORT:
        ma20_prev = sum(closes[-(N_MID + N_SHORT) : -N_SHORT]) / N_MID
        out["above_rising_ma20"] = bool(out["ma20"] is not None and c > out["ma20"] > ma20_prev)
    if len(closes) >= N_LONG:
        out["new_high60"] = c >= max(closes[-N_LONG:])
    a, kind, _i = wave_anchor(closes, ignition=ignition)
    if a is not None and a > 0:
        out["wave_anchor_price"] = round(a, 4)
        out["wave_anchor_kind"] = kind
        out["dist_wave_start_pct"] = round((c / a - 1.0) * 100.0, 4)
    return out


def now_distances(nightly: Mapping[str, Any], price: float | None) -> dict[str, float | None]:
    """白天按此刻价对夜里的锚重算距离类读数(纯函数 · 「当日部分拼上」)⇒ {dist_wave_start_pct, dist_ma20_pct, pos20}."""
    out: dict[str, float | None] = {
        "dist_wave_start_pct": _f(nightly.get("dist_wave_start_pct")),
        "dist_ma20_pct": _f(nightly.get("dist_ma20_pct")),
        "pos20": _f(nightly.get("pos20")),
    }
    if price is None or price <= 0:
        return out
    a = _f(nightly.get("wave_anchor_price"))
    if a and a > 0:
        out["dist_wave_start_pct"] = round((price / a - 1.0) * 100.0, 4)
    m = _f(nightly.get("ma20"))
    if m and m > 0:
        out["dist_ma20_pct"] = round((price / m - 1.0) * 100.0, 4)
    lo, hi = _f(nightly.get("low20")), _f(nightly.get("high20"))
    if lo is not None and hi is not None:
        lo2, hi2 = min(lo, price), max(hi, price)
        out["pos20"] = round((price - lo2) / (hi2 - lo2), 4) if hi2 > lo2 else None
    return out


def quantile(xs: Sequence[float], q: float) -> float | None:
    from src.analytics.object_price import quantile as _q

    return _q(xs, q)


def atr_pct(bars: Sequence[Mapping[str, Any]], n: int = N_MID) -> float | None:
    """自身 ATR%(近 n 根真实波幅均值 ÷ 收盘 · 纯函数 · 不足 n + 1 根 ⇒ None)."""
    bs = [b for b in bars if _f(b.get("close")) is not None]
    if len(bs) < n + 1:
        return None
    trs = []
    for i in range(len(bs) - n, len(bs)):
        h = _f(bs[i].get("high")) or float(bs[i]["close"])
        lo = _f(bs[i].get("low")) or float(bs[i]["close"])
        pc = float(bs[i - 1]["close"])
        trs.append(max(h - lo, abs(h - pc), abs(lo - pc)))
    c = float(bs[-1]["close"])
    return round(100.0 * sum(trs) / len(trs) / c, 4) if c > 0 else None


def elastic_tags(
    code: str, name: str, *, mcap_yi: float | None, atr: float | None, atr_hi: float | None
) -> list[str]:
    """弹性读数(纯函数 · 只印 · 不当排序键 · SEG2-CHECKS §1:静态特征挑不出右尾)."""
    tags: list[str] = []
    if over_line_pct(code, name) >= OVER_LINE_PCT_20CM:
        tags.append("20cm")
    if mcap_yi is not None and mcap_yi < SMALL_CAP_YI:
        tags.append("small_cap")
    if atr is not None and atr_hi is not None and atr >= atr_hi:
        tags.append("atr_high")
    return tags


# ═════════════════════ 读库 ═════════════════════

_SQL_CODES_DAY = (
    "SELECT DISTINCT code FROM daily_quotes WHERE trade_date = %(d)s AND close IS NOT NULL"
)
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
_SQL_MCAP = "SELECT code, mcap_yi::float8 AS mcap FROM daily_quotes_qfq WHERE trade_date = %(d)s AND code = ANY(%(codes)s)"
_SQL_IGNITION = """
SELECT DISTINCT ON (code) code, ignition_price::float8 AS ip, ignition_date FROM stock_structure_price
 WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
 ORDER BY code, asof DESC
"""
_SQL_BENCH = """
SELECT trade_date, close::float8 AS close FROM benchmark_quotes
 WHERE code = %(c)s AND trade_date <= %(d)s ORDER BY trade_date DESC LIMIT %(n)s
"""
_SQL_DRIVERS = """
SELECT DISTINCT ON (code) code, driver_code, driver_name FROM stock_main_driver_daily
 WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d0)s AND has_driver
 ORDER BY code, trade_date DESC
"""
_SQL_BOARDS = """
SELECT i.ts_code AS code, i.name, i.type, array_agg(DISTINCT m.code) AS members
  FROM ths_concept_index i JOIN ths_concept_member m ON m.concept_code = i.ts_code
 GROUP BY i.ts_code, i.name, i.type
"""
_SQL_INSERT_STOCK = """
INSERT INTO stock_cross_day_daily (trade_date, code, obj_key, ret5_pct, ret20_pct, rs5_obj, rs20_obj, rs5_bench,
       rs20_bench, new_high20, new_high60, above_rising_ma20, dist_wave_start_pct, wave_anchor_kind, wave_anchor_date,
       dist_ma20_pct, pos20, elastic_tags, close, ma20, low20, high20, wave_anchor_price, cell_missing)
VALUES (%(trade_date)s, %(code)s, %(obj_key)s, %(ret5_pct)s, %(ret20_pct)s, %(rs5_obj)s, %(rs20_obj)s, %(rs5_bench)s,
       %(rs20_bench)s, %(new_high20)s, %(new_high60)s, %(above_rising_ma20)s, %(dist_wave_start_pct)s,
       %(wave_anchor_kind)s, %(wave_anchor_date)s, %(dist_ma20_pct)s, %(pos20)s, %(elastic_tags)s, %(close)s, %(ma20)s,
       %(low20)s, %(high20)s, %(wave_anchor_price)s, %(cell_missing)s::jsonb)
"""
_SQL_INSERT_BOARD = """
INSERT INTO board_cross_day_daily (trade_date, board_code, board_name, board_kind, n_members, rs5, rs20, over_share,
       rank5, rank20, strong, trend)
VALUES (%(trade_date)s, %(board_code)s, %(board_name)s, %(board_kind)s, %(n_members)s, %(rs5)s, %(rs20)s,
       %(over_share)s, %(rank5)s, %(rank20)s, %(strong)s, %(trend)s)
"""
_SQL_READ = """
SELECT DISTINCT ON (code) * FROM stock_cross_day_daily
 WHERE code = ANY(%(codes)s) AND trade_date = ANY(%(days)s)
 ORDER BY code, trade_date DESC, computed_at DESC, id DESC
"""


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _bars_by_code(
    conn: Any, codes: Sequence[str], days: Sequence[date]
) -> dict[str, list[dict[str, Any]]]:
    from src.analytics.object_price import load_bars

    raw = load_bars(conn, codes, days)
    return {c: [v[d] for d in sorted(v)] for c, v in raw.items()}


def _bench_rets(conn: Any, d: date) -> tuple[float | None, float | None]:
    got = _rows(conn, _SQL_BENCH, {"c": BENCH_CODE, "d": d, "n": N_MID + 1})
    closes = [float(r["close"]) for r in reversed(got) if r.get("close") is not None]
    if not got or got[0]["trade_date"] != d:
        return None, None
    return ret_n(closes, N_SHORT), ret_n(closes, N_MID)


def _homes(conn: Any, codes: Sequence[str], d: date) -> dict[str, str]:
    """全市场一票一源归属(夜里那份 · 截至 d 收盘后)⇒ {码: 线键}(读失败 ⇒ {} · rs*_obj 退主驱动板块)."""
    from src.fetch.home_line import CN_TZ, homes_asof

    try:
        with conn.transaction():
            hs = homes_asof(conn, codes, datetime.combine(d, _CN_CLOSE, tzinfo=CN_TZ))
    except Exception as e:  # noqa: BLE001 · 归属读不到 ⇒ 只用主驱动板块
        logger.warning(f"cross_day · 一票一源归属读不到 · {type(e).__name__}: {e!s:.100}")
        return {}
    return {c: str(h.cluster_key) for c, h in hs.items() if getattr(h, "cluster_key", None)}


# rule:readings.cross_day
def build_cross_day(conn: Any, d: date) -> dict[str, Any]:
    """收盘后全市场票的跨日读数(只追加 · 同日重跑另起一行)⇒ 回执 {n_codes, written, n_obj, errors}。不 commit."""
    from src.analytics.object_price import trading_days_upto

    out: dict[str, Any] = {"n_codes": 0, "written": 0, "n_obj": 0, "errors": {}}
    days = trading_days_upto(conn, d, WINDOW_TD)
    if not days or days[-1] != d:
        out["errors"]["calendar"] = f"{d} 不是交易日或日历缺"
        return out
    codes = sorted(str(r["code"]) for r in _rows(conn, _SQL_CODES_DAY, {"d": d}))
    out["n_codes"] = len(codes)
    if not codes:
        return out
    bars = _bars_by_code(conn, codes, days)
    names = {
        str(r["code"]): str(r.get("name") or "") for r in _rows(conn, _SQL_NAMES, {"codes": codes})
    }
    mcap = {
        str(r["code"]): _f(r.get("mcap")) for r in _rows(conn, _SQL_MCAP, {"d": d, "codes": codes})
    }
    win = days[-N_MID:]
    ign = {
        str(r["code"]): _f(r.get("ip"))
        for r in _rows(conn, _SQL_IGNITION, {"codes": codes, "d": d})
        if r.get("ignition_date") is not None and r["ignition_date"] >= win[0] and _f(r.get("ip"))
    }
    b5, b20 = _bench_rets(conn, d)
    per: dict[str, dict[str, Any]] = {}
    atrs: dict[str, float] = {}
    for c in codes:
        bs = list(bars.get(c) or [])
        if not bs or bs[-1].get("trade_date") != d:
            continue
        per[c] = stock_readings(bs, ignition=ign.get(c))
        # atr_pct 要「新到旧」(最新在前 · 见其 docstring);bs 是旧到新 ⇒ 倒过来再算(12-04 收尾:原先算成窗口最早那 20 天、前收错用次日收盘)
        a = atr_pct(list(reversed(bs)))
        if a is not None:
            atrs[c] = a
    atr_hi = quantile(list(atrs.values()), ATR_HIGH_PCTILE)
    # 所属对象:一票一源归属线 · 没有 ⇒ 主驱动板块(近 3 个交易日内有的)
    homes = _homes(conn, list(per), d)
    d0 = days[-3] if len(days) >= 3 else days[0]
    drivers = {
        str(r["code"]): (f"board:{r['driver_name']}", str(r["driver_code"]))
        for r in _rows(conn, _SQL_DRIVERS, {"codes": list(per), "d": d, "d0": d0})
        if r.get("driver_name")
    }
    obj_of: dict[str, str] = {}
    members: dict[str, set[str]] = {}
    for c in per:
        if c in homes:
            obj_of[c] = homes[c]
            members.setdefault(homes[c], set()).add(c)
    board_codes = {bk: bc for _c, (bk, bc) in drivers.items()}
    if board_codes:
        cons: dict[str, set[str]] = {}
        for r in _rows(
            conn,
            "SELECT concept_code, code FROM ths_concept_member WHERE concept_code = ANY(%(b)s)",
            {"b": sorted(set(board_codes.values()))},
        ):
            cons.setdefault(str(r["concept_code"]), set()).add(str(r["code"]))
        for bk, bc in board_codes.items():
            members.setdefault(bk, set()).update(cons.get(bc) or set())
    for c, (bk, _bc) in drivers.items():
        obj_of.setdefault(c, bk)
    eq: dict[str, tuple[float | None, float | None]] = {}
    for okey, mem in members.items():
        r5 = [per[m]["ret5_pct"] for m in mem if m in per and per[m]["ret5_pct"] is not None]
        r20 = [per[m]["ret20_pct"] for m in mem if m in per and per[m]["ret20_pct"] is not None]
        eq[okey] = (
            sum(r5) / len(r5) if len(r5) >= OBJ_MIN_MEMBERS else None,
            sum(r20) / len(r20) if len(r20) >= OBJ_MIN_MEMBERS else None,
        )
    rows: list[dict[str, Any]] = []
    for c, r in per.items():
        k = obj_of.get(c)
        e5, e20 = eq.get(k, (None, None)) if k else (None, None)
        miss: dict[str, str] = {}
        rs5o = (
            round(r["ret5_pct"] - e5, 4) if r["ret5_pct"] is not None and e5 is not None else None
        )
        rs20o = (
            round(r["ret20_pct"] - e20, 4)
            if r["ret20_pct"] is not None and e20 is not None
            else None
        )
        if k is None:
            miss["rs5_obj"] = miss["rs20_obj"] = "not_applicable"
        elif rs5o is None:
            miss["rs5_obj"] = "not_collected"
        rows.append(
            {
                **{x: r[x] for x in r},
                "trade_date": d,
                "code": c,
                "obj_key": k,
                "rs5_obj": rs5o,
                "rs20_obj": rs20o,
                "rs5_bench": round(r["ret5_pct"] - b5, 4)
                if r["ret5_pct"] is not None and b5 is not None
                else None,
                "rs20_bench": round(r["ret20_pct"] - b20, 4)
                if r["ret20_pct"] is not None and b20 is not None
                else None,
                "wave_anchor_date": None,
                "elastic_tags": elastic_tags(
                    c, names.get(c, ""), mcap_yi=mcap.get(c), atr=atrs.get(c), atr_hi=atr_hi
                ),
                "cell_missing": json.dumps(miss, ensure_ascii=False),
            }
        )
    with conn.cursor() as cur:
        cur.executemany(_SQL_INSERT_STOCK, rows)
    out["written"] = len(rows)
    out["n_obj"] = sum(1 for x in rows if x["obj_key"])
    return out


def board_rows(
    boards: Sequence[Mapping[str, Any]],
    per: Mapping[str, Mapping[str, Any]],
    pct_today: Mapping[str, float | None],
    over_line: Mapping[str, float],
    d: date,
) -> list[dict[str, Any]]:
    """全部板块的跨日强度行(纯函数):成分 ≥ `BOARD_MIN_MEMBERS` · 5 / 20 日成分等权涨幅 · 过线占比 · 名次 · 跨日强势 · 趋势度."""
    rows: list[dict[str, Any]] = []
    for b in boards:
        mem = [str(c) for c in (b.get("members") or [])]
        if len(mem) < BOARD_MIN_MEMBERS:
            continue
        r5 = [per[m]["ret5_pct"] for m in mem if m in per and per[m].get("ret5_pct") is not None]
        r20 = [per[m]["ret20_pct"] for m in mem if m in per and per[m].get("ret20_pct") is not None]
        pts = [(m, pct_today.get(m)) for m in mem if pct_today.get(m) is not None]
        over = (
            sum(1 for m, p in pts if p is not None and p >= over_line.get(m, OVER_LINE_PCT_10CM))
            / len(pts)
            if pts
            else None
        )
        rows.append(
            {
                "trade_date": d,
                "board_code": str(b["code"]),
                "board_name": str(b.get("name") or b["code"]),
                "board_kind": b.get("type"),
                "n_members": len(mem),
                "rs5": round(sum(r5) / len(r5), 4) if len(r5) >= OBJ_MIN_MEMBERS else None,
                "rs20": round(sum(r20) / len(r20), 4) if len(r20) >= OBJ_MIN_MEMBERS else None,
                "over_share": round(over, 4) if over is not None else None,
            }
        )
    n = len(rows)
    top = max(1, math.ceil(BOARD_STRONG_TOP_SHARE * n)) if n else 0
    for key, rk in (("rs5", "rank5"), ("rs20", "rank20")):
        ordered = sorted(
            (r for r in rows if r[key] is not None), key=lambda r: (-r[key], r["board_code"])
        )
        for i, r in enumerate(ordered, start=1):
            r[rk] = i
    over_hi = quantile(
        [r["over_share"] for r in rows if r["over_share"] is not None], BOARD_TREND_OVER_PCTILE
    )
    for r in rows:
        r.setdefault("rank5", None)
        r.setdefault("rank20", None)
        r["strong"] = bool(
            r["rank5"] is not None
            and r["rank20"] is not None
            and r["rank5"] <= top
            and r["rank20"] <= top
        )
        r["trend"] = bool(
            r["strong"]
            and r["over_share"] is not None
            and over_hi is not None
            and r["over_share"] >= over_hi
        )
    return rows


# rule:board.first_class_object
def build_board_cross_day(conn: Any, d: date) -> dict[str, Any]:
    """收盘后全部板块(成分 ≥10)的跨日强度(只追加)⇒ 回执 {n_boards, written, n_strong, n_trend}。不 commit."""
    from src.analytics.object_price import trading_days_upto

    out: dict[str, Any] = {"n_boards": 0, "written": 0, "n_strong": 0, "n_trend": 0}
    days = trading_days_upto(conn, d, N_MID + 1)
    if not days or days[-1] != d:
        out["error"] = f"{d} 不是交易日或日历缺"
        return out
    boards = _rows(conn, _SQL_BOARDS, {})
    codes = sorted({str(c) for b in boards for c in (b.get("members") or [])})
    bars = _bars_by_code(conn, codes, days)
    names = {
        str(r["code"]): str(r.get("name") or "") for r in _rows(conn, _SQL_NAMES, {"codes": codes})
    }
    per: dict[str, dict[str, Any]] = {}
    pct: dict[str, float | None] = {}
    for c, bs in bars.items():
        if not bs or bs[-1].get("trade_date") != d:
            continue
        closes = [float(b["close"]) for b in bs if _f(b.get("close")) is not None]
        per[c] = {"ret5_pct": ret_n(closes, N_SHORT), "ret20_pct": ret_n(closes, N_MID)}
        pct[c] = ret_n(closes, 1)
    ol = {c: over_line_pct(c, names.get(c, ""), d) for c in per}
    rows = board_rows(boards, per, pct, ol, d)
    out["n_boards"] = len(rows)
    with conn.cursor() as cur:
        cur.executemany(_SQL_INSERT_BOARD, rows)
    out["written"] = len(rows)
    out["n_strong"] = sum(1 for r in rows if r["strong"])
    out["n_trend"] = sum(1 for r in rows if r["trend"])
    return out


def allowed_days(conn: Any, as_of: datetime) -> list[date]:
    """白天能用哪几晚的版本:as_of 之前最近 `CARRY_MAX_TD + 1` 个交易日(新 → 旧)."""
    from src.analytics.object_price import trading_days_upto

    d = as_of.date()
    got = trading_days_upto(conn, d, CARRY_MAX_TD + 1, inclusive=False)
    return sorted(got, reverse=True)


# rule:readings.cross_day
def cross_day_for(conn: Any, codes: Iterable[str], as_of: datetime) -> dict[str, dict[str, Any]]:
    """白天读跨日读数(as_of 之前最近一晚 · 最多沿用 `CARRY_MAX_TD` 个交易日 · 再旧 ⇒ 不给)⇒
    {码: {列…, asof, stale_td}}(stale_td = 0 用的是上一交易日那晚 · 1 = 沿用了前一晚)."""
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    days = allowed_days(conn, as_of)
    if not days:
        return {}
    out: dict[str, dict[str, Any]] = {}
    try:
        with conn.transaction():
            got = _rows(conn, _SQL_READ, {"codes": cs, "days": days})
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 跨日读数缺(成员表印缺 · 不当 0)
        logger.warning(f"cross_day · 读不到 · {type(e).__name__}: {e!s:.100}")
        return {}
    for r in got:
        r["asof"] = r["trade_date"]
        r["stale_td"] = days.index(r["trade_date"]) if r["trade_date"] in days else None
        out[str(r["code"])] = r
    return out


def job_cross_day(d: date | None = None) -> dict[str, Any]:
    """夜作业入口(收盘后):票与板块两张表一起算 · 提交(调度器那一班 = `job_cross_day_readings` · 补数可带日期直调)."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    day = d or today_cn()
    with db_session() as conn:
        res = {"stock": build_cross_day(conn, day), "board": build_board_cross_day(conn, day)}
        conn.commit()
    return res


@scheduled_job(
    trigger="cron",
    operation="cross_day_readings",  # 字面量:job_registration_drift 静态扫 operation= 字面
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=19,
    minute=45,
)
def job_cross_day_readings() -> dict[str, Any]:
    """19:45 交易日 · 票与板块跨日读数(上游 15:30 收盘行情与复权因子 · 必须早于 20:05 主驱动 · 它的跨日强势层读这里)."""
    try:
        return job_cross_day()
    except Exception as e:  # noqa: BLE001 · 硬崩转软失败告警,不拖垮调度器
        logger.exception("cross_day_readings · 19:45 失败")
        return {"status": "error", "error": f"{type(e).__name__}: {str(e)[:180]}"}


__all__ = [
    "BOARD_STRONG_TOP_SHARE",
    "BOARD_TABLE",
    "BOARD_TREND_OVER_PCTILE",
    "CARRY_MAX_TD",
    "OVER_LINE_PCT_10CM",
    "OVER_LINE_PCT_20CM",
    "STOCK_TABLE",
    "WAVE_ANCHOR_KINDS",
    "allowed_days",
    "atr_pct",
    "board_rows",
    "build_board_cross_day",
    "build_cross_day",
    "cross_day_for",
    "elastic_tags",
    "job_cross_day",
    "job_cross_day_readings",
    "now_distances",
    "over_line_pct",
    "ret_n",
    "stock_readings",
    "wave_anchor",
]
