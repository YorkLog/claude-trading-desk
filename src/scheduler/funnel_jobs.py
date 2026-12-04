"""漏斗 4 轮 rule_engine job(2026-05-12 ship · DEC-067 Phase 4 本地化)

钦定来源(防回归铁律 11):
- master_plan_v2.md 第 20.2 节(R1 SQL 物理筛)/ 第 20.4.2 节(R4 投票算法)
- ~/Documents/Claude/Scheduled/r1_physical_filter/SKILL.md · r4_aggregate/SKILL.md
- 用户钦定 2026-05-12:rule_engine + ops 类 task 走本地(Windows Task Scheduler / APScheduler)
  不走 Cowork · 节省 LLM token · 完全机械执行

funnel job(v8.0 · DEC-085 · r4_aggregate 已废 · 见下):
- r1_physical_filter   · 工作日 18:30 · SQL 物理筛 5000+ stocks → 30 candidates(source='system')
- r1_early_discovery   · 工作日 19:30 · 早期信号旁路筛 → candidate_pool(source='r1_early')
- ⚠️ r4_aggregate      · DEC-085 v8 废弃 · @scheduled_job 注册已移除 · v8 R4 3 round → r4_final 05:45 裁决庭(⭐ DEC-163:evening 降执行封装 · 综合语义已迁)
- 🔴 DEC-218 D4(2026-09-04)· 本模块原有的 Cowork 看门全部删除:`cowork_morning_watchdog` /
  `cowork_endgame_watchdog`(盯的 `endgame_strategy` 早已停用 · 恒 skip)/ `cowork_stuck_watchdog` /
  `cowork_death_scan` / `cowork_makeup_checklist`。多时槽自愈(D1)后「卡死」「补跑清单」两个概念消失,
  剩「链完成度 + 限额停摆登记」两件事,归 `src/fetch/night_chain_status.py`(08:50 + 18:20 日报接)。
  本模块只留 Layer 2 路径解析 / cron 与会话时间戳解析这几个被多方复用的助手。

job_id 即 operation · 审计需要业务标识 · 反偷懒强约束。

⚠️ ETL pipeline 限制(audit B5 同款 bug C 真核继承):
SKILL.md 钦定 SQL 含业务衍生字段(combined_signal_score / consecutive_loss_years /
debt_ratio / goodwill_to_equity / avg_daily_amount_yi 等)· 但 stocks 表 schema
(0001 migration)真核**未有这些字段** · ETL pipeline 真核**未 ship**。

退化版 SQL(本 ship)走现有 schema:
- stocks(code/name/industry/market_cap_bn/list_date/delist_date)
- daily_quotes(code/trade_date/close/amount/turnover_rate/pe/pb)
  ⚠️ 真表名 daily_quotes(0001_initial_schema)· DEC-067 ship 时第 24 行写 stocks_daily 错
  ⚠️ 治本 2026-05-21 DEC-075 P0-2 · 走铁律 11+18+32 治本不打补丁
- 板块约束基于 code 前缀推断(60/00/300/301/688/8x)
- 流动性硬门基于 30 天 avg(amount/1e8 + turnover_rate)
- 退市风险简化为 name LIKE '%*ST%' 命中

ETL pipeline ship 后(后续 DEC)· 升级为 SKILL.md 钦定真核完整字段版 SQL。
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import statistics
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.core.logging import get_logger

# ⚠️ 2026-07-19 P1-3批C · 产物文件名契约单一真相(watchdog/drift glob 从 output_naming 取 ·
# 本文件禁止第二处硬编码 watchdog 产物 glob pattern · test_output_naming_contract.py 源文本守卫)


# ⚠️ DEC-082 J1 钦定(2026-05-25)· 修 R1 cron 5/25 18:30 真核 fail bug
# 触发:5/25 18:30 R1 真核 fire 但 124ms fail · err=TypeError: Object of type Decimal is not JSON serializable
# 根因:PG 返 Decimal 类型(amt_yi / turnover_rate 等)· json.dumps 默认不支持
# 治本:json.dumps default 加 Decimal → float 转换 helper
# 影响:之前 R1 一直 fail · funnel_r1_YYYYMMDD.json 没生成 · evening_recommendation 缺新候选
# 详见 docs/decisions/DEC-082-stop-patch-mode-and-code-enforce-sink-2026-05-25.md J1
def _json_default(obj: Any) -> Any:
    """JSON serialize default helper · 处理 PG Decimal + datetime · DEC-082 J1 真核"""
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, datetime | date):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


logger = get_logger("db")

ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = ROOT / "var" / "outputs"
COWORK_OUTPUTS_DIR = ROOT / "var" / "cowork_outputs"

# Cowork Layer 2 真核 base path(铁律 31 v4 + DEC-074 钦定)
# 真路径模式:%APPDATA%/Claude/local-agent-mode-sessions/<session-uuid>/<workspace-uuid>/scheduled-tasks.json
#
# ⚠️ DEC-084 钦定(2026-05-26)· PM2 daemon 进程下 Path.home() 真核解析边界 bug
# 触发:5/26 16:00 cowork_endgame_watchdog 报 endgame_md_missing(用户5/25 已 disable)
# 根因:daemon log 真核证据 "_cowork_layer2_task_enabled · Layer 2 JSON not found · default True" × 5 行
#       → COWORK_LAYER2_BASE.exists() 真核返 False → fail-safe True → gate 失效
#       Path.home() 在 pythonw.exe spawn 时某种边界(USERNAME=lixin vs USERPROFILE=Lenovo Windows 重命名 home)真核解析错
# 治本:_resolve_cowork_layer2_base() 多 env fallback + hard-code Lenovo 路径 · 不再依赖 Path.home() 单一路径
# 详见 docs/decisions/DEC-084-watchdog-truefix-2026-05-26.md


#: Claude 桌面 app 在 `Roaming/Claude/` 下按载体分目录(DEC-258 · 2026-10-02):
#:   `local-agent-mode-sessions` = Cowork(scheduled-tasks.json + local_*.json + skills-plugin)
#:   `claude-code-sessions`      = Claude Code Desktop(scheduled-tasks.json + local_*.json · 布局同构)
#: 两套注册表 / 会话 json 的 schema 同构(`id / cronExpression / enabled / filePath / lastRunAt /
#: lastScheduledFor / recordedSkips` · 会话 `scheduledTaskId / createdAt / lastActivityAt`),
#: 所以路径解析只差一个子目录名 —— 五级候选逻辑一份,子目录作参数(`task_runner_registry` 是唯一读方)。
COWORK_APP_SUBDIR = "local-agent-mode-sessions"
CLAUDE_CODE_APP_SUBDIR = "claude-code-sessions"


def _localcache_claude_app_candidates(subdir: str = COWORK_APP_SUBDIR) -> list[Path]:
    """MSIX 包虚拟化真实落盘路径候选(DEC-162 P1-1)· glob 包名防版本号变 · `subdir` = 载体子目录.

    ⚠️ DEC-162 P1-1 钦定(2026-07-12)· 亲核拓扑:%APPDATA%\\Claude 是指向
    %LOCALAPPDATA%\\Packages\\Claude_*\\LocalCache\\Roaming\\Claude 的 MSIX reparse 点
    (Get-Item Target 字段证实 · 两路径同一份数据)。reparse 点只在 Claude 桌面 app 激活
    包 VFS 时可被外部进程跟随:开机 autostart(包外)拉起的 daemon 跟不动 → 守护 100% 失明。
    LocalCache 真实路径是普通目录 · 任何有 ACL 的进程可读 · 绕开 reparse 依赖 = 治本。
    重大变更需用户当场拍板 · 详见 docs/decisions/DEC-162-*.md
    """
    localappdata = os.environ.get("LOCALAPPDATA")
    if not localappdata:
        return []
    try:
        return [
            p / "LocalCache" / "Roaming" / "Claude" / subdir
            for p in sorted((Path(localappdata) / "Packages").glob("Claude_*"))
        ]
    except OSError:
        return []


#: 2026-10-20 Claude 桌面应用把用户数据从 `Roaming\\Claude`(MSIX reparse)搬到 `%LOCALAPPDATA%\\Claude-Data\\claude_<包名>\\`,
#: 老目录只留标记文件 `.user-data-left.claude_<包名>`(实测 11:37 北京)⇒ 五级候选全 miss,注册表 / 配置全部失明
#: (18:05 夜核 `gen_system_map` 当晚 TASKS.md 空表 · 槽看门狗 / 08:50 状态卡 / 09:00 对账读同一个 resolver)。
CLAUDE_DATA_DIRNAME = "Claude-Data"
#: 老目录里的「数据已搬走」标记前缀(有它 = 这个目录已废弃,别往里写)
USER_DATA_LEFT_MARKER = ".user-data-left."


def claude_data_roots() -> list[Path]:
    """Claude 桌面应用新的用户数据根(`%LOCALAPPDATA%/Claude-Data/claude_*` · 包名通配)· 没有 ⇒ [].

    这些根下面就是原 `Roaming/Claude/` 的全部内容(`claude-code-sessions` · `local-agent-mode-sessions` ·
    `claude_desktop_config.json` …)。纯函数级:只读环境变量与目录列表。
    """
    localappdata = os.environ.get("LOCALAPPDATA")
    if not localappdata:
        return []
    base = Path(localappdata) / CLAUDE_DATA_DIRNAME
    try:
        return sorted(
            p for p in base.iterdir() if p.is_dir() and p.name.lower().startswith("claude_")
        )
    except OSError:
        return []


def is_abandoned_claude_dir(path: Path) -> bool:
    """目录里有 `.user-data-left.*` 标记 = 桌面应用已把数据搬走(别再读 / 写这里)."""
    try:
        return any(p.name.startswith(USER_DATA_LEFT_MARKER) for p in path.iterdir())
    except OSError:
        return False


def _localcache_cowork_candidates() -> list[Path]:
    """兼容名(旧读方 import)· = `_localcache_claude_app_candidates(COWORK_APP_SUBDIR)`."""
    return _localcache_claude_app_candidates(COWORK_APP_SUBDIR)


def _resolve_claude_app_dir(subdir: str) -> Path:
    """Claude 桌面 app `Roaming/Claude/<subdir>` 的真实目录(五级候选 · 任一存在即返 · 全 fail 返硬写兜底).

    与 `_resolve_cowork_layer2_base` 同一套候选(它现在只是 `subdir=local-agent-mode-sessions` 的别名);
    Claude Code Desktop 本地定时任务的注册表与会话 json 住 `claude-code-sessions`(DEC-258),
    用同一函数解析 —— 两份路径逻辑必漂(铁律 40.3 #1)。
    🔴 2026-10-20 起第 0 级 = `%LOCALAPPDATA%/Claude-Data/claude_*/<subdir>`(桌面应用搬家后的真位置 · 见
    `CLAUDE_DATA_DIRNAME` 注释);老的五级照留(没搬家的机器 / 回滚)。
    """
    for c in (r / subdir for r in claude_data_roots()):
        if c.exists():
            return c
    appdata = os.environ.get("APPDATA")
    if appdata:
        c = Path(appdata) / "Claude" / subdir
        if c.exists():
            return c
    userprofile = os.environ.get("USERPROFILE")
    if userprofile:
        c = Path(userprofile) / "AppData" / "Roaming" / "Claude" / subdir
        if c.exists():
            return c
    for c in _localcache_claude_app_candidates(subdir):  # DEC-162 P1-1 · autostart 失明治本
        if c.exists():
            return c
    c = Path.home() / "AppData" / "Roaming" / "Claude" / subdir
    if c.exists():
        return c
    return Path("C:/Users/you/AppData/Roaming/Claude") / subdir


def _resolve_cowork_layer2_base() -> Path:
    """真核 resolve Cowork Layer 2 base path · 多 env fallback 防 daemon Path.home() 解析错.

    优先级(任一存在即返):
    1. $APPDATA/Claude/local-agent-mode-sessions(Windows Roaming 标准 env · app 运行时 reparse 可跟随)
    2. $USERPROFILE/AppData/Roaming/Claude/...(Windows user dir 标准 env)
    3. %LOCALAPPDATA%/Packages/Claude_*/LocalCache/Roaming/Claude/...(MSIX 真实落盘 · DEC-162 P1-1
       · 开机 autostart 包外 daemon 唯一可读路径 · reparse 失明治本)
    4. Path.home()/AppData/Roaming/Claude/...(POSIX-style · 某 daemon 边界不准)
    5. C:/Users/you/AppData/Roaming/Claude/...(hard-code用户个人机 · 兜底)

    全 fail 返路径 5(交调用方 .exists() 判断 · 不 raise)。
    DEC-258(2026-10-02):本体搬进 `_resolve_claude_app_dir`,本函数 = 子目录固定为 Cowork 的别名。
    """
    return _resolve_claude_app_dir(COWORK_APP_SUBDIR)


COWORK_LAYER2_BASE = _resolve_cowork_layer2_base()


def _find_cowork_layer2_json() -> Path | None:
    """真核 glob 找 Layer 2 JSON · 优先 userSelectedFolders 含 China-invest 的 session.

    返 None = 找不到(Cowork 未安装 / 路径变了 / 非 Windows)· 调用方 safe default

    DEC-084 治本:每次 call 真核重 resolve base(防 daemon 启动时 cowork 还没初始化 +
    避免模块 import 时一次性 cache 错路径 · session 后建也能命中)
    """
    base = _resolve_cowork_layer2_base()
    if not base.exists():
        return None
    candidates = list(base.glob("*/*/scheduled-tasks.json"))
    # 先找 userSelectedFolders 含 China-invest 的(精确匹配本项目 workspace)
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        tasks = data.get("scheduledTasks") or []
        if not tasks:
            continue
        folders = tasks[0].get("userSelectedFolders") or []
        if any("China-invest" in str(f) for f in folders):
            return path
    # fallback · 第一个有 scheduledTasks 的(单 cowork session 兜底)
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("scheduledTasks"):
                return path
        except (OSError, json.JSONDecodeError):
            continue
    return None


def _diagnose_cowork_layer2() -> dict[str, Any]:
    """A2(DEC-161)· Cowork Layer2 注册表解析【运行期】诊断快照(不 raise · 供守护失明治本).

    ⚠️ DEC-161 §1.1 钦定(2026-07-11)· cowork_stuck_watchdog + instructions_drift 从上线起
    daemon 运行态 `_find_cowork_layer2_json()` 100% 返 None,交互态正常。静态排查全部干净:
    - daemon PID 28352 live PEB env:APPDATA/USERPROFILE 正确(C:\\Users\\you\\...)
    - 进程 owner=lixin · 全路径 ACL 对 lixin 完全控制(OI/CI/F 继承)
    - venv + 系统 Python312 两解释器交互态均正常复现找到文件
    → 唯一未观测面 = daemon 运行态。本函数在启动首轮 + 失明分支各打一次全链路 trace
    (resolve base 4 候选 exists / base.exists / glob 命中数 / 每 candidate read 异常类型)·
    重启后首轮即钉死根因,再做 A2 二段修复(铁律 32 · 同批内闭环)。
    重大变更需用户当场拍板 · 详见 docs/decisions/DEC-161-*.md §2 A2。
    """
    import sys as _sys

    snap: dict[str, Any] = {
        "pid": os.getpid(),
        "exe": _sys.executable,
        "cwd": os.getcwd(),
        "APPDATA": os.environ.get("APPDATA"),
        "USERPROFILE": os.environ.get("USERPROFILE"),
        "USERNAME": os.environ.get("USERNAME"),
    }
    # 4 fallback 候选逐一 exists(定位是哪一层解析错 · 与 _resolve_cowork_layer2_base 同序)
    cands: list[tuple[str, str]] = []
    ad = os.environ.get("APPDATA")
    if ad:
        cands.append(("APPDATA", str(Path(ad) / "Claude" / "local-agent-mode-sessions")))
    up = os.environ.get("USERPROFILE")
    if up:
        cands.append(
            ("USERPROFILE", str(Path(up) / "AppData/Roaming/Claude/local-agent-mode-sessions"))
        )
    for i, lc in enumerate(_localcache_cowork_candidates()):  # DEC-162 P1-1 · MSIX 真实落盘候选
        cands.append((f"LOCALCACHE[{i}]", str(lc)))
    try:
        cands.append(
            ("HOME", str(Path.home() / "AppData/Roaming/Claude/local-agent-mode-sessions"))
        )
    except (RuntimeError, OSError) as e:  # Path.home() 可能在无 env 时 raise
        cands.append(("HOME", f"ERR:{type(e).__name__}"))
    cands.append(("HARDCODE", "C:/Users/you/AppData/Roaming/Claude/local-agent-mode-sessions"))
    base_cand_trace: list[str] = []
    for label, p in cands:
        try:
            ex = Path(p).exists()
        except OSError as e:  # noqa: PERF203
            ex = f"ERR:{type(e).__name__}"  # type: ignore[assignment]
        base_cand_trace.append(f"{label}={ex}")
    snap["base_candidates"] = base_cand_trace

    # 路径阶梯:定位 sandbox 边界具体卡在哪一层(C:\trading-desk 可见?AppData\Roaming 可见?
    # ...\Claude 可见?)· exists + listdir 双探(exists 可能被 sandbox reparse 骗过)
    ladder = [
        "C:/trading-desk",
        "C:/Users/you",
        "C:/Users/you/AppData/Roaming",
        "C:/Users/you/AppData/Roaming/Claude",
        "C:/Users/you/AppData/Roaming/Claude/local-agent-mode-sessions",
    ]
    ladder_trace: list[str] = []
    for p in ladder:
        pth = Path(p)
        try:
            ex = pth.exists()
        except OSError as e:
            ex = f"ERR:{type(e).__name__}"  # type: ignore[assignment]
        try:
            n_children = len(list(pth.iterdir())) if pth.is_dir() else "notdir"
        except Exception as e:  # noqa: BLE001
            n_children = f"LISTERR:{type(e).__name__}"  # type: ignore[assignment]
        ladder_trace.append(f"{p.split('/')[-1] or p}=(exists={ex},children={n_children})")
    snap["path_ladder"] = ladder_trace

    base = _resolve_cowork_layer2_base()
    snap["resolved_base"] = str(base)
    try:
        snap["base_exists"] = base.exists()
    except OSError as e:
        snap["base_exists"] = f"ERR:{type(e).__name__}"
    try:
        hits = list(base.glob("*/*/scheduled-tasks.json"))
        snap["glob_hits"] = len(hits)
        reads: list[str] = []
        for hit in hits:
            try:
                data = json.loads(hit.read_text(encoding="utf-8"))
                n = len(data.get("scheduledTasks") or [])
                reads.append(f"OK:tasks={n}")
            except (OSError, json.JSONDecodeError) as e:
                reads.append(f"READFAIL:{type(e).__name__}:{e!s:.50}")
        snap["candidate_reads"] = reads
    except Exception as e:  # noqa: BLE001 · glob scandir 可能 PermissionError · 诊断绝不 crash
        snap["glob_hits"] = f"ERR:{type(e).__name__}:{e!s:.80}"
    snap["result"] = str(_find_cowork_layer2_json())
    return snap


# 🪦 `_record_cowork_failopen` / `_clear_cowork_failopen`(DEC-161 A2 · 守护 job 连续 fail-open 告警)
#    2026-10-29 删(AUDIT A12):唯一调用方 `instructions_drift` 的 Cowork 分支已撤,Cowork 10-06 移除无回滚窗;
#    `cowork_failopen:<job>` 告警 30 天 0 次。原文在 git 历史。


def _log_cowork_layer2_diag(context: str) -> dict[str, Any]:
    """跑一次诊断快照并写日志(WARNING 级 · 留痕可诊断)· 返 snap 供调用方复用/单测."""
    snap = _diagnose_cowork_layer2()
    # 找到 = INFO(启动自证正常)· 失明 = WARNING(留痕可诊断 · 红线9)
    found = snap.get("result") not in (None, "None")
    log_fn = logger.info if found else logger.warning
    log_fn(
        f"cowork_layer2_diag[{context}] · resolved_base={snap.get('resolved_base')} "
        f"base_exists={snap.get('base_exists')} glob_hits={snap.get('glob_hits')} "
        f"candidates=[{','.join(snap.get('base_candidates', []))}] "
        f"reads={snap.get('candidate_reads')} result={snap.get('result')} · "
        f"env(APPDATA={snap.get('APPDATA')} USERPROFILE={snap.get('USERPROFILE')} "
        f"USERNAME={snap.get('USERNAME')}) pid={snap.get('pid')} exe={snap.get('exe')} "
        f"cwd={snap.get('cwd')} · ladder=[{'; '.join(snap.get('path_ladder', []))}]"
    )
    return snap


def _cowork_layer2_task_enabled(task_name: str) -> bool:
    """真核 read Layer 2 JSON · 查 task_name 的 enabled 字段(铁律 31 v4 · 2026-05-25 加).

   用户在 Cowork UI 手动 disable task 时 · 此真核返 False · watchdog 真核 skip alert
    (治本 endgame_strategy 5/25 disable 后 cowork_endgame_watchdog 每天噪声告警).

    Fail-safe default = True **只对「读不到注册表」**:
    - JSON 找不到 / parse error / scheduledTasks 为空 → 返 True(环境问题 · 继续检查 ·
      不允许静默吞错让真 disable bug 漏报 · 红线 9 系统不静默告警精神)
    - 🔴 **注册表可读且非空、task 不在其中 → 返 False(视同退役 · 2026-08-19 审计 B2)**:
     用户2026-08-18 把 12 个 v3 任务从 Cowork **物理删除**(非 disable)后,旧语义
      「不在 list → True」让 v3 stage 检查全部复活 —— 08-18 实发 2 张假红
      (endgame_md_missing 14:50 / 5 环断 21:00),否则每交易日 08:50/14:50/21:00 各一张。
      「任务被删」与「注册表读不到」是两种情况,旧实现把它们混成了一格。
    """
    layer2_path = _find_cowork_layer2_json()
    if layer2_path is None:
        # ⚠️ 2026-06-01 治本(P2 日志噪声):降级 WARNING → DEBUG。
        # 真因:_check_cowork_morning_r4_today 每次 watchdog fire 对 5 个 task 各调一次 ·
        #   Layer 2 JSON 找不到时(daemon 边界 / 非本机 / Cowork 未装)每 task 刷一条 WARNING ·
        #   每交易日污染日志 5+ 行。default True = 安全行为(fail-safe · 继续检查 · 见下方 docstring)·
        #   路径解析已由 DEC-084 4-path fallback 强化 · 找不到通常是环境(非本机)而非 bug ·
        #   不需 WARNING 级噪声(降级不改 enable-check 语义 · 仍返 True)。
        logger.debug(
            f"_cowork_layer2_task_enabled · Layer 2 JSON not found · "
            f"default True for task={task_name}"
        )
        return True

    try:
        data = json.loads(layer2_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(
            f"_cowork_layer2_task_enabled · Layer 2 JSON parse fail · "
            f"{type(e).__name__}: {e!s:.150} · default True for task={task_name}"
        )
        return True

    tasks = data.get("scheduledTasks") or []
    for task in tasks:
        if task.get("id") == task_name:
            enabled = bool(task.get("enabled", True))
            if not enabled:
                logger.info(
                    f"_cowork_layer2_task_enabled · task={task_name} "
                    f"用户在 Cowork UI disable · watchdog skip alert"
                )
            return enabled

    if not tasks:
        # 注册表读到了但列表为空(daemon 初始化中等边界)→ 按读不到处理,fail-safe True
        logger.warning(
            f"_cowork_layer2_task_enabled · Layer 2 scheduledTasks 为空 · "
            f"default True for task={task_name}"
        )
        return True

    logger.info(
        f"_cowork_layer2_task_enabled · task={task_name} 不在 Layer 2 注册表"
        f"(共 {len(tasks)} 个)· 视同退役 → False(2026-08-19 B2)"
    )
    return False


# ────────────────────────────────────────────────────────────
# R1 · 物理筛(SQL 规则引擎 · 不调 LLM)
# ────────────────────────────────────────────────────────────


_VALID_ACTION_VERBS: tuple[str, ...] = (
    # ⚠️ DEC-128 N4(2026-06-12):conditional_buy 必须排在 buy 之前(regex alternation
    # 先试先赢 · 否则文本 "conditional_buy" 被 `buy\b` 截断匹配成 buy)
    "conditional_buy",
    "buy",
    "add",
    "add_50",
    "add_100",
    "sell",
    "trim",
    "hold",
    "observe",
    "wait_catalyst",
    "reject",
    "watch_add",
    "watch_remove",
    "skip",
    "switch",
    "reduce_30",
    "reduce_50",
    "clear",
    "residual",
)

_VERB_ALT = "|".join(_VALID_ACTION_VERBS)
_ACTION_RE = re.compile(
    r"(?:action[_ ]?type|action)\s*(?:矩阵)?\s*[:=][^A-Za-z]*?(" + _VERB_ALT + r")\b",
    re.IGNORECASE,
)
_ACTION_INLINE_RE = re.compile(
    r"(?:走|action[_= ]?[:=]?)\s*(" + _VERB_ALT + r")\b",
    re.IGNORECASE,
)
_CONFIDENCE_RE = re.compile(
    r"(?:信心|confidence|conf)\s*[:=]?\s*[\"']?(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _parse_round_output(content: str) -> dict[str, Any]:
    """解析单个 round output markdown · 提取 judgment + confidence

    DEC-075 P0-3 治本(2026-05-21):
    - 旧 parser 仅 match 行首 `action_type:` `confidence:`(yaml block style)
    - 真核 r4 round md 是 buffett 致用户信(自然语言段落内嵌 "action=reject" / "信心 8")
    - 5/16-5/21 6 天连续 parse fail(judgment=None confidence=None)· 真核证据 logs/db-*.log
    - 治本:regex 宽松 match · 首个有效 action verb 白名单 + 首个 confidence 数字

    支持 3 种真核风格:
    1. 老 yaml-block:`action_type: buy` / `confidence: 7`(回归兼容)
    2. JSON-quoted:`"action_type": "add"`(回归兼容)
    3. buffett 信内嵌:`走 reject` / `action=reject` / `走 reject(不进新仓 · 信心 8)` ⭐ NEW
       + frontmatter-like:`> action_type 矩阵: XXXXXX reject · 688409 observe`
                          `> confidence: 8 / 5`

    解析失败 → 抛 ValueError(空 md / 无 action verb / 无数字)。
    """
    judgment: str | None = None
    confidence: float | None = None

    # ── 优先 · 老 yaml-block style(line-based)兼容 ──
    for line in content.splitlines():
        stripped = line.strip().lstrip(">-*").strip()
        # action_type: buy / action_type: "buy" / "action_type": "buy"
        if stripped.lower().startswith(("action_type:", '"action_type":')):
            value = stripped.split(":", 1)[1].strip().strip('"').strip("'").strip(",").strip()
            for tok in value.split():
                tok_clean = tok.strip("·,\"'`*").lower()
                if tok_clean in _VALID_ACTION_VERBS:
                    judgment = tok_clean
                    break
        if stripped.lower().startswith(("confidence:", '"confidence":')):
            value = stripped.split(":", 1)[1].strip().strip('"').strip("'").strip(",").strip()
            # 真核取首个数字(防"8 / 5"多值)
            first_num = _CONFIDENCE_RE.search(value) or re.search(r"(\d+(?:\.\d+)?)", value)
            if first_num is not None:
                with contextlib.suppress(ValueError):
                    confidence = float(first_num.group(1))

    # ── 兜底 · buffett 信内嵌段 regex(DEC-075 P0-3 NEW)──
    if judgment is None:
        # 真核扫全文(不限行首)· 首个 action verb match
        for match in _ACTION_RE.finditer(content):
            candidate = match.group(1).strip().lower()
            if candidate in _VALID_ACTION_VERBS:
                judgment = candidate
                break
        # 仍 None · 走 inline 走/action=verb match
        if judgment is None:
            for match in _ACTION_INLINE_RE.finditer(content):
                candidate = match.group(1).strip().lower()
                if candidate in _VALID_ACTION_VERBS:
                    judgment = candidate
                    break

    if confidence is None:
        # 真核首个 confidence 数字 match(信心 / confidence / conf)
        conf_match = _CONFIDENCE_RE.search(content)
        if conf_match is not None:
            with contextlib.suppress(ValueError):
                confidence = float(conf_match.group(1))

    if judgment is None or confidence is None:
        raise ValueError(f"无法解析 round output:judgment={judgment!r} confidence={confidence!r}")

    return {"judgment": judgment, "confidence": confidence}


def _query_round_from_pg(round_num: int, output_date: date) -> dict[str, Any] | None:
    """从 PG decisions 表 query r4_consensus_round_N 真核 task_id(DEC-075 P0-5b 治本)

    优先级 1(PG-first):走 alembic 0020 加的 decisions.task_id 列
    真因:md parse 真核 buffett 信难解 · LLM 写 PG 时已结构化(action_type enum + confidence int)
    fallback:返 None · 上层 graceful 走 md parse

    返回:{"judgment": str, "confidence": float} or None(PG 0 行 / 异常)
    """
    try:
        from src.db.pool import db_session

        sql = """
            SELECT action_type::text, confidence
            FROM decisions
            WHERE task_id = %(task_id)s
              AND decision_date::date = %(date)s
            ORDER BY created_at DESC
            LIMIT 1
        """
        params = {
            "task_id": f"r4_consensus_round_{round_num}",
            "date": output_date,
        }
        with db_session() as conn:
            cur = conn.execute(sql, params)
            row = cur.fetchone()
            if row is None:
                return None
            d = dict(row)
            action = d.get("action_type")
            conf = d.get("confidence")
            if action is None or conf is None:
                return None
            return {"judgment": str(action), "confidence": float(conf)}
    except Exception as e:  # noqa: BLE001 · PG fail 不阻塞 r4_aggregate · fallback md
        logger.warning(
            f"_query_round_from_pg round_{round_num} {output_date} · PG query fail · "
            f"{type(e).__name__}: {e!s:.150}"
        )
        return None


def _aggregate_consensus(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    """R4 5 次采样投票聚合 · master_plan_v2 第 20.4.2 节钦定算法"""
    if len(rounds) < 2:
        raise ValueError(f"rounds 数量不足:{len(rounds)} < 2")

    judgments = [r["judgment"] for r in rounds]
    confidences = [float(r["confidence"]) for r in rounds]

    judgment_vote = max(set(judgments), key=judgments.count)
    judgment_unanimity = judgments.count(judgment_vote) / len(judgments)

    sigma = statistics.stdev(confidences) if len(confidences) > 1 else 0.0
    mean_conf = statistics.mean(confidences)

    # 数据高度分歧 skip(R9 例外段 · 2026-05-09 C 折中)
    if sigma >= 2.5 or judgment_unanimity < 0.6:
        return {
            "action": "skip",
            "judgment_vote": judgment_vote,
            "judgment_unanimity": round(judgment_unanimity, 2),
            "sigma": round(sigma, 2),
            "mean_confidence": round(mean_conf, 2),
            "reason": (f"分歧大(σ={sigma:.1f} / 一致性={judgment_unanimity:.0%})· 诚实 skip"),
            "note": "触发 R9 例外段 · 数据高度分歧 · 不计漏机会",
        }

    return {
        "action": "recommend",
        "judgment": judgment_vote,
        "confidence": round(mean_conf, 2),
        "unanimity": round(judgment_unanimity, 2),
        "sigma": round(sigma, 2),
        "sample_count": len(rounds),
    }


def _find_round_outputs(output_date: date) -> list[Path]:
    """查找 5 round output markdown · 走 var/cowork_outputs/r4_consensus_round_<X>-YYYYMMDD-*.md"""
    if not COWORK_OUTPUTS_DIR.exists():
        return []
    date_prefix = output_date.strftime("%Y%m%d")
    found: list[Path] = []
    for n in range(1, 6):
        pattern = f"r4_consensus_round_{n}-{date_prefix}-*.md"
        matches = sorted(COWORK_OUTPUTS_DIR.glob(pattern))
        if matches:
            found.append(matches[-1])
    return found


def _write_r4_aggregate_markdown(result: dict[str, Any], output_date: date) -> Path:
    """写 r4_aggregate markdown 报告 · PM2 cowork_outputs_pusher 60s 扫该目录推飞书"""
    COWORK_OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M")
    output_path = COWORK_OUTPUTS_DIR / f"r4_aggregate-{timestamp}.md"
    action = result.get("action", "unknown")
    if action == "skip":
        body = (
            f"# 漏斗 R4 聚合 · {output_date.isoformat()}\n\n"
            f"**结果**:{result['reason']}\n\n"
            f"- judgment_vote: {result['judgment_vote']}\n"
            f"- judgment_unanimity: {result['judgment_unanimity']}\n"
            f"- sigma: {result['sigma']}\n"
            f"- mean_confidence: {result['mean_confidence']}\n\n"
            f"_{result['note']}_\n"
        )
    elif action == "recommend":
        body = (
            f"# 漏斗 R4 聚合 · {output_date.isoformat()}\n\n"
            f"**推荐方向**:{result['judgment']}\n"
            f"**平均置信度**:{result['confidence']}/10\n"
            f"**一致性**:{result['unanimity']:.0%}\n"
            f"**置信度方差 σ**:{result['sigma']}\n"
            f"**采样数**:{result['sample_count']}\n\n"
            f"_PM2 cowork_outputs_pusher 60s 推飞书_\n"
        )
    else:
        body = f"# R4 聚合 · 未知 action={action}\n\n```json\n{json.dumps(result)}\n```\n"
    output_path.write_text(body, encoding="utf-8")
    return output_path


# ⚠️ DEC-085 v8.0 废弃(2026-05-29 · Step 25.D cutover)· r4_aggregate 20:30 投票聚合不再需要
# R4 递进三阶段(r4_early_scan 03:30 / r4_consensus 04:45 / r4_final 05:45[DEC-159 前移])→ evening_recommendation
# 07:30 综合直喂 · 无独立 20:30 聚合步 · @scheduled_job 注册已移除(cron 不再 fire)
# 函数体 + 投票算法 helper 保留留 git history + 单测复用(evening 综合 3 round 逻辑参考)
# 详见 docs/decisions/DEC-085-systematic-upgrade-v8-2026-05-29.md 第 6 节
def job_r4_aggregate() -> dict[str, Any]:
    """漏斗 R4 投票聚合 · 工作日 20:30

    DEC-075 P0-3 + P0-5b 治本(2026-05-21):
    - **优先级 1 · PG-first**:走 query_decisions(task_id='r4_consensus_round_N') 真核结构化字段
      真因:LLM 真核走 record_decision MCP 落 PG 时已结构化 action_type enum + confidence int ·
            md parse 真核 buffett 信难解(5/16-5/21 6 天连续 parse fail)
      要求:alembic 0020 ship(PG decisions 加 task_id 列)+ LLM 真核 record_decision 传 task_id
    - **优先级 2 · md fallback**:走 var/cowork_outputs/r4_consensus_round_N-*.md
      regex 宽松 match(buffett 信内嵌 + 老 yaml block · DEC-075 P0-3 NEW)
    - 任一源 ≥2 round 真核 parse 成功 → aggregate · 否则 graceful skip

    依赖 Cowork r4_consensus_round_1~5 task 写真核 PG decisions(task_id=...) +
    markdown 到 var/cowork_outputs/。
    Cowork task 真核未 ship 时 · PG 0 行 + md 0 文件 · graceful skip(log warning 不 raise)。
    """
    today = date.today()
    rounds: list[dict[str, Any]] = []
    sources_used: list[str] = []  # 真核审计:每 round 数据源(pg / md)
    parse_errors: list[str] = []

    # ── 优先级 1 · PG-first(走 alembic 0020 加的 decisions.task_id)──
    pg_hit_count = 0
    for n in range(1, 6):
        pg_row = _query_round_from_pg(n, today)
        if pg_row is not None:
            rounds.append(pg_row)
            sources_used.append(f"r{n}=pg")
            pg_hit_count += 1

    # ── 优先级 2 · md fallback(PG 未命中的 round)──
    pg_hit_rounds = {int(s.split("=")[0].lstrip("r")) for s in sources_used if "=pg" in s}
    round_paths = _find_round_outputs(today)
    md_hit_count = 0
    for p in round_paths:
        # 真核解析文件名 round_num(防 PG 已命中重复)
        match = re.search(r"r4_consensus_round_(\d+)-", p.name)
        if match is None:
            continue
        round_num = int(match.group(1))
        if round_num in pg_hit_rounds:
            continue  # PG 已有 · 跳过 md(优先级 1 已用)
        try:
            parsed = _parse_round_output(p.read_text(encoding="utf-8"))
            rounds.append(parsed)
            sources_used.append(f"r{round_num}=md")
            md_hit_count += 1
        except ValueError as e:
            parse_errors.append(f"{p.name}: {e}")
            logger.warning(f"r4_aggregate · md parse fail · {p.name}: {e}")

    if len(rounds) < 2:
        logger.error(
            f"r4_aggregate · 仅 {len(rounds)} round 真核解析成功 · skip · "
            f"pg_hit={pg_hit_count} md_hit={md_hit_count} errors={parse_errors}"
        )
        if not rounds and not round_paths:
            return {"action": "no_input", "rounds_found": 0}
        return {
            "action": "parse_fail",
            "rounds_parsed": len(rounds),
            "pg_hit": pg_hit_count,
            "md_hit": md_hit_count,
            "errors": parse_errors,
        }

    result = _aggregate_consensus(rounds)
    output_path = _write_r4_aggregate_markdown(result, today)
    logger.info(
        f"r4_aggregate · action={result['action']} rounds={len(rounds)} "
        f"sources=[{','.join(sources_used)}] output={output_path.name}"
    )
    return {
        **result,
        "output": str(output_path),
        "rounds_used": len(rounds),
        "sources_used": sources_used,
        "pg_hit": pg_hit_count,
        "md_hit": md_hit_count,
    }


# ⚠️ DEC-122 批2-4(2026-06-10)· evening 交付时刻记录 + 漂移检测(治 A2 交付漂移无可见性)
# pushed marker 格式:`<!-- pushed: 2026-06-10T08:26:31 -->`(秒级 · DEC-059 双因子)·
# 提取 push 时刻写 .state/evening_delivery_times.json · 连续 2 交易日 >08:15 → normal 提醒卡
_EVENING_PUSHED_AT_RE = re.compile(r"<!--\s*pushed:\s*(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})")
_DELIVERY_DRIFT_THRESHOLD = "08:15:00"
_DELIVERY_LOG_KEEP_DAYS = 14


# ────────────────────────────────────────────────────────────
# Layer 2 / 会话 json 的时间与名字解析助手(`night_chain_status` / `orphan_output_patrol` /
# `dst_cron_reminders` / `schedule_reconcile` 等复用 · DEC-157 TZ-02:cron 是机器本地墙钟)
# ────────────────────────────────────────────────────────────
_COWORK_BJ_TZ = timezone(timedelta(hours=8))


def _epoch_ms_to_bj(ms: Any) -> datetime | None:
    """epoch 毫秒(UTC · Cowork session json createdAt/errorAt)→ 北京 aware datetime."""
    try:
        return datetime.fromtimestamp(float(ms) / 1000.0, tz=UTC).astimezone(_COWORK_BJ_TZ)
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _cowork_task_name_from_filepath(file_path: str) -> str:
    """scheduled-tasks.json filePath → task 名(= 产物文件前缀 = scheduled-tasks/<task>/ 目录名)."""
    parts = [p for p in (file_path or "").replace("\\", "/").split("/") if p]
    return parts[-2] if len(parts) >= 2 else (parts[-1] if parts else "")


def _cron_dow_matches(dow_field: str, today_dow: int) -> bool:
    """cron DOW 字段(0/7=Sun · 1=Mon..6=Sat · 支持 * / a-b / 逗号)是否匹配 today_dow(Sun=0..Sat=6)."""
    if dow_field in ("*", "?"):
        return True
    for part in dow_field.split(","):
        part = part.strip()
        if "-" in part:
            a, _, b = part.partition("-")
            try:
                lo, hi = int(a) % 7, int(b) % 7
            except ValueError:
                continue
            if lo <= today_dow <= hi:
                return True
        else:
            try:
                if int(part) % 7 == today_dow:
                    return True
            except ValueError:
                continue
    return False


def _parse_lastrun_bj(s: str | None) -> datetime | None:
    """lastRunAt(UTC ISO · 可能带 Z)→ 北京时区 aware datetime · 解析失败返 None."""
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(_COWORK_BJ_TZ)


__all__ = [
    "job_r4_aggregate",
    "_parse_lastrun_bj",
    "_aggregate_consensus",
    "_parse_round_output",
    "_find_round_outputs",
    "_query_round_from_pg",
    "_VALID_ACTION_VERBS",
    "_cowork_task_name_from_filepath",
    "_cron_dow_matches",
    "_epoch_ms_to_bj",
    "_find_cowork_layer2_json",
    "_resolve_cowork_layer2_base",
]
