"""0321 · contract:`decision_winrate_strata` 撤第 19 维 `challenge_delta_bucket`(DEC-316 · 2026-10-29 · 逐票反方子代理退役)

## 为什么

这一维分桶的是庭行 `source_chain.challenge_stance{pre,post}`(挑战子代理派单前 / 读完后的信心差 · DEC-243 D9.2)。
DEC-316 撤了逐票反方子代理,写口不再收前后信心 ⇒ 这一维再也不会有新输入,只剩历史行在窗里慢慢滚出去 = 一个只量死数据的维(「暂留」)。
写侧(`winrate_strata._stratum_values_for_row`)与 Python 镜像 `STRATUM_DIMS`、MCP 读口 Literal 同批撤;本迁移把 CHECK 收窄到 21 维。

## 删什么(铁律 46 ② · 先列再删)

`DELETE FROM decision_winrate_strata WHERE stratum_dim = 'challenge_delta_bucket'` —— 现查 @2026-10-29 生产 666 行(score_date 09-28 ~ 10-29),
全是 16:15 job 的**派生快照**;源数据(`decisions.source_chain.challenge_stance`)原样留在库里,要回看走 `adhoc_readonly_sql` 现算。
不删就收窄不了 CHECK(旧行违约);留成 `NOT VALID` 会让下一次加维的迁移(DROP + ADD CHECK)在这批旧行上炸。

## 部署安全(铁律 35 · contract 段)

旧代码仍在写这一维时先跑本迁移 ⇒ 16:15 job 的 `filter_strata_by_db_check` 按库里 CHECK 只挡这一维、其余维照写(不会整 job 死)。
downgrade 只放回 CHECK 允许值,不恢复删掉的快照行(需要时跑旧代码的 16:15 job 重算)。无 view 依赖(读方 = MCP 与周会)。

Revision ID: 0321
Revises: 0320
Create Date: 2026-10-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0321"
down_revision: str | Sequence[str] | None = "0320"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: 0295 `_DIMS_NEW`(22 维 · 逐字抄 · 迁移之间不互相 import)
_DIMS_PREV = (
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
    "campaign_role",
    "pre5_bucket",
    "pre20_bucket",
    "dist_ignition_bucket",
    "ignition_source",
    "ignition_kind",
    "prerank_rank_bucket",
    "challenge_delta_bucket",
    "eff_turnover_bucket",
    "buyer_20d",
    "ignition_driver",
)
_RETIRED = "challenge_delta_bucket"
_DIMS_NEW = tuple(d for d in _DIMS_PREV if d != _RETIRED)


def _dim_check(dims: tuple[str, ...]) -> str:
    return "stratum_dim IN (" + ", ".join(f"'{d}'" for d in dims) + ")"


def upgrade() -> None:
    op.execute(f"DELETE FROM decision_winrate_strata WHERE stratum_dim = '{_RETIRED}'")
    op.drop_constraint("ck_winrate_strata_dim", "decision_winrate_strata", type_="check")
    op.create_check_constraint(
        "ck_winrate_strata_dim", "decision_winrate_strata", _dim_check(_DIMS_NEW)
    )


def downgrade() -> None:
    op.drop_constraint("ck_winrate_strata_dim", "decision_winrate_strata", type_="check")
    op.create_check_constraint(
        "ck_winrate_strata_dim", "decision_winrate_strata", _dim_check(_DIMS_PREV)
    )
