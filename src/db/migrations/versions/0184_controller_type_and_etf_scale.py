"""0184 · 实控人类型列 + ETF 规模列(pending_work#286 / #285 · 2026-08-30)

## 这两列为什么在同一个迁移里 —— 它们是**同一个 bug 的两个受害者**

`config/ifind_field_mapping.yaml` 的 `indicator_map` **键即 PG 列名**
(`ifind_supplement._upsert_rows` 第 321 行 `if k in all_cols` 按列名过滤)。
键跟真列名对不上 ⇒ **取回来的真值被静默丢掉**:任务返 `status=ok`、`upserted` 在涨、
行数在涨、所有检查全绿,**而内容列 0% 填充**。全表扫下来 11 张配置表里 10 张有这个错位。

其中两处**缺的是列本身**,不是改个键名能解决的,故立本迁移:

| 列 | 指标(2026-08-30 真调) | 为什么必须新增列而不是复用 |
|---|---|---|
| `actual_controller_snapshot.controller_type` | `ths_actual_controller_type_stock`(如「地方国资委」) | 表里最接近的是 `top1_holder_nature`,而它现存值是**「流通A股」= 股份类型**,不是股东性质 ⇒ 复用会把两个语义搅在一起 |
| `etf_fund_daily.fund_scale_yuan` | `ths_fund_scale_fund` = **N 元**(510300 @08-28) | 表里只有净值族(`unit_nav`/`cum_nav`),没有规模 |

## `controller_type` 与 `name` 的分工(实控人 ≠ 第一大股东)

`actual_controller_snapshot.name` 是**实控人名**(`l1_facts._SQL_CONTROLLER` 就是
`name AS controller_name` 读它),现状 **0% 填充**;`top1_holder_name` 是第一大股东,100% 填充。
两者常常不同 —— 某股实控人 = 贵州省人民政府国资委,第一大股东 = 茅台集团。
⇒ 本迁移**不动** `name` / `top1_holder_name`(键名订正在 yaml 里做),只补类型列。

## `fund_scale_yuan` 立刻解锁 ETF 申赎方向(`pending_work#285`)

**份额 = 规模 ÷ 单位净值 · Δ份额 = 净申购/净赎回** —— 增量资金方向的**直接观测**,
而不是从涨跌反推。`unit_nav` 本表已由 06:30 sina backfill 填到 **97.2%**,
⇒ 只差规模这一列,不需要新建 `etf_share_daily` 表(#285 原设想),也不需要第二个付费指标。

⚠️ **单位是元**(1089.24 亿 = 1.089e11),列名带 `_yuan` 就是防这个 ——
上一轮交接件专门警告过「别当成万元」。

⚠️ 旧配置写 `total_asset: ths_total_asset_fund  # ✅ HIT(基金规模)` —— 2026-08-30 真调
**返 None**,那条 ✅ 是假标注。真能用的是 `ths_fund_scale_fund`。

## 安全性

- 铁律 35 expand/contract:**纯 add column**,不改不删任何在用列 ⇒ 旧代码零影响
- 铁律 33:两表现查 `pg_views` 零依赖 view
- 两列均 nullable(拿不到就诚实留空,不补零 —— 哲学「数据缺位 C 折中分级」)

Revision ID: 0184
Revises: 0183
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0184"
down_revision = "0183"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "actual_controller_snapshot",
        sa.Column("controller_type", sa.Text(), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN actual_controller_snapshot.controller_type IS "
        "'实控人类型(ths_actual_controller_type_stock · 如「地方国资委」/「自然人」)。"
        "⚠️ 不是 top1_holder_nature —— 那一列现存值是「流通A股」= 股份类型。'"
    )
    op.add_column(
        "etf_fund_daily",
        sa.Column("fund_scale_yuan", sa.Numeric(), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN etf_fund_daily.fund_scale_yuan IS "
        "'基金规模 · 单位【元】(ths_fund_scale_fund)。份额 = fund_scale_yuan / unit_nav;"
        "Δ份额 = 净申购/净赎回 = 增量资金方向的直接观测(pending_work#285)。'"
    )


def downgrade() -> None:
    op.drop_column("etf_fund_daily", "fund_scale_yuan")
    op.drop_column("actual_controller_snapshot", "controller_type")
