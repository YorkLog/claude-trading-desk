"""DEC-117 · limit_cpt_daily 最强板块连板天梯(tushare limit_cpt_list · 阶段B · 2026-06-05)

Revision ID: 0053
Revises: 0052
Create Date: 2026-06-05

✅ DEC-117 钦定 阶段B Tier2 域④(用户 §12 全认可)· 北极星 tushare 数据接通

## 为什么(§12 域④:系统从未有的能力 · 最强板块连板天梯)

tushare `limit_cpt_list` = 每日最强 ~20 题材板块连板天梯(板块连续上榜天数 + 最高连板高度 +
板块涨停家数 + 热度排名)· 喂 narrative_radar / endgame / lhb / r4(题材资金强度 + 板块梯队)。
现有 `board_ratio_calc` 仅板块涨跌家数(非连板天梯)· 无结构化板块连板日表。

## 字段(真测确认 · 20260605 样本)

- ts_code = 同花顺题材板块码 `885517.TI`(.TI 后缀 = 同花顺指数 · **非个股 · 不剥后缀保全串**)
- days = 板块连续上榜天数(int) · up_stat = 涨停统计串("5天3板""一字板" · TEXT)
- cons_nums = 最高连板高度(tushare 返 str · TEXT 保真) · up_nums = 板块涨停家数(int)
- pct_chg = 板块涨跌幅 % · hot_rank = 热度排名 1-N(tushare `rank` · ⚠️ 避 SQL 保留字)

## 单位 · 无换算(pct_chg % · 计数 int · 真测确认)

## PK 设计

(trade_date, ts_code)· 一板块一天一条 · ts_code 全串(885517.TI · 概念码非个股)。

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "limit_cpt_daily",
        sa.Column("ts_code", sa.Text, nullable=False, comment="同花顺题材板块码(885517.TI 全串)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("name", sa.Text, comment="题材板块名"),
        sa.Column("days", sa.SmallInteger, comment="板块连续上榜天数"),
        sa.Column("up_stat", sa.Text, comment="涨停统计串(5天3板/一字板)"),
        sa.Column("cons_nums", sa.Text, comment="最高连板高度(tushare str 保真)"),
        sa.Column("up_nums", sa.SmallInteger, comment="板块涨停家数"),
        sa.Column("pct_chg", sa.Numeric(8, 4), comment="板块涨跌幅 %"),
        sa.Column("hot_rank", sa.SmallInteger, comment="热度排名 1-N(tushare rank · 避保留字)"),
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
        sa.PrimaryKeyConstraint("trade_date", "ts_code"),
        comment=(
            "DEC-117 阶段B · tushare limit_cpt_list 最强板块连板天梯(~20/日)· "
            "板块连板高度+涨停家数+热度排名 · narrative/endgame/lhb/r4 题材梯队"
        ),
    )
    # 天梯排名查询(某日按 hot_rank 升序取最强板块)
    op.create_index(
        "ix_limit_cpt_daily_date_rank",
        "limit_cpt_daily",
        [sa.text("trade_date DESC"), "hot_rank"],
    )


def downgrade() -> None:
    op.drop_index("ix_limit_cpt_daily_date_rank", table_name="limit_cpt_daily")
    op.drop_table("limit_cpt_daily")
