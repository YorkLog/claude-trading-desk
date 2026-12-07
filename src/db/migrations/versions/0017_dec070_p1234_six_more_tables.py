"""DEC-070 P1-P4 · 6 张表(2026-05-18 · 用户 "P1-P4 全做"钦定)

Revision ID: 0017
Revises: 0016
Create Date: 2026-05-18

✅ DEC-070 钦定 P1-P4 增补 6 张表(部分跳过死接口 · 详见 DEC-070 文档)
   - small_cap_ranking_daily(P1 全 A spot ranking · 同花顺源)
   - futures_basis_daily(P2 期货基差)
   - hog_inventory_monthly(P2 生猪存栏)
   - macro_leverage_yearly(P4 部门杠杆率 · macro_cnbs)
   - etf_fund_daily(P3 ETF 基金净值申赎)
   - china_macro_monthly(P4 综合宏观 PPI/M2/LPR/CPI)

⏭️ 已知跳过(数据源真死 · 等 ak 修):
   - P1.1 industry_members(em 反爬死 · 替代:stocks_themes 反向推)
   - P1.2 theme_sentiment_daily(已含 concept_flow_history)
   - P1.3 hk_daily_quotes(MCP get_hk_stock_daily 已支持 · 不另建)
   - P1.4 auction_cancel_rate_daily(Level-2 数据源稀缺 · 待 mootdx ship)
   - P2.3 cftc_cot_history(jin10 反爬 · 等修)
   - P3.x xueqiu_hot / etf_option_chain(em 反爬死)

防回归铁律 11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · small_cap_ranking_daily(全 A spot · skill-6 小盘股猎手)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "small_cap_ranking_daily",
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("close", sa.Numeric(12, 4)),
        sa.Column("change_pct", sa.Numeric(8, 4)),
        sa.Column("amount_yuan", sa.Numeric(20, 2), comment="成交额(元)"),
        sa.Column("turnover_rate", sa.Numeric(8, 4), comment="换手率 %"),
        sa.Column("market_cap_yi", sa.Numeric(18, 4), comment="总市值(亿)"),
        sa.Column("circulation_cap_yi", sa.Numeric(18, 4), comment="流通市值(亿)"),
        sa.Column("pe", sa.Numeric(12, 4), comment="动态市盈率"),
        sa.Column("pb", sa.Numeric(12, 4)),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("snapshot_date", "code"),
        comment=(
            "DEC-070 P1.5 · 全 A spot daily ranking · ak.stock_zh_a_spot(同花顺源)· "
            "skill-6 小盘股猎手"
        ),
    )
    op.create_index(
        "ix_small_cap_date_amount",
        "small_cap_ranking_daily",
        [sa.text("snapshot_date DESC"), sa.text("amount_yuan DESC")],
    )
    op.create_index(
        "ix_small_cap_date_mcap",
        "small_cap_ranking_daily",
        [sa.text("snapshot_date DESC"), "market_cap_yi"],
    )

    # ────────────────────────────────────────────────────────────
    # 2 · futures_basis_daily(期货基差 · skill-89)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "futures_basis_daily",
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("symbol", sa.Text, nullable=False, comment="主力合约代码"),
        sa.Column("variety", sa.Text, comment="品种名(IF/IC/IH/TS/IM 等)"),
        sa.Column("spot_price", sa.Numeric(14, 4), comment="现货价格"),
        sa.Column("futures_price", sa.Numeric(14, 4), comment="期货价格"),
        sa.Column("basis", sa.Numeric(14, 4), comment="基差 = 现货 - 期货"),
        sa.Column("basis_rate", sa.Numeric(10, 6), comment="基差率 = 基差/现货"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("snapshot_date", "symbol"),
        comment=("DEC-070 P2.2 · 期货基差 daily · ak.get_index_futures_basis · skill-89"),
    )
    op.create_index(
        "ix_futures_basis_date_desc",
        "futures_basis_daily",
        [sa.text("snapshot_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 3 · hog_inventory_monthly(生猪存栏 · skill-105)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "hog_inventory_monthly",
        sa.Column("month_date", sa.Date, nullable=False, primary_key=True),
        sa.Column("total_inventory_10k", sa.Numeric(14, 4), comment="生猪存栏(万头)"),
        sa.Column("sow_inventory_10k", sa.Numeric(14, 4), comment="能繁母猪存栏(万头)"),
        sa.Column("slaughter_count_10k", sa.Numeric(14, 4), comment="屠宰量(万头)"),
        sa.Column("piglet_price", sa.Numeric(10, 4), comment="仔猪价格(元/公斤)"),
        sa.Column("source", sa.Text, comment="数据源(ak.futures_hog_supply / USDA / 农业部)"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        comment=("DEC-070 P2.4 · 生猪存栏 monthly · ak.futures_hog_supply · skill-105 LH 周期"),
    )

    # ────────────────────────────────────────────────────────────
    # 4 · macro_leverage_yearly(部门杠杆率 · macro_cnbs)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "macro_leverage_yearly",
        sa.Column("year_date", sa.Date, nullable=False, primary_key=True),
        sa.Column("resident_sector_pct", sa.Numeric(8, 4), comment="居民部门杠杆率 %"),
        sa.Column("non_financial_corp_pct", sa.Numeric(8, 4), comment="非金融企业部门 %"),
        sa.Column("government_pct", sa.Numeric(8, 4), comment="政府部门 %"),
        sa.Column("central_govt_pct", sa.Numeric(8, 4), comment="中央政府 %"),
        sa.Column("local_govt_pct", sa.Numeric(8, 4), comment="地方政府 %"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        comment=("DEC-070 P4.x · 部门杠杆率 yearly · ak.macro_cnbs · skill-37/77 宏观"),
    )

    # ────────────────────────────────────────────────────────────
    # 5 · etf_fund_daily(ETF 净值 申赎 · skill-78)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "etf_fund_daily",
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("fund_code", sa.Text, nullable=False),
        sa.Column("fund_name", sa.Text),
        sa.Column("fund_type", sa.Text),
        sa.Column("unit_nav", sa.Numeric(12, 6), comment="单位净值"),
        sa.Column("cum_nav", sa.Numeric(12, 6), comment="累计净值"),
        sa.Column("daily_change_pct", sa.Numeric(8, 4), comment="日涨跌幅 %"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("snapshot_date", "fund_code"),
        comment=("DEC-070 P3.x · ETF 基金净值 daily · ak.fund_etf_fund_daily_em · skill-78"),
    )
    op.create_index(
        "ix_etf_fund_date_desc",
        "etf_fund_daily",
        [sa.text("snapshot_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 6 · china_macro_monthly(综合宏观 · PPI/M2/LPR/CPI)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "china_macro_monthly",
        sa.Column("indicator", sa.Text, nullable=False, comment="指标名(PPI/M2/LPR/CPI/GDP)"),
        sa.Column("report_date", sa.Date, nullable=False, comment="发布日期"),
        sa.Column("period_date", sa.Date, comment="数据期间(月末)"),
        sa.Column("value", sa.Numeric(14, 4), comment="本期值"),
        sa.Column("forecast_value", sa.Numeric(14, 4), comment="预测值"),
        sa.Column("previous_value", sa.Numeric(14, 4), comment="上期值"),
        sa.Column("unit", sa.Text, comment="单位(% / 万亿元 等)"),
        sa.Column("source", sa.Text, comment="ak 接口名"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("indicator", "report_date"),
        comment=(
            "DEC-070 P4.x · 中国宏观月度 · ak.macro_china_ppi_yearly + m2_yearly + lpr · skill-37/77"
        ),
    )
    op.create_index(
        "ix_china_macro_indicator_date",
        "china_macro_monthly",
        ["indicator", sa.text("report_date DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_china_macro_indicator_date", table_name="china_macro_monthly")
    op.drop_table("china_macro_monthly")
    op.drop_index("ix_etf_fund_date_desc", table_name="etf_fund_daily")
    op.drop_table("etf_fund_daily")
    op.drop_table("macro_leverage_yearly")
    op.drop_table("hog_inventory_monthly")
    op.drop_index("ix_futures_basis_date_desc", table_name="futures_basis_daily")
    op.drop_table("futures_basis_daily")
    op.drop_index("ix_small_cap_date_mcap", table_name="small_cap_ranking_daily")
    op.drop_index("ix_small_cap_date_amount", table_name="small_cap_ranking_daily")
    op.drop_table("small_cap_ranking_daily")
