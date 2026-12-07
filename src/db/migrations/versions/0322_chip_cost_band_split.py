"""0322 · `stock_game_state_daily` 加筹码均价带四列(纯 expand · 用户 2026-10-30 拍板(略)· 数据彻查 C1)

## 为什么

原 `strong_cost_band` 把筹码模型(`chip_weight_avg` / `chip_cost50`)和真强手来源(机构席 VWAP · 大宗机构接盘价 · 定增 · 增持 · 回购)
混在一起取中位 ⇒ 现查 @2026-10-29:有 `strong_cost_mid` 的 1,095 只里 637 只(58%)只有筹码来源,而 DEC-303 R2 止损锚与派发签名都读它。

## 改什么

- **新列** `chip_cost_mid` / `chip_cost_lo` / `chip_cost_hi` / `px_vs_chip_cost_pct` = 筹码模型的均价带(模型估算的全体持仓均价,不是强手)。
- **旧列语义收窄**(只改 COMMENT · 列名不动):`strong_cost_mid/lo/hi` / `px_vs_strong_cost_pct` / `strong_cost_sources` 只来自真强手来源,
  没有真来源 = NULL。历史行由 `scripts/backfill_strong_cost_split.py` 回算(本迁移不动数据)。

## 部署(铁律 33 / 35)

无 view 依赖(现查 @2026-10-30 `pg_views` 零条引用此表)。纯 add column:旧代码按 `STOCK_COLS` 显式列名读写,不受影响;
新代码 `STOCK_COLS` 含新列 ⇒ **必须先迁移再重启 scheduler 与桌面应用**。downgrade 只删四列(旧列 COMMENT 还原,数据不回退)。

Revision ID: 0322
Revises: 0321
Create Date: 2026-10-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0322"
down_revision = "0321"
branch_labels = None
depends_on = None

_TABLE = "stock_game_state_daily"

#: 本迁移新增的列(downgrade 按此逆序删 · 测试钉它是 `src.db.game_state.STOCK_COLS` 的子集)
NEW_COLUMNS: tuple[str, ...] = (
    "chip_cost_mid",
    "chip_cost_lo",
    "chip_cost_hi",
    "px_vs_chip_cost_pct",
)


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column(
            "chip_cost_mid",
            sa.Numeric(14, 4),
            nullable=True,
            comment="筹码均价带中枢(元)= 筹码模型 weight_avg / cost_50pct 中位 · 模型估算的全体持仓均价,不是强手",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column("chip_cost_lo", sa.Numeric(14, 4), nullable=True, comment="筹码均价带下沿(元)"),
    )
    op.add_column(
        _TABLE,
        sa.Column("chip_cost_hi", sa.Numeric(14, 4), nullable=True, comment="筹码均价带上沿(元)"),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "px_vs_chip_cost_pct",
            sa.Numeric(10, 4),
            nullable=True,
            comment="现价 ÷ 筹码均价带中枢 − 1(%)· 在筹码均价之上多少,不是在强手成本之上",
        ),
    )
    op.execute(
        f"COMMENT ON COLUMN {_TABLE}.strong_cost_mid IS "
        "'真强手成本带中枢(元)= 大宗机构价 / 机构席 VWAP / 定增 / 增持 / 回购 中位 · 没有真来源 = NULL(用户 2026-10-30 · 筹码拆到 chip_cost_*)'"
    )
    op.execute(
        f"COMMENT ON COLUMN {_TABLE}.strong_cost_sources IS "
        "'真强手来源 {block_inst, lhb_inst_vwap, placement, holder_increase, repurchase} · 2026-10-30 回算前的旧行曾混 chip_weight_avg / chip_cost50'"
    )


def downgrade() -> None:
    for c in reversed(NEW_COLUMNS):
        op.drop_column(_TABLE, c)
    op.execute(
        f"COMMENT ON COLUMN {_TABLE}.strong_cost_mid IS '强手成本带中枢(元)= 各源锚价中位(含筹码)'"
    )
    op.execute(f"COMMENT ON COLUMN {_TABLE}.strong_cost_sources IS '强手成本带各源锚价'")
