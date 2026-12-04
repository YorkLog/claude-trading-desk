"""0243 · `alert_history.delivery_status` CHECK 加 `failed_window` / `failed_retries` —— W1-3(2026-09-11 · AUDIT-2026-09-11 N1)

## 为什么需要这两个取值

`alerts._safe_send` 在入队那一刻写台账,daemon `feishu_retry` 的四个终态出口(delivered /
failed_window / failed_retries / failed_permanent)此前只写 SQLite 队列与 `undelivered.log`,
**不回写台账** ⇒ `query_pushed_cards`(DEC-209 专为「让 LLM 知道系统今天说过什么」而建)对超窗卡撒谎:
2026-09-11 14:01 两张「数据源全挂」P0 卡台账 `sent`,实为 `window_expired`(600s 超窗 · 断网)。

W1-3 让 daemon 按 `alert_key ∧ first_enqueued_at ± 60s` 回写终态 —— 而 CHECK 六值里没有
「超窗」与「重试用尽」两个终态,拿 `failed_permanent` 顶替 = 把「飞书当时不通」写成「这张卡本身发不出去」,
两者处置相反(前者补推 / 后者改卡)。⇒ 加两态。`delivered` 回写成 `sent`(「说过」口径不变,
`error_detail` 留 `delivered_by_retry`)。

expand only(与 0132 / 0242 同型)。
"""

from __future__ import annotations

from alembic import op

revision = "0243"
down_revision = "0242"
branch_labels = None
depends_on = None

# 0132 之后的形态(生产 2026-09-11 现查 pg_get_constraintdef 六值)
_OLD = (
    "sent",
    "failed_permanent",
    "failed_unexpected",
    "digest_only",
    "queued_transient",
    "queued_breaker_open",
)
_NEW = (*_OLD, "failed_window", "failed_retries")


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
    # 回滚前先把两个新终态归并成 failed_permanent,否则 CHECK 加不上(存量行会违约)
    op.execute(
        "UPDATE alert_history SET delivery_status = 'failed_permanent' "
        "WHERE delivery_status IN ('failed_window', 'failed_retries')"
    )
    op.execute(
        "ALTER TABLE alert_history DROP CONSTRAINT IF EXISTS ck_alert_history_delivery_status"
    )
    op.execute(
        "ALTER TABLE alert_history ADD CONSTRAINT ck_alert_history_delivery_status "
        f"CHECK (delivery_status IN ({_lst(_OLD)}))"
    )
