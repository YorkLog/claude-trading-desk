"""0353 · expand:放过账加「哪本账」一列(派工单 E2 收尾 · DEC-341 · 2026-11-27)

## 为什么

展示面与记分侧都要把「放过」分到三本账(顺势 · 逆向 · 事件)里各记各的;放过账原来只有线键 / 事件号,分不了。

| 表 | 列 | 装什么 |
|---|---|---|
| `desk_pass_ledger` | `book` | trend 顺势 / contra 逆向 / event 事件 · NULL = 没标(历史行 · 推不出)· 写口 `desk_act(op='pass', book=…)`;没给 ⇒ 按事件推 |

expand-only:只加一列可空列 + CHECK。downgrade = 删这一列。

Revision ID: 0353
Revises: 0352
Create Date: 2026-11-27
"""

from __future__ import annotations

from alembic import op

revision = "0353"
down_revision = "0352"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE desk_pass_ledger ADD COLUMN IF NOT EXISTS book text")
    op.execute("ALTER TABLE desk_pass_ledger DROP CONSTRAINT IF EXISTS ck_desk_pass_book")
    op.execute(
        "ALTER TABLE desk_pass_ledger ADD CONSTRAINT ck_desk_pass_book "
        "CHECK (book IS NULL OR book IN ('trend', 'contra', 'event'))"
    )
    op.execute(
        "COMMENT ON COLUMN desk_pass_ledger.book IS "
        "'哪本账(派工单 E2 收尾 · DEC-341)· trend 顺势 / contra 逆向 / event 事件 · NULL = 没标(0353 之前的历史行 · 推不出)· "
        "写口 desk_act(op=pass, book=…);没给 ⇒ 按事件推:恐慌格 / 恐慌仓类 = contra · 盘中硬催化 catalyst_hit 与研究观察腿到价 = event · "
        "主动出手时点按它答的那一本 · 其余线 / 簇 / 板块事件 = trend · 推不出 ⇒ NULL · 读方 机会账 / 三本账各记各的账「放过」按它分'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE desk_pass_ledger DROP CONSTRAINT IF EXISTS ck_desk_pass_book")
    op.execute("ALTER TABLE desk_pass_ledger DROP COLUMN IF EXISTS book")
