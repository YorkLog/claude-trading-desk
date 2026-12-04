"""0251 · `ignition_cluster_leads` 删名实不符的 `member_codes`(A4 · `pending_work #566` ② · 2026-09-17)· **contract**

0249(expand)加了 `hit_codes` / `all_member_codes` 并回填历史;新代码只写两新列。本迁移收尾:

1. 再补一次 `hit_codes := member_codes`(0249 与 scheduler 重启之间,旧代码可能又写过行);
2. `hit_codes` SET NOT NULL(每一行都该知道自己的入池码);
3. drop `member_codes`。

🔴 顺序(铁律 35):必须在 scheduler **已按新代码重启**之后跑 —— DEC-230 §7 第 17 步 `upgrade head`
(与 0250 删表同一次,单事务:0250 拒绝时本迁移一并不生效)。Cowork 侧 MCP 不读本表(现查 `src/mcp_servers` 0 命中)。

downgrade:加回 `member_codes`(可空)并从 `hit_codes` 回填、恢复 NOT NULL,`hit_codes` 去 NOT NULL。

Revision ID: 0251
Revises: 0250
"""

from __future__ import annotations

from alembic import op

revision = "0251"
down_revision = "0250"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE ignition_cluster_leads SET hit_codes = member_codes "
        "WHERE hit_codes IS NULL AND member_codes IS NOT NULL"
    )
    op.execute("ALTER TABLE ignition_cluster_leads ALTER COLUMN hit_codes SET NOT NULL")
    op.execute("ALTER TABLE ignition_cluster_leads DROP COLUMN IF EXISTS member_codes")


def downgrade() -> None:
    op.execute("ALTER TABLE ignition_cluster_leads ADD COLUMN IF NOT EXISTS member_codes jsonb")
    op.execute("UPDATE ignition_cluster_leads SET member_codes = hit_codes")
    op.execute("ALTER TABLE ignition_cluster_leads ALTER COLUMN member_codes SET NOT NULL")
    op.execute("ALTER TABLE ignition_cluster_leads ALTER COLUMN hit_codes DROP NOT NULL")
    op.execute(
        "COMMENT ON COLUMN ignition_cluster_leads.member_codes IS "
        "$c$⚠️ 旧列 · 名为成员实为入池码(= hit_codes)· 0251 downgrade 加回$c$"
    )
