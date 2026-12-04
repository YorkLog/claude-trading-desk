"""DEC-128 A10 · reflections CHECK 扩 2 值(missed_opportunity 模式 + system_auto 写入方)

Revision ID: 0077
Revises: 0076
Create Date: 2026-06-12

⚠️ DEC-128 A10 钦定(2026-06-12 · 踏空自动反思)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-128-three-track-ev-machine-2026-06-12.md §4.2

## 为什么扩(A10 · 把"漏机会比骚扰严重 100 倍"做成可度量学习闭环)

未执行的 observe/watch 决策若 t5_alpha>5%(显著踏空)→ 机器自动写 reflection。
反思基建已 ship(DEC-090)只差接线 · 但 CHECK 枚举挡路:
- failure_pattern 6 值无踏空类 → 加 'missed_opportunity'(第 7 模式)
- created_by 2 值(decision_learning_llm/user_manual)无机器写入方 → 加 'system_auto'
  (missed_opportunity_watch EOD 纯 SQL job 写 · 0 LLM 守哲学 3/红线 8)
三处对齐:本 CHECK + reflections.FAILURE_PATTERNS/CREATED_BY_VALUES + record_decision MCP Literal
(test 守护)。superset 扩值 · 历史行 0 破。
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0077"
down_revision: str | Sequence[str] | None = "0076"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FP_CHECK = "ck_reflections_failure_pattern"
_CB_CHECK = "ck_reflections_created_by"

_FP_7 = (
    "entry_stage_weight_error",
    "fundamental_signal_miss",
    "technical_overfit",
    "sentiment_trap",
    "liquidity_trap",
    "external_shock",
    "missed_opportunity",
)
_FP_6 = _FP_7[:-1]
_CB_3 = ("decision_learning_llm", "user_manual", "system_auto")
_CB_2 = _CB_3[:-1]


def _check_sql(table: str, name: str, col: str, values: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{v}'" for v in values)
    return f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({col} IN ({vals}))"


def upgrade() -> None:
    op.execute(f"ALTER TABLE reflections DROP CONSTRAINT IF EXISTS {_FP_CHECK}")
    op.execute(_check_sql("reflections", _FP_CHECK, "failure_pattern", _FP_7))
    op.execute(f"ALTER TABLE reflections DROP CONSTRAINT IF EXISTS {_CB_CHECK}")
    op.execute(_check_sql("reflections", _CB_CHECK, "created_by", _CB_3))


def downgrade() -> None:
    op.execute(
        "DELETE FROM reflections WHERE failure_pattern = 'missed_opportunity' "
        "OR created_by = 'system_auto'"
    )
    op.execute(f"ALTER TABLE reflections DROP CONSTRAINT IF EXISTS {_FP_CHECK}")
    op.execute(_check_sql("reflections", _FP_CHECK, "failure_pattern", _FP_6))
    op.execute(f"ALTER TABLE reflections DROP CONSTRAINT IF EXISTS {_CB_CHECK}")
    op.execute(_check_sql("reflections", _CB_CHECK, "created_by", _CB_2))
