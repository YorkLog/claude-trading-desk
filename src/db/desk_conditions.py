"""执行官登记的条件由机器盯(派工单 D 组 D4 · W0-SPEC §2 K5 · 规则 `desk.registered_conditions` · DEC-341).

执行官写「回落到 X 不破就买」「封板回到 2 家再谈」这类话时,同时登记成一条结构化条件:对象 · 读数字典的键 · 比较 · 值 ·
有效到几点 · 成立后要答什么 · 他当时那句话。三条入口都落这一张表(`desk_conditions` · 迁移 0348):

- `desk_act(op='register_condition')` —— `source='register'`
- `desk_act(op='initiative_answer')` 里 `act='wait'` 且带票的那一条 —— `source='initiative'`(写口自动登记)
- `desk_act(op='pass' / 'pass_batch', buy_if={…, watch: true})` —— `source='pass'`(🔴 12-03 B-11:只有放过那一条里明说「盯」
  `watch=true` 才登记;没写的 `buy_if` 只记在放过账、不进条件表 · M082)

`metric` 只许读数字典里**盘中每拍有数**的键 —— 与判断栏条件句同一个判定(`card_judgement.compile_condition` · 源在线表 / 成员表 ·
`cited_readings.TICK_TABLES` 一处登记):票对象引 `stock.*`,线 / 簇 / 板块对象引 `line.*`。簇 / 板块对象的读数住线表同一套行
(键 `cluster:` / `board:`)时照收;这一天线表里还没有这个对象的行 ⇒ 拒并指路(簇 / 板块落表归包 B1)。

**盯**(`src/fetch/desk_conditions_watch.py` · 交易时段每分钟 · 0-LLM · 只读线表 / 成员表最新一拍 · 不联网):成立 ⇒ `met` + 一行必答事件
(`intraday_analysis` · `task_id='desk_conditions'` · `analysis_layer.wake = {event: 'condition_met', object: {kind, key}, must_answer: true,
answer: '必答', words, on_met, condition_id}`);过了 `valid_until` 没成立 ⇒ `expired`。同一条件只发一次。
🔴 不设条数上限、不设「登记了就必须买」:成立只是叫醒,买不买照旧五行。
"""

from __future__ import annotations

import re
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.time_utils import _CN_TZ  # noqa: PLC2701

#: 对象种类(`desk_conditions.target_kind`)
TARGET_KINDS: tuple[str, ...] = ("stock", "line", "cluster", "board")
#: 对象种类 → 条件键许用的前缀(票引票的读数 · 线 / 簇 / 板块引线表的读数)
TARGET_PREFIXES: dict[str, tuple[str, ...]] = {
    "stock": ("stock",),
    "line": ("line",),
    "cluster": ("line",),
    "board": ("line",),
}
#: 线一类对象键的前缀(`target.key` 写法)
TARGET_KEY_PREFIX: dict[str, str] = {"line": "reason:", "cluster": "cluster:", "board": "board:"}
#: 状态(`desk_conditions.status`)
STATUSES: tuple[str, ...] = ("active", "met", "expired", "cancelled")
#: 来源(`desk_conditions.source`)
SOURCES: tuple[str, ...] = ("register", "initiative", "pass")
#: 作战台两场的任务名 → 场次
SESSION_OF_TASK: dict[str, str] = {"endgame_plan_am": "am", "endgame_plan": "pm"}
#: 本场收盘(`valid_until` 缺省 · 放过的 `buy_if` 没写有效到几点时用它)
SESSION_END: dict[str, str] = {"am": "11:30", "pm": "15:00"}
#: `valid_until` 最晚(当天收盘)
VALID_UNTIL_LATEST = "15:00"
ON_MET_MIN_CHARS = 4
WORDS_MIN_CHARS = 2
#: 撤销理由最短字数
CANCEL_WHY_MIN_CHARS = 4
#: 成立事件行的 task_id 与事件名(事件流 · 包 B2 读)
CONDITION_TASK_ID = "desk_conditions"
EVENT_CONDITION_MET = "condition_met"


class DeskConditionError(ValueError):
    """登记条件拒收(消息里点名哪一格、为什么 · 键不可写的附可写键清单)· `items` = 全部缺项与错项 `[{field, why, fix}]`
    (12-03 B-13 · 一次列全;单项拒收的旧写法照旧只带消息)."""

    def __init__(self, msg: str, items: list[dict[str, str]] | None = None) -> None:
        super().__init__(msg)
        self.items = list(items or [])


#: 登记条件每一格的正确写法一句(12-03 B-13 · 拒收时随缺项一并返回)
COND_FIX: dict[str, str] = {
    "task_id": "task_id='endgame_plan_am'(上午场)| 'endgame_plan'(下午场)",
    "target": "target={kind: 'stock', key: 'XXXXXX'}(或 {kind: 'line', key: 'reason:<词>'} · cluster / board 同理)",
    "target.kind": "target.kind ∈ stock / line / cluster / board",
    "target.key": "target.key='XXXXXX'(票)· 'reason:<词>' / 'cluster:<簇码>' / 'board:<板块>'(线一类)",
    "cond": "cond={metric: 'stock.dist_vwap_pct', op: '<=', value: 0.5}(票引 stock.* · 线 / 簇 / 板块引 line.*)",
    "valid_until": "valid_until='11:20'(HH:MM · 还没到 · 不晚于 15:00 · 不写 = 本场收盘)",
    "on_met": "on_met='回到均价 0.5% 以内就买不买'(≥4 字 · 成立后要答什么)",
    "words": "words='回到均价附近再看'(你当时那句话)",
    "condition_id": "condition_id=<登记回执里的那个号>",
    "why": "why='线已退 · 不要了'(≥4 字 · 为什么不要了)",
}


def _cond_error(head: str, items: list[dict[str, str]]) -> DeskConditionError:
    """全部缺项 ⇒ 一个拒收(文案一次列全 · 抛的那一刻记一笔供拒收留痕认回)."""
    from src.db.desk_rejections import note_items, render_items

    msg = render_items(head, items)
    note_items(msg, items)
    return DeskConditionError(msg, items)


def _item(field: str, why: str) -> dict[str, str]:
    from src.db.desk_rejections import shape_item

    return shape_item(field, why, COND_FIX.get(field) or COND_FIX.get(field.split(".", 1)[0], ""))


def session_of(task_id: str) -> str:
    """作战台任务名 ⇒ 场次 `am` / `pm`(别的任务 ⇒ DeskConditionError)."""
    s = SESSION_OF_TASK.get(str(task_id or ""))
    if s is None:
        raise DeskConditionError(
            f"登记条件只属作战台两场 {sorted(SESSION_OF_TASK)}(收到 {task_id!r})"
        )
    return s


_HHMM_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d$")
_CODE_RE = re.compile(r"^\d{6}$")


def _fmt_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v).strip()


def compile_cond(target: Any, cond: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """对象与条件的形状核 + 条件编译(纯函数)⇒ (规范化的 target `{kind, key}`, 编好的条件 `{text, key, op, value, unit, table, column}`).

    `metric` 过判断栏同一把尺(`card_judgement.compile_condition` · 源在线表 / 成员表 · 盘中每拍有数)· 票对象只许 `stock.*`,
    线 / 簇 / 板块对象只许 `line.*`;不写时刻(机器每分钟盯 · 竞价键只有竞价那一拍有数 ⇒ 编不进来)。
    """
    tgt, comp, items = compile_cond_items(target, cond)
    if items:
        raise _cond_error("登记条件拒收", items)
    assert tgt is not None and comp is not None
    return tgt, comp


def compile_cond_items(
    target: Any, cond: Any
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[dict[str, str]]]:
    """对象与条件的形状核 + 条件编译,**一次收齐**全部问题(12-03 B-13)⇒ (target | None, 编好的条件 | None, 问题项).

    对象不对与条件不对互不依赖 ⇒ 一起报;条件键许用的前缀看对象种类 ⇒ 对象种类认不出时按票 / 线两种都不收,只报键的形状。"""
    from src.db.card_judgement import ConditionError, compile_condition, writable_keys_hint

    items: list[dict[str, str]] = []
    kind: str | None = None
    key = ""
    if not isinstance(target, dict):
        items.append(
            _item(
                "target",
                "target 要写 {kind ∈ stock / line / cluster / board, key}(哪只票或哪个对象)",
            )
        )
    else:
        kind = str(target.get("kind") or "").strip()
        key = str(target.get("key") or "").strip()
        if kind not in TARGET_KINDS:
            items.append(
                _item(
                    "target.kind",
                    f"target.kind ∈ {list(TARGET_KINDS)}(收到 {target.get('kind')!r})",
                )
            )
            kind = None
        elif kind == "stock":
            key = key.zfill(6) if key.isdigit() else key
            if not _CODE_RE.match(key):
                items.append(
                    _item("target.key", f"target.key 写 6 位票码(收到 {target.get('key')!r})")
                )
        elif not key.startswith(TARGET_KEY_PREFIX[kind]) or len(key) <= len(
            TARGET_KEY_PREFIX[kind]
        ):
            items.append(
                _item(
                    "target.key",
                    f"target.key 写 {TARGET_KEY_PREFIX[kind]}<…>(对象种类 {kind} · 收到 {target.get('key')!r})",
                )
            )
    comp: dict[str, Any] | None = None
    if not isinstance(cond, dict):
        items.append(_item("cond", "cond 要写 {metric: <读数字典的键>, op, value}"))
    else:
        metric = str(cond.get("metric") or "").strip()
        if not metric or cond.get("op") is None or cond.get("value") is None:
            items.append(
                _item(
                    "cond",
                    "cond 要写全 {metric: <读数字典的键>, op ∈ >= / <= / > / < / == / !=, value}",
                )
            )
        elif kind is not None:
            text = f"{metric} {str(cond.get('op')).strip()} {_fmt_value(cond.get('value'))}"
            try:
                comp = compile_condition(text, allowed_prefixes=TARGET_PREFIXES[kind])
            except ConditionError as e:
                msg = f"登记条件拒收:{e}"
                if getattr(e, "key_rejected", False):
                    msg += " · 能登记的是读数字典里盘中每拍有数的键 · " + writable_keys_hint(
                        "stock" if kind == "stock" else "line"
                    )
                items.append(_item("cond.metric", msg))
    tgt = {"kind": kind, "key": key} if kind is not None and not items else None
    return tgt, (comp if not items else None), items


def session_end_at(session: str, d: date) -> datetime:
    """本场收盘那一刻(北京)."""
    hh, mm = (int(x) for x in SESSION_END[session].split(":"))
    return datetime.combine(d, time(hh, mm), tzinfo=_CN_TZ)


def _valid_until(raw: str | None, session: str, now: datetime) -> datetime:
    hm = str(raw or "").strip() or SESSION_END[session]
    if not _HHMM_RE.match(hm):
        raise DeskConditionError(f"valid_until 写 'HH:MM'(有效到几点 · 收到 {raw!r})")
    hh, mm = (int(x) for x in hm.split(":"))
    hm = f"{hh:02d}:{mm:02d}"
    if hm > VALID_UNTIL_LATEST:
        raise DeskConditionError(
            f"valid_until 最晚 {VALID_UNTIL_LATEST}(当天收盘 · 收到 {hm})· 放到明天的写进收场纪要"
        )
    until = datetime.combine(now.date(), time(hh, mm), tzinfo=_CN_TZ)
    if until <= now:
        raise DeskConditionError(f"valid_until {hm} 已过(此刻 {now:%H:%M})⇒ 写一个还没到的时刻")
    return until


def _line_rows_today(conn: Any, d: date, key: str) -> int:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT count(*) AS n FROM line_tick_5min WHERE trade_date = %s AND line_key = %s",
            (d, key),
        )
        r = cur.fetchone() or {}
    return int(r.get("n") or 0)


# rule:desk.registered_conditions
def register(
    conn: Any,
    *,
    task_id: str,
    target: Any,
    cond: Any,
    valid_until: str | None,
    on_met: str | None,
    words: str | None,
    source: str = "register",
    source_ref: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """登记一条 ⇒ `{condition_id, status: 'active', target, cond, valid_until, session, source}` · 不提交(调用方提交).

    拒:不是作战台两场 · 对象 / 条件形状不对 · 键不在字典 / 不是盘中每拍有数的键(附可写键清单)· `valid_until` 已过或晚于收盘 ·
    `on_met` / `words` 太短 · 簇 / 板块对象这一天线表里还没有行(读不到它的读数)。不设条数上限。
    """
    from src.core.time_utils import now_cn

    if source not in SOURCES:
        raise DeskConditionError(f"source ∈ {list(SOURCES)}")
    n = now or now_cn()
    n = n if n.tzinfo else n.replace(tzinfo=_CN_TZ)
    items: list[dict[str, str]] = []
    session: str | None = None
    try:
        session = session_of(task_id)
    except DeskConditionError as e:
        items.append(_item("task_id", str(e)))
    tgt, comp, c_items = compile_cond_items(target, cond)
    items += c_items
    until: datetime | None = None
    if session is not None:
        try:
            until = _valid_until(valid_until, session, n)
        except DeskConditionError as e:
            items.append(_item("valid_until", str(e)))
    om = str(on_met or "").strip()
    wd = str(words or "").strip()
    if len(om) < ON_MET_MIN_CHARS:
        items.append(_item("on_met", f"on_met 要一句「成立后要答什么」(≥{ON_MET_MIN_CHARS} 字)"))
    if len(wd) < WORDS_MIN_CHARS:
        items.append(_item("words", "words 写你当时那句话(成立时原样带回给你)"))
    d = n.date()
    if (
        tgt is not None
        and tgt["kind"] in ("cluster", "board")
        and _line_rows_today(conn, d, tgt["key"]) == 0
    ):
        items.append(
            _item(
                "target.key",
                f"{tgt['key']} 今天线表里还没有行 ⇒ 机器读不到这个对象的读数(簇 / 板块对象由包 B1 落线表)· "
                "改登记它的成员票(stock)或原因词线(line)",
            )
        )
    if items:
        raise _cond_error("登记条件拒收", items)
    assert tgt is not None and comp is not None and session is not None and until is not None
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "INSERT INTO desk_conditions (trade_date, session, task_id, source, source_ref, target_kind, target_key, metric, "
            "op, value, cond, valid_until, on_met, words, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                d,
                session,
                task_id,
                source,
                source_ref,
                tgt["kind"],
                tgt["key"],
                comp["key"],
                comp["op"],
                Jsonb(comp["value"]),
                Jsonb(comp),
                until,
                om[:300],
                wd[:500],
                n,
            ),
        )
        cid = int((cur.fetchone() or {})["id"])
    return {
        "condition_id": cid,
        "status": "active",
        "target": tgt,
        "cond": {
            "metric": comp["key"],
            "op": comp["op"],
            "value": comp["value"],
            "text": comp["text"],
        },
        "valid_until": until.strftime("%H:%M"),
        "session": session,
        "source": source,
    }


def cancel(
    conn: Any, *, task_id: str, condition_id: int, why: str | None, now: datetime | None = None
) -> dict[str, Any]:
    """撤一条还在盯的 ⇒ `{condition_id, status: 'cancelled'}` · 提交."""
    from src.core.time_utils import now_cn

    items: list[dict[str, str]] = []
    try:
        session_of(task_id)
    except DeskConditionError as e:
        items.append(_item("task_id", str(e)))
    w = str(why or "").strip()
    if len(w) < CANCEL_WHY_MIN_CHARS:
        items.append(
            _item("why", f"cancel_condition 必带 why(≥{CANCEL_WHY_MIN_CHARS} 字 · 为什么不要了)")
        )
    if items:
        raise _cond_error("撤条件拒收", items)
    n = now or now_cn()
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT status FROM desk_conditions WHERE id = %s", (int(condition_id),))
        r = cur.fetchone()
        if r is None:
            raise DeskConditionError(f"condition_id={condition_id} 没有这条登记")
        if r["status"] != "active":
            raise DeskConditionError(
                f"condition_id={condition_id} 已是 {r['status']}(只撤还在盯的)"
            )
        cur.execute(
            "UPDATE desk_conditions SET status = 'cancelled', closed_at = %s, cancel_why = %s, cancelled_by = %s "
            "WHERE id = %s",
            (n, w[:300], task_id, int(condition_id)),
        )
    conn.commit()
    return {"condition_id": int(condition_id), "status": "cancelled"}


def _hm(t: Any) -> str | None:
    return t.astimezone(_CN_TZ).strftime("%H:%M") if isinstance(t, datetime) else None


def _shape(r: dict[str, Any]) -> dict[str, Any]:
    cond = r.get("cond") or {}
    return {
        "condition_id": int(r["id"]),
        "trade_date": str(r["trade_date"]),
        "session": r["session"],
        "task_id": r["task_id"],
        "source": r["source"],
        "source_ref": r.get("source_ref"),
        "target": {"kind": r["target_kind"], "key": r["target_key"]},
        "metric": r["metric"],
        "op": r["op"],
        "value": r.get("value"),
        "text": cond.get("text"),
        "cond": cond,
        "valid_until": _hm(r.get("valid_until")),
        "valid_until_at": r.get("valid_until"),
        "on_met": r["on_met"],
        "words": r["words"],
        "status": r["status"],
        "created_at": r.get("created_at"),
        "checked_tick_ts": r.get("checked_tick_ts"),
        "met_at": r.get("met_at"),
        "met_tick_ts": r.get("met_tick_ts"),
        "met_value": r.get("met_value"),
        "event_id": r.get("event_id"),
        "closed_at": r.get("closed_at"),
        "cancel_why": r.get("cancel_why"),
    }


def of_day(conn: Any, d: date) -> list[dict[str, Any]]:
    """这一天全部登记的条件(`query_battle_plan().conditions`)⇒
    `[{condition_id, session, task_id, source, source_ref, target:{kind,key}, metric, op, value, text, valid_until, on_met, words,
       status, created_at, met_at, met_tick_ts, met_value, event_id, closed_at, cancel_why}]`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM desk_conditions WHERE trade_date = %s ORDER BY id", (d,))
        return [_shape(dict(r)) for r in cur.fetchall()]


def active(conn: Any, d: date, now: datetime) -> list[dict[str, Any]]:
    """此刻还在盯的(`status='active'`)· 形状同 `of_day`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM desk_conditions WHERE trade_date = %s AND status = 'active' AND created_at <= %s ORDER BY id",
            (d, now),
        )
        return [_shape(dict(r)) for r in cur.fetchall()]


__all__ = [
    "CANCEL_WHY_MIN_CHARS",
    "CONDITION_TASK_ID",
    "EVENT_CONDITION_MET",
    "ON_MET_MIN_CHARS",
    "SESSION_END",
    "SESSION_OF_TASK",
    "SOURCES",
    "STATUSES",
    "TARGET_KEY_PREFIX",
    "TARGET_KINDS",
    "TARGET_PREFIXES",
    "VALID_UNTIL_LATEST",
    "WORDS_MIN_CHARS",
    "COND_FIX",
    "DeskConditionError",
    "active",
    "cancel",
    "compile_cond",
    "compile_cond_items",
    "of_day",
    "register",
    "session_of",
]
