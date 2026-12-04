"""事件日历机器行(重大修复 W1a · 第 5 组 · 0-LLM 纯机械 · 2026-11-23).

市场级固定日程进 `event_calendar`(`recorded_by='machine_calendar'` · strength 为空 = 机器不判强度 · 同键已有 LLM 行不覆盖):

| 日程 | 怎么得到 | kind |
|---|---|---|
| 股指期货交割日(IF / IH / IC / IM · 中金所股指期权 IO / HO / MO 同日到期) | 现成算法 `src/analytics/index_futures_basis.expiry_date`(交割月第三个周五 · 遇休市顺延)× `trade_calendar` | `derivatives_expiry` |
| ETF 期权到期日 | 按规则推算:到期月第四个星期三 · 遇休市顺延(上交所 / 深交所 ETF 期权合约条款) | `derivatives_expiry` |
| 新股申购日 | `src/fetch/ipo_calendar.py` 08:25 问财当月新股表 → `record_ipo_events`(原来只推卡不落库) | `ipo_subscription` |
| 财报预约披露密集日 | `disclosure_date.pre_date` 按日计数 ≥ `EARNINGS_DENSE_MIN` 家的日子(计数行 · 数在 scope.n_scheduled) | `earnings_season` |
| 指数定期调样生效日 | 按规则推算:6 月 / 12 月第二个星期五的下一交易日(中证 / 深证指数编制方案定期调整条款 · 标题写明「按规则推算」) | `index_rebalance` |

个股级的披露日与解禁不进这张表 —— 它们是硬事实表的 `earnings_date` / `unlock` 两类(`src/db/hard_facts.py`)。
窗口 = [今天, 今天 + `event_calendar.MAX_AHEAD_DAYS`];`trade_calendar` 没覆盖到的月份不推算(不猜休市)。
构建 `build_machine_events(conn, today)` 只读库、不读墙钟;作业 18:27(披露日 18:10 写完之后)。
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 预约披露家数 ≥ 本值的日子才写「密集日」计数行(全市场约 5,500 只 · 年报季约 80 个交易日 ⇒ 日均约 70 家;100 = 高于均值的日子)
EARNINGS_DENSE_MIN = 100
SRC_FUTURES = "规则推算:中金所股指期货交割月第三个周五 · 遇休市顺延(src/analytics/index_futures_basis.expiry_date × trade_calendar)"
SRC_ETF_OPT = "规则推算:上交所 / 深交所 ETF 期权到期月第四个星期三 · 遇休市顺延(× trade_calendar)"
SRC_REBALANCE = "规则推算:中证 / 深证指数编制方案定期调整条款 · 6 月 / 12 月第二个星期五的下一交易日生效(× trade_calendar)"
SRC_EARNINGS = "disclosure_date.pre_date 按日计数(tushare disclosure_date · 18:10 写)"
SRC_IPO = "iFinD 问财新股申购表(src/fetch/ipo_calendar.py 08:25)"
TITLE_EARNINGS = "财报预约披露密集日(disclosure_date 计数)"
TITLE_IPO_PREFIX = "新股申购 "


def _months(start: date, end: date) -> list[tuple[int, int]]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """该月第 n 个星期 weekday(0 = 周一)."""
    first_wd, _ = calendar.monthrange(year, month)
    return date(year, month, 1 + (weekday - first_wd) % 7 + 7 * (n - 1))


def _roll(d: date, tdays: set[date], cal_end: date) -> date | None:
    """遇休市顺延到下一个交易日 · 日历没覆盖 ⇒ None(不猜)."""
    while d <= cal_end:
        if d in tdays:
            return d
        d += timedelta(days=1)
    return None


def _next_td(d: date, tdays: set[date], cal_end: date) -> date | None:
    return _roll(d + timedelta(days=1), tdays, cal_end)


def _calendar(cur: Any, start: date, end: date) -> tuple[set[date], date | None]:
    cur.execute(
        "SELECT trade_date, is_trading_day FROM trade_calendar WHERE trade_date BETWEEN %s AND %s",
        (start, end + timedelta(days=31)),
    )
    rows = cur.fetchall()
    if not rows:
        return set(), None
    return {r["trade_date"] for r in rows if r["is_trading_day"]}, max(
        r["trade_date"] for r in rows
    )


def expiry_events(tdays: set[date], cal_end: date, start: date, end: date) -> list[dict[str, Any]]:
    """股指期货 / 中金所股指期权交割日 + ETF 期权到期日(纯函数)."""
    from src.analytics.index_futures_basis import INDEX_FUTURES_SPOT, contract_symbol, third_friday

    out: list[dict[str, Any]] = []
    for y, m in _months(start, end):
        d = _roll(third_friday(y, m), tdays, cal_end)
        if d is not None and start <= d <= end:
            contracts = [contract_symbol(v, y, m) for v in INDEX_FUTURES_SPOT]
            out.append(
                {
                    "event_date": d,
                    "kind": "derivatives_expiry",
                    "title": f"股指期货交割日 {y % 100:02d}{m:02d} 合约(IF / IH / IC / IM · 中金所股指期权 IO / HO / MO 同日到期)",
                    "scope": {"keywords": ["交割日", "期指", "股指期权"], "contracts": contracts},
                    "source": SRC_FUTURES,
                }
            )
        e = _roll(_nth_weekday(y, m, 2, 4), tdays, cal_end)
        if e is not None and start <= e <= end:
            out.append(
                {
                    "event_date": e,
                    "kind": "derivatives_expiry",
                    "title": f"ETF 期权到期日 {y % 100:02d}{m:02d}(按规则推算 · 到期月第四个星期三)",
                    "scope": {"keywords": ["ETF 期权", "到期日"]},
                    "source": SRC_ETF_OPT,
                }
            )
    return out


def rebalance_events(
    tdays: set[date], cal_end: date, start: date, end: date
) -> list[dict[str, Any]]:
    """指数定期调样生效日(按规则推算 · 纯函数)."""
    out: list[dict[str, Any]] = []
    for y, m in _months(start, end):
        if m not in (6, 12):
            continue
        d = _next_td(_nth_weekday(y, m, 4, 2), tdays, cal_end)
        if d is not None and start <= d <= end:
            out.append(
                {
                    "event_date": d,
                    "kind": "index_rebalance",
                    "title": f"沪深300 / 中证500 / 中证1000 / 上证50 / 深证成指 / 创业板指等定期调样生效日 {y}-{m:02d}(按规则推算)",
                    "scope": {"keywords": ["指数调样", "成分股调整"]},
                    "source": SRC_REBALANCE,
                }
            )
    return out


def earnings_count_events(cur: Any, start: date, end: date) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT pre_date, count(*) AS n, array_agg(DISTINCT end_date) AS periods FROM disclosure_date "
        "WHERE pre_date BETWEEN %s AND %s GROUP BY pre_date HAVING count(*) >= %s ORDER BY pre_date",
        (start, end, EARNINGS_DENSE_MIN),
    )
    return [
        {
            "event_date": r["pre_date"],
            "kind": "earnings_season",
            "title": TITLE_EARNINGS,
            "scope": {
                "n_scheduled": int(r["n"]),
                "report_periods": sorted(str(p) for p in (r["periods"] or [])),
            },
            "source": SRC_EARNINGS,
        }
        for r in cur.fetchall()
    ]


def build_machine_events(conn: Any, today: date) -> dict[str, Any]:
    """截至今天的机器日程(纯读 · 不落库)· 返 {start, end, calendar_until, fixed: [...], earnings: [...]}."""
    from src.db.event_calendar import MAX_AHEAD_DAYS

    start, end = today, today + timedelta(days=MAX_AHEAD_DAYS)
    with conn.cursor(row_factory=dict_row) as cur:
        tdays, cal_end = _calendar(cur, start, end)
        earnings = earnings_count_events(cur, start, end)
    fixed: list[dict[str, Any]] = []
    if cal_end is not None:
        fixed = expiry_events(tdays, cal_end, start, end) + rebalance_events(
            tdays, cal_end, start, end
        )
    return {
        "start": start,
        "end": end,
        "calendar_until": cal_end,
        "fixed": fixed,
        "earnings": earnings,
    }


def run_event_calendar_machine(today: date | None = None, *, conn: Any = None) -> dict[str, Any]:
    from src.db.event_calendar import record_machine_events
    from src.db.job_receipts import note_receipt

    today = today or today_cn()

    def _go(c: Any) -> dict[str, Any]:
        b = build_machine_events(c, today)
        fx = (
            record_machine_events(c, b["fixed"], today=today)
            if b["fixed"]
            else {"written": 0, "kept_llm": 0}
        )
        er = record_machine_events(
            c,
            b["earnings"],
            today=today,
            sync=("earnings_season", TITLE_EARNINGS, b["start"], b["end"]),
        )
        c.commit()
        return {
            "date": today.isoformat(),
            "calendar_until": str(b["calendar_until"]),
            "fixed": len(b["fixed"]),
            "earnings_rows": len(b["earnings"]),
            "written": fx["written"] + er["written"],
            "kept_llm": fx["kept_llm"] + er["kept_llm"],
            "deleted": er["deleted"],
        }

    if conn is not None:
        out = _go(conn)
    else:
        from src.db.pool import db_session

        with db_session() as c:
            out = _go(c)
    # 回修 4:trade_calendar 没覆盖窗口 ⇒ 交割日 / 调样日一行没推算 ⇒ 覆盖日记空 + degraded(不许记「今天」)
    no_cal = out["calendar_until"] == "None"
    note_receipt(
        rows_written=out["written"],
        covers_date=None if no_cal else today,
        degraded=no_cal,
        source="trade_calendar+disclosure_date",
        **({"degraded_why": "trade_calendar 没覆盖窗口"} if no_cal else {}),
    )
    if out["calendar_until"] == "None":
        logger.warning(
            f"event_calendar_machine · {today} trade_calendar 没覆盖窗口 ⇒ 交割日 / 调样日一行没推算"
        )
    return out


def ipo_events(rows: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    """问财新股行 → 申购日 ≥ 今天的机器行(纯函数 · 标题只含名与码 ⇒ 价位后公布不另起一行)."""
    out = []
    for r in rows or []:
        try:
            d = date.fromisoformat(str(r.get("申购日期") or "")[:10])
        except ValueError:
            continue
        if d < today:
            continue
        code = str(r.get("股票代码") or "").split(".")[0]
        name = str(r.get("股票简称") or "").strip()
        if not code:
            continue
        scope: dict[str, Any] = {
            "codes": [code],
            "apply_code": str(r.get("申购代码") or "") or None,
        }
        for k, col in (("price", "首发价格"), ("full_amount_yuan", "单账户顶格")):
            try:
                v = float(r.get(col))  # type: ignore[arg-type]
                scope[k] = v if v == v else None
            except (TypeError, ValueError):
                scope[k] = None
        out.append(
            {
                "event_date": d,
                "kind": "ipo_subscription",
                "title": f"{TITLE_IPO_PREFIX}{name or code}({code})",
                "scope": scope,
                "source": SRC_IPO,
            }
        )
    return out


def record_ipo_events(
    rows: list[dict[str, Any]], today: date, *, conn: Any = None
) -> dict[str, int]:
    """新股申购落库(本月里申购日 ≥ 今天的 · 本月已写而这次没有的机器行删掉 = 撤回 / 改期)."""
    from src.db.event_calendar import record_machine_events

    month_end = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    evs = ipo_events(rows, today)

    def _go(c: Any) -> dict[str, int]:
        r = record_machine_events(
            c, evs, today=today, sync=("ipo_subscription", TITLE_IPO_PREFIX, today, month_end)
        )
        c.commit()
        return r

    if conn is not None:
        return _go(conn)
    from src.db.pool import db_session

    with db_session() as c:
        return _go(c)


@scheduled_job(trigger="cron", operation="event_calendar_machine", hour=18, minute=27)
def job_event_calendar_machine() -> dict[str, Any]:
    """每天 18:27(disclosure_date 18:10 之后 · 晚间证据包之前)· 交割日 / 调样日 / 披露密集日."""
    return run_event_calendar_machine()


__all__ = [
    "EARNINGS_DENSE_MIN",
    "build_machine_events",
    "expiry_events",
    "ipo_events",
    "rebalance_events",
    "record_ipo_events",
    "run_event_calendar_machine",
]
