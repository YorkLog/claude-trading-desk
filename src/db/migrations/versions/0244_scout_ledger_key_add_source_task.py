"""0244 · `mainline_scout_ledger` 幂等键加 `source_task` —— **expand**(`pending_work #609` · 2026-09-16)

## 病

幂等键 `UNIQUE (concept_key, eval_date)`,而周日 `industry_chain_research`(白天)与 `weekly_review`
(19:30)本来就在同一个周日跑、评同一批概念 ⇒ 后写**静默覆盖**前写(`ON CONFLICT DO UPDATE`):
DEC-201 跨档棘轮少算一档,前一档的 verdict_reason / metrics 丢失,而任何读数上都看不出来。
2026-09-13 实证:ICR 已在 eval_date=09-13 写 5 条,周会同日又写 5 条。

## 治法(expand / contract · 铁律 35)

- **本 migration(expand)**:加 `UNIQUE (concept_key, eval_date, source_task)`,旧键**保留**——
  运行中的旧 MCP 代码仍写 `ON CONFLICT (concept_key, eval_date)`,旧键在它才能起。
- **0245(contract)**:Cowork app 重启(新 `append_scout_eval` 已是显式 SELECT→UPDATE/INSERT,
  不依赖任何 ON CONFLICT 仲裁)之后再删旧键 —— 两步之间同日两任务写同一概念会撞旧键,
  PG 原错误文本带约束名 `uq_scout_concept_date`,不静默。
"""

from __future__ import annotations

from alembic import op

revision = "0244"
down_revision = "0243"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_scout_concept_date_task'
            ) THEN
                ALTER TABLE mainline_scout_ledger
                    ADD CONSTRAINT uq_scout_concept_date_task
                    UNIQUE (concept_key, eval_date, source_task);
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE mainline_scout_ledger DROP CONSTRAINT IF EXISTS uq_scout_concept_date_task"
    )
