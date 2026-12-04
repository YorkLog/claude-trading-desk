"""0295 · `decision_winrate_strata` 第 22 维 `ignition_driver`(点火驱动源 · `pending_work #860` · 纯 expand · 铁律 35)

病:周会 spec §4 ③「四来源分读」与 constant_registry 两条复审触发条件指向「点火驱动源」桶,而分层表结构上没有这一维 ——
只有 relay 被塞进 `ignition_source`(F0 来源串切词)⇒ DEC-262 C3 首板锚 / 量比突破两个驱动源永远拿不到复审读数。
治:写侧 `winrate_strata._stratum_values_for_row` 产第 22 维(值 = 决策时点挂上的 `ignition.source`:
first_board / volume_breakout / relay / anchor_reached / mainline_member_surge …);本迁移把 CHECK 扩到含它。
三份镜像(铁律 33 同族):`STRATUM_DIMS` ↔ 本 CHECK ↔ 写侧产出维;MCP 读口 `query_decisions` 的 Literal 同批加。
部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ `filter_strata_by_db_check` 只挡这一维(其余维照写);
迁移先跑而代码未上 ⇒ CHECK 多一个允许值无人写。downgrade 先删该维行再收回 CHECK。
无 view 依赖(`decision_winrate_strata` 读方是 MCP 与周会 · 2026-10-12 现查)。

Revision ID: 0295
Revises: 0294
Create Date: 2026-10-12
"""

from __future__ import annotations

from alembic import op

revision = "0295"
down_revision = "0294"
branch_labels = None
depends_on = None

#: 0280 `_DIMS_NEW`(21 维 · 逐字抄 · 迁移之间不互相 import)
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
)
_DIMS_NEW = (*_DIMS_PREV, "ignition_driver")


def _dim_check(dims: tuple[str, ...]) -> str:
    return "stratum_dim IN (" + ", ".join(f"'{d}'" for d in dims) + ")"


def upgrade() -> None:
    op.drop_constraint("ck_winrate_strata_dim", "decision_winrate_strata", type_="check")
    op.create_check_constraint(
        "ck_winrate_strata_dim", "decision_winrate_strata", _dim_check(_DIMS_NEW)
    )


def downgrade() -> None:
    op.execute("DELETE FROM decision_winrate_strata WHERE stratum_dim = 'ignition_driver'")
    op.drop_constraint("ck_winrate_strata_dim", "decision_winrate_strata", type_="check")
    op.create_check_constraint(
        "ck_winrate_strata_dim", "decision_winrate_strata", _dim_check(_DIMS_PREV)
    )
