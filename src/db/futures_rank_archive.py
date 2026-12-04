"""三大所持仓榜历史存档读取(DEC-173 收尾批 · 2026-08-08)

## 为什么补这把读工具(而不是停写)

`futures_position_rank_archive` **305,564 行、每交易日 18:30 还在写、零读方**。
但停写是错的,理由是**这份历史买不回来**:

- akshare `futures_*_rank_table` 只服务**近期**交易日 —— 停写一天,那天的席位结构永久丢失
- 期货 MCP 的 `get_dce/czce/shfe_position_rank` / `get_position_rank_sum` **全部走 akshare 实时**,
  一行 PG 都不读 ⇒ 「昨天 vs 今天谁在加空单」这类**只有历史才能回答**的问题,现在答不了
- 2026-05-07 RFC 第 308 行原设计写的就是「暴露已有 akshare 接口 **+ 从 archive 读历史**」——
  前半截建好了,后半截没建。skill-106 第 170 行至今写着「持仓榜实时 **+ PG archive**」,
  跟 `company-fundamentals` 指着 `fund_portfolio_quarterly` 是同一个病:**方法论承诺了一个不存在的读口**

三个 Cowork 期货任务当前 disabled,但 `commodity-futures-comprehensive` 技能是
**用户随时可 ad-hoc 调**的 —— 调起来时能拿到历史,和只能拿到今天,是两种分析。
"""

from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row

from src.db.archive_writer_status import stopped_empty_hint, writer_status
from src.db.pool import db_session

_LATEST_SQL = """
SELECT date, exchange, symbol, member_rank, member_name,
       long_position, long_change, short_position, short_change, net_position
FROM futures_position_rank_archive
WHERE symbol = %(symbol)s
  AND (%(exchange)s::text IS NULL OR exchange = %(exchange)s)
  AND (%(on_date)s::date IS NULL OR date = %(on_date)s::date)
ORDER BY date DESC, member_rank ASC
LIMIT %(limit)s
"""

_TREND_SQL = """
SELECT date,
       sum(long_position) AS long_total, sum(short_position) AS short_total,
       sum(long_change) AS long_chg, sum(short_change) AS short_chg,
       count(*) AS members
FROM futures_position_rank_archive
WHERE symbol = %(symbol)s
  AND (%(exchange)s::text IS NULL OR exchange = %(exchange)s)
  AND date >= CURRENT_DATE - %(days)s
GROUP BY date ORDER BY date DESC
"""


def list_symbols(days_back: int = 30, limit: int = 200) -> list[dict[str, Any]]:
    """近期有存档的合约(symbol/exchange/最近日期/天数)· 供「有没有这个品种」先问一句."""
    sql = (
        "SELECT exchange, symbol, max(date) AS last_date, count(DISTINCT date) AS days "
        "FROM futures_position_rank_archive WHERE date >= CURRENT_DATE - %(days)s "
        "GROUP BY exchange, symbol ORDER BY last_date DESC, symbol LIMIT %(limit)s"
    )
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"days": max(1, min(int(days_back), 365)), "limit": min(int(limit), 1000)})
        return [dict(r) for r in cur.fetchall()]


def list_symbols_with_status(days_back: int = 30, limit: int = 200) -> dict[str, Any]:
    """`list_symbols` + 写方状态(台账 #1224):写方已停 ⇒ 「近 N 天有档」恒空 = 停写,不是没有这个品种 ⇒ 说清并给最新日."""
    symbols = list_symbols(days_back=days_back, limit=limit)
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        status = writer_status(cur, "futures_position_rank_archive")
    out: dict[str, Any] = {"symbols": symbols, "writer_status": status}
    if status and not symbols:
        out["empty_reason"] = stopped_empty_hint(status, days_back) or str(status["message"])
    return out


def query_position_rank_history(
    *,
    symbol: str,
    exchange: str | None = None,
    on_date: str | None = None,
    days_back: int = 20,
    limit: int = 200,
) -> dict[str, Any]:
    """单合约持仓榜历史:明细(席位级)+ 逐日多空总量趋势(**实时 MCP 给不了的那一半**)."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        raise ValueError("symbol 必填(如 'LH2509' / 'CU2510')")
    params = {
        "symbol": sym,
        "exchange": exchange,
        "on_date": on_date,
        "days": max(1, min(int(days_back), 365)),
        "limit": max(1, min(int(limit), 1000)),
    }
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_LATEST_SQL, params)
        detail = [dict(r) for r in cur.fetchall()]
        cur.execute(_TREND_SQL, params)
        trend = [dict(r) for r in cur.fetchall()]
        status = writer_status(cur, "futures_position_rank_archive")
    notes = [
        "本表 = **历史存档** · 当日实时走 `get_dce/czce/shfe_position_rank`"
        + (" · 🔴 写方已停(见 writer_status)" if status else "(写方每交易日 18:30 落库)"),
        "净持仓 net_position = long−short(会员级)· change 为对前一交易日增减(手)",
    ]
    if status:
        # 台账 #1224:detail 不受窗口限(取最新那批)= 停写前的旧数,趋势窗口读不到 = 停写 ⇒ 都要说
        notes.append(str(status["message"]))
        if detail:
            notes.append(
                f"detail 里最新一行是 {detail[0].get('date')}(停写前的旧数 · 不是当前持仓结构)"
            )
        if not trend:
            notes.append(
                stopped_empty_hint(status, max(1, min(int(days_back), 365)))
                or "趋势窗口内没有行(写方已停)"
            )
    if not detail:
        avail = list_symbols(days_back=30, limit=20)
        notes.append(
            f"合约 {sym} 在窗口内无存档 · 近 30 天有档的示例:"
            f"{[a['symbol'] for a in avail[:10]] or '无'}(先用 list_symbols 确认写法)"
        )
    return {
        "symbol": sym,
        "detail": detail,
        "daily_trend": trend,
        "notes": notes,
        "writer_status": status,
    }
