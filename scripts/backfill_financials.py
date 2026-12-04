#!/usr/bin/env python
"""financial_statements 表回填(L3a · 2026-05-17 DEC-069)

数据源:akshare stock_yjbb_em(业绩快报 · 一次调用拉全 A 一季度)
策略:5 次调用拉 2025Q1/Q2/Q3/Q4 + 2026Q1(全部已发) · 极少 rate limit 压力
未覆盖字段:total_assets / shareholders_equity / debt_to_asset_ratio_pct(stock_yjbb_em 不提供 · 留 null · 后续接 stock_balance_sheet 补)

字段映射(akshare 中文 → schema 英文):
- 股票代码 → code
- 营业总收入-营业总收入 → revenue(原始单位元 · 写时 ÷10000 = 万元)
- 营业总收入-同比增长 → revenue_yoy_pct
- 净利润-净利润 → net_profit(÷10000)
- 净利润-同比增长 → net_profit_yoy_pct
- 每股收益 → eps
- 每股净资产 → bvps
- 净资产收益率 → roe_pct
- 销售毛利率 → gross_margin_pct
- 最新公告日期 → announcement_date

时长估算:5 次 ak 调用 × 1.5s rate + 5 × 5902 行写 = ~5 分钟

用法:
    uv run python scripts/backfill_financials.py
    uv run python scripts/backfill_financials.py --periods 2025Q1,2025Q2
    uv run python scripts/backfill_financials.py --dry-run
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

# 季度末日 → akshare 参数 + report_period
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
    """单季度 backfill · 返回 (fetched, inserted)"""
    ak_date = PERIOD_TO_DATE.get(period)
    if not ak_date:
        raise ValueError(f"unknown period {period}")

    try:
        df = ak_call("stock_yjbb_em", date=ak_date)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"stock_yjbb_em({ak_date}) failed: {type(e).__name__}: {e!s:.150}")
        return 0, 0

    records = df_to_records(df)
    if not records:
        return 0, 0

    inserted = 0
    if dry_run:
        return len(records), 0

    # 每行用 SAVEPOINT(嵌套子事务)· 单行失败 ROLLBACK TO SAVEPOINT 不影响整批
    with db_session() as conn, conn.cursor() as cur:
        for r in records:
            code = str(r.get("股票代码") or "").strip()
            if not code:
                continue
            revenue = _safe(r, "营业总收入-营业总收入")
            net_profit = _safe(r, "净利润-净利润")

            # announcement_date 可能是 pandas NaT · 转 None
            ann_date = r.get("最新公告日期")
            try:
                # pandas NaT 是 float('nan') 等价 · _safe 处理 NaN 但 date 不能 cast 到 float
                # 直接判断 isinstance(ann_date, date) 否则置 None
                from datetime import date as _date_t

                if not isinstance(ann_date, _date_t):
                    ann_date = None
            except Exception:  # noqa: BLE001
                ann_date = None

            try:
                cur.execute("SAVEPOINT sp_row")
                cur.execute(
                    """
                    INSERT INTO financial_statements
                    (code, report_period, announcement_date, revenue, revenue_yoy_pct,
                     net_profit, net_profit_yoy_pct, gross_margin_pct, roe_pct,
                     eps, bvps)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (code, report_period) DO UPDATE SET
                        announcement_date = EXCLUDED.announcement_date,
                        revenue = EXCLUDED.revenue,
                        revenue_yoy_pct = EXCLUDED.revenue_yoy_pct,
                        net_profit = EXCLUDED.net_profit,
                        net_profit_yoy_pct = EXCLUDED.net_profit_yoy_pct,
                        gross_margin_pct = EXCLUDED.gross_margin_pct,
                        roe_pct = EXCLUDED.roe_pct,
                        eps = EXCLUDED.eps,
                        bvps = EXCLUDED.bvps
                    """,
                    (
                        code,
                        period,
                        ann_date,
                        (revenue / 10000) if revenue is not None else None,  # 元→万元
                        _safe(r, "营业总收入-同比增长"),
                        (net_profit / 10000) if net_profit is not None else None,
                        _safe(r, "净利润-同比增长"),
                        _safe(r, "销售毛利率"),
                        _safe(r, "净资产收益率"),
                        _safe(r, "每股收益"),
                        _safe(r, "每股净资产"),
                    ),
                )
                cur.execute("RELEASE SAVEPOINT sp_row")
                inserted += 1
            except Exception as e:  # noqa: BLE001
                with contextlib.suppress(Exception):  # SAVEPOINT rollback 失败不阻塞
                    cur.execute(
                        "ROLLBACK TO SAVEPOINT sp_row"
                    )  # nested rollback failure · let outer transaction handle
                logger.warning(f"upsert({code},{period}) failed: {type(e).__name__}: {e!s:.150}")

    return len(records), inserted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="financial_statements backfill · DEC-069 L3a")
    parser.add_argument(
        "--periods",
        type=str,
        default=",".join(PERIOD_TO_DATE.keys()),
        help=f"逗号分隔季度 · 默认 {','.join(PERIOD_TO_DATE.keys())}",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    periods = [p.strip() for p in args.periods.split(",") if p.strip()]
    print(
        f"\n=== financial_statements backfill · {len(periods)} periods · dry={args.dry_run} ===\n"
    )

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
