"""0342 · expand:成员表补「同刻量比口径」一列 · 三张表 `cell_missing` 的保留键写进列注释(DEC-338)

## 为什么

第二波评审(`docs/audits/major-fix/reviews/W2a-review.md` B 节 · `W3-review.md`)核出:

- 成员表没有口径列,构建函数把「同刻累计量比用的是 20 日同刻还是时段剖面」塞进了 `cell_missing._basis`,
  而 `cell_missing` 的定义是「列名 → 缺失语义五值之一」—— 读口按列遍历时会把 `_basis` 当成一列去校,抛错。
  线表本来就有 `amount_ratio_basis`,成员表补一列对称的 `cum_vol_ratio_basis`。
- 两个包都往 `cell_missing` 里写了 `_why`(缺位的原始原因,比五值细:例如前向收益的 `no_adj_factor`)。
  这是有用的,留下,但要成文:`_why` 是唯一的保留键,值是「列名 → 一句原因」;读方遍历时跳过下划线开头的键。

## 做什么

| 对象 | 改动 |
|---|---|
| `line_member_tick.cum_vol_ratio_basis` | 加列(text · 可空) |
| `line_tick_5min` / `line_member_tick` / `opportunity_ledger_daily` 的 `cell_missing` | 只改列注释,写明保留键 `_why` |

expand-only(只加列、只改注释)· 三张表上都没有视图(0341 新建的表)· 幂等 · downgrade 只删本迁移加的列、注释改回 0341 的原文。

Revision ID: 0342
Revises: 0341
Create Date: 2026-11-23
"""

from __future__ import annotations

from alembic import op

revision = "0342"
down_revision = "0341"
branch_labels = None
depends_on = None

_WHY = (
    "JSON:列名 → 缺失语义五值之一(not_applicable / no_event / not_collected / true_zero / unknown)· "
    "唯一的保留键 `_why`:列名 → 一句更细的原因(例如 no_adj_factor · 涨停池快照过期)· 读方遍历时跳过下划线开头的键 · "
    "别的下划线键不许写"
)
_OLD_LINE = (
    "JSON:列名 → 缺失语义五值之一(not_applicable / no_event / not_collected / true_zero / unknown)"
)


def _comment(target: str, text: str) -> None:
    # 文本里的半角冒号后面紧跟字符时,SQLAlchemy 会当成绑定参数(实测:「:列名」)⇒ 一律转义
    safe = text.replace(":", chr(92) + ":")
    op.execute(f"COMMENT ON {target} IS '{safe}'")


def upgrade() -> None:
    op.execute("ALTER TABLE line_member_tick ADD COLUMN IF NOT EXISTS cum_vol_ratio_basis text")
    _comment(
        "COLUMN line_member_tick.cum_vol_ratio_basis",
        "同刻累计量比的口径 · same_time_20d 本票近 20 日同刻累计量均值 / profile 快照表历史不足 20 日时用的时段剖面口径 · "
        "那一格为空时本列也为空 · 与线表的 amount_ratio_basis 对称 · 迁移 0342 · DEC-338",
    )
    for table in ("line_tick_5min", "line_member_tick", "opportunity_ledger_daily"):
        _comment(f"COLUMN {table}.cell_missing", _WHY)


def downgrade() -> None:
    _comment("COLUMN line_tick_5min.cell_missing", _OLD_LINE)
    op.execute("COMMENT ON COLUMN line_member_tick.cell_missing IS NULL")
    op.execute("COMMENT ON COLUMN opportunity_ledger_daily.cell_missing IS NULL")
    op.execute("ALTER TABLE line_member_tick DROP COLUMN IF EXISTS cum_vol_ratio_basis")
