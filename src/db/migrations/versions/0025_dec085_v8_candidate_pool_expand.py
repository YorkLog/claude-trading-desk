"""DEC-085 v8 Step 8 · candidate_pool 扩 entry_stage + early_signals + v_candidate_pool_early view(2026-05-28 ship)

Revision ID: 0025
Revises: 0024
Create Date: 2026-05-28

⚠️ DEC-085 v8 钦定(2026-05-28)· Step 8 · 找十倍股使命 · 早期标识别 schema
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/plans/V8_UPGRADE_PLAN.md Step 8 + docs/plans/V8_STEP_1_TASK_REORG.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案
防回归铁律 33:alembic ADD COLUMN 到带 view 的表 · 必须配套 refresh view
  · 真核 grep `CREATE.*VIEW.*candidate_pool|FROM candidate_pool` 0 命中 · 当前 0 view 引用 candidate_pool
  · 若后续 view 加引用 · 必须同 migration DROP+CREATE OR REPLACE

## 为什么扩(背景)

v7 candidate_pool 只 3 source(user_friend / system / weekly_screen)· 跟"已涨已确认"
信号绑定 · 漏早期机会(5/19 主线接力 / 5/22 NVDA 链 / 5/26 商络电子 真早期未识别)。

V8 钦定:
- source 扩 4 新值(r1_early / sunday_briefing / narrative_radar / earnings_pivot)
- 加 entry_stage 字段(6 lifecycle stage · 萌芽 → 退潮)
- 加 early_signals JSONB(早期信号证据包 · 业绩拐点 / 北向 / mcap甜点 等)
- 建 v_candidate_pool_early view(entry_stage 1+2 早期标 fast lookup)

## 字段语义

- entry_stage:候选股的题材生命周期阶段
  - stage_1_germination · 萌芽期(基本面拐点未涨 + 资金悄悄买)
  - stage_2_diffusion · 扩散期(开始放量 + LHB 首露)
  - stage_3_main_rise · 主升期(连板 / 主流确认)
  - stage_4_division · 分化期(主线 vs 跟风分化)
  - stage_5_decline · 退潮期(高位放量分歧)
  - stage_6_recurrence · 反复期(末期反弹诱多)
- early_signals JSONB:早期信号证据包 · 例:
  - {"q1_yoy_pct": 600, "mcap_yi": 134, "northbound_30d": 1.2, "lhb_first_appearance": true}

## 兼容性

- entry_stage NULL 真核 backwards compat(老 candidate_pool 行无此值)
- source 仍 Text(扩值 0 schema 改动 · 仅 INSERT 时用新 source 字符串)
- v_candidate_pool_early view 仅含 entry_stage IN ('stage_1', 'stage_2') · 老行 NULL 不在 view
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "0025"
down_revision: str | Sequence[str] | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# v8 钦定 6 lifecycle stage · 跟 Ariston F00 时间分层 + KB tenbagger-genesis stage 对齐
_VALID_ENTRY_STAGES = (
    "stage_1_germination",
    "stage_2_diffusion",
    "stage_3_main_rise",
    "stage_4_division",
    "stage_5_decline",
    "stage_6_recurrence",
)


def upgrade() -> None:
    """ADD COLUMN entry_stage + early_signals + CHECK constraint + view 真核 ship."""
    # 1 · ADD COLUMN entry_stage TEXT NULL · CHECK 6 stage 值(NULL 允许 backwards compat)
    op.add_column(
        "candidate_pool",
        sa.Column("entry_stage", sa.Text, nullable=True),
    )
    # PG CHECK 约束 · 限 entry_stage 6 stage 之一或 NULL
    op.create_check_constraint(
        "ck_candidate_pool_entry_stage",
        "candidate_pool",
        f"entry_stage IS NULL OR entry_stage IN {_VALID_ENTRY_STAGES}",
    )
    # idx_candidate_pool_entry_stage · 早期标 fast lookup
    op.create_index(
        "idx_candidate_pool_entry_stage",
        "candidate_pool",
        ["entry_stage"],
        postgresql_where=sa.text("entry_stage IS NOT NULL"),
    )

    # 2 · ADD COLUMN early_signals JSONB NULL · 早期信号证据包
    op.add_column(
        "candidate_pool",
        sa.Column("early_signals", postgresql.JSONB, nullable=True),
    )
    # GIN 索引 · early_signals JSONB 字段级 query 加速
    op.create_index(
        "idx_candidate_pool_early_signals_gin",
        "candidate_pool",
        ["early_signals"],
        postgresql_using="gin",
        postgresql_where=sa.text("early_signals IS NOT NULL"),
    )

    # 3 · CREATE VIEW v_candidate_pool_early · entry_stage 1+2 早期标 fast lookup
    # Agent F 主动扫此 view + LLM 找十倍股使命走此 view
    op.execute(
        """
        CREATE OR REPLACE VIEW v_candidate_pool_early AS
        SELECT
            code,
            name,
            industry,
            source,
            entry_stage,
            early_signals,
            added_at,
            notes
        FROM candidate_pool
        WHERE removed_at IS NULL
          AND entry_stage IN ('stage_1_germination', 'stage_2_diffusion')
        ORDER BY added_at DESC
        """
    )


def downgrade() -> None:
    """逆操作 · DROP view + index + column."""
    op.execute("DROP VIEW IF EXISTS v_candidate_pool_early")
    op.drop_index(
        "idx_candidate_pool_early_signals_gin",
        table_name="candidate_pool",
    )
    op.drop_column("candidate_pool", "early_signals")
    op.drop_index(
        "idx_candidate_pool_entry_stage",
        table_name="candidate_pool",
    )
    op.drop_constraint(
        "ck_candidate_pool_entry_stage",
        "candidate_pool",
        type_="check",
    )
    op.drop_column("candidate_pool", "entry_stage")
