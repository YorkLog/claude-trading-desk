"""MCP 版本漂移哨兵:源码改了但进程没重启 = 改动在真调里看不见(批7 5.9 · 2026-08-10)

⚠️ 批7 钦定(2026-08-10)· 重大变更需用户当场拍板 · 不允许凭感觉删除

## 治什么(2026-08-09/10 这一轮连撞三次)
MCP server 是 **Cowork app 以 stdio 子进程拉起**的 —— 改完 `src/mcp_servers/*.py`,
**Cowork 不重启就还跑旧代码**。而 Cowork 侧的 LLM 调用会**正常返回**(旧行为),
不报任何错 ⇒ 「改动生效了没有」在真调里**完全看不见**。
本轮实测撞了三次:补 `query_rule_budget`、改 `query_analogy` 退役标、加闸门19 ——
每次都得人肉比对「进程启动时间 vs 最后一次源码改动时间」再提醒用户重启。
铁律35 的「原子部署单元」写了这一步,但**没有任何东西在自动核对**。

## 判据(纯机械 · 0 LLM)
    源码面最新 mtime  >  MCP 进程最早启动时间   ⇒  漂移
源码面 = `src/mcp_servers/*.py`(23 个)+ `mcp-servers/*/server.py` + `src/db/*.py`
(MCP 真 import 它们 —— 只看 `src/mcp_servers` 会漏掉「改了 `src/db/pending_work.py`
但没重启」这一类,而本轮的批5 正是这一类)。

## 🔴 源码面 = MCP 入口的**静态 import 闭包**(2026-10-11 检查优化官 · 取代四个目录通配)
原判据只看 `src/mcp_servers` / `mcp-servers/*/server.py` / `src/db` / `src/core` 四个通配 —— 现查闭包:MCP 真加载的
`src` 模块里 **77 个不在这四处**(`src/fetch` 45 · `src/analytics` 9 · `src/feishu` 6 …,如 `fetch/profit_guard.py` /
`analytics/position_sizing.py`),改了它们本仪器照报 ok = 「以为不用重启」的假绿(与批 5 漏 `src/db`、第 6 批漏
`src/core` 同一个病,第三次);反过来通配里有不被任何 MCP 加载的文件,改了也报。⇒ 从五个 `server.py` 出发按 AST
走 `import` / `from … import`(含函数体内的延迟 import 与 `__import__("src.…")` / `importlib.import_module("src.…")`
字面量)求闭包,只认闭包里的文件;解析失败或闭包异常小 ⇒ 退回四个通配(宁可多报不漏报)。

## 🔴 进程口径(2026-10-03 升级质量复核实测订正)
MCP server 由 **Claude 桌面应用启动时**按 `claude_desktop_config.json` 拉起,**全部 Code 会话(含九条定时任务)共享**;
会话结束不会换进程,新会话也不会起新进程 ⇒ **源码改了必须完全退出桌面应用再开**才生效。
(2026-10-03 实测:68 个 MCP 进程(17 × 4)全部起于 10-02 13:53 应用启动;其后 10-03 02:02 / 11:2x 的定时会话、12:03 与 13:13 新开的 Code 会话都没有起新进程,13:13 那场看到的仍是批 9 之前的旧工具面。DEC-258 / DEC-264 写的「每场会话新起子进程 · 下一场即新」不成立,已在两份档案加订正横幅。)
⇒ 19:50 报的意义回到原样:**今晚的链子会用旧代码**,要赶在 23:50 前(夜链主干 00:01 起跑)重启应用。
⚠️ 应用运行中会按内存里的旧配置整份回写 config(同文件住 `preferences`)⇒ 改了 server 拓扑要「先退出 → 再 sync → 再开」(`mcp_health_check` cfg_stale 盯这一路)。

## 为什么不自动重启
红线 8 禁 Claude 无头自动化;且 MCP 由 Claude 桌面应用托管,重启是用户的动作(红线 8 + 铁律35)。
⇒ 本哨兵**只报不动**,把「该重启了」变成机器说的话,不再靠人记。
"""

from __future__ import annotations

import ast
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import as_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("mcp")

ROOT = Path(__file__).resolve().parents[2]

# 退路:import 闭包求不出时才用(漏 src/db 就会漏掉批5 那一类改动 —— 见模块头)
# 🔴 2026-09-26 第 6 批 W3 补 `src/core/*.py`:`record_decision` import 了 `src.core.coverage_keys`(闸门 20b 合法键)/
#    `const_probe` / `exceptions` / `secrets`;本批改了 coverage_keys 而本仪器仍报 ok(newest = hold_terminal 00:46)——
#    漏一个目录就是一次「以为不用重启」的假绿(与批 5 漏 src/db 同型)。
_SOURCE_GLOBS = (
    "src/mcp_servers/*.py",
    "mcp-servers/*/server.py",
    "src/db/*.py",
    "src/core/*.py",
)

# 进程识别:Cowork 以 `<venv>/python.exe <repo>/mcp-servers/<name>/server.py` 拉起
_PROC_MARKER = "mcp-servers"

_PS_CMD = "; ".join(
    [
        "$d = @(); $h = @()",
        "try { $p = @(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" -EA Stop);"
        " $h = @($p | Where-Object { $_.CommandLine -like '*mcp-servers*' } | ForEach-Object { $_.CreationDate });"
        " if ($h.Count -eq 0) { $d += ('cim: py=' + $p.Count + ' cmdline_null=' + @($p | Where-Object { -not $_.CommandLine }).Count) } }"
        " catch { $d += ('cim: ' + $_.Exception.Message) }",
        "if ($h.Count -eq 0) { try { $w = @(Get-WmiObject Win32_Process -Filter \"Name='python.exe'\" -EA Stop);"
        " $h = @($w | Where-Object { $_.CommandLine -like '*mcp-servers*' } |"
        " ForEach-Object { [Management.ManagementDateTimeConverter]::ToDateTime($_.CreationDate) });"
        " if ($h.Count -eq 0) { $d += ('wmi: py=' + $w.Count + ' cmdline_null=' + @($w | Where-Object { -not $_.CommandLine }).Count) } }"
        " catch { $d += ('wmi: ' + $_.Exception.Message) } }",
        "if ($h.Count -eq 0) { try { $a = @(Get-CimInstance Win32_Process -EA Stop);"
        " $c = @($a | Where-Object { $_.Name -eq 'claude.exe' } | ForEach-Object { $_.ProcessId });"
        " $k = @($a | Where-Object { $_.Name -eq 'python.exe' -and ($c -contains $_.ParentProcessId) });"
        " $h = @($k | ForEach-Object { $_.CreationDate });"
        " $d += ('parent: claude.exe=' + $c.Count + ' python_children=' + $k.Count + ' (cmdline unreadable, matched by parent; desktop app likely elevated)') }"
        " catch { $d += ('parent: ' + $_.Exception.Message) } }",
        "$h | ForEach-Object { $_.ToString('yyyy-MM-ddTHH:mm:ss') }",
        "if ($d.Count -gt 0) { [Console]::Error.WriteLine(($d -join ' | ')) }",
    ]
)


#: 闭包少于这么多个文件 ⇒ 当作求闭包失败退回通配(五个 server.py 自己就占 5 个 · 现查 @10-11 约 190 个)
_CLOSURE_MIN_FILES = 20
_ENTRY_GLOB = "mcp-servers/*/server.py"


def _module_path(root: Path, mod: str) -> Path | None:
    """`src.a.b` → `src/a/b.py` 或 `src/a/b/__init__.py` · 不存在(第三方 / 符号名)返 None."""
    base = root.joinpath(*mod.split("."))
    for cand in (base.with_suffix(".py"), base / "__init__.py"):
        if cand.is_file():
            return cand
    return None


def _src_imports(tree: ast.AST) -> set[str]:
    """一个文件里出现的全部 `src.*` 模块名(含函数体内延迟 import 与字面量 `__import__` / `import_module`)."""
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            out.add(n.module)
            out.update(f"{n.module}.{a.name}" for a in n.names)
        elif isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant):
            fn = n.func
            name = (
                fn.id
                if isinstance(fn, ast.Name)
                else fn.attr
                if isinstance(fn, ast.Attribute)
                else ""
            )
            if name in ("__import__", "import_module") and isinstance(n.args[0].value, str):
                out.add(n.args[0].value)
    return {m for m in out if m == "src" or m.startswith("src.")}


def mcp_import_closure(root: Path = ROOT) -> set[Path] | None:
    """从 `mcp-servers/*/server.py` 出发的静态 import 闭包(仓内文件)· 解析失败 ⇒ None(调用方退回通配)."""
    stack = sorted(root.glob(_ENTRY_GLOB))
    seen: set[Path] = set()
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError) as e:
            logger.warning(
                f"mcp_version_drift · 闭包解析失败 {p.name} · {type(e).__name__}: {e!s:.80} · 退回通配"
            )
            return None
        for mod in _src_imports(tree):
            q = _module_path(root, mod)
            if q is not None and q not in seen:
                stack.append(q)
    return seen


def source_files(root: Path = ROOT) -> list[Path]:
    """本仪器看的源码面:import 闭包;闭包求不出 / 异常小 ⇒ 四个通配(宁可多报不漏报)."""
    closure = mcp_import_closure(root)
    if closure is not None and len(closure) >= _CLOSURE_MIN_FILES:
        return sorted(closure)
    return sorted({p for pattern in _SOURCE_GLOBS for p in root.glob(pattern)})


def newest_source_mtime() -> tuple[datetime, str] | None:
    """源码面最新改动 (时间, 文件名) · 无文件返 None"""
    best: tuple[float, str] | None = None
    for p in source_files(ROOT):
        m = p.stat().st_mtime
        if best is None or m > best[0]:
            best = (m, str(p.relative_to(ROOT)))
    return (datetime.fromtimestamp(best[0]), best[1]) if best else None


def _code_fingerprint(text: str) -> str | None:
    """去掉注释与 docstring 后的语法树指纹 · 解析不了 ⇒ None(调用方按变了算)."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree)


def _git_text(root: Path, *args: str) -> str | None:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        creationflags=creationflags,
    )
    return proc.stdout if proc.returncode == 0 else None


def newest_semantic_source(since: datetime, root: Path = ROOT) -> tuple[datetime, str] | None:
    """进程启动之后**代码真变了**的最新模块 (时间, 文件名) · 只改注释 / docstring 的不算 · 没有 ⇒ None.

    🔴 AST 指纹(设计稿 E1 · 2026-11-01):按 mtime 比,任何一次合入都算「跑旧代码」⇒ `p0_now:drift` 连续 16 天同文案 = 没有告警。
    git 查不出启动时的版本 ⇒ 退回 mtime(宁可多报不漏报)。
    """
    base = _git_text(
        root, "rev-list", "-1", f"--before={since.isoformat(timespec='seconds')}", "HEAD"
    )
    base = (base or "").strip()
    fallback = newest_source_mtime()
    if not base:
        return fallback
    best: tuple[float, str] | None = None
    for p in source_files(root):
        mtime = p.stat().st_mtime
        if datetime.fromtimestamp(mtime) <= since:
            continue
        rel = str(p.relative_to(root)).replace("\\", "/")
        old = _git_text(root, "show", f"{base}:{rel}")
        try:
            same = (
                old is not None
                and (fp := _code_fingerprint(old)) is not None
                and fp == _code_fingerprint(p.read_text(encoding="utf-8"))
            )
        except OSError:
            same = False
        if not same and (best is None or mtime > best[0]):
            best = (mtime, rel)
    return (datetime.fromtimestamp(best[0]), best[1]) if best else None


def _enum_once() -> tuple[list[datetime], str]:
    """跑一次 WMI 枚举 ⇒ (启动时刻列表, 空结果时的诊断串)."""
    try:
        proc = subprocess.run(  # noqa: S603 · 固定命令 · 无外部输入
            ["powershell", "-NoProfile", "-Command", _PS_CMD],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except Exception as e:  # noqa: BLE001 · 哨兵取数失败不阻断 scheduler
        return [], f"{type(e).__name__}: {e!s:.160}"
    out: list[datetime] = []
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(datetime.fromisoformat(line))
        except ValueError:
            continue
    diag = (
        ""
        if out
        else f"rc={proc.returncode} · stderr={(proc.stderr or '').strip()[:200]!r} · stdout_lines={len((proc.stdout or '').splitlines())}"
    )
    if out and (proc.stderr or "").strip():
        # CIM 空、WMI 兜底取到 ⇒ 结果可用,但「CIM 为什么空」要留痕(下次复现时对得上)
        logger.warning(
            f"mcp_version_drift · 首选枚举为空、兜底取到 {len(out)} 个 · {(proc.stderr or '').strip()[:200]}"
        )
    return out, diag


#: 最近一次枚举为空时的诊断(rc / stderr)· 进 19:50 那行告警
LAST_ENUM_DIAG: str = ""


def mcp_process_starts() -> list[datetime]:
    """全部 MCP 进程的启动时刻(Windows WMI · psutil 未装)· 取不到返空.

    🔴 2026-10-12 19:50:scheduler 里这一查返空 ⇒ 报「枚举不到 MCP 进程」,而 20 个 MCP 进程都在
    (同一条 PowerShell 在 Code 会话里、以及从应用进程树外由 WMI 拉起都能枚举到),当晚 MCP 其实在跑旧代码 ——
    一次真漂移被报成了「判不出」。复现不出空的原因 ⇒ 空了重试一次,仍空就把 rc / stderr 带进告警,下次能看见为什么。
    """
    global LAST_ENUM_DIAG  # noqa: PLW0603 · 诊断串只给同模块那行告警读
    out, diag = _enum_once()
    if not out:
        import time as _t

        _t.sleep(3)
        out, diag2 = _enum_once()
        diag = f"第 1 次 {diag} ∣ 重试 {diag2}" if not out else ""
    LAST_ENUM_DIAG = diag
    return out


@scheduled_job(
    trigger="cron",
    operation="mcp_version_drift",
    trading_day_only=False,
    hour=19,
    minute=50,
    misfire_grace_time=1800,
)
def job_mcp_version_drift() -> dict[str, Any]:
    """MCP 源码改了但进程没重启 → 告警(每天 19:50 · 排在 20:08 证据包与 20:30 裁决庭之前)

    19:50 这个时点是刻意的:**当晚的链子还没开始跑**,此时报出来还来得及重启;
    放在链子跑完之后报,等于告诉你「今晚那些决策用的是旧代码」。

    ⚠️ **只报不动**(红线 8 禁无头自动化 · MCP 由 Claude 桌面应用托管,重启是用户的动作)。
    """
    src = newest_source_mtime()
    starts = mcp_process_starts()
    if src is None:
        logger.warning("mcp_version_drift · 源码面 0 文件 · 跳过(路径可能变了,该查)")
        return {"status": "no_source"}
    if not starts:
        # 取不到进程 = 可能 Cowork 没开,也可能枚举失败 —— 两者都不该静默
        logger.warning(
            f"mcp_version_drift · 枚举不到 MCP 进程(桌面应用没开 · 或枚举失败 —— 应用开着时进程常驻)· "
            f"源码最新 {src[1]} @北京 {as_cn(src[0]):%Y-%m-%d %H:%M} · 诊断 {LAST_ENUM_DIAG or '—'}"
        )
        return {"status": "no_process", "newest_source": src[1], "enum_diag": LAST_ENUM_DIAG}
    earliest = min(starts)
    src = newest_semantic_source(earliest) or (src[0] if src[0] <= earliest else earliest, src[1])
    drift = src[0] > earliest
    payload = {
        "status": "drift" if drift else "ok",
        "newest_source": src[1],
        "newest_source_at": src[0].isoformat(timespec="seconds"),
        "earliest_proc_at": earliest.isoformat(timespec="seconds"),
        "proc_n": len(starts),
    }
    if drift:
        lag_min = (src[0] - earliest).total_seconds() / 60
        logger.error(
            f"🔴 mcp_version_drift · **MCP 跑的是旧代码** · "
            f"源码 {src[1]} 改于北京 {as_cn(src[0]):%m-%d %H:%M},而 {len(starts)} 个 MCP 进程最早启动于 "
            f"{as_cn(earliest):%m-%d %H:%M}(落后 {lag_min:.0f} 分钟)· "
            f"⇒ MCP 进程由桌面应用启动时拉起、全部 Code 会话(含定时任务)共享,**今晚链子会用旧代码**;"
            f"完全退出 Claude 桌面应用再开才生效(改了 server 拓扑:先退出 → 跑 sync_mcp_config_msix.py → 再开)"
        )
    else:
        logger.info(
            f"mcp_version_drift · ok · {len(starts)} 进程 · "
            f"最早启动北京 {as_cn(earliest):%m-%d %H:%M} ≥ 源码 {as_cn(src[0]):%m-%d %H:%M}"
        )
    return payload


__all__ = [
    "job_mcp_version_drift",
    "mcp_import_closure",
    "mcp_process_starts",
    "newest_source_mtime",
    "source_files",
]
