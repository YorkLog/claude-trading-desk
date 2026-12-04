"""`hog_inventory_monthly` 两列给 iFinD EDB 头源 —— `pending_work #548`(2026-09-10 · DEC-216 ① 后半)

## 为什么加列而不是复用

akshare `futures_hog_supply(symbol='生猪产能')` 写的是能繁母猪 / 生猪存栏 / 生猪**出栏**三个绝对值
(`sow_inventory_10k` / `total_inventory_10k` / `slaughter_count_10k`);iFinD EDB 12 码里
与之对应的**绝对值码不在内**,有的是「定点屠宰企业**屠宰量**」(S002841990 · 万头 · 月)与
「生猪存栏**同比**」(S002955524 · % · 月)。屠宰量 ≠ 出栏量(一个是屠宰企业口径,一个是养殖端口径),
写进同一列 = 又一次口径混装(`pork_price_yuan_kg` 曾被写进「万头」列 · `#427` 的镜像)。
⇒ 各写各的列,`source` 标 `ifind:ths_edb` 开头表示该月行由 EDB 头源写过。

expand only · 与仍在跑的旧代码兼容(旧写方不认识这两列,照常写它自己的)。

Revision ID: 0241
Revises: 0240
"""

import sqlalchemy as sa
from alembic import op

revision = "0241"
down_revision = "0240"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "hog_inventory_monthly",
        sa.Column(
            "slaughter_volume_10k",
            sa.Numeric(),
            nullable=True,
            comment="全国定点屠宰企业屠宰量(万头 · 月)· iFinD ths_edb S002841990 · #548",
        ),
    )
    op.add_column(
        "hog_inventory_monthly",
        sa.Column(
            "total_inventory_yoy_pct",
            sa.Numeric(),
            nullable=True,
            comment="全国生猪存栏同比(% · 月)· iFinD ths_edb S002955524 · #548",
        ),
    )


def downgrade() -> None:
    op.drop_column("hog_inventory_monthly", "total_inventory_yoy_pct")
    op.drop_column("hog_inventory_monthly", "slaughter_volume_10k")
