"""0355 · expand:读数与对象(全盘复盘 12-03 · 批 1 路 A · 行为表 `docs/audits/review-1203/BEHAVIOR-A.md`)

## 为什么

设计稿第 1 层(`docs/audits/review-1203/DESIGN.md`):读数量的是「封板」不是「主线的钱」· 交易对象没有跨日这一维 ·
持仓的「所属对象」没有冻结下来的成员名单(板块成分表没有历史 ⇒ 成交那一刻不存就永远没了 · M031)。本迁移给批 1 落地这些读数的表与列,
批 2(路 B · 路 C)照这里的表结构开工。

| 表 / 列 | 装什么 | 行为表 |
|---|---|---|
| `holding_basket`(新表) | 一行 = 一个持仓周期首笔买入成交那一拍冻结的成员篮子(唯一键 `account_id + code + cycle_seq` · 加仓不重冻 · 清仓再买新周期新篮子) | B4 |
| `holding_basket_daily`(新表 · 只追加) | 每晚每个在持篮子一行(同日重算另起一行带 `computed_at` · 读口取最新):等权涨幅 · 等权指数 · 中位 · 上涨占比 · 五类真假与依据句 · 状态 · 票对篮子 | B4 · C4 |
| `market_mainline_degree`(新表) | 主线度:盘中逐拍一行(同一拍重跑覆盖)+ 收盘行(只追加 · 同日重算另起一行) | A1 |
| `stock_cross_day_daily`(新表 · 只追加) | 票的跨日读数(夜里全市场算一次):5 / 20 日相对所属对象与中证1000 · 20 / 60 日新高 · 站上上行 MA20 · 离这一波起点 · 距 MA20 · 20 日位阶 · 弹性标 | C1 · C3 |
| `board_cross_day_daily`(新表 · 只追加) | 板块的跨日强度(夜里全部板块算一次):5 / 20 日成分等权涨幅与名次 · 当日过线占比 · 是否跨日强势 | B2 · A1 板块趋势度 |
| `line_tick_5min` 加列 | `width`(成员里当日涨幅过线家数 · 含涨停)· `n_active` · `over_share` · `eq5_pct` / `eq20_pct` · `amount_share` · `front_streak` · `rank_board` · `board_rank` · `width_basis` | A1 · B1 |
| `line_member_tick` 加列 · 放宽 CHECK | 相对强度与跨日读数十二列 · `elastic_tags` · `is_core` · `cross_day_asof` · `lag_basket_ticks`;`form_no_new_low` 加 `n/a`(D2「回落守住」今天没跌过的票);`surface_reason` 加 `candidate` / `user_hint`(D3 成员圈) | C1 · C2 · C3 · C4 · D2 · D3 |
| `catalyst_facts.kind` 放宽 | 加 `提及`(#1396:快讯里只被顺带点名的票记「提及」读数 · 不进催化等级与归属) | B6 |
| `stock_main_driver_daily.cover_reason`(新列) | 这只票为什么进了主驱动覆盖面(原候选 / 跨日强势 · B2 扩面) | B2 |
| `market_game_state_versions`(新表 · 只追加) | 市场级七格每一遍的版本(19:54 那一遍 ETF 份额未到 ⇒ 三格 pending · 23:20 后补算一遍)· 回看取当时那一版 | A4 · M042 |

`line_tick_5min` / `line_member_tick` / `catalyst_facts` / `stock_main_driver_daily` 上没有视图(现查迁移全集 grep `VIEW` @2026-12-03 ·
0347 头注同结论)⇒ 不用刷视图(铁律 33)。

expand-only:只建新表 · 加可空列 · 放宽 CHECK。downgrade = 收回放宽的 CHECK(新值的行先改回旧闭集)→ 删列 → 删表。

Revision ID: 0355
Revises: 0354
Create Date: 2026-12-03
"""

from __future__ import annotations

import re

from alembic import op

revision = "0355"
down_revision = "0354"
branch_labels = None
depends_on = None

#: 篮子的对象类别 / 成员来源 / 规矩(`src/fetch/holding_basket.py` 同名常量 · 单测钉同值)
_OBJECT_KINDS = ("cluster", "line", "board", "event", "broad")
_MEMBER_SOURCES = (
    "line_member_tick",
    "board_constituents",
    "industry_board",
    "line_facts_now",
    "fallback_driver_board",
    "bench_only",
)
_RULE_SETS = ("limit_and_price", "price_only", "none")
_STATES = ("normal", "pending_split", "distribution", "reaccumulate", "unknown")
_TIERS = ("wide", "rotating", "none", "unknown")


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
    # ── B4 · 持仓篮子 ────────────────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS holding_basket (
            basket_id      bigserial   PRIMARY KEY,
            account_id     text        NOT NULL DEFAULT 'main',
            code           text        NOT NULL,
            cycle_seq      integer     NOT NULL,
            decision_id    uuid,
            frozen_at      timestamptz NOT NULL,
            object_key     text,
            object_kind    text        NOT NULL CHECK (object_kind IN ({_in(_OBJECT_KINDS)})),
            members        text[]      NOT NULL DEFAULT '{{}}',
            member_source  text        NOT NULL CHECK (member_source IN ({_in(_MEMBER_SOURCES)})),
            rule_set       text        NOT NULL CHECK (rule_set IN ({_in(_RULE_SETS)})),
            member_tick_ts timestamptz,
            basis          jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            created_at     timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_holding_basket_cycle UNIQUE (account_id, code, cycle_seq)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_holding_basket_code ON holding_basket (code, frozen_at DESC)"
    )
    t = "holding_basket"
    _c(
        t,
        None,
        "持仓周期首笔买入成交那一拍冻结的成员篮子(B4 · 写方 src/fetch/holding_basket.py::freeze_basket · 读方:篮子日读数 · 盘中 basket_tick · 拿与走 · 第一把尺)",
    )
    for col, txt in (
        ("cycle_seq", "持仓周期序号(= holdings.cycle_seq · 加仓不重冻 · 清仓再买 = 新周期新篮子)"),
        ("decision_id", "冻结时那笔首笔买入的决策 id(补建的现持仓 = 那笔成交的决策)"),
        ("frozen_at", "冻结时刻(= 首笔买入成交那一拍 · 北京时刻带时区)"),
        ("object_key", "五行第 ① 行认的对象键(reason: / cluster: / board: / event:)· 宽基 = 空"),
        (
            "object_kind",
            "cluster 题材簇 / line 原因词线 / board 板块 / event 单票事件 / broad 宽基(只并排中证1000)",
        ),
        (
            "members",
            "冻结的全部成员码(线 / 簇 = 成交之前最近一拍成员表的全部成员 · 板块 = 那一刻的全部成分 · 事件 = 所属行业板块成分)",
        ),
        (
            "member_source",
            "成员从哪来:line_member_tick / board_constituents / industry_board / line_facts_now(成员表没有这个对象 ⇒ 当天现算)/ fallback_driver_board(主驱动板块成分)/ bench_only",
        ),
        (
            "rule_set",
            "按哪套规矩出状态:limit_and_price 五类(H·B·L·M·价)/ price_only 只看价 / none 不出状态",
        ),
        ("member_tick_ts", "线 / 簇成员取自成员表的哪一拍(板块 / 事件 = 空)"),
        ("basis", "冻结依据(退路走了哪一级 · 成员表那一拍 · 原对象名)"),
    ):
        _c(t, col, txt)

    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS holding_basket_daily (
            id                  bigserial   PRIMARY KEY,
            basket_id           bigint      NOT NULL REFERENCES holding_basket (basket_id) ON DELETE CASCADE,
            trade_date          date        NOT NULL,
            computed_at         timestamptz NOT NULL DEFAULT now(),
            n_members           integer     NOT NULL DEFAULT 0,
            n_valid             integer     NOT NULL DEFAULT 0,
            eq_pct              numeric,
            eq_index            numeric,
            member_median_pct   numeric,
            up_share            numeric,
            classes             jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            state               text        NOT NULL CHECK (state IN ({_in(_STATES)})),
            state_basis         jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            stock_pct           numeric,
            stock_minus_eq      numeric,
            weak_vs_basket_days integer,
            bench_pct           numeric,
            cell_missing        jsonb       NOT NULL DEFAULT '{{}}'::jsonb
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_holding_basket_daily_latest "
        "ON holding_basket_daily (basket_id, trade_date DESC, computed_at DESC)"
    )
    t = "holding_basket_daily"
    _c(
        t,
        None,
        "持仓篮子每晚读数(B4 · C4 · 只追加 · 同日重算另起一行 · 读口取最新 computed_at · 写方 src/fetch/holding_basket.py::build_basket_daily)",
    )
    for col, txt in (
        ("n_valid", "当日有效成员数(停牌 / 退市 / 当日无行情不计)· <3 ⇒ 状态 unknown"),
        ("eq_pct", "篮子成员当日等权涨幅(%)"),
        ("eq_index", "篮子等权指数(冻结那天收盘 = 100 · 成员按冻结名单)"),
        ("member_median_pct", "篮子成员当日涨幅中位(%)"),
        ("up_share", "篮子成员当日上涨占比(0~100)"),
        (
            "classes",
            "五类读数 {H|B|L|M|P: {hit: true/false/null(缺), reading}} · H·B·L·M 用篮子成员自己的涨停 / 炸板 / 跌停 / 昨停今日表现 · P 用篮子等权指数",
        ),
        (
            "state",
            "篮子状态(机器初判 · 同 line_state.judge_state 一个函数):normal / pending_split / distribution / reaccumulate / unknown",
        ),
        ("state_basis", "依据句 · 规矩 · 防抖记忆(下一晚原样带回)"),
        ("stock_pct", "持仓票自己当日涨幅(%)· 票停牌 ⇒ 空"),
        ("stock_minus_eq", "票当日涨幅 − 篮子等权涨幅(百分点)"),
        ("weak_vs_basket_days", "票连续弱于篮子(差 < 0)的交易日数(收盘口径)"),
        ("bench_pct", "同日中证1000 涨跌(%)· 宽基篮子只并排它"),
    ):
        _c(t, col, txt)

    # ── A1 · 主线度 ──────────────────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS market_mainline_degree (
            id              bigserial   PRIMARY KEY,
            trade_date      date        NOT NULL,
            tick_ts         timestamptz NOT NULL,
            kind            text        NOT NULL CHECK (kind IN ('tick', 'close')),
            tier            text        NOT NULL CHECK (tier IN ({_in(_TIERS)})),
            tier_reason     text,
            widest          jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            top3            jsonb       NOT NULL DEFAULT '[]'::jsonb,
            retention       numeric,
            board_trend     jsonb       NOT NULL DEFAULT '[]'::jsonb,
            thresholds_used jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            n_over_market   integer,
            cell_missing    jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            computed_at     timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_mainline_degree_tick "
        "ON market_mainline_degree (trade_date, tick_ts) WHERE kind = 'tick'"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_mainline_degree_day "
        "ON market_mainline_degree (trade_date, kind, computed_at DESC)"
    )
    t = "market_mainline_degree"
    _c(
        t,
        None,
        "主线度(A1 · 只量题材对象 · 板块另算板块趋势度 · 盘中逐拍一行〔同一拍重跑覆盖〕+ 收盘行〔只追加 · 读口取最新〕· 写方 src/analytics/mainline_degree.py)",
    )
    for col, txt in (
        (
            "tier",
            "三档机器初判:wide 有宽主线 / rotating 有线不持续 / none 无主线 / unknown 宽度读不到",
        ),
        ("tier_reason", "判档理由一句(含「板块趋势」「起步值」)"),
        (
            "widest",
            "最宽那条题材对象 {key, name, width, n_limit_up, n_members, share, streak_top3, identity_changed}",
        ),
        ("top3", "宽度前三 [{key, name, width, n_limit_up, rank}]"),
        ("retention", "前三的名次留存:今天的前三里昨天收盘在前五的占比(0~1)· 昨天没有收盘行 ⇒ 空"),
        ("board_trend", "板块趋势度成立的板块 [{board_key, name, rs5, rs20, over_share}]"),
        (
            "thresholds_used",
            "这一拍用的门槛与口径 {width_wide, width_rotating, basis(rolling/起步值), n_hist}",
        ),
        ("n_over_market", "全市场当日涨幅过线的票数(停牌不计 · 新股首日不计)"),
    ):
        _c(t, col, txt)

    # ── C1 · C3 · 票的跨日读数(夜里全市场)───────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_cross_day_daily (
            id                 bigserial   PRIMARY KEY,
            trade_date         date        NOT NULL,
            code               text        NOT NULL,
            computed_at        timestamptz NOT NULL DEFAULT now(),
            obj_key            text,
            ret5_pct           numeric,
            ret20_pct          numeric,
            rs5_obj            numeric,
            rs20_obj           numeric,
            rs5_bench          numeric,
            rs20_bench         numeric,
            new_high20         boolean,
            new_high60         boolean,
            above_rising_ma20  boolean,
            dist_wave_start_pct numeric,
            wave_anchor_kind   text CHECK (wave_anchor_kind IS NULL OR wave_anchor_kind IN ('breakout', 'low20', 'ignition')),
            wave_anchor_date   date,
            dist_ma20_pct      numeric,
            pos20              numeric,
            elastic_tags       text[],
            close              numeric,
            ma20               numeric,
            low20              numeric,
            high20             numeric,
            wave_anchor_price  numeric,
            cell_missing       jsonb       NOT NULL DEFAULT '{}'::jsonb
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_stock_cross_day_latest "
        "ON stock_cross_day_daily (trade_date, code, computed_at DESC)"
    )
    t = "stock_cross_day_daily"
    _c(
        t,
        None,
        "票的跨日读数(C1 · C3 · 收盘后全市场一次 · 只追加 · 读口取最新 computed_at · 前复权 daily_quotes_qfq · 写方 src/fetch/cross_day_readings.py::build_cross_day)",
    )
    for col, txt in (
        ("obj_key", "算 rs*_obj 用的所属对象(一票一源归属 · 夜里那份)· 没有 ⇒ 空"),
        ("rs5_obj", "5 日涨幅 − 所属对象成员等权 5 日涨幅(百分点)· 对象成员 <3 ⇒ 空"),
        ("rs20_obj", "20 日涨幅 − 所属对象成员等权 20 日涨幅(百分点)"),
        ("rs5_bench", "5 日涨幅 − 中证1000 5 日涨幅(百分点)"),
        ("rs20_bench", "20 日涨幅 − 中证1000 20 日涨幅(百分点)"),
        ("new_high20", "收盘创 20 日新高(前复权 · 上市不足 20 日 ⇒ 空)"),
        ("new_high60", "收盘创 60 日新高(前复权 · 上市不足 60 日 ⇒ 空)"),
        ("above_rising_ma20", "收盘在 MA20 之上 ∧ MA20 比 5 日前高"),
        (
            "dist_wave_start_pct",
            "离这一波起点多远(%):锚 = 近 20 日最低收盘之后第一个收盘突破前 20 日最高收盘的那天收盘 · 没有 ⇒ 近 20 日最低收盘 · 涨停票 = 点火位",
        ),
        ("wave_anchor_kind", "锚用了哪种:breakout 突破日 / low20 近 20 日最低 / ignition 点火位"),
        ("dist_ma20_pct", "收盘距 MA20(%)"),
        ("pos20", "20 日区间位置 0~1(收盘 − 20 日最低)÷(20 日最高 − 最低)"),
        (
            "elastic_tags",
            "弹性读数(只印 · 不当排序键):20cm · small_cap(<80 亿)· atr_high(自身 ATR 百分位上尾)",
        ),
        ("close", "当日收盘(前复权 · 白天按此刻价重算距离类读数的锚之一)"),
        ("ma20", "当日 MA20(前复权)"),
        ("low20", "近 20 日最低价(前复权 · pos20 的下沿)"),
        ("high20", "近 20 日最高价(前复权 · pos20 的上沿)"),
        ("wave_anchor_price", "这一波起点的锚价(前复权)"),
    ):
        _c(t, col, txt)

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS board_cross_day_daily (
            id           bigserial   PRIMARY KEY,
            trade_date   date        NOT NULL,
            board_code   text        NOT NULL,
            board_name   text        NOT NULL,
            board_kind   text,
            n_members    integer     NOT NULL DEFAULT 0,
            rs5          numeric,
            rs20         numeric,
            over_share   numeric,
            rank5        integer,
            rank20       integer,
            strong       boolean     NOT NULL DEFAULT false,
            trend        boolean     NOT NULL DEFAULT false,
            computed_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_board_cross_day_latest "
        "ON board_cross_day_daily (trade_date, board_code, computed_at DESC)"
    )
    t = "board_cross_day_daily"
    _c(
        t,
        None,
        "板块跨日强度(B2 · A1 板块趋势度 · 收盘后全部板块〔成分 ≥10〕一次 · 只追加 · 写方 src/fetch/cross_day_readings.py::build_board_cross_day)",
    )
    for col, txt in (
        ("rs5", "成分等权 5 日涨幅(%)"),
        ("rs20", "成分等权 20 日涨幅(%)"),
        ("over_share", "成分里当日涨幅过线的占比(0~1 · 10cm ≥5% · 20cm / 30cm ≥8%)"),
        ("rank5", "5 日等权涨幅在全部板块里的名次"),
        ("rank20", "20 日等权涨幅在全部板块里的名次"),
        ("strong", "跨日强势:5 日与 20 日等权涨幅都在全部板块的滚动上尾(起步值前 10%)"),
        ("trend", "板块趋势度成立:strong ∧ 当日过线占比 ≥ 滚动上尾(起步值 p80)"),
    ):
        _c(t, col, txt)

    # ── A1 · B1 · 线表加列 ──────────────────────────────────────────────────────
    op.execute(
        """
        ALTER TABLE line_tick_5min
          ADD COLUMN IF NOT EXISTS width integer,
          ADD COLUMN IF NOT EXISTS n_active integer,
          ADD COLUMN IF NOT EXISTS over_share numeric,
          ADD COLUMN IF NOT EXISTS eq5_pct numeric,
          ADD COLUMN IF NOT EXISTS eq20_pct numeric,
          ADD COLUMN IF NOT EXISTS amount_share numeric,
          ADD COLUMN IF NOT EXISTS front_streak integer,
          ADD COLUMN IF NOT EXISTS rank_board text
              CHECK (rank_board IS NULL OR rank_board IN ('theme', 'board')),
          ADD COLUMN IF NOT EXISTS board_rank integer,
          ADD COLUMN IF NOT EXISTS width_basis jsonb
        """
    )
    t = "line_tick_5min"
    for col, txt in (
        (
            "width",
            "宽度 = 成员里当日涨幅过线的家数(含涨停 · 10cm ≥5% · 20cm / 30cm ≥8% · 停牌不计 · 新股首日不计)· 成员涨幅缺 >30% ⇒ 空",
        ),
        ("n_active", "活跃成员数(当日有成交且涨幅 > 0)· 题材榜入榜要 ≥3"),
        ("over_share", "宽度 ÷ 有效成员(0~1)· 板块榜第一键"),
        ("eq5_pct", "对象成员等权 5 日涨幅(%)· 题材榜第二键之一 · 板块榜第二键"),
        ("eq20_pct", "对象成员等权 20 日涨幅(%)· 板块榜第二键"),
        ("amount_share", "对象成员此刻成交额 ÷ 全市场此刻成交额(%)· 两张榜第三键"),
        ("front_streak", "已连续在本榜前列(收盘前 5)的交易日数(收盘口径 · 不含今天)"),
        ("rank_board", "本行上哪张榜:theme 线 / 簇 · board 板块(不跨类比)"),
        ("board_rank", "此刻在本榜里的名次(B1 排序 · 不进榜 = 空)"),
        ("width_basis", "过线口径 {pct_10cm, pct_20cm, basis, n_valid, n_missing}"),
    ):
        _c(t, col, txt)

    # ── C1 · C2 · C3 · C4 · D2 · D3 · 成员表加列 · 放宽两个 CHECK ───────────────
    op.execute(
        """
        ALTER TABLE line_member_tick
          ADD COLUMN IF NOT EXISTS rel_obj_now_pct numeric,
          ADD COLUMN IF NOT EXISTS rs5_obj numeric,
          ADD COLUMN IF NOT EXISTS rs20_obj numeric,
          ADD COLUMN IF NOT EXISTS rs5_bench numeric,
          ADD COLUMN IF NOT EXISTS rs20_bench numeric,
          ADD COLUMN IF NOT EXISTS new_high20 boolean,
          ADD COLUMN IF NOT EXISTS new_high60 boolean,
          ADD COLUMN IF NOT EXISTS above_rising_ma20 boolean,
          ADD COLUMN IF NOT EXISTS dist_wave_start_pct numeric,
          ADD COLUMN IF NOT EXISTS wave_anchor_kind text,
          ADD COLUMN IF NOT EXISTS dist_ma20_pct numeric,
          ADD COLUMN IF NOT EXISTS pos20 numeric,
          ADD COLUMN IF NOT EXISTS elastic_tags text[],
          ADD COLUMN IF NOT EXISTS is_core boolean,
          ADD COLUMN IF NOT EXISTS cross_day_asof date,
          ADD COLUMN IF NOT EXISTS lag_basket_ticks integer
        """
    )
    for col, new in (
        ("form_no_new_low", "'yes', 'no', 'unknown', 'n/a'"),
        (
            "surface_reason",
            "'line', 'holding', 'named', 'board', 'cluster_pool', 'candidate', 'user_hint'",
        ),
    ):
        op.execute(
            f"ALTER TABLE line_member_tick DROP CONSTRAINT IF EXISTS line_member_tick_{col}_check"
        )
        null_ok = "" if col == "surface_reason" else f"{col} IS NULL OR "
        op.execute(
            f"ALTER TABLE line_member_tick ADD CONSTRAINT line_member_tick_{col}_check "
            f"CHECK ({null_ok}{col} IN ({new}))"
        )
    t = "line_member_tick"
    for col, txt in (
        ("rel_obj_now_pct", "此刻涨幅 − 所属对象成员涨幅中位(百分点 · 盘中逐拍)"),
        ("rs5_obj", "跨日读数(夜里那一版 · 见 stock_cross_day_daily 同名列)"),
        ("rs20_obj", "同上"),
        ("rs5_bench", "同上"),
        ("rs20_bench", "同上"),
        ("new_high20", "同上"),
        ("new_high60", "同上"),
        ("above_rising_ma20", "同上"),
        ("dist_wave_start_pct", "同上(盘中按此刻价重算距离 · 锚不变)"),
        ("wave_anchor_kind", "同上"),
        ("dist_ma20_pct", "同上(盘中按此刻价重算)"),
        ("pos20", "同上(盘中按此刻价重算 · 夹在 0~1)"),
        ("elastic_tags", "弹性读数(只印 · 不当排序键)"),
        ("is_core", "成交额前 2(中军)· 龙头 / 前排同时是中军时角色写龙头 / 前排、本列另印"),
        ("cross_day_asof", "跨日读数用的是哪一晚的版本(最多沿用 1 个交易日 · 再旧 ⇒ 列空)"),
        ("lag_basket_ticks", "持仓票当日落后篮子成员中位且没收回的连续拍数(非持仓 ⇒ 空)"),
        (
            "form_no_new_low",
            "回落守住(原「不创新低」· D2):今天先跌过 ∧ 现价 ≥ 昨日最低 ∧ 近两拍没再创日内新低 ⇒ yes · 今天没跌过 ⇒ n/a",
        ),
        (
            "surface_reason",
            "进成员圈的原因:line / holding / named / board / cluster_pool / candidate(打法表候选池)/ user_hint(用户提示)",
        ),
    ):
        _c(t, col, txt)

    # ── B6 · #1396 · 快讯顺带点名记「提及」────────────────────────────────────────
    op.execute("ALTER TABLE catalyst_facts DROP CONSTRAINT IF EXISTS catalyst_facts_kind_check")
    op.execute(
        "ALTER TABLE catalyst_facts ADD CONSTRAINT catalyst_facts_kind_check "
        "CHECK (kind IN ('公告', '快讯', '研报', '政策', '龙虎榜', '提及'))"
    )
    _c(
        "catalyst_facts",
        "kind",
        "催化类型:公告 / 快讯 / 研报 / 政策 / 龙虎榜;提及 = 快讯正文里被顺带点名(本票不是标题或首句主语 · #1396)⇒ 只作读数、不进催化等级与归属",
    )

    # ── A4 · M042 · 市场级七格每一遍另存一版(只追加 · 19:54 那一遍 · 23:20 份额到齐后补算那一遍)──────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS market_game_state_versions (
            id           bigserial   PRIMARY KEY,
            trade_date   date        NOT NULL,
            pass         text        NOT NULL CHECK (pass IN ('evening', 'late_recompute', 'manual')),
            regime_label text,
            etf_as_of    text,
            cells        jsonb       NOT NULL DEFAULT '{}'::jsonb,
            computed_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_market_game_state_versions "
        "ON market_game_state_versions (trade_date, computed_at DESC)"
    )
    _c(
        "market_game_state_versions",
        None,
        "市场级七格每一遍的版本(A4 / M042 · 只追加 · evening = 19:54 那一遍〔ETF 份额未到 ⇒ 三格 pending〕· late_recompute = 23:20 份额到齐后补算 ·"
        " 写方 src/fetch/game_state.py::record_version · 当日行 market_game_state_daily 照旧覆盖)",
    )

    # ── B2 · 主驱动覆盖面扩到全市场跨日强势票 ─────────────────────────────────────
    op.execute("ALTER TABLE stock_main_driver_daily ADD COLUMN IF NOT EXISTS cover_reason text")
    _c(
        "stock_main_driver_daily",
        "cover_reason",
        "这只票为什么进了覆盖面:candidate 原候选 / cross_day_strong 全市场跨日强势(B2 扩面)/ stale 补算 / manual",
    )


def downgrade() -> None:
    op.execute("ALTER TABLE stock_main_driver_daily DROP COLUMN IF EXISTS cover_reason")
    op.execute("DELETE FROM catalyst_facts WHERE kind = '提及'")
    op.execute("ALTER TABLE catalyst_facts DROP CONSTRAINT IF EXISTS catalyst_facts_kind_check")
    op.execute(
        "ALTER TABLE catalyst_facts ADD CONSTRAINT catalyst_facts_kind_check "
        "CHECK (kind IN ('公告', '快讯', '研报', '政策', '龙虎榜'))"
    )
    op.execute(
        "UPDATE line_member_tick SET form_no_new_low = 'unknown' WHERE form_no_new_low = 'n/a'"
    )
    op.execute(
        "UPDATE line_member_tick SET surface_reason = 'line' "
        "WHERE surface_reason IN ('candidate', 'user_hint')"
    )
    for col, old in (
        ("form_no_new_low", "'yes', 'no', 'unknown'"),
        ("surface_reason", "'line', 'holding', 'named', 'board', 'cluster_pool'"),
    ):
        op.execute(
            f"ALTER TABLE line_member_tick DROP CONSTRAINT IF EXISTS line_member_tick_{col}_check"
        )
        null_ok = "" if col == "surface_reason" else f"{col} IS NULL OR "
        op.execute(
            f"ALTER TABLE line_member_tick ADD CONSTRAINT line_member_tick_{col}_check "
            f"CHECK ({null_ok}{col} IN ({old}))"
        )
    op.execute(
        """
        ALTER TABLE line_member_tick
          DROP COLUMN IF EXISTS rel_obj_now_pct, DROP COLUMN IF EXISTS rs5_obj, DROP COLUMN IF EXISTS rs20_obj,
          DROP COLUMN IF EXISTS rs5_bench, DROP COLUMN IF EXISTS rs20_bench, DROP COLUMN IF EXISTS new_high20,
          DROP COLUMN IF EXISTS new_high60, DROP COLUMN IF EXISTS above_rising_ma20,
          DROP COLUMN IF EXISTS dist_wave_start_pct, DROP COLUMN IF EXISTS wave_anchor_kind,
          DROP COLUMN IF EXISTS dist_ma20_pct, DROP COLUMN IF EXISTS pos20, DROP COLUMN IF EXISTS elastic_tags,
          DROP COLUMN IF EXISTS is_core, DROP COLUMN IF EXISTS cross_day_asof, DROP COLUMN IF EXISTS lag_basket_ticks
        """
    )
    op.execute(
        """
        ALTER TABLE line_tick_5min
          DROP COLUMN IF EXISTS width, DROP COLUMN IF EXISTS n_active, DROP COLUMN IF EXISTS over_share,
          DROP COLUMN IF EXISTS eq5_pct, DROP COLUMN IF EXISTS eq20_pct, DROP COLUMN IF EXISTS amount_share,
          DROP COLUMN IF EXISTS front_streak, DROP COLUMN IF EXISTS rank_board, DROP COLUMN IF EXISTS board_rank,
          DROP COLUMN IF EXISTS width_basis
        """
    )
    for tbl in (
        "market_game_state_versions",
        "board_cross_day_daily",
        "stock_cross_day_daily",
        "market_mainline_degree",
        "holding_basket_daily",
        "holding_basket",
    ):
        op.execute(f"DROP TABLE IF EXISTS {tbl}")
