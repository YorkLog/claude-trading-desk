"""MCP Server 共享基座(A-7 阶段 1 · DEC-013 / Round 2 E4)

4 个 MCP Server(china-market / hk-market / us-market / macro)的公共组件:

- `make_mcp_server(name)` 工厂 · 自动注册 health_ping 工具 · 统一日志
- `wrap_data_source_error(component, operation)` 装饰器 · 把 DataSourceError 转
  成 MCPServerError · 让 FastMCP 自然包成 JSON-RPC ToolError 返回客户端
- `register_health_ping(server)` · 给 server 加标准化的 health_ping 工具

布局选择(对齐 DEC-004 + Python 包名规范):
- `mcp-servers/<name>-mcp/server.py` · 启动脚本(目录名带横杠)
- `src/mcp_shared/`            · 共享基座(下划线 · Python 合法包名)
- `src/mcp_servers/<name>.py`  · 各 MCP 实现(阶段 2-5 填)
"""

from src.mcp_shared.base import make_mcp_server
from src.mcp_shared.errors import wrap_data_source_error
from src.mcp_shared.health import register_health_ping
from src.mcp_shared.window_disclosure import annotate_window

__all__ = [
    "annotate_window",
    "make_mcp_server",
    "register_health_ping",
    "wrap_data_source_error",
]
