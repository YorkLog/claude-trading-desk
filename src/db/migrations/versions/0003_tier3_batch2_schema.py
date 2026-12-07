"""B-2 Tier 3 第 2 批 · holdings 融资 + candidate_pool catalyst + stocks_themes 表

Revision ID: 0003
Revises: 0002
Create Date: 2026-04-27

主方案对应:
- holdings 融资字段:Hook_56/57/58(主方案 line 1067-1069 类别 10 风控 B3)
- candidate_pool.last_catalyst_at:Hook_44(主方案 line 1045 观察池 30 天无催化)
- stocks_themes 表:Hook_60(主方案 line 1071 主题仓位 >50% · 12 主题定义)

设计取舍(防"凭感觉" · 防"提前抽象"):
- holdings 加三列(margin_balance / margin_ratio / liquidation_price)
  · 全 NULL 默认(用户不融资 = 全 NULL · 数据 0 时 helper 优雅返回 [])
  · 不创单独 holdings_margin 子表(红线 2 不抽象)· 跟 cost_price/current_price 同级
- candidate_pool 加 last_catalyst_at TIMESTAMP NULL
  · NULL = 从未有催化 · helper 用 COALESCE(last_catalyst_at, added_at) 兜底
  · 用户通过飞书表格(B-3 第 4 批 sync.py)或 Streamlit 手动 reset
- stocks_themes 表(code, theme, weight)复合主键
  · 多对多关系(一只股可属多个主题 · 加权分配)
  · weight NUMERIC(5,4) 0-1.0 · 默认 1.0 单主题独占
  · 跟 holdings.position_size 一致 · capital_agnostic
  · 不加 FK to stocks(stocks 表当前可能空 · 后续 NOT VALID FK)
- 12 主题 enum 不放 schema(主题列表会演变 · 主方案钦定 12 主题但需可调)
  · 放 helper hardcode(THEMES_12 from 主方案附录 H)+ 数据初始化脚本

修复局限(本批新接入 · 不修旧):
- L-B2-35:Hook_44/45 + 类别 10 风控 9 hook 留 b2-tier3-batch2 · 本 migration 加表
- L-A9-08:Hook_53/54/55 等 decisions backfill · sub-batch 3 解(本批仅加 schema)
- 红线 9 钦定:不写时段判断 · 数据缺时 helper 静默跳过(返回 [])
- 红线 2 钦定:不抽象子表 · holdings 三新列同级 · stocks_themes 单表
- 红线 7 钦定:无 anthropic / openai · 纯 SQL DDL
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # === holdings · 加融资 3 字段(Hook_56/57/58 · 主方案 line 1067-1069)===
    # margin_balance: 该股融资余额(元 · 用户个人仓位 · 非市场总量)
    # margin_ratio:   融资比例 0-1.0(margin_balance / total_position_value · helper 算)
    # liquidation_price: 强平价(元 · 券商规则:券商保证金 130% / 融资买入价)
    op.add_column(
        "holdings",
        sa.Column("margin_balance", sa.Numeric(14, 2)),  # 元 · NULL = 不融资
    )
    op.add_column(
        "holdings",
        sa.Column("margin_ratio", sa.Numeric(8, 6)),  # 0-1.0 · NULL = 未算
    )
    op.add_column(
        "holdings",
        sa.Column("liquidation_price", sa.Numeric(12, 4)),  # 元 · NULL = 未算
    )

    # === candidate_pool · 加 last_catalyst_at(Hook_44 · 主方案 line 1045)===
    # NULL = 从未有催化(helper 用 COALESCE(last_catalyst_at, added_at) · 入池即开始算 30 天)
    op.add_column(
        "candidate_pool",
        sa.Column("last_catalyst_at", sa.TIMESTAMP(timezone=True)),
    )
    # 索引:Hook_44 helper 走 WHERE last_catalyst_at < cutoff_30d 过滤
    op.create_index(
        "idx_candidate_pool_last_catalyst",
        "candidate_pool",
        ["last_catalyst_at"],
    )

    # === stocks_themes · 多对多关系表(Hook_60 · 主方案 line 1071)===
    # 一只股可属多个主题(加权分配 · weight 0-1.0)
    # 12 主题列表见主方案附录 H(10 核心 + 2 观察)· helper THEMES_12 hardcode
    op.create_table(
        "stocks_themes",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("theme", sa.Text, nullable=False),  # 12 主题之一(helper 校核)
        sa.Column(
            "weight",
            sa.Numeric(5, 4),
            nullable=False,
            server_default=sa.text("1.0"),
        ),  # 0-1.0 · 默认 1.0 单主题独占
        sa.Column(
            "added_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "theme", name="pk_stocks_themes"),
    )
    op.create_index("idx_stocks_themes_theme", "stocks_themes", ["theme"])
    # 不加 FK to stocks(stocks 表可能空 · 后续 NOT VALID FK)


def downgrade() -> None:
    op.drop_index("idx_stocks_themes_theme", table_name="stocks_themes")
    op.drop_table("stocks_themes")

    op.drop_index("idx_candidate_pool_last_catalyst", table_name="candidate_pool")
    op.drop_column("candidate_pool", "last_catalyst_at")

    op.drop_column("holdings", "liquidation_price")
    op.drop_column("holdings", "margin_ratio")
    op.drop_column("holdings", "margin_balance")
