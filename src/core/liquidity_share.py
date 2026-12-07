"""流动性读数 · 拟买金额 ÷ 近 20 日日均成交额(纯函数 + 一个只读取数 · 单一真相 · AUDIT-2026-10-29 B8 · 2026-10-29 用户拍板(略)).

## 是什么

`liquidity_share = 拟买金额(元)÷ 近 20 个**已收盘**交易日的日均成交额(元 · `daily_quotes.amount` 均值)`。
占比越高 ⇒ 一笔吃下去的冲击成本越大、越难按指令价一次成交、出的时候也越难出。

## 口径与 DEC-296「钱只印缺口不拦」同一套

- **只印不拦**:快核不因它拒单、不改股数(股数永远由以损定仓机器算 · DEC-289 P9);印在作战台指令卡(快核回执那一行)
  与扳机执行卡(现金行下一行)上,下不下、拆不拆单是用户的事。
- **算不出就不说话**:日线不足 / 取不到 / 拟买额算不出 ⇒ None,不编一个数,也不假装核过了。
- 当日盘中那一根不算(成交额还没走完 ⇒ 会把均值拉低、占比虚高),只取今天之前的 20 根。

⚠️ 单独成文件(同 `cash_gap.py` 的理由):合入主线到进程重启之间是「新旧混跑」窗(铁律 40.1 · `#934`),新文件在旧进程里
一定从盘上新读,快核与执行卡两边都能安全引用。
登记 `constant_registry:liquidity.ADV_WINDOW_DAYS`(判据五件 · 铁律 50)。
"""

from __future__ import annotations

from datetime import date
from typing import Any

#: 日均成交额的回看根数(已收盘交易日)
ADV_WINDOW_DAYS = 20
#: 少于这么多根就不算(新股 / 停牌复牌 · 均值没有代表性)
ADV_MIN_DAYS = 5

_SQL_ADV = """
SELECT avg(amount)::float8 AS adv, count(*) AS n FROM (
  SELECT amount FROM daily_quotes
  WHERE code = %(code)s AND trade_date < %(before)s AND amount > 0
  ORDER BY trade_date DESC LIMIT %(lim)s
) t
"""


def liquidity_share(amount: float | None, adv: float | None) -> float | None:
    # rule:reading.liquidity_share
    """拟买金额 ÷ 日均成交额;任一算不出 / 非正 ⇒ None."""
    if amount is None or adv is None or adv <= 0 or amount <= 0:
        return None
    return amount / adv


def read_adv(conn: Any, code: str, before: date) -> tuple[float | None, int]:
    """近 `ADV_WINDOW_DAYS` 个已收盘交易日日均成交额(元)+ 实际根数 · 不足 `ADV_MIN_DAYS` ⇒ (None, n)."""
    with conn.cursor() as cur:
        cur.execute(_SQL_ADV, {"code": code, "before": before, "lim": ADV_WINDOW_DAYS})
        row = cur.fetchone()
    if row is None:
        return None, 0
    adv, n = (row["adv"], row["n"]) if isinstance(row, dict) else (row[0], row[1])
    n = int(n or 0)
    if n < ADV_MIN_DAYS or adv is None:
        return None, n
    return float(adv), n


def render_liquidity_line(amount: float | None, adv: float | None, n_days: int) -> str | None:
    """卡面一行 · 算不出 ⇒ None."""
    share = liquidity_share(amount, adv)
    if share is None or amount is None or adv is None:
        return None
    return (
        f"💧 流动性读数:拟买 {amount:,.0f} 元 = 近 {n_days} 日日均成交额 {adv / 1e8:.2f} 亿的 **{share:.2%}**"
        "(只印不拦 · 占比越高冲击成本越大、越难一笔成交 · 拆不拆单由执行官定)"
    )


__all__ = [
    "ADV_MIN_DAYS",
    "ADV_WINDOW_DAYS",
    "liquidity_share",
    "read_adv",
    "render_liquidity_line",
]
