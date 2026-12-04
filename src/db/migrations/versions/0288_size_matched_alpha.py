"""0288 · 市值匹配超额 + 开盘入场决策收益(DEC-272 · 量尺体检 #2 · 纯 expand · 铁律 35 · 铁律 33 刷四 view)

| 表 | 加什么 | 为什么 |
|---|---|---|
| `mainline_member_ledger` / `shortlist_daily` | `t1/t5/t20_alpha_sm` + `bench_code_sm` | 旧 `t{N}_alpha` = 个股 − 沪深300;系统研究面大多是中小盘 ⇒ 超额里混着大小盘风格(2026-07 沪深300 −7.48% vs 中证1000 −20.29%;08 月 +1.80% vs +9.76%)。新列 = 同一 `t{N}_ret` − 按行日总市值分档的指数同窗收益 |
| `ignition_evidence_ledger` | `t1/t5/t10/t20_alpha_sm` + `bench_code_sm` | 同上(该账多一格 t10) |
| `decisions` | `entry_date_x` / `entry_open_x` / `bench_code_x` / `t1·t5·t10·t20_return_x` / `t1·t5·t10·t20_alpha_x` / `realize_return_x` / `realize_alpha_x` | 旧尺以决策日收盘为基,而庭约 01:30 落库、最早 09:30 才能成交 ⇒ 买入侧 87 笔两基价收益差中位 3.25 个百分点、旧尺平均偏乐观 +1.03 个百分点。新尺 = 决策时刻之后第一个可成交开盘入场 → 第 N 个交易日收盘,减市值匹配指数同一开盘 → 收盘窗(口径 `src.core.open_entry`) |
| `decision_winrate_strata` | `matured_n_x` / `win_n_x` / `win_rate_pct_x` / `avg_alpha_x` / `best_alpha_x` / `worst_alpha_x` / `n_eff_x` / `insufficient_x` | 同一 (维, 值, tN, 人群, 纪元) 格里并排落新尺读数(读数主口径);旧列语义不变 ⇒ 主键 / CHECK 不动 |

旧列(沪深300 / 决策日收盘)**一格不动**;新列全部可空,历史由 `scripts/backfill_size_matched_alpha.py` 回填。
写方:`payoff_ledger`(16:05 · 读数账)· `tn_returns_backfill`(16:00 · decisions)· `winrate_strata`(16:15 · 分层)。

🔴 铁律 33:`decisions` 加列 ⇒ DROP + CREATE 三个 `SELECT *` 域视图 `view_stocks_decisions` / `view_futures_decisions` /
`view_lh_decisions` + 观察视图 `decision_observations`(`d.*` 建时展开 · 字面快照 = `src.db.decision_observations.VIEW_SQL`
· 与 0282 `_OBS_DDL` 同字面 · 单测钉)。另外三张表无 view 引用(2026-10-07 现查 pg_views)。`v_holding_origin` 只按列名引用
`decisions`(无 `*`)⇒ 不受影响。

Revision ID: 0288
Revises: 0287
Create Date: 2026-10-07
"""

from __future__ import annotations

from alembic import op

revision = "0288"
down_revision = "0287"
branch_labels = None
depends_on = None

_DECISION_VIEWS = ("view_stocks_decisions", "view_futures_decisions", "view_lh_decisions")
#: 观察视图字面快照 —— 与 0282 `_OBS_DDL` / `src.db.decision_observations.VIEW_SQL` 逐字相等(本迁移不改定义,只为重新展开 `d.*`)
_OBS_DDL = "CREATE VIEW decision_observations AS\nWITH base AS (\n    SELECT d.*,\n           COALESCE(d.account_id, 'main')                                        AS account_key,\n           COALESCE(d.stock_code, '')                                            AS stock_key,\n           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,\n           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,\n           CASE\n               WHEN d.action_type::text IN ('sell', 'reduce_30', 'reduce_50', 'clear', 'residual', 'short_sell') THEN 'short'\n               WHEN (d.action_type::text = 'hold' AND d.target_position_pct IS NOT NULL AND d.position_before IS NOT NULL AND d.target_position_pct <= d.position_before * 0.9 AND d.position_before - d.target_position_pct >= 0.005) THEN 'short'\n               WHEN d.action_type::text IN ('phantom_purge', 'switch', 'observe', 'reject') THEN 'none'\n               ELSE 'long'\n           END AS side\n    FROM decisions d\n    WHERE d.voided_at IS NULL\n      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')\n      AND COALESCE(d.source, '') <> 'mechanical'\n      AND NOT EXISTS (\n            SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e\n             WHERE e->>'audit' = 'dec244_unchanged' AND (e->>'unchanged')::boolean\n          )\n), grp AS (\n    SELECT account_key, stock_key, cn_date, side, actor,\n           count(*)                                                                 AS rows_n,\n           min(created_at)                                                          AS first_created_at,\n           max(created_at)                                                          AS last_created_at,\n           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,\n           array_agg(DISTINCT action_type::text)                                    AS action_types,\n           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,\n           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids\n    FROM base\n    GROUP BY 1, 2, 3, 4, 5\n), pick AS (\n    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *\n    FROM base\n    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC\n)\nSELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,\n       g.task_ids, g.action_types, g.decision_classes, g.version_ids\nFROM pick p\nJOIN grp g USING (account_key, stock_key, cn_date, side, actor)\n"
_OBS_DROP = "DROP VIEW IF EXISTS decision_observations"

#: 读数账 → tN 窗(与 `payoff_ledger.LEDGER_TN_DAYS` 同集合 · 测试钉)
LEDGER_SM_FIELDS: dict[str, tuple[str, ...]] = {
    "mainline_member_ledger": ("t1", "t5", "t20"),
    "shortlist_daily": ("t1", "t5", "t20"),
    "ignition_evidence_ledger": ("t1", "t5", "t10", "t20"),
}
#: 读数账 alpha 列的现有类型(新列跟旧列同类型)
_LEDGER_NUM_TYPE = {
    "mainline_member_ledger": "numeric(8,4)",
    "shortlist_daily": "numeric(8,4)",
    "ignition_evidence_ledger": "numeric",
}

#: decisions 新列(与 `size_matched_alpha.X_COLUMNS` 同集合 · 测试钉)
DECISIONS_X_COLUMNS: tuple[tuple[str, str], ...] = (
    ("entry_date_x", "date"),
    ("entry_open_x", "numeric"),
    ("bench_code_x", "text"),
    ("t1_return_x", "numeric"),
    ("t1_alpha_x", "numeric"),
    ("t5_return_x", "numeric"),
    ("t5_alpha_x", "numeric"),
    ("t10_return_x", "numeric"),
    ("t10_alpha_x", "numeric"),
    ("t20_return_x", "numeric"),
    ("t20_alpha_x", "numeric"),
    ("realize_return_x", "numeric"),
    ("realize_alpha_x", "numeric"),
)

#: decision_winrate_strata 新列(与 `decision_winrate_strata.X_METRIC_COLS` 同集合 · 测试钉)
STRATA_X_COLUMNS: tuple[tuple[str, str], ...] = (
    ("matured_n_x", "integer"),
    ("win_n_x", "integer"),
    ("win_rate_pct_x", "numeric"),
    ("avg_alpha_x", "numeric"),
    ("best_alpha_x", "numeric"),
    ("worst_alpha_x", "numeric"),
    ("n_eff_x", "numeric(10,2)"),
    ("insufficient_x", "boolean"),
)

# ⚠️ 注释文本禁两样:冒号紧跟非空白(SQLAlchemy 把 `:词` 当绑定参数 · 0287 修过)· 百分号(铁律 38 ③)。
#    时刻写「09点30分」、单位写「百分数」。新尺 alpha / 收益列注释里也不写「股 / 亿 / 元」这类单位词 ——
#    字典 `unit` 写「%」,单位守卫(test_w8 ⑤)要求注释里出现单位词时须是同一个。
_BENCH_TIERS = (
    "总市值大于等于 1000 亿 000300 沪深300 · 200 到 1000 亿 000905 中证500 · "
    "以下或读不到市值 000852 中证1000(src.core.size_benchmark)"
)

_DECISION_COMMENTS: dict[str, str] = {
    "entry_date_x": (
        "开盘入场尺的入场日(DEC-272)· 决策时刻之后第一个「当日 09点30分 开盘严格晚于决策时刻」的交易日 · "
        "该标的当日无可成交行(停牌 / 未到日 / 复权因子未回填)⇒ 整组 NULL,下次重跑自愈 · 口径 src.core.open_entry"
    ),
    "entry_open_x": "入场日开盘价,不复权原价(当天真实可成交价);收益按前复权同坐标另算 · DEC-272",
    "bench_code_x": (
        "开盘入场尺的基准指数(按入场前最后一个收盘日的总市值分档 · " + _BENCH_TIERS + ")· DEC-272"
    ),
    "realize_return_x": (
        "开盘入场尺 · 入场日开盘到第 realize_window_td 个交易日收盘(入场日算第 1 天)的收益 · 百分数 · "
        "DEC-272 · 与 realize_return(决策日收盘基)并行"
    ),
    "realize_alpha_x": (
        "开盘入场尺超额 · realize_return_x 减 bench_code_x 指数同一开盘到收盘窗的收益 · 百分数 · "
        "DEC-272 · 与 realize_alpha(沪深300 · 决策日收盘基)并行"
    ),
}
for _tn, _n in (("t1", 1), ("t5", 5), ("t10", 10), ("t20", 20)):
    _DECISION_COMMENTS[f"{_tn}_return_x"] = (
        f"开盘入场尺 · 入场日开盘到第 {_n} 个交易日收盘(入场日算第 1 天 · 持有 {_n} 个交易日)的收益 · 百分数 · "
        f"DEC-272 · 与 {_tn}_return(决策日收盘基)并行"
    )
    _DECISION_COMMENTS[f"{_tn}_alpha_x"] = (
        f"开盘入场尺超额 · {_tn}_return_x 减 bench_code_x 指数同一开盘到收盘窗的收益 · 百分数 · "
        f"DEC-272 · 与 {_tn}_alpha(沪深300 · 决策日收盘基)并行"
    )

_STRATA_COMMENTS: dict[str, str] = {
    "matured_n_x": "新尺(decisions.t1 / t5 / t20_alpha_x · 开盘入场 + 市值匹配)成熟行数 · DEC-272 · promise 行与 0288 之前的快照为 NULL",
    "win_n_x": "新尺方向感知胜出行数(多头 alpha_x 大于 0 / 卖出侧 alpha_x 小于 0)· DEC-272",
    "win_rate_pct_x": "新尺方向感知胜率(读数主口径 · DEC-272)· insufficient_x 时 NULL(诚实缺位)",
    "avg_alpha_x": "新尺平均超额(开盘入场 + 市值匹配 · 原始符号 · 卖出侧负 = 卖对)· DEC-272",
    "best_alpha_x": "新尺格内最大超额 · DEC-272",
    "worst_alpha_x": "新尺格内最小超额 · DEC-272",
    "n_eff_x": "新尺有效独立样本数(同日同簇折减 · insufficient_x 的判据来源)· DEC-272",
    "insufficient_x": "新尺样本不足(按 n_eff_x 判,拿不到交易日历退回 matured_n_x)· NULL = 本格不算新尺(promise 行 / 0288 之前的快照)· DEC-272",
}


def _ledger_comments(table: str, fields: tuple[str, ...]) -> dict[str, str]:
    out = {
        "bench_code_sm": f"市值匹配基准指数(按行日总市值分档 · {_BENCH_TIERS})· DEC-272",
    }
    for f in fields:
        out[f"{f}_alpha_sm"] = (
            f"市值匹配超额 · {f}_ret 减 bench_code_sm 指数同窗收益(行日收盘到其后第 {f[1:]} 个交易日收盘 · "
            f"与 {f}_alpha 同一算法)· 百分数 · DEC-272 · 与 {f}_alpha(沪深300)并行"
        )
    return out


def _comment(table: str, col: str, text: str) -> None:
    assert "'" not in text, f"{table}.{col} 注释里不许有单引号"
    op.execute(f"COMMENT ON COLUMN {table}.{col} IS '{text}'")


def _recreate_decision_views() -> None:
    """铁律 33 · DROP + CREATE 3 个 SELECT * 域视图 + 观察视图,重新展开列(照 0222 / 0269 / 0282 模板)."""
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


def upgrade() -> None:
    # ① 三本读数账 · 市值匹配超额
    for table, fields in LEDGER_SM_FIELDS.items():
        typ = _LEDGER_NUM_TYPE[table]
        adds = [f"ADD COLUMN IF NOT EXISTS {f}_alpha_sm {typ}" for f in fields]
        adds.append("ADD COLUMN IF NOT EXISTS bench_code_sm text")
        op.execute(f"ALTER TABLE {table} " + ", ".join(adds))
        for col, text in _ledger_comments(table, fields).items():
            _comment(table, col, text)

    # ② decisions · 开盘入场 + 市值匹配(加列后刷四个视图 · 铁律 33)
    op.execute(
        "ALTER TABLE decisions "
        + ", ".join(f"ADD COLUMN IF NOT EXISTS {c} {t}" for c, t in DECISIONS_X_COLUMNS)
    )
    for col, text in _DECISION_COMMENTS.items():
        _comment("decisions", col, text)
    _recreate_decision_views()

    # ③ 分层胜率 · 新尺读数并排
    op.execute(
        "ALTER TABLE decision_winrate_strata "
        + ", ".join(f"ADD COLUMN IF NOT EXISTS {c} {t}" for c, t in STRATA_X_COLUMNS)
    )
    for col, text in _STRATA_COMMENTS.items():
        _comment("decision_winrate_strata", col, text)


def downgrade() -> None:
    op.execute(
        "ALTER TABLE decision_winrate_strata "
        + ", ".join(f"DROP COLUMN IF EXISTS {c}" for c, _t in reversed(STRATA_X_COLUMNS))
    )
    # 视图依赖列 ⇒ 先 DROP 视图再 drop 列,最后按原定义重建
    for v in _DECISION_VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {v}")
    op.execute(_OBS_DROP)
    op.execute(
        "ALTER TABLE decisions "
        + ", ".join(f"DROP COLUMN IF EXISTS {c}" for c, _t in reversed(DECISIONS_X_COLUMNS))
    )
    _recreate_decision_views()
    for table, fields in LEDGER_SM_FIELDS.items():
        drops = ["DROP COLUMN IF EXISTS bench_code_sm"]
        drops += [f"DROP COLUMN IF EXISTS {f}_alpha_sm" for f in reversed(fields)]
        op.execute(f"ALTER TABLE {table} " + ", ".join(drops))
