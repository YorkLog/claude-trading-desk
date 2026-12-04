"""三条空列/恒值列的写方治本 —— `pending_work #488`(2026-09-08)

## 台账说的 vs 真调结果

台账把这三条记成「**列级孤儿 = 在库没人用**」。真调之后**方向是反的**:
它们的病不是「没人读」,是**写方从没写过值**。给一个空列接读方,
只会造出一个永远不响的读数面(`stocks.forward_pe` 那个旧病的翻版)。

| 列 | 现状(2026-09-08 现查) | 真根因 | 处置 |
|---|---|---|---|
| `industry_flow_history.up_count/down_count` | 19,170 行 **0 非空** | 0015 注释写明源是 `stock_board_industry_summary_ths`,而生产 job **只调了 `stock_fund_flow_industry`**(那个接口 11 列里没有涨跌家数) | **补写方**(源真的供 · 90/90 板块名逐字对齐) |
| `consensus_history.rating_dist` | 11,697 行 **0 非空**(同表 `year_2027` 11,626 有值 ⇒ 单列没写) | 真调主源 `ak.stock_profit_forecast_ths`:只返 6 列 EPS 数字,**无任何评级字段** ⇒ **本源不供** | **换源现算**(PG `research_reports` 滚动 90 天) |
| `actual_controller_snapshot.controller_change` | 10,755 行 **0 行 True** | 唯一写过它的是一次 106 只票的回填脚本,里面**硬编码 `False`**;月更 iFinD 任务不映射本列,列上还挂 `server_default='false'` | **改成真派生**(与上一次快照的实控人名比对) |

## 本迁移做的三件

1. **`controller_change` 去掉 `server_default='false'`** ——
   这是本轮全域在治的机器①(缺失被渲染成确定答案)长在 DDL 上的那一处:
   「这只票**从没有过第二次快照,无从比较**」与「**比较过,没变**」此前是同一个值 `False`。
   去掉默认值之后 **NULL = 无从比较**,`False` = 真比较过且没变。
2. **加 `controller_prev_name`** —— 一个只写 `True` 的旗是**不可核的**
   (读到旗的人无法知道「从谁变成了谁」)。存上一次快照的实控人名,旗自证。
3. **列注释订正**(`rating_dist` 的窗口与来源 / `up_count` 的真实源接口)——
   注释是下一个人唯一会读的东西;不写清楚,同一个问题会被再问一次。

⚠️ **`top5_concentration_pct` 本迁移不动**(书面裁定见 docstring 末):
它 106/10,755 有值,那 106 行来自同一个 akshare 回填样本;iFinD 月更任务
`indicator_map` 未映射本列。**它不是本迁移的空列三条之一**,处置另行登记。

## 判据(能为假的数)

* `controller_change`:920212(`李良伟,赵庆福` ↔ `赵庆福,李良伟` = 纯排序噪声)**不许**亮旗;
  人工种一只真改名的票**必须**亮旗。
* `rating_dist`:近 90 天零研报的票必须是 **NULL 不是 `{}`**。

Revision ID: 0233
Revises: 0232
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0233"
down_revision = "0232"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1 · controller_change · 去 server_default(NULL = 无从比较)+ 订正注释
    op.alter_column("actual_controller_snapshot", "controller_change", server_default=None)
    op.alter_column(
        "actual_controller_snapshot",
        "controller_change",
        comment=(
            "实控人较上一次快照是否变更 · TRUE=变了 / FALSE=比过没变 / "
            "NULL=该 code 没有更早的快照,无从比较(#488:此前 server_default='false' "
            "把「无从比较」写成了「没变」)· 派生于 name 的排序归一比对"
        ),
    )
    # 2 · controller_prev_name · 让旗自证(变更前是谁)
    op.add_column(
        "actual_controller_snapshot",
        sa.Column(
            "controller_prev_name",
            sa.Text,
            comment="上一次快照的实控人名 · controller_change=TRUE 时用于自证(#488)",
        ),
    )
    # 3 · 列注释订正(下一个人唯一会读的东西)
    op.alter_column(
        "consensus_history",
        "rating_dist",
        comment=(
            "券商评级分布 {评级: 家数} · 源 = PG research_reports 滚动 90 自然日 · "
            "NULL = 窗内无带评级研报(不是「零家看多」)· 空串评级不计入分母 · "
            "⚠️ 与本表其余列(同花顺一致预期截面)provenance 不同 · #488"
        ),
    )
    op.alter_column(
        "industry_flow_history",
        "up_count",
        comment="行业内上涨家数 · 源 ak.stock_board_industry_summary_ths(#488 补写方)",
    )
    op.alter_column(
        "industry_flow_history",
        "down_count",
        comment="行业内下跌家数 · 源 ak.stock_board_industry_summary_ths(#488 补写方)",
    )


def downgrade() -> None:
    op.alter_column("industry_flow_history", "down_count", comment="下跌家数 · summary_ths")
    op.alter_column("industry_flow_history", "up_count", comment="上涨家数 · summary_ths")
    op.alter_column("consensus_history", "rating_dist", comment=None)
    op.drop_column("actual_controller_snapshot", "controller_prev_name")
    op.alter_column("actual_controller_snapshot", "controller_change", comment="实控人变更标志")
    op.alter_column("actual_controller_snapshot", "controller_change", server_default="false")
