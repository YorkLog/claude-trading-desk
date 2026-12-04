"""大盘资金流读取(DEC-230 D2 · iFinD 全 A 个股净额求和 · `src/fetch/ifind_capflow.py` 19:30 单写)

全市场大盘资金流(主力 = 超大+大 · 超大/大/中/小单净额 + 上证 / 深成指数点位)·
喂 regime 大盘情绪 + 系统性风险判断。2026-09-17 前本表为 tushare `moneyflow_mkt_dc`(东财口径),量级不同不可比。

单位:*_yi = 亿 · close_sh/close_sz = 指数点位 · *_rate = 该档净额占全 A 成交额 %。

L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from src.db.pool import db_session

_SELECT_COLS = (
    "trade_date, close_sh, pct_change_sh, close_sz, pct_change_sz, "
    "net_amount_yi, net_amount_rate, "
    "super_large_net_inflow_yi, super_large_net_inflow_rate, "
    "large_net_inflow_yi, large_net_inflow_rate, "
    "medium_net_inflow_yi, medium_net_inflow_rate, "
    "small_net_inflow_yi, small_net_inflow_rate, source_vendor"
)


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query_market_capital_flow(days_back: int = 60) -> list[dict[str, Any]]:
    """大盘资金流时间序列(trade_date DESC)· days_back 默认 60 上限 400"""
    days_back = max(1, min(days_back, 400))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    sql = (
        f"SELECT {_SELECT_COLS} FROM market_capital_flow_daily "  # noqa: S608 · 列名常量
        "WHERE trade_date >= %s ORDER BY trade_date DESC"
    )
    with db_session() as conn, conn.execute(sql, (cutoff,)) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


__all__ = ["query_market_capital_flow"]
