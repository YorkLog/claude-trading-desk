"""0250 · DEC-230 §8.2 `#685` 删 16 张无写方无读方的表(2026-09-17用户拍板(略))· **contract**

## 删什么(逐张现查 2026-09-17 · 写方与读方全零 · 剩下的表名提及只在注释与测试的反向断言里)

| 表 | 行 | 最新 | 为什么没人要 |
|---|---:|---|---|
| `chip_distribution_detail` | N | 09-16 | tushare `cyq_chips` 每价位明细 · 与 iFinD 筹码汇总是两套模型(XXXXXX @09-16 获利盘 N vs N)· §N `#683` 停采 |
| `small_cap_ranking_daily` | 243,506 | 09-17 | 新浪写方随 DEC-230 删 · 小盘榜工具读 `ifind_small_cap_ranking_daily` |
| `stock_daily_extras` | 232,383 | 08-07 | DEC-173 批4 停取(近 30 天 91% 三列全零)· 同字段 `daily_basic_daily` 有真值 |
| `kpl_concept_cons_daily` | 76,695 | 09-16 | 开盘啦停采(DEC-230 D4)· 题材改同花顺概念 |
| `index_weight_monthly` | 55,444 | 06-18 | 2026-06-17 审计 E 停抓 · DEC-230 D3-C retired |
| `industry_index_history` | 37,260 | 09-15 | akshare 行业 K 线 · 并入 `ths_concept_daily`(DEC-230 D3) |
| `ifind_concept_flow_history` | 28,458 | 09-16 | 镜像(全是 tushare 行)· 读方读主表 `concept_flow_history` |
| `individual_capital_flow_daily` | 22,813 | 09-16 | 池表 · 资金流改 `ifind_individual_capital_flow_daily` 全市场单写(DEC-230 D2)· 原来读它的 3 个研究脚本同批归档 |
| `ifind_industry_flow_history` | 7,881 | 09-16 | 镜像 · 读方读主表 `industry_flow_history` |
| `kpl_list_daily` | 4,805 | 09-15 | 开盘啦停采 · 涨停原因改 `limit_list_daily.reason`(0248) |
| `suspend_daily` | 791 | 09-16 | 零读方 · 停牌改 iFinD 收盘写方逐票取(DEC-230 D1) |
| `hot_money_list` | 117 | 09-03 | 游资名录改由 `hot_money_detail`(iFinD)聚合(DEC-230 D4) |
| `ifind_futures_basis_daily` / `ifind_hog_inventory_monthly` / `ifind_macro_leverage_yearly` / `ifind_china_macro_monthly` | 0 | — | 从没写过的镜像 |

09-16 / 09-17 的新行来自还没重启的旧代码。无视图、无外键引用(`pg_depend` / `pg_constraint` 现查 0)。

## 🔴 顺序(铁律 35 contract · 铁律 46.2 删前导出)

1.用户先 `alembic upgrade 0249`(0246 ~ 0249 都是 expand · 0249 = 簇线索成员两列,A4 `#566`)→ 重启 scheduler 与 Cowork app(旧代码还在写 / 读其中几张)
2. `uv run python scripts/one_time/2026_09_17_dec230_cutover.py export-dropped-tables --apply`
   (scheduler 闸 · 逐表导出 CSV · 导出前 / CSV / 导出后三数对账 → 写清单)
3. 再 `alembic upgrade head`(本迁移)

**生产库上本迁移自己再核第 2 步**:清单缺表、或行数与现在对不上(= 导出之后还有人在写)⇒ 抛错、一张不删。
测试库不核(测试库没有导出这一步,核了等于永远升不上去)。

## downgrade

重建 16 张表的 **schema**(删表前的 DDL · `pg_dump --schema-only` 取自测试库)· 不恢复数据,数据在导出 CSV 里。
理由同 0187:更早迁移的 downgrade 会动这些表(如 0046 给 `ifind_*` 镜像加的 `source_vendor`),不重建会让降级链断在那里。

Revision ID: 0250
Revises: 0249
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from alembic import op

revision = "0250"
down_revision = "0249"
branch_labels = None
depends_on = None

#: 与 `scripts/one_time/2026_09_17_dec230_cutover.py::DROPPED_TABLES` 同一份(测试钉两边相等)
DROPPED_TABLES: tuple[str, ...] = (
    "chip_distribution_detail",
    "small_cap_ranking_daily",
    "stock_daily_extras",
    "kpl_concept_cons_daily",
    "index_weight_monthly",
    "industry_index_history",
    "ifind_concept_flow_history",
    "individual_capital_flow_daily",
    "ifind_industry_flow_history",
    "kpl_list_daily",
    "suspend_daily",
    "hot_money_list",
    "ifind_futures_basis_daily",
    "ifind_hog_inventory_monthly",
    "ifind_macro_leverage_yearly",
    "ifind_china_macro_monthly",
)

#: 导出清单(切换脚本 `export-dropped-tables --apply` 写)
MANIFEST = (
    Path(__file__).resolve().parents[4] / "var" / "backups" / "dec230_dropped_tables_manifest.json"
)
PROD_DB = "china_invest"


#: F11 · 常量登记行改指 —— 走 `exec_driver_sql` 传参:文本里有「口径:20」这类冒号接字,
#: 经 `op.execute` 会被 SQLAlchemy `text()` 当成绑定参数(0187 同坑)
_FUND_Z_MODULE_OLD = "src/fetch/redflag_daily.py::_flag_swing_fund_leg"
_FUND_Z_MODULE_NEW = "src/fetch/redflag_daily.py::_flag_swing_fund_leg_mkt"
_FUND_Z_SQL_OLD = "SELECT count(DISTINCT trade_date) AS tdays FROM individual_capital_flow_daily"
_FUND_Z_SQL_NEW = (
    "SELECT count(DISTINCT trade_date) AS tdays FROM ifind_individual_capital_flow_daily "
    "WHERE source_vendor = 'ifind'"
)
_FUND_Z_MEASURES_OLD = (
    "swing 资金确认腿的 z 基线口径:20 日主力净额窗和,相对**该票自身全历史**窗和分布 z 化。"
    "与 sector_state._z_today(板块轮动雷达)**同源** —— 两处都是「20 日窗和 vs 自身全历史分布」。"
    "@2026-08-29 实测 individual_capital_flow_daily 跨度 190 交易日(2025-10-29 起)。"
    "⚠️ 此前代码里有一个死常量 REDFLAG_FUND_Z_BASELINE_D=60 声称「60 交易日基线」,"
    "全仓 grep 只有定义那一行、SQL 无任何日期截断 ⇒ 已于 2026-08-29 删除(#265)"
)
_FUND_Z_MEASURES_NEW = (
    "资金确认腿(全市场唯一一条 · `_flag_swing_fund_leg_mkt`)的 z 基线口径:20 行主力净额(超大+大)窗和,"
    "相对**该票自身全历史**窗和分布 z 化,n>=20 才出行。与 sector_state._z_today(板块轮动雷达)**同源**。"
    "DEC-230 D2(2026-09-17)起序列 = `ifind_individual_capital_flow_daily` 的 iFinD 行"
    "(06-09 起 · 历史按日回补中);原 `individual_capital_flow_daily`(190 交易日 · 2025-10-29 起)随 0250 删表。"
    "⚠️ 此前代码里有一个死常量 REDFLAG_FUND_Z_BASELINE_D=60 声称「60 交易日基线」,"
    "全仓 grep 只有定义那一行、SQL 无任何日期截断 ⇒ 已于 2026-08-29 删除(#265)"
)


def _retarget_fund_z(bind: Any, module: str, dist_sql: str, measures: str) -> None:
    bind.exec_driver_sql(
        "UPDATE constant_registry SET module = %(m)s, distribution_sql = %(s)s, measures = %(me)s, "
        "updated_at = now() WHERE const_key = %(k)s",
        {"m": module, "s": dist_sql, "me": measures, "k": "redflag.FUND_Z_BASELINE"},
    )


def manifest_problems(counts: dict[str, int], manifest: dict[str, Any] | None) -> list[str]:
    """删表前核导出清单(纯函数)· `counts` = 还在的表的当前行数(已删的表不在里面)."""
    if manifest is None:
        return ["没有导出清单 ⇒ 先跑切换脚本 export-dropped-tables --apply"]
    exported = manifest.get("tables") or {}
    out: list[str] = []
    for t, n in sorted(counts.items()):
        e = exported.get(t)
        if e is None:
            out.append(f"{t} 没导出")
        elif int(e.get("rows", -1)) != n:
            out.append(
                f"{t} 导出 {e.get('rows')} 行 ≠ 现在 {n} 行(导出之后还有人在写 ⇒ 先重启再导)"
            )
    return out


def upgrade() -> None:
    bind = op.get_bind()
    if bind.exec_driver_sql("SELECT current_database()").scalar() == PROD_DB:
        present = [
            str(r[0])
            for r in bind.exec_driver_sql(
                "SELECT relname FROM pg_class WHERE relkind = 'r' "
                "AND relnamespace = 'public'::regnamespace"
            ).fetchall()
            if str(r[0]) in DROPPED_TABLES
        ]
        counts = {
            t: int(bind.exec_driver_sql(f"SELECT count(*) FROM {t}").scalar() or 0)  # noqa: S608
            for t in present
        }
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else None
        problems = manifest_problems(counts, manifest)
        if problems:
            raise RuntimeError(
                "0250 拒绝删表(DEC-230 §8.2 · 删前导出核不过):" + " · ".join(problems[:6])
            )
    # 🔴 深度检查 F11(2026-09-17):`constant_registry` 里唯一还直查被删表的一行,随删表**同一事务**改指 ——
    #    17:50 常量体检逐行执行 `distribution_sql`,表删了它当晚就报错;而删表之前改指又会让旧进程的读数错位。
    #    (登记表全量扫过:wiring / handoff / source / rule 四张无 SQL 引用 16 张表;视图 / 函数 / 活腿条件 0。)
    _retarget_fund_z(bind, _FUND_Z_MODULE_NEW, _FUND_Z_SQL_NEW, _FUND_Z_MEASURES_NEW)
    for t in DROPPED_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {t}")


#: 0249 时(删表前)16 张表的 schema(`pg_dump --schema-only --no-owner --no-privileges --no-comments` · 测试库)
_DDL = """
CREATE TABLE IF NOT EXISTS public.chip_distribution_detail (
    code text NOT NULL,
    trade_date date NOT NULL,
    price numeric(12,3) NOT NULL,
    percent numeric(8,4),
    source_vendor text,
    ifind_pulled_at timestamp with time zone DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.hot_money_list (
    hm_name text NOT NULL,
    description text,
    orgs text,
    source_vendor text DEFAULT 'tushare'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE IF NOT EXISTS public.ifind_china_macro_monthly (
    indicator text NOT NULL,
    report_date date NOT NULL,
    period_date date,
    value numeric(14,4),
    forecast_value numeric(14,4),
    previous_value numeric(14,4),
    unit text,
    source text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    ifind_pulled_at timestamp with time zone DEFAULT now() NOT NULL,
    source_vendor text DEFAULT 'ifind'::text NOT NULL
);
CREATE TABLE IF NOT EXISTS public.ifind_concept_flow_history (
    snapshot_date date NOT NULL,
    concept_name text NOT NULL,
    period text DEFAULT 'realtime'::text NOT NULL,
    main_net_inflow_yi numeric(14,4),
    inflow_yi numeric(14,4),
    outflow_yi numeric(14,4),
    company_count integer,
    avg_change_pct numeric(8,4),
    leader_stock text,
    leader_change_pct numeric(8,4),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    ifind_pulled_at timestamp with time zone DEFAULT now() NOT NULL,
    source_vendor text DEFAULT 'ifind'::text NOT NULL
);
CREATE TABLE IF NOT EXISTS public.ifind_futures_basis_daily (
    snapshot_date date NOT NULL,
    symbol text NOT NULL,
    variety text,
    spot_price numeric(14,4),
    futures_price numeric(14,4),
    basis numeric(14,4),
    basis_rate numeric(10,6),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    ifind_pulled_at timestamp with time zone DEFAULT now() NOT NULL,
    source_vendor text DEFAULT 'ifind'::text NOT NULL
);
CREATE TABLE IF NOT EXISTS public.ifind_hog_inventory_monthly (
    month_date date NOT NULL,
    total_inventory_10k numeric(14,4),
    sow_inventory_10k numeric(14,4),
    slaughter_count_10k numeric(14,4),
    piglet_price numeric(10,4),
    source text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    ifind_pulled_at timestamp with time zone DEFAULT now() NOT NULL,
    source_vendor text DEFAULT 'ifind'::text NOT NULL
);
CREATE TABLE IF NOT EXISTS public.ifind_industry_flow_history (
    snapshot_date date NOT NULL,
    sector_name text NOT NULL,
    main_net_inflow_yi numeric(14,4),
    main_net_inflow_pct numeric(8,4),
    avg_change_pct numeric(8,4),
    top3_leaders jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    inflow_yi numeric(14,4),
    outflow_yi numeric(14,4),
    company_count integer,
    up_count integer,
    down_count integer,
    leader_stock text,
    period text DEFAULT 'realtime'::text NOT NULL,
    ifind_pulled_at timestamp with time zone DEFAULT now() NOT NULL,
    source_vendor text DEFAULT 'ifind'::text NOT NULL
);
CREATE TABLE IF NOT EXISTS public.ifind_macro_leverage_yearly (
    year_date date NOT NULL,
    resident_sector_pct numeric(8,4),
    non_financial_corp_pct numeric(8,4),
    government_pct numeric(8,4),
    central_govt_pct numeric(8,4),
    local_govt_pct numeric(8,4),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    ifind_pulled_at timestamp with time zone DEFAULT now() NOT NULL,
    source_vendor text DEFAULT 'ifind'::text NOT NULL
);
CREATE TABLE IF NOT EXISTS public.index_weight_monthly (
    index_code text NOT NULL,
    code text NOT NULL,
    trade_date date NOT NULL,
    weight numeric(8,4),
    source_vendor text,
    ifind_pulled_at timestamp with time zone DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.individual_capital_flow_daily (
    code text NOT NULL,
    trade_date date NOT NULL,
    close_price numeric(12,4),
    change_pct numeric(8,4),
    main_net_inflow numeric(18,2),
    main_net_inflow_pct numeric(8,4),
    super_large_net_inflow numeric(18,2),
    super_large_net_inflow_pct numeric(8,4),
    large_net_inflow numeric(18,2),
    large_net_inflow_pct numeric(8,4),
    medium_net_inflow numeric(18,2),
    medium_net_inflow_pct numeric(8,4),
    small_net_inflow numeric(18,2),
    small_net_inflow_pct numeric(8,4),
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE IF NOT EXISTS public.industry_index_history (
    sector_name text NOT NULL,
    trade_date date NOT NULL,
    open numeric(12,4),
    high numeric(12,4),
    low numeric(12,4),
    close numeric(12,4),
    volume bigint,
    amount numeric(18,2),
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE IF NOT EXISTS public.kpl_concept_cons_daily (
    trade_date date NOT NULL,
    concept_code text NOT NULL,
    code text NOT NULL,
    concept_name text,
    con_name text,
    description text,
    hot_num integer,
    source_vendor text,
    ifind_pulled_at timestamp with time zone DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.kpl_list_daily (
    trade_date date NOT NULL,
    code text NOT NULL,
    name text,
    lu_time text,
    last_time text,
    lu_desc text,
    tag text,
    theme text,
    status text,
    net_change numeric(20,2),
    bid_amount numeric(20,2),
    pct_chg numeric(8,4),
    amount numeric(20,2),
    turnover_rate numeric(8,4),
    free_float numeric(20,2),
    limit_order numeric(20,2),
    source_vendor text,
    ifind_pulled_at timestamp with time zone DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.small_cap_ranking_daily (
    snapshot_date date NOT NULL,
    code text NOT NULL,
    name text,
    close numeric(12,4),
    change_pct numeric(8,4),
    amount_yuan numeric(20,2),
    turnover_rate numeric(8,4),
    market_cap_yi numeric(18,4),
    circulation_cap_yi numeric(18,4),
    pe numeric(12,4),
    pb numeric(12,4),
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE IF NOT EXISTS public.stock_daily_extras (
    trade_date date NOT NULL,
    code text NOT NULL,
    vol_ratio numeric(10,4),
    turn_over numeric(8,4),
    swing numeric(8,4),
    pct_change numeric(8,4),
    source_vendor text,
    ifind_pulled_at timestamp with time zone DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.suspend_daily (
    trade_date date NOT NULL,
    code text NOT NULL,
    suspend_timing text,
    suspend_type text NOT NULL,
    source_vendor text,
    ifind_pulled_at timestamp with time zone DEFAULT now()
);
ALTER TABLE ONLY public.chip_distribution_detail
    ADD CONSTRAINT chip_distribution_detail_pkey PRIMARY KEY (code, trade_date, price);
ALTER TABLE ONLY public.hot_money_list
    ADD CONSTRAINT hot_money_list_pkey PRIMARY KEY (hm_name);
ALTER TABLE ONLY public.ifind_china_macro_monthly
    ADD CONSTRAINT ifind_china_macro_monthly_pkey PRIMARY KEY (indicator, report_date);
ALTER TABLE ONLY public.ifind_concept_flow_history
    ADD CONSTRAINT ifind_concept_flow_history_pkey PRIMARY KEY (snapshot_date, concept_name, period);
ALTER TABLE ONLY public.ifind_futures_basis_daily
    ADD CONSTRAINT ifind_futures_basis_daily_pkey PRIMARY KEY (snapshot_date, symbol);
ALTER TABLE ONLY public.ifind_hog_inventory_monthly
    ADD CONSTRAINT ifind_hog_inventory_monthly_pkey PRIMARY KEY (month_date);
ALTER TABLE ONLY public.ifind_industry_flow_history
    ADD CONSTRAINT ifind_industry_flow_history_pkey PRIMARY KEY (snapshot_date, sector_name, period);
ALTER TABLE ONLY public.ifind_macro_leverage_yearly
    ADD CONSTRAINT ifind_macro_leverage_yearly_pkey PRIMARY KEY (year_date);
ALTER TABLE ONLY public.index_weight_monthly
    ADD CONSTRAINT index_weight_monthly_pkey PRIMARY KEY (index_code, code, trade_date);
ALTER TABLE ONLY public.individual_capital_flow_daily
    ADD CONSTRAINT individual_capital_flow_daily_pkey PRIMARY KEY (code, trade_date);
ALTER TABLE ONLY public.industry_index_history
    ADD CONSTRAINT industry_index_history_pkey PRIMARY KEY (sector_name, trade_date);
ALTER TABLE ONLY public.kpl_concept_cons_daily
    ADD CONSTRAINT kpl_concept_cons_daily_pkey PRIMARY KEY (trade_date, concept_code, code);
ALTER TABLE ONLY public.kpl_list_daily
    ADD CONSTRAINT kpl_list_daily_pkey PRIMARY KEY (trade_date, code);
ALTER TABLE ONLY public.small_cap_ranking_daily
    ADD CONSTRAINT small_cap_ranking_daily_pkey PRIMARY KEY (snapshot_date, code);
ALTER TABLE ONLY public.stock_daily_extras
    ADD CONSTRAINT stock_daily_extras_pkey PRIMARY KEY (trade_date, code);
ALTER TABLE ONLY public.suspend_daily
    ADD CONSTRAINT suspend_daily_pkey PRIMARY KEY (trade_date, code, suspend_type);
CREATE INDEX IF NOT EXISTS idx_kpl_cons_date_code ON public.kpl_concept_cons_daily USING btree (trade_date DESC, code);
CREATE INDEX IF NOT EXISTS idx_kpl_list_daily_date_theme ON public.kpl_list_daily USING btree (trade_date DESC, theme);
CREATE INDEX IF NOT EXISTS ifind_china_macro_monthly_indicator_report_date_idx ON public.ifind_china_macro_monthly USING btree (indicator, report_date DESC);
CREATE INDEX IF NOT EXISTS ifind_concept_flow_history_concept_name_snapshot_date_idx ON public.ifind_concept_flow_history USING btree (concept_name, snapshot_date DESC);
CREATE INDEX IF NOT EXISTS ifind_concept_flow_history_snapshot_date_idx ON public.ifind_concept_flow_history USING btree (snapshot_date DESC);
CREATE INDEX IF NOT EXISTS ifind_futures_basis_daily_snapshot_date_idx ON public.ifind_futures_basis_daily USING btree (snapshot_date DESC);
CREATE INDEX IF NOT EXISTS ifind_industry_flow_history_snapshot_date_idx ON public.ifind_industry_flow_history USING btree (snapshot_date DESC);
CREATE INDEX IF NOT EXISTS ix_ifind_china_macro_monthly_pulled_at_desc ON public.ifind_china_macro_monthly USING btree (ifind_pulled_at DESC);
CREATE INDEX IF NOT EXISTS ix_ifind_concept_flow_history_pulled_at_desc ON public.ifind_concept_flow_history USING btree (ifind_pulled_at DESC);
CREATE INDEX IF NOT EXISTS ix_ifind_futures_basis_daily_pulled_at_desc ON public.ifind_futures_basis_daily USING btree (ifind_pulled_at DESC);
CREATE INDEX IF NOT EXISTS ix_ifind_hog_inventory_monthly_pulled_at_desc ON public.ifind_hog_inventory_monthly USING btree (ifind_pulled_at DESC);
CREATE INDEX IF NOT EXISTS ix_ifind_industry_flow_history_pulled_at_desc ON public.ifind_industry_flow_history USING btree (ifind_pulled_at DESC);
CREATE INDEX IF NOT EXISTS ix_ifind_macro_leverage_yearly_pulled_at_desc ON public.ifind_macro_leverage_yearly USING btree (ifind_pulled_at DESC);
CREATE INDEX IF NOT EXISTS ix_industry_index_date_desc ON public.industry_index_history USING btree (trade_date DESC);
CREATE INDEX IF NOT EXISTS ix_indv_cap_flow_date_desc ON public.individual_capital_flow_daily USING btree (trade_date DESC);
CREATE INDEX IF NOT EXISTS ix_indv_cap_flow_main_net_date ON public.individual_capital_flow_daily USING btree (code, trade_date DESC);
CREATE INDEX IF NOT EXISTS ix_small_cap_date_amount ON public.small_cap_ranking_daily USING btree (snapshot_date DESC, amount_yuan DESC);
CREATE INDEX IF NOT EXISTS ix_small_cap_date_mcap ON public.small_cap_ranking_daily USING btree (snapshot_date DESC, market_cap_yi);
"""


def downgrade() -> None:
    """重建 16 张表的 schema(不恢复数据 · 数据在切换脚本导出的 CSV 里)."""
    for stmt in (s.strip() for s in _DDL.split(";")):
        if stmt:
            op.execute(stmt)
    for t in DROPPED_TABLES:
        op.execute(
            # 冒号后不紧跟文字(SQLAlchemy 会当绑定参数 · 见 0187)
            f"COMMENT ON TABLE {t} IS $cmt$⚠️ 由 0250 downgrade 重建的空壳 —— 只有 schema 没有数据。"
            f"原数据在 var/backups/dec230_dropped_tables_*/{t}.csv 。「表在」不等于「数据在」。$cmt$"
        )
    _retarget_fund_z(op.get_bind(), _FUND_Z_MODULE_OLD, _FUND_Z_SQL_OLD, _FUND_Z_MEASURES_OLD)
