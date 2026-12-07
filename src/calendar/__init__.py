"""交易日历(A-5 · DEC-022 Round 2 E1)

对外 API:
- is_trading_day(date)
- next_trading_day(date)
- prev_trading_day(date)             上一交易日(30 天窗口 · 长假后首日不落兜底 · 2026-10-08)
- lookback_floor(date, N)            回看下沿 = N 自然日与 ⌊N×5/7⌋ 交易日取更早者(长假不漏 · 全仓单一写法)
- load_calendar_into_memory()        启动时显式加载(反偷懒:不隐式懒加载)
- sync_calendar(year)                用户每季度跑 · 更新 yaml 缓存 + 写 PG
                                    (⭐ 2026-08-29 B2:主源 iFinD · akshare 降应急)
"""

from __future__ import annotations

from src.calendar.trade_calendar import (
    get_trade_dates,
    is_trading_day,
    load_calendar_into_memory,
    lookback_floor,
    next_trading_day,
    prev_trading_day,
    sync_calendar,
)

__all__ = [
    "get_trade_dates",
    "is_trading_day",
    "load_calendar_into_memory",
    "lookback_floor",
    "next_trading_day",
    "prev_trading_day",
    "sync_calendar",
]
