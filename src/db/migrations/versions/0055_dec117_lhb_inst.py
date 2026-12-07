"""DEC-117 · lhb_inst 龙虎榜营业部席位明细(tushare top_inst · 阶段B 域① · 2026-06-05)

Revision ID: 0055
Revises: 0054
Create Date: 2026-06-05

✅ DEC-117 钦定 阶段B Tier2 域①(用户 §12 全认可)· 北极星 tushare 数据接通

## 为什么新表(§12 域①:营业部席位 raw · 910 行/call vs actions 逐股迭代)

tushare top_inst = 龙虎榜机构/营业部成交明细(席位级买/卖/净买)· **910 行/1 call**(vs 策展 actions
83 股×5s 反爬逐股拉)· tushare 5000 首解锁。**不喂 actions**(exalter 自由串 ≠ UUID FK 策展画像)。

## side 真测(零号铁律 · 决定 PK)

side = **TEXT "0"(买方席位 top5 买)/"1"(卖方席位 top5 卖)**· ⚠️ **同营业部同股可同时在 0/1 两侧**
(真测 XXXXXX 山东...营业部 side=0 与 side=1 两行)→ **PK 必含 side**(否则覆盖丢半边)。

## 单位(真测确认)

buy/sell/net_buy = **元**(席位级 · 守恒 net_buy=buy-sell · 量级 783万=7.83e6 对齐元)· 无 unit_conversions。

## PK 设计

(trade_date, code, exalter, side)· 营业部名 exalter 自由串入 PK · side 区分买卖侧。

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lhb_inst",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("exalter", sa.Text, nullable=False, comment="营业部名称(自由串)"),
        sa.Column("side", sa.Text, nullable=False, comment="席位侧 0=买方/1=卖方(tushare side)"),
        sa.Column("buy", sa.Numeric(20, 2), comment="买入额(元)"),
        sa.Column("buy_rate", sa.Numeric(8, 3), comment="买入占总成交比 %"),
        sa.Column("sell", sa.Numeric(20, 2), comment="卖出额(元)"),
        sa.Column("sell_rate", sa.Numeric(8, 3), comment="卖出占总成交比 %"),
        sa.Column("net_buy", sa.Numeric(20, 2), comment="净买入(元 · = buy - sell)"),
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
        sa.PrimaryKeyConstraint("trade_date", "code", "exalter", "side"),
        comment=(
            "DEC-117 阶段B · tushare top_inst 龙虎榜营业部席位明细(单位元 · PK 含 side · raw feed)· "
            "910 行/call · lhb_eod_decode/endgame/skill-11/26/65/66 席位追踪"
        ),
    )
    op.create_index("ix_lhb_inst_code_date", "lhb_inst", ["code", sa.text("trade_date DESC")])
    op.create_index("ix_lhb_inst_exalter_date", "lhb_inst", ["exalter", sa.text("trade_date DESC")])


def downgrade() -> None:
    op.drop_index("ix_lhb_inst_exalter_date", table_name="lhb_inst")
    op.drop_index("ix_lhb_inst_code_date", table_name="lhb_inst")
    op.drop_table("lhb_inst")
