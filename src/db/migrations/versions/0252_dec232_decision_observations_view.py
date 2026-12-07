"""0252 · expand:视图 `decision_observations` —— 决策档案的「观察」单位(DEC-232 · 2026-09-18 · 治 ISSUE-0823W)

## 为什么

`decisions` 只有「行」没有「笔」:同票同日庭改版 / 多任务各记一条,alpha 全等却被每个统计读方数 2~4 次
(近 90 天 1,033 行里 161 行重复)。用户 2026-09-18 拍板:在库里定义一次(略)
= (账户, 票, 沪日, 方向, 系统/人工) 取末版为代表并附 rows_n,**所有胜率 / alpha / 校准读方一律读视图**。

## 改什么(expand · 铁律 35 · 只建视图 · 不动表 · 不动旧三 view)

`CREATE VIEW decision_observations`。DDL 单一真相 = `src/db/decision_observations.VIEW_SQL`,
本文件里是它的字面快照(`tests/unit/test_dec232_decision_observations.py` 钉两者相等)。

⚠️ 铁律 33 同款:视图用 `d.*` 展开 ⇒ 之后任何给 `decisions` ADD COLUMN 的 migration 必须
`DROP VIEW decision_observations` 再按 `VIEW_SQL` 重建(parity 测试已把它列进面)。

## 部署顺序

① `alembic upgrade head`(生产库)→ ② `pm2 restart china-invest-scheduler`(strata / 反思 / 证据包读方切视图)
→ ③ Cowork 重启(`query_winrate_strata` 描述)。① 未做时读方会 UndefinedTable 报错(不静默),所以先跑 ①。
"""

from __future__ import annotations

from alembic import op

revision = "0252"
down_revision = "0251"
branch_labels = None
depends_on = None

#: 字面快照 —— 必须与 `src.db.decision_observations.VIEW_SQL` 逐字相等(单测钉)
_DDL = "CREATE VIEW decision_observations AS\nWITH base AS (\n    SELECT d.*,\n           COALESCE(d.account_id, 'main')                                        AS account_key,\n           COALESCE(d.stock_code, '')                                            AS stock_key,\n           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,\n           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,\n           CASE\n               WHEN d.action_type::text IN ('sell', 'reduce_30', 'reduce_50', 'clear', 'residual', 'short_sell') THEN 'short'\n               WHEN (d.action_type::text = 'hold' AND d.target_position_pct IS NOT NULL AND d.position_before IS NOT NULL AND d.target_position_pct <= d.position_before * 0.9 AND d.position_before - d.target_position_pct >= 0.005) THEN 'short'\n               WHEN d.action_type::text IN ('phantom_purge', 'switch', 'observe', 'reject') THEN 'none'\n               ELSE 'long'\n           END AS side\n    FROM decisions d\n    WHERE d.voided_at IS NULL\n      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')\n), grp AS (\n    SELECT account_key, stock_key, cn_date, side, actor,\n           count(*)                                                                 AS rows_n,\n           min(created_at)                                                          AS first_created_at,\n           max(created_at)                                                          AS last_created_at,\n           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,\n           array_agg(DISTINCT action_type::text)                                    AS action_types,\n           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,\n           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids\n    FROM base\n    GROUP BY 1, 2, 3, 4, 5\n), pick AS (\n    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *\n    FROM base\n    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC\n)\nSELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,\n       g.task_ids, g.action_types, g.decision_classes, g.version_ids\nFROM pick p\nJOIN grp g USING (account_key, stock_key, cn_date, side, actor)\n"

_DROP = "DROP VIEW IF EXISTS decision_observations"


def upgrade() -> None:
    op.execute(_DROP)
    op.execute(_DDL)


def downgrade() -> None:
    op.execute(_DROP)
