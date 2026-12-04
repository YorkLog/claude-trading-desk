#!/usr/bin/env python
"""shareholders_history 表回填(L3b · 2026-05-17 DEC-069)

数据源:akshare stock_zh_a_gdhs(symbol='YYYYMMDD' 季度报告日 · 一次拉全 A)
策略:5 季度 × 1 ak 调用拉 ~5200 行 · 极少 rate limit 压力
未覆盖:top10_concentration_pct / top10_circulation_pct / institution_holding_pct
        (stock_zh_a_gdhs 不提供 · 留 null · 后续 stock_gdfx_top_10_em 单股拉补)

字段映射:
- 代码 → code
- 股东户数-本次 → shareholders_count
- 户均持股数量 → avg_holdings
- 户均持股市值 → avg_holdings_value
- 公告日期 → snapshot_date

用法:
    uv run python scripts/backfill_shareholders.py
"""

from __future__ import annotations

import argparse
import contextlib
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402
from src.core.reading_calibers import plausible_holder_count  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.mcp_servers._helpers import ak_call, df_to_records  # noqa: E402

logger = get_logger("db")

PERIOD_TO_DATE = {
    "2025Q1": "20250331",
    "2025Q2": "20250630",
    "2025Q3": "20250930",
    "2025Q4": "20251231",
    "2026Q1": "20260331",
}


def _safe(rec: dict, key: str) -> float | None:
    v = rec.get(key)
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


def backfill_one_period(period: str, *, dry_run: bool) -> tuple[int, int]:
    ak_date = PERIOD_TO_DATE[period]
    try:
        df = ak_call("stock_zh_a_gdhs", symbol=ak_date)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"stock_zh_a_gdhs({ak_date}) failed: {type(e).__name__}: {e!s:.150}")
        return 0, 0

    records = df_to_records(df)
    if not records:
        return 0, 0

    inserted = 0
    if dry_run:
        return len(records), 0

    with db_session() as conn, conn.cursor() as cur:
        for r in records:
            code = str(r.get("代码") or "").strip()
            if not code:
                continue
            ann_date = r.get("公告日期")
            if not isinstance(ann_date, date):
                ann_date = None
            shareholders_count_raw = _safe(r, "股东户数-本次")
            # 2026-10-31 · 与 `shareholders_refresh` 同一守卫(`reading_calibers.plausible_holder_count`):
            # 名册口径的「户数」(< 200)不入库(920296 86,804 → 6 ⇒ 变化率 −99.99%)
            if not plausible_holder_count(shareholders_count_raw):
                continue
            try:
                cur.execute("SAVEPOINT sp_row")
                cur.execute(
                    """
                    INSERT INTO shareholders_history
                    (code, snapshot_date, shareholders_count, avg_holdings,
                     avg_holdings_value)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (code, snapshot_date) DO UPDATE SET
                        shareholders_count = EXCLUDED.shareholders_count,
                        avg_holdings = EXCLUDED.avg_holdings,
                        avg_holdings_value = EXCLUDED.avg_holdings_value
                    """,
                    (
                        code,
                        ann_date,
                        int(shareholders_count_raw) if shareholders_count_raw is not None else None,
                        _safe(r, "户均持股数量"),
                        _safe(r, "户均持股市值"),
                    ),
                )
                cur.execute("RELEASE SAVEPOINT sp_row")
                inserted += 1
            except Exception as e:  # noqa: BLE001
                with contextlib.suppress(Exception):  # SAVEPOINT rollback 失败不阻塞
                    cur.execute("ROLLBACK TO SAVEPOINT sp_row")
                logger.warning(f"upsert({code},{period}) failed: {type(e).__name__}: {e!s:.150}")

    return len(records), inserted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="shareholders_history backfill · DEC-069 L3b")
    parser.add_argument(
        "--periods",
        type=str,
        default=",".join(PERIOD_TO_DATE.keys()),
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    periods = [p.strip() for p in args.periods.split(",") if p.strip()]
    print(f"\n=== shareholders_history backfill · {len(periods)} periods ===\n")

    total_fetched = 0
    total_inserted = 0
    for period in periods:
        fetched, inserted = backfill_one_period(period, dry_run=args.dry_run)
        print(f"  [{period}] fetched={fetched} · inserted={inserted}")
        total_fetched += fetched
        total_inserted += inserted

    print(f"\n=== done · fetched {total_fetched} · inserted {total_inserted} ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
