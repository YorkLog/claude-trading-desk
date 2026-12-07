"""DEC-109 Phase 6 · drop stocks_themes(R4 Hook 遗留死表退役)

钦定:2026-06-02 · 用户拍板退役 stocks_themes。
根因:stocks_themes 建于 0003(Hook_60 主题仓位 >50% 数据源)· DEC-065 Hook 全砍后
      0 消费方(全仓 grep 仅 docstring/archived 引用 · 无 cron writer · 无 MCP reader)·
      199 行冻结 2026-04-27 一次性 backfill · 留着是幽灵表。
铁律33:stocks_themes 无 view(真核 information_schema 确认)· N/A 不触发 view 刷新。

downgrade 重建表 + 索引(可逆 · 镜像 0003 定义)· 不恢复数据(199 行冻结无价值)。

详见 docs/decisions/DEC-109-v9-comprehensive-upgrade-blueprint-2026-06-02.md
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # DEC-109 Phase 6 退役:drop 死表 stocks_themes(0 消费 · Hook_60 物理删后孤儿)
    op.drop_index("idx_stocks_themes_theme", table_name="stocks_themes")
    op.drop_table("stocks_themes")


def downgrade() -> None:
    # 可逆:重建表 + 索引(镜像 0003 定义 · 不恢复 199 行冻结数据)
    op.create_table(
        "stocks_themes",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("theme", sa.Text, nullable=False),
        sa.Column(
            "weight",
            sa.Numeric(5, 4),
            nullable=False,
            server_default=sa.text("1.0"),
        ),
        sa.Column(
            "added_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "theme", name="pk_stocks_themes"),
    )
    op.create_index("idx_stocks_themes_theme", "stocks_themes", ["theme"])
