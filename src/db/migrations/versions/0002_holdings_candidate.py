"""B-3 第 1 批 · holdings + candidate_pool 持仓系统初始化

Revision ID: 0002
Revises: 0001
Create Date: 2026-04-26

设计取舍(防"凭感觉" · 防"提前抽象"):
- holdings 单表 + cost_basis_history JSONB(决策 1c · 红线 2 不抽象到子表)
- candidate_pool 单表(决策 2a · 飞书 ↔ PG 双向同步留 B-3 第 4 批)
- 不加 FK to stocks(code):stocks 表当前可能空 · FK 会阻断 upsert
  · 待 stocks 表数据齐了 · 后续 migration 加 NOT VALID FK
- position_size 用 NUMERIC(8,6) NOT NULL · 资金金额无关(0-1.0 比例)
  · 对齐 feedback_capital_agnostic_design · 不写绝对金额
- closed_at / removed_at 软删除字段 · list_active / list_in_pool 走 IS NULL 过滤
- 索引按 list_active / list_today / list_prior_n_days 查询模式建

修复局限:
- L-B2-15:Hook_5/20/37 · holdings.cost_price/high_price 占 0(本 migration 建表 · data_loader 切真值)
- L-B2-18:Hook_38 · candidate_pool 表缺(本 migration 建表)
- L-B2-21:Hook_21 · 月度浮盈聚合占位 None(holdings 表建后 SQL 加权聚合)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # === holdings · 当前持仓表 ===
    op.create_table(
        "holdings",
        sa.Column("code", sa.Text, primary_key=True),
        sa.Column("name", sa.Text),  # 冗余存一份(避免 join stocks · stocks 当前可能空)
        sa.Column("cost_price", sa.Numeric(12, 4), nullable=False),  # 加权平均成本
        sa.Column("current_price", sa.Numeric(12, 4)),  # 实时行情快照(每 5min sync)
        sa.Column("high_price", sa.Numeric(12, 4)),  # 持有期最高价(Hook_37 用)
        sa.Column(
            "position_size",
            sa.Numeric(8, 6),
            nullable=False,
        ),  # 仓位比例 0-1.0(capital_agnostic · 不写绝对金额)
        sa.Column(
            "cost_basis_history",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),  # 加仓减仓历史 · [{"date":"...","action":"buy","qty":100,"price":1000.0}]
        sa.Column(
            "first_added_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("closed_at", sa.TIMESTAMP(timezone=True)),  # 软删除 · IS NULL = active
    )
    op.create_index("idx_holdings_closed_at", "holdings", ["closed_at"])

    # === candidate_pool · 候选股池(user_friend / system / weekly_screen 三来源) ===
    op.create_table(
        "candidate_pool",
        sa.Column("code", sa.Text, primary_key=True),
        sa.Column("name", sa.Text),
        sa.Column("industry", sa.Text),
        sa.Column("source", sa.Text, nullable=False),  # user_friend / system / weekly_screen
        sa.Column(
            "added_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("removed_at", sa.TIMESTAMP(timezone=True)),  # 软删除 · IS NULL = in pool
        sa.Column("notes", sa.Text),
    )
    op.create_index("idx_candidate_pool_added_at", "candidate_pool", ["added_at"])
    op.create_index("idx_candidate_pool_removed_at", "candidate_pool", ["removed_at"])


def downgrade() -> None:
    op.drop_index("idx_candidate_pool_removed_at", table_name="candidate_pool")
    op.drop_index("idx_candidate_pool_added_at", table_name="candidate_pool")
    op.drop_table("candidate_pool")

    op.drop_index("idx_holdings_closed_at", table_name="holdings")
    op.drop_table("holdings")
