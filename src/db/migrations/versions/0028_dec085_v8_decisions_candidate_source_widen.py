"""DEC-085 v8 收尾 · decisions.candidate_source CHECK 扩 4→8 值(2026-05-30 审计治本)

Revision ID: 0028
Revises: 0027
Create Date: 2026-05-30

⚠️ 2026-05-30 深度审计治本(docs/FULL-ISSUE-REPORT-2026-05-30.md · P1-1 · 用户拍板即修)
   真因 = DEC-085 v8(2026-05-28 Step 25)把 record_decision.CandidateSourceLiteral
   + candidate_pool._VALID_SOURCES 扩到 8 值(加 r1_early / sunday_briefing /
   narrative_radar / earnings_pivot),但**漏写 decisions 表 ck_decisions_candidate_source
   的 widening migration** —— 该 CHECK 仍停在 0020 钦定的 4 值。

## 影响链(潜伏必炸 · 当前未触发因在用值只 system/user_self)
   r1_early_discovery / narrative_radar / sunday_briefing 类 v8 task 调
   record_decision(candidate_source='r1_early') →
   candidate_pool INSERT 成功(8 值校验过)→
   decisions INSERT 撞 ck_decisions_candidate_source(4 值)CHECK 违反 →
   整个 record_decision 事务回滚 → 决策档案 + 候选池双写全失败 → lineage 断 + 静默丢决策。

## 三层对齐目标(本 migration 后)
   PG ck_decisions_candidate_source(8) = record_decision.CandidateSourceLiteral(8)
   = candidate_pool._VALID_SOURCES(8)

## Schema 改动
   仅 ALTER CHECK(DROP + ADD)· 新值是旧值 superset · 历史行 0 破。
   ⚠️ 铁律 33 不适用:本 migration 只改 CHECK 约束 · 不 ADD COLUMN ·
      candidate_source 列已存在于 view_*_decisions(0022 已 refresh)· 故无需 refresh view。

## 真测验证(post-upgrade)
```sql
SELECT pg_get_constraintdef(oid) FROM pg_constraint
WHERE conname='ck_decisions_candidate_source';  -- 应含 8 值
```
"""

from __future__ import annotations

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None

_CHECK_NAME = "ck_decisions_candidate_source"

# DEC-085 v8 8 值 · 跟 record_decision.CandidateSourceLiteral + candidate_pool._VALID_SOURCES 对齐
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
_SOURCES_4 = ("user_self", "user_friend", "system", "weekly_screen")


def _check_sql(values: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{v}'" for v in values)
    return (
        f"ALTER TABLE decisions ADD CONSTRAINT {_CHECK_NAME} CHECK ("
        f"candidate_source IS NULL OR candidate_source IN ({vals}))"
    )


def upgrade() -> None:
    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    op.execute(_check_sql(_SOURCES_8))


def downgrade() -> None:
    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    op.execute(_check_sql(_SOURCES_4))
