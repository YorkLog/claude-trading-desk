"""0267 · expand:`decisions.source` 放开 `mechanical` + `candidate_source` 放开 `mechanical_prerank` +
视图 `decision_observations` 重建(机械预裁行不进胜率分母)+ strata 加两维一人群(DEC-239 D1 / D2 / D9 落地 · DEC-243 · 2026-09-25)

## 病(AUDIT-2026-09-25 §2.3 / §9 ① · 总方案 D1)

09-16 ~ 09-23 主线页涨停成员 380 码日当夜被裁 17、强候选 357 被裁 2 ⇒ 其余零 verdict 行;机会对账把它们叫「上桌未裁」。
治法 = 庭前 0-LLM 机械预裁:主线页当日全员每票落一行式机械 verdict(`source='mechanical'` · 免五件套 · 不进胜率分母),
按机械读数排序,庭必须裁完 top-N 才可裁名单外。

## 本迁移动的四处(全 expand · 铁律 35)

1. `ck_decisions_source` 加 `'mechanical'`(此前只认 5 个 LLM / 人侧 source + 'unknown');
2. `ck_decisions_candidate_source` 加 `'mechanical_prerank'`(候选源分层胜率把机械行单独装一桶 · 不与 `market_mainline` 混装);
3. 视图 `decision_observations` DROP + CREATE:`WHERE` 多一行 `COALESCE(d.source,'') <> 'mechanical'` ——
   DDL 单一真相 = `src/db/decision_observations.VIEW_SQL`,本文件里是它的字面快照(`tests/unit/test_dec232_decision_observations.py` 钉两者相等);
4. `ck_winrate_strata_dim` 加 `prerank_rank_bucket`(D1.3 · 预裁名次桶 × tN)与 `challenge_delta_bucket`(D9.2 · 挑战前后信心差桶);
   `ck_winrate_strata_population` 加 `mechanical_prerank`(D1.3 · 机械行**只**在这一个人群面里出现,`all` / `buy_side` 结构上看不见它们)。

downgrade 可逆:删新维 / 新人群行 → 收回三条 CHECK → 视图按 0252 字面重建;`source='mechanical'` 的行**不删**
(那是账 · 回滚前先把它们 void 或改 source,否则收回 CHECK 会失败 —— 这是刻意的:不许静默丢账)。

Revision ID: 0267
Revises: 0266
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0267"
down_revision: str | Sequence[str] | None = "0266"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SOURCES_OLD = (
    "project_dialogue",
    "scheduled_task",
    "artifact_recorder",
    "user_dialogue",
    "live_trading",
    "unknown",
)
_SOURCES_NEW = (*_SOURCES_OLD, "mechanical")
_CAND_OLD = (
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    "r1_early",
    "sunday_briefing",
    "narrative_radar",
    "earnings_pivot",
    "industry_chain",
    "leader_channel",
    "intraday_catalyst",
    "footprint_discovery",
    "market_mainline",
)
_CAND_NEW = (*_CAND_OLD, "mechanical_prerank")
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
    "campaign_role",
    "pre5_bucket",
    "pre20_bucket",
    "dist_ignition_bucket",
    "ignition_source",
    "ignition_kind",
)
_STRATA_DIMS_ADDED = ("prerank_rank_bucket", "challenge_delta_bucket")
_STRATA_DIMS_NEW = (*_STRATA_DIMS_OLD, *_STRATA_DIMS_ADDED)
_POP_OLD = ("all", "buy_side")
_POP_NEW = (*_POP_OLD, "mechanical_prerank")


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


#: 字面快照 —— 必须与 `src.db.decision_observations.VIEW_SQL` 逐字相等(单测钉)
_DDL = "CREATE VIEW decision_observations AS\nWITH base AS (\n    SELECT d.*,\n           COALESCE(d.account_id, 'main')                                        AS account_key,\n           COALESCE(d.stock_code, '')                                            AS stock_key,\n           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,\n           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,\n           CASE\n               WHEN d.action_type::text IN ('sell', 'reduce_30', 'reduce_50', 'clear', 'residual', 'short_sell') THEN 'short'\n               WHEN (d.action_type::text = 'hold' AND d.target_position_pct IS NOT NULL AND d.position_before IS NOT NULL AND d.target_position_pct <= d.position_before * 0.9 AND d.position_before - d.target_position_pct >= 0.005) THEN 'short'\n               WHEN d.action_type::text IN ('phantom_purge', 'switch', 'observe', 'reject') THEN 'none'\n               ELSE 'long'\n           END AS side\n    FROM decisions d\n    WHERE d.voided_at IS NULL\n      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')\n      AND COALESCE(d.source, '') <> 'mechanical'\n), grp AS (\n    SELECT account_key, stock_key, cn_date, side, actor,\n           count(*)                                                                 AS rows_n,\n           min(created_at)                                                          AS first_created_at,\n           max(created_at)                                                          AS last_created_at,\n           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,\n           array_agg(DISTINCT action_type::text)                                    AS action_types,\n           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,\n           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids\n    FROM base\n    GROUP BY 1, 2, 3, 4, 5\n), pick AS (\n    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *\n    FROM base\n    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC\n)\nSELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,\n       g.task_ids, g.action_types, g.decision_classes, g.version_ids\nFROM pick p\nJOIN grp g USING (account_key, stock_key, cn_date, side, actor)\n"
#: 0252 的字面(downgrade 用)
_DDL_0252 = "CREATE VIEW decision_observations AS\nWITH base AS (\n    SELECT d.*,\n           COALESCE(d.account_id, 'main')                                        AS account_key,\n           COALESCE(d.stock_code, '')                                            AS stock_key,\n           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,\n           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,\n           CASE\n               WHEN d.action_type::text IN ('sell', 'reduce_30', 'reduce_50', 'clear', 'residual', 'short_sell') THEN 'short'\n               WHEN (d.action_type::text = 'hold' AND d.target_position_pct IS NOT NULL AND d.position_before IS NOT NULL AND d.target_position_pct <= d.position_before * 0.9 AND d.position_before - d.target_position_pct >= 0.005) THEN 'short'\n               WHEN d.action_type::text IN ('phantom_purge', 'switch', 'observe', 'reject') THEN 'none'\n               ELSE 'long'\n           END AS side\n    FROM decisions d\n    WHERE d.voided_at IS NULL\n      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')\n), grp AS (\n    SELECT account_key, stock_key, cn_date, side, actor,\n           count(*)                                                                 AS rows_n,\n           min(created_at)                                                          AS first_created_at,\n           max(created_at)                                                          AS last_created_at,\n           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,\n           array_agg(DISTINCT action_type::text)                                    AS action_types,\n           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,\n           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids\n    FROM base\n    GROUP BY 1, 2, 3, 4, 5\n), pick AS (\n    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *\n    FROM base\n    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC\n)\nSELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,\n       g.task_ids, g.action_types, g.decision_classes, g.version_ids\nFROM pick p\nJOIN grp g USING (account_key, stock_key, cn_date, side, actor)\n"
_DROP = "DROP VIEW IF EXISTS decision_observations"


def upgrade() -> None:
    op.execute("ALTER TABLE decisions DROP CONSTRAINT IF EXISTS ck_decisions_source")
    op.execute(
        f"ALTER TABLE decisions ADD CONSTRAINT ck_decisions_source CHECK (source IN ({_lst(_SOURCES_NEW)}))"
    )
    op.execute("ALTER TABLE decisions DROP CONSTRAINT IF EXISTS ck_decisions_candidate_source")
    op.execute(
        "ALTER TABLE decisions ADD CONSTRAINT ck_decisions_candidate_source "
        f"CHECK (candidate_source IS NULL OR candidate_source IN ({_lst(_CAND_NEW)}))"
    )
    op.execute(_DROP)
    op.execute(_DDL)
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_NEW)}))"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_population"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_population "
        f"CHECK (population IN ({_lst(_POP_NEW)}))"
    )


def downgrade() -> None:
    op.execute(
        f"DELETE FROM decision_winrate_strata WHERE stratum_dim IN ({_lst(_STRATA_DIMS_ADDED)})"
    )
    op.execute("DELETE FROM decision_winrate_strata WHERE population = 'mechanical_prerank'")
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_population"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_population "
        f"CHECK (population IN ({_lst(_POP_OLD)}))"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_OLD)}))"
    )
    op.execute(_DROP)
    op.execute(_DDL_0252)
    # 🔴 不删 source='mechanical' 的行;有存量时下面两条会失败 —— 那是刻意的(不许静默丢账)
    op.execute("ALTER TABLE decisions DROP CONSTRAINT IF EXISTS ck_decisions_candidate_source")
    op.execute(
        "ALTER TABLE decisions ADD CONSTRAINT ck_decisions_candidate_source "
        f"CHECK (candidate_source IS NULL OR candidate_source IN ({_lst(_CAND_OLD)}))"
    )
    op.execute("ALTER TABLE decisions DROP CONSTRAINT IF EXISTS ck_decisions_source")
    op.execute(
        f"ALTER TABLE decisions ADD CONSTRAINT ck_decisions_source CHECK (source IN ({_lst(_SOURCES_OLD)}))"
    )
