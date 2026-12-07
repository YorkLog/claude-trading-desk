"""DEC-157 · 成交驱动 cash 自动记账审计表 cash_ledger(推翻 DEC-132「不在每笔下单自动扣减」)

Revision ID: 0089
Revises: 0088
Create Date: 2026-07-01

⚠️ DEC-157 钦定(2026-07-01 · 用户拍板)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-157-audit-remediation-tz-capital-datasource-2026-07-01.md

## 为什么(根因)

DEC-132 原设计「cash 由本金存取 + EOD 对账维护 · 不在每笔下单自动扣减」→ 靠 eod_log 每天人工问
券商可用资金 set_account_cash。实测(2026-07-01 审计)持仓 current_price 长期 NULL(刷价 job 从未注册)
+ cash 不随成交动 → 占比派生长期退 fallback 意图比例(某股显示 N 实际 ~20%)→ 连日误导减仓。
用户拍板治本:真实成交(actually_executed=True 的买/卖)自动增减 accounts.cash(买-卖+ · 忽略
印花税/佣金小额)· 真本金存取仍走 capital_flows 手动 · set_account_cash 保留为周期性对券商真值 true-up
(吸收累积费用漂移)。

## 改动(本 migration = expand · additive · 配套 accounts helper + record_decision hook 同批部署 · 铁律35)

新建 cash_ledger:成交 cash 增减的幂等审计账本。
- decision_id UNIQUE → 幂等键(同一笔成交重复回报不重复扣 cash · dispatch/record_execution 共用)
- delta 有符号(买 <0 卖 >0 · numeric 元)· reason=action_type · 只记成交不记本金存取(与 capital_flows 分离)
- 无关联 view → 不触铁律33 · account_id FK 指向 accounts(与 capital_flows 同款)

## 真核现状(动手前 · live PG 2026-07-01)

head=0088 · accounts(account_id/name/cash/is_system_managed/created_at)· 无 cash_ledger。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0089"
down_revision: str | Sequence[str] | None = "0088"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cash_ledger",
        sa.Column("ledger_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "account_id",
            sa.Text,
            sa.ForeignKey("accounts.account_id", name="fk_cash_ledger_account"),
            nullable=False,
        ),
        # 幂等键:一笔决策的成交只记一次 cash(重复回报 ON CONFLICT DO NOTHING)
        sa.Column("decision_id", sa.dialects.postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("code", sa.Text, nullable=True),
        # 有符号:买入 <0(减 cash)· 卖出/减仓 >0(加 cash)· 忽略费用
        sa.Column("delta", sa.Numeric(18, 2), nullable=False),
        sa.Column("reason", sa.Text, nullable=True),  # action_type(buy/sell/reduce_30/...)
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
    )
    op.create_unique_constraint("uq_cash_ledger_decision", "cash_ledger", ["decision_id"])
    op.create_index("ix_cash_ledger_account", "cash_ledger", ["account_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_cash_ledger_account", table_name="cash_ledger")
    op.drop_constraint("uq_cash_ledger_decision", "cash_ledger", type_="unique")
    op.drop_table("cash_ledger")
