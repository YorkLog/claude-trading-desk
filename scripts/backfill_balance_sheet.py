#!/usr/bin/env python
"""financial_statements 表回填(L3a-supplement · 2026-05-17 DEC-069 三件套 1)

补 backfill_financials.py 漏的 3 字段:
- total_assets · 总资产(万元)
- shareholders_equity · 归母股东权益(万元)
- debt_to_asset_ratio_pct · 资产负债率 %

数据源:akshare stock_zcfz_em(date='YYYYMMDD')· 一次拉全 A 5165 行
策略:5 季度 × 1 ak 调用 = 5 次 · ~5 分钟

字段映射(akshare 中文 → schema):
- 股票代码 → code
- 资产-总资产(元) → total_assets(÷10000 万元)
- 股东权益合计(元) → shareholders_equity(÷10000 万元)
- 资产负债率(%) → debt_to_asset_ratio_pct(直接)
- 公告日期 → 用作 verify · 不动 announcement_date(stock_yjbb_em 已写)

PK (code, report_period) · ON CONFLICT DO UPDATE 只 3 字段 · 不动 revenue / net_profit / eps / bvps 等

用法:
    uv run python scripts/backfill_balance_sheet.py
    uv run python scripts/backfill_balance_sheet.py --periods 2025Q1,2025Q4
"""

from __future__ import annotations

import argparse
import contextlib
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402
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


def backfill_one_period(period: str, *, dry_run: bool) -> tuple[int, int, int]:
    """单季度 backfill · 返 (fetched, updated, inserted)

    updated:对 stock_yjbb_em 已写的 row 补 3 字段
    inserted:stock_yjbb_em 没披露但 stock_zcfz_em 有的(罕见)
    """
    ak_date = PERIOD_TO_DATE[period]
    try:
        df = ak_call("stock_zcfz_em", date=ak_date)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"stock_zcfz_em({ak_date}) failed: {type(e).__name__}: {e!s:.150}")
        return 0, 0, 0

    records = df_to_records(df)
    if not records:
        return 0, 0, 0

    if dry_run:
        return len(records), 0, 0

    updated = 0
    inserted = 0
    with db_session() as conn, conn.cursor() as cur:
        for r in records:
            code = str(r.get("股票代码") or "").strip()
            if not code:
                continue
            total_assets_raw = _safe(r, "资产-总资产")
            shareholders_eq_raw = _safe(r, "股东权益合计")
            debt_ratio = _safe(r, "资产负债率")
            try:
                cur.execute("SAVEPOINT sp_row")
                # 注意:financial_statements PK (code, report_period)
                # ON CONFLICT 只 update 3 字段 · 不动其他(revenue / net_profit / eps / bvps 等 stock_yjbb_em 写过)
                cur.execute(
                    """
                    INSERT INTO financial_statements
                    (code, report_period, total_assets, shareholders_equity,
                     debt_to_asset_ratio_pct)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (code, report_period) DO UPDATE SET
                        total_assets = EXCLUDED.total_assets,
                        shareholders_equity = EXCLUDED.shareholders_equity,
                        debt_to_asset_ratio_pct = EXCLUDED.debt_to_asset_ratio_pct
                    RETURNING (xmax = 0) AS inserted
                    """,
                    (
                        code,
                        period,
                        (total_assets_raw / 10000) if total_assets_raw is not None else None,
                        (shareholders_eq_raw / 10000) if shareholders_eq_raw is not None else None,
                        debt_ratio,
                    ),
                )
                row = cur.fetchone()
                # xmax=0 → INSERT(新行)· xmax!=0 → UPDATE 已有行
                if row and dict(row).get("inserted"):
                    inserted += 1
                else:
                    updated += 1
                cur.execute("RELEASE SAVEPOINT sp_row")
            except Exception as e:  # noqa: BLE001
                with contextlib.suppress(Exception):
                    cur.execute("ROLLBACK TO SAVEPOINT sp_row")
                logger.warning(f"upsert({code},{period}) failed: {type(e).__name__}: {e!s:.150}")

    return len(records), updated, inserted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="financial_statements 3 字段 backfill · DEC-069 三件套 1"
    )
    parser.add_argument(
        "--periods",
        type=str,
        default=",".join(PERIOD_TO_DATE.keys()),
        help=f"逗号分隔季度 · 默认 {','.join(PERIOD_TO_DATE.keys())}",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    periods = [p.strip() for p in args.periods.split(",") if p.strip()]
    print(f"\n=== balance_sheet backfill · {len(periods)} periods · dry={args.dry_run} ===\n")

    total_fetched = 0
    total_updated = 0
    total_inserted = 0
    for period in periods:
        fetched, updated, inserted = backfill_one_period(period, dry_run=args.dry_run)
        print(f"  [{period}] fetched={fetched} · updated={updated} · new_inserted={inserted}")
        total_fetched += fetched
        total_updated += updated
        total_inserted += inserted

    print(
        f"\n=== done · fetched {total_fetched} · "
        f"updated {total_updated} · new_inserted {total_inserted} ==="
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
