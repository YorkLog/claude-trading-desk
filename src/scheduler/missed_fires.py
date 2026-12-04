"""错过的定时 fire —— 机器睡眠 / 进程停摆期间漏跑的 job 点名上卡(0-LLM · 2026-10-08 检查优化官)

## 病(实证 · 不是推断)

APScheduler 的宽限只有 `misfire_grace_time=300` 秒。超过宽限的 fire:
- **进程活着睡过去**:执行器打一行 `was missed by`、发 `EVENT_JOB_MISSED`,本仓**没有任何监听**;
- **醒来被重启**(更常见):`register_all` 读出 jobstore 里过期的 next_run_time,宽限内的保留补跑,
  **宽限外的直接丢掉 —— 不打一行、不推一张卡**。

2026-10-04(国庆 · 周日)这台笔记本两次进入睡眠(Windows Kernel-Power 42 · 原因码 4 = 程序 / 用户发起):
北京 01:22 → 10:27、16:51 → 10-05 09:36 —— 调度器约 17 小时零执行,当天五个周日周度 job
(权重置零 17:30 · 周会对照 18:00 · 主线入场分 18:50 · 候选池 GC 19:00 · 规则预算 19:10)全部漏跑,
**零告警**;四天后 10-08 18:15 接线审计因权重探针过保留期报 6 条 dead_consumer 才露出来。
9-25 以来同类睡眠 7 次,其中两次落在夜链时段(北京 9-24 22:04 · 9-26 01:53)。

## 治(铁律 43.2 · 给它一个机器面)

两条路都收进 `report_missed`:重启时由 `register_all` 交出「宽限外被丢弃的 cron fire」;
运行中由 `EVENT_JOB_MISSED` 监听收集、60 秒合批。只点名 **cron** job(interval job 下一轮自己就跑了),
`trading_day_only` 的 job 若错过的那一刻不是交易日 ⇒ 本来就会跳过,不算漏;落在休市段停机窗内的
(2026-10-16 · `src/core/market_break.py`)⇒ 电脑按计划关着,也不算漏(该补的由 `break_catchup` 补)。
上卡 urgent(调度器空窗 = 全系统停摆,不是单个 job 的毛病)· 本模块**只报不补跑**(补跑有副作用,归人)。
"""

from __future__ import annotations

import threading
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")

#: 运行中漏跑的合批窗(秒)· 醒来那一刻会连着发几十个 EVENT_JOB_MISSED
BATCH_SEC = 60


def _is_trading_day(d: Any) -> bool | None:
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory

        try:
            return bool(is_trading_day(d))
        except Exception:  # noqa: BLE001 · 本进程未加载该年份 ⇒ 现加载
            load_calendar_into_memory([d.year])
            return bool(is_trading_day(d))
    except Exception:  # noqa: BLE001 · 日历读不出 ⇒ 不知道(宁多报)
        return None


def _in_break_window(when: datetime) -> bool:
    """错过的那一刻落在休市段停机窗内吗(电脑按计划关着 · 不算漏跑)· 判不出 ⇒ False(照报)."""
    try:
        from src.core.market_break import in_break_window

        return in_break_window(when)
    except Exception:  # noqa: BLE001
        return False


def _in_boot_gap(when: datetime, now: datetime) -> bool:
    """错过的那一刻落在复市前一天开机线(14:00)之后、本次开机之前吗(DEC-315 · 电脑还没开 · 不算漏跑).

    🔴 DEC-315 独立评审:开机线 = 「用户周日下午 14 点以后开机」,开机晚于线时 [14:00, 开机) 里到点的高频 cron
    会被报漏跑 ⇒ 每个周日一张噪声卡。「本次开机」= 本段开机补跑还没起跑(判据住 `market_break.boot_gap`);
    判不出 ⇒ False(照报)。
    """
    try:
        from src.core.market_break import boot_gap

        return boot_gap(when, now)
    except Exception:  # noqa: BLE001
        return False


def classify_dropped(
    overdue: dict[str, datetime],
    jobs: Iterable[Any],
    now: datetime,
    default_grace: int,
) -> list[tuple[str, datetime]]:
    """jobstore 里过期的 fire → 超出宽限、会被丢掉、且真算漏跑的 (op, 错过时刻)(纯函数 · 按时刻排序).

    `jobs` = registry 的 `RegisteredJob`(读 operation / trigger / trading_day_only / trigger_kwargs)。
    """
    out: list[tuple[str, datetime]] = []
    for job in jobs:
        prev = overdue.get(job.operation)
        if prev is None or job.trigger != "cron":
            continue
        grace = dict(job.trigger_kwargs).get("misfire_grace_time", default_grace)
        if grace is None or (now - prev).total_seconds() <= grace:
            continue  # 宽限内 ⇒ register_all 会保留补跑
        if job.trading_day_only and _is_trading_day(prev.date()) is False:
            continue  # 错过的那一刻非交易日 ⇒ job 本来就会跳过
        if _in_break_window(prev) or _in_boot_gap(prev, now):
            continue  # 休市段停机窗内 / 开机线到本次开机之间 ⇒ 计划内停机(2026-10-16 · DEC-315 · 补跑归 `break_catchup`)
        out.append((job.operation, prev))
    return sorted(out, key=lambda x: x[1])


def report_missed(items: list[tuple[str, datetime]], *, source: str) -> str | None:
    """点名打日志 + 推一张 urgent 卡 · 返推送状态(无项返 None)· 自身失败只记日志."""
    if not items:
        return None
    earliest = min(t for _, t in items)
    names = " · ".join(f"{op}@{t:%m-%d %H:%M}" for op, t in items)
    logger.warning(
        f"missed_fires · {source} · 错过 {len(items)} 个 cron fire(超宽限未补跑)· {names}"
    )
    try:
        from src.feishu.alerts import INTRADAY_CRITICAL_JOB_OPS, _safe_send
        from src.feishu.cards import CardPayload

        crit = [op for op, _ in items if op in INTRADAY_CRITICAL_JOB_OPS]
        src_cn = "重启时发现" if source == "restart" else "运行中发现"
        lines = [f"{op} · 应跑 {t:%m-%d %H:%M}(北京)" for op, t in items[:60]]
        if len(items) > 60:
            lines.append(f"(还有 {len(items) - 60} 个 · 见调度器 err 日志 `missed_fires` 行)")
        payload = CardPayload(
            template="D",
            urgency="urgent",
            title=f"🔴 调度器空窗 · 错过 {len(items)} 个定时 job(最早 {earliest:%m-%d %H:%M} · {src_cn})"[
                :200
            ],
            info_lines=[
                *([f"⚠️ 其中盘中关键 job {len(crit)} 个:{' · '.join(crit)}"] if crit else []),
                *lines,
            ],
            guidance=[
                "1. 这些 job 本轮**没有跑、不会自动补**(超过 5 分钟宽限)—— 常见原因:电脑睡眠 / 调度器进程停摆",
                "2. 要补:在 Code 会话里手动跑对应 job,或等它下一次定时;周度 job 漏一周要看下游周会 / 遥测是否缺这一格",
                "3. 本卡只报不补跑(补跑有副作用,归人)· 2026-10-08 建(10-04 国庆睡眠 17 小时零告警的教训)",
            ],
            project_action_block="🔴 调度器空窗(0-LLM · 只报不补)",
            priority="high",
        )
        key = f"jobs_missed:{earliest:%Y-%m-%d}:{earliest:%H%M}:{len(items)}"
        return str(_safe_send(payload, key))
    except Exception as e:  # noqa: BLE001 · 告警失败不许拖垮调度器启动
        logger.error(f"missed_fires · 推卡失败 · {type(e).__name__}: {e!s:.150}")
        return "failed"


class MissedFireListener:
    """`EVENT_JOB_MISSED` 监听 · 收集后 `BATCH_SEC` 秒合批调 `report_missed`(只收 cron job)."""

    def __init__(self, cron_ops: set[str], batch_sec: float = BATCH_SEC) -> None:
        self.cron_ops = cron_ops
        self.batch_sec = batch_sec
        self._buf: list[tuple[str, datetime]] = []
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None

    def __call__(self, event: Any) -> None:
        op = str(getattr(event, "job_id", "") or "")
        when = getattr(event, "scheduled_run_time", None)
        if op not in self.cron_ops or when is None or _in_break_window(when):
            return
        if _in_boot_gap(when, datetime.now(when.tzinfo)):
            return  # 进程活着睡过开机线、醒来那一刻 APScheduler 报的最后一槽 ⇒ 计划内(DEC-315)
        with self._lock:
            self._buf.append((op, when))
            if self._timer is None:
                self._timer = threading.Timer(self.batch_sec, self.flush)
                self._timer.daemon = True
                self._timer.start()

    def flush(self) -> None:
        with self._lock:
            items, self._buf, self._timer = sorted(self._buf, key=lambda x: x[1]), [], None
        report_missed(items, source="in_process")


__all__ = ["BATCH_SEC", "MissedFireListener", "classify_dropped", "report_missed"]
