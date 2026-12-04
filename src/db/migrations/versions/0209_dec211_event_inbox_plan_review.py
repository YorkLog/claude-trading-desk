"""0209 · DEC-211 §1.3 expand:`event_inbox.event_type` CHECK 加 `plan_review`(存活核「进庭必办」的载体)

## 为什么(W2-B 2026-09-02 开工现查)

DEC-211 §1.3 存活核判据表里「key_stocks 昨在今不在(轮出)」「资金轮出 · 论点证伪」两行的动作是
**进庭必办 `plan_survival_review`**,载体 = `event_inbox(event_type='plan_review')` + `query_pending_rulings` 新 kind。
生产现查 `ck_event_inbox_type` = 六值(`position_move / plan_move / sector_spike / cls_urgent / policy_urgent /
realize_deadline`,0178 放行 `realize_deadline` 后的形态),**没有 `plan_review`** ⇒ W2-B 2.8 的写路径与
W2-A 2.11 的读 kind 都会撞 CheckViolation。PLAN 2.5 列迁移时漏了这一值(2.8 行只写了「`event_inbox(event_type='plan_review')`」
没标 migration)—— 本文件补上,与 0207 同批 apply。

## 性质

纯 expand(铁律 35):只放宽 CHECK,既有行不动;downgrade 先清 `plan_review` 行再收回 CHECK(0178 / 0206 同款 ·
不先清行 ADD CONSTRAINT 当场炸)。`event_inbox` 无视图引用(2026-09-02 现查 `pg_views` 零命中)。

施工序列:PLAN-2026-09-02 2.8(W2-B 写)· 2.11(W2-A 读)· 迁移归总控(2.5 补遗)。
"""

from __future__ import annotations

from alembic import op

revision = "0209"
down_revision = "0208"
branch_labels = None
depends_on = None

# 生产 2026-09-02 现查 `pg_get_constraintdef('ck_event_inbox_type')` 的六值(0178 之后的形态)
_EVENT_TYPES_OLD = (
    "position_move",
    "plan_move",
    "sector_spike",
    "cls_urgent",
    "policy_urgent",
    "realize_deadline",
)
_EVENT_TYPES_NEW = (*_EVENT_TYPES_OLD, "plan_review")


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT IF EXISTS ck_event_inbox_type")
    op.execute(
        "ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type "
        f"CHECK (event_type IN ({_lst(_EVENT_TYPES_NEW)}))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM event_inbox WHERE event_type = 'plan_review'")
    op.execute("ALTER TABLE event_inbox DROP CONSTRAINT IF EXISTS ck_event_inbox_type")
    op.execute(
        "ALTER TABLE event_inbox ADD CONSTRAINT ck_event_inbox_type "
        f"CHECK (event_type IN ({_lst(_EVENT_TYPES_OLD)}))"
    )
