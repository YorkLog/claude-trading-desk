"""涨停数据读取 · `limit_list_daily` / `limit_cpt_daily`(DEC-230 D4 · iFinD 问财单写 `src/fetch/ifind_limit_pool.py`)

涨跌停个股日表(真封单 fd_amount + 真炸板 open_times + 真连板数 limit_times · U/D/Z)+
最强板块连板天梯(板块连板高度 + 涨停家数 + 热度排名)。
升级 classify_stage(纯价格猜 → 真结构化)· classify_stage 保留作盘中 fallback(铁律11)。
喂 lhb_eod_decode / endgame_strategy / narrative_radar / r4 Agent C / skill-21/25。

单位:amount/limit_amount/float_mv/total_mv/fd_amount = 元(真测 1e8 比值坐实 · 无换算)。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from src.db.pool import db_session

_LIST_COLS = (
    "code, trade_date, stock_name, industry, close, pct_chg, amount, limit_amount, "
    "float_mv, total_mv, turnover_ratio, fd_amount, first_time, last_time, "
    "open_times, up_stat, limit_times, limit_status, reason, source_vendor"
)
_CPT_COLS = (
    "ts_code, trade_date, name, days, up_stat, cons_nums, up_nums, pct_chg, hot_rank, source_vendor"
)


#: 🔴 DEC-252(2026-09-27)· `days_back` = **表内最近 N 个交易日**(锚表内最新数据日),不是日历天 ——
#:    日历天口径在周日 / 长假调 `days_back=1` 恒返空(ICR 09-27 执行偏差 5.1-6:周日要 `days_back=4` 才看到周四),
#:    读方把「周日无行」读成「没有涨停」。锚表内最新日 ⇒ 任何一天调 `days_back=1` 都是最近一个有数据的交易日。
_SQL_TRADING_CUTOFF = (
    "SELECT min(d) AS c FROM (SELECT DISTINCT trade_date AS d FROM {table} "
    "ORDER BY trade_date DESC LIMIT %(n)s) x"
)


def _trading_cutoff(conn: Any, table: str, days_back: int) -> Any:
    """表内最近 `days_back` 个有行交易日的最早一天(表空 ⇒ None)."""
    r = conn.execute(_SQL_TRADING_CUTOFF.format(table=table), {"n": days_back}).fetchone()
    return (dict(r) if r is not None else {}).get("c")


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query_limit_list_daily(
    stock_code: str | None = None,
    limit_status: str | None = None,
    min_limit_times: int | None = None,
    days_back: int = 10,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """涨跌停个股日表(trade_date DESC · 连板数降序 · 单位元)

    Args:
        stock_code: 6 位代码(None=不按股过滤)
        limit_status: U(涨停)/D(跌停)/Z(炸板)精确过滤(None=全部)
        min_limit_times: 连板数 ≥ N 过滤(None=不限 · 找高位连板)
        days_back: 表内最近 N 个交易日(默认 10 · 上限 90 · 锚表内最新数据日 · DEC-252)
        limit: 返回上限(默认 200 · 上限 1000)
    Returns:
        list[dict](trade_date DESC, limit_times DESC)。空 list = 窗口内无涨跌停(非故障)。
    """
    days_back = max(1, min(days_back, 90))
    limit = max(1, min(limit, 1000))
    where = ["trade_date >= %(cutoff)s"]
    params: dict[str, Any] = {"limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    if limit_status:
        where.append("limit_status = %(ls)s")
        params["ls"] = limit_status
    if min_limit_times is not None:
        where.append("limit_times >= %(mlt)s")
        params["mlt"] = min_limit_times
    sql = (
        f"SELECT {_LIST_COLS} FROM limit_list_daily "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} "
        f"ORDER BY trade_date DESC, limit_times DESC NULLS LAST, ABS(pct_chg) DESC "
        f"LIMIT %(limit)s"
    )
    with db_session() as conn:
        params["cutoff"] = _trading_cutoff(conn, "limit_list_daily", days_back)
        if params["cutoff"] is None:
            return []
        with conn.execute(sql, params) as cur:
            rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


def query_limit_cpt_daily(
    concept: str | None = None,
    days_back: int = 10,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """最强板块连板天梯(trade_date DESC · hot_rank 升序 = 最强在前)

    Args:
        concept: 题材板块名模糊匹配(None=全部天梯)
        days_back: 表内最近 N 个交易日(默认 10 · 上限 90 · 锚表内最新数据日 · DEC-252)
        limit: 返回上限(默认 100 · 上限 500)
    Returns:
        list[dict](trade_date DESC, hot_rank ASC)。空 list = 窗口内无天梯(非故障)。
    """
    days_back = max(1, min(days_back, 90))
    limit = max(1, min(limit, 500))
    where = ["trade_date >= %(cutoff)s"]
    params: dict[str, Any] = {"limit": limit}
    if concept:
        where.append("name ILIKE %(name)s")
        params["name"] = f"%{concept}%"
    sql = (
        f"SELECT {_CPT_COLS} FROM limit_cpt_daily "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} "
        f"ORDER BY trade_date DESC, hot_rank ASC LIMIT %(limit)s"
    )
    with db_session() as conn:
        params["cutoff"] = _trading_cutoff(conn, "limit_cpt_daily", days_back)
        if params["cutoff"] is None:
            return []
        with conn.execute(sql, params) as cur:
            rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


__all__ = ["query_limit_cpt_daily", "query_limit_list_daily"]
