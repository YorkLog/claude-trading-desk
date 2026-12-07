#!/usr/bin/env python
"""机器级 WMI 旁路守卫安装器 · `pending_work #545` 残余暴露面(2026-09-10 · 用户授权(略)).

## 它治什么

`src/core/win32_boot_guard.py` 第二道守卫只装进了本仓 17 个 MCP 包装器和 scheduler 入口;
**不在本仓的 Python 进程**(`akshare-one-mcp` 是 uvx 外部包,也 import pandas;以后任何用同一个
基础解释器的东西)在同样的并发拉起下会中同一个招(机理见 guard 头注)。
本机所有 venv(本仓 `.venv` · uv 的 `archive-v0/*`)`pyvenv.cfg` 的 `home` 都指向同一个基础解释器
`Python312`(2026-09-10 真核),而 CPython 启动时 `site` 会从 `sys.path` 找 `sitecustomize`,
基础解释器的 `Lib/` 在**每个** venv 的 `sys.path` 里 ⇒ 往 `Python312\\Lib\\sitecustomize.py` 放一份
守卫 = 本机全部 Python 进程都拿到,不需要改任何外部包。

## 写进去的是什么(与本仓守卫同一份实现,复制而非 import —— 外部 venv 的 sys.path 上没有本仓)

`platform._wmi_query` 换成纯 Win32 API / 注册表实现(九字段与 WMI 逐位一致,本机真核),
保留原函数在 `platform._wmi_query_stdlib`(本仓测试的反向自测靠它拿到真 stdlib 路径),
打 `_china_invest_wmi_bypass` / `_china_invest_machine_level` 两个标记;
🔴 `CHINA_INVEST_DISABLE_BOOT_GUARDS=1` 同样跳过(否则 `repro_pw545 --without-guard` 永远复现不出病);
整段 try/except —— 守卫本身绝不能让解释器起不来。

## 用法

    uv run python scripts/install_machine_wmi_guard.py            # 安装 / 更新(幂等 · 带标记才覆盖)
    uv run python scripts/install_machine_wmi_guard.py --verify   # 只核:基础解释器 + akshare-one 的 venv 是否都拿到
    uv run python scripts/install_machine_wmi_guard.py --uninstall

安全边界:目标文件已存在且**没有**本仓标记 ⇒ 拒绝覆盖(那是别人的 sitecustomize,先人看)。
"""

from __future__ import annotations

import argparse
import glob
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

MARKER = "# china-invest machine-level wmi guard · pending_work #545"
BASE = Path(sys.base_prefix)
TARGET = BASE / "Lib" / "sitecustomize.py"

# 与 src/core/win32_boot_guard.py::pure_wmi_query 同一份实现(复制 · 见头注「为什么不 import」)
PAYLOAD = f'''{MARKER}
"""机器级守卫:platform 永不走 CPython `_wmi`(超时会遗弃工作线程 → 关掉别人的句柄 → ntdll 26100.9444 起
在 import pyarrow 处以 0xC000070A 原生崩溃)。机理、真栈与复现器见 C:\\trading-desk\\src\\core\\win32_boot_guard.py。
由 C:\\trading-desk\\scripts\\install_machine_wmi_guard.py 生成 · 勿手改 · 重装即覆盖。"""
import os as _os
import sys as _sys

if _sys.platform.startswith("win") and _os.environ.get("CHINA_INVEST_DISABLE_BOOT_GUARDS") != "1":
    try:
        import platform as _platform

        _REG_CURRENT_VERSION = r"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion"
        _REG_CPU0 = r"HARDWARE\\DESCRIPTION\\System\\CentralProcessor\\0"

        def _reg_str(subkey, name):
            import winreg

            with winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, subkey) as key:
                value, _kind = winreg.QueryValueEx(key, name)
            return str(value)

        def _native_processor_architecture():
            import ctypes

            class _SystemInfo(ctypes.Structure):
                _fields_ = [
                    ("wProcessorArchitecture", ctypes.c_ushort),
                    ("wReserved", ctypes.c_ushort),
                    ("dwPageSize", ctypes.c_uint),
                    ("lpMinimumApplicationAddress", ctypes.c_void_p),
                    ("lpMaximumApplicationAddress", ctypes.c_void_p),
                    ("dwActiveProcessorMask", ctypes.c_size_t),
                    ("dwNumberOfProcessors", ctypes.c_uint),
                    ("dwProcessorType", ctypes.c_uint),
                    ("dwAllocationGranularity", ctypes.c_uint),
                    ("wProcessorLevel", ctypes.c_ushort),
                    ("wProcessorRevision", ctypes.c_ushort),
                ]

            info = _SystemInfo()
            ctypes.windll.kernel32.GetNativeSystemInfo(ctypes.byref(info))
            return int(info.wProcessorArchitecture)

        def _pure_wmi_query(table, *keys):
            values = {{}}
            if table == "OS":
                winver = _sys.getwindowsversion()
                values["Version"] = f"{{winver.major}}.{{winver.minor}}.{{winver.build}}"
                values["ProductType"] = str(winver.product_type)
                values["ServicePackMajorVersion"] = str(winver.service_pack_major)
                values["ServicePackMinorVersion"] = str(winver.service_pack_minor)
                if "BuildType" in keys:
                    values["BuildType"] = _reg_str(_REG_CURRENT_VERSION, "CurrentType")
            elif table == "CPU":
                if "Architecture" in keys:
                    values["Architecture"] = str(_native_processor_architecture())
                if "Manufacturer" in keys:
                    values["Manufacturer"] = _reg_str(_REG_CPU0, "VendorIdentifier")
                if "Caption" in keys:
                    values["Caption"] = _reg_str(_REG_CPU0, "Identifier")
            else:
                raise OSError(f"machine wmi guard: unsupported WMI table {{table!r}}")
            try:
                return tuple(values[k] for k in keys)
            except KeyError as exc:
                raise OSError(f"machine wmi guard: unsupported WMI key {{exc.args[0]!r}}") from None

        _pure_wmi_query._china_invest_wmi_bypass = True
        _pure_wmi_query._china_invest_machine_level = True
        if not getattr(_platform._wmi_query, "_china_invest_wmi_bypass", False):
            _platform._wmi_query_stdlib = _platform._wmi_query
            _platform._wmi_query = _pure_wmi_query
    except Exception:  # noqa: BLE001 · 守卫本身绝不能让解释器起不来
        pass
'''

#: 核验时要拉起的解释器:基础解释器 + 本机所有 uv archive venv(akshare-one-mcp 住在那里)
_VENV_GLOBS = (
    r"C:\Users\*\AppData\Local\uv\cache\archive-v0\*\Scripts\python.exe",
    r"C:\Users\*\AppData\Local\Packages\Claude_*\LocalCache\Local\uv\cache\archive-v0\*\Scripts\python.exe",
)
_PROBE = (
    "import platform, sys; f = platform._wmi_query; "
    "print(sys.base_prefix, '|', getattr(f, '_china_invest_machine_level', False), '|', platform.win32_ver())"
)


def _interpreters() -> list[Path]:
    out = [BASE / "python.exe", Path(sys.executable)]
    for g in _VENV_GLOBS:
        out.extend(Path(p) for p in glob.glob(g))
    seen: list[Path] = []
    for p in out:
        if p.exists() and p not in seen:
            seen.append(p)
    return seen


def verify() -> int:
    bad = 0
    for exe in _interpreters():
        try:
            r = subprocess.run(  # noqa: S603 · 固定探针 · 无外部输入
                [str(exe), "-c", _PROBE],
                capture_output=True,
                text=True,
                timeout=60,
                encoding="utf-8",
                errors="replace",
            )
            line = (
                (r.stdout or r.stderr).strip().splitlines()[-1]
                if (r.stdout or r.stderr).strip()
                else "(no output)"
            )
        except Exception as e:  # noqa: BLE001
            line = f"ERR {type(e).__name__}: {e}"
        ok = "| True |" in line
        bad += 0 if ok else 1
        print(f"{'✅' if ok else '❌'} {exe}\n     {line}")
    print("全部拿到守卫" if bad == 0 else f"{bad} 个解释器没拿到守卫")
    return 0 if bad == 0 else 1


def install() -> int:
    if TARGET.exists() and MARKER not in TARGET.read_text("utf-8", errors="replace"):
        print(f"拒绝覆盖:{TARGET} 已存在且不是本仓生成的 sitecustomize,先人看")
        return 2
    TARGET.write_text(PAYLOAD, encoding="utf-8")
    print(f"已写 {TARGET}({len(PAYLOAD)} 字符)")
    return verify()


def uninstall() -> int:
    if not TARGET.exists():
        print("目标不存在,无事可做")
        return 0
    if MARKER not in TARGET.read_text("utf-8", errors="replace"):
        print(f"拒绝删除:{TARGET} 不是本仓生成的")
        return 2
    TARGET.unlink()
    print(f"已删 {TARGET}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    args = ap.parse_args()
    if not sys.platform.startswith("win"):
        print("只在 Windows 有意义")
        return 2
    if args.uninstall:
        return uninstall()
    if args.verify:
        return verify()
    return install()


if __name__ == "__main__":
    raise SystemExit(main())
