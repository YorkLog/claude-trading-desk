#!/usr/bin/env python
"""external-markets-mcp 启动器(DEC-265 批 9 · 2026-10-03 · 跨市场与商品背景(futures / hk / us / macro 合并) · stdio 模式 · 同 hk-market-mcp 模板)"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ⚠️ BUG 9(2026-05-03)防 stdio MCP server 死锁 · 详见 china-market-mcp/server.py
os.environ["TQDM_DISABLE"] = "1"

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)  # Claude Desktop MSIX cwd fix

# ⚠️ `pending_work #545`(2026-09-10)· 必须在任何第三方 import 之前(`import pandas` 即触发
#    platform.machine() → CPython `_wmi` 线程,并发拉起时超时遗弃 → 关掉别人的句柄 →
#    ntdll 26100.9444 起在 `import pyarrow` 处以 0xC000070A 原生崩溃)· 机理与真栈见 guard 头注。
from src.core.win32_boot_guard import install_boot_guards, preload_native_extensions  # noqa: E402

install_boot_guards()
# ⚠️ 2026-10-16 · stdio 循环起来之后,工具里**首次** import numpy / pyarrow 会挂到 stdin 再来一行
#    (record_decision 每笔 ≈61 s 撞客户端 60 s 超时 · 丢卡)⇒ 必须在 run("stdio") 之前于主线程预载 · 见 guard 第三道头注
preload_native_extensions()

# ⚠️ BUG 9 · fd 级 redirect stderr 期间 eager import akshare(防 stdio pipe 死锁)
_saved_stderr_fd = os.dup(2)
_devnull_fd = os.open(os.devnull, os.O_WRONLY)
os.dup2(_devnull_fd, 2)
try:
    import akshare as _ak  # noqa: F401
finally:
    os.dup2(_saved_stderr_fd, 2)
    os.close(_devnull_fd)
    os.close(_saved_stderr_fd)

from src.mcp_servers.external_markets import build_external_markets_server  # noqa: E402


def main() -> None:
    build_external_markets_server().run("stdio")


if __name__ == "__main__":
    main()
