"""DEC-171 批2 ⑤ · shadow_positions 加 epoch 列(影子净值双纪元隔离)

Revision ID: 0110
Revises: 0109
Create Date: 2026-08-02

⚠️ DEC-171 钦定(2026-08-01 · design_E §3.1 + R3 §3.1)· 重大变更需用户当场拍板
- 旧纪元 shadow_r4(跟随 r4_final 下注单 · 2026-07-14 起)切换日封存只读;
- 新纪元 shadow_plan(跟随 daily_council/endgame_plan 下注单 · SHADOW_PLAN_START_DATE=
  上线首日,上线周末 runbook 设值激活)。
- 两纪元 position 行共表隔离靠本列;历史行 default 'shadow_r4' 语义不变。
- nav_eod_snapshot 天然按 account_id 隔离(无需动)。

## 铁律 33:shadow_positions 无挂 view(2026-08-02 pg_views 实查空)。铁律 35:纯 expand。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0110"
down_revision = "0109"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shadow_positions",
        sa.Column(
            "epoch",
            sa.Text,
            nullable=False,
            server_default=sa.text("'shadow_r4'"),
            comment="影子纪元:shadow_r4(旧 · r4_final)/ shadow_plan(v4 · council 预案)",
        ),
    )
    op.create_check_constraint(
        "ck_shadow_positions_epoch",
        "shadow_positions",
        "epoch IN ('shadow_r4','shadow_plan')",
    )
    op.create_index("ix_shadow_positions_epoch_status", "shadow_positions", ["epoch", "status"])


def downgrade() -> None:
    op.drop_index("ix_shadow_positions_epoch_status", table_name="shadow_positions")
    op.drop_constraint("ck_shadow_positions_epoch", "shadow_positions", type_="check")
    op.drop_column("shadow_positions", "epoch")
