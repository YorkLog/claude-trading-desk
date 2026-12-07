"""MCP Server 健康检查工具(A-7 阶段 1 · Round 2 E4 / DEC-013)

每个 MCP Server 必有 `health_ping` 工具 · 由 `scripts/mcp_health_check.py`
定期调用 · 区分三种状态:

- ok       · ping 返回 ok=True
- crashed  · 进程在但工具无响应(stdio EOF / 异常)
- absent   · Claude Desktop 未运行 → MCP 子进程不存在(健康检查脚本判断)

ping 内容:
- ok            · True
- server_name   · 标识(日志聚合用)
- timestamp     · UTC ISO · 客户端可算 latency
- beijing_time  · 北京时间 ISO(`+08:00`)· 沙箱 bash 不可用时的取时间入口(DEC-230 起替代 akshare-one-mcp
                  `get_time_info` —— 那个工具返的是宿主本地 UTC+10,ISSUE-31 踩过换算坑)
- python_version  · 调试用 · 不同 venv 排查方便

"挂了自动重启"(DEC-013)在 stdio 模式下需要 Claude Desktop 配合:
- stdio MCP 子进程由 Claude Desktop 拉起 · 我们这边重启不了
- 真正的"重启"是健康检查脚本检测到 crashed → 飞书告警 → 用户重启 Claude Desktop
- 见 `docs/archive/known_limitations.md` 后续 L-A7-* 条目
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from typing import Any

from mcp.server.fastmcp import FastMCP

from src.core.logging import get_logger
from src.core.time_utils import now_cn

logger = get_logger("mcp")


def register_health_ping(server: FastMCP) -> None:
    """给 server 注册标准化 health_ping 工具

    幂等不可:同一 server 重复注册会抛(FastMCP 不允许重名工具)
    · 调用方应仅在 make_mcp_server 内调一次。
    """

    @server.tool(
        name="health_ping",
        description=(
            "Health check probe · 返回 {ok, server_name, timestamp(UTC), beijing_time(北京 +08:00), python_version}"
            " · 由 scripts/mcp_health_check.py 每分钟调用以判断 MCP 进程活性 · 沙箱取当前北京时间读 beijing_time"
        ),
    )
    def health_ping() -> dict[str, Any]:
        # 反偷懒:不吞底层异常 · 健康检查工具自身崩溃必须暴露(让 ping 失败 = crashed)
        return {
            "ok": True,
            "server_name": server.name,
            "timestamp": datetime.now(UTC).isoformat(),
            "beijing_time": now_cn().isoformat(timespec="seconds"),
            "python_version": sys.version.split()[0],
        }

    logger.debug(f"health_ping registered on server={server.name}")


__all__ = ["register_health_ping"]
