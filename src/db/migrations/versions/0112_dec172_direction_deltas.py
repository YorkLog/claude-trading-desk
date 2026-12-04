"""DEC-172 · active_directions 加 provisional_deltas 列(方向增量的家 · 纯 expand)

Revision ID: 0112
Revises: 0111
Create Date: 2026-08-04

⚠️ DEC-172 钦定(2026-08-04)· ISSUE-04 治本 · 重大变更需用户当场拍板
详见 docs/decisions/DEC-172-v4-firstday-gaps.md

## 问题(2026-08-03 实证)

daily_council 段3「方向增量」每天产 ≤3 条 provisional 条目,spec 要求落
`record_active_direction(provisional=true)` —— 但该工具只有 **upsert-by-key 全行覆盖**
语义(PUT),且没有 provisional 参数。方向库每条存着上万字周研(四价/共识差/关键标的/
反向证据),用它写一条便签就会**冲掉整篇周研并顺手改掉方向权重**,直接踩段3「三禁」。
于是 08-03 研究会**没敢写**,三条增量只落在报告里 —— 增量从此只能靠周日人工消化,
积压与遗失是必然。

## 修法

方向增量拿到自己的列,不再借道主体字段:
- `provisional_deltas JSONB NOT NULL DEFAULT '[]'` —— append-only 数组,每项
  `{at, source_task, delta_type, text, evidence, consumed_at, consumed_by}`。
- 写入走新工具 `append_direction_delta`(PATCH 语义 · 只 append 本列 · 物理上碰不到
  thesis/weight/key_stocks,「三禁」由 schema 保证而非靠自觉)。
- 周日正研消化后置 consumed_at(转正/丢弃都留痕),日常读侧 `query_active_directions`
  只回未消化条目。

## 铁律 33:pg_views 实查 active_directions 无挂 view(2026-08-04)⇒ N/A。
## 铁律 35:纯 expand(加列带 default · 旧代码零感知 · 无 drop 无改语义)。

## 真测验证
```sql
SELECT direction_key, jsonb_array_length(provisional_deltas) FROM active_directions;
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0112"
down_revision = "0111"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "active_directions",
        sa.Column(
            "provisional_deltas",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment=(
                "方向增量 append-only 数组(DEC-172)· 每项 {at, source_task, delta_type, "
                "text, evidence, consumed_at, consumed_by} · 日频写 · 周日正研消化置 consumed_at"
            ),
        ),
    )
    # 未消化增量的方向查询(daily_council 段3 / weekly 正研消化两处都按此过滤)
    op.execute(
        "CREATE INDEX ix_active_directions_deltas ON active_directions "
        "USING gin (provisional_deltas jsonb_path_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_active_directions_deltas")
    op.drop_column("active_directions", "provisional_deltas")
