"""0223 · DEC-218 阶段 2 步 9b expand:`evidence_pack_manifest.input_coverage` · `direction_stage_daily.tier` / `cycle_phase`

Revision ID: 0223
Revises: 0222
Create Date: 2026-09-04

## 治什么(DEC-218 D8 / D10 · 2026-09-04)

- **D10 输入覆盖表**:`evidence_pack_manifest.input_coverage`(JSONB · 可空)—— 每晚证据包 build 时按输入类
  (`evidence_pack._PER_CODE_SINGLE` / `_PER_CODE_MULTI` 的键)统计「对候选面与 key_stocks 的覆盖率 / 最新日期 /
  缺失票」,渲染进包头(研判场与庭终稿首屏必须引用它)并进 18:20 日报。此前 manifest 只有 `degraded_n`
  一个数,而**没有任何读方因它改变行为**(ISSUE-0902B「假闸」)—— 覆盖表把「缺的是哪类数据、影响哪几只」
  摆到桌上,是那条假闸的机器面替代。
- **D8 方向两层快照**:`direction_stage_daily.tier`(`main` / `watch`)与 `cycle_phase`(D0 方向级周期段)——
  16:10 `direction_snapshot` 逐日落,周会「方向预判记分卡」与「按段」记分尺(M3 / M6)按快照日起算,
  不能靠 `active_directions` 当前值倒推(那是可覆盖的活值,不是 point-in-time)。
  ⚠️ 两列**只由 0-LLM `direction_snapshot`(scheduler)写**;`upsert_active_direction` 里那条 LLM 路径的
  `direction_stage_daily` INSERT **刻意不碰它们**(MCP 每会话拉起 = 改盘即生效,生产库未 apply 本迁移前
  就会 UndefinedColumn —— 事故 A 顺序,铁律 35)。

## 铁律 35:纯 expand,不 drop 任何列,全部可空无默认值,旧代码零感知。
## 铁律 33:两张表都不带 `SELECT *` 视图(现查 `pg_views` 无引用)⇒ 不需要 refresh view。

## 真测验证

```sql
SELECT column_name FROM information_schema.columns
 WHERE table_name='evidence_pack_manifest' AND column_name='input_coverage';
SELECT column_name FROM information_schema.columns
 WHERE table_name='direction_stage_daily' AND column_name IN ('tier','cycle_phase');
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0223"
down_revision = "0222"
branch_labels = None
depends_on = None

_CYCLE_PHASES = "('accumulate', 'early_markup', 'distribute', 'unknown')"
_TIERS = "('main', 'watch')"


def upgrade() -> None:
    op.add_column(
        "evidence_pack_manifest",
        sa.Column(
            "input_coverage",
            JSONB,
            nullable=True,
            comment=(
                "DEC-218 D10 输入覆盖表 · {inputs: {key: {present_n, total_n, ks_present_n, ks_total_n, "
                "latest_date, missing_ks[]}}, degraded_n, total, over_gate} · 渲染进包头 + 18:20 日报"
            ),
        ),
    )
    op.add_column(
        "direction_stage_daily",
        sa.Column(
            "tier",
            sa.Text,
            nullable=True,
            comment="DEC-218 D8 · 快照日的方向层级 main / watch(0-LLM direction_snapshot 写)",
        ),
    )
    op.create_check_constraint(
        "ck_direction_stage_daily_tier",
        "direction_stage_daily",
        f"tier IS NULL OR tier IN {_TIERS}",
    )
    op.add_column(
        "direction_stage_daily",
        sa.Column(
            "cycle_phase",
            sa.Text,
            nullable=True,
            comment="DEC-218 D0 · 快照日的方向级主力周期段(记分卡「按段」尺子按快照日起算)",
        ),
    )
    op.create_check_constraint(
        "ck_direction_stage_daily_cycle_phase",
        "direction_stage_daily",
        f"cycle_phase IS NULL OR cycle_phase IN {_CYCLE_PHASES}",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_direction_stage_daily_cycle_phase", "direction_stage_daily", type_="check"
    )
    op.drop_column("direction_stage_daily", "cycle_phase")
    op.drop_constraint("ck_direction_stage_daily_tier", "direction_stage_daily", type_="check")
    op.drop_column("direction_stage_daily", "tier")
    op.drop_column("evidence_pack_manifest", "input_coverage")
