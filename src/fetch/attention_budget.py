"""必答台账与注意力预算读数(包 B2 · 派工单 B2-7.2 / B2-7.3 · 台账 #1354 · 规则 `desk.pass_must_record` · 0-LLM)

## 必答台账(读函数 · 不落表)

一场里每一条必答事件(`intraday_analysis` 事件行 `wake.must_answer = true` · 写方 = `line_pulse.MUST_ANSWER_TASKS`)现算一行:
推出时刻 · 有没有答 · 几点答的 · 拿什么答的(买入指令 / 任一指令〔持仓事件〕/ 放过)· 状态四选一 ——
`answered` 推出后 `line_pulse.PASS_EXPLAIN_MIN` 分钟内答了 · `unexplained` 留够了作答时间而没在时限里答(机器记未解释的那一类)·
`handover` **收盘拍 · 交下一场**(推出时离本场收工不足 `PASS_EXPLAIN_MIN` 分钟 · 到此刻没答 · 不记未解释 · 上午 → 下午场开场材料带出;
下午 → 当晚复盘只读不记)· `pending` 还在作答时限里。机器记未解释(`line_pulse.check_unexplained`)认的是同一个判法
(`counts_for_unexplained` · `line_pulse.answered_at`)。

## 注意力预算(每场收工落一行读数)

`intraday_analysis(task_id='attention_budget', category='summary')` · 一天两行(`session` ∈ am / pm · 重跑先删后插)·
`data_layer = {session, as_of, n_must, n_answered, n_unexplained, n_handover, n_pending, n_late_answered, minutes_median, minutes_max,
by_event: {事件: {n, answered, unexplained, handover, pending}}, n_digest_pages, digest_points, initiative: {points, answered, missing?},
tail_unexplained?, handover: [台账行], rows: [台账行]}`。只是读数(不进闸 · 不设上限 · 进日报由下一轮接)。
写方 = `line_pulse.run_close_check`(11:35 / 15:02 · 收盘补核之后)。
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

TASK_ID = "attention_budget"
SESSIONS: tuple[str, ...] = ("am", "pm")
#: 两场的收工时刻(= 收盘 · 与 `line_pulse.SESSION_CLOSE_AM / PM` 同值 · 用例钉)
SESSION_CLOSE: dict[str, time] = {"am": time(11, 30), "pm": time(15, 0)}
#: 两场各自从几点起算(上午场含 09:25:40 竞价表与次日补仓 · 午休 12:30 为界:11:30 那一拍 11:33 前后才推出的属上午场)
SESSION_FROM: dict[str, time] = {"am": time(9, 15), "pm": time(12, 30)}

STATUS_ANSWERED = "answered"
STATUS_UNEXPLAINED = "unexplained"
STATUS_HANDOVER = "handover"
STATUS_PENDING = "pending"
STATUSES: tuple[str, ...] = (STATUS_ANSWERED, STATUS_UNEXPLAINED, STATUS_HANDOVER, STATUS_PENDING)
#: 交下一场那一类在事件流 / 卡面上的说法
HANDOVER_CN = "收盘拍 · 交下一场"
SESSION_CN = {"am": "上午场", "pm": "下午场"}

_BJ = ZoneInfo("Asia/Shanghai")


def _bj(v: Any) -> datetime | None:
    """库里 / 入参的时刻 → 带北京时区(不带时区的按北京墙钟读)."""
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v)
        except ValueError:
            return None
    if not isinstance(v, datetime):
        return None
    return v.replace(tzinfo=_BJ) if v.tzinfo is None else v.astimezone(_BJ)


def session_of(t: time) -> str:
    """一个时刻属哪一场(纯函数 · 午休 12:30 为界)."""
    return "am" if t < SESSION_FROM["pm"] else "pm"


def session_close_at(d: date, session: str) -> datetime:
    """这一场的收工时刻(北京 · 带时区)."""
    return datetime.combine(d, SESSION_CLOSE[session], tzinfo=_BJ)


def _grace() -> timedelta:
    from src.fetch.line_pulse import PASS_EXPLAIN_MIN

    return timedelta(minutes=PASS_EXPLAIN_MIN)


# rule:desk.pass_must_record
def counts_for_unexplained(pushed_at: datetime) -> bool:
    """这条必答推出时离本场收工还留不留够作答时间(≥ `PASS_EXPLAIN_MIN` 分钟)⇒ 留够 = 没答会被记未解释;
    不够 = 收盘拍 · 交下一场(纯函数 · 台账 #1354:11-26 11:33:30 才推出的 3 条被 11:35 记成未解释)."""
    p = _bj(pushed_at)
    if p is None:
        return False
    return p <= session_close_at(p.date(), session_of(p.time())) - _grace()


def _sql_must_rows() -> str:
    """必答事件行 · 推出时刻 = 写完那一刻(12-03 B-11 · M086 · `line_pulse.WRITTEN_AT_SQL` · 旧行退 created_at)."""
    from src.fetch.line_pulse import WRITTEN_AT_SQL

    return f"""
SELECT id, task_id, created_at, {WRITTEN_AT_SQL} AS pushed_at, analysis_layer AS al, data_layer AS dl
  FROM intraday_analysis
 WHERE date = %(d)s AND category = 'anomaly' AND task_id = ANY(%(tasks)s)
   AND analysis_layer->'wake'->>'must_answer' = 'true' AND {WRITTEN_AT_SQL} <= %(t)s
 ORDER BY id
"""


def _status(
    pushed: datetime, answered_at: datetime | None, as_of: datetime
) -> tuple[str, float | None]:
    """一条必答此刻的状态与作答分钟数(纯函数)."""
    g = _grace()
    minutes = (
        round((answered_at - pushed).total_seconds() / 60.0, 1) if answered_at is not None else None
    )
    if answered_at is not None and answered_at <= pushed + g:
        return STATUS_ANSWERED, minutes
    if not counts_for_unexplained(pushed):
        return (STATUS_ANSWERED, minutes) if answered_at is not None else (STATUS_HANDOVER, None)
    if as_of < pushed + g:
        return STATUS_PENDING, minutes
    return STATUS_UNEXPLAINED, minutes


# rule:desk.pass_must_record
def wake_ledger(
    conn: Any, d: date, as_of: datetime, *, session: str | None = None
) -> list[dict[str, Any]]:
    """必答台账(读函数 · 给机器记未解释 · 注意力预算 · 展示面 · 记分侧)⇒ 每条必答一行:
    `{event_id, ref, task_id, event, answer, scope, object, codes, line_key, pushed_at, session, due_at,
      answered_at, answered_by, minutes, status, summary}`(`status` ∈ `STATUSES` · 读不到 ⇒ [])."""
    from src.fetch.line_pulse import (
        MUST_ANSWER_TASKS,
        answered_at,
        event_ref_of,
        must_answer_capable,
        wake_object_codes,
    )

    n = _bj(as_of) or as_of
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                _sql_must_rows(),
                {"d": d, "tasks": list(MUST_ANSWER_TASKS), "t": n},
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 空台账(调用方写缺)
        logger.warning(f"{TASK_ID} · 必答台账读不到 · {type(e).__name__}: {e!s:.120}")
        return []
    out: list[dict[str, Any]] = []
    for r in rows:
        al = dict(r.get("al") or {})
        wake = dict(al.get("wake") or {})
        ev = str(wake.get("event") or al.get("event_type") or "")
        if not must_answer_capable(ev):
            continue
        # 12-03 B-11(M086):推出 = 写完那一刻(旧行没有 written_at ⇒ 退 created_at)
        pushed = _bj(r.get("pushed_at")) or _bj(r.get("created_at"))
        if pushed is None:
            continue
        ss = session_of(pushed.time())
        if session is not None and ss != session:
            continue
        ref = event_ref_of(str(r["task_id"]), int(r["id"]), ev)
        codes, lk = wake_object_codes(conn, d, al, n)
        at, by = answered_at(
            conn, d, al, ref=ref, codes=codes, line_key=lk, t0=pushed, t1=n, event=ev
        )
        st, minutes = _status(pushed, at, n)
        obj = dict(wake.get("object") or {})
        out.append(
            {
                "event_id": int(r["id"]),
                "ref": ref,
                "task_id": str(r["task_id"]),
                "event": ev,
                "answer": wake.get("answer"),
                "scope": list(wake.get("scope") or []),
                "object": obj,
                "codes": codes,
                "line_key": lk,
                "pushed_at": pushed.isoformat(timespec="seconds"),
                "session": ss,
                "due_at": (pushed + _grace()).isoformat(timespec="seconds"),
                "answered_at": at.isoformat(timespec="seconds") if at else None,
                "answered_by": by,
                "minutes": minutes,
                "status": st,
                "summary": str(al.get("summary") or "")[:200],
            }
        )
    return out


def _initiative(conn: Any, d: date, session: str) -> dict[str, Any]:
    """这一场的主动出手时点答了几个(包 D `desk_initiative.answers_of` · 读不到写缺 · 不编数)."""
    try:
        from src.db.desk_initiative import INITIATIVE_POINTS, answers_of

        pts = [p for p in INITIATIVE_POINTS if session_of(time.fromisoformat(p)) == session]
        with conn.transaction():
            got = {str(a.get("point")) for a in answers_of(conn, d) if a.get("session") == session}
        return {"points": pts, "answered": sorted(set(pts) & got)}
    except Exception as e:  # noqa: BLE001 · 包 D 读函数取不到 ⇒ 写缺与原因
        return {"points": None, "answered": None, "missing": f"{type(e).__name__}: {e!s:.80}"}


def _digest(conn: Any, d: date, session: str) -> tuple[int | None, list[str]]:
    try:
        from src.fetch.digest_page import pages_of

        with conn.transaction():
            pts = [
                str(p["point"])
                for p in pages_of(conn, d)
                if session_of(time.fromisoformat(str(p["point"]))) == session
            ]
        return len(pts), pts
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 写缺
        logger.warning(f"{TASK_ID} · 定时一页读不到 · {type(e).__name__}: {e!s:.80}")
        return None, []


def _tail_unexplained(conn: Any, d: date) -> int | None:
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT count(*) AS n FROM desk_pass_ledger WHERE trade_date = %s AND task_id = 'line_pulse' "
                "AND kind = 'unexplained' AND event_ref LIKE %s",
                (d, f"tail#{d:%Y%m%d}:%"),
            )
            return int((cur.fetchone() or {}).get("n") or 0)
    except Exception:  # noqa: BLE001
        return None


def session_readings(conn: Any, d: date, session: str, now: datetime) -> dict[str, Any]:
    """一场的注意力预算读数(只读 · 见模块头的形状)."""
    rows = wake_ledger(conn, d, now, session=session)
    by_st = {s: [r for r in rows if r["status"] == s] for s in STATUSES}
    mins = [float(r["minutes"]) for r in rows if r.get("minutes") is not None]
    by_event: dict[str, dict[str, int]] = {}
    for r in rows:
        e = by_event.setdefault(r["event"], {"n": 0, **dict.fromkeys(STATUSES, 0)})
        e["n"] += 1
        e[r["status"]] += 1
    n_pages, points = _digest(conn, d, session)
    out: dict[str, Any] = {
        "session": session,
        "as_of": (_bj(now) or now).isoformat(timespec="seconds"),
        "n_must": len(rows),
        "n_answered": len(by_st[STATUS_ANSWERED]),
        "n_unexplained": len(by_st[STATUS_UNEXPLAINED]),
        "n_handover": len(by_st[STATUS_HANDOVER]),
        "n_pending": len(by_st[STATUS_PENDING]),
        # 时限过了才答的(机器已记未解释 · 分钟数照算进中位与最长)
        "n_late_answered": len(
            [r for r in by_st[STATUS_UNEXPLAINED] if r.get("answered_at") is not None]
        ),
        "minutes_median": round(statistics.median(mins), 1) if mins else None,
        "minutes_max": max(mins) if mins else None,
        "by_event": by_event,
        "n_digest_pages": n_pages,
        "digest_points": points,
        "initiative": _initiative(conn, d, session),
        "handover": by_st[STATUS_HANDOVER],
        "rows": rows,
    }
    if session == "pm":
        out["tail_unexplained"] = _tail_unexplained(conn, d)
    return out


_SQL_DEL = (
    "DELETE FROM intraday_analysis WHERE date = %s AND task_id = %s AND category = 'summary' "
    "AND data_layer->>'session' = %s"
)
_SQL_INS = """
INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer, analysis_layer,
    meta_layer, confidence, data_freshness, source_type, created_at)
VALUES (%(d)s, %(t)s, 'summary', 'global', NULL, '[]'::jsonb, %(data)s, %(analysis)s, %(meta)s, NULL, 'L1',
    'local_fetch', %(at)s)
"""


def budget_line(r: Mapping[str, Any]) -> str:
    """一场读数的一句(纯渲染 · 只说读数)."""
    mm = r.get("minutes_median")
    mx = r.get("minutes_max")
    ini = r.get("initiative") or {}
    ini_txt = (
        f"主动出手时点答了 {len(ini.get('answered') or [])}/{len(ini.get('points') or [])}"
        if ini.get("points") is not None
        else f"主动出手时点读不到({ini.get('missing') or '缺'})"
    )
    pages = r.get("n_digest_pages")
    return (
        f"{SESSION_CN.get(str(r.get('session')), r.get('session'))}注意力:必答 {r.get('n_must')} 条 · "
        f"时限内答 {r.get('n_answered')} · 未解释 {r.get('n_unexplained')} · {HANDOVER_CN} {r.get('n_handover')} · "
        f"作答分钟中位 {'缺' if mm is None else mm} / 最长 {'缺' if mx is None else mx} · "
        f"定时一页 {'缺' if pages is None else pages} 页 · {ini_txt}"
    )


def write_session(conn: Any, d: date, session: str, now: datetime) -> dict[str, Any]:
    """落这一场的读数行(重跑先删后插 · 调用方提交)· 返读数."""
    r = session_readings(conn, d, session, now)
    with conn.cursor() as cur:
        cur.execute(_SQL_DEL, (d, TASK_ID, session))
        cur.execute(
            _SQL_INS,
            {
                "d": d,
                "t": TASK_ID,
                "data": json.dumps(r, ensure_ascii=False, default=str),
                "analysis": json.dumps(
                    {"session": session, "line": budget_line(r)}, ensure_ascii=False
                ),
                "meta": json.dumps(
                    {"semantics": "注意力预算 · 只是读数 · 不进闸不设上限 · 包 B2(派工单 B2-7.3)"},
                    ensure_ascii=False,
                ),
                "at": (_bj(now) or now).replace(tzinfo=None),
            },
        )
    return r


def of_day(conn: Any, d: date) -> list[dict[str, Any]]:
    """当天落过的读数行(读函数 · 给日报 / 记分侧)⇒ `[{session, created_at, …data_layer}]`(读不到 ⇒ [])."""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT created_at, data_layer FROM intraday_analysis WHERE date = %s AND task_id = %s "
                "AND category = 'summary' ORDER BY created_at",
                (d, TASK_ID),
            )
            got = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 读数行读不到 · {type(e).__name__}: {e!s:.120}")
        return []
    return [
        {**dict(r.get("data_layer") or {}), "created_at": _bj(r.get("created_at"))} for r in got
    ]


def handover_of(
    conn: Any, d: date, session: str, *, now: datetime | None = None
) -> list[dict[str, Any]]:
    """这一场「收盘拍 · 交下一场」的那几条(读函数 · 下午场开场 / 当晚复盘读)⇒ 必答台账行(读不到 ⇒ []).

    先读收工那一行落下的清单;那一行没落(补核作业没跑)⇒ 按收工后 5 分钟这一刻现算(同一个判法)。
    🔴 12-03 B-11(M086):给了 `now`(下午场开场那一刻)⇒ 再按此刻现算一遍并入 —— 换场空档(11:31 ~ 12:00)才**写完**的必答
    (11:32 那一拍的事件行常在 11:35 收工读数落下之后才写完)不在收工那一行的清单里;现算里已答的从清单里拿掉,没答的全列。"""
    stored: list[dict[str, Any]] | None = None
    for r in of_day(conn, d):
        if r.get("session") == session:
            stored = list(r.get("handover") or [])
            break
    if now is None:
        if stored is not None:
            return stored
        at = session_close_at(d, session) + timedelta(minutes=5)
        return [
            r for r in wake_ledger(conn, d, at, session=session) if r["status"] == STATUS_HANDOVER
        ]
    live = wake_ledger(conn, d, now, session=session)
    seen = {int(r["event_id"]) for r in live}
    out = [r for r in live if r["status"] == STATUS_HANDOVER]
    # 收工那一行里有、此刻现算读不到的(读失败 ⇒ 现算为空)照列 —— 不因现算读不到就少列
    out += [r for r in stored or [] if int(r.get("event_id") or -1) not in seen]
    return sorted(out, key=lambda r: (str(r.get("pushed_at") or ""), int(r.get("event_id") or 0)))


def handover_text(rows: Sequence[Mapping[str, Any]], session: str) -> str:
    """交下一场的一句(纯渲染 · 事件流开场印)."""
    head = f"{SESSION_CN.get(session, session)}{HANDOVER_CN} {len(rows)} 条"
    if not rows:
        return f"{head}(收盘前最后一拍没有新的必答)"
    items = " · ".join(
        f"{r.get('ref')} {r.get('event')} {(r.get('object') or {}).get('key') or ''}"
        f"@{str(r.get('pushed_at') or '')[11:16]}"
        for r in rows
    )
    return f"{head}:{items}(推出时离收盘不足作答时限 · 不记未解释 · 照当下读数答)"


__all__ = [
    "HANDOVER_CN",
    "SESSIONS",
    "SESSION_CLOSE",
    "SESSION_FROM",
    "STATUSES",
    "STATUS_ANSWERED",
    "STATUS_HANDOVER",
    "STATUS_PENDING",
    "STATUS_UNEXPLAINED",
    "TASK_ID",
    "budget_line",
    "counts_for_unexplained",
    "handover_of",
    "handover_text",
    "of_day",
    "session_close_at",
    "session_of",
    "session_readings",
    "wake_ledger",
    "write_session",
]
