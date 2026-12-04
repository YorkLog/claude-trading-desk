"""作业回执 `job_run_receipts`(重大修复 W1a · W0-SPEC §1.12 · 迁移 0340 · 2026-11-23).

## 它治什么

此前没有任何一张表记「哪个作业几点跑完、写了几行、覆盖哪一天」:调度器作业级运行只写日志行,失败才进 `alert_history`
(`src/scheduler/registry.py` 装饰器 · `inventory/B2` §9)⇒ 读的人分不清「新的」「旧的」「没跑」,
18:20 日报里「没跑」与「跑了零发现」长得一样。

## 写法(写方一处)

- 调度器的作业装饰器 `@scheduled_job` 在每个作业结束时写一行(起止 · 状态 `ok / soft_fail / fail / skipped` · 耗时)——
  作业代码不用改就有回执;
- 作业自己想补 `rows_written` · `covers_date` · `degraded` · `source`(或别的明细键)⇒ 在作业函数体里调 `note_receipt(...)`;
  不在装饰器里跑(手跑脚本 / 单测直调)时 `note_receipt` 什么都不做、返 False,不报错;
- 🔴 **写回执失败不许连累作业本身**:装饰器里写回执的那一步整段 try / except,只留 warning 日志。

## 读法

`latest_receipt(conn, job_id, as_of=...)` 取截至某一刻最近一行(读数格陈旧判定 · 对象卡 `inputs` · 运维日报)。
`rows_written` / `covers_date` / `degraded` 为 NULL = **作业没报**,不是 0 行 / 没覆盖 / 没降级(缺 ≠ 0 · W0-SPEC §0.3)。
"""

from __future__ import annotations

import contextvars
import json
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")

#: 状态闭集(迁移 0340 CHECK 同一份 · 测试钉相等)
STATUSES: tuple[str, ...] = ("ok", "soft_fail", "fail", "skipped")
#: 装饰器自己写的明细键 —— `note_receipt` 的明细键不许覆盖它们(作业自报不得改写机器量的起止与原因)
_RESERVED_DETAIL_KEYS = frozenset({"took_ms", "soft_fail_reason", "error", "skip_reason"})

_CURRENT: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "job_receipt_current", default=None
)


def begin_collect() -> tuple[dict[str, Any], contextvars.Token[dict[str, Any] | None]]:
    """装饰器在调作业前开一个收集槽(嵌套调用各有各的槽 · 用 token 还原外层)."""
    slot: dict[str, Any] = {"detail": {}}
    return slot, _CURRENT.set(slot)


def end_collect(token: contextvars.Token[dict[str, Any] | None]) -> None:
    _CURRENT.reset(token)


def note_receipt(
    *,
    rows_written: int | None = None,
    covers_date: date | None = None,
    degraded: bool | None = None,
    source: str | None = None,
    **detail: Any,
) -> bool:
    """作业内自报回执字段(给了哪个写哪个 · 多次调用后写的覆盖先写的)· 不在装饰器里跑 ⇒ 返 False(不报错)."""
    slot = _CURRENT.get()
    if slot is None:
        return False
    if rows_written is not None:
        slot["rows_written"] = int(rows_written)
    if covers_date is not None:
        slot["covers_date"] = covers_date
    if degraded is not None:
        slot["degraded"] = bool(degraded)
    if source is not None:
        slot["source"] = str(source)
    for k, v in detail.items():
        if k in _RESERVED_DETAIL_KEYS:
            # 回修 7:撞保留键丢掉这一键 + warning,不抛(抛了会让调用它的作业失败 —— 回执不许拖累作业)
            logger.warning(f"note_receipt 明细键 {k!r} 是装饰器保留键(起止 / 原因由机器写)· 已丢弃")
            continue
        slot["detail"][k] = v
    return True


def write_receipt(
    conn: Any,
    *,
    job_id: str,
    started_at: datetime,
    ended_at: datetime,
    status: str,
    rows_written: int | None = None,
    covers_date: date | None = None,
    degraded: bool | None = None,
    source: str | None = None,
    detail: dict[str, Any] | None = None,
) -> int:
    """写一行回执 · 返行号 · 调用方提交(装饰器走 `db_session` 自动提交)."""
    if status not in STATUSES:
        raise ValueError(f"status 必须 ∈ {list(STATUSES)} · 收到 {status!r}")
    if not job_id or not str(job_id).strip():
        raise ValueError("job_id 必填")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "INSERT INTO job_run_receipts (job_id, started_at, ended_at, status, rows_written, covers_date, "
            "degraded, source, detail) VALUES (%(j)s, %(s)s, %(e)s, %(st)s, %(r)s, %(c)s, %(d)s, %(src)s, %(det)s) "
            "RETURNING id",
            {
                "j": str(job_id),
                "s": started_at,
                "e": ended_at,
                "st": status,
                "r": rows_written,
                "c": covers_date,
                "d": degraded,
                "src": source,
                "det": json.dumps(detail or {}, ensure_ascii=False, default=str),
            },
        )
        row = cur.fetchone() or {}
    return int(row["id"])


def latest_receipt(
    conn: Any,
    job_id: str,
    *,
    as_of: datetime | None = None,
    status: str | tuple[str, ...] | None = None,
) -> dict[str, Any] | None:
    """某作业截至 `as_of`(含)最近一行回执 · 没有 ⇒ None(= 从没跑过 / 回执表上线前,不是「跑了零发现」).

    `status` 给了只看这些状态(例 `("ok", "soft_fail")` = 最近一次真跑了的)。tuple 连接与 dict_row 连接都能用。
    """
    sql = (
        "SELECT id, job_id, started_at, ended_at, status, rows_written, covers_date, degraded, source, detail "
        "FROM job_run_receipts WHERE job_id = %(j)s"
    )
    params: dict[str, Any] = {"j": str(job_id)}
    if as_of is not None:
        sql += " AND ended_at <= %(a)s"
        params["a"] = as_of
    if status is not None:
        sts = (status,) if isinstance(status, str) else tuple(status)
        bad = [s for s in sts if s not in STATUSES]
        if bad:
            raise ValueError(f"status 未知 {bad} · 合法 {list(STATUSES)}")
        sql += " AND status = ANY(%(st)s)"
        params["st"] = list(sts)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql + " ORDER BY ended_at DESC, id DESC LIMIT 1", params)
        row = cur.fetchone()
    return dict(row) if row else None


__all__ = [
    "STATUSES",
    "begin_collect",
    "end_collect",
    "latest_receipt",
    "note_receipt",
    "write_receipt",
]
