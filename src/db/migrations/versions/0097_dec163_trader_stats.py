"""DEC-163 批 4 · 游资定量画像周表 trader_stats_weekly(2026-07-12)

Revision ID: 0097
Revises: 0096
Create Date: 2026-07-12

⚠️ DEC-163 钦定(2026-07-12 · 批 4 游资重组)· lhb 重定位配套:席位跟随入场框架退役后,
   游资价值转向「出口确认 + 定量画像」——本表 = trader_stats_weekly job(周六 10:00)每周
   拍的 30 天滚动定量画像(hm_name 维)· 纯 PG 读(hot_money_detail × daily_quotes · 零
   iFinD 配额)· traders/seats 降级为身份登记表(勿改 traders.profile · yaml 干净分离钦定)·
   KB 游资五定性目录保留(lhb data_layer.hotmoney_actions 定性喂料)。
   详 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §5 批 4

## 画像维度(主档批 4 清单)
   出手次数 / 净买次数 / 净买次日与 3 日溢价(成熟样本)/ 锁仓 vs 一日游 / 题材偏好 / 联手网络

## 派生表说明
   本表可从 hot_money_detail 全量重算 → 不进 recovery_drill KEY_TABLES(非不可恢复数据)。

## 铁律 33 不适用:新表 · 0 view 依赖。铁律 35:纯 expand。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0097"
down_revision = "0096"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trader_stats_weekly",
        sa.Column("hm_name", sa.Text, primary_key=True, comment="游资名(hot_money_detail.hm_name)"),
        sa.Column(
            "week_start",
            sa.Date,
            primary_key=True,
            comment="快照周的周一(每周六 job 拍一张 30 天滚动画像)",
        ),
        sa.Column("window_days", sa.Integer, nullable=False, comment="滚动窗口天数(30)"),
        sa.Column("appearances", sa.Integer, nullable=False, comment="窗口内出手行数(上榜次数)"),
        sa.Column("net_buy_count", sa.Integer, nullable=False, comment="净买次数(net_amount>0)"),
        sa.Column(
            "matured_n",
            sa.Integer,
            nullable=False,
            comment="溢价成熟样本数(T+3 价已可得的净买行)",
        ),
        sa.Column("t1_premium", sa.Numeric, nullable=True, comment="净买次日平均溢价 %(成熟样本)"),
        sa.Column("t3_premium", sa.Numeric, nullable=True, comment="净买 3 交易日平均溢价 %"),
        sa.Column(
            "one_day_ratio",
            sa.Numeric,
            nullable=True,
            comment="一日游占比 0-1(净买后次一交易日同游资同股现卖出)· 1-锁仓倾向",
        ),
        sa.Column(
            "top_themes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="题材偏好 top3 [{industry, n}](净买股行业聚合 · stocks.industry 可得时)",
        ),
        sa.Column(
            "coop_partners",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="联手网络 top5 [{hm_name, n}](同日同股同向净买)",
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "one_day_ratio IS NULL OR (one_day_ratio >= 0 AND one_day_ratio <= 1)",
            name="ck_trader_stats_one_day",
        ),
        comment=(
            "DEC-163 批 4 · 游资 30 天滚动定量画像(周六 10:00 trader_stats_weekly job 拍)· "
            "纯 PG 派生(hot_money_detail × daily_quotes · 可重算)· 出口确认与对账用 · "
            "非入场跟随依据(席位跟随框架已退役)"
        ),
    )


def downgrade() -> None:
    op.drop_table("trader_stats_weekly")
