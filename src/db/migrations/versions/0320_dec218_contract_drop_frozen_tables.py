"""0320 · DEC-218 §4.6 contract:DROP 冻结的退役子系统表 + 两张同期停写的表(AUDIT-2026-10-29 A10 · 用户 10-29 拍板(略))· **contract**

## 删什么(逐张现查 @2026-10-29 · MCP `adhoc_readonly_sql` · 写方停在 09-04 前后 ∧ 代码 / 登记表 / spec / MCP 四处无在用读写)

| 表 | 行 | 最后写入 | 判死依据 |
|---|---:|---|---|
| `calibration_metrics_daily` | 477 | 09-04 18:10 | 校准链随 DEC-218 D9 退役(`quality_tier` 第 4 段整段删)· §4.6 冻结 |
| `model_calibration` | 110 | 09-04 06:45 | 同上;`record_decision` 函数内零读取 · 生成器靠 `_shared/_archive` 漏报成有读方 |
| `cowork_task_runs` | 13 | 09-04 21:40 | Cowork 夜链看门退役 · `night_chain_runs` 接替(DEC-218 D4)· §4.6 |
| `shadow_positions` | 23 | 09-04 05:40 | 影子仓退役(DEC-218 D9 · `shadow_nav` 已删)· §4.6 |
| `shadow_strategy_epochs` | 2 | 08-27 17:43 | 同上(被 `shadow_positions` / `shadow_virtual_orders` 外键引用) |
| `shadow_virtual_orders` | 0 | 从未写 | 同上 · §4.6 |
| `source_contest_ledger` | 46 | 08-30 19:00 | 源竞赛静音线退役(DEC-218 D9 · `pool_gc` / `candidate_pool` 读分支已删)· §4.6 |
| `source_registry` | 10 | 08-29 17:14 | 同上(被 `source_contest_ledger` 外键引用 · 冻结) |
| `coverage_dossier` | 161 | 09-04 03:12 | 档案家族退役(DEC-218 D2 · 10 模块 5 job 已删)· §4.6 |
| `v_dossier_l2_current`(视图) | — | — | 读 `coverage_dossier` 的唯一视图 · 随表退役(铁律 33:先删视图) |
| `dossier_queue` | 525 | 09-04 20:15 | 同上(外键引用 `coverage_dossier`)· §4.6 |
| `risk_circuit_breaker_state` | 2 | 09-04 16:15 | t1 熔断温度计随三轨退役(DEC-218 D5 / D9)· 生成器把一次性脚本算成写方而漏报 |
| `t_grant_daily` | 12 | 09-03 04:19 | 做T 固定价格子系统退役(DEC-218 D5)· §4.6 |
| `intraday_t_card_log` | 90 | 09-04 15:50 | 同上 · §4.6 |
| `verifiable_claims` | 42 | 09-04 17:30 | 可证伪声明回路退役(DEC-218 D9)· §4.6 |
| `desk_offlist_proposals` | 0 | 从未写 | 6 位拍板码整条拆除(DEC-287 D-2)· 写方已删(略) |

依据:DEC-218 §4.6 拍板 ①(略)+ `pending_work#375` 2026-09-18 销账「要 DROP 时另开 contract migration,
不设日期门」+ AUDIT-2026-10-29 B10 用户当日拍板(略)。`wiring_registry` 里点名这些表的 12 条边全是 `retired`
(`check_wiring_gate` 不探 retired 行)· `constant_registry.distribution_sql` / `handoff_registry` / 视图 / 触发器 / 函数现查 0 引用。
⚪ **不删** `stk_account_weekly`(192 行 · 2019 起停采):`config/tushare_field_mapping.yaml` 登记 `eod_slot: none`(审计 E 组 ·
2026-06-17 拍板(略)· 手动仍可抓)= 有意停采的槽位,不是死表。

## 🔴 顺序(铁律 35 contract · 铁律 46.2 删前导出)

代码侧的读写引用已在同一分支撤净(先 expand 后 contract:跑着的旧进程 09-04 起就不碰这些表)⇒ 本迁移可直接上;
部署走 `scripts/deploy_prod_migration.py`(禁重启窗拒跑 · 迁移 → 核 heads → 重启)。

**生产库上本迁移先导出再删**(同一事务):逐表 `json_agg(row_to_json(t))` 写进**这一次的时间戳目录**
`var/backups/dec218_contract_<YYYYmmdd_HHMMSS>/<表>.json` + `manifest.json`;对账数的是**从磁盘回读**的行数,
与 `count(*)` 对不上 ⇒ 抛错、一张不删;目录已存在 ⇒ 拒写(upgrade → downgrade → 再 upgrade 不会拿空表覆盖真备份)。
测试库不导出。数据另有 NAS 夜备份(`pg_dump` 全库)兜底。

## downgrade

重建 15 张表 + 1 个视图的 **schema**(删表前 DDL · `pg_dump --schema-only --no-owner --no-privileges --no-comments` 取自测试库 @2026-10-29)·
不恢复数据(数据在导出 JSON 里)。理由同 0250:更早迁移的 downgrade 会动这些表(如 0087 改 `model_calibration` 主键),不重建会让降级链断在那里。

Revision ID: 0320
Revises: 0319
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from alembic import op

revision: str = "0320"
down_revision: str | Sequence[str] | None = "0319"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROD_DB = "china_invest"
EXPORT_DIR = Path(__file__).resolve().parents[4] / "var" / "backups"

#: 先删的视图(铁律 33)
DROPPED_VIEWS: tuple[str, ...] = ("v_dossier_l2_current",)

#: 删表顺序 = 外键依赖逆序(引用方先删)· 单测钉「与 docstring 表、downgrade DDL 三处同一份」
DROPPED_TABLES: tuple[str, ...] = (
    "dossier_queue",  # → coverage_dossier
    "coverage_dossier",
    "shadow_positions",  # → shadow_strategy_epochs
    "shadow_virtual_orders",  # → shadow_strategy_epochs
    "shadow_strategy_epochs",
    "source_contest_ledger",  # → source_registry
    "source_registry",
    "calibration_metrics_daily",
    "model_calibration",
    "cowork_task_runs",
    "risk_circuit_breaker_state",
    "t_grant_daily",
    "intraday_t_card_log",
    "verifiable_claims",
    "desk_offlist_proposals",
)


def export_problems(counts: dict[str, int], exported: dict[str, int]) -> list[str]:
    """删前导出对账(纯函数)· `counts` = 删前 `count(*)` · `exported` = 写进 JSON 的行数."""
    out: list[str] = []
    for t, n in sorted(counts.items()):
        if t not in exported:
            out.append(f"{t} 没导出")
        elif exported[t] != n:
            out.append(f"{t} 导出 {exported[t]} 行 ≠ 表里 {n} 行")
    return out


def _present_tables(bind: Any) -> list[str]:
    rows = bind.exec_driver_sql(
        "SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace"
    ).fetchall()
    have = {str(r[0]) for r in rows}
    return [t for t in DROPPED_TABLES if t in have]


def export_dir_for(stamp: str, base: Path = EXPORT_DIR) -> Path:
    """这一次导出的目录 `var/backups/dec218_contract_<北京时间戳>/`(纯函数).

    🔴 独立评审 2026-10-29 #4:原写固定文件名 ⇒ upgrade → downgrade(重建的是**空表**)→ 再 upgrade 会用 `[]` 覆盖真备份。
    每次导出一个新目录(与 0250 导出清单同法),同名目录已存在 ⇒ 拒写(不覆盖任何已有备份)。
    """
    return base / f"dec218_contract_{stamp}"


def _export_before_drop(bind: Any, *, base: Path = EXPORT_DIR, stamp: str | None = None) -> Path:
    present = _present_tables(bind)
    counts: dict[str, int] = {}
    exported: dict[str, int] = {}
    st = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = export_dir_for(st, base)
    if out_dir.exists():
        raise RuntimeError(
            f"0320 拒绝删表:导出目录 {out_dir} 已存在(不覆盖已有备份 · 换个时刻重跑)"
        )
    out_dir.mkdir(parents=True)
    for t in present:
        counts[t] = int(bind.exec_driver_sql(f"SELECT count(*) FROM {t}").scalar() or 0)  # noqa: S608 · 名来自常量
        payload = bind.exec_driver_sql(
            f"SELECT coalesce(json_agg(row_to_json(x)), '[]'::json)::text FROM {t} x"  # noqa: S608
        ).scalar()
        f = out_dir / f"{t}.json"
        f.write_text(
            json.dumps(json.loads(payload or "[]"), ensure_ascii=False, indent=1), encoding="utf-8"
        )
        # 对账数的是**磁盘上回读**的行数(不是内存里的 len · 写半截 / 编码坏了这里才看得见)
        exported[t] = len(json.loads(f.read_text(encoding="utf-8")))
    problems = export_problems(counts, exported)
    if problems:
        raise RuntimeError("0320 拒绝删表(删前导出对账不过):" + " · ".join(problems[:6]))
    (out_dir / "manifest.json").write_text(
        json.dumps(
            {"exported_at": st, "tables": counts, "verified_from_disk": exported},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    return out_dir


def upgrade() -> None:
    bind = op.get_bind()
    if bind.exec_driver_sql("SELECT current_database()").scalar() == PROD_DB:
        _export_before_drop(bind)
    for v in DROPPED_VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {v}")
    for t in DROPPED_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {t}")


#: 0319 时(删表前)15 张表 + 1 视图的 schema(测试库 `pg_dump --schema-only` @2026-10-29 · 只换成 IF NOT EXISTS)
_DDL = """
CREATE TABLE IF NOT EXISTS public.calibration_metrics_daily (
    date date NOT NULL,
    account_id text NOT NULL,
    track text NOT NULL,
    lookback_days integer NOT NULL,
    sample_n integer NOT NULL,
    base_rate numeric(8,6),
    brier numeric(8,6),
    reliability numeric(8,6),
    resolution numeric(8,6),
    uncertainty numeric(8,6),
    bss numeric(8,6),
    ece numeric(8,6),
    mce numeric(8,6),
    distinct_preds integer,
    bins json,
    computed_at timestamp with time zone DEFAULT now(),
    spec_cohort text DEFAULT '__all__'::text NOT NULL
);
CREATE TABLE IF NOT EXISTS public.coverage_dossier (
    id bigint NOT NULL,
    code character varying(10) NOT NULL,
    name character varying(32) NOT NULL,
    dossier_type character varying(16) NOT NULL,
    version_n integer NOT NULL,
    supersedes_id bigint,
    refresh_scope character varying(12) DEFAULT 'all'::character varying NOT NULL,
    status character varying(8) DEFAULT 'active'::character varying NOT NULL,
    bet_eligible boolean NOT NULL,
    veto_reason text,
    track_affinity jsonb NOT NULL,
    thesis_statement text NOT NULL,
    comprehensive_score numeric(4,2),
    dims jsonb NOT NULL,
    valuation_anchor jsonb NOT NULL,
    kill_conditions jsonb NOT NULL,
    capital_profile jsonb,
    confidence smallint NOT NULL,
    falsification text NOT NULL,
    citations jsonb NOT NULL,
    training_data_pct numeric(4,3) NOT NULL,
    anchor_stale_flag boolean DEFAULT false NOT NULL,
    produced_by character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    industry_override text,
    industry_override_reason text,
    veto_kind text,
    rearm jsonb,
    l1_snapshot jsonb,
    CONSTRAINT ck_dossier_industry_override_needs_reason CHECK (((industry_override IS NULL) OR (industry_override_reason IS NOT NULL))),
    CONSTRAINT ck_dossier_price_veto_needs_rearm CHECK (((veto_kind IS DISTINCT FROM 'price'::text) OR (rearm IS NOT NULL))),
    CONSTRAINT ck_dossier_scope CHECK (((refresh_scope)::text = ANY ((ARRAY['all'::character varying, 'incremental'::character varying])::text[]))),
    CONSTRAINT ck_dossier_status CHECK (((status)::text = ANY ((ARRAY['active'::character varying, 'stale'::character varying, 'retired'::character varying])::text[]))),
    CONSTRAINT ck_dossier_type CHECK (((dossier_type)::text = ANY (ARRAY['full'::text, 'light'::text, 'deep_memo'::text]))),
    CONSTRAINT ck_dossier_veto_kind CHECK (((veto_kind IS NULL) OR (veto_kind = ANY (ARRAY['thesis'::text, 'price'::text, 'evidence'::text]))))
);
ALTER TABLE public.coverage_dossier ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.coverage_dossier_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE IF NOT EXISTS public.cowork_task_runs (
    run_id bigint NOT NULL,
    task text NOT NULL,
    expected_day date NOT NULL,
    fired_at timestamp with time zone,
    output_at timestamp with time zone,
    error text,
    run_verdict text NOT NULL,
    cause text,
    self_healed boolean,
    session_id text,
    detail jsonb,
    recorded_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now()
);
CREATE SEQUENCE IF NOT EXISTS public.cowork_task_runs_run_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.cowork_task_runs_run_id_seq OWNED BY public.cowork_task_runs.run_id;
CREATE TABLE IF NOT EXISTS public.desk_offlist_proposals (
    proposal_id bigint NOT NULL,
    trade_date date NOT NULL,
    code text NOT NULL,
    task_id text NOT NULL,
    size_pct numeric(6,4) NOT NULL,
    code_hash text NOT NULL,
    summary text NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    consumed_at timestamp with time zone,
    consumed_decision_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    failed_attempts smallint DEFAULT 0 NOT NULL
);
CREATE SEQUENCE IF NOT EXISTS public.desk_offlist_proposals_proposal_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.desk_offlist_proposals_proposal_id_seq OWNED BY public.desk_offlist_proposals.proposal_id;
CREATE TABLE IF NOT EXISTS public.dossier_queue (
    id bigint NOT NULL,
    code character varying(10) NOT NULL,
    dossier_type character varying(16) NOT NULL,
    refresh_scope character varying(12) DEFAULT 'all'::character varying NOT NULL,
    affected_dims jsonb,
    reason character varying(32) NOT NULL,
    requested_by character varying(32) NOT NULL,
    priority_score integer NOT NULL,
    status character varying(12) DEFAULT 'queued'::character varying NOT NULL,
    attempts smallint DEFAULT '0'::smallint NOT NULL,
    scheduled_for date,
    result_dossier_id bigint,
    fail_note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_dq_reason CHECK (((reason)::text = ANY (ARRAY['pre_bet_gate'::text, 'holding_event'::text, 'event_earnings'::text, 'event_announcement'::text, 'event_price'::text, 'event_flow'::text, 'event_thesis_boundary'::text, 'event_pledge'::text, 'event_anchor_stale'::text, 'monthly_baseline'::text, 'f0_shortlist'::text, 'direction_map_precover'::text, 'upgrade_to_full'::text, 'manual'::text, 'pool_entry'::text, 'mainline_entry'::text]))),
    CONSTRAINT ck_dq_scope CHECK (((refresh_scope)::text = ANY ((ARRAY['all'::character varying, 'incremental'::character varying])::text[]))),
    CONSTRAINT ck_dq_status CHECK (((status)::text = ANY ((ARRAY['queued'::character varying, 'in_progress'::character varying, 'done'::character varying, 'failed'::character varying, 'cancelled'::character varying, 'superseded'::character varying])::text[]))),
    CONSTRAINT ck_dq_type CHECK (((dossier_type)::text = ANY (ARRAY['full'::text, 'light'::text, 'deep_memo'::text])))
);
ALTER TABLE public.dossier_queue ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.dossier_queue_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE IF NOT EXISTS public.intraday_t_card_log (
    id bigint NOT NULL,
    trade_date date NOT NULL,
    slot text NOT NULL,
    code text NOT NULL,
    name text,
    pushed_at timestamp with time zone DEFAULT now(),
    mkt_state text NOT NULL,
    mkt_l numeric(10,4),
    mkt_s numeric(10,4),
    mkt_nf_yi numeric(14,2),
    mkt_base_yi numeric(14,2),
    mkt_t3 numeric(10,4),
    mkt_note text,
    ret5_pct numeric(10,4),
    bench_ret5_pct numeric(10,4),
    rel_ret5_pct numeric(10,4),
    bench_level text,
    bench_group text,
    peers_n integer,
    turnover_rate_prev numeric(10,4),
    atr20_pct numeric(10,4),
    z1_grade text,
    z5_state text,
    prev_close numeric(14,4),
    price numeric(14,4),
    ret_intraday_pct numeric(10,4),
    bench_ret_intraday_pct numeric(10,4),
    wide_ret_intraday_pct numeric(10,4),
    rel_intraday_pct numeric(10,4),
    rel_intraday_atr numeric(10,4),
    intraday_state text,
    advice_side text NOT NULL,
    advice_grade text NOT NULL,
    ref_price numeric(14,4),
    size_pct numeric(10,4),
    size_basis text,
    size_inputs json,
    reasons text[],
    has_armed_leg boolean DEFAULT false NOT NULL,
    grant_mode text,
    plan_id bigint,
    eod_close numeric(14,4),
    day_high numeric(14,4),
    day_low numeric(14,4),
    hypo_pnl_bp numeric(12,2),
    hypo_note text,
    filled_at timestamp with time zone,
    hypo_basis text,
    CONSTRAINT ck_itcl_grade CHECK ((advice_grade = ANY (ARRAY['executable'::text, 'advisory'::text, 'info_only'::text]))),
    CONSTRAINT ck_itcl_hypo_basis CHECK ((hypo_basis = ANY (ARRAY['lower_bound'::text, 'optimistic_upper'::text, 'not_applicable'::text, 'realized_fill'::text, 'fill_unmet'::text, 'fill_unknown'::text]))),
    CONSTRAINT ck_itcl_intra CHECK ((intraday_state = ANY (ARRAY['sync'::text, 'lone_drop'::text, 'lone_rise'::text, 'flat'::text, 'unknown'::text]))),
    CONSTRAINT ck_itcl_mkt CHECK ((mkt_state = ANY (ARRAY['overdrawn'::text, 'sustained'::text, 'weak'::text, 'neutral'::text, 'unavailable'::text]))),
    CONSTRAINT ck_itcl_side CHECK ((advice_side = ANY (ARRAY['zheng_t'::text, 'dao_t'::text, 'none'::text]))),
    CONSTRAINT ck_itcl_slot CHECK ((slot = ANY (ARRAY['1030'::text, '1330'::text]))),
    CONSTRAINT ck_itcl_z5 CHECK ((z5_state = ANY (ARRAY['sector_wide'::text, 'middle'::text, 'lone_drop'::text, 'unknown'::text])))
);
CREATE SEQUENCE IF NOT EXISTS public.intraday_t_card_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.intraday_t_card_log_id_seq OWNED BY public.intraday_t_card_log.id;
CREATE TABLE IF NOT EXISTS public.model_calibration (
    date date NOT NULL,
    overall_winrate_pct numeric(5,2),
    overall_hit_falsifiable_pct numeric(5,2),
    confidence_calibration numeric(5,2),
    by_theme jsonb,
    by_action_type jsonb,
    sample_n integer NOT NULL,
    lookback_days integer DEFAULT 20 NOT NULL,
    computed_at timestamp without time zone DEFAULT now() NOT NULL,
    by_confidence jsonb,
    by_horizon jsonb,
    account_id text DEFAULT 'main'::text NOT NULL,
    CONSTRAINT ck_model_calib_hit_falsifiable CHECK (((overall_hit_falsifiable_pct IS NULL) OR ((overall_hit_falsifiable_pct >= (0)::numeric) AND (overall_hit_falsifiable_pct <= (100)::numeric)))),
    CONSTRAINT ck_model_calib_lookback CHECK ((lookback_days > 0)),
    CONSTRAINT ck_model_calib_sample_n CHECK ((sample_n >= 0)),
    CONSTRAINT ck_model_calib_winrate CHECK (((overall_winrate_pct IS NULL) OR ((overall_winrate_pct >= (0)::numeric) AND (overall_winrate_pct <= (100)::numeric))))
);
CREATE TABLE IF NOT EXISTS public.risk_circuit_breaker_state (
    track text NOT NULL,
    tripped boolean DEFAULT false NOT NULL,
    consecutive_losses integer DEFAULT 0 NOT NULL,
    threshold integer DEFAULT 3 NOT NULL,
    weekly_loss_pct numeric(6,2),
    computed_date date NOT NULL,
    note text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    account_id text DEFAULT 'main'::text NOT NULL
);
CREATE TABLE IF NOT EXISTS public.shadow_positions (
    position_id integer NOT NULL,
    code text NOT NULL,
    source_decision_id uuid,
    holding_horizon text,
    entry_mode text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    target_weight numeric NOT NULL,
    current_weight numeric,
    stop_price numeric,
    bet_date date NOT NULL,
    entry_date date,
    entry_price numeric,
    exit_date date,
    exit_price numeric,
    exit_reason text,
    degraded_flags jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    epoch text DEFAULT 'shadow_r4'::text NOT NULL,
    unfilled_kind text,
    ref_price numeric(14,4),
    forgone_ret_pct numeric(10,4),
    forgone_nav_pct numeric(10,5),
    virtual_trigger_price numeric(12,3),
    virtual_order_id integer,
    CONSTRAINT ck_shadow_positions_entry_mode CHECK ((entry_mode = ANY (ARRAY['direct'::text, 'triggered'::text]))),
    CONSTRAINT ck_shadow_positions_lineage_xor CHECK (((source_decision_id IS NULL) <> (virtual_order_id IS NULL))),
    CONSTRAINT ck_shadow_positions_status CHECK ((status = ANY (ARRAY['pending'::text, 'open'::text, 'closed'::text, 'cancelled'::text]))),
    CONSTRAINT ck_shadow_positions_unfilled_kind CHECK (((unfilled_kind IS NULL) OR (unfilled_kind = ANY (ARRAY['fired_not_filled'::text, 'level_never_reached'::text, 'never_armed'::text, 'court_killed'::text]))))
);
CREATE SEQUENCE IF NOT EXISTS public.shadow_positions_position_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.shadow_positions_position_id_seq OWNED BY public.shadow_positions.position_id;
CREATE TABLE IF NOT EXISTS public.shadow_strategy_epochs (
    epoch_key text NOT NULL,
    description text,
    prereg_doc text,
    start_date date,
    status text DEFAULT 'draft'::text NOT NULL,
    entry_config jsonb,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now(),
    CONSTRAINT ck_shadow_epoch_status CHECK ((status = ANY (ARRAY['draft'::text, 'active'::text, 'sealed'::text])))
);
CREATE TABLE IF NOT EXISTS public.shadow_virtual_orders (
    order_id integer NOT NULL,
    epoch text NOT NULL,
    order_date date NOT NULL,
    code text NOT NULL,
    action text NOT NULL,
    target_weight numeric(8,4) NOT NULL,
    trigger_price numeric(12,3),
    stop_price numeric(12,3),
    holding_horizon text,
    note text,
    created_at timestamp with time zone DEFAULT now(),
    CONSTRAINT ck_svo_action CHECK ((action = ANY (ARRAY['buy'::text, 'conditional_buy'::text])))
);
ALTER TABLE public.shadow_virtual_orders ALTER COLUMN order_id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.shadow_virtual_orders_order_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE IF NOT EXISTS public.source_contest_ledger (
    settle_date date NOT NULL,
    source_key text NOT NULL,
    window_n integer NOT NULL,
    matured_n integer NOT NULL,
    win_n integer,
    win_rate_pct numeric(5,2),
    avg_t5_alpha_w numeric(8,4),
    raw_avg_alpha numeric(8,4),
    score_rank integer,
    status_after text NOT NULL,
    consec_bad_wk integer DEFAULT 0 NOT NULL,
    consec_good_wk integer DEFAULT 0 NOT NULL,
    details jsonb,
    computed_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE IF NOT EXISTS public.source_registry (
    source_key text NOT NULL,
    display_name text NOT NULL,
    first_seen date NOT NULL,
    current_status text DEFAULT 'probation'::text NOT NULL,
    status_since date NOT NULL,
    mute_reason text,
    user_override_until date,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_source_status CHECK ((current_status = ANY (ARRAY['probation'::text, 'active'::text, 'muted'::text])))
);
CREATE TABLE IF NOT EXISTS public.t_grant_daily (
    id bigint NOT NULL,
    grant_date date NOT NULL,
    code text NOT NULL,
    mode text NOT NULL,
    max_pct numeric,
    cash_available_yuan numeric,
    deny_reason text,
    source_session text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_t_grant_mode CHECK ((mode = ANY (ARRAY['zheng_t'::text, 'dao_t'::text, 'none'::text]))),
    CONSTRAINT ck_t_grant_none_needs_reason CHECK (((mode <> 'none'::text) OR (deny_reason IS NOT NULL)))
);
CREATE SEQUENCE IF NOT EXISTS public.t_grant_daily_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.t_grant_daily_id_seq OWNED BY public.t_grant_daily.id;
CREATE OR REPLACE VIEW public.v_dossier_l2_current AS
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
    rearm,
    l1_snapshot
   FROM public.coverage_dossier
  WHERE ((status)::text = 'active'::text)
  ORDER BY code, version_n DESC;
CREATE TABLE IF NOT EXISTS public.verifiable_claims (
    id bigint NOT NULL,
    claim_type text NOT NULL,
    subject_ref text NOT NULL,
    code text,
    clause_no integer,
    claim_text text NOT NULL,
    condition_json json,
    due_at timestamp with time zone NOT NULL,
    verdict text DEFAULT 'pending'::text NOT NULL,
    verified_at timestamp with time zone,
    evidence_json json,
    undecidable_reason text,
    origin text DEFAULT 'producer'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now(),
    CONSTRAINT ck_vc_type CHECK ((claim_type = ANY (ARRAY['falsification'::text, 'challenge_stance'::text, 'alert'::text, 'constant_saturation'::text]))),
    CONSTRAINT ck_vc_verdict CHECK ((verdict = ANY (ARRAY['pending'::text, 'triggered'::text, 'not_triggered'::text, 'undecidable'::text, 'expired'::text]))),
    CONSTRAINT ck_vc_verified_at_consistent CHECK (((verdict = 'pending'::text) = (verified_at IS NULL)))
);
CREATE SEQUENCE IF NOT EXISTS public.verifiable_claims_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.verifiable_claims_id_seq OWNED BY public.verifiable_claims.id;
ALTER TABLE ONLY public.cowork_task_runs ALTER COLUMN run_id SET DEFAULT nextval('public.cowork_task_runs_run_id_seq'::regclass);
ALTER TABLE ONLY public.desk_offlist_proposals ALTER COLUMN proposal_id SET DEFAULT nextval('public.desk_offlist_proposals_proposal_id_seq'::regclass);
ALTER TABLE ONLY public.intraday_t_card_log ALTER COLUMN id SET DEFAULT nextval('public.intraday_t_card_log_id_seq'::regclass);
ALTER TABLE ONLY public.shadow_positions ALTER COLUMN position_id SET DEFAULT nextval('public.shadow_positions_position_id_seq'::regclass);
ALTER TABLE ONLY public.t_grant_daily ALTER COLUMN id SET DEFAULT nextval('public.t_grant_daily_id_seq'::regclass);
ALTER TABLE ONLY public.verifiable_claims ALTER COLUMN id SET DEFAULT nextval('public.verifiable_claims_id_seq'::regclass);
ALTER TABLE ONLY public.coverage_dossier
    ADD CONSTRAINT coverage_dossier_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.cowork_task_runs
    ADD CONSTRAINT cowork_task_runs_pkey PRIMARY KEY (run_id);
ALTER TABLE ONLY public.desk_offlist_proposals
    ADD CONSTRAINT desk_offlist_proposals_pkey PRIMARY KEY (proposal_id);
ALTER TABLE ONLY public.dossier_queue
    ADD CONSTRAINT dossier_queue_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.intraday_t_card_log
    ADD CONSTRAINT intraday_t_card_log_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.model_calibration
    ADD CONSTRAINT model_calibration_pkey PRIMARY KEY (date, account_id);
ALTER TABLE ONLY public.calibration_metrics_daily
    ADD CONSTRAINT pk_calibration_metrics_daily PRIMARY KEY (date, account_id, track, spec_cohort);
ALTER TABLE ONLY public.risk_circuit_breaker_state
    ADD CONSTRAINT risk_circuit_breaker_state_pkey PRIMARY KEY (track, account_id);
ALTER TABLE ONLY public.shadow_positions
    ADD CONSTRAINT shadow_positions_pkey PRIMARY KEY (position_id);
ALTER TABLE ONLY public.shadow_strategy_epochs
    ADD CONSTRAINT shadow_strategy_epochs_pkey PRIMARY KEY (epoch_key);
ALTER TABLE ONLY public.shadow_virtual_orders
    ADD CONSTRAINT shadow_virtual_orders_pkey PRIMARY KEY (order_id);
ALTER TABLE ONLY public.source_contest_ledger
    ADD CONSTRAINT source_contest_ledger_pkey PRIMARY KEY (settle_date, source_key);
ALTER TABLE ONLY public.source_registry
    ADD CONSTRAINT source_registry_pkey PRIMARY KEY (source_key);
ALTER TABLE ONLY public.t_grant_daily
    ADD CONSTRAINT t_grant_daily_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.cowork_task_runs
    ADD CONSTRAINT uq_cowork_task_runs_task_day UNIQUE (task, expected_day);
ALTER TABLE ONLY public.coverage_dossier
    ADD CONSTRAINT uq_dossier_code_version UNIQUE (code, version_n);
ALTER TABLE ONLY public.intraday_t_card_log
    ADD CONSTRAINT uq_itcl_date_slot_code UNIQUE (trade_date, slot, code);
ALTER TABLE ONLY public.shadow_virtual_orders
    ADD CONSTRAINT uq_svo_epoch_date_code UNIQUE (epoch, order_date, code);
ALTER TABLE ONLY public.t_grant_daily
    ADD CONSTRAINT uq_t_grant_date_code UNIQUE (grant_date, code);
ALTER TABLE ONLY public.verifiable_claims
    ADD CONSTRAINT uq_vc_subject_clause UNIQUE (claim_type, subject_ref, clause_no);
ALTER TABLE ONLY public.verifiable_claims
    ADD CONSTRAINT verifiable_claims_pkey PRIMARY KEY (id);
CREATE INDEX IF NOT EXISTS idx_dq_pick ON public.dossier_queue USING btree (status, priority_score DESC, created_at) WHERE ((status)::text = 'queued'::text);
CREATE INDEX IF NOT EXISTS ix_cowork_task_runs_day_verdict ON public.cowork_task_runs USING btree (expected_day, run_verdict);
CREATE INDEX IF NOT EXISTS ix_dossier_code_status ON public.coverage_dossier USING btree (code, status);
CREATE INDEX IF NOT EXISTS ix_dossier_veto_kind ON public.coverage_dossier USING btree (veto_kind) WHERE (veto_kind IS NOT NULL);
CREATE INDEX IF NOT EXISTS ix_itcl_code_date ON public.intraday_t_card_log USING btree (code, trade_date);
CREATE INDEX IF NOT EXISTS ix_itcl_date_slot ON public.intraday_t_card_log USING btree (trade_date, slot);
CREATE INDEX IF NOT EXISTS ix_itcl_unfilled ON public.intraday_t_card_log USING btree (trade_date) WHERE (filled_at IS NULL);
CREATE INDEX IF NOT EXISTS ix_shadow_positions_epoch_status ON public.shadow_positions USING btree (epoch, status);
CREATE INDEX IF NOT EXISTS ix_shadow_positions_status ON public.shadow_positions USING btree (status);
CREATE INDEX IF NOT EXISTS ix_t_grant_daily_date ON public.t_grant_daily USING btree (grant_date);
CREATE INDEX IF NOT EXISTS ix_vc_due_pending ON public.verifiable_claims USING btree (due_at) WHERE (verdict = 'pending'::text);
CREATE INDEX IF NOT EXISTS ix_vc_subject ON public.verifiable_claims USING btree (subject_ref);
CREATE INDEX IF NOT EXISTS ix_vc_type_verdict ON public.verifiable_claims USING btree (claim_type, verdict);
CREATE UNIQUE INDEX IF NOT EXISTS uq_dq_open ON public.dossier_queue USING btree (code, reason) WHERE ((status)::text = ANY ((ARRAY['queued'::character varying, 'in_progress'::character varying])::text[]));
CREATE UNIQUE INDEX IF NOT EXISTS ux_shadow_positions_active_code ON public.shadow_positions USING btree (code) WHERE (status = ANY (ARRAY['pending'::text, 'open'::text]));
ALTER TABLE ONLY public.coverage_dossier
    ADD CONSTRAINT coverage_dossier_supersedes_id_fkey FOREIGN KEY (supersedes_id) REFERENCES public.coverage_dossier(id);
ALTER TABLE ONLY public.dossier_queue
    ADD CONSTRAINT dossier_queue_result_dossier_id_fkey FOREIGN KEY (result_dossier_id) REFERENCES public.coverage_dossier(id);
ALTER TABLE ONLY public.shadow_positions
    ADD CONSTRAINT fk_shadow_positions_epoch FOREIGN KEY (epoch) REFERENCES public.shadow_strategy_epochs(epoch_key);
ALTER TABLE ONLY public.shadow_virtual_orders
    ADD CONSTRAINT fk_svo_epoch FOREIGN KEY (epoch) REFERENCES public.shadow_strategy_epochs(epoch_key);
ALTER TABLE ONLY public.source_contest_ledger
    ADD CONSTRAINT source_contest_ledger_source_key_fkey FOREIGN KEY (source_key) REFERENCES public.source_registry(source_key);
"""


def downgrade() -> None:
    op.get_bind().exec_driver_sql(_DDL)
