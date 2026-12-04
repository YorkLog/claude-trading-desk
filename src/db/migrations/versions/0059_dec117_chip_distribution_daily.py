"""DEC-117 · chip_distribution_daily 筹码分布日表(tushare cyq_perf · Tier3 · 2026-06-05)

Revision ID: 0059
Revises: 0058
Create Date: 2026-06-05

✅ DEC-117 钦定 Tier3 筹码(主力吸筹/套牢判断 · 微观结构)· 北极星 tushare 接通

## 为什么(筹码及胜率:获利盘比例 + 成本分布 = 主力吸筹/套牢核心信号)

tushare cyq_perf = 全市场每日筹码及胜率(成本 5/15/50/85/95 分位 + 加权平均成本 + 获利盘比例)·
**winner_rate 低=套牢盘重(潜在底部/吸筹)· cost 分位=主力成本区**· 喂 skill-27/28 微观 / endgame / 主力行为。

## ⚠️ 只接 cyq_perf(全市场)· 跳 cyq_chips(真测纠偏)

cyq_chips(筹码分布 price→percent)**仅单股可拉**(trade_date 全市场报错需 ts_code · 175 行/股 ·
全市场=5500 call 不可行)→ 跳过(不为接而接 · cost 5/15/50/85/95 分位已捕捉分布形态)。

## 单位(真测确认)· cost 分位/weight_avg/his_low/high = 价格 元(茅台 weight_avg 1490)· winner_rate = %

## PK(code 剥后缀 · A股)+ trade_date · 铁律33 N/A · 防回归铁律11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chip_distribution_daily",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("his_low", sa.Numeric(12, 3), comment="历史最低价(元)"),
        sa.Column("his_high", sa.Numeric(12, 3), comment="历史最高价(元)"),
        sa.Column("cost_5pct", sa.Numeric(12, 3), comment="5 分位成本(元)"),
        sa.Column("cost_15pct", sa.Numeric(12, 3), comment="15 分位成本(元)"),
        sa.Column("cost_50pct", sa.Numeric(12, 3), comment="50 分位成本/中位成本(元)"),
        sa.Column("cost_85pct", sa.Numeric(12, 3), comment="85 分位成本(元)"),
        sa.Column("cost_95pct", sa.Numeric(12, 3), comment="95 分位成本(元)"),
        sa.Column("weight_avg", sa.Numeric(12, 3), comment="加权平均成本(元 · 主力成本区)"),
        sa.Column("winner_rate", sa.Numeric(8, 3), comment="获利盘比例 %(低=套牢重=潜在吸筹底)"),
        sa.Column(
            "source_vendor",
            sa.Text,
            nullable=False,
            server_default="tushare",
            comment="DEC-117 · 数据来源",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "trade_date"),
        comment=(
            "DEC-117 Tier3 · tushare cyq_perf 筹码分布日表(成本分位+获利盘 · 元/%)· "
            "主力吸筹/套牢 · query_chip_distribution / skill-27/28 微观"
        ),
    )
    op.create_index(
        "ix_chip_distribution_code_date",
        "chip_distribution_daily",
        ["code", sa.text("trade_date DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_chip_distribution_code_date", table_name="chip_distribution_daily")
    op.drop_table("chip_distribution_daily")
