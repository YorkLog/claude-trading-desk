"""DEC-171 周末冷启动④ · 候选池清理执行(用户 2026-08-02 批准)

⚠️ 执行依据:`docs/redesign-2026-08/POOL-GC-APPROVAL.md`(用户全批 · 含两票豁免)
- plan_gc 机械出池清单(TTL 30d + 上限 120)· active 412 → 出池 → 清后 ≈120
- **手工豁免 2 票**:XXXXXX(中航沈飞)/ XXXXXX(荣昌生物)——方向地图 key_stocks 且已入
  coverage_universe(A_light)与 dossier_queue,仅因档案尚未落库致 has_dossier 豁免未生效;
  档案本周落库后下轮 GC 自动豁免(此为时序补丁,非规则例外)
- 软删语义:removed_at + removed_reason,行不删,历史可查可重进

用法:uv run python scripts/execute_pool_gc_approved.py [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.pool_gc import fetch_pool_facts, mark_removed, plan_gc  # noqa: E402

logger = get_logger("fetch")

# 用户批准的时序豁免(方向地图票 · 档案在队未落库)
MANUAL_EXEMPT = {"600760", "688331"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    with db_session() as conn:
        rows = fetch_pool_facts(conn)
        plan = plan_gc(rows)

        ttl = [c for c in plan["ttl_codes"] if c not in MANUAL_EXEMPT]
        cap = [c for c in plan["capacity_codes"] if c not in MANUAL_EXEMPT and c not in set(ttl)]
        skipped = sorted((set(plan["ttl_codes"]) | set(plan["capacity_codes"])) & MANUAL_EXEMPT)
        print(
            f"active={len(rows)} · TTL 出池 {len(ttl)} · 超容驱逐 {len(cap)} · "
            f"手工豁免跳过 {skipped or '∅'} · 预计清后 {len(rows) - len(ttl) - len(cap)}"
        )
        if args.dry_run:
            return

        n_ttl = mark_removed(conn, ttl, "ttl_expired")
        n_cap = mark_removed(conn, cap, "capacity_evicted")
        conn.commit()

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM candidate_pool WHERE removed_at IS NULL")
            row = cur.fetchone()
            after = int(row["n"]) if row else -1

    logger.info(
        f"pool_gc_approved · removed_ttl={n_ttl} removed_capacity={n_cap} "
        f"manual_exempt={sorted(MANUAL_EXEMPT)} active_after={after}"
    )
    print(f"执行完成:TTL 出池 {n_ttl} · 超容驱逐 {n_cap} · 清后 active={after}")


if __name__ == "__main__":
    main()
