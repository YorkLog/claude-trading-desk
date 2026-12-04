"""执行官登记的条件由机器盯(派工单 D 组 D4 · 规则 `desk.registered_conditions` · 0-LLM · 只读线表 / 成员表最新一拍 · 不联网).

作业 `desk_conditions_watch`:交易时段每分钟(:40 秒 · 读数作业 :x0 / :x5 那一拍约 18 ~ 58 秒后提交)对 `status='active'` 的条件逐条判 ——

- 对象最新一拍(不晚于此刻、不晚于有效到 · 票读成员表 · 线 / 簇 / 板块读线表常规拍)比这一条之前判过的那一拍新 ⇒ 判一次;
- 成立 ⇒ 标 `met` 记时刻与那一拍的值,写一行事件(`intraday_analysis` · `task_id='desk_conditions'` · `category='anomaly'` ·
  `analysis_layer.wake = {event: 'condition_met', object: {kind, key}, must_answer: true, answer: '必答', words, on_met, condition_id}`)·
  同一条件只发一次;
- 过了 `valid_until` 还没成立 ⇒ `expired`(不发事件)。

永不产生新判断、永不下单(红线 8 · DEC-171):成立只是叫醒,买不买照旧五行。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import (
    _CN_TZ,  # noqa: PLC2701
    injected_clock,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 作业名
OPERATION = "desk_conditions_watch"
#: 成立事件的中文名
EVENT_LABEL = "登记条件成立"
_FALSIFY = (
    "事件是机械条件的提示不是判断:执行官登记的条件(对象 · 读数字典的键 · 比较 · 值 · 有效到)在线表 / 成员表最新一拍上成立;"
    "那一拍那一格缺 ⇒ 不判;过了有效到 ⇒ 过期不发;本作业永不下单(红线 8)"
)


def _cn(x: datetime) -> datetime:
    return x.replace(tzinfo=_CN_TZ) if x.tzinfo is None else x.astimezone(_CN_TZ)


def latest_tick(
    conn: Any, *, kind: str, key: str, column: str, d: Any, as_of: datetime
) -> dict[str, Any] | None:
    """对象不晚于 as_of 的最近一拍 ⇒ `{tick_ts, v, table}` | None(票 = 成员表 · 线 / 簇 / 板块 = 线表常规拍)."""
    import re

    if not re.fullmatch(r"[a-z_0-9]+", column):
        return None
    with conn.cursor(row_factory=dict_row) as cur:
        if kind == "stock":
            cur.execute(
                f"SELECT tick_ts, {column} AS v, cell_missing FROM line_member_tick "  # noqa: S608 · 列名来自字典 + 正则
                "WHERE trade_date = %s AND code = %s AND tick_ts <= %s ORDER BY tick_ts DESC LIMIT 1",
                (d, key, as_of),
            )
            table = "line_member_tick"
        else:
            cur.execute(
                f"SELECT tick_ts, {column} AS v, cell_missing FROM line_tick_5min "  # noqa: S608
                "WHERE trade_date = %s AND line_key = %s AND tick_kind = 'regular' AND tick_ts <= %s "
                "ORDER BY tick_ts DESC LIMIT 1",
                (d, key, as_of),
            )
            table = "line_tick_5min"
        r = cur.fetchone()
    if not r:
        return None
    miss = column in {k for k in (r.get("cell_missing") or {}) if not str(k).startswith("_")}
    return {"tick_ts": _cn(r["tick_ts"]), "v": None if miss else r.get("v"), "table": table}


def _name_of(conn: Any, kind: str, key: str) -> str | None:
    if kind != "stock":
        return key.split(":", 1)[-1]
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT name FROM stocks WHERE code = %s", (key,))
        r = cur.fetchone()
    return str(r["name"]) if r and r.get("name") else None


def condition_event(
    c: Mapping[str, Any],
    *,
    value: Any,
    tick_ts: datetime,
    now: datetime,
    name: str | None,
    table: str,
) -> dict[str, Any]:
    """成立事件行的三层(纯函数 · 形状见 `WO-D-interfaces.md` §5)⇒ {scope, codes, data, analysis, meta}."""
    from src.db.desk_conditions import CONDITION_TASK_ID, EVENT_CONDITION_MET

    tgt = c["target"]
    is_stock = tgt["kind"] == "stock"
    obj = {"kind": tgt["kind"], "key": tgt["key"], "name": name}
    hm = tick_ts.strftime("%H:%M")
    summary = (
        f"你登记的条件成立:{tgt['key']}{('(' + name + ')') if name and is_stock else ''} {c.get('text')} · "
        f"{hm} 那一拍 = {value} · 你当时说「{c.get('words')}」· 要答:{c.get('on_met')}"
    )
    return {
        "scope": "individual" if is_stock else "sector",
        "codes": [tgt["key"]] if is_stock else [],
        "data": {
            "source": "pg",
            "at": now.isoformat(timespec="seconds"),
            "tick_ts": tick_ts.isoformat(timespec="seconds"),
            "table": table,
            "column": (c.get("cond") or {}).get("column"),
        },
        "analysis": {
            "event_type": EVENT_CONDITION_MET,
            "label": EVENT_LABEL,
            "state": f"met@{hm}",
            "name": name,
            "summary": summary,
            "line_key": None if is_stock else tgt["key"],
            "codes": [tgt["key"]] if is_stock else [],
            "condition_id": c["condition_id"],
            "metric": c.get("metric"),
            "op": c.get("op"),
            "value": c.get("value"),
            "met_value": value,
            "met_tick_ts": tick_ts.isoformat(timespec="seconds"),
            "words": c.get("words"),
            "on_met": c.get("on_met"),
            "source": c.get("source"),
            "source_ref": c.get("source_ref"),
            "task": CONDITION_TASK_ID,
            "wake": {
                "event": EVENT_CONDITION_MET,
                "object": obj,
                "must_answer": True,
                "answer": "必答",
                "words": c.get("words"),
                "on_met": c.get("on_met"),
                "condition_id": c["condition_id"],
                "rearm": "同一条件只发一次",
            },
            "semantics": "机械条件已满足的提示 · 不是指令 · 买不买照旧五行",
        },
        "meta": {
            "reasoning": f"{EVENT_LABEL} · {c.get('text')} · 0-LLM 判据",
            "falsification": _FALSIFY,
            "citations": {"pg": 1},
            "training_data_pct": 0.0,
        },
    }


_SQL_INSERT_EVENT = """
INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer,
    analysis_layer, meta_layer, confidence, data_freshness, source_type, written_at)
VALUES (%(d)s, %(task)s, 'anomaly', %(scope)s, NULL, %(codes)s, %(data)s, %(analysis)s, %(meta)s,
    NULL, 'L1', 'local_fetch', COALESCE(%(w)s::timestamptz, clock_timestamp()))
RETURNING id
"""


def _j(x: Any) -> Jsonb:
    import json

    return Jsonb(json.loads(json.dumps(x, ensure_ascii=False, default=str)))


def _fire(
    conn: Any, c: Mapping[str, Any], *, value: Any, tick_ts: datetime, now: datetime, table: str
) -> int | None:
    """条件成立 ⇒ 标 `met` + 落一行事件(同一条件只发一次)⇒ 事件行号 · 这一条已被另一路标过 ⇒ None(不落事件)。

    🔴 评审 events S6:**先** `UPDATE … WHERE status='active' RETURNING`(行锁:分钟盯盘与条件作业两路同时读到 active,
    后到的那路等前一路提交后重判 WHERE、改不到行)⇒ 改到了才落事件行再回填 `event_id`;改不到 ⇒ 不落第二条 `condition_met`。"""
    from src.db.desk_conditions import CONDITION_TASK_ID

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "UPDATE desk_conditions SET status = 'met', met_at = %s, met_tick_ts = %s, met_value = %s, "
            "checked_tick_ts = %s, closed_at = %s WHERE id = %s AND status = 'active' RETURNING id",
            (now, tick_ts, _j(value), tick_ts, now, c["condition_id"]),
        )
        if cur.fetchone() is None:
            return None
    name = _name_of(conn, c["target"]["kind"], c["target"]["key"])
    ev = condition_event(c, value=value, tick_ts=tick_ts, now=now, name=name, table=table)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_INSERT_EVENT,
            {
                "d": _cn(now).date(),
                "w": injected_clock(
                    now
                ),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
                "task": CONDITION_TASK_ID,
                "scope": ev["scope"],
                "codes": _j(ev["codes"]),
                "data": _j(ev["data"]),
                "analysis": _j(ev["analysis"]),
                "meta": _j(ev["meta"]),
            },
        )
        eid = int((cur.fetchone() or {})["id"])
        cur.execute(
            "UPDATE desk_conditions SET event_id = %s WHERE id = %s", (eid, c["condition_id"])
        )
    return eid


#: 🔴 全盘复盘 12-03 B-12(#1403):分钟报价算得出的票读数(成员表同名列 · 同一个算法:`member_facts` 位置那几格 · 涨幅 · 距涨停 ·
#:   距分时均价 · 距昨收)⇒ 条件里引它们的,分钟盯盘那一拍就判(不等成员表 5 分钟一拍 · 不等本作业 :40 秒那一拍)
MINUTE_COLUMNS: frozenset[str] = frozenset(
    {"pct_change", "dist_to_limit_pct", "dist_vwap_pct", "dist_prev_close_pct"}
)


def _pct(a: Any, b: Any) -> float | None:
    try:
        x, y = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if y <= 0 or x != x or y != y:
        return None
    return round((x / y - 1.0) * 100.0, 4)


def minute_value(column: str, snap: Mapping[str, Any]) -> float | None:
    """分钟盯盘这一拍的快照 ⇒ 成员表同名列的值(纯函数 · 口径同 `member_facts`:距涨停 = 涨停价 ÷ 现价 − 1 · 距均价 = 现价 ÷ 分时均价 − 1 ·
    距昨收 = 现价 ÷ 昨收 − 1 · 涨幅 = 行情给的涨跌幅)· 读不到 / 不是这几列 ⇒ None(不判)."""
    px = snap.get("price")
    if column == "pct_change":
        v = snap.get("pct")
        try:
            return None if v is None else round(float(v), 4)
        except (TypeError, ValueError):
            return None
    if column == "dist_to_limit_pct":
        return _pct(snap.get("limit_up"), px)
    if column == "dist_vwap_pct":
        return _pct(px, snap.get("vwap"))
    if column == "dist_prev_close_pct":
        return _pct(px, snap.get("pre_close"))
    return None


def minute_targets(conn: Any, *, now: datetime) -> set[str]:
    """还在盯的票条件里引分钟报价可判的键的那几只票(分钟盯盘把它们并进报价圈 · #1403)· 读不到 ⇒ 空集."""
    from src.db.desk_conditions import active

    n = _cn(now)
    return {
        str((c.get("target") or {}).get("key") or "")
        for c in active(conn, n.date(), n)
        if (c.get("target") or {}).get("kind") == "stock"
        and str((c.get("cond") or {}).get("column") or "") in MINUTE_COLUMNS
    } - {""}


def minute_tick(
    conn: Any, *, now: datetime, snaps: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    """分钟盯盘那一拍:还在盯的**票**条件里引分钟报价可判的键(`MINUTE_COLUMNS`)的,按这一拍的快照判(#1403)⇒
    `{checked, met: [condition_id], events: [event_id]}`(不提交 · 不改 `checked_tick_ts` —— 成员表那一拍照旧由条件作业判 · 过期照旧由它收)."""
    from src.db.desk_conditions import active
    from src.fetch.night_settlement import _cmp, _val  # noqa: PLC2701 · 与夜里结算同一套比法

    n = _cn(now)
    tick_ts = n.replace(second=0, microsecond=0)
    out: dict[str, Any] = {"checked": 0, "met": [], "events": []}
    for c in active(conn, n.date(), n):
        tgt, cond = c.get("target") or {}, c.get("cond") or {}
        col = str(cond.get("column") or "")
        if tgt.get("kind") != "stock" or col not in MINUTE_COLUMNS:
            continue
        until = c.get("valid_until_at")
        if isinstance(until, datetime) and n > _cn(until):
            continue
        snap = snaps.get(str(tgt.get("key") or ""))
        raw = minute_value(col, snap) if snap else None
        if raw is None:
            continue
        out["checked"] += 1
        v = _val(raw, str(cond.get("unit") or ""))
        if v is not None and _cmp(v, str(cond.get("op")), cond.get("value")):
            eid = _fire(conn, c, value=v, tick_ts=tick_ts, now=n, table="minute_watch")
            if eid is not None:  # 另一路(条件作业)已标过 ⇒ 不再算一次(评审 events S6)
                out["events"].append(eid)
                out["met"].append(c["condition_id"])
    return out


# rule:desk.registered_conditions
def watch_tick(conn: Any, *, now: datetime) -> dict[str, Any]:
    """一拍:逐条判还在盯的条件 · 不提交 ⇒ `{checked, met: [condition_id], expired: [condition_id], events: [event_id]}`."""
    from src.db.desk_conditions import active
    from src.fetch.night_settlement import _cmp, _val  # noqa: PLC2701 · 与夜里结算同一套比法

    n = _cn(now)
    d = n.date()
    out: dict[str, Any] = {"checked": 0, "met": [], "expired": [], "events": []}
    for c in active(conn, d, n):
        until = c.get("valid_until_at")
        until = _cn(until) if isinstance(until, datetime) else n
        as_of = min(n, until)
        cond = c.get("cond") or {}
        tick = latest_tick(
            conn,
            kind=c["target"]["kind"],
            key=c["target"]["key"],
            column=str(cond.get("column") or ""),
            d=d,
            as_of=as_of,
        )
        last = c.get("checked_tick_ts")
        fresh = tick is not None and (not isinstance(last, datetime) or tick["tick_ts"] > _cn(last))
        if fresh and tick is not None:
            out["checked"] += 1
            v = _val(tick["v"], str(cond.get("unit") or ""))
            ok = _cmp(v, str(cond.get("op")), cond.get("value")) if v is not None else None
            if ok:
                eid = _fire(conn, c, value=v, tick_ts=tick["tick_ts"], now=n, table=tick["table"])
                if eid is not None:  # 另一路(分钟盯盘)已标过 ⇒ 不再算一次(评审 events S6)
                    out["met"].append(c["condition_id"])
                    out["events"].append(eid)
                continue
            conn.execute(
                "UPDATE desk_conditions SET checked_tick_ts = %s WHERE id = %s",
                (tick["tick_ts"], c["condition_id"]),
            )
        if n >= until:
            conn.execute(
                "UPDATE desk_conditions SET status = 'expired', closed_at = %s WHERE id = %s AND status = 'active'",
                (n, c["condition_id"]),
            )
            out["expired"].append(c["condition_id"])
    return out


@scheduled_job(
    trigger="cron",
    operation="desk_conditions_watch",  # 字面量:作业漏登检查器按源码静态认 operation(= OPERATION)
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-11,13-15",
    minute="*",
    second=40,
)
def job_desk_conditions_watch() -> dict[str, Any]:
    """交易时段每分钟 :40 秒 · 判执行官登记的条件(窗口外直接返回 · 只读线表 / 成员表 · 不联网)."""
    from src.core.time_utils import now_cn
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    n = now_cn()
    hm = n.strftime("%H:%M")
    if not ("09:31" <= hm <= "11:31" or "13:00" <= hm <= "15:01"):
        return {"status": "skip", "reason": "outside_session", "at": hm}
    with db_session() as conn:
        out = watch_tick(conn, now=n)
        conn.commit()
    if out["met"] or out["expired"]:
        logger.info(f"desk_conditions_watch · 成立 {out['met']} · 过期 {out['expired']}")
    note_receipt(
        rows_written=len(out["met"]) + len(out["expired"]),
        covers_date=n.date(),
        source="desk_conditions × line_tick_5min × line_member_tick",
    )
    return out


__all__ = [
    "EVENT_LABEL",
    "OPERATION",
    "condition_event",
    "job_desk_conditions_watch",
    "MINUTE_COLUMNS",
    "latest_tick",
    "minute_targets",
    "minute_tick",
    "minute_value",
    "watch_tick",
]
