"""分钟报价算买点(全盘复盘 12-03 · 批 2 路 B · 行为表 B-5 入场类别改四处 / B-12 反应速度 · 0-LLM · 永不下单).

## 它治的病

- **形态读数只给分钟线那一圈算**(M089 · M090):战术事件 5 分钟作业逐只取 1 分钟线,一拍要算 4 ~ 7 分钟,圈外的票五格全是
  「判不了」;顺势关的日子主线成员没有形态读数。
- **承接格比规则窄**(M010 · M089):只认「今天炸过板 / 近 10 日首板」,规则点名的「开盘后第一次回踩站回分时均价且缩量」认不出
  (11-30 09:55 承接格 0 / 625)。
- **从事实到看见 6 ~ 9 分钟**(M085 · M087 · M142 · M145):买点事件等 5 分钟作业、落库时间记开跑那一刻。

## 做什么

- **形态圈**(B-1 · `form_circle.circle_now`):谁有分钟级买点读数 · 形态圈 ⊂ 分钟报价圈(见那个模块)。
- **分钟报价算买点**(B-12 · `run_minute_forms`):分钟盯盘每一拍写完快照之后、同一进程,对形态圈每只票用当天每分钟的快照
  (现价 · 日高日低 · 分时均价 · 累计成交额)算 ⑥ 承接(开盘后第一次回踩站回分时均价且缩量)· ⑩ 趋势回踩的日内一半 ·
  ① ② ③ ⑯ 的回踩判定(战术事件同一组判据纯函数 · 分钟线由快照拼)· 逆向候选止跌;买点事件落 `intraday_analysis`
  (`task_id='minute_watch'` · 写完那一刻 `written_at`)。战术事件 5 分钟作业对形态圈的票不再逐只取 1 分钟线(用同一份快照拼)。
- **回封窗**(B-5 ⑤ · `reseal_window_now`):成员表回封窗那一格 ∧ 不是秒级回封(分钟报价一拍都没看到开板)—— 叫醒与写口
  放开涨停价下单用同一个判据。

## 边界(行为表 B-1)

竞价拍不判 · 新进圈前 `FORM_MIN_TICKS` 拍判不了 · 涨停封死 / 跌停 / 停牌不判 · 某拍报价缺 ⇒ 该票该拍各格 `unknown`(不印「否」)。

⚠️ 事件 = 机械条件已满足的提示,不是指令;本模块永不产判断、永不下单(红线 8)。
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any, NamedTuple

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 北京时区(盘中快照的 `at` 带 +08:00)
CN_TZ = timezone(timedelta(hours=8))
#: 买点事件落在分钟盯盘同一个任务下(事件流 / 机器记未解释 / 定时一页按任务名读)
TASK_ID = "minute_watch"

# ══ 判据常量(判据五件:① 定义 / ② 口径 / ③ 初值来源 / ④ 修正触发 · ⑤ 变更日志住 `constant_registry` · 登记由主会话并入)══

FORM_MIN_TICKS = 3
ABSORB_RUNUP_MIN_TICKS = 3
#: B-5 ⑥ · 承接「开盘后第一次回踩」要从开盘后这一刻之前就在看(快照序列第一拍不晚于它 · 更晚进圈的票看不到上冲段 ⇒ 判不了)·
#:   ③ 11-30 生产分钟盯盘 09:33 起 388 只 · 09:35 起 562 只在报价圈(盯盘面第一拍 09:31 那一拍 09:33 才落库)⇒ 留 5 分钟 · B 类
ABSORB_ENTRY_LATEST = "09:35"
ABSORB_SHRINK_RATIO = 0.6
ABSORB_SHRINK_KEY = "form.absorb_shrink_ratio"
#: B-5 ⑥ / ⑩ · 回踩带宽(%)= 战术事件「附近」带宽 `tactic_events.SUPPORT_BAND_PCT`(同一个数 · 不另立 · 运行时读那一份)
#: B-5 突破格判得了要的分钟线根数(= 战术事件 `judge_breakout` 的平台窗 15 + 放量窗 5 · 不另立 · 不足 ⇒ unknown 不印「否」)
BREAKOUT_MIN_BARS = 20

#: 新引擎事件类(叫醒面名字由 `tactic_events.wake_name` 映射:承接 ⇒ `absorb_held` · 趋势回踩 ⇒ `trend_pullback` · 逆向止跌 ⇒ `contra_stop_fall`)
EV_ABSORB_FIRST = "absorb_first"
EV_TREND = "trend_pullback"
EV_CONTRA = "contra_stop_fall"
NEW_EVENT_TYPES: tuple[str, ...] = (EV_ABSORB_FIRST, EV_TREND, EV_CONTRA)
#: 分钟盯盘写的买点叫醒名(战术事件不再写这几类 · `line_pulse.EVENT_WRITERS` 同步)
MINUTE_BUY_WAKES: frozenset[str] = frozenset(
    {"absorb_held", "weak_to_strong", "breakout_start", "trend_pullback", "contra_stop_fall"}
)
#: 事件中文名(分钟盯盘写的买点事件 · 引擎类 ⇒ 名)
EVENT_CN: dict[str, str] = {
    EV_ABSORB_FIRST: "⑥ 承接(开盘后第一次回踩站回分时均价且缩量)",
    EV_TREND: "⑩ 趋势回踩(回踩 5 / 10 / 20 日线缩量收回)",
    EV_CONTRA: "逆向候选止跌(先跌过 · 守住昨低 · 站回分时均价)",
}
_FALSIFY = (
    "事件是机械条件的提示不是判断:判据纯函数只认分钟盯盘当天每一拍的快照(现价 · 日高日低 · 分时均价 · 累计成交额)与夜里的日线;"
    "竞价拍不判 · 新进圈前 3 拍 / 涨停封死 / 跌停 / 停牌 / 报价缺 ⇒ 判不了(不印否);本模块永不下单(红线 8)"
)


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _bj(dt: datetime) -> datetime:
    """不带时区 = 北京墙钟(库会话 UTC+8 · 本模块所有时刻都按北京比)."""
    return dt.replace(tzinfo=CN_TZ) if dt.tzinfo is None else dt.astimezone(CN_TZ)


def _rows(conn: Any, sql: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params or {}))
        return [dict(r) for r in cur.fetchall()]


def _jsonb(obj: Any) -> Jsonb:
    return Jsonb(json.loads(json.dumps(obj, ensure_ascii=False, default=str)))


# ══ 分钟快照序列(分钟盯盘每拍的 `per_code` · 进程内缓存 · 库里换代即重建)══════════════


class Tick(NamedTuple):
    """一只票一拍的快照(分钟盯盘 `snapshot_row` 的子集 · 缺的留 None)."""

    at: datetime
    hm: str
    price: float | None
    high: float | None
    low: float | None
    vwap: float | None
    amt: float | None  # 累计成交额(万元 · 含竞价)
    sealed: bool | None
    up: float | None
    dn: float | None
    pre: float | None
    open: float | None
    status: str | None


def tick_of(at: datetime | str, snap: Mapping[str, Any] | None) -> Tick:
    """一拍快照 ⇒ `Tick`(纯函数 · `at` 是拍点时刻 · 快照缺 ⇒ 各格 None)."""
    t = at if isinstance(at, datetime) else datetime.fromisoformat(str(at))
    t = _bj(t)
    s = snap or {}
    sealed = s.get("sealed")
    return Tick(
        at=t,
        hm=t.strftime("%H:%M"),
        price=_f(s.get("price")),
        high=_f(s.get("high")),
        low=_f(s.get("low")),
        vwap=_f(s.get("vwap")),
        amt=_f(s.get("amount_wan")),
        sealed=sealed if isinstance(sealed, bool) else None,
        up=_f(s.get("limit_up")),
        dn=_f(s.get("limit_down")),
        pre=_f(s.get("pre_close")),
        open=_f(s.get("open")),
        status=(str(s.get("trade_status")) if s.get("trade_status") else None),
    )


#: 当天分钟盯盘摘要行的 id 范围(缓存换代:最早一行变了 / 缓存走到了库里没有的行 ⇒ 重建)
_SQL_SERIES_BOUNDS = f"""
SELECT min(id) AS lo, max(id) AS hi FROM intraday_analysis
 WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary'
"""
#: 指定几只票在 (after, upto] 这几行摘要里的快照(只回这几只 · 每行 `per_code` 只展开一次:`jsonb_each` 一遍过滤 ——
#:   按票逐个 `per_code->码` 会让每只票各解压一次整行(一行约 95 KB))
_SQL_SERIES = f"""
SELECT ia.id, ia.data_layer->>'at' AS at, e.key AS code, e.value AS s
  FROM intraday_analysis ia CROSS JOIN LATERAL jsonb_each(ia.data_layer->'per_code') AS e
 WHERE ia.date = %(d)s AND ia.task_id = '{TASK_ID}' AND ia.category = 'summary'
   AND ia.id > %(after)s AND ia.id <= %(upto)s AND e.key = ANY(%(codes)s)
 ORDER BY ia.id
"""
_SERIES_LOCK = threading.Lock()
_SERIES: dict[str, Any] = {}


def reset_caches() -> None:
    """清空进程内缓存(分钟快照序列 · 夜里日线上下文 · 角色与范围 · 形态圈与逆向候选)· 用例与跨日用."""
    from src.fetch import form_circle

    form_circle.reset_caches()
    with _SERIES_LOCK:
        _SERIES.clear()
    with _DAILY_LOCK:
        _DAILY.clear()
    with _SCOPE_LOCK:
        _SCOPE_CACHE.clear()


def series_for(
    conn: Any,
    d: date,
    codes: Iterable[str],
    *,
    push: tuple[int, datetime, Mapping[str, Mapping[str, Any]]] | None = None,
) -> dict[str, list[Tick]]:
    """这几只票当天每一拍的快照序列(旧 → 新)⇒ {码: [Tick…]}.

    进程内缓存(分钟盯盘与战术事件同一进程共用):库里已落、缓存里还没有的行按 id 增量读(新进圈的票补读它当天的全部历史);
    `push = (这一拍摘要行号, 拍点时刻, {码: 快照})` ⇒ 这一拍直接从内存接上(分钟盯盘写完快照之后调 · 不再回库读)。
    库里当天的摘要行换代(哪一天变了 / 当天最早一行变了)⇒ 整个重建。"""
    want = sorted({str(c) for c in codes if c})
    b = (_rows(conn, _SQL_SERIES_BOUNDS, {"d": d}) or [{}])[0]
    lo, hi = b.get("lo"), int(b.get("hi") or 0)
    push_id = int(push[0]) if push is not None else None
    with _SERIES_LOCK:
        # 只按「哪一天 · 当天第一行」换代:分钟盯盘这一拍刚接上内存、还没提交时,别的连接(战术事件)读到的 `hi` 会比缓存小 ——
        #   那不是换代,照用缓存(不重建 · 不回读)
        if _SERIES.get("d") != d or _SERIES.get("lo") != lo:
            _SERIES.clear()
            _SERIES.update({"d": d, "lo": lo, "last": 0, "by": {}})
        by: dict[str, list[Tick]] = _SERIES["by"]
        last = int(_SERIES["last"])
        upto = (push_id - 1) if push_id is not None else hi
        new = [c for c in want if c not in by]
        if new and last > 0:
            for r in _rows(conn, _SQL_SERIES, {"d": d, "codes": new, "after": 0, "upto": last}):
                by.setdefault(str(r["code"]), []).append(tick_of(r["at"], r.get("s")))
        for c in new:
            by.setdefault(c, [])
        if upto > last and by:
            for r in _rows(
                conn, _SQL_SERIES, {"d": d, "codes": sorted(by), "after": last, "upto": upto}
            ):
                by[str(r["code"])].append(tick_of(r["at"], r.get("s")))
            last = upto
        if push is not None and push_id is not None and push_id > last:
            _pid, at, snaps = push
            for c, lst in by.items():
                if c in snaps:
                    lst.append(tick_of(at, snaps[c]))
            last = push_id
        _SERIES["last"] = max(last, upto if upto > last else last)
        return {c: list(by.get(c) or []) for c in want}


def bars_from_series(ticks: Sequence[Tick]) -> list[Any]:
    """分钟快照序列 ⇒ 1 分钟线(`tactic_events.Bar` · 纯函数 · 战术事件那一组判据原样可用 · 不逐只取分钟线).

    每一拍一根:收 = 这一拍现价 · 开 = 上一拍现价(第一拍 = 当天开盘价)· 高 / 低 = 两拍现价与「这一拍日高 / 日低比上一拍新」
    那一格 · 量(股)= 两拍累计成交额之差 ÷ 现价(第一拍 = 累计额 ÷ 现价 · 含竞价)。报价缺的拍跳过(下一拍的量跨两分钟)。"""
    from src.fetch.tactic_events import Bar

    out: list[Any] = []
    prev: Tick | None = None
    last_amt: float | None = None
    for t in ticks:
        p = t.price
        if p is None or p <= 0 or not ("09:30" <= t.hm <= "15:00"):
            continue
        if prev is None:
            o = t.open if t.open and t.open > 0 else p
            hs = [x for x in (t.high, p, o) if x is not None and x > 0]
            ls = [x for x in (t.low, p, o) if x is not None and x > 0]
            v = (t.amt or 0.0) * 1e4 / p
        else:
            o = prev.price or p
            hs = [o, p]
            ls = [o, p]
            if t.high is not None and (prev.high is None or t.high > prev.high + 1e-9):
                hs.append(t.high)
            if t.low is not None and (prev.low is None or t.low < prev.low - 1e-9):
                ls.append(t.low)
            v = (
                max(0.0, t.amt - last_amt) * 1e4 / p
                if t.amt is not None and last_amt is not None
                else 0.0
            )
        out.append(Bar(t.hm, o, max(hs), min(ls), p, v))
        prev = t
        if t.amt is not None:
            last_amt = t.amt
    return out


def snap_true_lows(st: Mapping[str, Any], ticks: Sequence[Tick]) -> dict[str, Any]:
    """评审 events S5(12-04 主会话裁定 · 纯函数):分钟快照拼出的 bar 只答**日内形状**(高点在哪拍 · 低点后几分钟 · 涨跌分钟量 ·
    分时均价路径);价位判据里的「最低点」用快照**累计日低**(真日低 · 每拍快照 `low` 含分钟内刺穿)。

    - `true_day_low` = 各拍快照累计日低的最小(读不到 ⇒ 不加这一格 · 判据照 bar);`day_low` 取它与 bar 日低的小者(② 不破点火位 ·
      ③ 关键位不破 / 下探低都读 `day_low` —— bar 已在「创日内新低」那拍并入快照日低,两者通常相等,这里只兜报价缺那拍)。
    - ① 的「回踩最低点」`pullback_low`:日低在日内最高那一拍**之后**刷新 ⇒ 回踩那段就是新日低 ⇒ 用累计日低(精确 ·
      `pullback_low_exact=True`);没刷新 ⇒ 分钟内低看不见,`pullback_low` 只是拍点价(`pullback_low_exact=False`)——
      ① 的「不破昨低」按真日低兜(`tactic_events._above_prev_low`:真日低不破昨低 ⇒ 是;回踩刷新了日低 ⇒ 精确比;真日低是早盘
      留下的、在昨低下方 ⇒ 拍点回踩低离昨低不到两个支撑带宽 ⇒ 判不了 · 更远 ⇒ 是 · 方向 = 不把假回踩判成立)。"""
    out = dict(st)
    lows = [(t.hm, float(t.low)) for t in ticks if t.low is not None and t.low > 0]
    if not lows:
        return out
    tdl = min(v for _, v in lows)
    first_hm = next(hm for hm, v in lows if v <= tdl + 1e-9)
    out["true_day_low"] = tdl
    bl = out.get("day_low")
    if bl is None or tdl < float(bl) - 1e-9:
        out["day_low"] = tdl
        out["low_hm"] = first_hm
    hh = out.get("high_hm")
    if out.get("pullback_low") is not None and hh is not None:
        exact = first_hm > str(hh)
        out["pullback_low_exact"] = exact
        if exact:
            out["pullback_low"] = min(float(out["pullback_low"]), tdl)
    return out


# ══ 判不了的边界(行为表 B-1)════════════════════════════════════════════════


def gate(ticks: Sequence[Tick], now_hm: str) -> str | None:
    """这一拍这只票判不判得了形态(纯函数)⇒ 判不了的原因 · None = 判得了.

    竞价拍(< 09:31)· 这一拍报价缺(序列最后一拍不是这一拍 / 现价缺)· 停牌 · 涨停封死 · 跌停 · 新进圈前 `FORM_MIN_TICKS` 拍。"""
    if now_hm < "09:31":
        return "auction"
    if not ticks or ticks[-1].hm != now_hm or ticks[-1].price is None:
        return "missing"
    last = ticks[-1]
    if last.status not in (None, "", "交易"):
        return "suspended"
    if last.sealed is True:
        return "sealed"
    if last.dn is not None and last.price is not None and last.price <= last.dn + 0.005:
        return "limit_down"
    if sum(1 for t in ticks if t.price is not None) < FORM_MIN_TICKS:
        return "new_entry"
    return None


#: 🔴 12-03 B-14(M090):判不了占比数哪几格(分钟盯盘这一拍的形态格 · `run_minute_forms` 的 `cells`)
MINUTE_FORM_KEYS: tuple[str, ...] = (
    "absorb",
    "trend_pullback",
    "breakout",
    "weak_to_strong",
    "catch_up",
    "contra_stop_fall",
)
#: 进不了形态判定、但属于「判不了」的两种门(报价缺 · 新进圈拍数不够)· 其余门(竞价 · 停牌 · 封死 · 跌停)是本就不判
GATES_UNJUDGEABLE: frozenset[str] = frozenset({"missing", "new_entry"})


def forms_degraded_cells(cells: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """`run_minute_forms` 的形态格 ⇒ 数判不了占比用的格(纯函数):判不了的门 ⇒ 各格 `unknown` · 本就不判的门 ⇒ 不计 · 其余原样."""
    out: dict[str, dict[str, Any]] = {}
    for c, f in cells.items():
        g = (f or {}).get("gate")
        if g is None:
            out[c] = dict(f or {})
        elif g in GATES_UNJUDGEABLE:
            out[c] = dict.fromkeys(MINUTE_FORM_KEYS, "unknown")
    return out


GATE_CN: dict[str, str] = {
    "auction": "竞价拍不判",
    "missing": "这一拍报价缺",
    "suspended": "停牌不判",
    "sealed": "涨停封死不判",
    "limit_down": "跌停不判",
    "new_entry": f"新进圈前 {FORM_MIN_TICKS} 拍判不了",
}


def _rate(a: Tick, b: Tick) -> float | None:
    """两拍之间每个连续竞价分钟的成交额增量(万元 / 分钟 · 午休不计 · 读不到 ⇒ None)."""
    from src.fetch.line_facts import session_minutes

    if a.amt is None or b.amt is None:
        return None
    mins = max(1.0, float(session_minutes(a.at, b.at)))
    return max(0.0, b.amt - a.amt) / mins


def _mean(xs: Sequence[float | None]) -> float | None:
    ys = [x for x in xs if x is not None]
    return sum(ys) / len(ys) if ys else None


# ══ B-5 ⑥ 承接:开盘后第一次回踩站回分时均价且缩量 ═══════════════════════════════


def judge_absorb_first(
    ticks: Sequence[Tick],
    *,
    band_pct: float,
    shrink: float,
    entry_latest: str = ABSORB_ENTRY_LATEST,
) -> tuple[str, dict[str, Any]]:
    """⑥ 承接(纯函数 · 行为表 B-5 第一条原话)⇒ (格 yes / no / unknown, 依据).

    - 上冲段 = 序列第一拍起到日内高点那几拍(增量至少 `ABSORB_RUNUP_MIN_TICKS` 拍 · 第一拍的累计额含竞价 ⇒ 不算增量)∧ 高点那一拍
      离开过分时均价带(现价 > 均价 ×(1 + 带宽));
    - 回踩 = 之后第一次现价回到 分时均价 ×(1 + 带宽)以内或其下(「第一次」= 当天第一次满足 · 之后的回踩不再认);
    - 站回 = 回踩之后第一拍收在分时均价之上;
    - 缩量 = 回踩那几拍成交额增量均值 < 上冲段增量均值 × 缩量比。
    序列第一拍晚于 `entry_latest`(看不到上冲段)/ 增量读不到 ⇒ unknown;回踩中还没站回 ⇒ no(还没成立)。"""
    pts = [t for t in ticks if t.price is not None and t.vwap is not None]
    if not pts:
        return "unknown", {"why": "报价缺(现价 / 分时均价)"}
    if pts[0].hm > entry_latest:
        return "unknown", {"why": f"{pts[0].hm} 才进报价圈 · 看不到开盘后的上冲段"}
    b = band_pct / 100.0
    inc: list[float | None] = [None, *[_rate(pts[i - 1], pts[i]) for i in range(1, len(pts))]]
    hi_i = 0
    j: int | None = None
    for i in range(1, len(pts)):
        p, v = pts[i].price or 0.0, pts[i].vwap or 0.0
        hp = pts[hi_i].price or 0.0
        runup_ok = hi_i >= ABSORB_RUNUP_MIN_TICKS and hp > (pts[hi_i].vwap or 0.0) * (1 + b)
        if i > hi_i and p < hp and p <= v * (1 + b) and runup_ok:
            j = i
            break
        if p > hp:
            hi_i = i
    base: dict[str, Any] = {
        "high": pts[hi_i].price,
        "high_hm": pts[hi_i].hm,
        "runup_ticks": hi_i,
        "band_pct": band_pct,
        "shrink": shrink,
        "series_from": pts[0].hm,
    }
    if j is None:
        return "no", {
            **base,
            "why": "还没有第一次回踩(上冲段不足 3 拍 / 没离开过均价带 / 没回到均价带)",
        }
    k = next((i for i in range(j + 1, len(pts)) if (pts[i].price or 0) > (pts[i].vwap or 0)), None)
    base.update(pullback_hm=pts[j].hm, pullback_price=pts[j].price, pullback_vwap=pts[j].vwap)
    if k is None:
        return "no", {**base, "why": f"{pts[j].hm} 第一次回踩到分时均价带 · 还没站回"}
    ru = _mean(inc[1 : hi_i + 1])
    pb = _mean(inc[j:k])
    base.update(
        reclaim_hm=pts[k].hm,
        reclaim_price=pts[k].price,
        runup_rate=None if ru is None else round(ru, 2),
        pullback_rate=None if pb is None else round(pb, 2),
    )
    if ru is None or pb is None or ru <= 0:
        return "unknown", {**base, "why": "成交额增量读不到 ⇒ 缩量判不了"}
    base["ratio"] = round(pb / ru, 3)
    if pb < ru * shrink:
        return "yes", {
            **base,
            "why": f"{pts[j].hm} 第一次回踩分时均价 · {pts[k].hm} 站回 · 回踩增量 / 上冲增量 {pb / ru:.2f} < {shrink:g}",
        }
    return "no", {
        **base,
        "why": f"第一次回踩放量(回踩增量 / 上冲增量 {pb / ru:.2f} ≥ {shrink:g})· 当天不再认",
    }


# ══ B-5 ⑩ 趋势回踩(不限中军)══════════════════════════════════════════════════


def tri_and(*xs: bool | None) -> bool | None:
    """三值与(纯函数):任一已知不成立 ⇒ False;其余有读不到 ⇒ None;全成立 ⇒ True."""
    if any(x is False for x in xs):
        return False
    if any(x is None for x in xs):
        return None
    return True


def trend_pullback_intraday(
    ticks: Sequence[Tick], mas: Mapping[str, float | None], *, band_pct: float, shrink: float
) -> tuple[str, dict[str, Any]]:
    """⑩ 的日内一半(纯函数):回踩到 5 / 10 / 20 日线(±带宽)∧ 回踩那几拍缩量(同 ⑥ 口径:回踩增量均值 < 之前各拍增量均值 × 缩量比)
    ∧ 此刻收回到该均线之上 ⇒ (yes / no / unknown, 依据).

    回踩段 = 到上一拍为止连续落在 均线 ×(1 ± 带宽)里的那几拍,且它之前那一拍在带上方(从上面回落下来 · 自下而上碰线不算回踩);
    收回 = 此刻现价 > 均线 ×(1 + 带宽)· 或回踩段里跌到过均线以下而此刻站回均线之上。均线按 5 → 10 → 20 取第一条成立的。"""
    pts = [t for t in ticks if t.price is not None]
    known = {k: _f(v) for k, v in mas.items() if _f(v) is not None and (_f(v) or 0) > 0}
    if not known:
        return "unknown", {"why": "均线读不到(夜里日线不足)"}
    if len(pts) < 2:
        return "unknown", {"why": "分钟行不够"}
    b = band_pct / 100.0
    inc: list[float | None] = [None, *[_rate(pts[i - 1], pts[i]) for i in range(1, len(pts))]]
    now = pts[-1]
    tried: dict[str, str] = {}
    for name in ("ma5", "ma10", "ma20"):
        ma = known.get(name)
        if ma is None:
            continue
        lo_b, hi_b = ma * (1 - b), ma * (1 + b)
        e1 = len(pts) - 2
        e0 = e1
        while e0 >= 0 and lo_b <= (pts[e0].price or 0) <= hi_b:
            e0 -= 1
        e0 += 1
        if e0 > e1:
            tried[name] = "上一拍不在均线带里"
            continue
        if e0 == 0 or (pts[e0 - 1].price or 0) <= hi_b:
            tried[name] = "不是从带上方回落下来"
            continue
        dipped = any((pts[i].price or 0) <= ma for i in range(e0, e1 + 1))
        p = now.price or 0.0
        if not (p > hi_b or (dipped and p > ma)):
            tried[name] = "此刻还没收回到均线之上"
            continue
        before = _mean(inc[1:e0])
        during = _mean(inc[e0 : e1 + 1])
        info = {
            "ma": name,
            "ma_value": round(ma, 4),
            "pullback_hm": pts[e0].hm,
            "reclaim_hm": now.hm,
            "band_pct": band_pct,
            "shrink": shrink,
            "before_rate": None if before is None else round(before, 2),
            "pullback_rate": None if during is None else round(during, 2),
        }
        if (
            len(inc[1:e0]) < ABSORB_RUNUP_MIN_TICKS
            or before is None
            or during is None
            or before <= 0
        ):
            return "unknown", {
                **info,
                "why": "回踩之前的分钟行不够 / 成交额增量读不到 ⇒ 缩量判不了",
            }
        if during < before * shrink:
            return "yes", {
                **info,
                "why": f"{pts[e0].hm} 回踩 {name}({ma:.2f})· {now.hm} 收回 · 回踩增量 / 之前 {during / before:.2f} < {shrink:g}",
            }
        tried[name] = f"回踩放量(回踩增量 / 之前 {during / before:.2f} ≥ {shrink:g})"
    return "no", {"why": "没有回踩缩量收回的均线", "tried": tried}


def judge_trend_pullback(
    ticks: Sequence[Tick],
    mas: Mapping[str, float | None],
    *,
    above_rising_ma20: bool | None,
    object_state: str | None,
    band_pct: float,
    shrink: float,
) -> tuple[str, dict[str, Any]]:
    """⑩ 趋势回踩(纯函数 · 行为表 B-5 · 不限中军)⇒ (yes / no / unknown, 依据):所属对象状态不是派发确认 ∧ 票站上上行 MA20
    (路 A 跨日读数 · 夜里算好)∧ 日内一半成立。任一已知不成立 ⇒ no;其余有读不到(跨日读数缺 · 对象状态缺)⇒ unknown(不印「否」)。"""
    intr, info = trend_pullback_intraday(ticks, mas, band_pct=band_pct, shrink=shrink)
    st_ok = None if object_state is None else object_state != "distribution"
    got = tri_and(
        {"yes": True, "no": False}.get(intr),
        above_rising_ma20,
        st_ok,
    )
    info = {
        **info,
        "intraday": intr,
        "above_rising_ma20": above_rising_ma20,
        "object_state": object_state,
    }
    if got is True:
        return "yes", info
    if got is False:
        why = (
            info.get("why")
            if intr == "no"
            else ("所属对象派发确认" if st_ok is False else "没站上上行 MA20")
        )
        return "no", {**info, "why": why}
    miss = [
        n
        for n, v in (
            ("日内一半", {"yes": True, "no": False}.get(intr)),
            ("站上上行 MA20(跨日读数)", above_rising_ma20),
            ("所属对象状态", st_ok),
        )
        if v is None
    ]
    return "unknown", {**info, "why": "判不了:" + " · ".join(miss) + " 读不到"}


# ══ 逆向候选止跌(B-10 ⑤ `contra_stop_fall` 的判据 · 本组出)═══════════════════════


def judge_contra_stop_fall(
    ticks: Sequence[Tick], prev_low: float | None
) -> tuple[str, dict[str, Any]]:
    """逆向候选池里的票出现止跌形态(纯函数)⇒ (yes / no / unknown, 依据):先跌过(日内最低 < 昨收)∧ 守住昨低(日内最低 ≥ 昨日最低)
    ∧ 站回分时均价(此刻现价 > 分时均价 · 之前某一拍在均价或其下)。昨低 / 昨收 / 均价读不到 ⇒ unknown。"""
    pts = [t for t in ticks if t.price is not None]
    if not pts:
        return "unknown", {"why": "报价缺"}
    now = pts[-1]
    if prev_low is None or now.pre is None or now.low is None or now.vwap is None:
        return "unknown", {"why": "昨低 / 昨收 / 日内最低 / 分时均价读不到"}
    info: dict[str, Any] = {
        "prev_low": prev_low,
        "pre_close": now.pre,
        "day_low": now.low,
        "price": now.price,
        "vwap": now.vwap,
    }
    fell = now.low < now.pre - 0.005
    held = now.low >= prev_low - 0.005
    below_before = any(t.vwap is not None and (t.price or 0) <= t.vwap for t in pts[:-1])
    above_now = (now.price or 0) > now.vwap
    info.update(fell=fell, held=held, below_vwap_before=below_before, above_vwap_now=above_now)
    if fell and held and below_before and above_now:
        return "yes", {
            **info,
            "why": f"先跌过(低 {now.low} < 昨收 {now.pre})· 守住昨低 {prev_low} · 站回分时均价 {now.vwap}",
        }
    why = (
        "今天没跌过昨收"
        if not fell
        else "跌破昨低"
        if not held
        else "还没站回分时均价"
        if not above_now
        else "一直在分时均价上方(没有站回这一下)"
    )
    return "no", {**info, "why": why}


# ══ B-5 ⑪ 补涨确认(读数 · 不是事件)══════════════════════════════════════════


def catch_up_confirm(
    *,
    leader_ok: bool | None,
    in_low_group: bool | None,
    leads_low_group: bool | None,
    sealed: bool | None,
) -> tuple[str, str]:
    """⑪ 补涨确认(纯函数 · 行为表 B-5 · M012)⇒ (yes / no / unknown, 一句):龙头当日没断(没炸板也没低于昨收)∧ 本票在同对象低位组
    (5 日涨幅在对象内后 50%)∧ 此刻在低位组里领涨(`rel_obj_now_pct` 组内第一)∧ 还没封。读不到 ⇒ unknown(不印「否」)。"""
    not_sealed = None if sealed is None else not sealed
    got = tri_and(leader_ok, in_low_group, leads_low_group, not_sealed)
    parts = {
        "龙头当日没断": leader_ok,
        "在低位组": in_low_group,
        "低位组领涨": leads_low_group,
        "还没封": not_sealed,
    }
    if got is True:
        return "yes", "补涨确认:" + " · ".join(parts)
    if got is False:
        return "no", "不成立:" + " · ".join(k for k, v in parts.items() if v is False)
    return "unknown", "判不了:" + " · ".join(k for k, v in parts.items() if v is None) + " 读不到"


def leader_unbroken(ticks: Sequence[Tick]) -> bool | None:
    """龙头当日没断(纯函数):当天没炸板(触过涨停之后又跌回涨停价下 0.5% 以下 · 与持仓炸板同口径)∧ 此刻不低于昨收 · 读不到 ⇒ None."""
    from src.fetch.minute_watch import BLOWUP_BREAK_PCT

    pts = [t for t in ticks if t.price is not None]
    if not pts or pts[-1].pre is None:
        return None
    touched = False
    for t in pts:
        if t.up is None:
            return None
        if t.high is not None and t.high >= t.up - 0.005:
            touched = True
        if touched and (t.price or 0) <= t.up * (1 - BLOWUP_BREAK_PCT):
            return False
    return (pts[-1].price or 0) >= pts[-1].pre - 0.005


# ══ B-5 ⑤ 回封窗:叫醒与写口同一个判据 ═════════════════════════════════════════

#: 成员表这只票截至此刻最新一拍的可买性(回封窗那一格 · `member_facts.buyability_of` 写)
#: 🔴 评审 money S1(12-04 主会话裁定):回封窗读成员表那一拍的新鲜度 —— 最新一拍离此刻超过这么多分钟 ⇒ 判不了 ⇒ 不放行涨停价下单
#:   ① 定义:`now − tick_ts` 的上限(分钟)② 口径:成员表 5 分钟一拍(读数作业)③ 初值来源:5 分钟一拍 + 2 分钟作业耗时余量 = 7
#:   ④ 修正触发:读数作业一拍耗时 p95 超过 2 分钟(`job_run_receipts`)⇒ 复审 ⑤ B 类(起步值 · 主会话登常数)
RESEAL_TICK_FRESH_MIN = 7.0
_SQL_MEMBER_BUYABILITY = """
SELECT tick_ts, buyability FROM line_member_tick
 WHERE trade_date = %(d)s AND code = %(c)s AND tick_ts <= %(t)s ORDER BY tick_ts DESC LIMIT 1
"""
#: 这只票最近几分钟的分钟快照(秒级回封判据 · 只读窗口里那几行)
_SQL_RECENT_SNAPS = f"""
SELECT data_layer->>'at' AS at, data_layer->'per_code'->%(c)s AS s FROM intraday_analysis
 WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary'
   AND (data_layer->>'at')::timestamptz >= %(since)s AND (data_layer->>'at')::timestamptz <= %(t)s
   AND data_layer->'per_code' ? %(c)s
 ORDER BY id
"""


def seconds_reseal(ticks: Sequence[Tick], now: datetime, window_min: float) -> bool | None:
    """秒级回封(纯函数 · 行为表 B-5 ⑤「只秒级回封做不了」):此刻往前 `window_min` + 1 个连续竞价分钟里,分钟报价**一拍都没看到开板**
    (每一拍现价都在涨停价)⇒ True;看到过开着的一拍 ⇒ False;这段一拍都没有 / 涨停价缺 ⇒ None(判不了)."""
    from src.fetch.line_facts import session_minutes

    t = _bj(now)
    recent = [
        x
        for x in ticks
        if x.price is not None
        and x.up is not None
        and x.at <= t
        and session_minutes(x.at, t) <= window_min + 1
    ]
    if not recent:
        return None
    return all((x.price or 0) >= (x.up or 0) - 0.005 for x in recent)


def reseal_window_now(
    conn: Any, code: str, now: datetime
) -> tuple[bool | None, str, dict[str, Any]]:
    """回封窗此刻算不算买得到(行为表 B-5 ⑤ · 叫醒与写口放开涨停价下单**同一个判据**)⇒ (True / False / None 判不了, 一句, 依据).

    = 成员表这只票此刻最新一拍可买性 = `reseal_window`(开板后回封 `member_facts.RESEAL_WINDOW_MIN` 分钟内)∧ 不是秒级回封
    (`seconds_reseal`:分钟报价在窗口里一拍都没看到开板 ⇒ 做不了)。秒级判不了(这几分钟没有快照)⇒ 照成员表回封窗(不改动作)。"""
    from src.fetch.member_facts import RESEAL_WINDOW_MIN

    t = _bj(now)
    d = t.date()
    rows = _rows(conn, _SQL_MEMBER_BUYABILITY, {"d": d, "c": code, "t": t})
    if not rows:
        return None, "成员表这只票此刻没有一拍(回封窗判不了)", {}
    b = str(rows[0].get("buyability") or "")
    basis: dict[str, Any] = {"member_tick": rows[0].get("tick_ts"), "buyability": b or None}
    tick_at = rows[0].get("tick_ts")
    age = (t - _bj(tick_at)).total_seconds() / 60.0 if isinstance(tick_at, datetime) else None
    basis["member_tick_age_min"] = None if age is None else round(age, 1)
    if age is None or age > RESEAL_TICK_FRESH_MIN:
        # 旧拍(作业停摆 · 掉出成员表 · 午休跨拍)⇒ 判不了 ⇒ 不放行(修前没有新鲜度 · 十几分钟前的回封窗仍放行涨停价排队)
        return (
            None,
            f"成员表最新一拍离此刻 {'读不到' if age is None else f'{age:.1f} 分钟'}(> {RESEAL_TICK_FRESH_MIN:g})· 回封窗判不了",
            basis,
        )
    if b != "reseal_window":
        return False, f"成员表可买性 {b or '读不到'}(不在回封窗)", basis
    since = t - timedelta(minutes=float(RESEAL_WINDOW_MIN) + 1 + 90)  # 跨午休也取得到窗口里那几拍
    ticks = [
        tick_of(r["at"], r.get("s"))
        for r in _rows(conn, _SQL_RECENT_SNAPS, {"d": d, "c": code, "since": since, "t": t})
        if r.get("s") is not None
    ]
    sec = seconds_reseal(ticks, t, float(RESEAL_WINDOW_MIN))
    basis["seconds_reseal"] = sec
    if sec is True:
        return False, "秒级回封(分钟报价在回封窗里一拍都没看到开板)· 做不了", basis
    tail = "" if sec is False else "(分钟报价判不了是不是秒级回封 · 照成员表回封窗)"
    return True, f"成员表回封窗{tail}", basis


# ══ 夜里的日线上下文(一天一次 · 进程内缓存)═══════════════════════════════════

_DAILY_LOCK = threading.Lock()
_DAILY: dict[str, Any] = {}


def mas_of(daily_desc: Sequence[Mapping[str, Any]]) -> dict[str, float | None]:
    """5 / 10 / 20 日线(纯函数 · `daily_desc` = 今天之前的日线 新 → 旧 · 收盘按复权因子折到最近一日口径 · 不足 ⇒ None)."""
    if not daily_desc:
        return {"ma5": None, "ma10": None, "ma20": None}
    af0 = _f(daily_desc[0].get("adj_factor"))
    closes: list[float | None] = []
    for r in daily_desc[:20]:
        c, af = _f(r.get("close")), _f(r.get("adj_factor"))
        closes.append(c * af / af0 if c is not None and af and af0 else c)
    out: dict[str, float | None] = {}
    for k in (5, 10, 20):
        xs = [c for c in closes[:k] if c is not None]
        out[f"ma{k}"] = round(sum(xs) / k, 4) if len(xs) == k else None
    return out


# rule:readings.cross_day
def daily_ctx(conn: Any, d: date, codes: Sequence[str], now: datetime) -> dict[str, dict[str, Any]]:
    """这几只票夜里的日线上下文(战术事件 `day_context` 同一份 + 5 / 10 / 20 日线 + 跨日读数 · 一天一次 · 新进圈的补算)."""
    from src.fetch.tactic_events import _SQL_DAILY, day_context

    with _DAILY_LOCK:
        if _DAILY.get("d") != d:
            _DAILY.clear()
            _DAILY.update({"d": d, "ctx": {}})
        have: dict[str, dict[str, Any]] = _DAILY["ctx"]
        need = sorted({str(c) for c in codes} - set(have))
    if need:
        names = {
            str(r["code"]): str(r.get("name") or "")
            for r in _rows(
                conn, "SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": need}
            )
        }
        daily: dict[str, list[dict[str, Any]]] = {}
        for r in _rows(conn, _SQL_DAILY, {"codes": need, "d": d, "n": 35}):
            daily.setdefault(str(r["code"]), []).append(r)
        cross: dict[str, dict[str, Any]] = {}
        try:
            from src.fetch.cross_day_readings import cross_day_for

            with conn.transaction():
                cross = dict(cross_day_for(conn, need, now) or {})
        except Exception as e:  # noqa: BLE001 · 跨日读数读不到 ⇒ 那几格判不了(不当否)
            logger.warning(f"minute_forms · 跨日读数读不到 · {type(e).__name__}: {e!s:.80}")
        got = {}
        for c in need:
            dd = daily.get(c) or []
            got[c] = {
                **day_context(c, names.get(c), d, dd),
                **mas_of(dd),
                "cross": dict(cross.get(c) or {}),
            }
        with _DAILY_LOCK:
            if _DAILY.get("d") == d:
                _DAILY["ctx"].update(got)
    with _DAILY_LOCK:
        return {str(c): dict(_DAILY["ctx"].get(str(c)) or {}) for c in codes}


# ══ B-12 · 分钟盯盘那一拍算买点(写完快照之后 · 同一进程)══════════════════════════

#: 本模块写的买点事件的引擎类(去重按它认 · 分钟盯盘自己的持仓事件不在里面)
BUY_ENGINE_TYPES: tuple[str, ...] = (
    "leader_divergence",
    "lps_pullback",
    "spring",
    "breakout",
    EV_ABSORB_FIRST,
    EV_TREND,
    EV_CONTRA,
)
_SQL_EMITTED_BUY = f"""
SELECT DISTINCT ON (code, et) code, et, st FROM (
  SELECT id, stock_codes->>0 AS code, analysis_layer->>'event_type' AS et,
         COALESCE(analysis_layer->>'dedupe_state', analysis_layer->>'state') AS st
    FROM intraday_analysis WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly'
     AND analysis_layer->>'event_type' = ANY(%(ets)s)
) t ORDER BY code, et, id DESC
"""
_SQL_LAST_REARM = f"""
SELECT analysis_layer->'forms_rearm' AS x FROM intraday_analysis
 WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary' AND analysis_layer ? 'forms_rearm'
 ORDER BY id DESC LIMIT 1
"""
_SQL_LAST_WAKE_AT = f"""
SELECT DISTINCT ON (code, ev) code, ev, at FROM (
  SELECT id, stock_codes->>0 AS code, analysis_layer->'wake'->>'event' AS ev, data_layer->>'at' AS at
    FROM intraday_analysis WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly'
     AND analysis_layer ? 'wake' AND analysis_layer->>'event_type' = ANY(%(ets)s)
) t ORDER BY code, ev, id DESC
"""
_SQL_CONTRA_MUST_TODAY = f"""
SELECT DISTINCT stock_codes->>0 AS code FROM intraday_analysis
 WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly'
   AND analysis_layer->>'event_type' = '{EV_CONTRA}'
   AND (analysis_layer->'wake'->>'must_answer')::boolean IS TRUE
"""
#: 同票当天第二次起的逆向止跌那一行的说明(进定时一页 · 照推不静默)
CONTRA_REPEAT_NOTE = (
    "同一只票今天已必答过一次逆向止跌 ⇒ 这次进定时一页(想等就登记条件盯 · 条件成立再叫)"
)
_SQL_UPDATE_SUMMARY = (
    "UPDATE intraday_analysis SET analysis_layer = analysis_layer || %(x)s WHERE id = %(id)s"
)
_SCOPE_LOCK = threading.Lock()
_SCOPE_CACHE: dict[str, Any] = {}


def _scope_now(
    conn: Any,
    t: datetime,
    *,
    plan: Mapping[str, Any] | None,
    holdings: Sequence[Mapping[str, Any]],
    notes: list[str],
) -> dict[str, Any]:
    """角色与 ② 买点必答的范围(战术事件同一组函数:`build_roles` · `pool_scope` · `split_pool`)· 按成员表那一拍换代缓存."""
    from src.fetch import tactic_events as te
    from src.fetch.line_pulse import playbook_books

    d = t.date()
    from src.fetch.form_circle import _SQL_MEMBER_TICK

    mt = (_rows(conn, _SQL_MEMBER_TICK, {"d": d, "t": t}) or [{}])[0].get("t")
    key = (d, mt, tuple(sorted(str(h.get("code")) for h in holdings)))
    with _SCOPE_LOCK:
        if _SCOPE_CACHE.get("key") == key:
            return dict(_SCOPE_CACHE)
    members: dict[str, dict[str, Any]] = {}
    lines: dict[str, dict[str, Any]] = {}
    try:
        with conn.transaction():
            members = {str(r["code"]): r for r in _rows(conn, te._SQL_SURFACE, {"d": d, "t": t})}
            lines = {
                str(r["line_key"]): r for r in _rows(conn, te._SQL_LINE_LEADERS, {"d": d, "t": t})
            }
    except Exception as e:  # noqa: BLE001 · 成员表读不到 ⇒ 角色只剩持仓(写 notes)
        notes.append(f"成员表读不到({type(e).__name__}: {e!s:.60})")
    roles = te.build_roles(plan, holdings, members, lines)
    pool_notes: list[str] = []
    detail: dict[str, dict[str, Any]] = {}
    books: dict[str, Any] = {"readable": False, "open": {}, "keys": {}, "codes": {}}
    pool_all: dict[str, str] = {}
    try:
        books = playbook_books(conn, d, pool_notes)
        pool_all = te.pool_scope(
            conn, d, t, members, holdings, pool_notes, detail=detail, books=books
        )
    except Exception as e:  # noqa: BLE001 · 范围读不到 ⇒ 这一拍没有票升必答(写 notes · 不当没有)
        notes.append(f"打法表范围读不到({type(e).__name__}: {e!s:.60})")
    pool, pool_roles = te.split_pool(pool_all, detail, books)
    for c in pool_all:
        roles.setdefault(c, {"in_line": False, "holding": False, "is_leader": False}).update(
            pool_roles[c]
        )
    got = {
        "key": key,
        "roles": roles,
        "members": members,
        "pool": pool,
        "books": books,
        "notes": pool_notes,
    }
    with _SCOPE_LOCK:
        _SCOPE_CACHE.clear()
        _SCOPE_CACHE.update(got)
    return dict(got)


def _hit(code: str, et: str, state: str, summary: str, info: Mapping[str, Any]) -> Any:
    from src.fetch.tactic_events import Hit

    return Hit(
        code,
        et,
        state,
        summary,
        {k: v for k, v in info.items() if k != "why"},
        {"form": "yes", "why": info.get("why")},
    )


def _quote_of(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    return dict(raw or {})


# rule:desk.rearm_dedupe
def contra_wake_fields(
    role: Mapping[str, Any], contra_on: bool, *, answered_today: bool = False
) -> dict[str, Any]:
    """逆向止跌 `contra_stop_fall` 的叫醒块(纯函数 · B-10 ⑤ · 评审 events S1):逆向账开着 ∧ 合格 ⇒ 必答;
    走不掉类硬旗 / 封死(B-3 ①)⇒ 进定时一页并写「不合格 · 哪面旗」;合格但今天装不下(B-3 ②)⇒ 照推必答并标「值得买 · 今天装不下」;
    逆向账关着 ⇒ 进定时一页;🔴 同一只票今天已必答过一次(`answered_today`)⇒ 这次进定时一页(用户 12-04 定 D1(略)·
    12-04 普跌上午无打法表实测 141 条 / 66 只、卡莱特叫 5 次 · 想等就登记条件盯)."""
    from src.fetch.line_pulse import (
        ANSWER_DIGEST,
        ANSWER_MUST,
        NO_ROOM_ANSWER,
        NO_ROOM_LABEL,
        SCOPE_CONTRA_BOOK,
        answer_of,
    )

    bad = role.get("unqualified")
    sc_ = [SCOPE_CONTRA_BOOK] if (contra_on and not bad) else []
    ans = answer_of("contra_stop_fall", sc_)
    out: dict[str, Any] = {"scope": sc_, "answer": ans, "must_answer": ans == ANSWER_MUST}
    if out["must_answer"] and answered_today:
        out.update(answer=ANSWER_DIGEST, must_answer=False, repeat_note=CONTRA_REPEAT_NOTE)
        return out
    if bad:
        out["unqualified"] = f"不合格 · {bad}"
    elif role.get("no_room") and out["must_answer"]:
        out["no_room"] = {
            "label": NO_ROOM_LABEL,
            "keys": [str(x.get("key")) for x in role["no_room"]],
            "line": " · ".join(str(x.get("msg") or x.get("key")) for x in role["no_room"]),
            "answer": NO_ROOM_ANSWER,
        }
    return out


# rule:desk.pass_must_record
# rule:desk.rearm_dedupe
# rule:desk.capability_boundary
# rule:face.form_circle
# rule:meta.rolling_thresholds
def run_minute_forms(
    conn: Any,
    now: datetime,
    *,
    uni: Mapping[str, Mapping[str, Any]],
    snaps: Mapping[str, Mapping[str, Any]],
    quotes: Mapping[str, Mapping[str, Any]],
    summary_id: int,
    circle: Mapping[str, Mapping[str, Any]],
    plan: Mapping[str, Any] | None,
    holdings: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """分钟盯盘一拍写完快照之后:对形态圈每只票用当天分钟快照算买点(⑥ 承接 · ⑩ 趋势回踩日内一半 · ① ② ③ ⑯ 回踩判定 · 逆向候选止跌)
    ⇒ 去重后落买点事件(`task_id='minute_watch'` · 叫醒块同战术事件 · 范围与两种「买不了」照 B-3 / B-10)· 把形态格与去重状态写回这一拍
    摘要行(`analysis_layer.forms` / `forms_rearm`)⇒ 返 {circle, judged, candidates, events, ms}(调用方提交事务)."""
    import copy
    from time import perf_counter

    from src.analytics.rolling_thresholds import current
    from src.core.time_utils import injected_clock
    from src.fetch import tactic_events as te
    from src.fetch.line_pulse import book_on
    from src.fetch.minute_watch import _SQL_INSERT, _meta

    t0 = perf_counter()
    t = _bj(now)
    d = t.date()
    hm = t.strftime("%H:%M")
    errs: dict[str, str] = {}
    notes: list[str] = []
    codes = sorted(str(c) for c in circle)
    push_snaps = {str(c): dict(snaps.get(c) or {}) for c in uni}
    ser = series_for(conn, d, codes, push=(int(summary_id), t, push_snaps))
    ctx = daily_ctx(conn, d, codes, t)
    try:
        wyk: dict[str, Any] | None = te.wyckoff_thresholds(conn, t)
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 常量
        errs["wyckoff"] = f"{type(e).__name__}: {e!s:.60}"
        wyk = None
    try:
        shrink = float(current(ABSORB_SHRINK_KEY, ABSORB_SHRINK_RATIO, conn=conn, as_of=t))
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 起步值
        errs["shrink"] = f"{type(e).__name__}: {e!s:.60}"
        shrink = ABSORB_SHRINK_RATIO
    rvol_min = _f((wyk or {}).get("effort_rvol_min")) or te.EFFORT_RVOL_MIN
    band = te.SUPPORT_BAND_PCT
    sc = _scope_now(conn, t, plan=plan, holdings=holdings, notes=notes)
    roles: dict[str, dict[str, Any]] = copy.deepcopy(sc["roles"])
    pool: Mapping[str, str] = sc["pool"]
    books: Mapping[str, Any] = sc["books"]
    contra_on = book_on(books, "contra")
    contra_pool = {c for c in codes if "contra" in (circle[c].get("reasons") or [])} | {
        str(c) for c, bs in (books.get("codes") or {}).items() if "contra" in set(bs)
    }
    leaders = {c for c, r in roles.items() if r.get("is_leader")}
    cells: dict[str, dict[str, Any]] = {}
    hits: list[Any] = []
    judged: set[str] = set()
    for c in codes:
        tk = ser.get(c) or []
        why = gate(tk, hm)
        if why:
            cells[c] = {"gate": why, "why": GATE_CN.get(why, why)}
            continue
        judged.add(c)
        role = roles.setdefault(c, {"in_line": False, "holding": False, "is_leader": False})
        cx = dict(ctx.get(c) or {})
        last = tk[-1]
        if last.up:
            cx.update(limit_up=last.up, limit_down=last.dn)
        bars = bars_from_series(tk)
        st = snap_true_lows(
            te.intraday_stats(
                None, bars, prev_close=_f(cx.get("prev_close")), avg_vol=_f(cx.get("avg_vol"))
            ),
            tk,
        )
        found: list[Any] = []
        try:
            for h in (
                te.judge_leader(c, st, cx, role, bars),
                te.judge_lps(c, st, cx, role),
                te.judge_spring(c, st, cx, role, None, bars, now_hm=hm),
                te.judge_breakout(c, st, cx, role, bars, rvol_min=rvol_min),
            ):
                if h is not None:
                    found.append(h)
        except Exception as e:  # noqa: BLE001 · 一只票的判据挂了只少这一只
            errs.setdefault("judge", f"{c} {type(e).__name__}: {e!s:.80}")
        buy = [h for h in found if te.wake_name(h.event_type, h.state, role) in MINUTE_BUY_WAKES]
        a_cell, a_info = judge_absorb_first(tk, band_pct=band, shrink=shrink)
        if a_cell == "yes":
            buy.append(
                _hit(
                    c,
                    EV_ABSORB_FIRST,
                    f"first@{a_info['pullback_hm']}",
                    f"⑥ 承接:{a_info['why']}",
                    a_info,
                )
            )
        mas = {k: cx.get(k) for k in ("ma5", "ma10", "ma20")}
        arm_raw = (cx.get("cross") or {}).get("above_rising_ma20")
        arm = arm_raw if isinstance(arm_raw, bool) else None
        intr, _ii = trend_pullback_intraday(tk, mas, band_pct=band, shrink=shrink)
        obj_state: str | None = None
        if intr == "yes" and arm is not False:
            try:
                from src.db.desk_floors import object_state_strict

                with conn.transaction():
                    o = object_state_strict(conn, c, role.get("line_key"), t)
                obj_state = str(o.get("state")) if o else None
            except Exception as e:  # noqa: BLE001 · 对象状态读不到 ⇒ 判不了(不当否)
                errs.setdefault("object_state", f"{c} {type(e).__name__}: {e!s:.60}")
        tr_cell, tr_info = judge_trend_pullback(
            tk, mas, above_rising_ma20=arm, object_state=obj_state, band_pct=band, shrink=shrink
        )
        if tr_cell == "yes":
            buy.append(
                _hit(
                    c,
                    EV_TREND,
                    f"{tr_info.get('ma')}@{tr_info.get('pullback_hm')}",
                    f"⑩ 趋势回踩:{tr_info.get('why')} · 错了在哪认 = 收盘跌破回踩那条线",
                    tr_info,
                )
            )
        cs_cell, cs_info = "n/a", {"why": "不是逆向候选"}
        if c in contra_pool:
            cs_cell, cs_info = judge_contra_stop_fall(tk, _f(cx.get("prev_low")))
            if cs_cell == "yes":
                buy.append(_hit(c, EV_CONTRA, "on", f"逆向候选止跌:{cs_info['why']}", cs_info))
        lead_ok = None
        lk = role.get("line_key")
        lc = next(
            (x for x in leaders if x != c and (roles.get(x) or {}).get("line_key") == lk and lk),
            None,
        )
        if lc is not None and lc in ser:
            lead_ok = leader_unbroken(ser[lc])
        cu_cell, cu_why = catch_up_confirm(
            leader_ok=lead_ok,
            in_low_group=None,  # 5 日涨幅在对象内后 50%:跨日读数(路 A `rs5_obj` / `ret5_pct`)并入后接
            leads_low_group=None,  # 低位组领涨:成员表 `rel_obj_now_pct`(路 A)并入后接
            sealed=last.sealed,
        )
        bo_hit = any(h.event_type == te.EV_BREAKOUT for h in found)
        cells[c] = {
            "absorb": a_cell,
            "trend_pullback": tr_cell,
            "contra_stop_fall": cs_cell,
            "breakout": "yes" if bo_hit else ("unknown" if len(bars) < BREAKOUT_MIN_BARS else "no"),
            "weak_to_strong": "yes"
            if any(h.event_type == te.EV_SPRING and h.state.startswith("reclaim") for h in found)
            else "no",
            "catch_up": cu_cell,
            "why": {
                "absorb": a_info.get("why"),
                "trend_pullback": tr_info.get("why"),
                "contra_stop_fall": cs_info.get("why"),
                "catch_up": cu_why,
            },
        }
        hits += buy
    # 去重(状态变化照推 · 离开过且距上次 ≥15 分钟再成立可再叫 · 今天否过的同一类不再叫)
    emitted = {
        (str(r["code"]), str(r["et"])): str(r["st"])
        for r in _rows(conn, _SQL_EMITTED_BUY, {"d": d, "ets": list(BUY_ENGINE_TYPES)})
    }
    rearm: dict[str, dict[str, Any]] = {}
    vetoed: dict[str, frozenset[str] | None] = {}
    last_at: dict[tuple[str, str], datetime] = {}
    try:
        with conn.transaction():
            for r in _rows(conn, _SQL_LAST_REARM, {"d": d}):
                rearm = {
                    str(k): dict(v) for k, v in (r.get("x") or {}).items() if isinstance(v, dict)
                }
            vetoed = te.vetoed_kinds(_rows(conn, te._SQL_VETOED_BUYS, {"d": d}))
            for r in _rows(conn, _SQL_LAST_WAKE_AT, {"d": d, "ets": list(BUY_ENGINE_TYPES)}):
                try:
                    last_at[(str(r["code"]), str(r["ev"]))] = _bj(
                        datetime.fromisoformat(str(r["at"]))
                    )
                except (TypeError, ValueError):
                    continue
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 按今天推过的起算(不重复推第一次)
        errs["rearm"] = f"{type(e).__name__}: {e!s:.80}"
    maybe = te.rearm_dedupe(
        hits, emitted, copy.deepcopy(rearm), judged=judged, now_hm=hm, vetoed=vetoed
    )
    te.judge_candidates(
        sorted(
            {
                h.code
                for h in maybe
                if h.code in pool
                and te.wake_name(h.event_type, h.state, roles[h.code]) in te.BUY_FORM_WAKES
                and te.scope_fit(h, roles[h.code])[0]
            }
        ),
        roles,
        floors_fn=lambda c: te.floors_of(conn, c, d, quotes),
        buyable_fn=lambda c: te.buyable_of(
            conn, c, roles[c], _quote_of(quotes.get(c)), sc["members"].get(c), t
        ),
        errs=errs,
    )
    # 🔴 评审 events S1(12-04 主会话裁定):逆向止跌 `contra_stop_fall` 升必答之前也过 B-3 两桶(走不掉类硬旗 · 封死 ⇒ 不合格进
    #   定时一页写哪面旗;今天装不下 ⇒ 照推标「值得买 · 今天装不下」)—— 修前它不在 `BUY_FORM_WAKES`,ST / 立案票照升必答
    te.judge_candidates(
        sorted(
            {
                h.code
                for h in maybe
                if h.event_type == EV_CONTRA and "unqualified" not in roles[h.code]
            }
        ),
        roles,
        floors_fn=lambda c: te.floors_of(conn, c, d, quotes),
        buyable_fn=lambda c: te.buyable_of(
            conn, c, roles[c], _quote_of(quotes.get(c)), sc["members"].get(c), t
        ),
        errs=errs,
    )
    fresh = te.rearm_dedupe(
        hits,
        emitted,
        rearm,
        judged=judged,
        now_hm=hm,
        vetoed=vetoed,
        blocked=lambda h: te.gap_blocked(h, roles[h.code], last_at, t),
    )
    names = {str(c): (uni.get(c) or {}).get("name") for c in codes}
    ids: list[int] = []
    contra_answered: set[str] = set()
    if any(h.event_type == EV_CONTRA for h in fresh):
        try:
            with conn.transaction():
                contra_answered = {
                    str(r["code"]) for r in _rows(conn, _SQL_CONTRA_MUST_TODAY, {"d": d})
                }
        except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 当没答过(照升必答 · 不静默降级)
            errs["contra_answered"] = (
                f"今天逆向止跌必答过的票读不到 · {type(e).__name__}: {e!s:.80}"
            )
    for h in fresh:
        role = roles[h.code]
        wk = te.wake_block(h, role, names.get(h.code))
        if wk.get("event") == "contra_stop_fall":
            wk.update(contra_wake_fields(role, contra_on, answered_today=h.code in contra_answered))
            if wk.get("must_answer"):
                contra_answered.add(h.code)  # 同一拍同票两条也只第一条必答
        label = EVENT_CN.get(h.event_type) or te.EVENT_CN.get(h.event_type, h.event_type)
        row = _rows(
            conn,
            _SQL_INSERT,
            {
                "d": d,
                "w": injected_clock(
                    t
                ),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
                "category": "anomaly",
                "scope": "individual",
                "codes": Jsonb([h.code]),
                "data": _jsonb(
                    {"source": "mcp_real", "at": t.isoformat(timespec="seconds"), **h.readings}
                ),
                "analysis": _jsonb(
                    {
                        "event_type": h.event_type,
                        "label": label,
                        "state": h.state,
                        "dedupe_state": te.dedupe_state(h),
                        "name": names.get(h.code),
                        "summary": h.summary,
                        "conditions": h.conditions,
                        "role": {
                            k: role.get(k)
                            for k in (
                                "holding",
                                "is_leader",
                                "in_line",
                                "line_key",
                                "line_name",
                                "member_role",
                            )
                        },
                        "line_key": role.get("line_key"),
                        "codes": [h.code],
                        "prev_state": emitted.get((h.code, h.event_type)),
                        "wake": wk,
                        "form_circle": (circle.get(h.code) or {}).get("reasons"),
                        "semantics": "机械条件已满足的提示 · 只带读数 · 不是指令 · 买不买归执行官(分钟报价算 · B-12)",
                    }
                ),
                "meta": _jsonb(
                    _meta(f"{label} · {h.state} · 0-LLM 判据纯函数 · 分钟报价", len(codes))
                ),
            },
        )
        ids.append(int(row[0]["id"]))
    ms = round((perf_counter() - t0) * 1000.0, 1)
    _rows_exec(
        conn,
        _SQL_UPDATE_SUMMARY,
        {
            "id": int(summary_id),
            "x": _jsonb(
                {
                    "forms": cells,
                    "forms_rearm": rearm,
                    "forms_events": ids,
                    "forms_ms": ms,
                    "forms_errors": errs,
                    "forms_notes": [*notes, *(sc.get("notes") or [])][:20],
                    "forms_thresholds": {"shrink": shrink, "band_pct": band, "rvol_min": rvol_min},
                }
            ),
        },
    )
    # 🔴 12-03 B-14(M090):形态格判不了占比 > `tactic_events.FORMS_DEGRADED_SHARE` ⇒ 分钟盯盘这一拍回执 degraded=true 并写比例 ——
    #    判过的票数各格;报价缺 / 新进圈拍数不够(判不了)按各格判不了计;竞价拍 · 停牌 · 封死 · 跌停(本就不判)不计
    f_share, f_u, f_n = te.forms_unknown_share(forms_degraded_cells(cells), MINUTE_FORM_KEYS)
    f_deg = te.note_forms_degraded(f_share, f_u, f_n, "minute_watch.forms")
    return {
        "circle": len(codes),
        "judged": len(judged),
        "candidates": len(hits),
        "events": len(ids),
        "event_ids": ids,
        "ms": ms,
        "forms_unknown_share": f_share,
        "forms_degraded": f_deg,
        "errors": errs,
    }


def _rows_exec(conn: Any, sql: str, params: Mapping[str, Any]) -> None:
    with conn.cursor() as cur:
        cur.execute(sql, dict(params))


# ══ 滚动口径的取样(`rolling_thresholds` 登 `form.absorb_shrink_ratio` · 夜里按当天分钟盯盘快照取)══════════


def sample_absorb_ratio(conn: Any, d: date) -> dict[str, list[float]]:
    """缩量比的取样(当天分钟盯盘里每只票「第一次回踩」那一段的 回踩增量 ÷ 上冲增量 · 一只票一个样本 · 读不到 ⇒ 无样本).

    判据与 `judge_absorb_first` 同一把尺(缩量比取 +∞ ⇒ 只要有第一次回踩且站回就出一个比值)。"""
    from src.fetch import tactic_events as te

    codes = [
        str(r["k"])
        for r in _rows(
            conn,
            f"SELECT DISTINCT jsonb_object_keys(data_layer->'per_code') AS k FROM intraday_analysis "
            f"WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary'",
            {"d": d},
        )
    ]
    if not codes:
        return {"": []}
    out: list[float] = []
    by: dict[str, list[Tick]] = {}
    hi = int((_rows(conn, _SQL_SERIES_BOUNDS, {"d": d}) or [{}])[0].get("hi") or 0)
    for r in _rows(conn, _SQL_SERIES, {"d": d, "codes": codes, "after": 0, "upto": hi}):
        by.setdefault(str(r["code"]), []).append(tick_of(r["at"], r.get("s")))
    for tk in by.values():
        cell, info = judge_absorb_first(tk, band_pct=te.SUPPORT_BAND_PCT, shrink=float("inf"))
        if info.get("ratio") is not None:
            out.append(round(float(info["ratio"]), 4))
    return {"": out}


__all__ = [
    "ABSORB_ENTRY_LATEST",
    "ABSORB_RUNUP_MIN_TICKS",
    "ABSORB_SHRINK_KEY",
    "ABSORB_SHRINK_RATIO",
    "BREAKOUT_MIN_BARS",
    "BUY_ENGINE_TYPES",
    "EVENT_CN",
    "EV_ABSORB_FIRST",
    "EV_CONTRA",
    "EV_TREND",
    "FORM_MIN_TICKS",
    "MINUTE_BUY_WAKES",
    "NEW_EVENT_TYPES",
    "Tick",
    "bars_from_series",
    "catch_up_confirm",
    "gate",
    "judge_absorb_first",
    "contra_wake_fields",
    "judge_contra_stop_fall",
    "judge_trend_pullback",
    "leader_unbroken",
    "mas_of",
    "RESEAL_TICK_FRESH_MIN",
    "reseal_window_now",
    "reset_caches",
    "run_minute_forms",
    "sample_absorb_ratio",
    "seconds_reseal",
    "series_for",
    "tick_of",
    "trend_pullback_intraday",
    "tri_and",
]
