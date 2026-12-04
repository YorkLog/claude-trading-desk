"""0168 · v6 active_directions 原地扩展 6 列 + direction_stage_daily 逐日序列表

⚠️ DEC-202 钦定(2026-08-27)· 蓝图 §1-L2 主线表扩展字段(终检补登)
- 6 列加在 active_directions 本表(零 view 依赖已核 · 铁律 33 不适用);
- stage_history 逐日序列走独立表 direction_stage_daily(ISSUE-0816K:JSONB 累积读爆疫苗);
- key_stocks[].campaign_role 是 JSONB 内键,写侧约定无 DDL;
- position_budget_pct = 方向级集中度信封(全案唯一新闸 · 禁由确信度/相位派生仓位);
- 纯 expand 无 drop(铁律 35)。承接 INTERFACES §6 D→C/A 认领项(主持代落)。
"""

from alembic import op

revision = "0168"
down_revision = "0167"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE active_directions
          ADD COLUMN IF NOT EXISTS lifecycle_stage text
            CHECK (lifecycle_stage IN ('sprout','build','main_rise','diverge',
                                       'high_vol','ebb_tail','retired_pending')),
          ADD COLUMN IF NOT EXISTS dominant_force text
            CHECK (dominant_force IN ('logic','sentiment')),
          ADD COLUMN IF NOT EXISTS campaign_type text,
          ADD COLUMN IF NOT EXISTS capital_evidence jsonb,
          ADD COLUMN IF NOT EXISTS kill_conditions jsonb,
          ADD COLUMN IF NOT EXISTS position_budget_pct numeric
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS direction_stage_daily (
            id bigserial PRIMARY KEY,
            trade_date date NOT NULL,
            direction_key text NOT NULL,
            lifecycle_stage text NOT NULL
                CHECK (lifecycle_stage IN ('sprout','build','main_rise','diverge',
                                           'high_vol','ebb_tail','retired_pending')),
            dominant_force text
                CHECK (dominant_force IN ('logic','sentiment')),
            note text,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (trade_date, direction_key)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS direction_stage_daily")
    op.execute(
        """
        ALTER TABLE active_directions
          DROP COLUMN IF EXISTS lifecycle_stage,
          DROP COLUMN IF EXISTS dominant_force,
          DROP COLUMN IF EXISTS campaign_type,
          DROP COLUMN IF EXISTS capital_evidence,
          DROP COLUMN IF EXISTS kill_conditions,
          DROP COLUMN IF EXISTS position_budget_pct
        """
    )
