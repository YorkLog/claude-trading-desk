"""PG 健康检查(Round 2 E4 · A-3 工作项 6)

用途:
- 每分钟 ping PG · 挂了自动重启 + 飞书告警(A-5 scheduler 接手调度 / A-8 对接飞书)
- A-3 本阶段只实现 check_pg() · 调度和告警下游阶段对接

反偷懒:
- 不简单 SELECT 1 · 返回完整健康视图(db / now_utc / in_recovery / took_ms)
- 错误不吞(exception 信息打包进 status 返回 · 调用方决策告警)
- 写 logger("db") ERROR 级 · 自动入 errors.db
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import TypedDict

from src.core.logging import get_logger
from src.db.pool import db_session
from src.feishu.alerts import alert_pg_unreachable

logger = get_logger("db")


class HealthStatus(TypedDict):
    ok: bool
    db_name: str | None
    server_now_utc: str | None
    in_recovery: bool | None
    took_ms: float
    error: str | None


def check_pg() -> HealthStatus:
    """一次 PG 健康 ping · 返回完整健康视图(不抛 · 即使失败也返回 status)"""
    start = time.perf_counter()
    try:
        with db_session() as conn:
            cur = conn.execute(
                "SELECT "
                "  current_database() AS db, "
                "  (now() AT TIME ZONE 'UTC')::text AS now_utc, "
                "  pg_is_in_recovery() AS in_recovery"
            )
            row = cur.fetchone()
        took_ms = (time.perf_counter() - start) * 1000
        if row is None:
            return {
                "ok": False,
                "db_name": None,
                "server_now_utc": None,
                "in_recovery": None,
                "took_ms": round(took_ms, 2),
                "error": "no row returned from health query",
            }
        return {
            "ok": True,
            "db_name": str(row["db"]),
            "server_now_utc": str(row["now_utc"]),
            "in_recovery": bool(row["in_recovery"]),
            "took_ms": round(took_ms, 2),
            "error": None,
        }
    except Exception as e:  # noqa: BLE001 · health 必须不抛 · 否则调度挂了没告警
        took_ms = (time.perf_counter() - start) * 1000
        error_str = f"{type(e).__name__}: {e}"
        logger.error(f"PG health check failed: {error_str}")
        # A-8 阶段 5 · 飞书告警接入(清 L-A3-03 限制)· alerts 自带节流 + 兜底
        alert_pg_unreachable(error_str, took_ms)
        return {
            "ok": False,
            "db_name": None,
            "server_now_utc": None,
            "in_recovery": None,
            "took_ms": round(took_ms, 2),
            "error": error_str,
        }


def now_iso_utc() -> str:
    """方便日志时间戳(对齐 errors_db)"""
    return datetime.now(UTC).isoformat()


__all__ = ["HealthStatus", "check_pg", "now_iso_utc"]
