"""DEC-128 三轨 · candidate_pool 加 armed_triggers JSONB + decisions.candidate_source CHECK 9→10(leader_channel)

Revision ID: 0075
Revises: 0074
Create Date: 2026-06-12

⚠️ DEC-128 三轨期望值机器钦定(2026-06-12 · 用户拍板施工单 §9)
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-128-three-track-ev-machine-2026-06-12.md(A3 r1_leader / A4 observe 强制武装)

## armed_triggers JSONB(A4 · 治"observe 池 63% 胜率 vs trial 46% 倒挂 · 条件单人肉三轮重查 N6")

任何 observe/conditional 输出必带触发条件落库 · 盘中 trigger_scan job(5 分钟 · 纯 SQL+行情 0 LLM
守哲学 3)扫描匹配 → 触发即飞书 C 类机会卡 + 标记 fired。结构(数组):
  [{"type": "above"|"below"|"event", "value": 84.29, "confirm": "超大单≥3000万",
    "expiry": "2026-06-30", "action_on_fire": "conditional_buy → trial", "armed_by": "evening_recommendation",
    "armed_at": "2026-06-12", "fired_at": null}]
不加索引:candidate_pool 活跃行 <100 · trigger_scan 全扫 WHERE armed_triggers IS NOT NULL 足够。

## candidate_source CHECK 9→10 加 leader_channel(A3 r1_leader 双模式龙头通道)

r1_leader_discovery(18:35)扫 active_directions.key_stocks 全市值龙头(回调至 forward 甜点 OR
放量突破确认)写 candidate_pool(source='leader_channel')· 该票被推荐时 record_decision 传
candidate_source='leader_channel' → 必须同步 PG CHECK(四层对齐 · 0044 同款潜伏坑:漏改 →
record_decision 事务回滚 lineage 断)。四层 = PG CHECK + record_decision.CandidateSourceLiteral
+ candidate_pool._VALID_SOURCES + decisions.VALID_CANDIDATE_SOURCES_V1(test_candidate_source_alignment 守护)。

## v_candidate_pool_early view 同步(显式列清单 · 加 armed_triggers)

0025 建的 view 是显式列(非 SELECT *)· ADD COLUMN 不崩它(铁律 33 严格意义 N/A)· 但
list_early_candidates 消费此 view · 早期标候选的武装状态对 R4/evening disposition 有消费价值
→ 顺带 DROP+CREATE 加 armed_triggers 列。

## 真核现状(2026-06-12 动手前 PG 真核)

- candidate_pool 10 列(无 armed_triggers · source 无 PG CHECK 只有 Python _VALID_SOURCES enforce)
- ck_decisions_candidate_source 当前 9 值(0044)· v_candidate_pool_early 8 显式列
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0075"
down_revision: str | Sequence[str] | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECK_NAME = "ck_decisions_candidate_source"

# DEC-128 10 值 · 四层对齐(test_candidate_source_alignment 守护)
_SOURCES_10 = (
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    "r1_early",
    "sunday_briefing",
    "narrative_radar",
    "earnings_pivot",
    "industry_chain",
    "leader_channel",  # DEC-128 A3 · r1_leader 龙头通道(active 方向 key_stocks 全市值)
)
_SOURCES_9 = _SOURCES_10[:-1]

_VIEW_EARLY_WITH_TRIGGERS = """
    CREATE OR REPLACE VIEW v_candidate_pool_early AS
    SELECT
        code,
        name,
        industry,
        source,
        entry_stage,
        early_signals,
        armed_triggers,
        added_at,
        notes
    FROM candidate_pool
    WHERE removed_at IS NULL
      AND entry_stage IN ('stage_1_germination', 'stage_2_diffusion')
    ORDER BY added_at DESC
"""

_VIEW_EARLY_LEGACY = """
    CREATE OR REPLACE VIEW v_candidate_pool_early AS
    SELECT
        code,
        name,
        industry,
        source,
        entry_stage,
        early_signals,
        added_at,
        notes
    FROM candidate_pool
    WHERE removed_at IS NULL
      AND entry_stage IN ('stage_1_germination', 'stage_2_diffusion')
    ORDER BY added_at DESC
"""


def _check_sql(values: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{v}'" for v in values)
    return (
        f"ALTER TABLE decisions ADD CONSTRAINT {_CHECK_NAME} CHECK ("
        f"candidate_source IS NULL OR candidate_source IN ({vals}))"
    )


def upgrade() -> None:
    # 1 · candidate_pool 加 armed_triggers JSONB NULL(无索引 · 行数小全扫)
    op.add_column(
        "candidate_pool",
        sa.Column("armed_triggers", postgresql.JSONB, nullable=True),
    )

    # 2 · decisions.candidate_source CHECK 9→10(照 0044 模板 · superset 历史行 0 破)
    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    op.execute(_check_sql(_SOURCES_10))

    # 3 · v_candidate_pool_early 加 armed_triggers 列(显式列 view · DROP+CREATE 重建)
    op.execute("DROP VIEW IF EXISTS v_candidate_pool_early")
    op.execute(_VIEW_EARLY_WITH_TRIGGERS)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_candidate_pool_early")
    op.execute(_VIEW_EARLY_LEGACY)

    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    # 防御:leader_channel 存量行先置 NULL(否则 9 值 CHECK 加不回)
    op.execute(
        "UPDATE decisions SET candidate_source = NULL WHERE candidate_source = 'leader_channel'"
    )
    op.execute(_check_sql(_SOURCES_9))

    op.drop_column("candidate_pool", "armed_triggers")
