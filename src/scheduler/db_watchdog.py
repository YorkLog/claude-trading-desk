"""调度器断库自愈(台账 #1356 ① · 0-LLM)

## 它治什么

2026-11-26 14:40 数据目录权限被整体替换,数据库 PANIC;14:48:52 库恢复可用,而调度器**此后两分钟仍无任何作业输出**,
14:51 靠人工 `pm2 restart` 才恢复(它自报错过 17 个作业 · 三拍读数与线表缺)。成因:作业线程卡在死掉的连接上,
连接池里也可能留着坏连接 —— 进程自己走不出来。

## 做法

主循环每 `PROBE_EVERY_S` 秒用一条**不走连接池的直连**探一次库(`SELECT 1` · 连接超时 `PROBE_TIMEOUT_S`)。
连续 `DOWN_AFTER_FAILS` 次探不通 ⇒ 记「库不可用」;之后第一次探通 ⇒ **进程自退**(退出码 `EXIT_CODE_DB_RECOVERED`),
pm2 `autorestart` 拉起,启动时现成的「整日缺口自愈」与「错过的作业」那两段照跑。

- 库还没恢复时**不退**:那时重启只会在启动阶段再死,把 pm2 的连续重启次数耗光。
- 只有「确实断过」才退:单次探针抖动(1 次失败)不算。
- 本模块不产判断、不动任何业务数据(红线 8)。

守的对象:调度器进程在数据库断开又恢复之后还能不能继续出作业。
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

from src.core.logging import get_logger

logger = get_logger("audit")

#: 多久探一次(秒)· 11-26 事故里库恢复到人工重启隔了 130 秒 ⇒ 这个间隔下恢复后至多 15 秒自退
PROBE_EVERY_S = 15
#: 一次探针最多等多久(秒)· 连接超时
PROBE_TIMEOUT_S = 3
#: 连续几次探不通才算「库不可用」(单次抖动不算)
DOWN_AFTER_FAILS = 2
#: 自退的退出码(pm2 autorestart 不看它 · 给日志与人看:75 = 临时故障后请重试)
EXIT_CODE_DB_RECOVERED = 75


def probe(timeout_s: int = PROBE_TIMEOUT_S) -> bool:
    """直连探一次库(不走连接池 —— 池里的坏连接正是要绕开的东西)· 通 ⇒ True."""
    try:
        import psycopg

        from src.db.pool import _build_conninfo  # noqa: PLC2701 · 与连接池同一份连接串

        with psycopg.connect(_build_conninfo(), connect_timeout=timeout_s) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001 · 探不通的任何原因都按「不通」算
        return False


class DbWatch:
    """断库 → 恢复 的状态机(纯逻辑 · 探针与时钟可注入)."""

    def __init__(
        self,
        probe_fn: Callable[[], bool] = probe,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._probe = probe_fn
        self._clock = clock
        self.fails = 0
        self.down_since: float | None = None

    def tick(self) -> str | None:
        """探一次。返回一句原因 ⇒ 调用方应让进程自退;None ⇒ 什么都不用做."""
        if not self._probe():
            self.fails += 1
            if self.fails == DOWN_AFTER_FAILS:
                self.down_since = self._clock()
                logger.error(
                    f"db_watchdog · 数据库连续 {self.fails} 次探不通 ⇒ 记为不可用(恢复后本进程自退由 pm2 拉起)"
                )
            return None
        was_down, self.fails = self.down_since, 0
        if was_down is None:
            return None
        self.down_since = None
        return f"数据库恢复可用(此前不可用约 {self._clock() - was_down:.0f} 秒)"


def exit_for_restart(sch: Any, why: str, clear_pid: Callable[[], None]) -> None:
    """库恢复后自退:不等作业线程(它们可能正卡在死连接上 · 等 = 永远不退)."""
    logger.critical(
        f"db_watchdog · {why} ⇒ 调度器自退(退出码 {EXIT_CODE_DB_RECOVERED})· pm2 拉起后走启动补缺"
    )
    try:
        sch.shutdown(wait=False)
    except Exception as e:  # noqa: BLE001 · 关不干净也要退
        logger.error(f"db_watchdog · 调度器 shutdown 失败(照退): {type(e).__name__}: {e}")
    try:
        clear_pid()
    finally:
        os._exit(EXIT_CODE_DB_RECOVERED)
