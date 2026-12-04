"""0245 · `mainline_scout_ledger` 删旧幂等键 `uq_scout_concept_date` —— **contract**(`#609` · 2026-09-16)

⚠️ **只能在 Cowork app(record_decision MCP)重启之后 upgrade**(铁律 35 · 原子部署单元):
旧 `append_scout_eval` 写 `ON CONFLICT (concept_key, eval_date)`,删了旧键它会报
「no unique or exclusion constraint matching the ON CONFLICT specification」;
新代码(2026-09-16)是显式 SELECT→UPDATE/INSERT,不依赖任何仲裁约束。

删旧键之后,同一天两个任务对同一概念各写一档才真正可行(0244 只是把新键加上)。
"""

from __future__ import annotations

from alembic import op

revision = "0245"
down_revision = "0244"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE mainline_scout_ledger DROP CONSTRAINT IF EXISTS uq_scout_concept_date")


def downgrade() -> None:
    # 回滚前提:同 (concept_key, eval_date) 已无两档(否则 UNIQUE 加不上 —— 那正是本键要允许的形态)
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_scout_concept_date') THEN
                ALTER TABLE mainline_scout_ledger
                    ADD CONSTRAINT uq_scout_concept_date UNIQUE (concept_key, eval_date);
            END IF;
        END $$;
        """
    )
