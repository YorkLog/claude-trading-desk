"""0315 · `chem_price_daily.freq` 放宽到 month(2026-10-23 · 用户拍板(略)· 纯 expand · 铁律 35)

## 为什么

停放方向 `defense_military_chain` 的证伪条款 ③「克拉克森新船价格指数连续 2 个月下行」自立条起「无 MCP 读口,无法结算」。
克拉克森指数 iFinD 没有(2026-10-23 超级命令网页版现查);同类的中国新造船价格指数 CNPI 在更但是**月频**,
而 0314 建表时 `freq` 只收 day / week ⇒ 放宽约束才能落库(写方 `src/fetch/ifind_chem_price_edb.py` 同批加 CNPI 一行)。

## 改动

只换 CHECK 约束(day / week → day / week / month),不动列、不动数据、无 view 依赖(铁律 33 不涉)。
部署顺序:迁移先跑而代码未上 ⇒ 约束更宽、无人写月频(无害);代码先上而迁移未跑 ⇒ 18:07 写方整批 upsert 被约束拒(软失败进日报)。
⚠️ SQL 里不用 ASCII 冒号与百分号。

Revision ID: 0315
Revises: 0314
Create Date: 2026-10-23
"""

from __future__ import annotations

from alembic import op

revision = "0315"
down_revision = "0314"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE chem_price_daily DROP CONSTRAINT IF EXISTS ck_chem_price_freq")
    op.execute(
        "ALTER TABLE chem_price_daily ADD CONSTRAINT ck_chem_price_freq "
        "CHECK (freq IN ('day', 'week', 'month'))"
    )
    op.execute(
        "COMMENT ON TABLE chem_price_daily IS "
        "'产品现货价(iFinD 经济数据库 · 化工 / 动力煤 / 存储 / 原药 / 新造船指数)· 写方 src/fetch/ifind_chem_price_edb.py 每日 18:07 · #949 · #992'"
    )


def downgrade() -> None:
    op.execute("DELETE FROM chem_price_daily WHERE freq = 'month'")
    op.execute("ALTER TABLE chem_price_daily DROP CONSTRAINT IF EXISTS ck_chem_price_freq")
    op.execute(
        "ALTER TABLE chem_price_daily ADD CONSTRAINT ck_chem_price_freq CHECK (freq IN ('day', 'week'))"
    )
