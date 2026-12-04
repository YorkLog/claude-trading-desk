"""0264 · expand:W1 估值本地复算对账后补两列(拍板 1 · DEC-241 · 2026-09-25 夜)

## 为什么(0263 首轮对账 · 56 个 iFinD 日 · 31 万行)

| 列 | 首轮一致率 | 病根(抽样反推 · 五个样本逐个吻合) |
|---|---|---|
| pb | 89.5% | iFinD 的 PB 分母是**普通股股东权益** = 归母权益 − 其他权益工具(永续债 / 优先股):601066 12.57e10 − 3.82e10 = 8.76e10 = iFinD 反推值 |
| dv_ttm | 73.3% | iFinD 按**报告期**滚四期(最新可用期往前 12 个月的分红方案)且**宣告即计入**,不是按除权日滚 12 个月 |

⇒ ① `financial_statements.other_equity_instruments`(万元 · tushare `balancesheet_vip.oth_eqt_tools` · yaml 同批加映射);
   ② `valuation_pit_fundamentals.period_end`(报告期末日 · 分红窗口的锚)+ `other_equity_instruments_wan`(留痕)。
`equity_wan` 自本迁移起 = 普通股股东权益(归母权益 − 其他权益工具)。

expand-only(铁律 35):三列全 NULL 可加;downgrade 收回。

Revision ID: 0264
Revises: 0263
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0264"
down_revision: str | Sequence[str] | None = "0263"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "financial_statements",
        sa.Column(
            "other_equity_instruments",
            sa.Numeric(20, 2),
            nullable=True,
            comment="其他权益工具(永续债 + 优先股 · 万元 · tushare balancesheet_vip.oth_eqt_tools)· PB 分母 = 归母权益 − 本列",
        ),
    )
    op.add_column(
        "valuation_pit_fundamentals",
        sa.Column(
            "period_end",
            sa.Date(),
            nullable=True,
            comment="报告期末日 · 分红 TTM 窗口的锚(iFinD 口径)",
        ),
    )
    op.add_column(
        "valuation_pit_fundamentals",
        sa.Column("other_equity_instruments_wan", sa.Numeric(20, 2), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN valuation_pit_fundamentals.equity_wan IS "
        "'普通股股东权益(万元)= 归母权益 − 其他权益工具(0264 起 · iFinD PB 分母口径)'"
    )


def downgrade() -> None:
    op.drop_column("valuation_pit_fundamentals", "other_equity_instruments_wan")
    op.drop_column("valuation_pit_fundamentals", "period_end")
    op.drop_column("financial_statements", "other_equity_instruments")
