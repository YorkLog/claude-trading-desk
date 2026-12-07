"""DEC-117 · holder_trade 股东增减持表(Tier3 治理 · tushare stk_holdertrade · 2026-06-06)

Revision ID: 0062
Revises: 0061
Create Date: 2026-06-06

✅ DEC-117 钦定(2026-06-05 · 用户拍板 Tier1+2+3 全做)· 北极星 tushare 数据接通 · §21

## 为什么(股东增减持 = 早期信号 · 比 get_insider_trades 高管级更广)

tushare `stk_holdertrade`(ann_date 日增量 · 全市场股东增减持 · 零反爬)= Phil Fisher scuttlebutt:
- **股东级**(大股东/重要股东 · holder_type P 个人/G 高管/C 公司)· 比 get_insider_trades(akshare 高管级)更广
- in_de 增持(IN)= 信心 / 减持(DE)= 暗雷预警 · change_ratio + avg_price 早期脚印
- 互补非替代:get_insider_trades 高管 on-demand 保留 · 本表全市场日增量 raw feed · early_footprint/skill-19

## 单位(真测 20260604 · 无换算)

- change_vol/after_share/total_share = 股 · change_ratio/after_ratio = % · avg_price = 元

## PK(真测唯一性纠偏)

- (code, ann_date, holder_name, in_de, change_vol):真测 (code,ann_date,holder_name,in_de) 有 dup·
  其中全行 dup(tushare quirk)由 ON CONFLICT 幂等折叠 · 同向不同 change_vol = 不同笔须保留 → change_vol 入 PK

## 铁律 33 · N/A(新表无 view 引用)

## 防回归 · 铁律 11:列删除前 grep DEC-117 + 读本档 + DEC-117 §21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "holder_trade",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码"),
        sa.Column("ann_date", sa.Date, nullable=False, comment="公告日"),
        sa.Column("holder_name", sa.Text, nullable=False, comment="股东名称"),
        sa.Column("in_de", sa.Text, nullable=False, comment="增减持(IN 增持/DE 减持)"),
        sa.Column("change_vol", sa.Numeric(20, 2), nullable=False, comment="变动数量(股)"),
        sa.Column("holder_type", sa.Text, comment="股东类型(P 个人/G 高管/C 公司)"),
        sa.Column("change_ratio", sa.Numeric(14, 6), comment="占流通比例(%)"),
        sa.Column("after_share", sa.Numeric(20, 2), comment="变动后持股(股)"),
        sa.Column("after_ratio", sa.Numeric(14, 6), comment="变动后持股比例(%)"),
        sa.Column("avg_price", sa.Numeric(14, 4), comment="平均价格(元)"),
        sa.Column("total_share", sa.Numeric(20, 2), comment="持股总数(股)"),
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
        sa.PrimaryKeyConstraint("code", "ann_date", "holder_name", "in_de", "change_vol"),
        comment="DEC-117 · 股东增减持(tushare stk_holdertrade · scuttlebutt 早期信号 · skill-19)",
    )
    op.create_index("ix_holder_trade_code_date", "holder_trade", ["code", sa.text("ann_date DESC")])
    op.create_index("ix_holder_trade_date", "holder_trade", [sa.text("ann_date DESC")])


def downgrade() -> None:
    op.drop_index("ix_holder_trade_date", table_name="holder_trade")
    op.drop_index("ix_holder_trade_code_date", table_name="holder_trade")
    op.drop_table("holder_trade")
