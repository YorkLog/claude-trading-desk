"""批5 防遗忘机制 · 新表 `pending_work`(设计权威里的悬空承诺总账)

Revision ID: 0121
Revises: 0120
Create Date: 2026-08-10

⚠️ 批5 钦定(2026-08-10 · 用户拍板(略))· 重大变更需当场拍板
   施工权威 = FIXPLAN-2026-08-09 §2.10 · 范式来源 DEC-173 §16(判据下沉 → MCP 端出 → 必办队列捞)

## 治的病:带日期/带条件的承诺,写完就没有任何机制去捞它

`docs/audit/2026-08-09-full-audit/_PENDING-悬空待办总账.md` 机械抽出 **292 条**悬空待办,
其中 **B 类有明确日期 23 条 · C 类条件触发 14 条 = 37 条本来就能机器化提醒**,
而系统**一条都没在提醒**。

活体标本(本轮施工当场撞上的):`HARD_RULES §16 CAL-03` 由 DEC-144(2026-06-20)写下,
条文里自己写着「**4-6 周复评**」。2026-08-10 复核时已是**第 7 周**,复评从未发生 ——
而那条过期前提正在**压制 core/北极星最需要的 t20 长尺度证据**(真表 66 层里只有 4 层
`matured_n=0`,条文却写「所有层 =0」)。
⇒ 不是没人负责,是**没有任何东西会在到期那天把它端到人面前**。

## 为什么是新表而不是复用 decisions/reflections

这些条目**不是决策也不是教训**,是「某份设计文档在某个条件下答应要做的事」——
它的生命周期是 `到期 → 端出 → 办掉/作废`,与决策档案(不可变审计流水)语义不同。
复用会污染两边的统计口径(`decisions` 的胜率分母、`reflections` 的教训计数)。

## 状态机(刻意两段:detected → confirmed → 才进必办队列)

    detected  机器扫出来 / 首灌导入 —— **不进 daily_council 必办队列**
              (292 条一次端上桌 = 第一天就被忽略 = 又造一个没人看的东西)
    confirmed 周会批量确认过「这条确实还欠着」—— 到期后才进必办队列
    resolved  办掉(带 resolution 说明)
    dropped   评审判定不必办(带 resolution 说明)

## trigger_kind 四态

    date       有明确日期 → `due_date` 到了就端(B 类 23 条)
    condition  条件触发(数据成熟/阈值)→ `trigger_value` 写条件,周会人判(C 类 14 条)
    manual     待用户手动动作(A 类 17 条)
    none       无日期无条件 —— **永久悬空的主力**,只在周会露面,不设自动提醒
               (E 类 3 条 · 如实标 none 比假装挂个日期诚实)

## 幂等

`dedup_key` UNIQUE:首灌脚本可重跑不重复(source_doc + item 的稳定散列)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0121"
down_revision = "0120"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pending_work",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("dedup_key", sa.Text(), nullable=False, unique=True),
        sa.Column("item", sa.Text(), nullable=False),
        sa.Column("source_doc", sa.Text(), nullable=True),
        sa.Column("source_section", sa.Text(), nullable=True),
        sa.Column("trigger_kind", sa.Text(), nullable=False),
        sa.Column("trigger_value", sa.Text(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("owner", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="detected"),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "trigger_kind IN ('date','condition','manual','none')", name="ck_pending_work_kind"
        ),
        sa.CheckConstraint(
            "status IN ('detected','confirmed','resolved','dropped')",
            name="ck_pending_work_status",
        ),
        # date 型必须有 due_date,否则「到期提醒」永远不会响 —— 建表时就堵,别等运行时发现
        sa.CheckConstraint(
            "trigger_kind <> 'date' OR due_date IS NOT NULL", name="ck_pending_work_date_has_due"
        ),
    )
    # 必办队列的取数形状:confirmed ∧ date 型 ∧ 已到期
    op.create_index(
        "ix_pending_work_due",
        "pending_work",
        ["status", "trigger_kind", "due_date"],
    )
    op.create_index("ix_pending_work_status", "pending_work", ["status"])


def downgrade() -> None:
    op.drop_index("ix_pending_work_status", table_name="pending_work")
    op.drop_index("ix_pending_work_due", table_name="pending_work")
    op.drop_table("pending_work")
