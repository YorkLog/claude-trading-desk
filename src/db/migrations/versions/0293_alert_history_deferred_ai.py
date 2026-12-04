"""0293 · `alert_history.delivery_status` CHECK 加 `deferred_ai` —— DEC-283 R9 到价先交执行官(2026-10-11 合入前独立复核 P0-1)

到价的买入腿 / 向上兑现腿不推飞书,改写一行 `delivery_status='deferred_ai'` 进 `alert_history`(红线 9:到价一律进台账),
盘中作战台事件流(`scripts/desk/desk_events.py`)按这一行唤醒执行官。0292 漏放宽这条 CHECK ⇒ 写入被约束拒、
`_persist_alert_attempt` 吞掉异常 ⇒ 执行官永远不被唤醒,90 秒后才直推「AI 未回应」卡(R9 整条失效)。
测试盲区:conftest 全局 mock 了 `_persist_alert_attempt` ⇒ 演练测试从没真落过这一行(现已补真落库断言)。
"""

from __future__ import annotations

from alembic import op

revision = "0293"
down_revision = "0292"
branch_labels = None
depends_on = None

# 0243 之后的形态(八值)
_OLD = (
    "sent",
    "failed_permanent",
    "failed_unexpected",
    "digest_only",
    "queued_transient",
    "queued_breaker_open",
    "failed_window",
    "failed_retries",
)
_NEW = (*_OLD, "deferred_ai")


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute(
        "ALTER TABLE alert_history DROP CONSTRAINT IF EXISTS ck_alert_history_delivery_status"
    )
    op.execute(
        "ALTER TABLE alert_history ADD CONSTRAINT ck_alert_history_delivery_status "
        f"CHECK (delivery_status IN ({_lst(_NEW)}))"
    )


def downgrade() -> None:
    # 回滚:待判台账行改记 digest_only(没推飞书 · 语义最近)再收紧
    op.execute(
        "UPDATE alert_history SET delivery_status = 'digest_only' WHERE delivery_status = 'deferred_ai'"
    )
    op.execute(
        "ALTER TABLE alert_history DROP CONSTRAINT IF EXISTS ck_alert_history_delivery_status"
    )
    op.execute(
        "ALTER TABLE alert_history ADD CONSTRAINT ck_alert_history_delivery_status "
        f"CHECK (delivery_status IN ({_lst(_OLD)}))"
    )
