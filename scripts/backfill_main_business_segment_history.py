"""ISSUE-0816N 治本其二 · main_business_segment 历史报告期一次性回补(2026-08-17)

**为什么要回补**(先量化再动手 · 方法论 1):
DEC-116/117 指定用「分段毛利率**多期序列**」判皇冠明珠环是真定价权还是伪定价权。
但真核 `main_business_segment` 的期数分布是:

    1 期 1,312 只 / 2 期 5,466 只 / 3 期 410 / 4 期 48 / 5 期 8  ⇒ **89% 的票 ≤2 期**

—— 「序列」在 2 个点上根本画不出趋势。真因不是数据源没有,是
`config/tushare_field_mapping.yaml` 的 `periods_back: 4` 只滚动最近 4 个季度末,
而这张表 2026-06-05 才建 ⇒ 库里只有建表之后滚过的那几期。

**数据源侧真的有**(live 真核 2026-08-17 · 不是猜):
`fina_mainbz_vip(period='20231231', type='P')` 返回全市场数据,`bz_cost` 非空率 0.717。
⇒ 铁律 41.1 伪装5 判据:「等它自己攒够」= 每年只涨 2 期,而回补**不被任何东西阻塞** ⇒ 现在做。

**顺带订正 ISSUE-0816N 登记的诊断**:`bz_cost/bz_profit` **不是「全 null」** ——
全库 86.9% 有值(81,543/93,846),2025Q4 里只有 **116/6,896 只(1.7%)** 整只为空。
600183 生益科技正是那 1.7% 之一,而且是**发行人自己从 FY2024 起不再披露分部成本**:
live 真核 20231231 五段 `bz_cost` **全有**、20241231 与 20250630 **全无**。
⇒ 这不是系统缺陷,是发行人披露口径变更;回补能把 2023 及以前的真实分段毛利率取回来当基线。

用法(幂等 · upsert · 可重复跑):
    uv run python scripts/backfill_main_business_segment_history.py --years 3
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.fetch.tushare_supplement import supplement_table  # noqa: E402

_TABLE = "main_business_segment"


def _anchors(years: int, today: _dt.date) -> list[_dt.date]:
    """每年一个锚点(1/15)· 配 periods_back=4 ⇒ 每锚覆盖该年前一年的四个季度末.

    锚 2026-01-15 → 2025Q4/Q3/Q2/Q1 · 锚 2025-01-15 → 2024 四期 · 以此类推。
    当年已滚动的期由日跑 job 覆盖,这里只补历史。
    """
    return [_dt.date(today.year - i, 1, 15) for i in range(1, years + 1)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=3, help="回补几年(每年 4 个季度末 · 默认 3)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    # Windows GBK 控制台 · 中文/符号不炸
    with contextlib.suppress(AttributeError):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    today = _dt.date.today()
    anchors = _anchors(args.years, today)
    print(f"回补 {_TABLE} · 锚点 {[a.isoformat() for a in anchors]}(每锚 periods_back=4)")
    if args.dry_run:
        return 0

    total_written = 0
    for anchor in anchors:
        try:
            res = supplement_table(_TABLE, target_date=anchor)
        except Exception as e:  # noqa: BLE001 · 单锚失败不阻塞其余(铁律 32 单期独立容错同型)
            print(f"  ✗ {anchor} · {type(e).__name__}: {e!s:.160}")
            continue
        n = int(res.get("upserted") or 0)
        total_written += n
        print(f"  ✓ {anchor} · {res.get('status')} · 写入 {n} 行 · {str(res)[:200]}")
    print(f"\n合计写入 {total_written} 行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
