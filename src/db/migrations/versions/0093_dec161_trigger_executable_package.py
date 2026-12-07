"""DEC-161 B1 · trigger_ledger 加执行包(两级武装 executable/advisory · expand-only)

Revision ID: 0093
Revises: 0092
Create Date: 2026-07-11

⚠️ DEC-161 钦定(2026-07-11 · 用户拍板 1)· 重大变更需用户当场拍板
详见 docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §3 Batch B

## 为什么(根因 · §1.3)

"fired 后回 project 重新分析"是当前钦定设计:66 armed 中 52 是 r1_leader 机器透传周日研究价+
模板文案,武装时**没有沉淀任何盘中可执行分析** → fired 重分析常回到"不建议买入"。改造方向 =
让武装动作真正带上完整执行包(触发价+仓位%+止损+有效窗+机械核对项),fired 即执行(拍板 1)。

## 改动(本 migration = expand-only · 铁律 35 两段式之第一段 · 无 drop)

trigger_ledger 加 6 列:
- tier          'executable'(可执行档 · LLM 决策任务武装 · 带完整执行包)/ 'advisory'(观察档 ·
                r1_leader 机器透传 · fired 只推信息卡)· **存量既有行默认 advisory**(server_default)
- suggested_position_pct  建议仓位 %(分母 = 该账户权益 · 与 DEC-159 qty_pct 同口径 · DEC-132 capital-aware)
- stop_price    止损价(executable 必填)
- valid_window  fired 后指令有效期:'session'(当轮)/ 'today' / 't+1_auction'
- mechanical_checks JSONB · fired 时 0 LLM 机械核对项(量比/资金流/公告/direction_health · B3)
- track         'core' / 'swing' / 't1'(轨道 · 赔率与出口纪律分流)

trigger_ledger 无关联 view(0090 已述)→ 铁律 33 refresh N/A。
contract(旧 JSONB 收口)另立后续小 DEC(铁律 35 · 本案不做)。

## 真核现状(动手前 · live PG 2026-07-11)

head=0092 · trigger_ledger(0090 建 · 16 列)· 无 tier/执行包列。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0093"
down_revision: str | Sequence[str] | None = "0092"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # tier NOT NULL default 'advisory' → 存量行(52 机器透传等)自动落 advisory(B2 语义)
    op.add_column(
        "trigger_ledger",
        sa.Column("tier", sa.Text, nullable=False, server_default=sa.text("'advisory'")),
    )
    op.add_column(
        "trigger_ledger",
        sa.Column("suggested_position_pct", sa.Numeric(6, 3), nullable=True),
    )
    op.add_column(
        "trigger_ledger",
        sa.Column("stop_price", sa.Numeric(18, 4), nullable=True),
    )
    op.add_column("trigger_ledger", sa.Column("valid_window", sa.Text, nullable=True))
    op.add_column(
        "trigger_ledger",
        sa.Column("mechanical_checks", postgresql.JSONB, nullable=True),
    )
    op.add_column("trigger_ledger", sa.Column("track", sa.Text, nullable=True))

    op.create_check_constraint(
        "ck_trigger_ledger_tier", "trigger_ledger", "tier IN ('executable', 'advisory')"
    )
    op.create_check_constraint(
        "ck_trigger_ledger_valid_window",
        "trigger_ledger",
        "valid_window IS NULL OR valid_window IN ('session', 'today', 't+1_auction')",
    )
    op.create_check_constraint(
        "ck_trigger_ledger_track",
        "trigger_ledger",
        "track IS NULL OR track IN ('core', 'swing', 't1')",
    )
    # executable 档查询快路(B3 fired 分流按 tier 取 · B5 executable 陈化 1 天)
    op.create_index("ix_trigger_ledger_tier_status", "trigger_ledger", ["tier", "status"])


def downgrade() -> None:
    op.drop_index("ix_trigger_ledger_tier_status", table_name="trigger_ledger")
    op.drop_constraint("ck_trigger_ledger_track", "trigger_ledger", type_="check")
    op.drop_constraint("ck_trigger_ledger_valid_window", "trigger_ledger", type_="check")
    op.drop_constraint("ck_trigger_ledger_tier", "trigger_ledger", type_="check")
    op.drop_column("trigger_ledger", "track")
    op.drop_column("trigger_ledger", "mechanical_checks")
    op.drop_column("trigger_ledger", "valid_window")
    op.drop_column("trigger_ledger", "stop_price")
    op.drop_column("trigger_ledger", "suggested_position_pct")
    op.drop_column("trigger_ledger", "tier")
