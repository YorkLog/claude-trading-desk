"""0357 · expand:怎么知道做对了(全盘复盘 12-03 · 批 2 路 C · 行为表 `docs/audits/review-1203/BEHAVIOR-C.md`)

## 为什么

设计稿第 6 层(`docs/audits/review-1203/DESIGN.md`):第一把尺量的是「当天封没封」不是「这一笔从买到卖赚了多少」;
几张回看表每晚整窗重算 / 先删后插,「当时是什么」复原不了(M023 · M045 · M078 · M105);执行官缺席的日子被记成「没看见」(M121);
出场质量把买前 / 卖后的高低点算进 MFE / MAE(M030)。本迁移给路 C 落这些读数的表与列。

| 表 / 列 | 装什么 | 行为表 |
|---|---|---|
| `trade_ruler_daily`(新表 · 只追加) | 第一把尺:一个持仓周期一笔 · 在持每晚一行 · 了结那晚终行 · 卖出后第 5 个交易日补一行(按实际成交价 · 未扣费 · 并排篮子同窗 · 中证1000 同窗 · 右尾捕获 · 读数列)| C-1 |
| `ledger_row_versions`(新表 · 只追加) | 回看用的版本库:整窗重算 / 先删后插的表每算一版就把变了的行(或整批)追加一行(带 `computed_at`)· 读口取「截至某一刻的那一版」 | C-3 |
| `env_gear_daily.served_basis`(新列) | 这一行是不是「当时服务的那一版」:`served`(服务日开盘前写的)/ `late_fill`(服务日已开始才补写的)/ 空 = 本迁移之前写的(可能已被整窗重算覆盖) | C-3 |
| `market_mainline_daily.page_version` / `built_at`(新列) | 主线页第几版 · 这一版建于何时(夜里重建不删旧版 · 旧版整页进 `ledger_row_versions`) | C-3 |
| `opportunity_ledger_daily.desk_outcome` 放宽 + 三列 | 加 `unattended` 无人值守(那一场执行官不在场 · 读 `desk_seat` 座位读数)· `fwd5_stock_pct` / `fwd5_basket_pct` / `fwd5`:被放过的主线龙头与前排之后 5 日它与篮子走了多少 | C-2 |
| `opportunity_audit_daily.miss_category` 放宽 | 加 `unattended`(17:35 对账 · 缺席日不记 `passed` / `unseen`) | C-2 |
| `opportunity_ledger_daily.line_pass_n` / `line_pass_ref` · `opportunity_audit_daily.line_pass_keys` | 线级放过另出一列、按线计(票级 `passed` 只认点到本票)| 续做二 |
| `exit_quality_daily` 三列 | `capture_vs_basket`(拿到篮子期内最大涨幅的几成)· `basket_max_pct` · `mfe_mae_basis`(MFE / MAE 的取数口径:买入成交之后 · 卖出成交之前) | C-2 |

`trade_ruler_daily` / `ledger_row_versions` 是新表;被加列的 `env_gear_daily` · `market_mainline_daily` · `opportunity_ledger_daily` ·
`exit_quality_daily` 上没有视图(现查迁移全集 grep `VIEW` @2026-12-03 · 视图只在 0179 / 0216 / 0292 / 0308 / 0345 · 都不引这几张表)
⇒ 不用刷视图(铁律 33)。

expand-only:只建新表 · 加可空列 · 放宽 CHECK。downgrade = 收回放宽的 CHECK(新值的行先改回旧闭集)→ 删列 → 删表。

🔴 本迁移不依赖 0356(路 B)的任何列:放过账「放过那一刻的价」那一列由路 B 加,路 C 只经 `to_jsonb` 读、读不到印「—」。
`down_revision` 原写 `'0355'`,主会话并入集成树时已改接到路 B 的 0356(12-03)。

Revision ID: 0357
Revises: 0356
Create Date: 2026-12-03
"""

from __future__ import annotations

import re

from alembic import op

revision = "0357"
down_revision = "0356"
branch_labels = None
depends_on = None

#: 第一把尺的行类别(`src/fetch/trade_ruler.py` 同名常量 · 单测钉同值)
_ROW_KINDS = ("open", "closed", "post_exit")
_STATUSES = ("ok", "incomplete")
_BASKET_SOURCES = ("frozen", "reconstructed", "none")
#: 机会账执行官那一栏(加 unattended)
_OUTCOMES_OLD = ("bought", "passed", "blocked", "unseen")
_OUTCOMES_NEW = (*_OUTCOMES_OLD, "unattended")
#: 17:35 对账 miss_category(加 unattended)
_MISS_OLD = (
    "radar_blind",
    "court_rejected",
    "gate_blocked",
    "execution_missed",
    "radar_flip_no_bet",
    "unruled_on_table",
    "not_in_view",
    "passed",
    "blocked",
    "unseen",
)
_MISS_NEW = (*_MISS_OLD, "unattended")


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _c(table: str, col: str | None, text: str) -> None:
    # 「:词」会被 SQLAlchemy 当成绑定参数 ⇒ 转义成「\:词」(注释原文照存)
    t = re.sub(r":(?=\w)", r"\:", text.replace("'", "''"))
    if col is None:
        op.execute(f"COMMENT ON TABLE {table} IS '{t}'")
    else:
        op.execute(f"COMMENT ON COLUMN {table}.{col} IS '{t}'")


def upgrade() -> None:
    # ── C-1 · 第一把尺 ────────────────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS trade_ruler_daily (
            id                     bigserial   PRIMARY KEY,
            cycle_key              text        NOT NULL,
            account_id             text        NOT NULL DEFAULT 'main',
            code                   text        NOT NULL,
            cycle_seq              integer     NOT NULL,
            as_of_date             date        NOT NULL,
            row_kind               text        NOT NULL CHECK (row_kind IN ({_in(_ROW_KINDS)})),
            status                 text        NOT NULL CHECK (status IN ({_in(_STATUSES)})),
            incomplete_reason      text,
            book                   text,
            entry_class            text,
            object_key             text,
            tier_at_buy            text,
            tier_tick_ts           timestamptz,
            opened_at              timestamptz,
            closed_at              timestamptz,
            first_buy_decision_id  uuid,
            n_buys                 integer,
            n_sells                integer,
            invested               numeric,
            recovered              numeric,
            shares_open            numeric,
            mark_price             numeric,
            pnl                    numeric,
            ret_pct                numeric,
            basket_id              bigint,
            basket_source          text        CHECK (basket_source IS NULL OR basket_source IN ({_in(_BASKET_SOURCES)})),
            basket_kind            text,
            basket_n               integer,
            basket_n_valid         integer,
            basket_ret_pct         numeric,
            basket_max_pct         numeric,
            basket_missing         text,
            bench_ret_pct          numeric,
            bench_basis            text,
            excess_vs_basket       numeric,
            excess_vs_bench        numeric,
            capture                numeric,
            sealed_day0            boolean,
            gain_at_buy_pct        numeric,
            ret_c3_pct             numeric,
            post5_stock_pct        numeric,
            post5_basket_pct       numeric,
            fills                  jsonb       NOT NULL DEFAULT '[]'::jsonb,
            window_basis           jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            cell_missing           jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            fee_basis              text        NOT NULL DEFAULT '未扣费',
            computed_at            timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_trade_ruler_cycle "
        "ON trade_ruler_daily (cycle_key, as_of_date DESC, row_kind, computed_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_trade_ruler_day ON trade_ruler_daily (as_of_date, computed_at DESC)"
    )
    t = "trade_ruler_daily"
    _c(
        t,
        None,
        "第一把尺(C-1 · 只追加 · 同晚重跑另起一行 · 读口取最新 computed_at · 写方 src/fetch/trade_ruler.py::build_ruler · 挂 scorecards_eod 18:05)"
        ":一个持仓周期 = 一笔(首笔买入成交到最后一笔卖出成交 · 中间加减按成交价计成本)· 在持每晚一行 · 了结那晚终行 · 卖出后第 5 个交易日补一行",
    )
    for col, txt in (
        ("cycle_key", "周期键 = account_id:code:cycle_seq"),
        (
            "as_of_date",
            "这一行截到哪个交易日收盘(在持 = 当晚 · 终行 = 最后一笔卖出那天 · post_exit = 卖出后第 5 个交易日)",
        ),
        (
            "row_kind",
            "open 在持每晚一行 / closed 了结终行 / post_exit 卖出后 5 日补的「卖早了多少」",
        ),
        ("status", "ok / incomplete(账不全:成交价缺 ⇒ 这笔不进 · 不用反推价冒充)"),
        ("book", "三本账 trend / contra / event(首笔买入的 book_effective · 没记账 = unbooked)"),
        ("entry_class", "首笔买入的入场类别(五行 entry_class)"),
        ("object_key", "首笔买入五行第 ① 行的对象键"),
        (
            "tier_at_buy",
            "首笔买入成交那一拍的主线度档(market_mainline_degree 那一拍 · wide / rotating / none / unknown · 空 = 那一拍没有行)",
        ),
        ("invested", "买入成交金额合计(股数 × 成交价 · 元 · 未扣费)"),
        ("recovered", "卖出成交金额合计(元 · 未扣费)"),
        ("shares_open", "截到这一行还在持的股数(前复权换算前的账面股数)"),
        ("mark_price", "在持部分的计价(当晚收盘 · 终行为空)"),
        ("pnl", "按实际成交价的盈亏(元 · 未扣费 · 在持部分按当晚收盘)"),
        ("ret_pct", "按实际成交价的收益(% · 未扣费)= pnl ÷ invested × 100"),
        (
            "basket_source",
            "frozen = 路 A 冻结的篮子(holding_basket)/ reconstructed = 篮子没冻(历史周期)⇒ 按首笔买入那一拍成员表现取 / none = 宽基或取不到",
        ),
        (
            "basket_ret_pct",
            "篮子同窗等权涨幅(%):首笔买入那一刻(5 分钟全市场快照)→ 最后一笔卖出那一刻(在持 = 当晚收盘)· 成员按冻结名单 · 停牌不计",
        ),
        ("basket_max_pct", "篮子在持有期内的最大等权涨幅(%):起点同上 · 逐日收盘与终点取最高"),
        (
            "basket_missing",
            "篮子列为什么空(宽基只并排中证1000 · 篮子 unknown · 成员不足 · 读不到价)",
        ),
        (
            "bench_ret_pct",
            "中证1000 同窗(%):首笔买入那一分钟 → 最后一笔卖出那一分钟(在持 = 当晚收盘)",
        ),
        ("bench_basis", "中证1000 起止取的是 minute(1 分钟线)还是 close(日线收盘 · 分钟线缺时退)"),
        (
            "capture",
            "右尾捕获:篮子期内最大涨幅 ≥ 起步值 R 的那些笔 · 票收益 ÷ 篮子期内最大等权涨幅",
        ),
        ("sealed_day0", "读数:首笔买入那天收盘封没封(收盘 = 涨停价)"),
        ("gain_at_buy_pct", "读数:首笔买入成交价较昨收已涨多少(%)"),
        ("ret_c3_pct", "读数:首笔买入成交价 → 第 3 个交易日收盘(%)"),
        ("post5_stock_pct", "卖早了多少(只作读数):最后一笔卖出价 → 卖出后第 5 个交易日收盘(%)"),
        (
            "post5_basket_pct",
            "卖早了多少(只作读数):篮子从卖出那一刻 → 卖出后第 5 个交易日收盘的等权涨幅(%)",
        ),
        ("fills", "这一笔用到的成交 [{decision_id, side, at, price, shares}]"),
        ("window_basis", "窗口起止与取价口径(起点拍 · 终点拍 · 复权换算 · 退路)"),
        ("cell_missing", "各列为什么空(不当 0)"),
        ("fee_basis", "费用口径(现在一律「未扣费」· DEC-220 §3)"),
    ):
        _c(t, col, txt)

    # ── C-3 · 回看用的版本库 ──────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ledger_row_versions (
            id            bigserial   PRIMARY KEY,
            ledger        text        NOT NULL,
            trade_date    date        NOT NULL,
            row_key       text        NOT NULL,
            payload       jsonb       NOT NULL,
            payload_hash  text        NOT NULL,
            source        text,
            computed_at   timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_ledger_row_versions_key "
        "ON ledger_row_versions (ledger, trade_date, row_key, computed_at DESC)"
    )
    t = "ledger_row_versions"
    _c(
        t,
        None,
        "回看用的版本库(C-3 · 只追加 · 写方 src/db/ledger_versions.py::append_versions)· 整窗重算 / 先删后插的表每算一版,"
        "内容变了的行追加一行(内容没变不追加)· 读口 rows_asof 取「截至某一刻的那一版」· 现有 ledger:env_gear_daily(整窗重算版)· "
        "book_ledger_daily · ruling_judgement_daily · unanswered_in_view_daily · theme_cluster_pool(机器池整批)· market_mainline_daily(被重建前的整页)· "
        "opportunity_ledger_daily · opportunity_baseline_daily · opportunity_audit_daily · intraday_analysis(只 task_id=opportunity_audit 那一行)"
        "(这四张 = 整天重建之前留的旧版 · archive_before_rewrite)",
    )
    for col, txt in (
        ("ledger", "哪张表(表名)"),
        ("trade_date", "那一行服务 / 记的是哪个交易日"),
        (
            "row_key",
            "表内的键(env_gear = as_of_date · book_ledger = book · ruling = kind:id · 整批 = 簇码 / * · "
            "机会账 = source_class|line_key|code|moment · 基线 = line_key|baseline · 对账 = population|code · 判读副本 = task_id)",
        ),
        ("payload", "那一版的整行(或整批)原样"),
        ("payload_hash", "payload 的摘要(同一键内容没变就不再追加)"),
        ("source", "哪一班写的(作业名 / 重建原因)"),
    ):
        _c(t, col, txt)

    # ── C-3 · 环境档当时服务版 ────────────────────────────────────────────────────
    op.execute("ALTER TABLE env_gear_daily ADD COLUMN IF NOT EXISTS served_basis text")
    op.execute(
        "ALTER TABLE env_gear_daily DROP CONSTRAINT IF EXISTS ck_env_gear_daily_served_basis"
    )
    op.execute(
        "ALTER TABLE env_gear_daily ADD CONSTRAINT ck_env_gear_daily_served_basis "
        "CHECK (served_basis IS NULL OR served_basis IN ('served', 'late_fill'))"
    )
    _c(
        "env_gear_daily",
        "served_basis",
        "这一行是不是当时服务的那一版(C-3 · M023):served = 服务日开盘前写的(之后整窗重算不再覆盖 · 重算版进 ledger_row_versions)/ "
        "late_fill = 服务日已开始才补写的(当时没有这一行)/ 空 = 0357 之前写的(可能已被整窗重算覆盖 · 回看走 env_gear_store.served_gear)",
    )

    # ── C-3 · 主线页版本 ──────────────────────────────────────────────────────────
    op.execute(
        "ALTER TABLE market_mainline_daily "
        "ADD COLUMN IF NOT EXISTS page_version integer, ADD COLUMN IF NOT EXISTS built_at timestamptz"
    )
    _c(
        "market_mainline_daily",
        "page_version",
        "这一天主线页的第几版(16:20 → 20:02 → 研判场裁定后重建 · 每建一版 +1 · 被替换的旧版整页进 ledger_row_versions · C-3 · M105)",
    )
    _c("market_mainline_daily", "built_at", "这一版主线页建于何时")

    # ── C-2 · 机会账无人值守 + 放过的主线龙头前排之后 5 日 ──────────────────────
    op.execute(
        "ALTER TABLE opportunity_ledger_daily DROP CONSTRAINT IF EXISTS opportunity_ledger_daily_desk_outcome_check"
    )
    op.execute(
        "ALTER TABLE opportunity_ledger_daily DROP CONSTRAINT IF EXISTS ck_opp_ledger_desk_outcome"
    )
    op.execute(
        "ALTER TABLE opportunity_ledger_daily ADD CONSTRAINT ck_opp_ledger_desk_outcome "
        f"CHECK (desk_outcome IN ({_in(_OUTCOMES_NEW)}))"
    )
    op.execute(
        "ALTER TABLE opportunity_ledger_daily ADD COLUMN IF NOT EXISTS fwd5_stock_pct numeric, "
        "ADD COLUMN IF NOT EXISTS fwd5_basket_pct numeric, ADD COLUMN IF NOT EXISTS fwd5 jsonb"
    )
    _c(
        "opportunity_ledger_daily",
        "desk_outcome",
        "执行官那一栏:bought / blocked / passed / unseen / unattended(那一场执行官不在场 · 读 desk_seat 座位读数 · 不记「没看见」· M121)",
    )
    _c(
        "opportunity_ledger_daily",
        "fwd5_stock_pct",
        "被放过的主线龙头与前排(放过时角色龙头 / 前排)之后 5 个交易日:那一刻的价 → 第 5 日收盘(%)· 只作读数",
    )
    _c(
        "opportunity_ledger_daily",
        "fwd5_basket_pct",
        "同上 · 篮子(放过那一拍对象成员)等权同窗(%)",
    )
    _c("opportunity_ledger_daily", "fwd5", "之后 5 日的口径(起点拍 · 成员数 · 缺什么)")

    op.execute(
        "ALTER TABLE opportunity_audit_daily DROP CONSTRAINT IF EXISTS ck_opp_audit_miss_category"
    )
    op.execute(
        "ALTER TABLE opportunity_audit_daily ADD CONSTRAINT ck_opp_audit_miss_category "
        f"CHECK (miss_category IS NULL OR miss_category IN ({_in(_MISS_NEW)}))"
    )
    # 续做二:线级放过(那一行没点任何票 · 整条线放过)另出一列、按线计 —— 票级 passed 只认点到本票的放过
    op.execute(
        "ALTER TABLE opportunity_ledger_daily ADD COLUMN IF NOT EXISTS line_pass_n integer, "
        "ADD COLUMN IF NOT EXISTS line_pass_ref jsonb"
    )
    _c(
        "opportunity_ledger_daily",
        "line_pass_n",
        "那一天这条线的线级放过几条(放过账那一行没点任何票 · 执行官写的 · 带读数)· 按线计(同线各行同值 · 读方按线去重)· 不算到成员头上",
    )
    _c("opportunity_ledger_daily", "line_pass_ref", "线级放过那几行的出处 [{pass_id, reason, at}]")
    op.execute("ALTER TABLE opportunity_audit_daily ADD COLUMN IF NOT EXISTS line_pass_keys text[]")
    _c(
        "opportunity_audit_daily",
        "line_pass_keys",
        "证据窗里这只票所在、被线级放过(那一行没点任何票)的线 · 按线计 · 不算本票被放过(miss_category 的 passed 只认点到本票)",
    )

    # ── C-2 · 出场质量 ────────────────────────────────────────────────────────────
    op.execute(
        "ALTER TABLE exit_quality_daily ADD COLUMN IF NOT EXISTS capture_vs_basket numeric, "
        "ADD COLUMN IF NOT EXISTS basket_max_pct numeric, ADD COLUMN IF NOT EXISTS mfe_mae_basis text"
    )
    _c(
        "exit_quality_daily",
        "capture_vs_basket",
        "拿到几成(篮子版):落袋收益 ÷ 篮子期内最大等权涨幅(读 trade_ruler_daily 同一周期)· 篮子没涨过 ⇒ 空",
    )
    _c("exit_quality_daily", "basket_max_pct", "篮子期内最大等权涨幅(%)· 同上出处")
    _c(
        "exit_quality_daily",
        "mfe_mae_basis",
        "MFE / MAE 取数口径(M030):fill_minute = 买入成交之后 · 卖出成交之前(1 分钟线)· fill_daily_mid = 中间整天用日线、首尾两天分钟线缺 ⇒ 退到日线并标 · legacy = 0357 之前的行",
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE exit_quality_daily DROP COLUMN IF EXISTS capture_vs_basket, "
        "DROP COLUMN IF EXISTS basket_max_pct, DROP COLUMN IF EXISTS mfe_mae_basis"
    )
    op.execute("ALTER TABLE opportunity_audit_daily DROP COLUMN IF EXISTS line_pass_keys")
    op.execute(
        "ALTER TABLE opportunity_ledger_daily DROP COLUMN IF EXISTS line_pass_n, DROP COLUMN IF EXISTS line_pass_ref"
    )
    op.execute(
        "UPDATE opportunity_audit_daily SET miss_category = 'unseen' WHERE miss_category = 'unattended'"
    )
    op.execute(
        "ALTER TABLE opportunity_audit_daily DROP CONSTRAINT IF EXISTS ck_opp_audit_miss_category"
    )
    op.execute(
        "ALTER TABLE opportunity_audit_daily ADD CONSTRAINT ck_opp_audit_miss_category "
        f"CHECK (miss_category IS NULL OR miss_category IN ({_in(_MISS_OLD)}))"
    )
    op.execute(
        "ALTER TABLE opportunity_ledger_daily DROP COLUMN IF EXISTS fwd5_stock_pct, "
        "DROP COLUMN IF EXISTS fwd5_basket_pct, DROP COLUMN IF EXISTS fwd5"
    )
    op.execute(
        "UPDATE opportunity_ledger_daily SET desk_outcome = 'unseen' WHERE desk_outcome = 'unattended'"
    )
    op.execute(
        "ALTER TABLE opportunity_ledger_daily DROP CONSTRAINT IF EXISTS ck_opp_ledger_desk_outcome"
    )
    op.execute(
        "ALTER TABLE opportunity_ledger_daily ADD CONSTRAINT opportunity_ledger_daily_desk_outcome_check "
        f"CHECK (desk_outcome IN ({_in(_OUTCOMES_OLD)}))"
    )
    op.execute(
        "ALTER TABLE market_mainline_daily DROP COLUMN IF EXISTS page_version, DROP COLUMN IF EXISTS built_at"
    )
    op.execute(
        "ALTER TABLE env_gear_daily DROP CONSTRAINT IF EXISTS ck_env_gear_daily_served_basis"
    )
    op.execute("ALTER TABLE env_gear_daily DROP COLUMN IF EXISTS served_basis")
    for tbl in ("ledger_row_versions", "trade_ruler_daily"):
        op.execute(f"DROP TABLE IF EXISTS {tbl}")
