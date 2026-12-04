"""0132 · `alert_history.delivery_status` 增 `digest_only`(2026-08-15 · 阶段 0 C 项)

## 为什么需要第四个取值

DEC-171 决议 7 授权「合并同类运维告警为日度汇总卡」。合并意味着**有些告警不即时推**——
但它们**必须照样落台账**,否则:
- 汇总卡数不出「今天这件事其实报了 5 次」
- 台账从「投递审计」退化成「推送审计」,少掉的正是被合并那部分

原 CHECK 只允许 `sent / failed_permanent / failed_unexpected` 三态 ——
三个说的都是「推了,结果如何」,没有一个能表达「**按决议 7 收敛,故意没推**」。
拿 `sent` 顶替 = 台账说谎;不落库 = 汇总卡瞎。⇒ 加第四态。

🔴 `digest_only` **不是失败**:它是一次成功的**载体收敛**。统计投递健康度时应与 `sent` 同侧,
与两个 `failed_*` 对立(`ops_digest.read_alerts` 的 `n_undelivered` 已按此口径写)。

⚠️ 0132 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

from alembic import op

revision = "0132"
down_revision = "0131"
branch_labels = None
depends_on = None

_OLD = "'sent', 'failed_permanent', 'failed_unexpected'"
_NEW = "'sent', 'failed_permanent', 'failed_unexpected', 'digest_only'"


def upgrade() -> None:
    op.execute("ALTER TABLE alert_history DROP CONSTRAINT ck_alert_history_delivery_status")
    op.execute(
        "ALTER TABLE alert_history ADD CONSTRAINT ck_alert_history_delivery_status "
        f"CHECK (delivery_status IN ({_NEW}))"
    )


def downgrade() -> None:
    # 回滚前必须先把 digest_only 行归并成 sent,否则 CHECK 加不上(存量行会违约)
    op.execute(
        "UPDATE alert_history SET delivery_status = 'sent' WHERE delivery_status = 'digest_only'"
    )
    op.execute("ALTER TABLE alert_history DROP CONSTRAINT ck_alert_history_delivery_status")
    op.execute(
        "ALTER TABLE alert_history ADD CONSTRAINT ck_alert_history_delivery_status "
        f"CHECK (delivery_status IN ({_OLD}))"
    )
