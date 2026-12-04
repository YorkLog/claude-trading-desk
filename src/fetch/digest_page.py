"""定时一页(包 B2 · 派工单 B2-2 · 规则 `desk.patrol_cadence` · 0-LLM 只读读数 + 落一行事实)

## 是什么

必答只留五种(`desk.pass_must_record`)之后,其余强弱事件(线成形 / 扩散 / 分歧 / 线退 / 龙头回封 / 首封 · 范围外的买点形态)不再逐条叫醒,
汇成**定时一页**:四个钟点(`DIGEST_POINTS` · 开盘 30 分钟 = 10:00 · 午前 11:20 · 午后 13:30 · 尾盘 14:30)各出一页 ——

1. 两张榜(包 B1 `line_facts.strength_board` / `capacity_board` · 前列没被拦的 · 被拦的另列);
2. 上一页以来的强弱事件汇总(事件行 `wake.answer = '进定时一页'` 的那些 · 每类几条 · 点名对象);
3. 跷跷板对的强弱差与翻转(包 B1 `seesaw_pairs.live_spread`);
4. 宽基脉搏一句(`broad_pulse` 摘要行 `analysis_layer.line`);
5. 注意力读数(这一场到此刻:必答几条 · 时限内答了 · 未解释 · 交下一场 · 还在时限里 · `attention_budget.wake_ledger`)。

读数一律取**到这一刻已提交的**最新那一拍(10:00 那一页读 09:55 那一拍 · 10:00 那一拍约 10:01 才提交);读不到的格写缺与原因,
不当 0、不跳过整页。

## 落一行事实

`intraday_analysis(task_id='digest_page', category='summary', scope='global')` · 同一天同一钟点只一行(重启不重发 ·
写方咨询锁内先查后插)· `data_layer = {point, as_of, since, boards, events, seesaw, broad, attention, missing}` ·
`analysis_layer = {event_type: 'digest_page', point, summary, wake: {event: 'digest_page', answer: '必读', must_answer: false}}`。
事件流 `scripts/desk/desk_events.py` 读到新行打印 `PAGE digest HH:MM · <summary>`(必读)。

写方 = `desk_jobs.job_desk_wake_points`(每分钟 · 到点且没出过 ⇒ 出)。本模块不推卡、不产判断、不下单(红线 8)。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

TASK_ID = "digest_page"
EVENT = "digest_page"
#: 四个钟点(北京 HH:MM · 作战台规格 A.1 时刻表 · 派工单补 4:主稿「开盘 30 分钟 · 10:00」是同一刻)
DIGEST_POINTS: tuple[str, ...] = ("10:00", "11:20", "13:30", "14:30")
#: 到点之后最晚多少分钟还出这一页(作业晚到 / 重启)· 过了不补(一页过时的汇总不再叫醒 · 与事件流钟点同一个宽限)
DIGEST_LATE_MIN = 10
#: 第一页的「上一页以来」从几点算(竞价全景之前没有强弱事件)
FIRST_SINCE = time(9, 15)
#: 同一钟点只出一页:写方在这把事务级咨询锁里先查后插(两个进程同时到点也只出一行)
DIGEST_LOCK_KEY = 4_820_511_303

_BJ = ZoneInfo("Asia/Shanghai")
#: 强弱事件汇总的人话名
EVENT_CN: dict[str, str] = {
    "line_formed": "线成形",
    "line_spread": "线扩散",
    "line_diverge": "线分歧",
    "line_fade": "线退",
    "leader_reseal": "龙头回封",
    "leader_first_seal": "龙头首封",
    "absorb_held": "承接成立",
    "weak_to_strong": "弱转强",
    "breakout_start": "突破起步",
    "reseal_window": "回封窗",
    "no_new_low": "回落守住",
    "tail_confirm": "尾盘确认",
    # 12-03 B-10:必答只留五种之后进定时一页的另几类(非持仓对象的重判 / 先裁状态 / 复核点 · 逆向账关着的跷跷板与逆向止跌)
    "trend_pullback": "趋势回踩",
    "state_rejudge": "状态重判",
    "line_state_initial": "机器初判派发确认",
    "review_point": "复核点",
    "seesaw_flip": "跷跷板大翻转",
    "contra_stop_fall": "逆向候选止跌",
}


def _at(d: date, hm: str) -> datetime:
    return datetime.combine(d, time.fromisoformat(hm), tzinfo=_BJ)


def _bj(v: Any) -> datetime | None:
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v)
        except ValueError:
            return None
    if not isinstance(v, datetime):
        return None
    return v.replace(tzinfo=_BJ) if v.tzinfo is None else v.astimezone(_BJ)


def due_points(now: datetime, done: Sequence[str]) -> list[str]:
    """此刻到点、还没出过、没过宽限的钟点(纯函数)."""
    n = _bj(now) or now
    out: list[str] = []
    for p in DIGEST_POINTS:
        if p in done:
            continue
        t = _at(n.date(), p)
        if t <= n <= t + timedelta(minutes=DIGEST_LATE_MIN):
            out.append(p)
    return out


def since_of(d: date, point: str) -> datetime:
    """这一页的「上一页以来」起点(纯函数 · 第一页 = `FIRST_SINCE` · 其余 = 上一个钟点)."""
    i = DIGEST_POINTS.index(point)
    return datetime.combine(d, FIRST_SINCE, tzinfo=_BJ) if i == 0 else _at(d, DIGEST_POINTS[i - 1])


def _try(conn: Any, missing: list[str], label: str, fn: Callable[[], Any]) -> Any:
    """取一格读数(自己一层保存点)· 取不到 ⇒ None 并把原因记进 `missing`(不当 0 · 不跳过整页 · 不拖坏这一页的事务)."""
    try:
        with conn.transaction():
            return fn()
    except Exception as e:  # noqa: BLE001 · 一格读不到只少这一格
        missing.append(f"{label}读不到({type(e).__name__}: {e!s:.80})")
        return None


_SQL_DIGEST_EVENTS = """
SELECT id, task_id, created_at, analysis_layer->'wake' AS wake, analysis_layer->>'name' AS name
  FROM intraday_analysis
 WHERE date = %(d)s AND category = 'anomaly' AND created_at > %(a)s AND created_at <= %(b)s
   AND analysis_layer->'wake'->>'answer' = %(ans)s
 ORDER BY id
"""
_SQL_BROAD = """
SELECT created_at, analysis_layer->>'line' AS line FROM intraday_analysis
 WHERE date = %(d)s AND task_id = 'broad_pulse' AND category = 'summary' AND created_at <= %(b)s
 ORDER BY created_at DESC, id DESC LIMIT 1
"""


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def digest_events(conn: Any, d: date, since: datetime, until: datetime) -> dict[str, Any]:
    """(since, until] 里只进定时一页的事件 ⇒ `{by_event: {事件: [{ref, object_key, name, at}]}, n}`."""
    from src.fetch.line_pulse import ANSWER_DIGEST, event_ref_of

    by: dict[str, list[dict[str, Any]]] = {}
    rows = _rows(
        conn,
        _SQL_DIGEST_EVENTS,
        {
            "d": d,
            "a": since.astimezone(_BJ).replace(tzinfo=None),
            "b": until.astimezone(_BJ).replace(tzinfo=None),
            "ans": ANSWER_DIGEST,
        },
    )
    for r in rows:
        w = dict(r.get("wake") or {})
        ev = str(w.get("event") or "")
        obj = dict(w.get("object") or {})
        at = _bj(r.get("created_at"))
        by.setdefault(ev, []).append(
            {
                "ref": event_ref_of(str(r["task_id"]), int(r["id"]), ev),
                "object_key": obj.get("key"),
                "name": obj.get("name") or r.get("name") or obj.get("key"),
                # 12-03 B-3 ①:候选不合格的买点进定时一页时带「不合格 · 哪面旗」(写方 tactic_events 的 wake 块)
                "unqualified": w.get("unqualified"),
                "line_key": obj.get("line_key"),
                "at": f"{at:%H:%M}" if at else None,
            }
        )
    return {"by_event": by, "n": len(rows)}


# rule:desk.patrol_cadence
def build_page(conn: Any, d: date, point: str, now: datetime) -> dict[str, Any]:
    """这一页的内容(只读 · 截至 `now` 已提交的行)⇒ `{point, as_of, since, boards, events, seesaw, broad, attention, missing}`."""
    from src.fetch.attention_budget import STATUSES, session_of, wake_ledger

    n = _bj(now) or now
    since = since_of(d, point)
    missing: list[str] = []

    def _boards() -> dict[str, Any]:
        from src.fetch.line_facts import BOARD_TOP_N, capacity_board, strength_board

        def _one(fn: Callable[..., dict[str, Any]]) -> Callable[[], dict[str, Any]]:
            return lambda: fn(conn, n, BOARD_TOP_N)

        return {
            "strength": _try(conn, missing, "强度榜", _one(strength_board)),
            "capacity": _try(conn, missing, "容量榜", _one(capacity_board)),
        }

    def _seesaw() -> list[dict[str, Any]]:
        from src.fetch.seesaw_pairs import live_spread

        return list(live_spread(conn, n) or [])

    broad = _try(
        conn,
        missing,
        "宽基脉搏",
        lambda: _rows(conn, _SQL_BROAD, {"d": d, "b": n.replace(tzinfo=None)}),
    )
    b0 = (broad or [{}])[0] if broad is not None else None
    if broad == []:
        missing.append("宽基脉搏今天截至此刻没有一拍")
    ledger = _try(
        conn, missing, "必答台账", lambda: wake_ledger(conn, d, n, session=session_of(n.time()))
    )
    attention = (
        {s: sum(1 for r in ledger if r["status"] == s) for s in STATUSES} | {"n_must": len(ledger)}
        if ledger is not None
        else None
    )
    return {
        "point": point,
        "as_of": n.isoformat(timespec="seconds"),
        "since": since.isoformat(timespec="seconds"),
        "boards": _boards(),
        "events": _try(conn, missing, "强弱事件", lambda: digest_events(conn, d, since, n)),
        "seesaw": _try(conn, missing, "跷跷板", _seesaw),
        "broad": (
            {"line": b0.get("line"), "at": f"{_bj(b0.get('created_at')):%H:%M:%S}"}
            if b0 and b0.get("created_at")
            else None
        ),
        "attention": attention,
        "missing": missing,
    }


def _pct(v: Any, nd: int = 1) -> str:
    try:
        return f"{float(v):+.{nd}f}%"
    except (TypeError, ValueError):
        return "缺"


def _share(v: Any) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return "缺"
    return f"{x:.0f}%" if x > 1 else f"{x:.0%}"


def _board_text(label: str, b: Mapping[str, Any] | None, kind: str) -> str:
    if b is None:
        return f"{label}读不到"
    rows = list(b.get("rows") or [])
    if not rows:
        return f"{label}空({b.get('why') or '这一拍没有对象'})"
    bits = []
    for r in rows:
        nm = r.get("name") or r.get("object_key")
        if kind == "strength":
            bits.append(
                f"{nm}(封板占比 {_share(r.get('sealed_share'))} · 中位 {_pct(r.get('member_pct_median'))})"
            )
        else:
            amt = r.get("amount_yi")
            bits.append(
                f"{nm}(封 {r.get('n_sealed') if r.get('n_sealed') is not None else '缺'} · "
                f"额 {'缺' if amt is None else f'{float(amt):.0f} 亿'})"
            )
    out = f"{label} " + " · ".join(bits)
    blocked = list(b.get("blocked") or [])
    if blocked:
        out += " · 被拦 " + " · ".join(
            f"{x.get('name') or x.get('object_key')}({x.get('blocked_why') or '被拦'})"
            for x in blocked
        )
    return out


def _seesaw_text(rows: Sequence[Mapping[str, Any]] | None) -> str:
    if rows is None:
        return "跷跷板读不到"
    if not rows:
        return "跷跷板没有对"
    bits = []
    for r in rows:
        sp = r.get("spread")
        head = f"{r.get('a_name') or r.get('a_key')}↔{r.get('b_name') or r.get('b_key')}"
        if sp is None:
            miss = r.get("missing")
            who = (
                " / ".join(str(x) for x in miss)
                if isinstance(miss, (list, tuple))
                else str(miss or "")
            )
            bits.append(f"{head} 差缺({(who + ' ') if who else ''}那一拍没行)")
            continue
        bits.append(
            f"{head} 差 {float(sp):+.2f}"
            + (f"(较上拍 {float(r['change']):+.2f})" if r.get("change") is not None else "")
            + ("· 翻转" if r.get("flipped") else "")
        )
    return "跷跷板 " + " · ".join(bits)


def render_page(page: Mapping[str, Any]) -> str:
    """一页 ⇒ 事件流里的一句(纯渲染 · 只说读数 · 缺的格写缺与原因)."""
    since = str(page.get("since") or "")[11:16] or "?"
    boards = dict(page.get("boards") or {})
    ev = page.get("events")
    if ev is None:
        ev_txt = "强弱事件读不到"
    elif not (ev.get("by_event") or {}):
        ev_txt = f"{since} 以来强弱事件 0 条"
    else:
        parts = []
        for e, items in (ev.get("by_event") or {}).items():
            names = list(
                dict.fromkeys(
                    str(x.get("name") or x.get("object_key"))
                    + (f"〔{x['unqualified']}〕" if x.get("unqualified") else "")
                    for x in items
                )
            )
            parts.append(f"{EVENT_CN.get(e, e)} {len(items)}({' · '.join(names)})")
        ev_txt = f"{since} 以来强弱事件 {ev.get('n')} 条:" + " · ".join(parts)
    broad = page.get("broad")
    att = page.get("attention")
    att_txt = (
        f"注意力 必答 {att.get('n_must')} · 时限内答 {att.get('answered')} · 未解释 {att.get('unexplained')} · "
        f"交下一场 {att.get('handover')} · 还在时限里 {att.get('pending')}"
        if att
        else "注意力读不到"
    )
    segs = [
        _board_text("强度榜", boards.get("strength"), "strength"),
        _board_text("容量榜", boards.get("capacity"), "capacity"),
        ev_txt,
        _seesaw_text(page.get("seesaw")),
        f"宽基 {broad.get('line')}" if broad and broad.get("line") else "宽基脉搏缺",
        att_txt,
    ]
    miss = list(page.get("missing") or [])
    out = f"定时一页 {page.get('point')} ‖ " + " ‖ ".join(segs)
    if miss:
        out += " ‖ 缺:" + ";".join(miss)
    return out


_SQL_HAVE = (
    "SELECT id FROM intraday_analysis WHERE date = %s AND task_id = %s AND category = 'summary' "
    "AND data_layer->>'point' = %s LIMIT 1"
)
_SQL_INS = """
INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer, analysis_layer,
    meta_layer, confidence, data_freshness, source_type, created_at)
VALUES (%(d)s, %(t)s, 'summary', 'global', NULL, '[]'::jsonb, %(data)s, %(analysis)s, %(meta)s, NULL, 'L1',
    'local_fetch', %(at)s)
RETURNING id
"""


def write_page(conn: Any, d: date, page: Mapping[str, Any], now: datetime) -> int | None:
    """落一行(同一天同一钟点已有 ⇒ 不写 · 返 None)· 调用方提交."""
    point = str(page["point"])
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (DIGEST_LOCK_KEY,))
    if conn.execute(_SQL_HAVE, (d, TASK_ID, point)).fetchone():
        return None
    summary = render_page(page)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_INS,
            {
                "d": d,
                "t": TASK_ID,
                "data": json.dumps(dict(page), ensure_ascii=False, default=str),
                "analysis": json.dumps(
                    {
                        "event_type": EVENT,
                        "point": point,
                        "summary": summary,
                        "wake": {
                            "event": EVENT,
                            "object": {
                                "kind": "digest",
                                "key": f"digest#{d:%Y%m%d}:{point}",
                                "name": "定时一页",
                            },
                            "must_answer": False,
                            "answer": "必读",
                            "scope": [],
                        },
                    },
                    ensure_ascii=False,
                ),
                "meta": json.dumps(
                    {"semantics": "定时一页 · 只带读数 · 不是指令 · 包 B2(派工单 B2-2)"},
                    ensure_ascii=False,
                ),
                "at": (_bj(now) or now).replace(tzinfo=None),
            },
        )
        return int((cur.fetchone() or {}).get("id") or 0)


# rule:desk.patrol_cadence
def emit_due(conn: Any, d: date, now: datetime) -> list[str]:
    """到点的页逐页建好并落库(作业层 · 调用方提交)· 返本次出的钟点."""
    done = [str(p["point"]) for p in pages_of(conn, d)]
    out: list[str] = []
    for p in due_points(now, done):
        page = build_page(conn, d, p, now)
        with conn.transaction():
            rid = write_page(conn, d, page, now)
        if rid:
            out.append(p)
            logger.info(f"{TASK_ID} · {p} 一页 · 缺 {len(page.get('missing') or [])} 格 · #{rid}")
    return out


def pages_of(conn: Any, d: date) -> list[dict[str, Any]]:
    """当天出过的页(读函数 · 给展示面与记分侧)⇒ `[{row_id, point, created_at, summary, data}]`(按钟点升序 · 读不到 ⇒ [])."""
    try:
        got = _rows(
            conn,
            "SELECT id, created_at, data_layer, analysis_layer->>'summary' AS summary FROM intraday_analysis "
            "WHERE date = %(d)s AND task_id = %(t)s AND category = 'summary' ORDER BY id",
            {"d": d, "t": TASK_ID},
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"{TASK_ID} · 读不到 · {type(e).__name__}: {e!s:.100}")
        return []
    out = [
        {
            "row_id": int(r["id"]),
            "point": str((r.get("data_layer") or {}).get("point") or ""),
            "created_at": _bj(r.get("created_at")),
            "summary": r.get("summary"),
            "data": dict(r.get("data_layer") or {}),
        }
        for r in got
    ]
    return sorted(out, key=lambda x: x["point"])


__all__ = [
    "DIGEST_LATE_MIN",
    "DIGEST_POINTS",
    "EVENT",
    "TASK_ID",
    "build_page",
    "digest_events",
    "due_points",
    "emit_due",
    "pages_of",
    "render_page",
    "since_of",
    "write_page",
]
