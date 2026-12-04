#!/usr/bin/env python
"""record-decision-mcp 启动器(DEC-065 Step 2 · 2026-05-10 ship · stdio 模式)

钦定真核(防回归铁律 11):
- DEC-065 钦定 system_redesign · Cowork-Native 架构
- master_plan_v2.md 第 16.1 节钦定 stdio MCP(系统侧 · 跟既有 11 同款)
- 跟 hk-market-mcp/server.py 同款风格(BUG 9 防 stdio 死锁 + chdir + sys.path)

真核启动:
- python mcp-servers/record-decision-mcp/server.py(stdio entry)
- 跟既有 11 启动器同款 · sync_mcp_config_msix.py 真核注册到 Claude Desktop
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ⚠️ BUG 9(2026-05-03)防 stdio MCP server 死锁(虽然 record_decision 不调 akshare ·
#    但 psycopg / pydantic 真核启动期可能写 stderr · 跟既有 11 server.py 同款防御)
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

from src.mcp_servers.record_decision import (  # noqa: E402
    build_record_decision_server,
    check_schema_code_parity_at_startup,
)


def main() -> None:
    check_schema_code_parity_at_startup()
    build_record_decision_server().run("stdio")


if __name__ == "__main__":
    main()
