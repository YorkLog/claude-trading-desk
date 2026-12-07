"""机会账名单扩成七类(派工单 E2 · E2-1 · 规则 `score.opportunity_ledger` · 台账 #1311 · #1282 · #1348 · DEC-341).

## 七类(`SOURCE_CLASSES` · 迁移 0351 的 CHECK 同一份)

| # | 键 | 名单 | 这一段 |
|---|---|---|---|
| ① | `core_pool` | 当天两张榜上的对象的核心池 | 当天最强的原因词线 × 线内前排(现行)∪ 两张榜(包 B1 `line_facts.strength_board` / `capacity_board` · 收盘那一拍前 5 ∪ 任一拍前 3 · 被拦的照收)上的簇 / 板块对象的成员(簇按 `theme_cluster.pool_of` 的核心池角色)· `opportunity_ledger._build_core` |
| ② | `bought` | **实际买入的票,无论在不在名单里** | `bought_rows`:指令账当天每只票第一笔买入侧成交 · 价 = 成交价 |
| ③ | `board_top` | 板块强度榜前列而当天没涨停的票 | `board_top_rows`:S0 板块强度榜前列 × 成分里当天最高没摸到涨停价的 · 价 = 进榜那一拍不在涨停价的最新价 |
| ④ | `contra` | 逆向候选(打法表逆向账候选池 · 恐慌日的宽基)| `contra_rows`:包 D `playbook.pool_objects(d)['contra']`(研判场写的「前一日被砸的核心」· 票 / 线 / 簇 / 板块展开成票)∪ 当天恐慌格成立时三只宽基(包 A `panic_grid_intraday.panic_grid_today`)· 时刻 = 第一次进表那一版之后第一拍 |
| ⑤ | `catalyst` | 隔夜催化指向的票(哨兵落对象表)| `catalyst_rows`:包 D `catalyst_disposals.of_day` 里 pool / watch / map 的处置(点到的票 ∪ 落到的对象展开)· 时刻 = 开盘第一拍 |
| ⑥ | `initiative` | 主动出手时点的提名与登记的条件 | `initiative_rows`:包 D `desk_initiative.answers_of`(带票的提名 · 时刻 = 答的那一刻)∪ `desk_conditions.of_day`(票 / 对象 · 时刻 = 登记那一刻 · 成立没成立记进 desk_ref)|
| ⑦ | `user_hint` | 用户的提示 | `user_rows`:包 D `user_hints.active_targets`(时刻 = 他点的那一刻)|

每类自己那一天建没建落 `opportunity_class_build_daily`(建了 / 建了 0 行 / 输入读不到没建 / 上游还没有)—— 读方据此分清「0 行」与「没建」,
不把没建印成 0。一只票可以从几类进 = 几行(主键含来源类)· 执行官那一栏对同一只票同一天是同一个答案(`opportunity_ledger.outcome_for`)。

## 「当天收盘封没封」(`sealed_close`)

前向收益表 `forward_returns_daily.c0_sealed`(20:35 才有)⇒ 日线收盘对当天涨停价(收盘行落了才有)⇒ 最后一拍快照的现价对涨停价
(14:50 之后那一拍才算收盘口径)⇒ 都没有 = NULL(判不出 · 不是没封)。15:10 那一版多半是快照口径,20:40 补算班按前两种重判。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 七类来源(迁移 0351 `ck_opp_ledger_source_class` 同一份 · 用例钉)
SOURCE_CLASSES: tuple[str, ...] = (
    "core_pool",
    "bought",
    "board_top",
    "contra",
    "catalyst",
    "initiative",
    "user_hint",
)
SOURCE_CLASS_ZH: dict[str, str] = {
    "core_pool": "① 最强对象的核心池",
    "bought": "② 实际买入",
    "board_top": "③ 板块强度前列没涨停",
    "contra": "④ 逆向候选",
    "catalyst": "⑤ 隔夜催化指向",
    "initiative": "⑥ 主动出手提名与登记条件",
    "user_hint": "⑦ 用户提示",
}
BUILD_STATUSES: tuple[str, ...] = ("built", "empty", "skipped", "not_built_yet")
#: 新增的两种时刻(迁移 0351 放宽 CHECK)
MOMENT_FILL = "fill"
MOMENT_LISTED = "listed"
#: S0 板块强度榜(与 `desk_floors.S0_TASK_ID` 同一个任务名 · 板块对象此刻强弱的唯一出处)
S0_TASK_ID = "s0_readings_5min"
#: 价在涨停价上的容差(元 · 价格两位小数)
LIMIT_EPS = 0.005
#: 快照「收盘口径」从哪一拍起算(14:50 之后那一拍 · 最后一拍通常是 14:55)
CLOSE_SNAPSHOT_FROM = time(14, 50)
#: 板块强度榜那一拍对应快照最多差几分钟(S0 一拍与全 A 快照同一拍 · 与机会账 `TICK_SLACK_MIN` 同量级)
SNAP_SLACK_MIN = 6


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _cn(x: datetime) -> datetime:
    from src.core.time_utils import _CN_TZ  # noqa: PLC2701

    return x.replace(tzinfo=_CN_TZ) if x.tzinfo is None else x.astimezone(_CN_TZ)


def _json(x: Any) -> dict[str, Any]:
    if isinstance(x, Mapping):
        return dict(x)
    if isinstance(x, str):
        import json

        try:
            v = json.loads(x)
        except (TypeError, ValueError):
            return {}
        return v if isinstance(v, dict) else {}
    return {}


# ── 当天收盘封没封 ────────────────────────────────────────────────────


def sealed_from_close(close: Any, up_limit: Any) -> bool | None:
    """收盘价对涨停价(纯函数):两个都有 ⇒ 收盘 ≥ 涨停价 − 容差;缺一个 ⇒ None."""
    c, u = _f(close), _f(up_limit)
    if c is None or u is None or u <= 0:
        return None
    return c >= u - LIMIT_EPS


# rule:score.opportunity_ledger
def sealed_close_map(
    cur: Any, d: date, codes: list[str], as_of: datetime
) -> dict[str, tuple[bool | None, str]]:
    """这些票当天收盘封没封 ⇒ {code: (True / False / None, 口径)} · 口径 ∈ forward_returns / daily / snapshot / none."""
    out: dict[str, tuple[bool | None, str]] = {}
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return out
    for r in _all(
        cur,
        "SELECT code, c0_sealed FROM forward_returns_daily WHERE trade_date = %s AND code = ANY(%s) "
        "AND c0_sealed IS NOT NULL AND built_at <= %s",
        (d, cs, as_of),
    ):
        out[str(r["code"])] = (bool(r["c0_sealed"]), "forward_returns")
    close_ready = as_of.date() > d or as_of.time() >= time(15, 30)
    rest = [c for c in cs if c not in out]
    if rest and close_ready:
        for r in _all(
            cur,
            "SELECT q.code, q.close, l.up_limit FROM daily_quotes q LEFT JOIN stk_limit_daily l "
            "ON l.code = q.code AND l.trade_date = q.trade_date WHERE q.trade_date = %s AND q.code = ANY(%s)",
            (d, rest),
        ):
            v = sealed_from_close(r.get("close"), r.get("up_limit"))
            if v is not None:
                out[str(r["code"])] = (v, "daily")
    rest = [c for c in cs if c not in out]
    if rest:
        for r in _all(
            cur,
            "SELECT DISTINCT ON (code) code, tick_ts, price, limit_up FROM market_snapshot_5min "
            "WHERE trade_date = %s AND code = ANY(%s) AND tick_ts <= %s AND price IS NOT NULL "
            "ORDER BY code, tick_ts DESC",
            (d, rest, as_of),
        ):
            ts = _cn(r["tick_ts"])
            if ts.time() < CLOSE_SNAPSHOT_FROM:
                continue  # 最后一拍还不是收盘口径 ⇒ 判不出
            v = sealed_from_close(r.get("price"), r.get("limit_up"))
            if v is not None:
                out[str(r["code"])] = (v, "snapshot")
    for c in cs:
        out.setdefault(c, (None, "none"))
    return out


# ── ② 实际买入的票 ────────────────────────────────────────────────────


def object_key_of_buy(row: Mapping[str, Any]) -> str:
    """一笔买入挂在哪个对象下(纯函数):五行第 ① 行的对象 ⇒ 指令账价迹里的归属线 ⇒ 快核那一刻的线 ⇒ `stock:<码>`."""
    br = _json(row.get("basis_readings"))
    pt = _json(row.get("price_trace"))
    qc = _json(row.get("quick_check"))
    for cand in (
        _json(br.get("line")).get("line_key"),
        _json(pt.get("line")).get("line_key"),
        _json(pt.get("line")).get("home_line_key"),
        _json(qc.get("facts")).get("object_key"),
        _json(qc.get("facts")).get("line_key"),
    ):
        if isinstance(cand, str) and cand.strip():
            return cand.strip()
    return f"stock:{row.get('code')}"


_SQL_BUYS = (
    "SELECT dd.decision_id::text AS decision_id, dd.code, dd.action, dd.initiative_kind, dd.playbook_ref, dd.fill_price, "
    "dd.filled_at, dd.created_at, dd.price_trace, dd.basis_readings, dd.quick_check, "
    "to_jsonb(dd) ->> 'book_effective' AS book_effective "
    "FROM desk_directives dd LEFT JOIN decisions dv ON dv.decision_id = dd.decision_id "
    "WHERE dd.trade_date = %s AND dd.action = ANY(%s) AND dd.created_at <= %s AND dv.voided_at IS NULL "
    "AND (dd.fill_status = 'filled' OR dv.actually_executed IS TRUE) AND (dd.filled_at IS NULL OR dd.filled_at <= %s) "
    "ORDER BY COALESCE(dd.filled_at, dd.created_at), dd.created_at"
)


def day_buys(cur: Any, d: date, as_of: datetime) -> list[dict[str, Any]]:
    """当天截至 as_of 的买入侧成交(与 `opportunity_ledger.desk_outcomes` 的 bought 同一个口径 · 按成交先后)."""
    from src.fetch.opportunity_ledger import BUY_ACTIONS

    return _all(cur, _SQL_BUYS, (d, list(BUY_ACTIONS), as_of, as_of))


def _role_at(cur: Any, d: date, code: str, at: datetime) -> str | None:
    rs = _all(
        cur,
        "SELECT role FROM line_member_tick WHERE trade_date = %s AND code = %s AND tick_ts <= %s "
        "ORDER BY tick_ts DESC LIMIT 1",
        (d, code, at),
    )
    return (str(rs[0].get("role") or "") or None) if rs else None


# rule:score.opportunity_ledger
def bought_rows(
    conn: Any, cur: Any, d: date, as_of: datetime, desk: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """② 实际买入的票:当天每只票第一笔买入侧成交一行(价 = 成交价 · 时刻 = 成交时刻)· 同一只票后几笔记进 desk_ref.fills.

    返 (行, 这一类的建表状态)。"""
    from src.fetch.opportunity_ledger import ENTRY_CLASSES, _returns, outcome_for

    buys = day_buys(cur, d, as_of)
    firsts: dict[str, dict[str, Any]] = {}
    more: dict[str, list[str]] = {}
    for b in buys:
        c = str(b["code"])
        if c in firsts:
            more.setdefault(c, []).append(str(b["decision_id"]))
            continue
        firsts[c] = b
    rows: list[dict[str, Any]] = []
    for c, b in firsts.items():
        key = object_key_of_buy(b)
        ts = _cn(b.get("filled_at") or b["created_at"])
        px = _f(b.get("fill_price")) or _f(_json(b.get("price_trace")).get("used"))
        vals, miss = _returns(conn, c, d, px, as_of)
        outcome, ref, ec = outcome_for(c, key, desk)
        if outcome != "bought":  # 成交口径与 desk_outcomes 同一份 SQL ⇒ 不该发生;发生了照实记那一笔
            ref = {"decision_id": b["decision_id"]}
            outcome = "bought"
        pt_ec = _json(b.get("price_trace")).get("entry_class")
        rows.append(
            {
                "trade_date": d,
                "line_key": key,
                "code": c,
                "moment": MOMENT_FILL,
                "source_class": "bought",
                "line_rank": None,
                "role": _role_at(cur, d, c, ts),
                "moment_ts": ts,
                "moment_price": px,
                **vals,
                "desk_outcome": outcome,
                "desk_ref": {
                    **ref,
                    "book_effective": b.get("book_effective"),
                    **({"fills": more[c]} if c in more else {}),
                },
                "entry_class": ec or (pt_ec if pt_ec in ENTRY_CLASSES else None),
                "buyable": True,
                "cell_missing": {"line_rank": "not_applicable", **miss},
            }
        )
    st = _status(rows, "当天没有买入侧成交")
    return rows, st


# ── ③ 板块强度榜前列而当天没涨停的 ────────────────────────────────────


def s0_rounds(
    cur: Any, d: date, as_of: datetime
) -> list[tuple[datetime, dict[str, dict[str, Any]]]]:
    """当天截至 as_of 的 S0 板块强度榜各拍 ⇒ [(那一拍, {板块名: {code, rank, kind, …}})](读法与 `desk_floors.s0_tops` 同一个)."""
    from src.db.desk_floors import s0_tops

    out: list[tuple[datetime, dict[str, dict[str, Any]]]] = []
    for r in _all(
        cur,
        "SELECT data_layer->>'ts' AS ts, analysis_layer->'sectors' AS sectors FROM intraday_analysis "
        "WHERE date = %s AND task_id = %s AND (data_layer->>'ts')::timestamptz <= %s "
        "ORDER BY (data_layer->>'ts')::timestamptz, id",
        (d, S0_TASK_ID, as_of),
    ):
        try:
            ts = _cn(datetime.fromisoformat(str(r.get("ts"))))
        except (TypeError, ValueError):
            continue
        out.append((ts, s0_tops(r.get("sectors"))))
    return out


def top_boards(
    rounds: list[tuple[datetime, dict[str, dict[str, Any]]]], *, close_n: int, ever_n: int
) -> list[dict[str, Any]]:
    """板块强度榜前列(纯函数 · 与「最强的线」同一个取法):最后一拍名次 ≤ close_n ∪ 任一拍名次 ≤ ever_n ·
    进名单那一拍 = 第一次名次 ≤ ever_n 的那一拍(只靠收盘名次进来的 = 最后一拍)⇒ [{name, code, kind, close_rank, listed_at, n_rounds_top}]."""
    if not rounds:
        return []
    last_ts, last = rounds[-1]
    picked: dict[str, dict[str, Any]] = {}
    for ts, tops in rounds:
        for name, t in tops.items():
            if int(t.get("rank") or 99) <= ever_n:
                p = picked.setdefault(
                    name,
                    {
                        "name": name,
                        "code": t.get("code"),
                        "kind": t.get("kind"),
                        "listed_at": ts,
                        "n_rounds_top": 0,
                    },
                )
                p["n_rounds_top"] += 1
    for name, t in last.items():
        if int(t.get("rank") or 99) <= close_n and name not in picked:
            picked[name] = {
                "name": name,
                "code": t.get("code"),
                "kind": t.get("kind"),
                "listed_at": last_ts,
                "n_rounds_top": 0,
            }
    out = []
    for name, p in picked.items():
        cr = last.get(name, {}).get("rank")
        p["close_rank"] = int(cr) if cr is not None and int(cr) <= close_n else None
        out.append(p)
    out.sort(
        key=lambda p: (p["close_rank"] is None, p["close_rank"] or 99, p["listed_at"], p["name"])
    )
    return out


def touched_limit(last_snap: Mapping[str, Any] | None) -> bool | None:
    """当天最高摸没摸到涨停价(纯函数 · 最后一拍快照的当日最高对涨停价)· 读不到 ⇒ None."""
    if not last_snap:
        return None
    hi, up = _f(last_snap.get("high")), _f(last_snap.get("limit_up"))
    if hi is None or up is None or up <= 0:
        return None
    return hi >= up - LIMIT_EPS


def pick_board_members(
    members: list[str],
    at_snap: Mapping[str, Mapping[str, Any]],
    last_snap: Mapping[str, Mapping[str, Any]],
    *,
    front_max: int,
) -> tuple[list[str], dict[str, str]]:
    """一块板里进名单的票(纯函数):当天最高没摸到涨停价(摸过 = 在原因词线里 · 归第 ① 类)· 按进榜那一拍成交额降序 ·
    至多 front_max 只 ⇒ (码, {码: 没进的原因})."""
    skipped: dict[str, str] = {}
    keep: list[str] = []
    for c in members:
        t = touched_limit(last_snap.get(c))
        if t is True:
            skipped[c] = "当天摸过涨停价(在原因词线里 · 归第 ① 类)"
            continue
        if last_snap.get(c) is None and at_snap.get(c) is None:
            skipped[c] = "当天快照里没有这只票"
            continue
        keep.append(c)
    keep.sort(key=lambda c: (-(_f((at_snap.get(c) or {}).get("amount")) or 0.0), c))
    for c in keep[front_max:]:
        skipped[c] = f"成交额排在第 {front_max} 名之后"
    return keep[:front_max], skipped


# rule:score.opportunity_ledger
def board_top_rows(
    conn: Any, cur: Any, d: date, as_of: datetime, desk: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """③ 板块强度榜前列而当天没涨停的票:每块板一组(对象键 `board:<板块名>`)· 价 = 进榜那一拍快照现价(在涨停价 ⇒ 买不到)."""
    from src.fetch.opportunity_ledger import (
        EVER_TOP_N,
        FRONT_MAX,
        TOP_N_CLOSE,
        _returns,
        outcome_for,
    )

    rounds = s0_rounds(cur, d, as_of)
    if not rounds:
        return [], {
            "status": "skipped",
            "n_rows": 0,
            "why": "当天 S0 板块强度榜一拍都没有(intraday_analysis s0_readings_5min)",
        }
    boards = top_boards(rounds, close_n=TOP_N_CLOSE, ever_n=EVER_TOP_N)
    rows: list[dict[str, Any]] = []
    notes: list[str] = []
    for b in boards:
        bcode = str(b.get("code") or "")
        mem = [
            str(r["code"])
            for r in _all(
                cur,
                "SELECT DISTINCT code FROM ths_concept_member WHERE concept_code = %s ORDER BY code",
                (bcode,),
            )
        ]
        if not mem:
            notes.append(f"{b['name']}({bcode or '无码'})成分读不到(ths_concept_member)")
            continue
        at = _cn(b["listed_at"])
        at_snap = {
            str(r["code"]): r
            for r in _all(
                cur,
                "SELECT DISTINCT ON (code) code, tick_ts, price, limit_up, amount FROM market_snapshot_5min "
                "WHERE trade_date = %s AND code = ANY(%s) AND tick_ts <= %s AND tick_ts >= %s ORDER BY code, tick_ts DESC",
                (d, mem, at + timedelta(minutes=1), at - timedelta(minutes=SNAP_SLACK_MIN)),
            )
        }
        last_snap = {
            str(r["code"]): r
            for r in _all(
                cur,
                "SELECT DISTINCT ON (code) code, tick_ts, price, high, limit_up, pct_change FROM market_snapshot_5min "
                "WHERE trade_date = %s AND code = ANY(%s) AND tick_ts <= %s ORDER BY code, tick_ts DESC",
                (d, mem, as_of),
            )
        }
        picked, _skip = pick_board_members(mem, at_snap, last_snap, front_max=FRONT_MAX)
        key = f"board:{b['name']}"
        for c in picked:
            s = at_snap.get(c) or {}
            px, up = _f(s.get("price")), _f(s.get("limit_up"))
            sealed_then = px is not None and up is not None and px >= up - LIMIT_EPS
            buyable = None if px is None else not sealed_then
            use_px = px if buyable else None
            vals, miss = _returns(conn, c, d, use_px, as_of)
            if px is None:
                miss["_why"] = {
                    **dict(miss.get("_why") or {}),
                    "moment_price": "进榜那一拍快照里没有这只票的价",
                }
            elif sealed_then:
                miss = {
                    **dict.fromkeys(
                        (
                            "ret_to_close",
                            "ret_to_o1",
                            "ret_to_c1",
                            "ret_to_c3",
                            "o1_buyable",
                            "moment_price",
                        ),
                        "not_applicable",
                    ),
                    "_why": {"moment_price": "进榜那一拍封在涨停价 ⇒ 买不到 · 不算收益"},
                }
            outcome, ref, _ec = outcome_for(c, key, desk)
            rows.append(
                {
                    "trade_date": d,
                    "line_key": key,
                    "code": c,
                    "moment": MOMENT_LISTED,
                    "source_class": "board_top",
                    "line_rank": b.get("close_rank"),
                    "role": None,
                    "moment_ts": _cn(s["tick_ts"]) if s.get("tick_ts") else at,
                    "moment_price": use_px,
                    **vals,
                    "desk_outcome": outcome,
                    "desk_ref": {
                        **ref,
                        "board_code": bcode,
                        "board_kind": b.get("kind"),
                        "listed_at": at.isoformat(),
                    },
                    "entry_class": None,
                    "buyable": buyable,
                    "cell_missing": {
                        **({"line_rank": "not_applicable"} if b.get("close_rank") is None else {}),
                        **miss,
                        "role": "not_applicable",
                    },
                }
            )
    st = _status(rows, "板块强度榜前列的板块里没有当天没涨停、快照里有价的成分")
    if notes:
        st["why"] = ((st.get("why") or "") + " · " if st.get("why") else "") + ";".join(notes)[:600]
    return rows, st


# ── ① 两张榜上的簇 / 板块对象(包 B1)──────────────────────────────────


def two_board_objects(
    conn: Any, ticks: list[datetime], *, close_n: int, ever_n: int
) -> tuple[list[tuple[str, str]], dict[str, int | None], dict[str, bool], list[str]]:
    """两张榜(强度榜 · 容量榜 · 包 B1 `line_facts.strength_board` / `capacity_board`)上的对象 ⇒
    ([(对象键, 对象类别)], {对象键: 收盘那一拍名次 | None}, {对象键: 被拦}, 读不到的说明)。
    取法与「最强的线」同一个:收盘前最后一拍前 close_n ∪ 任一拍前 ever_n;被拦的(派发确认 · 不占名额)照收并标出。"""
    from src.fetch.line_facts import capacity_board, strength_board

    objs: dict[str, str] = {}
    rank: dict[str, int | None] = {}
    blocked: dict[str, bool] = {}
    notes: list[str] = []
    if not ticks:
        return [], {}, {}, ["当天没有常规拍"]

    def take(board: Mapping[str, Any], *, ranked: bool) -> None:
        for i, r in enumerate(board.get("rows") or [], 1):
            k = str(r.get("object_key") or "")
            if not k:
                continue
            objs.setdefault(k, str(r.get("object_kind") or "reason"))
            if ranked:
                rank[k] = min(rank.get(k) or 99, i)
        for r in board.get("blocked") or []:
            k = str(r.get("object_key") or "")
            if k:
                objs.setdefault(k, str(r.get("object_kind") or "reason"))
                blocked[k] = True

    for i, t in enumerate(ticks):
        last = i == len(ticks) - 1
        for fn in (strength_board, capacity_board):
            try:
                with conn.transaction():
                    take(fn(conn, t, close_n if last else ever_n), ranked=last)
            except Exception as e:  # noqa: BLE001 · 一张榜一拍读不到不连累别的拍(如实记)
                if len(notes) < 5:
                    notes.append(f"{fn.__name__}@{t:%H:%M} {type(e).__name__}")
    return sorted(objs.items()), {k: rank.get(k) for k in objs}, blocked, notes


# ── ④ ~ ⑦ 的公共件:对象展开成票 · 那一刻买得到的价 ─────────────────────


def object_codes(
    conn: Any, cur: Any, d: date, as_of: datetime, kind: str, key: str, *, cap: int
) -> list[tuple[str, str | None]]:
    """一个对象(票 / 原因词线 / 簇 / 板块)⇒ 名单里的票 [(码, 角色)](至多 cap 只):
    票 = 它自己 · 原因词线 = 成员表里当天出现过龙头 / 前排 / 中军的 · 簇 = 核心池(`theme_cluster.pool_of`)· 板块 = 成员表 `board_keys` 点到的票。"""
    k = str(key or "").strip()
    kd = str(kind or "").strip()
    if kd == "stock" or (k.isdigit() and len(k) == 6):
        return [(k, None)] if k else []
    if kd == "cluster" or k.startswith("cluster:"):
        from src.db.theme_cluster import pool_of

        pool = pool_of(conn, k, as_of)
        return [(str(r["code"]), str(r.get("role") or "") or None) for r in pool][:cap]
    if kd == "board" or k.startswith("board:"):
        rows = _all(
            cur,
            "SELECT DISTINCT ON (code) code, role, seal_rank FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s "
            "AND %s = ANY(board_keys) ORDER BY code, tick_ts DESC",
            (d, as_of, k),
        )
    else:
        rows = _all(
            cur,
            "SELECT DISTINCT ON (code) code, role, seal_rank FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s "
            "AND line_key = %s AND role = ANY(%s) ORDER BY code, tick_ts DESC",
            (d, as_of, k, ["leader", "front", "core"]),
        )
    rows.sort(key=lambda r: (r.get("seal_rank") is None, r.get("seal_rank") or 0, str(r["code"])))
    return [(str(r["code"]), str(r.get("role") or "") or None) for r in rows][:cap]


def _snap_on_or_after(
    cur: Any, d: date, code: str, at: datetime, as_of: datetime
) -> dict[str, Any] | None:
    """这只票在 `at` 那一刻之后(含)第一拍常规快照(不晚于 as_of)· 没有 ⇒ None."""
    rs = _all(
        cur,
        "SELECT tick_ts, price, limit_up FROM market_snapshot_5min WHERE trade_date = %s AND code = %s AND tick_ts >= %s "
        "AND tick_ts <= %s AND price IS NOT NULL ORDER BY tick_ts LIMIT 1",
        (d, code, at - timedelta(minutes=SNAP_SLACK_MIN), as_of),
    )
    return rs[0] if rs else None


def listed_row(
    conn: Any,
    cur: Any,
    d: date,
    as_of: datetime,
    desk: Mapping[str, Any],
    *,
    code: str,
    key: str,
    source_class: str,
    at: datetime,
    role: str | None = None,
    ref: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """名单里一只票一行(时刻 listed):价 = `at` 那一刻之后第一拍快照现价 · 在涨停价 ⇒ 买不到(不算收益)."""
    from src.fetch.opportunity_ledger import _returns, outcome_for

    open_at = datetime.combine(d, time(9, 30), tzinfo=at.tzinfo)
    when = max(_cn(at), _cn(open_at))
    s = _snap_on_or_after(cur, d, code, when, as_of) or {}
    px, up = _f(s.get("price")), _f(s.get("limit_up"))
    sealed_then = px is not None and up is not None and px >= up - LIMIT_EPS
    buyable = None if px is None else not sealed_then
    vals, miss = _returns(conn, code, d, px if buyable else None, as_of)
    if px is None:
        miss["_why"] = {
            **dict(miss.get("_why") or {}),
            "moment_price": "进名单那一刻之后快照里没有这只票的价",
        }
    elif sealed_then:
        miss = {
            **dict.fromkeys(
                (
                    "ret_to_close",
                    "ret_to_o1",
                    "ret_to_c1",
                    "ret_to_c3",
                    "o1_buyable",
                    "moment_price",
                ),
                "not_applicable",
            ),
            "_why": {"moment_price": "进名单那一刻封在涨停价 ⇒ 买不到 · 不算收益"},
        }
    outcome, dref, ec = outcome_for(code, key, desk)
    return {
        "trade_date": d,
        "line_key": key,
        "code": code,
        "moment": MOMENT_LISTED,
        "source_class": source_class,
        "line_rank": None,
        "role": role,
        "moment_ts": _cn(s["tick_ts"]) if s.get("tick_ts") else when,
        "moment_price": px if buyable else None,
        **vals,
        "desk_outcome": outcome,
        "desk_ref": {**dref, **dict(ref or {}), "listed_at": _cn(at).isoformat()},
        "entry_class": ec,
        "buyable": buyable,
        "cell_missing": {"line_rank": "not_applicable", **miss},
    }


def _dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一类里(对象键 · 票)只留最早进名单那一行(主键含时刻 listed · 一类一行)."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for r in sorted(
        rows, key=lambda x: x["moment_ts"].timestamp() if x.get("moment_ts") else float("inf")
    ):
        out.setdefault((str(r["line_key"]), str(r["code"])), r)
    return list(out.values())


def _at_of(v: Any, d: date, default: datetime) -> datetime:
    """事实行 / 提示里的时刻(datetime · ISO 串 · 'HH:MM')⇒ 北京时刻 · 认不出 ⇒ default."""
    if isinstance(v, datetime):
        return _cn(v)
    s = str(v or "").strip()
    try:
        if len(s) == 5 and s[2] == ":":
            return _cn(datetime.combine(d, time(int(s[:2]), int(s[3:]))))
        return _cn(datetime.fromisoformat(s))
    except (TypeError, ValueError):
        return _cn(default)


def _key_of(kind: Any, key: Any) -> str:
    k, kd = str(key or "").strip(), str(kind or "").strip()
    if kd == "stock" or (k.isdigit() and len(k) == 6):
        return f"stock:{k}"
    if kd == "line" and not k.startswith(("reason:", "cluster:", "board:")):
        return f"reason:{k}"
    return k


# ── ④ 逆向候选 ───────────────────────────────────────────────────────


def _pool_versions(cur: Any, d: date) -> list[dict[str, Any]]:
    return _all(
        cur,
        "SELECT version, written_at, body FROM playbook_versions WHERE plan_date = %s ORDER BY version",
        (d,),
    )


def contra_rows(
    conn: Any, cur: Any, d: date, as_of: datetime, desk: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """④ 逆向候选:当天打法表逆向账候选池(每个对象取第一次进表那一版)∪ 恐慌格成立那一刻的三只宽基."""
    from src.fetch.opportunity_ledger import FRONT_MAX

    first_at: dict[tuple[str, str], tuple[datetime, Any]] = {}
    for v in _pool_versions(cur, d):
        wa = v.get("written_at")
        if wa is None or _cn(wa) > _cn(as_of):
            continue
        for it in ((v.get("body") or {}).get("pools") or {}).get("contra") or []:
            if not isinstance(it, Mapping):
                continue
            k = (str(it.get("kind") or ""), str(it.get("key") or ""))
            first_at.setdefault(k, (_cn(wa), it.get("why")))
    rows: list[dict[str, Any]] = []
    for (kind, key), (wa, why) in first_at.items():
        obj = _key_of(kind, key)
        for code, role in object_codes(conn, cur, d, as_of, kind, key, cap=FRONT_MAX):
            rows.append(
                listed_row(
                    conn,
                    cur,
                    d,
                    as_of,
                    desk,
                    code=code,
                    key=obj,
                    source_class="contra",
                    at=wa,
                    role=role,
                    ref={"from": "playbook.pools.contra", "why": why},
                )
            )
    try:
        from src.fetch.panic_grid_intraday import panic_grid_today

        with conn.transaction():
            ok, fact = panic_grid_today(conn, d, as_of)
        pg: dict[str, Any] = {**(fact or {}), "ok": bool(ok)}
    except Exception as e:  # noqa: BLE001 · 恐慌格事实行读不到 ⇒ 只少宽基那几行(写原因)
        pg = {"_err": type(e).__name__}
    if pg.get("ok") is True:
        from src.core.board_rules import BETA_REBOUND_ETFS

        at = _at_of(pg.get("at"), d, as_of)
        for code in sorted(BETA_REBOUND_ETFS):
            rows.append(
                listed_row(
                    conn,
                    cur,
                    d,
                    as_of,
                    desk,
                    code=code,
                    key="panic:panic_grid",
                    source_class="contra",
                    at=_cn(at),
                    ref={
                        "from": "panic_grid",
                        "ret_1000": pg.get("ret_1000"),
                        "iv_chg_z": pg.get("iv_chg_z"),
                    },
                )
            )
    rows = _dedupe(rows)
    st = _status(rows, "当天打法表逆向账候选池空 · 恐慌格没成立")
    if pg.get("_err"):
        st["why"] = ((st.get("why") or "") + f" · 恐慌格事实行读不到({pg['_err']})").strip(" ·")
    return rows, st


# ── ⑤ 隔夜催化指向的票 ─────────────────────────────────────────────────

#: 哪几种处置算「指向的票」(skip = 写明不做 ⇒ 不进名单)
CATALYST_DISPOSALS_IN: tuple[str, ...] = ("pool", "watch", "map")


def catalyst_rows(
    conn: Any, cur: Any, d: date, as_of: datetime, desk: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """⑤ 隔夜催化指向的票:哨兵落对象表 pool / watch / map 的处置 · 点到的票 ∪ 落到的对象展开 · 时刻 = 开盘第一拍(盘中补的按落表那一刻)."""
    from src.db.catalyst_disposals import of_day
    from src.fetch.opportunity_ledger import FRONT_MAX

    rows: list[dict[str, Any]] = []
    for it in of_day(conn, d):
        if it.get("disposal") not in CATALYST_DISPOSALS_IN:
            continue
        at = it.get("created_at") or as_of
        ref = {
            "from": "catalyst_disposals",
            "disposal_id": it.get("disposal_id"),
            "disposal": it.get("disposal"),
            "level": it.get("level"),
            "freshness": it.get("freshness"),
            "polarity": it.get("polarity"),
            "book": it.get("book"),
            "confirmed_by_money": (it.get("confirmed_by_money") or {}).get("verdict")
            if isinstance(it.get("confirmed_by_money"), Mapping)
            else None,
        }
        tgt = it.get("target") or {}
        codes: list[tuple[str, str | None]] = [(str(c), None) for c in it.get("codes") or []]
        key = _key_of(tgt.get("kind"), tgt.get("key")) if tgt else None
        if tgt:
            codes += object_codes(
                conn, cur, d, as_of, str(tgt.get("kind")), str(tgt.get("key")), cap=FRONT_MAX
            )
        for code, role in dict.fromkeys(codes):
            rows.append(
                listed_row(
                    conn,
                    cur,
                    d,
                    as_of,
                    desk,
                    code=code,
                    key=key or f"stock:{code}",
                    source_class="catalyst",
                    at=_cn(at),
                    role=role,
                    ref=ref,
                )
            )
    rows = _dedupe(rows)
    return rows, _status(rows, "当天哨兵没有落到票 / 对象的处置(pool · watch · map)")


# ── ⑥ 主动出手时点的提名与登记的条件 ─────────────────────────────────────


def initiative_rows(
    conn: Any, cur: Any, d: date, as_of: datetime, desk: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """⑥ 主动出手时点的提名(带票的那几条 · 时刻 = 答的那一刻)∪ 登记的条件(票 / 对象 · 时刻 = 登记那一刻)."""
    from src.db.desk_conditions import of_day as conditions_of_day
    from src.db.desk_initiative import answers_of
    from src.fetch.opportunity_ledger import FRONT_MAX

    rows: list[dict[str, Any]] = []
    for a in answers_of(conn, d):
        at = a.get("answered_at")
        if at is None or _cn(at) > _cn(as_of):
            continue
        for pk in a.get("picks") or []:
            if not isinstance(pk, Mapping) or not pk.get("code"):
                continue
            code = str(pk["code"])
            rows.append(
                listed_row(
                    conn,
                    cur,
                    d,
                    as_of,
                    desk,
                    code=code,
                    key=f"stock:{code}",
                    source_class="initiative",
                    at=_cn(at),
                    ref={
                        "from": "initiative",
                        "point": a.get("point"),
                        "book": pk.get("book"),
                        "act": pk.get("act"),
                        "conviction": pk.get("conviction"),
                        "answer_id": a.get("answer_id"),
                    },
                )
            )
    for c in conditions_of_day(conn, d):
        at = c.get("created_at")
        if at is None or _cn(at) > _cn(as_of):
            continue
        tgt = c.get("target") or {}
        key = _key_of(tgt.get("kind"), tgt.get("key"))
        ref = {
            "from": "condition",
            "condition_id": c.get("condition_id"),
            "text": c.get("text"),
            "status": c.get("status"),
            "met_at": c.get("met_at"),
            "source": c.get("source"),
        }
        for code, role in object_codes(
            conn, cur, d, as_of, str(tgt.get("kind")), str(tgt.get("key")), cap=FRONT_MAX
        ):
            rows.append(
                listed_row(
                    conn,
                    cur,
                    d,
                    as_of,
                    desk,
                    code=code,
                    key=key,
                    source_class="initiative",
                    at=_cn(at),
                    role=role,
                    ref=ref,
                )
            )
    rows = _dedupe(rows)
    return rows, _status(rows, "当天没有带票的提名 · 没有登记的条件")


# ── ⑦ 用户的提示 ───────────────────────────────────────────────────


def user_rows(
    conn: Any, cur: Any, d: date, as_of: datetime, desk: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """⑦ 用户的提示:他点的票 / 对象(展开成票)· 时刻 = 他点的那一刻."""
    from src.db.user_hints import active_targets
    from src.fetch.opportunity_ledger import FRONT_MAX

    rows: list[dict[str, Any]] = []
    for h in active_targets(conn, d):
        hm = str(h.get("at") or "")
        try:
            hh, mm = (int(x) for x in hm.split(":"))
            at = datetime.combine(d, time(hh, mm), tzinfo=_cn(as_of).tzinfo)
        except (TypeError, ValueError):
            at = _cn(h["recorded_at"]) if h.get("recorded_at") else as_of
        if at > _cn(as_of):
            continue
        tgt = h.get("target") or {}
        key = _key_of(tgt.get("kind"), tgt.get("key"))
        for code, role in object_codes(
            conn, cur, d, as_of, str(tgt.get("kind")), str(tgt.get("key")), cap=FRONT_MAX
        ):
            rows.append(
                listed_row(
                    conn,
                    cur,
                    d,
                    as_of,
                    desk,
                    code=code,
                    key=key,
                    source_class="user_hint",
                    at=at,
                    role=role,
                    ref={
                        "from": "user_hint",
                        "hint_id": h.get("hint_id"),
                        "words": str(h.get("words") or "")[:80],
                    },
                )
            )
    rows = _dedupe(rows)
    return rows, _status(rows, "当天用户没有提示")


# ── 建表状态 ──────────────────────────────────────────────────────────


def _status(rows: list[dict[str, Any]], empty_why: str) -> dict[str, Any]:
    if rows:
        return {"status": "built", "n_rows": len(rows), "why": None}
    return {"status": "empty", "n_rows": 0, "why": empty_why}


def write_status(cur: Any, d: date, status: Mapping[str, Mapping[str, Any]]) -> None:
    """一天各类的建表状态(整天重写 · 与机会账同一事务)."""
    for k, s in status.items():
        cur.execute(
            "INSERT INTO opportunity_class_build_daily (trade_date, source_class, status, n_rows, why, built_at) "
            "VALUES (%s, %s, %s, %s, %s, now()) ON CONFLICT (trade_date, source_class) DO UPDATE SET "
            "status = EXCLUDED.status, n_rows = EXCLUDED.n_rows, why = EXCLUDED.why, built_at = now()",
            (d, k, s["status"], int(s.get("n_rows") or 0), s.get("why")),
        )


def read_status(cur: Any, d: date) -> dict[str, dict[str, Any]]:
    """那一天各类建没建 ⇒ {类: {status, n_rows, why}} · 那一天还没有这张表的行 ⇒ {}."""
    return {
        str(r["source_class"]): {
            "status": r["status"],
            "n_rows": int(r["n_rows"] or 0),
            "why": r.get("why"),
        }
        for r in _all(
            cur,
            "SELECT source_class, status, n_rows, why FROM opportunity_class_build_daily WHERE trade_date = %s",
            (d,),
        )
    }


__all__ = [
    "CATALYST_DISPOSALS_IN",
    "catalyst_rows",
    "contra_rows",
    "initiative_rows",
    "listed_row",
    "object_codes",
    "two_board_objects",
    "user_rows",
    "BUILD_STATUSES",
    "LIMIT_EPS",
    "MOMENT_FILL",
    "MOMENT_LISTED",
    "SOURCE_CLASSES",
    "SOURCE_CLASS_ZH",
    "board_top_rows",
    "bought_rows",
    "day_buys",
    "object_key_of_buy",
    "pick_board_members",
    "read_status",
    "s0_rounds",
    "sealed_close_map",
    "sealed_from_close",
    "top_boards",
    "touched_limit",
    "write_status",
]
