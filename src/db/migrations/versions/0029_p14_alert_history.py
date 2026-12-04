"""批 4 P1-4 · alert_history 告警投递持久化表(2026-05-30 审计治本)

Revision ID: 0029
Revises: 0028
Create Date: 2026-05-30

⚠️ 2026-05-30 深度审计治本(docs/FULL-ISSUE-REPORT-2026-05-30.md · P1-4 · 红线 9 真实风险)
   真因 = src/feishu/alerts.py `_safe_send` 告警发送失败只 logger.error · 历史仅进程内存
   LRU + 日志。PG 真挂 + 飞书永久错并发时用户收不到任何告警(静默失败 · 违反红线 9)。

## 治本(本表 + alerts.py 改造)
   1. `_safe_send` 每次投递(send 成功/失败都落)写 alert_history 一行 ·
      与节流(进程内存 LRU `_last_alert_at`)解耦 · 提供 durable 投递审计。
   2. 连续 N 次失败再叠加带外兜底(OS 文件标记 · .state/alert_delivery_failures.json)·
      PG + 飞书同时挂时唯一可见信号(本表写不进时 OS 文件兜底)。

## Schema
   alert_history(id PK / alert_key / title / template / urgency /
                 delivery_status / error_detail / created_at)
   delivery_status CHECK ∈ {sent, failed_permanent, failed_unexpected}

## 铁律 33(view-table parity)不适用
   alert_history 是**新表** · 无任何 view 引用 · 故无需配套 refresh view。
   (grep "alert_history" src/db/migrations 仅本 migration 命中 · 0 view 依赖)

## 真测验证(post-upgrade)
```sql
SELECT column_name FROM information_schema.columns WHERE table_name = 'alert_history';
SELECT pg_get_constraintdef(oid) FROM pg_constraint
WHERE conname = 'ck_alert_history_delivery_status';
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

_DELIVERY_STATES = ("sent", "failed_permanent", "failed_unexpected")


def upgrade() -> None:
    states = ", ".join(f"'{s}'" for s in _DELIVERY_STATES)
    op.create_table(
        "alert_history",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("alert_key", sa.Text, nullable=False, comment="告警去重 key(同节流 alert_key)"),
        sa.Column("title", sa.Text, comment="告警卡标题"),
        sa.Column("template", sa.Text, comment="飞书卡模板(D/A/E)"),
        sa.Column("urgency", sa.Text, comment="urgent / normal"),
        sa.Column(
            "delivery_status",
            sa.Text,
            nullable=False,
            comment="sent / failed_permanent / failed_unexpected",
        ),
        sa.Column("error_detail", sa.Text, comment="失败时的 root_cause / 异常详情"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"delivery_status IN ({states})",
            name="ck_alert_history_delivery_status",
        ),
        comment=(
            "批 4 P1-4 · 告警投递历史(send 成功/失败都落 · 与节流进程内存解耦)· "
            "红线 9 兜底 · _safe_send 失败不再静默"
        ),
    )
    op.create_index(
        "ix_alert_history_created_at",
        "alert_history",
        [sa.text("created_at DESC")],
    )
    op.create_index("ix_alert_history_alert_key", "alert_history", ["alert_key"])


def downgrade() -> None:
    op.drop_index("ix_alert_history_alert_key", table_name="alert_history")
    op.drop_index("ix_alert_history_created_at", table_name="alert_history")
    op.drop_table("alert_history")
