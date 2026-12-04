"""0167 · 红旗 flag_id 扩 major_asset_event(2026-08-27 · 主持裁定 (b))

实验③ 逐例归因暴露的旗面真缺口(002155 湖南黄金:43.34 亿关联注入评估增值 464%
无任何机械旗)。重组/关联注入公告是客观事件 ⇒ 补 advisory 旗,cls_telegraph 盯词
(G-1 解禁盯词同型)。三态语义:公告类「没查到公告」= pass(源活着没事件),
不是 no_data;detail 如实标盯词覆盖弱。

铁律 33:redflag_daily 零 view。铁律 35:CHECK 替换纯 expand(枚举只增不减)。

⚠️ 0167 · v6 主持裁定 2026-08-27(实验③ (b))· INTERFACES §2 已同步
"""

from __future__ import annotations

from alembic import op

revision = "0167"
down_revision = "0166"
branch_labels = None
depends_on = None

_IDS_NEW = (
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
)
_IDS_OLD = _IDS_NEW[:-1]


def upgrade() -> None:
    op.drop_constraint("ck_redflag_flag_id", "redflag_daily", type_="check")
    op.create_check_constraint(
        "ck_redflag_flag_id", "redflag_daily", "flag_id IN " + repr(_IDS_NEW)
    )


def downgrade() -> None:
    op.execute("DELETE FROM redflag_daily WHERE flag_id = 'major_asset_event'")
    op.drop_constraint("ck_redflag_flag_id", "redflag_daily", type_="check")
    op.create_check_constraint(
        "ck_redflag_flag_id", "redflag_daily", "flag_id IN " + repr(_IDS_OLD)
    )
