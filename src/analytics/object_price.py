"""对象的价格读数(全盘复盘 12-03 · 批 1 路 A · 行为表 B3「价」一类 · B4 篮子 · 0-LLM).

一个对象(原因词线 · 题材簇 · 板块 · 持仓篮子)= 一组成员票。本模块只做两件事:
① 成员等权指数(以 `EQ_BASE_TD` 个交易日前收盘 = 100 · 前复权 `daily_quotes_qfq` · 成员按当天 · 日 OHLC 取成员各自
   高 / 低 / 收对基准收盘之比的等权均值)及其 5 日均线 · 近 10 日高点 · ATR20;
② 对象自己近 20 个交易日同一时刻上涨占比的滚动下尾(`up_floor` · 历史 < `UP_FLOOR_MIN_DAYS` 日 ⇒ 起步值)。
产出 `line_state.PriceDay`(「价」一类的输入 · 判法在 `line_state.price_class`)。纯函数在前、读库在后。

⚠️ 只出读数(红线 8)· 读不到写 None(价类记「缺」· 不当「不成立」· M140 / M047 的教训)。
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row

#: 等权指数的基准:几个交易日前收盘 = 100(行为表 B3「以 20 个交易日前为 100」· A 类方法句)
EQ_BASE_TD = 20
#: 指数窗口要多少根(基准日之前再留 10 根 ⇒ ATR20 有 20 根真实波幅 · MA5 / 近 10 日高有数)
EQ_WINDOW_TD = 31
#: 均线 / 高点 / ATR 窗口(行为表 B3:跌破 5 日均线 · 自近 10 日高点回撤 > k × ATR20 · A 类方法句)
EQ_MA_N = 5
EQ_HIGH_N = 10
EQ_ATR_N = 20
#: ATR 至少几根真实波幅才算(不足 ⇒ 回撤那一半判不了 · 不当不成立)
EQ_ATR_MIN_N = 5
#: 回撤门槛倍数 k(行为表 B3 · B 类起步值 1.5 · 判据五件 `object_price.PRICE_ATR_K`)
PRICE_ATR_K = 1.5
#: 上涨占比下尾:分位 · 回看 · 历史不足时的起步值(行为表 B3:起步值 p20 · 历史 <10 日 ⇒ 40%)
UP_FLOOR_PCTILE = 0.20
UP_FLOOR_LOOKBACK_TD = 20
UP_FLOOR_MIN_DAYS = 10
UP_FLOOR_START = 40.0
#: 口径标记(依据句 / machine_basis 里印)
FLOOR_ROLLING = "rolling"
FLOOR_START = "start"


# ═════════════════════ 纯函数 ═════════════════════


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def quantile(xs: Sequence[float], q: float) -> float | None:
    """线性插值分位(纯函数 · 空 ⇒ None)."""
    v = sorted(float(x) for x in xs if _f(x) is not None)
    if not v:
        return None
    if len(v) == 1:
        return v[0]
    pos = q * (len(v) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def up_floor_of(history: Sequence[float | None]) -> tuple[float, str, int]:
    """对象自己近 20 日同一时刻上涨占比的下尾(纯函数)⇒ (门槛 0~100, 口径, 样本日数) · 不足 `UP_FLOOR_MIN_DAYS` ⇒ 起步值."""
    xs = [v for v in (_f(x) for x in history) if v is not None][:UP_FLOOR_LOOKBACK_TD]
    if len(xs) < UP_FLOOR_MIN_DAYS:
        return UP_FLOOR_START, FLOOR_START, len(xs)
    q = quantile(xs, UP_FLOOR_PCTILE)
    return (round(float(q), 4) if q is not None else UP_FLOOR_START), FLOOR_ROLLING, len(xs)


def eq_index_bars(
    bars: Mapping[str, Mapping[date, Mapping[str, Any]]],
    days: Sequence[date],
    members: Iterable[str],
    *,
    base_day: date | None = None,
    today: date | None = None,
    today_quotes: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[tuple[date, float, float, float]]:
    """成员等权指数日线(纯函数)⇒ [(日, 高, 低, 收)](旧 → 新)· 基准 = `base_day` 收盘(缺省 = days 倒数第 `EQ_BASE_TD + 1` 个)= 100.

    `bars` = {码: {日: {high, low, close}}}(前复权)· 一只票只在它有基准收盘的那天起进指数;某天没行情(停牌)那天不计它。
    `today` + `today_quotes` ⇒ 末尾追加盘中这一根(现价 / 日内高低 · 逐票快照)。一只能算的成员都没有的那天不出这一根。"""
    ds = list(days)
    if not ds:
        return []
    if base_day is None:
        base_day = ds[-(EQ_BASE_TD + 1)] if len(ds) > EQ_BASE_TD else ds[0]
    mem = sorted({str(c) for c in members if c})
    base: dict[str, float] = {}
    for c in mem:
        b = _f(((bars.get(c) or {}).get(base_day) or {}).get("close"))
        if b is not None and b > 0:
            base[c] = b
    out: list[tuple[date, float, float, float]] = []
    for d in ds:
        hs: list[float] = []
        ls: list[float] = []
        cs: list[float] = []
        for c, b in base.items():
            r = (bars.get(c) or {}).get(d)
            cl = _f((r or {}).get("close"))
            if cl is None or cl <= 0:
                continue
            hi = _f((r or {}).get("high")) or cl
            lo = _f((r or {}).get("low")) or cl
            cs.append(cl / b)
            hs.append(hi / b)
            ls.append(lo / b)
        if cs:
            n = len(cs)
            out.append((d, 100.0 * sum(hs) / n, 100.0 * sum(ls) / n, 100.0 * sum(cs) / n))
    if today is not None and today_quotes is not None:
        hs, ls, cs = [], [], []
        for c, b in base.items():
            q = today_quotes.get(c) or {}
            if q.get("trade_status") not in (None, "", "交易"):
                continue
            px = _f(q.get("price"))
            if px is None or px <= 0:
                continue
            # 盘中快照的价是不复权的;前复权最新一根 ≡ 原价(evidence_pack 口径)⇒ 今天直接比基准(基准按最新因子复权)
            cs.append(px / b)
            hs.append((_f(q.get("high")) or px) / b)
            ls.append((_f(q.get("low")) or px) / b)
        if cs:
            n = len(cs)
            out.append((today, 100.0 * sum(hs) / n, 100.0 * sum(ls) / n, 100.0 * sum(cs) / n))
    return out


def index_stats(idx: Sequence[tuple[date, float, float, float]]) -> dict[str, float | None]:
    """指数日线 ⇒ {eq_index, eq_ma5, eq_high10, eq_atr20, n_bars}(纯函数 · 不足的格写 None)."""
    if not idx:
        return {"eq_index": None, "eq_ma5": None, "eq_high10": None, "eq_atr20": None, "n_bars": 0}
    closes = [x[3] for x in idx]
    now = closes[-1]
    ma5 = sum(closes[-EQ_MA_N:]) / EQ_MA_N if len(closes) >= EQ_MA_N else None
    hi10 = max(x[1] for x in idx[-EQ_HIGH_N:]) if len(idx) >= EQ_MA_N else None
    trs: list[float] = []
    for i in range(1, len(idx)):
        _d, h, lo, _c = idx[i]
        pc = idx[i - 1][3]
        trs.append(max(h - lo, abs(h - pc), abs(lo - pc)))
    trs = trs[-EQ_ATR_N:]
    atr = sum(trs) / len(trs) if len(trs) >= EQ_ATR_MIN_N else None
    return {
        "eq_index": round(now, 4),
        "eq_ma5": round(ma5, 4) if ma5 is not None else None,
        "eq_high10": round(hi10, 4) if hi10 is not None else None,
        "eq_atr20": round(atr, 4) if atr is not None else None,
        "n_bars": len(idx),
    }


def pct_stats(pcts: Iterable[float | None]) -> tuple[float | None, float | None, int]:
    """成员涨幅 ⇒ (中位, 上涨占比 0~100, 有效家数)(纯函数 · 空 ⇒ None)."""
    xs = sorted(v for v in (_f(x) for x in pcts) if v is not None)
    if not xs:
        return None, None, 0
    n = len(xs)
    med = xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0
    up = 100.0 * sum(1 for x in xs if x > 0) / n
    return round(med, 4), round(up, 4), n


def price_day(
    *,
    med_pct: float | None,
    up_share: float | None,
    floor: tuple[float, str, int] | None,
    stats: Mapping[str, float | None] | None,
    atr_k: float = PRICE_ATR_K,
) -> Any:
    """拼 `line_state.PriceDay`(纯函数)."""
    from src.fetch.line_state import PriceDay

    st = dict(stats or {})
    return PriceDay(
        med_pct=med_pct,
        up_share=up_share,
        up_floor=floor[0] if floor else None,
        up_floor_basis=(f"{floor[1]}·{floor[2]}日" if floor else ""),
        eq_index=st.get("eq_index"),
        eq_ma5=st.get("eq_ma5"),
        eq_high10=st.get("eq_high10"),
        eq_atr20=st.get("eq_atr20"),
        atr_k=atr_k,
    )


# ═════════════════════ 读库 ═════════════════════

_SQL_TDS = (
    "SELECT trade_date FROM trade_calendar WHERE trade_date <= %(d)s AND is_trading_day "
    "ORDER BY trade_date DESC LIMIT %(n)s"
)
#: 读原表 + 复权因子、在 Python 里按窗内最新因子归一(= `daily_quotes_qfq` 视图同一个口径 · 视图逐码求最新因子更慢:
#:   生产只读口实测 1,182 只 × 31 天 视图 1.78 秒 / 原表 0.85 秒 @2026-12-03)· 因子缺的那一行不用(视图同样给 NULL)
_SQL_BARS = """
SELECT code, trade_date, high::float8 AS high, low::float8 AS low, close::float8 AS close,
       adj_factor::float8 AS af
  FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date = ANY(%(days)s)
"""
_SQL_UP_HIST = """
SELECT line_key, trade_date, member_up_share::float8 AS us FROM line_tick_5min
 WHERE trade_date = ANY(%(days)s) AND line_key = ANY(%(keys)s) AND tick_kind = 'regular'
   AND (tick_ts AT TIME ZONE 'Asia/Shanghai')::time = %(hm)s
"""


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    """连接或 dict_row 游标都认(夜里那把尺传的是游标)."""
    if hasattr(conn, "cursor"):
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, dict(params))
            return [dict(r) for r in cur.fetchall()]
    conn.execute(sql, dict(params))
    return [dict(r) for r in conn.fetchall()]


def trading_days_upto(conn: Any, d: date, n: int, *, inclusive: bool = True) -> list[date]:
    """d(含 / 不含)及之前最近 n 个交易日(旧 → 新)."""
    got = [
        r["trade_date"] for r in _rows(conn, _SQL_TDS, {"d": d, "n": n + (0 if inclusive else 1)})
    ]
    if not inclusive:
        got = [x for x in got if x != d][:n]
    return sorted(got)


def load_bars(
    conn: Any, codes: Iterable[str], days: Sequence[date]
) -> dict[str, dict[date, dict[str, Any]]]:
    """{码: {日: {high, low, close}}}(前复权 · 按窗内最新复权因子归一 · 只读)."""
    cs = sorted({str(c) for c in codes if c})
    out: dict[str, dict[date, dict[str, Any]]] = {}
    if not cs or not days:
        return out
    raw: dict[str, list[dict[str, Any]]] = {}
    for r in _rows(conn, _SQL_BARS, {"codes": cs, "days": list(days)}):
        if _f(r.get("af")) is None or _f(r.get("close")) is None:
            continue
        raw.setdefault(str(r["code"]), []).append(r)
    for c, rows in raw.items():
        latest = max(rows, key=lambda x: x["trade_date"])
        af0 = float(latest["af"]) or 1.0
        for r in rows:
            k = float(r["af"]) / af0
            out.setdefault(c, {})[r["trade_date"]] = {
                "code": c,
                "trade_date": r["trade_date"],
                "close": float(r["close"]) * k,
                "high": (_f(r.get("high")) or float(r["close"])) * k,
                "low": (_f(r.get("low")) or float(r["close"])) * k,
            }
    return out


def up_share_history(
    conn: Any, keys: Iterable[str], days: Sequence[date], hm: time
) -> dict[str, list[float]]:
    """线表里每个对象在 `days` 那些天同一时刻(北京 HH:MM)的上涨占比 ⇒ {键: [新 → 旧]}(读失败 ⇒ {} · 走起步值)."""
    ks = sorted({str(k) for k in keys if k})
    if not ks or not days:
        return {}
    try:
        if hasattr(conn, "transaction"):
            with conn.transaction():
                got = _rows(conn, _SQL_UP_HIST, {"days": list(days), "keys": ks, "hm": hm})
        else:
            got = _rows(conn, _SQL_UP_HIST, {"days": list(days), "keys": ks, "hm": hm})
    except Exception:  # noqa: BLE001 · 历史读不到 ⇒ 起步值(依据句印「起步值」)
        return {}
    by: dict[str, dict[date, float]] = {}
    for r in got:
        v = _f(r.get("us"))
        if v is not None:
            by.setdefault(str(r["line_key"]), {})[r["trade_date"]] = v
    return {k: [v[dd] for dd in sorted(v, reverse=True)] for k, v in by.items()}


def hm_of(t: datetime | time) -> time:
    """时刻 ⇒ 线表拍点的北京 HH:MM(5 分钟向下取整)."""
    tt = t.time() if isinstance(t, datetime) else t
    m = tt.hour * 60 + tt.minute
    m -= m % 5
    return time(m // 60, m % 60)


#: 收盘那一拍(线表最后一个常规拍 · 夜里一天 = 一拍的上涨占比历史取它)
CLOSE_HM = time(15, 0)


def members_by_key(homes: Mapping[str, Any]) -> dict[str, set[str]]:
    """一票一源归属 ⇒ {线键: 成员}(纯函数 · `home_line.Home.cluster_key`)."""
    out: dict[str, set[str]] = {}
    for c, h in homes.items():
        k = getattr(h, "cluster_key", None)
        if k:
            out.setdefault(str(k), set()).add(str(c))
    return out


def day_prices(
    conn: Any,
    members: Mapping[str, set[str]],
    day: date,
    *,
    up_hist: Mapping[str, Sequence[float]] | None = None,
    bars: Mapping[str, Mapping[date, Mapping[str, Any]]] | None = None,
    days: Sequence[date] | None = None,
) -> dict[str, Any]:
    """收盘口径每个对象一天的 `PriceDay`(夜里那把尺 · 一天 = 一拍)⇒ {键: PriceDay}.

    成员涨幅 = 前复权收盘对前一交易日收盘;上涨占比下尾取线表近 20 个交易日收盘那一拍(没有 ⇒ 起步值)。"""
    ds = list(days) if days is not None else trading_days_upto(conn, day, EQ_WINDOW_TD)
    ds = [x for x in ds if x <= day]
    if len(ds) < 2 or ds[-1] != day:
        return {}
    all_codes = sorted({c for v in members.values() for c in v})
    bb = bars if bars is not None else load_bars(conn, all_codes, ds)
    if up_hist is None:
        up_hist = up_share_history(
            conn, members.keys(), ds[-(UP_FLOOR_LOOKBACK_TD + 1) : -1], CLOSE_HM
        )
    pd_ = ds[-2]
    out: dict[str, Any] = {}
    for k, mem in members.items():
        pcts: list[float | None] = []
        for c in mem:
            r1 = (bb.get(c) or {}).get(day)
            r0 = (bb.get(c) or {}).get(pd_)
            c1, c0 = _f((r1 or {}).get("close")), _f((r0 or {}).get("close"))
            pcts.append(round((c1 / c0 - 1.0) * 100.0, 4) if c1 and c0 else None)
        med, up, _n = pct_stats(pcts)
        idx = eq_index_bars(bb, ds, mem)
        out[k] = price_day(
            med_pct=med,
            up_share=up,
            floor=up_floor_of(list(up_hist.get(k) or [])),
            stats=index_stats(idx),
        )
    return out


# rule:phase.line_state
def attach_line_prices(
    conn: Any,
    line_days: Mapping[Any, Mapping[str, Any]],
    days: Sequence[date],
    homes: Mapping[str, Any],
) -> dict[Any, dict[str, Any]]:
    """夜里那把尺的线读数补上价类输入(最近两个数据日 · 成员按最新一日的归属)⇒ 新的 {日: {线键: LineDay}}(读失败 ⇒ 原样 · 价类记缺)."""
    out = {dd: dict(v) for dd, v in line_days.items()}
    mem_all = members_by_key(homes)
    tail = [dd for dd in sorted(days)[-2:] if dd in out]
    if not tail or not mem_all:
        return out
    from contextlib import nullcontext

    owner = getattr(conn, "connection", conn)
    sp = owner.transaction() if hasattr(owner, "transaction") else nullcontext()
    try:
        with sp:
            _attach(conn, out, tail, mem_all)
    except Exception:  # noqa: BLE001 · 价类读数读不到 ⇒ 价类记缺(其余四类照判 · 保存点不毒化夜里那把尺)
        return {dd: dict(v) for dd, v in line_days.items()}
    return out


def _attach(
    conn: Any, out: dict[Any, dict[str, Any]], tail: Sequence[date], mem_all: Mapping[str, set[str]]
) -> None:
    from dataclasses import replace

    ds = trading_days_upto(conn, tail[-1], EQ_WINDOW_TD)
    keys = {k for dd in tail for k in out[dd]}
    mem = {k: v for k, v in mem_all.items() if k in keys}
    bars = load_bars(conn, sorted({c for v in mem.values() for c in v}), ds)
    for dd in tail:
        dsd = [x for x in ds if x <= dd]
        hist = up_share_history(conn, mem.keys(), dsd[-(UP_FLOOR_LOOKBACK_TD + 1) : -1], CLOSE_HM)
        prices = day_prices(conn, mem, dd, up_hist=hist, bars=bars, days=dsd)
        for k, ld in list(out[dd].items()):
            if k in prices:
                out[dd][k] = replace(ld, price=prices[k])


__all__ = [
    "CLOSE_HM",
    "EQ_ATR_N",
    "EQ_BASE_TD",
    "EQ_HIGH_N",
    "EQ_MA_N",
    "EQ_WINDOW_TD",
    "PRICE_ATR_K",
    "UP_FLOOR_LOOKBACK_TD",
    "UP_FLOOR_MIN_DAYS",
    "UP_FLOOR_PCTILE",
    "UP_FLOOR_START",
    "attach_line_prices",
    "day_prices",
    "eq_index_bars",
    "members_by_key",
    "hm_of",
    "index_stats",
    "load_bars",
    "pct_stats",
    "price_day",
    "quantile",
    "trading_days_upto",
    "up_floor_of",
    "up_share_history",
]
