"""PMI 回补(DEC-321 · 2026-10-31)· tushare `cn_pmi` 显式 fields → `china_macro_monthly`

## 为什么需要它

10-28 换 tushare 新域名后 `cn_pmi` 不带 fields 的默认调用被拒(「指定了返回列,但是列名不匹配」),`tushare_macro_supplement` 10-28 / 29 / 30
每日 fail,PMI 单源 ⇒ `regime_context` 增长轴读旧值;**10 月 PMI 统计局 10-31(周六)9:30 已发布**,表里最新仍是 9 月。
写方已修(`_MACRO_INDICATORS` 显式 `fields='month,pmi010000'` · 小写列 · `_macro_rows` 大小写不敏感)。本脚本 = 同一条写码的区间版:
**复用 `tushare_macro_supplement(start_month=)`**(增量与回补走同一条取数码 · `pending_work #384` 教训),`--dry-run` 只取数不写。

## 用法

    uv run python scripts/backfill_pmi_tushare.py --dry-run                 # 默认近 14 个月 · 只打印会 upsert 的期与值
    uv run python scripts/backfill_pmi_tushare.py --start-month 202501      # 写库(冲突键 indicator + period_date · 幂等)
退出码:0 = 取到 ≥1 期 · 1 = 0 期 / 失败。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.time_utils import today_cn  # noqa: E402
from src.fetch import tushare_supplement as ts  # noqa: E402


def _default_start(today: dt.date) -> str:
    y, m = today.year, today.month
    m -= 13
    while m <= 0:
        m += 12
        y -= 1
    return f"{y}{m:02d}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PMI 回补(tushare cn_pmi · 显式 fields)")
    ap.add_argument("--start-month", help="YYYYMM · 默认近 14 个月")
    ap.add_argument("--dry-run", action="store_true", help="只取数 + 解析,不写库")
    a = ap.parse_args(argv)
    today = today_cn()
    start = a.start_month or _default_start(today)
    if a.dry_run:
        ind = ts._MACRO_INDICATORS[0]
        params = ts._macro_fetch_params(today, ind["freq"], start)
        params["fields"] = ind["fields"]
        df = getattr(ts._ensure_pro(), ind["api"])(**params)
        recs = df.to_dict("records") if df is not None and len(df) else []
        rows = ts._macro_rows(recs, ind)
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "params": params,
                    "periods": [(r["period_date"].isoformat(), r["value"]) for r in rows],
                },
                ensure_ascii=False,
                default=str,
            )
        )
        return 0 if rows else 1
    res = ts.tushare_macro_supplement(today, start_month=start)
    print(json.dumps(res, ensure_ascii=False, default=str))
    return 0 if res.get("fetched") else 1


if __name__ == "__main__":
    raise SystemExit(main())
