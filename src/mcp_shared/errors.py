"""DataSourceError → MCPServerError 转换装饰器(A-7 阶段 1 · DEC-008 / DEC-013)

MCP 工具底层取数失败时抛 `DataSourceError` 子类(iFinD `IfindError` 等 · DEC-230 起没有 fallback 链路由)·
这个装饰器把它统一转成 `MCPServerError` ·
让 FastMCP 包成 JSON-RPC ToolError 返回客户端,同时:

1. 保留原异常链(`raise ... from e`)· errors.db 可查根因
2. 转换前 logger.warning 记录(便于飞书告警 A-8 接入)
3. 非 `DataSourceError` 异常透传不吞(反偷懒 · bug 不静默)

用法:

    @server.tool()
    @wrap_data_source_error(component="mcp/china-market", operation="get_stock_daily")
    def get_stock_daily(code: str, start: str, end: str) -> list[dict]:
        return router.fetch_daily_quotes(code, start_date, end_date)
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import ParamSpec, TypeVar

from src.core.exceptions import DataSourceError, MCPServerError
from src.core.logging import get_logger

logger = get_logger("mcp")

P = ParamSpec("P")
R = TypeVar("R")


def wrap_data_source_error(
    *,
    component: str,
    operation: str,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """装饰器工厂 · 把 DataSourceError 转成 MCPServerError

    参数:
        component  MCPServerError 的 component 字段 · 形如 'mcp/china-market'
        operation  业务操作名 · 同 MCP 工具名 · 审计标识

    抛:
        ValueError · 任一字段为空
    """
    if not component or not component.strip():
        raise ValueError("wrap_data_source_error: component 必填")
    if not operation or not operation.strip():
        raise ValueError("wrap_data_source_error: operation 必填")

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            try:
                return fn(*args, **kwargs)
            except DataSourceError as e:
                logger.warning(
                    f"mcp_tool_data_source_error · component={component} "
                    f"operation={operation} · {type(e).__name__}: {e}"
                )
                # 批 5 P3(2026-05-30):root_cause 用 e.operation + e.root_cause · 不嵌入 str(e)
                # (str(e) = '[component] operation → root' · 会跟外层 MCPServerError 的 [component]
                # 前缀双重堆叠 · 吃 LLM 错误预算)。类型名 + 内层 operation 保留 · 链式 __cause__ 仍存。
                raise MCPServerError(
                    component=component,
                    operation=operation,
                    root_cause=f"{type(e).__name__}({e.operation}): {e.root_cause}",
                ) from e

        return wrapper

    return decorator


__all__ = ["wrap_data_source_error"]
