"""DEC-117 · earnings_forecast 业绩预告表(早期业绩信号 · 2026-06-05)

Revision ID: 0049
Revises: 0048
Create Date: 2026-06-05

✅ DEC-117 钦定 Tier1 · 北极星 tushare 数据接通(用户拍板 Tier1+2+3 全做)

## 为什么(方案 §3 #6:业绩预告 = 早期信号)

tushare `forecast` = 上市公司业绩预告(预增/扭亏/首亏 + 净利变动幅度 + 预告净利区间)·
**早于正式财报的业绩信号** · 喂 industry_chain_research / evening / sunday_briefing(吃透产业链发现早期机会)。

## 单位(真测确认 · 铁律14)

net_profit_min/max/last_parent = **万元**(真测 688797 net_profit_min=10500万=1.05亿)·
p_change_min/max = 净利变动幅度 % · forecast_type = 预增/预减/扭亏/续盈/首亏/略增/略减/续亏/不确定。
end_date YYYYMMDD · PG date 列接受(psycopg3 cast)。

## PK 设计

(code, ann_date, end_date)· 同股可对不同报告期(end_date)在不同公告日(ann_date)多次预告/修正 ·
upsert ON CONFLICT 末次为准。

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "earnings_forecast",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码"),
        sa.Column("ann_date", sa.Date, nullable=False, comment="公告日"),
        sa.Column("end_date", sa.Date, nullable=False, comment="报告期(预告对应)"),
        sa.Column(
            "forecast_type",
            sa.Text,
            comment="预告类型(预增/预减/扭亏/续盈/首亏/略增/略减/续亏/不确定)",
        ),
        sa.Column("p_change_min", sa.Numeric(12, 4), comment="净利变动幅度下限 %"),
        sa.Column("p_change_max", sa.Numeric(12, 4), comment="净利变动幅度上限 %"),
        sa.Column("net_profit_min_wan", sa.Numeric(18, 4), comment="预告净利下限(万元)"),
        sa.Column("net_profit_max_wan", sa.Numeric(18, 4), comment="预告净利上限(万元)"),
        sa.Column("last_parent_net_wan", sa.Numeric(18, 4), comment="上年同期净利(万元)"),
        sa.Column("summary", sa.Text, comment="预告摘要"),
        sa.Column("change_reason", sa.Text, comment="变动原因"),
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
        sa.PrimaryKeyConstraint("code", "ann_date", "end_date"),
        comment=(
            "DEC-117 · tushare forecast 业绩预告(早期业绩信号)· "
            "industry_chain/evening/sunday_briefing 发现早期机会"
        ),
    )
    op.create_index(
        "ix_earnings_forecast_ann_desc", "earnings_forecast", [sa.text("ann_date DESC")]
    )
    op.create_index(
        "ix_earnings_forecast_code_ann", "earnings_forecast", ["code", sa.text("ann_date DESC")]
    )


def downgrade() -> None:
    op.drop_index("ix_earnings_forecast_code_ann", table_name="earnings_forecast")
    op.drop_index("ix_earnings_forecast_ann_desc", table_name="earnings_forecast")
    op.drop_table("earnings_forecast")
