"""主动出手时点的叫醒(包 B2 第二段 · 派工单 B2-4 · 规则 `desk.initiative_points` · 0-LLM · 只读 + 落事件行)

到点(钟点表 = 包 D `desk_initiative.INITIATIVE_POINTS` 唯一真相 · 09:35 = 开盘提名)由 `desk_jobs.desk_wake_points`
(每分钟 :02)落一条 `initiative_point` 事件行(`task_id='desk_wake'` · 必答 · 事件流印 `WAKE initiative_point HH:MM · 必答`):

- 正文 = 两张榜前列(`line_facts.strength_board` / `capacity_board` · 没被拦的;被拦的另列)+ 包 D 的材料
  (`desk_initiative.material` · 三本账候选池现状 · 还没成立的登记条件 · 用户的提示 · 哨兵落进候选池 / 盯盘的对象)·
  09:35 另带控线候选(包 E1 `reg_line.wake_candidates(conn, d, 'open')` · 腾空间日)。
- 与定时一页同一刻(10:00 · 14:30)⇒ 这一条另指向同一刻那一页(`digest#<行号>` · 强弱事件 · 跷跷板 · 宽基一句在那一页)·
  事件流把这一条、那一页与同一刻的钟点行同一批印(同一时刻只叫一次 · 内容并在一起 · 必答的只有这一条)。
- 答法 = `desk_act(op='initiative_answer', point='HH:MM', picks=…)`(包 D);到点 10 分钟没答 ⇒ 机器记未解释
  (`line_pulse.answered_at` 读包 D 的 `desk_initiative.unanswered` · 与现行必答同一套)。
同一天同一时点只落一次(重启不重发 · 事务级咨询锁 + 已落核对);错过宽限(与定时一页同一个 `DIGEST_LATE_MIN`)不补。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import injected_clock

logger = get_logger("fetch")

EVENT = "initiative_point"
#: 写方 task(与恐慌格同一个定点叫醒 task · `line_pulse.MUST_ANSWER_TASKS` 里有它)
TASK_ID = "desk_wake"
#: 开盘提名那一个时点(作战台规格 A.3 · 包 E1 腾空间日的控线候选进这一次的材料)
OPEN_NOMINATION_POINT = "09:35"
#: 同一天的两个写方(本模块 · 定时一页)落行用的咨询锁之外,本模块自己一把(同一时点不重复落)
INITIATIVE_LOCK_KEY = 4_820_511_304
_BJ = ZoneInfo("Asia/Shanghai")


def _bj(v: Any) -> datetime | None:
    if not isinstance(v, datetime):
        return None
    return v.replace(tzinfo=_BJ) if v.tzinfo is None else v.astimezone(_BJ)


def points() -> tuple[str, ...]:
    """主动出手时点(包 D 那一份 · 唯一真相)."""
    from src.db.desk_initiative import INITIATIVE_POINTS

    return tuple(INITIATIVE_POINTS)


def due_points(now: datetime, done: Sequence[str]) -> list[str]:
    """此刻到点、还没落过、没过宽限的时点(纯函数 · 宽限与定时一页同一个 `digest_page.DIGEST_LATE_MIN`)."""
    from src.fetch.digest_page import DIGEST_LATE_MIN

    n = _bj(now) or now
    out: list[str] = []
    for p in points():
        if p in done:
            continue
        h, m = (int(x) for x in p.split(":"))
        t = n.replace(hour=h, minute=m, second=0, microsecond=0)
        if t <= n <= t + timedelta(minutes=DIGEST_LATE_MIN):
            out.append(p)
    return out


def _try(conn: Any, missing: list[str], label: str, fn: Callable[[], Any]) -> Any:
    try:
        with conn.transaction():
            return fn()
    except Exception as e:  # noqa: BLE001 · 一段读不到只少这一段(写进 missing · 不当没有)
        missing.append(f"{label}读不到({type(e).__name__}: {e!s:.80})")
        return None


def _page_id(conn: Any, d: date, point: str) -> int | None:
    from src.fetch.digest_page import TASK_ID as PAGE_TASK

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id FROM intraday_analysis WHERE date = %s AND task_id = %s AND category = 'summary' "
            "AND data_layer->>'point' = %s ORDER BY id LIMIT 1",
            (d, PAGE_TASK, point),
        )
        r = cur.fetchone()
    return int(r["id"]) if r else None


def _candidate_text(rows: Sequence[Mapping[str, Any]] | None) -> str:
    if rows is None:
        return "控线候选读不到"
    if not rows:
        return "控线候选(腾空间日)没有"
    bits = [
        f"{r.get('code')}{r.get('name') or ''}({r.get('line') or r.get('lines') or '?'})"
        for r in rows
    ]
    return "控线候选(腾空间日 · 包 E1)" + " · ".join(bits)


# rule:rank.two_boards
# rule:desk.initiative_points
def build(conn: Any, d: date, point: str, now: datetime) -> dict[str, Any]:
    """这一时点的材料(只读 · 截至 `now` 已提交的行)⇒ `{point, session, as_of, boards?, page_id?, material, candidates?, missing}`."""
    from src.db.desk_initiative import POINT_SESSION, material
    from src.fetch.digest_page import DIGEST_POINTS

    n = _bj(now) or now
    missing: list[str] = []
    out: dict[str, Any] = {
        "point": point,
        "session": POINT_SESSION.get(point),
        "as_of": n.isoformat(timespec="seconds"),
        "open_nomination": point == OPEN_NOMINATION_POINT,
    }
    page = _try(conn, missing, "同一刻的定时一页", lambda: _page_id(conn, d, point))
    if point in DIGEST_POINTS and page:
        out["page_id"] = page
    from src.fetch.line_facts import BOARD_TOP_N, capacity_board, strength_board

    def _one(fn: Callable[..., dict[str, Any]]) -> Callable[[], dict[str, Any]]:
        return lambda: fn(conn, n, BOARD_TOP_N)

    out["boards"] = {
        "strength": _try(conn, missing, "强度榜", _one(strength_board)),
        "capacity": _try(conn, missing, "容量榜", _one(capacity_board)),
    }
    out["material"] = _try(conn, missing, "主动出手材料", lambda: material(conn, d, point))
    if point == OPEN_NOMINATION_POINT:
        from src.fetch.reg_line import wake_candidates

        out["candidates"] = _try(
            conn, missing, "控线候选", lambda: list(wake_candidates(conn, d, "open"))
        )
    out["missing"] = missing
    return out


def render(b: Mapping[str, Any]) -> str:
    """一个时点 ⇒ 事件行那一句(纯渲染 · 缺的段写缺与原因)."""
    from src.fetch.digest_page import _board_text

    point = str(b.get("point") or "?")
    head = f"主动出手 {point}" + ("(开盘提名)" if b.get("open_nomination") else "")
    parts: list[str] = []
    boards = dict(b.get("boards") or {})
    parts.append(_board_text("强度榜", boards.get("strength"), "strength"))
    parts.append(_board_text("容量榜", boards.get("capacity"), "capacity"))
    if b.get("page_id"):
        parts.append(f"强弱事件 · 跷跷板 · 宽基 → 同一刻定时一页 digest#{b['page_id']}")
    mat = b.get("material")
    parts += [str(x) for x in mat] if mat else ["材料读不到"]
    if "candidates" in b:
        parts.append(_candidate_text(b.get("candidates")))
    if b.get("missing"):
        parts.append("缺:" + " ‖ ".join(str(x) for x in b["missing"]))
    return f"{head}:" + " ‖ ".join(parts)


_SQL_HAVE = (
    "SELECT id FROM intraday_analysis WHERE date = %s AND task_id = %s AND category = 'anomaly' "
    "AND analysis_layer->>'event_type' = %s AND data_layer->>'point' = %s LIMIT 1"
)


def write_point(conn: Any, d: date, b: Mapping[str, Any], now: datetime) -> int | None:
    """落一条 `initiative_point` 事件行(同一天同一时点已有 ⇒ 不写 · 返 None)· 调用方提交."""
    from src.fetch.line_pulse import ANSWER_MUST, answer_of

    point = str(b["point"])
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (INITIATIVE_LOCK_KEY,))
    if conn.execute(_SQL_HAVE, (d, TASK_ID, EVENT, point)).fetchone():
        return None
    ans = answer_of(EVENT)
    n = _bj(now) or now
    obj = {
        "kind": "initiative",
        "key": f"init#{d:%Y%m%d}:{point}",
        "name": "开盘提名" if b.get("open_nomination") else f"主动出手 {point}",
        "point": point,
        "session": b.get("session"),
    }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer, "
            "analysis_layer, meta_layer, confidence, data_freshness, source_type, created_at, written_at) VALUES "
            "(%s, %s, 'anomaly', 'global', NULL, '[]'::jsonb, %s, %s, %s, NULL, 'L1', 'local_fetch', %s, "
            "COALESCE(%s::timestamptz, clock_timestamp())) RETURNING id",
            (
                d,
                TASK_ID,
                json.dumps(
                    {**dict(b), "at": n.isoformat(timespec="seconds")},
                    ensure_ascii=False,
                    default=str,
                ),
                json.dumps(
                    {
                        "event_type": EVENT,
                        "state": EVENT,
                        "label": "主动出手时点",
                        "name": obj["name"],
                        "codes": [],
                        "summary": render(b),
                        "wake": {
                            "event": EVENT,
                            "object": obj,
                            "must_answer": ans == ANSWER_MUST,
                            "answer": ans,
                            "scope": [],
                            "rearm": "一天每个时点一次",
                            "answer_with": "desk_act(op='initiative_answer', point=…, picks=三本账各一条)",
                        },
                        "semantics": "定点叫醒 · 只带读数与材料 · 不是指令 · 买不买归执行官(DEC-338)",
                    },
                    ensure_ascii=False,
                ),
                json.dumps({"dec": "DEC-341 · 包 B2 第二段(派工单 B2-4)"}),
                n.replace(tzinfo=None),
                injected_clock(n),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
            ),
        )
        return int((cur.fetchone() or {}).get("id") or 0)


def points_of(conn: Any, d: date) -> list[dict[str, Any]]:
    """当天落过的主动出手时点事件行(读函数 · 给展示面 / 记分侧)⇒ `[{row_id, point, created_at, summary}]`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, data_layer->>'point' AS point, created_at, analysis_layer->>'summary' AS summary "
            "FROM intraday_analysis WHERE date = %s AND task_id = %s AND category = 'anomaly' "
            "AND analysis_layer->>'event_type' = %s ORDER BY id",
            (d, TASK_ID, EVENT),
        )
        return [
            {
                "row_id": int(r["id"]),
                "point": r["point"],
                "created_at": r["created_at"],
                "summary": r["summary"],
            }
            for r in cur.fetchall()
        ]


# rule:desk.initiative_points
def emit_due(conn: Any, d: date, now: datetime) -> list[str]:
    """到点的时点逐个建好并落库(作业层 · 调用方提交)· 返本次落的时点."""
    done = [str(p["point"]) for p in points_of(conn, d)]
    out: list[str] = []
    for p in due_points(now, done):
        b = build(conn, d, p, now)
        with conn.transaction():
            rid = write_point(conn, d, b, now)
        if rid:
            out.append(p)
            logger.info(f"initiative_wake · {p} · 缺 {len(b.get('missing') or [])} 段 · #{rid}")
    return out


__all__ = [
    "EVENT",
    "OPEN_NOMINATION_POINT",
    "TASK_ID",
    "build",
    "due_points",
    "emit_due",
    "points",
    "points_of",
    "render",
    "write_point",
]
