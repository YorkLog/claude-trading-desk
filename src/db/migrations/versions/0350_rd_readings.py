"""0350 · expand：读数侧五张新表(派工单 E1 · DEC-341 · 2026-11-26)

## 为什么

整体修复派工单 E1(读数侧 · W0-SPEC §2 K9 的读数侧 + K6 的路径基率)要落表的东西,全部是**读数与背景**(不设闸 · 不进叫醒条件):

| 表 | 装什么 | 规则键 |
|---|---|---|
| `market_dims_daily` | 市场十维读数(一天多行 · 一读数一行)：今天的值 · 在自己近 20 日 / 近 120 日分布里的分位 · 两窗差 · 口径(收盘后才有 / T+1 / 盘中代理 / 已有读数收进来) | `state.two_layer` |
| `path_base_rate_daily` | 路径基率(每晚滚动)：指数按「怎么开 × 量能 × 情绪 × 昨天的形状」分组的冲高回落概率 · 收盘低于开盘 · 回吐分位 · 日内高低点时段 · 尾盘走强;个股侧首板次日 / 突破后回踩(复用 `query_form_base_rate` 底层)| `playbook.path_plan` |
| `external_link_daily` | 外盘映射底图：外盘序列(美股指数 / 美股行业与商品 ETF / 国内商品期货 / 港股)与 A 股行业板块日收益近 20 日 / 120 日的相关与弹性 | `sentinel.catalyst_disposal`(原料)|
| `reg_line_evidence` | 控线证据单(一票一日一版 · 收盘版 + 14：35 尾盘版)：每条监管线的当前值 · 线 · 今天 / 明天的上限价 · 窗口日历 · 五条指纹 · 谁在里面 · 口径标记(已对准 / 近似)| `book.event` |
| `reg_line_backdrop` | 控线历史回看(2023-04-10 起贴线 ≥3 天而没越线的票之后 1 / 5 / 10 日走势分布 · 越线比例 · 只作背景)| `book.event` · `reading.base_rate_background_only` |

## expand-only(铁律 35)

只建新表 · 不碰任何现有表与视图。downgrade = 删这五张表。

## 部署

迁移 → 重启调度器(新作业 `market_dims` · `path_base_rate` · `external_map` · `reg_line_close` · `reg_line_tail` · `reg_line_backdrop`)。
主会话并入时把 `down_revision` 改接集成分支的链头(工作树里接 `0346`)。

Revision ID: 0350
Revises: 0346
Create Date: 2026-11-26
"""

from __future__ import annotations

from alembic import op

revision = "0350"
down_revision = "0346"
branch_labels = None
depends_on = None

_MISSING = "('not_collected','not_applicable','no_event','unknown')"


def _comments(table: str, cols: dict[str, str]) -> None:
    for col, txt in cols.items():
        op.execute(f"COMMENT ON COLUMN {table}.{col} IS '{txt}'")


def upgrade() -> None:
    # ── ① 市场十维读数 ──
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS market_dims_daily (
            trade_date date NOT NULL,
            reading_key text NOT NULL,
            dim smallint NOT NULL CHECK (dim BETWEEN 1 AND 10),
            label text NOT NULL,
            value numeric(20,6),
            value_text text,
            unit text NOT NULL,
            basis text NOT NULL CHECK (basis IN ('eod','t1','intraday_proxy','existing')),
            q20 numeric(6,4),
            q120 numeric(6,4),
            q_gap numeric(7,4),
            n20 integer,
            n120 integer,
            med20 numeric(20,6),
            med120 numeric(20,6),
            missing text CHECK (missing IS NULL OR missing IN {_MISSING}),
            source text NOT NULL,
            note text,
            built_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, reading_key),
            CHECK (missing IS NULL OR value IS NULL)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE market_dims_daily IS "
        "'市场十维读数(派工单 E1 · DEC-341 · 规则 state.two_layer)· 一天多行 · 一读数一行 · 只印读数不出结论词 · "
        "写方 src/fetch/market_dims.py 作业 market_dims(交易日 22：10)· 读方 证据包「十维市场读数」页 · market_dims.latest'"
    )
    _comments(
        "market_dims_daily",
        {
            "trade_date": "数据日(读数说的是哪个交易日收盘后的事)",
            "reading_key": "读数键(market_dims.READINGS 的 key · 英文小写下划线)",
            "dim": "第几维(1 指数趋势与位置 · 2 流动性 · 3 短线情绪 · 4 风格 · 5 资金主体 · 6 波动与避险 · 7 主线结构 · 8 跷跷板 · 9 外部与日历 · 10 日内结构)",
            "label": "人话名",
            "value": "今天的值(单位见 unit · 缺 ⇒ NULL 且 missing 非空 · NULL 不是 0)",
            "value_text": "文字类读数(情绪五相 · 主线名等 · 不算分位)",
            "unit": "单位(handoff_registry.UNIT_DOMAIN 词表)",
            "basis": "口径：eod 当日收盘后才有(次日读 = 昨收口径)· t1 交易所 T+1 才公布(截至数据日只有前一日)· intraday_proxy 盘中数据聚合的代理读数 · existing 已有读数收进来(不重算)",
            "q20": "今天的值在自己近 20 个交易日(含今天)分布里的分位 0~1(中位秩)",
            "q120": "今天的值在自己近 120 个交易日(含今天)分布里的分位 0~1",
            "q_gap": "两窗差 = q20 − q120(分位点 · 正 = 短窗里相对更高)",
            "n20": "短窗里有值的天数(样本数照印)",
            "n120": "长窗里有值的天数",
            "med20": "近 20 日中位",
            "med120": "近 120 日中位",
            "missing": "缺失语义五值去掉 true_zero(not_collected 没采到 · not_applicable 不适用 · no_event 没发生 · unknown 判不出)",
            "source": "出处(表.列 或 fn：模块.函数)",
            "note": "说明(缺什么 · 口径一句)",
            "built_at": "落库时刻",
        },
    )
    # ── ② 路径基率 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS path_base_rate_daily (
            calc_date date NOT NULL,
            subject text NOT NULL,
            group_key text NOT NULL,
            open_bucket text,
            vol_bucket text,
            mood_bucket text,
            prev_shape text,
            level smallint NOT NULL,
            n integer NOT NULL,
            stats jsonb NOT NULL,
            window_from date,
            window_to date,
            source text NOT NULL,
            built_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (calc_date, subject, group_key)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE path_base_rate_daily IS "
        "'路径基率(派工单 E1 · DEC-341 · 规则 playbook.path_plan)· 每晚滚动 · 截到 calc_date 为止(不偷看未来)· 只作背景 · "
        "写方 src/fetch/path_base_rate.py 作业 path_base_rate(交易日 21：25)· 读方 证据包「路径基率」页 · path_base_rate.for_open'"
    )
    _comments(
        "path_base_rate_daily",
        {
            "calc_date": "算到哪天为止(样本日 ≤ calc_date · 给 calc_date 的下一个交易日用)",
            "subject": "对象：index:<指数码>(指数路径)· stock：first_board_next(首板次日)· stock：breakout_pullback(突破后回踩)",
            "group_key": "分组键(open=…|vol=…|mood=…|shape=… · 并档后的维写 *)",
            "open_bucket": "怎么开：gap_up_big 高开超 1 个百分点 · gap_up 高开 0.3~1 个百分点 · flat 平开 · gap_down 低开 0.3~1 个百分点 · gap_down_big 低开超 1 个百分点(NULL = 不分)",
            "vol_bucket": "量能(前一日成交额 ÷ 再前 20 日均)：high 放量 · mid 平量 · low 缩量(NULL = 已并档)",
            "mood_bucket": "情绪(前一日情绪五相 sentiment_phase_daily.phase · NULL = 已并档)",
            "prev_shape": "昨天的形状(前一日 收盘较开盘 与 较前收)：up_big · up · down · down_big(NULL = 已并档)",
            "level": "并档层级(0 四维全分 · 1 并掉形状 · 2 再并情绪 · 3 再并量能 · 只剩怎么开)· 样本不够自动往上并",
            "n": "样本天数(独立单位 = 交易日)",
            "stats": "分布 jsonb：fade_p 冲高回落概率 · close_below_open_p · giveback_p25/p50/p75(收盘较最高回吐 · 百分数)· o2c_p50 · 分钟线代理那几格(high_slot/low_slot 时段分布 · tail_strong_p 尾盘走强 · n_minute · proxy)· 近 20 / 120 日无条件频率",
            "window_from": "样本起",
            "window_to": "样本止(= calc_date)",
            "source": "出处",
            "built_at": "落库时刻",
        },
    )
    # ── ③ 外盘映射底图 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS external_link_daily (
            calc_date date NOT NULL,
            ext_key text NOT NULL,
            board_code text NOT NULL,
            ext_name text NOT NULL,
            ext_kind text NOT NULL CHECK (ext_kind IN ('us_index','us_etf','cn_future','hk_index')),
            align text NOT NULL CHECK (align IN ('overnight','same_day')),
            board_name text,
            corr20 numeric(6,4),
            beta20 numeric(10,4),
            n20 integer NOT NULL,
            corr120 numeric(6,4),
            beta120 numeric(10,4),
            n120 integer NOT NULL,
            gap_corr20 numeric(6,4),
            gap_beta20 numeric(10,4),
            gap_corr120 numeric(6,4),
            gap_beta120 numeric(10,4),
            built_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (calc_date, ext_key, board_code)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE external_link_daily IS "
        "'外盘映射底图(派工单 E1 · DEC-341 · 规则 sentinel.catalyst_disposal 的原料)· 外盘序列 × A 股行业板块 日收益联动 · 截到 calc_date 为止 · "
        "写方 src/fetch/external_map.py 作业 external_map(交易日 21：30)· 读方 external_map.overnight_lines / rows(主会话接进哨兵预核包)'"
    )
    _comments(
        "external_link_daily",
        {
            "calc_date": "算到哪个 A 股交易日为止",
            "ext_key": "外盘序列键(us：SOXX · bq:^IXIC · fut：au0 · bq：HSI …)",
            "board_code": "A 股板块码(同花顺行业 881xxx.TI)",
            "ext_name": "外盘序列人话名",
            "ext_kind": "us_index 美股指数 · us_etf 美股行业 / 商品 ETF · cn_future 国内商品期货主连 · hk_index 港股指数",
            "align": "对齐：overnight = 美国交易日 t 的收益 对 A 股 t 之后第一个交易日(隔夜美股对次日 A 股)· same_day = 同一交易日",
            "board_name": "板块名",
            "corr20": "近 20 个配对日的皮尔逊相关",
            "beta20": "近 20 个配对日的弹性(板块收益对外盘收益的回归斜率)",
            "n20": "短窗配对样本数",
            "corr120": "近 120 个配对日相关(样本不够照印 n)",
            "beta120": "近 120 个配对日弹性",
            "n120": "长窗配对样本数",
            "gap_corr20": "近 20 个配对日：外盘收益 对 板块超额开盘缺口(开盘 ÷ 前收 − 1 再减去当天全部行业板块开盘缺口的中位数)的相关(外盘先落在开盘价上 · 与日收益并排)",
            "gap_beta20": "近 20 个配对日：板块超额开盘缺口对外盘收益的弹性",
            "gap_corr120": "近 120 个配对日超额开盘缺口相关",
            "gap_beta120": "近 120 个配对日超额开盘缺口弹性",
            "built_at": "落库时刻",
        },
    )
    # ── ④ 控线证据单 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reg_line_evidence (
            trade_date date NOT NULL,
            code text NOT NULL,
            edition text NOT NULL CHECK (edition IN ('close','tail')),
            name text,
            board text NOT NULL,
            index_code text,
            alignment text NOT NULL CHECK (alignment IN ('aligned','approx')),
            max_ratio numeric(8,4),
            near_lines text[] NOT NULL DEFAULT '{}',
            lines jsonb NOT NULL,
            fingerprints jsonb NOT NULL,
            who jsonb NOT NULL,
            price numeric(12,4),
            as_of timestamptz NOT NULL,
            built_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, code, edition)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE reg_line_evidence IS "
        "'控线证据单(派工单 E1 · DEC-341 · 规则 book.event · 读法 playbook-21-line-control)· 一票一日一版 · 不设闸 · "
        "写方 src/fetch/reg_line.py 作业 reg_line_close(交易日 21：35)· reg_line_tail(14：35)· 读方 票卡「控线证据」格 · reg_line.wake_candidates(只交名单)'"
    )
    _comments(
        "reg_line_evidence",
        {
            "trade_date": "交易日",
            "code": "6 位代码",
            "edition": "close 收盘版(收盘价 · 指数收盘)· tail 14：35 尾盘版(此刻价 · 指数按昨收走平近似)",
            "name": "名称",
            "board": "板：sz_main 深市主板 · gem 创业板 · sh_main 沪市主板 · star 科创板",
            "index_code": "偏离值对应的分类指数(深市主板 399107 · 创业板 399102 · 沪市两板待核 ⇒ 近似)",
            "alignment": "口径标记：aligned 已对准(拿交易所公布值复算误差 ≤0.1 个百分点)· approx 近似(不作买入依据 · 不进叫醒名单)",
            "max_ratio": "各条线「当前值 ÷ 线」的最大值(0~1+)",
            "near_lines": "当前值 ÷ 线 ≥ 0.85(次数类 = 差 1 次)的线键",
            "lines": "每条线:{key, line, cur, ratio, cap_today, cap_tomorrow, limit_up, blocked_by_limit, calendar:[{day, rolls_out, rolls_out_ret, room_pct}]} · 百分数一律写成数(5 = 5 个百分点)",
            "fingerprints": "五条指纹：stick 贴线天数与极差 · yield_on_index_down 指数跌它就让 · release_use 腾出多少用掉多少 · touch_reject 盘中摸线收盘压回 · lines_managed 同时管几条线;被涨停板挡住的天单独标",
            "who": "谁在里面：贴线那几天的换手率 · 龙虎榜席位是否同一批 · 筹码集中度(取不到写缺什么)",
            "price": "算这一版用的价(收盘价 / 14：35 此刻价)",
            "as_of": "截点",
            "built_at": "落库时刻",
        },
    )
    # ── ⑤ 控线历史回看 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS reg_line_backdrop (
            calc_date date NOT NULL,
            board text NOT NULL,
            n integer NOT NULL,
            n_days integer NOT NULL,
            stats jsonb NOT NULL,
            window_from date NOT NULL,
            built_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (calc_date, board)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE reg_line_backdrop IS "
        "'控线历史回看(派工单 E1 · DEC-341 · 只作背景 · 群体基率不单独构成买或不买的理由 · DEC-316)· "
        "2023-04-10 规则生效以来贴线 ≥3 天而没越线的票,之后 1 / 5 / 10 日走势分布与越线比例 · 写方 src/fetch/reg_line.py 作业 reg_line_backdrop(周六 10：30)'"
    )
    _comments(
        "reg_line_backdrop",
        {
            "calc_date": "算到哪天",
            "board": "板(sz_main / gem / all)",
            "n": "样本数(一票一个贴线段 · 段首日起算)",
            "n_days": "独立交易日数(同一天多只票按交易日聚类)",
            "stats": "分布：fwd1 / fwd5 / fwd10 的 p25 / p50 / p75 / 胜率 · cross_rate 越线比例 · 假设三行",
            "window_from": "样本起(2023-04-10)",
            "built_at": "落库时刻",
        },
    )


def downgrade() -> None:
    for t in (
        "reg_line_backdrop",
        "reg_line_evidence",
        "external_link_daily",
        "path_base_rate_daily",
        "market_dims_daily",
    ):
        op.execute(f"DROP TABLE IF EXISTS {t}")
