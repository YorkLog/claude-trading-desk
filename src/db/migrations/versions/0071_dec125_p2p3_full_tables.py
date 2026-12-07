"""DEC-125 · P2/P3 全接通 16 表(用户拍板不等观察窗 · 2026-06-10 深夜)

Revision ID: 0071
Revises: 0070
Create Date: 2026-06-10

⚠️ DEC-125 钦定(2026-06-10 · 用户:"现在全部接通并且让 skill 能够正常消费 · 不要推后")
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-125-*.md + docs/proposals/TUSHARE-CATALOG-AUDIT-2026-06-10.md

全字段 2026-06-10 SDK 真调定。P2 六组(express/stk_surv/双热榜/cyq_chips/fund_portfolio/
suspend)+ P3 十组(top10×2/managers/ggt_top10/bak_daily/index_weight/sw_member/dividend/
stk_limit/stk_account)。block_trade 备源写既有镜像表(0 新表 · synthetic_seq)。
跳过记录:moneyflow/moneyflow_ths/moneyflow_ind_dc(tushare 内部互备无意义/口径重复)·
dc_index/dc_member(THS 概念已选)。全表无 view(铁律 33 N/A)。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0071"
down_revision: str | Sequence[str] | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _vendor_cols() -> list[sa.Column]:
    return [
        sa.Column("source_vendor", sa.Text, comment="数据源(框架自动写)"),
        sa.Column(
            "ifind_pulled_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            comment="拉取时间(框架自动写)",
        ),
    ]


def upgrade() -> None:
    # ══ P2 ══
    # 1 · 业绩快报(预告→快报→正式 三级兑现链中间证据)
    op.create_table(
        "earnings_express",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("ann_date", sa.Date, nullable=False, comment="公告日"),
        sa.Column("end_date", sa.Text, comment="报告期 YYYYMMDD"),
        sa.Column("revenue", sa.Numeric(20, 2), comment="营收 元"),
        sa.Column("operate_profit", sa.Numeric(20, 2)),
        sa.Column("total_profit", sa.Numeric(20, 2)),
        sa.Column("n_income", sa.Numeric(20, 2), comment="净利润 元"),
        sa.Column("diluted_eps", sa.Numeric(12, 4)),
        sa.Column("diluted_roe", sa.Numeric(8, 4)),
        sa.Column("yoy_net_profit", sa.Numeric(12, 4), comment="净利同比 %"),
        sa.Column("bps", sa.Numeric(12, 4)),
        sa.Column("perf_summary", sa.Text, comment="业绩简评"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("code", "ann_date"),
    )
    op.create_index("idx_express_ann", "earnings_express", [sa.text("ann_date DESC")])

    # 2 · 机构调研记录(tushare stk_surv · institution_survey(akshare) 的双源)
    op.create_table(
        "stk_surv_records",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("surv_date", sa.Date, nullable=False, comment="调研日"),
        sa.Column("rece_org", sa.Text, nullable=False, comment="接待机构(PK 防同日多机构覆盖)"),
        sa.Column("stock_name", sa.Text),
        sa.Column("fund_visitors", sa.Text, comment="参与人员"),
        sa.Column("rece_place", sa.Text),
        sa.Column("rece_mode", sa.Text, comment="接待方式"),
        sa.Column("org_type", sa.Text, comment="机构类型"),
        sa.Column("comp_rece", sa.Text, comment="公司接待人"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("code", "surv_date", "rece_org"),
    )
    op.create_index("idx_stk_surv_date", "stk_surv_records", [sa.text("surv_date DESC")])

    # 3 · 双热榜(THS+DC 同表 · source_vendor 区分 · 散户情绪日度快照)
    op.create_table(
        "hot_rank_daily",
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("market", sa.Text, nullable=False, comment="ths/dc"),
        sa.Column("data_type", sa.Text, nullable=False, comment="热榜类型(热股/人气榜等)"),
        sa.Column("ts_code", sa.Text, nullable=False, comment="个股 6 位或概念码(原样)"),
        sa.Column("ts_name", sa.Text),
        sa.Column("hot_rank", sa.SmallInteger, comment="排名(tushare rank 避保留字)"),
        sa.Column("pct_change", sa.Numeric(8, 4)),
        sa.Column("current_price", sa.Numeric(12, 3)),
        sa.Column("hot", sa.Numeric(16, 2), comment="热度值"),
        sa.Column("concept", sa.Text, comment="标签/概念"),
        sa.Column("rank_time", sa.Text, comment="榜单时间"),
        sa.Column("rank_reason", sa.Text, comment="上榜解读(仅 ths)"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "market", "data_type", "ts_code"),
    )
    op.create_index("idx_hot_rank_code", "hot_rank_daily", ["ts_code", sa.text("trade_date DESC")])

    # 4 · 筹码分布明细(每价位 · 股池模式 · cyq_perf 汇总已有的明细补充)
    op.create_table(
        "chip_distribution_detail",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("price", sa.Numeric(12, 3), nullable=False, comment="价位"),
        sa.Column("percent", sa.Numeric(8, 4), comment="该价位筹码占比 %"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("code", "trade_date", "price"),
    )

    # 5 · 基金持仓(季度全量 · by_period+paginate · 主力建仓季度级确认)
    op.create_table(
        "fund_portfolio_quarterly",
        sa.Column("fund_code", sa.Text, nullable=False, comment="基金代码(ts_code)"),
        sa.Column("code", sa.Text, nullable=False, comment="持仓股票 6 位(symbol 剥后缀)"),
        sa.Column("end_date", sa.Text, nullable=False, comment="报告期 YYYYMMDD"),
        sa.Column("ann_date", sa.Text, comment="公告日"),
        sa.Column("mkv", sa.Numeric(20, 2), comment="持仓市值 元"),
        sa.Column("amount", sa.Numeric(20, 2), comment="持仓股数"),
        sa.Column("stk_mkv_ratio", sa.Numeric(8, 4), comment="占基金净值比 %"),
        sa.Column("stk_float_ratio", sa.Numeric(8, 4), comment="占流通股本比 %"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("fund_code", "code", "end_date"),
    )
    op.create_index(
        "idx_fund_pf_code", "fund_portfolio_quarterly", ["code", sa.text("end_date DESC")]
    )

    # 6 · 停复牌(候选卫生筛)
    op.create_table(
        "suspend_daily",
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("suspend_timing", sa.Text, comment="停牌时段"),
        sa.Column("suspend_type", sa.Text, nullable=False, comment="S停牌/R复牌"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code", "suspend_type"),
    )

    # ══ P3 ══
    # 7/8 · 十大股东 / 十大流通股东(股池 · 期度)
    for tname, comment in (
        ("top10_holders_periodic", "十大股东(股池 · tushare 备源)"),
        ("top10_floatholders_periodic", "十大流通股东(股池 · tushare 备源)"),
    ):
        op.create_table(
            tname,
            sa.Column("code", sa.Text, nullable=False),
            sa.Column("end_date", sa.Text, nullable=False, comment="报告期 YYYYMMDD"),
            sa.Column("holder_name", sa.Text, nullable=False),
            sa.Column("ann_date", sa.Text),
            sa.Column("hold_amount", sa.Numeric(20, 2), comment="持股数"),
            sa.Column("hold_ratio", sa.Numeric(8, 4), comment="占总股本比 %"),
            sa.Column("hold_float_ratio", sa.Numeric(8, 4), comment="占流通比 %"),
            sa.Column("hold_change", sa.Numeric(20, 2), comment="较上期变动"),
            sa.Column("holder_type", sa.Text),
            *_vendor_cols(),
            sa.PrimaryKeyConstraint("code", "end_date", "holder_name"),
            comment=comment,
        )

    # 9 · 高管名录(股池)
    op.create_table(
        "stk_managers_roster",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("begin_date", sa.Text, nullable=False, comment="任职起始 YYYYMMDD"),
        sa.Column("ann_date", sa.Text),
        sa.Column("gender", sa.Text),
        sa.Column("lev", sa.Text, comment="岗位类别"),
        sa.Column("title", sa.Text, comment="岗位"),
        sa.Column("edu", sa.Text),
        sa.Column("national", sa.Text),
        sa.Column("birthday", sa.Text),
        sa.Column("end_date", sa.Text, comment="离任日(在任 NULL)"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("code", "name", "begin_date"),
    )

    # 10 · 港股通十大成交(南向个股级)
    op.create_table(
        "ggt_top10_daily",
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("ts_code", sa.Text, nullable=False, comment="港股代码原样"),
        sa.Column("market_type", sa.Text, nullable=False, comment="2沪/4深"),
        sa.Column("stock_name", sa.Text),
        sa.Column("close", sa.Numeric(12, 3)),
        sa.Column("p_change", sa.Numeric(8, 4)),
        sa.Column("hot_rank", sa.SmallInteger, comment="成交额排名(rank 避保留字)"),
        sa.Column("amount", sa.Numeric(20, 2), comment="累计成交额 元"),
        sa.Column("net_amount", sa.Numeric(20, 2), comment="净买入 元"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "ts_code", "market_type"),
    )

    # 11 · 备用日线特色字段(量比/振幅 · R1 粗筛素材)
    op.create_table(
        "stock_daily_extras",
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("vol_ratio", sa.Numeric(10, 4), comment="量比"),
        sa.Column("turn_over", sa.Numeric(8, 4), comment="换手率 %"),
        sa.Column("swing", sa.Numeric(8, 4), comment="振幅 %"),
        sa.Column("pct_change", sa.Numeric(8, 4)),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code"),
    )

    # 12 · 指数成分权重(月度)
    op.create_table(
        "index_weight_monthly",
        sa.Column("index_code", sa.Text, nullable=False),
        sa.Column("code", sa.Text, nullable=False, comment="成分股 6 位(con_code 剥)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="月末交易日"),
        sa.Column("weight", sa.Numeric(8, 4), comment="权重 %"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("index_code", "code", "trade_date"),
    )

    # 13 · 申万行业成分归属(L1/L2/L3 全量)
    op.create_table(
        "sw_industry_member",
        sa.Column("code", sa.Text, nullable=False, comment="股票 6 位(ts_code 剥)"),
        sa.Column("l3_code", sa.Text, nullable=False),
        sa.Column("in_date", sa.Text, nullable=False, comment="纳入日 YYYYMMDD"),
        sa.Column("stock_name", sa.Text),
        sa.Column("l1_code", sa.Text),
        sa.Column("l1_name", sa.Text),
        sa.Column("l2_code", sa.Text),
        sa.Column("l2_name", sa.Text),
        sa.Column("l3_name", sa.Text),
        sa.Column("out_date", sa.Text, comment="剔除日(在册 NULL)"),
        sa.Column("is_new", sa.Text, comment="Y 最新"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("code", "l3_code", "in_date"),
    )
    op.create_index("idx_sw_member_l1", "sw_industry_member", ["l1_code"])

    # 14 · 分红事件
    op.create_table(
        "dividend_events",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("end_date", sa.Text, nullable=False, comment="分红年度报告期"),
        sa.Column("div_proc", sa.Text, nullable=False, comment="实施进度(PK:预案/实施)"),
        sa.Column("ann_date", sa.Date, comment="公告日"),
        sa.Column("stk_div", sa.Numeric(10, 4), comment="每股送转"),
        sa.Column("cash_div", sa.Numeric(10, 4), comment="每股分红(税后)"),
        sa.Column("cash_div_tax", sa.Numeric(10, 4), comment="每股分红(税前)"),
        sa.Column("record_date", sa.Text, comment="股权登记日"),
        sa.Column("ex_date", sa.Text, comment="除权除息日"),
        sa.Column("pay_date", sa.Text, comment="派息日"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("code", "end_date", "div_proc"),
    )

    # 15 · 涨跌停价格(竞价/封板计算辅助)
    op.create_table(
        "stk_limit_daily",
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("up_limit", sa.Numeric(12, 3), comment="涨停价"),
        sa.Column("down_limit", sa.Numeric(12, 3), comment="跌停价"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("trade_date", "code"),
    )

    # 16 · 股票开户数(周度 · 散户情绪)
    op.create_table(
        "stk_account_weekly",
        sa.Column("stat_date", sa.Date, nullable=False, comment="统计周(date)"),
        sa.Column("weekly_new", sa.Numeric(16, 2), comment="周新增开户 万户"),
        sa.Column("total", sa.Numeric(16, 2), comment="期末总账户 万户"),
        sa.Column("weekly_hold", sa.Numeric(16, 2), comment="周持仓账户"),
        sa.Column("weekly_trade", sa.Numeric(16, 2), comment="周交易账户"),
        *_vendor_cols(),
        sa.PrimaryKeyConstraint("stat_date"),
    )


def downgrade() -> None:
    for t in (
        "stk_account_weekly",
        "stk_limit_daily",
        "dividend_events",
        "sw_industry_member",
        "index_weight_monthly",
        "stock_daily_extras",
        "ggt_top10_daily",
        "stk_managers_roster",
        "top10_floatholders_periodic",
        "top10_holders_periodic",
        "suspend_daily",
        "fund_portfolio_quarterly",
        "chip_distribution_detail",
        "hot_rank_daily",
        "stk_surv_records",
        "earnings_express",
    ):
        op.drop_table(t)
