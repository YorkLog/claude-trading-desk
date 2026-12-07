"""DEC-132 Phase 1 · capital-aware 地基:accounts 维度 + holdings 复合主键 + decisions.account_id + over_envelope + 清 override 死旗标 + refresh 3 view(铁律33)

Revision ID: 0078
Revises: 0077
Create Date: 2026-06-15

⚠️ DEC-132 钦定(2026-06-15 · 用户拍板 9 决策)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-132-capital-aware-multi-account-ledger-2026-06-15.md

## 为什么(根因 · 2026-06-14 eod_log 事件)

holdings 主键=code 无 account 维度 → 同票跨账户 ON CONFLICT 互相覆盖/复活(某股实证);
record_decision 误把"另一账户持仓"写进单账户 holdings 污染单一真相 + 闸门15 硬拦逼出假值。
Phase 1 = 地基:引入 account 维度隔离多账户 + 决策档案带 account + 为闸门15 advisory 化加 over_envelope 旗标。
(本期 position_size 仍手填比例、NAV 不动、不加 quantity_shares/capital_flows · 留 Phase 2 capital-aware 真值。)

## 改动(本 migration)

1. 新建 accounts 表(account_id PK / name / cash 本金底 nullable[Phase2 填] / is_system_managed / created_at)+ 种子 'main'。
2. holdings 加 account_id(NOT NULL default 'main' · FK accounts)· 主键 code → (account_id, code)。
   (holdings 当前为空 = PK 改造零行迁移风险 · 见 logs/cowork_eod_external_account_purge_2026-06-14.json)
3. decisions 加 account_id(nullable · FK accounts · 历史 stocks 行回填 'main' · 期货/lh 留 NULL)
   + over_envelope(bool default false · 闸门15 既成事实超信封 advisory 旗标)。
4. 清 override_constraint / override_reason 死旗标(全仓 grep 0 闸门/query/skill 读取 · 仅 record_decision 写 + 0006 建)+ drop idx_decisions_override_constraint。
5. 铁律33:decisions 列变更(加 account_id/over_envelope + drop 2 override)→ DROP+CREATE 3 view(view_stocks/futures/lh_decisions)重新展开 *。

## 真核现状(动手前)

- alembic head = 0077 · holdings 当前 active 0 行(已 purge)· decisions 有历史行(stocks 回填 main)
- 3 view = SELECT * FROM decisions WHERE domain = X(0074/0022 模板)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0078"
down_revision: str | Sequence[str] | None = "0077"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _drop_decisions_views() -> None:
    """铁律33 · 先 DROP 3 view(SELECT * 依赖 decisions 列 · 改列前必须先拆)."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")


def _create_decisions_views() -> None:
    """铁律33 · 列变更后 CREATE 3 view 重新展开 *(照 0074 模板)."""
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def upgrade() -> None:
    # ===== 1 · accounts 元表 + 种子 main =====
    op.create_table(
        "accounts",
        sa.Column("account_id", sa.Text, primary_key=True),  # 'main' / 'broker_b' / ...
        sa.Column("name", sa.Text, nullable=False),
        # cash = 本金底(元)· Phase 1 nullable 不填 · Phase 2 capital-aware 启用(DEC-132)
        sa.Column("cash", sa.Numeric(18, 2), nullable=True),
        # is_system_managed = true 才是系统建议仓(NAV/Kelly/止损/校准只作用于此 · D3/D6)
        sa.Column(
            "is_system_managed",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.execute(
        "INSERT INTO accounts (account_id, name, is_system_managed) "
        "VALUES ('main', '主账户', true) ON CONFLICT (account_id) DO NOTHING"
    )

    # ===== 2 · holdings 加 account_id + 复合主键 =====
    op.add_column(
        "holdings",
        sa.Column(
            "account_id",
            sa.Text,
            nullable=False,
            server_default=sa.text("'main'"),
        ),
    )
    # 存量行回填(holdings 当前为空 · 防御性 UPDATE 仍写)
    op.execute("UPDATE holdings SET account_id = 'main' WHERE account_id IS NULL")
    # 主键 code → (account_id, code)
    op.execute("ALTER TABLE holdings DROP CONSTRAINT IF EXISTS holdings_pkey")
    op.create_primary_key("holdings_pkey", "holdings", ["account_id", "code"])
    op.create_foreign_key(
        "fk_holdings_account",
        "holdings",
        "accounts",
        ["account_id"],
        ["account_id"],
    )

    # ===== 铁律33 · 改 decisions 列前先 DROP 3 view(SELECT * 依赖列)=====
    _drop_decisions_views()

    # ===== 3 · decisions 加 account_id + over_envelope =====
    op.add_column("decisions", sa.Column("account_id", sa.Text, nullable=True))
    # 历史 stocks 决策属主账户;期货/生猪域留 NULL(三轨/账户是 stocks 概念)
    op.execute("UPDATE decisions SET account_id = 'main' WHERE domain = 'stocks'")
    op.create_foreign_key(
        "fk_decisions_account",
        "decisions",
        "accounts",
        ["account_id"],
        ["account_id"],
    )
    op.create_index(
        "idx_decisions_account_id",
        "decisions",
        ["account_id"],
        postgresql_where=sa.text("account_id IS NOT NULL"),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "over_envelope",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    # ===== 4 · 清 override 死旗标(grep 0 读取方 · DEC-132 D-cleanup)=====
    op.drop_index("idx_decisions_override_constraint", table_name="decisions")
    op.drop_column("decisions", "override_reason")
    op.drop_column("decisions", "override_constraint")

    # ===== 5 · 铁律33 · CREATE 3 view(account_id/over_envelope 进 · override 出)=====
    _create_decisions_views()


def downgrade() -> None:
    # 逆序:先 DROP view → 复原 override → drop over_envelope/account_id → 复原 holdings PK → drop accounts
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")

    # 复原 override 死旗标(数据不可逆 · 历史 override 值已丢 · 仅复原列结构)
    op.add_column(
        "decisions",
        sa.Column(
            "override_constraint",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column("decisions", sa.Column("override_reason", sa.Text, nullable=True))
    op.create_index(
        "idx_decisions_override_constraint",
        "decisions",
        ["override_constraint"],
        postgresql_where=sa.text("override_constraint = true"),
    )

    # decisions account_id / over_envelope
    op.drop_column("decisions", "over_envelope")
    op.drop_index("idx_decisions_account_id", table_name="decisions")
    op.drop_constraint("fk_decisions_account", "decisions", type_="foreignkey")
    op.drop_column("decisions", "account_id")

    # holdings PK 复原 (account_id, code) → (code)
    op.drop_constraint("fk_holdings_account", "holdings", type_="foreignkey")
    op.execute("ALTER TABLE holdings DROP CONSTRAINT IF EXISTS holdings_pkey")
    op.execute("DELETE FROM holdings WHERE account_id <> 'main'")
    op.create_primary_key("holdings_pkey", "holdings", ["code"])
    op.drop_column("holdings", "account_id")

    # accounts 表
    op.drop_table("accounts")

    # 重建 3 view(回到 0077 列集)
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
