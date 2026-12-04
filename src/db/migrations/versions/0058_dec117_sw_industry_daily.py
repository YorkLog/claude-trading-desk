"""DEC-117 · sw_industry_daily 申万行业估值日表(tushare sw_daily · Tier3 · 2026-06-05)

Revision ID: 0058
Revises: 0057
Create Date: 2026-06-05

✅ DEC-117 钦定 Tier3 估值分位(行业层 · 找十倍股估值修复 + 行业轮动)· 北极星 tushare 接通

## 为什么(申万 439 行业指数 PE/PB/收盘 · 行业估值分位 + 轮动)

tushare sw_daily = 申万一/二/三级行业指数(801xxx.SI)每日 PE/PB/收盘/涨跌幅 · 喂行业估值分位
(哪个行业 PE 处历史低位 = 估值修复候选)+ skill-29 板块联动 / skill-12 题材轮动 / industry_chain。

## 单位(真测确认)· PE/PB/收盘/涨跌幅 清晰(真测 农林牧渔 pe 38.92/pb 2.15 · 林业 pe 145)

⚠️ 只存 PE/PB/close/pct_change(估值分位 + 行情核心)· mv/amount 单位逐接口暧昧 → 跳过(不为接而接)。

## PK(ts_code 全串 801001.SI)+ trade_date · 铁律33 N/A · 防回归铁律11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sw_industry_daily",
        sa.Column("ts_code", sa.Text, nullable=False, comment="申万行业指数代码全串(801001.SI)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("name", sa.Text, comment="行业名"),
        sa.Column("close", sa.Numeric(14, 4), comment="收盘点位"),
        sa.Column("pct_change", sa.Numeric(10, 4), comment="涨跌幅 %"),
        sa.Column("pe", sa.Numeric(12, 4), comment="行业市盈率"),
        sa.Column("pb", sa.Numeric(12, 4), comment="行业市净率"),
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
        sa.PrimaryKeyConstraint("ts_code", "trade_date"),
        comment=(
            "DEC-117 Tier3 · tushare sw_daily 申万行业估值日表(PE/PB/收盘 · 439 行业)· "
            "行业估值分位 + 轮动 · query_sw_industry_valuation"
        ),
    )
    op.create_index(
        "ix_sw_industry_code_date", "sw_industry_daily", ["ts_code", sa.text("trade_date DESC")]
    )
    op.create_index("ix_sw_industry_date", "sw_industry_daily", [sa.text("trade_date DESC")])


def downgrade() -> None:
    op.drop_index("ix_sw_industry_date", table_name="sw_industry_daily")
    op.drop_index("ix_sw_industry_code_date", table_name="sw_industry_daily")
    op.drop_table("sw_industry_daily")
