"""0266 · expand:新表 `cluster_phase_override` —— 研判场市场主线席改写机械 `phase_reading` 的登记账(DEC-239 D4 4.3 · 2026-09-25)

## 病(AUDIT-2026-09-25 §6.1 / §9 ⑤ · DEC-237 ③「代价如实」)

簇级 `phase_reading`(launch / ferment / diverge / climax / ebb · 0-LLM)是 `direction_phase_leg_guard` 机械降腿的判据,
研判场市场主线席六格 ① 允许「不同意机器的读数,写依据」—— 但改写只留在终稿散文里,**没有任何机械面读它**:周会
「簇级段位记分」念不出「改写 n / 改写后 t5」,改写有没有价值从没被量过(与 G12 放量卡同病)。

## 表

一次改写一行:`(trade_date, cluster_id, source_task)` 唯一;`machine_phase`(写入时从主线表抄)· `override_phase`(≠ machine)·
`new_readings`(**≥1 条页上没有的新增读数** · jsonb 文本数组 · 写口拒空)· `basis` 散文。写方 = MCP `record_cluster_phase_override`
(研判场市场主线席);读方 = MCP `query_cluster_phase_overrides`(周会 · 成员 T+1 / T+5 中位现算,不另建回填 job)。
只登记不改判据:改写不影响 leg guard 当夜的机械动作(它读的是 `phase_reading`),记分是为了下一次拍板有数。

expand-only(铁律 35)。

Revision ID: 0266
Revises: 0265
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0266"
down_revision: str | Sequence[str] | None = "0265"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "cluster_phase_override"
_PHASES = "('launch','ferment','diverge','climax','ebb','unknown')"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("cluster_id", sa.BigInteger(), nullable=False),
        sa.Column("cluster_key", sa.Text(), nullable=False),
        sa.Column(
            "machine_phase", sa.Text(), nullable=False, comment="写入时从主线表抄的 phase_reading"
        ),
        sa.Column("override_phase", sa.Text(), nullable=False),
        sa.Column(
            "new_readings",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            comment="改写依据里页上没有的新增读数(文本数组 · ≥1 条)",
        ),
        sa.Column("basis", sa.Text(), nullable=True),
        sa.Column("source_task", sa.Text(), nullable=False, server_default="mainline_review"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint(
            "trade_date", "cluster_id", "source_task", name="uq_cluster_phase_override"
        ),
        sa.CheckConstraint(f"machine_phase IN {_PHASES}", name="ck_cpo_machine_phase"),
        sa.CheckConstraint(f"override_phase IN {_PHASES}", name="ck_cpo_override_phase"),
        sa.CheckConstraint("override_phase <> machine_phase", name="ck_cpo_override_differs"),
        sa.CheckConstraint(
            "jsonb_typeof(new_readings) = 'array' AND jsonb_array_length(new_readings) >= 1",
            name="ck_cpo_new_readings_nonempty",
        ),
    )
    op.create_index("ix_cluster_phase_override_date", _TABLE, ["trade_date"])
    op.execute(
        f"COMMENT ON TABLE {_TABLE} IS "
        "'DEC-239 D4 4.3 · 研判场市场主线席改写机械簇相位的登记账 · 一次改写一行 · 必带 ≥1 条新增读数 · "
        "周会簇级记分读方 query_cluster_phase_overrides 现算成员 T+1 / T+5 中位 · 只登记不改判据'"
    )


def downgrade() -> None:
    op.drop_index("ix_cluster_phase_override_date", table_name=_TABLE)
    op.drop_table(_TABLE)
