"""DEC-117 · 业绩预告读取(tushare forecast 主写 + iFinD 问财补源 · 早期业绩信号)

上市公司业绩预告(预增/扭亏/首亏 + 净利变动幅度 + 预告净利区间)· 早于正式财报 ·
喂 industry_chain_research / evening / sunday_briefing 发现早期机会。

写方两家(读方不按供应商过滤 · `source_vendor` 列看得出是哪家):tushare `forecast` 主写;
2026-10-12 起 `src/fetch/ifind_earnings_forecast.py` 只补 tushare 缺的行(`source_vendor='ifind'` · 永不覆盖 ·
类型已映射成 tushare 标准词 · 单位同为万元 / %)。

单位:net_profit_*_wan / last_parent_net_wan = 万元 · p_change_* = 净利变动幅度 %。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from src.db.pool import db_session

_SELECT_COLS = (
    "code, ann_date, end_date, forecast_type, p_change_min, p_change_max, "
    "net_profit_min_wan, net_profit_max_wan, last_parent_net_wan, "
    "summary, change_reason, source_vendor"
)


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query_earnings_forecast(
    stock_code: str | None = None, days_back: int = 90, limit: int = 200
) -> list[dict[str, Any]]:
    """业绩预告(ann_date DESC)

    Args:
        stock_code: 6 位代码(None=全市场近端)
        days_back: 公告日回溯天数(默认 90 · 上限 365)
        limit: 返回上限(默认 200 · 上限 1000)
    Returns:
        list[dict](ann_date DESC)。空 list = 窗口内无预告(非故障)。
    """
    days_back = max(1, min(days_back, 365))
    limit = max(1, min(limit, 1000))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    where = ["ann_date >= %(cutoff)s"]
    params: dict[str, Any] = {"cutoff": cutoff, "limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    sql = (
        f"SELECT {_SELECT_COLS} FROM earnings_forecast "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} ORDER BY ann_date DESC, code LIMIT %(limit)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


__all__ = ["query_earnings_forecast"]
