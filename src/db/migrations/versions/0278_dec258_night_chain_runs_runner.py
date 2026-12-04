"""0278 · DEC-258:`night_chain_runs` 加 `runner` 列(纯 expand · 载体迁移账本分得清谁跑的)

## 为什么

2026-10-02 起 LLM 定时任务从 Cowork 本机任务搬到 Claude Code Desktop 本地定时任务(DEC-258);
90 天回滚窗内两套调度器都可能拉起同名任务。账本 `night_chain_runs` 一槽一行,此前不记「哪套跑的」——
迁移后首个开庭夜(10-07)的验收读数「三段 done 且 runner=claude_code」没有这一列就无从读。

## 改什么

- `runner text`(可空 · 值域 `src/scheduler/task_runner_registry.RUNNERS` = `cowork` / `claude_code` ·
  与 `verdict` 同款**刻意不上 DB CHECK**:形态还在长);
- 存量行回填 `'cowork'`(0222 建表到本迁移之间只有 Cowork 一种载体 · 不是猜,是事实);
- `verdict` 值域(Python 侧 `night_chain_status.VERDICTS`)同批加两值,本迁移只在注释里登记:
  `skipped_limit`(调度器因全局并发上限跳过这个槽 · 注册表 `recordedSkips[task].at` 对得上期望时刻)·
  `voided_carrier_incident`(载体事故 · 09-25 自动搬云 / 10-02 唤醒补火 · 人工写的终态,UPSERT 不许再降级)。

回滚:`downgrade` 删列;Python 侧读方对 NULL runner 容忍(印 `—`)。

Revision ID: 0278
Revises: 0277
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0278"
down_revision = "0277"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "night_chain_runs",
        sa.Column(
            "runner",
            sa.Text(),
            nullable=True,
            comment=(
                "哪套调度器拉起的这一槽(DEC-258 · 2026-10-02):cowork / claude_code · "
                "值域见 src/scheduler/task_runner_registry.RUNNERS · 刻意不上 CHECK · "
                "存量行回填 cowork(0222~0278 之间只有一种载体)"
            ),
        ),
    )
    op.execute("UPDATE night_chain_runs SET runner = 'cowork' WHERE runner IS NULL")


def downgrade() -> None:
    op.drop_column("night_chain_runs", "runner")
