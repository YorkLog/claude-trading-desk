"""交易时段与上一交易日 · 读数格陈旧判法的唯一一处时段知识(重大修复 W1b 回修 M3 · M4 · 2026-11-23).

## 为什么单拎一处

评审(`docs/audits/major-fix/reviews/W1b-review.md` E 节)找到两处判错:

- **午休与收盘后被算成「过了保鲜时间」**:`desk_read_meta` 把 09:15 ~ 15:00 当连续在场(含午休),`cells.is_stale` 根本
  没有时段概念 ⇒ 11:30 那一拍到 13:00 之前、14:55 那一拍收盘之后,盘中格一律标陈旧,而读口说明叫模型「stale = 别当今天的读」。
- **长假后首日取错上一交易日**:日历读不到时只按周末回退,2026-10-08 取到 10-07(非交易日)⇒ 七块全判陈旧。

⇒ 两件事只在这里答:`session_minutes_between`(两个时刻之间有多少分钟落在连续竞价时段里 · 午休 · 收盘后 · 休市日不计)
与 `prev_trading_day`(走仓里现成的 `src/calendar/trade_calendar.py:208-232` · 30 天窗 · 取不到 ⇒ None,不猜)。

## 口径

- 连续竞价时段 = 09:30 ~ 11:30 · 13:00 ~ 15:00(北京时刻)。集合竞价(09:15 ~ 09:25)与午休 · 收盘后都不计保鲜时间:
  最后一拍的数据在午休与收盘后算新鲜(照旧带它的截点),到下一个连续竞价时段开始之后、累计超过保鲜分钟数才算陈旧。
- 跨日:中间每一天按交易日历判是不是交易日;日历那一年取不到 ⇒ 按「周一到周五是交易日」计(只会多计分钟、偏向判陈旧,
  不会把旧数判成新鲜)。同一天之内不需要日历。
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

__all__ = [
    "CONTINUOUS_SESSIONS",
    "is_trading_day",
    "prev_trading_day",
    "session_minutes_between",
]

_CN_TZ = timezone(timedelta(hours=8))

#: 连续竞价时段(北京时刻)
CONTINUOUS_SESSIONS: tuple[tuple[time, time], ...] = (
    (time(9, 30), time(11, 30)),
    (time(13, 0), time(15, 0)),
)


def _cn(dt: datetime) -> datetime:
    return dt.replace(tzinfo=_CN_TZ) if dt.tzinfo is None else dt.astimezone(_CN_TZ)


def _ensure_years(*years: int) -> None:
    from src.calendar import trade_calendar as tc

    for y in sorted(set(years)):
        if y in tc._CALENDAR_IN_MEMORY:  # noqa: SLF001 · 只读判断已加载
            continue
        try:
            tc.load_calendar_into_memory([y])
        except Exception:  # noqa: BLE001 · 那一年的 yaml 不在 ⇒ 调用方按取不到处理
            continue


def is_trading_day(d: date) -> bool | None:
    """是不是交易日(交易日历 yaml)· 那一年取不到 ⇒ None(不猜)."""
    from src.calendar import trade_calendar as tc

    _ensure_years(d.year)
    try:
        return bool(tc.is_trading_day(d))
    except Exception:  # noqa: BLE001 · 未加载 / 损坏 ⇒ 判不出
        return None


def night_service_date(now: datetime | None = None) -> date:
    """夜里备的底图服务哪一天 = 庭日(`court_day` · 北京 18:00 前归昨天)之后第一个交易日.

    🔴 2026-11-23 集成评审(夜里链路 B1 · 交接边 ①):判断栏写口原来按「日历今天 + 1」算缺省服务日,而夜链主干 00:10
    才起跑 ⇒ 研判场 / 庭写的线卡 · 票卡全落到执行日的下一个交易日,读方(对象卡 · 庭收尾必答面 · 次夜排席 · 夜里结算)
    按执行日读,全读成「夜里判断缺」。夜链跨午夜,`today_cn()` 必错(`court_day` 的 docstring 记的同一件事);
    判断栏写口 · 对象卡夜版读口 · 夜版建卡作业三处缺省同用这一个函数。交易日历那一年取不到 ⇒ 不猜,按日历日往后数。
    """
    from src.core.time_utils import court_day

    sd = court_day(now) + timedelta(days=1)
    for _ in range(15):
        if is_trading_day(sd) is not False:
            break
        sd += timedelta(days=1)
    return sd


def prev_trading_day(d: date) -> date | None:
    """d 之前最近一个交易日(`trade_calendar.prev_trading_day` · 30 天窗 · 跨年自动加载上一年)· 取不到 ⇒ None.

    🔴 不回退到「按周末推」:国庆后首日(2026-10-08)按周末推得 10-07(非交易日),真上一交易日是 09-30
    (`src/calendar/trade_calendar.py:208-216` 的 docstring 记的正是这个坑)。取不到就让调用方把陈旧标写成「判不出」。
    """
    from src.calendar import trade_calendar as tc

    _ensure_years(d.year, (d - timedelta(days=31)).year)
    try:
        return tc.prev_trading_day(d)
    except Exception:  # noqa: BLE001 · 那一段日历没有 ⇒ 判不出
        return None


def _day_counts(d: date) -> bool:
    got = is_trading_day(d)
    return d.weekday() < 5 if got is None else got


def _overlap_minutes(a: datetime, b: datetime, lo: datetime, hi: datetime) -> float:
    s, e = max(a, lo), min(b, hi)
    return max(0.0, (e - s).total_seconds() / 60.0)


def session_minutes_between(t0: datetime, t1: datetime) -> float:
    """(t0, t1] 里落在连续竞价时段内的分钟数(午休 · 收盘后 · 集合竞价 · 休市日不计)· t1 ≤ t0 ⇒ 0."""
    a, b = _cn(t0), _cn(t1)
    if b <= a:
        return 0.0
    total = 0.0
    day = a.date()
    while day <= b.date():
        if day == a.date() == b.date() or _day_counts(day):
            for lo_t, hi_t in CONTINUOUS_SESSIONS:
                lo = datetime.combine(day, lo_t, tzinfo=_CN_TZ)
                hi = datetime.combine(day, hi_t, tzinfo=_CN_TZ)
                total += _overlap_minutes(a, b, lo, hi)
        day += timedelta(days=1)
    return total
