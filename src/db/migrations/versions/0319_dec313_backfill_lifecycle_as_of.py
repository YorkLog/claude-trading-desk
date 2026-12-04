"""0319 · data:回填 `active_directions.lifecycle_as_of` = 夜里最后一次真写这个生命周期的日期(DEC-313 · 2026-10-29 独立评审 #3)

## 病

0318 只加列,存量方向 `lifecycle_as_of` 全是 NULL ⇒ 读方对**所有**方向印「无判断日期(过期)」(包括昨夜刚写过的),
当天 16:10 快照把它们全标 `stage_fresh=FALSE` ⇒ D8「ebb_tail 连续 10 交易日」平白少算一天。

## 回填口径(如实 · 不拿 `updated_at` —— 任何一次写都刷它)

写口写 `lifecycle_stage` 时同时落一行 `direction_stage_daily`(庭日 · `note='by <task>'`);16:10 快照行 `note='snapshot(0-LLM)'` 是照抄。
⇒ 判断日期 = **非快照行**里、生命周期与现值相同的最近一天。找不到 ⇒ 留 NULL(如实「无判断日期」)。
只填 NULL,不覆盖写口已记的日期;幂等。现查 @10-29:26 条带生命周期的方向全部找得到(active 10-24 ~ 10-28 · parked 09-21 ~ 10-24)。

Revision ID: 0319
Revises: 0318
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0319"
down_revision: str | Sequence[str] | None = "0318"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE active_directions ad
           SET lifecycle_as_of = src.d
          FROM (
                SELECT ad2.direction_key,
                       (SELECT max(s.trade_date) FROM direction_stage_daily s
                         WHERE s.direction_key = ad2.direction_key
                           AND s.note IS DISTINCT FROM 'snapshot(0-LLM)'
                           AND s.lifecycle_stage = ad2.lifecycle_stage) AS d
                  FROM active_directions ad2
                 WHERE ad2.lifecycle_stage IS NOT NULL AND ad2.lifecycle_as_of IS NULL
               ) src
         WHERE ad.direction_key = src.direction_key
           AND src.d IS NOT NULL
           AND ad.lifecycle_as_of IS NULL
        """
    )


def downgrade() -> None:
    # 数据回填不可区分(回填值与写口后来记的同形)⇒ 不回退;列本身随 0318 downgrade 删除
    pass
