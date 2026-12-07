"""0193 · DEC-204 · 人为停机登记口 `ops_pause`(治 watchdog 三天全假报)

## 病

2026-08-28/29/30 三天的 `cowork_stuck` 告警**全是误报** —— 用户手动关了庭/关了机,
而**系统里没有任何地方记录「人为关闭」**。30 日 `cowork_stuck` 共 **101 条**,
08-29 一天推 **8 次同一件事**(`deep_memo_batch` STUCK · 352min → 1312min),
每条标题都写着「今日已报仍未处置」还照推。

🔑 **代价不是烦,是 watchdog 的可信度被慢性侵蚀**(狼来了):
一个三天里 100% 误报的守护,下一次真报时没有人会当真。

## 治法 = 给「人为暂停」一个载体,而不是把 watchdog 调钝

调阈值 / 加静默窗都是**降低灵敏度**换安静 —— 那会连真卡死一起漏掉。
正确做法是让 watchdog 知道**这次没跑是人安排的**:有登记 ⇒ 不算异常;
没登记 ⇒ 照常报。灵敏度一点不降。

## 🔴 它不是静默(红线 9)

红线 9 禁的是**系统层时段静默**。本表记的是**人这一侧的安排**,而且:
- 暂停事实本身**照常进 18:20 日报**(「今天 X 个任务人为暂停 · 理由 Y · 到 Z 到期」)——
  它是该被看见的事实,不是被藏起来的事实;
- **必须带到期时刻**(DB CHECK 兜底),**不许无期** —— 无期暂停 = 永久静默,那才是违规;
- 到期自动失效,不需要谁记得取消(铁律 43.2:靠人记得取消 = 漏是必然的)。

Revision ID: 0193
Revises: 0192
"""

from __future__ import annotations

from alembic import op

revision = "0193"
down_revision = "0192"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ops_pause (
            id            bigserial PRIMARY KEY,
            task_name     text NOT NULL,
            -- '*' = 全部 Cowork 任务(整机关闭 · 最常见的一种)
            paused_from   timestamptz NOT NULL DEFAULT now(),
            paused_until  timestamptz NOT NULL,
            reason        text NOT NULL,
            declared_by   text NOT NULL,
            created_at    timestamptz NOT NULL DEFAULT now(),
            -- 🔴 不许无期:无期暂停 = 永久静默(红线 9)· 且窗口不许倒挂
            CONSTRAINT ck_ops_pause_window CHECK (paused_until > paused_from),
            -- 🔴 理由不许敷衍:一个字的理由等于没有理由,事后查不出当时发生了什么
            CONSTRAINT ck_ops_pause_reason CHECK (length(btrim(reason)) >= 4)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_ops_pause_window ON ops_pause (paused_until, task_name)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ops_pause")
