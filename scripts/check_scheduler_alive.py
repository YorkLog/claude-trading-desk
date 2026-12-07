"""scheduler watchdog · 独立脚本(2026-05-18 治本 · 用户钦定)

⚠️ 关键设计:**独立于 scheduler**(scheduler 死了仍能跑)· 由 OS 级 Task Scheduler 触发

历史教训(2026-05-07 至 2026-05-18):
- scheduler 5-07 14:41 后死了 · scheduler.pid 文件存在但进程不更新 log
- 11 天没人发现 · 直到 cowork agent 5-18 飞书反映"daily_regime 5-18 missing"
- 真因:**没有独立 watchdog**(scheduler 内 health_check 死了就不跑了 · 悖论)

设计:
- 信号源 · `SELECT MAX(created_at) FROM intraday_analysis`(每个 fetch task 真核 写)
- 阈值 · 12h(工作日 9-15 真核 fetch task 真核 5-30 min 一次 · 12h 没写 = 死透)
- 工作日 · 9:00-22:00 之间触发 alert(非交易日 / 早晨夜间 noop)
- 走 src.feishu.alerts.alert_scheduler_dead(已内置 1h throttle 防 spam)

OS Task Scheduler 设置(用户操作 · 详见 docs/SCHEDULER_WATCHDOG_SETUP.md):
- Windows · Task Scheduler 每 1h 触发 1 次
- 触发命令 · `C:\\trading-desk\\.venv\\Scripts\\python.exe C:\\trading-desk\\scripts\\check_scheduler_alive.py`
- 工作目录 · C:\\trading-desk

退出码:
- 0 · OK(scheduler 真核 活着 / 非交易时段 / 周末)
- 2 · alert 已发(scheduler 真核 死 > 12h · 工作日交易时段)
- 1 · 脚本异常(PG 挂等 · 不发 alert 不退出 2)
- 3 · 硬超时自己退出(单次运行超过 HARD_DEADLINE_SEC 秒 · 不管卡在控制台输出 / PG / 飞书 · 见 `_arm_hard_deadline`)
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ⚠️ OS Task Scheduler 启动时 sys.path 不含项目 root · 必须 prepend(防 import src.* 失败)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

THRESHOLD_HOURS = 12  # 死 N 小时以上 alert
ACTIVE_HOUR_START = 9  # 工作日早晨 9:00 起检查
ACTIVE_HOUR_END = 22  # 工作日夜间 22:00 后 noop(晚间决策类 task 跑完)
# 单次运行的硬上限(秒)· 正常一次几秒 · 必须小于建任务脚本 `setup_recovery_tasks.ps1` 写的 4 分钟,
# 否则系统先动手、留不下退出码 3
HARD_DEADLINE_SEC = 180


def _arm_hard_deadline(
    seconds: float = HARD_DEADLINE_SEC, exit_fn: Callable[[int], object] = os._exit
) -> threading.Timer:
    """到点不管卡在哪,整个进程直接退出(退出码 3)· 守护线程,正常结束不被它拖住.

    ⚠️ 2026-11-12 实证 · 不许删、不许改成「只在某些情况下才装」:本脚本由系统计划任务拉起时带一个
    可见的命令行窗口,窗口被鼠标点中 = 进选中模式 = 往控制台写字的那一句永远不返回。那次机器上的任务
    单次超时是 72 小时(仓库 `scripts/setup_recovery_tasks.ps1` 写的是 4 分钟 · 机器上的设置漂了)、
    多实例策略是「已有实例在跑就不再起」⇒ 一个实例卡了约 24 小时,期间每小时的触发全被系统拒掉,
    没有任何告警。系统那边的超时存在机器上、会漂,所以上限写在脚本自己身上。
    只在 `__main__` 入口装:测试直接调 `main()` 时不装,免得到点把 pytest 进程一起退掉。
    """
    timer = threading.Timer(seconds, exit_fn, args=(3,))
    timer.daemon = True
    timer.start()
    return timer


def _is_active_window(now: datetime) -> bool:
    """是否在 watchdog 真核 活跃窗口(工作日 + 9:00-22:00)

    非交易日(周末 / 节假日)所有 fetch task 都 skip · 信号不更新是正常
    早晨夜间 fetch task 真核 跑得少 · 不报警
    """
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory
        from src.core.time_utils import today_cn

        today = today_cn()
        # ⚠️ OS Task Scheduler 启动时进程 cold start · calendar 未 load · 必须显式 load
        try:
            load_calendar_into_memory([today.year])
        except Exception as load_e:  # noqa: BLE001
            print(
                f"[watchdog] calendar load fail year={today.year} · {type(load_e).__name__}: {load_e!s:.150}",
                file=sys.stderr,
            )
            # load 失败保守 · 假设是交易日(让 alert 真核 跑 · 防漏报)
            return True
        if not is_trading_day(today):
            return False
    except Exception as e:  # noqa: BLE001
        print(f"[watchdog] calendar check fail · {type(e).__name__}: {e}", file=sys.stderr)
        return False
    return ACTIVE_HOUR_START <= now.hour < ACTIVE_HOUR_END


def _query_last_intraday_at() -> datetime | None:
    """查 PG intraday_analysis 最后写入时间 · 失败返 None"""
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            rows = list(conn.execute("SELECT MAX(created_at) AS last_at FROM intraday_analysis"))
        if not rows:
            return None
        last_at = rows[0]["last_at"] if isinstance(rows[0], dict) else rows[0][0]
        return last_at
    except Exception as e:  # noqa: BLE001
        print(f"[watchdog] PG query fail · {type(e).__name__}: {e!s:.150}", file=sys.stderr)
        return None


def _to_aware_cn(dt: datetime) -> datetime:
    """naive datetime → Asia/Shanghai aware(PG TIMESTAMP WITHOUT TZ 真核 假设 +8)"""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone(timedelta(hours=8)))
    return dt


def main() -> int:
    try:
        from src.core.time_utils import now_cn

        now = now_cn()
    except Exception as e:  # noqa: BLE001
        print(f"[watchdog] time_utils import fail · {e}", file=sys.stderr)
        return 1

    # 1 · 非活跃窗口 · noop(周末 / 早晨夜间)
    if not _is_active_window(now):
        print(f"[watchdog] {now.isoformat()} · 非活跃窗口(周末 / 早晨夜间)· noop")
        return 0

    # 2 · 查 PG 真核 最后 fetch 信号
    last_at = _query_last_intraday_at()
    if last_at is None:
        # 表空 / PG 挂 · 不区分(PG 真挂自有 alert_pg_unreachable · 这里只看 scheduler)
        # 表 0 行(全新部署) → 不报警(scheduler 真核 启动后 5-30 min 就会有数据)
        print(
            f"[watchdog] {now.isoformat()} · intraday_analysis 空 / PG 不可达 · noop(让 PG alert 真核 处理)"
        )
        return 0

    # 3 · 比对阈值
    last_at_aware = _to_aware_cn(last_at)
    delta = now - last_at_aware
    delta_h = delta.total_seconds() / 3600.0

    if delta_h < THRESHOLD_HOURS:
        print(
            f"[watchdog] {now.isoformat()} · OK · last_at={last_at_aware.isoformat()} · delta={delta_h:.1f}h"
        )
        return 0

    # 4 · 过阈值 · 飞书 alert
    # 🔴 先发告警、再往控制台写字(2026-11-12):控制台那一句可能被冻住(见 `_arm_hard_deadline`),
    #    写在前面 = 调度器真死了的那一次,告警反而发不出去。
    alert_line = (
        f"[watchdog] {now.isoformat()} · ALERT · last_at={last_at_aware.isoformat()} · "
        f"delta={delta_h:.1f}h > {THRESHOLD_HOURS}h"
    )
    try:
        from src.feishu.alerts import alert_scheduler_dead

        alert_scheduler_dead(
            message=(
                f"intraday_analysis 最后写入 {delta_h:.1f}h 前 · scheduler 可能死了 "
                f"(阈值 {THRESHOLD_HOURS}h)"
            ),
            current_time=now,
            last_signal_at=last_at_aware,
            delta_hours=delta_h,
        )
    except Exception as e:  # noqa: BLE001
        print(alert_line, file=sys.stderr)
        print(f"[watchdog] alert send fail · {type(e).__name__}: {e!s:.150}", file=sys.stderr)
        return 1
    print(alert_line, file=sys.stderr)
    return 2


if __name__ == "__main__":
    _arm_hard_deadline()
    sys.exit(main())
