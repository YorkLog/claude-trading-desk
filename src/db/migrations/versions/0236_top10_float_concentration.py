"""股权集中度补全 —— `pending_work #491`(2026-09-08)

## 病

`actual_controller_snapshot.top5_concentration_pct` 只有 **106 / 10,755** 行有值,
而那 106 行全部来自 2026-05-18 **一次 akshare 样本回填**;月更 iFinD 任务写的 10,314 行
`indicator_map` 未映射本列 ⇒ **股权集中度这个读数对 96% 的票不存在**,
而它是 kill 类事件(实控人变更 / 举牌 / 治理真空)的背景读数。

## 为什么**不**往 `top5_concentration_pct` 里塞数

真调之后口径对不上:
* iFinD `ths_bd` 侧四个猜测指标名(`ths_top_ten_shareholders_ratio_stock` 等)**全返 -4210**
  (= 指标不存在,与 `ths_listed_sector_stock` 同一种错码);
* **问财**给得出:`ths_wc('前十大流通股东持股比例合计')` 返 **5,569 行**(全市场)——
  但它是**前十大**,不是前五大。

🔴 **前十大才是交易所披露口径**(公司定期报告披露的是前十大股东 / 前十大流通股东);
「前五大」是那次 akshare 回填自己把 `stock_main_stock_holder` 前 5 行加总出来的**近似**。
把前十大的数塞进一个叫 `top5_` 的列 = 制造第二个口径分裂
(本轮 `#474` / 机器③ 治的正是这个)⇒ **新开一列,旧列留着并把边界写进注释**。

## 不是冻结快照(刚被 `p04273` 教育过,所以先验了)

XXXXXX:问财 **N** vs PG `top10_floatholders_periodic`(2026-06-30 期)**N**
—— 差 **Npp**;XXXXXX / XXXXXX 差 N / Npp,方向是**问财更新**(Q3 期 vs 库里 Q2 期)。
⇒ 是活数据不是冻结面。

## 覆盖面(为什么值得单开一列而不是复用现表)

`top10_floatholders_periodic` 有逐股东明细(含 `hold_change` 变动),但只覆盖
**403 只 / 5,056 行**;问财这一口覆盖 **5,569 只** = **14 倍**。
⇒ **比例**走本列(全市场),**变动**仍走那张明细表(403 只 · 读数面如实标覆盖边界)。

Revision ID: 0236
Revises: 0235
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0236"
down_revision = "0235"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "actual_controller_snapshot",
        sa.Column(
            "top10_float_concentration_pct",
            sa.Numeric(10, 4),
            comment=(
                "前十大流通股东持股比例合计(%)· 源 = iFinD 问财"
                "`前十大流通股东持股比例合计`(全市场 5,569 只)· #491"
            ),
        ),
    )
    op.alter_column(
        "actual_controller_snapshot",
        "top5_concentration_pct",
        comment=(
            "⚠️ 前 5 大集中度(%)· **只有 106 行有值且全部来自 2026-05-18 一次 akshare 样本回填** —— "
            "厂商侧没有「前五大」这个口径(披露口径是前十大),本列不再补数。"
            "要股权集中度请读 `top10_float_concentration_pct`(全市场)· #491"
        ),
    )


def downgrade() -> None:
    op.alter_column(
        "actual_controller_snapshot", "top5_concentration_pct", comment="前 5 大集中度 %"
    )
    op.drop_column("actual_controller_snapshot", "top10_float_concentration_pct")
