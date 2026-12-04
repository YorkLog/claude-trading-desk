"""stk_managers_roster PK 加 title(治同人同日多职务折叠)

Revision ID: 0073
Revises: 0072
Create Date: 2026-06-11

根因(2026-06-11 取证 · 修复批):0071 建表 PK (code, name, begin_date) 不含 title ·
"同人同日多职务"(如 董事 + 战略委员会委员 同日上任)被 upsert 折叠 → 真调对照
000725 源 127 行 → DB 84 行 / 002354 源 168 → 90 · 全表 fetched 11319 → 唯一 PK 6000。
配套:yaml 加 dedup_latest_keys 含 title(同 PK 多公告版本取 ann_date 最新 ·
治响应 ann_date DESC + 逐行 last-write-wins 留旧版)。
表无 view(铁律 33 N/A)· 无代码直接消费(query 走 _generic_query 动态列)。
存量数据:改 PK 后下个 17:00 槽 by_stock_pool 全史重拉 + upsert 幂等自动补回折叠行。
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0073"
down_revision: str | Sequence[str] | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 防御:存量 title NULL → ''(真核 0 行 · PK 列不可 NULL)
    op.execute("UPDATE stk_managers_roster SET title = '' WHERE title IS NULL")
    op.execute("ALTER TABLE stk_managers_roster ALTER COLUMN title SET DEFAULT ''")
    op.execute("ALTER TABLE stk_managers_roster ALTER COLUMN title SET NOT NULL")
    op.execute("ALTER TABLE stk_managers_roster DROP CONSTRAINT stk_managers_roster_pkey")
    op.execute("ALTER TABLE stk_managers_roster ADD PRIMARY KEY (code, name, begin_date, title)")


def downgrade() -> None:
    # 回退:同 (code,name,begin_date) 多 title 行需先折叠才能恢复 3 列 PK(保 ann_date 最新行)
    op.execute(
        """
        DELETE FROM stk_managers_roster a USING stk_managers_roster b
        WHERE a.code = b.code AND a.name = b.name AND a.begin_date = b.begin_date
          AND a.title <> b.title
          AND (COALESCE(a.ann_date,'') < COALESCE(b.ann_date,'')
               OR (COALESCE(a.ann_date,'') = COALESCE(b.ann_date,'') AND a.title < b.title))
        """
    )
    op.execute("ALTER TABLE stk_managers_roster DROP CONSTRAINT stk_managers_roster_pkey")
    op.execute("ALTER TABLE stk_managers_roster ADD PRIMARY KEY (code, name, begin_date)")
    op.execute("ALTER TABLE stk_managers_roster ALTER COLUMN title DROP NOT NULL")
    op.execute("ALTER TABLE stk_managers_roster ALTER COLUMN title DROP DEFAULT")
