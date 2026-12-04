"""LLM 定时任务的注册表 / 会话读口 · 按 `runner` 参数化(DEC-258 · 2026-10-02 · 0-LLM 只读)

## 为什么有这个模块

2026-10-02 起夜链 / 两槽 / 周任务从 Cowork 本机任务搬到 **Claude Code Desktop 本地定时任务**
(官方 10-06 起移除 Cowork「只在本机」开关;09-25 ~ 09-27 已发生过一次自动搬云事故)。
两套调度器各有一份注册表与会话 json,**布局与 schema 同构**:

| | Cowork | Claude Code Desktop |
|---|---|---|
| 注册表 | `<Roaming>/Claude/local-agent-mode-sessions/<top>/<ws>/scheduled-tasks.json` | `<Roaming>/Claude/claude-code-sessions/<top>/<ws>/scheduled-tasks.json` |
| 任务条目 | `id / cronExpression / enabled / filePath / lastRunAt / lastScheduledFor / userSelectedFolders` | `id / cronExpression|fireAt / enabled / filePath / cwd / lastRunAt / lastScheduledFor` |
| 跳过记录 | `recordedSkips[task] = [{at, reason:'global_limit'}]` | 同 |
| prompt 文件 | `Documents/Claude/Scheduled/<task>/SKILL.md` | `~/.claude/scheduled-tasks/<task>/SKILL.md` |
| 会话 meta | `<ws>/local_<id>.json`(`sessionType='scheduled'` + `scheduledTaskId`) | 同目录 `local_<id>.json`(`scheduledTaskId` · 无 `sessionType`) |

同构 ⇒ **一份解析器,`runner` 作参数**;各读方(`night_chain_status` / `cowork_slot_watchdog` /
`schedule_reconcile` / `dst_cron_reminders` / `rule_budget` / `gen_system_map` / `orphan_output_patrol`)
只经本模块读注册表,不再各自 glob(铁律 40.3 #1 · 2026-10-02 前 Layer 2 读法散在 10 个模块里)。

## 单一真相的分工(DEC-258)

- **任务清单 / cron / tz / 期望北京 / runner** = `config/schedule_expected.yaml`(`load_expected`);
- **enabled 真值 / lastRunAt / 跳过记录 / 会话** = 该任务 `runner` 对应的注册表与会话目录(本模块现读);
- 任务名 = prompt 文件父目录名(两套调度器都是 `filePath` 指 `<task>/SKILL.md`);Claude Code 侧 `id` 与它相等。

## 纪律

- 读不到返 `None`,不返空(「没查成」≠「查了没有」· 铁律 43.1);单个 json 读坏跳过那一个。
- 本模块**不写**任何注册表(两边的 daemon 都会用内存态回写 · DEC-122 实证)。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from src.core.logging import get_logger
from src.scheduler.funnel_jobs import (
    _COWORK_BJ_TZ,
    CLAUDE_CODE_APP_SUBDIR,
    COWORK_APP_SUBDIR,
    _cowork_task_name_from_filepath,
    _epoch_ms_to_bj,
    _find_cowork_layer2_json,
    _resolve_claude_app_dir,
)

logger = get_logger("fetch")

RUNNER_COWORK = "cowork"
RUNNER_CLAUDE_CODE = "claude_code"
RUNNERS: tuple[str, ...] = (RUNNER_COWORK, RUNNER_CLAUDE_CODE)
#: yaml 里没写 `runner` 的任务按它算(DEC-258 起七条现役任务都显式写 claude_code;缺省只为旧条目兜底)
DEFAULT_RUNNER = RUNNER_CLAUDE_CODE

_APP_SUBDIR = {RUNNER_COWORK: COWORK_APP_SUBDIR, RUNNER_CLAUDE_CODE: CLAUDE_CODE_APP_SUBDIR}

_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_PATH = _ROOT / "config" / "schedule_expected.yaml"
#: Claude Code Desktop 的 prompt 文件目录(官方:`~/.claude/scheduled-tasks/<name>/SKILL.md`)
CLAUDE_CODE_PROMPT_DIR = Path.home() / ".claude" / "scheduled-tasks"
#: Cowork 的 Layer 1 stub 目录(铁律 31 v4 时代 · 90 天回滚窗内仍在)
COWORK_STUB_DIR = Path.home() / "Documents" / "Claude" / "Scheduled"

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n", re.S)


def prompt_body(text: str) -> str:
    """SKILL.md 去 frontmatter 后的正文(CRLF 归一 · 去尾空白)—— 两套载体比对 prompt 只比这一段.

    Claude Code 的 `create_scheduled_task` 自己写 frontmatter(name / description),Cowork stub 的
    frontmatter 是人手写的;正文才是真正交给 LLM 的 prompt。
    """
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    t = _FRONTMATTER_RE.sub("", t, count=1)
    return t.strip()


@dataclass
class TaskReg:
    """注册表里的一条任务(两套调度器同形)."""

    task: str
    runner: str
    cron: str | None
    enabled: bool
    file_path: str
    fire_at: datetime | None = None  # 一次性任务(Claude Code `fireAt` · 北京)
    last_run_at: datetime | None = None  # 北京 aware
    last_scheduled_for: datetime | None = None  # UTC aware(排程点 · 对 catch-up / jitter 免疫)
    cwd: str | None = None
    display_name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExpectedTask:
    """`schedule_expected.yaml` 的一行.

    DEC-260(批 1 · 夜链主干合一)加四个可选键:
    - `segments`:这条任务**产哪些段的终稿**(产物名 = `night_chain_status.TERMINAL_SPECS` 键)。一比一任务不写(= 自己);
      合一任务 `night_chain_trunk` 写 `[mainline_review, daily_council]` ⇒ 账本按任务记槽、按段核终稿。
    - `shadow`:干跑影子任务 —— 槽照观测、不进 urgent、不推「槽未起跑」P0、不认领任何段的产物(产物仍由一比一任务负责)。
    - `retry_of`:它只是父任务的**重试槽**(`night_chain_trunk_retry`)⇒ 夜链状态把它的 fire 时刻并进父任务的槽列表(slot_no 顺排),
      不单列任务;对账仍按它自己的名字核注册表 cron。
    - `dry_run`:spec 的干跑开关(写口走纸面调用 · 产物进 `_work/_dryrun/`)—— 只给 LLM 读(`load_expected` 原样透出),0-LLM 不据它判。
    """

    task: str
    runner: str
    cron: str | None
    tz: str | None
    beijing: str
    dow: str | None
    pending: bool = False
    segments: tuple[str, ...] = ()
    shadow: bool = False
    retry_of: str | None = None
    dry_run: bool = False


@dataclass
class Expected:
    tasks: dict[str, ExpectedTask]
    ignore: set[str]
    path: Path

    def runner_of(self, task: str) -> str | None:
        t = self.tasks.get(task)
        return t.runner if t else None

    def producer_of(self, segment: str) -> str | None:
        """哪条**非影子、非重试**任务产这段终稿 · 先认 `segments` 声明,再认同名任务;都没有返 None(DEC-260)."""
        for name, t in self.tasks.items():
            if not t.shadow and t.retry_of is None and segment in t.segments:
                return name
        own = self.tasks.get(segment)
        if own is not None and not own.shadow and own.retry_of is None:
            return segment
        return None

    def aux_of(self, task: str) -> tuple[str, ...]:
        """挂在 `task` 名下的重试槽任务名(`retry_of == task`)· 按名排序."""
        return tuple(sorted(n for n, t in self.tasks.items() if t.retry_of == task))


# ────────────────────────────── 路径 ──────────────────────────────


def runner_sessions_base(runner: str) -> Path:
    """该载体的 `<top>/<ws>` 根目录(注册表与会话 json 都在它下面)."""
    if runner not in _APP_SUBDIR:
        raise ValueError(f"runner 非法:{runner!r} ∉ {RUNNERS}")
    return _resolve_claude_app_dir(_APP_SUBDIR[runner])


def find_registry_json(runner: str) -> Path | None:
    """该载体的 scheduled-tasks.json · 找不到返 None.

    Cowork:沿用 `_find_cowork_layer2_json`(优先 `userSelectedFolders` 含 China-invest 的 workspace)。
    Claude Code:glob `*/*/scheduled-tasks.json`,优先任务 `cwd` 含 China-invest 的那份;
    一份都没有任务条目时返**最新的那份文件**(空注册表也是「读到了」,不是「没查成」)。
    """
    if runner == RUNNER_COWORK:
        return _find_cowork_layer2_json()
    base = runner_sessions_base(runner)
    if not base.exists():
        return None
    try:
        candidates = sorted(base.glob("*/*/scheduled-tasks.json"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return None
    if not candidates:
        return None
    for path in reversed(candidates):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for t in data.get("scheduledTasks") or []:
            if "China-invest" in str(t.get("cwd") or ""):
                return path
    return candidates[-1]


def prompt_dir(runner: str) -> Path:
    """该载体的 prompt / stub 目录."""
    return CLAUDE_CODE_PROMPT_DIR if runner == RUNNER_CLAUDE_CODE else COWORK_STUB_DIR


# ────────────────────────────── 注册表 ──────────────────────────────


def _parse_iso_utc(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def task_name_from_entry(entry: dict[str, Any]) -> str:
    """任务名 = `filePath` 的父目录名(两套都如此);缺 filePath 退 `id`."""
    name = _cowork_task_name_from_filepath(str(entry.get("filePath") or ""))
    return name or str(entry.get("id") or "")


def read_registry(runner: str, path: Path | None = None) -> dict[str, TaskReg] | None:
    """{task: TaskReg} · 注册表读不到 / 解析失败返 None."""
    reg = path if path is not None else find_registry_json(runner)
    if reg is None or not reg.is_file():
        return None
    try:
        data = json.loads(reg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(f"task_runner_registry · {runner} 注册表解析失败 · {type(e).__name__}: {e}")
        return None
    out: dict[str, TaskReg] = {}
    for t in data.get("scheduledTasks") or []:
        if not isinstance(t, dict):
            continue
        name = task_name_from_entry(t)
        if not name:
            continue
        lr = _parse_iso_utc(t.get("lastRunAt"))
        out[name] = TaskReg(
            task=name,
            runner=runner,
            cron=(str(t["cronExpression"]).strip() if t.get("cronExpression") else None),
            enabled=bool(t.get("enabled")),
            file_path=str(t.get("filePath") or ""),
            fire_at=_epoch_ms_to_bj(t.get("fireAt")) if t.get("fireAt") else None,
            last_run_at=lr.astimezone(_COWORK_BJ_TZ) if lr else None,
            last_scheduled_for=_parse_iso_utc(t.get("lastScheduledFor")),
            cwd=(str(t.get("cwd")) if t.get("cwd") else None),
            display_name=(str(t.get("displayName")) if t.get("displayName") else None),
            raw=t,
        )
    return out


def recorded_skips(runner: str, path: Path | None = None) -> dict[str, list[datetime]] | None:
    """{task: [跳过时刻(北京)]} · 两套调度器都会因全局并发上限跳过槽(`reason='global_limit'`).

    ⚠️ 注册表只保留每任务**最近一条**(2026-10-02 现查:七条任务各 ≤1 条)⇒ 老槽的跳过记录会被覆盖,
    对不上时间戳就如实 `absent`,不猜(DEC-258 §0.6)。
    """
    reg = path if path is not None else find_registry_json(runner)
    if reg is None or not reg.is_file():
        return None
    try:
        data = json.loads(reg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    out: dict[str, list[datetime]] = {}
    for task, items in (data.get("recordedSkips") or {}).items():
        for it in items or []:
            if not isinstance(it, dict):
                continue
            at = _epoch_ms_to_bj(it.get("at"))
            if at is not None:
                out.setdefault(str(task), []).append(at)
    return out


# ────────────────────────────── 期望表 ──────────────────────────────


def load_expected(path: Path | None = None) -> Expected:
    """读 `schedule_expected.yaml` → Expected(任务 · ignore · 路径)· 读不到抛(期望表缺失是配置事故)."""
    p = path if path is not None else EXPECTED_PATH
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    tasks: dict[str, ExpectedTask] = {}
    for k, v in (raw.get("tasks") or {}).items():
        v = v or {}
        runner = str(v.get("runner") or DEFAULT_RUNNER)
        if runner not in RUNNERS:
            logger.warning(
                f"schedule_expected · {k} 的 runner={runner!r} 不在 {RUNNERS} ⇒ 按 {DEFAULT_RUNNER}"
            )
            runner = DEFAULT_RUNNER
        tasks[str(k)] = ExpectedTask(
            task=str(k),
            runner=runner,
            cron=(str(v["cron"]).strip() if v.get("cron") else None),
            tz=(str(v.get("tz")).upper() if v.get("tz") else None),
            beijing=str(v.get("beijing") or ""),
            dow=(str(v.get("dow")) if v.get("dow") is not None else None),
            pending=bool(v.get("pending")),
            segments=tuple(str(x) for x in (v.get("segments") or ())),
            shadow=bool(v.get("shadow")),
            retry_of=(str(v["retry_of"]) if v.get("retry_of") else None),
            dry_run=bool(v.get("dry_run")),
        )
    for name, t in tasks.items():
        if t.retry_of is not None and t.retry_of not in tasks:
            logger.warning(
                f"schedule_expected · {name}.retry_of={t.retry_of!r} 不在任务表 ⇒ 当独立任务对账"
            )
    return Expected(tasks=tasks, ignore={str(x) for x in (raw.get("ignore") or [])}, path=p)


def _safe_expected() -> Expected | None:
    try:
        return load_expected()
    except Exception as e:  # noqa: BLE001 · 期望表读不到时合并仍能进行(只是没有 runner 偏好)
        logger.warning(f"task_runner_registry · 期望表读不到 · {type(e).__name__}: {e}")
        return None


def read_all_task_regs(
    expected: Expected | None = None,
) -> tuple[dict[str, TaskReg], dict[str, bool]]:
    """两套注册表合并 → ({task: TaskReg}, {runner: readable}).

    规则(`merge_task_regs` · 纯函数):yaml 声明了 runner 的任务**只取那套注册表的条目**;那套注册表可读却没有它
    ⇒ 不拿另一套的旧条目顶上(那是 `schedule_reconcile` 的 `missing` / `dual_enabled` 要报的事 —— 拿 Cowork 的
    `0 16` 顶 pm 槽会报出 60 分钟假漂移,2026-10-02 现算抓到);那套注册表**读不到**才退回另一套(如实降级)。
    yaml 没登记的任务保留各自 runner 的那条(先 Cowork 后 Claude Code 覆盖)。
    """
    exp = expected if expected is not None else _safe_expected()
    readable: dict[str, bool] = {}
    per_runner: dict[str, dict[str, TaskReg] | None] = {}
    for r in RUNNERS:
        regs = read_registry(r)
        readable[r] = regs is not None
        per_runner[r] = regs
    return merge_task_regs(per_runner, exp), readable


def merge_task_regs(
    per_runner: dict[str, dict[str, TaskReg] | None], expected: Expected | None
) -> dict[str, TaskReg]:
    """合并规则本体(纯函数 · 见 `read_all_task_regs` docstring)."""
    merged: dict[str, TaskReg] = {}
    for r in RUNNERS:
        for name, t in (per_runner.get(r) or {}).items():
            want = expected.runner_of(name) if expected else None
            if want is None:
                merged[name] = t  # yaml 没登记:后者覆盖前者(Cowork → Claude Code)
            elif want == r:
                merged[name] = t
            elif per_runner.get(want) is None:
                merged.setdefault(name, t)  # 声明的那套读不到 ⇒ 退回这一套(降级 · 如实)
            # 声明的那套可读却没它 ⇒ 不取(missing / dual_enabled 由对账报)
    return merged


def registry_for_task(task: str, expected: Expected | None = None) -> TaskReg | None:
    """该任务在它 yaml 声明的 runner 注册表里的那一条 · 注册表读不到 / 没登记返 None."""
    exp = expected if expected is not None else _safe_expected()
    runner = (exp.runner_of(task) if exp else None) or DEFAULT_RUNNER
    regs = read_registry(runner)
    return (regs or {}).get(task)


# ────────────────────────────── 会话 ──────────────────────────────


def scan_scheduled_sessions(
    runner: str,
    task: str,
    start_bj: datetime,
    end_bj: datetime,
    *,
    base: Path | None = None,
) -> list[dict[str, Any]] | None:
    """该任务在北京窗 [start, end) 内的定时会话(按 createdAt 升序)· 会话目录不可读返 None.

    返回字典形状与 `night_chain_status.scan_sessions` 的旧约定一致:
    `session_id / created_at / last_activity / error / error_at`。
    Cowork 会话 meta 带 `sessionType='scheduled'`;Claude Code 的没有这个字段,只认 `scheduledTaskId`。
    """
    scan_base = base if base is not None else runner_sessions_base(runner)
    if not scan_base.exists():
        return None
    floor_ts = start_bj.timestamp() - 3600
    out: list[dict[str, Any]] = []
    try:
        candidates = list(scan_base.glob("*/*/local_*.json"))
    except OSError:
        return None
    for path in candidates:
        try:
            if path.stat().st_mtime < floor_ts:
                continue
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if str(d.get("scheduledTaskId") or "") != task:
            continue
        if runner == RUNNER_COWORK and d.get("sessionType") not in (None, "scheduled"):
            continue
        created = _epoch_ms_to_bj(d.get("createdAt"))
        if created is None or not (start_bj <= created < end_bj):
            continue
        out.append(
            {
                "session_id": str(d.get("sessionId") or path.stem),
                "created_at": created,
                "last_activity": _epoch_ms_to_bj(d.get("lastActivityAt")) or created,
                "error": (str(d.get("error"))[:300] if d.get("error") is not None else None),
                "error_at": _epoch_ms_to_bj(d.get("errorAt")),
                "runner": runner,
                "cli_session_id": (str(d.get("cliSessionId")) if d.get("cliSessionId") else None),
            }
        )
    out.sort(key=lambda s: s["created_at"])
    return out


__all__ = [
    "CLAUDE_CODE_PROMPT_DIR",
    "COWORK_STUB_DIR",
    "DEFAULT_RUNNER",
    "EXPECTED_PATH",
    "Expected",
    "ExpectedTask",
    "RUNNERS",
    "RUNNER_CLAUDE_CODE",
    "RUNNER_COWORK",
    "TaskReg",
    "find_registry_json",
    "load_expected",
    "merge_task_regs",
    "prompt_body",
    "prompt_dir",
    "read_all_task_regs",
    "read_registry",
    "recorded_skips",
    "registry_for_task",
    "runner_sessions_base",
    "scan_scheduled_sessions",
    "task_name_from_entry",
]
