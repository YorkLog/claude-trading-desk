"""板块成为一等对象(派工单 B1 组 B6 · 0-LLM · 规则 `board.first_class_object` · 台账 #1352)

S0 板块强度榜(`intraday_s0` · 行业榜 ∪ 概念榜)前 `BOARD_CARD_TOP_N` 名每拍建对象:键 `board:<板块名>`;
成员 = 成分里成交额与强度靠前的 `BOARD_MEMBER_N` 只;读数 = 上涨占比 · 成员涨幅中位 · 封板家数 · 对应行业 ETF 的强弱与放量
(落在线表 `line_tick_5min` 同一套行 · `object_kind='board'` · 状态过同一把尺 · 读数缺的类按缺位不当成立)。
上榜板块的成员并进盯盘面(`member_facts.surface_of` · `surface_reason='board'`)。
当天成立过的板块对象当天每拍都有行(掉出前 N 名照留 · 读数照写)。
11-26 实证:贵金属板块全天强而没有线 · XXXXXX 某股 10:22 涨 N 时「无归属线」。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

#: 每拍给板块强度榜前几名建对象(B 类起步值 · 行业 / 概念两榜合并后的前 8 =「榜上前几名」· 不是几百个板块都建)
BOARD_CARD_TOP_N = 8
#: 每个板块对象在成员表里展示几只「前排」(🔴 全盘复盘 12-03 · B2 ③:对象的成员 = 全部成分〔给状态与篮子用〕· 展示按 C1 强度取前 15)
BOARD_MEMBER_N = 15
#: 板块对象集 = 板块强度榜前 N ∪ 跨日强势前 M(行为表 B2 ③ · B 类起步值 N = 8 · M = 8)
CROSS_DAY_TOP_M = 8
#: 对象键前缀
BOARD_KEY_PREFIX = "board:"
#: S0 那一拍最多旧几分钟还算这一拍(连续竞价分钟 · 与线表快照新鲜度同值)
BOARD_FRESH_MIN = 12

_SQL_MEMBERS = "SELECT code FROM ths_concept_member WHERE concept_code = %s"
_SQL_ESTABLISHED = """
SELECT line_key, min(tick_ts) AS first_at, max(line_name) AS name FROM line_tick_5min
 WHERE trade_date = %(d)s AND object_kind = 'board' AND tick_ts < %(t)s
 GROUP BY line_key
"""
_SQL_CODE_OF_NAME = (
    "SELECT ts_code AS code FROM ths_concept_index WHERE name = %s ORDER BY ts_code LIMIT 1"
)


def board_key(name: str) -> str:
    """板块名 ⇒ 对象键 `board:<板块名>`(已带前缀原样)."""
    n = str(name or "").strip()
    return n if n.startswith(BOARD_KEY_PREFIX) else f"{BOARD_KEY_PREFIX}{n}"


def _all(conn: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def top_boards_at(
    conn: Any, trade_date: date, as_of: datetime, n: int = BOARD_CARD_TOP_N
) -> list[dict[str, Any]]:
    """S0 那一拍(≤ as_of 最近一拍 · 过期 ⇒ [])的板块强度榜前 n 名 ⇒ `[{key, name, code, rank, kind, up_share, med_pct, ts}]`.

    名次 = 概念榜与行业榜各自的名次取靠前的(与 `desk_floors.s0_tops` 同一个读法 · 并列按名字)。"""
    from src.db.desk_floors import s0_round_at, session_minutes

    ts, tops = s0_round_at(conn, trade_date, as_of)
    if ts is None or session_minutes(ts, as_of) > BOARD_FRESH_MIN:
        return []
    ranked = sorted(tops.items(), key=lambda x: (int(x[1]["rank"]), x[0]))[: max(0, int(n))]
    return [
        {
            "key": board_key(name),
            "name": name,
            "code": t.get("code"),
            "rank": int(t["rank"]),
            "kind": t.get("kind"),
            "up_share": t.get("up_share"),
            "med_pct": t.get("med_pct"),
            "ts": ts,
        }
        for name, t in ranked
    ]


def rank_members(
    codes: set[str], quotes: Mapping[str, Mapping[str, Any]], n: int = BOARD_MEMBER_N
) -> list[str]:
    """成分里成交额与强度靠前的 n 只(纯函数):成交额名次 + 涨幅名次之和最小的在前(两样都缺的不收 · 同分按码)."""
    rows = []
    for c in codes:
        q = quotes.get(c) or {}
        amt, pct = q.get("amount"), q.get("pct_change")
        if amt is None and pct is None:
            continue
        rows.append((c, float(amt or 0.0), float(pct) if pct is not None else -99.0))
    if not rows:
        return []
    by_amt = {c: i for i, (c, _a, _p) in enumerate(sorted(rows, key=lambda r: (-r[1], r[0])))}
    by_pct = {c: i for i, (c, _a, _p) in enumerate(sorted(rows, key=lambda r: (-r[2], r[0])))}
    order = sorted(rows, key=lambda r: (by_amt[r[0]] + by_pct[r[0]], r[0]))
    return [c for c, _a, _p in order[: max(0, int(n))]]


def board_members(
    conn: Any,
    board_code: str,
    quotes: Mapping[str, Mapping[str, Any]],
    n: int = BOARD_MEMBER_N,
) -> list[str]:
    """板块成分里成交额与强度靠前的 n 只(逐票快照 · 纯读)."""
    if not board_code:
        return []
    codes = {str(r["code"]) for r in _all(conn, _SQL_MEMBERS, (board_code,))}
    return rank_members(codes, quotes, n)


def all_constituents(conn: Any, board_code: str | None) -> set[str]:
    """板块的全部成分(B2 ③ · 状态与篮子用 · 成分表没有历史 ⇒ 当天的成分)."""
    if not board_code:
        return set()
    return {str(r["code"]) for r in _all(conn, _SQL_MEMBERS, (board_code,))}


def front_by_strength(
    codes: set[str], quotes: Mapping[str, Mapping[str, Any]], n: int = BOARD_MEMBER_N
) -> list[str]:
    """成员表展示的前排:按此刻涨幅(C1 当拍强度 · 相对板块中位同序)取前 n(纯函数 · 涨幅缺的不排 · 同值按码)."""
    got = [
        (c, float(q["pct_change"]))
        for c in codes
        if (q := quotes.get(c)) is not None and q.get("pct_change") is not None
    ]
    return [c for c, _p in sorted(got, key=lambda x: (-x[1], x[0]))[: max(0, int(n))]]


def _new_object(
    conn: Any, name: str, code: str | None, quotes: Mapping[str, Mapping[str, Any]], **kw: Any
) -> dict[str, Any]:
    mem = all_constituents(conn, code)
    return {
        "name": name,
        "code": code,
        "rank": None,
        "on_board_now": False,
        "up_share": None,
        "med_pct": None,
        "established_at": None,
        "cross_day": None,
        **kw,
        "members": mem,
        "front": front_by_strength(mem, quotes),
    }


def _code_of_board(conn: Any, name: str) -> str | None:
    """板块名 ⇒ 板块码(`ths_concept_index` · 读不到 ⇒ None)."""
    try:
        with conn.transaction():
            got = _all(conn, _SQL_CODE_OF_NAME, (name,))
    except Exception:  # noqa: BLE001 · 名字表读不到 ⇒ 这个对象只剩名字(成员空 · 行照留)
        return None
    return str(got[0]["code"]) if got else None


# rule:board.first_class_object
def board_objects(conn: Any, ctx: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """这一拍要建的板块对象 ⇒ {对象键: {name, code, members:set[str](全部成分), front:[前排 15], rank, on_board_now, up_share,
    med_pct, established_at, cross_day}}(线表构建同一份 ctx · 读数作业整拍事务里只读 · 不联网).

    对象集(🔴 全盘复盘 12-03 · B2 ③)= S0 板块强度榜前 `BOARD_CARD_TOP_N` ∪ 跨日强势前 `CROSS_DAY_TOP_M`(上一交易日那晚 ·
    `cross_day_strong`)∪ 打法表候选池 /用户提示点名的板块(D3)∪ 当天成立过的;成员 = 全部成分(给状态与篮子)·
    成员表只展示按强度的前排 `BOARD_MEMBER_N` 只。"""
    d: date = ctx["trade_date"]
    t: datetime = ctx["as_of"]
    quotes = (ctx.get("msnap") or {}).get("rows") or {}
    out: dict[str, dict[str, Any]] = {}
    for b in top_boards_at(conn, d, t):
        out[b["key"]] = _new_object(
            conn,
            b["name"],
            b["code"],
            quotes,
            rank=b["rank"],
            on_board_now=True,
            up_share=b["up_share"],
            med_pct=b["med_pct"],
        )
    prev = ctx.get("prev_day")
    if prev is not None:
        try:
            with conn.transaction():
                strong = cross_day_strong(conn, prev)[:CROSS_DAY_TOP_M]
        except Exception:  # noqa: BLE001 · 跨日强度读不到 ⇒ 这一拍只有强度榜前列的板块
            strong = []
        for x in strong:
            k = str(x["board_key"])
            if k in out:
                out[k]["cross_day"] = x
                continue
            out[k] = _new_object(conn, str(x["name"]), str(x["board_code"]), quotes, cross_day=x)
    # 🔴 全盘复盘 12-03 · D3:打法表候选池与用户提示点名的板块 ⇒ 也建对象(下一拍它的成员进成员表)
    named_boards = [k for k, kind in (ctx.get("candidate_objects") or []) if kind == "board"] + [
        str(h["object_key"]) for h in (ctx.get("hints") or []) if h.get("kind") == "board"
    ]
    for k in named_boards:
        if k in out:
            continue
        name = k.split(":", 1)[1]
        out[k] = _new_object(conn, name, _code_of_board(conn, name), quotes)
    for r in _all(conn, _SQL_ESTABLISHED, {"d": d, "t": t}):
        k = str(r["line_key"])
        if k in out:
            out[k]["established_at"] = r["first_at"]
            continue
        name = k.split(":", 1)[1]
        out[k] = _new_object(
            conn,
            str(r.get("name") or name),
            _code_of_board(conn, name),
            quotes,
            established_at=r["first_at"],
        )
    return out


def boards_of_code(conn: Any, code: str, trade_date: date, as_of: datetime) -> list[str]:
    """这只票所属、当天建过对象的板块 ⇒ `['board:<名>', …]`(读成员表那一拍的 `board_keys` · 没有 ⇒ [])."""
    got = _all(
        conn,
        "SELECT board_keys FROM line_member_tick WHERE trade_date = %s AND code = %s AND tick_ts <= %s "
        "ORDER BY tick_ts DESC LIMIT 1",
        (trade_date, str(code), as_of),
    )
    return sorted(str(x) for x in ((got[0].get("board_keys") if got else None) or []))


def cross_day_strong(conn: Any, d: date) -> list[dict[str, Any]]:
    """跨日强势板块(行为表 §0 桩 · B2 ④):5 日与 20 日成分等权涨幅都在全部板块的滚动上尾(起步值前 10%)的板块,按 20 日名次排
    ⇒ `[{board_key, board_code, name, rs5, rs20, over_share, rank}]`(读 `board_cross_day_daily` d 那一晚最新一版 · 没有 ⇒ [])."""
    got = _all(
        conn,
        """
        SELECT DISTINCT ON (board_code) board_code, board_name, rs5, rs20, over_share, rank20, strong
          FROM board_cross_day_daily WHERE trade_date = %(d)s
         ORDER BY board_code, computed_at DESC, id DESC
        """,
        {"d": d},
    )
    rows = [r for r in got if r.get("strong")]
    rows.sort(
        key=lambda r: (
            int(r["rank20"]) if r.get("rank20") is not None else 10**6,
            str(r["board_code"]),
        )
    )
    return [
        {
            "board_key": board_key(str(r["board_name"])),
            "board_code": str(r["board_code"]),
            "name": str(r["board_name"]),
            "rs5": float(r["rs5"]) if r.get("rs5") is not None else None,
            "rs20": float(r["rs20"]) if r.get("rs20") is not None else None,
            "over_share": float(r["over_share"]) if r.get("over_share") is not None else None,
            "rank": i,
        }
        for i, r in enumerate(rows, start=1)
    ]


def board_keys_by_code(objects: Mapping[str, Mapping[str, Any]]) -> dict[str, list[str]]:
    """板块对象 ⇒ {码: [它所在的板块对象键]}(纯函数 · 成员表 `board_keys` 用)."""
    out: dict[str, list[str]] = {}
    for k, o in objects.items():
        for c in o.get("members") or ():
            out.setdefault(str(c), []).append(k)
    return {c: sorted(v) for c, v in out.items()}


__all__ = [
    "BOARD_CARD_TOP_N",
    "BOARD_FRESH_MIN",
    "BOARD_KEY_PREFIX",
    "BOARD_MEMBER_N",
    "board_key",
    "CROSS_DAY_TOP_M",
    "all_constituents",
    "board_keys_by_code",
    "front_by_strength",
    "board_members",
    "board_objects",
    "boards_of_code",
    "cross_day_strong",
    "rank_members",
    "top_boards_at",
]
