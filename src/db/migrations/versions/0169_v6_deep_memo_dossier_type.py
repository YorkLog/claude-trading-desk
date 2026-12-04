"""v6-C 拍板 #13 · coverage_dossier.dossier_type 扩 'deep_memo'(备忘批载体复用)

⚠️ v6 拍板钦定(2026-08-27 · 00-PLAN §0 #13「备忘批载体 = 复用 coverage_dossier 加类型
标记」)· 重大变更需用户当场拍板。

配套 refresh 1 个 view(铁律 33 精神 · 本例是 WHERE 语义变更非列变更,同规矩 DROP+CREATE):
🔴 **v_dossier_current 必须排除 deep_memo** —— 该 view 语义 = 「每 code 当前研究档案」
(DISTINCT ON (code) ORDER BY ver),备忘行若混入会**顶掉**同票的档案行(ver 更高),
20 个存量消费文件会把「当晚下注备忘」误读成「覆盖档案」。deep_memo 的读方
(哨兵 provisional 激活核 / 备忘批自查)直查 coverage_dossier 按类型过滤,不走此 view。

deep_memo 行语义(写口 record_dossier 承接 · 拍板 #14 读取面):
只服务当晚下注票 + 庭点名 core 升格;锚/叙事真伪/rearm 语义 = 档案 LLM 侧唯一残留形态。
"""

from __future__ import annotations

from alembic import op

revision = "0169"
down_revision = "0168"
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


def upgrade() -> None:
    op.execute("ALTER TABLE coverage_dossier DROP CONSTRAINT IF EXISTS ck_dossier_type")
    op.execute(
        "ALTER TABLE coverage_dossier ADD CONSTRAINT ck_dossier_type "
        "CHECK (dossier_type::text = ANY (ARRAY['full'::text, 'light'::text, 'deep_memo'::text]))"
    )
    op.execute("DROP VIEW IF EXISTS v_dossier_current")
    op.execute(
        "CREATE VIEW v_dossier_current AS "
        + _VIEW_BODY
        + " WHERE status::text = 'active' AND dossier_type::text <> 'deep_memo' "
        "ORDER BY code, version_n DESC"
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_dossier_current")
    op.execute(
        "CREATE VIEW v_dossier_current AS "
        + _VIEW_BODY
        + " WHERE status::text = 'active' ORDER BY code, version_n DESC"
    )
    op.execute("ALTER TABLE coverage_dossier DROP CONSTRAINT IF EXISTS ck_dossier_type")
    op.execute(
        "ALTER TABLE coverage_dossier ADD CONSTRAINT ck_dossier_type "
        "CHECK (dossier_type::text = ANY (ARRAY['full'::text, 'light'::text]))"
    )
