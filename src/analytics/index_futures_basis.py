"""股指期货基差 · 纯函数层(零 IO · 可单测)· `pending_work#192`

## 它解决的那个具体问题

期指基差 = 期货价 − 现货指数。系统里**期货腿一直有**(`futures_daily_archive` 的
`IF0/IH0/IC0/IM0` 主力连续,383 交易日),现货腿 2026-08-18 也已回补齐
(`benchmark_quotes` 四条宽基 2,879~5,973 天)。**但主力连续算不了基差。**

🔴 **主连有换月假跳,而它长得跟真信号一模一样**(2026-08-17 实测):
`IF0` 日涨跌 vs `000300` 日涨跌差 >0.8pp 的日子有 10 个,分两类且**从主连分不开** ——
换月(2026-06-11 −2.19pp / 2025-12-15 −0.97pp…)与**真实基差剧变**
(2025-04-07 −2.97pp = 关税崩盘的真恐慌贴水)。主连没有合约标识与到期日,
而 CFFEX 换月发生在 OI 主导切换那天、不是固定日历日。
⇒ 按铁律 41.1 伪装3(先用代理指标)**不存这个代理** —— 存了之后真指标就不会有人做了。

**干净做法**:取**具体合约**(`futures_zh_daily_sina(symbol='IF2609')`),
按第三个周五算 `days_to_expiry`,才能出**年化贴水率**。

## 三条口径(照抄前先读)

1. **当月合约,不是主力合约。** 基差的行业惯例锚在**近月**(days_to_expiry 最小且 ≥0)。
   主力(OI 最大)在换月前后会跳到下季合约,那正是上面那个假跳的来源。
2. **年化用日历天不是交易日。** `年化 = basis_pct × 365 / days_to_expiry`。
   贴水的持有成本按自然日计息,这是市场惯例;换交易日口径会让年化系统性偏大约 1.45 倍。
3. **到期日 = 交割月第三个周五,遇非交易日顺延。** CFFEX 四个品种同规则。
   ⚠️ 顺延不是「往前挪」——2026-01-02 那种元旦周要往**后**找第一个交易日。

## ⚠️ `days_to_expiry = 0` 的那一天不算年化

到期日当天基差必然收敛到 ~0,而分母是 0 ⇒ 年化会炸成 inf。
该日**照常存 `basis` / `basis_pct`,`annualized_pct` 留 NULL** ——
留 NULL 不是缺数,是「这一天这个量没有定义」。
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from datetime import date as date_type
from datetime import timedelta

#: 四个股指期货品种 → 其现货指数在 `benchmark_quotes` 里的 code
#: ⚠️ code 不带交易所后缀(`benchmark_quotes` 存的是裸 6 位 · 2026-08-18 真核)
INDEX_FUTURES_SPOT: dict[str, str] = {
    "IF": "000300",  # 沪深300
    "IH": "000016",  # 上证50
    "IC": "000905",  # 中证500
    "IM": "000852",  # 中证1000
}

#: 一年按日历天年化(见模块头口径 2)
_DAYS_PER_YEAR = 365

#: 市场格读年化时,离到期 ≤ 本值(日历天)的近月换次月读 —— 表 `index_futures_basis_daily` 照存近月事实不变。
#: 分母是个位数时年化只剩噪声:IM 2026-10-14 距到期 2 天 +29.7% · 10-15 距到期 1 天 −44.0%,而基差只有 +0.16% / −0.12%;
#: 次月同两天年化约 −13% ~ −14%(现查 @2026-11-01)。
BASIS_READING_ROLL_DTE = 5


def third_friday(year: int, month: int) -> date_type:
    """交割月第三个周五(未做交易日顺延 · 顺延见 `expiry_date`)."""
    first_weekday, _ = calendar.monthrange(year, month)
    # calendar.monthrange 的 first_weekday:0=周一 … 4=周五
    first_friday_day = 1 + (4 - first_weekday) % 7
    return date_type(year, month, first_friday_day + 14)


def expiry_date(
    year: int, month: int, is_trading_day: Callable[[date_type], bool] | None = None
) -> date_type:
    """CFFEX 股指期货到期日 = 交割月第三个周五,遇非交易日**顺延**到下一个交易日.

    `is_trading_day` 为 None 时只跳周末(日历缓存不可用的降级路径 ·
    与 `futures_market._latest_closed_rank_date` 同款处理)。
    """
    d = third_friday(year, month)
    if is_trading_day is None:
        while d.isoweekday() > 5:
            d += timedelta(days=1)
        return d
    for _ in range(10):
        if is_trading_day(d):
            return d
        d += timedelta(days=1)
    return d


def contract_symbol(variety: str, year: int, month: int) -> str:
    """(IF, 2026, 9) → 'IF2609' —— 新浪/CFFEX 合约代码写法."""
    return f"{variety.upper()}{year % 100:02d}{month:02d}"


def enumerate_contracts(
    start: date_type, end: date_type, varieties: tuple[str, ...] = ("IF", "IH", "IC", "IM")
) -> list[tuple[str, int, int]]:
    """列出覆盖 [start, end] 所需的全部 (variety, year, month) 合约.

    🔴 **两端各多取一个月**:算 `start` 当天的近月合约要用到当月合约(可能已在 start 之前上市),
    而 `end` 当天的近月可能就是 end 当月 —— 少取一个月 ⇒ 区间两头各缺几天基差,
    而缺的那几天**不会报错,只会安静地少几行**。
    """
    out: list[tuple[str, int, int]] = []
    y, m = start.year, start.month
    last_y, last_m = end.year, end.month
    # 末端多一个月(end 当月合约到期后,近月已滚到下月)
    last_m += 1
    if last_m > 12:
        last_m, last_y = 1, last_y + 1
    while (y, m) <= (last_y, last_m):
        for v in varieties:
            out.append((v, y, m))
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return out


def near_month_symbol(
    variety: str, trade_date: date_type, is_trading_day: Callable[[date_type], bool] | None = None
) -> tuple[str, date_type, int]:
    """给定交易日 → (近月合约代码, 到期日, days_to_expiry).

    近月 = **到期日 ≥ 当日**的最早那个合约。到期日当天仍算它自己(days=0),
    次日才滚到下月 —— 与交易所「最后交易日仍可交易」一致。
    """
    y, m = trade_date.year, trade_date.month
    for _ in range(3):  # 最多往后找 3 个月(足够覆盖到期日在月末的情形)
        exp = expiry_date(y, m, is_trading_day)
        if exp >= trade_date:
            return contract_symbol(variety, y, m), exp, (exp - trade_date).days
        m += 1
        if m > 12:
            m, y = 1, y + 1
    raise ValueError(f"找不到 {variety} 在 {trade_date} 的近月合约(不应发生)")


def reading_contract(
    variety: str, trade_date: date_type, is_trading_day: Callable[[date_type], bool] | None = None
) -> tuple[str, date_type, int]:
    """市场格读年化用哪张合约 → (合约代码, 到期日, days_to_expiry).

    近月离到期 ≤ `BASIS_READING_ROLL_DTE` 天 ⇒ 次月,否则近月。到期日当天起近月行常常已没有(新浪 10-16 无 IM2610),
    旧读法拿前一天 −44.0% 顶了当日。
    """
    sym, exp, dte = near_month_symbol(variety, trade_date, is_trading_day)
    if dte > BASIS_READING_ROLL_DTE:
        return sym, exp, dte
    nxt, nxt_exp, _ = near_month_symbol(variety, exp + timedelta(days=1), is_trading_day)
    return nxt, nxt_exp, (nxt_exp - trade_date).days


def annualized_basis_pct(
    futures_close: float, spot_close: float, days_to_expiry: int
) -> tuple[float, float, float | None]:
    """→ (basis, basis_pct, annualized_pct).

    - `basis` = 期货 − 现货(**负 = 贴水**,A 股常态)
    - `basis_pct` = basis / 现货 × 100
    - `annualized_pct` = basis_pct × 365 / days_to_expiry
      · 🔴 `days_to_expiry == 0` ⇒ 返 **None**(见模块头:那天这个量没有定义,不是缺数)
    """
    if spot_close <= 0:
        raise ValueError(f"现货收盘必须为正 · got {spot_close}")
    basis = futures_close - spot_close
    basis_pct = basis / spot_close * 100.0
    if days_to_expiry <= 0:
        return basis, basis_pct, None
    return basis, basis_pct, basis_pct * _DAYS_PER_YEAR / days_to_expiry


__all__ = [
    "BASIS_READING_ROLL_DTE",
    "INDEX_FUTURES_SPOT",
    "annualized_basis_pct",
    "contract_symbol",
    "enumerate_contracts",
    "expiry_date",
    "near_month_symbol",
    "reading_contract",
    "third_friday",
]
