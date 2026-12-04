"""0211 · DEC-211 contract 段(PLAN-2026-09-02 2.15):drop `trade_plans.realize_window_td / realize_basis / realize_deadline`

## 为什么现在才 drop(铁律 35 expand/contract)

0176(DEC-203)给 `decisions / trade_plans / shortlist_daily` 三张表同批加了兑现三列。
`trade_plans` 那一份**从建列起就没有任何写方**(写侧 `record_trade_plan` 走 `trade_plans.upsert_plan`,
列清单里从来没有它们)—— 装了没通电的第二份真相。A 轮 0207 已把兑现承诺挂到 `holdings.realize_*`
(DEC-211 §1.2「兑现承诺挂持仓」),`decisions.realize_*` 仍是判断侧的单一来源,
`trade_plan_tools._decision_realize_window` 读的正是 `decisions.realize_window_td`。

**读方 grep(2026-09-03 现查)**:`grep -rn "realize_" src/db/trade_plans.py src/mcp_servers/trade_plan_tools.py`
零命中 `trade_plans` 上下文;全仓 `src/ scripts/ tests/` 无任何 `tp.realize_* / plans.realize_*` 读写。
**重启**:A 轮末 2026-09-03 00:35 `pm2 restart`(181 job)已过(SYSTEM_NOW);本列从未被任何进程 INSERT,
不存在「旧进程仍在写」的错位窗(与 0205 drop kelly 同型,更干净)。

## drop 前的历史真值(不静默丢历史)

生产 2026-09-03 现查:`SELECT count(*), count(realize_window_td), count(realize_basis), count(realize_deadline) FROM trade_plans`
= **85 / 0 / 0 / 0**。三列全表 NULL,没有任何一行可考古。

## 视图(铁律 33)

`pg_views.definition ~ 'trade_plans\b'` 零命中(0207 现查 + 本次复核)⇒ 配套 refresh **0 个 view**。
`decisions` 三视图不受本迁移影响(本迁移不动 `decisions`)。

## downgrade

对称:重建三列 + 两条 CHECK。`ck_trade_plans_realize_basis` 的表达式照 0207 的做法从
`ck_decisions_realize_basis` 读出来复用(枚举单一真相在 decisions · 0176 `_BASES`),本文件不写第二份四值列表。

施工序列:PLAN-2026-09-02 2.15(B 轮总控第一件事)· 设计 DEC-211 §1.2 · 0207 docstring 预告。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0211"
down_revision = "0210"
branch_labels = None
depends_on = None

_COLS = ("realize_window_td", "realize_basis", "realize_deadline")


def _fetch_constraint_def(conname: str) -> str:
    conn = op.get_bind()
    row = conn.execute(
        sa.text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = :n"),
        {"n": conname},
    ).fetchone()
    if row is None or not row[0]:
        raise RuntimeError(
            f"0211 downgrade: 找不到约束 {conname} —— realize_basis 枚举的单一真相在 decisions 表上(0176),"
            "没有它就不能给 trade_plans 重建镜像 CHECK;先核 decisions 表再回滚"
        )
    return str(row[0])


def upgrade() -> None:
    op.execute("ALTER TABLE trade_plans DROP CONSTRAINT IF EXISTS ck_trade_plans_realize_basis")
    op.execute("ALTER TABLE trade_plans DROP CONSTRAINT IF EXISTS ck_trade_plans_realize_window")
    for c in _COLS:
        op.execute(f"ALTER TABLE trade_plans DROP COLUMN IF EXISTS {c}")


def downgrade() -> None:
    op.execute("ALTER TABLE trade_plans ADD COLUMN IF NOT EXISTS realize_window_td integer")
    op.execute("ALTER TABLE trade_plans ADD COLUMN IF NOT EXISTS realize_basis text")
    op.execute("ALTER TABLE trade_plans ADD COLUMN IF NOT EXISTS realize_deadline date")
    basis_check = _fetch_constraint_def("ck_decisions_realize_basis")
    op.execute(f"ALTER TABLE trade_plans ADD CONSTRAINT ck_trade_plans_realize_basis {basis_check}")
    op.execute(
        "ALTER TABLE trade_plans ADD CONSTRAINT ck_trade_plans_realize_window "
        "CHECK (realize_window_td IS NULL OR realize_window_td >= 1)"
    )
