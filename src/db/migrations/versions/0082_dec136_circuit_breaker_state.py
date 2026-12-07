"""DEC-136 · risk_circuit_breaker_state(t1 熔断 tripped 状态持久化 · 供 record_decision gate 读)

Revision ID: 0082
Revises: 0081
Create Date: 2026-06-16

⚠️ DEC-136 钦定(2026-06-16 · 用户拍板(略))· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-136-track-level-risk-enforce-2026-06-16.md

## 为什么(审计 A4-02 · 全系统审计 2026-06-16)

DEC-128 §18 钦定(略)· funnel_weekly_metrics
(周日 18:00)`compute_track_metrics` 已算 `t1_circuit_breaker.tripped`(连亏≥3)· 但
**只写 logs/funnel_weekly_metrics_*.json · 不进任何 gate**(A4-02 站住:无买入闸)。本表
把 tripped 状态持久化到 DB · 供 record_decision 在下 t1 买入类决策时读作 advisory(拆两层:
既成事实/真持仓不拦只告警 · 账本记事实)。

## 为什么无 account_id(诚实设计 · 防"半截子接线")

funnel_weekly_metrics 从**全部** stocks 决策(domain='stocks' · 近 7 天)全局算 t1 连亏 ·
**不按账户拆**。本表 PK=track(全局轨级信号)· 不加 account_id —— 加了就是写不进真值的
afterthought 列(审计批评的 write-only zombie / 错轴抽象病根)。单组合模型(DEC-132 §19:
系统建议仓走 main)下全局 = main 轨级信号。未来若 funnel 真分账算,再走新 migration 加列。

## 铁律33

新表 · **无任何关联 view**(2026-06-16 PG 真核 pg_views 0 引用)· 不触发 view refresh。

## 铁律35(expand/contract + expand-first)

纯 additive expand(CREATE TABLE)· 无 contract(不 drop/改任何运行中代码在写的列)· 旧代码
无视本表 · 新代码(funnel writer + record_decision advisory reader)优雅处理空表/缺行
(读不到行 = 无熔断 advisory)→ expand-first 部署天然满足(migration 先上 · 代码后上)。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0082"
down_revision: str | Sequence[str] | None = "0081"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "risk_circuit_breaker_state",
        sa.Column("track", sa.Text, primary_key=True),  # 't1'(future: swing/core)
        sa.Column("tripped", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("consecutive_losses", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("threshold", sa.Integer, nullable=False, server_default=sa.text("3")),
        # 周亏 % · 分轨净值接线后启用(当前 funnel 算不出分轨净值 → 持 NULL · 诚实空)
        sa.Column("weekly_loss_pct", sa.Numeric(6, 2), nullable=True),
        sa.Column("computed_date", sa.Date, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
    )


def downgrade() -> None:
    op.drop_table("risk_circuit_breaker_state")
