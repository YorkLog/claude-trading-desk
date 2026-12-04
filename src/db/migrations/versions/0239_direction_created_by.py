"""方向立项者血缘 —— `pending_work #498`(2026-09-09)

## 病:「这条方向是谁立的项」库里答不出

`upsert_active_direction` 的 `ON CONFLICT DO UPDATE` 里写着
`source_task = EXCLUDED.source_task` —— **每晚研判场 update 一次就覆写一次**。
⇒ 现查 11 条 `active` 方向的 `source_task` **全部 = `mainline_review`**,
7 条 `retired` 里留着 `industry_chain_research`;差别不是立项者不同,
是 active 那些每晚被覆写、retired 那些冻在最后一个写方上。

后果:①「周日正研立的项 vs 每晚研判场新簇位立的项」两条通道的产出**无法分开度量**
(DEC-218 D8 的方向预判记分卡要按通道看);② 讲解 / 审计只能靠 `created_at` 那天谁在跑
去反推,而**那是推测不是记录**。

## 治法:新开 INSERT-only 一列,不动既有列的既有读方

`created_by` 只在 INSERT 时写、UPDATE 永不碰(SQL 里那一行 `DO UPDATE SET` 根本不存在
⇒ 由语句形状保证,不靠注释守)。`source_task` 语义**保持不变**并在列注释里写死
它答的是「最后一个写方」——它对「今晚是谁在维护这条方向」仍然是有用的,
病在于**它被当成了立项者**,不在于它本身。

## 存量为什么不回填(而不是拿 source_task 顶上)

`retired` 那 7 条的 `industry_chain_research` **同样是最后一个写方**(退役由周日正研执行),
不是立项者;`active` 那 11 条的真值已被覆写掉。全库没有任何表记过 `source_task` 的历史
(`direction_stage_daily` 快照不含该列)⇒ **一条都不可恢复**。
⇒ 存量一律 NULL = 「这条的立项者已经查不出来了」,
与「查了、是 mainline_review」在列上分得开(本项目一贯的三态口径)。
拿 `source_task` 回填 = 把一个已知不可信的值写成记录,那正是本条要治的病。

Revision ID: 0239
Revises: 0238
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0239"
down_revision = "0238"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "active_directions",
        sa.Column(
            "created_by",
            sa.Text(),
            nullable=True,
            comment=(
                "立项者(哪个任务**新建**了这条方向)· **只在 INSERT 时写,UPDATE 永不碰**。"
                "NULL = 本行建于本列上线之前,立项者已不可恢复(不是「没有立项者」)· "
                "`pending_work #498`"
            ),
        ),
    )
    # `source_task` 的语义订正:它一直是「最后一个写方」,只是名字读起来像立项者。
    # 写进列注释而不是只写在某份文档里(铁律 45.5:注释要写在会被读到的地方)。
    op.execute(
        "COMMENT ON COLUMN active_directions.source_task IS "
        "'最后一个写方(每晚研判场 upsert 会覆写)· ⚠️ **不是立项者** —— 立项者看 created_by'"
    )


def downgrade() -> None:
    op.execute("COMMENT ON COLUMN active_directions.source_task IS NULL")
    op.drop_column("active_directions", "created_by")
