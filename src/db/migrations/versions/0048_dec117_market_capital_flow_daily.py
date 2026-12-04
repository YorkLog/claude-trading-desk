"""DEC-117 · market_capital_flow_daily 大盘资金流表(方案 top-2 痛点 · 2026-06-05)

Revision ID: 0048
Revises: 0047
Create Date: 2026-06-05

✅ DEC-117 钦定 Tier1 · 北极星 tushare 数据接通(用户拍板 Tier1+2+3 全做)

## 为什么(方案 §2 top-2 痛点之一:大盘资金流)

tushare `moneyflow_mkt_dc` = 全市场大盘资金流(沪深主力/超大/大/中/小单净额 + 沪深指数)·
喂 regime 大盘情绪判断 + r4/evening 系统性风险。系统此前**无此数据**。

## 单位(真测确认 · 铁律14)

⚠️ **大盘 moneyflow_mkt_dc 金额单位 = 元**(真测 net_amount -57875750912 = -578.76亿)·
**与个股 moneyflow_dc 的万元不同!** → 写入时 元 ÷ 1e8 → 亿(_yi 列)。
close_sh/close_sz = 指数点位 · *_rate = 占成交额 %。

## 铁律 33 · N/A(新表无 view)

## 防回归
- 铁律 11 · 列删除前 grep DEC-117 + 读档
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "market_capital_flow_daily",
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("close_sh", sa.Numeric(12, 4), comment="上证指数收盘"),
        sa.Column("pct_change_sh", sa.Numeric(8, 4), comment="上证涨跌幅 %"),
        sa.Column("close_sz", sa.Numeric(12, 4), comment="深证成指收盘"),
        sa.Column("pct_change_sz", sa.Numeric(8, 4), comment="深证涨跌幅 %"),
        sa.Column("net_amount_yi", sa.Numeric(16, 4), comment="主力净流入(亿 · 元/1e8)"),
        sa.Column("net_amount_rate", sa.Numeric(8, 4), comment="主力净占成交额 %"),
        sa.Column("super_large_net_inflow_yi", sa.Numeric(16, 4), comment="超大单净流入(亿)"),
        sa.Column("super_large_net_inflow_rate", sa.Numeric(8, 4), comment="超大单净占比 %"),
        sa.Column("large_net_inflow_yi", sa.Numeric(16, 4), comment="大单净流入(亿)"),
        sa.Column("large_net_inflow_rate", sa.Numeric(8, 4), comment="大单净占比 %"),
        sa.Column("medium_net_inflow_yi", sa.Numeric(16, 4), comment="中单净流入(亿)"),
        sa.Column("medium_net_inflow_rate", sa.Numeric(8, 4), comment="中单净占比 %"),
        sa.Column("small_net_inflow_yi", sa.Numeric(16, 4), comment="小单净流入(亿)"),
        sa.Column("small_net_inflow_rate", sa.Numeric(8, 4), comment="小单净占比 %"),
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
        sa.PrimaryKeyConstraint("trade_date"),
        comment=(
            "DEC-117 · tushare moneyflow_mkt_dc 大盘资金流(沪深五档净额 + 指数)· "
            "方案 top-2 痛点 · regime 大盘情绪 + 系统性风险"
        ),
    )
    op.create_index(
        "ix_mkt_capflow_date_desc", "market_capital_flow_daily", [sa.text("trade_date DESC")]
    )


def downgrade() -> None:
    op.drop_index("ix_mkt_capflow_date_desc", table_name="market_capital_flow_daily")
    op.drop_table("market_capital_flow_daily")
