"""0341 · expand:重大修复第二、三波要用的表与列 —— 盘中事实层 · 对象卡 · 机会账 · 恐慌腿专列(DEC-338)

## 为什么这些表由主会话一次写在一个迁移里

第二波三个包(盘中事实表 · 叫醒事件 · 夜里底图)要并行施工。迁移是链式的,各包各写各的就互相卡住;
而这些表的列名本身就是跨包接口(`docs/audits/major-fix/W0-SPEC.md` §1.3 ~ §1.6 · §1.9)。
所以表结构先落成 DDL,各包照着写、不再各自建迁移(要加列先报主会话)。

## 建什么

| 对象 | 用途 | 写方(包) |
|---|---|---|
| `market_snapshot_5min` | 全市场逐票快照每拍落库(此前只活在进程内存里) | 读数作业(W2a) |
| `line_tick_5min` | 「线 × 时刻」事实表 · 每条线每拍一行(竞价一行) | 线事实构建(W2a) |
| `line_member_tick` | 线内成员表与买点事实摘要 · 盯盘面每只票每拍一行 | 成员构建(W2a) |
| `desk_watch_names` | 执行官点名要盯的票 | 写口轻操作(W4) |
| `object_card_night` | 四张对象卡的夜版 | 夜版卡构建(W3) |
| `card_judgement` | 夜里写给白天看的判断栏(线卡 · 票卡) | 研判场与庭经写口(W3 / W4) |
| `opportunity_ledger_daily` · `opportunity_baseline_daily` | 机会账与四条朴素基线 | 收盘后作业(W3) |
| `reading_usage_ledger` | 读数用没用账 | 成交钩子与收盘后作业(W3 / W4) |
| `battle_plan_daily.panic_legs` | 恐慌腿专列(原先与清单同住 `items`) | 作战计划写口(W4 + W5) |
| `desk_directives.initiative_kind` 的 CHECK | 加一个值 `desk_entry` | — |

expand-only(铁律 35:只建表、只加列、只放宽约束)· 幂等(`IF NOT EXISTS`)· downgrade 只删本迁移建的表与列。
视图(生产库现查 @2026-11-23 `pg_depend`):`battle_plan_daily` 上没有视图 ⇒ 加列不用刷;`desk_directives` 上有
`v_desk_directive_ledger`,但本迁移对它只放宽一条 CHECK、不加列 ⇒ 也不用刷(铁律 33 管的是加列)。
生产库里那条 CHECK 的名字 = `ck_desk_directives_initiative_kind`、现值 = 下面 `_INITIATIVE_OLD` 七个(同一次现查)。

🔴 部署顺序:迁移先于新代码生效;旧代码不读这些表,先迁移不影响它。

Revision ID: 0341
Revises: 0340
Create Date: 2026-11-23
"""

from __future__ import annotations

from alembic import op

revision = "0341"
down_revision = "0340"
branch_labels = None
depends_on = None

_INITIATIVE_NEW = (
    "list",
    "bench_sub",
    "line_new_first",
    "override",
    "add_intraday",
    "rotation",
    "conservative",
    "desk_entry",
)
_INITIATIVE_OLD = _INITIATIVE_NEW[:-1]

_ENTRY_CLASSES = (
    "leader_dip",
    "first_board_pullback",
    "weak_to_strong",
    "tail_confirm",
    "reseal",
    "absorb",
    "breakout_midway",
    "launch_second",
    "leader_second_wave",
    "core_trend",
    "catch_up",
    "ice_repair_first",
    "event_first_day",
    "line_basket_etf",
    "first_seal",
)


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _comment(target: str, text: str) -> None:
    op.execute(f"COMMENT ON {target} IS '{text}'")


def upgrade() -> None:
    # ── 1 · 全市场逐票快照 ─────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS market_snapshot_5min (
            trade_date   date        NOT NULL,
            tick_ts      timestamptz NOT NULL,
            code         text        NOT NULL,
            tick_kind    text        NOT NULL DEFAULT 'regular'
                         CHECK (tick_kind IN ('auction', 'regular')),
            price        numeric,
            pre_close    numeric,
            open         numeric,
            high         numeric,
            low          numeric,
            pct_change   numeric,
            volume       numeric,
            amount       numeric,
            turnover     numeric,
            vol_ratio    numeric,
            limit_up     numeric,
            limit_down   numeric,
            trade_status text,
            source       text        NOT NULL,
            PRIMARY KEY (trade_date, tick_ts, code)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_market_snapshot_5min_code "
        "ON market_snapshot_5min (code, trade_date, tick_ts)"
    )
    _comment(
        "TABLE market_snapshot_5min",
        "全市场逐票快照 · 读数作业每拍拿到快照那一刻整批落(不另调行情口)· 竞价 09:25:40 那一份 tick_kind=auction · "
        "写方唯一 = 读数作业与竞价全景 · 不设清理 · 迁移 0341 · DEC-338",
    )
    _comment(
        "COLUMN market_snapshot_5min.tick_ts",
        "这一拍的北京时刻(截到分钟)· 构建函数只读 tick_ts ≤ as_of 的行",
    )
    _comment("COLUMN market_snapshot_5min.pct_change", "对昨收涨跌幅 · 百分数(0~100 口径)")
    _comment(
        "COLUMN market_snapshot_5min.volume",
        "当日累计成交量 · 单位以快照口为准,写方在数据字典里写明手还是股",
    )
    _comment("COLUMN market_snapshot_5min.amount", "当日累计成交额 · 元")
    _comment(
        "COLUMN market_snapshot_5min.source",
        "行情来源 · 正常档写 iFinD 的来源名 · 应急档写应急口的来源常量 · 回放库里由 1 分钟线合成的行写 synth_from_1min",
    )

    # ── 2 · 线 × 时刻 ─────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS line_tick_5min (
            trade_date             date        NOT NULL,
            line_key               text        NOT NULL,
            tick_ts                timestamptz NOT NULL,
            tick_kind              text        NOT NULL DEFAULT 'regular'
                                   CHECK (tick_kind IN ('auction', 'regular')),
            cluster_id             bigint,
            line_name              text,
            n_members              integer,
            n_members_ruled        integer,
            n_members_inferred     integer,
            n_sealed               integer,
            n_broken               integer,
            n_resealed             integer,
            n_new_sealed_15m       integer,
            n_limit_down           integer,
            member_pct_median      numeric,
            member_up_share        numeric,
            amount_ratio_same_time numeric,
            amount_ratio_basis     text,
            leader_code            text,
            leader_state           text
                                   CHECK (leader_state IS NULL
                                          OR leader_state IN ('sealed', 'broken', 'resealed', 'open')),
            etf_code               text,
            etf_rel_strength       numeric,
            etf_amount_ratio_5m    numeric,
            auction_n_limit_up     integer,
            auction_n_gap_ge5      integer,
            auction_median_gap_pct numeric,
            state_classes          jsonb       NOT NULL DEFAULT '[]'::jsonb,
            line_state             text        NOT NULL DEFAULT 'unknown'
                                   CHECK (line_state IN ('ok', 'pending_split',
                                                         'distribute_confirmed', 'unknown')),
            cell_missing           jsonb       NOT NULL DEFAULT '{}'::jsonb,
            source                 text        NOT NULL,
            built_at               timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, line_key, tick_ts)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_line_tick_5min_tick ON line_tick_5min (trade_date, tick_ts)"
    )
    _comment(
        "TABLE line_tick_5min",
        "「线 × 时刻」事实表 · 对每一条线出行(昨夜主线页上的线 ∪ 当天盘中成簇的线 · 不由夜里的名单定)· "
        "数不出的列写 NULL 并在 cell_missing 里记缺失语义,不写 0 · 迁移 0341 · DEC-338",
    )
    _comment(
        "COLUMN line_tick_5min.line_key",
        "规范线键 = 主线页 cluster_key(reason:<题材词>)· 盘中临时簇同形 · 取键只经 line_key.canonical_line_key",
    )
    _comment(
        "COLUMN line_tick_5min.cluster_id", "页上线的跨日簇号 · 新线为 NULL · 只供跨日对账不作键"
    )
    _comment("COLUMN line_tick_5min.n_members_ruled", "成员里归属经裁定的只数(研判场或作战台裁过)")
    _comment("COLUMN line_tick_5min.n_members_inferred", "成员里归属是机器推断的只数")
    _comment("COLUMN line_tick_5min.n_new_sealed_15m", "近 15 分钟新增封板家数")
    _comment("COLUMN line_tick_5min.member_pct_median", "成员涨幅中位 · 百分数")
    _comment(
        "COLUMN line_tick_5min.member_up_share",
        "成员上涨占比 · 百分数(0~100 口径)· 与读数字典 line.member_up_share 的单位一致",
    )
    _comment(
        "COLUMN line_tick_5min.amount_ratio_same_time",
        "成员累计成交额 ÷ 近 20 日同刻累计额 · 历史不足 20 日时用时段剖面口径并在 amount_ratio_basis 记 profile",
    )
    _comment(
        "COLUMN line_tick_5min.state_classes",
        "线状态四类(高度 H · 广度 B · 亏钱效应 L · 溢价 M)里此刻成立的几类 · 判法 = src/fetch/line_state.py 原样",
    )
    _comment(
        "COLUMN line_tick_5min.cell_missing",
        "JSON:列名 → 缺失语义五值之一(not_applicable / no_event / not_collected / true_zero / unknown)",
    )

    # ── 3 · 线内成员表与买点事实摘要 ──────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS line_member_tick (
            trade_date              date        NOT NULL,
            tick_ts                 timestamptz NOT NULL,
            code                    text        NOT NULL,
            line_key                text,
            role                    text        NOT NULL DEFAULT 'unknown'
                                    CHECK (role IN ('leader', 'front', 'core', 'follower', 'unknown')),
            role_basis              text
                                    CHECK (role_basis IS NULL OR role_basis IN ('night', 'machine')),
            home_basis              text
                                    CHECK (home_basis IS NULL OR home_basis IN ('ruled', 'inferred')),
            surface_reason          text        NOT NULL DEFAULT 'line'
                                    CHECK (surface_reason IN ('line', 'holding', 'named')),
            pct_change              numeric,
            dist_to_limit_pct       numeric,
            rel_to_line_pct         numeric,
            seal_rank               integer,
            dist_vwap_pct           numeric,
            dist_prev_close_pct     numeric,
            dist_ignition_pct       numeric,
            buyability              text        NOT NULL DEFAULT 'unknown'
                                    CHECK (buyability IN ('sealed', 'open', 'reseal_window',
                                                          'limit_down', 'suspended', 'unknown')),
            min_above_vwap          integer,
            drawdown_from_high_pct  numeric,
            seg_vol_ratio           numeric,
            cum_vol_ratio_same_time numeric,
            form_reseal             text CHECK (form_reseal IS NULL OR form_reseal IN ('yes', 'no', 'unknown')),
            form_absorb             text CHECK (form_absorb IS NULL OR form_absorb IN ('yes', 'no', 'unknown')),
            form_weak_to_strong     text CHECK (form_weak_to_strong IS NULL
                                                OR form_weak_to_strong IN ('yes', 'no', 'unknown')),
            form_breakout           text CHECK (form_breakout IS NULL OR form_breakout IN ('yes', 'no', 'unknown')),
            form_tail               text CHECK (form_tail IS NULL OR form_tail IN ('yes', 'no', 'unknown')),
            form_detail             jsonb       NOT NULL DEFAULT '{}'::jsonb,
            lot_amount              numeric,
            size_cap_shares         integer,
            effective_stop          numeric,
            cell_missing            jsonb       NOT NULL DEFAULT '{}'::jsonb,
            source                  text        NOT NULL,
            built_at                timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, tick_ts, code)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_line_member_tick_line "
        "ON line_member_tick (trade_date, line_key, tick_ts)"
    )
    _comment(
        "TABLE line_member_tick",
        "线内成员表与买点事实摘要 · 对象 = 盯盘面(当下最强的若干条线的成员 ∪ 持仓 ∪ 执行官点名的票)· "
        "每只票每拍一行 · 迁移 0341 · DEC-338",
    )
    _comment(
        "COLUMN line_member_tick.role",
        "线内角色 · leader 龙头 / front 前排 / core 中军 / follower 补涨 · 夜里线卡写了就用夜里的(role_basis=night)· "
        "否则机器按首封名次与成交额排(machine)",
    )
    _comment(
        "COLUMN line_member_tick.surface_reason",
        "它为什么在盯盘面里 · line 线成员 / holding 持仓 / named 执行官点名",
    )
    _comment("COLUMN line_member_tick.rel_to_line_pct", "本票涨幅 − 本线成员涨幅中位 · 百分点")
    _comment("COLUMN line_member_tick.seal_rank", "当天在本线里的首封名次 · 没封过为 NULL")
    _comment("COLUMN line_member_tick.dist_vwap_pct", "现价相对当日均价的偏离 · 百分数")
    _comment(
        "COLUMN line_member_tick.dist_ignition_pct",
        "现价相对点火位的偏离 · 百分数 · 没有点火位为 NULL",
    )
    _comment(
        "COLUMN line_member_tick.buyability",
        "可买性 · sealed 封死 / open 开着 / reseal_window 开板后回封事件 10 分钟内 / limit_down 跌停 / suspended 停牌",
    )
    _comment(
        "COLUMN line_member_tick.min_above_vwap",
        "当日站在均价上方的时长 · 单位与分辨率由构建函数在读数字典里写明(按快照的拍算时是 5 分钟一格)",
    )
    _comment(
        "COLUMN line_member_tick.cum_vol_ratio_same_time",
        "本票当日累计量 ÷ 本票近 20 日同刻累计量均值",
    )
    _comment(
        "COLUMN line_member_tick.form_detail",
        "战术事件引擎这一拍算出的整套读数,原样带出(此前只在命中事件时带一小截)",
    )
    _comment(
        "COLUMN line_member_tick.size_cap_shares",
        "以损定仓的上限股数 · 宽度按 2 × ATR · 单只不超过四分之一仓 · 用几成归执行官",
    )
    _comment(
        "COLUMN line_member_tick.effective_stop", "这一仓此刻生效的止损价 · 只有持仓才有 · 一仓一条"
    )

    # ── 4 · 执行官点名要盯的票 ────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS desk_watch_names (
            trade_date date        NOT NULL,
            code       text        NOT NULL,
            by_task    text        NOT NULL,
            note       text,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, code)
        )
        """
    )
    _comment(
        "TABLE desk_watch_names",
        "执行官当天点名要盯的票 · 进盯盘面(surface_reason=named)· 当日有效 · 迁移 0341 · DEC-338",
    )

    # ── 5 · 对象卡夜版与判断栏 ────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS object_card_night (
            service_date date        NOT NULL,
            kind         text        NOT NULL CHECK (kind IN ('account', 'market', 'line', 'stock')),
            object_key   text        NOT NULL,
            cells        jsonb       NOT NULL DEFAULT '{}'::jsonb,
            inputs       jsonb       NOT NULL DEFAULT '{}'::jsonb,
            built_at     timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (service_date, kind, object_key)
        )
        """
    )
    _comment(
        "TABLE object_card_night",
        "四张对象卡的夜版(账户 · 市场 · 线 · 票)· service_date = 这张卡服务的交易日 · 机器在收盘后出,夜链跑不跑都出 · "
        "cells 的每个值是一格读数(值 · 单位 · 数据日 · 截点 · 来源 · 缺失语义 · 是否陈旧)· 迁移 0341 · DEC-338",
    )
    _comment(
        "COLUMN object_card_night.object_key",
        "线卡 = 规范线键 · 票卡 = 6 位代码 · 账户卡与市场卡固定写 _",
    )
    _comment(
        "COLUMN object_card_night.inputs", "JSON:用到的各作业回执号与数据日 · 读方据此判哪一格陈旧"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS card_judgement (
            service_date date        NOT NULL,
            kind         text        NOT NULL CHECK (kind IN ('line', 'stock')),
            object_key   text        NOT NULL,
            fields       jsonb       NOT NULL,
            by_task      text        NOT NULL,
            written_at   timestamptz NOT NULL DEFAULT now(),
            settlement   jsonb,
            settled_at   timestamptz,
            PRIMARY KEY (service_date, kind, object_key)
        )
        """
    )
    _comment(
        "TABLE card_judgement",
        "夜里写给白天看的判断栏 · 线卡:明天怎样算强 / 怎样算坏(机器可判)· 线内角色 · 一条最强反方 · 是不是明日主攻 · "
        "票卡:线级最强票的一句论点与论点死线 · 只是给执行官的参考,不是买单 · 迁移 0341 · DEC-338",
    )
    _comment(
        "COLUMN card_judgement.settlement",
        "JSON · 夜里结算:strong_if / weak_if / dead_line 逐条对服务日当天的线 × 时刻表与成员表判 成立 / 不成立 / 判不出,"
        "带判的那一拍与读数 · 机器在服务日收盘后写 · 没结算为 NULL",
    )
    _comment(
        "COLUMN card_judgement.fields",
        "JSON · 线卡键 strong_if[] / weak_if[] / roles[] / counter / attack · 票卡键 thesis / dead_line / line_key · "
        "条件只许引读数字典里的键、比较符、数值与时刻",
    )

    # ── 6 · 机会账与四条朴素基线 ──────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS opportunity_ledger_daily (
            trade_date     date        NOT NULL,
            line_key       text        NOT NULL,
            code           text        NOT NULL,
            moment         text        NOT NULL
                           CHECK (moment IN ('first_open', 'reseal', 'tail', 'none')),
            line_rank      integer,
            role           text,
            moment_ts      timestamptz,
            moment_price   numeric,
            ret_to_close   numeric,
            ret_to_o1      numeric,
            ret_to_c1      numeric,
            ret_to_c3      numeric,
            o1_buyable     boolean,
            desk_outcome   text        NOT NULL DEFAULT 'unseen'
                           CHECK (desk_outcome IN ('bought', 'passed', 'blocked', 'unseen')),
            desk_ref       jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            entry_class    text
                           CHECK (entry_class IS NULL OR entry_class IN ({_in(_ENTRY_CLASSES)})),
            cell_missing   jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            built_at       timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, line_key, code, moment)
        )
        """
    )
    _comment(
        "TABLE opportunity_ledger_daily",
        "机会账 · 当天盘面给过什么 对 执行官做了什么 · 当天最强的线 × 线内前排 × 买得到的时刻 · "
        "全天没有可买时刻的记一行 moment=none 且不算收益 · 之后表现只经前向收益表的助手 · 未扣费是上界 · 迁移 0341 · DEC-338",
    )
    _comment(
        "COLUMN opportunity_ledger_daily.moment",
        "买得到的时刻 · first_open 线成形后这只票第一拍开着或在回封窗 / reseal 当天第一次回封 / tail 14:50 还开着 / none 全天买不到",
    )
    _comment(
        "COLUMN opportunity_ledger_daily.desk_outcome",
        "执行官那一栏四选一 · bought 当天有成交 / passed 放过账里有带读数的行 / blocked 快核或写口拒过 / unseen 以上都没有",
    )
    _comment(
        "COLUMN opportunity_ledger_daily.desk_ref", "JSON:对应的指令号 / 放过账行号 / 拒单的底线键"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS opportunity_baseline_daily (
            trade_date   date        NOT NULL,
            line_key     text        NOT NULL,
            baseline     text        NOT NULL
                         CHECK (baseline IN ('tail_two', 'tail_etf', 'leader_reseal', 'none')),
            codes        text[]      NOT NULL DEFAULT '{}',
            entry_ts     timestamptz,
            ret_to_close numeric,
            ret_to_o1    numeric,
            ret_to_c1    numeric,
            ret_to_c3    numeric,
            applicable   boolean     NOT NULL DEFAULT true,
            note         text,
            built_at     timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, line_key, baseline)
        )
        """
    )
    _comment(
        "TABLE opportunity_baseline_daily",
        "机会账并排的四条朴素基线 · tail_two 尾盘等权买线内还开着的前两只 / tail_etf 尾盘买线 ETF / "
        "leader_reseal 龙头首次回封买 / none 不做 · 迁移 0341 · DEC-338",
    )

    # ── 7 · 读数用没用账 ──────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reading_usage_ledger (
            trade_date     date        NOT NULL,
            reading_key    text        NOT NULL,
            n_support      integer     NOT NULL DEFAULT 0,
            n_against      integer     NOT NULL DEFAULT 0,
            n_mismatch     integer     NOT NULL DEFAULT 0,
            n_gap          integer     NOT NULL DEFAULT 0,
            detail         jsonb       NOT NULL DEFAULT '{}'::jsonb,
            updated_at     timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, reading_key)
        )
        """
    )
    _comment(
        "TABLE reading_usage_ledger",
        "读数用没用账 · 执行官每笔指令引了哪些读数由机器记 · n_support / n_against 作支持 / 反对被引的次数 · "
        "n_mismatch 所引与事实不符被拒的次数 · n_gap 被写成缺位的次数 · 连续若干周没人引的读数进死件候选 · 迁移 0341 · DEC-338",
    )

    # ── 8 · 恐慌腿专列 ────────────────────────────────────────────────
    op.execute(
        "ALTER TABLE battle_plan_daily ADD COLUMN IF NOT EXISTS panic_legs jsonb NOT NULL DEFAULT '[]'::jsonb"
    )
    _comment(
        "COLUMN battle_plan_daily.panic_legs",
        "恐慌腿(恐慌格那晚 · 只许三只宽基 ETF · DEC-323)· 夜里唯一的买入决定 · 原先与清单同住 items · "
        "不武装到价买入腿:09:25:40 机器叫醒执行官,执行官挂这条决策下指令 · 迁移 0341 · DEC-338",
    )

    # ── 9 · 指令账的主动性分类放宽 ────────────────────────────────────
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_initiative_kind"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_initiative_kind "
        f"CHECK (initiative_kind IS NULL OR initiative_kind IN ({_in(_INITIATIVE_NEW)}))"
    )
    _comment(
        "COLUMN desk_directives.initiative_kind",
        "指令的主动性分类 · desk_entry 执行官在底线内的买入(迁移 0341 · DEC-338)· add_intraday 盈利仓加仓 · rotation 换仓 · "
        "list / bench_sub / line_new_first / override 四个值随夜里买单退场、只留在历史行里",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE desk_directives SET initiative_kind = 'line_new_first' WHERE initiative_kind = 'desk_entry'"
    )
    op.execute(
        "ALTER TABLE desk_directives DROP CONSTRAINT IF EXISTS ck_desk_directives_initiative_kind"
    )
    op.execute(
        "ALTER TABLE desk_directives ADD CONSTRAINT ck_desk_directives_initiative_kind "
        f"CHECK (initiative_kind IS NULL OR initiative_kind IN ({_in(_INITIATIVE_OLD)}))"
    )
    op.execute("ALTER TABLE battle_plan_daily DROP COLUMN IF EXISTS panic_legs")
    for t in (
        "reading_usage_ledger",
        "opportunity_baseline_daily",
        "opportunity_ledger_daily",
        "card_judgement",
        "object_card_night",
        "desk_watch_names",
        "line_member_tick",
        "line_tick_5min",
        "market_snapshot_5min",
    ):
        op.execute(f"DROP TABLE IF EXISTS {t}")
