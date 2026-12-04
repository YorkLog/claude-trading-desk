"""DEC-109 Phase 1a · decisions 加 position_role + refresh 3 view(铁律33)(2026-06-02 ship)

Revision ID: 0034
Revises: 0033
Create Date: 2026-06-02

⚠️ DEC-109 Phase 1a 钦定(2026-06-02)· 仓位策略层级(确信梯队)· 漏斗3 三层晋级 + 分层胜率验证
重大变更需用户当场拍板 · 不允许凭感觉删除 · 详见 docs/decisions/DEC-109-*.md

## 为什么加 position_role(找十倍股 · 证伪仪器基础)

position_size 数字推不出"试仓 vs 高确信集中"(同样 5% 仓:大账户=试仓 / 小账户=集中)·
确信梯队是**意图**,必须显式记 → 证伪仪器按层级分层统计胜率,验证「三层晋级纪律」+
「轻仓试仓非强制门」(高确信票直接 concentrate,不被试仓漏斗拦下)到底对不对。
action_type 管"操作"(buy/add/sell...)· position_role 管"确信梯队"· 两者正交不重复。

## 铁律 33 配套(关键 · 历史真崩过 · 见 0022)

decisions 表有 3 个 view(view_stocks_decisions / view_futures_decisions / view_lh_decisions
= `SELECT * FROM decisions WHERE domain='X'`)· PG `CREATE VIEW ... SELECT *` 在 CREATE 时把 *
**展开成显式列表存储** · 后续 `ALTER TABLE ADD COLUMN` 不传播到 view → 必须**同 migration
DROP+CREATE 3 view** 重新展开 *(照抄 0022 治本模板),否则 query_decisions(domain=...) 路由到
view 时 `position_role` UndefinedColumn(2026-05-22 R4 Round 1 真崩过 task_id 同款)。
CI `tests/integration/test_decisions_view_table_parity.py` 守护 view 列 == table 列。

## 字段语义(NULL 向后兼容老 416 行)

position_role:仓位策略层级(确信梯队 · 跟 action_type 正交)
- observe · 观察(零/极小仓只跟踪)
- trial · 试仓(轻仓可错 1-3%)
- add · 加仓(验证后加)
- concentrate · 集中(重仓高确信 · 含非强制门直接重仓)
- exit · 退出(双闸砍仓 / 清仓)

双层对齐:本 DB CHECK ↔ record_decision.PositionRoleLiteral · 守护 test_position_role_alignment
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision: str = "0034"
down_revision: str | Sequence[str] | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# DEC-109 Phase 1a 钦定 5 档 · 跟 record_decision.PositionRoleLiteral 一致
_VALID_POSITION_ROLES = ("observe", "trial", "add", "concentrate", "exit")


def upgrade() -> None:
    """ADD COLUMN position_role + CHECK + index · 然后 DROP+CREATE 3 view(铁律33)."""
    # 1 · ADD COLUMN position_role TEXT NULL · CHECK 5 档值(NULL 允许 backwards compat)
    op.add_column(
        "decisions",
        sa.Column("position_role", sa.Text, nullable=True),
    )
    op.create_check_constraint(
        "ck_decisions_position_role",
        "decisions",
        f"position_role IS NULL OR position_role IN {_VALID_POSITION_ROLES}",
    )
    op.create_index(
        "idx_decisions_position_role",
        "decisions",
        ["position_role"],
        postgresql_where=sa.text("position_role IS NOT NULL"),
    )

    # 2 · 铁律33 · DROP + CREATE 3 view 重新展开 *(照抄 0022 模板 · 自动 include position_role)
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


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view(否则 drop_column 被 view 依赖阻塞)· drop column · 重建 view."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")

    op.drop_index("idx_decisions_position_role", table_name="decisions")
    op.drop_constraint("ck_decisions_position_role", "decisions", type_="check")
    op.drop_column("decisions", "position_role")

    # 重建 3 view(回到 0022 的 75 列状态 · SELECT * 自动展开当前列)
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
