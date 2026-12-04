"""0228 · expand:`hog_inventory_monthly` 加 `pork_price_yuan_kg` + 回填(#427 名实不符治本)

## 为什么

`pending_work #427`:`query_hog_inventory` 返回的 `sow_inventory_10k` / `slaughter_count_10k` /
`piglet_price` **三列 198 行全 NULL**,只有 `total_inventory_10k` 有值。

2026-09-08 真调 akshare 定位到**两件事,都与登记写的不同**:

**① 表里那一列灌的不是存栏,是猪肉批发价。**
job `fetch_hog_supply_monthly` 调 `ak.futures_hog_supply()` **不传 symbol**,而该接口的
默认维度是「猪肉批发价」(官方 docstring:玄田数据-供应维度 · symbol ∈ {猪肉批发价, 储备冻猪肉,
饲料原料数据, 白条肉, **生猪产能**, 育肥猪, 肉类价格指数, 猪粮比价})。
真调默认返 90 行 `date`/`value`,值 14.58 ~ 16.30 —— 那是**元/公斤的猪肉批发价**,
不是「万头」。全国生猪存栏量级是 43,680 万头,与 16.3 差四个数量级。
⇒ 表名说存栏、列名说月度、而灌的是**日频价格**(库内实测 `month_date` = 08-23 / 08-24 / 08-25 连续日)。
这与 `#403`(`get_hog_inventory` 描述写母猪存栏而实返 LH 仓单)是**同一件事的表侧**。

**② 「能繁母猪存栏在本系统内无库内来源」这条能力边界断言是错的。**
`ak.futures_hog_supply(symbol="生猪产能")` 真调返 **22 行 × 5 列**:
`周期` / **`能繁母猪存栏`** / `猪肉产量` / **`生猪存栏`** / **`生猪出栏`**,覆盖 2009 ~ 2025年10月
(最新:能繁母猪存栏 **3990.0 万头** · 生猪存栏 43,680 万头)。
⚠️ 它**滞后约 10 个月**(不是实时),但「滞后」与「没有」是两件事 ——
`MAP-DATA §5` 的纪律正是「**『拿不到』有保质期,引用前重测**」,这是第 4 例真调推翻。

## 改什么(expand · 铁律 35 · 只加列 + 回填 · 不动旧列不删)

1. `hog_inventory_monthly` 加 `pork_price_yuan_kg NUMERIC` —— 猪肉批发价的**正确落点**。
2. 回填:把现有 198 行的 `total_inventory_10k`(实为批发价)复制进新列。
3. 🔴 **把 `total_inventory_10k` 置 NULL** —— 它从来不是存栏。留着错值比空着坏得多:
   一个「有值的存栏列」会被下游当读数用,而空列至少会被当成源缺位如实处理
   (`MAP-DATA §5` 与 `#410` 同一条纪律:**别让「有表」被读成「有数」**)。
   置空后由同批改的 job 用 `symbol='生猪产能'` 的**真生猪存栏**重新灌。
4. 不动 `sow_inventory_10k` / `slaughter_count_10k` / `piglet_price` 的定义 ——
   前两列同批由 `生猪产能` 灌上;`piglet_price`(仔猪价)该源没有,**仍是源缺位**。

contract 不需要:没有旧列要删(`total_inventory_10k` 语义订正后继续用,只是换了真数据源)。

## 部署顺序(铁律 35 ②)

① `alembic upgrade head` → ② 无需重启 scheduler 即可,但改了 job 代码 ⇒ 仍按纪律
`pm2 restart china-invest-scheduler`(避开北京 09:15-15:10 / 20:00-20:35)→ ③ Cowork 重启
(`query_hog_inventory` / `get_hog_inventory` 的 description 同批改)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0228"
down_revision = "0227"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "hog_inventory_monthly",
        sa.Column(
            "pork_price_yuan_kg",
            sa.Numeric,
            nullable=True,
            comment=(
                "猪肉批发价(元/公斤 · 日频 · ak.futures_hog_supply 默认维度)。"
                "0228 之前这个序列被错灌进 total_inventory_10k(那一列名义是万头)"
            ),
        ),
    )
    # 回填:现有 198 行的 total_inventory_10k 实为批发价 ⇒ 搬到正确的列
    op.execute(
        "UPDATE hog_inventory_monthly SET pork_price_yuan_kg = total_inventory_10k "
        "WHERE total_inventory_10k IS NOT NULL AND pork_price_yuan_kg IS NULL"
    )
    # 🔴 置空错列:它从来不是存栏。有错值的列比空列坏 —— 空列会被如实当源缺位处理
    op.execute("UPDATE hog_inventory_monthly SET total_inventory_10k = NULL")
    op.alter_column(
        "hog_inventory_monthly",
        "total_inventory_10k",
        comment=(
            "生猪存栏(万头 · 源 ak.futures_hog_supply(symbol='生猪产能') 的「生猪存栏」列 · "
            "期末口径 · 滞后约 10 个月)。⚠️ 0228 之前此列错灌的是日频猪肉批发价,已搬走并置空"
        ),
    )
    op.alter_column(
        "hog_inventory_monthly",
        "sow_inventory_10k",
        comment=(
            "能繁母猪存栏(万头 · 源同上的「能繁母猪存栏」列)。⚠️ 0228 之前无任何写方 ⇒ 全 NULL;"
            "「本系统内无库内来源」那句断言 2026-09-08 已被真调推翻"
        ),
    )


def downgrade() -> None:
    # 可逆:把批发价搬回旧列(恢复 0228 之前的原样),再删新列
    op.execute(
        "UPDATE hog_inventory_monthly SET total_inventory_10k = pork_price_yuan_kg "
        "WHERE pork_price_yuan_kg IS NOT NULL"
    )
    op.drop_column("hog_inventory_monthly", "pork_price_yuan_kg")
