"""巡检「上一拍以来变了什么」+ 线强度 + 各线还开着的前排 + 宽基 / 线 ETF 必填行(作战台设计 C4 / C5 · 0-LLM · 只读).

## 为什么

巡检拍子密了(关键窗 5 分钟 · 其余 10 分钟 · `scripts/desk/desk_events.PATROL_HM`)而每拍要更短 ⇒ 机器先算好「上一拍以来变了什么」,
执行官只读变化。🔴 W2b(DEC-338 · 2026-11-23):视图去掉「在不在买区」与「09:26 确认表」两样(随夜里买单与确认表退),
线的状态读 `line_tick_5min`(W2a 写 · 一个事实一个出处),前排读 `line_member_tick`:

| 变化 | 判据(上一拍视图 → 这一拍视图)|
|---|---|
| 新线 | `line_tick_5min` 这一拍有、上一拍没有的线 |
| 线状态变化 | 封板家数变动 ≥ `LINE_N_UP_DELTA` 或线状态(正常 / 待分流 / 派发确认)变了 · 数不出照印「缺」 |
| 成员表前排变化 | 某条线里还开着(开着 / 回封窗)的前三只换了人 |
| 宽基 / 线 ETF 异动 | 宽基脉搏新事件 · 盯盘面里 ETF 涨幅较上一拍变动 ≥ `ETF_MOVE_PP` 个百分点 |

另三行每拍必印:
- **线强度**:盯盘面里每条线成员的分钟涨幅分布(分钟盯盘的涨幅 × 成员表的归属)—— 成员数 · 中位 · ≥+5% · 涨停 · 跌 >3%;
- **各线还开着的前排**:成员表最新一拍每条线还开着的前三只(角色 · 涨幅 · 距涨停);
- **宽基 / 线 ETF**:宽基脉搏最近一拍原样一句 + 线 ETF 两样读数(没有 ⇒ 退回盯盘面里 ETF 的涨幅)。

视图存在作战台事件流的状态文件里(`scripts/desk/desk_events.py` · 上一拍那一份),本模块不写库、不判断、不下单(红线 8)。
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 线封板家数较上一拍变动多少家算「线状态变化」(线 15 分钟扩散 / 分歧的门槛同为 2 家 · 同一把尺)
LINE_N_UP_DELTA = 2
#: ETF 涨幅较上一拍变动多少个百分点算异动(宽基 5 分钟 |涨跌| P75 约 0.3% · 两拍间 1pp 已是明显异动 · 逻辑初值)
ETF_MOVE_PP = 1.0
#: 线强度里「大涨」的门槛(%)
LINE_STRONG_PCT = 5.0
#: 线强度里「跌」的门槛(%)
LINE_WEAK_PCT = -3.0
#: 线强度至少几只成员有读数才印(太少只是个股)
LINE_MIN_MEMBERS = 3
#: 每条线印 / 比几只「还开着的前排」
FRONT_N = 3
#: 「还开着」= 成员表可买性(`line_member_tick.buyability`)是这两样
OPEN_STATES = frozenset({"open", "reseal_window"})

_SQL_MINUTE = (
    "SELECT data_layer->'per_code' AS p, created_at FROM intraday_analysis WHERE task_id = 'minute_watch' "
    "AND category = 'summary' AND date = %s AND created_at <= %s ORDER BY id DESC LIMIT 1"
)
#: 🔴 包 B2 第二段:线表一拍里住着三类对象(原因词线 · 题材簇 · 板块 · 包 B1 迁移 0347)⇒ 三类都读、名字前标类(簇 / 板块的
#:   封板家数是成员线的合并 · 不标类会读成两条独立的线)· 前排按成员表的归属线(原因词线)排,簇 / 板块不出前排
_SQL_LINES = """
SELECT DISTINCT ON (line_key) line_key, line_name, object_kind, tick_ts, n_members, n_sealed, n_broken,
       member_pct_median, member_up_share, line_state
  FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' AND tick_ts <= %s
 ORDER BY line_key, tick_ts DESC
"""
#: 对象类 → 名字前的标(原因词线不加)
KIND_TAG: dict[str, str] = {"reason": "", "cluster": "〔簇〕", "board": "〔板块〕"}


# rule:desk.patrol_cadence
def object_name(r: Mapping[str, Any]) -> str:
    """线表一行 → 印出来的名字(纯函数 · 簇 / 板块前标类)."""
    tag = KIND_TAG.get(str(r.get("object_kind") or "reason"), "")
    return f"{tag}{r.get('line_name') or r.get('line_key')}"


_SQL_MEMBERS = """
SELECT code, line_key, role, buyability, pct_change, dist_to_limit_pct, seal_rank FROM line_member_tick
 WHERE trade_date = %s
   AND tick_ts = (SELECT max(tick_ts) FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s)
"""
_SQL_BROAD_EVENTS = (
    "SELECT id, analysis_layer->>'state' AS st, left(analysis_layer->>'summary', 120) AS s FROM intraday_analysis "
    "WHERE task_id = 'broad_pulse' AND category = 'anomaly' AND date = %s AND id > %s ORDER BY id"
)
_SQL_BROAD_LINE = (
    "SELECT analysis_layer->>'line' AS line, analysis_layer->>'line_etf_line' AS line_etf "
    "FROM intraday_analysis WHERE task_id = 'broad_pulse' "
    "AND category = 'summary' AND date = %s ORDER BY id DESC LIMIT 1"
)

_ROLE_ORDER = {"leader": 0, "front": 1, "core": 2, "follower": 3, "unknown": 4}
_ROLE_CN = {"leader": "龙头", "front": "前排", "core": "中军", "follower": "补涨", "unknown": ""}
_STATE_CN = {
    "ok": "正常",
    "pending_split": "待分流",
    "distribute_confirmed": "派发确认",
    "unknown": "判不出",
}


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _i(v: Any) -> int | None:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


def open_fronts(
    members: Sequence[Mapping[str, Any]], n: int = FRONT_N
) -> dict[str, list[dict[str, Any]]]:
    """成员表一拍 → 每条线还开着的前 n 只(纯函数):角色(龙头 → 前排 → 中军 → 补涨)→ 首封名次 → 涨幅."""
    by: dict[str, list[Mapping[str, Any]]] = {}
    for m in members:
        if m.get("line_key") and str(m.get("buyability") or "") in OPEN_STATES:
            by.setdefault(str(m["line_key"]), []).append(m)
    out: dict[str, list[dict[str, Any]]] = {}
    for lk, rows in by.items():
        rows = sorted(
            rows,
            key=lambda r: (
                _ROLE_ORDER.get(str(r.get("role") or "unknown"), 4),
                _i(r.get("seal_rank")) if _i(r.get("seal_rank")) is not None else 999,
                -(_f(r.get("pct_change")) or -999.0),
                str(r.get("code") or ""),
            ),
        )
        out[lk] = [
            {
                "code": str(r["code"]),
                "role": str(r.get("role") or "unknown"),
                "pct": _f(r.get("pct_change")),
                "to_limit": _f(r.get("dist_to_limit_pct")),
            }
            for r in rows[:n]
        ]
    return out


def build_view(
    *,
    per_code: Mapping[str, Mapping[str, Any]] | None,
    lines: Sequence[Mapping[str, Any]] | None,
    fronts: Mapping[str, Sequence[Mapping[str, Any]]] | None,
    broad_last_id: int,
) -> dict[str, Any]:
    """一拍的视图(纯函数 · 只放做差要用的东西 · 能进 JSON 状态文件)· 家数数不出 ⇒ None(不写 0)."""
    from src.core.board_rules import is_etf_code

    pc = dict(per_code or {})
    return {
        "lines": {
            str(r["line_key"]): {
                "name": object_name(r),
                "n_sealed": _i(r.get("n_sealed")),
                "line_state": str(r.get("line_state") or "unknown"),
            }
            for r in lines or []
        },
        "fronts": {str(k): [str(x["code"]) for x in v] for k, v in (fronts or {}).items()},
        "etf": {
            c: _f(v.get("pct"))
            for c, v in pc.items()
            if is_etf_code(c) and _f(v.get("pct")) is not None
        },
        "broad_last_id": int(broad_last_id),
    }


def _n(v: Any) -> str:
    return "缺" if v is None else str(v)


def diff_lines(
    prev: Mapping[str, Any] | None,
    cur: Mapping[str, Any],
    *,
    names: Mapping[str, str] | None = None,
    broad_events: Sequence[Mapping[str, Any]] | None = None,
) -> list[str]:
    """上一拍 → 这一拍变了什么(纯函数)· 上一拍缺 ⇒ 只报「首拍 · 无对照」."""
    nm = names or {}
    p = dict(prev or {})
    if not p:
        return ["首拍(无上一拍对照)"]
    out: list[str] = []
    pl, cl = p.get("lines") or {}, cur.get("lines") or {}
    new_lines = [k for k in cl if k not in pl]
    if new_lines:
        out.append(
            "新线:"
            + " · ".join(
                f"{cl[k].get('name') or k}(封 {_n(cl[k].get('n_sealed'))})" for k in new_lines
            )
        )
    moved: list[str] = []
    for k, v in cl.items():
        if k not in pl:
            continue
        a, b = pl[k].get("n_sealed"), v.get("n_sealed")
        sa, sb = pl[k].get("line_state"), v.get("line_state")
        jump = a is not None and b is not None and abs(int(b) - int(a)) >= LINE_N_UP_DELTA
        state_moved = sa != sb and sb not in (None, "unknown")
        if jump or state_moved:
            moved.append(
                f"{v.get('name') or k} 封 {_n(a)}→{_n(b)}"
                + (
                    f" · {_STATE_CN.get(str(sa), sa)}→{_STATE_CN.get(str(sb), sb)}"
                    if state_moved
                    else ""
                )
            )
    if moved:
        out.append("线状态变化:" + " ∣ ".join(moved))
    pf, cf = p.get("fronts") or {}, cur.get("fronts") or {}
    fr = [
        f"{(cl.get(k) or {}).get('name') or k} {' '.join(pf.get(k) or []) or '无'} → {' '.join(v) or '无'}"
        for k, v in cf.items()
        if k in pf and list(pf.get(k) or []) != list(v)
    ]
    if fr:
        out.append("成员表前排变化:" + " ∣ ".join(fr))
    pe, ce = p.get("etf") or {}, cur.get("etf") or {}
    etf_moves = [
        f"{c}{nm.get(c, '')} {pe[c]:+.2f}→{v:+.2f}%"
        for c, v in ce.items()
        if c in pe and pe[c] is not None and v is not None and abs(v - pe[c]) >= ETF_MOVE_PP
    ]
    be = [f"{e.get('st')}:{e.get('s')}" for e in broad_events or []]
    if be or etf_moves:
        out.append("宽基 / 线 ETF 异动:" + " ∣ ".join([*be, *etf_moves]))
    if not out:
        out.append("上一拍以来无变化")
    return out


def line_strength(
    per_code: Mapping[str, Mapping[str, Any]] | None,
    members: Sequence[Mapping[str, Any]] | None,
    names: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """线强度(纯函数 · C5):线成员 = 成员表这一拍归这条线的票;涨幅取分钟盯盘最新一拍 · 只算有分钟涨幅的 ·
    返 [{key, name, n, median, strong, limit_up, weak}] 按中位降序 · 成员有读数 < `LINE_MIN_MEMBERS` 的不印."""
    pc = dict(per_code or {})
    by: dict[str, set[str]] = {}
    for m in members or []:
        if m.get("line_key"):
            by.setdefault(str(m["line_key"]), set()).add(str(m["code"]))
    out: list[dict[str, Any]] = []
    for k, mem in by.items():
        rows = [pc[c] for c in mem if c in pc and _f(pc[c].get("pct")) is not None]
        if len(rows) < LINE_MIN_MEMBERS:
            continue
        pcts = [float(r["pct"]) for r in rows]
        lim = sum(
            1
            for r in rows
            if _f(r.get("price")) is not None
            and _f(r.get("limit_up")) is not None
            and float(r["price"]) >= float(r["limit_up"]) - 0.005
        )
        out.append(
            {
                "key": k,
                "name": (names or {}).get(k) or k,
                "n": len(rows),
                "median": round(statistics.median(pcts), 2),
                "strong": sum(1 for x in pcts if x >= LINE_STRONG_PCT),
                "limit_up": lim,
                "weak": sum(1 for x in pcts if x <= LINE_WEAK_PCT),
            }
        )
    out.sort(key=lambda r: (-r["median"], r["key"]))
    return out


def line_strength_text(rows: list[dict[str, Any]], *, at: str | None = None, limit: int = 8) -> str:
    """线强度一行(纯渲染)."""
    if not rows:
        return "READINGS 线强度(分钟盯盘 · 09:31 起):盯盘面里还没有成员 ≥3 只有读数的线"
    bits = [
        f"{r['name']} {r['n']} 只 中位 {r['median']:+.1f}% · ≥+5% {r['strong']} · 涨停 {r['limit_up']} · ≤−3% {r['weak']}"
        for r in rows[:limit]
    ]
    return f"READINGS 线强度(分钟盯盘{(' @' + at) if at else ''} · 成员分钟涨幅分布):" + " ∣ ".join(
        bits
    )


def fronts_text(
    fronts: Mapping[str, Sequence[Mapping[str, Any]]],
    names: Mapping[str, str],
    order: Sequence[str],
    *,
    limit: int = 8,
) -> str:
    """各线还开着的前排一行(纯渲染 · 读数不是指令)."""
    bits: list[str] = []
    for k in [*order, *sorted(set(fronts) - set(order))][:limit]:
        fs = fronts.get(k) or []
        if not fs:
            continue
        one = " ".join(
            f"{x['code']}{_ROLE_CN.get(str(x.get('role')), '')}"
            + (f"{float(x['pct']):+.1f}%" if x.get("pct") is not None else "")
            + (f"(距板 {float(x['to_limit']):.1f}%)" if x.get("to_limit") is not None else "")
            for x in fs
        )
        bits.append(f"{names.get(k) or k}:{one}")
    return "READINGS 各线还开着的前排(成员表最新一拍 · 读数不是指令):" + (" ∣ ".join(bits) or "无")


def broad_etf_text(
    broad_line: str | None,
    etf: Mapping[str, float | None],
    names: Mapping[str, str],
    line_etf_line: str | None = None,
) -> str:
    """宽基 / 线 ETF 必填行(纯渲染 · C4)· 线 ETF 段优先印宽基脉搏算的两样读数(5 分钟额 ÷ 20 日同时段 · 相对沪深300);
    宽基脉搏还没有线 ETF 段 ⇒ 退回盯盘面里 ETF 的涨幅."""
    head = f"READINGS 宽基 / 线 ETF(必填):{(broad_line or '宽基脉搏本日还没有读数')[:300]}"
    if line_etf_line:
        return f"{head} ∥ {line_etf_line[:400]}"
    e = " · ".join(f"{c}{names.get(c, '')} {v:+.2f}%" for c, v in etf.items() if v is not None)
    return head + (f" ∥ 线 ETF:{e}" if e else " ∥ 线 ETF:盯盘面里没有 ETF(映射表 / 行情缺)")


def _rows(conn: Any, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


# rule:desk.patrol_cadence
def patrol_delta(
    conn: Any, d: date, prev_view: Mapping[str, Any] | None, now: datetime | None = None
) -> tuple[list[str], dict[str, Any]]:
    """IO 包装:读这一拍的视图 → (要印的行, 这一拍视图)· 每段读失败只少那一段(各自保存点)· `now` 缺 ⇒ 北京此刻."""
    from src.core.time_utils import now_cn

    t = now or now_cn()
    errs: list[str] = []
    per_code: dict[str, Any] = {}
    at = None
    try:
        r = (_rows(conn, _SQL_MINUTE, (d, t)) or [{}])[0]
        per_code = dict(r.get("p") or {})
        at = r.get("created_at")
    except Exception as e:  # noqa: BLE001
        errs.append(f"分钟盯盘({type(e).__name__})")
    lines: list[dict[str, Any]] = []
    try:
        lines = _rows(conn, _SQL_LINES, (d, t))
    except Exception as e:  # noqa: BLE001
        errs.append(f"线表({type(e).__name__})")
    members: list[dict[str, Any]] = []
    try:
        members = _rows(conn, _SQL_MEMBERS, (d, d, t))
    except Exception as e:  # noqa: BLE001
        errs.append(f"成员表({type(e).__name__})")
    last_id = int((prev_view or {}).get("broad_last_id") or 0)
    events: list[dict[str, Any]] = []
    broad = None
    broad_le = None
    try:
        events = _rows(conn, _SQL_BROAD_EVENTS, (d, last_id))
        b = (_rows(conn, _SQL_BROAD_LINE, (d,)) or [{}])[0]
        broad, broad_le = b.get("line"), b.get("line_etf")
    except Exception as e:  # noqa: BLE001
        errs.append(f"宽基脉搏({type(e).__name__})")
    new_last = max([last_id, *[int(x["id"]) for x in events]])
    fronts = open_fronts(members)
    cur_view = build_view(per_code=per_code, lines=lines, fronts=fronts, broad_last_id=new_last)
    names = {str(c): str((v or {}).get("name") or "") for c, v in per_code.items()}
    line_names = {str(r["line_key"]): object_name(r) for r in lines}
    order = [
        str(r["line_key"])
        for r in sorted(
            lines,
            key=lambda r: (
                -(_i(r.get("n_sealed")) or 0) if _i(r.get("n_sealed")) is not None else 1,
                -(_f(r.get("member_pct_median")) or -999.0),
            ),
        )
    ]
    at_s = at.strftime("%H:%M") if at is not None and hasattr(at, "strftime") else None
    out = [
        "PATROL_DELTA 上一拍以来:"
        + " ‖ ".join(diff_lines(prev_view, cur_view, names=names, broad_events=events)),
        line_strength_text(line_strength(per_code, members, line_names), at=at_s),
        fronts_text(fronts, line_names, order),
        broad_etf_text(broad, cur_view["etf"], names, broad_le),
    ]
    if errs:
        out[0] += " · (没读成:" + " / ".join(errs) + ")"
    return out, cur_view


__all__ = [
    "ETF_MOVE_PP",
    "FRONT_N",
    "LINE_MIN_MEMBERS",
    "LINE_N_UP_DELTA",
    "broad_etf_text",
    "build_view",
    "diff_lines",
    "fronts_text",
    "line_strength",
    "line_strength_text",
    "open_fronts",
    "patrol_delta",
]
