"""持有期读数 ·「该强不强」· 线扩散正面事件(派工单 C 组 C6 · 规则 `holding.underperform_peers` / `holding.positive_events` · DEC-341 · 0-LLM).

## 每拍每只持仓一组读数(落 `holding_readings_tick`)

线表(`line_member_tick` / `line_tick_5min` · 5 分钟一拍)出新拍 ⇒ 分钟盯盘那一班(`minute_watch.job_minute_watch`)调 `run_holding_readings`,
对每只此刻股数 > 0 的持仓算:
- **相对同角色**:这只票在所属线成员表里的 `role`;同一拍同线同角色的其它票涨幅中位(同角色不足 `PEER_MIN_SAME_ROLE` 只 ⇒
  退到全线、`peer_basis='line'` 标明)· `rel_peer_pct` = 本票涨幅 − 同伴中位(百分点);
- **相对大盘**:所属板别的宽基(`exec_card.BOARD_INDEX`)此刻涨幅 · `rel_index_pct`;
- 均价上方时间占比(`min_above_vwap` ÷ 开盘以来的交易分钟)· 自日内高点回撤 · 大单方向(最近一档 5 分钟大单净额 · 与上一档反号 = 翻向)·
  所属线的封板家数与线状态 · 线在不在涨(成员涨幅中位 > 0)。

## 该强不强(必答 `holding_underperform`)

线在涨 ∧ 这一拍弱于同伴中位 `UNDERPERFORM_GAP_PCT` 个百分点以上 ⇒ 单拍成立;**连续** `UNDERPERFORM_TICKS` 拍成立 ⇒ 发一次必答事件
(连续计数断一拍清零;同一仓一天内离开过、再连续成立满拍数才可再发 = 计数从 N−1 走到 N 那一拍发)。两个数是 B 类起步值(滚动口径由包 E 接)。

## 正面事件(必答 `holding_positive` · 全盘复盘 12-03 B-7「确认」改定义 · 取代「确认 = 当天封板」)

本模块出一种 —— **确认**(`kind='basket_confirm'`):四条同时成立的那一拍发(`judge_confirm` · 三值:任一条已知不成立 ⇒ 不成立 ·
其余有一格读不到 ⇒ 判不了 · 不发、印读数缺):
① 冻结篮子昨收状态是正常或再吸筹(`holding_basket_daily.state`)② 篮子此刻等权涨幅 > 中证1000 此刻涨幅(`s0_readings_5min` 那一拍)
③ 票此刻领先篮子成员中位(`basket_tick.stock_minus_median > 0`)④ 这一仓有浮盈(现价 > 成本)。
同一持仓一天最多叫一次(离开过再回来且距上次 ≥ `minute_watch.REARM_MIN_GAP_MIN` 分钟可再叫 · 判法 = `minute_watch.rearm_step`
对今天逐拍的 `confirm_hit` 重放 · 读不到的那拍不算离开)。封板(分钟盯盘按快照认 · 篮子派发确认时改发转弱那一支)与次日预期表
`beat` 成立(`expect_settlement` 10:00 那一次)在各自的写方发,事件名同一个、`kind` 分开。
🪦 修前这里发的「所属线扩散 ∧ 强于线内同角色」(`kind='line_spread'`)随 B-7 退场(确认改按冻结篮子判)。
"""

from __future__ import annotations

import json
import re
import statistics
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 🔴 B 类起步值(派工单 C §1 C6.2 · W0-SPEC K3「连续 3 拍弱于同角色中位 2 个百分点以上」· 滚动口径由包 E 接 · 只在这里改)
UNDERPERFORM_TICKS = 3
UNDERPERFORM_GAP_PCT = 2.0
#: 同角色的票不足这么多只(不含本票)⇒ 退到全线比(标 `peer_basis='line'`)
PEER_MIN_SAME_ROLE = 3
_OPEN = time(9, 30)
#: 同伴口径闭集(迁移 0356 `ck_holding_readings_peer_basis` 同一份 · 单测钉)· 后两种 = 12-03 B-9 对着冻结篮子比
PEER_BASES: tuple[str, ...] = ("same_role", "line", "basket_same_role", "basket")

# ── 全盘复盘 12-03 B-7「确认」(对着买入那一拍冻结的篮子 · 路 A `src/fetch/holding_basket.py`)────────────
#: 「线在走强」认的篮子昨收状态(`holding_basket_daily.state` · 与 `line_state` 同一套名字)
CONFIRM_STATES: frozenset[str] = frozenset({"normal", "reaccumulate"})
#: 确认事件的 `kind`(事件名照旧 `holding_positive`)
CONFIRM_KIND = "basket_confirm"
#: 中证1000 此刻涨幅从哪一行读:`s0_readings_5min` 每 5 分钟一行 `analysis_layer.market.indices['000852.SH'] = [名, 涨幅%]`
BENCH_TASK = "s0_readings_5min"
BENCH_THS = "000852.SH"
#: 那一行离这一拍超过这么多分钟 ⇒ 当读不到(不拿旧数冒充此刻 · 宿主 5 分钟一行 + 一拍容错)
BENCH_MAX_AGE_MIN = 12
#: 篮子状态的中文(依据句用)
BASKET_STATE_CN: dict[str, str] = {
    "normal": "正常",
    "pending_split": "待分流",
    "distribution": "派发确认",
    "reaccumulate": "再吸筹",
    "unknown": "判不了",
}


def tri_and(cells: Sequence[bool | None]) -> bool | None:
    """三值「且」(纯函数):任一条已知不成立 ⇒ False;其余有判不了的 ⇒ None;全部成立 ⇒ True."""
    if any(c is False for c in cells):
        return False
    if any(c is None for c in cells):
        return None
    return True


def judge_confirm(
    *,
    basket_state: str | None,
    eq_pct: float | None,
    bench_pct: float | None,
    stock_minus_median: float | None,
    price: float | None,
    cost: float | None,
) -> tuple[bool | None, str]:
    """B-7「确认」四条(纯函数)⇒ (成立 / 不成立 / 判不了, 依据一句带数).

    ① 篮子昨收状态 ∈ `CONFIRM_STATES` ② 篮子等权涨幅 > 中证1000 ③ 票减篮子中位 > 0 ④ 现价 > 成本。
    状态 `unknown` / 空 = 判不了(不当「不是正常」);读不到的格不当 0。"""
    st = str(basket_state or "").strip() or None
    c1 = None if st in (None, "unknown") else st in CONFIRM_STATES
    c2 = None if eq_pct is None or bench_pct is None else float(eq_pct) > float(bench_pct)
    c3 = None if stock_minus_median is None else float(stock_minus_median) > 0
    c4 = None if price is None or cost is None or float(cost) <= 0 else float(price) > float(cost)
    verdict = tri_and([c1, c2, c3, c4])

    def _n(v: float | None, fmt: str = "+.2f") -> str:
        return "缺" if v is None else format(float(v), fmt)

    why = (
        f"篮子昨收 {BASKET_STATE_CN.get(st or 'unknown', st or '缺')}"
        f" · 篮子等权 {_n(eq_pct)}% 对 中证1000 {_n(bench_pct)}%"
        f" · 票减篮子中位 {_n(stock_minus_median)} 个点"
        f" · 现价 {_n(price, '.2f')} 对 成本 {_n(cost, '.2f')}"
    )
    miss = [
        name
        for name, c in (
            ("篮子昨收状态", c1),
            ("篮子等权 / 中证1000", c2),
            ("票减篮子中位", c3),
            ("现价 / 成本", c4),
        )
        if c is None
    ]
    if verdict is None:
        why += " ⇒ 判不了(" + "、".join(miss) + " 读不到)"
    return verdict, why


# rule:desk.rearm_dedupe
def rearm_fires(flags: Sequence[tuple[str, bool | None]]) -> bool:
    """今天逐拍的成立与否(旧 → 新 · `(HH:MM, 成立?)`)⇒ 最后一拍叫不叫(纯函数 · 判法 = `minute_watch.rearm_step`).

    读不到的那拍(None)不算离开、也不算成立(状态原样带过);同一段持续成立只在第一拍叫;离开过(一拍已知不成立)再回来、
    且距上次叫 ≥ `REARM_MIN_GAP_MIN` 分钟 ⇒ 再叫。进程重启不丢:状态每拍从落表的逐拍结果重放。"""
    from src.fetch.minute_watch import rearm_step

    state: dict[str, Any] | None = None
    fire = False
    for hm, on in flags:
        if on is None:
            fire = False
            continue
        fire, state = rearm_step(state, bool(on), hm)
    return fire


def bench_pct_at(conn: Any, d: date, at: datetime) -> tuple[float | None, str]:
    """中证1000 截至 `at` 最近一拍的当日涨幅(`s0_readings_5min` · 读不到 / 离此刻超过 `BENCH_MAX_AGE_MIN` 分钟 ⇒ (None, 原因))."""
    rows = _rows(
        conn,
        "SELECT (data_layer->>'ts')::timestamptz AS ts, analysis_layer->'market'->'indices'->%(th)s->>1 AS p "
        "FROM intraday_analysis WHERE date = %(d)s AND task_id = %(t)s AND (data_layer->>'ts')::timestamptz <= %(at)s "
        "ORDER BY (data_layer->>'ts')::timestamptz DESC LIMIT 1",
        {"d": d, "t": BENCH_TASK, "th": BENCH_THS, "at": at},
    )
    if not rows or rows[0].get("ts") is None:
        return None, "中证1000 此刻涨幅读不到(s0_readings_5min 今天截至此刻没有行)"
    age = (at - rows[0]["ts"]).total_seconds() / 60.0
    if age > BENCH_MAX_AGE_MIN:
        return None, f"中证1000 此刻涨幅读不到(最近一行离此刻 {age:.0f} 分钟 > {BENCH_MAX_AGE_MIN})"
    p = _f(rows[0].get("p"))
    return (p, "") if p is not None else (None, "中证1000 那一行涨幅为空")


def _prev_td(d: date) -> date | None:
    """上一交易日(内存日历 · 没加载 ⇒ 加载前后三年再取 · 仍取不到 ⇒ None = 判不了)."""
    from src.calendar import load_calendar_into_memory, prev_trading_day

    try:
        return prev_trading_day(d)
    except Exception:  # noqa: BLE001 · 进程没走启动加载(用例 / MCP)
        try:
            load_calendar_into_memory(sorted({d.year - 1, d.year, d.year + 1}))
            return prev_trading_day(d)
        except Exception:  # noqa: BLE001 · 日历读不到 ⇒ 判不了(不猜)
            return None


def basket_close_rows(conn: Any, basket_id: int, d: date, n: int = 2) -> list[dict[str, Any]]:
    """篮子在 `d` 之前最近 `n` 个交易日的日读数(新 → 旧 · 读路 A 的 `basket_daily_latest` · 某天没有 ⇒ 到那天为止)."""
    from src.fetch.holding_basket import basket_daily_latest

    out: list[dict[str, Any]] = []
    day: date | None = d
    for _ in range(max(1, int(n))):
        day = _prev_td(day) if day is not None else None
        if day is None:
            break
        r = basket_daily_latest(conn, int(basket_id), day)
        if not r:
            break
        out.append(dict(r))
    return out


# rule:holding.basket
def basket_context(conn: Any, code: str, d: date, at: datetime) -> dict[str, Any]:
    """一只持仓此刻对着冻结篮子的读数(读路 A 的桩 · 不写)⇒
    `{basket, basket_id, tick{...}, close_rows[昨收, 前收], state, why}` · 没有篮子 / 篮子读数缺 ⇒ `why` 写原因(不当 0)."""
    from src.fetch.holding_basket import basket_tick, latest_basket

    b = latest_basket(conn, code)
    if not b or b.get("basket_id") is None:
        return {
            "basket": None,
            "basket_id": None,
            "tick": {},
            "close_rows": [],
            "state": None,
            "why": "篮子读数缺(这一持仓周期没有冻结篮子)",
        }
    bid = int(b["basket_id"])
    tick = dict(basket_tick(conn, bid, at) or {})
    rows = basket_close_rows(conn, bid, d, 2)
    st = str((rows[0] if rows else {}).get("state") or "") or None
    why = str(tick.get("why") or "")
    if tick.get("median_pct") is None and not why:
        why = "篮子读数缺(这一拍篮子中位读不到)"
    return {
        "basket": b,
        "basket_id": bid,
        "tick": tick,
        "close_rows": rows,
        "state": st,
        "why": why,
    }


# ── 全盘复盘 12-03 B-9 · 持仓转弱 `holding_basket_weak`(事件名在 `minute_watch.BASKET_WEAK_EVENT`)────────────
#: 理由闭集 → 人话(同一持仓同一条理由一天叫一次 · state = `<理由>@<参照>`)
WEAK_REASONS: dict[str, str] = {
    "distribution": "篮子派发确认",
    "lag": "票落后篮子中位且跨两拍没收回",
    "weak_days": "票连续弱于篮子",
    "pending_split": "篮子进待分流",
    "event_overturned": "事件账 · 催化推翻",
    "event_low_broken": "事件账 · 收盘破事件日低",
}
#: 理由 → 这一条叫醒要他答什么(待分流只提醒 · 其余必答走或留 · 不设默认走)
WEAK_ASK: dict[str, str] = {
    "distribution": "必答走或留(篮子派发确认 · 不新加 · 封板也不算确认)",
    "lag": "必答走或留(引读数 · 不设默认走)",
    "weak_days": "必答走或留(引读数 · 不设默认走)",
    "pending_split": "提醒:不加仓 · 非前排可减(引读数)",
    "event_overturned": "必答走或留(事件账的推力没了)",
    "event_low_broken": "必答走或留(事件账错了在哪认的那条线破了)",
}


#: 「走或留」那几条理由(待分流只是提醒 · 不在其内)—— 主会话裁定(12-03 · 回执 §7 第 7 条):买入当天(T+1 卖不了)不叫,只印读数
WALK_OR_STAY_REASONS: frozenset[str] = frozenset(
    {"distribution", "lag", "weak_days", "event_overturned", "event_low_broken"}
)
#: 票转弱那两条(要过幅度门槛的)
WEAK_GAP_REASONS: frozenset[str] = frozenset({"lag", "weak_days"})


# rule:holding.next_day_three_branches
def weak_gap(conn: Any, d: date) -> tuple[float, str]:
    """票转弱的幅度门槛(🔴 主会话裁定 12-03 · 回执 §7 第 7 条)= 次日预期表「不及」**同一个**滚动门槛
    (`expect_settlement.EXPECT_MISS_GAP_KEY` · 同一个读口 `rolling_thresholds.current_with_basis` · 起步值 −2pp · 不另造数)
    ⇒ (门槛 · 个百分点 · 正数, 来历一句)."""
    from src.analytics.rolling_thresholds import current_with_basis
    from src.db.expect_settlement import EXPECT_MISS_GAP_KEY, EXPECT_MISS_GAP_PP

    gap, basis = current_with_basis(EXPECT_MISS_GAP_KEY, EXPECT_MISS_GAP_PP, conn=conn, as_of=d)
    return float(gap), str(basis)


def weak_gap_ok(stock_minus: float | None, gap_pp: float | None) -> bool | None:
    """票对篮子的差够不够弱(纯函数):差 ≤ −门槛 ⇒ True · 差 > −门槛 ⇒ False · 差或门槛读不到 ⇒ None(判不了 · 不叫)."""
    if stock_minus is None or gap_pp is None:
        return None
    return float(stock_minus) <= -abs(float(gap_pp)) + 1e-9


def _locked_today(code: str) -> bool | None:
    """这只持仓今天整仓 T+1 锁定(今日可卖 0 股)⇒ True · 有可卖 ⇒ False · 读不到 ⇒ None(判不了 ⇒ 照叫 · 不当锁定)."""
    try:
        from src.scheduler.trigger_scan_job import t1_sell_quota

        q = t1_sell_quota(code, "main")
    except Exception:  # noqa: BLE001 · 读不到 ⇒ 判不了
        return None
    sellable = q.get("sellable")
    if sellable is None:
        return None
    return float(sellable) <= 0


def basket_distribution_now(conn: Any, code: str, d: date) -> tuple[bool | None, dict[str, Any]]:
    """这只持仓的篮子昨收是不是派发确认 ⇒ (是 / 不是 / 判不了, {basket_id, trade_date, state, object_key})(读路 A 的桩)."""
    from src.fetch.holding_basket import latest_basket

    b = latest_basket(conn, code)
    if not b or b.get("basket_id") is None:
        return None, {}
    rows = basket_close_rows(conn, int(b["basket_id"]), d, 1)
    st = str((rows[0] if rows else {}).get("state") or "") or None
    info = {
        "basket_id": int(b["basket_id"]),
        "trade_date": str((rows[0] if rows else {}).get("trade_date") or "") or None,
        "state": st,
        "object_key": b.get("object_key"),
    }
    if st in (None, "unknown"):
        return None, info
    return st == "distribution", info


def emit_basket_weak(
    conn: Any,
    *,
    d: date,
    now: datetime,
    code: str,
    name: str | None,
    reason: str,
    ref: str,
    detail: str,
    extra: Mapping[str, Any] | None = None,
    line_key: str | None = None,
) -> int | None:
    """落一条 `holding_basket_weak`(state = `<理由>@<参照>` · 同一持仓同一条理由同一参照当天只落一次 · 返行号 / None)."""
    from src.fetch.minute_watch import BASKET_WEAK_EVENT, emit_holding_event

    if reason not in WEAK_REASONS:
        raise ValueError(f"holding_basket_weak 理由只收 {sorted(WEAK_REASONS)} · 收到 {reason!r}")
    return emit_holding_event(
        conn,
        d=d,
        now=now,
        code=code,
        name=name,
        event=BASKET_WEAK_EVENT,
        state=f"{reason}@{ref}",
        summary=f"持仓转弱 · {WEAK_REASONS[reason]}:{detail} ⇒ {WEAK_ASK[reason]}",
        extra={"reason": reason, "reason_cn": WEAK_REASONS[reason], **dict(extra or {})},
        line_key=line_key,
    )


def basket_peer_stats(
    members: Sequence[Mapping[str, Any]],
    basket_codes: Sequence[str],
    code: str,
    role: str | None,
    basket_median: float | None,
    basket_n: Any = None,
    *,
    object_key: str | None = None,
) -> tuple[float | None, str | None, int]:
    """该强不强的同伴(纯函数 · B-9)⇒ (中位, 口径, 只数):冻结篮子成员里(不含本票)此刻与本票**同角色**的票涨幅中位
    (角色取成员表这一拍 · 一只票在几条线里都有行 ⇒ 认篮子所认对象那一行)· 同角色不足 `PEER_MIN_SAME_ROLE` 只或本票角色空 ⇒
    篮子成员中位(`basket_tick.median_pct` · 口径 `basket`)· 都读不到 ⇒ (None, None, 0)。"""
    pool = {str(x) for x in basket_codes} - {str(code)}
    if role and pool:
        seen: dict[str, Mapping[str, Any]] = {}
        for r in members:
            cc = str(r.get("code") or "")
            if cc not in pool:
                continue
            if cc not in seen or (object_key and str(r.get("line_key") or "") == object_key):
                seen[cc] = r
        same: list[float] = []
        for r in seen.values():
            if str(r.get("role") or "") != role:
                continue
            v = _f(r.get("pct_change"))
            if v is not None:
                same.append(v)
        if len(same) >= PEER_MIN_SAME_ROLE:
            return round(statistics.median(same), 4), "basket_same_role", len(same)
    if basket_median is not None:
        try:
            n = int(basket_n or 0)
        except (TypeError, ValueError):
            n = 0
        return round(float(basket_median), 4), "basket", n
    return None, None, 0


#: 夜里篮子日读数那几条理由(派发确认 · 连续弱于篮子 · 待分流 · 事件账)从这一刻起叫(行为表 B-9「次日 09:35 第一拍叫」)
DAILY_WAKE_AT = time(9, 35)
#: 只在这段里核(09:35 那一分钟失败 ⇒ 下一分钟再核 · 同一参照当天只落一次)· 过了不再核(夜表那时还没出 = 读数缺 · 不补叫)
DAILY_WAKE_UNTIL = time(9, 45)
#: 票连续弱于篮子(收盘口径)满这么多个交易日 ⇒ 叫(行为表 B-9「weak_vs_basket_days ≥ 2」)
WEAK_DAYS_WAKE = 2


# rule:holding.basket_weak
def daily_weak_reasons(
    close_rows: Sequence[Mapping[str, Any]], *, gap_pp: float | None = None
) -> list[tuple[str, str, str]]:
    """篮子昨收日读数 ⇒ 这只持仓今天开盘要叫的理由 `[(理由, 参照日, 依据一句)]`(纯函数 · 新 → 旧 · 只看第一行 = 昨收).

    派发确认 ⇒ `distribution` · 待分流 ⇒ `pending_split`(提醒)· `weak_vs_basket_days ≥ WEAK_DAYS_WAKE` ∧ 昨收票减篮子等权
    ≤ −`gap_pp`(🔴 主会话裁定 12-03 · 幅度门槛 = 次日预期表「不及」同一个滚动门槛 · `weak_gap`)⇒ `weak_days`;
    状态 unknown / 读不到 ⇒ 那一条不出(判不了 · 不当不成立)· 门槛没给(`gap_pp=None`)或差读不到 ⇒ `weak_days` 不出。"""
    if not close_rows:
        return []
    y = close_rows[0]
    ref = str(y.get("trade_date") or "")
    out: list[tuple[str, str, str]] = []
    st = str(y.get("state") or "")
    basis = y.get("state_basis") if isinstance(y.get("state_basis"), Mapping) else {}
    why = str((basis or {}).get("why") or "").strip()
    if st == "distribution":
        out.append(("distribution", ref, f"篮子 {ref} 收盘派发确认" + (f"({why})" if why else "")))
    elif st == "pending_split":
        out.append(("pending_split", ref, f"篮子 {ref} 收盘进待分流" + (f"({why})" if why else "")))
    wd = y.get("weak_vs_basket_days")
    try:
        wdn = int(wd) if wd is not None else None
    except (TypeError, ValueError):
        wdn = None
    gap = _f(y.get("stock_minus_eq"))
    if wdn is not None and wdn >= WEAK_DAYS_WAKE and weak_gap_ok(gap, gap_pp) is True:
        out.append(
            (
                "weak_days",
                ref,
                f"截至 {ref} 收盘票已连续 {wdn} 个交易日弱于篮子"
                + (
                    f"(当日票减篮子等权 {gap:+.2f} 个点 ≤ −{gap_pp:g})"
                    if gap is not None and gap_pp is not None
                    else ""
                ),
            )
        )
    return out


def event_book_reasons(
    *,
    fact: Mapping[str, Any] | None,
    polarity: str | None,
    today: date,
    prev_day: date | None,
    prev_close: float | None,
    event_low: float | None,
) -> tuple[list[tuple[str, str, str]], list[str]]:
    """事件账的两条走(纯函数 · B-9)⇒ (理由 `[(理由, 参照, 依据)]`, 读数缺 `[原因]`).

    ① 催化被推翻:所引硬事实那一行失效(`valid_until` 早于今天)∨ 模型最后一次裁成负面 ⇒ `event_overturned`;
    ② 收盘破事件日最低:上一交易日收盘 < 事件日最低 ⇒ `event_low_broken`。读不到的格不当不成立、写进读数缺。"""
    out: list[tuple[str, str, str]] = []
    gaps: list[str] = []
    if not fact:
        gaps.append("事件账所引硬事实读不到")
    else:
        fid = fact.get("id")
        vu = fact.get("valid_until")
        if isinstance(vu, date) and vu < today:
            out.append(
                (
                    "event_overturned",
                    f"hf{fid}",
                    f"所引硬事实 #{fid}「{str(fact.get('title') or '')[:30]}」有效期到 {vu} 已过",
                )
            )
        elif str(polarity or "") == "negative":
            out.append(
                (
                    "event_overturned",
                    f"hf{fid}",
                    f"所引硬事实 #{fid}「{str(fact.get('title') or '')[:30]}」模型最后一次裁成负面",
                )
            )
    if prev_close is None or event_low is None or prev_day is None:
        gaps.append("上一交易日收盘或事件日最低读不到")
    elif prev_close < event_low:
        out.append(
            (
                "event_low_broken",
                str(prev_day),
                f"{prev_day} 收盘 {prev_close:.2f} < 事件日最低 {event_low:.2f}",
            )
        )
    return out, gaps


_SQL_EVENT_DIRECTIVE = """
SELECT dd.book_basis, dd.trade_date FROM desk_directives dd
 WHERE dd.code = %(c)s AND dd.book_effective = 'event' AND dd.fill_status = 'filled'
   AND dd.action IN ('buy', 'add', 'add_50', 'add_100', 'conditional_buy')
   AND (%(since)s::date IS NULL OR dd.trade_date >= %(since)s::date)
 ORDER BY dd.trade_date, dd.filled_at LIMIT 1
"""
_SQL_FACT = "SELECT id, code, title, event_date, valid_until FROM hard_facts WHERE id = %(i)s"
_SQL_EVENT_DAY_LOW = (
    "SELECT trade_date, low::float8 AS low FROM daily_quotes WHERE code = %(c)s AND trade_date >= %(e)s "
    "ORDER BY trade_date LIMIT 1"
)
_SQL_CLOSE_ON = (
    "SELECT close::float8 AS close FROM daily_quotes WHERE code = %(c)s AND trade_date = %(d)s"
)
_SQL_CYCLE_OPEN = "SELECT cycle_opened_at FROM holdings WHERE account_id = 'main' AND code = %(c)s AND closed_at IS NULL LIMIT 1"
_EVENT_KEY_RE = re.compile(r"^event:(?:hard_fact:)?(\d+)$")


def event_fact_id(basket: Mapping[str, Any] | None, book_basis: Any) -> int | None:
    """事件账这只仓所引的硬事实号(纯函数):买入那一笔的 `book_basis={kind: hard_fact, ref}` 优先 · 退篮子对象键 `event:<id>`."""
    bb = book_basis
    if isinstance(bb, str):
        try:
            bb = json.loads(bb)
        except ValueError:
            bb = None
    if isinstance(bb, Mapping) and str(bb.get("kind") or "") == "hard_fact":
        try:
            return int(str(bb.get("ref")).strip())
        except (TypeError, ValueError):
            pass
    m = _EVENT_KEY_RE.match(str((basket or {}).get("object_key") or ""))
    return int(m.group(1)) if m else None


def _event_book_for(
    conn: Any, code: str, d: date, basket: Mapping[str, Any] | None
) -> dict[str, Any] | None:
    """这只持仓是不是事件账的仓 ⇒ 两条走要的读数 · 不是 ⇒ None(读库 · 不写)."""
    from src.core.time_utils import _CN_TZ

    cyc = _rows(conn, _SQL_CYCLE_OPEN, {"c": code})
    since = None
    if cyc and isinstance(cyc[0].get("cycle_opened_at"), datetime):
        since = cyc[0]["cycle_opened_at"].astimezone(_CN_TZ).date()
    dd = _rows(conn, _SQL_EVENT_DIRECTIVE, {"c": code, "since": since})
    is_event_basket = str((basket or {}).get("object_kind") or "") == "event"
    if not dd and not is_event_basket:
        return None
    fid = event_fact_id(basket, (dd[0] if dd else {}).get("book_basis"))
    fact_rows = _rows(conn, _SQL_FACT, {"i": fid}) if fid is not None else []
    fact: dict[str, Any] | None = fact_rows[0] if fact_rows else None
    polarity = None
    if fid is not None:
        try:
            from src.core.book_basis import model_polarity_of

            pol = model_polarity_of(conn, int(fid), d)
            polarity = str((pol or {}).get("polarity") or "") or None
        except Exception:  # noqa: BLE001 · 读不到裁定 ⇒ 只按有效期判(不当没裁 = 正面)
            polarity = None
    low = None
    if fact and fact.get("event_date"):
        lr = _rows(conn, _SQL_EVENT_DAY_LOW, {"c": code, "e": fact["event_date"]})
        low = _f(lr[0].get("low")) if lr else None
    pd_ = _prev_td(d)
    pc = None
    if pd_ is not None:
        cr = _rows(conn, _SQL_CLOSE_ON, {"c": code, "d": pd_})
        pc = _f(cr[0].get("close")) if cr else None
    return {"fact": fact, "polarity": polarity, "prev_day": pd_, "prev_close": pc, "event_low": low}


def run_basket_daily_wakes(conn: Any, now: datetime) -> dict[str, Any]:
    """09:35 起(到 09:45)每只持仓按篮子昨收日读数与事件账两条走发 `holding_basket_weak`(不提交 · 同一参照当天只落一次).

    篮子读不到 ⇒ 那只印「篮子读数缺」不发;事件账的格读不到 ⇒ 印读数缺不发(判不了不当不成立)。"""
    from src.fetch.holding_basket import latest_basket

    t = now.time().replace(second=0, microsecond=0)
    if not DAILY_WAKE_AT <= t <= DAILY_WAKE_UNTIL:
        return {"skipped": "不在 09:35 ~ 09:45"}
    d = now.date()
    holds = _rows(conn, _SQL_HOLDINGS, {})
    out: dict[str, Any] = {"events": [], "missing": {}, "printed_only": []}
    gap_pp, gap_basis = weak_gap(conn, d)
    out["weak_gap_pp"], out["weak_gap_basis"] = gap_pp, gap_basis
    for h in holds:
        c, name = str(h["code"]), h.get("name")
        b = latest_basket(conn, c)
        reasons: list[tuple[str, str, str]] = []
        gaps: list[str] = []
        if b and b.get("basket_id") is not None:
            rows = basket_close_rows(conn, int(b["basket_id"]), d, 1)
            if not rows:
                gaps.append("篮子读数缺(昨收日读数读不到)")
            reasons += daily_weak_reasons(rows, gap_pp=gap_pp)
        else:
            gaps.append("篮子读数缺(这一持仓周期没有冻结篮子)")
        ev = _event_book_for(conn, c, d, b)
        if ev is not None:
            er, eg = event_book_reasons(
                fact=ev["fact"],
                polarity=ev["polarity"],
                today=d,
                prev_day=ev["prev_day"],
                prev_close=ev["prev_close"],
                event_low=ev["event_low"],
            )
            reasons += er
            gaps += [f"事件账 · {g}" for g in eg]
        if gaps:
            out["missing"][c] = gaps
        locked = _locked_today(c) if any(r[0] in WALK_OR_STAY_REASONS for r in reasons) else None
        for reason, ref, detail in reasons:
            if locked is True and reason in WALK_OR_STAY_REASONS:
                # 主会话裁定(12-03 · §7 第 7 条):买入当天(T+1 卖不了)不叫「走或留」,只印读数
                out["printed_only"].append(
                    {"code": c, "reason": reason, "why": "今天买入 · T+1 卖不了 ⇒ 只印读数"}
                )
                continue
            rid = emit_basket_weak(
                conn,
                d=d,
                now=now,
                code=c,
                name=name,
                reason=reason,
                ref=ref,
                detail=detail,
                extra={"basket_id": (b or {}).get("basket_id"), "missing": gaps or None},
                line_key=(b or {}).get("object_key"),
            )
            if rid is not None:
                out["events"].append({"code": c, "reason": reason, "id": rid})
    return out


# rule:holding.underperform_peers
def peer_stats(
    members: Sequence[Mapping[str, Any]], code: str, role: str | None
) -> tuple[float | None, str | None, int]:
    """同伴涨幅中位(纯函数)→ (中位, 口径 same_role / line, 只数) · 本票不算;一只同伴都没有 ⇒ (None, None, 0)."""

    def _pcts(rows: Sequence[Mapping[str, Any]]) -> list[float]:
        out: list[float] = []
        for m in rows:
            v = m.get("pct_change")
            if v is None:
                continue
            try:
                out.append(float(v))
            except (TypeError, ValueError):
                continue
        return out

    others = [m for m in members if str(m.get("code") or "") != code]
    if role:
        same = _pcts([m for m in others if str(m.get("role") or "") == role])
        if len(same) >= PEER_MIN_SAME_ROLE:
            return round(statistics.median(same), 4), "same_role", len(same)
    allp = _pcts(others)
    if allp:
        return round(statistics.median(allp), 4), "line", len(allp)
    return None, None, 0


def above_vwap_share(min_above_vwap: Any, tick_ts: datetime) -> float | None:
    """均价上方时间占比(纯函数)= 开盘以来在均价上方的分钟 ÷ 开盘以来的连续竞价分钟(0 ~ 1)· 读不出 ⇒ None."""
    from src.mcp_shared.trading_session import session_minutes_between

    if min_above_vwap is None:
        return None
    try:
        m = float(min_above_vwap)
    except (TypeError, ValueError):
        return None
    total = session_minutes_between(
        datetime.combine(tick_ts.date(), _OPEN, tzinfo=tick_ts.tzinfo), tick_ts
    )
    if total <= 0:
        return None
    return round(max(0.0, min(1.0, m / total)), 4)


# rule:holding.underperform_peers
def judge_tick(
    *,
    pct: float | None,
    peer_median: float | None,
    line_median: float | None,
    prev_streak: int,
    gap_pp: float | None = None,
) -> tuple[bool | None, bool | None, int]:
    """该强不强的单拍判读(纯函数)→ (线在涨, 这一拍弱于同伴, 到这一拍的连续拍数).

    线在涨 = 线成员涨幅中位 > 0;弱于同伴 = 本票涨幅 − 同伴中位 ≤ −`UNDERPERFORM_GAP_PCT`;两样都成立才计一拍,否则清零。
    读数缺(本票 / 同伴 / 线中位)⇒ 判不出(None)· 计数清零(不把缺数当「连续」)。
    `gap_pp`(派工单 E2 读方换滚动):幅度门槛 · 不给 ⇒ `UNDERPERFORM_GAP_PCT`(与原来逐位相同)· 判法不变。
    """
    rising = None if line_median is None else float(line_median) > 0
    if pct is None or peer_median is None:
        return rising, None, 0
    gap = UNDERPERFORM_GAP_PCT if gap_pp is None else float(gap_pp)
    weak = (float(pct) - float(peer_median)) <= -gap + 1e-9
    if rising and weak:
        return rising, True, int(prev_streak) + 1
    return rising, weak and bool(rising), 0


#: 滚动门槛键(派工单 E2-4 · `rolling_thresholds.REGISTRY`)
GAP_KEY = "holding.underperform_gap_pp"
TICKS_KEY = "holding.underperform_ticks"


# rule:meta.rolling_thresholds
def underperform_thresholds(conn: Any, as_of: datetime | date | None) -> dict[str, Any]:
    """该强不强两个门槛此刻的值 ⇒ {gap_pp, ticks, basis{…}, source}(读 calc_date < 今天那一行 · 读不到 ⇒ 两个常量 · 标出处)."""
    from src.analytics.rolling_thresholds import basis_zh, current_with_basis

    gap, b1 = current_with_basis(GAP_KEY, UNDERPERFORM_GAP_PCT, conn=conn, as_of=as_of)
    ticks, b2 = current_with_basis(TICKS_KEY, float(UNDERPERFORM_TICKS), conn=conn, as_of=as_of)
    bases = {"gap_pp": b1, "ticks": b2}
    return {"gap_pp": gap, "ticks": int(round(ticks)), "basis": bases, "source": basis_zh(bases)}


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _default_index(codes: list[str]) -> dict[str, float | None]:
    from src.scheduler.trigger_scan_job import fetch_index_context

    ctx = fetch_index_context() or {}
    return {c: ctx.get(c) for c in codes}


_SQL_HOLDINGS = (
    "SELECT h.code, COALESCE(s.name, h.name, h.code) AS name, h.cost_price FROM holdings h LEFT JOIN stocks s ON s.code = h.code "
    "WHERE h.account_id = 'main' AND h.closed_at IS NULL AND COALESCE(h.quantity_shares, 0) > 0 "
    "AND COALESCE(h.direction, 'long') = 'long' ORDER BY h.code"
)
_SQL_LAST_TICK = (
    "SELECT max(tick_ts) AS t FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts <= %(n)s"
)
_SQL_MEMBERS_AT = "SELECT * FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts = %(t)s"
_SQL_LINES_AT = "SELECT * FROM line_tick_5min WHERE trade_date = %(d)s AND tick_ts = %(t)s AND line_key = ANY(%(k)s)"
_SQL_DONE = "SELECT code FROM holding_readings_tick WHERE trade_date = %(d)s AND tick_ts = %(t)s AND code = ANY(%(c)s)"
_SQL_PREV = (
    "SELECT DISTINCT ON (code) code, underperform_streak FROM holding_readings_tick "
    "WHERE trade_date = %(d)s AND tick_ts < %(t)s AND code = ANY(%(c)s) ORDER BY code, tick_ts DESC"
)
_SQL_BIG = (
    "SELECT code, big_net_5m, ts FROM intraday_readings_5min WHERE trade_date = %(d)s AND ts <= %(n)s "
    "AND code = ANY(%(c)s) ORDER BY code, ts DESC"
)
_SQL_INSERT = """
INSERT INTO holding_readings_tick (trade_date, tick_ts, account_id, code, line_key, role, pct_change, peer_basis, peer_n,
    peer_median_pct, rel_peer_pct, line_member_pct_median, line_rising, line_n_sealed, line_state, index_code, index_pct,
    rel_index_pct, above_vwap_share, drawdown_from_high_pct, big_net_5m, big_order_dir, weak_vs_peer, underperform_streak,
    cell_missing, basket_id, basket_readings, confirm_hit, lag_hit)
VALUES (%(d)s, %(t)s, 'main', %(code)s, %(line_key)s, %(role)s, %(pct)s, %(peer_basis)s, %(peer_n)s, %(peer_median)s,
    %(rel_peer)s, %(line_median)s, %(rising)s, %(n_sealed)s, %(line_state)s, %(index_code)s, %(index_pct)s, %(rel_index)s,
    %(vwap_share)s, %(dd)s, %(big)s, %(big_dir)s, %(weak)s, %(streak)s, %(miss)s, %(basket_id)s, %(basket_readings)s,
    %(confirm_hit)s, %(lag_hit)s)
ON CONFLICT (trade_date, tick_ts, account_id, code) DO NOTHING
"""
#: 这只票此刻的价(5 分钟全市场快照 · 篮子读数同一份)
_SQL_PRICE_AT = (
    "SELECT DISTINCT ON (code) code, price FROM market_snapshot_5min WHERE trade_date = %(d)s AND tick_kind = 'regular' "
    "AND tick_ts <= %(t)s AND code = ANY(%(c)s) ORDER BY code, tick_ts DESC"
)
#: 今天这一拍之前每拍的「确认」/「落后篮子」(叫醒去重逐拍重放)
_SQL_DAY_FLAGS = (
    "SELECT tick_ts, confirm_hit, lag_hit FROM holding_readings_tick WHERE trade_date = %(d)s AND account_id = 'main' "
    "AND code = %(c)s AND tick_ts < %(t)s ORDER BY tick_ts"
)


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


# rule:holding.underperform_peers
# rule:holding.positive_events
def run_holding_readings(
    conn: Any,
    now: datetime,
    *,
    index_fn: Callable[[list[str]], Mapping[str, float | None]] | None = None,
) -> dict[str, Any]:
    """线表最新一拍(≤ now)给每只持仓算一组持有期读数 · 落表 · 发该强不强 / 线扩散正面事件(不提交)· 同一拍做过 ⇒ 跳过."""
    from src.core.exec_card import BOARD_INDEX, board_of
    from src.fetch.holding_basket import BEHIND_TICKS_WAKE
    from src.fetch.minute_watch import POSITIVE_EVENT, UNDERPERFORM_EVENT, emit_holding_event
    from src.fetch.tactic_digest import big_order_dir

    d: date = now.date()
    holds = _rows(conn, _SQL_HOLDINGS, {})
    if not holds:
        return {"skipped": "没有持仓"}
    lt = _rows(conn, _SQL_LAST_TICK, {"d": d, "n": now})
    tick = lt[0].get("t") if lt else None
    if tick is None:
        return {"skipped": "线表今天还没有拍"}
    codes = [str(h["code"]) for h in holds]
    done = {str(r["code"]) for r in _rows(conn, _SQL_DONE, {"d": d, "t": tick, "c": codes})}
    todo = [h for h in holds if str(h["code"]) not in done]
    if not todo:
        return {"skipped": "这一拍做过", "tick": tick.isoformat()}
    members = _rows(conn, _SQL_MEMBERS_AT, {"d": d, "t": tick})
    by_code = {str(m["code"]): m for m in members}
    keys = sorted(
        {str(by_code[c]["line_key"]) for c in codes if c in by_code and by_code[c].get("line_key")}
    )
    lines = {
        str(r["line_key"]): r
        for r in (_rows(conn, _SQL_LINES_AT, {"d": d, "t": tick, "k": keys}) if keys else [])
    }
    prev = {
        str(r["code"]): int(r.get("underperform_streak") or 0)
        for r in _rows(conn, _SQL_PREV, {"d": d, "t": tick, "c": codes})
    }
    big: dict[str, list[dict[str, Any]]] = {}
    for r in _rows(conn, _SQL_BIG, {"d": d, "n": now, "c": codes}):
        big.setdefault(str(r["code"]), []).append(r)
    idx_codes = {c: BOARD_INDEX.get(board_of(c), (None, None))[0] for c in codes}
    try:
        idx = dict((index_fn or _default_index)(sorted({v for v in idx_codes.values() if v})))
    except Exception as e:  # noqa: BLE001 · 大盘读不到只少这一格
        logger.warning(f"holding_readings · 宽基涨幅读失败 · {type(e).__name__}: {e!s:.100}")
        idx = {}
    th = underperform_thresholds(conn, now)
    weak_gap_pp, weak_gap_basis = weak_gap(conn, d)
    # 🔴 全盘复盘 12-03 B-7:确认四条要的两样此刻读数 —— 中证1000 当日涨幅(这一拍)· 每只持仓的现价(5 分钟快照)
    bench, bench_why = bench_pct_at(conn, d, tick)
    prices = {
        str(r["code"]): _f(r.get("price"))
        for r in _rows(conn, _SQL_PRICE_AT, {"d": d, "t": tick, "c": codes})
    }
    out: dict[str, Any] = {"tick": tick.isoformat(), "rows": 0, "events": [], "thresholds": th}
    for h in todo:
        c, name = str(h["code"]), h.get("name")
        m = by_code.get(c)
        miss: dict[str, str] = {}
        # 篮子读数(路 A 的桩 · 读坏只少这一组格 · 不拖垮别的读数)
        try:
            with conn.transaction():
                bc = basket_context(conn, c, d, tick)
        except Exception as e:  # noqa: BLE001
            bc = {
                "basket": None,
                "basket_id": None,
                "tick": {},
                "close_rows": [],
                "state": None,
                "why": f"篮子读数缺(读失败 {type(e).__name__}: {e!s:.80})",
            }
        bt = bc["tick"]
        price_now, cost = prices.get(c), _f(h.get("cost_price"))
        confirm, confirm_why = judge_confirm(
            basket_state=bc["state"],
            eq_pct=_f(bt.get("eq_pct")),
            bench_pct=bench,
            stock_minus_median=_f(bt.get("stock_minus_median")),
            price=price_now,
            cost=cost,
        )
        behind = bt.get("behind_ticks")
        # 🔴 主会话裁定(12-03 · 回执 §7 第 7 条):落后篮子中位跨两拍 ∧ 落后幅度 ≥ 次日预期表「不及」同一个滚动门槛才算转弱
        #    (华丰 12-01 落后 0.16 ~ 0.66 个点叫了 4 次 · 修前没有幅度门槛)· 差读不到 ⇒ 判不了(不叫)
        lag_gap = weak_gap_ok(_f(bt.get("stock_minus_median")), weak_gap_pp)
        lag_hit = (
            None
            if bc["basket_id"] is None or behind is None or lag_gap is None
            else (int(behind) >= BEHIND_TICKS_WAKE and lag_gap is True)
        )
        if bc["why"]:
            miss["basket"] = str(bc["why"])
        if bench is None:
            miss["bench"] = bench_why
        lk = str(m["line_key"]) if m and m.get("line_key") else None
        role = str(m["role"]) if m and m.get("role") else None
        line = lines.get(lk) if lk else None
        line_med = _f((line or {}).get("member_pct_median"))
        # 🔴 全盘复盘 12-03 B-9:该强不强改对着冻结篮子的同角色比(篮子成员里与本票同角色的中位 · 角色空 / 同角色不足 ⇒
        #    篮子中位)· 「篮子在涨」= 篮子成员中位 > 0;本票涨幅取篮子同一份快照(读不到退成员表那一拍)· 没有篮子 ⇒ 判不了
        pct = _f(bt.get("stock_pct"))
        if pct is None:
            pct = _f((m or {}).get("pct_change"))
        basket_med = _f(bt.get("median_pct"))
        peer_med, peer_basis, peer_n = (
            basket_peer_stats(
                members,
                (bc["basket"] or {}).get("members") or [],
                c,
                role,
                basket_med,
                bt.get("n_valid"),
                object_key=(bc["basket"] or {}).get("object_key"),
            )
            if bc["basket_id"] is not None
            else (None, None, 0)
        )
        rising, weak, streak = judge_tick(
            pct=pct,
            peer_median=peer_med,
            line_median=basket_med,
            prev_streak=prev.get(c, 0),
            gap_pp=th["gap_pp"],
        )
        if m is None:
            miss["line"] = "no_line(这一拍成员表里没有这只票)"
        if bc["basket_id"] is not None and peer_med is None:
            miss["peer"] = "no_peer(篮子里没有可比的同伴 · 篮子中位读不到)"
        ic = idx_codes.get(c)
        ip = _f(idx.get(ic)) if ic else None
        if ic and ip is None:
            miss["index"] = "index_unavailable(宽基此刻涨幅读不到)"
        bl = big.get(c) or []
        big_now = _f(bl[0].get("big_net_5m")) if bl else None
        big_dir = (
            big_order_dir(bl[0].get("big_net_5m"), bl[1].get("big_net_5m") if len(bl) > 1 else None)
            if bl
            else None
        )
        if not bl:
            miss["big_order"] = "not_collected(读数表这只票没有行)"
        row = {
            "d": d,
            "t": tick,
            "code": c,
            "line_key": lk,
            "role": role,
            "pct": pct,
            "peer_basis": peer_basis,
            "peer_n": peer_n,
            "peer_median": peer_med,
            "rel_peer": round(pct - peer_med, 4)
            if pct is not None and peer_med is not None
            else None,
            "line_median": line_med,
            # 列名是「线在涨」⇒ 照存线的读数(该强不强改按篮子在涨判 · 那一格进 basket_readings.rising)
            "rising": None if line_med is None else line_med > 0,
            "n_sealed": (line or {}).get("n_sealed"),
            "line_state": (line or {}).get("line_state"),
            "index_code": ic,
            "index_pct": ip,
            "rel_index": round(pct - ip, 4) if pct is not None and ip is not None else None,
            "vwap_share": above_vwap_share((m or {}).get("min_above_vwap"), tick) if m else None,
            "dd": _f((m or {}).get("drawdown_from_high_pct")),
            "big": big_now,
            "big_dir": big_dir,
            "weak": weak,
            "streak": streak,
            "miss": Jsonb(miss),
            "basket_id": bc["basket_id"],
            "basket_readings": Jsonb(
                json.loads(
                    json.dumps(
                        {
                            **{
                                k: bt.get(k)
                                for k in (
                                    "median_pct",
                                    "up_share",
                                    "eq_pct",
                                    "stock_pct",
                                    "stock_minus_median",
                                    "behind_ticks",
                                    "n_valid",
                                    "tick_ts",
                                )
                            },
                            "bench_pct": bench,
                            "state": bc["state"],
                            "price": price_now,
                            "cost": cost,
                            "confirm_why": confirm_why,
                            "rising": rising,
                            "peer_basis": peer_basis,
                            "why": bc["why"] or None,
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                )
            ),
            "confirm_hit": confirm,
            "lag_hit": lag_hit,
        }
        with conn.cursor() as cur:
            cur.execute(_SQL_INSERT, row)
        out["rows"] += 1
        hm = _hm_of(tick, now)
        day_flags = (
            _rows(conn, _SQL_DAY_FLAGS, {"d": d, "c": c, "t": tick})
            if bc["basket_id"] is not None
            else []
        )
        if streak == th["ticks"]:
            rid = emit_holding_event(
                conn,
                d=d,
                now=now,
                code=c,
                name=name,
                event=UNDERPERFORM_EVENT,
                state=f"underperform@{hm}",
                summary=(
                    f"该强不强:冻结篮子 #{bc['basket_id']} 在涨(成员中位 {basket_med:+.2f}%)而它连续 {streak} 拍弱于"
                    f"{'篮子里同角色' if peer_basis == 'basket_same_role' else '篮子(角色空或同角色不足 3 只)'}中位 "
                    f"{row['rel_peer']:+.2f} 个点(本票 {pct:+.2f}% · 同伴中位 {peer_med:+.2f}% · {peer_n} 只)⇒ 必答减 / 留(引读数)"
                ),
                extra={
                    "readings": {
                        **{k: row[k] for k in ("pct", "peer_median", "rel_peer", "streak")},
                        "basket_median": basket_med,
                    },
                    "basket_id": bc["basket_id"],
                    "peer_basis": peer_basis,
                    "role": role,
                    "tick_ts": tick.isoformat(),
                    "thresholds": {
                        "gap_pp": th["gap_pp"],
                        "ticks": th["ticks"],
                        "source": th["source"],
                    },
                },
                line_key=lk,
            )
            out["events"].append({"code": c, "event": UNDERPERFORM_EVENT, "id": rid})
        # 🔴 B-9 票转弱 ②:落后篮子中位且跨两拍没收回(`basket_tick.behind_ticks ≥ 2`)⇒ `holding_basket_weak`(理由 lag)·
        #    同一持仓同一条理由一天叫一次(离开过再回来 ≥15 分钟可再叫 · 逐拍重放 `lag_hit`)
        lag_locked = _locked_today(c) if lag_hit is True else None
        if lag_locked is True:
            # 买入当天(T+1 卖不了)不叫「走或留」,只印读数(这一拍的 lag_hit 照落读数行)
            out.setdefault("printed_only", []).append(
                {"code": c, "reason": "lag", "why": "今天买入 · T+1 卖不了 ⇒ 只印读数"}
            )
        if (
            lag_hit is True
            and lag_locked is not True
            and rearm_fires(
                [(_hm_of(r["tick_ts"], now), r.get("lag_hit")) for r in day_flags] + [(hm, True)]
            )
        ):
            rid = emit_basket_weak(
                conn,
                d=d,
                now=now,
                code=c,
                name=name,
                reason="lag",
                ref=hm,
                detail=(
                    f"{hm} 那一拍票对篮子 #{bc['basket_id']} 中位 {_f(bt.get('stock_minus_median')):+.2f} 个点"
                    f"(≤ −{weak_gap_pp:g} · {weak_gap_basis})· "
                    f"已连续 {behind} 拍落后没收回(本票 {_f(bt.get('stock_pct'))}% · 篮子中位 {basket_med}% · "
                    f"上涨占比 {bt.get('up_share')}%)"
                ),
                extra={
                    "basket_id": bc["basket_id"],
                    "readings": {
                        k: bt.get(k)
                        for k in (
                            "stock_pct",
                            "median_pct",
                            "stock_minus_median",
                            "behind_ticks",
                            "up_share",
                        )
                    },
                    "tick_ts": tick.isoformat(),
                },
                line_key=lk,
            )
            out["events"].append({"code": c, "event": "holding_basket_weak", "id": rid})
        # 🔴 B-7「确认」:四条同时成立的那一拍发必答「升不升档」· 一天一次(离开过再回来 ≥15 分钟可再叫 · 逐拍重放)
        if confirm is True and rearm_fires(
            [(_hm_of(r["tick_ts"], now), r.get("confirm_hit")) for r in day_flags] + [(hm, True)]
        ):
            rid = emit_holding_event(
                conn,
                d=d,
                now=now,
                code=c,
                name=name,
                event=POSITIVE_EVENT,
                state=f"{CONFIRM_KIND}@{hm}",
                summary=(
                    f"持仓出现确认({hm} 那一拍 · 对着买入那一拍冻结的篮子):{confirm_why} ⇒ 必答升不升档"
                    "(加到确认档 / 满档 · 不加写读数 · 加仓放在回踩守住再起处 · 照常过快核 · 只加盈利仓)"
                ),
                extra={
                    "kind": CONFIRM_KIND,
                    "basket_id": bc["basket_id"],
                    "readings": {
                        "basket_state": bc["state"],
                        "basket_eq_pct": _f(bt.get("eq_pct")),
                        "bench_pct": bench,
                        "stock_minus_median": _f(bt.get("stock_minus_median")),
                        "price": price_now,
                        "cost": cost,
                    },
                    "tick_ts": tick.isoformat(),
                },
                line_key=lk,
            )
            out["events"].append({"code": c, "event": POSITIVE_EVENT, "id": rid})
    return out


def _hm_of(ts: datetime, now: datetime) -> str:
    """拍的时刻 ⇒ 'HH:MM'(按 `now` 的时区 · 与事件 state 同一口径)."""
    return ts.astimezone(now.tzinfo).strftime("%H:%M") if now.tzinfo else ts.strftime("%H:%M")


__all__ = [
    "BASKET_STATE_CN",
    "BENCH_MAX_AGE_MIN",
    "CONFIRM_KIND",
    "CONFIRM_STATES",
    "PEER_BASES",
    "PEER_MIN_SAME_ROLE",
    "DAILY_WAKE_AT",
    "DAILY_WAKE_UNTIL",
    "WEAK_ASK",
    "WEAK_DAYS_WAKE",
    "WALK_OR_STAY_REASONS",
    "WEAK_GAP_REASONS",
    "WEAK_REASONS",
    "weak_gap",
    "weak_gap_ok",
    "basket_close_rows",
    "basket_distribution_now",
    "basket_peer_stats",
    "daily_weak_reasons",
    "emit_basket_weak",
    "event_book_reasons",
    "event_fact_id",
    "run_basket_daily_wakes",
    "basket_context",
    "bench_pct_at",
    "judge_confirm",
    "rearm_fires",
    "tri_and",
    "UNDERPERFORM_GAP_PCT",
    "UNDERPERFORM_TICKS",
    "underperform_thresholds",
    "above_vwap_share",
    "judge_tick",
    "peer_stats",
    "run_holding_readings",
]
