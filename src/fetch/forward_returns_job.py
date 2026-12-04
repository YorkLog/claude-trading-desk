"""前向收益每日作业(重大修复 W1a · W0-SPEC §1.11 · 表 `forward_returns_daily` · 0-LLM 纯机械 · 2026-11-23).

每交易日 20:35(收盘行 15:30 `ifind_eod` · 官方复权因子 17:00 / 19:40 / 20:20 三拍之后):
1. 建当日(D)全部票的行(D 之后的格全是「未到日子」);
2. 补算近 `REFILL_LOOKBACK_TD` 个交易日里因「未到日子」(或涨停价缺)而空着的格 —— 只动还带这类空格的旧行,算全的行不碰;
3. 回执自报 rows_written / covers_date(`src/db/job_receipts.note_receipt`)。

口径与构建全在 `src/db/forward_returns.py`(截至 as_of 的纯函数);本文件只是作业层:取「现在」当 as_of、落库、记回执。
手跑回补:`uv run python -m src.fetch.forward_returns_job --from 2026-09-17 --to 2026-11-20`(逐交易日 build + upsert · 已有行照
「补算只动带未到日子空格的行」;`--force` 全量重写)。
"""

from __future__ import annotations

import argparse
from datetime import date, datetime
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 补算回看几个交易日(派工单 W1a 第 3 组「近 10 个交易日」· 第 5 个交易日的收盘最晚在 D+5 落 ⇒ 10 留一倍余量盖停机 / 补跑)
REFILL_LOOKBACK_TD = 10


def _prior_trading_days(conn: Any, d: date, n: int) -> list[date]:
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date FROM trade_calendar WHERE trade_date < %s AND is_trading_day "
            "ORDER BY trade_date DESC LIMIT %s",
            (d, n),
        )
        return sorted(r["trade_date"] for r in cur.fetchall())


def run_forward_returns(
    d: date | None = None, *, as_of: datetime | None = None, conn: Any = None
) -> dict[str, Any]:
    """建 D 当日 + 补近 N 个交易日 · 返 {date, built, written, refilled_days}."""
    from src.db.forward_returns import build, upsert
    from src.db.job_receipts import note_receipt

    d = d or today_cn()
    as_of = as_of or now_cn()

    def _go(c: Any) -> dict[str, Any]:
        built = written = 0
        today_rows = build(c, d, as_of)
        built += len(today_rows)
        written += upsert(c, today_rows, refill_only=True)
        refilled: list[str] = []
        covered: list[date] = [d] if today_rows else []
        for p in _prior_trading_days(c, d, REFILL_LOOKBACK_TD):
            rows = build(c, p, as_of)
            built += len(rows)
            n = upsert(c, rows, refill_only=True)
            written += n
            if n:
                refilled.append(p.isoformat())
                covered.append(p)
        c.commit()
        return {
            "date": d.isoformat(),
            "built": built,
            "written": written,
            "refilled_days": refilled,
            "today_rows": len(today_rows),
            # 回修 4:覆盖日 = 这一趟真建出 / 补出行的最大交易日(没有 ⇒ None)· 不是「今天」
            "covers_date": max(covered) if covered else None,
        }

    if conn is not None:
        out = _go(conn)
    else:
        from src.db.pool import db_session

        with db_session() as c:
            out = _go(c)
    degraded = not out["today_rows"]
    note_receipt(
        rows_written=out["written"],
        covers_date=out["covers_date"],
        degraded=degraded,
        source="daily_quotes+stk_limit_daily",
        **({"degraded_why": f"当日 {d} 一行没建出(收盘行未落库 / 未到齐?)"} if degraded else {}),
    )
    if not out["built"]:
        logger.warning(f"forward_returns · {d} 一行没建出(当日收盘行未落库?)")
    else:
        logger.info(
            f"forward_returns · {d} 建 {out['built']} 行 · 写 {out['written']} 行 · 补 {len(out['refilled_days'])} 日"
        )
    return out


def backfill(start: date, end: date, *, force: bool = False) -> dict[str, Any]:
    """逐交易日回补(手跑)· `force=False` 只写缺的行与带未到日子空格的行."""
    from psycopg.rows import dict_row

    from src.db.forward_returns import build, upsert
    from src.db.pool import db_session

    as_of = now_cn()
    total = 0
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trade_date FROM trade_calendar WHERE trade_date BETWEEN %s AND %s AND is_trading_day "
                "ORDER BY trade_date",
                (start, end),
            )
            days = [r["trade_date"] for r in cur.fetchall()]
        for d in days:
            total += upsert(conn, build(conn, d, as_of), refill_only=not force)
            conn.commit()
    return {"days": len(days), "written": total}


@scheduled_job(
    trigger="cron",
    operation="forward_returns_daily",
    trading_day_only=True,
    hour=20,
    minute=35,
    day_of_week="mon-fri",
)
def job_forward_returns_daily() -> dict[str, Any]:
    """每交易日 20:35 · 当日 + 补近 10 个交易日(tushare 官方复权因子 20:20 末拍之后)."""
    return run_forward_returns()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="前向收益表回补(forward_returns_daily)")
    ap.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD")
    ap.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD")
    ap.add_argument("--force", action="store_true", help="已算全的行也重写")
    a = ap.parse_args(argv)
    print(backfill(date.fromisoformat(a.start), date.fromisoformat(a.end), force=a.force))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
