"""存量 NaN 改 NULL:解禁 / 质押表的数值列(数据彻查 T8 · 2026-10-31 · 用户授权回写 · 先 --dry-run 核)

    uv run python scripts/backfill_nan_to_null.py --dry-run
    uv run python scripts/backfill_nan_to_null.py

## 为什么

tushare DataFrame 的缺失值是 float('nan'),原样写进 PG 成了 `NaN` 而不是 NULL。PG 里 NaN 大于任何数 ⇒ `ORDER BY` / `sum` / `HAVING` 被带歪
(`share_float_unlock.float_ratio` 约 2.4 万行)。写方与读方已修(写 NULL · 读 NULLIF);本脚本清存量。

## 边界(铁律 46 ②)

只把 `'NaN'` 改成 NULL,不删行、不碰有数的格;每列单独一条 UPDATE,幂等(第二次跑读 0)。列清单写死在 `TARGETS`。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402

#: 表 → 数值列(现查 information_schema @2026-10-31 · 只列解禁 / 质押这两族)
TARGETS: dict[str, tuple[str, ...]] = {
    "share_float_unlock": ("float_ratio", "float_share"),
    "share_pledge_history": ("pledge_pct_of_holder", "pledge_pct_of_total"),
    "pledge_stat_weekly": ("pledge_ratio", "rest_pledge", "total_share", "unrest_pledge"),
    "pledge_holder_latest": (
        "holder_total_ratio",
        "holding_amount",
        "pledge_pct_of_holder",
        "pledged_amount",
    ),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    total = 0
    with db_session() as conn:
        for table, cols in TARGETS.items():
            for col in cols:
                row = conn.execute(
                    f"SELECT count(*) AS n FROM {table} WHERE {col} = 'NaN'::numeric"  # noqa: S608 · 常量
                ).fetchone()
                n = int((row or {}).get("n") or 0)
                total += n
                if n and not a.dry_run:
                    with conn.transaction():
                        conn.execute(
                            f"UPDATE {table} SET {col} = NULL WHERE {col} = 'NaN'::numeric"  # noqa: S608 · 常量
                        )
                print(f"{table}.{col}: NaN {n} 行{'(dry-run 未写)' if a.dry_run else ''}")
    print(f"合计 {total} 格")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
