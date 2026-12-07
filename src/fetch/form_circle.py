"""形态圈:谁有分钟级买点读数(全盘复盘 12-03 · 批 2 路 B · 行为表 B-1 · 设计稿第 3 层 5.1 · 0-LLM · 只读).

## 它治的病

形态读数只给「分钟线那一圈」算(最强 10 条线前 8 只 ∪ 持仓 ∪ 点名 ∪ 打法表候选池 · 12-01 起九成「判不了」· M090);顺势账关的日子
主线成员连形态读数都没有(状态给证据设了闸 · 禁区);前一天被砸的核心(逆向账的料)不在任何一圈里。

## 形态圈 = 下面几路的并(`circle_now`)

| 来源 | 取法 | 读不到 |
|---|---|---|
| 持仓 | `holdings` 还开着的多头 | — |
| 执行官点名 · 用户提示 | `desk_watch_names` 当天 · `user_hints` 当天(票 ⇒ 并票 · 对象 ⇒ 对象的龙头前排中军)| 那一路空 · 写 notes |
| 两张榜前 K 个对象 | 强度榜 · 容量榜(`line_facts.strength_board / capacity_board`)每张线 / 簇前 `CIRCLE_TOP_K_THEME` · 板块前 `CIRCLE_TOP_K_BOARD`;成员表里落在这些对象上、角色是龙头 / 前排 / 中军的票 · 当天还没有一拍 ⇒ 上一交易日收盘那一拍的两张榜 | 那一路空 |
| 三本账候选池 | 打法表当前版三本账候选池(`line_pulse.playbook_books`):直接点名的票 · 点名对象的龙头前排中军 | 那一路空 |
| 逆向候选 | 前一交易日跌幅进全市场后 `CONTRA_DROP_SHARE` ∧ 近 `CONTRA_LOOKBACK_TD` 个交易日在成员表里当过某对象龙头或前排 | 那一路空 |

**不按打法表档位取**(顺势账关的那张表照样进圈)· 形态圈 ⊂ 分钟报价圈(`merge_into_universe` 把不在报价圈的并进去)。

⚠️ 只决定「谁有分钟级买点读数」,不是闸、不叫醒、不下单(红线 8)。
"""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

#: 北京时区
CN_TZ = timezone(timedelta(hours=8))

# ══ 判据常量(判据五件 · 登记由主会话并入 `seed_constant_registry`)══

#: 两张榜每张取前几个线 / 簇对象(K1)· ③ 行为表 B-1「起步值各 8」· B 类
CIRCLE_TOP_K_THEME = 8
#: 两张榜每张取前几个板块对象(K2)· ③ 同上 · B 类
CIRCLE_TOP_K_BOARD = 8
#: 对象里进形态圈的角色(龙头 · 前排 · 中军 = 成交额前 2 · `member_facts.ROLES_CLOSED` 的值)· 闭集 · 不是阈值
CIRCLE_ROLES: frozenset[str] = frozenset({"leader", "front", "core"})
CONTRA_DROP_SHARE = 0.10
CONTRA_LOOKBACK_TD = 20
#: 逆向候选认的角色(闭集 · 行为表「龙头或前排」)
CONTRA_ROLES: frozenset[str] = frozenset({"leader", "front"})
#: 形态圈来源(摘要行 `circle.by_reason` 的键)
CIRCLE_REASONS: tuple[str, ...] = (
    "holding",
    "named",
    "user_hint",
    "board_top",
    "playbook",
    "contra",
)


def _bj(dt: datetime) -> datetime:
    """不带时区 = 北京墙钟."""
    return dt.replace(tzinfo=CN_TZ) if dt.tzinfo is None else dt.astimezone(CN_TZ)


def _rows(conn: Any, sql: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params or {}))
        return [dict(r) for r in cur.fetchall()]


#: 成员表截至此刻(或截至两张榜那一拍)的龙头 · 前排 · 中军(对象键对 原因词线 / 簇 / 板块 三处)
_SQL_OBJ_MEMBERS = """
SELECT code, line_key, cluster_key, board_keys, role FROM line_member_tick
 WHERE trade_date = %(d)s AND role = ANY(%(roles)s)
   AND tick_ts = (SELECT max(tick_ts) FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts <= %(t)s)
"""
#: 成员表此刻最新一拍(形态圈缓存按它换代 · 两张榜跟着线表 5 分钟一拍)
_SQL_MEMBER_TICK = (
    "SELECT max(tick_ts) AS t FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts <= %(t)s"
)
#: 逆向候选:前一交易日涨跌(收盘 ÷ 复权折算的前收 − 1)进全市场后 `CONTRA_DROP_SHARE` ∧ **当天收跌**(`r < 0` · 评审 events S1:
#:   普涨日后 10% 的分界是 +2.1% ⇒ 修前圈里是涨着的票)∧ 近 N 个交易日曾是某对象龙头或前排
_SQL_CONTRA = """
WITH p AS (
  SELECT c.code, c.close / NULLIF(pp.close * COALESCE(pp.adj_factor / NULLIF(c.adj_factor, 0), 1), 0) - 1 AS r
    FROM daily_quotes c JOIN daily_quotes pp ON pp.code = c.code AND pp.trade_date = %(p2)s
   WHERE c.trade_date = %(p1)s AND c.close > 0 AND pp.close > 0
), cut AS (SELECT percentile_cont(%(q)s) WITHIN GROUP (ORDER BY r) AS v, count(*) AS n FROM p),
lf AS (
  SELECT code, array_agg(DISTINCT line_key) AS objs FROM line_member_tick
   WHERE trade_date = ANY(%(days)s) AND role = ANY(%(roles)s) GROUP BY code
)
SELECT p.code, p.r, cut.v AS cut, cut.n AS n_market, lf.objs
  FROM p CROSS JOIN cut JOIN lf ON lf.code = p.code
 WHERE p.r IS NOT NULL AND p.r <= cut.v AND p.r < 0
"""
_SQL_HOLDING_CODES = (
    "SELECT code FROM holdings WHERE account_id = 'main' AND closed_at IS NULL "
    "AND COALESCE(quantity_shares, 0) > 0"
)
_SQL_NAMED = "SELECT code FROM desk_watch_names WHERE trade_date = %(d)s AND created_at <= %(t)s"

#: 形态圈缓存(两张榜 · 对象成员 · 打法表候选池跟着成员表那一拍换代;持仓 · 点名 · 提示每拍现读)· 逆向候选一天算一次
_CIRCLE_LOCK = threading.Lock()
_CIRCLE_CACHE: dict[str, Any] = {}
_CONTRA_CACHE: dict[str, Any] = {}


def reset_caches() -> None:
    """清空进程内缓存(形态圈 · 逆向候选)· 用例与跨日用."""
    with _CIRCLE_LOCK:
        _CIRCLE_CACHE.clear()
        _CONTRA_CACHE.clear()


def rank_board_of(row: Mapping[str, Any]) -> str:
    """两张榜一行属于哪一类(纯函数):行带 `rank_board`(路 A 新版)照用;否则按对象种类 —— 板块 ⇒ board · 原因词线 / 簇 ⇒ theme."""
    rb = str(row.get("rank_board") or "")
    if rb in ("theme", "board"):
        return rb
    return "board" if str(row.get("object_kind") or "") == "board" else "theme"


def top_objects(
    boards: Sequence[Mapping[str, Any]], *, k_theme: int, k_board: int
) -> list[dict[str, Any]]:
    """两张榜的结果 ⇒ 每张每类前 K 个对象(纯函数 · 有序去重 · 强度榜在前)· 只认没被拦的 `rows`(被拦的不占名额 · 不进圈)."""
    out: dict[str, dict[str, Any]] = {}
    for b in boards:
        got = {"theme": 0, "board": 0}
        for r in (b or {}).get("rows") or []:
            key = str(r.get("object_key") or "")
            if not key:
                continue
            rb = rank_board_of(r)
            cap = k_theme if rb == "theme" else k_board
            if got[rb] >= cap:
                continue
            got[rb] += 1
            out.setdefault(
                key,
                {
                    "key": key,
                    "kind": str(r.get("object_kind") or ""),
                    "rank_board": rb,
                    "board": str(b.get("board") or ""),
                },
            )
    return list(out.values())


def object_keys_of(row: Mapping[str, Any]) -> set[str]:
    """成员表一行认的对象键(原因词线 · 簇 · 板块)· 纯函数."""
    ks = {str(row.get("line_key") or ""), str(row.get("cluster_key") or "")}
    ks |= {str(x) for x in (row.get("board_keys") or []) if x}
    return {k for k in ks if k}


def members_in(rows: Iterable[Mapping[str, Any]], keys: Iterable[str]) -> dict[str, dict[str, Any]]:
    """成员表行里落在这些对象上、角色是龙头 / 前排 / 中军的票 ⇒ {码: {objects, role}}(纯函数)."""
    want = {str(k) for k in keys if k}
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        if str(r.get("role") or "") not in CIRCLE_ROLES:
            continue
        hit = sorted(object_keys_of(r) & want)
        if not hit:
            continue
        x = out.setdefault(str(r["code"]), {"objects": [], "role": r.get("role")})
        x["objects"] = sorted(set(x["objects"]) | set(hit))
    return out


def pool_members_in(pools: Mapping[str, Iterable[Mapping[str, Any]]]) -> dict[str, dict[str, Any]]:
    """打法表点名的簇的核心池(`{簇键: 核心池行}`)里角色是龙头 / 前排 / 中军的票 ⇒ {码: {objects, role}}(纯函数 · 评审 events S10).

    必答范围(`tactic_events.pool_scope`)把点名的簇的核心池算进来、角色取核心池角色;形态圈只认成员表那一拍的角色 ⇒ 核心池里是
    龙头 / 前排、成员表那一拍角色不在闭集(或不在成员表)的票,范围认它、却没人给它算分钟买点(静默)⇒ 形态圈同样并它。"""
    out: dict[str, dict[str, Any]] = {}
    for ck, rows in pools.items():
        for r in rows:
            role = str(r.get("role") or "")
            if role not in CIRCLE_ROLES or not r.get("code"):
                continue
            x = out.setdefault(str(r["code"]), {"objects": [], "role": role})
            x["objects"] = sorted(set(x["objects"]) | {str(ck)})
    return out


def assemble_circle(
    *,
    holdings: Iterable[str] = (),
    named: Iterable[str] = (),
    hint_codes: Iterable[str] = (),
    hint_members: Mapping[str, Mapping[str, Any]] | None = None,
    board_members: Mapping[str, Mapping[str, Any]] | None = None,
    playbook_codes: Iterable[str] = (),
    playbook_members: Mapping[str, Mapping[str, Any]] | None = None,
    contra: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """形态圈的几路来源 ⇒ {码: {reasons: [来源…], objects: [对象键…], role?, contra?}}(纯函数 · 行为表 B-1).

    来源:持仓 · 执行官点名 · 用户提示(票 ⇒ 并票 · 对象 ⇒ 对象的龙头前排中军)· 两张榜前 K 个对象的龙头前排中军 · 打法表三本账
    候选池(直接点名的票 · 点名对象的龙头前排中军)· 逆向候选。**不按打法表档位取**(顺势账关的那张表照样进圈)。"""
    out: dict[str, dict[str, Any]] = {}

    def _add(c: str, reason: str, info: Mapping[str, Any] | None = None) -> None:
        c = str(c or "").strip()
        if not c:
            return
        x = out.setdefault(c, {"reasons": [], "objects": []})
        if reason not in x["reasons"]:
            x["reasons"].append(reason)
        for o in (info or {}).get("objects") or []:
            if o not in x["objects"]:
                x["objects"].append(o)
        if (info or {}).get("role") and not x.get("role"):
            x["role"] = (info or {}).get("role")

    for c in holdings:
        _add(c, "holding")
    for c in named:
        _add(c, "named")
    for c in hint_codes:
        _add(c, "user_hint")
    for c, info in (hint_members or {}).items():
        _add(c, "user_hint", info)
    for c, info in (board_members or {}).items():
        _add(c, "board_top", info)
    for c in playbook_codes:
        _add(c, "playbook")
    for c, info in (playbook_members or {}).items():
        _add(c, "playbook", info)
    for c, info in (contra or {}).items():
        _add(c, "contra")
        if c in out:
            out[c]["contra"] = dict(info)
    return out


def board_objects_now(
    conn: Any, now: datetime, *, notes: list[str]
) -> tuple[list[dict[str, Any]], datetime | None, str]:
    """两张榜(强度 · 容量 · `line_facts.strength_board / capacity_board`)此刻前 K 个对象 ⇒ (对象, 榜那一拍, 口径).

    当天还没有一拍(开盘头几分钟 · 线表第一拍 09:33 才落库)⇒ 用上一交易日收盘那一拍的两张榜(口径 `prev_close`),
    让形态圈从 09:31 第一拍起就在报价圈里(承接的「上冲段」从开盘起看)。两张都读不到 ⇒ []。"""
    from src.fetch import line_facts as lf

    n = max(CIRCLE_TOP_K_THEME, CIRCLE_TOP_K_BOARD)

    def _two(as_of: datetime) -> list[dict[str, Any]]:
        got: list[dict[str, Any]] = []
        for name, fn in (("strength", lf.strength_board), ("capacity", lf.capacity_board)):
            try:
                with conn.transaction():
                    b = dict(fn(conn, as_of, n) or {})
            except Exception as e:  # noqa: BLE001 · 一张榜读不到 ⇒ 只少这一张(写 notes)
                notes.append(f"{name} 榜读不到({type(e).__name__}: {e!s:.60})")
                continue
            b["board"] = name
            got.append(b)
        return got

    t = _bj(now)
    boards = _two(t)
    basis = "now"
    tick = next((b.get("tick_ts") for b in boards if b.get("tick_ts")), None)
    if tick is None:
        prev = lf.prev_trading_day(conn, t.date())
        if prev is not None:
            boards = _two(datetime.combine(prev, time(15, 0), tzinfo=CN_TZ))
            tick = next((b.get("tick_ts") for b in boards if b.get("tick_ts")), None)
            basis = "prev_close"
    if tick is None:
        notes.append("两张榜此刻与上一交易日收盘都排不出(线表没有一拍)⇒ 两张榜这一路空")
        return [], None, "none"
    objs = top_objects(boards, k_theme=CIRCLE_TOP_K_THEME, k_board=CIRCLE_TOP_K_BOARD)
    return objs, _bj(tick) if isinstance(tick, datetime) else None, basis


def contra_candidates(conn: Any, d: date, *, notes: list[str]) -> dict[str, dict[str, Any]]:
    """逆向候选(行为表 B-1 · 一天算一次 · 进程内缓存)⇒ {码: {prev_pct, cut_pct, prev_date, objects}}.

    前一交易日跌幅进全市场后 `CONTRA_DROP_SHARE`(收盘 ÷ 复权折算的前收 − 1 · 全市场横截面分位)∧ 近 `CONTRA_LOOKBACK_TD` 个交易日
    (截至前一交易日)在成员表里当过某对象的龙头或前排。交易日历 / 日线读不到 ⇒ {}(写 notes · 不当没有)。"""
    from src.fetch import line_facts as lf

    with _CIRCLE_LOCK:
        if _CONTRA_CACHE.get("d") == d:
            return dict(_CONTRA_CACHE.get("got") or {})
    p1 = lf.prev_trading_day(conn, d)
    p2 = lf.prev_trading_day(conn, p1) if p1 is not None else None
    if p1 is None or p2 is None:
        notes.append(f"{d} 的前两个交易日读不到 ⇒ 逆向候选这一路空")
        return {}
    days = [p1, *lf.recent_trading_days(conn, p1, CONTRA_LOOKBACK_TD - 1)]
    rows = _rows(
        conn,
        _SQL_CONTRA,
        {
            "p1": p1,
            "p2": p2,
            "q": CONTRA_DROP_SHARE,
            "days": days,
            "roles": sorted(CONTRA_ROLES),
        },
    )
    got = {
        str(r["code"]): {
            "prev_pct": round(float(r["r"]) * 100, 2),
            "cut_pct": round(float(r["cut"]) * 100, 2) if r.get("cut") is not None else None,
            "prev_date": str(p1),
            "objects": sorted(str(x) for x in (r.get("objs") or []) if x),
            "n_market": r.get("n_market"),
        }
        for r in rows
        if r.get("r") is not None
    }
    with _CIRCLE_LOCK:
        _CONTRA_CACHE.clear()
        _CONTRA_CACHE.update({"d": d, "got": got})
    return dict(got)


def _hint_parts(conn: Any, d: date, notes: list[str]) -> tuple[list[str], list[str]]:
    """今天的用户提示 ⇒ (点名的票, 点名的对象键)· 读不到 ⇒ 两个空(写 notes)."""
    try:
        from src.db.user_hints import active_targets

        with conn.transaction():
            hs = active_targets(conn, d)
    except Exception as e:  # noqa: BLE001 · 提示表读不到 ⇒ 这一路空
        notes.append(f"用户提示读不到({type(e).__name__}: {e!s:.60})")
        return [], []
    codes = [str(h["target"]["key"]) for h in hs if (h.get("target") or {}).get("kind") == "stock"]
    keys = [
        str(h["target"]["key"])
        for h in hs
        if (h.get("target") or {}).get("kind") in ("line", "cluster", "board")
    ]
    return codes, keys


def _member_rows(conn: Any, d: date, t: datetime) -> list[dict[str, Any]]:
    return _rows(conn, _SQL_OBJ_MEMBERS, {"d": d, "t": t, "roles": sorted(CIRCLE_ROLES)})


# rule:desk.pass_must_record
# rule:desk.capability_boundary
# rule:face.form_circle
def circle_now(conn: Any, now: datetime) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """此刻的形态圈 ⇒ ({码: {reasons, objects, role?, contra?}}, 摘要 {n, by_reason, boards_basis, boards_tick, member_tick, notes}).

    两张榜 · 对象成员 · 打法表候选池按成员表那一拍换代缓存(同一拍不重算);持仓 · 点名 · 用户提示每拍现读;逆向候选一天一次。
    任何一路读不到 ⇒ 那一路空并写 notes(不拖垮其余几路)。"""
    from src.fetch.line_pulse import playbook_books

    t = _bj(now)
    d = t.date()
    notes: list[str] = []
    mt_rows = _rows(conn, _SQL_MEMBER_TICK, {"d": d, "t": t})
    mtick = (mt_rows[0] if mt_rows else {}).get("t")
    key = (d, mtick)
    with _CIRCLE_LOCK:
        cached = dict(_CIRCLE_CACHE) if _CIRCLE_CACHE.get("key") == key else {}
    if not cached:
        objs, btick, basis = board_objects_now(conn, t, notes=notes)
        # 两张榜那一拍的成员(当天 ⇒ 此刻成员表;上一交易日收盘榜 ⇒ 那天收盘那一拍的成员表)
        rows_now: list[dict[str, Any]] = []
        try:
            with conn.transaction():
                rows_now = _member_rows(conn, d, t)
                if basis == "prev_close" and btick is not None:
                    rows_board = _member_rows(conn, btick.date(), btick)
                else:
                    rows_board = rows_now
        except Exception as e:  # noqa: BLE001 · 成员表读不到 ⇒ 两张榜与对象成员这一路空
            notes.append(f"成员表读不到({type(e).__name__}: {e!s:.60})")
            rows_board = []
        board_members = members_in(rows_board, [o["key"] for o in objs])
        books = playbook_books(conn, d, notes)
        pb_codes = sorted(str(c) for c in (books.get("codes") or {}))
        pb_members = members_in(rows_now, [str(k) for k in (books.get("keys") or {})])
        # 评审 events S10:点名的簇的核心池(必答范围按核心池角色认)一并进圈 ⇒ 范围 ∩ 龙头前排 ⊆ 形态圈
        from src.db import theme_cluster as tc

        pools: dict[str, list[dict[str, Any]]] = {}
        for ck in sorted(
            str(k) for k in (books.get("keys") or {}) if str(k).startswith("cluster:")
        ):
            try:
                with conn.transaction():
                    pools[ck] = list(tc.pool_of(conn, ck, t))
            except Exception as e:  # noqa: BLE001 · 核心池读不到 ⇒ 这个簇这一段空(写 notes)
                notes.append(f"{ck} 核心池读不到({type(e).__name__}: {e!s:.60})")
        for c, info in pool_members_in(pools).items():
            x = pb_members.setdefault(c, {"objects": [], "role": info["role"]})
            x["objects"] = sorted(set(x["objects"]) | set(info["objects"]))
        cached = {
            "key": key,
            "objects": objs,
            "boards_basis": basis,
            "boards_tick": btick,
            "board_members": board_members,
            "pb_codes": pb_codes,
            "pb_members": pb_members,
            "rows_now": rows_now,
            "books": books,
            "notes": list(notes),
        }
        with _CIRCLE_LOCK:
            _CIRCLE_CACHE.clear()
            _CIRCLE_CACHE.update(cached)
    holdings = [str(r["code"]) for r in _rows(conn, _SQL_HOLDING_CODES)]
    named: list[str] = []
    try:
        with conn.transaction():
            named = [str(r["code"]) for r in _rows(conn, _SQL_NAMED, {"d": d, "t": t})]
    except Exception as e:  # noqa: BLE001 · 点名表读不到 ⇒ 这一路空
        notes.append(f"点名表读不到({type(e).__name__}: {e!s:.60})")
    h_codes, h_keys = _hint_parts(conn, d, notes)
    h_members = members_in(cached.get("rows_now") or [], h_keys)
    try:
        with conn.transaction():
            contra = contra_candidates(conn, d, notes=notes)
    except Exception as e:  # noqa: BLE001 · 日线 / 成员表历史读不到 ⇒ 逆向候选这一路空
        notes.append(f"逆向候选读不到({type(e).__name__}: {e!s:.60})")
        contra = {}
    circle = assemble_circle(
        holdings=holdings,
        named=named,
        hint_codes=h_codes,
        hint_members=h_members,
        board_members=cached.get("board_members"),
        playbook_codes=cached.get("pb_codes") or [],
        playbook_members=cached.get("pb_members"),
        contra=contra,
    )
    by_reason = {r: sum(1 for v in circle.values() if r in v["reasons"]) for r in CIRCLE_REASONS}
    meta = {
        "n": len(circle),
        "by_reason": by_reason,
        "objects": [o["key"] for o in cached.get("objects") or []],
        "boards_basis": cached.get("boards_basis"),
        "boards_tick": cached.get("boards_tick"),
        "member_tick": mtick,
        "notes": [*(cached.get("notes") or []), *notes],
    }
    return circle, meta


def merge_into_universe(
    uni: dict[str, dict[str, Any]], circle: Mapping[str, Mapping[str, Any]]
) -> list[str]:
    """形态圈 ⊂ 分钟报价圈(行为表 B-1):不在报价圈的形态圈票并进去(`surface='form_circle'`)⇒ 返并进去的码(就地更新 `uni`)."""
    added: list[str] = []
    for c in sorted(circle):
        if c not in uni:
            uni[c] = {"holding": False, "name": None, "surface": "form_circle"}
            added.append(c)
        uni[c]["form_circle"] = True
    return added


__all__ = [
    "CIRCLE_REASONS",
    "CIRCLE_ROLES",
    "CIRCLE_TOP_K_BOARD",
    "CIRCLE_TOP_K_THEME",
    "CONTRA_DROP_SHARE",
    "CONTRA_LOOKBACK_TD",
    "CONTRA_ROLES",
    "assemble_circle",
    "board_objects_now",
    "circle_now",
    "contra_candidates",
    "members_in",
    "merge_into_universe",
    "object_keys_of",
    "pool_members_in",
    "rank_board_of",
    "reset_caches",
    "top_objects",
]
