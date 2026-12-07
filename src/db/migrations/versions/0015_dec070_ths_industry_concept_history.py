"""DEC-070 · 同花顺源行业/概念资金流 + 行业指数历史(2026-05-18)

Revision ID: 0015
Revises: 0014
Create Date: 2026-05-18

✅ DEC-070 钦定(2026-05-18 · 用户拍板"B+C 行业+概念+历史全做 · em→ths 优先级 · 北向软退役")
   ⚠️ 重大变更需用户当场拍板 · 不允许凭感觉删除任一字段
   ⚠️ 详见 docs/decisions/DEC-070-ths-source-migration-2026-05-18.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案

## 真改动清单(3 操作)

### 1 · ALTER industry_flow_history(同花顺源对齐)

旧 DEC-069 字段(em 反爬死):
- huge_net_inflow_yi(超大单)/ big_net_inflow_yi(大单)· 同花顺源没分级 · DROP
- top3_leaders(JSONB 3 领涨)· 同花顺只给 1 · 改 nullable + 加 leader_stock 简化字段

新增字段(同花顺 stock_fund_flow_industry + stock_board_industry_summary_ths 真给):
- inflow_yi(流入资金亿)· 同花顺真字段
- outflow_yi(流出资金亿)
- company_count(行业内公司家数)
- up_count / down_count(上涨家数 / 下跌家数 · summary_ths 赠送)
- leader_stock(top1 领涨股 · 简化)
- period(realtime/3d/5d/10d · 同花顺 4 周期支持)
- PK 改成 (snapshot_date, sector_name, period) 支持多周期共存

### 2 · CREATE concept_flow_history(NEW · 387 概念板块)

同 industry_flow_history 结构 · concept_name 替代 sector_name
数据源 ak stock_fund_flow_concept(symbol='即时/3日排行/5日排行/10日排行')

### 3 · CREATE industry_index_history(NEW · C 项 · 90 行业历史 K 线)

数据源 ak stock_board_industry_index_ths(symbol='半导体', start_date, end_date)
字段:sector_name + trade_date + OHLC + volume + amount(从 amount 推算资金强度)

## 真跑历史

- **2026-05-18 待跑**:alembic upgrade head 真生效 + backfill 脚本随后跑
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · ALTER industry_flow_history(同花顺源对齐 · em→ths)
    # ────────────────────────────────────────────────────────────
    # 旧 PK 是 (snapshot_date, sector_name) · 改前先 DROP PK
    op.drop_constraint("industry_flow_history_pkey", "industry_flow_history", type_="primary")

    # DROP 同花顺源无对应分级字段
    op.drop_column("industry_flow_history", "huge_net_inflow_yi")
    op.drop_column("industry_flow_history", "big_net_inflow_yi")

    # ADD 同花顺真字段
    op.add_column(
        "industry_flow_history",
        sa.Column(
            "inflow_yi",
            sa.Numeric(14, 4),
            comment="流入资金(亿元)· 同花顺 stock_fund_flow_industry",
        ),
    )
    op.add_column(
        "industry_flow_history",
        sa.Column("outflow_yi", sa.Numeric(14, 4), comment="流出资金(亿元)"),
    )
    op.add_column(
        "industry_flow_history",
        sa.Column("company_count", sa.Integer, comment="行业内公司家数"),
    )
    op.add_column(
        "industry_flow_history",
        sa.Column("up_count", sa.Integer, comment="上涨家数 · summary_ths"),
    )
    op.add_column(
        "industry_flow_history",
        sa.Column("down_count", sa.Integer, comment="下跌家数 · summary_ths"),
    )
    op.add_column(
        "industry_flow_history",
        sa.Column("leader_stock", sa.Text, comment="top1 领涨股(同花顺只给 1)"),
    )
    op.add_column(
        "industry_flow_history",
        sa.Column(
            "period",
            sa.Text,
            nullable=False,
            server_default="realtime",
            comment="realtime / 3d / 5d / 10d · 同花顺 4 周期",
        ),
    )

    # 新 PK 含 period 支持多周期共存
    op.create_primary_key(
        "industry_flow_history_pkey",
        "industry_flow_history",
        ["snapshot_date", "sector_name", "period"],
    )

    # ────────────────────────────────────────────────────────────
    # 2 · CREATE concept_flow_history(NEW · 387 概念板块)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "concept_flow_history",
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column(
            "concept_name",
            sa.Text,
            nullable=False,
            comment="概念板块名(同花顺概念命名 · 387 板块)",
        ),
        sa.Column(
            "period",
            sa.Text,
            nullable=False,
            server_default="realtime",
            comment="realtime / 3d / 5d / 10d",
        ),
        sa.Column(
            "main_net_inflow_yi",
            sa.Numeric(14, 4),
            comment="净额(亿元)· 同花顺真字段 = 流入 - 流出",
        ),
        sa.Column("inflow_yi", sa.Numeric(14, 4), comment="流入资金(亿元)"),
        sa.Column("outflow_yi", sa.Numeric(14, 4), comment="流出资金(亿元)"),
        sa.Column("company_count", sa.Integer, comment="概念内公司家数"),
        sa.Column("avg_change_pct", sa.Numeric(8, 4), comment="概念平均涨跌幅 %"),
        sa.Column("leader_stock", sa.Text, comment="top1 领涨股"),
        sa.Column("leader_change_pct", sa.Numeric(8, 4), comment="领涨股涨跌幅 %"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("snapshot_date", "concept_name", "period"),
        comment=(
            "DEC-070 · 概念板块资金流 daily × 4 周期 · 同花顺 stock_fund_flow_concept · "
            "skill-12/9/29/99 D8.2 题材资金动向"
        ),
    )
    op.create_index(
        "ix_concept_flow_date_desc",
        "concept_flow_history",
        [sa.text("snapshot_date DESC")],
    )
    op.create_index(
        "ix_concept_flow_name_date",
        "concept_flow_history",
        ["concept_name", sa.text("snapshot_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 3 · CREATE industry_index_history(NEW · 90 行业历史 K 线 · C 项)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "industry_index_history",
        sa.Column("sector_name", sa.Text, nullable=False, comment="同花顺行业名(90 板块)"),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("open", sa.Numeric(12, 4)),
        sa.Column("high", sa.Numeric(12, 4)),
        sa.Column("low", sa.Numeric(12, 4)),
        sa.Column("close", sa.Numeric(12, 4)),
        sa.Column("volume", sa.BigInteger, comment="成交量(手)"),
        sa.Column("amount", sa.Numeric(18, 2), comment="成交额(元)· 推算资金强度"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("sector_name", "trade_date"),
        comment=(
            "DEC-070 · 行业指数历史 K 线 · 同花顺 stock_board_industry_index_ths · "
            "skill-29/95 板块联动 + 历史相似度"
        ),
    )
    op.create_index(
        "ix_industry_index_date_desc",
        "industry_index_history",
        [sa.text("trade_date DESC")],
    )


def downgrade() -> None:
    # 严格逆操作 · 防回归铁律 11
    op.drop_index("ix_industry_index_date_desc", table_name="industry_index_history")
    op.drop_table("industry_index_history")

    op.drop_index("ix_concept_flow_name_date", table_name="concept_flow_history")
    op.drop_index("ix_concept_flow_date_desc", table_name="concept_flow_history")
    op.drop_table("concept_flow_history")

    # ALTER industry_flow_history 逆操作
    op.drop_constraint("industry_flow_history_pkey", "industry_flow_history", type_="primary")
    op.drop_column("industry_flow_history", "period")
    op.drop_column("industry_flow_history", "leader_stock")
    op.drop_column("industry_flow_history", "down_count")
    op.drop_column("industry_flow_history", "up_count")
    op.drop_column("industry_flow_history", "company_count")
    op.drop_column("industry_flow_history", "outflow_yi")
    op.drop_column("industry_flow_history", "inflow_yi")
    op.add_column(
        "industry_flow_history",
        sa.Column("big_net_inflow_yi", sa.Numeric(14, 4), comment="大单净流入(亿元)"),
    )
    op.add_column(
        "industry_flow_history",
        sa.Column("huge_net_inflow_yi", sa.Numeric(14, 4), comment="超大单净流入(亿元)"),
    )
    op.create_primary_key(
        "industry_flow_history_pkey",
        "industry_flow_history",
        ["snapshot_date", "sector_name"],
    )
