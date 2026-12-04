"""0308 · DEC-289 施工基线 · 六张新表 + 三处加列(纯 expand · 铁律 35 · 2026-10-16)

施工方案 `docs/audits/PLAN-2026-10-16-phase-unit-desk-release.md`(W1 / W5 / W6 / W7 / W17 / W20 / W21 / W12);
设计与拍板原话 `docs/audits/DESIGN-2026-10-16-phase-unit-multi-membership.md` §12 ~ §20。
🔴 **为什么一次建全**:W1 / W5 / W6+W7 / W15 由四路子代理并行施工、共用一个测试库,各自写迁移会撞号成多头 ⇒
总控先把表结构一次定死(= 接缝契约),子代理只写读写代码,要改结构回报总控并入本迁移的后继。

| 表 / 列 | 归哪一步 | 写方 | 一句话 |
|---|---|---|---|
| `stock_main_driver_daily` | W1 | 夜里 job | 票的主驱动板块(20 日联动最高 · 涨停原因优先)+ ρ / β |
| `direction_segment_lifecycle_daily` | W5 | 夜里 job | 方向内各环节的情绪轴 × 趋势轴生命周期 + 链内迁移 |
| `stock_consensus_daily` | W6 | 夜里 job | 一致看多形态(锁仓 / 承接 / 分歧 / 出货 / 无)+ 失效信号 ⓐ~ⓔ |
| `forward_calibration_daily` | W7 | 收盘后 job | 画像 / 形态 / 主驱动 / 弹性分组 × T+1 / T+5 超额的前瞻校准表(只印读数) |
| `stock_structure_price` | W21 | 夜里 + 盘中 job | 结构价(甜点 / 确认 / 止损锚)· 夜价与盘中现价同表 |
| `desk_pass_ledger` | W20 | 执行官写口 + 机器 | 放过账:线在拉升而没出手,带读数理由(机器记未解释的) |
| `battle_plan_daily.lines` | W17 | 夜庭写口 | 线级授权:线额度 + 线内梯队 |
| `decisions.override_of` / `override_basis` | W12 | 写口 | 推翻默认先验(B 类规则)的标记与依据 |
| `desk_directives.initiative_kind` / `price_trace` / `rotation_of` | W20 / W21 / W19 | 执行官写口 | 主动性分类 · 夜价 / 现结构价 / 实际用价 · 换仓配对 |

部署:代码先上而本迁移未跑 ⇒ 各新 job 表不存在走软失败、读方印「没读成」;迁移先跑而代码未上 ⇒ 新表空、新列 NULL,旧代码不受影响。
🔴 铁律 33:`decisions` 加列 ⇒ 同一迁移 DROP + CREATE 三个域视图与观察视图(复用 0288 的重建函数 · 字面快照与 VIEW_SQL 逐字相等);
`v_desk_directive_ledger` 列是显式列出的 ⇒ 按 0297 字面重建并在末尾追加三新列。
⚠️ 注释里只用「· 」/ 全角冒号(SQLAlchemy text() 把 ASCII 冒号当 bind 参数 · 0304 / 0305 / 0307 同款)· 不用单引号与百分号。

Revision ID: 0308
Revises: 0307
Create Date: 2026-10-16
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

from alembic import op

revision = "0308"
down_revision = "0307"
branch_labels = None
depends_on = None

_HERE = Path(__file__).resolve().parent


def _sibling(filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"mig_{filename[:4]}", _HERE / filename)
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


#: 情绪轴闭集(与 `sentiment_phase` 五相同词 + quiet = 两轴皆无动静)· 环节级
SEGMENT_EMOTION_STATES = ("quiet", "ice", "repair", "ferment", "climax", "ebb")
#: 趋势轴闭集
SEGMENT_TREND_STATES = ("up", "flat", "down")
#: 一致看多形态闭集(设计稿 §16-1)
CONSENSUS_FORMS = ("lock", "absorb", "diverge", "distribute", "none")
#: 执行官主动性分类(设计稿 §18.2 ③ 统一授权表 · W20)
INITIATIVE_KINDS = (
    "list",
    "bench_sub",
    "line_new_first",
    "override",
    "add_intraday",
    "rotation",
    "conservative",
)


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


DDL_TABLES: tuple[str, ...] = (
    # ── W1 · 主驱动 ──────────────────────────────────────────────────────
    """
CREATE TABLE IF NOT EXISTS stock_main_driver_daily (
    trade_date      date        NOT NULL,
    code            text        NOT NULL,
    has_driver      boolean     NOT NULL,
    source          text        NOT NULL,
    driver_code     text,
    driver_name     text,
    driver_kind     text,
    rho             numeric(6,4),
    beta            numeric(8,4),
    n_days          integer     NOT NULL DEFAULT 0,
    window_td       integer     NOT NULL,
    runner_up       jsonb       NOT NULL DEFAULT '[]'::jsonb,
    inputs_presence jsonb       NOT NULL DEFAULT '{}'::jsonb,
    computed_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (trade_date, code),
    CONSTRAINT ck_main_driver_source CHECK (source IN ('limit_reason', 'corr', 'none')),
    CONSTRAINT ck_main_driver_kind CHECK (driver_kind IS NULL OR driver_kind IN ('concept', 'industry')),
    CONSTRAINT ck_main_driver_has CHECK ((source = 'none') = (NOT has_driver))
)
""",
    # ── W5 · 环节双轴生命周期 ────────────────────────────────────────────
    f"""
CREATE TABLE IF NOT EXISTS direction_segment_lifecycle_daily (
    trade_date       date        NOT NULL,
    direction_key    text        NOT NULL,
    segment_key      text        NOT NULL,
    segment_name     text        NOT NULL,
    concept_code     text,
    member_n         integer     NOT NULL DEFAULT 0,
    synthetic        boolean     NOT NULL DEFAULT false,
    emotion_state    text        NOT NULL,
    trend_state      text        NOT NULL,
    display_state    text        NOT NULL,
    state_pending    text,
    emotion_readings jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    trend_readings   jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    flow_readings    jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    pct_5d           numeric(8,3),
    flow_5d_yi       numeric(14,4),
    rank_5d          integer,
    rank_5d_prev     integer,
    inputs_presence  jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    computed_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (trade_date, direction_key, segment_key),
    CONSTRAINT ck_seg_emotion CHECK (emotion_state IN {_in(SEGMENT_EMOTION_STATES)}),
    CONSTRAINT ck_seg_trend CHECK (trend_state IN {_in(SEGMENT_TREND_STATES)})
)
""",
    # ── W6 · 一致看多形态 ────────────────────────────────────────────────
    f"""
CREATE TABLE IF NOT EXISTS stock_consensus_daily (
    trade_date            date        NOT NULL,
    code                  text        NOT NULL,
    form                  text        NOT NULL,
    form_basis            jsonb       NOT NULL DEFAULT '[]'::jsonb,
    fail_signals          jsonb       NOT NULL DEFAULT '[]'::jsonb,
    fail_hits             integer     NOT NULL DEFAULT 0,
    retail_absorb         numeric(6,2),
    retail_absorb_5d_jump numeric(6,2),
    inputs_presence       jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
    computed_at           timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (trade_date, code),
    CONSTRAINT ck_consensus_form CHECK (form IN {_in(CONSENSUS_FORMS)}),
    CONSTRAINT ck_consensus_fail_hits CHECK (fail_hits >= 0)
)
""",
    # ── W7 · 前瞻校准表 ──────────────────────────────────────────────────
    """
CREATE TABLE IF NOT EXISTS forward_calibration_daily (
    calc_date          date        NOT NULL,
    group_dim          text        NOT NULL,
    group_key          text        NOT NULL,
    window_kind        text        NOT NULL,
    horizon            text        NOT NULL,
    n                  integer     NOT NULL,
    n_days             integer     NOT NULL,
    mean_excess_pct    numeric(10,4),
    median_excess_pct  numeric(10,4),
    win_rate_pct       numeric(6,2),
    t_cluster          numeric(8,3),
    sample_from        date,
    sample_to          date,
    computed_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (calc_date, group_dim, group_key, window_kind, horizon),
    CONSTRAINT ck_fcal_window CHECK (window_kind IN ('full', 'recent20')),
    CONSTRAINT ck_fcal_horizon CHECK (horizon IN ('t1', 't5'))
)
""",
    # ── W21 · 结构价(夜价 + 盘中现价同表)─────────────────────────────
    """
CREATE TABLE IF NOT EXISTS stock_structure_price (
    trade_date          date        NOT NULL,
    code                text        NOT NULL,
    asof                timestamptz NOT NULL,
    asof_kind           text        NOT NULL,
    sweet_price         numeric(12,3),
    sweet_anchor_kind   text,
    confirm_price       numeric(12,3),
    confirm_anchor_kind text,
    ignition_price      numeric(12,3),
    ignition_date       date,
    supports            jsonb       NOT NULL DEFAULT '[]'::jsonb,
    stop_anchors        jsonb       NOT NULL DEFAULT '[]'::jsonb,
    atr20_pct           numeric(8,3),
    inputs_presence     jsonb       NOT NULL DEFAULT '{}'::jsonb,
    computed_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (trade_date, code, asof),
    CONSTRAINT ck_struct_asof_kind CHECK (asof_kind IN ('night', 'live'))
)
""",
    # ── W20 · 放过账 ─────────────────────────────────────────────────────
    """
CREATE TABLE IF NOT EXISTS desk_pass_ledger (
    id          bigserial   PRIMARY KEY,
    trade_date  date        NOT NULL,
    task_id     text        NOT NULL,
    line_key    text        NOT NULL,
    event_ref   text,
    codes       text[]      NOT NULL DEFAULT '{}'::text[],
    kind        text        NOT NULL,
    reason      text,
    readings    jsonb       NOT NULL DEFAULT '{}'::jsonb,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_desk_pass_kind CHECK (kind IN ('explained', 'unexplained'))
)
""",
)

DDL_INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS ix_main_driver_code_date ON stock_main_driver_daily (code, trade_date DESC)",
    "CREATE INDEX IF NOT EXISTS ix_main_driver_date_driver ON stock_main_driver_daily (trade_date, driver_code)",
    "CREATE INDEX IF NOT EXISTS ix_seg_life_dir_date ON direction_segment_lifecycle_daily (direction_key, trade_date DESC)",
    "CREATE INDEX IF NOT EXISTS ix_consensus_code_date ON stock_consensus_daily (code, trade_date DESC)",
    "CREATE INDEX IF NOT EXISTS ix_struct_code_asof ON stock_structure_price (code, asof DESC)",
    "CREATE INDEX IF NOT EXISTS ix_desk_pass_date ON desk_pass_ledger (trade_date, line_key)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_desk_pass_event ON desk_pass_ledger (trade_date, task_id, line_key, event_ref) "
    "WHERE event_ref IS NOT NULL",
)

_TABLE_COMMENTS: dict[str, str] = {
    "stock_main_driver_daily": (
        "DEC-289 W1 · 票的主驱动板块 · 一行一只票一个交易日 · 票所属同花顺概念 / 行业里近 window_td 个交易日与票日收益联动最高者 · "
        "当日涨停用涨停原因首词覆盖(source=limit_reason)· 最高 rho 低于 MAIN_DRIVER_RHO_MIN ⇒ has_driver=false · source=none(个股行情)· "
        "driver_* 仍填最佳候选供读者看到最高只有多少 · pool / financial_state 类概念不算 · 只用于短线分组与风险 · 研究归属不改"
    ),
    "direction_segment_lifecycle_daily": (
        "DEC-289 W5 · 方向内各环节(active_directions.parallel_sectors)的双轴生命周期 · 情绪轴(涨停 / 连板 / 炸板)× 趋势轴(宽度 / 站上 MA20 / 20 日新高 / 资金)· "
        "时间尺度 5 ~ 20 日 · 当日涨跌另列 · 翻转需约定读数连续 2 日(state_pending 记候选)· 链内迁移 = rank_5d 对 rank_5d_prev"
    ),
    "stock_consensus_daily": (
        "DEC-289 W6 · 一致看多形态 · lock 锁仓 / absorb 承接 / diverge 分歧 / distribute 出货 / none · form_basis 为依据读数 · "
        "fail_signals 为失效信号 a~e(强手翻转 · 放量收均价下或长上影 · 散户接盘度 5 日跳升 · 锁仓型开板回封失败或封单骤减 · 缝合主线龙头断板次日分流失败)· "
        "散户接盘度看变化不看水平 · 一条命中 = 警示 · 两条 = 离场(读数 · 动作归庭与执行官)"
    ),
    "forward_calibration_daily": (
        "DEC-289 W7 · 前瞻校准表 · 每日重算 · 分组(group_dim · group_key)× 窗口(full 全史 / recent20 近 20 日)× 尺度(t1 / t5)的超额(减同日全体)· "
        "中位 · 胜率 · n · 按交易日聚类 t · 只印读数不进任何闸(B 类先验)"
    ),
    "stock_structure_price": (
        "DEC-289 W21 · 结构价 · 夜价(asof_kind=night · trade_date = 计算所依据的收盘日)与盘中现价(asof_kind=live · trade_date = 当日)同表 · "
        "甜点 / 确认与 research_layer 同一公式 · supports 与 stop_anchors 为结构锚候选 · 读法 = 取该票 asof 最新一行 · 夜价与现价并排印"
    ),
    "desk_pass_ledger": (
        "DEC-289 W20 · 放过账 · 线在拉升(LINE_PULSE surge)而执行官没出手 · explained = 执行官写了带读数理由(desk_act op=pass)· "
        "unexplained = 机器在约定时限内既没见买入指令也没见理由时补记 · 周会按线龙头与梯队首位反事实算"
    ),
}

_COLUMN_COMMENTS: dict[tuple[str, str], str] = {
    ("battle_plan_daily", "lines"): (
        "DEC-289 W17 · 线级授权 · 每条明日主攻缝合主线一项 · line_key / name / quota(= battle_plan.SAME_LINE_MAX)/ bench 梯队 · "
        "梯队成员带机器预审 / 形态 / 弹性 / 资金假设 / 条件剧本 · 清单 items = 各线梯队首选"
    ),
    ("decisions", "override_of"): (
        "DEC-289 W12 · 本条推翻了哪几条默认先验(B 类规则名 · 如 bet_window / ignition_position / climax_channel / hot_money_exit / buy_zone)· NULL = 没推翻"
    ),
    ("decisions", "override_basis"): (
        "DEC-289 W12 · 推翻依据 · 至少 2 条独立的筹码 / 资金结构读数 + 主驱动或缝合主线不在退潮 + A 类与红旗 hard 未命中 · 写口核"
    ),
    ("desk_directives", "initiative_kind"): (
        "DEC-289 W20 · 执行官主动性分类 · list 清单内 / bench_sub 梯队换车 / line_new_first 新主线首笔 / override 区间外推翻 / "
        "add_intraday 盈利仓当日加仓 / rotation 换仓 / conservative 保守方向(不买 晚买 少买 提前走 减仓 收紧)· NULL = 旧行"
    ),
    ("desk_directives", "price_trace"): (
        "DEC-289 W21 · 价位留痕 · night 夜价 / live 现结构价 / used 实际用价 / anchor_kind 锚类 / stop 止损与锚类 / shares_machine 以损定仓股数"
    ),
    (
        "desk_directives",
        "rotation_of",
    ): "DEC-289 W19 · 换仓配对 · 本条与哪条指令(decision_id)是同一次以弱换强",
}

#: 0297 的显式列视图 + 三新列(末尾追加 · CREATE OR REPLACE 只允许尾部加列)
_LEDGER_VIEW_SQL = """
CREATE OR REPLACE VIEW v_desk_directive_ledger AS
SELECT dd.decision_id, dd.trade_date, dd.task_id, dd.code, dd.action, dd.playbook_ref,
       dd.parent_decision_id, dd.arrival_id, dd.offlist, dd.quick_check, dd.card_sent_at,
       dd.user_response, dd.responded_at, dd.response_note,
       dd.basis_kind, dd.basis_readings, dd.user_ack, dd.timing_only, dd.response_scope,
       d.target_position_pct, d.reasons, d.created_at AS decided_at,
       (SELECT min(f.created_at) FROM decisions f
         WHERE f.stock_code = dd.code AND f.decision_class = 'execution'
           AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at
           AND f.created_at::date = dd.trade_date) AS first_fill_at,
       dd.initiative_kind, dd.price_trace, dd.rotation_of
FROM desk_directives dd
LEFT JOIN decisions d ON d.decision_id = dd.decision_id
"""


def _comment_table(table: str, text: str) -> None:
    assert "'" not in text, f"{table} 注释里不许有单引号"
    op.execute(f"COMMENT ON TABLE {table} IS '{text}'")


def _comment_col(table: str, col: str, text: str) -> None:
    assert "'" not in text, f"{table}.{col} 注释里不许有单引号"
    op.execute(f"COMMENT ON COLUMN {table}.{col} IS '{text}'")


def upgrade() -> None:
    for ddl in DDL_TABLES:
        op.execute(ddl)
    for ddl in DDL_INDEXES:
        op.execute(ddl)
    for table, text in _TABLE_COMMENTS.items():
        _comment_table(table, text)

    op.execute(
        "ALTER TABLE battle_plan_daily ADD COLUMN IF NOT EXISTS lines jsonb NOT NULL DEFAULT '[]'::jsonb"
    )

    op.execute(
        "ALTER TABLE desk_directives "
        "ADD COLUMN IF NOT EXISTS initiative_kind text, "
        "ADD COLUMN IF NOT EXISTS price_trace jsonb, "
        "ADD COLUMN IF NOT EXISTS rotation_of uuid"
    )
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_initiative_kind"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_initiative_kind "
        f"CHECK (initiative_kind IS NULL OR initiative_kind IN {_in(INITIATIVE_KINDS)})"
    )
    op.execute(_LEDGER_VIEW_SQL)

    # 铁律 33 · decisions 加列 ⇒ 同一迁移重建三个域视图 + 观察视图
    op.execute(
        "ALTER TABLE decisions "
        "ADD COLUMN IF NOT EXISTS override_of text[], "
        "ADD COLUMN IF NOT EXISTS override_basis jsonb"
    )
    _sibling("0288_size_matched_alpha.py")._recreate_decision_views()

    for (table, col), text in _COLUMN_COMMENTS.items():
        _comment_col(table, col, text)


def downgrade() -> None:
    m0297 = _sibling("0297_dec287_w1a_desk_expand.py")
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(m0297._LEDGER_VIEW_SQL)
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_initiative_kind"
    )
    op.execute(
        "ALTER TABLE desk_directives DROP COLUMN IF EXISTS rotation_of, "
        "DROP COLUMN IF EXISTS price_trace, DROP COLUMN IF EXISTS initiative_kind"
    )
    op.execute("ALTER TABLE battle_plan_daily DROP COLUMN IF EXISTS lines")
    m0288 = _sibling("0288_size_matched_alpha.py")
    for v in m0288._DECISION_VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {v}")
    op.execute(m0288._OBS_DROP)
    op.execute(
        "ALTER TABLE decisions DROP COLUMN IF EXISTS override_basis, DROP COLUMN IF EXISTS override_of"
    )
    m0288._recreate_decision_views()
    for table in (
        "desk_pass_ledger",
        "stock_structure_price",
        "forward_calibration_daily",
        "stock_consensus_daily",
        "direction_segment_lifecycle_daily",
        "stock_main_driver_daily",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table}")
