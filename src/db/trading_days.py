"""交易日历读取(兑现窗口 → 到期日 · 2026-08-29)

## 为什么单开一个模块

`realize_deadline = 决策日 + realize_window_td 个交易日`。这件事有三个消费方
(`record_decision` 落库 / `plan_sweep` 到期扫描 / F0 卡面),而**同一个算法三份实现**
正是本项目反复复发的第一号病(ISSUE-0815X「两份实现活两个月」)。收口在这里。

## 🔴 日历缺覆盖时**必须降级并说破**,不许当成 0 天

`trade_plans._lineage_stale` 那一条已经栽过一次并写进注释:
`china_invest_test` 的 `trade_calendar` 是**空表** ⇒ `count(*) FILTER (WHERE is_trading_day)`
恒返 0 ⇒ 「判据永远说新鲜」。本模块沿用它的处置:
**覆盖不到就退回自然日近似,并在返回值里标 `basis='calendar_days_approx'`** ——
让读到的人知道这个日期是近似的,而不是假装它精确。
"""

from __future__ import annotations

from datetime import date as _date
from datetime import timedelta as _timedelta
from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")

#: 自然日近似系数 —— 一周 5 个交易日 ⇒ 每交易日约 1.4 自然日(不含长假)
#: 🔴 这是**近似**不是换算:它只在日历表覆盖不到时使用,且返回值会标明 basis
_CALENDAR_DAYS_PER_TRADING_DAY = 1.4


def realize_deadline(conn: Any, *, start: _date, window_td: int | None) -> tuple[_date | None, str]:
    """决策日 + N 个交易日 → 到期日 · 返 (日期, basis).

    basis ∈ {'trade_calendar'(精确) · 'calendar_days_approx'(日历表没覆盖 · 近似) ·
    'no_window'(窗口缺 ⇒ 无到期日,如实返 None)}。
    """
    if window_td is None or window_td < 1:
        return (None, "no_window")
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT trade_date FROM trade_calendar "
                "WHERE trade_date > %s AND is_trading_day "
                "ORDER BY trade_date OFFSET %s LIMIT 1",
                (start, window_td - 1),
            )
            row = cur.fetchone()
        if row:
            d = row["trade_date"] if isinstance(row, dict) else row[0]
            return (d, "trade_calendar")
    except Exception as e:  # noqa: BLE001 · 日历读不到不许拖垮落库,但必须降级可见
        logger.warning(f"trading_days · trade_calendar 读取失败,退自然日近似 · {e!s:.120}")
    approx = start + _timedelta(days=round(window_td * _CALENDAR_DAYS_PER_TRADING_DAY))
    return (approx, "calendar_days_approx")


#: 一个年份在日历表里「已灌」的下限(与 `trade_calendar.MIN_TRADING_DAYS_PER_YEAR` 同线 · A 股每年约 242)
_MIN_TRADING_DAYS_PER_YEAR = 200


class CalendarCoverageError(RuntimeError):
    """区间跨到日历表没灌的年份 —— 回补必须当场停,不许静默少跑."""


def trading_days_in_range(conn: Any, start: _date, end: _date) -> list[_date]:
    """区间内交易日(读 PG `trade_calendar`)· 区间里任一年份日历没灌 ⇒ 抛 `CalendarCoverageError`.

    🔴 **为什么必须抛**(2026-09-17 DEC-230 切换夜实测):日历表只灌了 2025~2027,
    `ifind_etf_fund --start 2024-01-01` 照常跑完、退出码只因最后一天未就绪而为 1,
    **2024 年 242 个交易日一天没跑、一行没报**;两融 `--start 2024-08-13` 同样跳过 2024
    (库里恰好有 08-17 那次的旧行才没露馅)。区间查询少返行和「那几天本来就不是交易日」
    在结果上长得一模一样 ⇒ 只能按年份核「日历灌没灌」。
    """
    from psycopg.rows import dict_row

    if end < start:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT extract(year FROM trade_date)::int AS y, "
            "       count(*) FILTER (WHERE is_trading_day) AS n "
            "FROM trade_calendar "
            "WHERE trade_date BETWEEN make_date(%(ys)s, 1, 1) AND make_date(%(ye)s, 12, 31) "
            "GROUP BY 1",
            {"ys": start.year, "ye": end.year},
        )
        per_year = {int(r["y"]): int(r["n"] or 0) for r in cur.fetchall()}
        missing = [
            y
            for y in range(start.year, end.year + 1)
            if per_year.get(y, 0) < _MIN_TRADING_DAYS_PER_YEAR
        ]
        if missing:
            raise CalendarCoverageError(
                f"trade_calendar 缺年份 {missing}(每年需 ≥{_MIN_TRADING_DAYS_PER_YEAR} 个交易日)"
                f" · 先跑 `sync_calendar(year)` 再回补 {start}~{end}"
            )
        cur.execute(
            "SELECT trade_date FROM trade_calendar WHERE is_trading_day "
            "AND trade_date BETWEEN %(s)s AND %(e)s ORDER BY trade_date",
            {"s": start, "e": end},
        )
        return [r["trade_date"] for r in cur.fetchall()]


__all__ = ["CalendarCoverageError", "realize_deadline", "trading_days_in_range"]
