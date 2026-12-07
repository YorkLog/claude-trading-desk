"""DEC-136 §8 / 审计批4 I3-03 步2 · DROP Hook-era 3 死列 + 铁律33 refresh 3 view

Revision ID: 0083
Revises: 0082
Create Date: 2026-06-16

⚠️ DEC-136 §8 + 审计批4 I3-03 钦定(2026-06-16 · 用户拍板)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-136-track-level-risk-enforce-2026-06-16.md §8
   + .claude/rules/development.md 铁律 33(refresh view)/ 铁律 35(expand/contract)

## 为什么(审计批4 I3-03 · expand/contract 步2 = contract 段)

routine_source / hook_source / multi_session_id 是 DEC-065 砍 81 Hook 后的半迁移残留
plumbing(永久 NULL · 零 caller 填 · 来源 alembic 0006 v7.1)。
- 步1(commit e8a668a · 2026-06-16 17:59)已从 record_decision.py 的 DecisionInput 字段 /
  入参 / INSERT SQL / _DECISIONS_INSERT_COLUMNS 一并停写(78 列 → 75 列)。
- 本步2 = contract:DROP 这 3 列 + DROP routine_source 索引(idx_decisions_routine_source · 0006 建)。

## ⚠️⚠️ 铁律35 contract 段「生产部署」前置硬门(0078 事故A 同向量 · 部署前必读)

DROP 列前**必须**坐实「运行中的 record_decision(Cowork app 沙箱实例)已停写这 3 列」:
- 判据 = Cowork app 已带 e8a668a(批4)代码重启 · 启动自检日志显示 **「record_decision schema
  自检通过 · 75 列全对齐」**(78→75 · 时间戳在 2026-06-16 17:59 之后)。
- 否则运行中的旧 78 列代码仍 `INSERT ... routine_source/hook_source/multi_session_id` →
  本 migration drop 后撞 `UndefinedColumn` → record_decision 全失败 = **重演 0078**
  (2026-06-15 事故A:0078 drop override 列 + Cowork app 未重启 → 丢 6 决策 / 停 15h40m)。

**禁止在 Cowork app 未带批4重启时对生产库 alembic upgrade 到 0083。**
生产部署门控记录见 docs/SYSTEM_NOW.md §5 + DEC-136 §8。测试库(china_invest_test)无此约束
(无运行中 MCP 写)· 可随时升。

## 铁律33(ADD/DROP COLUMN 到带 view 的表 · 同 migration DROP+CREATE 所有引用 view)

decisions 表有且仅有 3 个 `SELECT *` view(view_stocks_decisions / view_futures_decisions /
view_lh_decisions · 2026-06-16 全 migration grep 坐实无其它依赖)。PG 真核行为:CREATE VIEW
AS SELECT * 在 CREATE 时把 * 展开成显式列表存储 → 这 3 列是 view 的硬依赖 → 不先 DROP view
直接 DROP COLUMN 会被 PG 拒(dependent objects)。治本:DROP view → DROP 列 → CREATE view
重新展开 *(自动不含已 drop 3 列)。守护:tests/integration/test_decisions_view_table_parity.py
(parity superset 自动捕获漂移 + 本步专项断言 test_hook_era_dead_columns_dropped 核 3 列已从表/3 view 消失)。

配套 refresh 3 个 view · 参考 0022_dec076_refresh_decisions_views_after_0020.py。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0083"
down_revision: str | Sequence[str] | None = "0082"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 引用本表的 3 个 SELECT * view(domain 分流 · 0010 钦定语义)
_VIEW_DDL: tuple[tuple[str, str], ...] = (
    ("view_stocks_decisions", "stocks"),
    ("view_futures_decisions", "commodity_futures"),
    ("view_lh_decisions", "lh_pig"),
)
# Hook-era 死列(DROP 顺序与 0006 add 顺序相反 · 无强制依赖但保持对称)
_DEAD_COLS: tuple[str, ...] = ("multi_session_id", "hook_source", "routine_source")


def _drop_views() -> None:
    for view_name, _ in _VIEW_DDL:
        op.execute(f"DROP VIEW IF EXISTS {view_name}")


def _create_views() -> None:
    # SELECT * 重新展开当前 decisions 列(铁律33 · 避免 view 列定义陈旧)
    for view_name, domain in _VIEW_DDL:
        op.execute(f"CREATE VIEW {view_name} AS SELECT * FROM decisions WHERE domain = '{domain}'")


def upgrade() -> None:
    # 1 · DROP routine_source 索引(显式 · DROP COLUMN 本会级联 · 显式更可控 + 对称 downgrade)
    op.drop_index("idx_decisions_routine_source", table_name="decisions")
    # 2 · DROP 3 view(撤销 SELECT * 对全列的硬依赖 · 铁律33)
    _drop_views()
    # 3 · DROP 3 死列
    for col in _DEAD_COLS:
        op.drop_column("decisions", col)
    # 4 · CREATE 3 view 重新展开 *(自动不含已 drop 3 列 · 铁律33)
    _create_views()


def downgrade() -> None:
    # 反向 · 还原 3 列(类型同 0006)+ 索引 + refresh view
    _drop_views()
    op.add_column("decisions", sa.Column("routine_source", sa.String(50), nullable=True))
    op.add_column("decisions", sa.Column("hook_source", sa.String(100), nullable=True))
    op.add_column("decisions", sa.Column("multi_session_id", sa.String(100), nullable=True))
    op.create_index("idx_decisions_routine_source", "decisions", ["routine_source"])
    _create_views()
