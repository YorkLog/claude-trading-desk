"""数据抓取层

子模块:
- adapter · `ifind_adapter` 与下游共用的行类型(TypedDict)
- code_normalize · 股票代码格式规范化(6 位裸码 / NNNNNN.XX)

🔴 DEC-230(2026-09-17):iFinD 单一主源 ⇒ 原「三聚合器架构」的 fallback 中间件与
AKShare / Tushare / BaoStock / mootdx 四个适配器整体删除。
"""

from __future__ import annotations

from src.fetch.adapter import (
    CapitalFlowRow,
    DailyQuoteRow,
    IntradayRow,
    LargeOrderRow,
    StockBasicRow,
)
from src.fetch.code_normalize import (
    Market,
    extract_raw_code,
    normalize_to_akshare,
    normalize_to_tushare,
)

__all__ = [
    "CapitalFlowRow",
    "DailyQuoteRow",
    "IntradayRow",
    "LargeOrderRow",
    "Market",
    "StockBasicRow",
    "extract_raw_code",
    "normalize_to_akshare",
    "normalize_to_tushare",
]
