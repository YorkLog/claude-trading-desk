"""0291 · DEC-279 ⑨ 规则文本「预算线」取消:`rule_budget_snapshot.budget_chars` / `over_budget` 改可空(纯 expand · 铁律 35)

2026-10-11 用户拍板(略):各 LLM 任务规则文本的字符计数照算(周日 19:10 快照 · 周会念字数与周变化),
不再有「预算 / 超线」—— 那条线不直接限制分析,但名字叫预算会把人往「规则少加、压一压」推(而铁律 36.1 早已禁为删而删)。
新行这两列写 NULL;存量历史行原样保留(当时的线与是否超线是史实)。列不删:读口 / 历史对账还要读旧行(contract 留待无读方后)。

铁律 33:`rule_budget_snapshot` 无 view,不需 refresh。

Revision ID: 0291
Revises: 0290
Create Date: 2026-10-11
"""

from __future__ import annotations

from alembic import op

revision = "0291"
down_revision = "0290"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE rule_budget_snapshot ALTER COLUMN budget_chars DROP NOT NULL")
    op.execute("ALTER TABLE rule_budget_snapshot ALTER COLUMN over_budget DROP NOT NULL")
    op.execute(
        "COMMENT ON COLUMN rule_budget_snapshot.budget_chars IS "
        "'已退役(DEC-279 ⑨ · 2026-10-11 预算线取消)· 新行 NULL · 历史行保留当时的线'"
    )
    op.execute(
        "COMMENT ON COLUMN rule_budget_snapshot.over_budget IS "
        "'已退役(DEC-279 ⑨ · 2026-10-11 预算线取消)· 新行 NULL · 历史行保留当时是否超线'"
    )


def downgrade() -> None:
    # 回滚:退役后写入的 NULL 行回填成「无线 · 未超」再恢复非空(语义 = 当时没有线)
    op.execute("UPDATE rule_budget_snapshot SET budget_chars = 0 WHERE budget_chars IS NULL")
    op.execute("UPDATE rule_budget_snapshot SET over_budget = FALSE WHERE over_budget IS NULL")
    op.execute("ALTER TABLE rule_budget_snapshot ALTER COLUMN budget_chars SET NOT NULL")
    op.execute("ALTER TABLE rule_budget_snapshot ALTER COLUMN over_budget SET NOT NULL")
