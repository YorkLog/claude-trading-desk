"""0204 · 撤掉 `t1_gene_daily.overhead_supply_pct` —— 它是 `winner_rate` 的纯派生

## 我建它,然后发现它已经存在了(如实记,不粉饰)

0203 建这一列时,我写的口径是「用 chip cost_5/15/50/85/95 五分位对现价插值取分位
⇒ 上方占比 = 100 − 分位」。**动手实现之前现查了一次真数据,发现口径重复**:

`chip_distribution_daily.winner_rate` **就是获利盘比例**(值域 0~100),
即「成本低于现价的筹码占比」⇒ **上方套牢占比 ≡ `100 − winner_rate`,一个恒等式。**

真数验证(2026-08-31 · `chip_distribution_daily` 最新日):

| code | close | cost_5pct | cost_50pct | winner_rate | 一致? |
|---|---|---|---|---|---|
| 688796 | 116.91 | **117.70** | 126.50 | **4.78** | 现价在 5% 分位**之下** ⇒ 获利盘近 0 ✅ |
| 688793 | 19.55 | 14.40 | **19.50** | **56.99** | 现价刚过中位 ⇒ 略过半 ✅ |
| 688798 | 62.51 | 52.80 | 56.00 | **79.07** | 现价远高于中位 ⇒ 高获利盘 ✅ |

## 为什么撤而不是留着

本项目已有明确先例,写在 `src/db/shortlist.py` 的 `COLUMNS` 注释里:

> ⚠️ **`breakeven_p` 刻意不建列**:p* = 1/(1+rr) 纯派生,可精确复算(**建列 = 复制数字会漂**)。

同理:留着这一列,系统里就有**两个数在说同一件事**,而它们由不同代码路径算出
⇒ 迟早对不上,且对不上的时候没人知道该信哪个(铁律 40.2 镜像对的成因)。
`t1_gene_daily` 本来就已经在存 `winner_rate` —— 读方要「上方压力」直接 `100 − winner_rate`。

🔑 **元教训**:我在 0203 的 docstring 里写了这一列的完整口径与理由,读起来很像已经想清楚了;
真正让它现形的是**动手前又现查了一次真数据**。铁律 36.3「造之前先搜」在这里的形态是:
**造一个新列之前,先问同一张表里已有的列是不是已经在答这个问题。**

## 未动的三列(它们是真的新)

`circ_mv_yi`(流通市值 · 表内原只有总市值)/ `seal_cost_yi`(实测封板成本)/
`hot_money_gene`(游资拉板基因)—— 三者在库里都没有等价物,保留。

DEC-208 · 2026-08-31
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0204"
down_revision = "0203"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("t1_gene_daily", "overhead_supply_pct")


def downgrade() -> None:
    op.add_column(
        "t1_gene_daily",
        sa.Column(
            "overhead_supply_pct",
            sa.Numeric(6, 2),
            nullable=True,
            comment="(0204 已撤 · 与 winner_rate 重复)上方套牢筹码占比 = 100 − winner_rate",
        ),
    )
