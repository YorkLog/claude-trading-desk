"""行情取数的统一行类型(`ifind_adapter` 的返回 schema)

🔴 DEC-230(2026-09-17):iFinD 单一主源 ⇒ 原「三源适配器 Protocol + fallback 中间件」
(AKShare / Tushare / BaoStock / mootdx 四个适配器 + `fallback._CHAINS` 链序 + `source_state` 状态位)
整体删除。本文件只留 `ifind_adapter` 与下游读方共用的 TypedDict。

失败契约(沿用):取数失败必抛 `DataSourceError` 子类,**禁返回 None 或空 list 伪装成功**;
停牌 / 新股上市前 / 源明确返回空 ⇒ `[]` 是合法「有效空」。

字段规范(所有时间字段统一 ISO 字符串):
- 日期:`date` → ISO 格式 'YYYY-MM-DD'
- 日期时间:`datetime` → ISO 格式 'YYYY-MM-DD HH:MM:SS'
- 代码:`code` → 6 位裸码 '000001'(code_normalize 规范化后)
- 金额:元(不是万元 / 亿元)
- 成交量:股数(不是手数)
- 百分比:float 0-100(不是 0-1 · 如涨跌幅 2.5 表示 2.5%)
"""

from __future__ import annotations

from typing import NotRequired, TypedDict


class DailyQuoteRow(TypedDict):
    """日线行情单行"""

    date: str  # 'YYYY-MM-DD'
    code: str  # 6 位裸码
    open: float
    high: float
    low: float
    close: float
    volume: int  # 股数
    amount: float  # 成交额(元)
    prev_close: NotRequired[float]
    turnover: NotRequired[float]  # 换手率 %
    pct_change: NotRequired[float]  # 涨跌幅 %
    is_st: NotRequired[bool]
    pe_ttm: NotRequired[float]
    pb_mrq: NotRequired[float]


class IntradayRow(TypedDict):
    """分钟行情单行(iFinD `ths_ds` · 历史回补单次 240 交易日 / 3 秒)"""

    datetime: str  # 'YYYY-MM-DD HH:MM:SS'
    code: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    amount: float
    #: 供数源(`ifind` / 烧穿日应急 `tx_tick_emergency` 等 · 2026-11-06 审计 B4:落库照它写,不在写方写死)
    source: NotRequired[str]


class LargeOrderRow(TypedDict):
    """大单成交单行(DEC-026 阈值后)· 一行 = 一个 **L1 3 秒快照档**,不是交易所逐笔

    A 股 L1 行情本身就是交易所每 3 秒一次的快照;iFinD `snap_shot` 累计量差分与通达信「分笔」
    是**同一档**(2026-09-10 逐分钟对账一致 · 详 `IfindAdapter.fetch_large_orders`)⇒
    DEC-026 的「单笔」落地就是这一档。`buy_shares` / `sell_shares` 是该档主动买 / 主动卖的精确拆分
    (只有最近一个交易日给得出 · 更早的日子无主动买卖分类)。
    """

    datetime: str
    code: str
    price: float  # 档内成交额 ÷ 成交量(档内均价)
    shares: int  # 股数
    amount: float  # 元
    side: str  # 'buy' / 'sell' / 'neutral'
    buy_shares: NotRequired[int]  # 该档主动买股数(外盘累计量之差)
    sell_shares: NotRequired[int]  # 该档主动卖股数(内盘累计量之差)
    source: NotRequired[
        str
    ]  # 供数源 `ifind` / `tx_tick_emergency`(2026-11-06 审计 B3:汇总行与 5 分钟表照它写)


class CapitalFlowRow(TypedDict):
    """个股资金流**聚合快照**(盘中实时 · 单位:元)

    ## 为什么不复用 `LargeOrderRow`(2026-09-08 · PLAN B4-1)

    `LargeOrderRow` 是**逐档**行;而盘中取得到当日大单口径的源(iFinD 问财)给的是**当日累计聚合值**。
    把聚合值伪装成一条「合成 tick」塞进 `LargeOrderRow` 会同时踩两个坑:① 5 分钟窗口在合成 tick 上
    算不出来;② 下游再也分不清哪些行是真逐档、哪些是合成的 —— 那是**制造**一次口径分裂。

    ## 口径(2026-09-08 真调对账 · 三个恒等式)

    - `main_net` = 问财 `dde大单净额` = **特大单 + 大单**
      ⇒ 与 `p02026.f007`(日频底座)**逐位一致**(09-05 XXXXXX:N 万),
        也与 PG `ifind_individual_capital_flow_daily.main_net_inflow` 同口径。
    - `super_large_net` = 问财 `特大单净额` = `p02026.f013` **逐位一致**
    - 恒等式:`main_net + medium_net + small_net = 0`(三票实测误差 ≤0.005 亿)
      —— 三档是**按金额分档**且互斥,`main_net` 已含 `super_large_net`。
    - ⚠️ `main_buy` / `main_sell` 属**另一套口径**(同花顺 DDE 主力):
      实测 `main_buy − main_sell ≈ 问财「主力资金流向」`,而那个数与 `main_net`
      **符号可以相反**(XXXXXX 09-08 收:主力 N 亿 vs dde大单 N 亿)。
      ⇒ 两者不许相加、不许互相校验;谁用哪个必须写清楚。

    ⚠️ **问法陷阱**:带「排名」的问法**只返单侧**(净流入为正的 2,808 只)—— 净流出的票会静默取不到,
    而净流出正是 `distribute` 派发段最需要的那一半;`主力净流入` 不是合法指标名(返 -4001),合法名是 `主力资金流向`。
    """

    code: str
    name: str
    ts: str  # 快照时刻 ISO(取数时刻,不是交易所时刻)
    trade_date: str  # 源自报的数据日 YYYYMMDD —— 与请求日不一致时必须被看见
    main_net: float | None  # 主力净额(特大+大)· 元
    super_large_net: float | None  # 特大单净额 · 元
    medium_net: float | None  # 中单净额 · 元
    small_net: float | None  # 小单净额 · 元
    main_buy: float | None
    main_sell: float | None


class StockBasicRow(TypedDict):
    """全市场股票基本信息"""

    code: str
    name: str
    market: str  # 'SH' / 'SZ' / 'BJ'
    list_date: NotRequired[str]  # IPO 日期 YYYY-MM-DD
    delist_date: NotRequired[str]  # 退市日期
    is_active: bool  # 当前是否在市


__all__ = [
    "CapitalFlowRow",
    "DailyQuoteRow",
    "IntradayRow",
    "LargeOrderRow",
    "StockBasicRow",
]
