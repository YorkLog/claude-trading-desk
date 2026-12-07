"""占位迁移：这一版涉及的数据接口没有随公开版提供（见 docs/DATA-ADAPTER.md）。

保留 revision / down_revision，迁移链不断；upgrade / downgrade 为空操作。
"""

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
