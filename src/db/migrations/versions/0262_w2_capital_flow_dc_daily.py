"""0262 · expand:东财口径资金流**独立量**两张表 `capital_flow_dc_daily` / `market_flow_dc_daily`(W2 · 拍板 2 · 2026-09-25)

## 为什么(PLAN-2026-09-25 §2.A W2 · 数据层拍板 2 · 2026-09-24)

基础池断供日(09-17 / 09-23 / 09-24 三次烧穿)`ifind_individual_capital_flow_daily` 整日无行 ⇒ 证据包资金段印「当日未出」、
研判场 `radar_partial` 夜「资金维度全部按缺位处理」⇒ 段位 `unknown` 的主成因之一(AUDIT-2026-09-25 §4.3)。
09-24 对账:iFinD 主力(特大 + 大)vs 东财 `moneyflow_dc` 主力净额 —— 数值相关 **0.973** · 秩相关 0.950 · 符号一致 91.1% ·
|净额| > 5,000 万的 586 码符号一致 99.0% · 量级差约 9%。⇒ **方向与排序可用,阈值不可互换**。

## 定位(DEC-230 原则 1 · 一类一源不动)

**独立量,不是备用链**:自己的表、自己的 `source_vendor='tushare'`、卡面标「东财口径」;不写进 iFinD 表、不 COALESCE、不参与
`sector_state` / 红旗资金腿 / `chip_persona` 的阈值判定(那些读 iFinD 序列 · 不切)。唯一读方 = 证据包资金段(iFinD 当日行缺 / 旧时印东财当日行并标口径)。
列名与 iFinD 表**同名**(主力 = 东财 `net_amount`,东财定义即超大 + 大 · 单位万元 → 元),让读的人一眼对得上;`_pct` = 东财 `*_rate`。
大盘表列名与 `market_capital_flow_daily` 同名(`_yi` 亿),东财大盘是**另一个量**(iFinD 大盘 = 全 A 求和),同名不同口径 —— 两表永不合并。

expand-only(铁律 35):只建表;downgrade drop 两表。写方 = `tushare_supplement.py` yaml `capital_flow_dc_daily` / `market_flow_dc_daily`(17:00 槽)。

Revision ID: 0262
Revises: 0261
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0262"
down_revision: str | Sequence[str] | None = "0261"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_T_STOCK = "capital_flow_dc_daily"
_T_MKT = "market_flow_dc_daily"


def upgrade() -> None:
    op.create_table(
        _T_STOCK,
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("close_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("change_pct", sa.Numeric(8, 3), nullable=True),
        sa.Column(
            "main_net_inflow",
            sa.Numeric(20, 2),
            nullable=True,
            comment="东财主力净额(元 · 东财定义 = 超大 + 大)",
        ),
        sa.Column("main_net_inflow_pct", sa.Numeric(8, 3), nullable=True),
        sa.Column("super_large_net_inflow", sa.Numeric(20, 2), nullable=True),
        sa.Column("super_large_net_inflow_pct", sa.Numeric(8, 3), nullable=True),
        sa.Column("large_net_inflow", sa.Numeric(20, 2), nullable=True),
        sa.Column("large_net_inflow_pct", sa.Numeric(8, 3), nullable=True),
        sa.Column("medium_net_inflow", sa.Numeric(20, 2), nullable=True),
        sa.Column("medium_net_inflow_pct", sa.Numeric(8, 3), nullable=True),
        sa.Column("small_net_inflow", sa.Numeric(20, 2), nullable=True),
        sa.Column("small_net_inflow_pct", sa.Numeric(8, 3), nullable=True),
        sa.Column("source_vendor", sa.Text(), nullable=False, server_default="tushare"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", "code", name="pk_capital_flow_dc_daily"),
    )
    op.execute(
        f"COMMENT ON TABLE {_T_STOCK} IS "
        "'W2 拍板 2 · 东财口径个股资金流独立量(tushare moneyflow_dc · 万元→元)· 与 iFinD 表同名列不同口径 · 阈值不可互换 · "
        "唯一读方 = 证据包资金段(iFinD 当日行缺时印并标东财口径)· 不进 sector_state / 红旗资金腿 / chip_persona'"
    )
    op.create_table(
        _T_MKT,
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("close_sh", sa.Numeric(14, 4), nullable=True),
        sa.Column("pct_change_sh", sa.Numeric(8, 3), nullable=True),
        sa.Column("close_sz", sa.Numeric(14, 4), nullable=True),
        sa.Column("pct_change_sz", sa.Numeric(8, 3), nullable=True),
        sa.Column(
            "net_amount_yi", sa.Numeric(16, 4), nullable=True, comment="东财大盘主力净额(亿)"
        ),
        sa.Column("net_amount_rate", sa.Numeric(8, 3), nullable=True),
        sa.Column("super_large_net_inflow_yi", sa.Numeric(16, 4), nullable=True),
        sa.Column("super_large_net_inflow_rate", sa.Numeric(8, 3), nullable=True),
        sa.Column("large_net_inflow_yi", sa.Numeric(16, 4), nullable=True),
        sa.Column("large_net_inflow_rate", sa.Numeric(8, 3), nullable=True),
        sa.Column("medium_net_inflow_yi", sa.Numeric(16, 4), nullable=True),
        sa.Column("medium_net_inflow_rate", sa.Numeric(8, 3), nullable=True),
        sa.Column("small_net_inflow_yi", sa.Numeric(16, 4), nullable=True),
        sa.Column("small_net_inflow_rate", sa.Numeric(8, 3), nullable=True),
        sa.Column("source_vendor", sa.Text(), nullable=False, server_default="tushare"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", name="pk_market_flow_dc_daily"),
    )
    op.execute(
        f"COMMENT ON TABLE {_T_MKT} IS "
        "'W2 拍板 2 · 东财口径大盘资金流独立量(tushare moneyflow_mkt_dc · 元→亿)· iFinD 大盘 = 全 A 个股求和,是另一个量 · 两表永不合并'"
    )


def downgrade() -> None:
    op.drop_table(_T_MKT)
    op.drop_table(_T_STOCK)
