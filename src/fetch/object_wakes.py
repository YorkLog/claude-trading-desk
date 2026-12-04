"""对象级的四类叫醒(包 B2 第二段 · 派工单 B2-6 / 跷跷板 · 0-LLM · 只读 · 截至 as_of)

线脉搏的构建函数(`line_pulse.build_line_events`)每一拍另调这里,把四类对象级事件并进同一批叫醒事件(同一把去重 · 同一个落库):

| 事件 | 判什么(机器)| 对谁 | 去重 |
|---|---|---|---|
| `state_rejudge` | 包 B1 落的重判事实行(`object_rejudge_facts` · 模型裁过的对象封板归零 / 龙头跌停 / 新硬事实)| 每一行(只有被裁过的才有行 ⇒ 没被裁的对象机器初判自己会变 · 不发)| 一行一次 |
| `line_state_initial` | 机器初判「派发确认」而没有有效的模型裁定(`line_state_ruling.unruled_machine_states`)| 只对持仓所在对象 ∪ 打法表点名的对象 | 同一对象同一次进入一天一次(机器初判出去再进来 = 再发)|
| `review_point` | 夜里判断栏的线卡 `weak_if` · 票卡 `review_point` 在这一拍成立(夜里结算同一个 `night_settlement.evaluate`)| 只对持仓 ∪ 打法表点名的对象(线卡认对象键 · 票卡认码)| 同一对象同一条条件一天一次 |
| `seesaw_flip` | 跷跷板对这一拍强弱差换了符号且变化 ≥ 门槛(`seesaw_pairs.live_spread` · 门槛 `rolling_thresholds.current('seesaw.flip_change_pp')`)| 每一对 · 小翻转不出行(只进定时一页的跷跷板一格)| 同一对一拍一次 |

全部必答(`line_pulse.MUST_ANSWER_EVENTS`)· 只带读数 · 不是指令(红线 8)。任何一段读不到 ⇒ 那一段不出并写 `notes`(不当没有)。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

_CN = timezone(timedelta(hours=8))

#: 跷跷板「大翻转」的强弱差变化门槛(百分点 · 滚动键 `seesaw.flip_change_pp` 的缺省)· ③ 初值:11-24 ~ 11-26 线表两两成员涨幅中位
#:   5 分钟变化的分布 p95 = 1.57 个百分点(12.9 万对拍 · 只读口现查)⇒ 取 1.5:翻了符号且一拍里挪了这么多才必答,其余只进定时一页
SEESAW_FLIP_CHANGE_PP = 1.5
SEESAW_FLIP_KEY = "seesaw.flip_change_pp"
#: 机器初判里要裁状态的那几种(派工单 B2-6.2 · 只有派发确认要先裁:它默认拦买入)
INITIAL_STATES: tuple[str, ...] = ("distribution",)

TRIGGER_CN: dict[str, str] = {
    "sealed_zero": "封板归零",
    "leader_limit_down": "龙头跌停",
    "new_hard_fact": "新硬事实公告",
}
STATE_CN: dict[str, str] = {
    "normal": "正常",
    "pending_split": "待分流",
    "distribution": "派发确认",
    "reaccumulate": "再吸筹",
}
OBJECT_KIND_OF: dict[str, str] = {"reason": "line", "cluster": "cluster", "board": "board"}


def _aware(t: Any) -> datetime | None:
    if isinstance(t, str):
        try:
            t = datetime.fromisoformat(t)
        except ValueError:
            return None
    if not isinstance(t, datetime):
        return None
    return t.replace(tzinfo=_CN) if t.tzinfo is None else t.astimezone(_CN)


def kind_of(key: str) -> str:
    """对象键 → 事件对象的 kind(`reason:` ⇒ line · `cluster:` · `board:` · 6 位码 ⇒ stock)."""
    k = str(key or "")
    if ":" in k:
        return OBJECT_KIND_OF.get(k.split(":", 1)[0], "line")
    return "stock"


def _try(conn: Any, notes: list[str], label: str, fn: Callable[[], Any], default: Any) -> Any:
    try:
        with conn.transaction():
            return fn()
    except Exception as e:  # noqa: BLE001 · 一段读不到只少这一段(写进 notes)
        notes.append(f"{label}读不到({type(e).__name__}: {e!s:.80})")
        return default


def _ev(
    event: str,
    tick: datetime,
    key: str,
    name: str | None,
    summary: str,
    *,
    dedupe: str,
    trigger: Mapping[str, Any],
    codes: Sequence[str] = (),
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """构建函数里的一条事件(`line_pulse.wake_event` 认的形状 · 摘要现成 · 去重键另给)."""
    return {
        "event": event,
        "tick_ts": tick,
        "row": {},
        "trigger": dict(trigger),
        "object": {"kind": kind_of(key), "key": key, "name": name or key},
        "front": [{"code": str(c)} for c in codes if c],
        "etf_pulse": False,
        "scope": [],
        "summary_text": summary,
        "dedupe": dedupe,
        "wake_extra": dict(extra or {}),
    }


# ── 状态重判 ────────────────────────────────────────────────────────────


# rule:judge.machine_initial_model_final
def rejudge_wakes(conn: Any, d: date, as_of: datetime, notes: list[str]) -> list[dict[str, Any]]:
    """重判事实行 ⇒ 每行一条 `state_rejudge`(只读 · 包 B1 `line_state_ruling.rejudge_facts`)."""
    from src.db.line_state_ruling import rejudge_facts

    rows = rejudge_facts(conn, d)
    t = _aware(as_of) or as_of
    out: list[dict[str, Any]] = []
    for r in rows:
        at = _aware(r.get("fact_at")) or _aware(
            r.get("created_at")
        )  # 事实那一拍(回放按拍认 · 不按落库钟)
        if at is None or at > t:
            continue
        key = str(r.get("object_key") or "")
        trig = str(r.get("trigger") or "")
        kind = str(r.get("ruling_kind") or "")
        detail = dict(r.get("detail") or {})
        who = detail.get("ruled_by") or "模型"
        what = {"state": "状态", "home": "归属", "role": "角色"}.get(kind, kind)
        code = r.get("code")
        summary = (
            f"{key}{(' · ' + str(code)) if code else ''}:{who}裁过的{what}遇到写明的新硬事实「{TRIGGER_CN.get(trig, trig)}」"
            f"(@{at:%H:%M})—— 重判一次(维持也要写读数)· 除这类事实外机器不改你的裁定"
        )
        out.append(
            _ev(
                "state_rejudge",
                at,
                key,
                None,
                summary,
                dedupe=f"state_rejudge|fact#{r['id']}",
                trigger={
                    "fact_id": r["id"],
                    "trigger": trig,
                    "ruling_kind": kind,
                    "ruling_id": r.get("ruling_id"),
                    "code": code,
                    "fact_at": str(r.get("fact_at")),
                    "detail": detail,
                },
                codes=[code] if code else [],
                extra={
                    "rejudge": {
                        "trigger": trig,
                        "ruling_kind": kind,
                        "ruling_id": r.get("ruling_id"),
                    }
                },
            )
        )
    return out


# ── 机器初判派发确认 · 先裁状态 ───────────────────────────────────────────


_SQL_STATE_RUN = """
SELECT tick_ts, machine_state FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND line_key = %(k)s AND tick_ts <= %(t)s
 ORDER BY tick_ts DESC
"""


def run_start(rows: Sequence[Mapping[str, Any]], state: str) -> datetime | None:
    """这个对象当下这一段机器初判 `state` 从哪一拍起(纯函数 · rows 新 → 旧)· 最新一拍不是这个状态 ⇒ None."""
    start: datetime | None = None
    for r in rows:
        if str(r.get("machine_state")) != state:
            break
        start = _aware(r.get("tick_ts"))
    return start


# rule:judge.machine_initial_model_final
# rule:gates.default_block_overridable
def initial_state_wakes(
    conn: Any, d: date, as_of: datetime, scope_keys: Iterable[str], notes: list[str]
) -> list[dict[str, Any]]:
    """持仓所在对象 ∪ 打法表点名的对象里,机器初判派发确认而没有有效模型裁定的 ⇒ 每个对象每一段一条 `line_state_initial`.

    去重键 = 对象 + 这一段从哪一拍起(机器初判出去再进来 = 新的一段 = 再发;同一段里对象后来才进范围〔如盘中刚买〕也只发一次)。"""
    from src.db.line_state_ruling import unruled_machine_states

    want = {str(k) for k in scope_keys if k}
    if not want:
        return []
    t = _aware(as_of) or as_of
    rows = unruled_machine_states(conn, d, t, INITIAL_STATES)
    out: list[dict[str, Any]] = []
    for r in rows:
        key = str(r.get("object_key") or "")
        if key not in want:
            continue
        st = str(r.get("machine_state"))
        tick = _aware(r.get("tick_ts")) or t
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_STATE_RUN, {"d": d, "k": key, "t": t})
            since = run_start([dict(x) for x in cur.fetchall()], st) or tick
        basis = dict(r.get("machine_basis") or {})
        classes = [
            str(c.get("class")) for c in basis.get("classes") or [] if isinstance(c, Mapping)
        ]
        from src.core.quick_check import BOARD_DISTRIBUTION_MUST_READING, distribution_must_answer

        # 🔴 12-03 B-14:板块派发确认是必答读数(不拦 · 买归这块板的票第 ① 行写 line.distribution_ack);题材簇 / 原因词线照旧默认拦
        tail_cn = (
            f"{BOARD_DISTRIBUTION_MUST_READING}(不拦 · 买的话第 ① 行写 line.distribution_ack)"
            if distribution_must_answer(key)
            else "派发确认默认拦买入"
        )
        summary = (
            f"{r.get('name') or key}({key})机器初判「{STATE_CN.get(st, st)}」"
            f"(这一段 {since:%H:%M} 起 · 成立的类 {' / '.join(classes) or '缺'})而你与研判场都没裁过 —— 先裁状态"
            f"(record_line_ruling · 同意或改判 · ≥2 条读数)· {tail_cn}"
        )
        out.append(
            _ev(
                "line_state_initial",
                tick,
                key,
                r.get("name"),
                summary,
                dedupe=f"line_state_initial|{key}|{since.isoformat()}",
                trigger={"machine_state": st, "since": since.isoformat(), "machine_basis": basis},
            )
        )
    return out


# ── 夜里写的条件到了(复核点)────────────────────────────────────────────


def _conds_of(j: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = dict(j.get("fields") or {})
    if j.get("kind") == "line":
        return [("weak_if", dict(c)) for c in f.get("weak_if") or [] if isinstance(c, Mapping)]
    conds = f.get("review_point") or f.get("dead_line") or []
    return [("review_point", dict(c)) for c in conds if isinstance(c, Mapping)]


# rule:night.review_point
def review_point_wakes(
    conn: Any,
    d: date,
    as_of: datetime,
    *,
    scope_keys: Iterable[str],
    scope_codes: Iterable[str],
    notes: list[str],
) -> list[dict[str, Any]]:
    """夜里判断栏的线卡 `weak_if` / 票卡复核点在这一拍成立(只对持仓 ∪ 打法表点名的)⇒ 每条条件一条 `review_point`(带回原句).

    判法 = 夜里结算那一个 `night_settlement.evaluate`(对截至 as_of 的行判 · 写了 `@HH:MM` 的条件到了那一刻才判)。"""
    from src.db.card_judgement import list_judgements
    from src.fetch.night_settlement import MET, evaluate

    keys = {str(k) for k in scope_keys if k}
    codes = {str(c) for c in scope_codes if c}
    if not keys and not codes:
        return []
    js = list_judgements(conn, service_date=d, as_of=as_of)
    js = [
        j
        for j in js
        if (j.get("kind") == "line" and str(j.get("object_key")) in keys)
        or (j.get("kind") == "stock" and str(j.get("object_key")) in codes)
    ]
    if not js:
        return []
    t = _aware(as_of) or as_of
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT tick_ts FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' AND tick_ts <= %s",
            (d, t),
        )
        grid = [_aware(r["tick_ts"]) for r in cur.fetchall()]
        cur.execute(
            "SELECT DISTINCT tick_ts FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s",
            (d, t),
        )
        mgrid = [_aware(r["tick_ts"]) for r in cur.fetchall()]
        lkeys = sorted(
            {str(j["object_key"]) for j in js if j["kind"] == "line"}
            | {
                str((j.get("fields") or {}).get("line_key"))
                for j in js
                if j["kind"] == "stock" and (j.get("fields") or {}).get("line_key")
            }
        )
        cur.execute(
            "SELECT * FROM line_tick_5min WHERE trade_date = %s AND tick_ts <= %s AND line_key = ANY(%s) ORDER BY tick_ts",
            (d, t, lkeys),
        )
        lrows: dict[str, list[dict[str, Any]]] = {}
        for r in cur.fetchall():
            lrows.setdefault(str(r["line_key"]), []).append(dict(r))
        scodes = sorted({str(j["object_key"]) for j in js if j["kind"] == "stock"})
        cur.execute(
            "SELECT * FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s AND code = ANY(%s) ORDER BY tick_ts",
            (d, t, scodes),
        )
        mrows: dict[str, list[dict[str, Any]]] = {}
        for r in cur.fetchall():
            mrows.setdefault(str(r["code"]), []).append(dict(r))
        if scodes:  # 成员表没有竞价那一拍 ⇒ 票的条件写 `@09:25` 时拿全市场快照的竞价行顶上(与夜里结算同一取法)
            cur.execute(
                "SELECT DISTINCT ON (code) code, tick_ts, 'auction' AS tick_kind, pct_change "
                "FROM market_snapshot_5min WHERE trade_date = %s AND code = ANY(%s) AND tick_kind = 'auction' "
                "ORDER BY code, tick_ts DESC",
                (d, scodes),
            )
            for r in cur.fetchall():
                mrows.setdefault(str(r["code"]), []).insert(0, dict(r))
    hm = f"{t:%H:%M}"
    out: list[dict[str, Any]] = []
    for j in js:
        obj = str(j["object_key"])
        for i, (name, c) in enumerate(_conds_of(j)):
            at = str(c.get("at") or "")
            if at and at > hm:
                continue  # 写了时点的条件到了那一刻才判(不提前判)
            if j["kind"] == "line" or str(c.get("key", "")).startswith("line."):
                lk = (
                    obj
                    if j["kind"] == "line"
                    else str((j.get("fields") or {}).get("line_key") or "")
                )
                rows, g = lrows.get(lk, []), grid
            else:
                rows, g = mrows.get(obj, []), mgrid
            try:
                e = evaluate(c, rows, [x for x in g if x is not None], d)
            except Exception as ex:  # noqa: BLE001 · 一条条件判不了只少这一条
                notes.append(f"复核点 {obj} 第 {i + 1} 条判不了({type(ex).__name__})")
                continue
            if e.get("result") != MET:
                continue
            what = "怎样算坏" if name == "weak_if" else "复核点"
            summary = (
                f"夜里写的「{what}」成立:{obj} ·「{c.get('text') or c.get('key')}」"
                f"(@{str(e.get('tick') or '')[11:16]} 值 {e.get('value')})—— 重判,不是到了就弃:"
                "引当下读数答这个对象 / 这只票此刻还成不成立(继续做 = 买或登记条件 · 放弃 = 放过并写读数)"
            )
            out.append(
                _ev(
                    "review_point",
                    _aware(e.get("tick")) or t,
                    obj,
                    None,
                    summary,
                    dedupe=f"review_point|{obj}|{name}#{i}",
                    trigger={
                        "field": name,
                        "index": i,
                        "text": c.get("text"),
                        "cond": c,
                        "result": e,
                        "by_task": j.get("by_task"),
                        "written_at": str(j.get("written_at")),
                    },
                    codes=[obj] if j["kind"] == "stock" else [],
                    extra={"night_words": c.get("text"), "field": name},
                )
            )
            lk_card = str((j.get("fields") or {}).get("line_key") or "")
            if j["kind"] == "stock" and lk_card:
                out[-1]["object"]["line_key"] = lk_card
    return out


# ── 跷跷板大翻转 ────────────────────────────────────────────────────────


_SQL_FLIP_SAMPLE = """
SELECT line_key, tick_ts, member_pct_median FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND line_key = ANY(%(keys)s) AND member_pct_median IS NOT NULL
 ORDER BY tick_ts
"""


def sample_flip_change(conn: Any, d: date) -> dict[str, list[float]]:
    """滚动门槛 `seesaw.flip_change_pp` 的当天样本(登记待主会话接进 `rolling_thresholds._SAMPLERS`)⇒ `{'': [|Δ强弱差|…]}`:
    当晚跷跷板表里每一对 · 当天相邻两个常规拍两边都有成员涨幅中位时,强弱差一拍的变化绝对值(对 × 拍)."""
    from src.fetch.seesaw_pairs import latest_pairs

    pairs = latest_pairs(conn, d)
    if not pairs:
        return {"": []}
    keys = sorted({str(p["a_key"]) for p in pairs} | {str(p["b_key"]) for p in pairs})
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_FLIP_SAMPLE, {"d": d, "keys": keys})
        rows = cur.fetchall()
    by: dict[Any, dict[str, float]] = {}
    for r in rows:
        by.setdefault(r["tick_ts"], {})[str(r["line_key"])] = float(r["member_pct_median"])
    ticks = sorted(by)
    out: list[float] = []
    for p in pairs:
        a, b = str(p["a_key"]), str(p["b_key"])
        prev: float | None = None
        for t in ticks:
            v = by[t]
            cur_sp = (v[a] - v[b]) if (a in v and b in v) else None
            if cur_sp is not None and prev is not None:
                out.append(round(abs(cur_sp - prev), 4))
            prev = cur_sp
    return {"": out}


def flip_threshold(conn: Any, as_of: datetime) -> float:
    """大翻转门槛(百分点)· 滚动键读不到 ⇒ 缺省 `SEESAW_FLIP_CHANGE_PP`."""
    from src.analytics.rolling_thresholds import current

    return float(current(SEESAW_FLIP_KEY, SEESAW_FLIP_CHANGE_PP, conn=conn, as_of=as_of))


# rule:seesaw.rolling_pairs
def is_big_flip(row: Mapping[str, Any], threshold: float) -> bool:
    """这一对这一拍算不算大翻转(纯函数):换了符号 ∧ 强弱差一拍里挪了 ≥ 门槛."""
    ch = row.get("change")
    if not row.get("flipped") or ch is None:
        return False
    try:
        return abs(float(ch)) >= float(threshold)
    except (TypeError, ValueError):
        return False


# rule:seesaw.rolling_pairs
def seesaw_wakes(conn: Any, d: date, as_of: datetime, notes: list[str]) -> list[dict[str, Any]]:
    """跷跷板对这一拍大翻转 ⇒ 每对一条 `seesaw_flip`(小翻转不出行 · 只进定时一页)."""
    from src.fetch.seesaw_pairs import live_spread

    rows = live_spread(conn, as_of)
    if not rows:
        return []
    thr = _try(
        conn, notes, "跷跷板门槛", lambda: flip_threshold(conn, as_of), SEESAW_FLIP_CHANGE_PP
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        if not is_big_flip(r, thr):
            continue
        tick = _aware(r.get("tick_ts")) or _aware(as_of) or as_of
        a, b = str(r["a_key"]), str(r["b_key"])
        up = a if float(r.get("spread") or 0) > 0 else b
        summary = (
            f"跷跷板 {r.get('a_name') or a}↔{r.get('b_name') or b} 强弱差 {float(r.get('prev_spread') or 0):+.2f} → "
            f"{float(r.get('spread') or 0):+.2f}(一拍挪 {float(r.get('change') or 0):+.2f} 个百分点 ≥ {thr:g})· 钱往 {up} 那头迁"
            f"({'反向对' if r.get('direction') == 'opposite' else '同向组'} · 近 20 日相关 {r.get('corr20')})—— "
            "持仓在退的那一头 ⇒ 核卖出条款;另一头有没有买点(逆向账 · 必答砸的是情绪还是逻辑)"
        )
        out.append(
            _ev(
                "seesaw_flip",
                tick,
                f"{a}|{b}",
                f"{r.get('a_name') or a}↔{r.get('b_name') or b}",
                summary,
                dedupe=f"seesaw_flip|{a}|{b}|{tick.isoformat()}",
                trigger={
                    k: r.get(k)
                    for k in ("spread", "prev_spread", "change", "direction", "corr20", "corr120")
                }
                | {"threshold": thr, "a_key": a, "b_key": b},
                extra={"pair": {"a_key": a, "b_key": b}},
            )
        )
        # 跷跷板对不是线键:对象类记 seesaw · 放过账要的线键记钱迁去的那一头(事件号才是这条事件的身份)
        out[-1]["object"].update({"kind": "seesaw", "line_key": up})
    return out


def collect(
    conn: Any,
    d: date,
    as_of: datetime,
    *,
    scope_keys: Iterable[str],
    scope_codes: Iterable[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """一拍的四类对象级事件(线脉搏构建函数调这一个)⇒ (事件, notes)· 每一段各自一个保存点(一段读不到只少这一段)."""
    notes: list[str] = []
    keys, codes = list(scope_keys), list(scope_codes)
    out: list[dict[str, Any]] = []
    for label, fn in (
        ("状态重判", lambda: rejudge_wakes(conn, d, as_of, notes)),
        ("机器初判", lambda: initial_state_wakes(conn, d, as_of, keys, notes)),
        (
            "复核点",
            lambda: review_point_wakes(
                conn, d, as_of, scope_keys=keys, scope_codes=codes, notes=notes
            ),
        ),
        ("跷跷板", lambda: seesaw_wakes(conn, d, as_of, notes)),
    ):
        out.extend(_try(conn, notes, label, fn, []))
    return out, notes


__all__ = [
    "INITIAL_STATES",
    "SEESAW_FLIP_CHANGE_PP",
    "SEESAW_FLIP_KEY",
    "collect",
    "flip_threshold",
    "initial_state_wakes",
    "is_big_flip",
    "kind_of",
    "rejudge_wakes",
    "review_point_wakes",
    "run_start",
    "sample_flip_change",
    "seesaw_wakes",
]
