"""0282 · DEC-262 批 4 · 庭的裁决机制 C1 ~ C8 的 schema 面(纯 expand · 铁律 33 刷四 view · 铁律 35)

| 项 | 改什么 | 为什么 |
|---|---|---|
| C1 承诺可核 | `decisions.verdict_falsifier jsonb`(与 `trade_plans.falsifier` 同形 · 同一求值器 `plan_falsifier.judge_falsifier`)· `decisions.observe_resolver text`(observe / reject 必带 · 同 20c ≥15 字) | 庭的「观察」此前只有散文证伪 ⇒ 没有任何 0-LLM 能判「它错了没」;结构化之后 20:14 与 kill 预核同班求值,命中进次夜必办 |
| C1 | `mechanical_precheck_daily` scope CHECK + `verdict_falsifier` | 求值行与 kill 预核同表同班(权威在 PG · 庭读物渲染) |
| C5 腿型 | `trigger_ledger` leg CHECK + `retest_entry`(突破后 1~3 日回踩突破位 ±1% ∧ 缩量 ≤0.6×) | 第三种买腿型;DB 闭集与 `trade_plan_tools._LEDGER_LEGS` / 看板 `LEG_LABELS` 同批 |
| C5 ① / C7 / C8 | `stock_game_state_daily` + `eff_turnover_pctile_60d` / `retail_absorb_pctile_60d` / `margin_buy_share` / `margin_buy_share_pctile_60d` / `retail_absorb_delta` | D2 第二条否决(突破日有效换手非 60 日 >p95)· 卖出侧「谁来接」p90 · 「不做散户」两条减档与游资出口日(接盘度升)全读这几列 |
| C6 段位参与方化 | `active_directions.game_q jsonb` | 研判场方向级四问落库(`record_active_direction(game_q=)`);票级四问落 `decisions.update_log(audit=dec262_game_q)` 不加列(与 cycle_phase_basis 同载体) |

视图:`decisions` 加列 ⇒ DROP + CREATE 三个 `SELECT *` 域视图 + 观察视图 `decision_observations`(`d.*` 同样建时展开 · 字面快照 = 0269 `_DDL` = `src.db.decision_observations.VIEW_SQL` · 单测钉)(铁律 33 · 照 0222 / 0269 模板)。

Revision ID: 0282
Revises: 0281
Create Date: 2026-10-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0282"
down_revision = "0281"
branch_labels = None
depends_on = None

_DECISION_VIEWS = ("view_stocks_decisions", "view_futures_decisions", "view_lh_decisions")
#: 观察视图字面快照 —— 与 0269 `_DDL` / `src.db.decision_observations.VIEW_SQL` 逐字相等(本迁移不改定义,只为重新展开 `d.*`)
_OBS_DDL = "CREATE VIEW decision_observations AS\nWITH base AS (\n    SELECT d.*,\n           COALESCE(d.account_id, 'main')                                        AS account_key,\n           COALESCE(d.stock_code, '')                                            AS stock_key,\n           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,\n           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,\n           CASE\n               WHEN d.action_type::text IN ('sell', 'reduce_30', 'reduce_50', 'clear', 'residual', 'short_sell') THEN 'short'\n               WHEN (d.action_type::text = 'hold' AND d.target_position_pct IS NOT NULL AND d.position_before IS NOT NULL AND d.target_position_pct <= d.position_before * 0.9 AND d.position_before - d.target_position_pct >= 0.005) THEN 'short'\n               WHEN d.action_type::text IN ('phantom_purge', 'switch', 'observe', 'reject') THEN 'none'\n               ELSE 'long'\n           END AS side\n    FROM decisions d\n    WHERE d.voided_at IS NULL\n      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')\n      AND COALESCE(d.source, '') <> 'mechanical'\n      AND NOT EXISTS (\n            SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e\n             WHERE e->>'audit' = 'dec244_unchanged' AND (e->>'unchanged')::boolean\n          )\n), grp AS (\n    SELECT account_key, stock_key, cn_date, side, actor,\n           count(*)                                                                 AS rows_n,\n           min(created_at)                                                          AS first_created_at,\n           max(created_at)                                                          AS last_created_at,\n           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,\n           array_agg(DISTINCT action_type::text)                                    AS action_types,\n           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,\n           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids\n    FROM base\n    GROUP BY 1, 2, 3, 4, 5\n), pick AS (\n    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *\n    FROM base\n    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC\n)\nSELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,\n       g.task_ids, g.action_types, g.decision_classes, g.version_ids\nFROM pick p\nJOIN grp g USING (account_key, stock_key, cn_date, side, actor)\n"
_OBS_DROP = "DROP VIEW IF EXISTS decision_observations"

_LEG_OLD = (
    "auction_entry",
    "pullback_entry",
    "tail_entry",
    "tail_exit",
    "overnight_stop",
    "intraday_stop",
    "conditional_exit",
    "strength_exit",
    "breakout_entry",
    "sweet",
    "challenge_watch",
)
_LEG_NEW = (*_LEG_OLD, "retest_entry")

_SCOPE_OLD = ("sentinel_am", "kill_evening")
_SCOPE_NEW = (*_SCOPE_OLD, "verdict_falsifier")

#: 本迁移给 `stock_game_state_daily` 加的列(测试钉它 ⊆ `STOCK_COLS`)
GAME_NEW_COLUMNS: tuple[str, ...] = (
    "eff_turnover_pctile_60d",
    "retail_absorb_pctile_60d",
    "margin_buy_share",
    "margin_buy_share_pctile_60d",
    "retail_absorb_delta",
)


def _recreate_decision_views() -> None:
    """铁律 33 · DROP + CREATE 3 个 SELECT * 域视图 + 观察视图,重新展开列(照 0222 / 0269 模板)."""
    for v in _DECISION_VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {v}")
    op.execute(_OBS_DROP)
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
    op.execute(_OBS_DDL)


def _set_leg(values: tuple[str, ...]) -> None:
    op.drop_constraint("ck_trigger_ledger_leg", "trigger_ledger", type_="check")
    vals = ",".join(f"'{v}'" for v in values)
    op.create_check_constraint(
        "ck_trigger_ledger_leg",
        "trigger_ledger",
        f"leg IS NULL OR leg IN ({vals}) OR leg ~ '^kill_[1-9][0-9]*$'",
    )


def _set_scope(values: tuple[str, ...]) -> None:
    op.drop_constraint("ck_mprecheck_scope", "mechanical_precheck_daily", type_="check")
    vals = ",".join(f"'{v}'" for v in values)
    op.create_check_constraint(
        "ck_mprecheck_scope", "mechanical_precheck_daily", f"scope IN ({vals})"
    )


def upgrade() -> None:
    # C1 · decisions 两列
    op.add_column(
        "decisions",
        sa.Column(
            "verdict_falsifier",
            pg.JSONB(),
            nullable=True,
            comment="DEC-262 C1 · 候选裁决 observe / reject 的结构化证伪子句(与 trade_plans.falsifier 同形:kind price/leader_break/cluster_count · op · value · consecutive_days · text)· 20:14 verdict_falsifier_eval 求值 · 命中进次夜 pending_rulings(verdict_falsified)",
        ),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "observe_resolver",
            sa.Text(),
            nullable=True,
            comment="DEC-262 C1 · observe / reject 的解判读数(≥15 字 · 出现什么读数就该改判 · 同 20c)· 次夜庭对「昨 observe 且今日价升 / 放量」票必答",
        ),
    )
    _recreate_decision_views()

    # C6 · 方向级四问
    op.add_column(
        "active_directions",
        sa.Column(
            "game_q",
            pg.JSONB(),
            nullable=True,
            comment="DEC-262 C6 · 博弈四问 {q1_who_made_this, q2_who_sells_to_me, q3_who_is_with_me, q4_who_takes_over}(每问一句读数或 'unknown')· 闸门 20 要求 ≥2 问非 unknown",
        ),
    )

    # C5 ① / C7 / C8 · 票级博弈状态表五列
    op.add_column(
        "stock_game_state_daily",
        sa.Column(
            "eff_turnover_pctile_60d",
            sa.Numeric(6, 4),
            nullable=True,
            comment="当日有效换手在本票近 60 个交易日(量 ÷ 当日有效流通 · 同分母)里的分位 0~1 · C5 ① 突破日 >p95 = 派发量否决",
        ),
    )
    op.add_column(
        "stock_game_state_daily",
        sa.Column(
            "retail_absorb_pctile_60d",
            sa.Numeric(6, 4),
            nullable=True,
            comment="弱手接盘度在近 60 日全宇宙汇总分布里的分位 0~1(60 日结构分位 · 表只积了几日时 = 近似横截面)· C7 ≥0.9 ⇒ 兑现腿收盘口径分批 · C8 ≥0.9 ⇒ 仓位减档",
        ),
    )
    op.add_column(
        "stock_game_state_daily",
        sa.Column(
            "margin_buy_share",
            sa.Numeric(8, 4),
            nullable=True,
            comment="融资买入 ÷ 成交额(20 日 Σ · 0~1)· 弱手接盘度第 ② 件原值单列",
        ),
    )
    op.add_column(
        "stock_game_state_daily",
        sa.Column(
            "margin_buy_share_pctile_60d",
            sa.Numeric(6, 4),
            nullable=True,
            comment="融资买入占比在近 60 日全宇宙汇总分布里的分位 0~1 · C8 >0.9 ⇒ 仓位减档",
        ),
    )
    op.add_column(
        "stock_game_state_daily",
        sa.Column(
            "retail_absorb_delta",
            sa.Numeric(6, 2),
            nullable=True,
            comment="弱手接盘度 − 本票上一行(上一交易日)· 正 = 接盘度在升 · C8 游资出口日 = seller_20d=hotmoney ∧ 此值 >0",
        ),
    )

    # C5 ② · 腿名闭集 + retest_entry
    _set_leg(_LEG_NEW)
    # C1 · 预核 scope + verdict_falsifier
    _set_scope(_SCOPE_NEW)


def downgrade() -> None:
    _set_scope(_SCOPE_OLD)
    _set_leg(_LEG_OLD)
    for col in reversed(GAME_NEW_COLUMNS):
        op.drop_column("stock_game_state_daily", col)
    op.drop_column("active_directions", "game_q")
    for v in _DECISION_VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {v}")
    op.execute(_OBS_DROP)
    op.drop_column("decisions", "observe_resolver")
    op.drop_column("decisions", "verdict_falsifier")
    _recreate_decision_views()
