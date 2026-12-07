"""筹码分布读取(2026-11-06 起读 tushare `cyq_perf` 单写的 `chip_cost_tushare_daily` · 用户 11-06 拍板换源)

全市场每日筹码(2019 起):`cost_5pct` / `cost_95pct` = 5 / 95 分位成本(90% 筹码区间)· `cost_15pct` / `cost_85pct` = 15 / 85 分位 ·
`cost_50pct` = 中位成本 · `weight_avg` = 平均成本 · `his_low` / `his_high` = 历史最低 / 最高 · `winner_rate` = 获利盘 %。
🔴 换源前(DEC-230 D7 · 2026-09-17 ~ 11-06)本读口读 iFinD 问财 `chip_distribution_daily`(18:40 / 21:40 两班 · 已停用,表留作历史):
两家是两套近似模型(获利盘同日相关 ~0.9 · 换源前 iFinD 逐日中位低 0.8~9.5 个百分点),不跨表比较。
喂 skill-27/28 微观结构 / endgame / 主力行为判断。

单位:成本类 = 元 · winner_rate = %。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from src.db.pool import db_session

_COLS = (
    "code, trade_date, his_low, his_high, cost_5pct, cost_15pct, cost_50pct, "
    "cost_85pct, cost_95pct, weight_avg, winner_rate, source_vendor"
)


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query_chip_distribution(
    stock_code: str | None = None,
    days_back: int = 30,
    limit: int = 60,
) -> list[dict[str, Any]]:
    """筹码分布序列(trade_date DESC · 成本元 / 获利盘%)

    Args:
        stock_code: 6 位代码(建议传 · 单股筹码演变)
        days_back: trade_date 回溯天数(默认 30 · 上限 365)
        limit: 返回上限(默认 60 · 上限 500)
    Returns:
        list[dict](trade_date DESC)· 每条含 code/trade_date/his_low/his_high/cost_5/15/50/85/95pct/
        weight_avg(主力成本区)/winner_rate(获利盘% · 低=套牢重=潜在吸筹底)。
        空 list = 窗口内无筹码数据(非故障)。
    """
    days_back = max(1, min(days_back, 365))
    limit = max(1, min(limit, 500))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    where = ["trade_date >= %(cutoff)s"]
    params: dict[str, Any] = {"cutoff": cutoff, "limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    sql = (
        f"SELECT {_COLS} FROM chip_cost_tushare_daily "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} ORDER BY trade_date DESC LIMIT %(limit)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


__all__ = ["query_chip_distribution"]
