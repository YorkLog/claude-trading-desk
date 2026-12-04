"""MCP Server 实现层(A-7 · DEC-013 → DEC-265 批 9 收缩)

🔴 **DEC-265(2026-10-03 · 拍板 M1)· 生产进程面 17 → 5**,工具名一个不改、只换前缀:

| server(`claude_desktop_config.json` 键 = `china-invest-<key 连字符>`) | 并入 |
|---|---|
| `query_intraday` | 原样 − `query_analogy`(退役)+ `query_hot_keywords`(替代 alt-data 热搜词现抓) |
| `china_market` | + level2_book(十档 / 大单 / 撤单率)+ shareholder(实控人 / 转让 / 增减持 / 质押 现抓作补源)+ block_trade |
| `ledger_read` | holdings_read − `get_early_candidate` + query_decisions − `query_r4_divergence` |
| `record_decision` | + record_intraday_analysis(写口一处)· `record_capital_flow` **保留**(本金账本 · 不是市场级) |
| `external_markets` | futures_market + hk_market + us_market + macro(全部工具保留) |

退役为服务器的四个(alt_data / options_market / eia / usda_nass)原文在 `_retired/`;将来要用一律「job 落表 + PG 读口」。
各模块仍各自保留 `build_<x>_server()`(测试与回退用),生产只认下面这份清单(`gen_system_map` / `mcp_tool_probe` /
`sync_mcp_config_msix` 三个读方同源 · 不抄第二份)。
"""

from __future__ import annotations

#: (key, 模块路径, builder 名)· key = `claude_desktop_config.json` 键去前缀并把连字符换下划线
CANONICAL_BUILDERS: tuple[tuple[str, str, str], ...] = (
    ("query_intraday", "src.mcp_servers.query_intraday", "build_query_intraday_server"),
    ("china_market", "src.mcp_servers.china_market", "build_china_market_server"),
    ("ledger_read", "src.mcp_servers.ledger_read", "build_ledger_read_server"),
    ("record_decision", "src.mcp_servers.record_decision", "build_record_decision_server"),
    ("external_markets", "src.mcp_servers.external_markets", "build_external_markets_server"),
)

#: config 键 ↔ 启动器(与 `scripts/sync_mcp_config_msix._SYSTEM_MCP` 同源)
CANONICAL_LAUNCHERS: dict[str, str] = {
    "china-invest-query-intraday": "mcp-servers/query-intraday-mcp/server.py",
    "china-invest-china-market": "mcp-servers/china-market-mcp/server.py",
    "china-invest-ledger-read": "mcp-servers/ledger-read-mcp/server.py",
    "china-invest-record-decision": "mcp-servers/record-decision-mcp/server.py",
    "china-invest-external-markets": "mcp-servers/external-markets-mcp/server.py",
}

__all__ = ["CANONICAL_BUILDERS", "CANONICAL_LAUNCHERS"]
