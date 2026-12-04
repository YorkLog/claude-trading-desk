"""W3-6 · `hot_money_detail_ts` 一次性历史回补(tushare `hm_detail` 2023-01 起 · DEC-246 · 2026-09-26).

用途:tushare 游资明细四年史让派系胜率复算(`scripts/skill_recompute/b10_hm_pg_ts_winrate.py`)有样本;
      iFinD 派系表 `hot_money_detail` 只从 2026-06-05 起且每日 ~28 行(tushare 同日 244 行)。
取法:按月区间 `start_date / end_date` + offset 分页(单次上限 2000 行)· 与 yaml 日更条目 `hot_money_detail_ts` **同一套映射**
      (列名 / 合成 seq / 剥后缀)· `_upsert_rows` 幂等 ⇒ 重跑不重不漏。零 iFinD 配额。

    uv run python scripts/backfill_hm_detail_ts.py --from 2023-01-01 --to 2026-09-24 [--dry-run]

为什么不走 `tushare_supplement --backfill-dates`:那条按日历日逐日调(≈1,360 次),而区间调 ≈45 个月 × 2~3 页;
接口限量 2000 行/次 ⇒ 按月分页不会撞顶(09-24 单日 244 行 · 月均 ~5,000 行)。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.logging import get_logger  # noqa: E402
from src.fetch.tushare_supplement import (  # noqa: E402
    _apply_synthetic_seq,
    _ensure_pro,
    _fetch_paged,
    _load_config,
    _to_iso_date,
    _to_native,
    _to_raw_code,
    _upsert_rows,
)

logger = get_logger("fetch")
YAML_ENTRY = "hot_money_detail_ts"


def month_ranges(start: _dt.date, end: _dt.date) -> list[tuple[str, str]]:
    """[start, end] 按自然月切 (YYYYMMDD, YYYYMMDD) 闭区间(纯函数)."""
    out: list[tuple[str, str]] = []
    cur = start
    while cur <= end:
        nxt_month = (cur.replace(day=1) + _dt.timedelta(days=32)).replace(day=1)
        last = min(nxt_month - _dt.timedelta(days=1), end)
        out.append((cur.strftime("%Y%m%d"), last.strftime("%Y%m%d")))
        cur = last + _dt.timedelta(days=1)
    return out


def map_rows(records: list[dict[str, Any]], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """tushare 原始行 → PG 行(与 `supplement_table` 同一套 yaml 映射:seq 合成 · 剥后缀 · 日期 ISO)."""
    seq_by = cfg.get("synthetic_seq_by") or []
    if seq_by:
        _apply_synthetic_seq(records, seq_by, str(cfg.get("seq_field", "seq")))
    fm: dict[str, str] = cfg.get("field_map") or {}
    out: list[dict[str, Any]] = []
    for rec in records:
        row: dict[str, Any] = {
            cfg["code_field"]: _to_raw_code(str(rec.get(cfg["code_source_col"]) or "")),
            cfg["date_column"]: _to_iso_date(rec.get(cfg["date_source_col"])),
        }
        for pg_col, ts_col in fm.items():
            if ts_col in rec:
                row[pg_col] = _to_native(rec[ts_col])
        out.append(row)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="hot_money_detail_ts 历史回补(tushare hm_detail · 零 iFinD 配额)"
    )
    p.add_argument("--from", dest="start", required=True, type=_dt.date.fromisoformat)
    p.add_argument("--to", dest="end", required=True, type=_dt.date.fromisoformat)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    cfg = (_load_config().get("tables") or {})[YAML_ENTRY]
    pro = _ensure_pro()
    api_fn = getattr(pro, cfg["tushare_api"])
    page = int(cfg.get("page_size", 2000))
    total_fetched = total_up = 0
    for s, e in month_ranges(args.start, args.end):
        t0 = time.time()
        try:
            records = _fetch_paged(api_fn, {"start_date": s, "end_date": e}, True, page)
        except Exception as exc:  # noqa: BLE001 · 单月失败不阻塞(铁律 32 记 warning)
            logger.warning(
                f"backfill hm_detail_ts · {s}~{e} fail · {type(exc).__name__}: {exc!s:.120}"
            )
            continue
        rows = map_rows(records, cfg)
        up = (
            0
            if args.dry_run
            else _upsert_rows(cfg["target_table"], rows, cfg.get("source_vendor", "tushare"))
        )
        total_fetched += len(records)
        total_up += up
        print(f"{s}~{e}: fetched {len(records)} upserted {up} ({time.time() - t0:.1f}s)")
        time.sleep(0.3)  # 温和限频(文档未标限频 · 5000 档以上每分钟 500 次)
    print(f"DONE fetched={total_fetched} upserted={total_up} dry_run={args.dry_run}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
