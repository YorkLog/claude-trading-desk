"""block-trade-mcp · 大宗交易 MCP Server(Top-Tier-Audit v3 钦定 2026-05-05 · DEC-230 起读 PG)

2 业务工具(+ health_ping):

| 工具 | 数据源 | 用途 |
|---|---|---|
| get_block_trade_today | PG `block_trade_history`(iFinD p02152 · 16:30 首写 + 20:00 复核) | 某日全市场大宗明细 |
| get_block_trade_history | 同上 | 个股大宗明细回溯 |

DEC-230:大宗交易只有一个写方(`src/fetch/ifind_block_trade.py`),MCP 不再直连东财 ——
读方与日跑落库同一份数、同一套列名(`premium_rate` 小数 · `deal_volume` 股 · `deal_amount` 元),
不会出现「MCP 现拉的和表里的对不上」。

哲学层第 8 条钦定:
- 大宗交易折溢价 = 机构接盘 / 出逃信号(Soros 反身性识别)
- 大宗交易 T+1 披露 · alpha 衰减窗口 = 24h(王亚伟 timing)
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from mcp.server.fastmcp import FastMCP

from src.core.exceptions import DataSourceError
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.mcp_servers._code_param import Code
from src.mcp_servers._helpers import parse_iso_date
from src.mcp_shared import make_mcp_server, wrap_data_source_error

logger = get_logger("mcp")

_INSTITUTIONAL_MARK = "机构专用"
_COLS = (
    "trade_date, code, name, close_price, change_pct, deal_price, premium_rate, "
    "deal_volume, deal_amount, buyer_dept, seller_dept, seq"
)
#: 个股回溯上限(天)· 明细表 2026-04-20 起有数(`ifind_block_trade.DETAIL_HISTORY_START`)
MAX_HISTORY_DAYS = 365


def _derive_direction(buyer: str, seller: str) -> str:
    """2026-07-19 MCP-06 · direction 派生(防误标:非机构专用席位不硬归 institutional)

    仅买方营业部含'机构专用' → institutional_buy;仅卖方含 → institutional_sell;
    其余(双方都含 / 都不含)→ neutral。
    """
    buy_inst = _INSTITUTIONAL_MARK in buyer
    sell_inst = _INSTITUTIONAL_MARK in seller
    if buy_inst and not sell_inst:
        return "institutional_buy"
    if sell_inst and not buy_inst:
        return "institutional_sell"
    return "neutral"


def _f(v: Any) -> float | None:
    return float(v) if v is not None else None


def to_record(r: dict[str, Any]) -> dict[str, Any]:
    """PG 行 → 工具返回行(纯函数 · 列名与表一致 · Decimal → float · 加 direction)."""
    return {
        "trade_date": r["trade_date"].isoformat(),
        "code": r["code"],
        "name": r["name"],
        "close_price": _f(r["close_price"]),
        "change_pct": _f(r["change_pct"]),
        "deal_price": _f(r["deal_price"]),
        "premium_rate": _f(r["premium_rate"]),
        "deal_volume": r["deal_volume"],
        "deal_amount": _f(r["deal_amount"]),
        "buyer_dept": r["buyer_dept"],
        "seller_dept": r["seller_dept"],
        "seq": r["seq"],
        "direction": _derive_direction(str(r["buyer_dept"] or ""), str(r["seller_dept"] or "")),
    }


def _rows(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    from src.db.pool import db_session

    with db_session() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _latest_date() -> _dt.date | None:
    rows = _rows("SELECT max(trade_date) AS d FROM block_trade_history", {})
    return rows[0]["d"] if rows else None


def register_block_trade_tools(server: FastMCP) -> None:

    @server.tool(
        name="get_block_trade_today",
        description=(
            "某一交易日的全市场大宗交易明细(PG block_trade_history · iFinD · 16:30 首写 · 20:00 复核)。"
            " trade_date ISO 'YYYY-MM-DD' · 留空 = 表里最新一个交易日。"
            " 请求日晚于表内最新日 ⇒ 报错说明「尚未落库」(不回空列表冒充当日无大宗)。"
            " 返回 list[dict] · 按成交额降序 · 字段 trade_date / code / name / close_price / change_pct(%)/"
            " deal_price(成交价)/ premium_rate(对当日收盘折溢价 · 小数:−0.12 = 折价 12%)/ deal_volume(股)/"
            " deal_amount(元)/ buyer_dept / seller_dept / seq(同票当日第几笔)/"
            " direction('institutional_buy' 仅买方含机构专用 / 'institutional_sell' 仅卖方含 / 'neutral' 其余)。"
        ),
    )
    @wrap_data_source_error(component="mcp/block-trade", operation="get_block_trade_today")
    def get_block_trade_today(trade_date: str = "") -> list[dict[str, Any]]:
        latest = _latest_date()
        if latest is None:
            raise DataSourceError(
                component="mcp/block-trade",
                operation="get_block_trade_today",
                root_cause="block_trade_history 为空",
            )
        day = (
            parse_iso_date(trade_date, field="trade_date", component="mcp/block-trade")
            if trade_date
            else latest
        )
        if day > latest:
            raise DataSourceError(
                component="mcp/block-trade",
                operation="get_block_trade_today",
                root_cause=f"{day} 尚未落库 · 表内最新 {latest}(交易日 16:30 首写 · 20:00 复核)",
            )
        rows = _rows(
            f"SELECT {_COLS} FROM block_trade_history WHERE trade_date = %(d)s "
            "ORDER BY deal_amount DESC NULLS LAST, code, seq",
            {"d": day},
        )
        return [to_record(r) for r in rows]

    @server.tool(
        name="get_block_trade_history",
        description=(
            "个股大宗交易明细回溯(PG block_trade_history · iFinD · 明细 2026-04-20 起)。"
            f" code 6 位股票代码 · days 回溯自然日(默认 30 · 上限 {MAX_HISTORY_DAYS})。"
            " 返回 list[dict] · 日期降序 · 字段同 get_block_trade_today"
            "(premium_rate 小数 · deal_volume 股 · deal_amount 元 · direction 机构席位方向)。"
        ),
    )
    @wrap_data_source_error(component="mcp/block-trade", operation="get_block_trade_history")
    def get_block_trade_history(code: Code, days: int = 30) -> list[dict[str, Any]]:
        raw = str(code or "").strip()
        if len(raw) != 6 or not raw.isdigit():
            raise DataSourceError(
                component="mcp/block-trade",
                operation="get_block_trade_history",
                root_cause=f"code {code!r} 非法 · 需 6 位数字",
            )
        if days <= 0 or days > MAX_HISTORY_DAYS:
            raise DataSourceError(
                component="mcp/block-trade",
                operation="get_block_trade_history",
                root_cause=f"days {days} 不在 (0, {MAX_HISTORY_DAYS}] 范围",
            )
        start = today_cn() - _dt.timedelta(days=days)
        rows = _rows(
            f"SELECT {_COLS} FROM block_trade_history WHERE code = %(code)s AND trade_date >= %(start)s "
            "ORDER BY trade_date DESC, seq",
            {"code": raw, "start": start},
        )
        return [to_record(r) for r in rows]


def build_block_trade_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_block_trade_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="block-trade-mcp",
        instructions=(
            "大宗交易 MCP · 某日全市场明细 + 个股回溯 + 机构席位方向。"
            " 数据源 PG block_trade_history(iFinD 逐笔 · 16:30 首写 · 20:00 复核 · DEC-230 单源)· T+1 披露 · alpha 衰减 24h。"
        ),
    )
    register_block_trade_tools(server)
    return server


__all__ = ["register_block_trade_tools", "build_block_trade_server", "to_record"]
