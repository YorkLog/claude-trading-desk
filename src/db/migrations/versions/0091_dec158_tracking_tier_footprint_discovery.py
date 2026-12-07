"""DEC-158 Batch C · candidate_pool 加 tracking_tier(dormant 分层)+ candidate_source CHECK 11→12(footprint_discovery)

Revision ID: 0091
Revises: 0090
Create Date: 2026-07-04

⚠️ DEC-158 钦定(2026-07-04 · 用户拍板 §2-8 dormant 分层替代硬清退)· 重大变更需用户当场拍板
详见 docs/proposals/DEC-158-PLAN-execution-chain-overhaul-2026-07-04.md §4 Batch C(C2/C4)+ §5

## 为什么(根因 · 审计 §1)

- 候选池 220 只全历史仅 6 次清退且 4/5 清错(华正新材清退后 +100%);30 天清退机制随
  DEC-065 砍 Hook 死亡(0 写入方 0 调用方)→ 池只进不出 · evening 对账面持续膨胀。
  拍板 8:dormant 分层替代硬清退(30 天无催化降 dormant 不删除 · 异动自动唤醒)。
- early_footprint 打分宇宙 = 池内 220 只(全市场 5216 只 96% 永远无脚印分)→ C4 池外
  触发式补算 + 高分自动 watch_add(source='footprint_discovery' · 五层对齐第 12 值)。

## 改动(expand-only · 铁律 35 两段式第一段 · 照 0075 模板)

1. candidate_pool 加 tracking_tier TEXT NOT NULL DEFAULT 'active' + CHECK(active/dormant)。
2. decisions ck_decisions_candidate_source 11→12 加 footprint_discovery
   (0044 模板 DROP IF EXISTS 再加回 · superset 历史行 0 破)。
3. v_candidate_pool_early 显式列 view 加 tracking_tier(铁律 33 · DROP+CREATE 重建)。

五层对齐同批(代码层):record_decision.CandidateSourceLiteral / candidate_pool._VALID_SOURCES /
decisions.VALID_CANDIDATE_SOURCES_V1 / holdings_read.CandidateSourceLiteral +
test_candidate_source_alignment.EXPECTED_SOURCES 扩 12 值守护。

## 真核现状(动手前 · 2026-07-04)

双库 head=0090 · candidate_pool 11 列无 tracking_tier · ck_decisions_candidate_source 11 值(0087)·
v_candidate_pool_early 9 显式列(0075 版)。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0091"
down_revision: str | Sequence[str] | None = "0090"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECK_NAME = "ck_decisions_candidate_source"

# DEC-158 C4 · 12 值(五层对齐 · test_candidate_source_alignment 守护)
_SOURCES_12 = (
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    "r1_early",
    "sunday_briefing",
    "narrative_radar",
    "earnings_pivot",
    "industry_chain",
    "leader_channel",
    "intraday_catalyst",
    "footprint_discovery",  # DEC-158 C4 · 池外脚印高分自动发现通道(early_footprint 扩围)
)
_SOURCES_11 = _SOURCES_12[:-1]

_VIEW_EARLY_WITH_TIER = """
    CREATE OR REPLACE VIEW v_candidate_pool_early AS
    SELECT
        code,
        name,
        industry,
        source,
        entry_stage,
        early_signals,
        armed_triggers,
        tracking_tier,
        added_at,
        notes
    FROM candidate_pool
    WHERE removed_at IS NULL
      AND entry_stage IN ('stage_1_germination', 'stage_2_diffusion')
    ORDER BY added_at DESC
"""

_VIEW_EARLY_0075 = """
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


def _check_sql(values: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{v}'" for v in values)
    return (
        f"ALTER TABLE decisions ADD CONSTRAINT {_CHECK_NAME} CHECK ("
        f"candidate_source IS NULL OR candidate_source IN ({vals}))"
    )


def upgrade() -> None:
    # 1 · candidate_pool 加 tracking_tier(NOT NULL DEFAULT 'active' · 存量 220 行自动回填 active)
    op.add_column(
        "candidate_pool",
        sa.Column(
            "tracking_tier",
            sa.Text,
            nullable=False,
            server_default=sa.text("'active'"),
        ),
    )
    op.create_check_constraint(
        "ck_candidate_pool_tracking_tier",
        "candidate_pool",
        "tracking_tier IN ('active', 'dormant')",
    )

    # 2 · decisions.candidate_source CHECK 11→12(照 0044/0075/0087 模板)
    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    op.execute(_check_sql(_SOURCES_12))

    # 3 · v_candidate_pool_early 加 tracking_tier 列(显式列 view · 铁律 33 DROP+CREATE)
    op.execute("DROP VIEW IF EXISTS v_candidate_pool_early")
    op.execute(_VIEW_EARLY_WITH_TIER)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_candidate_pool_early")
    op.execute(_VIEW_EARLY_0075)

    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    # 防御:footprint_discovery 存量行先置 NULL(否则 11 值 CHECK 加不回 · 0075 同款)
    op.execute(
        "UPDATE decisions SET candidate_source = NULL "
        "WHERE candidate_source = 'footprint_discovery'"
    )
    op.execute(_check_sql(_SOURCES_11))

    op.drop_constraint("ck_candidate_pool_tracking_tier", "candidate_pool", type_="check")
    op.drop_column("candidate_pool", "tracking_tier")
