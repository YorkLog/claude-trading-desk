"""决策结果的「决策时刻之后第一个可成交开盘」入场口径(2026-10-07用户拍板 · DEC-272 (b) · 量尺体检 #2).

## 治什么

旧尺 `decisions.t{N}_return / t{N}_alpha`(`tn_returns_backfill`)以**决策日收盘**为基:
庭约 01:30 北京落库,最早只能在当天 09:30 开盘成交,而基价却是当天 15:00 的收盘 ——
基价落在「能成交」之后近 6 个小时。买入侧 87 笔实测(2026-10-07 量尺体检):两种基价算出的收益差中位 3.25 个百分点,
旧尺平均**偏乐观 +1.03 个百分点**。
⇒ 新尺从**决策时刻之后第一个可成交开盘**量起;旧列一格不动,新列并行(`decisions.*_x`)。

## 口径(单一真相 · 写方 `size_matched_alpha` 与回填脚本一律走本模块)

1. **市场入场日** = 交易日历里第一个「当日 09:30 开盘时刻**严格晚于**决策时刻」的交易日:
   01:30 落库 ⇒ 当日 · 09:30 整及之后 ⇒ 次一交易日 · 周末 / 节假日 ⇒ 下一交易日。
   09:25~09:30 落库的决策取当日开盘 —— 集合竞价撮合价就是开盘价,这 5 分钟内下的单在 09:30 首笔撮合,开盘价是它最近的可得价。
2. **入场价** = 该票在入场日的开盘价(前复权与出场同坐标算收益;落库的 `entry_open_x` 是**不复权原价** = 当天真实可成交价,
   前复权价会随以后的除权整体重算,存它等于存一个会漂的数)。该票入场日**无行 / 零成交占位行**(停牌 / 未上市 / 行情未到 /
   复权因子未回填)⇒ 不量(NULL · 与旧尺「base 日停牌」同处理 · 下次重跑自愈)。
3. **tN 出场** = 从入场日算第 1 个交易日,**该票在 `daily_quotes` 里的**第 N 行的收盘(有行就计数 · 停牌占位行也算一行 ·
   完全无行的日子不计 —— 与旧尺 OFFSET N−1 逐行计数同口径):
   t1 = 入场当日收盘;t5 = 持有 5 个交易日。旧尺「决策日收盘 → 其后第 N 个交易日收盘」同样是 N 个交易日的敞口,
   两把尺的差只在入场价那一头。⚠️ A 股 T+1:t1 是入场当日的盯市读数,当天卖不出 —— 它是读数,不是可兑现收益。
4. **收益** = (出场收盘 ÷ 入场开盘 − 1) × 100(百分数 · 与旧尺同单位)。
5. **基准** = 按**入场日前一个收盘日**(`size_reference_date`)的总市值分档(`src.core.size_benchmark`)·
   同一入场日开盘 → 同一出场日收盘(指数日线 `benchmark_quotes`)· alpha = 个股收益 − 基准收益。
   取入场前的市值而不是入场日的:入场日收盘市值在开盘那一刻还不存在(不前视)。

## 已知不覆盖(如实)

- 开盘一字涨停买不进 —— 本尺照记开盘价入场(无法成交的那笔在旧尺里同样被记了收益);
- 盘中到价扳机的真实成交价不在本尺里(那是 `recommendation_outcomes` / 成交回报的口径)。
"""

from __future__ import annotations

import bisect
import datetime as _dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

#: 北京时区(与 `src.core.time_utils._CN_TZ` 同值 · 这里不引私有名)
CN_TZ = _dt.timezone(_dt.timedelta(hours=8))

#: A 股连续竞价开盘时刻(北京 · 与 `time_utils._INTRADAY_MORNING_START` 同值)—— 市场事实,不是可调判据
MARKET_OPEN_CN = _dt.time(9, 30)

#: 开盘入场尺的 tN 窗(交易日 · 入场日算第 1 天)· t10 = 下注硬闸 `realize_window_td ≤ 10` 的上沿(闸门 15 · DEC-214)
OPEN_ENTRY_TN_DAYS: dict[str, int] = {"t1": 1, "t5": 5, "t10": 10, "t20": 20}


@dataclass(frozen=True)
class Bar:
    """一根日线(前复权 open / close 同坐标 · `open_raw` = 不复权原价)."""

    trade_date: _dt.date
    open: float | None
    close: float | None
    open_raw: float | None = None
    #: 成交量 · 0 = 停牌占位行(`daily_quotes` 停牌日照落一行、open=0 / volume=0)· None = 未知(不据此拒)
    volume: float | None = None


@dataclass(frozen=True)
class OpenEntryWindow:
    entry_date: _dt.date
    entry_open: float  # 前复权(算收益用)
    entry_open_raw: float | None  # 不复权(落库用 · 当天真实可成交价)
    exit_date: _dt.date
    exit_close: float  # 前复权


def to_cn_datetime(v: _dt.datetime | _dt.date | str | None) -> _dt.datetime | None:
    """决策时刻 → 北京 aware datetime · naive 按 UTC 读(与 `tn_returns_backfill._decision_date_to_cn` 同防御)·
    纯 date / 'YYYY-MM-DD' 按北京当日 00:00 读(早于开盘 ⇒ 当日若是交易日就当日入场)· 解析不了 ⇒ None."""
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        try:
            v = _dt.datetime.fromisoformat(s)
        except ValueError:
            try:
                v = _dt.date.fromisoformat(s[:10])
            except ValueError:
                return None
    if isinstance(v, _dt.datetime):
        dt = v if v.tzinfo is not None else v.replace(tzinfo=_dt.UTC)
        return dt.astimezone(CN_TZ)
    if isinstance(v, _dt.date):
        return _dt.datetime.combine(v, _dt.time(0, 0), tzinfo=CN_TZ)
    return None


def market_entry_date(
    decision_at: _dt.datetime | _dt.date | str | None, trading_days: Sequence[_dt.date]
) -> _dt.date | None:
    """第一个「当日 09:30 开盘严格晚于决策时刻」的交易日 · `trading_days` 须升序 · 历给不出 ⇒ None(不猜).

    01:30 ⇒ 当日 · 09:29:59 ⇒ 当日 · 09:30:00 ⇒ 次一交易日 · 周六 ⇒ 下周一(或节后首日)。
    """
    dt = to_cn_datetime(decision_at)
    if dt is None or not trading_days:
        return None
    i = bisect.bisect_left(trading_days, dt.date())
    for d in trading_days[i:]:
        if _dt.datetime.combine(d, MARKET_OPEN_CN, tzinfo=CN_TZ) > dt:
            return d
    return None


def size_reference_date(entry_date: _dt.date) -> _dt.date:
    """分档用的市值日 = 入场日前一天(`size_benchmark_map` 取 ≤ 它的最近一行 ⇒ 入场前最后一个收盘日)."""
    return entry_date - _dt.timedelta(days=1)


def _posf(v: float | None) -> float | None:
    """正数 ⇒ float 原值;None / ≤0 ⇒ None(价格缺或停牌占位的 0)."""
    if v is None:
        return None
    f = float(v)
    return f if f > 0 else None


def open_entry_window(bars: Sequence[Bar], entry_date: _dt.date, n: int) -> OpenEntryWindow | None:
    """该票自己的日线(升序)里:入场日那一根开盘 → 往后数第 N 根(入场日算第 1 根)的收盘.

    入场日无行 / 开盘缺或 ≤0 / 成交量 = 0(停牌占位行)/ 不够 N 根 / 出场收盘缺或 ≤0 ⇒ None
    (未到日 / 停牌 / 因子未回填 —— 下次重跑自愈)。
    出场计数与旧尺同:该票在 `daily_quotes` 里的每一行算一个交易日(停牌占位行也算 · 旧尺 OFFSET 同口径)。
    """
    if n <= 0 or not bars:
        return None
    dates = [b.trade_date for b in bars]
    i = bisect.bisect_left(dates, entry_date)
    if i >= len(bars) or bars[i].trade_date != entry_date:
        return None
    entry = bars[i]
    eo = _posf(entry.open)
    if eo is None:
        return None
    if entry.volume is not None and entry.volume <= 0:
        return None  # 零成交 = 停牌占位行,那天买不进
    j = i + n - 1
    if j >= len(bars):
        return None
    ex = bars[j]
    ec = _posf(ex.close)
    if ec is None:
        return None
    return OpenEntryWindow(
        entry_date=entry.trade_date,
        entry_open=eo,
        entry_open_raw=_posf(entry.open_raw),
        exit_date=ex.trade_date,
        exit_close=ec,
    )


def pct_return(entry_px: float | None, exit_px: float | None) -> float | None:
    """(出场 ÷ 入场 − 1) × 100 · 百分数保留 4 位 · 任一缺或 ≤0 ⇒ None."""
    a, b = _posf(entry_px), _posf(exit_px)
    if a is None or b is None:
        return None
    return round((b / a - 1.0) * 100.0, 4)


def bench_open_close_return(
    bench_bars: Mapping[_dt.date, tuple[float | None, float | None]],
    entry_date: _dt.date,
    exit_date: _dt.date,
) -> float | None:
    """基准同窗收益:入场日开盘 → 出场日收盘(`bench_bars[日] = (open, close)`)· 任一日缺行 ⇒ None(alpha 留空待补)."""
    a = bench_bars.get(entry_date)
    b = bench_bars.get(exit_date)
    if a is None or b is None:
        return None
    return pct_return(a[0], b[1])


def alpha(ret: float | None, bench_ret: float | None) -> float | None:
    """个股收益 − 基准收益(百分数 · 4 位)· 任一缺 ⇒ None."""
    if ret is None or bench_ret is None:
        return None
    return round(float(ret) - float(bench_ret), 4)


__all__ = [
    "CN_TZ",
    "MARKET_OPEN_CN",
    "OPEN_ENTRY_TN_DAYS",
    "Bar",
    "OpenEntryWindow",
    "alpha",
    "bench_open_close_return",
    "market_entry_date",
    "open_entry_window",
    "pct_return",
    "size_reference_date",
    "to_cn_datetime",
]
