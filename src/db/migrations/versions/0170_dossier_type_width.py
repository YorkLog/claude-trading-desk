"""v6-C 0169 补丁 · coverage_dossier.dossier_type varchar(8)→varchar(16)

0169 扩了 CHECK 枚举加 'deep_memo'(9 字符)但列宽仍 varchar(8) ⇒ 首写即
StringDataRightTruncation(测试库同构测试当场暴露 · 生产同病未发)。
🔴 铁律 33 真测实证:本文件初版 docstring 写「varchar 扩宽无需 refresh view」——
被 PG 当场推翻(`cannot alter type of a column used by a view`)⇒ 必须
DROP v_dossier_current → ALTER → CREATE(定义与 0169 一致:排除 deep_memo)。
"""

from __future__ import annotations

from alembic import op

revision = "0170"
down_revision = "0169"
branch_labels = None
depends_on = None

_VIEW_BODY = """
 SELECT DISTINCT ON (code) id,
    code,
    name,
    dossier_type,
    version_n,
    supersedes_id,
    refresh_scope,
    status,
    bet_eligible,
    veto_reason,
    track_affinity,
    thesis_statement,
    comprehensive_score,
    dims,
    valuation_anchor,
    kill_conditions,
    capital_profile,
    confidence,
    falsification,
    citations,
    training_data_pct,
    anchor_stale_flag,
    produced_by,
    created_at,
    industry_override,
    industry_override_reason,
    veto_kind,
    rearm
   FROM coverage_dossier
"""

_VIEW_WHERE_0169 = (
    " WHERE status::text = 'active' AND dossier_type::text <> 'deep_memo' "
    "ORDER BY code, version_n DESC"
)


def upgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_dossier_current")
    op.execute("ALTER TABLE coverage_dossier ALTER COLUMN dossier_type TYPE character varying(16)")
    op.execute("CREATE VIEW v_dossier_current AS " + _VIEW_BODY + _VIEW_WHERE_0169)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_dossier_current")
    op.execute("ALTER TABLE coverage_dossier ALTER COLUMN dossier_type TYPE character varying(8)")
    op.execute("CREATE VIEW v_dossier_current AS " + _VIEW_BODY + _VIEW_WHERE_0169)
