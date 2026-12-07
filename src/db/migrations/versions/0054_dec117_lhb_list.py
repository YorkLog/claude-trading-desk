"""DEC-117 · lhb_list 龙虎榜个股净额日表(tushare top_list · 阶段B 域① · 2026-06-05)

Revision ID: 0054
Revises: 0053
Create Date: 2026-06-05

✅ DEC-117 钦定 阶段B Tier2 域①(用户 §12 全认可 · 实现序 龙虎榜)· 北极星 tushare 数据接通

## 为什么新表(§12 域①:raw feed · 与策展 actions 干净分离)

现有 3 路径无 raw 龙虎榜日表:策展 `actions`(席位级 · trader_id UUID FK · akshare em 逐股迭代)/
`get_lhb_detail`(实盘 summary 不落库)/ 游资 6 工具(读 actions)。tushare top_list 给个股龙虎榜
净额日表(每股一行 · 净买入/买卖额/上榜原因)· **不喂 actions**(避 exalter 自由串污染策展画像)·
tushare 5000 积分档**首解锁** top_list(历史沿革:此前 120 积分免费档不含该接口,升档见 DEC-117;现状证据 = `tushare_supplement` 每日以 `top_list(trade_date=YYYYMMDD)` 真写 `lhb_list`)。

## 单位(真测确认 · 零号铁律)

amount/l_sell/l_buy/l_amount/net_amount/float_values = **元**(真测 XXXXXX amount=19950265964
== daily_quotes.amount 精确 · net_amount=l_buy-l_sell 守恒)· 对齐 actions em 元 → **无 unit_conversions**。

## PK 设计

(trade_date, code)· tushare top_list 每股一行(日聚合净额)· upsert 末次为准。

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lhb_list",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("stock_name", sa.Text, comment="股票名"),
        sa.Column("close", sa.Numeric(12, 3), comment="收盘价(元)"),
        sa.Column("pct_change", sa.Numeric(8, 3), comment="涨跌幅 %"),
        sa.Column("turnover_rate", sa.Numeric(8, 3), comment="换手率 %"),
        sa.Column("amount", sa.Numeric(20, 2), comment="总成交额(元)"),
        sa.Column("l_sell", sa.Numeric(20, 2), comment="龙虎榜卖出额(元)"),
        sa.Column("l_buy", sa.Numeric(20, 2), comment="龙虎榜买入额(元)"),
        sa.Column("l_amount", sa.Numeric(20, 2), comment="龙虎榜成交额(元)"),
        sa.Column("net_amount", sa.Numeric(20, 2), comment="龙虎榜净买入(元 · = l_buy - l_sell)"),
        sa.Column("net_rate", sa.Numeric(8, 3), comment="净买额占总成交比 %"),
        sa.Column("amount_rate", sa.Numeric(8, 3), comment="龙虎榜成交占总成交比 %"),
        sa.Column("float_values", sa.Numeric(20, 2), comment="流通市值(元)"),
        sa.Column("reason", sa.Text, comment="上榜原因"),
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
            "DEC-117 阶段B · tushare top_list 龙虎榜个股净额日表(单位元 · raw feed)· "
            "与策展 actions 分离 · lhb_eod_decode/endgame/r4 Agent C/skill-11/26"
        ),
    )
    op.create_index("ix_lhb_list_code_date", "lhb_list", ["code", sa.text("trade_date DESC")])
    op.create_index(
        "ix_lhb_list_date_net",
        "lhb_list",
        [sa.text("trade_date DESC"), sa.text("net_amount DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_lhb_list_date_net", table_name="lhb_list")
    op.drop_index("ix_lhb_list_code_date", table_name="lhb_list")
    op.drop_table("lhb_list")
