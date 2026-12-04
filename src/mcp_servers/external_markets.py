"""external-markets-mcp(DEC-265 批 9 · 2026-10-03)· 跨市场与商品背景 = futures_market + hk_market + us_market + macro 合并.

工具名不改(`get_futures_main_quotes` / `get_ah_premium` / `get_us_stock_daily` / `get_fred_series` …),前缀统一
`mcp__china-invest-external-markets__`。四个原模块的 `build_*_server()` 仍在(测试与回退用)。
进程环境(`scripts/sync_mcp_config_msix.py`):本机在本地,FRED / SEC / 新浪 / 东财 / iFinD 全部直连(`NO_PROXY=*`),
SEC 带 `SEC_EDGAR_USER_AGENT`(keyring)。
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from src.core.logging import get_logger
from src.mcp_servers.futures_market import register_futures_market_tools
from src.mcp_servers.hk_market import register_hk_market_tools
from src.mcp_servers.macro import register_macro_tools
from src.mcp_servers.us_market import register_us_market_tools
from src.mcp_shared import make_mcp_server

logger = get_logger("mcp")


def build_external_markets_server() -> FastMCP:
    """期货(主连 / 库存 / 生猪 / 基差 / 持仓榜 / CFTC)+ 港股(日线 / AH / 南向)+ 美股(日线 / SEC / 同业)+ 宏观(FRED / 中国)."""
    server = make_mcp_server(
        name="external-markets-mcp",
        instructions=(
            "跨市场与商品背景(DEC-265 · 2026-10-03 起 = 原 futures-market + hk-market + us-market + macro 四个进程合并 ·"
            " 工具名一个不改)。 期货:IF/IH/IC/IM 期指基差 · 主力合约 · 库存 · 生猪 · 三所持仓榜 · CFTC(AKShare / tushare /"
            " PG archive);港股:港股日线与 AH 溢价 = iFinD · 南向 = 东财(事实类不换源 · DEC-230 §9);美股:日线 = iFinD 前复权 ·"
            " SEC 公告 = EDGAR;宏观:FRED(keyring 'fred_api_key')+ 中国宏观指标。 低频背景读数,不出买卖。"
            " 错误返回 ToolError 含三字段 [component] operation → root_cause(DEC-008)。"
        ),
    )
    register_futures_market_tools(server)
    register_hk_market_tools(server)
    register_us_market_tools(server)
    register_macro_tools(server)
    logger.info(
        "external-markets-mcp built · futures + hk + us + macro 工具 + health_ping(DEC-265)"
    )
    return server


__all__ = ["build_external_markets_server"]
