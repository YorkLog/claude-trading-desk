"""DEC-132 Phase 2 C2d · nav_eod_snapshot + holdings_eod_snapshot 账户化(account_id + 复合主键)

Revision ID: 0080
Revises: 0079
Create Date: 2026-06-15

⚠️ DEC-132 钦定(2026-06-15 · 用户拍板 D5)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-132-capital-aware-multi-account-ledger-2026-06-15.md §4.2/§6 Phase 2

## 为什么(NAV per-account · D5)

净值/敞口快照原为单账户(PK=snapshot_date)· capital-aware 后系统建议仓与外部/自主仓各有净值曲线 ·
两快照表加 account_id + 复合主键 (account_id, snapshot_date)· writer 按 is_system_managed 账户循环。
**必须与 src/fetch/holdings_snapshot.py writer 同批改**(原 ON CONFLICT (snapshot_date)· 不同步会运行报错)。

NAV 仍走相对净值指数(单位净值法 · 基期 100)· 本金流天然不进收益(指数只乘日收益率 × 权益权重 ·
不碰绝对金额)= capital-flow-aware 由构造保证(DEC-132 §4.1 单位净值 option · 详 holdings_snapshot.py 注)。

## 改动

1. nav_eod_snapshot:加 account_id(NOT NULL default 'main' · FK accounts)· 主键 snapshot_date → (account_id, snapshot_date)· 存量回填 main。
2. holdings_eod_snapshot:同上。

## 铁律33

两表均无关联 view(2026-06-15 PG 真核 pg_views 0 引用)· 不触发 view refresh。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0080"
down_revision: str | Sequence[str] | None = "0079"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("nav_eod_snapshot", "holdings_eod_snapshot")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(
            table,
            sa.Column(
                "account_id",
                sa.Text,
                nullable=False,
                server_default=sa.text("'main'"),
            ),
        )
        # 存量行回填(防御性 · 现仅 main 单账户)
        op.execute(f"UPDATE {table} SET account_id = 'main' WHERE account_id IS NULL")
        # 主键 snapshot_date → (account_id, snapshot_date)
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_pkey")
        op.create_primary_key(f"{table}_pkey", table, ["account_id", "snapshot_date"])
        op.create_foreign_key(
            f"fk_{table}_account",
            table,
            "accounts",
            ["account_id"],
            ["account_id"],
        )


def downgrade() -> None:
    # 逆序:drop FK → 复原 PK (snapshot_date) → drop account_id
    # (复原单账户 PK 要求 snapshot_date 唯一 · 仅 main 单账户态满足 · 同 0078 holdings PK 降级)
    for table in _TABLES:
        op.drop_constraint(f"fk_{table}_account", table, type_="foreignkey")
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {table}_pkey")
        # 对抗审查 F3 · 自我兑现单账户前提:删非 main 账户行(否则同 snapshot_date 多账户行
        # 会令单列 PK 创建报重复键 · 整事务回滚)· 净值快照非交易依据 · 降级删非 main 可接受
        op.execute(f"DELETE FROM {table} WHERE account_id != 'main'")
        op.create_primary_key(f"{table}_pkey", table, ["snapshot_date"])
        op.drop_column(table, "account_id")
