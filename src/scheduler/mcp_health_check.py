"""MCP Server 健康检查 job(A-7 阶段 6 · Round 2 E4)

设计权衡(见 docs/archive/known_limitations.md L-A7-*):

- stdio MCP 进程由 Claude Desktop 拉起 · 我们这边无法直接 spawn / 重启
- "挂了自动重启" 在 stdio 模式下实际是:检测异常 → 飞书告警 → 用户手动重启 Claude Desktop
- A-7 阶段:仅做"软健康检查"(检测 server.py 文件存在 + Claude Desktop 配置中含
  china-invest 4 server 入条)· 不真 spawn 子进程
- A-8 阶段(飞书接入后):若检测到异常 · 飞书告警让用户处理

⚠️ D-04(2026-06-16 全系统审计)· 治"假绿":本 job **只验文件存在 + cfg 注册 + 语法可解析**,
**不是 liveness ping**(stdio MCP 由 Claude Desktop 拉起 · scheduler 进程无法外部 ping 它们)。
- 加 `_check_server_syntax`(ast.parse 各 server.py)· 文件在但语法坏(改崩)旧检查仍报 OK →
  Claude Desktop spawn 必失败却 0 告警 = "假绿"。ast.parse 廉价(无 subprocess/无 import 副作用)。
- **数据级 liveness(server 真能拉到数)由 `mcp_data_probe`(03:00 真调 5 工具 · DEC-129 §11.4)
  覆盖**;每 server 的 `health_ping` 工具供 Cowork 侧真调。本 job 是配置/语法静态哨兵,不冒充 liveness。

调度:
- @scheduled_job interval=1min · 由 scheduler 主入口 import 时触发注册
- 也可直接 CLI 跑:`uv run python scripts/mcp_health_check.py`
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

from src.core.logging import get_logger
from src.feishu.alerts import alert_mcp_unhealthy
from src.scheduler.registry import scheduled_job

logger = get_logger("mcp")

ROOT = Path(__file__).resolve().parents[2]


# DEC-079 治本(2026-05-23 P0-12 · 真测 5/22 mcp_health_check 1434 次 fire 全 "all 4 servers configured")
# 真因:旧 hard-code MCP_SERVERS dict 真核只 4 个(china-market/hk-market/us-market/macro)·
#       真实 mcp-servers/ 目录 17 个 server.py · 13 个 server(holdings-read / query-decisions /
#       query-intraday / record-decision / record-intraday-analysis / alt-data / block-trade /
#       futures-market / level2-book / options-market / shareholder / eia / usda-nass)真核完全不监控 ·
#       launcher 缺失 / Claude Desktop cfg 缺失 都 0 alert
# 治本:动态扫 mcp-servers/*/server.py · 自动覆盖所有 server · 加 server 0 改动 cfg
def _discover_mcp_servers() -> dict[str, str]:
    """动态扫 mcp-servers/*/server.py · 返回 {name: relative_path}

    folder 命名约定:mcp-servers/<X>-mcp/server.py → MCP name `china-invest-<X>`

    例:
    - mcp-servers/china-market-mcp/server.py → china-invest-china-market
    - mcp-servers/holdings-read-mcp/server.py → china-invest-holdings-read
    - mcp-servers/eia-mcp/server.py → china-invest-eia

    跳过条件:
    - 目录不含 -mcp 后缀(防误 scan 其他文件夹)
    - server.py 不存在(空目录 / 误删)
    """
    mcp_servers_dir = ROOT / "mcp-servers"
    if not mcp_servers_dir.exists():
        return {}
    discovered: dict[str, str] = {}
    for folder in sorted(mcp_servers_dir.iterdir()):
        if not folder.is_dir():
            continue
        folder_name = folder.name
        if not folder_name.endswith("-mcp"):
            continue  # 跳过非 MCP 文件夹
        server_py = folder / "server.py"
        if not server_py.exists():
            continue  # 跳过空目录
        base = folder_name[: -len("-mcp")]  # strip "-mcp" 后缀
        mcp_name = f"china-invest-{base}"
        discovered[mcp_name] = f"mcp-servers/{folder_name}/server.py"
    return discovered


# 真核 module-level 缓存 · scheduler import 时 scan 1 次 · 后续 fire 复用
MCP_SERVERS: dict[str, str] = _discover_mcp_servers()


def _check_server_files() -> dict[str, bool]:
    """所有真核 server.py 启动器是否存在"""
    return {name: (ROOT / rel).exists() for name, rel in MCP_SERVERS.items()}


def _check_server_syntax() -> dict[str, bool]:
    """⚠️ D-04(2026-06-16 审计)· 各 server.py 能否 ast.parse(语法 OK)· 治"假绿"。

    旧检查只验文件存在 → 文件在但语法坏(改崩)仍报 OK · Claude Desktop spawn 必失败却 0 告警。
    ast.parse 廉价(无 subprocess / 无 import 副作用 / 1min 跑安全)· 捕获**语法级**损坏。
    (import 级断裂/数据级拉不动不在此层 · 由 mcp_data_probe 03:00 真调覆盖 · DEC-129 · 不冒充 liveness。)
    文件不存在 → False(由 _check_server_files 主报 launcher_missing · 此处不重复 alert)。
    """
    out: dict[str, bool] = {}
    for name, rel in MCP_SERVERS.items():
        path = ROOT / rel
        if not path.exists():
            out[name] = False
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8"))
            out[name] = True
        except (OSError, SyntaxError) as e:
            out[name] = False
            logger.error(
                f"mcp_health_check · {name} · server.py 语法/读取失败(改崩 · spawn 必失败)· "
                f"{type(e).__name__}: {e}"
            )
    return out


def _resolve_claude_desktop_config_paths() -> list[Path]:
    """跨 OS + MSIX 推断 Claude Desktop 配置文件路径(可能多个 · 取最先存在的有 mcpServers 的)

    Windows MSIX 包(Microsoft Store 装的)真 config 在 LOCALAPPDATA Packages 路径
    经典版 Claude Desktop 在 APPDATA · macOS 在 ~/Library/Application Support/

    2026-05-02 修复:用户用 MSIX 包 · 老逻辑只看 APPDATA 报 cfg_missing(误报)
    """
    import os
    import platform

    paths: list[Path] = []
    sys_name = platform.system()
    if sys_name == "Windows":
        # 🔴 2026-10-20 桌面应用把用户数据搬到 %LOCALAPPDATA%/Claude-Data/claude_*/(老目录只留搬走标记)⇒ 新位置最先
        from src.scheduler.funnel_jobs import claude_data_roots

        paths.extend(r / "claude_desktop_config.json" for r in claude_data_roots())
        # MSIX 真路径(搬家前)
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            paths.append(
                Path(local_app)
                / "Packages"
                / "Claude_pzs8sxrjxfjjc"
                / "LocalCache"
                / "Roaming"
                / "Claude"
                / "claude_desktop_config.json"
            )
        # 经典 APPDATA(fallback)
        appdata = os.environ.get("APPDATA")
        if appdata:
            paths.append(Path(appdata) / "Claude" / "claude_desktop_config.json")
    elif sys_name == "Darwin":
        paths.append(
            Path.home()
            / "Library"
            / "Application Support"
            / "Claude"
            / "claude_desktop_config.json"
        )
    return paths


def _check_claude_desktop_config() -> dict[str, bool | None]:
    """Claude Desktop 配置中是否含 4 个 china-invest 入条 · None = 未装

    遍历所有可能路径(MSIX + 经典)· 任一含 china-invest server 即 ok。
    """
    paths = _resolve_claude_desktop_config_paths()
    if not paths:
        return dict.fromkeys(MCP_SERVERS, None)

    aggregated: dict[str, bool] = dict.fromkeys(MCP_SERVERS, False)
    any_path_exists = False
    for cfg_path in paths:
        if not cfg_path.exists():
            continue
        any_path_exists = True
        try:
            with cfg_path.open("r", encoding="utf-8") as f:
                cfg = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        servers = cfg.get("mcpServers", {})
        for name in MCP_SERVERS:
            if name in servers:
                aggregated[name] = True

    if not any_path_exists:
        return dict.fromkeys(MCP_SERVERS, None)
    return dict(aggregated)


def _check_stale_cfg_entries() -> list[str]:
    """反方向:配置里的 `china-invest-*` 条目是否指向**不在册 / 不存在**的启动器(2026-10-03 升级质量复核收尾)。

    `_check_claude_desktop_config` 只问「在册的 server 有没有登记」;本函数问反方向「登记的条目还活不活」。
    🔴 实证(2026-10-03):批 9(DEC-265)把两份配置写成 5 条,13:13 桌面应用按**内存里的旧 17 条**整份回写
    (配置文件里同住 `preferences`,应用改任何偏好都会整份落盘)⇒ 12 条指向已搬 `_retired/` 的启动器;
    旧检查只报「ledger-read / external-markets 未登记」,看不见另 12 条死条目 —— 应用下次重启会逐个拉起失败。
    返回 `["<key>(cfg_stale)", …]`(去重 · 两份配置任一有即报)。
    """
    stale: set[str] = set()
    for cfg_path in _resolve_claude_desktop_config_paths():
        if not cfg_path.exists():
            continue
        try:
            with cfg_path.open("r", encoding="utf-8") as f:
                servers = json.load(f).get("mcpServers", {}) or {}
        except (json.JSONDecodeError, OSError):
            continue
        for key, entry in servers.items():
            if not key.startswith("china-invest-"):
                continue
            args = (entry or {}).get("args") or []
            launcher = Path(args[-1]) if args else None
            if key not in MCP_SERVERS or launcher is None or not launcher.exists():
                stale.add(key)
    return [f"{k}(cfg_stale)" for k in sorted(stale)]


def run_health_check() -> dict[str, dict]:
    """主检查 · 返回 {name: {file_ok, syntax_ok, claude_cfg_present}}(D-04:加 syntax_ok)

    file_ok:        True / False(server.py 文件存在)
    syntax_ok:      True / False(server.py 能 ast.parse · D-04 治"假绿":文件在但改崩仍报 OK)
    claude_cfg_present: True / False / None(未装 Claude Desktop)

    ⚠️ 本检查是**配置/语法静态哨兵 · 非 liveness ping**(stdio MCP 无法外部 ping · D-04 说明)·
    数据级 liveness 由 mcp_data_probe(03:00 真调)覆盖。A-8 阶段 5:异常调 alert_mcp_unhealthy 飞书告警。
    """
    file_status = _check_server_files()
    syntax_status = _check_server_syntax()
    cfg_status = _check_claude_desktop_config()
    report: dict[str, dict] = {}
    all_ok = True
    missing: list[str] = []
    for name in MCP_SERVERS:
        f_ok = file_status[name]
        s_ok = syntax_status[name]
        c_ok = cfg_status[name]
        report[name] = {"file_ok": f_ok, "syntax_ok": s_ok, "claude_cfg_present": c_ok}
        if not f_ok:
            logger.error(f"mcp_health_check · {name} · 启动器文件缺失:{ROOT / MCP_SERVERS[name]}")
            missing.append(f"{name}(launcher_missing)")
            all_ok = False
        elif not s_ok:
            # D-04 · 文件在但语法坏(_check_server_syntax 已 logger.error)· spawn 必失败 → 告警
            missing.append(f"{name}(syntax_broken)")
            all_ok = False
        elif c_ok is None:
            logger.warning(f"mcp_health_check · {name} · Claude Desktop 配置不存在(未装或路径异常)")
        elif c_ok is False:
            logger.error(
                f"mcp_health_check · {name} · Claude Desktop 配置缺该 server · "
                "跑 'uv run python scripts/sync_mcp_config_msix.py' 同步"
            )
            missing.append(f"{name}(cfg_missing)")
            all_ok = False
        else:
            logger.info(f"mcp_health_check · {name} · ok(file+syntax+cfg)")
    for item in _check_stale_cfg_entries():
        logger.error(
            f"mcp_health_check · {item} · Claude Desktop 配置条目指向不在册 / 不存在的启动器"
            "(退役 server 残留 · 应用重启会拉起失败)· 退出应用后跑 sync_mcp_config_msix.py 再开"
        )
        missing.append(item)
        all_ok = False
    if all_ok:
        logger.info(
            f"mcp_health_check · all {len(MCP_SERVERS)} servers file+syntax+cfg ok"
            "(配置/语法静态哨兵 · 非 liveness · 数据级 liveness 见 mcp_data_probe 03:00)"
        )
    else:
        # A-8 阶段 5 · 飞书告警(节流 1h · 不重复淹没)
        alert_mcp_unhealthy(missing)
    return report


@scheduled_job(
    trigger="interval",
    operation="mcp_health_check",
    # 🔴 2026-09-25 job 全面审计:本 job 只核「文件在 + cfg 注册 + ast 可解析」三个**静态**事实(见模块头 D-04),
    #    每分钟一次 = 1,440 次/日对着不变的文件跑,3 日日志里它一家占 3,270 行 job_start/job_end;
    #    静态事实分钟级变化只发生在部署那一刻,15 分钟发现窗对「Claude Desktop 拉起 MCP」这条路径零代价(数据级 liveness 归 03:00 `mcp_data_probe`)。
    minutes=15,
    trading_day_only=False,
)
def job_mcp_health_check() -> None:
    """scheduler 每分钟跑 · A-7 软健康检查(L-A7-* 限制说明 stdio 重启不可行)

    A-8 飞书接入后将在异常时告警用户。
    """
    run_health_check()


__all__ = ["MCP_SERVERS", "job_mcp_health_check", "run_health_check"]
