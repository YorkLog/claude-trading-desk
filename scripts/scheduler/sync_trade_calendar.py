#!/usr/bin/env python
"""同步交易日历到本地 yaml + PG(A-5 · Round 2 E1)

调度:
- 用户每季度手动跑一次 + 年末提前跑下一年(CLAUDE.md 9 条铁律外的运维动作)
- 手动:uv run python scripts/scheduler/sync_trade_calendar.py --year 2026
- 默认:当前年度 + 下一年度

反偷懒:
- AKShare 失败直接 raise · 不用老缓存兜底(要显式 --keep-cache 才兜底 · 谨防静默错误)
- 数据量 < 200 天直接 raise(反偷懒硬门 · 防部分返回)

Exit codes:
- 0 · 全部年度同步 OK
- 1 · 任一年度失败(AKShare / 数据量 / PG)
"""

from __future__ import annotations

import argparse
import datetime as _dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.calendar.trade_calendar import sync_calendar  # noqa: E402
from src.core.logging import get_logger  # noqa: E402

logger = get_logger("fetch")


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="同步交易日历到 yaml + PG")
    today = _dt.date.today()
    p.add_argument(
        "--year",
        type=int,
        action="append",
        help=(
            f"要同步的年度 · 可多次指定 · 默认只跑当前年度 {today.year}"
            f"(下一年度 {today.year + 1} 在 AKShare 年末发布后用户显式 --year 跑)"
        ),
    )
    p.add_argument(
        "--no-pg",
        action="store_true",
        help="只写 yaml · 不写 PG(本机 PG 未启时可用)",
    )
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    today = _dt.date.today()
    years = args.year if args.year else [today.year]

    failed: list[int] = []
    for year in years:
        try:
            result = sync_calendar(year=year, write_pg=not args.no_pg)
            print(
                f"[ok] year={year} count={result['count']} "
                f"yaml={result['yaml_path']} pg_rows={result['pg_rows']}"
            )
        except Exception as e:
            logger.error(f"sync year={year} failed: {type(e).__name__}: {e}")
            print(f"[fail] year={year} · {type(e).__name__}: {e}")
            failed.append(year)

    if failed:
        print(f"\nFAILED years: {failed}")
        return 1
    print(f"\nall {len(years)} year(s) synced OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
