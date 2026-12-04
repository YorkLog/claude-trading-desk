"""运维 job · 周度 cron(2026-05-12 ship · DEC-067 Phase 4 本地化)

钦定来源(防回归铁律 11):
- ~/Documents/Claude/Scheduled/errors_db_compact/SKILL.md(周日 4:00)
- ~/Documents/Claude/Scheduled/trade_calendar_sync/SKILL.md(周日 22:00)
- 用户钦定 2026-05-12:ops 类 task 走本地 · 不走 Cowork · 节省 LLM token

3 个 job(backup_skills_global 已删 · DEC-097 · git 版本史 + NAS 每晚灾备[.git/]已是 skill 权威备份):
- errors_db_compact     · 周日 4:00 · SQLite VACUUM + 30 天前 row 删除
- trade_calendar_sync   · 周日 22:00 · 调 scripts/scheduler/sync_trade_calendar.py main()
- prune_dup_logs        · 每天 3:30 · 清「压了但没删原件」的双存日志(批7 · 首跑回收 872.6 MB)

job_id 即 operation · 审计需要业务标识 · 反偷懒强约束。
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("db")

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ERRORS_DB_PATH = ROOT / "data" / "errors.db"
COMPACT_RETENTION_DAYS = 30


# ────────────────────────────────────────────────────────────
# errors_db_compact · 周日 4:00
# ────────────────────────────────────────────────────────────


def _compact_errors_db(
    db_path: Path = DEFAULT_ERRORS_DB_PATH,
    retention_days: int = COMPACT_RETENTION_DAYS,
) -> dict[str, Any]:
    """SQLite errors.db 真核压缩

    Steps:
    1. 删 retention_days 之前的 row(WHERE timestamp < cutoff)
    2. VACUUM(物理回收空间)
    """
    if not db_path.exists():
        logger.warning(f"errors_db_compact · db 不存在 · skip · path={db_path}")
        return {"action": "skip", "reason": "db_not_exists", "path": str(db_path)}

    cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).isoformat()
    size_before = db_path.stat().st_size

    with sqlite3.connect(str(db_path), timeout=10.0) as conn:
        cur = conn.execute("DELETE FROM errors WHERE timestamp < ?", (cutoff,))
        deleted = cur.rowcount
        conn.commit()
        # VACUUM 必须在 transaction 之外
        conn.isolation_level = None
        conn.execute("VACUUM")

    size_after = db_path.stat().st_size

    return {
        "action": "compacted",
        "deleted_rows": deleted,
        "cutoff": cutoff,
        "size_before": size_before,
        "size_after": size_after,
        "bytes_freed": size_before - size_after,
    }


@scheduled_job(
    trigger="cron",
    operation="errors_db_compact",
    trading_day_only=False,
    day_of_week="sun",
    hour=4,
    minute=0,
)
def job_errors_db_compact() -> dict[str, Any]:
    """SQLite errors.db 真核压缩 · 周日 4:00 · 删 30 天前 row + VACUUM"""
    result = _compact_errors_db()
    logger.info(
        f"errors_db_compact · {result.get('action')} "
        f"deleted={result.get('deleted_rows', 0)} "
        f"freed={result.get('bytes_freed', 0)} bytes"
    )
    return result




# ────────────────────────────────────────────────────────────
# trade_calendar_sync · 周日 22:00
# ────────────────────────────────────────────────────────────


@scheduled_job(
    trigger="cron",
    operation="trade_calendar_sync",
    trading_day_only=False,
    day_of_week="sun",
    hour=22,
    minute=0,
    # DEC-158 D6③ · 日历断供全系统交易日判定失灵 · 周频错过即丢一周 → grace 1h
    misfire_grace_time=3600,
)
def job_trade_calendar_sync() -> int:
    """同步交易日历 yaml + PG · 周日 22:00

    调 scripts/scheduler/sync_trade_calendar.py · 当前年度 + 下一年度。
    AKShare 失败 raise(反偷懒 · 不静默 · 红线 9)。
    """
    from scripts.scheduler.sync_trade_calendar import main as sync_main

    exit_code = sync_main()
    if exit_code != 0:
        logger.warning(f"trade_calendar_sync returned exit={exit_code}(non-zero)")
    return exit_code


# ────────────────────────────────────────────────────────────
# prune_dup_logs · 每天 03:30(批7 · 2026-08-10)
# ────────────────────────────────────────────────────────────


@scheduled_job(
    trigger="cron",
    operation="prune_dup_logs",
    trading_day_only=False,
    hour=3,
    minute=30,
    misfire_grace_time=3600,
)
def job_prune_dup_logs() -> dict[str, object]:
    """清「双存」日志:同一天既有 `.log` 又有完好 `.log.gz` → 删 `.log`(每天 03:30)

    ⚠️ 批7 钦定(2026-08-10)· 重大变更需用户当场拍板

    ## 为什么需要这个 job(真核 @2026-08-10 · 与 FIXPLAN 的说法不同)
    FIXPLAN 5.3 写「logs retention 三件全失效」—— **不成立**:配置 90 天、真实最老正好
    90 天,retention 一直在工作。真病灶是**双存**:loguru 午夜轮转时 gz 已写成,
    但 `os.remove` 原 `.log` 撞 `PermissionError [WinError 32]`(跨进程句柄)⇒ 两份都留。
    首次清理实测回收 **872.6 MB**(logs 1,178.5 → 305.9 MB · −74%):
        db 61 天 562.5MB · mcp 55 天 178.2MB · fetch 47 天 120.5MB · feishu 19 天 11.3MB
    🔴 DEC-162 只把 **mcp** 的 compression 设 None 躲开冲突,**没治双存残留本身**,
    且 **db/fetch/feishu 是同病的另外三个患者**(FIXPLAN 只点了 db 一个)。
    ⇒ 存量清完还会再长,所以必须是 job 不是一次性脚本。

    ## 安全
    只删**有对应 `.gz` 且 gz 真解压校验通过**的 `.log`;校验不过 → 保留 + 告警
    (首跑就真抓到一个:`hook-20260507.log.gz` 解不开 ⇒ 那个 `.log` 是唯一完好副本)。
    `min_age_days=2` 防碰今天/昨天仍在写的文件。
    """
    import os
    import subprocess

    root = Path(__file__).resolve().parents[2]
    script = root / "scripts" / "maintenance" / "prune_dup_logs.py"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(  # noqa: S603 · 固定脚本路径 · 无外部输入
        [sys.executable, str(script), "--apply"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=600,
        check=False,
    )
    tail = (proc.stdout or "").strip().splitlines()[-1:] or [""]
    logger.info(f"prune_dup_logs · rc={proc.returncode} · {tail[0]}")
    if proc.returncode != 0:
        logger.warning(f"prune_dup_logs 非零退出 · stderr={proc.stderr[:300]}")
    return {"returncode": proc.returncode, "summary": tail[0]}


__all__ = [
    "job_errors_db_compact",
    "job_prune_dup_logs",
    "job_trade_calendar_sync",
    "_compact_errors_db",
]
