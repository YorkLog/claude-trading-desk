"""0338 · expand:`battle_plan_daily.pick_skips` —— 线级最强票明确跳过随作战计划落库(DEC-334 C-1 · 2026-11-12)

## 病

DEC-334 C-1 起研判场线级最强票每只必须落在清单 / 梯队 / `pick_skips` 明确跳过三处之一(写口 `battle_plan.line_pick_coverage_errs`)。
跳过的 `{code, kind, evidence}` 写口已逐条核过(kind 只收五种 · 机器核 / 证据核),却只回印在回执里、不落库 ⇒
周会按 kind 念线级最强票的去向、HTML 看板印「线级最强票去向表」都读不到。

## 改什么

| 对象 | 改动 |
|---|---|
| `battle_plan_daily.pick_skips` | 新列 `JSONB NOT NULL DEFAULT '[]'` · 写口校验过的跳过原样 `[{code, kind, evidence[]}]` · 同一晚重交整份覆盖(与 `lines` / `emergent` 同语义)|

写方 `src/db/battle_plan.upsert_plan`(`record_battle_plan`)· 读方 `battle_plan_snapshot` / `read_plan`(`query_battle_plan.pick_skips`)。
expand-only(铁律 35)· `ADD COLUMN IF NOT EXISTS` 幂等 · downgrade 删列。

Revision ID: 0338
Revises: 0337
Create Date: 2026-11-12
"""

from __future__ import annotations

from alembic import op

revision = "0338"
down_revision = "0337"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE battle_plan_daily ADD COLUMN IF NOT EXISTS pick_skips JSONB NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute(
        "COMMENT ON COLUMN battle_plan_daily.pick_skips IS "
        "'线级最强票明确跳过(DEC-334 C-1 · 迁移 0338 · 默认 []):[{code, kind ∈ hard_redflag / line_blocked / hard_fact / "
        "ticket_reading / line_view_weak, evidence[]}] · 写口 battle_plan.line_pick_coverage_errs 核过才落 · 同晚重交整份覆盖 · "
        "读方 query_battle_plan.pick_skips(周会去向 · 看板去向表)'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE battle_plan_daily DROP COLUMN IF EXISTS pick_skips")
