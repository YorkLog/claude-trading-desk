"""开机自启窗口下 `platform.win32_ver()` 永久死锁的守卫(2026-09-10 实证 · `pending_work #531`).

## 病:`pm2 list` 说 online,而 171 个 job 一个都没注册

2026-09-10 意外关机重启后,pm2 resurrect 拉起的 scheduler **卡在启动中段**,
`pm2 list` 全程显示 `online`(进程活着 = 假绿),而服务完全不可用。
北京时间 **09:57–10:34 共 37 分钟盘中全链停摆**(trigger_scan / event_sentinel /
intraday_readings / fetch_anomaly 等 5min 级 job 全部未跑),
`intraday_readiness`(09:55 · DEC-234 前 10:25)整轮错过且当天不补(`#532` 就是它的下游受害者)。

## 根因链(py-spy dump 真栈 · 非推断)

```
main(scheduler/main.py:415) → build_scheduler(:101) → _build_jobstore_url(:42)
  → get_secret(src/core/secrets.py:131) → keyring get_password/get_keyring/init_backend
    → _detect_backend → load_config → _config_path
      → keyring/util/platform_.py:7 _data_root_Windows
        → platform.win32_ver() → _win32_ver(platform.py:414) → _syscmd_ver(:283)
          → subprocess.check_output('ver', shell=True) → communicate() ← **永久阻塞**
```

判据(真调):CPU 12 秒 delta = **0** · 线程数 **1**(APScheduler 未 start,executor 线程池未建)·
`Win32_Process` 查到 `cmd.exe /c "ver"` 且 `ParentProcessId` 指回 scheduler。

🔑 **为什么只在开机时发生**(这一层是 2026-09-10 读 CPython 源码补上的,不修这层会打错地方):
`_win32_ver` 的**第一条路径是 WMI 查询**(`_wmi_query('OS','Version',...)`),成功就直接 return,
`_syscmd_ver` 根本不会被调用 —— 正常时段实测 0.16s 返回,2026-09-09 交互式启动 4 次全部正常。
今天的栈落在 `platform.py:414` = **fallback 分支** ⇒ **开机后 WMI 服务(Winmgmt)尚未就绪
→ 抛 OSError → 才 fallback 到 `cmd /c ver`,而开机窗口下 cmd fork 同样挂住**。
⇒ 病根是「开机后系统服务未就绪,而这条链上两级 fallback 都依赖系统服务」。

⚠️ `_syscmd_ver` 会**依次尝试三个命令** `('ver', 'command /c ver', 'cmd /c ver')`,
每个都 `shell=True` fork ⇒ 手工 kill 掉一个,它会去挂下一个(当天实测 kill 两次才走完)。

## 为什么打在 `_syscmd_ver` 而不是 `win32_ver`

**零回归的唯一位置**:正常时段 WMI 成功 ⇒ 本 guard 覆盖的那个函数**根本不会被调用**
⇒ 行为一字不变(实测:打 guard 后 `win32_ver()` 返回值与真值**逐位一致**)。
它只在「WMI 已经失败」这条路径上生效,而那条路径今天已被证明会永久挂死。

替换 `win32_ver` 本身则会在正常时段也改变返回值(纯 API 构造拿不到精确 build:
实测 `26100` vs 真值 `26200`,`csd` 也拿不到 `SP0`)—— 那是拿零回归换省事。

## 超时后返回什么

返回 `('', '', '')` ⇒ CPython `_win32_ver` 里 `map(int, ''.split('.'))` 抛 ValueError
⇒ 走它**自己的** fallback:`winver.platform_version or winver[:3]`(纯 Win32 API,不 fork)。
实测降级返回 `('11', '10.0.26100', 'SP0', 'Multiprocessor Free')` —— `release` 正确,
只有 build 号从 26200 退到 26100。

🔑 **这点精度损失为什么无害**:本链两个消费方都不看这个值 ——
`keyring._data_root_Windows` 拿了四个返回值**一个都没用**(路径只依赖 `LOCALAPPDATA`);
`jaraco.context` 那条走 `platform.system()` 只要 `'Windows'` 这个字符串。

## 纪律

- **只在 Windows 生效**,其它平台原样返回(`sys.platform` 判)。
- **幂等**:重复调用不重复包装(`_INSTALLED` 标志),被多个入口 import 也安全。
- **不依赖 logger**:本 guard 跑在进程最早期,`src.core.logging` 尚未配置 ⇒ 超时留痕走
  `sys.stderr`(pm2 捕获进 `pm2-scheduler.err.log`)。**留痕是必须的** ——
  「自动绕过去了」和「从来没坏过」在账面上长得一模一样,而前者说明开机窗口真出过问题。
"""

from __future__ import annotations

import contextlib
import sys
import threading
from typing import Any

#: 幂等标志 · 防重复包装(多入口 import / 测试重复调用)
_INSTALLED = False

#: 超时秒数 · 正常路径实测 0.16s,取 5s 留足余量而不至于把启动拖太久
#: (开机窗口下真挂时,代价 = 每次调用等 5s;正常时段这个分支根本不会被走到)
DEFAULT_TIMEOUT_S = 5.0


def install_win32_ver_guard(timeout_s: float = DEFAULT_TIMEOUT_S) -> bool:
    """给 `platform._syscmd_ver` 加超时保护 · 返回是否真的装上了.

    → True  已装上(Windows 且此前未装)
    → False 跳过(非 Windows / 已装过)
    """
    global _INSTALLED
    if _INSTALLED or not sys.platform.startswith("win"):
        return False

    import platform as _platform

    _orig = _platform._syscmd_ver  # type: ignore[attr-defined]

    def _guarded(*args: Any, **kwargs: Any) -> tuple[str, str, str]:
        box: dict[str, tuple[str, str, str]] = {}

        def _run() -> None:
            # 失败等同超时 —— 一律走 CPython 自己的 fallback,探针绝不冒泡
            with contextlib.suppress(Exception):
                box["v"] = _orig(*args, **kwargs)

        # daemon=True:超时后线程仍阻塞在 communicate() 上,但不阻止进程退出
        # (ThreadPoolExecutor 的线程是非 daemon,atexit 会 join ⇒ 进程退不出,不能用)
        t = threading.Thread(target=_run, daemon=True, name="win32ver-guard")
        t.start()
        t.join(timeout=timeout_s)

        if "v" in box:
            return box["v"]

        # 留痕:超时说明开机窗口真出过问题,不能静默绕过
        print(
            f"[win32_boot_guard] platform._syscmd_ver 超时 {timeout_s}s · "
            f"已走 CPython fallback(winver.platform_version)· "
            f"根因见 pending_work #531(开机窗口 WMI 未就绪 + cmd fork 挂死)",
            file=sys.stderr,
            flush=True,
        )
        return ("", "", "")

    _platform._syscmd_ver = _guarded  # type: ignore[attr-defined]
    _INSTALLED = True
    return True



_WMI_BYPASS_INSTALLED = False

_REG_CURRENT_VERSION = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
_REG_CPU0 = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"


def _reg_str(subkey: str, name: str) -> str:
    """HKLM 下读一个字符串值 · 任何失败抛 OSError(winreg 本身即抛 OSError)."""
    import winreg

    with winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, subkey) as key:
        value, _kind = winreg.QueryValueEx(key, name)
    return str(value)


def _native_processor_architecture() -> int:
    """`GetNativeSystemInfo().wProcessorArchitecture` · 与 WMI Win32_Processor.Architecture 同一枚举
    (0 x86 · 5 ARM · 9 AMD64 · 12 ARM64)· WOW64 下也返回原生架构(与 WMI 一致)."""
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
    ctypes.windll.kernel32.GetNativeSystemInfo(ctypes.byref(info))  # type: ignore[attr-defined]
    return int(info.wProcessorArchitecture)


def pure_wmi_query(table: str, *keys: str) -> tuple[str, ...]:
    """`platform._wmi_query` 的纯 Win32 API / 注册表实现 · 返回值与 WMI 逐位一致.

    只覆盖 CPython 3.12 `platform.py` 自己会问的九个字段;其它一律 OSError(= CPython 失败语义)。
    """
    values: dict[str, str] = {}
    if table == "OS":
        winver = sys.getwindowsversion()  # type: ignore[attr-defined]
        values["Version"] = f"{winver.major}.{winver.minor}.{winver.build}"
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
        raise OSError(f"win32_boot_guard: unsupported WMI table {table!r}")
    try:
        return tuple(values[k] for k in keys)
    except KeyError as exc:
        raise OSError(f"win32_boot_guard: unsupported WMI key {exc.args[0]!r}") from None


pure_wmi_query._china_invest_wmi_bypass = True  # type: ignore[attr-defined]  # 测试 / 巡检辨认用


def install_platform_wmi_bypass() -> bool:
    """把 `platform._wmi_query` 换成纯实现 · 返回是否真的装上了(非 Windows / 已装 ⇒ False)."""
    global _WMI_BYPASS_INSTALLED
    if _WMI_BYPASS_INSTALLED or not sys.platform.startswith("win"):
        return False

    import platform as _platform

    # 机器级守卫(`scripts/install_machine_wmi_guard.py` 写进基础解释器的 sitecustomize)已先到 ⇒ 不再叠一层,
    # 但把真 stdlib 函数留一份给测试的反向自测用(机器级那份也留在 `_wmi_query_stdlib`)
    if not getattr(_platform._wmi_query, "_china_invest_wmi_bypass", False):  # type: ignore[attr-defined]
        _platform._wmi_query_stdlib = _platform._wmi_query  # type: ignore[attr-defined]
        _platform._wmi_query = pure_wmi_query  # type: ignore[attr-defined]
    _WMI_BYPASS_INSTALLED = True
    return True


#: 反向自测开关:置 1 ⇒ 两道守卫都不装(只给 `scripts/repro_pw545_wmi_threadpool_crash.py --without-guard`
#: 复现「病还在」用;生产入口永远不设)· 留痕走 stderr,和第一道守卫同一纪律
DISABLE_ENV = "CHINA_INVEST_DISABLE_BOOT_GUARDS"


def install_boot_guards(timeout_s: float = DEFAULT_TIMEOUT_S) -> tuple[bool, bool]:
    """两道守卫一起装(所有 Windows 进程入口统一调这一个)· 返回 (wmi_bypass, syscmd_ver_guard)."""
    import os

    if os.environ.get(DISABLE_ENV) == "1":
        print(
            f"[win32_boot_guard] {DISABLE_ENV}=1 ⇒ 两道守卫均未装(仅供 #545 反向复现)",
            file=sys.stderr,
            flush=True,
        )
        return False, False
    return install_platform_wmi_bypass(), install_win32_ver_guard(timeout_s)



#: 实测在 stdio MCP 工具里首次 import 会挂住的原生扩展(2026-10-16 最小复现 · 见上)· pandas 随 numpy 一起带
STDIO_PRELOAD_MODULES: tuple[str, ...] = ("numpy", "pandas", "pyarrow")

_PRELOADED: tuple[str, ...] | None = None


def preload_native_extensions(modules: tuple[str, ...] = STDIO_PRELOAD_MODULES) -> tuple[str, ...]:
    """stdio MCP 入口专用 · 在 stdio 循环起来之前于主线程 import 好重型原生扩展 · 返回真载入的模块名.

    只在 Windows 生效 · 幂等(第二次调用原样返回第一次的结果)· 没装的包跳过(ImportError 不算错);
    其它异常留痕到 stderr 后跳过 —— 预载失败绝不能让服务起不来(退回到「工具里惰性 import」的旧行为)。
    """
    global _PRELOADED
    if _PRELOADED is not None:
        return _PRELOADED
    if not sys.platform.startswith("win"):
        _PRELOADED = ()
        return _PRELOADED

    import importlib

    loaded: list[str] = []
    for name in modules:
        try:
            importlib.import_module(name)
        except ImportError:
            continue
        except Exception as exc:  # noqa: BLE001 —— 预载是加速不是前提,任何失败都退回惰性 import
            print(
                f"[win32_boot_guard] 预载 {name} 失败 · {type(exc).__name__}: {exc} · "
                f"退回工具内惰性 import(stdio 下首调可能挂到 stdin 再来一行 · 见第三道守卫头注)",
                file=sys.stderr,
                flush=True,
            )
            continue
        loaded.append(name)
    _PRELOADED = tuple(loaded)
    return _PRELOADED
