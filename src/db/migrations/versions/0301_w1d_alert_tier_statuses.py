"""0301 · `alert_history.delivery_status` CHECK 加 `routed_panel` / `routed_file` —— DEC-287 G-1 飞书三档路由(纯 expand · 铁律 35)

三档(`src/feishu/tiers.py` 单一真相):phone 照推飞书;panel 只进面板 + 作战台事件流;file 只进文件 / 日报。
后两档**不推飞书,但每张照落 `alert_history`**(红线 9 · v7.1 #3:换载体不砍数量)——台账要能说出「这张卡去了哪档」,
记成 `sent` 是撒谎(没推)、记成 `digest_only` 会和「同日降频收敛」混为一谈 ⇒ 两个新结局词。

部署顺序无硬依赖(0293 `deferred_ai` 事故的疫苗):代码先上而本迁移未跑 ⇒ `alerts._persist_alert_attempt`
把被 CHECK 拒的 routed 行**回落成 `digest_only` 再写一次**(结局词进 error_detail),行不丢、事件流照样唤醒;
迁移先跑而代码未上 ⇒ 新值无人写。

⚠️ revision 链:0301 挂在 W1-A 0297 之后(D.12 H5 · 防 Multiple heads);0302 → 0301 · 0303 → 0302。

Revision ID: 0301
Revises: 0297
Create Date: 2026-10-14
"""

from __future__ import annotations

from alembic import op

revision = "0301"
down_revision = "0297"
branch_labels = None
depends_on = None

# 0293 之后的形态(九值)
_OLD = (
    "sent",
    "failed_permanent",
    "failed_unexpected",
    "digest_only",
    "queued_transient",
    "queued_breaker_open",
    "failed_window",
    "failed_retries",
    "deferred_ai",
)
_NEW = (*_OLD, "routed_panel", "routed_file")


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
    # 回滚:两档行改记 digest_only(没推飞书 · 语义最近)再收紧
    op.execute(
        "UPDATE alert_history SET delivery_status = 'digest_only' "
        "WHERE delivery_status IN ('routed_panel', 'routed_file')"
    )
    op.execute(
        "ALTER TABLE alert_history DROP CONSTRAINT IF EXISTS ck_alert_history_delivery_status"
    )
    op.execute(
        "ALTER TABLE alert_history ADD CONSTRAINT ck_alert_history_delivery_status "
        f"CHECK (delivery_status IN ({_lst(_OLD)}))"
    )
