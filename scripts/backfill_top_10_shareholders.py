#!/usr/bin/env python
"""shareholders_history 表 top10_concentration_pct + institution_holding_pct 补完
(L3b-supplement · 2026-05-17 DEC-069 三件套 2)

数据源:akshare stock_gdfx_top_10_em(symbol='shXXXXXX', date='20250331')
策略:target = holdings 4 持仓 + candidate_pool 活跃 · 5 季度逐次调用

字段映射 + 计算:
- 占总股本持股比例(%) SUM 10 行 → top10_concentration_pct
- 股东名称 含机构关键词 → 累加进 institution_holding_pct
  机构关键词:'基金' / '社保' / 'QFII' / '保险' / '信托' / '资管' / '证券' /
              '陆股通' / '香港中央' / '汇金' / '证金' / '中证' / '万家' /
              '易方达' / '嘉实' / '南方' / '广发' / '华夏' / '富国'

UPSERT to shareholders_history(PK code+snapshot_date)
- snapshot_date 用季度末日期(20250331 / 20250630 等)· INSERT 新 row(跟 stock_zh_a_gdhs 的 ann_date row 不冲突)

时长:5 季度 × ~54 股 × 1.5s rate ≈ 7 分钟

用法:
    uv run python scripts/backfill_top_10_shareholders.py
    uv run python scripts/backfill_top_10_shareholders.py --include-candidate-pool false
    uv run python scripts/backfill_top_10_shareholders.py --extra-codes 002496,300442
"""

from __future__ import annotations

import argparse
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.mcp_servers._helpers import ak_call, df_to_records  # noqa: E402

logger = get_logger("db")

PERIOD_TO_DATE = {
    "2025Q1": ("20250331", date(2025, 3, 31)),
    "2025Q2": ("20250630", date(2025, 6, 30)),
    "2025Q3": ("20250930", date(2025, 9, 30)),
    "2025Q4": ("20251231", date(2025, 12, 31)),
    "2026Q1": ("20260331", date(2026, 3, 31)),
}

# 机构股东关键词(SUM 进 institution_holding_pct)
INSTITUTION_KEYWORDS = [
    "基金",
    "社保",
    "QFII",
    "保险",
    "信托",
    "资管",
    "证券",
    "陆股通",
    "香港中央",
    "汇金",
    "证金",
    "中证",
    "万家",
    "易方达",
    "嘉实",
    "南方",
    "广发",
    "华夏",
    "富国",
    "中欧",
    "招商",
    "兴全",
    "工银",
    "建信",
    "国泰",
    "博时",
]


def normalize_to_akshare(code: str) -> str:
    """6 位 code → akshare gdfx_top_10 接口格式(shXXXXXX / szXXXXXX / bj430047)

    输入支持:'XXXXXX' / 'shXXXXXX' / 'SZXXXXXX' / 'XXXXXX' / 'sz.XXXXXX'
    """
    s = code.strip().lower().replace(".", "")
    # 移除前缀 sh/sz/bj 或后缀 sh/sz/bj
    for prefix in ("sh", "sz", "bj"):
        if s.startswith(prefix):
            s = s[2:]
            break
    if s.endswith(("sh", "sz", "bj")):
        s = s[:-2]
    # 取 6 位数字
    raw = "".join(c for c in s if c.isdigit())[:6]
    if len(raw) != 6:
        return ""
    first = raw[0]
    if first == "6":
        return f"sh{raw}"
    if first in ("0", "3"):
        return f"sz{raw}"
    if first in ("8", "4"):
        return f"bj{raw}"
    return f"sh{raw}"  # fallback


def collect_target_codes(include_pool: bool = True, extra: list[str] | None = None) -> list[str]:
    """target = holdings 4 持仓 + candidate_pool 活跃 + 命令行 extra"""
    codes: set[str] = set()

    with db_session() as conn:
        # holdings 当前持仓
        sql_h = "SELECT code FROM holdings WHERE closed_at IS NULL ORDER BY code"
        with conn.execute(sql_h) as cur:
            for r in cur.fetchall():
                c = str(dict(r).get("code") or "").strip()
                if c:
                    codes.add(c)

        # candidate_pool 活跃
        if include_pool:
            sql_p = "SELECT code FROM candidate_pool WHERE removed_at IS NULL ORDER BY code"
            with conn.execute(sql_p) as cur:
                for r in cur.fetchall():
                    c = str(dict(r).get("code") or "").strip()
                    if c and c != "999999":  # 排测试数据
                        codes.add(c)

    if extra:
        for c in extra:
            c = c.strip()
            if c:
                codes.add(c)

    return sorted(codes)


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


def is_institution(holder_name: str) -> bool:
    if not holder_name:
        return False
    return any(kw in holder_name for kw in INSTITUTION_KEYWORDS)


def fetch_one(code: str, period: str) -> tuple[float | None, float | None]:
    """单股单季 · 返 (top10_concentration_pct, institution_holding_pct)

    返 (None, None) 表示 ak fetch fail / 数据空。
    """
    ak_date, _ = PERIOD_TO_DATE[period]
    ak_symbol = normalize_to_akshare(code)
    if not ak_symbol:
        return None, None
    try:
        df = ak_call("stock_gdfx_top_10_em", symbol=ak_symbol, date=ak_date)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"stock_gdfx_top_10_em({ak_symbol},{ak_date}) failed: {type(e).__name__}: {e!s:.150}"
        )
        return None, None

    records = df_to_records(df)
    if not records:
        return None, None

    top10_sum = 0.0
    inst_sum = 0.0
    for r in records:
        pct = _safe(r, "占总股本持股比例")
        if pct is None:
            continue
        top10_sum += pct
        holder = str(r.get("股东名称") or "")
        if is_institution(holder):
            inst_sum += pct

    # 区分:fetch 失败 = 全 None(已经在前面 return None, None 处理)
    # 这里 fetch 成功:top10_sum > 0(有数据)· inst_sum 可能 = 0(无机构股东 · 真实数据)
    return (
        top10_sum if top10_sum > 0 else None,
        inst_sum,  # 真返 0.0 表示"无机构股东" · 区分 None(fetch 失败)
    )


def upsert_one(
    code: str,
    period: str,
    top10_pct: float | None,
    inst_pct: float | None,
) -> bool:
    """UPSERT shareholders_history · snapshot_date = 季度末日期"""
    if top10_pct is None and inst_pct is None:
        return False
    _, snapshot_date = PERIOD_TO_DATE[period]
    with db_session() as conn, conn.cursor() as cur:
        try:
            cur.execute(
                """
                INSERT INTO shareholders_history
                (code, snapshot_date, top10_concentration_pct, institution_holding_pct)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (code, snapshot_date) DO UPDATE SET
                    top10_concentration_pct = EXCLUDED.top10_concentration_pct,
                    institution_holding_pct = EXCLUDED.institution_holding_pct
                """,
                (code, snapshot_date, top10_pct, inst_pct),
            )
            return True
        except Exception as e:  # noqa: BLE001
            logger.warning(f"upsert({code},{period}) failed: {type(e).__name__}: {e!s:.150}")
            return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="shareholders_history top10/institution backfill · DEC-069 三件套 2"
    )
    parser.add_argument(
        "--periods",
        type=str,
        default=",".join(PERIOD_TO_DATE.keys()),
    )
    parser.add_argument(
        "--include-candidate-pool",
        type=str,
        default="true",
        choices=["true", "false"],
    )
    parser.add_argument(
        "--extra-codes",
        type=str,
        default="",
        help="逗号分隔 6 位股票代码 · 额外补充(候选池外)",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    periods = [p.strip() for p in args.periods.split(",") if p.strip()]
    include_pool = args.include_candidate_pool.lower() == "true"
    extra = (
        [c.strip() for c in args.extra_codes.split(",") if c.strip()] if args.extra_codes else []
    )

    codes = collect_target_codes(include_pool=include_pool, extra=extra)
    print(f"\n=== top_10_shareholders backfill · {len(codes)} codes × {len(periods)} periods ===")
    print(f"include_pool={include_pool} · extra={len(extra)} · dry={args.dry_run}\n")

    total_upserted = 0
    total_skipped = 0
    total_failed = 0
    for i, code in enumerate(codes, 1):
        for period in periods:
            top10, inst = fetch_one(code, period)
            if top10 is None and inst is None:
                total_failed += 1
                continue
            if args.dry_run:
                print(f"  [DRY {code} {period}] top10={top10} · inst={inst}")
                total_skipped += 1
                continue
            ok = upsert_one(code, period, top10, inst)
            if ok:
                total_upserted += 1
            else:
                total_failed += 1
        if i % 5 == 0 or i == len(codes):
            print(f"  进度 {i}/{len(codes)} · upserted={total_upserted} · failed={total_failed}")

    print(
        f"\n=== done · {total_upserted} upserted · {total_failed} failed · "
        f"{total_skipped} dry-skipped ==="
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
