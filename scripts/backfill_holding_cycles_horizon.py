"""pending_work#137 · holding_cycles.holding_horizon 历史回填(0143 配套 · 2026-08-17)

DEC-192 §6-4 原文治法:「归档时把 `holding_horizon` 一并固化进 `holding_cycles`
(加列 + `_archive_cycle_raw` 透传),**历史行按 `decisions` 回填或标 unknown**」。

回填口径(**只认能对上的,对不上如实留 NULL —— 不猜**):
  对每个已归档周期 (account_id, code, cycle_seq),取该周期**开仓日 ~ 平仓日**窗口内、
  同 code 同 account 的 `decisions` 里 buy/add 类行的 `holding_horizon`,
  取**众数**;窗口内无记录 / 全为 NULL ⇒ 留 NULL。
  🔴 不用「该 code 最近一条决策」兜底 —— 那会把后一个周期的轨道倒灌进前一个周期,
  而分轨赔率的全部意义就是别把不同周期的东西混在一起(这正是本条要治的病)。

用法(幂等 · 只写 holding_horizon IS NULL 的行):
    uv run python scripts/backfill_holding_cycles_horizon.py [--dry-run]
"""

from __future__ import annotations

import argparse
import contextlib
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402

_SQL_CYCLES = """
SELECT cycle_id, account_id, code, cycle_seq, opened_at, closed_at
FROM holding_cycles WHERE holding_horizon IS NULL ORDER BY cycle_id
"""

# ⚠️ 窗口两端各留 1 天余量:开仓决策常在开仓日前一晚的研究会落库(20:30 裁决 → 次日执行)
_SQL_DECISIONS = """
SELECT holding_horizon FROM decisions
WHERE stock_code = %(code)s AND holding_horizon IS NOT NULL
  AND action_type IN ('buy','conditional_buy')  -- enum 无 'add'(加仓走 buy · 真核 enum_range)
  AND created_at >= %(opened)s::timestamptz - interval '1 day'
  AND created_at <= COALESCE(%(closed)s::timestamptz, now()) + interval '1 day'
"""


def main() -> int:
    with contextlib.suppress(AttributeError):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    filled = 0
    left_null = 0
    with db_session() as conn:
        rows = [dict(r) for r in conn.execute(_SQL_CYCLES).fetchall()]
        print(f"待回填周期 {len(rows)} 个")
        for r in rows:
            hits = [
                dict(x)["holding_horizon"]
                for x in conn.execute(
                    _SQL_DECISIONS,
                    {"code": r["code"], "opened": r["opened_at"], "closed": r["closed_at"]},
                ).fetchall()
            ]
            if not hits:
                left_null += 1
                print(f"  - {r['code']} seq{r['cycle_seq']} · 窗口内无 buy/add 决策 ⇒ 留 NULL")
                continue
            cnt = Counter(hits)
            ranked = cnt.most_common()
            # 🔴 平票不猜:`most_common` 平票时按插入序返回 = 不确定的结果,而分轨赔率的
            #    全部意义就是别把不同轨的东西混在一起 —— 平票留 NULL 比编一个轨道好。
            if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
                left_null += 1
                print(f"  - {r['code']} seq{r['cycle_seq']} · 轨道平票 {dict(cnt)} ⇒ 留 NULL(不猜)")
                continue
            top, n = ranked[0]
            note = "" if len(cnt) == 1 else f"(混轨 {dict(cnt)} · 取众数)"
            print(f"  ✓ {r['code']} seq{r['cycle_seq']} → {top} · n={n}/{len(hits)} {note}")
            if not args.dry_run:
                conn.execute(
                    "UPDATE holding_cycles SET holding_horizon = %s WHERE cycle_id = %s",
                    (top, r["cycle_id"]),
                )
            filled += 1
    print(f"\n{'[dry-run] ' if args.dry_run else ''}回填 {filled} · 留 NULL {left_null}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
