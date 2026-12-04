"""B4 数据接入三张表(2026-09-08 · PLAN-2026-09-08 B4-4 / B4-6 / B4-8)

## 1 · `northbound_stock_flow_daily`(B4-4 · 陆股通个股资金流向)

`p04273` 在 `ifind_field_mapping.yaml` 里**配了两年、一次没调过**。
⇒ 「外资在往哪一只票里加仓」这个问题全系统答不出,只有市场级南向/北向总量。

🔴 **顺带订正一条错配置**:yaml 注释写「沪股通 **type=4**」——
真调 `type=4` 返 `-4001 no data`,**`type=1`** 才返 **1,573 行**(2026-09-05)。
又一条「配了参数没真调 ⇒ 参数是错的而没人知道」。

字段自洽核(600900 长江电力 @2026-09-05,四组交叉全部对上):
净买入额 N 元 ÷ 净买入量 N 股 = **29.5 元/股**(当日股价);
持股市值 57,412,320,381 ÷ 持股数量 1,938,295,759 = **29.6 元/股**。

## 2 · `option_contract_daily`(B4-6 · ETF / 股指期权逐合约日频)

推翻 `#398` 的「优先级低」:我们**不需要交易期权,需要读期权**。
零落库的代价是结构性的 —— IV 分位 / PCR 历史 / 偏度**都需要历史窗**,
而现在两份 skill 只能写「无历史面 · 现值即口径」。

三源合成一行(缺的写 NULL,**不写 0**):
* tushare `opt_basic` → `call_put` / 行权价 / 到期日 / `opt_code`(标的,如 `OP588080.SH`)
* tushare `opt_daily` → 价 / 量 / **持仓量 `oi`**(PCR 的分母分子)· SSE+SZSE 两所
* akshare `option_risk_indicator_sse` → Delta/Gamma/Theta/Vega/Rho/**IV** · **仅上交所**
  ⇒ 深交所合约(159919 等)Greeks 列为 NULL 是**已知覆盖边界**,不是缺数据。

## 3 · `ifind_wc_call_daily`(B4-8 · 看不见的配额池 · 结构性边界:`get_data_volume` 六池不含它)

B4-8 台账写「期股联动池 0/10,000 且无对应 endpoint ⇒ 连它是什么都还不知道」。
**探底结论**:`get_data_volume` 服务器侧只返 **6** 个池,而网页控制台有 **7+**
(多出「期股联动」「智能选股」)。决定性实测(2026-09-08):
真调一次 `ths_wc('今日涨停')` 返 74 行,**六个池 usage 一个都没动**
⇒ **问财烧的池,配额面板结构上看不见**(结构性边界:服务器侧 `get_data_volume()` 只返六池,不含「智能选股」;真调 `ths_wc('今日涨停')` 不报错、六池 usage 不动)。

🔴 **为什么这不是个学术问题**:`intraday_readings_job` 每 5 分钟调一次
`fetch_capital_flow_snapshot`(走 `ths_wc`)= **每交易日约 72 次**,
而控制台上那个池只有 15,000/周 —— 上一次读到「38/15,000」时,这个负载还不存在。
一盏看不见的灯下面,负载刚刚增加了两个数量级。

⚠️ **不重建那本文件账本**:`quote_quota_guard` 那本实测并发下丢 94% 的写
(read-modify-write + Windows `os.replace`)。本表走 **PG 原子 upsert**
(`ON CONFLICT DO UPDATE SET n = n + 1`),无 read-modify-write ⇒ 结构上不丢写。

Revision ID: 0234
Revises: 0233
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0234"
down_revision = "0233"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1 · 陆股通个股资金流向(B4-4)────────────────────────────
    op.create_table(
        "northbound_stock_flow_daily",
        sa.Column("trade_date", sa.Date, primary_key=True, comment="数据日(源自报)"),
        sa.Column("code", sa.Text, primary_key=True, comment="6 位代码"),
        sa.Column("name", sa.Text, comment="证券简称(源给 · 不凭训练数据)"),
        sa.Column("net_buy_amount", sa.Numeric(20, 4), comment="区间净买入额(元)"),
        sa.Column("net_buy_shares", sa.Numeric(20, 2), comment="区间净买入量(股)"),
        sa.Column("change_pct", sa.Numeric(12, 6), comment="区间涨跌幅(%)"),
        sa.Column("cum_buy_cost", sa.Numeric(20, 6), comment="累计买入成本(元/股)"),
        sa.Column("cum_buy_amount", sa.Numeric(24, 4), comment="累计买入金额(元)"),
        sa.Column("hold_shares", sa.Numeric(20, 2), comment="截止日持股数量(股)"),
        sa.Column("hold_value", sa.Numeric(24, 4), comment="截止日持股市值(元)"),
        sa.Column("hold_pct", sa.Numeric(12, 6), comment="持股占总股本比例(%)"),
        sa.Column("sw_l1", sa.Text, comment="所属行业_申万一级(源给)"),
        sa.Column("citic_l1", sa.Text, comment="所属行业_中信一级(源给)"),
        sa.Column("source_vendor", sa.Text, server_default="ifind", comment="来源"),
        sa.Column("pulled_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        comment="陆股通个股资金流向日频(iFinD p04273 · type=1 · B4-4)",
    )
    op.create_index(
        "ix_nbsf_date_netbuy",
        "northbound_stock_flow_daily",
        ["trade_date", sa.text("net_buy_amount DESC")],
    )
    op.create_index("ix_nbsf_code_date", "northbound_stock_flow_daily", ["code", "trade_date"])

    # ── 2 · 期权逐合约日频(B4-6)────────────────────────────────
    op.create_table(
        "option_contract_daily",
        sa.Column("trade_date", sa.Date, primary_key=True),
        sa.Column("ts_code", sa.Text, primary_key=True, comment="合约码 如 10010971.SH"),
        sa.Column("exchange", sa.Text, comment="SSE / SZSE"),
        sa.Column("underlying_code", sa.Text, comment="标的 6 位码 如 588080(由 opt_code 解)"),
        sa.Column("name", sa.Text, comment="合约简称 如 科创板50沽3月2100"),
        sa.Column("call_put", sa.Text, comment="C=认购 / P=认沽"),
        sa.Column("exercise_price", sa.Numeric(18, 6), comment="行权价"),
        sa.Column("maturity_date", sa.Date, comment="到期日"),
        sa.Column("close", sa.Numeric(18, 6)),
        sa.Column("settle", sa.Numeric(18, 6)),
        sa.Column("pre_settle", sa.Numeric(18, 6)),
        sa.Column("vol", sa.Numeric(20, 2), comment="成交量(张)"),
        sa.Column("amount", sa.Numeric(24, 4), comment="成交额(万元 · tushare 口径)"),
        sa.Column("oi", sa.Numeric(20, 2), comment="持仓量(张)· PCR 的分子分母"),
        sa.Column("delta", sa.Numeric(18, 8)),
        sa.Column("gamma", sa.Numeric(18, 8)),
        sa.Column("theta", sa.Numeric(18, 8)),
        sa.Column("vega", sa.Numeric(18, 8)),
        sa.Column("rho", sa.Numeric(18, 8)),
        sa.Column(
            "iv",
            sa.Numeric(18, 8),
            comment="隐含波动率 · 源 akshare option_risk_indicator_sse · **仅上交所**;"
            "深交所合约为 NULL = 已知覆盖边界,不是缺数据",
        ),
        sa.Column("pulled_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        comment="ETF/股指期权逐合约日频(tushare opt_basic+opt_daily ∪ akshare SSE greeks · B4-6)",
    )
    op.create_index(
        "ix_optday_underlying_date",
        "option_contract_daily",
        ["underlying_code", "trade_date"],
    )
    op.create_index("ix_optday_date", "option_contract_daily", ["trade_date"])

    # ── 3 · 问财调用计数(B4-8 · 看不见的池 · 结构性边界:2026-09-08 真调 `ths_wc('今日涨停')` 返 74 行,
    #        `get_data_volume()` 六池 usage 一个都没动 · 见本文件顶部 §3)──────────────
    op.create_table(
        "ifind_wc_call_daily",
        sa.Column("call_date", sa.Date, primary_key=True, comment="北京交易日"),
        sa.Column("caller", sa.Text, primary_key=True, comment="调用方标识(job/模块名)"),
        sa.Column("n_calls", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "n_rows", sa.BigInteger, nullable=False, server_default="0", comment="累计返回行数"
        ),
        sa.Column("last_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        comment=(
            "问财 ths_wc 调用计数(B4-8)· 它烧的配额池 get_data_volume **看不见**(结构性边界 · 参数 `ths_wc(query)`)"
            "—— 2026-09-08 实测:真调一次返 74 行,六个池 usage 全部不动。"
            "原子 upsert 计数,不走文件账本(那本并发下丢 94% 的写)"
        ),
    )


def downgrade() -> None:
    op.drop_table("ifind_wc_call_daily")
    op.drop_index("ix_optday_date", table_name="option_contract_daily")
    op.drop_index("ix_optday_underlying_date", table_name="option_contract_daily")
    op.drop_table("option_contract_daily")
    op.drop_index("ix_nbsf_code_date", table_name="northbound_stock_flow_daily")
    op.drop_index("ix_nbsf_date_netbuy", table_name="northbound_stock_flow_daily")
    op.drop_table("northbound_stock_flow_daily")
