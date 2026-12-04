"""模型对状态 / 角色的最终改写 · 改写依据核事实 · 重判触发(派工单 B1 组 B4 · DEC-341 · 柱 0 改写三规矩)

## 它是什么

柱 0:事实与初判归机器(线状态 = `line_state.judge_state` 机器初判),判断归模型(采纳或改写)。改写三规矩:
① 引 ≥ `MIN_EVIDENCE` 条**本对象**当下读数(机器逐条核是不是事实 · 复用 `cited_readings.check_one` · 只引市场级读数拒);
② 一次裁定管到「裁定人自己再改 / 当晚复盘(服务日次日 00:00 北京)/ 重判触发(`REJUDGE_TRIGGERS`)」三者最早 ——
   除此之外**机器不悄悄改回**(读状态只有一个入口 `desk_floors.object_state`:有效裁定 ⇒ 裁定值);
③ 每条裁定与同一时刻的机器初判原值并排存着(`machine_state` · 次日记分归第 4 轮)。

## 表

- `line_state_ruling`:状态裁定(对象 = `reason:` / `cluster:` / `board:`)
- `object_role_ruling`:龙头与角色改写(对象 × 票 · 五种角色)
- `stock_line_ruling`(原表 · `src/db/line_ruling.py` 写):归属改写 —— 有效期 / 待重判列由本模块统一管
- `object_rejudge_facts`:重判触发事实行(事件流据此发 `WAKE state_rejudge` · 本模块只落事实)

⚠️ 0-LLM:本模块不产生判断,只核事实、记账、管有效期。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Json

from src.core.logging import get_logger

#: 模型裁定能写的状态(规则 `phase.line_state` 四态 · 机器初判另有 `unknown`)
RULING_STATES: tuple[str, ...] = ("normal", "pending_split", "distribution", "reaccumulate")
#: 机器初判的闭集(多一个 unknown = 判不出)
MACHINE_STATES: tuple[str, ...] = (*RULING_STATES, "unknown")
#: 角色改写能写的角色 = 路 A 的新闭集去掉 unknown(🔴 全盘复盘 12-03 B-4 · #1400:龙头 · 前排 · 中军 · 跟风;
#:   `elastic` / `catch_up` 退出角色 —— 弹性是读数 `elastic_tags` · 补涨是入场类别 ⑪ · 规格由主会话改成同一闭集)
RULING_ROLES: tuple[str, ...] = ("leader", "front", "core", "follower")
#: 🔴 重判触发闭集(柱 0 改写规矩 ② 写明的新硬事实):对象封板家数归零 · 对象龙头跌停 · 对象成员出新的硬事实公告
REJUDGE_TRIGGERS: tuple[str, ...] = ("sealed_zero", "leader_limit_down", "new_hard_fact")
#: 失效原因闭集
INVALID_REASONS: tuple[str, ...] = ("superseded", "review", "rejudge_trigger", "withdrawn")
#: 改写至少引几条本对象当下读数(柱 0 规矩 ① · A 类)
MIN_EVIDENCE = 2
#: 改写依据最多几条(防灌水 · 与归属裁定 `line_ruling.MAX_EVIDENCE` 同值)
MAX_EVIDENCE = 6
#: 证伪一句至少几字(与 `line_ruling.MIN_FALSIFIER_CHARS` 同值)
MIN_FALSIFIER_CHARS = 6
#: `rejudged_recently` 缺省回看分钟数(派发确认被改判后 30 分钟内同对象买入在对账里单列 · W0-SPEC §4.0)
REJUDGED_RECENT_MIN = 30
#: 市场级读数前缀(只引这些 ⇒ 拒并指路:改写要引本对象的读数 · 补 1 · R-7-09)
MARKET_KEY_PREFIXES: tuple[str, ...] = ("market.", "env.", "account.", "index.")


class RulingError(ValueError):
    """改写被拒(带回执原文 · 核过的真值在 `rows`)."""

    def __init__(self, msg: str, rows: list[dict[str, Any]] | None = None) -> None:
        super().__init__(msg)
        self.rows = rows or []


_CN = timezone(timedelta(hours=8))
_DESK_TASKS = frozenset({"endgame_plan_am", "endgame_plan"})
_KINDS = {"reason:": "reason", "cluster:": "cluster", "board:": "board"}


def _cur(conn: Any) -> Any:
    """连接 ⇒ dict_row 游标(上下文)· 已经是游标 ⇒ 原样包一层(夜里那把尺传游标进来)."""
    if hasattr(conn, "cursor") and not hasattr(conn, "fetchone"):
        return conn.cursor(row_factory=dict_row)
    return _Same(conn)


class _Same:
    def __init__(self, cur: Any) -> None:
        self.cur = cur

    def __enter__(self) -> Any:
        return self.cur

    def __exit__(self, *a: Any) -> None:
        return None


def _all(conn: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    with _cur(conn) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _one(conn: Any, sql: str, params: Any) -> dict[str, Any] | None:
    rows = _all(conn, sql, params)
    return rows[0] if rows else None


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo is not None else t.replace(tzinfo=_CN)


def object_kind_of(object_key: str, *, strict: bool = True) -> str:
    """对象键 ⇒ reason / cluster / board · `strict=False` 时别的「前缀:名」键按原因词线认(旧簇码线键 · 改归属核读数用)."""
    k = str(object_key or "").strip()
    for pre, kind in _KINDS.items():
        if k.startswith(pre) and len(k) > len(pre):
            return kind
    if not strict and ":" in k:
        return "reason"
    raise ValueError(
        f"对象键须是 reason:<词> · cluster:<簇码> · board:<板块名> 之一(收到 {object_key!r})"
    )


def _next_trading_day(conn: Any, d: date) -> date:
    r = _one(
        conn,
        "SELECT min(trade_date) AS d FROM trade_calendar WHERE trade_date > %s AND is_trading_day",
        (d,),
    )
    nd = (r or {}).get("d")
    if nd is None:  # 日历缺 ⇒ 下一个工作日(周末顺延 · 不猜节假日)
        nd = d + timedelta(days=1)
        while nd.weekday() >= 5:
            nd += timedelta(days=1)
    return nd


def service_date_for(conn: Any, trade_date: date, source_task: str, now: datetime) -> date:
    n = _aware(now).astimezone(_CN)
    if source_task in _DESK_TASKS:
        return n.date()
    if source_task == "mainline_review":
        return _next_trading_day(conn, trade_date)
    # 对话:看的是今天、且还没收盘 ⇒ 当天;否则 ⇒ 数据日之后的下一个交易日
    if n.date() == trade_date and n.time() < time(15, 0):
        return trade_date
    return _next_trading_day(conn, trade_date)


def valid_until_for(service_date: date) -> datetime:
    return datetime.combine(service_date + timedelta(days=1), time(0, 0), tzinfo=_CN)


def _hhmm(x: Any) -> str | None:
    s = str(x or "").strip()
    if len(s) >= 4 and ":" in s:
        hh, _, mm = s.partition(":")
        if hh.isdigit() and mm[:2].isdigit():
            return f"{int(hh):02d}:{mm[:2]}"
    return None


# rule:judge.machine_initial_model_final
def check_object_evidence(
    conn: Any,
    *,
    object_key: str,
    evidence: Sequence[Any],
    trade_date: date,
    now: datetime,
    member_codes: Iterable[str] | None = None,
    allow_lines: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    from src.db.cited_readings import BOARD_STRENGTH_KEY, check_one, current_age_limit

    obj_kind = object_kind_of(object_key, strict=False)
    raw = [e for e in (evidence or []) if isinstance(e, Mapping)]
    texts = [e for e in (evidence or []) if isinstance(e, str) and e.strip()]
    if len(raw) < MIN_EVIDENCE:
        raise RulingError(
            f"改写要引 ≥{MIN_EVIDENCE} 条本对象的当下读数 {{key, v, as_of 'HH:MM', obj?}}(机器核事实)· 现 {len(raw)} 条"
            + (f"(另有 {len(texts)} 条文字依据 · 文字不算读数)" if texts else "")
        )
    # 🔴 评审回修 1:按「键 + 对象」去重(同一条读数写两遍只算一条)· 要 ≥ MIN_EVIDENCE 个不同的键
    items: list[Mapping[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for e in raw:
        sig = (str(e.get("key") or "").strip(), str(e.get("obj") or "").strip() or str(object_key))
        if sig in seen:
            continue
        seen.add(sig)
        items.append(e)
    n_keys = len({str(e.get("key") or "").strip() for e in items})
    if n_keys < MIN_EVIDENCE:
        raise RulingError(
            f"改写要引 ≥{MIN_EVIDENCE} 个不同的键(同一条读数写两遍 / 同一个键换个对象只算一个)· 现 {n_keys} 个"
        )
    live = _in_session(trade_date, now)
    if len(items) > MAX_EVIDENCE:
        raise RulingError(f"改写依据最多 {MAX_EVIDENCE} 条读数")
    members = {str(c) for c in (member_codes or [])}
    lines_ok = {str(object_key)} | {str(x) for x in (allow_lines or [])}
    rows: list[dict[str, Any]] = []
    fails: list[str] = []
    n = _aware(now)
    for i, it in enumerate(items, start=1):
        key = str(it.get("key") or "").strip()
        obj = str(it.get("obj") or "").strip()
        where = f"evidence[{i}]"
        if key.startswith(MARKET_KEY_PREFIXES) and not (
            key == BOARD_STRENGTH_KEY
            and obj_kind == "board"
            and str(it.get("v") or "").replace("board:", "").strip() == object_key.split(":", 1)[1]
        ):
            fails.append(
                f"{where} {key} 是市场级读数(指数 · 全市场封板数 · 环境档信号 · 板块强度榜)⇒ 改写要引这个对象自己的读数:"
                f"线表 line.* 键(obj 缺省 = {object_key})或它成员的票读数 stock.*(obj = 6 位码)"
            )
            continue
        if key.startswith("line."):
            only = sorted(lines_ok - {str(object_key)})
            # 簇刚认下还没有自己的行:只有一条成员线时 obj 缺省 = 那条线
            target = obj or (only[0] if len(only) == 1 else object_key)
            if target not in lines_ok:
                fails.append(
                    f"{where} {key} 的 obj={target} 不是被改写的对象({object_key})"
                    + (
                        f"或它的成员线({' / '.join(sorted(lines_ok - {object_key}))})"
                        if len(lines_ok) > 1
                        else ""
                    )
                )
                continue
            line_key, code = target, ""
        elif key.startswith("stock."):
            if not (len(obj) == 6 and obj.isdigit()):
                fails.append(f"{where} {key} 是票读数 ⇒ obj 写 6 位码(须是 {object_key} 的成员)")
                continue
            if members and obj not in members:
                fails.append(
                    f"{where} {key} 的票 {obj} 不是 {object_key} 此刻的成员 ⇒ 改写只认本对象的读数"
                )
                continue
            line_key, code = object_key, obj
        elif key == BOARD_STRENGTH_KEY:
            line_key, code = object_key, ""
        else:
            fails.append(
                f"{where} {key} 不是线表 / 成员表 / 板块强度榜上的读数 ⇒ 机器核不了(改引 line.* / stock.* 键)"
            )
            continue
        row, fail = check_one(
            conn,
            key=key,
            cited=it.get("v"),
            as_of_hhmm=_hhmm(it.get("as_of")) or it.get("as_of"),
            stance=it.get("stance"),
            line_key=line_key,
            code=code,
            trade_date=trade_date,
            now=n,
            gaps=it.get("gaps") or [],
            where=where,
            # 盘中改写要**当下**那一拍(读数字典保鲜分钟 · 午休不计);夜里研判场引收盘那一拍 ⇒ 不核旧不旧(照截点)
            max_age_min=current_age_limit(key) if live else None,
        )
        if row is not None:
            rows.append({**row, "obj": obj or line_key})
        if fail is not None:
            fails.append(fail["msg"])
    if fails:
        raise RulingError("改写依据核不过:" + " ‖ ".join(fails), rows)
    return rows


def _in_session(trade_date: date, now: datetime) -> bool:
    """此刻是不是 `trade_date` 那天的交易时段(09:15 ~ 15:00 · 与改归属的时段口径 `line_ruling.in_ruling_session` 同一个)."""
    from src.db.line_ruling import in_ruling_session

    n = _aware(now).astimezone(_CN)
    return n.date() == trade_date and in_ruling_session(n)


def _validate_falsifier(falsifier: Any) -> str:
    fz = str(falsifier or "").strip()
    if len(fz) < MIN_FALSIFIER_CHARS:
        raise RulingError(f"falsifier 写一句机器可判的证伪(≥{MIN_FALSIFIER_CHARS} 字)")
    return fz[:400]


_SQL_LATEST_TICK_ROW = """
SELECT line_key, tick_ts, machine_state, machine_basis, state, n_sealed, leader_code
  FROM line_tick_5min
 WHERE trade_date = %s AND line_key = %s AND tick_ts <= %s
 ORDER BY tick_ts DESC LIMIT 1
"""


def _machine_now(conn: Any, object_key: str, trade_date: date, now: datetime) -> dict[str, Any]:
    """裁定那一刻的机器初判(线表 ≤ 此刻最近一拍 · 当天没有 ⇒ 数据日那天最后一拍)."""
    n = _aware(now)
    r = _one(conn, _SQL_LATEST_TICK_ROW, (n.date(), object_key, n))
    if r is None:
        r = _one(conn, _SQL_LATEST_TICK_ROW, (trade_date, object_key, n))
    return r or {}


_SQL_INSERT_STATE = """
INSERT INTO line_state_ruling
  (object_key, object_kind, trade_date, service_date, state, ruled_by, ruled_at, evidence, falsifier,
   machine_state, machine_basis, valid_until)
VALUES (%(k)s, %(kind)s, %(d)s, %(sd)s, %(st)s, %(by)s, %(at)s, %(ev)s, %(fz)s, %(ms)s, %(mb)s, %(vu)s)
RETURNING id, object_key, object_kind, trade_date, service_date, state, ruled_by, ruled_at, machine_state, valid_until
"""


def _supersede(conn: Any, table: str, where: str, params: tuple[Any, ...], at: datetime) -> int:
    with _cur(conn) as cur:
        cur.execute(
            f"UPDATE {table} SET invalidated_at = %s, invalid_reason = 'superseded' "  # noqa: S608 · 表名闭集
            f"WHERE invalidated_at IS NULL AND valid_until > %s AND {where}",
            (at, at, *params),
        )
        return int(cur.rowcount or 0)


# rule:judge.machine_initial_model_final
def record_state_ruling(
    conn: Any,
    *,
    object_key: str,
    trade_date: date,
    state: str,
    evidence: Sequence[Any],
    falsifier: str,
    ruled_by: str,
    now: datetime,
) -> dict[str, Any]:
    kind = object_kind_of(object_key)
    if state not in RULING_STATES:
        raise RulingError(f"state ∈ {list(RULING_STATES)}(收到 {state!r})")
    fz = _validate_falsifier(falsifier)
    n = _aware(now)
    members, lines = object_members(conn, object_key, trade_date, n)
    rows = check_object_evidence(
        conn,
        object_key=object_key,
        evidence=evidence,
        trade_date=trade_date,
        now=n,
        member_codes=members,
        allow_lines=lines,
    )
    mach = _machine_now(conn, object_key, trade_date, n)
    sd = service_date_for(conn, trade_date, ruled_by, n)
    _supersede(
        conn, "line_state_ruling", "object_key = %s AND service_date = %s", (object_key, sd), n
    )
    out = (
        _one(
            conn,
            _SQL_INSERT_STATE,
            {
                "k": object_key,
                "kind": kind,
                "d": trade_date,
                "sd": sd,
                "st": state,
                "by": ruled_by,
                "at": n,
                "ev": Json(rows),
                "fz": fz,
                "ms": mach.get("machine_state"),
                "mb": Json(mach.get("machine_basis") or {}),
                "vu": valid_until_for(sd),
            },
        )
        or {}
    )
    out["evidence"] = rows
    return out


_SQL_INSERT_ROLE = """
INSERT INTO object_role_ruling
  (object_key, object_kind, code, trade_date, service_date, role, ruled_by, ruled_at, evidence, falsifier, machine_role, valid_until)
VALUES (%(k)s, %(kind)s, %(c)s, %(d)s, %(sd)s, %(r)s, %(by)s, %(at)s, %(ev)s, %(fz)s, %(mr)s, %(vu)s)
RETURNING id, object_key, object_kind, code, trade_date, service_date, role, ruled_by, ruled_at, machine_role, valid_until
"""

_SQL_MEMBER_ROLE = """
SELECT role FROM line_member_tick WHERE trade_date = %s AND code = %s AND tick_ts <= %s
 ORDER BY tick_ts DESC LIMIT 1
"""


# rule:line.leader_judged_branch
def record_role_ruling(
    conn: Any,
    *,
    object_key: str,
    code: str,
    trade_date: date,
    role: str,
    evidence: Sequence[Any],
    falsifier: str,
    ruled_by: str,
    now: datetime,
) -> dict[str, Any]:
    kind = object_kind_of(object_key)
    c = str(code or "").strip()
    if not (len(c) == 6 and c.isdigit()):
        raise RulingError(f"code 必须是 6 位代码(收到 {code!r})")
    if role not in RULING_ROLES:
        raise RulingError(f"role ∈ {list(RULING_ROLES)}(收到 {role!r})")
    fz = _validate_falsifier(falsifier)
    n = _aware(now)
    members, lines = object_members(conn, object_key, trade_date, n)
    if members and c not in members:
        raise RulingError(
            f"{c} 不是 {object_key} 此刻的成员 ⇒ 先改归属(record_line_ruling 归属项)或加进核心池"
        )
    rows = check_object_evidence(
        conn,
        object_key=object_key,
        evidence=evidence,
        trade_date=trade_date,
        now=n,
        member_codes=members | {c},
        allow_lines=lines,
    )
    mr = _one(conn, _SQL_MEMBER_ROLE, (n.date(), c, n)) or {}
    sd = service_date_for(conn, trade_date, ruled_by, n)
    _supersede(
        conn,
        "object_role_ruling",
        "object_key = %s AND code = %s AND service_date = %s",
        (object_key, c, sd),
        n,
    )
    if role == "leader":  # 一个对象一个龙头:同对象的旧龙头改写一并让位
        _supersede(
            conn,
            "object_role_ruling",
            "object_key = %s AND service_date = %s AND role = 'leader'",
            (object_key, sd),
            n,
        )
    out = (
        _one(
            conn,
            _SQL_INSERT_ROLE,
            {
                "k": object_key,
                "kind": kind,
                "c": c,
                "d": trade_date,
                "sd": sd,
                "r": role,
                "by": ruled_by,
                "at": n,
                "ev": Json(rows),
                "fz": fz,
                "mr": mr.get("role"),
                "vu": valid_until_for(sd),
            },
        )
        or {}
    )
    out["evidence"] = rows
    return out


_SQL_MEMBERS_OF = """
SELECT DISTINCT code FROM line_member_tick
 WHERE trade_date = %(d)s AND tick_ts = (
   SELECT max(tick_ts) FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts <= %(t)s)
   AND (line_key = %(k)s OR cluster_key = %(k)s OR %(k)s = ANY(coalesce(board_keys, '{}')))
"""


def object_members(
    conn: Any, object_key: str, trade_date: date, now: datetime
) -> tuple[set[str], set[str]]:
    """对象此刻的成员票与成员线(改写依据核「本对象」用)⇒ (票, 线):成员表最近一拍(当天没有 ⇒ 数据日最后一拍)·
    簇 ∪ 核心池与成员线 · 读不到 ⇒ (∅, ∅)(票读数不卡成员 · 线读数只认对象自己)."""
    n = _aware(now)
    codes: set[str] = set()
    lines: set[str] = set()
    try:
        for d in (n.date(), trade_date):
            got = {
                str(r["code"])
                for r in _all(conn, _SQL_MEMBERS_OF, {"d": d, "t": n, "k": object_key})
            }
            if got:
                codes |= got
                break
        if object_key.startswith("cluster:"):
            from src.db import theme_cluster as tc

            lines |= set(tc.lines_of_cluster(conn, object_key, n))
            codes |= {str(p["code"]) for p in tc.pool_of(conn, object_key, n)}
    except Exception as e:  # noqa: BLE001 · 成员读不到 ⇒ 不卡成员(线读数仍只认对象自己)
        # 台账 M102(2026-12-03):空集与「这个对象真没有成员」长得一样 ⇒ 读不到要留一笔
        logger = get_logger("db")
        logger.warning(
            f"line_state_ruling · {object_key} 成员读不到 ⇒ 不卡成员 · {type(e).__name__}: {e!s:.80}"
        )
        return set(), set()
    return codes, lines


_SQL_EFFECTIVE_STATE = """
SELECT DISTINCT ON (object_key) id, object_key, object_kind, trade_date, service_date, state, ruled_by, ruled_at,
       evidence, falsifier, machine_state, machine_basis, valid_until, rejudge_due, rejudge_at, rejudge_trigger
  FROM line_state_ruling
 WHERE object_key = ANY(%(keys)s) AND invalidated_at IS NULL AND ruled_at <= %(t)s AND valid_until > %(t)s
 ORDER BY object_key, ruled_at DESC, id DESC
"""


def effective_rulings(
    conn: Any, object_keys: Iterable[str], as_of: datetime
) -> dict[str, dict[str, Any]]:
    keys = sorted({str(k) for k in object_keys if k})
    if not keys:
        return {}
    return {
        str(r["object_key"]): r
        for r in _all(conn, _SQL_EFFECTIVE_STATE, {"keys": keys, "t": _aware(as_of)})
    }


def effective_ruling(conn: Any, object_key: str, as_of: datetime) -> dict[str, Any] | None:
    return effective_rulings(conn, [object_key], as_of).get(str(object_key))


_SQL_EFFECTIVE_ROLE = """
SELECT DISTINCT ON (object_key, code) id, object_key, code, role, ruled_by, ruled_at, machine_role, valid_until, rejudge_due
  FROM object_role_ruling
 WHERE object_key = ANY(%(keys)s) AND invalidated_at IS NULL AND ruled_at <= %(t)s AND valid_until > %(t)s
 ORDER BY object_key, code, ruled_at DESC, id DESC
"""


def effective_role_rulings(
    conn: Any, object_keys: Iterable[str], as_of: datetime
) -> dict[tuple[str, str], dict[str, Any]]:
    keys = sorted({str(k) for k in object_keys if k})
    if not keys:
        return {}
    return {
        (str(r["object_key"]), str(r["code"])): r
        for r in _all(conn, _SQL_EFFECTIVE_ROLE, {"keys": keys, "t": _aware(as_of)})
    }


_SQL_EFFECTIVE_HOME = """
SELECT DISTINCT ON (code) id, trade_date, code, source_task, cluster_key, cluster_id, cluster_name, is_none,
       service_date, valid_until, rejudge_due, rejudge_trigger, created_at
  FROM stock_line_ruling
 WHERE code = ANY(%(codes)s) AND invalidated_at IS NULL AND valid_until IS NOT NULL
   AND created_at <= %(t)s AND valid_until > %(t)s
 ORDER BY code, created_at DESC, id DESC
"""


def effective_home_rulings(
    conn: Any, codes: Iterable[str], as_of: datetime
) -> dict[str, dict[str, Any]]:
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    return {
        str(r["code"]): r
        for r in _all(conn, _SQL_EFFECTIVE_HOME, {"codes": cs, "t": _aware(as_of)})
    }


_SQL_REJUDGED_RECENT = """
SELECT 1 AS x FROM line_state_ruling
 WHERE object_key = %(k)s AND machine_state = 'distribution' AND state <> 'distribution'
   AND ruled_at <= %(t)s AND ruled_at > %(t0)s
 LIMIT 1
"""


def rejudged_recently(
    conn: Any, object_key: str, as_of: datetime, minutes: int = REJUDGED_RECENT_MIN
) -> bool:
    t = _aware(as_of)
    try:
        if hasattr(conn, "transaction"):
            with conn.transaction():
                r = _one(
                    conn,
                    _SQL_REJUDGED_RECENT,
                    {"k": str(object_key), "t": t, "t0": t - timedelta(minutes=int(minutes))},
                )
        else:
            r = _one(
                conn,
                _SQL_REJUDGED_RECENT,
                {"k": str(object_key), "t": t, "t0": t - timedelta(minutes=int(minutes))},
            )
    except Exception:  # noqa: BLE001 · 读失败 ⇒ False(只是对账单列 · 不拦)
        return False
    return r is not None


_SQL_INSERT_FACT = """
INSERT INTO object_rejudge_facts (trade_date, object_key, trigger, ruling_kind, ruling_id, code, fact_at, detail)
VALUES (%(d)s, %(k)s, %(tr)s, %(rk)s, %(rid)s, %(c)s, %(at)s, %(det)s)
ON CONFLICT (trade_date, ruling_kind, ruling_id, trigger) DO NOTHING
RETURNING id, trade_date, object_key, trigger, ruling_kind, ruling_id, code, fact_at, detail, created_at
"""

_SQL_NEW_FACTS = """
SELECT id, code, fact_kind, title, created_at FROM hard_facts
 WHERE code = ANY(%(codes)s) AND created_at > %(since)s AND created_at <= %(t)s
 ORDER BY created_at
"""

_SQL_SEALED_BEFORE = """
SELECT 1 AS x FROM line_tick_5min WHERE trade_date = %s AND line_key = %s AND tick_ts < %s AND n_sealed > 0 LIMIT 1
"""


def _flag(conn: Any, table: str, rid: int, trigger: str, at: datetime, *, invalidate: bool) -> None:
    extra = ", invalidated_at = %s, invalid_reason = 'rejudge_trigger'" if invalidate else ""
    params: tuple[Any, ...] = (at, trigger, *((at,) if invalidate else ()), rid)
    with _cur(conn) as cur:
        cur.execute(
            f"UPDATE {table} SET rejudge_due = true, rejudge_at = %s, rejudge_trigger = %s{extra} "  # noqa: S608
            "WHERE id = %s AND rejudge_due = false",
            params,
        )


def triggers_of(
    row: Mapping[str, Any],
    *,
    sealed_before: bool,
    leader_limit_down: bool,
    new_facts: Sequence[Mapping[str, Any]],
) -> list[tuple[str, dict[str, Any]]]:
    """一个对象这一拍命中了哪几种重判触发(纯函数)⇒ [(触发, 依据)]."""
    out: list[tuple[str, dict[str, Any]]] = []
    ns = row.get("n_sealed")
    if ns is not None and int(ns) == 0 and sealed_before:
        out.append(("sealed_zero", {"n_sealed": 0}))
    if leader_limit_down:
        out.append(("leader_limit_down", {"leader_code": row.get("leader_code")}))
    if new_facts:
        out.append(
            (
                "new_hard_fact",
                {
                    "facts": [
                        {
                            "id": f.get("id"),
                            "code": f.get("code"),
                            "kind": f.get("fact_kind"),
                            "title": str(f.get("title") or "")[:60],
                        }
                        for f in new_facts
                    ]
                },
            )
        )
    return out


# rule:judge.machine_initial_model_final
def scan_rejudge_triggers(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    rows: Sequence[Mapping[str, Any]],
    *,
    members: Mapping[str, Iterable[str]] | None = None,
    leader_limit_down: Mapping[str, bool] | None = None,
) -> list[dict[str, Any]]:
    t = _aware(as_of)
    by_key = {str(r["line_key"]): r for r in rows if r.get("line_key")}
    if not by_key:
        return []
    mem = {k: {str(c) for c in v} for k, v in (members or {}).items()}
    lld = dict(leader_limit_down or {})
    out: list[dict[str, Any]] = []
    states = effective_rulings(conn, by_key, t)
    roles = effective_role_rulings(conn, by_key, t)
    all_codes = sorted({c for k in by_key for c in mem.get(k, set())})
    homes = effective_home_rulings(conn, all_codes, t)
    targets: list[tuple[str, str, dict[str, Any]]] = []
    for k, r in states.items():
        targets.append(("state", k, r))
    for (k, _c), r in roles.items():
        targets.append(("role", k, r))
    for _c, r in homes.items():
        k = str(r.get("cluster_key") or "")
        if k in by_key:
            targets.append(("home", k, r))
    for kind, k, r in targets:
        if r.get("rejudge_due"):
            continue
        row = by_key[k]
        since = r.get("ruled_at") or r.get("created_at") or t
        sealed_before = _one(conn, _SQL_SEALED_BEFORE, (trade_date, k, t)) is not None
        codes = sorted(
            mem.get(k, set()) | ({str(r["code"])} if kind != "state" and r.get("code") else set())
        )
        facts = (
            _all(conn, _SQL_NEW_FACTS, {"codes": codes, "since": since, "t": t}) if codes else []
        )
        hits = triggers_of(
            row, sealed_before=sealed_before, leader_limit_down=bool(lld.get(k)), new_facts=facts
        )
        if not hits:
            continue
        table = {
            "state": "line_state_ruling",
            "role": "object_role_ruling",
            "home": "stock_line_ruling",
        }[kind]
        for trig, det in hits:
            fact = _one(
                conn,
                _SQL_INSERT_FACT,
                {
                    "d": trade_date,
                    "k": k,
                    "tr": trig,
                    "rk": kind,
                    "rid": int(r["id"]),
                    "c": r.get("code"),
                    "at": t,
                    "det": Json({**det, "ruled_by": r.get("ruled_by") or r.get("source_task")}),
                },
            )
            if fact:
                out.append(fact)
        # 状态 / 角色裁定:触发即失效(机器初判接手 · 叫醒重判);归属裁定:只标待重判(仍不自动换线 · B3)
        _flag(conn, table, int(r["id"]), hits[0][0], t, invalidate=kind != "home")
    return out


_SQL_FACTS_DAY = """
SELECT id, trade_date, object_key, trigger, ruling_kind, ruling_id, code, fact_at, detail, created_at
  FROM object_rejudge_facts WHERE trade_date = %(d)s AND (%(since)s::timestamptz IS NULL OR created_at > %(since)s)
 ORDER BY id
"""


def rejudge_facts(
    conn: Any, trade_date: date, *, since: datetime | None = None
) -> list[dict[str, Any]]:
    return _all(conn, _SQL_FACTS_DAY, {"d": trade_date, "since": since})


_SQL_LATEST_OBJECT_ROWS = """
SELECT line_key, object_kind, line_name, machine_state, machine_basis, tick_ts FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND tick_ts = (
   SELECT max(tick_ts) FROM line_tick_5min WHERE trade_date = %(d)s AND tick_kind = 'regular' AND tick_ts <= %(t)s)
   AND machine_state = ANY(%(st)s)
"""


def unruled_machine_states(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    states: Iterable[str] = ("distribution",),
) -> list[dict[str, Any]]:
    t = _aware(as_of)
    rows = _all(conn, _SQL_LATEST_OBJECT_ROWS, {"d": trade_date, "t": t, "st": list(states)})
    ruled = effective_rulings(conn, [r["line_key"] for r in rows], t)
    return [
        {
            "object_key": r["line_key"],
            "object_kind": r["object_kind"],
            "name": r.get("line_name"),
            "machine_state": r["machine_state"],
            "machine_basis": r.get("machine_basis") or {},
            "tick_ts": r["tick_ts"],
        }
        for r in rows
        if str(r["line_key"]) not in ruled
    ]


__all__ = [
    "object_members",
    "triggers_of",
    "INVALID_REASONS",
    "MACHINE_STATES",
    "MARKET_KEY_PREFIXES",
    "MAX_EVIDENCE",
    "MIN_EVIDENCE",
    "MIN_FALSIFIER_CHARS",
    "REJUDGED_RECENT_MIN",
    "REJUDGE_TRIGGERS",
    "RULING_ROLES",
    "RULING_STATES",
    "RulingError",
    "check_object_evidence",
    "effective_home_rulings",
    "effective_role_rulings",
    "effective_ruling",
    "effective_rulings",
    "object_kind_of",
    "record_role_ruling",
    "record_state_ruling",
    "rejudge_facts",
    "rejudged_recently",
    "scan_rejudge_triggers",
    "service_date_for",
    "unruled_machine_states",
    "valid_until_for",
]
