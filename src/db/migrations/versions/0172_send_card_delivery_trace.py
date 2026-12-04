"""0172 · alert_history 放开两个「入队」投递态(ISSUE `#262` · send_card 全线留痕)

## 它治什么

`dispatch.send_card` 是**全系统 10 个模块**的推卡统一入口,而它**不落任何本地留痕**
⇒ 「这张卡到底推没推」只存在于飞书,PG 与本地都查不到。

**实证代价(2026-08-28)**:`eod_log` 想自证「今天零成交到底是没推卡、还是推了卡但没下单」,
**它查不了** —— 只能把两种相反的修法都写下来。最后是靠 `alert_history`(只覆盖告警路径)
才判出「卡二推了、尾盘腿从没推过」。

## 为什么要动 CHECK

`send_card` 有**四种结局**,而现有 `delivery_status` 词表只表达得了其中两种:

| 结局 | 现有词表 | 本次 |
|---|---|---|
| push 成功 | `sent` | 不变 |
| 永久错(凭据/4xx/超限)抛出 | `failed_permanent` | 不变 |
| **瞬时错 ⇒ 降级入队,daemon 接力** | ❌ 无 | `queued_transient` |
| **熔断打开 ⇒ 直接入队** | ❌ 无 | `queued_breaker_open` |

把入队记成 `sent` 会让台账**说谎**(卡还在队列里,台账说已送达);
记成 `failed_*` 同样错(它大概率会被 daemon 送出去)。两种入队必须各自可见 ——
`eod_log` 那次要区分的正是这一层。

⚠️ **纯 expand,无 contract**(铁律 35):只往 CHECK 的白名单里加值,
既有 1,448 行一个字不动,旧代码写旧值照样合法 ⇒ 回滚安全。
"""

from __future__ import annotations

from alembic import op

revision = "0172"
down_revision = "0171"
branch_labels = None
depends_on = None

_OLD = ("sent", "failed_permanent", "failed_unexpected", "digest_only")
_NEW = (*_OLD, "queued_transient", "queued_breaker_open")


def _set_check(values: tuple[str, ...]) -> None:
    op.execute(
        "ALTER TABLE alert_history DROP CONSTRAINT IF EXISTS ck_alert_history_delivery_status"
    )
    allowed = ", ".join(f"'{v}'" for v in values)
    op.execute(
        "ALTER TABLE alert_history ADD CONSTRAINT ck_alert_history_delivery_status "
        f"CHECK (delivery_status IN ({allowed}))"
    )


def upgrade() -> None:
    _set_check(_NEW)


def downgrade() -> None:
    # 回滚前先把新态归一到最接近的旧态,否则 CHECK 加不回去
    op.execute(
        "UPDATE alert_history SET delivery_status='failed_unexpected' "
        "WHERE delivery_status IN ('queued_transient','queued_breaker_open')"
    )
    _set_check(_OLD)
