"""DEC-117 · index_valuation_daily 指数估值日表(tushare index_dailybasic · Tier3 · 2026-06-05)

Revision ID: 0057
Revises: 0056
Create Date: 2026-06-05

✅ DEC-117 钦定 Tier3 估值分位(估值修复找十倍股核心 · 哲学第7 DEC-109)· 北极星 tushare 接通

## 为什么(估值分位:大盘/板块 PE/PB 历史百分位 · regime + 估值修复锚)

tushare index_dailybasic = 12 主要指数(上证/深成/沪深300/中证500/创业板...)每日 PE/PB/换手 ·
喂 estimate 估值分位(current PE_ttm vs 历史百分位 = 高估/低估)· regime_context / skill-17 DCF / 估值修复。

## 单位(真测确认)· PE/PB/换手 = 比率无量纲(真测 上证 pe_ttm 17.17/pb 1.48 · 创业板 pe 49.9)

⚠️ 只存 PE/PB/换手(估值分位核心)· total_mv 单位逐接口暧昧 + 估值分位不需 → 跳过(不为接而接)。

## PK(ts_code 全串 · 非个股不剥后缀防撞 000001 平安银行)+ trade_date

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "index_valuation_daily",
        sa.Column("ts_code", sa.Text, nullable=False, comment="指数代码全串(000001.SH 不剥后缀)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("pe", sa.Numeric(12, 4), comment="市盈率(静态)"),
        sa.Column("pe_ttm", sa.Numeric(12, 4), comment="市盈率 TTM"),
        sa.Column("pb", sa.Numeric(12, 4), comment="市净率"),
        sa.Column("turnover_rate", sa.Numeric(10, 4), comment="换手率 %"),
        sa.Column("turnover_rate_f", sa.Numeric(10, 4), comment="自由流通换手率 %"),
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
            "DEC-117 Tier3 · tushare index_dailybasic 指数估值日表(PE/PB/换手)· "
            "估值分位 regime/估值修复 · query_index_valuation"
        ),
    )
    op.create_index(
        "ix_index_valuation_code_date",
        "index_valuation_daily",
        ["ts_code", sa.text("trade_date DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_index_valuation_code_date", table_name="index_valuation_daily")
    op.drop_table("index_valuation_daily")
