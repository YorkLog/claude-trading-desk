"""美股日线落档读写口(`us_daily_archive` · `us_daily_archive_progress` · 0311 · 2026-10-18 夜)

写方 = `src/fetch/us_daily_archive.py`(每 61 分钟翻一页 tushare `us_daily`);读方 = `src/mcp_servers/us_market.py`
在 iFinD 行情池烧穿时读档(`ifind_us_daily` 的断供分支 · 工具 `get_us_stock_daily` / 哨兵外盘读数 / 隔夜缺口 beta 同一个函数)。
⚠️ 铁律 26 对偶条款:MCP 进程与调度器进程都走 `db_session`(池 · dict_row),读函数在 cursor 级再指定 `dict_row` 收口。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from psycopg.rows import dict_row

#: tushare `us_daily` 单次返回上限(10-18 夜实测 8,000 行)· 末页不足它 = 当天拉全
PAGE_MAX = 8000

_UPSERT_SQL = """
INSERT INTO us_daily_archive
    (ts_code, trade_date, open, high, low, close, pre_close, pct_change, vol, amount, vwap, source_vendor, fetched_at)
VALUES (%(ts_code)s, %(trade_date)s, %(open)s, %(high)s, %(low)s, %(close)s, %(pre_close)s, %(pct_change)s,
        %(vol)s, %(amount)s, %(vwap)s, 'tushare', now())
ON CONFLICT (ts_code, trade_date) DO UPDATE SET
    open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low, close = EXCLUDED.close,
    pre_close = EXCLUDED.pre_close, pct_change = EXCLUDED.pct_change, vol = EXCLUDED.vol,
    amount = EXCLUDED.amount, vwap = EXCLUDED.vwap, fetched_at = now()
"""


def upsert_rows(conn: Any, rows: list[dict[str, Any]]) -> int:
    """幂等写一页(同 ts_code × trade_date 覆盖)· 返写入行数."""
    if not rows:
        return 0
    with conn.cursor() as cur:
        cur.executemany(_UPSERT_SQL, rows)
    return len(rows)


def progress_of(conn: Any, days: list[_dt.date]) -> dict[_dt.date, dict[str, Any]]:
    """给定美国交易日的翻页进度 · 没有行的日子不在返回里."""
    if not days:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date, rows_fetched, pages, last_page_rows, complete, last_try_at, note "
            "FROM us_daily_archive_progress WHERE trade_date = ANY(%s)",
            (days,),
        )
        return {r["trade_date"]: dict(r) for r in cur.fetchall()}


def record_page(
    conn: Any, day: _dt.date, *, page_rows: int, complete: bool, note: str | None = None
) -> None:
    """记一次翻页(含 0 行的尝试)· rows_fetched 累加本页行数."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO us_daily_archive_progress "
            "(trade_date, rows_fetched, pages, last_page_rows, complete, last_try_at, note) "
            "VALUES (%(d)s, %(n)s, CASE WHEN %(n)s > 0 THEN 1 ELSE 0 END, %(n)s, %(c)s, now(), %(note)s) "
            "ON CONFLICT (trade_date) DO UPDATE SET "
            "rows_fetched = us_daily_archive_progress.rows_fetched + EXCLUDED.rows_fetched, "
            "pages = us_daily_archive_progress.pages + EXCLUDED.pages, "
            "last_page_rows = EXCLUDED.last_page_rows, complete = EXCLUDED.complete, "
            "last_try_at = now(), note = EXCLUDED.note",
            {"d": day, "n": int(page_rows), "c": bool(complete), "note": note},
        )


def read_bars(
    conn: Any, ts_codes: list[str], start: _dt.date, end: _dt.date
) -> tuple[str | None, list[dict[str, Any]]]:
    """按候选代码顺序取第一只有行的 · 返 (命中的 ts_code, 升序日线行) · 都没有 ⇒ (None, [])."""
    with conn.cursor(row_factory=dict_row) as cur:
        for code in ts_codes:
            cur.execute(
                "SELECT ts_code, trade_date, open, high, low, close, pre_close, pct_change, vol, amount "
                "FROM us_daily_archive WHERE ts_code = %s AND trade_date BETWEEN %s AND %s "
                "ORDER BY trade_date",
                (code, start, end),
            )
            rows = [dict(r) for r in cur.fetchall()]
            if rows:
                return code, rows
    return None, []


def coverage(conn: Any) -> dict[str, Any]:
    """落档覆盖(读方报错时说清楚落档有多深)· 无行 ⇒ 全 None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT min(trade_date) AS d0, max(trade_date) AS d1, "
            "count(*) FILTER (WHERE complete) AS days_complete "
            "FROM us_daily_archive_progress WHERE rows_fetched > 0"
        )
        row = cur.fetchone() or {}
    return {k: row.get(k) for k in ("d0", "d1", "days_complete")}


def distinct_codes(conn: Any, day: _dt.date) -> int:
    """该交易日落档里**不重复代码数**(主键 ts_code × trade_date ⇒ 行数即不重复数)· 判「拉全」时与取到行数核对(台账 #1223 ②)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT count(*) AS n FROM us_daily_archive WHERE trade_date = %s", (day,))
        row = cur.fetchone() or {}
    return int(row.get("n") or 0)


def reset_progress(conn: Any, day: _dt.date, *, note: str) -> None:
    """把某日翻页进度清零(重翻用):行数 / 页数归 0、未拉全 · 已落的行不删(upsert 幂等,重翻只会补不会丢)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO us_daily_archive_progress "
            "(trade_date, rows_fetched, pages, last_page_rows, complete, last_try_at, note) "
            "VALUES (%(d)s, 0, 0, 0, false, now(), %(note)s) "
            "ON CONFLICT (trade_date) DO UPDATE SET "
            "rows_fetched = 0, pages = 0, last_page_rows = 0, complete = false, "
            "last_try_at = now(), note = EXCLUDED.note",
            {"d": day, "note": note},
        )


def gap_audit(conn: Any, since: _dt.date) -> list[dict[str, Any]]:
    """已标「拉全」的日子里:取到行数(raw)与落档不重复代码数的差(只读 · 重翻前的现状清单 · 新 → 旧).

    ⚠️ raw 含无收盘价被丢的行(常态 0.2% ~ 1%),所以这里的差是**上界**;精确口径(可用行数)只在翻页当时的状态文件里。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT p.trade_date, p.rows_fetched, p.pages, p.complete, "
            "(SELECT count(*) FROM us_daily_archive a WHERE a.trade_date = p.trade_date) AS distinct_codes "
            "FROM us_daily_archive_progress p WHERE p.trade_date >= %s AND p.rows_fetched > 0 "
            "ORDER BY p.trade_date DESC",
            (since,),
        )
        out = []
        for r in cur.fetchall():
            fetched, distinct = int(r["rows_fetched"] or 0), int(r["distinct_codes"] or 0)
            out.append(
                {
                    "trade_date": r["trade_date"],
                    "complete": bool(r["complete"]),
                    "pages": int(r["pages"] or 0),
                    "rows_fetched": fetched,
                    "distinct_codes": distinct,
                    "gap_rows": fetched - distinct,
                    "gap_ratio": (fetched - distinct) / fetched if fetched else 0.0,
                }
            )
        return out


def etf_latest(conn: Any, ts_codes: list[str]) -> dict[str, _dt.date | None]:
    """给定代码在落档里的最新交易日 · 没有行的码值为 None(ETF 道判「要不要补」· 台账 #1119)."""
    out: dict[str, _dt.date | None] = dict.fromkeys(ts_codes)
    if not ts_codes:
        return out
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT ts_code, max(trade_date) AS d FROM us_daily_archive WHERE ts_code = ANY(%s) GROUP BY ts_code",
            (ts_codes,),
        )
        for r in cur.fetchall():
            out[str(r["ts_code"])] = r["d"]
    return out


__all__ = [
    "PAGE_MAX",
    "coverage",
    "distinct_codes",
    "etf_latest",
    "gap_audit",
    "progress_of",
    "read_bars",
    "record_page",
    "reset_progress",
    "upsert_rows",
]
