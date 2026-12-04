"""MCP 工具真调健康台账 `mcp_tool_probe_log`(`pending_work#217`)

## 为什么要一张表,而不是只在日报打一行

`#217` 的原话是「一个上游坏掉的工具可以无限期停在工具面上、测试全绿、告警零响,
只有人 ad-hoc 撞上去才知道(#213 就是这么撞到的,**坏了多久无从考证**)」。

「坏了多久无从考证」这半句,光靠日报打一行是答不了的 —— 日报是当天快照。
要答它必须有 `last_ok_at`:**这个工具上一次真的返回过数据是什么时候。**

## 三态,不是两态(这是本表最重要的一列)

`status ∈ ok / broken / skipped`,`skip_reason` 必填于 skipped。
🔴 **`skipped` 不许渲染成 `ok`** —— `#217` 自己写的第二个陷阱:
「若某工具因缺 key/配额恒 skip,那一格必须报 skip 而不是 ok ——
『跳过』和『通过』在日报上长一样的话,这个检查器一年后就没人看了」。

## 写工具**按性质排除**,不是按成本排除

`record_*` / `manage_*` / `upsert_*` 这些真调会写进决策档案/预案/持仓 ——
排除它们的理由是**它们会改变系统状态**,与配额无关。
排除的那批照样进本表(`status='skipped'` · `skip_reason='write_tool'`),
⇒ 覆盖率分母里看得见它们,不会变成「我们有 187 个工具」的假象。

Revision ID: 0158
Revises: 0157
Create Date: 2026-08-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0158"
down_revision = "0157"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mcp_tool_probe_log",
        sa.Column("server", sa.Text(), nullable=False),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            comment="ok / broken / skipped · 🔴 skipped 不许在任何读方渲染成 ok",
        ),
        sa.Column("skip_reason", sa.Text(), nullable=True, comment="skipped 时必填:为什么没测"),
        sa.Column("error", sa.Text(), nullable=True, comment="broken 时的异常摘要"),
        sa.Column("rows", sa.Integer(), nullable=True, comment="返回条数(0 行不等于坏)"),
        sa.Column("elapsed_ms", sa.Integer(), nullable=True),
        sa.Column(
            "last_ok_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="上一次真返数据的时刻 —— **「坏了多久」只有这一列答得了**",
        ),
        sa.Column(
            "checked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("server", "tool"),
        comment="MCP 工具真调健康(pending_work#217)· 三态 ok/broken/skipped · 每日 18:05",
    )
    op.create_index("ix_mcp_tool_probe_status", "mcp_tool_probe_log", ["status"])


def downgrade() -> None:
    op.drop_index("ix_mcp_tool_probe_status", table_name="mcp_tool_probe_log")
    op.drop_table("mcp_tool_probe_log")
