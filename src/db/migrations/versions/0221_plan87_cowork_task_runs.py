"""0221 · PLAN 8.7:`cowork_task_runs` 状态机表 —— 一晚的死活现在有一张账

Revision ID: 0221
Revises: 0220
Create Date: 2026-09-03

## 治什么(lane-L6 Q3)

「某个 Cowork 任务昨晚到底跑没跑成」这件事,现在分散在**四处各半份账**:

| 载体 | 它知道什么 | 它不知道什么 |
|---|---|---|
| Layer2 `lastRunAt` | fire 过没有 | 跑完没有 / 为什么没跑 |
| 会话 json 的 `error` 串 | 死因原文 | 该不该 fire / 有没有自愈 |
| `COWORK_OUTPUTS_DIR` 产物文件 | 产出落没落盘 | 没落盘是死了还是慢了 |
| `var/outputs/cowork_death_ledger.jsonl` | 死亡事件流水 | 「该跑而没跑」那一类(它只记死亡不记缺席) |

⇒ 三类判读只能靠翻卡 / 翻 JSONL:**`self_healed` 率**、**「单周 ≥3 次」**、**停摆窗内的死活**。
而 18:20 日报现在是从 `alert_history`(**卡**)反推运维健康 —— 卡是**通知**不是账本:
合并过的卡、被 digest 收敛掉的卡、推送失败的卡,在那里都不留痕。

## 表设计的三个决定(每个都有理由,不是默认值)

1. **唯一键 `(task, expected_day)` 而不是 `(task, fired_at)`** ——
   问的是「**这一天该跑的那次**跑成了吗」,不是「有几次 fire」。
   ⚠️ `expected_day` = **fire 期望所在的北京日**,不是 checkpoint 当日,也不是机器本地日。
   这一条是 `funnel_jobs.py:1913-1919` 那段 2026-08-11 血泪注释守着的东西:
   `dossier_pipeline_rush` cron `20 0 * * *` 按机器本地(本地)解析 = 北京**前一日** 22:20,
   产物按 fire 当日北京日期命名 ⇒ 用 checkpoint 当日去 glob **永不命中** ⇒ 当日每个
   checkpoint 都假告警(08-11 实测 6 次,而 pipeline 实际健康)。**两个写方必须用同一个基准。**

2. **`run_verdict` 不上 DB CHECK** —— 值域用 Python 常量 `RUN_VERDICTS` 管。
   理由:这张表的用途是**观察**运维形态,而形态还在长(`silent_no_output` 是 PLAN 1.11 才加的
   第三态)。CHECK 会让「发现一种新死法」变成一次迁移,而那正是它最该被记下来的时刻。
   ⚠️ 代价写明:值域漂移只有 Python 侧守得住;读方按值枚举时必须容未知值(降级不报错)。

3. **`session_id` 可空且不做 FK** —— 「该跑而没跑」那一类**根本没有 session**。
   把它做成必填会逼写方编一个 id,而缺席正是本表要记的一类事实。

## 铁律 33:纯新表,无挂 view ⇒ N/A。铁律 35:纯 expand,旧链零感知(两个 job 只增写不改判)。

## 真测验证

```sql
SELECT count(*) FROM cowork_task_runs;
SELECT conname FROM pg_constraint WHERE conrelid='cowork_task_runs'::regclass;
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0221"
down_revision = "0220"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cowork_task_runs",
        sa.Column("run_id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("task", sa.Text, nullable=False, comment="Cowork 任务名(Layer2 name)"),
        sa.Column(
            "expected_day",
            sa.Date,
            nullable=False,
            comment=(
                "fire 期望所在的**北京日** —— 不是 checkpoint 当日、不是机器本地日。"
                "跨日任务(cron 按本地解析落到北京前一日)靠它对齐;两个写方必须同基准。"
            ),
        ),
        sa.Column("fired_at", sa.TIMESTAMP(timezone=True), nullable=True, comment="真 fire 时刻"),
        sa.Column(
            "output_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
            comment="产物落盘时刻 · NULL = 至今没见到产物",
        ),
        sa.Column("error", sa.Text, nullable=True, comment="死因原文(会话 json 的 error 串)"),
        sa.Column(
            "run_verdict",
            sa.Text,
            nullable=False,
            comment=(
                "值域见 src/db/cowork_task_runs.RUN_VERDICTS · **刻意不上 CHECK**"
                "(形态还在长,发现新死法不该变成一次迁移)· 读方须容未知值"
            ),
        ),
        sa.Column("cause", sa.Text, nullable=True, comment="机械归因(quota / session / …)"),
        sa.Column(
            "self_healed",
            sa.Boolean,
            nullable=True,
            comment="次日回扫定案 · NULL = 还没回扫过(与 False「回扫过且没自愈」严格区分)",
        ),
        sa.Column("session_id", sa.Text, nullable=True, comment="可空:『该跑而没跑』没有 session"),
        sa.Column("detail", JSONB, nullable=True),
        sa.Column("recorded_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
        comment="Cowork 任务一晚死活的状态机表(PLAN 8.7 · 治「四处各半份账」)",
    )
    op.create_unique_constraint(
        "uq_cowork_task_runs_task_day", "cowork_task_runs", ["task", "expected_day"]
    )
    op.create_index(
        "ix_cowork_task_runs_day_verdict", "cowork_task_runs", ["expected_day", "run_verdict"]
    )


def downgrade() -> None:
    op.drop_index("ix_cowork_task_runs_day_verdict", table_name="cowork_task_runs")
    op.drop_constraint("uq_cowork_task_runs_task_day", "cowork_task_runs", type_="unique")
    op.drop_table("cowork_task_runs")
