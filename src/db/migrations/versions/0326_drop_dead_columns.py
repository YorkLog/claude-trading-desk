"""死列 contract(DEC-323 · 死件 `#1027` `#1029` · 用户 2026-11-01(略))

`market_game_state_daily.risk_budget_factor`:DEC-283 R8 后无决策读方,0325 那批代码已停写停读。
`rule_budget_snapshot.instructions_ui_chars / instructions_drift`:Cowork 载体退役后写方读方均已撤。
"""

from __future__ import annotations

from alembic import op

revision = "0326"
down_revision = "0325"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE market_game_state_daily DROP COLUMN IF EXISTS risk_budget_factor")
    op.execute("ALTER TABLE rule_budget_snapshot DROP COLUMN IF EXISTS instructions_ui_chars")
    op.execute("ALTER TABLE rule_budget_snapshot DROP COLUMN IF EXISTS instructions_drift")
    # 列名留着(改名要动所有读方)· 口径 2026-11-01 第一批已改净申赎
    for n in (5, 10, 20):
        op.execute(
            f"COMMENT ON COLUMN sector_accumulation_daily.etf_scale_{n}d_pct IS "
            f"'{n} 日净申赎占期初规模(% · 份额变化 × 当日净值累加 ÷ 期初规模 · 不是规模变化,不含涨跌)'"
        )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE market_game_state_daily ADD COLUMN IF NOT EXISTS risk_budget_factor NUMERIC"
    )
    op.execute(
        "ALTER TABLE rule_budget_snapshot ADD COLUMN IF NOT EXISTS instructions_ui_chars INTEGER"
    )
    op.execute(
        "ALTER TABLE rule_budget_snapshot ADD COLUMN IF NOT EXISTS instructions_drift BOOLEAN"
    )
