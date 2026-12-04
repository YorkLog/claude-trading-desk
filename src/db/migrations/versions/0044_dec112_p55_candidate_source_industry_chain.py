"""DEC-112 批5.5 · decisions.candidate_source CHECK 扩 8→9 值(加 industry_chain)(2026-06-03 ship)

Revision ID: 0044
Revises: 0043
Create Date: 2026-06-03

⚠️ DEC-112 批5.5 钦定(2026-06-03 · U4.3 拍板 key_stocks 扫链)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-112-u4-funnel-architecture-redefine-three-stage-2026-06-03.md §6

## 为什么扩(四层对齐 · 同 0028 范式 · 防 0028 修过的潜伏坑重演)

DEC-112 批5.5 U4.3 产业方向扫链 candidate_pool source='industry_chain'(扫 active_directions.key_stocks)·
当扫链票被 evening/morning_position_review 在 active 方向内推荐时 record_decision 传
candidate_source='industry_chain' → decisions INSERT 撞 ck_decisions_candidate_source(8 值)CHECK 违反 →
整个 record_decision 事务回滚 → 决策档案 + 候选池双写全失败 → lineage 断(DEC-111 U3 血缘)。
= 正是 0028(2026-05-30 P1-1)修过的潜伏坑 → 必须同步 PG CHECK(四层对齐守护
test_candidate_source_alignment)。

## 四层对齐目标(本 migration 后)
   PG ck_decisions_candidate_source(9) = record_decision.CandidateSourceLiteral(9)
   = candidate_pool._VALID_SOURCES(9) = decisions.VALID_CANDIDATE_SOURCES_V1(9)

## Schema 改动
   仅 ALTER CHECK(DROP + ADD)· 新值 industry_chain 是旧 8 值 superset · 历史行 0 破。
   ⚠️ 铁律 33 不适用:只改 CHECK 约束 · 不 ADD COLUMN · candidate_source 列已在 view_*_decisions
      (0022/0034/0041 已 refresh)· 故无需 refresh view(同 0028 注释钦定)。

## 真测验证(post-upgrade)
```sql
SELECT pg_get_constraintdef(oid) FROM pg_constraint
WHERE conname='ck_decisions_candidate_source';  -- 应含 9 值(含 industry_chain)
```
"""

from __future__ import annotations

from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None

_CHECK_NAME = "ck_decisions_candidate_source"

# DEC-112 批5.5 9 值 · 四层对齐(record_decision.CandidateSourceLiteral +
# candidate_pool._VALID_SOURCES + decisions.VALID_CANDIDATE_SOURCES_V1 · test 守护)
_SOURCES_9 = (
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    "r1_early",
    "sunday_briefing",
    "narrative_radar",
    "earnings_pivot",
    "industry_chain",  # DEC-112 批5.5 · 产业方向扫链(key_stocks)
)
_SOURCES_8 = (
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    "r1_early",
    "sunday_briefing",
    "narrative_radar",
    "earnings_pivot",
)


def _check_sql(values: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{v}'" for v in values)
    return (
        f"ALTER TABLE decisions ADD CONSTRAINT {_CHECK_NAME} CHECK ("
        f"candidate_source IS NULL OR candidate_source IN ({vals}))"
    )


def upgrade() -> None:
    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    op.execute(_check_sql(_SOURCES_9))


def downgrade() -> None:
    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    op.execute(_check_sql(_SOURCES_8))
