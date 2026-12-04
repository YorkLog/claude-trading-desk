"""0206 · `decision_winrate_strata.stratum_dim` CHECK 放宽:加第 12 维 `campaign_role`(纯 expand)

## 为什么要这条迁移(PLAN-2026-09-02 1.2 · W1-A 现查)

DEC-208 第二批给 `winrate_strata` 加了第 12 维 `campaign_role`(`hot_money_vehicle` 那一轮改动的验收仪器),
写侧产出了它,而 Python 允许维 `STRATUM_DIMS` 没登记 ⇒ 16:15 整 job `ValueError` 死,09-01 无快照。
W1-A(`fix/p1-w1a` · 4d98e37c)把 `STRATUM_DIMS` 补齐后**真跑生产数据 dry_run**:12 维全部产出;
但生产与测试库的 `ck_winrate_strata_dim` 仍是 11 值 ⇒ **不放宽 CHECK,只是把死法从 ValueError 换成
CheckViolation,job 照样死**。⇒ 本迁移是 1.2 的另一半,同一个 job 的三份镜像
(Python 元组 / DB CHECK / 写侧产出维)必须同批改 —— 少一处的代价这次实测了两回。

## 性质

纯 expand(铁律 35):只放宽 CHECK,既有行不动;downgrade 先清 `campaign_role` 行再收回 CHECK
(0178 同款 · 不先清行 ADD CONSTRAINT 当场炸)。守卫
`tests/integration/test_decision_winrate_strata_pg.py::test_check_constraints_match_python_tuples`
在本迁移 apply 前红(准确信号)、apply 后绿。

施工序列:PLAN-2026-09-02 1.2(W1-A)+ 1.21(总控 apply · 与 0205 同批,阶段末一次重启)。
"""

from __future__ import annotations

from alembic import op

revision = "0206"
down_revision = "0205"
branch_labels = None
depends_on = None

# 与 0178 `_STRATA_DIMS_NEW` 相同的 11 值(库里现查顺序)+ 第 12 维
_STRATA_DIMS_OLD = (
    "entry_stage",
    "link_role",
    "position_role",
    "confidence_bucket",
    "action_type",
    "direction_key",
    "candidate_source",
    "task_id",
    "holding_horizon",
    "regime",
    "realize_basis",
)
_STRATA_DIMS_NEW = (*_STRATA_DIMS_OLD, "campaign_role")


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_NEW)}))"
    )


def downgrade() -> None:
    # 回滚放宽的 CHECK 前先清掉新值行(否则 ADD CONSTRAINT 当场炸 · 0178 同款)
    op.execute("DELETE FROM decision_winrate_strata WHERE stratum_dim = 'campaign_role'")
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_OLD)}))"
    )
