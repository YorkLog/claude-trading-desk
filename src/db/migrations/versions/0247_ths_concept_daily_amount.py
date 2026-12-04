"""0247 · `ths_concept_daily` 加 `amount`(DEC-230 D3 · 2026-09-17)· **expand**

DEC-230 D3:同花顺板块指数日 K 改 iFinD `ths_hq` 单写(`src/fetch/ifind_boards.py`),
同时收编 akshare 同花顺数据中心写的 `industry_index_history`(881 二级行业日 K 的重复表)。
MCP `query_industry_index` 的返回契约含成交额 `amount`,而 `ths_concept_daily` 此前只有 `vol`(手)与
`avg_price` ⇒ 加列承接,不改工具契约。

- 可空列、不回填:iFinD 回补把历史段整段重写时一并填上(与 tushare 旧行逐列一致,
  2026-09-17 真调 881121.TI / 884026.TI 开高低收 / 均价 / 量 / 换手 全等)。
- 该表无视图引用(铁律 33 不触发);纯 expand,旧写方不写该列照常工作(铁律 35)。
"""

from __future__ import annotations

from alembic import op

revision = "0247"
down_revision = "0246"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ths_concept_daily ADD COLUMN IF NOT EXISTS amount numeric(20,2)")


def downgrade() -> None:
    op.execute("ALTER TABLE ths_concept_daily DROP COLUMN IF EXISTS amount")
