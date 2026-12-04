"""0276 · DEC-246 / DEC-248 补:红旗闭集加 `exchange_alert`(W3-2)与 `tech_chase`(W7)

## 病(2026-09-28 首个交易日核对 · DEC-256)

0271 / 0273 建了表、`redflag_daily.FLAG_FUNCS` 加了两面 advisory 旗,**`ck_redflag_flag_id` 闭集没扩**
(闭集 = DEC-202 闸门 18 closed-set 翻转 · 上一次扩是 0192)⇒ 09-28 20:05 首班两面旗
`CheckViolation`(`redflag_daily.py` 逐旗独立落盘 ⇒ 其余旗照常 · hard 旗不受牵连 · 庭的红旗闸不受影响),
两面新旗 09-26 上线后一行都没写进去过。

9-26 施工时单测不走真写口,也没有「`FLAG_FUNCS` ⊆ 闭集」的守卫 ⇒ 同批补守卫
(`tests/unit/test_redflag_flag_closed_set.py` 读最新一份改这道约束的迁移 · 集成侧核 `pg_constraint`)。

纯 expand(闭集只增不减 · 无列变化)⇒ 运行中代码不受影响;回滚删两面旗的行再收窄。

Revision ID: 0276
Revises: 0275
"""

from __future__ import annotations

from alembic import op

revision = "0276"
down_revision = "0275"
branch_labels = None
depends_on = None

_FLAGS = (
    "st_delist",
    "audit_opinion",
    "pledge",
    "goodwill",
    "rr_geometry",
    "deduct_valuation",
    "ocf_triangle",
    "holder_reduction",
    "unlock",
    "chips",
    "consensus_gap",
    "segment",
    "direction_context",
    "swing_fund_leg",
    "major_asset_event",
    "swing_fund_leg_mkt",
    "no_actual_controller",
    "exchange_alert",  # ⭐ 0276 · W3-2 · DEC-246
    "tech_chase",  # ⭐ 0276 · W7 · DEC-248
)
_NEW = ("exchange_alert", "tech_chase")


def _set_constraint(flags: tuple[str, ...]) -> None:
    vals = ", ".join(f"'{f}'" for f in flags)
    op.execute("ALTER TABLE redflag_daily DROP CONSTRAINT IF EXISTS ck_redflag_flag_id")
    op.execute(
        f"ALTER TABLE redflag_daily ADD CONSTRAINT ck_redflag_flag_id "
        f"CHECK (flag_id = ANY (ARRAY[{vals}]::text[]))"
    )


def upgrade() -> None:
    _set_constraint(_FLAGS)


def downgrade() -> None:
    op.execute("DELETE FROM redflag_daily WHERE flag_id IN ('exchange_alert', 'tech_chase')")
    _set_constraint(tuple(f for f in _FLAGS if f not in _NEW))
