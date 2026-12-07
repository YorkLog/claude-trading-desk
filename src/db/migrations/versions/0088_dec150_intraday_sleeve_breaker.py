"""DEC-150 · 盘中催化打板分支 Step F:accounts seed 打板 sleeve + risk_circuit_breaker_state account 维度(PB3)

Revision ID: 0088
Revises: 0087
Create Date: 2026-06-24

⚠️ DEC-150 钦定(2026-06-24 · 用户拍板 PB1/PB2/PB3)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-150-intraday-catalyst-dazban-branch-2026-06-24.md + 提案 §9 F

## 为什么(根因)

1. **打板 sleeve 子账户**:打板决策 account_id='intraday_catalyst' · decisions/holdings 有 FK
   fk_decisions_account/fk_holdings_account 指向 accounts(0078)→ 子账户行必须先 seed,否则
   record_decision INSERT 撞 FK 全失败(DEC-132 事故A 同型 · Step A C1/C2 亲核坐实)。
2. **PB3 打板熔断隔离**:risk_circuit_breaker_state(0082)PK=track 全局单行无账户维度 →
   打板 sleeve 连亏会与主仓 t1 熔断【串】(违 PB1「各算各的」)· 且打板会读到主仓 t1 tripped 被误停轨
   (record_decision._advise_t1_circuit_breaker 现 WHERE track='t1' 全局)。用户拍板(略)。

## 改动(本 migration = expand · 配套 funnel writer + record_decision reader 同批原子部署 · 铁律35)

1. accounts seed 'intraday_catalyst'(name + is_system_managed=true · **cash=NULL** → 用户 go-live
   走 record_capital_flow 录 100 万本金激活 capital-aware · 同 DEC-132 main 激活范式)。
2. risk_circuit_breaker_state 加 account_id(NOT NULL default 'main' · 存量回填 main)·
   PK (track) → (track, account_id)。compute 表无 view → 不触铁律33 · 无 FK(同 0082 原设计/model_calibration ·
   compute 表不与 accounts 硬耦合 · 账户增删不阻塞熔断写)。
   - ⚠️ PK 改造对运行中代码非向后兼容(旧 _CB_UPSERT_SQL ON CONFLICT(track)撞新复合 PK)→ 必须与
     funnel_weekly_metrics(per-account writer)+ record_decision._advise_t1_circuit_breaker(per-account reader)
     同批部署 + scheduler/app 重启(铁律35 原子部署单元)。

## 真核现状(动手前 · live PG 2026-06-24)

head=0087 · risk_circuit_breaker_state PK=(track) 单列 · accounts 仅 main。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0088"
down_revision: str | Sequence[str] | None = "0087"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ===== 1 · accounts seed 打板 sleeve(decisions/holdings FK 前置)=====
    op.execute(
        "INSERT INTO accounts (account_id, name, is_system_managed) "
        "VALUES ('intraday_catalyst', '盘中催化打板(100万 sleeve)', true) "
        "ON CONFLICT (account_id) DO NOTHING"
    )

    # ===== 2 · risk_circuit_breaker_state 加 account_id + 复合 PK(PB3 打板熔断隔离)=====
    op.add_column(
        "risk_circuit_breaker_state",
        sa.Column("account_id", sa.Text, nullable=False, server_default=sa.text("'main'")),
    )
    op.execute("UPDATE risk_circuit_breaker_state SET account_id = 'main' WHERE account_id IS NULL")
    op.execute(
        "ALTER TABLE risk_circuit_breaker_state DROP CONSTRAINT IF EXISTS risk_circuit_breaker_state_pkey"
    )
    op.create_primary_key(
        "risk_circuit_breaker_state_pkey",
        "risk_circuit_breaker_state",
        ["track", "account_id"],
    )


def downgrade() -> None:
    # 逆序:复原单列 PK(track)· 删非 main 熔断行 · drop account_id · 删打板 sleeve 种子
    op.execute(
        "ALTER TABLE risk_circuit_breaker_state DROP CONSTRAINT IF EXISTS risk_circuit_breaker_state_pkey"
    )
    # 单列 PK 复原前去重:同 track 多 account 行会阻止单列 PK(回退打板前 · 仅留 main)
    op.execute("DELETE FROM risk_circuit_breaker_state WHERE account_id <> 'main'")
    op.create_primary_key(
        "risk_circuit_breaker_state_pkey", "risk_circuit_breaker_state", ["track"]
    )
    op.drop_column("risk_circuit_breaker_state", "account_id")

    for _tbl in ("nav_eod_snapshot", "holdings_eod_snapshot", "capital_flows"):
        op.execute(f"DELETE FROM {_tbl} WHERE account_id = 'intraday_catalyst'")  # noqa: S608
    # 删打板 sleeve 种子(回退前确认无打板决策/持仓引用 · 有则 FK 阻止 · 诚实失败)
    op.execute("DELETE FROM accounts WHERE account_id = 'intraday_catalyst'")
