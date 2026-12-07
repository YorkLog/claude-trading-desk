"""DEC-117 · hot_money_detail 游资每日明细表(tushare hm_detail · 阶段B · 2026-06-05)

Revision ID: 0050
Revises: 0049
Create Date: 2026-06-05

✅ DEC-117 钦定 阶段B Tier2(用户拍板(略))· 北极星 tushare 数据接通

## 为什么(方案 §2 B组 + 用户 Tier2:游资每日动向)

tushare `hm_detail` = 游资每日明细(哪个游资当天买/卖了哪只 + 买卖净额 + 营业部席位)·
喂 lhb_eod_decode / narrative_radar / endgame_strategy / r4 Agent C(游资资金动向)。

## 为什么新表(不灌现有 actions · Step0+1 真测坐实)

现有策展游资库 `actions` 表强制 `trader_id` UUID FK → 必命中人工 seed 的 ~55 traders;
tushare `hm_name` 是 110 个自由字符串(命名体系不对齐)→ 灌进去需模糊名映射 + FK 解析 +
污染 12 维策展画像 + t1/t5/t20 全 null 噪声。干净分离:原始 feed 自己一张表 ·
hm_name→traders 名映射留作后续可选层(coding-style YAGNI 不强配错结构)。

## 单位(真测确认 · 零号铁律三次为什么 · 不假设)

buy_amount/sell_amount/net_amount = **元**(真测 XXXXXX net=buy-sell 守恒 · 6003万量级 ·
万元则单股 6003亿荒谬排除)· **对齐现有 LHB actions(akshare em 原生元)→ 无换算**。

## 限频(真测纠偏)

hm_detail **1 次/分钟**(真测 doc_id=108)· EOD 日更 1 call/日 ≪ 1/min 安全 ·
backfill 受限 60 天/h(后续单独限速脚本 · 非本批)。

## PK 设计

(trade_date, code, hm_name)· 一游资一天可在多股 · 一股一天可多游资 · upsert 末次为准。

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11(列删前 grep DEC-117 + 读本档)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hot_money_detail",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("hm_name", sa.Text, nullable=False, comment="游资名(tushare 自由串)"),
        sa.Column("stock_name", sa.Text, comment="股票名(ts_name)"),
        sa.Column("buy_amount", sa.Numeric(20, 2), comment="买入额(元)"),
        sa.Column("sell_amount", sa.Numeric(20, 2), comment="卖出额(元)"),
        sa.Column("net_amount", sa.Numeric(20, 2), comment="净额(元 · = buy - sell)"),
        sa.Column("hm_orgs", sa.Text, comment="营业部/席位"),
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
        sa.PrimaryKeyConstraint("trade_date", "code", "hm_name"),
        comment=(
            "DEC-117 阶段B · tushare hm_detail 游资每日明细(单位元)· "
            "lhb_eod_decode/narrative/endgame/r4 Agent C 游资动向"
        ),
    )
    op.create_index(
        "ix_hot_money_detail_code_date", "hot_money_detail", ["code", sa.text("trade_date DESC")]
    )
    op.create_index(
        "ix_hot_money_detail_hm_date", "hot_money_detail", ["hm_name", sa.text("trade_date DESC")]
    )


def downgrade() -> None:
    op.drop_index("ix_hot_money_detail_hm_date", table_name="hot_money_detail")
    op.drop_index("ix_hot_money_detail_code_date", table_name="hot_money_detail")
    op.drop_table("hot_money_detail")
