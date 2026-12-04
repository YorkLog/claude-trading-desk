"""DEC-117 §21 · 治理 raw feed 读取(repurchase 回购 + holder_trade 股东增减持)

tushare 治理事件表读取 · 管理层信心(回购)+ scuttlebutt 早期信号(股东增减持)。

- query_repurchase:回购公告(管理层用真金白银回购=低估信号 · skill-19/55)
- query_holder_trade:股东增减持(IN 增持=信心 / DE 减持=暗雷 · 股东级>高管级 · 互补 get_insider_trades)
- query_insider_trades_history:高管增减持(DEC-161 G4 · get_insider_trades 沪深主源 · 高管级 · 日 EOD 刷新)

单位:回购 amount=元/vol=股/价格=元 · 增减持 change_vol/share=股/ratio=%/avg_price=元(均无换算)。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from src.core.time_utils import today_cn
from src.db.pool import db_session

_REPURCHASE_COLS = (
    "code, ann_date, proc, end_date, exp_date, vol, amount, high_limit, low_limit, source_vendor"
)
_HOLDER_TRADE_COLS = (
    "code, ann_date, holder_name, in_de, change_vol, holder_type, change_ratio, "
    "after_share, after_ratio, avg_price, total_share, source_vendor"
)
# DEC-161 G4(2026-07-11)· 高管增减持列(DEC-070 P0.6 insider_trades_history · ak.stock_ggcg_em 全 A)
_INSIDER_TRADES_COLS = (
    "announce_date, code, name, holder_name, holder_position, change_type, "
    "change_shares, change_amount, avg_price, hold_after_shares"
)


#: 🔴 2026-10-31 · 数据彻查 T8:持有人名「机构专用」= **大宗成交的机构席位**,不是股东 / 内部人。
#: tushare `stk_holdertrade` / 东财 ggcg 把它也记成一条减持(`holder_trade` 116 行 / 64 码 · `insider_trades_history` 93 行 / 58 码 ·
#: 全是 `DE`)⇒ 读出来像「机构在减持」,实为一笔大宗成交(大宗另见 `block_trade_history`)。**写方不动**(原始行照留),
#: 🔴 同一个病的另一半:持有人名以「营业部」结尾(`holder_type='C'` · 197 行 / 105 码 · 全是 `DE`)同样是大宗席位 —— 现查 @2026-10-31 197 行里 175 行与 `block_trade_history` 近 10 日同码同名席位对得上(如营业部「减持」民生银行 6,827 万股 @3.33)。
#: 只在读方滤:两个 MCP 读口(`query_holder_trade` / `query_insider_trades_history`)与证据包 / 红旗 / 早期脚印的内联 SQL 同口径。
BLOCK_SEAT_NOT_HOLDER_SQL = "COALESCE(holder_name, '') !~ '^机构专用$|营业部$'"


def _ser(v: Any) -> Any:
    """Decimal → float · date → ISO(LLM 友好 + JSON 安全)"""
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query_repurchase(
    code: str | None = None, days_back: int = 180, limit: int | None = 200
) -> list[dict[str, Any]]:
    """股票回购公告(ann_date DESC · 管理层信心信号)

    Args:
        code: 6 位股票代码(None = 全市场当窗口)· days_back: 回溯天数(默认 180 · 上限 730)·
        limit: DEC-154 行数封顶(默认 200 · clamp≤1000 · None=不限)· code=None 全市场 2 年防行爆炸
    Returns:
        list[dict] · 含 _REPURCHASE_COLS。空 list = 窗口内无回购。
    """
    days_back = max(1, min(days_back, 730))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    where = "ann_date >= %(cutoff)s"
    params: dict[str, Any] = {"cutoff": cutoff}
    if code:
        where += " AND code = %(code)s"
        params["code"] = code
    sql = (
        f"SELECT {_REPURCHASE_COLS} FROM repurchase_announcements "  # noqa: S608 · 列名常量
        f"WHERE {where} ORDER BY ann_date DESC, code"
    )
    if limit is not None:
        sql += " LIMIT %(limit)s"
        params["limit"] = max(1, min(int(limit), 1000))
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


def query_holder_trade(
    code: str | None = None,
    in_de: str | None = None,
    days_back: int = 180,
    limit: int | None = 200,
) -> list[dict[str, Any]]:
    """股东增减持(ann_date DESC · scuttlebutt 早期信号)

    Args:
        code: 6 位股票代码(None = 全市场)· in_de: 'IN' 增持 / 'DE' 减持(None = 全部)·
        days_back: 回溯天数(默认 180 · 上限 730)·
        limit: DEC-154 行数封顶(默认 200 · clamp≤1000 · None=不限)· code=None 全市场 2 年防行爆炸
    Returns:
        list[dict] · 含 _HOLDER_TRADE_COLS。空 list = 窗口内无增减持。
    """
    days_back = max(1, min(days_back, 730))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    where = "ann_date >= %(cutoff)s"
    params: dict[str, Any] = {"cutoff": cutoff}
    if code:
        where += " AND code = %(code)s"
        params["code"] = code
    if in_de:
        where += " AND in_de = %(in_de)s"
        params["in_de"] = in_de.upper()
    where += f" AND {BLOCK_SEAT_NOT_HOLDER_SQL}"
    sql = (
        f"SELECT {_HOLDER_TRADE_COLS} FROM holder_trade "  # noqa: S608 · 列名常量
        f"WHERE {where} ORDER BY ann_date DESC, code"
    )
    if limit is not None:
        sql += " LIMIT %(limit)s"
        params["limit"] = max(1, min(int(limit), 1000))
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


def query_insider_trades_history(
    code: str,
    days_back: int = 30,
    limit: int | None = 200,
) -> list[dict[str, Any]]:
    """高管增减持(announce_date DESC · 高管级 scuttlebutt · DEC-070 P0.6 全 A)

    ⚠️ DEC-161 G4 钦定(2026-07-11)· get_insider_trades 沪深主源治本(原 akshare 北交所专源
    stock_share_hold_change_bse 对沪深 code 必 KeyError · 上周 41 次失败无告警)。本表由
    job_fetch_insider_trades_eod(每交易日 17:40 · ak.stock_ggcg_em symbol='全部')日增量刷新 ·
    高管级(董监高)· 覆盖沪深 + 北交所 920 新码段(ggcg_em 主源仅 83/43/87 老码段不含 · DEC-162 P3-5
    真核 92 前缀 1164 行 max announce 2026-07-08 · 老码段由 get_insider_trades 回落 bse 专源补)。
    ⚠️ days_back 按 announce_date **日期过滤**(北京日 · DEC-047)· 不是切条数(治 days 语义 bug)。
    重大变更需用户当场拍板 · 详见 docs/decisions/DEC-070/DEC-161。

    Args:
        code: 6 位股票代码(必填)· days_back: 回溯天数(默认 30 · 上限 1100 · 按记录日期过滤)·
        limit: 行数封顶(默认 200 · clamp≤1000 · None=不限)
    Returns:
        list[dict] · 含 _INSIDER_TRADES_COLS。空 list = 窗口内无高管增减持(稀疏事件真空 · 非故障)。
    """
    days_back = max(1, min(days_back, 1100))
    cutoff = today_cn() - timedelta(days=days_back)  # DEC-047 北京日 · 按 announce_date 过滤
    sql = (
        f"SELECT {_INSIDER_TRADES_COLS} FROM insider_trades_history "  # noqa: S608 · 列名常量
        "WHERE code = %(code)s AND announce_date >= %(cutoff)s "
        f"AND {BLOCK_SEAT_NOT_HOLDER_SQL} "
        "ORDER BY announce_date DESC, seq"
    )
    params: dict[str, Any] = {"code": code, "cutoff": cutoff}
    if limit is not None:
        sql += " LIMIT %(limit)s"
        params["limit"] = max(1, min(int(limit), 1000))
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


_HOLDER_TRANSFER_COLS = (
    "code, ann_date, title, transfer_type, stage, url, "
    "change_shares, change_amount, transfer_price, holder_name, is_controller, source"
)


def query_holder_transfers(
    code: str | None = None,
    days_back: int = 180,
    transfer_types: list[str] | None = None,
    limit: int | None = 100,
) -> list[dict[str, Any]]:
    """股东转让事件(询价转让/协议转让/转融通出借 · ann_date DESC)

    ⚠️ DEC-173 批3 A3 钦定(2026-08-08 · ISSUE-O)· 重大变更需用户当场拍板。
    **这是 `query_insider_trades_history`(董监高级)与 `query_holder_trade`(集中竞价/大宗)
    两路口径的补集** —— 询价转让走另一套披露通道,两路都查不到,而它恰恰是大额减持
    最常用的通道(300776 帝尔激光 2026-07-10 实控人一次走 11.22 亿)。
    数据由 `holder_transfer_scan` job(每交易日 18:20)从 iFinD `report_query` 公告标题扫入(DEC-230)。

    ⚠️ **本函数不返回任何持股百分比**,这是故意的:公告里的比例分母会被可转债转股 /
    股权激励改动(300776 公告写「降至 36.65%」,同分母可比实为 39.8419%→37.8502%,
    真实主动减持仅 1.9917pct)。要算比例请用 change_shares ÷ 转让时点总股本。

    Args:
        code: 6 位代码(None = 全市场当窗口)· days_back: 回溯天数(默认 180 · 上限 730)·
        transfer_types: 类型过滤(如 ['询价转让'])· None = 全含(建议默认全含 · 别自己缩口径)·
        limit: 行数封顶(默认 100 · clamp≤1000 · None=不限)
    Returns:
        list[dict] · 含 _HOLDER_TRANSFER_COLS。**空 list ≠ 没发生** —— 也可能是该票不在
        watch universe 或当轮 iFinD 公告接口读失败(job 回执的 failed 数才是判据)。
    """
    days_back = max(1, min(days_back, 730))
    cutoff = today_cn() - timedelta(days=days_back)
    where = ["ann_date >= %(cutoff)s"]
    params: dict[str, Any] = {"cutoff": cutoff}
    if code:
        where.append("code = %(code)s")
        params["code"] = code
    if transfer_types:
        where.append("transfer_type = ANY(%(types)s)")
        params["types"] = list(transfer_types)
    sql = (
        f"SELECT {_HOLDER_TRANSFER_COLS} FROM holder_transfer_events "  # noqa: S608 · 列名常量
        f"WHERE {' AND '.join(where)} ORDER BY ann_date DESC, code, title"
    )
    if limit is not None:
        sql += " LIMIT %(limit)s"
        params["limit"] = max(1, min(int(limit), 1000))
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


__all__ = [
    "query_holder_trade",
    "query_holder_transfers",
    "query_insider_trades_history",
    "query_repurchase",
]
