#!/usr/bin/env python
"""[DEPRECATED 2026-05-31] 同步 4 个 MCP server 到 Claude Desktop 配置(A-7 阶段 6 · DEC-013)

⚠️ 本脚本已废弃 · 仅注册 4 个 server · merge_config 会先删全部 china-invest-* 再写回
   → 误跑会把现有 18 个 MCP 砍到 4 个。真权威 = scripts/sync_mcp_config_msix.py。
   main() 已加 hard guard 封死执行路径 · 函数定义保留供 tests/unit/test_mcp_lifecycle.py import。

Windows 配置位置:`%APPDATA%\\Claude\\claude_desktop_config.json`
macOS 配置位置:  `~/Library/Application Support/Claude/claude_desktop_config.json`

行为:
- 若配置文件已存在 · merge 模式:保留 mcpServers 里其他 server · 仅更新 4 个 china-invest server
- 若不存在 · 写入新文件
- 若父目录不存在(用户未装 Claude Desktop)· 报错退出 · 不主动建目录

用法:
    uv run python scripts/sync_mcp_config.py              # 同步配置
    uv run python scripts/sync_mcp_config.py --dry-run    # 只打印 · 不写
    uv run python scripts/sync_mcp_config.py --print-path # 仅输出目标路径

反偷懒:
- python.exe 路径用 sys.executable(当前 venv)· 避免用户换机时硬编码失效
- server.py 路径绝对 · 用 Path.resolve() 防 cwd 漂移
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.exceptions import ConfigError  # noqa: E402

# 4 个 MCP server 配置(name → 启动器路径)
# 🔴 DEC-265 批 9(2026-10-03):本脚本早已废弃(main 封死),这份清单只剩 `tests/unit/test_mcp_lifecycle.py` 夹具在用 ——
#    改为引用唯一清单 `src.mcp_servers.CANONICAL_LAUNCHERS`(5 个合并 server),不再抄 legacy 4 条
from src.mcp_servers import CANONICAL_LAUNCHERS  # noqa: E402

_MCP_SERVERS: dict[str, str] = dict(CANONICAL_LAUNCHERS)


def claude_desktop_config_path() -> Path:
    """根据 OS 推断 Claude Desktop 配置路径"""
    sys_name = platform.system()
    if sys_name == "Windows":
        appdata = os.environ.get("APPDATA")
        if not appdata:
            raise ConfigError(
                component="scripts/sync_mcp_config",
                operation="resolve_path",
                root_cause="Windows 环境变量 %APPDATA% 不存在",
            )
        return Path(appdata) / "Claude" / "claude_desktop_config.json"
    if sys_name == "Darwin":
        home = Path.home()
        return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    raise ConfigError(
        component="scripts/sync_mcp_config",
        operation="resolve_path",
        root_cause=f"不支持的 OS '{sys_name}' · Claude Desktop 仅 Win / macOS",
    )


def build_mcp_servers_block(project_root: Path, python_exe: Path) -> dict[str, dict]:
    """生成 mcpServers dict · 4 个 china-invest server 入条"""
    block: dict[str, dict] = {}
    for name, rel_path in _MCP_SERVERS.items():
        server_path = (project_root / rel_path).resolve()
        if not server_path.exists():
            raise ConfigError(
                component="scripts/sync_mcp_config",
                operation="build_block",
                root_cause=f"MCP 启动器不存在: {server_path}",
            )
        block[name] = {
            "command": str(python_exe),
            "args": [str(server_path)],
        }
    return block


def merge_config(existing: dict, new_block: dict[str, dict]) -> dict:
    """merge 模式 · 保留其他 server · 仅更新 china-invest 4 个"""
    out = dict(existing) if existing else {}
    servers = dict(out.get("mcpServers", {}))
    # 删旧的 china-invest- 前缀 server(防止改名遗留)
    for k in list(servers.keys()):
        if k.startswith("china-invest-"):
            del servers[k]
    # 加新的
    servers.update(new_block)
    out["mcpServers"] = servers
    return out


def _detect_python_exe() -> Path:
    """venv Python 解释器路径 · sys.executable"""
    return Path(sys.executable).resolve()


def main() -> int:
    # ⚠️ DEPRECATED(2026-05-31 审计治本)· 本脚本仅注册 4 个 server · merge_config 会先删全部
    #    china-invest-* 前缀再写回 → 误跑会把现有 18 个 MCP 砍到 4 个(前台 Cowork MCP 大面积消失)。
    #    真权威 = scripts/sync_mcp_config_msix.py(18 server · MSIX 真路径 + 双写)。
    #    函数定义保留(tests/unit/test_mcp_lifecycle.py 仍 import 测试)· 仅封死写配置执行路径。
    print(
        "[DEPRECATED] scripts/sync_mcp_config.py 已废弃 · 仅 4 server · 误跑会把 18 个 MCP 砍到 4 个"
    )
    print("[DEPRECATED] 请改用: uv run python scripts/sync_mcp_config_msix.py")
    return 1
    # ---- 以下为 DEC-013 原始 4-server 同步逻辑 · 已被上方 guard 封死 · 保留供历史参考 ----
    parser = argparse.ArgumentParser(description="同步 china-invest MCP 到 Claude Desktop")
    parser.add_argument("--dry-run", action="store_true", help="只打印 · 不写文件")
    parser.add_argument("--print-path", action="store_true", help="只输出目标路径")
    args = parser.parse_args()

    target = claude_desktop_config_path()
    if args.print_path:
        print(str(target))
        return 0

    python_exe = _detect_python_exe()
    print(f"[info] python exe: {python_exe}")
    print(f"[info] project root: {ROOT}")
    print(f"[info] target config: {target}")

    if not target.parent.exists():
        print(f"[error] Claude Desktop 配置目录不存在: {target.parent}")
        print("[error] 请先安装 Claude Desktop 并启动一次 · 或手动创建该目录")
        return 1

    # 加载现有配置 · 不存在则空 dict
    existing: dict = {}
    if target.exists():
        try:
            with target.open("r", encoding="utf-8") as f:
                existing = json.load(f)
        except json.JSONDecodeError as e:
            print(f"[warn] 现有配置解析失败 · 备份后重写: {e}")
            backup = target.with_suffix(".json.bak")
            target.rename(backup)
            print(f"[warn] 备份到 {backup}")

    new_block = build_mcp_servers_block(ROOT, python_exe)
    merged = merge_config(existing, new_block)

    print("[info] 将写入的 mcpServers 块:")
    print(json.dumps({"mcpServers": new_block}, indent=2, ensure_ascii=False))

    if args.dry_run:
        print("[dry-run] 不写文件 · 退出")
        return 0

    # 原子写:tmp + rename
    tmp = target.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)
    tmp.replace(target)
    print(f"[ok] 已写入 {target}")
    print("[next] 重启 Claude Desktop 让新配置生效")
    return 0


if __name__ == "__main__":
    sys.exit(main())
