"""撤掉 `northbound_stock_flow_daily` —— 数据在 2024-08-19 停止存在(B4-4 真调裁定 · 2026-09-08)

## 建了又撤,是因为真调把台账的前提推翻了

主计划 B4-4 写的是「陆股通个股流向 `p04273` **配了没接**」——
读起来像「有数据、只差接线」。真调之后结论相反:**那份数据已经不存在了。**

## 证据链(三要素 · B2-4 纪律)

**真调日期**:2026-09-08
**确切参数**:`reportname=p04273` · `functionpara={type:1, sdate:<D>, edate:<D>, lx:0}` ·
`outputpara=p04273_f001:Y..f013:Y`
**返回**:`errorcode=0`、**3,338 行、字段齐全、无任何错误** —— 这正是它危险的地方。

三步把它钉死:

1. **它无视日期**:`20240701` / `20250301` / `20260601` / `20260905` / `20260908`,
   甚至 `sdate=edate=''`(空),`600900.SH` 返回的净买入额与持股数**逐位相同**
   (`660134783.0000` / `1938295759`)。
2. **它隐含的价格不是今天的**:`持股市值 ÷ 持股数量` = 29.62 元,而 600900 当日收盘 27.87。
3. **它隐含的价格精确等于 2024-08-16 收盘**:六只票交叉核,五只**分毫不差** ——
   600900 **N** / 002463 **N** / 300502 **N** / 601318 **N** / 688008 **N**。

**第二个厂商独立复现**:`ak.stock_hsgt_individual_em(symbol='600900')` 返 1,695 行,
区间 **2017-03-16 → 2024-08-16**,末行 `当日收盘价=29.62 · 持股数量=1,938,295,759` ——
**与 iFinD 那一行逐位相同**。

⇒ 两个独立厂商同日断供、同值 ⇒ **不是厂商问题,是交易所 2024-08-19 停止披露北向个股持股**。
「陆股通个股资金流向」这个能力,对 2024-08-16 之后的任何一天**都不存在**。

## 为什么撤表而不是留空表

留一张空表 = 主计划 §3 D5 点名的那个病(「6 张 iFinD 镜像表 0 行」);
留一张**装着 2024-08-16 快照而列名叫 `trade_date=今天`** 的表,比空表更坏 ——
它会让「外资持仓 4.49%」这种读数在卡面上看起来完全正常,而它是两年前的数。
**这是本轮全域在治的机器①的最恶形态:数据齐全、不报错、且是错的。**

## 还活着的是什么(别把这条裁定读成「北向全没了」)

* **市场级**北向日频总量仍在披露(`southbound_flow_daily` 同族路径)· 未受影响
* **个股级**只剩季度披露(前十大股东里的香港中央结算)· 走 `top10_floatholders_periodic`

Revision ID: 0235
Revises: 0234
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0235"
down_revision = "0234"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_nbsf_code_date", table_name="northbound_stock_flow_daily")
    op.drop_index("ix_nbsf_date_netbuy", table_name="northbound_stock_flow_daily")
    op.drop_table("northbound_stock_flow_daily")


def downgrade() -> None:
    # 严格逆操作(防回归铁律 11)· 但**别真去用它** —— 见本文件 docstring:
    # 这张表能装的只有一份 2024-08-16 的冻结快照。
    op.create_table(
        "northbound_stock_flow_daily",
        sa.Column("trade_date", sa.Date, primary_key=True),
        sa.Column("code", sa.Text, primary_key=True),
        sa.Column("name", sa.Text),
        sa.Column("net_buy_amount", sa.Numeric(20, 4)),
        sa.Column("net_buy_shares", sa.Numeric(20, 2)),
        sa.Column("change_pct", sa.Numeric(12, 6)),
        sa.Column("cum_buy_cost", sa.Numeric(20, 6)),
        sa.Column("cum_buy_amount", sa.Numeric(24, 4)),
        sa.Column("hold_shares", sa.Numeric(20, 2)),
        sa.Column("hold_value", sa.Numeric(24, 4)),
        sa.Column("hold_pct", sa.Numeric(12, 6)),
        sa.Column("sw_l1", sa.Text),
        sa.Column("citic_l1", sa.Text),
        sa.Column("source_vendor", sa.Text, server_default="ifind"),
        sa.Column("pulled_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index(
        "ix_nbsf_date_netbuy",
        "northbound_stock_flow_daily",
        ["trade_date", sa.text("net_buy_amount DESC")],
    )
    op.create_index("ix_nbsf_code_date", "northbound_stock_flow_daily", ["code", "trade_date"])
