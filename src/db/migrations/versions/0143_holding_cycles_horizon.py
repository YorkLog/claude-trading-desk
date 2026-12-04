"""pending_work#137 / DEC-192 §6-4 · holding_cycles 加 holding_horizon(真实赔率分轨)

真病(DEC-192 §6-4 原文):`holding_cycles` 不带 `holding_horizon` —— 轨在 `holdings` 上,
而平仓时那行被清零 ⇒ **现在算的是全账户赔率,而 EV 是分轨用的**。
后果具体:swing 的实测 p*=0.4184 其实混了 core / t1 的周期。

本 migration 只做 expand 一半(铁律 35 expand/contract):加列 + 允许 NULL,
写入端同批透传,历史 26 行由 `scripts/backfill_holding_cycles_horizon.py` 从 `decisions` 回填,
回填不出来的**如实留 NULL**(不猜),读侧按 `track='unknown'` 单列一档。

⚠️ 无 view 依赖(`holding_cycles` 无 view · 铁律 33 不适用 · 已核 pg_views)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0143"
down_revision = "0142"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "holding_cycles",
        sa.Column(
            "holding_horizon",
            sa.Text(),
            nullable=True,
            comment="轨道 core/swing/t1(归档时从 holdings 固化)· NULL=历史行回填不出来,不猜",
        ),
    )
    op.create_index(
        "ix_holding_cycles_horizon",
        "holding_cycles",
        ["holding_horizon"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_holding_cycles_horizon", table_name="holding_cycles")
    op.drop_column("holding_cycles", "holding_horizon")
