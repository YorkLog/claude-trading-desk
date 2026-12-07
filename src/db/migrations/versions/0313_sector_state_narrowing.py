"""0313 · 轮动雷达加第五态 `narrowing`(流出收窄)—— `ck_sector_state_state` 闭集扩一个值(2026-10-22 · DEC-301 A4 · 纯 expand · 铁律 35)

## 为什么

四态名断言方向(点火 / 流入 / 流出),判据却只测「20 日净额窗和相对该板块自身历史」:全市场净流出时所有板块窗和一起被压低,
「流出得比自己历史少」也判成流入。10-21 现查 inflow 116 个里 68 个 20 日净流出、ignite 38 个里 6 个净额为负(智能医疗 −131.4 亿)。
当年「横截面分位 / 涨跌家数要不要并进四态 —— 先走一次预注册实验」(DEC-204 · 08-30)在预注册制度 09-11 取消后没人推进。
DEC-301 A4(用户 2026-10-22(略)):点火 / 流入须 20 日净额 > 0 ∧ 当日横截面分位 ≥ `RADAR_FLOW_ZP_MIN`;
z 在改善而 20 日净额仍 ≤ 0 的改叫 `narrowing`(流出收窄)。

## 改了什么

- `ck_sector_state_state` 闭集 `inflow / outflow / quiet / ignite` ⇒ 加 `narrowing`

部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ 写 narrowing 行被 CHECK 拒 ⇒ 当晚雷达 job 失败(可见 · 软失败进日报);
迁移先跑而代码未上 ⇒ 新值无人写。无 view 依赖(铁律 33 不涉)。⚠️ SQL 里不用 ASCII 冒号与百分号。

Revision ID: 0313
Revises: 0312
Create Date: 2026-10-22
"""

from __future__ import annotations

from alembic import op

revision = "0313"
down_revision = "0312"
branch_labels = None
depends_on = None

_NEW = ("inflow", "outflow", "quiet", "ignite", "narrowing")
_OLD = ("inflow", "outflow", "quiet", "ignite")


def _check(states: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{s}'" for s in states)
    return f"ALTER TABLE sector_state_daily ADD CONSTRAINT ck_sector_state_state CHECK (state IN ({vals}))"


def upgrade() -> None:
    op.execute("ALTER TABLE sector_state_daily DROP CONSTRAINT IF EXISTS ck_sector_state_state")
    op.execute(_check(_NEW))


def downgrade() -> None:
    # 回退:narrowing 行按旧判据回到 inflow(旧口径下 z ≥ 0.95 即 inflow)· prev_state 同理
    op.execute("UPDATE sector_state_daily SET state = 'inflow' WHERE state = 'narrowing'")
    op.execute("UPDATE sector_state_daily SET prev_state = 'inflow' WHERE prev_state = 'narrowing'")
    op.execute("ALTER TABLE sector_state_daily DROP CONSTRAINT IF EXISTS ck_sector_state_state")
    op.execute(_check(_OLD))
