"""DEC-163 批 2 · holding_thesis 表(持仓论点状态机 · morning 每日只核 kill 条件)

Revision ID: 0095
Revises: 0094
Create Date: 2026-07-12

⚠️ DEC-163 钦定(2026-07-12 · 用户 Q1 拍板裁决权重构)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §5 批 2

## 为什么(主档 §1 病根③ + Q1)

morning_position_review 原「每日 5/6 维重评持仓」= 每天重新开庭裁决(裁决权碎片化 ·
持仓被反复重定价 → reduce_30 方向感知胜率 32% 的怯懦修剪源)。Q1 钦定:morning=
**论点状态机**——持仓论点(thesis)与 kill 条件在 r4_final 下注单一次成庭时定好,
morning 每日仅核对 kill 条件命中与否:命中才出议案(闸门 14 evidence_tag 已有),
无信号 = 维持(默认输出行)。本表 = 状态机的持久化载体。

## 设计

- PK (account_id, code):与 holdings 复合主键对齐(0076)· 一持仓一活论点
- thesis_text:论点一句话(下注单 thesis 落库)
- kill_conditions JSONB:kill 条件清单(结构化数组 [{condition, metric, threshold, note}]
  · LLM 写入 · morning 逐条核对 · 与触发器三套止损语义隔离[执行包 stop_price=入场初始止损
  / position_guard=动态保护 / decisions.stop_loss_trigger=记录字段 · 交接 §2.1])
- status:active(论点有效)/ killed(kill 命中 · 议案已出)/ closed(持仓已平)
- source_decision_id:建立论点的下注单决策 UUID(血缘 · 软引用不 FK[decisions 可 void])
- updated_at / created_at:状态机时间戳

## 改动(expand-only · 铁律 35 · 新表无 view 无既有依赖)

CREATE TABLE holding_thesis + status CHECK + 更新时间索引。
recovery_drill KEY_TABLES 同步加行(附录四.7 · 本批新表)。

## 真核现状(动手前 · 2026-07-12)

双库 head=0094 · 无 holding_thesis 表 · holdings 复合主键 (account_id, code) 已真核。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0095"
down_revision: str | Sequence[str] | None = "0094"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """CREATE holding_thesis(论点状态机 · PK 对齐 holdings 复合主键)."""
    op.create_table(
        "holding_thesis",
        sa.Column("account_id", sa.Text, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("thesis_text", sa.Text, nullable=False),
        sa.Column("kill_conditions", sa.dialects.postgresql.JSONB, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("source_decision_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
        sa.PrimaryKeyConstraint("account_id", "code", name="pk_holding_thesis"),
        sa.CheckConstraint(
            "status IN ('active', 'killed', 'closed')", name="ck_holding_thesis_status"
        ),
    )


def downgrade() -> None:
    """逆操作 · DROP 表(可逆 · 铁律35)."""
    op.drop_table("holding_thesis")
