"""0330 · expand:整链施工(2026-11-09 · DEC-331)夜里机械层 + 写口的六张新表 / 新列

依据:`docs/audits/PLAN-2026-11-09-chain-construction.md` §1.1 ~ §1.10(接口约定)· `DESIGN-2026-11-09-night-to-desk-chain.md` §11 v2。

| 表 / 列 | 约定 | 写方 | 读方 |
|---|---|---|---|
| `line_auction_confirm_daily` | 1.1 · 09:26 线竞价确认(机器同一把尺 · 庭可按线覆写) | `src/fetch/line_auction_confirm.py`(竞价全景同一次快照) | 作战台 · `query_battle_plan.auction_confirm` |
| `battle_plan_daily.emergent` | 1.2 · 作战计划冒头槽 | `record_battle_plan` | 盯盘面 / 叫醒(P1)· `query_battle_plan.emergent` |
| `market_state_daily` | 1.3 · 市场两层状态(机器标签 · 近 10 日平滑 · 冒头名额 · 盯盘宽度 · 研判场同意 / 反驳) | `src/fetch/market_state.py` + MCP `record_market_state_ruling` | 证据包全景席状态块 · 作战计划冒头条数核 · 盯盘宽度 |
| `emergent_candidates_daily` | 1.4 · 冒头候选(各来源写清查准) | `src/fetch/emergent_candidates.py` | 证据包 · 研判场 · 线席入席 |
| `event_calendar` | 1.7 · 已知未来事件 + 当晚重大消息分级 | MCP `record_event_calendar` | `query_event_calendar` · 证据包「未来 1~5 日」 |
| `design_usage_ledger` | 1.10 · 「用没用」账 | `src/fetch/design_usage_ledger.py` + 写口闸门留痕 | 18:20 日报「用没用」段 |
| `line_leader_ruling` 加列 | 1.5 / 1.6 · 冒头席 + 线判断(延续 / 分化 / 转弱 + 机器可判证伪)+ 结算 | `record_line_leader` · 结算 `market_state` 作业 | 证据包结算扩展 |

`battle_plan_daily` 没有任何 view 引用(现查 0292 / 0308 两个 view 都只读 `desk_directives` / `decisions`)⇒ 铁律 33 不需刷 view;
`line_leader_ruling` 同样无 view。expand-only(铁律 35):只加表加列,不动旧列;downgrade 逆序删。

🔴 **同迁移重建 `v_desk_directive_ledger`(P1 接缝转来 · #1158 同病 · 2026-11-09)**:作战台指令成交是把**指令那条 decision 自己**
置 `actually_executed=true` 并在 `update_log` 落 `audit='dec128_execution'`(带 `executed_at` · `record_execution`);视图原先
`first_fill_at` 只认另起的 `decision_class='execution'` 行 ⇒ 指令自身成交漏算(11-09 XXXXXX 3dc43f37 / XXXXXX 8e957217 被提醒卡报成未执行)。
现在 `first_fill_at = LEAST(另起成交行最早时刻, 指令自身 dec128_execution 的 executed_at)`(LEAST 忽略 NULL)· 列序 / 类型不变 ·
DROP + CREATE(铁律 33)· downgrade 还原 0308 的定义。

Revision ID: 0330
Revises: 0329
"""

from __future__ import annotations

from alembic import op

revision = "0330"
down_revision = "0329"
branch_labels = None
depends_on = None

#: 1.10 「用没用」账的元素闭集(与 `src/fetch/design_usage_ledger.ELEMENTS` 同一份 · 测试钉相等)
_USAGE_ELEMENTS = (
    "auction_confirm_sizing",
    "auction_confirm_b5",
    "emergent_slot_used",
    "emergent_ready_fired",
    "new_burst_prior_hit",
    "new_burst_prior_overridden",
    "seat_new_source",
    "state_ruling_disagree",
    "line_chip_row_cited",
    "catalyst_line_added",
)
_STATE_LABELS = ("inst_herd", "broad_bull", "rotation", "small_shrink", "defense", "ice", "repair")
_EVENT_KINDS = (
    "meeting",
    "data_release",
    "policy_window",
    "industry_event",
    "earnings_season",
    "index_rebalance",
    "overseas",
    "news",
)


#: 0308 的定义(downgrade 还原 · 逐字)
_LEDGER_VIEW_SQL_0308 = """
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

#: 本迁移的定义:first_fill_at 也认指令自身成交(列序 / 列型与 0308 相同)
_LEDGER_VIEW_SQL = """
CREATE VIEW v_desk_directive_ledger AS
SELECT dd.decision_id, dd.trade_date, dd.task_id, dd.code, dd.action, dd.playbook_ref,
       dd.parent_decision_id, dd.arrival_id, dd.offlist, dd.quick_check, dd.card_sent_at,
       dd.user_response, dd.responded_at, dd.response_note,
       dd.basis_kind, dd.basis_readings, dd.user_ack, dd.timing_only, dd.response_scope,
       d.target_position_pct, d.reasons, d.created_at AS decided_at,
       LEAST(
         (SELECT min(f.created_at) FROM decisions f
           WHERE f.stock_code = dd.code AND f.decision_class = 'execution'
             AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at
             AND f.created_at::date = dd.trade_date),
         (SELECT min(COALESCE(x->>'executed_at', x->>'recorded_at')::timestamptz)
            FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) x
           WHERE d.actually_executed IS TRUE AND x->>'audit' = 'dec128_execution'
             AND COALESCE(x->>'executed_at', x->>'recorded_at') IS NOT NULL)
       ) AS first_fill_at,
       dd.initiative_kind, dd.price_trace, dd.rotation_of
FROM desk_directives dd
LEFT JOIN decisions d ON d.decision_id = dd.decision_id
"""


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    # ── 1.1 · 09:26 线竞价确认 ────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS line_auction_confirm_daily (
            trade_date          DATE NOT NULL,
            line_key            TEXT NOT NULL,
            line_name           TEXT,
            source              TEXT NOT NULL CHECK (source IN ('plan_line', 'emergent', 'catalyst', 'auction_anomaly')),
            sources             TEXT[] NOT NULL DEFAULT '{}',
            n_members           INTEGER NOT NULL DEFAULT 0,
            n_auction_limit_up  INTEGER NOT NULL DEFAULT 0,
            n_gap_ge5           INTEGER NOT NULL DEFAULT 0,
            median_gap_pct      NUMERIC,
            verdict             TEXT NOT NULL CHECK (verdict IN ('confirmed', 'not_confirmed', 'unknown')),
            ruler               TEXT NOT NULL,
            override            JSONB,
            refs                JSONB NOT NULL DEFAULT '{}'::jsonb,
            members             JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, line_key)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE line_auction_confirm_daily IS "
        "'09:26 线竞价确认(整链 1.1 · DEC-331)· 名单 = 作战计划 lines[] ∪ emergent[] ∪ 哨兵隔夜催化线 ∪ 竞价涨停 ≥2 只的线 · "
        "机器同一把尺 confirmed ⇔ 成员竞价涨停 ≥2 ∨(高开 ≥5 个点 ≥3 只 ∧ 中位高开 ≥2 个点)· 成员 <3 ⇒ unknown · "
        "override = 庭按线覆写 {min_limit_up, min_gap_ge5, reason} · 写方 src/fetch/line_auction_confirm.py'"
    )
    # ── 1.2 · 作战计划冒头槽 ──────────────────────────────────────────────
    op.execute(
        "ALTER TABLE battle_plan_daily ADD COLUMN IF NOT EXISTS emergent JSONB NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute(
        "COMMENT ON COLUMN battle_plan_daily.emergent IS "
        "'冒头槽(整链 1.2 · DEC-331):[{line_key, line_name, why[], confirm{kind, min_limit_up, two_snapshots}, "
        "picks[{code, role leader|front, tactic ⑤⑥①④, buy_zone, stop, falsification, money_hypothesis}], first_tranche_pct}] · "
        "条数 ≤ 当晚 market_state_daily.emergent_slots · 写口 record_battle_plan'"
    )
    # ── 1.3 · 市场两层状态 ────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS market_state_daily (
            trade_date      DATE PRIMARY KEY,
            index_layer     JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            short_layer     JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            machine_label   TEXT NOT NULL CHECK (machine_label IN ({_in(_STATE_LABELS)})),
            smoothed_label  TEXT CHECK (smoothed_label IN ({_in(_STATE_LABELS)})),
            days_in_label   INTEGER,
            emergent_slots  INTEGER NOT NULL,
            watch_breadth   INTEGER NOT NULL,
            ruler           TEXT NOT NULL,
            basis           JSONB NOT NULL DEFAULT '[]'::jsonb,
            ruling          JSONB,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE market_state_daily IS "
        "'市场两层状态(整链 1.3 · DEC-331)· 机器标签说的是这一段(周 / 月级),不是明天 · 只管冒头名额与盯盘宽度,不碰仓位与买不买 · "
        "ruling = 研判场同意 / 反驳(MCP record_market_state_ruling)· 写方 src/fetch/market_state.py'"
    )
    # ── 1.4 · 冒头候选 ────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS emergent_candidates_daily (
            trade_date      DATE NOT NULL,
            line_key        TEXT NOT NULL,
            line_name       TEXT,
            sources         TEXT[] NOT NULL,
            readings        JSONB NOT NULL DEFAULT '{}'::jsonb,
            members         JSONB NOT NULL DEFAULT '[]'::jsonb,
            precision_note  TEXT NOT NULL,
            settle          JSONB,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, line_key)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE emergent_candidates_daily IS "
        "'冒头候选(整链 1.4 · DEC-331)· sources ⊆ limit_plus_unsealed / rank_rising / research_ignition / radar_ignite / catalyst · "
        "precision_note 只有 limit_plus_unsealed 写「历史查准约一成」· settle = 次日实际名次(结算)· 写方 src/fetch/emergent_candidates.py'"
    )
    # ── 1.7 · 事件日历 ────────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS event_calendar (
            id           BIGSERIAL PRIMARY KEY,
            event_date   DATE NOT NULL,
            kind         TEXT NOT NULL CHECK (kind IN ({_in(_EVENT_KINDS)})),
            title        TEXT NOT NULL CHECK (length(title) >= 4),
            scope        JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            strength     TEXT NOT NULL CHECK (strength IN ('strong', 'mid', 'weak')),
            source       TEXT NOT NULL CHECK (length(source) >= 2),
            recorded_by  TEXT NOT NULL,
            created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_event_calendar UNIQUE (event_date, kind, title)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_event_calendar_date ON event_calendar (event_date)")
    op.execute(
        "COMMENT ON TABLE event_calendar IS "
        "'已知未来事件 + 当晚新增重大消息分级(整链 1.7 · DEC-331)· source 必填 · 写方 MCP record_event_calendar(研判场)· "
        "读方 query_event_calendar / 证据包「未来 1~5 日」· 机器拿得到的固定日程先空着,不臆造'"
    )
    # ── 1.10 · 「用没用」账 ───────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS design_usage_ledger (
            trade_date  DATE NOT NULL,
            element     TEXT NOT NULL CHECK (element IN ({_in(_USAGE_ELEMENTS)})),
            n           INTEGER NOT NULL DEFAULT 0 CHECK (n >= 0),
            detail      JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, element)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE design_usage_ledger IS "
        "'「用没用」账(整链 1.10 · DEC-331 · 铁律 53)· 每个新元素每天改了几个动作 · 连续 10 个交易日 n=0 ⇒ 18:20 日报列死件候选(不自动删)· "
        "写方 src/fetch/design_usage_ledger.py(18:15)+ 写口闸门命中留痕(new_burst_prior_hit)'"
    )
    # ── 1.5 / 1.6 · 线龙头裁定加冒头席 + 线判断 ─────────────────────────
    op.execute(
        "ALTER TABLE line_leader_ruling ADD COLUMN IF NOT EXISTS seat_kind TEXT NOT NULL DEFAULT 'line'"
    )
    op.execute(
        "ALTER TABLE line_leader_ruling ADD CONSTRAINT ck_llr_seat_kind CHECK (seat_kind IN ('line', 'emergent'))"
    )
    op.execute("ALTER TABLE line_leader_ruling ADD COLUMN IF NOT EXISTS line_view TEXT")
    op.execute(
        "ALTER TABLE line_leader_ruling ADD CONSTRAINT ck_llr_line_view "
        "CHECK (line_view IS NULL OR line_view IN ('延续', '分化', '转弱'))"
    )
    op.execute("ALTER TABLE line_leader_ruling ADD COLUMN IF NOT EXISTS line_view_falsifier JSONB")
    op.execute("ALTER TABLE line_leader_ruling ADD COLUMN IF NOT EXISTS line_view_settle JSONB")
    op.execute(
        "COMMENT ON COLUMN line_leader_ruling.line_view IS "
        "'研判场线判断(整链 1.6)· 延续 / 分化 / 转弱(不用「分歧 / 退潮 / 待分流」字样)· 配 line_view_falsifier {metric, op, value, text} 机器可判'"
    )
    # ── P1 接缝 · #1158 同病:指令自身成交也算 first_fill_at(铁律 33 · 同迁移 DROP + CREATE)──
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_LEDGER_VIEW_SQL)
    op.execute(
        "COMMENT ON VIEW v_desk_directive_ledger IS "
        "'作战台指令账 · first_fill_at = 另起成交行与指令自身成交(update_log dec128_execution 的 executed_at)取早的那个(迁移 0330)'"
    )
    op.execute(
        "COMMENT ON COLUMN line_leader_ruling.line_view_settle IS "
        "'线判断结算(次日主线页按 falsifier 字面求值 · {next_day, next_rank, next_n_up, falsified, at})· 写方 market_state 作业'"
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute(_LEDGER_VIEW_SQL_0308)
    op.execute("ALTER TABLE line_leader_ruling DROP CONSTRAINT IF EXISTS ck_llr_line_view")
    op.execute("ALTER TABLE line_leader_ruling DROP CONSTRAINT IF EXISTS ck_llr_seat_kind")
    for c in ("line_view_settle", "line_view_falsifier", "line_view", "seat_kind"):
        op.execute(f"ALTER TABLE line_leader_ruling DROP COLUMN IF EXISTS {c}")
    op.execute("DROP TABLE IF EXISTS design_usage_ledger")
    op.execute("DROP TABLE IF EXISTS event_calendar")
    op.execute("DROP TABLE IF EXISTS emergent_candidates_daily")
    op.execute("DROP TABLE IF EXISTS market_state_daily")
    op.execute("ALTER TABLE battle_plan_daily DROP COLUMN IF EXISTS emergent")
    op.execute("DROP TABLE IF EXISTS line_auction_confirm_daily")
