"""0343 · 市场状态表两列停写:`market_state_daily.emergent_slots` / `watch_breadth` 放开非空(DEC-338)

## 为什么

DEC-338(夜里定战略 · 白天执行官下单)把冒头预案(夜里给盘中新冒出来的线预留的名额与首笔规则)与「盘中计划外线盯几条」整体退场:
作战计划写口停收冒头预案,盯盘面改由 `src/fetch/watch_surface.py::load_surface` 按当下最强的线定。
这两列就没有对象了 —— `src/fetch/market_state.py` 的两条写路(20:04 作业 `write_state` · 研判场裁定 `record_ruling`)都停算停写,
新行两列留空;原来的 NOT NULL 会让新行插不进去,所以放开。

## 做什么

| 对象 | 改动 |
|---|---|
| `market_state_daily.emergent_slots` / `watch_breadth` | `DROP NOT NULL` · 列注释写「DEC-338 起停写」 |
| `market_state_daily` 表注释 | 去掉「只管冒头名额与盯盘宽度」(改成现行:背景标签 · 不碰仓位与买不买 · 不定盘中盯谁) |

列留着、历史值不动、不删列(读方已清:`battle_plan_snapshot` 只读标签与裁定 · 盯盘面不读 · 证据包状态块不印)。
没有视图引用这两列 · 幂等。

downgrade:两列新行的空值先按旧判法回填(生效标签 = 研判场反驳给的 > 当天冰点 / 修复 > 平滑 > 当天 ·
档位表 = `market_state.EMERGENT_SLOTS` / `WATCH_BREADTH` 原值 · 认不出的标签按旧兜底 2 / 3),再恢复 NOT NULL;
列注释清空(0330 建表时这两列没有注释)、表注释改回 0330 原文。

Revision ID: 0343
Revises: 0342
Create Date: 2026-11-23
"""

from __future__ import annotations

from alembic import op

revision = "0343"
down_revision = "0342"
branch_labels = None
depends_on = None

_TABLE_COMMENT_NEW = (
    "市场两层状态(整链 1.3 · DEC-331 · DEC-338)· 机器标签说的是这一段(周 / 月级),不是明天 · 只作背景:"
    "不碰仓位与买不买,也不定盘中盯谁(盯盘面由当下最强的线定)· "
    "ruling = 研判场同意 / 反驳(MCP record_market_state_ruling)· 写方 src/fetch/market_state.py"
)
_TABLE_COMMENT_0330 = (
    "市场两层状态(整链 1.3 · DEC-331)· 机器标签说的是这一段(周 / 月级),不是明天 · 只管冒头名额与盯盘宽度,不碰仓位与买不买 · "
    "ruling = 研判场同意 / 反驳(MCP record_market_state_ruling)· 写方 src/fetch/market_state.py"
)
_COL_COMMENT = {
    "emergent_slots": (
        "🪦 DEC-338 起停写(迁移 0343 放开非空):原「今晚冒头预案名额」· 冒头预案随作战计划写口停收退场 · "
        "新行为空 · 迁移前的历史值不动 · 没有读方"
    ),
    "watch_breadth": (
        "🪦 DEC-338 起停写(迁移 0343 放开非空):原「盘中计划外线盯几条」· 盯盘面改由当下最强的线定(watch_surface.load_surface)· "
        "新行为空 · 迁移前的历史值不动 · 没有读方"
    ),
}
#: downgrade 回填用:旧档位表原值(= src/fetch/market_state.py 的 EMERGENT_SLOTS / WATCH_BREADTH · 迁移里写死,不 import 业务模块)
_OLD_SLOTS = {
    "inst_herd": (1, 2),
    "broad_bull": (1, 2),
    "rotation": (2, 3),
    "defense": (2, 3),
    "small_shrink": (2, 3),
    "ice": (3, 4),
    "repair": (3, 4),
}
#: 旧 `slots_for` 认不出标签时的兜底
_OLD_FALLBACK = (2, 3)


def _q(s: str) -> str:
    return s.replace("'", "''")


def _comment(target: str, text: str) -> None:
    # 文本里的半角冒号后面紧跟字符时,SQLAlchemy 会当成绑定参数 ⇒ 一律转义(同 0342)
    safe = _q(text).replace(":", chr(92) + ":")
    op.execute(f"COMMENT ON {target} IS '{safe}'")


def upgrade() -> None:
    for col, text in _COL_COMMENT.items():
        op.execute(f"ALTER TABLE market_state_daily ALTER COLUMN {col} DROP NOT NULL")
        _comment(f"COLUMN market_state_daily.{col}", text)
    _comment("TABLE market_state_daily", _TABLE_COMMENT_NEW)


def _backfill_case(idx: int) -> str:
    """旧判法的生效标签 → 档位值(idx 0 = 冒头名额 · 1 = 盯盘宽度)的 CASE 表达式."""
    label = (
        "CASE WHEN ruling->>'stance' = 'disagree' AND ruling->>'label' IS NOT NULL THEN ruling->>'label' "
        "WHEN machine_label IN ('ice', 'repair') THEN machine_label "
        "ELSE COALESCE(smoothed_label, machine_label) END"
    )
    whens = " ".join(f"WHEN '{k}' THEN {v[idx]}" for k, v in _OLD_SLOTS.items())
    return f"(CASE {label} {whens} ELSE {_OLD_FALLBACK[idx]} END)"


def downgrade() -> None:
    op.execute(
        "UPDATE market_state_daily SET "
        f"emergent_slots = COALESCE(emergent_slots, {_backfill_case(0)}), "
        f"watch_breadth = COALESCE(watch_breadth, {_backfill_case(1)}) "
        "WHERE emergent_slots IS NULL OR watch_breadth IS NULL"
    )
    for col in _COL_COMMENT:
        op.execute(f"ALTER TABLE market_state_daily ALTER COLUMN {col} SET NOT NULL")
        op.execute(f"COMMENT ON COLUMN market_state_daily.{col} IS NULL")
    _comment("TABLE market_state_daily", _TABLE_COMMENT_0330)
