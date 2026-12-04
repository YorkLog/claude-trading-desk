"""0205 · DEC-208 contract 段:drop `decisions.kelly_fraction` / `decisions.kelly_leverage_applied`

## 为什么现在才 drop(铁律 35 expand/contract)

DEC-208 第三批(2026-08-31)把凯利彻底移除:Pydantic 入参、INSERT、`_DECISIONS_INSERT_COLUMNS`、
`query_decisions` 读面全删 —— 那是 **expand 段的「停写」**。两列本身按铁律 35 必须等
「运行中的代码都不再写它」之后单独 drop:调度器 08-31 21:26 重启、MCP 服务器 09-02 04:17 全部重启
(`pending_work#320` 的触发条件),否则旧 record_decision 进程仍 INSERT 这两列 ⇒ `UndefinedColumn`
⇒ 重演 2026-06-15 事故 A(15h40m 全失败 · 丢 6 决策)。

施工位:PLAN-2026-09-02 1.19 · 拍板记录 DEC-210(附:#320 结项)。

## drop 前的历史真值(不静默丢历史 · #320 明令)

`kelly_leverage_applied` 全表 NULL(0 行非空)。`kelly_fraction` 非空 **2 行**(2026-09-02 现查):

| decision_id | kelly_fraction |
|---|---|
| 3f7198a6-2698-47c6-97cf-ba10d02bbbb5 | 0.0300 |
| d064a30a-51bd-46d7-a09d-83a2189f76fd | 0.0200 |

两行都是 2026-08-05 之前的旧行;凯利公式随 DEC-198 退役后这两个数不再进任何读方。
要考古就看本 docstring,不必回滚。

## 视图(铁律 33)

`view_stocks_decisions` / `view_futures_decisions` / `view_lh_decisions` 都是 `SELECT * FROM decisions`
在 CREATE 时展开的列表,**依赖这两列** ⇒ PG 不允许直接 drop。顺序:先 DROP 三视图 → drop 两列 →
CREATE 三视图(与 0161 同一套 `_VIEWS` 定义)。downgrade 对称。

`_DECISIONS_INSERT_COLUMNS` 08-31 已不含这两列,`test_dec132_schema_parity` / `test_decisions_view_table_parity` 照守。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0205"
down_revision = "0204"
branch_labels = None
depends_on = None

_VIEWS = {
    "view_stocks_decisions": "SELECT * FROM decisions WHERE domain = 'stocks'",
    "view_futures_decisions": "SELECT * FROM decisions WHERE domain = 'commodity_futures'",
    "view_lh_decisions": "SELECT * FROM decisions WHERE domain = 'lh_pig'",
}


def upgrade() -> None:
    for name in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {name}")
    # 0007 给 kelly_fraction 建的 CHECK 随列一起走;显式 drop(PG 本会级联,但 downgrade 要能对称重建,
    # 所以这里把它写出来 —— test_alembic_up_down 首跑正是被「0007 downgrade 找不到这个约束」打红的)
    op.execute("ALTER TABLE decisions DROP CONSTRAINT IF EXISTS ck_decisions_kelly_range")
    op.drop_column("decisions", "kelly_leverage_applied")
    op.drop_column("decisions", "kelly_fraction")
    for name, body in _VIEWS.items():
        op.execute(f"CREATE VIEW {name} AS {body}")


def downgrade() -> None:
    for name in _VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {name}")
    op.add_column(
        "decisions",
        sa.Column(
            "kelly_fraction", sa.Numeric(6, 4), nullable=True, comment="(已退役 · DEC-198/208)"
        ),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "kelly_leverage_applied",
            sa.Numeric(6, 4),
            nullable=True,
            comment="(已退役 · DEC-198/208)",
        ),
    )
    # 对称重建 0007 的 CHECK(它的 downgrade 会 drop 这个名字;缺了整条回滚链断在 0007)
    op.create_check_constraint(
        "ck_decisions_kelly_range",
        "decisions",
        "kelly_fraction IS NULL OR (kelly_fraction >= 0 AND kelly_fraction <= 1)",
    )
    for name, body in _VIEWS.items():
        op.execute(f"CREATE VIEW {name} AS {body}")
