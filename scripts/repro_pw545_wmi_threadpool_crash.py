#!/usr/bin/env python
"""`pending_work #545` 复现器 · 并发拉起 17 个 MCP 包装器,数 0xC000070A 崩溃(2026-09-10 建).

## 它证明什么

Windows 2026-09 累积更新(ntdll 10.0.26100.9444)之后,**并发**拉起 ≥15 个会 import pandas / pyarrow
的 Python 进程,约半数在 `import pyarrow` 处以 STATUS_THREADPOOL_HANDLE_EXCEPTION 原生崩溃。
机理(VEH 真栈,见 `src/core/win32_boot_guard.py` 第二道守卫头注):
`import pandas` → `platform.machine()` → CPython `_wmi.exec_query` 并发下 100ms 超时**遗弃工作线程**
→ 该线程按已失效的栈上 struct 去 `CloseHandle` 别人的句柄 → `arrow.dll` 静态初始化里 bcrypt
`RegisterWaitForSingleObjectEx` 拿到坏句柄 → 新 ntdll `TpSetWaitEx` 抛致命异常。

## 怎么用

    uv run python scripts/repro_pw545_wmi_threadpool_crash.py                 # 生产形态(守卫已装)· 期望 0 崩
    uv run python scripts/repro_pw545_wmi_threadpool_crash.py --without-guard # 反向自测:关掉守卫 · 期望有崩

- 应用外复现记录(2026-09-10 · 守卫前 · 应用环境块):10/17 · 7/17 · 9/17,本脚本 `--without-guard
  --app-like-env --rounds 3` 实测 3/17 · 9/17 · 5/17;守卫后同形态 0/17(两次)。
- 崩溃是竞态,`--without-guard` 一轮不崩不代表病没了,跑 `--rounds 3`;🔴 **反向自测要带 `--app-like-env`**:
  用本 shell 完整环境块那一轮 0/17(1 次),用应用那 17 个变量的最小环境块才稳定复现 ——
  差别不在 WMI 有没有被调(两种形态都调),在拉起时序;别拿「本 shell 没崩」当病好了。
- 判据来源两处:子进程退出码(0xC000070A)+ `C:\\ProgramData\\Microsoft\\Windows\\WER\\ReportArchive`
  下 `AppCrash_python.exe_*` 目录数增量(WER 目录数有滞后,以退出码为准)。
- 拉起条件尽量贴近 Claude Desktop:`CREATE_NO_WINDOW` + 三管道 + 发 initialize/initialized;
  `--app-like-env` 复刻应用拉起 MCP 子进程时的 17 个变量(2026-09-10 读活实例 PEB 实测)。

⚠️ 本脚本只读:不改任何文件、不写库;每轮约 17 × 300MB 内存、30 秒。
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time
from pathlib import Path

# 本脚本不 import src(它要在守卫之外观察),所以自己带这一句(DEC-204 · 控制台 GBK 打 ✓/✗ 会炸)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

ROOT = Path(__file__).resolve().parents[1]
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
_APP_ENV_KEYS = (
    "APPDATA",
    "HOMEDRIVE",
    "HOMEPATH",
    "LOCALAPPDATA",
    "LOGONSERVER",
    "NO_PROXY",
    "PATH",
    "PROCESSOR_ARCHITECTURE",
    "PROGRAMFILES",
    "SYSTEMDRIVE",
    "SYSTEMROOT",
    "TEMP",
    "TQDM_DISABLE",
    "USERDOMAIN",
    "USERNAME",
    "USERPROFILE",
    "WINDIR",
)
WER_GLOB = r"C:\ProgramData\Microsoft\Windows\WER\ReportArchive\AppCrash_python.exe_*"
STATUS_THREADPOOL_HANDLE_EXCEPTION = 0xC000070A
CREATE_NO_WINDOW = 0x08000000

_INIT = (
    json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 0,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "repro-pw545", "version": "0"},
            },
        }
    )
    + "\n"
).encode()
_INITED = (json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n").encode()


def _wer_count() -> int:
    return len(glob.glob(WER_GLOB))


def run_round(
    hold_s: float, without_guard: bool, app_like_env: bool = False
) -> tuple[int, int, list[tuple[str, str]]]:
    """拉一轮 · 返回 (崩溃数, 总数, [(server, 退出码文本)])。"""
    if app_like_env:
        upper = {k.upper(): v for k, v in os.environ.items()}
        env = {k: upper[k] for k in _APP_ENV_KEYS if k in upper}
        env.setdefault("TQDM_DISABLE", "1")
    else:
        env = dict(os.environ)
    if without_guard:
        env["CHINA_INVEST_DISABLE_BOOT_GUARDS"] = "1"
    servers = sorted(ROOT.glob("mcp-servers/*-mcp/server.py"))
    w0 = _wer_count()
    procs = [
        (
            s.parent.name,
            subprocess.Popen(  # noqa: S603 · 固定的仓内包装器路径,无外部输入
                [str(VENV_PY), str(s)],
                cwd=ROOT,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            ),
        )
        for s in servers
    ]
    time.sleep(0.8)
    for _name, p in procs:
        try:
            assert p.stdin is not None
            p.stdin.write(_INIT + _INITED)
            p.stdin.flush()
        except OSError:
            pass
    time.sleep(hold_s)
    for _name, p in procs:
        try:
            assert p.stdin is not None
            p.stdin.close()
        except OSError:
            pass
    rows: list[tuple[str, str]] = []
    crashed = 0
    for name, p in procs:
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            rows.append((name, "TIMEOUT->killed"))
            continue
        code = p.returncode & 0xFFFFFFFF
        if code == STATUS_THREADPOOL_HANDLE_EXCEPTION:
            crashed += 1
            rows.append((name, "0xC000070A ✗"))
        else:
            rows.append((name, f"{code:#x}" if code else "0 ✓"))
    time.sleep(2)
    wer_delta = _wer_count() - w0
    rows.append(("(WER python 报告目录增量)", str(wer_delta)))
    return crashed, len(procs), rows


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--hold", type=float, default=12.0, help="握手后保持秒数(退出路径也在崩溃面内)")
    ap.add_argument(
        "--without-guard", action="store_true", help="反向自测:关掉 win32_boot_guard 两道守卫"
    )
    ap.add_argument(
        "--app-like-env",
        action="store_true",
        help="用 Claude Desktop 那 17 个变量的最小环境块拉起(复现三轮都是这个形态)",
    )
    args = ap.parse_args()
    if not sys.platform.startswith("win"):
        print("只在 Windows 有意义")
        return 2
    total_crashed = 0
    for r in range(1, args.rounds + 1):
        crashed, n, rows = run_round(args.hold, args.without_guard, args.app_like_env)
        total_crashed += crashed
        mode = "守卫关闭(反向自测)" if args.without_guard else "生产形态(守卫已装)"
        mode += " · 应用环境块" if args.app_like_env else " · 本 shell 环境块"
        print(f"── 第 {r} 轮 · {mode} · 崩溃 {crashed}/{n}")
        for name, code in rows:
            print(f"   {name:34s} {code}")
    if args.without_guard:
        print(
            "结论:"
            + (
                "病仍可复现(守卫是必要的)"
                if total_crashed
                else "本次没崩 —— 竞态,建议 --rounds 3 再判"
            )
        )
        return 0
    print(
        "结论:"
        + (
            "✅ 守卫生效,0 崩"
            if total_crashed == 0
            else f"❌ 守卫下仍崩 {total_crashed} 次,#545 未治好"
        )
    )
    return 1 if total_crashed else 0


if __name__ == "__main__":
    raise SystemExit(main())
