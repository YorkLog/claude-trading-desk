"""0296 · `large_order_flow_5m`:DEC-026 大单全天序列按 5 分钟槽落库(DEC-283 第二档 · 讨论稿 §6.6 G10 · 纯 expand · 铁律 35)

病:16:30 `fetch_large_orders_eod`(宇宙 = 持仓 ∪ 候选池)每天拉一遍 iFinD `snap_shot` 3 秒档、按 DEC-026 线
(单档成交额 ≥ 50 万元 ∨ 成交量 ≥ N 股 · `config/hot_money_thresholds.yaml`)筛出大单档,**只落汇总**
(`intraday_analysis(task_id='fetch_large_orders_eod').analysis_layer.per_stock` 全天买 / 卖 / 中性额与档数),
档序列丢掉;而 iFinD 只对**最近一个交易日**给主动买卖分类(`IfindAdapter.fetch_large_orders` 边界 ①:
历史日 buyVolume / sellVolume 全空)⇒ 当日不存,大单在一天里**什么时候**进出就永久不可得。
今晚 S0 落的盘中主动大单(`s0_readings_5min` 的 lb / ls)是 iFinD 固定分档实时累计,**不是** DEC-026 的 50 万线。

治:新表,写方 = 同一个 16:30 job,复用它已经取到的 3 秒档行按 5 分钟槽聚合(**不新增配额**)·
聚合与读口单一真相 `src/fetch/large_order_flow.py`(槽定义 · 对账式 · 整票整日替换 · 读口缺位原因)。
DEC-026 口径的判据不在本表复制:`min_amount` / `min_shares` 两列逐行记下**写入时**用的阈值,
yaml 改了阈值,新旧两段在表里自己看得见(铁律 50 ⑤ 修前修后并排)。

部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ 16:30 job 写本表失败只记在汇总行 `analysis_layer.flow_5m.error`、
汇总照写(写口 try 包住 · 不拖垮原汇总);迁移先跑而代码未上 ⇒ 空表无人写。
回补:3 秒档主动买卖分类只给最近一个交易日 ⇒ 部署当晚手跑一次 job 能补当日,更早的日子永久补不回(不是欠账)。

铁律 33:新表,无 view 依赖。

Revision ID: 0296
Revises: 0295
Create Date: 2026-10-12
"""

from __future__ import annotations

from alembic import op

revision = "0296"
down_revision = "0295"
branch_labels = None
depends_on = None

_TABLE_COMMENT = (
    "DEC-026 大单全天序列(DEC-283 第二档 G10 · 0296)· 一票一日一个 5 分钟槽一行 · 写方唯一 16:30 "
    "fetch_large_orders_eod(复用已取到的 iFinD snap_shot 3 秒档 · 不新增配额 · 整票整日替换)· "
    "大单 = 一个 L1 3 秒快照档且该档成交额 ≥ min_amount 元 ∨ 成交量 ≥ min_shares 股(DEC-026 · "
    "config/hot_money_thresholds.yaml)· 对账:每票 Σ槽 buy_amt / sell_amt / neutral_amt = 同日汇总行 per_stock 三额 · "
    "不是 S0 主动大单(iFinD 固定分档实时累计)也不是问财 dde大单净额(主力 = 特大 + 大)· 三套口径不互相校验 · "
    "聚合与读口 src/fetch/large_order_flow.py"
)

_COLUMN_COMMENTS: dict[str, str] = {
    "trade_date": "交易日(北京)",
    "code": "6 位股票代码",
    "slot_start": (
        "5 分钟槽起点 = 档时刻向下取整到 5 分钟(档时刻 = 3 秒快照时刻 = 该档成交窗口右端)· "
        "09:25 槽 = 开盘集合竞价撮合 · 15:00 槽 = 收盘集合竞价 · 无大单档的槽不落行"
    ),
    "buy_amt": "本槽 side=buy 的大单档成交额合计(单位:元)· 整档金额归该档主动买卖量取大者那一侧",
    "sell_amt": "本槽 side=sell 的大单档成交额合计(单位:元)",
    "neutral_amt": "本槽 side=neutral 的大单档成交额合计(单位:元)· 主动买卖量相等或都为 0(集合竞价撮合)",
    "buy_n": "本槽 side=buy 的大单档数(档 = 一个 3 秒快照窗口 · 不是交易所逐笔)",
    "sell_n": "本槽 side=sell 的大单档数",
    "neutral_n": "本槽 side=neutral 的大单档数",
    "buy_shares": (
        "本槽全部大单档的主动买量合计(单位:股 · 外盘累计量之差 · 精确拆分 · 不按 side 归类)"
    ),
    "sell_shares": (
        "本槽全部大单档的主动卖量合计(单位:股 · 内盘累计量之差 · 精确拆分 · 不按 side 归类)"
    ),
    "min_amount": "写入时的 DEC-026 单档成交额线(单位:元 · yaml single_order_amount)",
    "min_shares": "写入时的 DEC-026 单档成交量线(单位:股 · yaml single_order_shares)",
    "source_vendor": "供数源(DEC-230 iFinD 单一主源 · 无降级链)",
    "created_at": "本行写入时刻(整票整日替换 ⇒ = 最近一次写入)",
}


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS large_order_flow_5m (
            trade_date    date        NOT NULL,
            code          text        NOT NULL,
            slot_start    time        NOT NULL,
            buy_amt       numeric     NOT NULL DEFAULT 0,
            sell_amt      numeric     NOT NULL DEFAULT 0,
            neutral_amt   numeric     NOT NULL DEFAULT 0,
            buy_n         integer     NOT NULL DEFAULT 0,
            sell_n        integer     NOT NULL DEFAULT 0,
            neutral_n     integer     NOT NULL DEFAULT 0,
            buy_shares    bigint      NOT NULL DEFAULT 0,
            sell_shares   bigint      NOT NULL DEFAULT 0,
            min_amount    integer     NOT NULL,
            min_shares    integer     NOT NULL,
            source_vendor text        NOT NULL DEFAULT 'ifind',
            created_at    timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, code, slot_start),
            CONSTRAINT ck_large_order_flow_5m_slot CHECK (
                mod(extract(minute FROM slot_start)::int, 5) = 0
                AND extract(second FROM slot_start) = 0
            ),
            CONSTRAINT ck_large_order_flow_5m_nonneg CHECK (
                buy_amt >= 0 AND sell_amt >= 0 AND neutral_amt >= 0
                AND buy_n >= 0 AND sell_n >= 0 AND neutral_n >= 0
                AND buy_shares >= 0 AND sell_shares >= 0
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_large_order_flow_5m_code "
        "ON large_order_flow_5m (code, trade_date)"
    )
    op.execute(f"COMMENT ON TABLE large_order_flow_5m IS '{_TABLE_COMMENT}'")
    for col, cm in _COLUMN_COMMENTS.items():
        op.execute(f"COMMENT ON COLUMN large_order_flow_5m.{col} IS '{cm}'")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS large_order_flow_5m")
