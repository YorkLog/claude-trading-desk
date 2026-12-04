"""0294 · `desk_offlist_proposals.failed_attempts`:清单外拍板码错码计数(ISSUE-1011E ② · DEC-283 R7 · 纯 expand · 铁律 35)

病:`verify_offlist_code` 错码只拒收、不计数 ⇒ 同一提议可以无限次猜码(6 位码 30 分钟里穷举不现实,但不该没有上限)。
治:同一提议错满 5 次作废(`desk_act.OFFLIST_MAX_FAILED`)。计数要有地方落 —— 表里现有列(哈希 / 摘要 / 到期 / 消费)
都不是计数语义,塞进去就是一列两义,故加这一列;「作废」不另加状态列:错满即把 `expires_at` 拉到当下(作废 = 立即过期),
核码 SQL 不必认新列。

部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ 计数写失败只记 warning,错码照拒(只是不计数);迁移先跑而代码未上 ⇒ 列恒 0 无人读。
存量:生产 2026-10-12 现查 0 行(DEFAULT 0 即对)。

铁律 33:`desk_offlist_proposals` 无 view 依赖(2026-10-12 生产 / 测试库现查 pg_depend 为空),不需 refresh。

Revision ID: 0294
Revises: 0293
Create Date: 2026-10-12
"""

from __future__ import annotations

from alembic import op

revision = "0294"
down_revision = "0293"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE desk_offlist_proposals ADD COLUMN IF NOT EXISTS failed_attempts smallint NOT NULL DEFAULT 0"
    )
    op.execute(
        "COMMENT ON COLUMN desk_offlist_proposals.failed_attempts IS "
        "'清单外拍板码错码次数(ISSUE-1011E ② · 写方 desk_act.verify_offlist_code 独立连接自提交 · "
        "错满 5 次即把 expires_at 拉到当下 = 作废)'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE desk_offlist_proposals DROP COLUMN IF EXISTS failed_attempts")
