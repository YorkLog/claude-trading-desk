"""硬事实作业(重大修复 W1a · W0-SPEC §1.10 · 表 `hard_facts` · 0-LLM 纯机械 · 2026-11-23).

每晚 23:05(22:40 公告晚班 `company_announcement_late` 之后)与次晨 07:10 各一次:对最近 `LOOKBACK_DAYS` 个自然日逐日
`build(conn, day, as_of=现在)` + `upsert`(唯一键 `(code, fact_kind, event_date, source_ref)` · 重跑不重复写 · 只在内容变了时改行)。
回看几天是为了接住晚到的行(次日早上才抓到的前一日公告 · 周末公告);排期类(解禁 · 财报披露日)每次都按「未来 120 天」重建。

口径与规则全在 `src/db/hard_facts.py`(截至 as_of 的纯函数);本文件只是作业层:取「现在」当 as_of、落库、记回执。
手跑回补:`uv run python -m src.fetch.hard_facts_job --from 2026-08-24 --to 2026-11-22`(逐自然日 build + upsert)。
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 回看几个自然日(今天 + 前 3 天):公告晚班 22:40 之后发布的、次晨补抓的、周末发布周一才抓到的都落在这个窗里
LOOKBACK_DAYS = 3


def _prev_trading_day(conn: Any, d: date) -> date | None:
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS p FROM trade_calendar WHERE is_trading_day AND trade_date < %s",
            (d,),
        )
        r = cur.fetchone()
    return r["p"] if r else None


def run_hard_facts(
    today: date | None = None, *, as_of: datetime | None = None, conn: Any = None
) -> dict[str, Any]:
    """逐日建 [min(today − LOOKBACK_DAYS, 上一个交易日), today] · 返 {date, days, built, written, by_kind, covers_date}."""
    from src.db.hard_facts import build, upsert
    from src.db.job_receipts import note_receipt

    today = today or today_cn()
    as_of = as_of or now_cn()
    days: list[date] = []

    def _go(c: Any) -> dict[str, Any]:
        # 回修 9:回看窗 = 今天 − LOOKBACK_DAYS 与「上一个交易日」取更早 —— 休市段停机后 P 开机补跑(DEFER)时一直回看到 L,
        #    长假里发布的公告不漏;平常上一个交易日就在三天以内,窗不变
        prev = _prev_trading_day(c, today)
        start = min(today - timedelta(days=LOOKBACK_DAYS), prev or today)
        days[:] = [start + timedelta(days=k) for k in range((today - start).days + 1)]
        # 几天的排期窗大半重叠 ⇒ 先按唯一键并成一份再写(同键后一天的覆盖前一天的)
        merged: dict[tuple[Any, ...], dict[str, Any]] = {}
        for d in days:
            for r in build(c, d, as_of):
                merged[(r["code"], r["fact_kind"], r["event_date"], r["source_ref"])] = r
        rows = list(merged.values())
        by_kind: dict[str, int] = {}
        for r in rows:
            by_kind[r["fact_kind"]] = by_kind.get(r["fact_kind"], 0) + 1
        written = upsert(c, rows)
        c.commit()
        # 回修 4:覆盖日 = 这一趟扫到的源行里最大的公开日(earnings_date 的 event_date 是预约日 · 不算)· 不是「今天」
        seen = [r["event_date"] for r in rows if r["fact_kind"] != "earnings_date"]
        return {
            "covers_date": max(seen) if seen else None,
            "date": today.isoformat(),
            "days": [d.isoformat() for d in days],
            "built": len(rows),
            "written": written,
            "by_kind": dict(sorted(by_kind.items())),
        }

    if conn is not None:
        out = _go(conn)
    else:
        from src.db.pool import db_session

        with db_session() as c:
            out = _go(c)
    degraded = out["covers_date"] is None
    note_receipt(
        rows_written=out["written"],
        covers_date=out["covers_date"],
        degraded=degraded,
        source="hard_facts.build",
        **({"degraded_why": f"{out['days'][0]} ~ {today} 一行源行都没扫到"} if degraded else {}),
    )
    logger.info(
        f"hard_facts · {today} 建 {out['built']} 行 · 写 {out['written']} 行 · {out['by_kind']}"
    )
    return out


def backfill(start: date, end: date) -> dict[str, Any]:
    """逐自然日回补(手跑)."""
    from src.db.hard_facts import build, upsert
    from src.db.pool import db_session

    as_of = now_cn()
    total = n_days = 0
    with db_session() as conn:
        d = start
        while d <= end:
            total += upsert(conn, build(conn, d, as_of))
            conn.commit()
            n_days += 1
            d += timedelta(days=1)
    return {"days": n_days, "written": total}


@scheduled_job(
    trigger="cron",
    operation="hard_facts_nightly",
    hour=23,
    minute=5,
)
def job_hard_facts_nightly() -> dict[str, Any]:
    """每晚 23:05(公告晚班 22:40 之后)· 自然日(周末公告照收)."""
    return run_hard_facts()


@scheduled_job(
    trigger="cron",
    operation="hard_facts_morning",
    hour=7,
    minute=10,
)
def job_hard_facts_morning() -> dict[str, Any]:
    """次晨 07:10 再跑一次(接住隔夜补抓的公告与排期)."""
    return run_hard_facts()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="硬事实表回补(hard_facts)")
    ap.add_argument("--from", dest="start", required=True, help="YYYY-MM-DD")
    ap.add_argument("--to", dest="end", required=True, help="YYYY-MM-DD")
    a = ap.parse_args(argv)
    print(backfill(date.fromisoformat(a.start), date.fromisoformat(a.end)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
