"""0131 · `alert_history` 加正文 + 自证伪条件(2026-08-15 · 阶段 0 C 项)

## 为什么加 `body`(不是为了好看)

2026-08-15 施工时的真实遭遇:要查「cowork_stuck 一天报 5 次,报的是**哪个任务**」,
`alert_history` 里只有 `title` = 「⏳ Cowork 会话卡死/漏产 · 2026-08-15 · 1 任务」——
**任务名在 `info_lines` 里,而 info_lines 从来没被存过**。
⇒ 台账记了 1072 条告警,却回答不了「报的是什么」。只能绕去 pm2 日志,而日志里
`scan明细` 也只打 `flagged=1` 不打是谁 ⇒ **两条路都断**,最后靠手动重跑扫描函数才查出来。

这正是 DEC-173 §16「检出了但没人看得见」的又一实例:检出、推送、落库三步都做了,
唯独**没留下能诊断的那一段**。

## 为什么加 `falsify_condition`

告警报了没人判真假 ⇒ 假阳性率不可知 ⇒ 「这个告警该不该继续报」永远是拍脑袋。
本列存一条**机器可判的自证伪条件**,交给 0130 `verifiable_claims` 的 `alert` evaluator。
⇒ 这一列就是解开 A 项 `alert` claim 类型「⏸ 阻塞于 C」的那把钥匙。

## 🔴 一条本轮实测推翻的方案假设(留证,防后人重新发明)

`DESIGN-C` §「阶段0 第2/3条」写的治法是「`cowork_stuck` 假阳性 ⇒ **daily-cron 任务加交易日豁免**」。
**2026-08-15 数据不支持**:`overnight_sentinel` 在 08-08(六)/08-09(日) **都正常产了**
「非交易日 → 段0 判定即退」一行卡,而 08-15(六)fire 后 791 分钟**零产物**。
⇒ 今天这 5 张是**真阳性**;照方子加豁免会把它**静默掉**。
**真正的病是「同一件事一天报 5 次」,不是「报了不该报的事」。** 治法见 `src/fetch/ops_digest.py`。

⚠️ 0131 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0131"
down_revision = "0130"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "alert_history",
        sa.Column(
            "body",
            sa.Text,
            comment="卡片 info_lines 拼接正文 · 治「台账记了告警却答不出报的是什么」(0131)",
        ),
    )
    op.add_column(
        "alert_history",
        sa.Column(
            "falsify_condition",
            sa.JSON,
            comment="该告警的机器可判自证伪条件 → 喂 0130 verifiable_claims 的 alert evaluator · "
            "NULL = 该告警未声明可证伪条件(计入能力边界,不是错误)",
        ),
    )
    # 汇总卡按 (alert_key, 日) 聚合 —— 没有这条索引,日度卡每天全表扫 1000+ 行
    op.create_index(
        "ix_alert_history_key_day",
        "alert_history",
        ["alert_key", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_alert_history_key_day", table_name="alert_history")
    op.drop_column("alert_history", "falsify_condition")
    op.drop_column("alert_history", "body")
