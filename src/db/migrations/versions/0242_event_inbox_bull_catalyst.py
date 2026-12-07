"""0242 · `event_inbox.event_type` CHECK 加 `bull_catalyst` —— `pending_work #332`(2026-09-11)

买入侧 event 腿(如 #1609 XXXXXX「涨价函出现」)此前没有任何判方:风险词表 `_WATCH_VOCAB` 装不下看多词,
往里塞会让一条利好推风险卡(`#239` 镜像)。现开第二条逐码**看多**词道(`kill_materialize._BULL_VOCAB` ·
`bull_keywords_by_code`),命中产 `bull_catalyst` 事件 → C 类信息卡(advisory · 不预授权买入)→ 14:00 尾盘槽
与当晚裁决庭段 0 消化。事件要落 `event_inbox`,CHECK 得认这个类型。

expand only(与 0209 同型)。

Revision ID: 0242
Revises: 0241
"""

from __future__ import annotations

from alembic import op

revision = "0242"
down_revision = "0241"
branch_labels = None
depends_on = None

# 0209 之后的形态(生产 2026-09-11 现查 pg_get_constraintdef 七值)
_EVENT_TYPES_OLD = (
    "position_move",
    "plan_move",
    "sector_spike",
    "cls_urgent",
    "policy_urgent",
    "realize_deadline",
    "plan_review",
)
_EVENT_TYPES_NEW = (*_EVENT_TYPES_OLD, "bull_catalyst")


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT IF EXISTS ck_event_inbox_type")
    op.execute(
        "ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type "
        f"CHECK (event_type IN ({_lst(_EVENT_TYPES_NEW)}))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM event_inbox WHERE event_type = 'bull_catalyst'")
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT IF EXISTS ck_event_inbox_type")
    op.execute(
        "ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type "
        f"CHECK (event_type IN ({_lst(_EVENT_TYPES_OLD)}))"
    )
