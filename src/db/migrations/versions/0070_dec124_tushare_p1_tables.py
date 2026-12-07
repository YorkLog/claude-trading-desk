"""DEC-124 · tushare P1 四组数据底座 8 表(kpl 平替天梯 + THS 题材库 + 两融 + 券商金股)

Revision ID: 0070
Revises: 0069
Create Date: 2026-06-10

⚠️ DEC-124 钦定(2026-06-10 · 用户拍板"按推荐认真执行" · 方案 A kpl 平替 + P1 四组)
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-124-*.md + docs/proposals/TUSHARE-CATALOG-AUDIT-2026-06-10.md

全部字段名/类型按 2026-06-10 SDK 真调样例定(DEC-117 纪律 · 不凭文档):
- kpl_list 139 行/日 · kpl_concept_cons 553 行/日(含 desc 个股-题材归因 + hot_num)
- ths_index 409 概念 · ths_daily 1508 行/日(N+I+S 全类)· ths_member 6000/页分页
- margin 3 行/日(沪深北)· margin_detail 4369 行/日 · broker_recommend 341 行/月
全表无 view(铁律 33 N/A)· source_vendor + ifind_pulled_at 由 _upsert_rows 框架自动写。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision: str = "0070"
down_revision: str | Sequence[str] | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _vendor_cols() -> list[sa.Column]:
    """每表独立 Column 实例(SQLAlchemy Column 不可跨表复用)."""
    return [
        sa.Column("source_vendor", sa.Text, comment="数据源(tushare/kpl_agg · 框架自动写)"),
        sa.Column(
            "ifind_pulled_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            comment="拉取时间(框架自动写 · 列名历史沿用)",
        ),
    ]


def upgrade() -> None:
    # ── 1 · kpl_list_daily(开盘啦涨停/打板榜单 · limit_cpt 平替原料) ──
    op.create_table(
        "kpl_list_daily",
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("code", sa.Text, nullable=False, comment="股票代码 6 位(剥后缀)"),
        sa.Column("name", sa.Text, comment="股票名"),
        sa.Column("lu_time", sa.Text, comment="涨停时间 HH:MM:SS"),
        sa.Column("last_time", sa.Text, comment="最后涨停时间"),
        sa.Column("lu_desc", sa.Text, comment="涨停原因描述(开盘啦)"),
        sa.Column("tag", sa.Text, comment="标签(涨停/炸板/跌停)"),
        sa.Column("theme", sa.Text, comment="题材(顿号分隔多题材 · 聚合 job 按、拆)"),
        sa.Column("status", sa.Text, comment="连板状态串(首板/3天2板)"),
        sa.Column("net_change", sa.Numeric(20, 2), comment="主力净额 元"),
        sa.Column("bid_amount", sa.Numeric(20, 2), comment="竞价成交额 元"),
        sa.Column("pct_chg", sa.Numeric(8, 4), comment="涨跌幅 %"),
        sa.Column("amount", sa.Numeric(20, 2), comment="成交额 元"),
        sa.Column("turnover_rate", sa.Numeric(8, 4), comment="换手率 %"),
        sa.Column("free_float", sa.Numeric(20, 2), comment="实际流通 元"),
        sa.Column("limit_order", sa.Numeric(20, 2), comment="封单金额 元"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code"),
    )
    op.create_index(
        "idx_kpl_list_daily_date_theme", "kpl_list_daily", [sa.text("trade_date DESC"), "theme"]
    )

    # ── 2 · kpl_concept_cons_daily(开盘啦题材成分 · 含个股归因 desc + 热度) ──
    op.create_table(
        "kpl_concept_cons_daily",
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("concept_code", sa.Text, nullable=False, comment="题材代码 000392.KP 全串"),
        sa.Column("code", sa.Text, nullable=False, comment="成分股代码 6 位(con_code 剥后缀)"),
        sa.Column("concept_name", sa.Text, comment="题材名"),
        sa.Column("con_name", sa.Text, comment="成分股名"),
        sa.Column(
            "description", sa.Text, comment="个股-题材归因一句话(tushare desc · 产业链归因素材)"
        ),
        sa.Column("hot_num", sa.Integer, comment="人气值"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "concept_code", "code"),
    )
    op.create_index(
        "idx_kpl_cons_date_code", "kpl_concept_cons_daily", [sa.text("trade_date DESC"), "code"]
    )

    # ── 3 · ths_concept_index(THS 概念/行业指数 roster · 低频) ──
    op.create_table(
        "ths_concept_index",
        sa.Column("ts_code", sa.Text, nullable=False, comment="THS 指数码 885728.TI 全串"),
        sa.Column("name", sa.Text, comment="指数名"),
        sa.Column("count", sa.Integer, comment="成分个数"),
        sa.Column("exchange", sa.Text, comment="市场 A/HK/US"),
        sa.Column("list_date", sa.Text, comment="上市日期 YYYYMMDD"),
        sa.Column("type", sa.Text, comment="N概念/I行业/R地域/S特色/ST风格/TH主题/BB板块"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("ts_code"),
    )

    # ── 4 · ths_concept_daily(THS 概念指数日线 · 题材生命周期量化底座) ──
    op.create_table(
        "ths_concept_daily",
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("ts_code", sa.Text, nullable=False, comment="THS 指数码全串(非个股不剥)"),
        sa.Column("open", sa.Numeric(12, 3), comment="开盘点位"),
        sa.Column("high", sa.Numeric(12, 3), comment="最高"),
        sa.Column("low", sa.Numeric(12, 3), comment="最低"),
        sa.Column("close", sa.Numeric(12, 3), comment="收盘点位"),
        sa.Column("pre_close", sa.Numeric(12, 3), comment="昨收"),
        sa.Column("avg_price", sa.Numeric(12, 3), comment="均价"),
        sa.Column("change", sa.Numeric(12, 3), comment="涨跌点"),
        sa.Column("pct_change", sa.Numeric(8, 4), comment="涨跌幅 %"),
        sa.Column("vol", sa.Numeric(20, 0), comment="成交量"),
        sa.Column("turnover_rate", sa.Numeric(8, 4), comment="换手率 %"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "ts_code"),
    )
    op.create_index(
        "idx_ths_daily_code_date", "ths_concept_daily", ["ts_code", sa.text("trade_date DESC")]
    )

    # ── 5 · ths_concept_member(THS 概念成分映射 · 题材→个股) ──
    op.create_table(
        "ths_concept_member",
        sa.Column("concept_code", sa.Text, nullable=False, comment="THS 指数码全串(ts_code)"),
        sa.Column("code", sa.Text, nullable=False, comment="成分股 6 位(con_code 剥后缀)"),
        sa.Column("con_name", sa.Text, comment="成分股名"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("concept_code", "code"),
    )
    op.create_index("idx_ths_member_code", "ths_concept_member", ["code"])

    # ── 6 · margin_summary_daily(两融汇总 · 杠杆情绪温度计 · T+1 发布) ──
    op.create_table(
        "margin_summary_daily",
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("exchange_id", sa.Text, nullable=False, comment="SSE/SZSE/BSE"),
        sa.Column("rzye", sa.Numeric(20, 2), comment="融资余额 元"),
        sa.Column("rzmre", sa.Numeric(20, 2), comment="融资买入额 元"),
        sa.Column("rzche", sa.Numeric(20, 2), comment="融资偿还额 元"),
        sa.Column("rqye", sa.Numeric(20, 2), comment="融券余额 元"),
        sa.Column("rqmcl", sa.Numeric(20, 2), comment="融券卖出量"),
        sa.Column("rzrqye", sa.Numeric(20, 2), comment="融资融券余额 元"),
        sa.Column("rqyl", sa.Numeric(20, 2), comment="融券余量"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "exchange_id"),
    )

    # ── 7 · margin_detail_daily(两融个股明细 · 个股加杠杆信号 · T+1 发布) ──
    op.create_table(
        "margin_detail_daily",
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("code", sa.Text, nullable=False, comment="股票代码 6 位"),
        sa.Column("rzye", sa.Numeric(20, 2), comment="融资余额 元"),
        sa.Column("rqye", sa.Numeric(20, 2), comment="融券余额 元"),
        sa.Column("rzmre", sa.Numeric(20, 2), comment="融资买入额 元"),
        sa.Column("rqyl", sa.Numeric(20, 2), comment="融券余量"),
        sa.Column("rzche", sa.Numeric(20, 2), comment="融资偿还额 元"),
        sa.Column("rqchl", sa.Numeric(20, 2), comment="融券偿还量"),
        sa.Column("rqmcl", sa.Numeric(20, 2), comment="融券卖出量"),
        sa.Column("rzrqye", sa.Numeric(20, 2), comment="融资融券余额 元"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code"),
    )
    op.create_index(
        "idx_margin_detail_code_date",
        "margin_detail_daily",
        ["code", sa.text("trade_date DESC")],
    )

    # ── 8 · broker_recommend_monthly(券商月度金股 · 卖方共识拥挤度) ──
    op.create_table(
        "broker_recommend_monthly",
        sa.Column("month", sa.Text, nullable=False, comment="月份 YYYYMM"),
        sa.Column("broker", sa.Text, nullable=False, comment="券商名"),
        sa.Column("code", sa.Text, nullable=False, comment="股票代码 6 位"),
        sa.Column("stock_name", sa.Text, comment="股票名(tushare name)"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("month", "broker", "code"),
    )
    op.create_index("idx_broker_rec_month_code", "broker_recommend_monthly", ["month", "code"])


def downgrade() -> None:
    for t in (
        "broker_recommend_monthly",
        "margin_detail_daily",
        "margin_summary_daily",
        "ths_concept_member",
        "ths_concept_daily",
        "ths_concept_index",
        "kpl_concept_cons_daily",
        "kpl_list_daily",
    ):
        op.drop_table(t)
