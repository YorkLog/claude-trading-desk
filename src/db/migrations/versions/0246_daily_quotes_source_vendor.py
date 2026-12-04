"""0246 · `daily_quotes` 加 `source_vendor`(DEC-230 D1 · 2026-09-17)· **expand**

DEC-230 原则 1:每张表一个写方,行级 `source_vendor` 标来源。`daily_quotes` 是全系统唯一没有来源列的
行情主表 —— 此前 15:30 写方在 tushare 头 / 东财 / 新浪 / 腾讯补估值之间换头,**同一列前后几天是哪家
写的,表上看不出来**(`pe_static` 实测 09-10 与 08-26 两天各 ~4,090 行、其余天 0 行,就是换头留下的形状)。

- 只加可空列,不回填:本迁移之前的行保持 NULL(= 「DEC-230 之前 · 来源未逐行记录」),
  iFinD 单写方写入的行标 `ifind`,手动应急写入的行标 `tushare`(18:20 日报拉红)。
- `daily_quotes_qfq` 视图是**显式列清单**(不是 `SELECT *`)⇒ 加列不影响视图(铁律 33 不触发)。
- 铁律 35:纯 expand,旧写方不写该列照常工作,无需与代码原子部署。
"""

from __future__ import annotations

from alembic import op

revision = "0246"
down_revision = "0245"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE daily_quotes ADD COLUMN IF NOT EXISTS source_vendor text")


def downgrade() -> None:
    op.execute("ALTER TABLE daily_quotes DROP COLUMN IF EXISTS source_vendor")
