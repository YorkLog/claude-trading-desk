"""DEC-085 v8 Step 25.D · recommendation_outcomes 加 decision_id UUID · outcome_review 改读 decisions(2026-05-29)

Revision ID: 0026
Revises: 0025
Create Date: 2026-05-29

⚠️ DEC-085 v8 钦定(2026-05-29)· Step 25.D 漏斗收尾块 3 · 不允许凭感觉删除
详见 docs/decisions/DEC-085-systematic-upgrade-v8-2026-05-29.md 第 6 节
     + docs/plans/V8_STEP_25_FUNNEL_CLOSEOUT.md 块 3

防回归铁律 33:alembic ADD COLUMN 到带 view 的表 · 必须配套 refresh view
  · 真核 grep `CREATE.*VIEW.*recommendation_outcomes|FROM recommendation_outcomes` → 0 view 引用
    (view_stocks/futures/lh_decisions 建在 decisions 表 · 不引用 recommendation_outcomes)
  · 故本 migration 无需 refresh view

## 为什么(背景)

- `daily_recommendations` 表全 src 0 INSERT 路径(DEC-079 P1-3 已知 · 长期 0 行)
- v8 真实推荐出口 = `decisions` 表(evening_recommendation 通过 record_decision 写 · task_id='evening_recommendation')
- outcome_review 应读 decisions(真数据)· 不是 daily_recommendations(僵尸表)

## schema 障碍

- `recommendation_outcomes.recommendation_id` = int + FK→daily_recommendations.id(0010)
- `decisions.id` = UUID
- 治本:加 `decision_id UUID NULL` 列(指向 decisions.id · 无 FK · 避免跨表硬耦合)
  · 旧 `recommendation_id` int 列保留 nullable(backwards compat · daily_recommendations 僵尸表不 DROP)

## 兼容性

- decision_id NULL backwards compat(老 recommendation_outcomes 行无此值)
- recommendation_id 仍保留(老行 + 老 caller 兼容)· v8 起 outcome_review 走 decision_id
- daily_recommendations 表保留空表(不 DROP · 避免 FK / 潜在依赖)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "0026"
down_revision: str | Sequence[str] | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """ADD COLUMN recommendation_outcomes.decision_id UUID NULL · v8 outcome_review 走 decisions."""
    op.add_column(
        "recommendation_outcomes",
        sa.Column("decision_id", postgresql.UUID(as_uuid=False), nullable=True),
    )
    # idx · decision_id fast lookup(聚合 join)
    op.create_index(
        "idx_recommendation_outcomes_decision_id",
        "recommendation_outcomes",
        ["decision_id"],
        postgresql_where=sa.text("decision_id IS NOT NULL"),
    )
    # 注:UNIQUE(decision_id, date) 去重约束在 0027(DEC-085 Step 25 审计修)·
    #     0026 已应用到 test DB · 新约束走新 migration 避免"编辑已应用 migration"不一致


def downgrade() -> None:
    """逆操作 · DROP index + column."""
    op.drop_index(
        "idx_recommendation_outcomes_decision_id",
        table_name="recommendation_outcomes",
    )
    op.drop_column("recommendation_outcomes", "decision_id")
