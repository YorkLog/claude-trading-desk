"""美股(NYSE)交易日历 · 纯规则 · 不联网(台账 #1397 · 2026-12-03 · 路 E E-16).

## 治什么

哨兵预核包按「北京今天的上一个工作日」当美股上一常规交易日 —— 美国假日不扣:11-26 感恩节美股休市,11-27 早上
预核包拿 11-25 的现货日线判「过期」、东财兜底按 11-26 收盘后的时刻卡掉 11-25 的行情 ⇒ 印「现货缺」,其实是休市不是缺数。

## 口径

NYSE 全日休市日按交易所公开规则逐年推出(元旦 · 马丁路德金日 · 总统日 · 耶稣受难日 · 阵亡将士纪念日 · 六月节 ·
独立日 · 劳动节 · 感恩节 · 圣诞);落在周六 ⇒ 前一个周五休(元旦落周六不补休 · 交易所惯例),落在周日 ⇒ 次一个周一休。
半日市(感恩节次日 · 平安夜等)是交易日。临时休市(国丧 / 天灾)规则推不出 ⇒ 判成交易日(读数侧照常判缺 · 宁红勿漏)。
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """某月第 n 个星期几(weekday 0=周一)."""
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _easter(year: int) -> date:
    """公历复活节(匿名公历算法)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month, day = divmod(h + l_ - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _observed(d: date, *, saturday_rolls_back: bool = True) -> date | None:
    """周六 ⇒ 前一个周五(元旦例外不补)· 周日 ⇒ 次一个周一."""
    if d.weekday() == 5:
        return d - timedelta(days=1) if saturday_rolls_back else None
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


@lru_cache(maxsize=64)
def nyse_holidays(year: int) -> frozenset[date]:
    """这一年 NYSE 全日休市日(规则推得出的那些)."""
    out: set[date | None] = {
        _observed(date(year, 1, 1), saturday_rolls_back=False),
        _nth_weekday(year, 1, 0, 3),  # 马丁路德金日
        _nth_weekday(year, 2, 0, 3),  # 总统日
        _easter(year) - timedelta(days=2),  # 耶稣受难日
        _last_weekday(year, 5, 0),  # 阵亡将士纪念日
        _observed(date(year, 7, 4)),
        _nth_weekday(year, 9, 0, 1),  # 劳动节
        _nth_weekday(year, 11, 3, 4),  # 感恩节
        _observed(date(year, 12, 25)),
    }
    if year >= 2022:
        out.add(_observed(date(year, 6, 19)))  # 六月节(2022 起)
    # 次年元旦落周六 ⇒ 当年 12-31 不补休(交易所惯例)· 已由 saturday_rolls_back=False 覆盖
    return frozenset(x for x in out if x is not None and x.year == year)


def is_us_trading_day(d: date) -> bool:
    """美股这天开不开(周末 / 规则推得出的假日 ⇒ False)."""
    return d.weekday() < 5 and d not in nyse_holidays(d.year)


def prev_us_trading_day(d: date) -> date:
    """严格早于 d 的最近一个美股交易日."""
    x = d - timedelta(days=1)
    while not is_us_trading_day(x):
        x -= timedelta(days=1)
    return x


__all__ = ["is_us_trading_day", "nyse_holidays", "prev_us_trading_day"]
