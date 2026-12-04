"""DEC-117 · limit_list_daily 涨跌停个股日表(tushare limit_list_d · 阶段B · 2026-06-05)

Revision ID: 0052
Revises: 0051
Create Date: 2026-06-05

✅ DEC-117 钦定 阶段B Tier2 域④(用户§12 全认可 · 实现序 涨停首位)· 北极星 tushare 数据接通

## 为什么(§12 域④:升级 classify_stage 给真封单/真炸板/真连板数)

现有 `classify_stage`(china_market_traders.py:347)= 纯 daily_quotes 收盘价环比猜连板 ·
**区分不了 3/7 板 · 无真封单 fd_amount / 真炸板 open_times / 真连板数 limit_times**。
tushare `limit_list_d` 给结构化 EOD 涨跌停日表(U 涨停/D 跌停/Z 炸板 + 连板数 + 封单 + 打开次数)。
classify_stage **保留作盘中 fallback**(铁律 11 不删 · tushare EOD 17:00 才有 · 盘中仍需价格猜)。

## 单位(真测确认 · 零号铁律三次为什么 · 逐接口不假设)

amount/limit_amount/float_mv/total_mv/fd_amount = **元**(真测 2026-06-05 000031:
total_mv=11358730361.6 ÷ daily_basic_daily.total_mv_yi=113.5873亿 = 1.0000e8 → 元 ·
≠ daily_basic 的万元 · ≠ 个股 moneyflow_dc 的万元)· **无 unit_conversions**(防误加暗坑)。
float_mv=流通市值 / total_mv=总市值(真测 000539:float_mv 210.8亿=dq.mcap_yi · total_mv 433亿=dbb.total_mv_yi)。

## 取值(真测枚举)

- limit_status(tushare `limit`)= U(涨停)/D(跌停)/Z(炸板)· ⚠️ 列名避 SQL 保留字 limit
- limit_times = 连板数(float·炸板 NaN→NULL · U 真连板 1/2/3...)
- open_times = 当日封板打开次数(int · 000608=13 炸 13 次终封)
- up_stat = 涨停统计串("1/1""2/3")· first_time/last_time = HHMMSS 封板时间

## PK 设计

(trade_date, code)· 一股一天一条 · upsert 末次为准 · code 剥后缀 6 位(对齐 daily_quotes/stocks join)。

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11(列删前 grep DEC-117 + 读本档)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "limit_list_daily",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("stock_name", sa.Text, comment="股票名(tushare name)"),
        sa.Column("industry", sa.Text, comment="行业(tushare 所属行业)"),
        sa.Column("close", sa.Numeric(12, 3), comment="收盘价(元)"),
        sa.Column("pct_chg", sa.Numeric(8, 3), comment="涨跌幅 %"),
        sa.Column("amount", sa.Numeric(20, 2), comment="成交额(元)"),
        sa.Column("limit_amount", sa.Numeric(20, 2), comment="板上成交额(元 · 多为跌停板)"),
        sa.Column("float_mv", sa.Numeric(20, 2), comment="流通市值(元)"),
        sa.Column("total_mv", sa.Numeric(20, 2), comment="总市值(元)"),
        sa.Column("turnover_ratio", sa.Numeric(8, 3), comment="换手率 %"),
        sa.Column("fd_amount", sa.Numeric(20, 2), comment="封单金额(元 · 炸板 NULL)"),
        sa.Column("first_time", sa.Text, comment="首次封板时间 HHMMSS"),
        sa.Column("last_time", sa.Text, comment="最后封板时间 HHMMSS"),
        sa.Column("open_times", sa.SmallInteger, comment="当日封板打开次数(炸板次数)"),
        sa.Column("up_stat", sa.Text, comment="涨停统计串(如 2/3)"),
        sa.Column("limit_times", sa.SmallInteger, comment="连板数(炸板 NULL)"),
        sa.Column(
            "limit_status", sa.Text, comment="U 涨停/D 跌停/Z 炸板(tushare limit · 避保留字)"
        ),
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
        sa.PrimaryKeyConstraint("trade_date", "code"),
        comment=(
            "DEC-117 阶段B · tushare limit_list_d 涨跌停个股日表(单位元 · U/D/Z + 连板数 + 封单)· "
            "升级 classify_stage(盘中 fallback 保留)· lhb/endgame/r4 Agent C/skill-21/25"
        ),
    )
    op.create_index(
        "ix_limit_list_daily_code_date", "limit_list_daily", ["code", sa.text("trade_date DESC")]
    )
    # 高连板天梯查询(某日按连板数降序找高位股)
    op.create_index(
        "ix_limit_list_daily_date_times",
        "limit_list_daily",
        [sa.text("trade_date DESC"), sa.text("limit_times DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_limit_list_daily_date_times", table_name="limit_list_daily")
    op.drop_index("ix_limit_list_daily_code_date", table_name="limit_list_daily")
    op.drop_table("limit_list_daily")
