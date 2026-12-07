"""DEC-158 Batch E · decisions 加 voided_at/void_reason(冲正标记)+ 刷 3 view(铁律33)

Revision ID: 0092
Revises: 0091
Create Date: 2026-07-04

⚠️ DEC-158 钦定(2026-07-04 · 用户拍板)· 重大变更需用户当场拍板
详见 docs/proposals/DEC-158-PLAN-execution-chain-overhaul-2026-07-04.md §4 Batch E(E1)

## 为什么(根因 · 审计 §1)

三账本(decisions/cash_ledger/capital_flows)零 update/void 工具:写错即永久(错价/错量/
方向填反近不可逆 · 6-14 事故只能手工脚本救)。E1 `void_execution` 冲正工具需要 decisions
可标记 voided(不删行 · 台账诚实 · 冲正后读方过滤)。

## 改动(expand-only · 铁律 35 两段式第一段 · 照 0086/0081 模板)

1. decisions 加 voided_at TIMESTAMPTZ NULL + void_reason TEXT NULL(仅 void_execution UPDATE 写)。
2. **铁律 33:DROP+CREATE 3 view**(view_stocks/futures/lh_decisions · SELECT * 展开)。
3. `_DECISIONS_INSERT_COLUMNS` 核对结论:**无需同步**(两新列不进 INSERT · 只走 UPDATE ·
   parity 自检只核 INSERT 列存在于 DB[superset 安全]· 施工单预期项检查后如实登记)。

## 真核现状(动手前 · 2026-07-04)

双库 head=0091 · decisions 无 voided_at/void_reason · 3 view 为 0086 版(SELECT * 展开)。
本 migration = 本系统事故高发型(动 decisions+3 view)· 单独窗 apply · parity 测试守护。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0092"
down_revision: str | Sequence[str] | None = "0091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _recreate_views() -> None:
    """DROP + CREATE 3 view 重新展开 *(照抄 0086/0081 模板 · 铁律33)."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def upgrade() -> None:
    """ADD 2 列(nullable · 无 CHECK 无 index[voided 行极少 · 全扫可承])· refresh 3 view."""
    op.add_column("decisions", sa.Column("voided_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.add_column("decisions", sa.Column("void_reason", sa.Text, nullable=True))
    _recreate_views()


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view · drop 2 列 · 重建 view(可逆 · 铁律35)."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.drop_column("decisions", "void_reason")
    op.drop_column("decisions", "voided_at")
    _recreate_views()
