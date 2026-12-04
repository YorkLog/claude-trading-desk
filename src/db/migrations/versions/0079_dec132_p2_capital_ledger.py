"""DEC-132 Phase 2(C1)· capital-aware 本金账本地基:holdings.quantity_shares + capital_flows 表

Revision ID: 0079
Revises: 0078
Create Date: 2026-06-15

⚠️ DEC-132 钦定(2026-06-15 ·用户拍板 9 决策 · D1/D5)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-132-capital-aware-multi-account-ledger-2026-06-15.md §4.1/§4.2/§6

## 为什么(capital-aware 本金账本 · D1+D5)

Phase 1 只引入 account 维度;Phase 2 让系统**如实记录本金/股数**:
- holdings.quantity_shares = 真实持股数(0078 起 accounts.cash 已加 · 本批补股数)·
  position_size 升级为「市值 ÷ 账户权益」读时派生真值(代码层 C2 接线 · 本 migration 只加列)。
- capital_flows = 本金存取事件账本(正存入负取出)· 供 NAV 收益剔除(本金流不算盈亏)。

## 本 migration(纯 additive · 零代码耦合 · 安全独立上线)

1. holdings ADD COLUMN quantity_shares NUMERIC(20,4) NULL(现有行 NULL · C2 起新建仓写真股数)。
2. CREATE capital_flows(flow_id 自增 PK / account_id FK accounts / flow_date / amount 正负 / note / created_at)
   + idx(account_id, flow_date)。

## 不在本 migration(留 C2 · 因耦合代码)

- nav_eod_snapshot / holdings_eod_snapshot 复合主键 (account_id, snapshot_date):
  其 writer 用 `ON CONFLICT (snapshot_date)`,PK 改造必须与 NAV 代码改写同批(0080 + holdings_snapshot.py),
  否则运行中 writer 报错。本批保持纯 additive 安全。

## 铁律33

holdings / capital_flows 均无关联 view(3 个 decisions view 与本批无关)· 不触发 view refresh。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0079"
down_revision: str | Sequence[str] | None = "0078"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ===== 1 · holdings.quantity_shares(真实持股数 · C2 派生 position_size 用)=====
    op.add_column(
        "holdings",
        sa.Column("quantity_shares", sa.Numeric(20, 4), nullable=True),
    )

    # ===== 2 · capital_flows 本金存取账本 =====
    op.create_table(
        "capital_flows",
        sa.Column("flow_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Text, nullable=False),
        sa.Column("flow_date", sa.Date, nullable=False),
        # amount: 正=存入本金 / 负=取出 · numeric 元(精度防浮点)
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.account_id"], name="fk_capital_flows_account"
        ),
    )
    op.create_index(
        "idx_capital_flows_account_date",
        "capital_flows",
        ["account_id", "flow_date"],
    )


def downgrade() -> None:
    op.drop_index("idx_capital_flows_account_date", table_name="capital_flows")
    op.drop_table("capital_flows")
    op.drop_column("holdings", "quantity_shares")
