"""DEC-163 批 5 · 影子净值(shadow_positions 状态机表 + accounts 影子账户种子)(2026-07-12)

Revision ID: 0098
Revises: 0097
Create Date: 2026-07-12

⚠️ DEC-163 钦定(2026-07-12 · 批 5 对账与复核)· KPI ③(略)仪表底座:
   影子组合 = 机械跟随 r4_final 下注单的反事实组合(buy 当日开盘价入 · conditional_buy 跟
   trigger_ledger fired 入 · 止损/任务卖出/t1 T+3 机械退出 · 全程 0 人为 override)→
   每日 EOD 算 NAV 落 nav_eod_snapshot(account_id='shadow_r4')· 与 main 实际曲线差 =
   override 成本可视化 · 喂 weekly_review 驾驶舱表②。
   详 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §5 批 5 + §7 KPI ③

## 两件事
1. accounts 种子 'shadow_r4'(**is_system_managed=FALSE** · 关键:不进
   list_system_managed_account_ids → NAV/止损/holdings 快照/intel_jobs 现有扫描全部
   天然跳过 · 仅满足 nav_eod_snapshot FK 并让 query_nav_eod_snapshot(account_id='shadow_r4')
   一个工具读两条曲线)· 不落 holdings 表(影子持仓独立于真实账本)。
2. shadow_positions 影子持仓状态机表(pending/open/closed/cancelled · 见列注)。

## 派生表说明
   shadow_positions + nav_eod_snapshot 影子行均可从 decisions × trigger_ledger ×
   daily_quotes 自 SHADOW_START_DATE 全量 replay 重算(src/fetch/shadow_nav.py 的
   catch-up 循环即重算器)→ 不进 recovery_drill KEY_TABLES(非不可恢复数据)。
   口径注:replay 读 voided_at IS NULL 是"现在时态",极端情况下(下注单事后 void)与
   当时轨迹有微小漂移 · 审计仪表可接受 · 详 shadow_nav.py 模块 docstring。

## 铁律 33 不适用:新表 · 0 view 依赖。铁律 35:纯 expand(accounts 只 INSERT 种子行)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0098"
down_revision = "0097"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1 · 影子账户种子(is_system_managed=FALSE · 不被任何 per-account 生产逻辑扫描)
    op.execute(
        "INSERT INTO accounts (account_id, name, is_system_managed) "
        "VALUES ('shadow_r4', '影子组合(机械跟随 r4_final 下注单 · DEC-163 KPI③)', FALSE) "
        "ON CONFLICT (account_id) DO NOTHING"
    )

    # 2 · 影子持仓状态机表
    op.create_table(
        "shadow_positions",
        sa.Column("position_id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("code", sa.Text, nullable=False, comment="6 位股票代码"),
        sa.Column(
            "source_decision_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="跟随的 r4_final 下注单 decision_id(权重更新时刷成最新一张)",
        ),
        sa.Column(
            "holding_horizon", sa.Text, nullable=True, comment="core/swing/t1(t1 走 T+3 强制处置)"
        ),
        sa.Column(
            "entry_mode",
            sa.Text,
            nullable=False,
            comment="direct=buy 当日开盘入 / triggered=conditional_buy 跟 trigger fired 入",
        ),
        sa.Column(
            "status",
            sa.Text,
            nullable=False,
            server_default="pending",
            comment="pending 等入场 / open 持有中 / closed 已退出 / cancelled 未成行",
        ),
        sa.Column(
            "target_weight",
            sa.Numeric,
            nullable=False,
            comment="下注单 target_position_pct 机械照抄(0-1 小数 · 0.15=15% · 沿 decisions 口径 · 新下注单同 code 覆盖)",
        ),
        sa.Column(
            "current_weight",
            sa.Numeric,
            nullable=True,
            comment="buy-and-hold 漂移后当前权重(0-1 小数 · open 时=target 起步 · 每日 EOD 按收益漂移 · reduce 按比例砍)",
        ),
        sa.Column(
            "stop_price",
            sa.Numeric,
            nullable=True,
            comment="入场初始止损(下注单 stop_loss_trigger)",
        ),
        sa.Column("bet_date", sa.Date, nullable=False, comment="下注单北京交易日"),
        sa.Column("entry_date", sa.Date, nullable=True),
        sa.Column("entry_price", sa.Numeric, nullable=True),
        sa.Column("exit_date", sa.Date, nullable=True),
        sa.Column("exit_price", sa.Numeric, nullable=True),
        sa.Column(
            "exit_reason",
            sa.Text,
            nullable=True,
            comment="stop_loss / task_sell / task_reduce_to_zero / t1_t3_forced / no_quote_5d / trigger_dead",
        ),
        sa.Column(
            "degraded_flags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment="诚实降级标记数组(fired_price_null / entry_open_missing 等)",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','open','closed','cancelled')", name="ck_shadow_positions_status"
        ),
        sa.CheckConstraint(
            "entry_mode IN ('direct','triggered')", name="ck_shadow_positions_entry_mode"
        ),
    )
    # 同 code 同时最多一个活跃仓(pending/open)· 新下注单走更新而非重复开仓
    op.create_index(
        "ux_shadow_positions_active_code",
        "shadow_positions",
        ["code"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','open')"),
    )
    op.create_index("ix_shadow_positions_status", "shadow_positions", ["status"])


def downgrade() -> None:
    op.drop_table("shadow_positions")
    op.execute("DELETE FROM nav_eod_snapshot WHERE account_id = 'shadow_r4'")
    op.execute("DELETE FROM accounts WHERE account_id = 'shadow_r4'")
