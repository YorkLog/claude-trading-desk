"""节前持股 · 长假跳空基率读数(DEC-257 读数 · 2026-09-29用户拍板(略))· 0-LLM · 只读

## 为什么要印

庭 09-28 把「长假裸持 7 天 ⇒ 止损按跳空计」写进 002487 的最强反方 —— 这句话没有读数撑着。
回测(`docs/audits/evidence/2026-09-28-first-trading-day-council-strictness/bt_holiday.py` · DEC-256 §4):
点火票过长假的开盘跳空**不比普通隔夜更危险**。印出来是让庭把「长假风险」当读数用,而不是当直觉用。

## 什么时候印

证据包日 t 的夜里服务交易日 S1(> t 的首个交易日);再往后两个交易日 S2 / S3。
S1→S2 或 S2→S3 的自然日间隔 ≥ `LONG_HOLIDAY_MIN_DAYS` ⇒ 本夜是长假前两夜之一 ⇒ 印。平常夜不印(不占篇幅)。

🔴 只摆读数:不改仓位、不改止损、不进任何闸。休市期间止损执行不了这一事实不变,读数只回答
「跳空是否比普通隔夜更危险」。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row

#: 相邻两个交易日之间自然日间隔 ≥ 此 = 长假(春节 / 国庆 / 五一;中秋等 3~4 天单列 · 与 bt_holiday.py 同定义)
LONG_HOLIDAY_MIN_DAYS = 5
#: 读数(人群 / 窗口 / n 写明 · 数字随 bt_holiday.py 重跑更新)
BASE_RATE_LINES: tuple[str, ...] = (
    "- 基率(主板 · 近 10 个交易日内有首板的**点火票** · 前一交易日收盘 → 节后首日 · 2024-01~2026-09 · "
    "11 个 ≥5 天长假 · n=4,819):开盘跳空均值 **+2.22%** / 中位 +0.99% · P(跳空 ≤ −7%) **1.0%**"
    "(普通隔夜 1.2% · n=203,651)· 首日盘中最低 ≤ −7% 5.4%(普通隔夜 9.8%)· 首日收盘均值 +2.44%",
    "- 剔除 2024-10-08 政策跳空后,10 个长假里 8 个的跳空均值仍为正",
    "- 口径:点火票人群的基率,不是本票预测;读数只回答「长假跳空是否比普通隔夜更危险」,"
    "不改仓位 / 止损 / 任何闸(出处 `docs/audits/evidence/2026-09-28-first-trading-day-council-strictness/bt_holiday.py`)",
)

_SQL_NEXT_THREE = """
SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date > %(d)s ORDER BY trade_date LIMIT 3
"""


def holiday_gap_lines(conn: Any, t: date_type) -> list[str]:
    """长假前两夜印一块基率;平常夜返空列表。日历读不到 ⇒ 返空(读数缺位不阻断出包)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_NEXT_THREE, {"d": t})
        days = [
            r["trade_date"] for r in cur.fetchall() if isinstance(r.get("trade_date"), date_type)
        ]
    if len(days) < 2:
        return []
    gaps = [(days[i], days[i + 1], (days[i + 1] - days[i]).days) for i in range(len(days) - 1)]
    hit = next(((a, b, g) for a, b, g in gaps if g >= LONG_HOLIDAY_MIN_DAYS), None)
    if hit is None:
        return []
    a, b, g = hit
    s1 = days[0]
    when = (
        f"本夜服务 {s1.isoformat()} = 长假前最后一个交易日:当天买入最早 {b.isoformat()} 才能卖"
        f"(与下一交易日相隔 {g} 个自然日)"
        if a == s1
        else f"本夜服务 {s1.isoformat()};{a.isoformat()} 收盘后休市到 {b.isoformat()}(相隔 {g} 个自然日)· "
        f"{s1.isoformat()} 买入可在 {a.isoformat()} 卖,{a.isoformat()} 收盘仍持有即过长假"
    )
    from src.core.veto_class import BASE_RATE_BACKGROUND_TAG

    # rule:reading.base_rate_background_only(群体基率段首标背景 · DEC-316)
    return [
        f"## 节前持股 · 长假跳空基率 {BASE_RATE_BACKGROUND_TAG}(DEC-257 读数 · 只摆读数)",
        f"- {when}",
        *BASE_RATE_LINES,
        "",
    ]
