"""DEC-117 · daily_basic_daily 每日指标表(tushare 底座 · mcap/pe_ttm/估值分位 · 2026-06-05)

Revision ID: 0047
Revises: 0046
Create Date: 2026-06-05

✅ DEC-117 钦定(2026-06-05 · 用户拍板 Tier1+2+3 全做)· 北极星 tushare 数据接通

## 为什么(daily_basic 升底座级)

tushare `daily_basic`(全市场 5511 行/1 调用 · token 无反爬)= 北极星最高 ROI 单接口:
- **替腾讯反爬** 当铁律12 mcap/PE_TTM verify 稳定 EOD 底座(腾讯 get_realtime_quote_extended 反爬)
- **估值分位(维度10)** 真数据源:pe/pe_ttm/pb/ps_ttm 时间序列
- 比 daily_quotes(DEC-080 仅 pe_static/pe_ttm/pb/mcap_yi)多:ps/ps_ttm/dv/换手/量比/流通市值/自由流通

## 单位归一(写入时换算 · 对齐系统约定)

- total_mv_yi / circ_mv_yi = **亿**(tushare 万元 ÷ 10000)
- total_share / float_share / free_share = **股**(tushare 万股 × 10000)
- pe/pe_ttm/pb/ps/ps_ttm = 倍 · dv_ratio/dv_ttm/turnover_rate(_f) = % · close = 元

## 铁律 33 · N/A

新表无任何 view 引用 → 0 view refresh(不触发)。

## 防回归

- 铁律 11 · 列删除前 grep DEC-117 + 读本档 + DEC-117 档案
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_basic_daily",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("close", sa.Numeric(12, 4), comment="收盘价(元)"),
        sa.Column("turnover_rate", sa.Numeric(10, 4), comment="换手率(%)"),
        sa.Column("turnover_rate_f", sa.Numeric(10, 4), comment="自由流通换手率(%)"),
        sa.Column("volume_ratio", sa.Numeric(10, 4), comment="量比"),
        sa.Column("pe", sa.Numeric(14, 4), comment="市盈率(静态·总市值/净利)"),
        sa.Column("pe_ttm", sa.Numeric(14, 4), comment="市盈率 TTM"),
        sa.Column("pb", sa.Numeric(14, 4), comment="市净率"),
        sa.Column("ps", sa.Numeric(14, 4), comment="市销率"),
        sa.Column("ps_ttm", sa.Numeric(14, 4), comment="市销率 TTM"),
        sa.Column("dv_ratio", sa.Numeric(10, 4), comment="股息率(%)"),
        sa.Column("dv_ttm", sa.Numeric(10, 4), comment="股息率 TTM(%)"),
        sa.Column("total_share", sa.Numeric(20, 4), comment="总股本(股 · 万股×10000)"),
        sa.Column("float_share", sa.Numeric(20, 4), comment="流通股本(股)"),
        sa.Column("free_share", sa.Numeric(20, 4), comment="自由流通股本(股)"),
        sa.Column("total_mv_yi", sa.Numeric(18, 4), comment="总市值(亿 · 万元/10000)"),
        sa.Column("circ_mv_yi", sa.Numeric(18, 4), comment="流通市值(亿)"),
        sa.Column(
            "source_vendor",
            sa.Text,
            nullable=False,
            server_default="tushare",
            comment="DEC-117 · 数据来源(tushare)",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "trade_date"),
        comment=(
            "DEC-117 · tushare daily_basic 每日指标底座 · 替腾讯反爬 mcap/PE_TTM verify + "
            "估值分位(维度10)· 全市场 EOD"
        ),
    )
    op.create_index("ix_daily_basic_date_desc", "daily_basic_daily", [sa.text("trade_date DESC")])
    op.create_index(
        "ix_daily_basic_code_date", "daily_basic_daily", ["code", sa.text("trade_date DESC")]
    )


def downgrade() -> None:
    op.drop_index("ix_daily_basic_code_date", table_name="daily_basic_daily")
    op.drop_index("ix_daily_basic_date_desc", table_name="daily_basic_daily")
    op.drop_table("daily_basic_daily")
