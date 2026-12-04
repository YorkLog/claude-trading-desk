"""ledger-read-mcp(DEC-265 批 9 · 2026-10-03)· 账本与档案读口 = holdings_read + query_decisions 合并.

工具名不改(`list_active_holdings` / `query_decisions` / `query_pending_work` …),只是前缀从
`mcp__china-invest-holdings-read__` / `mcp__china-invest-query-decisions__` 换成 `mcp__china-invest-ledger-read__`。
两个原模块的 `build_*_server()` 仍在(测试与回退用)。
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from src.core.logging import get_logger
from src.mcp_servers.holdings_read import register_holdings_read_tools
from src.mcp_servers.query_decisions import register_query_decisions_tools
from src.mcp_shared import make_mcp_server

logger = get_logger("mcp")


def build_ledger_read_server() -> FastMCP:
    """账本(持仓 / 候选池 / 预案 / 扳机 / 待办)+ 决策档案(decisions / 反思 / 分层胜率)一个进程."""
    server = make_mcp_server(
        name="ledger-read-mcp",
        instructions=(
            "账本与档案读口(DEC-265 · 2026-10-03 起 = 原 holdings-read + query-decisions 两个进程合并 · 工具名一个不改)。"
            " 持仓 / 候选池 / 预案 / 扳机台账 / 待办 / 冻结基线 / 对账记分卡 走原 holdings_read 工具;"
            " 决策档案 / 反思 / 分层胜率 / 先验 走原 query_decisions 工具(view_stocks_decisions / view_futures_decisions /"
            " view_lh_decisions 自动按 domain 分流)。 PG 表 = 单一真相(铁律 12);错误返回 ToolError 含三字段"
            " [component] operation → root_cause(DEC-008)。"
        ),
    )
    register_holdings_read_tools(server)
    register_query_decisions_tools(server)
    logger.info(
        "ledger-read-mcp built · holdings_read + query_decisions 工具 + health_ping(DEC-265)"
    )
    return server


__all__ = ["build_ledger_read_server"]
