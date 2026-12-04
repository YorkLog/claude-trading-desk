"""夜链每任务每槽的死活账本 `night_chain_runs`(DEC-218 D4 · 0222 · 唯一写方 = `night_chain_status`)

## 它接替什么

`cowork_task_runs`(0221 · PLAN 8.7)随 DEC-218 §4.6 冻结(停写停读),2026-10-29 由 0320 contract DROP。那张表的键是 `(task, expected_day)`—— 一晚一行;而 D1 之后一个任务一晚有
**2~3 个时槽**(同一条 cron 的小时列表),「第一槽死了、第二槽接上」正是新链要量的东西
(DEC-218 §6.3 M5),一晚一行装不下它。本表键 = `(court_day, task, slot_no)`。

## 🔴 两条纪律(与 `ops_pause.py` / 旧 `cowork_task_runs.py` 同构,原因也同源)

1. **读失败一律降级返空,不抛** —— 读方是 18:20 日报与 08:50 状态卡,守护链不许因为账本
   读不出来而一起沉默(红线 9 兜底)。
2. **写失败只 warning 不冒泡** —— `night_chain_status` 的主职是**看清昨夜**并推卡,落账是附带。

## `court_day` 是这张表最容易被写错的一列

它是 `src.core.time_utils.court_day()` 口径(北京 <18:00 归昨天),**不是** checkpoint 当日、
不是机器本地日、不是会话 `createdAt` 的日期(庭 01:30 的槽 `createdAt` 已是次日)。
`night_chain_status` 是唯一写方,它从 `court_day()` 拿这个值再往下传;别处**不许**自己算。

`verdict` 值域在 `src/fetch/night_chain_status.py::VERDICTS`(0222 决定:刻意不上 DB CHECK)。
本模块**不校验**值域 —— 校验与告警归写方,这里只是 SQL。

## `runner` 列(DEC-258 · 0278 · 2026-10-02)

哪套调度器拉起的这一槽:`cowork` / `claude_code`(值域 `task_runner_registry.RUNNERS`)。写方从该任务在
`schedule_expected.yaml` 声明的 runner 拿;存量行回填 `cowork`。两个人工终态 `voided_carrier_incident`
(载体事故 · 一次性脚本写)与 `done` 一样**不被后写降级**。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

_UPSERT_SQL = """
INSERT INTO night_chain_runs
    (court_day, task, slot_no, slot_expected_at, fired_at, verdict, bail_reason,
     heartbeat_last, final_path, session_id, cause, detail, runner)
VALUES (%(court_day)s, %(task)s, %(slot_no)s, %(slot_expected_at)s, %(fired_at)s, %(verdict)s,
        %(bail_reason)s, %(heartbeat_last)s, %(final_path)s, %(session_id)s, %(cause)s, %(detail)s,
        %(runner)s)
ON CONFLICT (court_day, task, slot_no) DO UPDATE SET
    -- 🔴 COALESCE(新, 旧):后写者只补不抹(08:50 与 18:20 两班共写同一行)
    slot_expected_at = COALESCE(EXCLUDED.slot_expected_at, night_chain_runs.slot_expected_at),
    fired_at         = COALESCE(EXCLUDED.fired_at,         night_chain_runs.fired_at),
    bail_reason      = COALESCE(EXCLUDED.bail_reason,      night_chain_runs.bail_reason),
    heartbeat_last   = COALESCE(EXCLUDED.heartbeat_last,   night_chain_runs.heartbeat_last),
    final_path       = COALESCE(EXCLUDED.final_path,       night_chain_runs.final_path),
    session_id       = COALESCE(EXCLUDED.session_id,       night_chain_runs.session_id),
    cause            = COALESCE(EXCLUDED.cause,            night_chain_runs.cause),
    detail           = COALESCE(EXCLUDED.detail,           night_chain_runs.detail),
    runner           = COALESCE(EXCLUDED.runner,           night_chain_runs.runner),
    -- verdict 例外:它就是要被覆盖的那一列(死活随当日进展改判),
    -- 但 `done` 不许被降级 —— 终稿已落盘是不可逆的事实,后来的读数是过时的;
    -- `voided_carrier_incident`(DEC-258 · 人工写的载体事故终态)同样不许被观测再翻回 silent / running。
    -- `slot_retired`(10-18 · 槽在 cron 改版中被撤的人工终态)同上。
    verdict = CASE WHEN night_chain_runs.verdict IN ('done', 'voided_carrier_incident', 'slot_retired')
                   THEN night_chain_runs.verdict ELSE EXCLUDED.verdict END,
    updated_at = NOW()
"""


#: 期望时刻过去多久仍 `pending` ⇒ 判撤槽(观测每天 08:50 / 18:20 两班;一个还在 cron 里的槽过了期望时刻一定被改判成别的)
STALE_PENDING_HOURS = 26

_RETIRE_STALE_SQL = """
UPDATE night_chain_runs SET verdict = 'slot_retired',
       cause = COALESCE(cause, 'auto:stale_pending'), updated_at = NOW()
WHERE verdict = 'pending' AND slot_expected_at IS NOT NULL
  AND slot_expected_at < %(cutoff)s
"""


def retire_stale_pending(now: _dt.datetime, *, conn: Any | None = None) -> int:
    """期望时刻过去 `STALE_PENDING_HOURS` 仍 pending 的行 ⇒ `slot_retired`(返改判行数 · 失败 0 · 已 warning).

    🔴 `#1080` ⑥(2026-11-02):`night_chain_trunk_retry` 10-29 停用后,当晚 03:30 那一槽一直挂 pending,周表 30 日窗里读成缺席。
    「pending」只在期望时刻没到时成立;过了还没被观测改判 = 这个槽已不在现行 cron 里(撤槽 / 停用)。
    """
    params = {"cutoff": now - _dt.timedelta(hours=STALE_PENDING_HOURS)}
    try:
        if conn is not None:
            return int(conn.execute(_RETIRE_STALE_SQL, params).rowcount or 0)
        with db_session() as c:
            n = int(c.execute(_RETIRE_STALE_SQL, params).rowcount or 0)
            c.commit()
            return n
    except Exception as e:  # noqa: BLE001 · 旁路:不阻塞周表
        logger.warning(f"night_chain_runs 撤槽收尾失败 · {type(e).__name__}: {e}")
        return 0


def upsert_run(
    *,
    court_day: _dt.date,
    task: str,
    slot_no: int,
    verdict: str,
    slot_expected_at: _dt.datetime | None = None,
    fired_at: _dt.datetime | None = None,
    bail_reason: str | None = None,
    heartbeat_last: _dt.datetime | None = None,
    final_path: str | None = None,
    session_id: str | None = None,
    cause: str | None = None,
    detail: dict[str, Any] | None = None,
    runner: str | None = None,
    conn: Any | None = None,
) -> bool:
    """落一行(幂等 · 只补不抹 · `done` / `voided_carrier_incident` / `slot_retired` 不降级)· 返 True=写成 / False=写失败(已 warning)."""
    params = {
        "court_day": court_day,
        "task": task,
        "slot_no": int(slot_no),
        "slot_expected_at": slot_expected_at,
        "fired_at": fired_at,
        "verdict": verdict,
        "bail_reason": (bail_reason or None) and str(bail_reason)[:500],
        "heartbeat_last": heartbeat_last,
        "final_path": final_path,
        "session_id": session_id,
        "cause": cause,
        "detail": Jsonb(detail) if detail is not None else None,
        "runner": runner,
    }
    try:
        if conn is not None:
            conn.execute(_UPSERT_SQL, params)
            return True
        with db_session() as c:
            c.execute(_UPSERT_SQL, params)
            c.commit()
        return True
    except Exception as e:  # noqa: BLE001 · 旁路:落账失败不阻塞状态卡
        logger.warning(
            f"night_chain_runs 落账失败(旁路 · 不阻塞)· {task} slot{slot_no} · {type(e).__name__}: {e}"
        )
        return False


def query_runs(
    *, court_day: _dt.date | None = None, days: int | None = None, conn: Any | None = None
) -> list[dict[str, Any]]:
    """按庭日(或近 N 天)读账本 · 读失败降级返 [](读方是告警链本身,不许因它崩掉)."""
    where: list[str] = []
    params: dict[str, Any] = {}
    if court_day is not None:
        where.append("court_day = %(court_day)s")
        params["court_day"] = court_day
    if days is not None:
        where.append("court_day >= CURRENT_DATE - %(days)s")
        params["days"] = max(1, min(int(days), 400))
    sql = (
        "SELECT court_day, task, slot_no, slot_expected_at, fired_at, verdict, bail_reason, "
        "       heartbeat_last, final_path, session_id, cause, detail, recorded_at, updated_at, runner "
        "FROM night_chain_runs "
        + (("WHERE " + " AND ".join(where) + " ") if where else "")
        + "ORDER BY court_day DESC, task, slot_no"
    )
    try:
        if conn is not None:
            with conn.execute(sql, params) as cur:
                return [dict(r) for r in cur.fetchall()]
        with db_session() as c, c.execute(sql, params) as cur:
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读侧降级不冒泡
        logger.warning(f"night_chain_runs.query 失败(降级返空)· {type(e).__name__}: {e}")
        return []


__all__ = ["query_runs", "upsert_run"]
