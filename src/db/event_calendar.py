"""事件日历 `event_calendar`(整链 1.7 · DEC-331 · 2026-11-09)· 写口 MCP `record_event_calendar` · 读口 `query_event_calendar`.

## 它是什么

已知的未来日程(重要会议 · 数据发布 · 政策窗口 · 产业大会 / 新品发布 · 财报季 · 指数调样 · 海外议息)+ 当晚新增的重大消息分级。
写方两类(W1a · 2026-11-23 起):
- 研判场等 LLM 写方(每晚现查后写 · **来源必填** · strength 是判断)—— `record_events`;
- 机器写方 `recorded_by='machine_calendar'`(`src/fetch/event_calendar_machine.py`)—— 市场级固定日程:股指期货 / 期权交割日 ·
  新股申购日 · 财报预约披露密集日的计数行 · 指数定期调样生效日(只写按公开规则推算的,标题写明「按规则推算」)—— `record_machine_events`;
  机器行 strength 为空(机器不判强度)· 同键已有 LLM 写的行 ⇒ 机器不覆盖。个股级的披露日与解禁不进这张表(它们在 `hard_facts`)。

## 读法(不加权)

研判场冒头名单与线判断的**输入**(写依据时带来源 · DEC-287 L-4 催化只作读数进理由列 · 不加权、不进排序键);
结算看「点名的催化线次日冒没冒」。强度 `strong / mid / weak` 是研判场的判断(五件套照适用:来源 + 一句为什么),不是闸。
与 `catalyst_facts`(票级 · 0-LLM 归并公告 / 快讯 / 研报)的分工:那张答「这只票今天有什么事」,这张答「未来几天市场有什么事」。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

KINDS: tuple[str, ...] = (
    "meeting",
    "data_release",
    "policy_window",
    "industry_event",
    "earnings_season",
    "index_rebalance",
    "overseas",
    "news",
)
#: 机器专用 kind(迁移 0340 · 只由机器写方写):股指期货与期权交割日 · 新股申购日
MACHINE_KINDS: tuple[str, ...] = ("derivatives_expiry", "ipo_subscription")
STRENGTHS: tuple[str, ...] = ("strong", "mid", "weak")
#: 机器写方(W1a · 迁移 0340 放开 strength 为空只许它)
MACHINE_WRITER = "machine_calendar"
WRITERS: tuple[str, ...] = (
    "mainline_review",
    "adhoc",
    "weekly_review",
    "industry_chain_research",
    MACHINE_WRITER,
)
#: LLM 写方(`record_events` 只收这些 · 机器写方只走 `record_machine_events`)
LLM_WRITERS: tuple[str, ...] = tuple(w for w in WRITERS if w != MACHINE_WRITER)
#: 一次最多写几条(研判场一晚的消息分级量级 · 防误灌)
MAX_EVENTS_PER_CALL = 30
#: 事件日最远写到几天后(已知日程)/ 最早回填到几天前(当晚新增的消息日)
MAX_AHEAD_DAYS = 120
MAX_BEHIND_DAYS = 3
TITLE_MIN = 4
SOURCE_MIN = 2


def normalize_event(e: Any, *, today: date) -> dict[str, Any]:
    """一条事件的形状核(纯函数)· 不合规抛 ValueError."""
    if not isinstance(e, dict):
        raise ValueError("每条事件是对象 {event_date, kind, title, scope?, strength, source}")
    try:
        d = date.fromisoformat(str(e.get("event_date"))[:10])
    except ValueError as ex:
        raise ValueError(f"event_date 不是 ISO 日期:{e.get('event_date')!r}") from ex
    if d > today + timedelta(days=MAX_AHEAD_DAYS) or d < today - timedelta(days=MAX_BEHIND_DAYS):
        raise ValueError(
            f"event_date {d} 超出 [今天 −{MAX_BEHIND_DAYS} 天, 今天 +{MAX_AHEAD_DAYS} 天]"
        )
    kind = str(e.get("kind") or "")
    if kind not in KINDS:
        raise ValueError(f"kind 必须 ∈ {list(KINDS)} · 收到 {kind!r}")
    title = str(e.get("title") or "").strip()
    if len(title) < TITLE_MIN:
        raise ValueError(f"title ≥{TITLE_MIN} 字(这件事是什么)")
    strength = str(e.get("strength") or "")
    if strength not in STRENGTHS:
        raise ValueError(
            f"strength 必须 ∈ {list(STRENGTHS)}(研判场判断 · 不加权)· 收到 {strength!r}"
        )
    src = str(e.get("source") or "").strip()
    if len(src) < SOURCE_MIN:
        raise ValueError("source 必填(哪条快讯 / 公告 / 官网 / MCP 工具 · 数据类陈述零训练数据)")
    scope = e.get("scope") or {}
    if not isinstance(scope, dict):
        raise ValueError(
            "scope 必须是对象 {keywords?: [...], directions?: [...], lines?: ['reason:<词>' …]}"
        )
    for k in ("keywords", "directions", "lines"):
        v = scope.get(k)
        if v is not None and (not isinstance(v, list) or not all(isinstance(x, str) for x in v)):
            raise ValueError(f"scope.{k} 必须是字符串数组")
    return {
        "event_date": d,
        "kind": kind,
        "title": title[:200],
        "scope": scope,
        "strength": strength,
        "source": src[:300],
    }


def record_events(
    conn: Any, events: list[Any], *, recorded_by: str, today: date
) -> list[dict[str, Any]]:
    """批量写(全过才写 · 同 (日, 类, 题) 再写 = 覆盖强度 / 范围 / 来源)· 调用方提交."""
    if recorded_by not in LLM_WRITERS:
        raise ValueError(
            f"recorded_by 必须 ∈ {list(LLM_WRITERS)}(机器写方 {MACHINE_WRITER} 只走 record_machine_events)"
        )
    if not isinstance(events, list) or not events:
        raise ValueError("events ≥1 条")
    if len(events) > MAX_EVENTS_PER_CALL:
        raise ValueError(f"一次最多 {MAX_EVENTS_PER_CALL} 条")
    rows = [normalize_event(e, today=today) for e in events]
    out: list[dict[str, Any]] = []
    with conn.cursor(row_factory=dict_row) as cur:
        for r in rows:
            cur.execute(
                "INSERT INTO event_calendar (event_date, kind, title, scope, strength, source, recorded_by) "
                "VALUES (%(d)s, %(k)s, %(t)s, %(sc)s, %(st)s, %(src)s, %(by)s) "
                "ON CONFLICT (event_date, kind, title) DO UPDATE SET scope = EXCLUDED.scope, "
                "strength = EXCLUDED.strength, source = EXCLUDED.source, recorded_by = EXCLUDED.recorded_by, "
                "updated_at = now() RETURNING id, event_date, kind, title, strength",
                {
                    "d": r["event_date"],
                    "k": r["kind"],
                    "t": r["title"],
                    "sc": json.dumps(r["scope"], ensure_ascii=False),
                    "st": r["strength"],
                    "src": r["source"],
                    "by": recorded_by,
                },
            )
            got = dict(cur.fetchone() or {})
            got["event_date"] = str(got.get("event_date"))
            out.append(got)
    return out


def record_machine_events(
    conn: Any,
    events: list[dict[str, Any]],
    *,
    today: date,
    sync: tuple[str, str, date, date] | None = None,
) -> dict[str, int]:
    """机器写方批量写(幂等键 (event_date, kind, title))· 同键已有 LLM 写的行 ⇒ 不动 · 调用方提交.

    每条 {event_date, kind ∈ KINDS ∪ MACHINE_KINDS, title ≥4 字, source ≥2 字, scope?(对象)}· strength 一律空(机器不判强度)。
    `sync=(kind, title_prefix, start, end)`:写完把 [start, end] 内同 kind、标题以 prefix 开头、本批没有的**机器行**删掉
    (计数行 / 新股申购会变 · 交割日与调样日是规则推算不需要)。返 {written, kept_llm, deleted}。
    """
    out = {"written": 0, "kept_llm": 0, "deleted": 0}
    keys: list[tuple[date, str, str]] = []
    with conn.cursor(row_factory=dict_row) as cur:
        for e in events:
            d = (
                e["event_date"]
                if isinstance(e["event_date"], date)
                else date.fromisoformat(str(e["event_date"])[:10])
            )
            if d > today + timedelta(days=MAX_AHEAD_DAYS) or d < today - timedelta(
                days=MAX_BEHIND_DAYS
            ):
                raise ValueError(
                    f"event_date {d} 超出 [今天 −{MAX_BEHIND_DAYS} 天, 今天 +{MAX_AHEAD_DAYS} 天]"
                )
            kind = str(e.get("kind") or "")
            if kind not in KINDS + MACHINE_KINDS:
                raise ValueError(
                    f"机器行 kind 必须 ∈ {list(KINDS + MACHINE_KINDS)} · 收到 {kind!r}"
                )
            title = str(e.get("title") or "").strip()[:200]
            src = str(e.get("source") or "").strip()[:300]
            if len(title) < TITLE_MIN or len(src) < SOURCE_MIN:
                raise ValueError("机器行 title ≥4 字 · source 必填")
            scope = e.get("scope") or {}
            if not isinstance(scope, dict):
                raise ValueError("scope 必须是对象")
            cur.execute(
                "INSERT INTO event_calendar (event_date, kind, title, scope, strength, source, recorded_by) "
                "VALUES (%(d)s, %(k)s, %(t)s, %(sc)s, NULL, %(src)s, %(by)s) "
                "ON CONFLICT (event_date, kind, title) DO UPDATE SET scope = EXCLUDED.scope, source = EXCLUDED.source, "
                "updated_at = now() WHERE event_calendar.recorded_by = %(by)s "
                "AND (event_calendar.scope, event_calendar.source) IS DISTINCT FROM (EXCLUDED.scope, EXCLUDED.source) "
                "RETURNING id",
                {
                    "d": d,
                    "k": kind,
                    "t": title,
                    "sc": json.dumps(scope, ensure_ascii=False, default=str),
                    "src": src,
                    "by": MACHINE_WRITER,
                },
            )
            if cur.fetchone():
                out["written"] += 1
            else:
                cur.execute(
                    "SELECT recorded_by FROM event_calendar WHERE event_date = %s AND kind = %s AND title = %s",
                    (d, kind, title),
                )
                r = cur.fetchone()
                if r and r["recorded_by"] != MACHINE_WRITER:
                    out["kept_llm"] += 1
            keys.append((d, kind, title))
        if sync is not None:
            k, prefix, s0, s1 = sync
            cur.execute(
                "SELECT id, event_date, kind, title FROM event_calendar WHERE recorded_by = %s AND kind = %s "
                "AND event_date BETWEEN %s AND %s AND left(title, %s) = %s",
                (MACHINE_WRITER, k, s0, s1, len(prefix), prefix),
            )
            stale = [
                r["id"]
                for r in cur.fetchall()
                if (r["event_date"], r["kind"], r["title"]) not in set(keys)
            ]
            if stale:
                cur.execute("DELETE FROM event_calendar WHERE id = ANY(%s)", (stale,))
                out["deleted"] = len(stale)
    return out


def read_events(
    cur: Any, *, start: date, end: date, kinds: list[str] | None = None
) -> list[dict[str, Any]]:
    """[start, end] 内的事件(dict_row 游标 · 按日期排)."""
    sql = (
        "SELECT id, event_date, kind, title, scope, strength, source, recorded_by, created_at, updated_at "
        "FROM event_calendar WHERE event_date BETWEEN %(s)s AND %(e)s"
    )
    params: dict[str, Any] = {"s": start, "e": end}
    if kinds:
        sql += " AND kind = ANY(%(k)s)"
        params["k"] = list(kinds)
    cur.execute(sql + " ORDER BY event_date, kind, id", params)
    out = []
    for r in cur.fetchall():
        x = dict(r)
        for k in ("event_date", "created_at", "updated_at"):
            if isinstance(x.get(k), date | datetime):
                x[k] = x[k].isoformat()
        out.append(x)
    return out


__all__ = [
    "KINDS",
    "LLM_WRITERS",
    "MACHINE_KINDS",
    "MACHINE_WRITER",
    "MAX_EVENTS_PER_CALL",
    "STRENGTHS",
    "WRITERS",
    "normalize_event",
    "read_events",
    "record_events",
    "record_machine_events",
]
