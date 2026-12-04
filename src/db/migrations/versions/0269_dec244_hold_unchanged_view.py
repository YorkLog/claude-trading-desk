"""0269 · 观察视图 `decision_observations` 再重建:隔夜复述的 hold 行不进胜率分母(DEC-244 D6 · DEC-239 D6 落地 · 2026-09-25)

## 病(审计件 09-25 §5 · 现查)

近 14 日庭 `hold` 行 XXXXXX ×9 · XXXXXX ×9 · XXXXXX ×5 —— 每晚一条,而视图按(账户 · 票 · 日 · 方向 · 人机)成笔(DEC-232),
所以隔夜的重申每条都是一个新样本。写口(`record_decision` · `src/db/hold_terminal`)现在对 hold 行机械判「段位不变 ∧ 目标权重未降 ∧
kill 预核 clear」并在 `update_log` 追加 `{"audit": "dec244_unchanged", "unchanged": true}`;本迁移让视图排除这些行。

## 与 DEC-232「改版本身是信息(rows_n)」的边界

DEC-232 说的是**同日多版**:同一笔当晚改三版,末版代表、`rows_n=3`。这里排除的是**隔夜的重申** —— 不是同一笔的版本,
是同一个持仓决定的下一晚复述;原行仍在 `decisions`(`update_log` 带审计项 · `query_decisions` 读得到),只是不再当分母。

DDL 单一真相 = `src/db/decision_observations.VIEW_SQL`,本文件里是它的字面快照(`tests/unit/test_dec232_decision_observations.py`
钉两者相等);downgrade 按 0267 字面重建(0252 字面透传给守卫)。expand-only(铁律 35):只重建视图,不动表。

Revision ID: 0269
Revises: 0268
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0269"
down_revision: str | Sequence[str] | None = "0268"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: 字面快照 —— 必须与 `src.db.decision_observations.VIEW_SQL` 逐字相等(单测钉)
_DDL = "CREATE VIEW decision_observations AS\nWITH base AS (\n    SELECT d.*,\n           COALESCE(d.account_id, 'main')                                        AS account_key,\n           COALESCE(d.stock_code, '')                                            AS stock_key,\n           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,\n           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,\n           CASE\n               WHEN d.action_type::text IN ('sell', 'reduce_30', 'reduce_50', 'clear', 'residual', 'short_sell') THEN 'short'\n               WHEN (d.action_type::text = 'hold' AND d.target_position_pct IS NOT NULL AND d.position_before IS NOT NULL AND d.target_position_pct <= d.position_before * 0.9 AND d.position_before - d.target_position_pct >= 0.005) THEN 'short'\n               WHEN d.action_type::text IN ('phantom_purge', 'switch', 'observe', 'reject') THEN 'none'\n               ELSE 'long'\n           END AS side\n    FROM decisions d\n    WHERE d.voided_at IS NULL\n      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')\n      AND COALESCE(d.source, '') <> 'mechanical'\n      AND NOT EXISTS (\n            SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e\n             WHERE e->>'audit' = 'dec244_unchanged' AND (e->>'unchanged')::boolean\n          )\n), grp AS (\n    SELECT account_key, stock_key, cn_date, side, actor,\n           count(*)                                                                 AS rows_n,\n           min(created_at)                                                          AS first_created_at,\n           max(created_at)                                                          AS last_created_at,\n           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,\n           array_agg(DISTINCT action_type::text)                                    AS action_types,\n           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,\n           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids\n    FROM base\n    GROUP BY 1, 2, 3, 4, 5\n), pick AS (\n    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *\n    FROM base\n    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC\n)\nSELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,\n       g.task_ids, g.action_types, g.decision_classes, g.version_ids\nFROM pick p\nJOIN grp g USING (account_key, stock_key, cn_date, side, actor)\n"
#: 0267 的字面(downgrade 用)
_DDL_0267 = "CREATE VIEW decision_observations AS\nWITH base AS (\n    SELECT d.*,\n           COALESCE(d.account_id, 'main')                                        AS account_key,\n           COALESCE(d.stock_code, '')                                            AS stock_key,\n           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,\n           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,\n           CASE\n               WHEN d.action_type::text IN ('sell', 'reduce_30', 'reduce_50', 'clear', 'residual', 'short_sell') THEN 'short'\n               WHEN (d.action_type::text = 'hold' AND d.target_position_pct IS NOT NULL AND d.position_before IS NOT NULL AND d.target_position_pct <= d.position_before * 0.9 AND d.position_before - d.target_position_pct >= 0.005) THEN 'short'\n               WHEN d.action_type::text IN ('phantom_purge', 'switch', 'observe', 'reject') THEN 'none'\n               ELSE 'long'\n           END AS side\n    FROM decisions d\n    WHERE d.voided_at IS NULL\n      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')\n      AND COALESCE(d.source, '') <> 'mechanical'\n), grp AS (\n    SELECT account_key, stock_key, cn_date, side, actor,\n           count(*)                                                                 AS rows_n,\n           min(created_at)                                                          AS first_created_at,\n           max(created_at)                                                          AS last_created_at,\n           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,\n           array_agg(DISTINCT action_type::text)                                    AS action_types,\n           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,\n           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids\n    FROM base\n    GROUP BY 1, 2, 3, 4, 5\n), pick AS (\n    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *\n    FROM base\n    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC\n)\nSELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,\n       g.task_ids, g.action_types, g.decision_classes, g.version_ids\nFROM pick p\nJOIN grp g USING (account_key, stock_key, cn_date, side, actor)\n"
#: 0252 的字面(守卫透传 · 历史)
_DDL_0252 = "CREATE VIEW decision_observations AS\nWITH base AS (\n    SELECT d.*,\n           COALESCE(d.account_id, 'main')                                        AS account_key,\n           COALESCE(d.stock_code, '')                                            AS stock_key,\n           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,\n           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,\n           CASE\n               WHEN d.action_type::text IN ('sell', 'reduce_30', 'reduce_50', 'clear', 'residual', 'short_sell') THEN 'short'\n               WHEN (d.action_type::text = 'hold' AND d.target_position_pct IS NOT NULL AND d.position_before IS NOT NULL AND d.target_position_pct <= d.position_before * 0.9 AND d.position_before - d.target_position_pct >= 0.005) THEN 'short'\n               WHEN d.action_type::text IN ('phantom_purge', 'switch', 'observe', 'reject') THEN 'none'\n               ELSE 'long'\n           END AS side\n    FROM decisions d\n    WHERE d.voided_at IS NULL\n      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')\n), grp AS (\n    SELECT account_key, stock_key, cn_date, side, actor,\n           count(*)                                                                 AS rows_n,\n           min(created_at)                                                          AS first_created_at,\n           max(created_at)                                                          AS last_created_at,\n           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,\n           array_agg(DISTINCT action_type::text)                                    AS action_types,\n           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,\n           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids\n    FROM base\n    GROUP BY 1, 2, 3, 4, 5\n), pick AS (\n    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *\n    FROM base\n    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC\n)\nSELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,\n       g.task_ids, g.action_types, g.decision_classes, g.version_ids\nFROM pick p\nJOIN grp g USING (account_key, stock_key, cn_date, side, actor)\n"
_DROP = "DROP VIEW IF EXISTS decision_observations"


def upgrade() -> None:
    op.execute(_DROP)
    op.execute(_DDL)


def downgrade() -> None:
    op.execute(_DROP)
    op.execute(_DDL_0267)
