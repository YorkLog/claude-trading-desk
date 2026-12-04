"""0220 · PLAN-2026-09-02 7.1 —— `decisions.realize_return / realize_alpha`(到期日 alpha · 买侧主尺)

## 它治什么(审计 M7 · lane-L7 F-05)

**尺子按标签选,而标签已经退役。** 现行 `_matched_alpha` 是
`core→t20_alpha / swing→t5_alpha / 其余→t1_alpha` —— 三轨标签是 DEC-128 时代的东西,
而 DEC-203 换了承诺语义、DEC-214 把 `core` 退成研究层词、下注层只剩 T≤10。
⇒ **一笔承诺 10 个交易日兑现的下注,被 t5 量;一笔承诺 3 日的,被 t1 量。**
审计原话:(略)。

治本 = **尺子等于承诺**:每笔按**它自己承诺的 `realize_window_td`** 算到期日超额,
承诺才第一次可被证伪(`winrate_strata:497` 的原话)。

## 为什么是新列,不是从三列里挑一个

PLAN 7.1 与 AUDIT §5.2 M7 治本② 都写「**到期日 alpha**(复用 tn 回填机制)」。
从 `{t1,t5,t20}` 里按窗挑最近的一档做不到「到期日」:T=7 的单只能挑 t5(短 2 日)或
t20(长 13 日),而 T≤10 世界里 13 日的噪声足以淹掉承诺窗内的信号。

## 为什么成对加两列(`realize_return` + `realize_alpha`)

照 `t1_return`/`t1_alpha` 的既有形态。`tn_returns_backfill:126-135` 的回填逻辑是
**先填 ret、benchmark 到位后自愈补 alpha** —— 两列一起判 `IS NULL` 才自愈
(`decisions.py:338-339`)。只加 alpha 一列的话这套解耦逻辑没法照搬,
benchmark 缺一天就会把那一笔永久留空而没有自愈路径。

## 🔴 铁律 33:decisions 带三个视图

`view_stocks_decisions` / `view_futures_decisions` / `view_lh_decisions` 都是
`SELECT * FROM decisions WHERE domain = '…'`,而 **`SELECT *` 在 CREATE 时就展开成列清单**
⇒ 只 ADD COLUMN 不重建视图,新列**不会**出现在视图里,而下游读它会 `UndefinedColumn`
(0020 栽过一次:R4 Round 1 全部 hard gate fail)。

⚠️ `domain` 值照 `0176` 抄(它自己记着:施工时先写 `futures`,现查真值是 `commodity_futures`,
照猜会把期货视图**清空而且不报错**)。

## 性质

纯 expand:加两列 nullable + 重建三视图。既有行不动,回填由
`tn_returns_backfill._refresh_decisions_realize_alpha` 每交易日 16:00 增量补。
downgrade 先 DROP VIEW 再 DROP COLUMN 最后重建 VIEW(顺序不可换 · 照 0176)。

施工序列:PLAN-2026-09-02 **7.1**(D 轮总控)· 治 AUDIT §5.2 **M7** · lane-L7 F-05。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0220"
down_revision = "0219"
branch_labels = None
depends_on = None

# 铁律 33:decisions 的三个 view 必须随 ADD COLUMN 一起 DROP+CREATE(SELECT * 在建视图时展开)
# 🔴 domain 值照 0176 的生产真值抄,不照视图名猜(0176 docstring 记着那次踩坑)
_VIEWS = {
    "view_stocks_decisions": "stocks",
    "view_futures_decisions": "commodity_futures",
    "view_lh_decisions": "lh_pig",
}

_RET_COMMENT = (
    "到期日裸收益 —— 从 decision_date 起走 realize_window_td 个交易日的个股收益(%) · "
    "PLAN 7.1 · 与 realize_alpha 成对(先填 ret,benchmark 到位后自愈补 alpha) · 2026-09-03"
)
_ALPHA_COMMENT = (
    "到期日超额(买侧主尺) —— realize_return 减同期沪深300 · 逐笔按**它自己承诺的** "
    "realize_window_td 算,不是固定 t1/t5/t20 · PLAN 7.1 治「尺子按已退役的三轨标签选」"
    "(AUDIT M7 · L7 F-05) · 🔴 读它之前先确认 realize_window_td 非空,"
    "空窗行(DEC-203 之前的历史行)本列恒 NULL 是预期不是缺陷 · 2026-09-03"
)


def _rebuild_views() -> None:
    for view, domain in _VIEWS.items():
        op.execute(f"DROP VIEW IF EXISTS {view}")
        op.execute(f"CREATE VIEW {view} AS SELECT * FROM decisions WHERE domain = '{domain}'")


def upgrade() -> None:
    op.add_column(
        "decisions",
        sa.Column("realize_return", sa.Numeric(), nullable=True, comment=_RET_COMMENT),
    )
    op.add_column(
        "decisions",
        sa.Column("realize_alpha", sa.Numeric(), nullable=True, comment=_ALPHA_COMMENT),
    )
    # 铁律 33:两列加完一次性重建三视图(SELECT * 需要重新展开)
    _rebuild_views()


def downgrade() -> None:
    # 🔴 顺序不可换:view 依赖这些列 ⇒ 先 DROP VIEW,再 DROP COLUMN,最后重建 VIEW
    for view in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {view}")
    op.drop_column("decisions", "realize_alpha")
    op.drop_column("decisions", "realize_return")
    _rebuild_views()
