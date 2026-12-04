"""DEC-085 v8 Step 25 审计修 · recommendation_outcomes UNIQUE(decision_id, date)(2026-05-29)

Revision ID: 0027
Revises: 0026
Create Date: 2026-05-29

⚠️ DEC-085 v8 Step 25 上线前审计修 · 不允许凭感觉删除
详见 docs/decisions/DEC-085-systematic-upgrade-v8-2026-05-29.md 第 5.5 节(审计修)

防回归铁律 33:recommendation_outcomes 无 view 引用(view_stocks/futures/lh_decisions 建在 decisions 表)
  · 本 migration 无需 refresh view

## 为什么(审计发现)

outcome_review(06:45)INSERT recommendation_outcomes 用 `ON CONFLICT (decision_id, date) DO NOTHING`,
但表(0010 建 + 0026 加 decision_id)**无 UNIQUE 约束** → ON CONFLICT 无 arbiter → 永不去重。
同 review_date 重跑/补跑(daemon 重启)→ 重复插行 → 污染 model_calibration + entry_stage winrate sample。

## 治本

加 UNIQUE(decision_id, date) 约束,使 `ON CONFLICT (decision_id, date)` 生效去重。
- NULL decision_id(老 v7 行)PG 视为 distinct → 不影响向后兼容(老行不报冲突)
- v8 行 decision_id 非空 → 同 (decision_id, date) 真去重

## 为什么新 migration 不并入 0026

0026 已应用到 test DB(china_invest_test · 0026-old 只加列)· 编辑已应用 migration 会导致
downgrade/upgrade 循环 drop 不存在的约束 → 走新 0027 保持一致(审计修自身的经验)。
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers
revision: str = "0027"
down_revision: str | Sequence[str] | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """ADD UNIQUE(decision_id, date) · 支持 outcome_review ON CONFLICT 去重."""
    op.create_unique_constraint(
        "uq_recommendation_outcomes_decision_date",
        "recommendation_outcomes",
        ["decision_id", "date"],
    )


def downgrade() -> None:
    """逆操作 · DROP unique constraint."""
    op.drop_constraint(
        "uq_recommendation_outcomes_decision_date",
        "recommendation_outcomes",
        type_="unique",
    )
