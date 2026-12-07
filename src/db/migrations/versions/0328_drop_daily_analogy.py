"""删死件表 daily_analogy(2026-11-01 用户(略)· `#1065` / `#1067`)

写方 `job_pattern_analogy_precompute` DEC-158 D6① 砍注册,函数与读口 `query_analogy` 已在 48a0bc5a8 删,
MCP 进程 2026-11-01 19:42 重启后已无读方(铁律 35 contract 前提)。34 行(2026-05-18 ~ 07-03)
删前导出 `docs/audits/evidence/2026-11-01-dead-tables/daily_analogy.json`。downgrade 只还原空表。
"""

from __future__ import annotations

from alembic import op

revision = "0328"
down_revision = "0327"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS daily_analogy")


def downgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_analogy (
            date DATE PRIMARY KEY,
            analogies JSONB NOT NULL,
            computed_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
        """
    )
