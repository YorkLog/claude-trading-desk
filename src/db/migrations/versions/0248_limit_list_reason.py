"""0248 · `limit_list_daily` 加 `reason`(涨停原因类别 · DEC-230 D4 · 2026-09-17)· **expand**

DEC-230 D4:涨跌停池改 iFinD 问财单写(`src/fetch/ifind_limit_pool.py`),开盘啦(`kpl_list_daily` /
`kpl_concept_cons_daily`)停采。开盘啦榜单里唯一别处没有的读数是「涨停原因」(`lu_desc`)——
iFinD 问财给同一类读数「涨停原因类别」(如「智能轨交+幕墙+光伏建筑」),落在涨停池同一行上,
读方不必再跨两张表、两家命名体系去拼。

- 可空列、不回填:历史段由 iFinD 写方按日整段重写时一并填上。
- 该表无视图引用(铁律 33 不触发);纯 expand,旧写方不写该列照常工作(铁律 35)。
"""

from __future__ import annotations

from alembic import op

revision = "0248"
down_revision = "0247"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE limit_list_daily ADD COLUMN IF NOT EXISTS reason text")


def downgrade() -> None:
    op.execute("ALTER TABLE limit_list_daily DROP COLUMN IF EXISTS reason")
