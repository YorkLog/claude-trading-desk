"""MCP Server 工厂(A-7 阶段 1 · DEC-013)

`make_mcp_server` 是 4 个 MCP Server 的统一入口:

1. 创建 FastMCP 实例(name + 可选 instructions)
2. 自动注册 health_ping 工具(Round 2 E4 健康检查标准化)
3. 统一日志 logger="mcp"(DEC-007 9 类 logger 之一)

反偷懒约束:
- name 必须非空 · 空白字符串 ValueError(审计需要)· 否则后续 sync_mcp_config
  会写出空 name 的 server,Claude Desktop 无法识别
- 不允许同名 server(同名启动脚本路径会冲突 · 但本工厂不能跨进程检测,
  这条约束在 sync_mcp_config 阶段实现)
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from src.core.logging import get_logger
from src.mcp_shared.health import register_health_ping

logger = get_logger("mcp")


def make_mcp_server(name: str, instructions: str | None = None) -> FastMCP:
    """创建带统一日志 + 健康检查的 FastMCP 实例

    参数:
        name          server 标识 · 非空 · 用于 Claude Desktop 配置 + 日志前缀
        instructions  server 自描述 · 给 LLM 看的引导语(可选)

    返回:
        FastMCP · 已注册 health_ping · 业务工具由调用方继续 @server.tool() 注册

    抛:
        ValueError · name 为空 / 空白
    """
    if not name or not name.strip():
        raise ValueError("make_mcp_server: name 必填 · 审计需要业务标识")
    server = FastMCP(name=name, instructions=instructions)
    register_health_ping(server)
    logger.info(f"mcp_server_created name={name} health_ping=registered")
    return server


__all__ = ["make_mcp_server"]
