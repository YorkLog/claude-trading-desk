"""DEC-171 批1 ③ · candidate_pool 加 removed_reason 列 + 刷 v_candidate_pool_early(铁律 33)

Revision ID: 0106
Revises: 0105
Create Date: 2026-08-01

⚠️ DEC-171 钦定(2026-08-01 · v4 全链重构批1 地基)· 重大变更需用户当场拍板
   施工权威 = modules/design_D_datalayer.md §6(池 TTL 治理:removed_at 软删须记 removed_reason)

## 配套 refresh 1 个 view(铁律 33 · 无例外条款)
   candidate_pool 挂 v_candidate_pool_early(2026-08-01 pg_views 实查唯一命中)。
   该视图为显式列定义(非 SELECT *),加列本不破坏它;仍按铁律 33 同段 DROP+CREATE
   原样重建(定义 = pg_get_viewdef 实查快照,零行为变化),防「只加列不动 view」先例松动。

## 铁律 35:expand-only(可空列 · 旧链零改动零感知)· 消费方 = candidate_pool_gc(批1 job)
## 真测验证(post-upgrade · 双库)
```sql
SELECT column_name FROM information_schema.columns
 WHERE table_name='candidate_pool' AND column_name='removed_reason';
SELECT viewname FROM pg_views WHERE viewname='v_candidate_pool_early';
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0106"
down_revision = "0105"
branch_labels = None
depends_on = None

# v_candidate_pool_early 定义快照(2026-08-01 pg_get_viewdef 实查 · 原样重建)
_VIEW_DDL = """
CREATE VIEW v_candidate_pool_early AS
 SELECT code,
    name,
    industry,
    source,
    entry_stage,
    early_signals,
    armed_triggers,
    tracking_tier,
    added_at,
    notes
   FROM candidate_pool
  WHERE removed_at IS NULL AND (entry_stage = ANY (ARRAY['stage_1_germination'::text, 'stage_2_diffusion'::text]))
  ORDER BY added_at DESC
"""


def upgrade() -> None:
    op.add_column(
        "candidate_pool",
        sa.Column(
            "removed_reason",
            sa.Text,
            nullable=True,
            comment="出池原因(ttl_expired/over_capacity/negative_alpha_source/manual · design_D §6)",
        ),
    )
    op.execute("DROP VIEW IF EXISTS v_candidate_pool_early")
    op.execute(_VIEW_DDL)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_candidate_pool_early")
    op.drop_column("candidate_pool", "removed_reason")
    op.execute(_VIEW_DDL)
