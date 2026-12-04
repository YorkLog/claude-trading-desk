"""灌 `data_quality_tier`(0137 · 阶段 1 项1 · 2026-08-16)· 幂等可重跑 · 代码为准.

**注册表本体在 `src/core/quality_tier.py`**,本表是它的落库镜像。
为什么代码在前、表在后:`worst()` 要在 20:08 build 路径里算派生量的层,不能走 DB 往返;
而 MCP / SQL / `gen_system_map` 契约校验(阶段 2 线B)要能 JOIN,所以也要落库。

⇒ **单向同步**:代码 → 表。表里多出来的键(代码已删)一律清掉,
否则会留下「注册表说有、代码里没有」的幽灵条目 —— 那正是 `gen_system_map` 要抓的漂移形态。

用法:
    uv run python scripts/seed_data_quality_tier.py            # dry-run
    uv run python scripts/seed_data_quality_tier.py --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from psycopg.rows import dict_row  # noqa: E402

from src.core.quality_tier import REGISTRY, l3_sole_gates, summary  # noqa: E402
from src.db.pool import db_session  # noqa: E402

_UPSERT = """
INSERT INTO data_quality_tier
  (field_key, tier, l3_kind, produced_by, question, unit_domain, consumers, on_missing,
   gate_role, falsifiable_by, varies_by_row, owner_ref, notes, updated_at)
VALUES (%(key)s,%(tier)s,%(l3k)s,%(prod)s,%(q)s,%(unit)s,%(cons)s,%(miss)s,
        %(role)s,%(fals)s,%(vary)s,%(owner)s,%(notes)s, NOW())
ON CONFLICT (field_key) DO UPDATE SET
  tier=EXCLUDED.tier, l3_kind=EXCLUDED.l3_kind, produced_by=EXCLUDED.produced_by,
  question=EXCLUDED.question, unit_domain=EXCLUDED.unit_domain, consumers=EXCLUDED.consumers,
  on_missing=EXCLUDED.on_missing, gate_role=EXCLUDED.gate_role,
  falsifiable_by=EXCLUDED.falsifiable_by, varies_by_row=EXCLUDED.varies_by_row,
  owner_ref=EXCLUDED.owner_ref, notes=EXCLUDED.notes, updated_at=NOW()
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    s = summary()
    print(f"代码侧注册表:{s['total']} 个字段 · {s['by_tier']} · L3 细分 {s['by_l3_kind']}")
    print(f"逐行分层字段:{s['varies_by_row']}")
    # ⚠️ print 里不放 emoji:本机控制台是 GBK,`\U0001f534` 直接抛 UnicodeEncodeError
    print("\n[铁律①冲突] L3 单独作为闸门/排序唯一依据的字段(列出不修 · 铁律 41.6 待用户裁):")
    for ft in l3_sole_gates():
        print(f"  - {ft.key:38s} [{ft.gate_role}] {ft.question}")

    if not args.apply:
        print("\n[dry-run] 未写入。加 --apply 真写。")
        return 0

    code_keys = {ft.key for ft in REGISTRY}
    with db_session() as conn:
        cur = conn.cursor(row_factory=dict_row)
        for ft in REGISTRY:
            cur.execute(
                _UPSERT,
                {
                    "key": ft.key,
                    "tier": ft.tier,
                    "l3k": ft.l3_kind,
                    "prod": ft.produced_by,
                    "q": ft.question,
                    "unit": ft.unit_domain,
                    "cons": json.dumps(list(ft.consumers), ensure_ascii=False),
                    "miss": ft.on_missing,
                    "role": ft.gate_role,
                    "fals": ft.falsifiable_by,
                    "vary": ft.varies_by_row,
                    "owner": ft.owner_ref,
                    "notes": ft.notes or None,
                },
            )
        db_keys = {
            str(r["field_key"])
            for r in cur.execute("SELECT field_key FROM data_quality_tier").fetchall()
        }
        ghosts = sorted(db_keys - code_keys)
        if ghosts:
            cur.execute("DELETE FROM data_quality_tier WHERE field_key = ANY(%(g)s)", {"g": ghosts})
            print(f"\n清掉代码里已不存在的幽灵条目 {len(ghosts)} 个:{ghosts}")
        n = cur.execute("SELECT count(*) AS n FROM data_quality_tier").fetchone()
        print(f"\n[apply] data_quality_tier 现有 {dict(n or {}).get('n')} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
