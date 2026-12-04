"""盯盘面(重大修复 W2a 组 4 · W0-SPEC §1.4 下半 · §5 头两段 · DEC-338 · 0-LLM · 只读)—— 分钟盯盘 / 战术事件 / 竞价撤单率 / 尾盘 3 秒档同一个面.

## 面是什么(不由夜里的名单定)

**当下最强的 `STRONGEST_SURFACE_N` 条线的成员 ∪ 有持仓的线的成员 ∪ 持仓 ∪ 执行官当天点名的票**(`desk_watch_names`)
∪ 面里每一条线映射的行业 ETF(`config/etf_line_map.yaml` · 原先只取 DEC-338 已退役的授权线)。

- 「当下最强的若干条线」只有一个取法:`line_facts.strongest_lines`(按最新一拍 `n_sealed` 降序 · 同数按成员涨幅中位)。
- 面在读数作业每拍建成员表时就定了(`member_facts.build_member_ticks` 写 `line_member_tick`)⇒ 本模块的 `load_surface`
  只读**那一拍落下的成员表**(+ 此刻的持仓 / 点名 / 线 ETF),不每分钟重算一遍一票一源。
- 当天还没有成员表(盘前 · 竞价撤单率 09:15 ~ 09:20 · 16:30 给次日取数)⇒ 用最近一个交易日最后一拍的面,并在 notes 里写明。

## 退了的来源(W0-SPEC §6.1 · 先删后建)

🪦 已退役的来源(DEC-338):授权线成员 / 昨夜种子 / 盘中新线前排 / 冒头槽票与前排 / 研究方向席最强票 / 主线簇龙头 / 庭的观察票 / `market_state_daily.watch_breadth`
—— 这些都是夜里买单机器的面,随作战清单、梯队、冒头预案、线级授权一起已退役(`watch_breadth` 那一列 DEC-338 起停写 · 迁移 0343 · 本模块不再读)。

## 纪律

只读;读失败只少那一类并记进 `notes`(不拖垮盯盘一拍)。不判断、不下单(红线 8)。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

WHY_LINE_MEMBER = "盯盘面线成员(当下最强线 ∪ 持仓所在线)"
WHY_HOLDING = "持仓"
WHY_NAMED = "执行官点名"
WHY_LINE_ETF = "面里线对应 ETF"

_SQL_PULSE_SUMMARY = (
    "SELECT data_layer->'lines' AS lines, created_at FROM intraday_analysis WHERE task_id = 'line_pulse' "
    "AND category = 'summary' AND date = %(d)s ORDER BY id DESC LIMIT 1"
)
#: 当天截至 `now` 最近一拍的成员表(`now` 不给 ⇒ 当天最后一拍)
_SQL_MEMBER_TICK = """
SELECT max(tick_ts) AS t FROM line_member_tick
WHERE trade_date = %(d)s AND (%(t)s::timestamptz IS NULL OR tick_ts <= %(t)s::timestamptz)
"""
#: 当天还没有 ⇒ 最近一个更早交易日的最后一拍
_SQL_MEMBER_TICK_BEFORE = """
SELECT trade_date, max(tick_ts) AS t FROM line_member_tick
WHERE trade_date = (SELECT max(trade_date) FROM line_member_tick WHERE trade_date < %(d)s)
GROUP BY trade_date
"""
_SQL_MEMBER_ROWS = """
SELECT m.code, m.line_key, m.surface_reason, l.line_name
FROM line_member_tick m
LEFT JOIN line_tick_5min l ON l.trade_date = m.trade_date AND l.tick_ts = m.tick_ts AND l.line_key = m.line_key
WHERE m.trade_date = %(d)s AND m.tick_ts = %(tick)s
"""
_SQL_HOLDINGS = "SELECT code, name FROM holdings WHERE closed_at IS NULL AND COALESCE(direction, 'long') = 'long'"
_SQL_NAMED = "SELECT code, note FROM desk_watch_names WHERE trade_date = %(d)s"


def _add(
    out: dict[str, dict[str, Any]],
    code: Any,
    why: str,
    *,
    line_key: str | None = None,
    line_name: str | None = None,
) -> None:
    c = str(code or "").strip()
    if not c:
        return
    r = out.setdefault(c, {"why": [], "line_key": None, "line_name": None})
    if why not in r["why"]:
        r["why"].append(why)
    if line_key and not r.get("line_key"):
        r["line_key"] = line_key
        r["line_name"] = line_name


def line_etfs(
    lines: Mapping[str, Mapping[str, Any]] | None,
    etf_map: Mapping[str, Mapping[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """线 → 映射表里对应的行业 ETF(纯函数)· {etf: {line_key, line_name}}.

    🔴 W2a(W0-SPEC §1.4):对给进来的**每一条线**都取(原先只取授权线 `if not v.get("authorized"): continue` —— 已删)。
    线的题材键 = 键本身(规范键 `reason:<词>`)∪ 那一条的 `cluster_keys`(线脉搏摘要形状);`etf_map` = `src.core.etf_line_map.etf_map()`。"""
    out: dict[str, dict[str, Any]] = {}
    for k, v in (lines or {}).items():
        keys = {str(k)} | {str(x) for x in (v or {}).get("cluster_keys") or []}
        for code, e in (etf_map or {}).items():
            if keys & {str(x) for x in (e or {}).get("lines") or []}:
                out.setdefault(str(code), {"line_key": k, "line_name": (v or {}).get("name")})
    return out


def _etf_map() -> dict[str, dict[str, Any]]:
    """映射表读口(`src.core.etf_line_map` · 读失败 ⇒ 空 · 不猜)."""
    try:
        from src.core import etf_line_map as _m  # type: ignore[attr-defined,unused-ignore]

        return dict(_m.etf_map())
    except Exception:  # noqa: BLE001 · 模块未合入 / 文件缺 ⇒ 没有线 ETF
        return {}


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def pulse_lines_now(conn: Any, d: date) -> dict[str, dict[str, Any]]:
    """线脉搏最近一拍摘要 `data.lines`(今天 · 没跑过 ⇒ 空)· ⚠️ 留给后面的包删(W2b `minute_watch` / `broad_pulse` 还在 import)."""
    r = _rows(conn, _SQL_PULSE_SUMMARY, {"d": d})
    lines = (r[0].get("lines") if r else None) or {}
    return {str(k): dict(v) for k, v in lines.items() if isinstance(v, Mapping)}


def surface_from_rows(
    rows: list[dict[str, Any]],
    *,
    holdings: Mapping[str, Any],
    named: Mapping[str, Any],
    etf_map: Mapping[str, Mapping[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """成员表那一拍的行 + 此刻持仓 / 点名 + 面里每条线的 ETF ⇒ 面 {码: {why, line_key, line_name}}(纯函数)."""
    out: dict[str, dict[str, Any]] = {}
    face_lines: dict[str, dict[str, Any]] = {}
    for r in rows:
        lk = r.get("line_key")
        why = r.get("surface_reason")
        if why == "line":
            label = WHY_LINE_MEMBER
        elif why == "holding":
            label = WHY_HOLDING
        else:
            label = WHY_NAMED
        _add(out, r.get("code"), label, line_key=lk, line_name=r.get("line_name"))
        if lk:
            face_lines.setdefault(str(lk), {"name": r.get("line_name")})
    for c in holdings:
        _add(out, c, WHY_HOLDING)
    for c in named:
        _add(out, c, WHY_NAMED)
    for c, info in line_etfs(face_lines, etf_map).items():
        _add(out, c, WHY_LINE_ETF, line_key=info.get("line_key"), line_name=info.get("line_name"))
    return out


def load_surface(
    conn: Any, d: date, plan: Mapping[str, Any] | None = None, *, now: datetime | None = None
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """IO 包装:读 `d` 当天截至 `now` 最近一拍的成员表 + 此刻持仓 / 点名 + 线 ETF ⇒ (面, notes)· 每个来源读失败只少那一类.

    `plan` 不再读(W0-SPEC §5:面不由夜里的名单定 · 形参留着只为调用面不动)· 当天还没有成员表 ⇒ 最近一个交易日最后一拍(notes 写明)。"""
    del plan
    notes: list[str] = []
    rows: list[dict[str, Any]] = []
    try:
        got = _rows(conn, _SQL_MEMBER_TICK, {"d": d, "t": now})
        tick = (got[0] if got else {}).get("t")
        day = d
        if tick is None:
            prev = _rows(conn, _SQL_MEMBER_TICK_BEFORE, {"d": d})
            if prev:
                day, tick = prev[0]["trade_date"], prev[0]["t"]
                notes.append(f"{d} 还没有成员表 ⇒ 用 {day} 最后一拍({tick:%H:%M})的面")
            else:
                notes.append("成员表一拍都没有 ⇒ 面只有持仓与点名")
        if tick is not None:
            rows = _rows(conn, _SQL_MEMBER_ROWS, {"d": day, "tick": tick})
    except Exception as e:  # noqa: BLE001
        notes.append(f"成员表读不到({type(e).__name__})")
    holdings: dict[str, Any] = {}
    try:
        holdings = {str(r["code"]): r for r in _rows(conn, _SQL_HOLDINGS, {})}
    except Exception as e:  # noqa: BLE001
        notes.append(f"持仓读不到({type(e).__name__})")
    named: dict[str, Any] = {}
    try:
        named = {str(r["code"]): r for r in _rows(conn, _SQL_NAMED, {"d": d})}
    except Exception as e:  # noqa: BLE001
        notes.append(f"执行官点名读不到({type(e).__name__})")
    surf = surface_from_rows(rows, holdings=holdings, named=named, etf_map=_etf_map())
    for n in notes:
        logger.warning(f"watch_surface · {n}")
    return surf, notes


# ═════════════ 分钟级盯的那批票(读数作业 `line` 桶与 W2b 战术事件引擎的唯一取法 · 回修追加 ①)═════════════

#: 成员表这一拍那几格(线的那一段按角色序排要用)
_SQL_UNIVERSE_MEMBER_ROWS = """
SELECT code, line_key, role, seal_rank FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts = %(tick)s
"""


def minute_universe_parts(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """截至 `as_of` 的分钟级盯盘名单分三段(纯函数 · 只读 ≤ as_of 的行 · 不看墙钟 · 不缓存)⇒
    {holding: [码], named: [码], line: [码], tick_ts, notes}:

    - `holding` = 此刻还开着的多头持仓(`line_facts.holdings_asof` · 按码);
    - `named` = 执行官当天点名、写入 ≤ as_of 的票(`line_facts.named_asof` · 按码);
    - `line` = 当天 ≤ as_of 最近一拍「线 × 时刻」里最强的 `STRONGEST_SURFACE_N` 条线(`line_facts.strongest_lines` 同一个排序),
      每条线按角色序取前 `LINE_BUCKET_PER_LINE` 只(`member_facts.line_bucket_codes` · 龙头 → 前排 → 中军 → 其余按首封名次与成交额)·
      成员读同一拍的成员表;成交额用那一拍的逐票快照(过期 ⇒ 不用 · 与成员表构建同一条新鲜度规则)。
      当天 ≤ as_of 还没有线表那一拍 / 成员表那一拍没落 ⇒ 空(`notes` 写明)· 不拿昨天收盘的线顶替「此刻最强」。
    三段各自去重;同一只票在 `minute_universe` 里只出现在最靠前那一段。"""
    from src.db.market_snapshot import as_cn, snapshot_asof
    from src.fetch.line_facts import (
        STRONGEST_SURFACE_N,
        _f,
        holdings_asof,
        is_auction_tick,
        is_fresh,
        named_asof,
        strongest_lines,
    )
    from src.fetch.member_facts import line_bucket_codes

    t = as_cn(as_of)
    notes: list[str] = []
    out: dict[str, Any] = {"holding": [], "named": [], "line": [], "tick_ts": None, "notes": notes}
    out["holding"] = sorted(holdings_asof(conn, t))
    out["named"] = sorted(named_asof(conn, trade_date, t))
    top = strongest_lines(conn, trade_date, t, n=STRONGEST_SURFACE_N)
    if not top:
        notes.append(f"{trade_date} 截至 {t:%H:%M} 还没有线表那一拍 ⇒ 线那一段为空")
        return out
    tick = top[0]["tick_ts"]
    out["tick_ts"] = tick
    rows = _rows(conn, _SQL_UNIVERSE_MEMBER_ROWS, {"d": trade_date, "tick": tick})
    if not rows:
        notes.append(f"线表 {as_cn(tick):%H:%M} 那一拍没有成员表 ⇒ 线那一段为空")
        return out
    codes = sorted({str(r["code"]) for r in rows})
    kind = "auction" if is_auction_tick(as_cn(tick)) else "regular"  # 与成员表构建读同一份快照
    msnap = snapshot_asof(conn, trade_date, as_cn(tick), codes, tick_kind=kind)
    fresh = bool(msnap.get("rows")) and is_fresh(msnap.get("tick_ts"), as_cn(tick))
    quotes = msnap.get("rows") or {}
    amounts = {c: _f((quotes.get(c) or {}).get("amount")) if fresh else None for c in codes}
    out["line"] = line_bucket_codes(rows, [str(r["line_key"]) for r in top], amounts)
    return out


def minute_universe(conn: Any, trade_date: date, as_of: datetime) -> list[str]:
    """截至 `as_of` 要按分钟盯的票(纯函数 · 去重 · 顺序 = 持仓 → 点名 → 各线按强弱序)= 最强 10 条线每条按角色序前 8 只
    ∪ 持仓 ∪ 执行官点名(`minute_universe_parts` 三段按序拼起来去重)。读数作业的 `line` 桶与 W2b 的战术事件引擎都只认它。"""
    p = minute_universe_parts(conn, trade_date, as_of)
    return list(dict.fromkeys([*p["holding"], *p["named"], *p["line"]]))


def surface_line_members(surf: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """面 → 战术事件 `build_roles(line_members=…)` 的形状({code: {line_key, line_name, surface}})· ⚠️ W2b `tactic_events` 在 import."""
    return {
        c: {"line_key": v.get("line_key"), "line_name": v.get("line_name"), "surface": v.get("why")}
        for c, v in surf.items()
    }


# 🪦 DEC-338 最后一轮清扫:旧盯盘面 `build_surface`(授权线成员 / 昨夜种子 / 盘中新线前排 / 冒头槽 / 研究方向席 / 主线簇龙头 /
#    庭观察票)· 已删的盯盘宽度空壳 `watch_breadth` · 只给它用的 `match_pulse_line` 与常量(`SURFACE_FRONT_N` / `WATCH_BREADTH_DEFAULT` /
#    旧 `WHY_*`)没有生产调用方,连登记表执行点一起删;面由上面的 `load_surface` 定。


__all__ = [
    "minute_universe",
    "minute_universe_parts",
    "WHY_HOLDING",
    "WHY_LINE_ETF",
    "WHY_LINE_MEMBER",
    "WHY_NAMED",
    "line_etfs",
    "load_surface",
    "pulse_lines_now",
    "surface_from_rows",
    "surface_line_members",
]
