"""job 漏登**日跑**对账 —— 治「只在启动时跑的守卫抓不到『改了代码没重启』」.

## 病(2026-09-03 实证 · 我自己造的)

`scripts/scheduler/main.py::_verify_no_unregistered_jobs` 2026-08-15 就建成了,
判据完全正确、检出率 100%(它今晚精确点名了 3 个模块)。
🔴 **但它只在 scheduler 启动时跑一次。**

而它要抓的那件事恰恰是「**新加了 `@scheduled_job` 模块、没重启**」——
在「没重启」这个状态下,**启动自检不会发生**。
⇒ 2026-09-03 我 20:2x 写完三个新 job 模块(`dossier_payload_health` /
`trigger_mirror_reconcile` / `evidence_pack_render` 里的 20:15 重渲),
忘了加进 `main.py` 的手写 import 清单、也没重启;
系统带着 **3 个幽灵 job** 跑到 21:46,而那次吼出来**是因为我为别的原因重启了**。

同一个 90 分钟窗里的可观测代价:研判场 ckpt 如实报
`DEP_MISSING`「证据包『新簇立项线索』段今晚仍不存在,而 spec 写着 09-03 起有这个通道」——
**spec 在对裁决庭说谎,因为代码只做了一半。**

🔑 **一个守卫的触发条件,不能是「它要抓的那件事的反面」。**

## 为什么是这个形状

**照 `mcp_version_drift` 抄**(19:50 · 「MCP 源码改了但进程没重启」)——
同一个病在 MCP 侧早就有日跑,**job 侧只有启动跑**,这个不对称就是缺口。
时刻同样取 **19:50**:排在 20:08 证据包 / 23:35 开工前补建 / 00:01 夜链主干**之前**,
此时重启还来得及;链跑完再报 = 只是告诉你今晚那些 job 没跑。

## 判据

**源码声明的 job 模块**(静态扫 `@scheduled_job(` 行首)vs **本进程注册表**
(`collect_registered(include_disabled=True)`)。
🔑 **在「代码已改、进程未重启」时,前者读新源码、后者反映旧内存 ⇒ 差集就是幽灵 job。**
这正是启动自检做不到的那一半:它俩在启动瞬间必然一致。

⚠️ **沿用启动自检踩出来的两条纪律,一个字不改**:
1. `include_disabled=True` —— 否则「模块里全部 job 都被有意停用」会被误报成漏登,
   而**停用与漏登后果相同(不 fire)但处置相反**(实测 `dossier_gate_materialize` 被这样误报一次)。
2. **全中即口径错** —— 声明 N 个而 N 个全判缺 = 注册表根本没读到,
   此时**整个结论作废、不报红**(实测两条假 CRITICAL:93/93 与 94/94)。
   🔑 假红比不报更坏:**两条假 CRITICAL 足以让人开始忽略这个告警**,
   而它是「某 job 从此永不运行」的唯一出口。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import as_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("audit")

ROOT = Path(__file__).resolve().parents[2]

#: 与启动自检**同一份**扫描面 —— 两处不一致会让两个读数无法对照
_SCAN_BASES = ("src/fetch", "src/scheduler", "scripts/fetch", "scripts/scheduler")

#: `registry.py` 是**定义** `scheduled_job` 的地方,docstring 里有行首用法示例 ⇒ 会把自己判红
#: (铁律 38④:守卫会被自己的源文本打中)
_DEFINING_MODULE = "src/scheduler/registry.py"


def declared_job_modules() -> set[str]:
    """静态扫源码:哪些模块**声明**了 `@scheduled_job` · 只读,不 import。"""
    out: set[str] = set()
    for base in _SCAN_BASES:
        d = ROOT / base
        if not d.is_dir():
            continue
        for f in d.glob("*.py"):
            rel = f"{base}/{f.name}"
            if rel == _DEFINING_MODULE:
                continue
            try:
                src = f.read_text(encoding="utf-8")
            except OSError:
                continue
            # 钉「行首(允许缩进)的 `@scheduled_job(`」= 真实使用点,不用宽泛匹配
            if any(ln.lstrip().startswith("@scheduled_job(") for ln in src.splitlines()):
                out.add(rel)
    return out


#: 🔴 pending_work#372(2026-09-05 · 步 12)· 粒度从「模块」降到「job(operation 名)」:
#:   模块粒度下,往**已在册**模块里加第二个 `@scheduled_job` 它看不见(模块早就 import 了,
#:   新 job 只要 operation 没进注册表就永不 fire —— 而这正是 2026-09-04 步 10b 往 `readiness_packs_job`
#:   加 `intraday_readiness` 时的形状)。装饰器块按「`@scheduled_job(` 起、到紧接的 `def` 止」切,
#:   只认里面的 `operation="…"`(那是注册表的键);切不出 operation 的块按 `<module>::?` 计入,
#:   宁可多报一个「可疑」也不静默。
_DECORATOR_BLOCK_RE = re.compile(
    r"^[ \t]*@scheduled_job\((?P<args>.*?)\)\s*\n(?=[ \t]*(?:@|def\s))", re.S | re.M
)
_OPERATION_RE = re.compile(r"""operation\s*=\s*['"]([A-Za-z0-9_\-]+)['"]""")


def declared_job_operations(root: Path = ROOT) -> set[str]:
    """静态扫源码:每个 `@scheduled_job(...)` 块的 `operation` → `{"<module.dotted>::<operation>"}`."""
    out: set[str] = set()
    for base in _SCAN_BASES:
        d = root / base
        if not d.is_dir():
            continue
        for f in d.glob("*.py"):
            rel = f"{base}/{f.name}"
            if rel == _DEFINING_MODULE:
                continue
            try:
                src = f.read_text(encoding="utf-8")
            except OSError:
                continue
            mod = rel.replace("/", ".").removesuffix(".py")
            for m in _DECORATOR_BLOCK_RE.finditer(src):
                op = _OPERATION_RE.search(m.group("args"))
                out.add(f"{mod}::{op.group(1) if op else '?'}")
    return out


def live_job_operations() -> set[str]:
    """本进程注册表(含停用)→ 同一形状的键 `<module>::<operation>`."""
    from src.scheduler.registry import collect_registered

    return {
        f"{j.func.__module__}::{j.operation}" for j in collect_registered(include_disabled=True)
    }


#: 🔴 2026-09-27 夜补(Code 会话在 scheduler 进程**外**手动调了本自检 ⇒ 本进程注册表只有 4 个 job ⇒
#:    197 个里 193 个判缺 ⇒ 两张假「永不 fire」卡推到了飞书):「全中即口径错」只挡住 N/N,挡不住「几乎全中」。
#:    真漏登历史上最多几个模块(09-03 三个)⇒ **过半判缺** = 本进程注册表不完整(多半不是 scheduler 进程)⇒ 同样作废。
_VOID_MISSING_FRACTION = 0.5


def compute_drift(declared: set[str], live_mods: set[str]) -> dict[str, Any]:
    """→ {declared_n, live_n, missing, verdict} · 纯函数,可单测。

    `verdict`:`ok` / `drift`(真漏登)/ `void`(全中 ⇒ 口径错,结论作废)。
    """
    missing = sorted(
        m for m in declared if m.replace("/", ".").removesuffix(".py") not in live_mods
    )
    if (
        declared
        and missing
        and (len(missing) == len(declared) or len(missing) > len(declared) * _VOID_MISSING_FRACTION)
    ):
        verdict = "void"  # 全中 / 过半判缺 ⇒ 注册表没读全(不是 scheduler 进程 · 或导入整片失败)
    elif missing:
        verdict = "drift"
    else:
        verdict = "ok"
    return {
        "declared_n": len(declared),
        "live_n": len(live_mods),
        "missing": missing,
        "verdict": verdict,
    }


def run_job_registration_drift() -> dict[str, Any]:
    # #372(2026-09-05):按 job(operation)粒度比,不按模块 —— 已在册模块里的第二个 job 也看得见
    res = compute_drift(declared_job_operations(), live_job_operations())
    if res["verdict"] == "void":
        logger.warning(
            f"job 漏登日跑 · **本次结论作废**:声明 {res['declared_n']} 个而 "
            f"{len(res['missing'])} 个判缺(全中或过半 · live_mods={res['live_n']})⇒ 本进程注册表没读全"
            f"(多半是在 scheduler 进程外调用),不是真漏登。**不推卡、不报 CRITICAL**(假红比不报更坏)"
        )
    elif res["verdict"] == "drift":
        logger.critical(
            f"🔴 job 漏登日跑 · 源码声明 {res['declared_n']} 个 job(module::operation),而本进程注册表里缺 "
            f"{len(res['missing'])} 个 ⇒ **它们永不 fire**:{res['missing']} · "
            f"治法二选一:① 加进 `scripts/scheduler/main.py` 的 import 清单并重启 · "
            f"② 若已加进清单,那就是**进程跑着旧代码** ⇒ `pm2.cmd restart china-invest-scheduler`。"
            f"⚠️ 现在是 19:50,**重启还赶得上 20:08 证据包与 00:01 夜链主干**"
        )
        try:
            from src.feishu.alerts import alert_jobs_unregistered

            alert_jobs_unregistered(res["missing"], res["declared_n"])
        except Exception as e:  # noqa: BLE001 · 告警失败不许拖垮自检
            logger.warning(f"job 漏登日跑 · 投递失败 · {type(e).__name__}: {e}")
    else:
        logger.info(f"job 漏登日跑 · 零 drift(声明 {res['declared_n']} = 注册 {res['live_n']})")
    return res


_SCHEDULER_SOURCE_GLOBS = (
    "src/fetch/*.py",
    "src/scheduler/*.py",
    "src/analytics/*.py",
    "src/db/*.py",
    "src/core/*.py",
    "src/feishu/*.py",
    "scripts/scheduler/*.py",
)


def newest_source_mtime(globs: tuple[str, ...] = _SCHEDULER_SOURCE_GLOBS) -> tuple[Any, str] | None:
    """源码面最新改动 (datetime, 相对路径) · 无文件返 None。"""
    from datetime import datetime

    best: tuple[float, str] | None = None
    for pattern in globs:
        for f in ROOT.glob(pattern):
            try:
                m = f.stat().st_mtime
            except OSError:
                continue
            if best is None or m > best[0]:
                best = (m, str(f.relative_to(ROOT)))
    return (datetime.fromtimestamp(best[0]), best[1]) if best else None


def own_process_start() -> Any | None:
    """本进程(scheduler)的启动时刻 · 取 OS 记录,取不到返 None。"""
    import os
    import subprocess
    from datetime import datetime

    cmd = (
        f'(Get-CimInstance Win32_Process -Filter "ProcessId={os.getpid()}"'
        " -EA SilentlyContinue).CreationDate.ToString('yyyy-MM-ddTHH:mm:ss')"
    )
    try:
        proc = subprocess.run(  # noqa: S603 · 固定命令 + 自身 PID · 无外部输入
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except Exception as e:  # noqa: BLE001 · 哨兵取数失败不阻断 scheduler
        logger.warning(f"scheduler 版本漂移 · 进程时刻取不到 · {type(e).__name__}: {e}")
        return None
    line = (proc.stdout or "").strip()
    try:
        return datetime.fromisoformat(line) if line else None
    except ValueError:
        return None


def run_scheduler_version_drift() -> dict[str, Any]:
    """源码面最新 mtime > 本进程启动时刻 ⇒ **进程在跑旧代码**。

    ⚠️ **只报不动** —— 自动重启会在链子中途杀掉正在跑的 job(红线 8 同精神:
    机器不替人做那个决定)。19:50 报出来时**重启还赶得上 20:08 与 20:30**。
    """
    # 量的是**本进程**启动时刻 ⇒ 只在 scheduler 进程里有意义;进程外调用(注册表过半为空)⇒ 作废,
    # 不给一个量错对象的「零漂」(2026-09-27 夜 Code 会话手动调用实测:报「零漂」量的是它自己刚起的进程)
    reg = compute_drift(declared_job_operations(), live_job_operations())
    if reg["verdict"] == "void":
        logger.warning(
            f"scheduler 版本漂移 · **本次结论作废**:本进程注册表 {reg['live_n']} / 声明 {reg['declared_n']} "
            f"⇒ 不是 scheduler 进程,进程启动时刻量的是调用方自己(真值看 pm2 与 19:50 那班)"
        )
        return {"status": "void", "why": "not_scheduler_process", "live_n": reg["live_n"]}
    src = newest_source_mtime()
    started = own_process_start()
    if src is None:
        logger.warning("scheduler 版本漂移 · 源码面 0 文件 ⇒ **跳过**(路径可能变了,该查)")
        return {"status": "no_source"}
    if started is None:
        # 🔴 取不到 ≠ 没漂 —— 如实返 unknown,不返 ok(那会把「不知道」写成「没事」)
        logger.warning(
            f"scheduler 版本漂移 · **本格判不出**(进程时刻取不到)· "
            f"源码最新 {src[1]} @北京 {as_cn(src[0]):%m-%d %H:%M}"
        )
        return {"status": "unknown", "newest_source": src[1]}
    drift = src[0] > started
    res = {
        "status": "drift" if drift else "ok",
        "newest_source": src[1],
        "newest_source_at": src[0].isoformat(timespec="seconds"),
        "process_started_at": started.isoformat(timespec="seconds"),
    }
    if drift:
        logger.critical(
            f"🔴 scheduler 在跑**旧代码** · 源码 {src[1]} @北京 {as_cn(src[0]):%m-%d %H:%M} "
            f"晚于进程启动 @{as_cn(started):%m-%d %H:%M} ⇒ 那些改动**在今晚的 job 里看不见** · "
            f"治法:`pm2.cmd restart china-invest-scheduler`。"
            f"⚠️ 现在是 19:50,**重启还赶得上 20:08 证据包与 00:01 夜链主干**"
        )
    else:
        logger.info(f"scheduler 版本漂移 · 零漂({src[1]} 早于进程启动)")
    return res


@scheduled_job(
    trigger="cron",
    operation="job_registration_drift",
    trading_day_only=False,
    hour=19,
    minute=50,
    misfire_grace_time=1800,
)
def job_job_registration_drift() -> dict[str, Any]:
    """每日 19:50 · job 漏登日跑对账(**排在 20:08 / 20:30 之前,此时重启还来得及**)。

    ⚠️ `trading_day_only=False` —— 一个幽灵 job 不会因为今天不开盘就自己回来。
    """
    reg = run_job_registration_drift()
    stale = run_scheduler_version_drift()
    # 🔴 **两问必须都答** —— 只答其一会漏掉另一半:
    #    「新 job 没进注册表」抓**新增**,「进程跑旧代码」抓**改动**。
    return {"registration": reg, "staleness": stale}


__all__ = [
    "compute_drift",
    "newest_source_mtime",
    "own_process_start",
    "run_scheduler_version_drift",
    "declared_job_modules",
    "job_job_registration_drift",
    "run_job_registration_drift",
]
