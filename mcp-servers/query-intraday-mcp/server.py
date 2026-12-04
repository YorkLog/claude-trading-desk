#!/usr/bin/env python
"""query-intraday-mcp 启动器(DEC-068 Batch 2 · 2026-05-16 ship · stdio 模式)

钦定(防回归铁律 11):
- DEC-068 Batch 2 钦定(2026-05-14 v4 redesign 第 6 章 ship plan)
- master_plan_v2.md 第 16.1 节钦定 stdio MCP(系统侧 · 跟既有 15 同款)
- 跟 query-decisions-mcp/server.py 同款风格(BUG 9 防 stdio 死锁 + chdir + sys.path)

启动:
- python mcp-servers/query-intraday-mcp/server.py(stdio entry)
- 跟既有 15 启动器同款 · sync_mcp_config_msix.py 注册到 Claude Desktop
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ⚠️ BUG 9(2026-05-03)防 stdio MCP server 死锁(虽然 query_intraday 不调 akshare ·
#    但 psycopg / pydantic 启动期可能写 stderr · 跟既有 15 server.py 同款防御)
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

from src.mcp_servers.query_intraday import build_query_intraday_server  # noqa: E402


def main() -> None:
    build_query_intraday_server().run("stdio")


if __name__ == "__main__":
    main()
