"""主动出手时点的答法(派工单 D 组 D3 · 补 1 · W0-SPEC §2 K5 · 规则 `desk.initiative_points` · DEC-341).

每到一个固定时点(`INITIATIVE_POINTS` · B 类起步值)执行官必答三句:三本账各自此刻最值得买的一只(可以答「没有」并写缺哪条读数)·
买不买、用哪一档 · 不买的那一条自动登记成条件(`desk_conditions` · `source='initiative'`)。

`desk_act(op='initiative_answer', task_id, point='HH:MM', picks=[{book, code|null, why, act: 'buy'|'wait', conviction?,
missing_reading?, condition?}])`:

- `picks` 三本账各一条(少一本 / 重复 ⇒ 拒并点名);
- `code=null` ⇒ 必带 `missing_reading`(读数字典的键 · 或一句 ≥ `MISSING_READING_MIN_CHARS` 字);`act` 不许是 `buy`;
- 带 `code` ⇒ 必带 `conviction` ∈ `probe` 试错 · `confirm` 确认 · `full` 主升(只是说法 · 不改机器算的股数上限 · 补 1);
- `act='wait'` 且带 `code` ⇒ 必带 `condition = {metric, op, value, valid_until?, target?, on_met?, words?}`(与登记条件同形 ·
  对象缺省 = 这只票 · 有效到缺省 = 本场收盘)⇒ 写口自动登记;
- `act='buy'` 只记意向(买入照旧另发五行指令)。

落表 `desk_initiative_answers`(交易日 · 场次 · 时点 · 三条 picks · 时刻);同一场同一时点重答 = 更新并把上一版推进 `history`。
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701

logger = get_logger("db")

#: 主动出手时点(B 类起步值 · W0-SPEC §4.0)· 09:35 = 开盘提名
INITIATIVE_POINTS: tuple[str, ...] = ("09:35", "10:00", "10:30", "13:05", "14:00", "14:30")
#: 时点归哪一场
POINT_SESSION: dict[str, str] = {
    "09:35": "am",
    "10:00": "am",
    "10:30": "am",
    "13:05": "pm",
    "14:00": "pm",
    "14:30": "pm",
}
#: 把握档(与买入五行 `risk.conviction` 同一个闭集 · 只是说法)
CONVICTIONS: tuple[str, ...] = ("probe", "confirm", "full")
#: 一条 pick 的动作
ACTS: tuple[str, ...] = ("buy", "wait")
#: `why` 最短字数 · 「缺哪条读数」写成一句话时的最短字数
WHY_MIN_CHARS = 6
MISSING_READING_MIN_CHARS = 8


class InitiativeError(ValueError):
    """主动出手答法拒收(点名哪本账、哪一格)."""


BOOKS: tuple[str, ...] = ("trend", "contra", "event")
BOOK_CN: dict[str, str] = {"trend": "顺势", "contra": "逆向", "event": "事件"}
_CODE_RE = re.compile(r"^\d{6}$")


def validate_picks(picks: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """形状核(纯函数)⇒ (规范化的三条 picks · 按 trend / contra / event 排, 问题清单)."""
    from src.core import reading_dictionary as rd

    probs: list[str] = []
    if not isinstance(picks, list):
        return [], [
            "picks 要一个列表:三本账各一条 [{book, code|null, why, act, conviction?, missing_reading?, condition?}]"
        ]
    seen: dict[str, dict[str, Any]] = {}
    for i, p in enumerate(picks):
        w = f"picks[{i}]"
        if not isinstance(p, dict):
            probs.append(f"{w} 要写 {{book, code|null, why, act, …}}")
            continue
        book = str(p.get("book") or "").strip()
        if book not in BOOKS:
            probs.append(f"{w}.book ∈ {list(BOOKS)}(收到 {p.get('book')!r})")
            continue
        if book in seen:
            probs.append(f"{w}:{BOOK_CN[book]}账答了两条(三本账各一条)")
            continue
        raw = p.get("code")
        code = None if raw in (None, "", "null") else str(raw).strip().zfill(6)
        if code is not None and not _CODE_RE.match(code):
            probs.append(f"{w}.code 写 6 位票码或 null(收到 {raw!r})")
        why = str(p.get("why") or "").strip()
        if len(why) < WHY_MIN_CHARS:
            probs.append(f"{w}.why 要一句带读数的为什么(≥{WHY_MIN_CHARS} 字)")
        act = str(p.get("act") or "").strip() or None
        item: dict[str, Any] = {"book": book, "code": code, "why": why, "act": act}
        if code is None:
            mr = str(p.get("missing_reading") or "").strip()
            if not mr or (rd.reading(mr) is None and len(mr) < MISSING_READING_MIN_CHARS):
                probs.append(
                    f"{w}:{BOOK_CN[book]}账答「没有」⇒ missing_reading 写缺哪条读数"
                    f"(读数字典的键,或一句 ≥{MISSING_READING_MIN_CHARS} 字)"
                )
            if act == "buy":
                probs.append(f"{w}:code=null 不能 act='buy'(没有票就是没有)")
            item.update(act="wait", missing_reading=mr)
        else:
            if act not in ACTS:
                probs.append(f"{w}.act ∈ {list(ACTS)}(买 / 等 · 收到 {p.get('act')!r})")
            conv = str(p.get("conviction") or "").strip()
            if conv not in CONVICTIONS:
                probs.append(
                    f"{w}.conviction ∈ {list(CONVICTIONS)}(用哪一档:试错 / 确认 / 主升 · 只是说法 · 收到 {p.get('conviction')!r})"
                )
            item["conviction"] = conv
            if act == "wait":
                cond = p.get("condition")
                if not isinstance(cond, dict):
                    probs.append(
                        f"{w}:{BOOK_CN[book]}账等 {code} ⇒ 必带 condition={{metric, op, value, valid_until?}}"
                        "(不买的那一条登记成条件由机器盯)"
                    )
                else:
                    item["condition"] = dict(cond)
            if p.get("missing_reading"):
                item["missing_reading"] = str(p.get("missing_reading")).strip()
        seen[book] = item
    for b in BOOKS:
        if b not in seen and not any(f"{BOOK_CN[b]}账" in x for x in probs):
            probs.append(
                f"picks 少答 {b}({BOOK_CN[b]}账):三本账各一条,没有就答 code=null + missing_reading"
            )
    return [seen[b] for b in BOOKS if b in seen], probs


# rule:desk.initiative_points
def answer(
    conn: Any,
    *,
    task_id: str,
    point: str,
    picks: Any,
    now: datetime | None = None,
) -> dict[str, Any]:
    """记一次答法 ⇒ `{answer_id, trade_date, session, point, revision, picks, condition_ids, replaced_prev}` · 提交.

    `act='wait'` 且带票的那一条 ⇒ 写口自动登记成条件(对象缺省 = 这只票 · 有效到缺省 = 本场收盘 · `source='initiative'`)。
    """
    from src.core.time_utils import now_cn
    from src.db.desk_conditions import DeskConditionError, register, session_of

    pt = str(point or "").strip()
    if pt not in INITIATIVE_POINTS:
        raise InitiativeError(f"point ∈ {list(INITIATIVE_POINTS)}(主动出手时点 · 收到 {point!r})")
    try:
        sess = session_of(task_id)
    except DeskConditionError as e:
        raise InitiativeError(str(e)) from e
    if POINT_SESSION[pt] != sess:
        raise InitiativeError(
            f"时点 {pt} 归{'上午场' if POINT_SESSION[pt] == 'am' else '下午场'},不是 {task_id}"
        )
    norm, probs = validate_picks(picks)
    if probs:
        raise InitiativeError("主动出手答法拒收:" + " · ".join(probs))
    n = now or now_cn()
    n = n if n.tzinfo else n.replace(tzinfo=_CN_TZ)
    d = n.date()
    cids: list[int] = []
    for it in norm:
        cond = it.get("condition")
        if it.get("act") != "wait" or not it.get("code") or not isinstance(cond, dict):
            continue
        tgt = (
            cond.get("target")
            if isinstance(cond.get("target"), dict)
            else {"kind": "stock", "key": it["code"]}
        )
        try:
            reg = register(
                conn,
                task_id=task_id,
                target=tgt,
                cond={k: cond.get(k) for k in ("metric", "op", "value")},
                valid_until=cond.get("valid_until"),
                on_met=str(
                    cond.get("on_met")
                    or f"主动出手 {pt} {BOOK_CN[it['book']]}账等的条件成立:买不买 {it['code']}"
                ),
                words=str(cond.get("words") or it.get("why") or ""),
                source="initiative",
                source_ref=f"initiative:{d}:{sess}:{pt}:{it['book']}",
                now=n,
            )
        except DeskConditionError as e:
            conn.rollback()
            raise InitiativeError(
                f"{BOOK_CN[it['book']]}账等 {it['code']} 的条件登记不进:{e}"
            ) from e
        it["condition_id"] = reg["condition_id"]
        cids.append(int(reg["condition_id"]))
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, picks, answered_at, revision, condition_ids, task_id FROM desk_initiative_answers "
            "WHERE trade_date = %s AND session = %s AND point = %s",
            (d, sess, pt),
        )
        prev = cur.fetchone()
        if prev is None:
            cur.execute(
                "INSERT INTO desk_initiative_answers (trade_date, session, point, task_id, picks, answered_at, condition_ids) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id, revision",
                (d, sess, pt, task_id, Jsonb(norm), n, cids),
            )
        else:
            old = {
                "picks": prev["picks"],
                "answered_at": prev["answered_at"].isoformat() if prev.get("answered_at") else None,
                "revision": prev["revision"],
                "condition_ids": list(prev.get("condition_ids") or []),
                "task_id": prev.get("task_id"),
            }
            cur.execute(
                "UPDATE desk_initiative_answers SET picks = %s, answered_at = %s, task_id = %s, revision = revision + 1, "
                "history = history || %s::jsonb, condition_ids = %s WHERE id = %s RETURNING id, revision",
                (
                    Jsonb(norm),
                    n,
                    task_id,
                    json.dumps([old], ensure_ascii=False, default=str),
                    cids,
                    prev["id"],
                ),
            )
        r = cur.fetchone() or {}
    conn.commit()
    return {
        "answer_id": int(r["id"]),
        "trade_date": d.isoformat(),
        "session": sess,
        "point": pt,
        "revision": int(r["revision"]),
        "picks": norm,
        "condition_ids": cids,
        "replaced_prev": prev is not None,
    }


def answers_of(conn: Any, d: date) -> list[dict[str, Any]]:
    """这一天全部答法(`query_battle_plan().initiative`)⇒ `[{answer_id, session, point, task_id, picks, answered_at, revision, condition_ids}]`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, session, point, task_id, picks, answered_at, revision, condition_ids, history "
            "FROM desk_initiative_answers WHERE trade_date = %s ORDER BY point",
            (d,),
        )
        return [
            {
                "answer_id": int(r["id"]),
                "session": r["session"],
                "point": r["point"],
                "task_id": r["task_id"],
                "picks": r["picks"],
                "answered_at": r["answered_at"],
                "revision": int(r["revision"]),
                "condition_ids": list(r.get("condition_ids") or []),
                "history_n": len(r.get("history") or []),
            }
            for r in cur.fetchall()
        ]


def _safe(conn: Any, fn: Any, default: Any) -> Any:
    try:
        with conn.transaction():
            return fn()
    except Exception as e:  # noqa: BLE001 · 一段材料读不到只少这一段(写进那一行)
        logger.warning(f"desk_initiative.material · 读失败 · {type(e).__name__}: {e!s:.80}")
        return default


def material(conn: Any, trade_date: date, point: str) -> list[str]:
    """这一时点要印给执行官的材料(给事件流 · 包 B2)⇒ 一行一句:
    三本账候选池现状(打法表当前版)· 还没成立的登记条件 · 今天的用户提示 · 哨兵落进候选池 / 盯盘的对象。榜由事件流自己拼。"""
    from src.core.time_utils import now_cn
    from src.db import catalyst_disposals as _cd
    from src.db import desk_conditions as _dc
    from src.db import playbook as _pb
    from src.db import user_hints as _yh

    lines: list[str] = []
    cur_v = _safe(conn, lambda: _pb.current(conn, trade_date), None)
    if cur_v is None:
        lines.append(f"打法表:{trade_date} 没有(无夜版)⇒ 先写简版 revise_playbook(base='desk')")
    else:
        pools = (cur_v.get("body") or {}).get("pools") or {}
        parts = []
        for b in BOOKS:
            items = pools.get(b) or []
            keys = "、".join(str(x.get("key")) for x in items[:6]) + ("…" if len(items) > 6 else "")
            parts.append(f"{BOOK_CN[b]} {len(items)} 个" + (f"({keys})" if items else ""))
        books = (cur_v.get("body") or {}).get("books") or {}
        opens = " · ".join(f"{BOOK_CN[b]}{(books.get(b) or {}).get('open', '?')}" for b in BOOKS)
        lines.append(f"打法表 v{cur_v['version']}({opens})候选池:" + " · ".join(parts))
    now = now_cn()
    if now.date() != trade_date:
        now = datetime.combine(trade_date, time(15, 0), tzinfo=_CN_TZ)
    for c in _safe(conn, lambda: _dc.active(conn, trade_date, now), []):
        lines.append(
            f"登记条件 #{c['condition_id']} {c['target']['key']} {c.get('text')} 有效到 {c.get('valid_until')} · "
            f"你说「{str(c.get('words') or '')[:40]}」"
        )
    for h in _safe(conn, lambda: _yh.active_targets(conn, trade_date), []):
        lines.append(
            f"用户 {h['at']} 点了 {h['target']['key']}:(略)"
        )
    for x in _safe(conn, lambda: _cd.of_day(conn, trade_date), []):
        if x.get("disposal") not in ("pool", "watch"):
            continue
        tgt = (x.get("target") or {}).get("key") or "、".join(x.get("codes") or [])
        money = (x.get("confirmed_by_money") or {}).get("verdict")
        lines.append(
            f"隔夜事实 {x['fact_ref']} → {x['disposal']}{(' ' + BOOK_CN.get(str(x.get('book')), '') + '账') if x.get('book') else ''} "
            f"{tgt}({x['level']} · {x['polarity']}{' · 资金 ' + str(money) if money else ''})"
        )
    lines.append(
        f"主动出手 {point}:三本账各答一只此刻最值得买的(没有就写缺哪条读数)· 买用哪一档 · 不买的写成条件"
    )
    return lines


def unanswered(conn: Any, trade_date: date, session: str, as_of: datetime) -> list[str]:
    """这一场到了点(时点 ≤ as_of)还没答的时点 `['10:00', …]`(给事件流 · 包 B2)."""
    a = as_of if as_of.tzinfo else as_of.replace(tzinfo=_CN_TZ)
    hm = a.astimezone(_CN_TZ).strftime("%H:%M") if a.date() == trade_date else "23:59"
    due = [p for p in INITIATIVE_POINTS if POINT_SESSION[p] == session and p <= hm]
    if not due:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT point FROM desk_initiative_answers WHERE trade_date = %s AND session = %s",
            (trade_date, session),
        )
        done = {str(r["point"]) for r in cur.fetchall()}
    return [p for p in due if p not in done]


__all__ = [
    "ACTS",
    "CONVICTIONS",
    "INITIATIVE_POINTS",
    "MISSING_READING_MIN_CHARS",
    "POINT_SESSION",
    "WHY_MIN_CHARS",
    "InitiativeError",
    "answer",
    "answers_of",
    "material",
    "unanswered",
    "validate_picks",
]
