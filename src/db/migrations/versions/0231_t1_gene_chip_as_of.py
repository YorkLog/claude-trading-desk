"""t1_gene_daily 加 chip_as_of —— 让「行戳 D 内容 T−1」变成机器看得见的事实(`pending_work #484`)

## 病

`t1_gene_daily` 的行戳着 `trade_date = D`,而 `winner_rate` / `chip_range_pct` 这两个
**当日快照类**列的内容是 **T−1**:基因 job 排 17:40,而它的输入
`chip_distribution_daily` 真实落库时刻是 **19:41~19:44**(2026-09-08 现查近 8 个交易日,
逐日稳定;`limit_list_daily` 19:40)—— **job 比它自己的输入早两个小时**。

真核 002916 @2026-09-07:gene 行 `winner_rate=14.26` = chip **09-04** 的值,
而 09-07 真值 **50.94**(差 **36.7pp**)。当晚研判场据此写下「极致惜售无派发形状」,
而真值是获利盘 51% + 炸板 3 次 —— **读数方向相反**。

## 修

① job 17:40 → **19:50**(在 `tushare_supplement_evening` 19:40 之后、`redflag` 20:05 与
   证据包 20:15 之前);
② **本 migration**:加 `chip_as_of DATE` 记「这一行的筹码两列到底取的是哪一天」。

⚠️ **为什么两件都要做,只做 ① 不够**:①靠的是**排班顺序**,而排班顺序是一种约定,
不是一个判据 —— 哪天 chip 晚到 6 分钟,10 天回看窗会**静默**地又回退到 T−1,
形态与今天一模一样、同样不报错(铁律 43.1「读不到会报错,读到旧的不会」)。
② 把它变成一个**可被 SQL 一句话核对**的事实:`chip_as_of <> trade_date` 就是缺陷本身。

⚠️ **不回填历史行**:`gap_selfheal` 已写明 `t1_gene_daily` **不可自动补** ——
它的题材源 `ths_concept_member` 是**无 trade_date 的全量覆盖快照**,今天补 08-26
会把今天的题材写到 08-26 那一行上。⇒ 历史行 `chip_as_of` 留 NULL = **如实的「不知道」**,
不猜。新行从下一次 job 起有值。

无 view(现查 `pg_views` 依赖 `t1_gene_daily` = 0)⇒ 铁律 33 N/A;
只加列不删列 ⇒ 非 expand/contract(铁律 35)。

Revision ID: 0231
Revises: 0230
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0231"
down_revision = "0230"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "t1_gene_daily",
        sa.Column(
            "chip_as_of",
            sa.Date(),
            nullable=True,
            comment=(
                "本行 winner_rate / chip_range_pct 实际取自哪一天的 chip_distribution_daily 快照 - "
                "NULL = 0231 之前的历史行(不可回填 - 题材源是无 trade_date 的全量覆盖快照) - "
                "chip_as_of <> trade_date 即 pending_work #484 那个缺陷本身"
            ),
        ),
    )


def downgrade() -> None:
    op.drop_column("t1_gene_daily", "chip_as_of")
