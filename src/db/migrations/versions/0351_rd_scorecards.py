"""0351 · expand：记分侧第一段的表(派工单 E2 · DEC-341 · 2026-11-27)

## 为什么

整体修复派工单 E2(记分侧 · W0-SPEC §2 K10)第一段要落表的东西,全部是**对账读数**(不设闸 · 不进任何档位 / 仓位 / 叫醒条件):

| 表 / 列 | 装什么 | 规则键 |
|---|---|---|
| `opportunity_ledger_daily` +3 列 · 主键加来源类 | 机会账名单扩成七类(`source_class` 闭集七值 · 主键 交易日 × 对象键 × 票 × 时刻 × 来源类)· 当天收盘封没封板 `sealed_close` · 那一刻买不买得到 `buyable`;时刻闭集加 `fill`(实际买入那一笔成交)与 `listed`(进名单那一拍)| `score.opportunity_ledger` |
| `opportunity_class_build_daily`(新)| 机会账每一类那一天建没建、建了几行、没建为什么(读方据此分清「0 行」与「那天还没有这一类」)| `score.opportunity_ledger` |
| `unanswered_in_view_daily`(新)| 「在视野里没人答」名单(在名单里而既没买、没放过、没被拦的票 · 进当晚研判场的开场材料)| `score.opportunity_ledger` |
| `ruler_event_daily`(新)| 尺子记分卡的底账：机器尺每次「发出」一行(那一拍的价 · 之后 N 拍 / 到收盘 / 次日开 / 次日收)| `score.four_scorecards` ③ |
| `ruler_scorecard_daily`(新)| 尺子记分卡：每把尺近 20 / 120 个交易日发出几次 · 之后表现分布 · 执行官用没用 | `score.four_scorecards` ③ |
| `book_ledger_daily`(新)| 三本账各记自己的账：买入笔数 · 当天封板 · 实现盈亏与浮盈 · 持有天数 · 复核点裁了什么 · 两种止损触发与之后走势 · 若按上限买 | `score.four_scorecards`(各本账的盈亏)|

## expand-only(铁律 35)

机会账旧行一个字不改写:新列缺省 `source_class='core_pool'`(旧行就是现行的「最强的线 × 线内前排」那一类)· `sealed_close` / `buyable` 为 NULL(= 旧行没记)。
主键换成含来源类的五列(旧主键四列是它的前缀 · 旧行唯一性不变);时刻 CHECK 只放宽。downgrade = 删新表 · 删非 `core_pool` 的行 · 主键与 CHECK 改回。

## 部署

迁移 → 重启调度器(新作业 `scorecards_eod` 交易日 18:05 · 机会账两个作业照旧)。
主会话并入时把 `down_revision` 改接集成分支的链头(工作树里接 `0348`)。

Revision ID: 0351
Revises: 0348
Create Date: 2026-11-27
"""

from __future__ import annotations

from alembic import op

revision = "0351"
down_revision = "0348"
branch_labels = None
depends_on = None

#: 机会账的七类来源(与 `opportunity_ledger.SOURCE_CLASSES` 同一份 · 用例钉)
_SOURCE_CLASSES: tuple[str, ...] = (
    "core_pool",
    "bought",
    "board_top",
    "contra",
    "catalyst",
    "initiative",
    "user_hint",
)
_MOMENTS_OLD: tuple[str, ...] = ("first_open", "reseal", "tail", "none")
_MOMENTS_NEW: tuple[str, ...] = (*_MOMENTS_OLD, "fill", "listed")
#: 三本账 + 迁移 0345 之前的旧指令(没有账)
_BOOKS: tuple[str, ...] = ("trend", "contra", "event", "unbooked")
_BUILD_STATUS: tuple[str, ...] = ("built", "empty", "skipped", "not_built_yet")


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _comments(table: str, cols: dict[str, str]) -> None:
    for col, txt in cols.items():
        op.execute(f"COMMENT ON COLUMN {table}.{col} IS '{txt}'")


def upgrade() -> None:
    # ── ① 机会账加来源类 · 收盘封没封 · 那一刻买不买得到 ──
    t = "opportunity_ledger_daily"
    op.execute(
        f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS source_class text NOT NULL DEFAULT 'core_pool'"
    )
    op.execute(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS sealed_close boolean")
    op.execute(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS buyable boolean")
    op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS ck_opp_ledger_source_class")
    op.execute(
        f"ALTER TABLE {t} ADD CONSTRAINT ck_opp_ledger_source_class CHECK (source_class IN ({_in(_SOURCE_CLASSES)}))"
    )
    op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS opportunity_ledger_daily_moment_check")
    op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS ck_opp_ledger_moment")
    op.execute(
        f"ALTER TABLE {t} ADD CONSTRAINT ck_opp_ledger_moment CHECK (moment IN ({_in(_MOMENTS_NEW)}))"
    )
    op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS opportunity_ledger_daily_pkey")
    op.execute(
        f"ALTER TABLE {t} ADD PRIMARY KEY (trade_date, line_key, code, moment, source_class)"
    )
    _comments(
        t,
        {
            "source_class": "从哪一类进的名单(七类 · 一只票可从几类进 = 几行)· core_pool 当天两张榜上的对象的核心池(第一段 = 现行的最强的线 × 线内前排)/ "
            "bought 实际买入的票(无论在不在别的名单里)/ board_top 板块强度榜前列而当天没涨停的 / contra 逆向候选 / catalyst 隔夜催化指向的票 / "
            "initiative 主动出手时点的提名与登记的条件 / user_hint 用户的提示 · 迁移 0351 · DEC-341",
            "sealed_close": "这只票当天收盘封没封涨停(前向收益表 c0_sealed ⇒ 日线收盘对涨停价 ⇒ 最后一拍快照对涨停价 · 取不到 NULL · NULL 不是没封)",
            "buyable": "那一刻买不买得到(那一刻的价在涨停价 = 封死 ⇒ false · 收益格不算)· 全天买不到的 none 行 false · NULL = 迁移 0351 之前的旧行没记",
            "moment": "买得到的时刻 · first_open 线成形后这只票第一拍开着或在回封窗 / reseal 当天第一次回封 / tail 14:50 还开着 / none 全天买不到 / "
            "fill 实际买入那一笔的成交(价 = 成交价)/ listed 进名单那一拍(板块进强度榜前列那一拍等 · 价 = 那一拍不在涨停价的最新价)",
        },
    )
    # ── ② 机会账每一类建没建 ──
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS opportunity_class_build_daily (
            trade_date   date        NOT NULL,
            source_class text        NOT NULL CHECK (source_class IN ({_in(_SOURCE_CLASSES)})),
            status       text        NOT NULL CHECK (status IN ({_in(_BUILD_STATUS)})),
            n_rows       integer     NOT NULL DEFAULT 0,
            why          text,
            built_at     timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, source_class)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE opportunity_class_build_daily IS "
        "'机会账七类各自那一天建没建(派工单 E2 · DEC-341 · 规则 score.opportunity_ledger)· 读方据此分清「这一类 0 行」与「那天这一类没建 / 还没有这张表」· "
        "写方 src/fetch/opportunity_ledger.build(与机会账同一事务)· 读方 收盘一页 · 日报记分段 · 证据包「昨天的记分」页'"
    )
    _comments(
        "opportunity_class_build_daily",
        {
            "status": "built 建了且有行 / empty 建了而这一类当天 0 行 / skipped 输入读不到没建(why 写哪一张)/ not_built_yet 这一类的上游表还没有(第二段接)",
            "n_rows": "这一类当天落了几行(skipped / not_built_yet 为 0 · 不是没有机会)",
            "why": "没建 / 0 行的原因一句",
        },
    )
    # ── ③ 在视野里没人答 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS unanswered_in_view_daily (
            trade_date     date        NOT NULL,
            code           text        NOT NULL,
            name           text,
            source_classes text[]      NOT NULL DEFAULT '{}',
            object_keys    text[]      NOT NULL DEFAULT '{}',
            pct_chg        numeric,
            pct_basis      text,
            sealed_close   boolean,
            why            text        NOT NULL,
            version        text        NOT NULL CHECK (version IN ('close', 'refill')),
            built_at       timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, code)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE unanswered_in_view_daily IS "
        "'「在视野里没人答」名单(派工单 E2 · 主稿 K9 · DEC-341 · 规则 score.opportunity_ledger)· 当天在机会账名单里而执行官那一栏一格都没有(没买 · 没放过 · 没被拦)的票 · "
        "15:10 机会账那一版先出 · 20:40 补算之后按收盘重出 · 写方 src/fetch/unanswered_in_view.py · 读方 证据包「在视野里没人答」页(当晚研判场逐只一句)'"
    )
    _comments(
        "unanswered_in_view_daily",
        {
            "source_classes": "它从哪几类进的名单(opportunity_ledger_daily.source_class)",
            "object_keys": "它在名单里挂在哪些对象下(线键 / board:<板块名> / stock:<码>)",
            "pct_chg": "当天涨幅(百分数 · 日线收盘对前收 ⇒ 没有日线取最后一拍快照的涨幅)",
            "pct_basis": "涨幅口径 close 日线收盘 / snapshot 最后一拍快照(15:10 那一版)",
            "why": "为什么算没人答(一句 · 名单里的哪一类 · 执行官三本账都没点到它)",
            "version": "close 15:10 机会账那一版 / refill 20:40 补算之后那一版",
        },
    )
    # ── ④ 尺子记分卡底账 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ruler_event_daily (
            trade_date     date        NOT NULL,
            ruler          text        NOT NULL,
            code           text        NOT NULL,
            fired_at       timestamptz NOT NULL,
            line_key       text,
            role           text,
            buyability     text,
            price          numeric,
            n_ticks        integer     NOT NULL,
            price_after_n  numeric,
            ret_after_n    numeric,
            ret_to_close   numeric,
            ret_to_o1      numeric,
            ret_to_c1      numeric,
            sealed_close   boolean,
            cell_missing   jsonb       NOT NULL DEFAULT '{}'::jsonb,
            built_at       timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, ruler, code)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE ruler_event_daily IS "
        "'尺子记分卡底账(派工单 E2 · E2-2 第 3 张 · DEC-341 · 规则 score.four_scorecards)· 机器尺每次发出一行(一票一天一把尺取第一次)· "
        "场合 = 成员表里这只票那一拍这把尺成立且那一拍买得到(开着 / 回封窗)· 之后表现到期才有(没到期 NULL + cell_missing)· "
        "写方 src/fetch/scorecards_job.py 作业 scorecards_eod(交易日 18:05 · 回看近 7 个交易日补到期的格)'"
    )
    _comments(
        "ruler_event_daily",
        {
            "ruler": "哪把尺(读数字典键 · 第一段 = stock.form_absorb 承接 · stock.form_breakout 突破 · stock.form_weak_to_strong 弱转强 · stock.form_reseal 回封 · stock.form_tail 尾盘确认)",
            "fired_at": "发出那一拍(成员表 tick_ts)",
            "price": "那一拍买得到的价(快照现价 · 回封窗记涨停价)",
            "n_ticks": "之后第几拍(常数 scorecards.AFTER_N_TICKS)",
            "price_after_n": "之后第 n_ticks 拍的快照价(午休不算拍)",
            "ret_after_n": "那一拍 → 之后第 n 拍的收益(小数)",
            "ret_to_close": "那一拍 → 当日收盘(小数 · 只经前向收益助手 forward_from_price)",
            "ret_to_o1": "那一拍 → 次日开盘(小数)",
            "ret_to_c1": "那一拍 → 次日收盘(小数)",
            "sealed_close": "当天收盘封没封涨停",
            "cell_missing": "缺的格 → 缺失语义(not_collected 没到期 / 没采到 · not_applicable 不适用)· _why 原因",
        },
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ruler_scorecard_daily (
            calc_date     date        NOT NULL,
            ruler         text        NOT NULL,
            window_td     integer     NOT NULL,
            scene         text        NOT NULL,
            n_fired       integer     NOT NULL,
            n_days        integer     NOT NULL,
            n_codes       integer     NOT NULL,
            horizons      jsonb       NOT NULL,
            n_cited_buy   integer,
            n_cited_pass  integer,
            window_from   date,
            note          text,
            built_at      timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (calc_date, ruler, window_td)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE ruler_scorecard_daily IS "
        "'尺子记分卡(派工单 E2 · E2-2 第 3 张 · DEC-341 · 规则 score.four_scorecards)· 每把尺近 20 / 120 个交易日(截到 calc_date · 只用到期的格)· "
        "发出几次 · 几个交易日 · 之后表现分布 · 执行官用没用(五行与放过账引过它几次)· 是读数不是开关(不进任何闸 / 档位 / 仓位)· "
        "写方 src/fetch/scorecards_job.py · 读方 ruler_recent(事件行旁边一句)· 证据包「昨天的记分」页 · 日报记分段'"
    )
    _comments(
        "ruler_scorecard_daily",
        {
            "window_td": "窗长(交易日 · 20 短窗 / 120 长窗)",
            "scene": "场合一句(这把尺在什么情形下发出算一次)",
            "n_fired": "窗内发出几次(一票一天一把尺算一次)",
            "n_days": "窗内有发出的交易日数(同一天多只票按交易日聚类 · 这是有效样本的量级)",
            "n_codes": "窗内涉及几只票",
            "horizons": "JSON · {after_n|close|o1|c1: {n 到期的次数, pending 没到期的次数, median, p25, p75, mean, up_share 收益 >0 的占比, n_days 到期样本的交易日数}}(收益是小数)",
            "n_cited_buy": "窗内执行官买入指令的五行引过这把尺几次(desk_directives.price_trace.cited · 执行官用没用)· 读不到 NULL",
            "n_cited_pass": "窗内放过账的读数引过这把尺几次(desk_pass_ledger.readings)· 读不到 NULL",
            "window_from": "窗里最早的交易日",
        },
    )
    # ── ⑤ 三本账各记自己的账 ──
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS book_ledger_daily (
            trade_date          date        NOT NULL,
            book                text        NOT NULL CHECK (book IN ({_in(_BOOKS)})),
            n_buys              integer     NOT NULL DEFAULT 0,
            n_buys_sealed       integer,
            n_buys_seal_known   integer,
            realized_pnl        numeric,
            n_closed            integer,
            float_pnl           numeric,
            n_open              integer,
            hold_days           jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            review_points       jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            stops               jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            cap_compare         jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            buys                jsonb       NOT NULL DEFAULT '[]'::jsonb,
            snapshot_at         timestamptz,
            cell_missing        jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            built_at            timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, book)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE book_ledger_daily IS "
        "'三本账各记自己的账(派工单 E2 · E2-3 · DEC-341 · 规则 score.four_scorecards 各本账的盈亏 · book.three_books)· 一天每本账一行 · "
        "买入按指令账 book_effective 分(0345 之前的旧指令记 unbooked)· 持仓按开这一段持仓的那笔买入指令的账分 · 不设自动缩放 · 不设连亏兜底 · "
        "写方 src/fetch/scorecards_job.py 作业 scorecards_eod(交易日 18:05 · 近 7 个交易日回补到期的格 · 持仓快照只在当天那一班拍)· 读方 日报记分段 · 证据包「昨天的记分」页 · 周会'"
    )
    _comments(
        "book_ledger_daily",
        {
            "book": "哪本账 · trend 顺势 / contra 逆向 / event 事件(desk_directives.book_effective)/ unbooked 迁移 0345 之前的旧指令(没有账这一列)",
            "n_buys": "当天这本账的买入侧成交笔数(入场 · 加仓 · 换仓买腿)",
            "n_buys_sealed": "其中买入的票当天收盘封住涨停的笔数(顺势账的第一把尺)",
            "n_buys_seal_known": "其中封没封判得出的笔数(分母 · 判不出的不进分母)",
            "realized_pnl": "当天清仓的持仓段的实现盈亏(元 · holding_cycles.realized_pnl)",
            "n_closed": "当天清仓了几段持仓",
            "float_pnl": "当天收盘仍持有的仓的浮盈(元 · (当日收盘 − 成本) × 股数)· 只在当天那一班拍(回补的旧日子不重拍)",
            "n_open": "当天收盘仍持有几只",
            "hold_days": "JSON · {open: [{code, days}], closed: [{code, days}], median, max}(交易日)",
            "review_points": "JSON · 复核点到了之后裁了什么 {no_sell 不卖, trim 减, exit 走, unruled_fallback 没裁兜底代卖, unruled_open 没裁也没代卖, items: [...]}",
            "stops": "JSON · {structure: {n, items:[{code, fired_at, price, verdict, ret_to_close, ret_to_o1, ret_to_c1}]}, disaster: {…}} · 之后走势 = 触发价 → 收盘 / 次日(出场质量那把尺 · 正 = 卖了之后还涨)",
            "cap_compare": "JSON · 若按上限买 {n, n_cap_known, actual_pnl_c1, cap_pnl_c1, ratio_median} · 上限 = 快核回执 facts.sizing.max_shares(股数上限四者取最小)· 读不到的笔不进合计",
            "buys": "JSON · 当天每笔买入 {decision_id, code, action, entry_class, fill_price, shares, cap_shares, sealed_close, ret_to_close, ret_to_c1}",
            "snapshot_at": "持仓快照(浮盈 · 持有天数 · 在持只数)拍在哪一刻",
            "cell_missing": "缺的格 → 原因",
        },
    )


def downgrade() -> None:
    for tb in (
        "book_ledger_daily",
        "ruler_scorecard_daily",
        "ruler_event_daily",
        "unanswered_in_view_daily",
        "opportunity_class_build_daily",
    ):
        op.execute(f"DROP TABLE IF EXISTS {tb}")
    t = "opportunity_ledger_daily"
    op.execute(
        f"DELETE FROM {t} WHERE source_class <> 'core_pool' OR moment NOT IN ({_in(_MOMENTS_OLD)})"
    )
    op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS opportunity_ledger_daily_pkey")
    op.execute(f"ALTER TABLE {t} ADD PRIMARY KEY (trade_date, line_key, code, moment)")
    op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS ck_opp_ledger_moment")
    op.execute(
        f"ALTER TABLE {t} ADD CONSTRAINT opportunity_ledger_daily_moment_check CHECK (moment IN ({_in(_MOMENTS_OLD)}))"
    )
    op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS ck_opp_ledger_source_class")
    for col in ("buyable", "sealed_close", "source_class"):
        op.execute(f"ALTER TABLE {t} DROP COLUMN IF EXISTS {col}")
