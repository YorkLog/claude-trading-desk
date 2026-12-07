"""DEC-173 收尾批 E · 教训库分「真教训 / 机器观察 / 已证伪」三态

Revision ID: 0118
Revises: 0117
Create Date: 2026-08-09

⚠️ 用户 2026-08-09 提出:(略)
逐条排查 234 条的结论(全量真核 · 见 §审计):

| 标记 | 条数 | 占比 |
|---|---|---|
| 模板填空(踏空自动反思 · 无可迁移判断) | **187** | 80% |
| 归因指向**已 disable 的任务** | 147 | 63% |
| 前提就不成立(watch_add=观察,不执行本是常态) | 71 | 30% |
| **t20 已把「踏空」证伪**(该票后来跑输) | **48** | 21% |
| t20 还没回填就判了踏空 | 32 | 14% |
| **真教训(有机制 · 可迁移)** | **47** | **20%** |

## 为什么这是个真问题,不是洁癖

`query_reflections` 是**活的决策路径**在读:`daily_council` 段1 持仓法庭(逐 code 读)、
`skill-04` 决策确认最后一道门、`weekly_review` Phase 0.5。排序是
`confidence_1_10 DESC, created_at DESC`,而自动踏空条**固定写 confidence=7**
—— 于是 187 条「你当时该买的」稳定压在人写的机制级教训前面,被端到裁决庭面前。

其中 **48 条是事后被 t20 证伪的**(t5 涨 → 判踏空 → t20 反而跑输),
它们仍以「教训」身份、信心 7 在服役。这不是噪声,是**朝买入侧的系统性偏置注入** ——
跟哲学7 的反怯懦是两回事:反怯懦要的是「达标就别缩手」,不是「凡是涨过的都该买」。

## 治法(不动 DEC-128 A10 钦定的(略)本身)

A10 钦定的是**要度量踏空**,这条不动、继续写。改的是**它的身份与服役方式**:
- `status='observation'` —— 它是机器观察,不是教训;不再默认端给决策路径
- `status='falsified'` —— t20 反过来时如实标证伪,不是留着当教训
- `status='active'` —— 只有真教训(有机制、可迁移)以教训身份服役

expand-only(加列 + 默认值 + 回填),无 drop,无语义翻转;reflections 无 view 挂载
(0111 已注:query_reflections 直读表),故不涉铁律33 refresh view。
铁律35:今日 2026-08-09 为**非交易日窗口**,符合生产 migration 首选窗。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0118"
down_revision = "0117"
branch_labels = None
depends_on = None

_STATUSES = ("active", "observation", "falsified", "superseded")


def upgrade() -> None:
    op.add_column(
        "reflections",
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default="active",
            comment=(
                "教训身份:active=真教训(有机制可迁移 · 默认服役)/ "
                "observation=机器观察(踏空自动反思等模板条 · 不当教训端上桌)/ "
                "falsified=事后被 t20 证伪 / superseded=被后续教训取代"
            ),
        ),
    )
    op.add_column(
        "reflections",
        sa.Column(
            "status_note",
            sa.Text(),
            nullable=True,
            comment="改判理由(证伪必填 · 写清是被什么数据推翻的 · 不留空判)",
        ),
    )
    op.create_check_constraint(
        "ck_reflections_status",
        "reflections",
        f"status IN {_STATUSES}",
    )
    # 服役面索引:决策路径只取 active(排序仍 confidence DESC, created_at DESC)
    op.create_index(
        "idx_reflections_active",
        "reflections",
        ["status", sa.text("confidence_1_10 DESC"), sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("idx_reflections_active", table_name="reflections")
    op.drop_constraint("ck_reflections_status", "reflections", type_="check")
    op.drop_column("reflections", "status_note")
    op.drop_column("reflections", "status")
