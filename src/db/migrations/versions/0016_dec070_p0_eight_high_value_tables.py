"""DEC-070 P0 · 8 张高价值表(2026-05-18)

Revision ID: 0016
Revises: 0015
Create Date: 2026-05-18

✅ DEC-070 钦定(2026-05-18 · 用户拍板 P1-P4 全做 · 本 batch P0 8 表)
   ⚠️ 重大变更需用户当场拍板 · 不允许凭感觉删除字段
   ⚠️ 详见 docs/decisions/DEC-070-ths-source-migration-2026-05-18.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案

## 真改动清单(8 新表 + 16 索引)

### 1 · individual_capital_flow_daily(个股资金流分级 · 5207 全 A × daily)
数据源 ak.stock_individual_fund_flow(单股 120 行历史 · 同花顺源 9 字段含主力/超大单/大单/中单/小单)
找十倍股核心 alpha · skill-27/40/47/13 D8.2 必读

### 2 · block_trade_history(大宗交易明细 · daily)
数据源 ak.stock_dzjy_mrmx(836 行/日)· skill-94 D8.2 大宗交易折溢价 + 营业部追踪

### 3 · block_trade_daily_summary(大宗交易市场统计 · 4555 行历史)
数据源 ak.stock_dzjy_sctj · skill-94 + 反身性识别(Soros 模式)

### 4 · southbound_flow_daily(南向资金 daily · 替代死亡北向)
数据源 ak.stock_hsgt_hist_em(symbol='南向资金')· skill-37/76 替代 + 港股流动性

### 5 · ah_premium_daily(AH 溢价 daily · 跨市场套利)
数据源 ak.stock_zh_ah_name(200 对)+ stock_zh_ah_daily 单股历史
推算溢价 = A 收盘 / (H 收盘 × HKD_CNY) · skill-34 AH 溢价

### 6 · share_pledge_history(股权质押明细 · weekly snapshot)
数据源 ak.stock_gpzy_pledge_ratio_detail_em(125309 行)+ ak.stock_gpzy_profile_em(622 行市场概况)
skill-92 商誉减值预警 + skill-19 治理黑天鹅

### 7 · insider_trades_history(高管减持/增持 · 累积)
数据源 ak.stock_ggcg_em(symbol='全部')· 144172 行
skill-19 管理层评估必读 + 减持密集 = 高管不看好信号

### 8 · actual_controller_snapshot(实控人 · 5207 全 A quarterly)
数据源 ak.stock_main_stock_holder + stock_profile_cninfo
skill-13/19 + 实控人变更 = 黑天鹅 alpha

### 9 · company_profile(公司画像 · 5207 全 A · weekly)
数据源 ak.stock_profile_cninfo + ak.stock_ipo_summary_cninfo
skill-13 启动覆盖必读 · 主业 / 行业 / 上市日 / 注册资本
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · individual_capital_flow_daily(个股资金流分级)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "individual_capital_flow_daily",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("close_price", sa.Numeric(12, 4), comment="收盘价"),
        sa.Column("change_pct", sa.Numeric(8, 4), comment="涨跌幅 %"),
        sa.Column("main_net_inflow", sa.Numeric(18, 2), comment="主力净流入(元)"),
        sa.Column("main_net_inflow_pct", sa.Numeric(8, 4), comment="主力净流入占比 %"),
        sa.Column("super_large_net_inflow", sa.Numeric(18, 2), comment="超大单净流入(元)"),
        sa.Column("super_large_net_inflow_pct", sa.Numeric(8, 4), comment="超大单净流入占比 %"),
        sa.Column("large_net_inflow", sa.Numeric(18, 2), comment="大单净流入(元)"),
        sa.Column("large_net_inflow_pct", sa.Numeric(8, 4), comment="大单净流入占比 %"),
        sa.Column("medium_net_inflow", sa.Numeric(18, 2), comment="中单净流入(元)"),
        sa.Column("medium_net_inflow_pct", sa.Numeric(8, 4), comment="中单净流入占比 %"),
        sa.Column("small_net_inflow", sa.Numeric(18, 2), comment="小单净流入(元)"),
        sa.Column("small_net_inflow_pct", sa.Numeric(8, 4), comment="小单净流入占比 %"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "trade_date"),
        comment=(
            "DEC-070 P0.1 · 个股资金流分级 · ak.stock_individual_fund_flow · "
            "skill-27/40/13 找十倍股核心 alpha"
        ),
    )
    op.create_index(
        "ix_indv_cap_flow_date_desc",
        "individual_capital_flow_daily",
        [sa.text("trade_date DESC")],
    )
    op.create_index(
        "ix_indv_cap_flow_main_net_date",
        "individual_capital_flow_daily",
        ["code", sa.text("trade_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 2 · block_trade_history(大宗交易明细)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "block_trade_history",
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("close_price", sa.Numeric(12, 4), comment="收盘价"),
        sa.Column("change_pct", sa.Numeric(8, 4), comment="涨跌幅"),
        sa.Column("deal_price", sa.Numeric(12, 4), comment="成交价"),
        sa.Column("premium_rate", sa.Numeric(8, 4), comment="折溢价率 %"),
        sa.Column("deal_volume", sa.BigInteger, comment="成交量(股)"),
        sa.Column("deal_amount", sa.Numeric(18, 2), comment="成交额(元)"),
        sa.Column("buyer_dept", sa.Text, comment="买方营业部"),
        sa.Column("seller_dept", sa.Text, comment="卖方营业部"),
        sa.Column(
            "seq", sa.Integer, nullable=False, server_default="1", comment="同日同股多笔序号"
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("trade_date", "code", "seq"),
        comment=(
            "DEC-070 P0.2 · 大宗交易明细 · ak.stock_dzjy_mrmx · "
            "skill-94 折溢价 + 营业部追踪(机构出逃/抄底)"
        ),
    )
    op.create_index(
        "ix_block_trade_date_desc",
        "block_trade_history",
        [sa.text("trade_date DESC")],
    )
    op.create_index(
        "ix_block_trade_code_date",
        "block_trade_history",
        ["code", sa.text("trade_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 3 · block_trade_daily_summary(大宗交易市场统计)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "block_trade_daily_summary",
        sa.Column("trade_date", sa.Date, nullable=False, primary_key=True),
        sa.Column("sse_close", sa.Numeric(12, 4), comment="上证指数收盘"),
        sa.Column("sse_change_pct", sa.Numeric(8, 4), comment="上证涨跌幅 %"),
        sa.Column(
            "total_amount_yuan", sa.Numeric(20, 4), comment="大宗交易成交总额(元 · ak 原单位)"
        ),
        sa.Column("premium_amount_yuan", sa.Numeric(20, 4), comment="溢价成交总额(元)"),
        sa.Column("premium_amount_pct", sa.Numeric(8, 4), comment="溢价成交占比 %"),
        sa.Column("discount_amount_yuan", sa.Numeric(20, 4), comment="折价成交总额(元)"),
        sa.Column("discount_amount_pct", sa.Numeric(8, 4), comment="折价成交占比 %"),
        # NOTE: 字段是 yuan(元 · ak 原单位)· 下游消费 / 1e8 转亿元
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        comment=(
            "DEC-070 P0.2.summary · 大宗交易市场统计 · ak.stock_dzjy_sctj · "
            "skill-94 反身性识别(Soros)+ 4555 行历史"
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 4 · southbound_flow_daily(南向资金 daily · 替代北向)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "southbound_flow_daily",
        sa.Column("snapshot_date", sa.Date, nullable=False, primary_key=True),
        sa.Column("daily_net_buy_yi", sa.Numeric(18, 4), comment="当日成交净买额(亿)"),
        sa.Column("buy_amount_yi", sa.Numeric(18, 4), comment="买入成交额(亿)"),
        sa.Column("sell_amount_yi", sa.Numeric(18, 4), comment="卖出成交额(亿)"),
        sa.Column("cumulative_net_buy_yi", sa.Numeric(20, 4), comment="历史累计净买额(亿)"),
        sa.Column("hsi_close", sa.Numeric(12, 4), comment="恒生指数收盘"),
        sa.Column("hsi_change_pct", sa.Numeric(8, 4), comment="恒生涨跌幅 %"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        comment=(
            "DEC-070 P0.3 · 南向资金 daily · ak.stock_hsgt_hist_em(symbol='南向资金')· "
            "替代死亡北向 · skill-37/76 港股流动性 + A 股资金外流警示"
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 5 · ah_premium_daily(AH 溢价 daily)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "ah_premium_daily",
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("code_a", sa.Text, nullable=False, comment="A 股代码"),
        sa.Column("code_h", sa.Text, comment="H 股代码"),
        sa.Column("name", sa.Text, comment="股票名"),
        sa.Column("a_close", sa.Numeric(12, 4), comment="A 股收盘价(人民币)"),
        sa.Column("h_close", sa.Numeric(12, 4), comment="H 股收盘价(港币)"),
        sa.Column("hkd_cny_rate", sa.Numeric(10, 6), comment="港币兑人民币汇率"),
        sa.Column("premium_pct", sa.Numeric(10, 4), comment="A/H 溢价 %(>0 = A 贵)"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("snapshot_date", "code_a"),
        comment=(
            "DEC-070 P0.4 · AH 溢价 daily · ak.stock_zh_ah_name + stock_zh_ah_daily · "
            "skill-34 AH 溢价跨市场套利"
        ),
    )
    op.create_index(
        "ix_ah_premium_date_desc",
        "ah_premium_daily",
        [sa.text("snapshot_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 6 · share_pledge_history(股权质押)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "share_pledge_history",
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("holder_name", sa.Text, nullable=False, comment="质押股东名"),
        sa.Column("pledge_shares", sa.BigInteger, comment="质押股份数量"),
        sa.Column("pledge_pct_of_holder", sa.Numeric(8, 4), comment="占所持股份比例 %"),
        sa.Column("pledge_pct_of_total", sa.Numeric(8, 4), comment="占总股本比例 %"),
        sa.Column("pledgee_institution", sa.Text, comment="质押机构"),
        sa.Column("seq", sa.Integer, nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("snapshot_date", "code", "holder_name", "seq"),
        comment=(
            "DEC-070 P0.5 · 股权质押明细 · ak.stock_gpzy_pledge_ratio_detail_em · "
            "skill-92 商誉减值预警 + skill-19 治理黑天鹅"
        ),
    )
    op.create_index(
        "ix_pledge_date_desc",
        "share_pledge_history",
        [sa.text("snapshot_date DESC")],
    )
    op.create_index(
        "ix_pledge_code_date",
        "share_pledge_history",
        ["code", sa.text("snapshot_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 7 · insider_trades_history(高管减持/增持)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "insider_trades_history",
        sa.Column("announce_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("holder_name", sa.Text, nullable=False, comment="股东名"),
        sa.Column("holder_position", sa.Text, comment="股东职务(董事/高管/控股)"),
        sa.Column("change_type", sa.Text, comment="增减类型(增持/减持)"),
        sa.Column("change_shares", sa.BigInteger, comment="变动股数(正增负减)"),
        sa.Column("change_amount", sa.Numeric(18, 2), comment="变动金额(元)"),
        sa.Column("avg_price", sa.Numeric(12, 4), comment="变动均价(元)"),
        sa.Column("hold_after_shares", sa.BigInteger, comment="变动后持股数"),
        sa.Column("seq", sa.Integer, nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("announce_date", "code", "holder_name", "seq"),
        comment=(
            "DEC-070 P0.6 · 高管减持/增持累积 · ak.stock_ggcg_em(全部 144172 行)· "
            "skill-19 管理层评估必读"
        ),
    )
    op.create_index(
        "ix_insider_date_desc",
        "insider_trades_history",
        [sa.text("announce_date DESC")],
    )
    op.create_index(
        "ix_insider_code_date",
        "insider_trades_history",
        ["code", sa.text("announce_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 8 · actual_controller_snapshot(实控人 · quarterly)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "actual_controller_snapshot",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("top1_holder_name", sa.Text, comment="第一大股东名"),
        sa.Column("top1_holder_pct", sa.Numeric(8, 4), comment="第一大股东持股 %"),
        sa.Column("top1_holder_nature", sa.Text, comment="股本性质(国有/民营/外资等)"),
        sa.Column("top5_concentration_pct", sa.Numeric(8, 4), comment="前 5 大集中度 %"),
        sa.Column(
            "controller_change", sa.Boolean, server_default="false", comment="实控人变更标志"
        ),
        sa.Column("source_announce_date", sa.Date, comment="数据来源公告日"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "snapshot_date"),
        comment=(
            "DEC-070 P0.7 · 实控人 snapshot · ak.stock_main_stock_holder · "
            "skill-13/19 + 变更 = 治理黑天鹅 alpha"
        ),
    )
    op.create_index(
        "ix_controller_date_desc",
        "actual_controller_snapshot",
        [sa.text("snapshot_date DESC")],
    )

    # ────────────────────────────────────────────────────────────
    # 9 · company_profile(公司画像 · weekly)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "company_profile",
        sa.Column("code", sa.Text, nullable=False, primary_key=True, comment="股票代码"),
        sa.Column("company_name", sa.Text, comment="公司名称"),
        sa.Column("english_name", sa.Text),
        sa.Column("former_names", sa.Text, comment="曾用简称"),
        sa.Column("a_share_code", sa.Text, comment="A 股代码"),
        sa.Column("a_share_name", sa.Text, comment="A 股简称"),
        sa.Column("b_share_code", sa.Text, comment="B 股代码(如有)"),
        sa.Column("h_share_code", sa.Text, comment="H 股代码(如有)"),
        sa.Column("listing_date", sa.Date, comment="A 股上市日期"),
        sa.Column("industry", sa.Text, comment="所属行业"),
        sa.Column("registered_capital_yi", sa.Numeric(18, 4), comment="注册资本(亿元)"),
        sa.Column("employees", sa.Integer, comment="员工人数"),
        sa.Column("address", sa.Text, comment="注册地址"),
        sa.Column("business_scope", sa.Text, comment="经营范围"),
        sa.Column("main_business", sa.Text, comment="主营业务(来自 stock_zygc_em top 1)"),
        sa.Column("legal_representative", sa.Text, comment="法定代表人"),
        sa.Column("chairman", sa.Text, comment="董事长"),
        sa.Column("website", sa.Text, comment="公司网站"),
        sa.Column("last_updated_at", sa.Date, comment="最近更新日"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        comment=(
            "DEC-070 P0.8 · 公司画像 5207 全 A · ak.stock_profile_cninfo + "
            "ak.stock_ipo_summary_cninfo · skill-13 启动覆盖必读"
        ),
    )


def downgrade() -> None:
    # 严格逆操作 · 防回归铁律 11
    op.drop_table("company_profile")
    op.drop_index("ix_controller_date_desc", table_name="actual_controller_snapshot")
    op.drop_table("actual_controller_snapshot")
    op.drop_index("ix_insider_code_date", table_name="insider_trades_history")
    op.drop_index("ix_insider_date_desc", table_name="insider_trades_history")
    op.drop_table("insider_trades_history")
    op.drop_index("ix_pledge_code_date", table_name="share_pledge_history")
    op.drop_index("ix_pledge_date_desc", table_name="share_pledge_history")
    op.drop_table("share_pledge_history")
    op.drop_index("ix_ah_premium_date_desc", table_name="ah_premium_daily")
    op.drop_table("ah_premium_daily")
    op.drop_table("southbound_flow_daily")
    op.drop_table("block_trade_daily_summary")
    op.drop_index("ix_block_trade_code_date", table_name="block_trade_history")
    op.drop_index("ix_block_trade_date_desc", table_name="block_trade_history")
    op.drop_table("block_trade_history")
    op.drop_index("ix_indv_cap_flow_main_net_date", table_name="individual_capital_flow_daily")
    op.drop_index("ix_indv_cap_flow_date_desc", table_name="individual_capital_flow_daily")
    op.drop_table("individual_capital_flow_daily")
