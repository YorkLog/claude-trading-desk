"""0254 · expand:表 `market_mainline_daily` —— 由资金定义的「今天钱在哪」(DEC-233 · 2026-09-19 用户拍板)

## 为什么

2026-09-18 决策逻辑深度反思(plan `pure-weaving-hellman`)现查:候选面三项的入口都是「点火」(首板 / N 板 / 炸板 /
放量突破),而主线准入是产业逻辑闸(ICR R6 表)⇒ 系统只在自己定义的产业链方向里等首板,再用「热 = 派发」
的读数把首板否掉。`opportunity_audit` 09-16 ~ 09-18 三天:近 10 日涨幅 top20 命中 0 ~ 1 只、`radar_blind`
75% ~ 95%、随机基线 20% ~ 31% —— 仪器原话(略)。

本表是「市场主线层」的机械备料面:按同花顺涨停原因 + 概念成员把**当日真涨停池**聚成簇,逐簇给
涨停家数 / 连板高度 / 龙头辨识度 / 主线第几天 / 炸板率 / 昨停溢价 / 情绪周期读数 / 与研究主线的重叠,
每日 16:20 与 20:02 各跑一次(幂等 · 按 trade_date 整日重写)。**只摆读数不给结论**:哪条是主线、龙头是谁、
先手位在哪,归研判场「市场主线席」与裁决庭段 B 判;三道动作闸(红旗 hard / D0 / T≤10)一条不动。

## 改什么(expand · 铁律 35 · 只建表 · 不动任何旧表 / view)

写方 = `src/fetch/market_mainline_daily.py`(0-LLM);读方 = 证据包「市场主线页」(`evidence_pack_render`)·
`opportunity_audit` 视野池 · `query_intraday(task_id='market_mainline_daily')` 摘要行。

## 部署顺序

① `alembic upgrade head` → ② `pm2 restart china-invest-scheduler`(新 job 注册)。① 未做时 job 报 UndefinedTable 不静默。
"""

from __future__ import annotations

from alembic import op

revision = "0254"
down_revision = "0253"
branch_labels = None
depends_on = None

_DDL = """
CREATE TABLE market_mainline_daily (
    id                  bigserial PRIMARY KEY,
    trade_date          date        NOT NULL,
    rank                integer     NOT NULL,
    cluster_key         text        NOT NULL,
    cluster_name        text        NOT NULL,
    labels              jsonb       NOT NULL DEFAULT '[]'::jsonb,
    n_up                integer     NOT NULL,
    n_blowup            integer     NOT NULL DEFAULT 0,
    blowup_rate         numeric,
    max_board           integer,
    leader_code         text,
    leader_name         text,
    leader_boards       integer,
    leader_first_time   text,
    leader_open_times   integer,
    leader_fd_yi        numeric,
    leader_float_mv_yi  numeric,
    streak_days         integer     NOT NULL DEFAULT 1,
    days_in_window      integer     NOT NULL DEFAULT 1,
    peak_up_in_window   integer,
    premium_yesterday   numeric,
    amount_yi           numeric,
    float_mv_median_yi  numeric,
    phase_reading       text        NOT NULL,
    phase_basis         text,
    research_overlap    jsonb       NOT NULL DEFAULT '[]'::jsonb,
    hit_codes           jsonb       NOT NULL DEFAULT '[]'::jsonb,
    first_boards        jsonb       NOT NULL DEFAULT '[]'::jsonb,
    second_boards       jsonb       NOT NULL DEFAULT '[]'::jsonb,
    high_boards         jsonb       NOT NULL DEFAULT '[]'::jsonb,
    blowup_codes        jsonb       NOT NULL DEFAULT '[]'::jsonb,
    n_members           integer,
    specificity         numeric,
    lead_score          numeric,
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (trade_date, cluster_key),
    CHECK (phase_reading IN ('launch', 'ferment', 'climax', 'diverge', 'ebb', 'unknown'))
)
"""

_IDX = "CREATE INDEX ix_market_mainline_daily_date_rank ON market_mainline_daily (trade_date, rank)"

_COMMENTS = (
    "COMMENT ON TABLE market_mainline_daily IS "
    "'DEC-233 市场主线日表:当日真涨停池按同花顺涨停原因 + 概念成员聚簇 · 逐簇涨停家数 / 连板高度 / 龙头辨识度 / "
    "主线第几天 / 炸板率 / 昨停溢价 / 情绪周期读数 / 研究主线重叠 · 写方 src/fetch/market_mainline_daily.py 16:20 + 20:02 · "
    "读方 证据包市场主线页 / opportunity_audit 视野池 / query_intraday 摘要 · 只摆读数不给结论 · 三道动作闸不动'",
    "COMMENT ON COLUMN market_mainline_daily.cluster_key IS "
    "'同花顺概念码(886xxx.TI)或 reason:<涨停原因词>(概念面找不到的题材词簇)'",
    "COMMENT ON COLUMN market_mainline_daily.phase_reading IS "
    "'簇级情绪周期读数(launch 启动 / ferment 发酵 / climax 高潮 / diverge 分歧 / ebb 退潮 / unknown)· "
    "显示标签不是闸 · 判据纯函数 market_mainline_daily.phase_reading · 依据印在 phase_basis'",
    "COMMENT ON COLUMN market_mainline_daily.premium_yesterday IS "
    "'昨日簇内涨停票今日涨跌幅均值(%)· 昨停溢价 · NULL = 昨日簇内无涨停或今日行情缺'",
    "COMMENT ON COLUMN market_mainline_daily.streak_days IS "
    "'截至 trade_date 连续多少个交易日簇内真涨停 ≥ MIN_CLUSTER_UP(主线第几天)'",
    "COMMENT ON COLUMN market_mainline_daily.research_overlap IS "
    "'与研究主线(active_directions 三条边成员)重叠 ≥2 只的 direction_key 列表 · 空 = 研究面之外的钱'",
)


def upgrade() -> None:
    op.execute(_DDL)
    op.execute(_IDX)
    for c in _COMMENTS:
        op.execute(c)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS market_mainline_daily")
