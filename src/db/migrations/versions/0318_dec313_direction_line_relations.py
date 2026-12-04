"""0318 · expand:`active_directions` 加「研究面 × 市场线关系」与两格判断日期 · `direction_stage_daily` 同步三列(DEC-313 · 2026-10-29)

## 病

方向一级在答「主力周期段」(票级概念):10-28 夜研判场给人形机器人方向写「拉升早段」,而它所在的市场线 #492 已是第 9 天分歧;
方向标签没有判断日期,`updated_at` 任何一次写都刷新 ⇒ 6 个停放方向的「派发」停在 09-23 / 09-25 还在挡观察腿。

## 列(`active_directions`)

- `line_relations` jsonb 默认 `[]`:[{cluster_id?, line_name?, relation ∈ lead / resonate / follow / detached / independent / no_line,
  basis[≥1 条日尺度读数], note?}] —— 方向答它和市场线的关系,跨多条线多行(写口 `record_active_direction(line_relations=…)`)
- `relations_as_of` date:关系的判断日期(写口自动 = 数据日)
- `lifecycle_as_of` date:研究生命周期的判断日期(写 `lifecycle_stage` 时写口自动记)

## 列(`direction_stage_daily` · 逐日快照 · 单向门)

- `line_relations` jsonb / `relations_as_of` date:快照当日的关系与它的判断日期(原样抄 `active_directions`)
- `stage_fresh` boolean:快照当日的 `lifecycle_stage` 是否 3 个交易日内重判过 —— D8「ebb_tail 连续 10 交易日」
  只数新鲜的日子,过期的日子不计也不断(过期标签不参与任何规则);NULL = 0318 之前的旧行,照旧计

`cycle_phase` / `cycle_phase_basis` / `game_q` 三列**保留不删**(expand-only · 铁律 35):写口停收、读方停读,历史值留档;
快照表的 `cycle_phase` 同样停写。两张表上都无视图(现查 @10-29 · 铁律 33 不涉)。

Revision ID: 0318
Revises: 0317
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0318"
down_revision: str | Sequence[str] | None = "0317"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "active_directions"
_SNAP = "direction_stage_daily"


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column(
            "line_relations",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment="DEC-313 · 研究面 × 市场线关系 [{cluster_id?, line_name?, relation, basis[], note?}] · 跨多线多行",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "relations_as_of",
            sa.Date(),
            nullable=True,
            comment="DEC-313 · 关系的判断日期(数据日)· 3 个交易日未重判 ⇒ 过期",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "lifecycle_as_of",
            sa.Date(),
            nullable=True,
            comment="DEC-313 · lifecycle_stage 的判断日期(数据日)· 3 个交易日未重判 ⇒ 过期",
        ),
    )
    op.add_column(
        _SNAP,
        sa.Column(
            "line_relations",
            postgresql.JSONB(),
            nullable=True,
            comment="DEC-313 · 快照当日的研究面 × 市场线关系(原样抄 active_directions)",
        ),
    )
    op.add_column(
        _SNAP,
        sa.Column("relations_as_of", sa.Date(), nullable=True, comment="DEC-313 · 关系的判断日期"),
    )
    op.add_column(
        _SNAP,
        sa.Column(
            "stage_fresh",
            sa.Boolean(),
            nullable=True,
            comment="DEC-313 · 当日 lifecycle_stage 是否 3 个交易日内重判过 · D8 只数新鲜日 · NULL = 0318 前旧行",
        ),
    )


def downgrade() -> None:
    op.drop_column(_SNAP, "stage_fresh")
    op.drop_column(_SNAP, "relations_as_of")
    op.drop_column(_SNAP, "line_relations")
    op.drop_column(_TABLE, "lifecycle_as_of")
    op.drop_column(_TABLE, "relations_as_of")
    op.drop_column(_TABLE, "line_relations")
