#!/usr/bin/env python
"""china-market-mcp 启动器(A-7 阶段 6 · DEC-013 stdio 模式)

由 Claude Desktop 通过 stdio 拉起 · `mcp_servers.json` 指向本文件。
启动方式:
    python C:/trading-desk/mcp-servers/china-market-mcp/server.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ⚠️ BUG 9(2026-05-03)防 stdio MCP server 死锁
# 真因:lazy import akshare 时 · ak 内部写 stderr · stdio pipe buffer 满 ·
# 整个 import 死锁 30 秒(Cowork tab 触发 -32001 timeout)
# 修复:① 设 TQDM_DISABLE=1 禁 tqdm · ② fd 级 redirect stderr 期间 eager import ak ·
#       完成后恢复 stderr · 让 logger 正常写。
# 详见 src/mcp_servers/_helpers.py ak_call + scripts/test_mcp_stdio_client.py 真测验证
os.environ["TQDM_DISABLE"] = "1"

# 把项目根加入 sys.path · 让 `from src.mcp_servers.china_market import ...` 可解析
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# Claude Desktop MSIX cwd fix
os.chdir(ROOT)

# ⚠️ `pending_work #545`(2026-09-10)· 必须在任何第三方 import 之前(`import pandas` 即触发
#    platform.machine() → CPython `_wmi` 线程,并发拉起时超时遗弃 → 关掉别人的句柄 →
#    ntdll 26100.9444 起在 `import pyarrow` 处以 0xC000070A 原生崩溃)· 机理与真栈见 guard 头注。
from src.core.win32_boot_guard import install_boot_guards, preload_native_extensions  # noqa: E402

install_boot_guards()
# ⚠️ 2026-10-16 · stdio 循环起来之后,工具里**首次** import numpy / pyarrow 会挂到 stdin 再来一行
#    (record_decision 每笔 ≈61 s 撞客户端 60 s 超时 · 丢卡)⇒ 必须在 run("stdio") 之前于主线程预载 · 见 guard 第三道头注
preload_native_extensions()

# ⚠️ BUG 9 · fd 级 redirect stderr → devnull 期间 eager import akshare(防死锁)
_saved_stderr_fd = os.dup(2)
_devnull_fd = os.open(os.devnull, os.O_WRONLY)
os.dup2(_devnull_fd, 2)
try:
    import akshare as _ak  # noqa: F401 · eager import 让 30s import 在启动期发生
finally:
    os.dup2(_saved_stderr_fd, 2)
    os.close(_devnull_fd)
    os.close(_saved_stderr_fd)

from src.mcp_servers.china_market import build_china_market_server  # noqa: E402


def main() -> None:
    server = build_china_market_server()
    server.run("stdio")


if __name__ == "__main__":
    main()
