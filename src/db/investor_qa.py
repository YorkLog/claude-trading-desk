"""DEC-121 Tier1 · 投资者互动问答读取(investor_qa · 深交所互动易 + 上证e互动)

一手产业 scuttlebutt(公司董秘直接回答产能/订单/客户/在手订单问题)· Phil Fisher 中国官方版 ·
喂 industry_chain_research Phase3 沿链验证 + 卡点真伪(定价权第三方反验)+ 订单 forward 佐证。

L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.db.pool import db_session

_COLS = (
    "code, platform, qa_id, stock_name, industry, question, answer, "
    "asker, answerer, source, question_time, answer_time, source_vendor"
)


def _ser(v: Any) -> Any:
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query_investor_qa(
    stock_code: str | None = None,
    platform: str | None = None,
    days_back: int = 90,
    answered_only: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """投资者互动问答(question_time DESC · 一手 scuttlebutt)

    Args:
        stock_code: 6 位代码(None=不按股过滤 · 但通常按股查)
        platform: szse_irm / sse_einteraction(None=两市)
        days_back: question_time 回溯天数(默认 90 · 上限 365)
        answered_only: True=只返已回答(answer 非空 · scuttlebutt 金矿)
        limit: 返回上限(默认 100 · 上限 500)
    Returns:
        list[dict](question_time DESC)。空 list = 窗口内无问答(非故障)。
    """
    days_back = max(1, min(days_back, 365))
    limit = max(1, min(limit, 500))
    # question_time 列 = TIMESTAMP WITHOUT TZ · 存 akshare 返回的 CST naive 时间 →
    # cutoff 必须同为 CST naive(DEC-121 review MEDIUM-1 · 避 UTC naive 差 8h 系统性漏数)
    cutoff = datetime.now(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None) - timedelta(
        days=days_back
    )
    where = ["(question_time IS NULL OR question_time >= %(cutoff)s)"]
    params: dict[str, Any] = {"cutoff": cutoff, "limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    if platform:
        where.append("platform = %(platform)s")
        params["platform"] = platform
    if answered_only:
        where.append("answer IS NOT NULL")
    sql = (
        f"SELECT {_COLS} FROM investor_qa "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} "
        f"ORDER BY question_time DESC NULLS LAST LIMIT %(limit)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


__all__ = ["query_investor_qa"]
