"""0256 · expand:两条 CHECK 枚举各加一值(2026-09-23 台账治本轮)

① `constant_registry.ck_creg_kind` 加 **`floor`**:样本量 / 覆盖率**下限护栏**类常量(如 `daily_basic.PCTILE_MIN_N`
   「分位样本 n < 60 ⇒ reliable=false」)的健康态**就是**从不命中;按 `threshold` 判「命中率恒 0 = 闸死了」
   让 17:50 `constants_check` 2026-09-20 ~ 22 连三天假红(DEC-196 常态红 · 判据本身在报假红)。
   `constants_job.judge` 的 floor 分支:never_hit ⇒ ok · always_hit ⇒ 红(大面积报不可信,查数据供给)。

② `decisions.ck_decisions_candidate_source` 加 **`market_mainline`**(`#749` ①):DEC-233 把「市场主线龙头与卡位票」
   定为候选面第一项,而 `candidate_source` 枚举没有它 ⇒ 庭只能填 `system`,候选源分层胜率
   (`decision_winrate_strata`)把市场主线票与机器扫描票混装。五层对齐(pydantic ×2 · `candidate_pool._VALID_SOURCES` ·
   本 CHECK · `test_candidate_source_alignment`)同批改。

expand-only(铁律 35):只放宽枚举,不删值、不改列;downgrade 收回两值(收回前须确认无行在用)。

Revision ID: 0256
Revises: 0255
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0256"
down_revision: str | Sequence[str] | None = "0255"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS_OLD = ("limit", "threshold", "quota", "window", "factor", "judgment")
_KINDS_NEW = (*_KINDS_OLD, "floor")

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
    "footprint_discovery",
)
_SOURCES_13 = (*_SOURCES_12, "market_mainline")  # DEC-233 候选面第一项 · `#749` ①


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _kind_check(values: tuple[str, ...]) -> str:
    return (
        f"ALTER TABLE constant_registry ADD CONSTRAINT ck_creg_kind CHECK (kind IN ({_in(values)}))"
    )


def _source_check(values: tuple[str, ...]) -> str:
    return (
        "ALTER TABLE decisions ADD CONSTRAINT ck_decisions_candidate_source CHECK ("
        f"candidate_source IS NULL OR candidate_source IN ({_in(values)}))"
    )


def upgrade() -> None:
    op.execute("ALTER TABLE constant_registry DROP CONSTRAINT IF EXISTS ck_creg_kind")
    op.execute(_kind_check(_KINDS_NEW))
    op.execute("ALTER TABLE decisions DROP CONSTRAINT IF EXISTS ck_decisions_candidate_source")
    op.execute(_source_check(_SOURCES_13))
    op.execute(
        "COMMENT ON CONSTRAINT ck_creg_kind ON constant_registry IS "
        "'kind 枚举 · floor = 下限护栏(未命中即健康 · 恒命中才红)· 0256 2026-09-23'"
    )


def downgrade() -> None:
    # 收回前把 floor 行退回 threshold、market_mainline 行退回 system(不留违反约束的行)
    op.execute("UPDATE constant_registry SET kind = 'threshold' WHERE kind = 'floor'")
    op.execute(
        "UPDATE decisions SET candidate_source = 'system' WHERE candidate_source = 'market_mainline'"
    )
    op.execute("ALTER TABLE constant_registry DROP CONSTRAINT IF EXISTS ck_creg_kind")
    op.execute(_kind_check(_KINDS_OLD))
    op.execute("ALTER TABLE decisions DROP CONSTRAINT IF EXISTS ck_decisions_candidate_source")
    op.execute(_source_check(_SOURCES_12))
