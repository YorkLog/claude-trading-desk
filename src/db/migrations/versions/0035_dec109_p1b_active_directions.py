"""DEC-109 Phase 1b · active_directions 持久表(漏斗1 写 · 日漏斗读多行)(2026-06-02 ship)

Revision ID: 0035
Revises: 0034
Create Date: 2026-06-02

⚠️ DEC-109 Phase 1b 钦定(2026-06-02)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-109-*.md

## 为什么新建独立表

active_directions = 漏斗1(慢·周末)与漏斗2(快·日)之间的桥:
漏斗1 吃透活跃主线链 → 把"当前在哪些主线里猎 + 每条的逻辑/估值锚/时间止损/共识差"写进来 →
漏斗2 **只在 active 方向内**筛股 + 早期信号排序。"吃透产业链·发现早期机会"北极星的落地载体。

镜像 regime_context(DEC-091 · 独立表 · 无 view)范式。差异:regime_context cron 写,
active_directions **LLM 写**(weekly_review 漏斗1 · Phase 2 接线)+ 日漏斗读多行(Phase 3 接线)。

## 铁律 33(view-table parity)不适用

active_directions 是**新表** · 无任何 view 引用(grep 仅本 migration 命中)· 故无需配套 refresh view。

## Schema(direction_key PK · upsert 幂等 · 周度重研究安全)

核心 NOT NULL:direction_key / direction_name / status / thesis
策略字段:weight(权重)/ valuation_anchor(估值锚 JSONB)/ time_stop_date(时间止损)/
          consensus_gap(共识差)/ key_stocks(链上关键标的 JSONB)
元数据:source_task / reasons JSONB / created_at / updated_at / retired_at

双层对齐:status CHECK ↔ src/db/active_directions.py STATUS_VALUES(test 守护)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "active_directions",
        sa.Column(
            "direction_key",
            sa.Text,
            primary_key=True,
            comment="LLM 给的稳定 slug(upsert 键 · 如 ai_compute_chain)· 周度重研究幂等更新",
        ),
        sa.Column(
            "direction_name",
            sa.Text,
            nullable=False,
            comment="显示名(如 AI算力产业链)",
        ),
        sa.Column(
            "status",
            sa.Text,
            nullable=False,
            server_default="active",
            comment="active=漏斗2 在内选股 / retired=逻辑证伪或时间止损到期退役",
        ),
        sa.Column(
            "thesis",
            sa.Text,
            nullable=False,
            comment="逻辑:产业驱动论点(龙头催化/盈利上修确认驱动)",
        ),
        # ── 策略字段(nullable)──
        sa.Column(
            "weight",
            sa.Numeric,
            nullable=True,
            comment="权重 0-1 · 该方向目标优先级/组合权重(漏斗2 排序用)",
        ),
        sa.Column(
            "valuation_anchor",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="估值锚 {expected_profit, fair_value, target_price, exit_price, basis}"
            "(预期利润→合理估值→目标价→离场价 · 动态估值尺子退出纪律)",
        ),
        sa.Column(
            "time_stop_date",
            sa.Date,
            nullable=True,
            comment="时间止损:到期无催化 → 退役(双闸兜底)",
        ),
        sa.Column(
            "consensus_gap",
            sa.Text,
            nullable=True,
            comment="共识差:我们 vs 市场共识(edge 来源)",
        ),
        sa.Column(
            "key_stocks",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="链上关键标的/节点 [{code,name,link_role}](漏斗2 方向→个股映射 · 完整链图留 1d)",
        ),
        # ── 元数据 ──
        sa.Column(
            "source_task",
            sa.Text,
            nullable=True,
            comment="写入方(weekly_review 等)",
        ),
        sa.Column(
            "reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="证据包/citations list(LLM 直接消费)",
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
        sa.Column(
            "retired_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
            comment="退役时间(status=retired 时写)",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'retired')",
            name="ck_active_directions_status",
        ),
        comment=(
            "DEC-109 Phase 1b · 活跃主线方向(漏斗1 写 · 日漏斗读多行)· "
            "逻辑/权重/估值锚/时间止损/共识差 · 漏斗2 只在 active 方向内选股"
        ),
    )
    # 日漏斗高频 query active 方向 · 部分索引
    op.create_index(
        "idx_active_directions_status",
        "active_directions",
        ["status"],
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("idx_active_directions_status", table_name="active_directions")
    op.drop_table("active_directions")
