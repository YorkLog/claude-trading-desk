"""DEC-069 · L3/L4 基本面 / 北向 / 期货 daily 历史数据层(2026-05-17)

Revision ID: 0014
Revises: 0013
Create Date: 2026-05-17

✅ DEC-069 钦定(2026-05-17 · 用户当场拍板"全链 ship A")
   ⚠️ 重大变更需用户当场拍板 · 不允许凭感觉删除任一字段
   ⚠️ 详见 docs/decisions/DEC-069-l3-l4-history-data-layer-2026-05-17.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案 + git blame

## 真改动清单

### 1 · financial_statements(季度财报历史 · 5207 全 A × 5 年 ~ 10 万行)

数据源:akshare stock_yjbb_em(业绩快报)+ stock_financial_abstract_ths(同花顺财务摘要)
backfill 时机:2026-05-17 ship 后 backfill_financials.py 2025/01/01 起 N 季度
增量:cron 每季报披露窗口(4 月 / 8 月 / 10 月)scheduler 自动写

字段(15 列):
- code (PK) · 股票代码
- report_period (PK) · 'YYYYQ1/Q2/Q3/Q4'
- announcement_date · 公告日(Q3 ≠ 10/31 · 各家不同)
- revenue · 营收(万元)
- revenue_yoy_pct · 营收同比 %
- net_profit · 归母净利润(万元)
- net_profit_yoy_pct · 净利润同比 %
- gross_margin_pct · 毛利率 %
- roe_pct · 净资产收益率 %
- eps · 每股收益
- bvps · 每股净资产
- ocf · 经营现金流(万元)
- total_assets · 总资产(万元)
- shareholders_equity · 归母股东权益(万元)
- debt_to_asset_ratio_pct · 资产负债率 %

D8.2 MCP 实时铁律服务:
- skill-13 启动覆盖(D8.2 必读 5 季度财报历史)
- skill-14 earnings-preview(预测下季业绩)
- skill-15 earnings-recap(财报解读)
- skill-93 fcf-valuation-deep(DCF 估值)
- skill-92 goodwill-impairment-radar(商誉减值预警)

### 2 · shareholders_history(股东户数集中度历史 · 5207 × 每季 1-4 次披露)

数据源:akshare stock_zh_a_gdhs(户数)+ stock_gdfx_holding_*(十大股东)
backfill 时机:2025/01/01 起 N 季度

字段(8 列):
- code (PK)
- snapshot_date (PK) · 公告日
- shareholders_count · 户数
- avg_holdings · 户均持股数
- avg_holdings_value · 户均持股金额(元)
- top10_concentration_pct · 前 10 大集中度 %
- top10_circulation_pct · 前 10 流通股东集中度 %
- institution_holding_pct · 机构持股 % (公募/社保/QFII/外资聚合)

D8.2 服务:
- skill-13 启动覆盖(股东结构维度)
- skill-19 management-eval(实控人评分)
- skill-95 pattern-similarity-recall(股东相似度匹配)

### 3 · northbound_flow_history(北向资金个股历史 · 1500 北向标的 × 1.5 年 ~ 80 万行)

数据源:akshare stock_hsgt_individual_em(个股北向)+ stock_hsgt_hist_em(沪深股通总量)
backfill 时机:2025/01/01 起 daily(节假日跳)

字段(8 列):
- code (PK · 个股代码)
- snapshot_date (PK)
- holding_shares · 持股数
- holding_value · 持股市值(元)
- holding_pct_of_circulation · 占流通股 %
- daily_change_shares · 日变化股数
- daily_change_value · 日变化市值(元)
- rank_in_hsgt · 北向持股排名(1-1500)

D8.2 服务:
- skill-76 northbound-flow(北向资金动向)
- skill-44 weekly-strategy(北向周报)
- skill-95 pattern-similarity-recall(北向异动相似度)

### 4 · northbound_flow_total_daily(北向总量 daily · 1.5 年 ~ 380 行)

字段(7 列):
- snapshot_date (PK)
- total_net_flow_yi · 北向总净流入(亿元)
- sh_net_flow_yi · 沪股通净流入
- sz_net_flow_yi · 深股通净流入
- total_holding_value_yi · 总持仓市值(亿元)
- daily_top10_holdings (JSONB) · 当日前 10 重仓个股 [{code, name, value_yi, change_yi}]
- created_at

### 5 · futures_daily_archive(期货主力合约 daily K · 30 品种 × 1.5 年 ~ 1.1 万行)

数据源:akshare futures_zh_daily_sina(symbol="LH/c/m/cu/i/CL/au/ag/RB/HC/ZC/SR/CF/AP" 等)
backfill 时机:2025/01/01 起 daily(节假日跳)
增量:每个交易日 16:00 cron scheduler 自动写

字段(11 列):
- symbol (PK) · 期货品种代码(LH/c/m/cu/i 等)
- trade_date (PK)
- open / high / low / close · 开/高/低/收
- settle · 结算价
- volume · 成交量(手)
- open_interest · 持仓量(手)
- change_pct · 涨跌幅
- exchange · DCE/CZCE/SHFE/CFFEX/INE

D8.2 服务:
- skill-104 commodity 11d(商品期货 11 维度 · D6 技术面历史回看)
- skill-105 livestock-track(LH 生猪跟踪 · 历史价格)
- skill-89 futures-basis-monitor(基差监控 · 历史对比)
- skill-106 position-rank-decode(持仓榜结合 daily K)

### 6 · industry_flow_history(行业资金流 daily · ~85 行业 × 1.5 年 ~ 3.2 万行)

数据源:akshare stock_sector_fund_flow_rank(行业)+ stock_sector_fund_flow_hist(行业历史)
backfill 时机:2025/01/01 起 daily(节假日跳)
增量:每个交易日 16:30 cron scheduler 自动写

字段(9 列):
- snapshot_date (PK)
- sector_name (PK) · 行业名(申万一级 / 同花顺概念)
- main_net_inflow_yi · 主力净流入(亿元)
- main_net_inflow_pct · 主力净流入比 %
- huge_net_inflow_yi · 超大单净流入
- big_net_inflow_yi · 大单净流入
- avg_change_pct · 行业平均涨跌幅
- top3_leaders (JSONB) · 前 3 领涨股 [{code, name, change_pct}]
- created_at

D8.2 服务:
- skill-12 theme-rotation(主线题材轮动)
- skill-99 theme-rotation-velocity(题材轮动速度)
- skill-29 sector-coupling(板块耦合)

---

## 真改动汇总

- **+6 新表 + +13 索引**
- 预估数据量:financial_statements 10 万 + shareholders_history 8 万 + northbound 80 万 + northbound_total 380 + futures_daily 1.1 万 + industry_flow 3.2 万 = **~103 万行**(PG 完全无压力)

## 真跑历史

- **2026-05-17 待跑**:DEC-069 alembic upgrade head 真生效
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · financial_statements(季度财报历史)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "financial_statements",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码"),
        sa.Column(
            "report_period",
            sa.Text,
            nullable=False,
            comment="报告期 'YYYYQ1/Q2/Q3/Q4' 如 '2025Q1'",
        ),
        sa.Column("announcement_date", sa.Date, comment="公告日"),
        sa.Column("revenue", sa.Numeric(18, 2), comment="营收(万元)"),
        sa.Column("revenue_yoy_pct", sa.Numeric(10, 4), comment="营收同比 %"),
        sa.Column("net_profit", sa.Numeric(18, 2), comment="归母净利润(万元)"),
        sa.Column("net_profit_yoy_pct", sa.Numeric(10, 4), comment="净利润同比 %"),
        sa.Column("gross_margin_pct", sa.Numeric(8, 4), comment="毛利率 %"),
        sa.Column("roe_pct", sa.Numeric(8, 4), comment="净资产收益率 %"),
        sa.Column("eps", sa.Numeric(12, 4), comment="每股收益(元)"),
        sa.Column("bvps", sa.Numeric(12, 4), comment="每股净资产(元)"),
        sa.Column("ocf", sa.Numeric(18, 2), comment="经营现金流(万元)"),
        sa.Column("total_assets", sa.Numeric(18, 2), comment="总资产(万元)"),
        sa.Column("shareholders_equity", sa.Numeric(18, 2), comment="归母股东权益(万元)"),
        sa.Column(
            "debt_to_asset_ratio_pct",
            sa.Numeric(8, 4),
            comment="资产负债率 %",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "report_period"),
        comment=(
            "DEC-069 · 季度财报历史 · akshare stock_yjbb_em + "
            "stock_financial_abstract_ths · skill-13/14/15/93/92 D8.2 必读"
        ),
    )
    op.create_index(
        "ix_financial_statements_code_ann_date",
        "financial_statements",
        ["code", "announcement_date"],
    )
    op.create_index(
        "ix_financial_statements_ann_date",
        "financial_statements",
        ["announcement_date"],
    )

    # ────────────────────────────────────────────────────────────
    # 2 · shareholders_history(股东户数集中度历史)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "shareholders_history",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("snapshot_date", sa.Date, nullable=False, comment="公告日"),
        sa.Column("shareholders_count", sa.BigInteger, comment="股东户数"),
        sa.Column("avg_holdings", sa.Numeric(18, 2), comment="户均持股数"),
        sa.Column("avg_holdings_value", sa.Numeric(18, 2), comment="户均持股金额(元)"),
        sa.Column(
            "top10_concentration_pct",
            sa.Numeric(8, 4),
            comment="前 10 大集中度 %",
        ),
        sa.Column(
            "top10_circulation_pct",
            sa.Numeric(8, 4),
            comment="前 10 流通股东集中度 %",
        ),
        sa.Column(
            "institution_holding_pct",
            sa.Numeric(8, 4),
            comment="机构持股 %(公募/社保/QFII/外资聚合)",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "snapshot_date"),
        comment=(
            "DEC-069 · 股东户数集中度历史 · akshare stock_zh_a_gdhs + "
            "stock_gdfx_holding_* · skill-13/19/95 D8.2"
        ),
    )
    op.create_index(
        "ix_shareholders_code_date_desc",
        "shareholders_history",
        ["code", sa.text("snapshot_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 3 · northbound_flow_history(北向资金个股历史)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "northbound_flow_history",
        sa.Column("code", sa.Text, nullable=False, comment="个股代码"),
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("holding_shares", sa.BigInteger, comment="持股数"),
        sa.Column("holding_value", sa.Numeric(18, 2), comment="持股市值(元)"),
        sa.Column(
            "holding_pct_of_circulation",
            sa.Numeric(8, 4),
            comment="占流通股 %",
        ),
        sa.Column("daily_change_shares", sa.BigInteger, comment="日变化股数"),
        sa.Column("daily_change_value", sa.Numeric(18, 2), comment="日变化市值(元)"),
        sa.Column("rank_in_hsgt", sa.Integer, comment="北向持股排名"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "snapshot_date"),
        comment=(
            "DEC-069 · 北向资金个股历史 · akshare stock_hsgt_individual_em · skill-76/44/95 D8.2"
        ),
    )
    op.create_index(
        "ix_northbound_date_desc",
        "northbound_flow_history",
        [sa.text("snapshot_date DESC")],
    )
    op.create_index(
        "ix_northbound_code_date_desc",
        "northbound_flow_history",
        ["code", sa.text("snapshot_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 4 · northbound_flow_total_daily(北向总量 daily)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "northbound_flow_total_daily",
        sa.Column("snapshot_date", sa.Date, primary_key=True),
        sa.Column("total_net_flow_yi", sa.Numeric(12, 4), comment="北向总净流入(亿元)"),
        sa.Column("sh_net_flow_yi", sa.Numeric(12, 4), comment="沪股通净流入(亿元)"),
        sa.Column("sz_net_flow_yi", sa.Numeric(12, 4), comment="深股通净流入(亿元)"),
        sa.Column(
            "total_holding_value_yi",
            sa.Numeric(14, 4),
            comment="总持仓市值(亿元)",
        ),
        sa.Column(
            "daily_top10_holdings",
            postgresql.JSONB,
            comment="当日前 10 重仓个股 [{code, name, value_yi, change_yi}]",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        comment=(
            "DEC-069 · 北向总量 daily · akshare stock_hsgt_hist_em · skill-76/44 D8.2 · ~380 行"
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 5 · futures_daily_archive(期货主力合约 daily K)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "futures_daily_archive",
        sa.Column(
            "symbol",
            sa.Text,
            nullable=False,
            comment="期货品种代码(LH/c/m/cu/i/CL/au/ag 等)",
        ),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("open", sa.Numeric(12, 4)),
        sa.Column("high", sa.Numeric(12, 4)),
        sa.Column("low", sa.Numeric(12, 4)),
        sa.Column("close", sa.Numeric(12, 4)),
        sa.Column("settle", sa.Numeric(12, 4), comment="结算价"),
        sa.Column("volume", sa.BigInteger, comment="成交量(手)"),
        sa.Column("open_interest", sa.BigInteger, comment="持仓量(手)"),
        sa.Column("change_pct", sa.Numeric(8, 4), comment="涨跌幅 %"),
        sa.Column(
            "exchange",
            sa.Text,
            comment="DCE/CZCE/SHFE/CFFEX/INE",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("symbol", "trade_date"),
        comment=(
            "DEC-069 · 期货主力合约 daily K 历史 · akshare futures_zh_daily_sina · "
            "skill-104/105/89/106 D8.2 D6 技术面历史回看"
        ),
    )
    op.create_index("ix_futures_daily_symbol", "futures_daily_archive", ["symbol"])
    op.create_index(
        "ix_futures_daily_date",
        "futures_daily_archive",
        ["trade_date"],
    )

    # ────────────────────────────────────────────────────────────
    # 6 · industry_flow_history(行业资金流 daily)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "industry_flow_history",
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column(
            "sector_name",
            sa.Text,
            nullable=False,
            comment="行业名(申万一级 / 同花顺概念)",
        ),
        sa.Column(
            "main_net_inflow_yi",
            sa.Numeric(14, 4),
            comment="主力净流入(亿元)",
        ),
        sa.Column(
            "main_net_inflow_pct",
            sa.Numeric(8, 4),
            comment="主力净流入比 %",
        ),
        sa.Column("huge_net_inflow_yi", sa.Numeric(14, 4), comment="超大单净流入(亿元)"),
        sa.Column("big_net_inflow_yi", sa.Numeric(14, 4), comment="大单净流入(亿元)"),
        sa.Column("avg_change_pct", sa.Numeric(8, 4), comment="行业平均涨跌幅 %"),
        sa.Column(
            "top3_leaders",
            postgresql.JSONB,
            comment="前 3 领涨股 [{code, name, change_pct}]",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("snapshot_date", "sector_name"),
        comment=(
            "DEC-069 · 行业资金流 daily · akshare stock_sector_fund_flow_rank · skill-12/99/29 D8.2"
        ),
    )
    op.create_index(
        "ix_industry_flow_date_desc",
        "industry_flow_history",
        [sa.text("snapshot_date DESC")],
    )


def downgrade() -> None:
    # 严格逆操作 · 防回归铁律 11
    op.drop_index("ix_industry_flow_date_desc", table_name="industry_flow_history")
    op.drop_table("industry_flow_history")

    op.drop_index("ix_futures_daily_date", table_name="futures_daily_archive")
    op.drop_index("ix_futures_daily_symbol", table_name="futures_daily_archive")
    op.drop_table("futures_daily_archive")

    op.drop_table("northbound_flow_total_daily")

    op.drop_index("ix_northbound_code_date_desc", table_name="northbound_flow_history")
    op.drop_index("ix_northbound_date_desc", table_name="northbound_flow_history")
    op.drop_table("northbound_flow_history")

    op.drop_index("ix_shareholders_code_date_desc", table_name="shareholders_history")
    op.drop_table("shareholders_history")

    op.drop_index("ix_financial_statements_ann_date", table_name="financial_statements")
    op.drop_index(
        "ix_financial_statements_code_ann_date",
        table_name="financial_statements",
    )
    op.drop_table("financial_statements")
