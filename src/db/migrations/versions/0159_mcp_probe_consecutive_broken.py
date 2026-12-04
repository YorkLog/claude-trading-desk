"""`mcp_tool_probe_log` 加 `consecutive_broken`(单次抖动 ≠ 真坏 · 2026-08-18 自查)

## 为什么建完当天就要加这一列

0158 建表当天的实测数据直接推翻了第一版告警判据:

- probe 三轮读数 **broken 19 → 12 → 10**,而后两轮之间**没有任何代码改动** ——
  差异全部来自 em 反爬 / EIA `ReadTimeout` 这类**间歇性**故障。
- 第一版判据「`broken > 0` ⇒ urgent」⇒ **日报天天红**。
- 改成「近 3 天成功过而现在坏了 = 新坏」之后,当场抓到 2 条「新坏」——
  查出来是 `eia.get_eia_petroleum` / `get_eia_natural_gas`:
  **19:00 那轮还好好的,19:21 那轮超时**。那是网络抖动,不是故障。

⇒ 两版判据都会让这一格变成常态红,而**常态红与真故障在卡面上长得一模一样** ——
这正是 `pending_work#217` 自己写下的陷阱②(「跳过和通过长一样 ⇒ 一年后没人看」)的孪生形态。

## 这一列答的是「坏了几轮」,不是「坏没坏」

单次快照分不开「抖了一下」和「真断了」,因为**两者在一次探测里长得完全一样**。
唯一能分开它们的是**持续性**,而持续性需要跨轮次的状态 ⇒ 必须落一列。

判据因此变成:**连续坏 ≥2 轮 且 近 3 天成功过 = 新坏(拉红)**。
- 抖一下:`consecutive_broken = 1` ⇒ 不红,次轮自愈后归零
- 真断了:第二轮起 ≥2 ⇒ 红
- 长期坏:照列不红(归宿是台账,不是今晚的告警)

⚠️ 代价写明:**真故障会晚一轮(一天)才拉红**。这是有意的取舍 ——
一个每天都红的检查器,发现真故障的能力是 0;晚一天的检查器,能力是 1。

Revision ID: 0159
Revises: 0158
Create Date: 2026-08-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0159"
down_revision = "0158"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "mcp_tool_probe_log",
        sa.Column(
            "consecutive_broken",
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="连续判 broken 的轮数 · ok 或 skipped 时归零 · **单次抖动 ≠ 真坏**,拉红要 ≥2",
        ),
    )


def downgrade() -> None:
    op.drop_column("mcp_tool_probe_log", "consecutive_broken")
