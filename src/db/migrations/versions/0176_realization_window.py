"""0176 · 兑现窗口三列(DEC-198 补时间维度 + DEC-128 三轨解除 · 用户 2026-08-29 拍板)

## 它治什么

`RR = (目标−入场)/(入场−止损)` **没有时间维度**。某股 XXXXXX 实测:
入场 24 / 止损 N / 目标 40 ⇒ **RR 4.44**,远超 core 线 3.0,闸门一路绿灯;
而同一笔在 60 / 250 / 500 天兑现,年化分别是 **+57% / +13.6% / +6.8%** ——
**RR 一动不动**。闸看不见这个风险,那正是「埋伏票买进去一直上下波动,
可能一个月到、也可能一年到」的机器侧成因。

## 三列

| 列 | 语义 |
|---|---|
| `realize_window_td` | 兑现窗口(**交易日**)· 从买入日起算,`1` = 次日兑现(A 股 T+1 下最短) |
| `realize_basis` | 兑现依据四选一 —— **谁来把价格推到目标** |
| `realize_deadline` | 到期日(= 决策日 + 窗口的自然日投影)· 时间止损扫描读它 |

`realize_basis` 词表 **= DEC-119 门槛① 原文的四类催化剂**,不新造:
`earnings_window`(业绩/预告窗)· `chain_leadlag`(产业链传导)·
`capital_accumulation`(**主力建仓完成** —— 用户说的(略))· `theme_ignition`(题材点火)。
那条门槛写了 82 天**从没被接线**,本迁移是它的兑现。

## 🔴 为什么 CHECK 只管词表,不管必填

`realize_window_td` / `realize_basis` 的**必填**是**买入侧**的闸(闸门 18 层),
不是全表约束 —— `observe` / `reject` / 成交事实回报(`decision_class='execution'`)
本来就不该被要求回答「谁来推」。**在 DB 层写 NOT NULL 会把诚实的 observe 也拒掉**,
那正是哲学第 7 条「不硬凑买入侧」要防的反面。

⚠️ **纯 expand**(铁律 35):只加列 + 只加词表 CHECK,既有行一个字不动 ⇒ 回滚安全。
⚠️ 铁律 33:`decisions` 带 3 个 view(`view_stocks_decisions` / `view_futures_decisions` /
`view_lh_decisions`),ADD COLUMN 后**必须 DROP + CREATE 重新展开 `SELECT *`**,否则
view 列定义停在建视图那一刻 ⇒ 下游 `query_decisions` 读新列会 `UndefinedColumn`
(0020→0022 已栽过一次,R4 Round 1 全 fail)。
"""

from __future__ import annotations

from alembic import op

revision = "0176"
down_revision = "0175"
branch_labels = None
depends_on = None

_BASES = ("earnings_window", "chain_leadlag", "capital_accumulation", "theme_ignition")
_BASES_SQL = ", ".join(f"'{b}'" for b in _BASES)

_TABLES = ("decisions", "trade_plans", "shortlist_daily")

# 铁律 33:decisions 的三个 view 必须随 ADD COLUMN 一起 DROP+CREATE(SELECT * 在建视图时展开)
# 🔴 domain 值**照生产真值抄**,不照视图名猜 —— 施工时先写了 `futures`,
#    现查真值是 `commodity_futures`,照猜的写会把期货视图**清空**而且不报错。
#    (`SELECT substring(pg_get_viewdef(...) from 'WHERE.*')` 一行就能核,别省这一步。)
_VIEWS = {
    "view_stocks_decisions": "stocks",
    "view_futures_decisions": "commodity_futures",
    "view_lh_decisions": "lh_pig",
}


def upgrade() -> None:
    for t in _TABLES:
        op.execute(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS realize_window_td integer")
        op.execute(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS realize_basis text")
        op.execute(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS realize_deadline date")
        op.execute(
            f"ALTER TABLE {t} ADD CONSTRAINT ck_{t}_realize_basis "
            f"CHECK (realize_basis IS NULL OR realize_basis IN ({_BASES_SQL}))"
        )
        op.execute(
            f"ALTER TABLE {t} ADD CONSTRAINT ck_{t}_realize_window "
            f"CHECK (realize_window_td IS NULL OR realize_window_td >= 1)"
        )
        op.execute(
            f"COMMENT ON COLUMN {t}.realize_window_td IS "
            f"'兑现窗口(交易日 · 从买入日起算 · 1=次日)· DEC-198 补时间维度 2026-08-29'"
        )
        op.execute(
            f"COMMENT ON COLUMN {t}.realize_basis IS "
            f"'兑现依据 = 谁来把价格推到目标(DEC-119 门槛① 四类催化剂原文)· "
            f"退出纪律跟它走,不跟持有周期走(DEC-128 三轨解除 2026-08-29)'"
        )
    # 铁律 33 · view 重建(不重建 ⇒ 新列不传播 ⇒ 下游 UndefinedColumn)
    for view, domain in _VIEWS.items():
        op.execute(f"DROP VIEW IF EXISTS {view}")
        op.execute(f"CREATE VIEW {view} AS SELECT * FROM decisions WHERE domain = '{domain}'")


def downgrade() -> None:
    # 🔴 顺序不可换:view 依赖这些列 ⇒ **先 DROP VIEW,再 DROP COLUMN,最后重建 VIEW**。
    #    施工时先写成「先删列再重建视图」,`alembic downgrade base` 当场炸
    #    `DependentObjectsStillExist`。铁律 33 只写了 upgrade 侧要重建 view,
    #    **downgrade 侧还要多一步「先拆」** —— 这一条以前没人写下来。
    for view in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {view}")
    for t in _TABLES:
        op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS ck_{t}_realize_basis")
        op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS ck_{t}_realize_window")
        op.execute(f"ALTER TABLE {t} DROP COLUMN IF EXISTS realize_window_td")
        op.execute(f"ALTER TABLE {t} DROP COLUMN IF EXISTS realize_basis")
        op.execute(f"ALTER TABLE {t} DROP COLUMN IF EXISTS realize_deadline")
    for view, domain in _VIEWS.items():
        op.execute(f"CREATE VIEW {view} AS SELECT * FROM decisions WHERE domain = '{domain}'")
