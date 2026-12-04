"""定时任务槽看门狗(W1-7 · 2026-09-11 · AUDIT-2026-09-11 N5 · DEC-258 2026-10-02 载体改线)· 0-LLM 只读 + 一张 P0 卡

## DEC-258(2026-10-02)改了什么(模块名 / operation 名不改 · JOBS / SELF_CHECKS 指针不断)

- 起跑证据第三项 `lastRunAt` 改读该任务 `runner` 的注册表(`task_runner_registry.read_all_task_regs` · Claude Code
  侧注册表同样有 `lastRunAt`)—— 不是「源断」,是换口;
- `skipped_limit`(调度器并发上限跳过 · `night_chain_status` 判)**不是未起跑**,不推 P0(槽本就不会 fire);
- 卡面:Claude Code 本地任务只在桌面 app 打开且电脑未睡眠时 fire ⇒ 卡上印「请打开 Claude 桌面应用」;
  Cowork 残留任务才印 VM 起停行。

## 病(2026-09-11 实证)

Claude 应用自动更新 ⇒ Cowork VM 09:45 停摆到 13:30(`cowork-service.log` 11:45:12 `VM stopped` →
15:30:21 `VM started`,机器本地时)⇒ `endgame_plan_am` 10:30 槽晚跑 **181 分钟**,与 pm 槽只隔 10 分钟;
**系统层没有任何告警知道这件事** —— `night_chain_status` 只在 08:50 与 18:20 评估,白天两槽在
`night_chain_runs` 里整天 `pending`。两槽棘轮设计当天失效,用户不知道。

## 做什么(扩 `night_chain_status`,不另造一套观测 · 段五禁做)

每 15 分钟对 `night_chain_status.ALL_TASKS` 的每个期望槽:`expected_at + GRACE_MIN` 已过,而
**三者皆无**(终稿新于期望 / ckpt 心跳新于期望 / Layer 2 `scheduled-tasks.json` 的 `lastRunAt`
新于期望)且无会话 ⇒ 推 **P0 卡**「Cowork 槽 <task> 未起跑 · VM 状态 <service log 最后一条起停行> ·
请打开 Claude 应用」。每槽只推一次(`alert_history` 同键 + 进程内集合)。
同时每 tick 把观测落 `night_chain_runs`(与 08:50 / 18:20 同一写口 `persist`)⇒ 白天两槽的
verdict 与 `late_min` 在 15:30 之前就补评过了,18:20 日报读到的是评过的账。

🔴 它**不写终态、不触发任何 Cowork 任务**(红线 8);补跑归用户,卡只说(略)。
🔴 会话面不可读(`unknown`)**不判未起跑** —— 「没查成」≠「没起跑」(铁律 43.1)。
🔴 **非开庭夜(`is_council_night` · DEC-239 D11)不对账不推卡,只落真起跑过的槽**(`#771` · DEC-255 · 2026-09-28):期望槽来自 Layer 2 cron,
cron 不认节假日 ⇒ 09-27 为周六庭日推过 7 张假 P0。交易日的白天两槽属前一庭日,那一庭日恒为开庭夜 ⇒ 覆盖不变。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import is_council_night, now_cn
from src.fetch.night_chain_status import (
    _CN,
    SlotObs,
    build_status,
    persist,
    report_court_day,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 期望时刻之后多久还没任何起跑证据才算「未起跑」(daemon jitter 实测 1~11 分钟 · 留 15)
GRACE_MIN = 15
#: Layer 2 `lastRunAt` 允许比期望时刻早多少(daemon 偶尔提前 fire)
LAST_RUN_EARLY_TOL_MIN = 5
COWORK_SERVICE_LOG = Path(r"C:\ProgramData\Claude\Logs\cowork-service.log")
#: 服务日志里 VM 起停行的真实字样(2026-09-11 现查:`[VM] VM stopped` / `[VM] VM started successfully` /
#: `[VM] Stopping VM...` / `[VM] Starting VM with config: …`)· 时间戳为**机器本地时**(UTC+10)
_VM_LINE_RE = re.compile(
    r"^(?P<ts>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})\.\d+ \[VM\] "
    r"(?P<what>VM started successfully|VM stopped|Stopping VM|Starting VM)"
)
#: 本进程已推过的槽键(与 `alert_history` 同日去重双保险 · fail-open 那一侧靠它)
_PUSHED: set[str] = set()


def read_layer2_last_run(reg_path: Path | None = None) -> dict[str, datetime] | None:
    """{task: lastRunAt(北京 aware)} · 读不到返 None(「没查成」要分得开).

    DEC-258:不传 `reg_path` ⇒ 两套注册表合并(每任务取它 yaml 声明的 runner 那条 · `read_all_task_regs`);
    传了 ⇒ 只读那一份(单注册表语义 · 测试注入)。
    """
    from src.scheduler.task_runner_registry import (
        RUNNER_COWORK,
        read_all_task_regs,
        read_registry,
    )

    if reg_path is not None:
        regs = read_registry(RUNNER_COWORK, reg_path)
        if regs is None:
            return None
        return {k: v.last_run_at for k, v in regs.items() if v.last_run_at is not None}
    merged, readable = read_all_task_regs()
    if not any(readable.values()):
        return None
    return {k: v.last_run_at for k, v in merged.items() if v.last_run_at is not None}


def vm_state_line(log_path: Path = COWORK_SERVICE_LOG, *, tail_bytes: int = 512_000) -> str:
    """`cowork-service.log` 尾部最后一条 VM 起停行 → 「VM stopped @ 2026/09/11 11:45:12(机器本地时)」.

    读不到 / 没有起停行 ⇒ 如实说,不猜「Running」。
    """
    try:
        size = log_path.stat().st_size
        with log_path.open("rb") as f:
            f.seek(max(0, size - tail_bytes))
            chunk = f.read().decode("utf-8", errors="replace")
    except OSError:
        return "cowork-service.log 读不到"
    for line in reversed(chunk.splitlines()):
        m = _VM_LINE_RE.match(line)
        if m:
            return f"{m.group('what')} @ {m.group('ts')}(机器本地时)"
    return "服务日志尾部无 VM 起停行"


def slot_not_started(
    slot: SlotObs,
    *,
    now_bj: datetime,
    terminal_fresh: bool,
    last_run: datetime | None,
) -> bool:
    """未起跑判据(纯函数):期望 + 宽限已过 ∧ 无会话 ∧ 终稿不新 ∧ 心跳不新于期望 ∧ lastRunAt 不新于期望.

    `unknown`(会话面不可读)不判 —— 那是「没查成」。`pending` 只在期望已过宽限时才会走到这里。
    """
    exp = slot.expected_at
    if exp is None:
        return False
    if now_bj < exp + timedelta(minutes=GRACE_MIN):
        return False
    if slot.session_id is not None or slot.fired_at is not None:
        return False
    # `skipped_limit`(DEC-258 A2)不在这里:调度器自己记了「并发上限跳过」,槽本就不会 fire
    if slot.verdict not in ("absent", "pending"):
        return False
    if terminal_fresh:
        return False
    if slot.heartbeat_last is not None and slot.heartbeat_last >= exp:
        return False
    return not (
        last_run is not None and last_run >= exp - timedelta(minutes=LAST_RUN_EARLY_TOL_MIN)
    )


def slot_key(task: str, court_d: Any, slot_no: int) -> str:
    return f"cowork_slot_watchdog:{task}:{str(court_d).replace('-', '')}:{slot_no}"


def _push_not_started(slot: SlotObs, court_d: Any, *, vm: str, last_run: datetime | None) -> str:
    from src.feishu.alerts import _safe_send
    from src.feishu.cards import CardPayload

    exp_txt = f"{slot.expected_at.astimezone(_CN):%m-%d %H:%M}" if slot.expected_at else "—"
    lr_txt = f"{last_run.astimezone(_CN):%m-%d %H:%M}" if last_run else "无 / 读不到"
    runner = slot.runner or "claude_code"
    state_line = (
        f"VM 状态(cowork-service.log 最后一条起停行):{vm}"
        if runner == "cowork"
        else "载体:Claude Code Desktop 本地定时任务 —— 只在桌面 app 打开且电脑未睡眠时 fire(官方);"
        "app 关着 / 睡眠中错过的时刻,下次打开只补最近一次"
    )
    payload = CardPayload(
        template="D",
        urgency="urgent",
        priority="urgent",  # 本系统 P0 = HookPriority "urgent"(cards.py 三值)
        title=f"⛔ 定时任务槽未起跑 · {slot.task} #{slot.slot_no} 期望 {exp_txt}",
        info_lines=[
            f"槽:{slot.task} #{slot.slot_no} · 载体 {runner} · 期望 {exp_txt}(北京)· 宽限 {GRACE_MIN} 分钟已过",
            f"三项起跑证据皆无:终稿不新于期望 · ckpt 心跳 {slot.heartbeat_last.astimezone(_CN):%H:%M} · 注册表 lastRunAt {lr_txt}"
            if slot.heartbeat_last
            else f"三项起跑证据皆无:终稿不新于期望 · ckpt 无心跳 · 注册表 lastRunAt {lr_txt}",
            state_line,
            "09-11 先例:应用自动更新 ⇒ Cowork VM 09:45–13:30 停摆 ⇒ am 槽晚跑 181 分钟且系统零告警(N5)",
        ],
        guidance=[
            "1. **请打开 Claude 桌面应用**(两套调度器都随 app 起;app 更新 / 退出 / 电脑睡眠 = 全部定时任务停摆)",
            "2. app 起来后调度器会补发最近一次错过的 fire(槽仍算原槽 · `late_min` 记账);不必手动补跑",
            "3. 触发归用户(红线 8)· 本卡只报(略),不写终态、不代跑;并发上限跳过的槽记 `skipped_limit`,不在本卡",
        ],
        project_action_block=(
            "⛔ **定时任务槽看门狗**(W1-7 · 0-LLM · 每 15 分钟 · 每槽只报一次 · DEC-258 两套载体)\n\n"
            "```bash\n"
            "uv run python -m src.fetch.night_chain_status            # 现算各槽\n"
            "```\n"
            f"账本:`night_chain_runs` court_day={court_d} task={slot.task} slot_no={slot.slot_no}"
        ),
        freshness_grade="realtime",
    )
    return _safe_send(payload, slot_key(slot.task, court_d, slot.slot_no))


def run_cowork_slot_watchdog(now: datetime | None = None, *, push: bool = True) -> dict[str, Any]:
    """一次 tick:观测 → 落账(补评白天两槽)→ 未起跑的槽各推一张 P0 卡(每槽一次)."""
    from src.feishu.dispatch import _same_day_already_pushed

    n = now or now_cn()
    d = report_court_day(n)
    status = build_status(d, now_bj=n, with_expected_set=False)
    if not is_council_night(d):
        # 🔴 #771 b(2026-09-28)· 非开庭夜:不落账、不推「槽未起跑」。期望槽只来自 Layer 2 cron(夜链三任务 `* * *` ·
        #    两槽 `1-5`),cron 不认节假日 ⇒ 原来照样落 `absent` 并推 P0 —— 2026-09-27 11:45~11:46 为庭日 09-26(周六)
        #    推了 7 张假 P0,09-19 / 09-24 / 09-26 各 7 行 `absent` 进账本;国庆 10-01~10-07 会更多。
        #    白天两槽不受影响:交易日 T 的两槽属庭日 T-1,而 T-1 是开庭夜 ⟺ T 是交易日(`is_council_night` 单一真相)。
        #    `build_status` 仍照跑:其中的限额死登记(`register_quota_pauses`)是账号级真事实,非开庭夜也要认。
        # ⚠️ 但**有会话证据**的槽照落(DEC-255 · 保 DEC-240 §4 验收读数「非开庭夜三任务 fire 次数 = 0」可读):
        #    完全不落账 ⇒ 假日里真起跑过的会话(如 09-25 13:09 那几场)在账本与周表上一起消失,而那正是该被看见的
        #    异常。只落「真 fire 过」的槽(会话 id / fire 时刻 / 心跳任一在),不落 `absent`、不推卡。
        fired = [
            x
            for x in status.get("slots") or []
            if x.session_id is not None or x.fired_at is not None or x.heartbeat_last is not None
        ]
        rows_fired = persist({**status, "slots": fired}) if fired else 0
        return {
            "status": "skip",
            "court_day": d.isoformat(),
            "why": f"庭日 {d} 非开庭夜(次一日历日非交易日 · DEC-239 D11)⇒ 不对账不推卡(真起跑的槽照落)",
            "rows": rows_fired,
            "fired_off_night": [f"{x.task}#{x.slot_no}" for x in fired],
            "alarms": [],
            "skipped_dup": 0,
            "vm": None,
            "pause": (status.get("pause") or {}).get("paused_until"),
        }
    rows = persist(status)
    last_runs = read_layer2_last_run()
    vm: str | None = None
    alarms: list[dict[str, Any]] = []
    skipped_dup = 0
    for slot in status.get("slots") or []:
        info = status["tasks"].get(slot.task) or {}
        if info.get("shadow"):
            continue  # DEC-260 · 干跑影子任务:槽照落账,不推「槽未起跑」P0(产物仍由一比一任务负责)
        lr = (last_runs or {}).get(slot.task)
        if not slot_not_started(
            slot, now_bj=n, terminal_fresh=bool(info.get("terminal_fresh")), last_run=lr
        ):
            continue
        key = slot_key(slot.task, d, slot.slot_no)
        if key in _PUSHED or _same_day_already_pushed(key):
            skipped_dup += 1
            continue
        if vm is None:
            vm = vm_state_line() if (slot.runner or "") == "cowork" else "n/a(claude_code)"
        outcome = _push_not_started(slot, d, vm=vm, last_run=lr) if push else "dry"
        _PUSHED.add(key)
        alarms.append(
            {
                "task": slot.task,
                "slot_no": slot.slot_no,
                "expected_at": slot.expected_at.isoformat(timespec="minutes")
                if slot.expected_at
                else None,
                "outcome": outcome,
            }
        )
        logger.warning(
            f"cowork_slot_watchdog · 槽未起跑 · {slot.task} #{slot.slot_no} 期望 "
            f"{slot.expected_at} · VM {vm} · 推卡 {outcome}"
        )
    return {
        "status": "ok",
        "court_day": d.isoformat(),
        "rows": rows,
        "alarms": alarms,
        "skipped_dup": skipped_dup,
        "vm": vm,
        "layer2_last_run_readable": last_runs is not None,
    }


@scheduled_job(
    trigger="cron",
    operation="cowork_slot_watchdog",
    trading_day_only=False,  # 每天 tick · 期望槽 = Layer 2 cron ∧ 开庭夜(函数内 `is_council_night` 判 · #771)
    minute="*/15",
)
def job_cowork_slot_watchdog() -> dict[str, Any]:
    """每 15 分钟 · 定时任务各期望槽起跑证据核(两套载体)→ 未起跑推 P0(每槽一次)· 同时补评 night_chain_runs."""
    return run_cowork_slot_watchdog()


__all__ = [
    "GRACE_MIN",
    "read_layer2_last_run",
    "run_cowork_slot_watchdog",
    "slot_key",
    "slot_not_started",
    "vm_state_line",
]
