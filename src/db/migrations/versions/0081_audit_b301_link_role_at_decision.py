"""审计 B3-01 · decisions 加 link_role_at_decision 快照列 + refresh 3 view(铁律33)(2026-06-16 ship)

Revision ID: 0081
Revises: 0080
Create Date: 2026-06-16

⚠️ 2026-06-16 全系统审计 B3-01 治本 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/FULL_SYSTEM_AUDIT_2026-06-16_REPORT.md(B3-01)

## 为什么加 link_role_at_decision(B3-01 · 北极星证伪仪器 PIT 根修)

审计 B3-01 坐实:winrate_strata link_role 维 LATERAL 读 active_directions WHERE
status='active'(当前可变态 · direction_key PK in-place upsert 周度重研究原地更新 · 无时序快照)
→ 北极星 lead-lag 证伪维 look-ahead 污染(112 决策回填"未来"链位置 · leader 61.82% vs
upstream 7.69% 全由污染决策算 · edge 真假误判)。同 entry_stage_at_decision(0067 · DEC-122
批3-1)治理的 cohort 漂移病根 —— winrate_strata 三个 LATERAL 中 entry_stage(0067)/ regime
(date<=decision_date)已防 PIT look-ahead,唯独 link_role 漏(审计透镜病根③ 时序竞态)。

治本:决策落库时固化当刻 link_role 快照(代码层从 active_directions 读 · 非 LLM 传)·
winrate_strata 分层改用 COALESCE 快照优先(历史行 lateral 加 created_at<=decision_date 兜底)
→ cohort 固化 · 判决可收敛。

## 设计选择(照 0067 entry_stage_at_decision 同款)

- TEXT nullable 无 CHECK:值由代码层从 active_directions.key_stocks link_role 复制(已受
  0035 LINK_ROLE_VALUES 约束)· 快照列不加 CHECK = 词表未来演进时历史快照仍合法(PIT 语义)
- 无 FK:快照脱离 active_directions 行生命周期(in-place upsert churn 正是病根)
- 部分索引(非 NULL)对齐 0067 / 0034 / 0041 同款

## 铁律 33 + 铁律 35 配套

decisions 3 view(view_stocks/futures/lh_decisions = SELECT * 展开存储)· ADD COLUMN 不传播
→ 必须同 migration DROP+CREATE 3 view · CI test_decisions_view_table_parity 守护。
additive only(expand 段 · 老代码不写该列只留 NULL · COALESCE 兜底 lateral · 无 schema-leads-code
断裂风险 · 铁律35 无需 contract 段)。

## 真核现状(2026-06-16 动手前)

- alembic head = 0080(生产+测试)· decisions 无 link_role_at_decision · 3 view parity 干净
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision: str = "0081"
down_revision: str | Sequence[str] | None = "0080"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """ADD COLUMN link_role_at_decision + 部分 index · 然后 DROP+CREATE 3 view(铁律33)."""
    op.add_column(
        "decisions",
        sa.Column("link_role_at_decision", sa.Text, nullable=True),
    )
    op.create_index(
        "idx_decisions_link_role_at_decision",
        "decisions",
        ["link_role_at_decision"],
        postgresql_where=sa.text("link_role_at_decision IS NOT NULL"),
    )

    # 铁律33 · DROP + CREATE 3 view 重新展开 *(照抄 0067 模板)
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view · drop index/column · 重建 view."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")

    op.drop_index("idx_decisions_link_role_at_decision", table_name="decisions")
    op.drop_column("decisions", "link_role_at_decision")

    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
