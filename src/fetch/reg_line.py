"""控线证据单(派工单 E1 · DEC-341 · 规则 `book.event` · 读法 `playbook-21-line-control.md` · 只交读数与名单)

## 它回答什么(市场逻辑一句话)

「这只票是不是被人量着收在监管线下面、空间哪天腾出来、腾出多少」—— 机器算每条严重异常波动线的当前值、今天 / 明天的上限价、
未来 5 个交易日的窗口日历与五条指纹;判不判「主动控」是执行官的事(三选一),本模块**不设闸、不叫醒**,只交名单(`wake_candidates`)。

## 口径(写死的计算方法 · A 类)

- 偏离值 = 个股涨跌幅 − 对应分类指数涨跌幅(深市主板 → 深证 A 指 399107 · 创业板 → 创业板综 399102 · 深交所《交易规则》原文)。
  沪市主板 / 科创板对应哪只指数这次没查到交易所原文 ⇒ 暂用上证指数 000001 / 科创50 000688,**整板标「近似」**。
- 累计 = **区间口径**:区间涨幅 − 指数区间涨幅(复权收盘之比),任意不超过 k 个交易日的回看窗取最大(不是逐日相加)。
- 上限价 = 收盘达到它就触发这条线的那个价(界价 · min over 回看窗 · 印到分 = 四舍五入);最高不触发的收盘价另印 `max_close_ok`
  (严格低于界价的最大一分 · 九阳 11-13:上限价 26.76 · 最高不触发 26.75 · 收盘 26.75);明天的上限价按指数走平算。
- 次数线 = 近 10 个交易日交易所发过的同向(正向)普通异动次数(`exchange_alert_daily.kind='shock'` · 方向按当天三日偏离值的正负认)。
- 涨停日:上限价 ≥ 涨停价 ⇒ 这一天是涨停板挡的,单独标、不算贴线。

## 口径标记

`aligned` 已对准 = 拿交易所公布过的数逐条复算误差 ≤ 0.1 个百分点(深市主板:九阳股份 11-16 ~ 11-17 两日 21.13% · 11-13 三十日 199.94%);
`approx` 近似 = 没对准(**不作买入依据 · 不进 `wake_candidates`**)。各板的标记写死在 `BOARDS`,依据见回执 §1 对准表。

## 不能判什么

贴线说明「收盘价靠近线」,不说明有人在控;指纹是证据,不是结论。群体历史(`backdrop`)只作背景(DEC-316)。
"""

from __future__ import annotations

import datetime as _dt
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


@dataclass(frozen=True)
class Board:
    key: str
    name: str
    index_code: str
    alignment: str  # aligned / approx
    dev3: float  # 普通异动(3 日累计 · %)
    dev3_st: float  # ST 票的普通异动
    cnt10: int  # 10 日内同向普通异动次数线
    note: str


#: 🔴 12-03 B-14(M148 ①):主板风险警示股(ST / *ST)的普通异动 = 连续三个交易日偏离值累计 20%(主板 ST 涨跌幅 5% → 10% 之后与
#:   主板一致)· 判据五件:① 定义 = 主板 ST 票三日累计偏离值的普通异动线(%)② 口径 = 同 `DEV_LINES` 区间口径 ③ 初值来源 = 交易所
#:   实际公告(生产 `exchange_alert_daily` 只读现查 @12-03:主板 ST「连续三个交易日内涨跌幅偏离值累计达 12%」476 条 · 最后一条
#:   2026-07-03;「… 累计达 20%」86 条 · 第一条 2026-07-07 · 至 12-02;沪深两市都有)④ 修正触发 = 交易所再改规则 / 公告原因句里
#:   的数与它不同 ⑤ A 类(交易所规则 · 不滚动)。修前写 12.0 ⇒ 开盘控线名单 7 只里 5 ~ 6 只是 ST(M148)
ST_DEV3_MAIN_PCT = 20.0

#: 各板口径(严重异常波动:10 日累计 +100% · 30 日累计 +200% 各板同)
BOARDS: dict[str, Board] = {
    "sz_main": Board(
        "sz_main",
        "深市主板",
        "399107",
        "aligned",
        20.0,
        ST_DEV3_MAIN_PCT,
        4,
        "深证 A 指 · 交易所原文 + 九阳两条公布值复算已对准",
    ),
    "gem": Board(
        "gem",
        "创业板",
        "399102",
        "approx",
        30.0,
        30.0,
        3,
        "创业板综 · 交易所原文;公布值复算见回执 S2(没对上公布值之前一律近似)",
    ),
    "sh_main": Board(
        "sh_main",
        "沪市主板",
        "000001",
        "approx",
        20.0,
        ST_DEV3_MAIN_PCT,
        4,
        "上证指数(待核:沪市对应分类指数没查到原文)",
    ),
    "star": Board(
        "star",
        "科创板",
        "000688",
        "approx",
        30.0,
        30.0,
        3,
        "科创50(待核:科创板对应分类指数没查到原文)",
    ),
}
#: 三条累计线(键, 回看交易日, 线 %)
DEV_LINES: tuple[tuple[str, int, float | None], ...] = (
    ("dev3", 3, None),
    ("dev10", 10, 100.0),
    ("dev30", 30, 200.0),
)
#: 出单范围:近 10 个交易日任一条线「当前值 ÷ 线」到过它(次数线 = 差 1 次)
NEAR_RATIO = 0.85
NEAR_LOOKBACK_TD = 10
#: 指纹 ① 贴线:收盘 ÷ 当天上限价 落在 [STICK_LO, STICK_HI)
STICK_LO = 0.95
STICK_HI = 1.0
#: 指纹 ③:当天腾出的空间(今天上限价 − 昨天上限价)÷ 昨收 ≥ 它(百分点)才算「腾空间的那一天」
RELEASE_MIN_PP = 3.0
#: 指纹 ⑤ 回看
MANAGED_LOOKBACK_TD = 40
#: 名单:尾盘此刻价在今天上限价的 [WAKE_TAIL_LO, WAKE_TAIL_HI] 内
WAKE_TAIL_LO = 0.97
WAKE_TAIL_HI = 1.01
#: 名单:开盘 —— 今天腾出的空间(按指数走平 · 相对昨收)≥ 它(百分点)且此前贴线 ≥ STICK_MIN_DAYS 天(或判过主动控)·
#:   🔴 12-03 B-14(M148 ②):「腾出的空间」= (今天的上限价 − 昨天的上限价)÷ 昨收(与指纹 ③ `RELEASE_MIN_PP` 同一个算法 ·
#:   `released_pp`);修前比的是「今天上限价离昨收还有多远」(剩余空间 `room_pct`)⇒ 贴线票几乎天天过线(三天每天 7 只全进名单 ·
#:   按定义只有 1 / 2 / 1 只)
RELEASE_WAKE_MIN_PP = 5.0
STICK_MIN_DAYS = 3
#: 窗口日历往后看几天
CALENDAR_TD = 5
#: 读日线的回看(交易日 · 30 日窗 + 近 40 日指纹 + 余量)
FETCH_TD = 80
#: 历史回看起点(规则生效日)
BACKDROP_FROM = date(2023, 4, 10)


def board_of(code: str) -> str | None:
    c = str(code or "")
    if len(c) != 6 or not c.isdigit():
        return None
    if c.startswith(("000", "001", "002", "003")):
        return "sz_main"
    if c.startswith(("300", "301")):
        return "gem"
    if c.startswith(("600", "601", "603", "605")):
        return "sh_main"
    if c.startswith("688"):
        return "star"
    return None  # 北交所 · B 股 · 其他:不适用


# ── 纯函数:一条线 ──────────────────────────────────────────────────


def max_close_ok(bound: float | None) -> float | None:
    """严格低于界价的最大一分(达到即触发 ⇒ 最高不触发的收盘价 · 纯函数)."""
    if bound is None:
        return None
    return round(math.ceil(bound * 100 - 1e-6) / 100 - 0.01, 2)


def cent(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def dev_value(adj: Sequence[float], idx: Sequence[float], t: int, k: int) -> float | None:
    """第 t 天(下标)的 k 日累计偏离值 %(区间口径 · 任意不超过 k 日的回看窗取最大 · 纯函数)."""
    best: float | None = None
    for j in range(1, k + 1):
        s = t - j
        if s < 0 or not adj[s] or not idx[s] or not adj[t] or not idx[t]:
            continue
        v = ((adj[t] / adj[s] - 1) - (idx[t] / idx[s] - 1)) * 100
        best = v if best is None or v > best else best
    return None if best is None else round(best, 4)


def cap_price(
    adj: Sequence[float],
    idx: Sequence[float],
    t: int,
    k: int,
    line: float,
    *,
    adj_t: float,
    idx_t: float,
) -> float | None:
    """第 t 天 k 日线的界价(收盘达到它就触发 · 复权价比回原价 · 不取整 · 纯函数)."""
    bound: float | None = None
    for j in range(1, k + 1):
        s = t - j
        if s < 0 or not adj[s] or not idx[s]:
            continue
        b = adj[s] * (line / 100 + idx_t / idx[s]) / adj_t
        bound = b if bound is None or b < bound else bound
    return bound


def line_series(
    closes: Sequence[float | None],
    adjs: Sequence[float | None],
    idx: Sequence[float | None],
    k: int,
    line: float,
) -> list[dict[str, Any]]:
    """一只票一条线逐日(纯函数 · 截到最后一天为止):当前值 · 线 · 比 · 上限价."""
    adj = [(c or 0) * (a or 1) if c else 0.0 for c, a in zip(closes, adjs, strict=True)]
    ix = [v or 0.0 for v in idx]
    out = []
    for t in range(len(closes)):
        cur = dev_value(adj, ix, t, k)
        cap = (
            cap_price(adj, ix, t, k, line, adj_t=adjs[t] or 1.0, idx_t=ix[t])
            if ix[t] and closes[t]
            else None
        )
        out.append(
            {"cur": cur, "ratio": round(cur / line, 4) if cur is not None else None, "cap": cap}
        )
    return out


def cap_tomorrow_flat(
    closes: Sequence[float],
    adjs: Sequence[float],
    idx: Sequence[float],
    k: int,
    line: float,
    m: int = 1,
) -> float | None:
    """第 m 个交易日之后(指数走平 · 价走平在今天收盘)的上限价(纯函数 · 回看窗里未来那几天的基准 = 今天)."""
    t = len(closes) - 1
    adj_t = adjs[t] or 1.0
    a = [(c or 0) * (x or 1) for c, x in zip(closes, adjs, strict=True)] + [closes[t] * adj_t] * m
    ix = list(idx) + [idx[t]] * m
    return cap_price(a, ix, t + m, k, line, adj_t=adj_t, idx_t=idx[t])


def calendar(
    dates: Sequence[date],
    closes: Sequence[float],
    adjs: Sequence[float],
    idx: Sequence[float],
    k: int,
    line: float,
    future: Sequence[date],
) -> list[dict[str, Any]]:
    """未来 CALENDAR_TD 个交易日的窗口日历(纯函数):哪天滚出哪一根 · 那一根涨了多少 · 腾出的空间(相对今天收盘 · 指数与价都走平)."""
    t = len(closes) - 1
    out = []
    for m in range(1, min(CALENDAR_TD, len(future)) + 1):
        drop = t + m - k  # 这一天的窗口里不再有这一根(它的涨幅滚出去)
        cap = cap_tomorrow_flat(closes, adjs, idx, k, line, m)
        rr = None
        if 0 < drop <= t and closes[drop - 1] and closes[drop]:
            rr = round(
                (
                    (closes[drop] * (adjs[drop] or 1)) / (closes[drop - 1] * (adjs[drop - 1] or 1))
                    - 1
                )
                * 100,
                2,
            )
        out.append(
            {
                "day": future[m - 1].isoformat(),
                "rolls_out": dates[drop].isoformat() if 0 <= drop <= t else None,
                "rolls_out_ret": rr,
                "cap": cent(cap),
                "room_pct": round((cap / closes[t] - 1) * 100, 2) if cap and closes[t] else None,
            }
        )
    return out


# ── 纯函数:五条指纹 ────────────────────────────────────────────────


def fingerprints(
    dates: Sequence[date],
    closes: Sequence[float],
    highs: Sequence[float | None],
    idx: Sequence[float],
    caps: Sequence[float | None],
    up_limits: Sequence[float | None],
    ratios_by_line: Mapping[str, Sequence[float | None]],
    cnt_by_day: Sequence[int | None],
    cnt_line: int,
) -> dict[str, Any]:
    """最近 NEAR_LOOKBACK_TD 天(绑定那条线的上限价)的五条指纹(纯函数 · 被涨停板挡住的天单独标、不算贴线)."""
    n = len(closes)
    win = range(max(1, n - NEAR_LOOKBACK_TD), n)
    blocked, stick = [], []
    for t in win:
        cap, ul = caps[t], up_limits[t]
        if cap is None or not closes[t]:
            continue
        if ul is not None and cap >= ul:
            blocked.append(dates[t].isoformat())
            continue
        r = closes[t] / cap
        if STICK_LO <= r < STICK_HI:
            stick.append((t, round(r, 4)))
    yield_days = []
    for t, _r in stick:
        ir = (idx[t] / idx[t - 1] - 1) * 100 if idx[t - 1] else None
        sr = (closes[t] / closes[t - 1] - 1) * 100 if closes[t - 1] else None
        if ir is not None and ir < 0:
            yield_days.append(
                {
                    "day": dates[t].isoformat(),
                    "index_pct": round(ir, 2),
                    "stock_pct": round(sr, 2) if sr is not None else None,
                }
            )
    release = []
    for t in win:
        c0, c1 = caps[t - 1], caps[t]
        if c0 is None or c1 is None or not closes[t - 1]:
            continue
        rel = (c1 - c0) / closes[t - 1] * 100
        if rel >= RELEASE_MIN_PP:
            room = (c1 / closes[t - 1] - 1) * 100
            ret = (closes[t] / closes[t - 1] - 1) * 100
            release.append(
                {
                    "day": dates[t].isoformat(),
                    "released_pp": round(rel, 2),
                    "room_pct": round(room, 2),
                    "ret_pct": round(ret, 2),
                    "used": round(ret / room, 4) if room > 0 else None,
                }
            )
    touch = []
    for t in win:
        cap_t, hi_t = caps[t], highs[t]
        if cap_t is not None and hi_t is not None and hi_t >= cap_t and closes[t] < cap_t:
            touch.append(dates[t].isoformat())
    m_win = range(max(0, n - MANAGED_LOOKBACK_TD), n)
    managed = []
    for key, rs in ratios_by_line.items():
        vals = [v for v in (rs[t] for t in m_win) if v is not None]
        if vals and max(vals) >= NEAR_RATIO and max(vals) < 1.0:
            managed.append(key)
    cnt_vals = [v for v in (cnt_by_day[t] for t in m_win) if v is not None]
    stuck = sum(1 for v in cnt_vals if v == cnt_line - 1)
    if cnt_vals and max(cnt_vals) >= cnt_line - 1 and max(cnt_vals) < cnt_line:
        managed.append("cnt10")
    sticks = [r for _t, r in stick]
    return {
        "stick": {
            "days": len(stick),
            "dates": [dates[t].isoformat() for t, _ in stick],
            "ratios": sticks,
            "range": round(max(sticks) - min(sticks), 4) if sticks else None,
        },
        "yield_on_index_down": {"days": len(yield_days), "rows": yield_days},
        "release_use": release,
        "touch_reject": {
            "days": len(touch),
            "dates": touch,
            "tail_15m": "缺分钟线(intraday_bars_daily 只存部分票 · 尾盘 15 分钟位置判不了)",
        },
        "lines_managed": {"n": len(managed), "lines": managed, "cnt10_stuck_days": stuck},
        "blocked_by_limit": blocked,
    }


# ── 读库 ────────────────────────────────────────────────────────────


def _f(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def trading_days(conn: Any, d: date, n: int) -> list[date]:
    rows = conn.execute(
        "SELECT trade_date FROM trade_calendar WHERE trade_date <= %s AND is_trading_day ORDER BY trade_date DESC LIMIT %s",
        (d, n),
    ).fetchall()
    return sorted(r["trade_date"] for r in rows)


def future_days(conn: Any, d: date, n: int) -> list[date]:
    rows = conn.execute(
        "SELECT trade_date FROM trade_calendar WHERE trade_date > %s AND is_trading_day ORDER BY trade_date LIMIT %s",
        (d, n),
    ).fetchall()
    return [r["trade_date"] for r in rows]


def load_world(conn: Any, d: date, codes: Sequence[str] | None = None) -> dict[str, Any]:
    days = trading_days(conn, d, FETCH_TD)
    if not days or days[-1] != d:
        raise ValueError(f"{d} 不是交易日(或交易日历缺)")
    lo = days[0]
    idx_codes = sorted({b.index_code for b in BOARDS.values()})
    irows = conn.execute(
        "SELECT code, trade_date AS d, close FROM benchmark_quotes WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s",
        (idx_codes, lo, d),
    ).fetchall()
    index: dict[str, dict[date, float]] = {}
    for r in irows:
        if _f(r["close"]):
            index.setdefault(str(r["code"]), {})[r["d"]] = float(r["close"])
    params: dict[str, Any] = {"lo": lo, "d": d}
    flt = ""
    if codes is not None:
        flt = " AND q.code = ANY(%(codes)s)"
        params["codes"] = list(codes)
    qrows = conn.execute(
        "SELECT q.code, q.trade_date AS d, q.close, q.high, q.adj_factor, q.turnover_rate, s.up_limit "
        "FROM daily_quotes q LEFT JOIN stk_limit_daily s ON s.code = q.code AND s.trade_date = q.trade_date "
        "WHERE q.trade_date BETWEEN %(lo)s AND %(d)s AND q.close IS NOT NULL" + flt,
        params,
    ).fetchall()
    quotes: dict[str, dict[date, dict[str, Any]]] = {}
    for r in qrows:
        quotes.setdefault(str(r["code"]), {})[r["d"]] = r
    arows = conn.execute(
        "SELECT code, trade_date AS d FROM exchange_alert_daily WHERE kind = 'shock' AND trade_date BETWEEN %s AND %s",
        (lo, d),
    ).fetchall()
    alerts: dict[str, set[date]] = {}
    for r in arows:
        alerts.setdefault(str(r["code"]), set()).add(r["d"])
    names = {
        str(r["code"]): str(r["name"])
        for r in conn.execute(
            "SELECT code, name FROM stocks WHERE code = ANY(%s)", (list(quotes),)
        ).fetchall()
    }
    return {
        "days": days,
        "index": index,
        "quotes": quotes,
        "alerts": alerts,
        "names": names,
        "future": future_days(conn, d, CALENDAR_TD),
    }


# rule:book.event
def evaluate_stock(
    code: str,
    world: Mapping[str, Any],
    *,
    price_now: float | None = None,
    edition: str = "close",
    force: bool = False,
) -> dict[str, Any] | None:
    """一只票在 world 的最后一天的证据单(纯函数 · 读 world 不读库)· 不在出单范围 ⇒ None.

    `edition='tail'`:最后一天的收盘换成此刻价 `price_now`,指数按前一日收盘走平(库里分类指数没有盘中值 · 写进 basis)。
    """
    bk = board_of(code)
    if bk is None:
        return None
    board = BOARDS[bk]
    days: list[date] = world["days"]
    q = world["quotes"].get(code) or {}
    ix = world["index"].get(board.index_code) or {}
    dates = [x for x in days if x in q]
    if len(dates) < 4:
        return None
    closes = [float(q[x]["close"]) for x in dates]
    highs = [_f(q[x]["high"]) for x in dates]
    adjs = [(_f(q[x]["adj_factor"]) or 1.0) for x in dates]
    ups = [_f(q[x]["up_limit"]) for x in dates]
    idx = [ix.get(x) for x in dates]
    if edition == "tail":
        if price_now is None or len(idx) < 2:
            return None
        closes[-1] = float(price_now)
        idx[-1] = idx[-2]
    if not idx[-1]:
        return {
            "code": code,
            "board": bk,
            "missing": f"分类指数 {board.index_code} 没有 {dates[-1]} 的行 ⇒ 判不了",
        }
    name = world["names"].get(code, "")
    is_st = "ST" in name.upper()
    lines: dict[str, Any] = {}
    ratios_by_line: dict[str, list[float | None]] = {}
    caps_by_line: dict[str, list[float | None]] = {}
    for key, k, line in DEV_LINES:
        lv = line if line is not None else (board.dev3_st if is_st else board.dev3)
        ser = line_series(closes, adjs, idx, k, lv)  # type: ignore[arg-type]
        ratios_by_line[key] = [s["ratio"] for s in ser]
        caps_by_line[key] = [s["cap"] for s in ser]
        last = ser[-1]
        full = all(v is not None for v in idx[-(k + 1) :]) and len(dates) > k
        lines[key] = {
            "key": key,
            "line": lv,
            "cur": last["cur"],
            "ratio": last["ratio"],
            "cap_today": cent(last["cap"]),
            "max_close_ok": max_close_ok(last["cap"]),
            "cap_tomorrow": cent(cap_tomorrow_flat(closes, adjs, idx, k, lv)) if full else None,  # type: ignore[arg-type]
            "limit_up": ups[-1],
            "blocked_by_limit": bool(
                last["cap"] is not None and ups[-1] is not None and last["cap"] >= ups[-1]
            ),
            "calendar": calendar(dates, closes, adjs, idx, k, lv, world["future"]) if full else [],  # type: ignore[arg-type]
            "window_complete": full,
        }
    alerts = world["alerts"].get(code, set())
    adjp = [c * a for c, a in zip(closes, adjs, strict=True)]
    ixv = [v or 0.0 for v in idx]
    cnt_by_day: list[int | None] = []
    for t in range(len(dates)):
        win = dates[max(0, t - 9) : t + 1]
        n = 0
        for x in win:
            if x in alerts:
                ti = dates.index(x)
                dv = dev_value(adjp, ixv, ti, 3)
                n += 1 if dv is None or dv > 0 else 0
        cnt_by_day.append(n)
    lines["cnt10"] = {
        "key": "cnt10",
        "line": board.cnt10,
        "cur": cnt_by_day[-1],
        "ratio": round(cnt_by_day[-1] / board.cnt10, 4) if cnt_by_day[-1] is not None else None,
    }
    near_hist = any(
        (r is not None and r >= NEAR_RATIO)
        for rs in ratios_by_line.values()
        for r in rs[-NEAR_LOOKBACK_TD:]
    ) or any((v or 0) >= board.cnt10 - 1 for v in cnt_by_day[-NEAR_LOOKBACK_TD:])
    if not near_hist and not force:
        return None
    near_now = [
        k for k, rs in ratios_by_line.items() if rs[-1] is not None and rs[-1] >= NEAR_RATIO
    ]
    if (cnt_by_day[-1] or 0) >= board.cnt10 - 1:
        near_now.append("cnt10")

    def _closest_uncrossed(k: str) -> float:
        rs = [r for r in ratios_by_line[k][-NEAR_LOOKBACK_TD:] if r is not None]
        under = [r for r in rs if r < 1.0]
        return max(under) if under else (max(rs) - 10.0 if rs else -99.0)

    # 绑定线 = 近 10 天里离线最近而没越过的那条(越过的线已经出了异动,不是「被管着」的那条)
    bind = max((k for k, _kk, _l in DEV_LINES), key=_closest_uncrossed)
    fp = fingerprints(
        dates,
        closes,
        highs,
        [v or 0.0 for v in idx],
        caps_by_line[bind],
        ups,
        ratios_by_line,
        cnt_by_day,
        board.cnt10,
    )
    fp["bind_line"] = bind
    ratio_vals = [v["ratio"] for v in lines.values() if v.get("ratio") is not None]
    return {
        "code": code,
        "name": name,
        "board": bk,
        "index_code": board.index_code,
        "alignment": board.alignment,
        "max_ratio": max(ratio_vals) if ratio_vals else None,
        "near_lines": near_now,
        "lines": lines,
        "fingerprints": fp,
        "price": closes[-1],
        "basis": "收盘价 · 指数收盘"
        if edition == "close"
        else "14:35 此刻价 · 分类指数按昨收走平(库里没有盘中值)",
    }


def who_inside(conn: Any, code: str, stick_dates: Sequence[date], d: date) -> dict[str, Any]:
    """谁在里面:贴线那几天的换手率 · 龙虎榜席位是否同一批 · 筹码集中度(取不到写缺什么 · 不当否定)."""
    out: dict[str, Any] = {}
    if not stick_dates:
        return {"note": "没有贴线的天 · 不读"}
    tr = conn.execute(
        "SELECT trade_date AS d, turnover_rate FROM daily_quotes WHERE code = %s AND trade_date = ANY(%s)",
        (code, list(stick_dates)),
    ).fetchall()
    vals = {r["d"].isoformat(): _f(r["turnover_rate"]) for r in tr}
    out["turnover"] = (
        vals
        if any(v is not None for v in vals.values())
        else "缺(daily_quotes.turnover_rate 这几天为空)"
    )
    seats = conn.execute(
        "SELECT trade_date AS d, exalter FROM lhb_inst WHERE code = %s AND trade_date = ANY(%s) AND side = 'buy'",
        (code, list(stick_dates)),
    ).fetchall()
    by: dict[str, set[str]] = {}
    for r in seats:
        by.setdefault(r["d"].isoformat(), set()).add(str(r["exalter"]))
    if len(by) >= 2:
        sets = list(by.values())
        common = set.intersection(*sets)
        out["lhb_same_seats"] = {
            "days": len(by),
            "common": sorted(common),
            "same_batch": bool(common),
        }
    else:
        out["lhb_same_seats"] = f"贴线那几天上榜 {len(by)} 天(不够两天比 · 不当否定)"
    ch = conn.execute(
        "SELECT trade_date AS d, cost_5pct, cost_95pct FROM chip_cost_tushare_daily WHERE code = %s AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT 1",
        (code, d),
    ).fetchone()
    if ch and _f(ch["cost_5pct"]) and _f(ch["cost_95pct"]):
        lo, hi = float(ch["cost_5pct"]), float(ch["cost_95pct"])
        out["chip_concentration"] = {
            "as_of": ch["d"].isoformat(),
            "band_pct": round((hi - lo) / (hi + lo) * 100, 2),
            "note": "(95% 成本 − 5% 成本)÷(两者之和)· 越小越集中",
        }
    else:
        out["chip_concentration"] = "缺(chip_cost_tushare_daily 没有这只票)"
    return out


_SQL_UPSERT = """
INSERT INTO reg_line_evidence (trade_date, code, edition, name, board, index_code, alignment, max_ratio, near_lines,
    lines, fingerprints, who, price, as_of, built_at)
VALUES (%(trade_date)s, %(code)s, %(edition)s, %(name)s, %(board)s, %(index_code)s, %(alignment)s, %(max_ratio)s,
    %(near_lines)s, %(lines)s::jsonb, %(fingerprints)s::jsonb, %(who)s::jsonb, %(price)s, %(as_of)s, now())
ON CONFLICT (trade_date, code, edition) DO UPDATE SET name = EXCLUDED.name, board = EXCLUDED.board,
    index_code = EXCLUDED.index_code, alignment = EXCLUDED.alignment, max_ratio = EXCLUDED.max_ratio,
    near_lines = EXCLUDED.near_lines, lines = EXCLUDED.lines, fingerprints = EXCLUDED.fingerprints,
    who = EXCLUDED.who, price = EXCLUDED.price, as_of = EXCLUDED.as_of, built_at = now()
"""


def _dump(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)


def build(
    conn: Any,
    d: date,
    *,
    edition: str = "close",
    as_of: datetime | None = None,
    codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    """出单(收盘版 / 尾盘版)并落库 · 返 {rows, missing_index, skipped}."""
    world = load_world(conn, d, codes)
    as_of = as_of or datetime.now(_dt.UTC)
    prices: dict[str, float] = {}
    universe = list(world["quotes"]) if codes is None else list(codes)
    if edition == "tail":
        prev = conn.execute(
            "SELECT DISTINCT code FROM reg_line_evidence WHERE edition = 'close' AND trade_date = "
            "(SELECT max(trade_date) FROM reg_line_evidence WHERE edition = 'close' AND trade_date < %s)",
            (d,),
        ).fetchall()
        universe = [str(r["code"]) for r in prev] if codes is None else list(codes)
        snap = conn.execute(
            "SELECT DISTINCT ON (code) code, price FROM market_snapshot_5min WHERE trade_date = %s AND tick_ts <= %s "
            "AND code = ANY(%s) AND price IS NOT NULL ORDER BY code, tick_ts DESC",
            (d, as_of, universe),
        ).fetchall()
        prices = {str(r["code"]): float(r["price"]) for r in snap}
        # 尾盘版:今天的日线还没有 ⇒ 用昨天为止的日线 + 此刻价当今天
        for c in universe:
            qd = world["quotes"].get(c) or {}
            if d not in qd and c in prices and qd:
                last = qd[max(qd)]
                qd[d] = {**dict(last), "close": prices[c], "high": prices[c], "up_limit": None}
    conn.execute(
        "DELETE FROM reg_line_evidence WHERE trade_date = %s AND edition = %s"
        + (" AND code = ANY(%s)" if codes else ""),
        (d, edition, list(codes)) if codes else (d, edition),
    )
    n = 0
    missing_idx: list[str] = []
    for c in universe:
        try:
            ev = evaluate_stock(c, world, price_now=prices.get(c), edition=edition)
        except Exception as e:  # noqa: BLE001 · 单票隔离
            logger.warning(f"reg_line · {c} 失败 · {type(e).__name__}: {e!s:.120}")
            continue
        if not ev:
            continue
        if ev.get("missing"):
            missing_idx.append(f"{c}:{ev['missing']}")
            continue
        stick_dates = [date.fromisoformat(x) for x in ev["fingerprints"]["stick"]["dates"]]
        who = who_inside(conn, c, stick_dates, d)
        conn.execute(
            _SQL_UPSERT,
            {
                "trade_date": d,
                "code": c,
                "edition": edition,
                "name": ev["name"],
                "board": ev["board"],
                "index_code": ev["index_code"],
                "alignment": ev["alignment"],
                "max_ratio": ev["max_ratio"],
                "near_lines": ev["near_lines"],
                "lines": _dump(ev["lines"]),
                "fingerprints": _dump({**ev["fingerprints"], "basis": ev["basis"]}),
                "who": _dump(who),
                "price": ev["price"],
                "as_of": as_of,
            },
        )
        n += 1
    return {
        "date": str(d),
        "edition": edition,
        "rows": n,
        "missing_index": missing_idx[:20],
        "n_missing_index": len(missing_idx),
    }


def run_reg_line(d: date | None = None, *, edition: str = "close") -> dict[str, Any]:
    from src.db.pool import db_session

    d = d or today_cn()
    with db_session() as conn:
        out = build(conn, d, edition=edition)
        conn.commit()
    return out


@scheduled_job(
    trigger="cron",
    operation="reg_line_close",
    trading_day_only=True,
    hour=21,
    minute=45,
    day_of_week="mon-fri",
)
def job_reg_line_close() -> dict[str, Any]:
    """交易日 21:45 · 控线证据单收盘版(排在 tushare 补数族 21:40 那班之后 · 异动行齐了再算)(收盘价 · 分类指数收盘 · 0-LLM · 不设闸)."""
    from src.db.job_receipts import note_receipt

    out = run_reg_line(edition="close")
    note_receipt(
        rows_written=out["rows"],
        covers_date=_dt.date.fromisoformat(out["date"]),
        degraded=bool(out["n_missing_index"]),
        source="reg_line_evidence ← daily_quotes · stk_limit_daily · benchmark_quotes(399107 · 399102 · 000001 · 000688)· exchange_alert_daily",
    )
    return out


@scheduled_job(
    trigger="cron",
    operation="reg_line_tail",
    trading_day_only=True,
    hour=14,
    minute=37,
    day_of_week="mon-fri",
)
def job_reg_line_tail() -> dict[str, Any]:
    """交易日 14:37 · 控线证据单尾盘版(读得到 14:35 那一拍快照)(昨晚有单的票 · 此刻价 · 分类指数按昨收走平)."""
    from src.db.job_receipts import note_receipt

    out = run_reg_line(edition="tail")
    note_receipt(
        rows_written=out["rows"],
        covers_date=_dt.date.fromisoformat(out["date"]),
        source="reg_line_evidence(tail)",
    )
    return out


# ── 读函数 ──────────────────────────────────────────────────────────


def evidence(conn: Any, d: date, code: str, *, edition: str | None = None) -> dict[str, Any] | None:
    """截至 d 这只票最近一版证据单(尾盘版优先于同日收盘版)· 读函数(票卡「控线证据」格用)."""
    r = conn.execute(
        "SELECT * FROM reg_line_evidence WHERE code = %s AND trade_date <= %s"
        + (" AND edition = %s" if edition else "")
        + " ORDER BY trade_date DESC, (edition = 'tail') DESC LIMIT 1",
        (code, d, edition) if edition else (code, d),
    ).fetchone()
    return dict(r) if r else None


def released_pp(cap_prev: Any, cap_next: Any, close_prev: Any) -> float | None:
    """腾出的空间(百分点 · 纯函数)=(下一天的上限价 − 这一天的上限价)÷ 这一天的收盘 × 100 · 任一缺 / 收盘 ≤0 ⇒ None(判不了)."""
    try:
        a, b, c = float(cap_prev), float(cap_next), float(close_prev)
    except (TypeError, ValueError):
        return None
    if c <= 0:
        return None
    return round((b - a) / c * 100.0, 2)


# rule:book.event
def wake_candidates(conn: Any, d: date, when: str) -> list[dict[str, Any]]:
    """只交名单(怎么叫醒不归这里)· 口径「近似」的不进名单.

    `when='tail'`:d 的尾盘版里此刻价在今天上限价 [WAKE_TAIL_LO, WAKE_TAIL_HI] 内的有单票(三条累计线任一)。
    `when='open'`:d 之前最近一份收盘版里,窗口日历第一天(= d)**腾出的空间**(`released_pp` = (日历那天的上限价 − 收盘版那天的
    上限价 `cap_today`)÷ 收盘版那天的收盘 · 与指纹 ③ 同一个算法)≥ RELEASE_WAKE_MIN_PP 且此前贴线 ≥ STICK_MIN_DAYS 天
    (或票卡判断栏判过主动控 `fields.line_control = 'active'`)的票;收盘版那天的上限价缺 ⇒ 腾出多少判不了 ⇒ 不进名单。
    剩余空间(`room_pct` = 上限价离昨收多远)照印,只是读数。
    """
    if when not in ("tail", "open"):
        raise ValueError("when ∈ {'tail', 'open'}")
    out: list[dict[str, Any]] = []
    if when == "tail":
        rows = conn.execute(
            "SELECT code, name, price, lines, alignment FROM reg_line_evidence WHERE trade_date = %s AND edition = 'tail' "
            "AND alignment = 'aligned'",
            (d,),
        ).fetchall()
        for r in rows:
            for key, ln in (r["lines"] or {}).items():
                cap = ln.get("cap_today")
                if key == "cnt10" or not cap or ln.get("blocked_by_limit"):
                    continue
                ratio = float(r["price"]) / float(cap)
                if WAKE_TAIL_LO <= ratio <= WAKE_TAIL_HI:
                    out.append(
                        {
                            "code": r["code"],
                            "name": r["name"],
                            "line": key,
                            "price": float(r["price"]),
                            "cap_today": cap,
                            "price_to_cap": round(ratio, 4),
                            "cap_tomorrow": ln.get("cap_tomorrow"),
                            "alignment": r["alignment"],
                        }
                    )
        return out
    prev = conn.execute(
        "SELECT max(trade_date) AS d FROM reg_line_evidence WHERE edition = 'close' AND trade_date < %s",
        (d,),
    ).fetchone()
    pd = prev["d"] if prev else None
    if pd is None:
        return []
    rows = conn.execute(
        "SELECT code, name, price, lines, fingerprints, alignment FROM reg_line_evidence WHERE trade_date = %s "
        "AND edition = 'close' AND alignment = 'aligned'",
        (pd,),
    ).fetchall()
    judged = {
        str(r["object_key"])
        for r in conn.execute(
            "SELECT object_key FROM card_judgement WHERE kind = 'stock' AND service_date <= %s AND service_date > %s "
            "AND fields->>'line_control' = 'active'",
            (d, pd - timedelta(days=30)),
        ).fetchall()
    }
    for r in rows:
        stick = int(((r["fingerprints"] or {}).get("stick") or {}).get("days") or 0)
        if stick < STICK_MIN_DAYS and str(r["code"]) not in judged:
            continue
        for key, ln in (r["lines"] or {}).items():
            cal = ln.get("calendar") or []
            if key == "cnt10" or not cal:
                continue
            first = cal[0]
            if first.get("day") != d.isoformat():
                continue
            room = first.get("room_pct")
            released = released_pp(ln.get("cap_today"), first.get("cap"), r.get("price"))
            if released is not None and released >= RELEASE_WAKE_MIN_PP:
                out.append(
                    {
                        "code": r["code"],
                        "name": r["name"],
                        "line": key,
                        "released_pp": released,
                        "room_pct": room,
                        "rolls_out": first.get("rolls_out"),
                        "cap_today": first.get("cap"),
                        "prev_close": float(r["price"]),
                        "stick_days": stick,
                        "judged_active": str(r["code"]) in judged,
                        "alignment": r["alignment"],
                    }
                )
    return out


# ── 历史回看(背景)────────────────────────────────────────────────


def backdrop_segments(
    dates: Sequence[date],
    closes: Sequence[float],
    caps: Sequence[float | None],
    ratios: Sequence[float | None],
    ups: Sequence[float | None],
) -> list[dict[str, Any]]:
    """一只票一条线:贴线 ≥ STICK_MIN_DAYS 天(连续出现在近 10 天里)而没越线的段 → 段末之后 1 / 5 / 10 日收益与之后 10 日内越没越线(纯函数)."""
    out: list[dict[str, Any]] = []
    n = len(closes)
    last_end = -99
    for t in range(n):
        if t - last_end < NEAR_LOOKBACK_TD:
            continue
        win = range(max(0, t - NEAR_LOOKBACK_TD + 1), t + 1)
        st = []
        for u in win:
            cap_u, ul_u = caps[u], ups[u]
            if not cap_u or not closes[u] or (ul_u is not None and cap_u >= ul_u):
                continue
            if STICK_LO <= closes[u] / cap_u < STICK_HI:
                st.append(u)
        crossed = any((r := ratios[u]) is not None and r >= 1.0 for u in win)
        if len(st) >= STICK_MIN_DAYS and not crossed and t + 1 < n:
            fwd = {}
            for h in (1, 5, 10):
                fwd[f"fwd{h}"] = (
                    round((closes[t + h] / closes[t] - 1) * 100, 2) if t + h < n else None
                )
            cross_after = any(
                (r := ratios[u]) is not None and r >= 1.0 for u in range(t + 1, min(n, t + 11))
            )
            out.append({"day": dates[t], **fwd, "crossed_within_10": cross_after})
            last_end = t
    return out


def backdrop_stats(segs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """段 → 分布(纯函数 · 按交易日聚类数有效样本 · 带假设三行)."""

    def q(vals: list[float], p: float) -> float | None:
        if not vals:
            return None
        s = sorted(vals)
        k = (len(s) - 1) * p
        lo, hi = int(k), min(int(k) + 1, len(s) - 1)
        return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 2)

    out: dict[str, Any] = {"n": len(segs), "n_days": len({s["day"] for s in segs})}
    for h in ("fwd1", "fwd5", "fwd10"):
        vals = [float(s[h]) for s in segs if s.get(h) is not None]
        out[h] = {
            "n": len(vals),
            "p25": q(vals, 0.25),
            "p50": q(vals, 0.5),
            "p75": q(vals, 0.75),
            "win": round(sum(1 for v in vals if v > 0) / len(vals), 4) if vals else None,
        }
    out["cross_rate"] = (
        round(sum(1 for s in segs if s.get("crossed_within_10")) / len(segs), 4) if segs else None
    )
    out["assumptions"] = [
        "对谁成立:2023-04-10 规则生效以来、按本模块口径算出「近 10 天贴线 ≥3 天而没越线」的票(深市主板 / 创业板 · 指数口径同证据单)",
        "用来干什么:只作背景 · 校准指纹读数与当卡面背景(DEC-316 · 群体基率不单独构成买或不买的理由)",
        "要和什么一起用:这只票自己的五条指纹 · 窗口日历 · 监管硬事实(异动公告 · 重点监控)· 当天盘面",
    ]
    return out


def line_arrays(
    closes: Sequence[float], adjs: Sequence[float], idx: Sequence[float], k: int, line: float
) -> tuple[list[float | None], list[float | None]]:
    """整段历史一次算完的当前值 % 与界价(numpy 向量化 · 与 `dev_value` / `cap_price` 同一口径 · 纯函数)."""
    import numpy as np

    a = np.asarray([c * x for c, x in zip(closes, adjs, strict=True)], dtype=float)
    ix = np.asarray(idx, dtype=float)
    adj_t = np.asarray(adjs, dtype=float)
    n = len(a)
    cur = np.full(n, -np.inf)
    bound = np.full(n, np.inf)
    for j in range(1, k + 1):
        if j >= n:
            break
        a0, i0 = a[:-j], ix[:-j]
        ok = (a0 > 0) & (i0 > 0) & (a[j:] > 0) & (ix[j:] > 0)
        dv = np.where(
            ok,
            ((a[j:] / np.where(a0 > 0, a0, 1) - 1) - (ix[j:] / np.where(i0 > 0, i0, 1) - 1)) * 100,
            -np.inf,
        )
        cur[j:] = np.maximum(cur[j:], dv)
        b = np.where(ok, a0 * (line / 100 + ix[j:] / np.where(i0 > 0, i0, 1)) / adj_t[j:], np.inf)
        bound[j:] = np.minimum(bound[j:], b)
    cur_l = [None if not np.isfinite(v) else round(float(v), 4) for v in cur]
    cap_l = [None if not np.isfinite(v) else float(v) for v in bound]
    return cur_l, cap_l


def backdrop(world: Mapping[str, Any], *, since: date = BACKDROP_FROM) -> dict[str, dict[str, Any]]:
    """历史回看(纯函数 · world 同 `load_world` 的形状但覆盖整段历史)· 每板一组分布 + all · 只作背景."""
    segs: dict[str, list[dict[str, Any]]] = {"all": []}
    for code, q in world["quotes"].items():
        bk = board_of(code)
        if bk not in ("sz_main", "gem"):
            continue  # 沪市两板口径近似 ⇒ 不进历史回看
        ix = world["index"].get(BOARDS[bk].index_code) or {}
        dates = [x for x in world["days"] if x in q and x in ix]
        if len(dates) < 40:
            continue
        closes = [float(q[x]["close"]) for x in dates]
        adjs = [(_f(q[x]["adj_factor"]) or 1.0) for x in dates]
        ups = [_f(q[x].get("up_limit")) for x in dates]
        iv = [float(ix[x]) for x in dates]
        for _key, k, line in DEV_LINES:
            if line is None:
                continue  # 普通异动线(3 日)不进回看:越线 = 出异动公告,与「贴线没越」不是同一件事
            cur, cap = line_arrays(closes, adjs, iv, k, line)
            ratios = [None if v is None else v / line for v in cur]
            for s in backdrop_segments(dates, closes, cap, ratios, ups):
                if s["day"] >= since:
                    row = {**s, "code": code, "board": bk}
                    segs.setdefault(bk, []).append(row)
                    segs["all"].append(row)
    return {bk: backdrop_stats(v) for bk, v in segs.items()}


def run_backdrop(d: date | None = None) -> dict[str, Any]:
    """从规则生效日前 40 个交易日起读整段日线(只读深市两板)→ 历史回看落 `reg_line_backdrop`."""
    from src.db.pool import db_session

    d = d or today_cn()
    lo = BACKDROP_FROM - timedelta(days=70)
    with db_session() as conn:
        days = [
            r["trade_date"]
            for r in conn.execute(
                "SELECT trade_date FROM trade_calendar WHERE trade_date BETWEEN %s AND %s AND is_trading_day ORDER BY trade_date",
                (lo, d),
            ).fetchall()
        ]
        index: dict[str, dict[date, float]] = {}
        for r in conn.execute(
            "SELECT code, trade_date AS d, close FROM benchmark_quotes WHERE code IN ('399107', '399102') "
            "AND trade_date BETWEEN %s AND %s AND close IS NOT NULL",
            (lo, d),
        ).fetchall():
            index.setdefault(str(r["code"]), {})[r["d"]] = float(r["close"])
        quotes: dict[str, dict[date, dict[str, Any]]] = {}
        for r in conn.execute(
            "SELECT q.code, q.trade_date AS d, q.close, q.adj_factor, s.up_limit FROM daily_quotes q "
            "LEFT JOIN stk_limit_daily s ON s.code = q.code AND s.trade_date = q.trade_date "
            "WHERE q.trade_date BETWEEN %s AND %s AND q.close IS NOT NULL "
            "AND (starts_with(q.code, '00') OR starts_with(q.code, '30'))",
            (lo, d),
        ).fetchall():
            quotes.setdefault(str(r["code"]), {})[r["d"]] = r
        if not index.get("399107") or not index.get("399102"):
            return {
                "date": str(d),
                "rows": 0,
                "error": "benchmark_quotes 没有 399107 / 399102 的历史(先回补分类指数)",
            }
        stats = backdrop({"days": days, "index": index, "quotes": quotes})
        conn.execute("DELETE FROM reg_line_backdrop WHERE calc_date = %s", (d,))
        for bk, st in stats.items():
            conn.execute(
                "INSERT INTO reg_line_backdrop (calc_date, board, n, n_days, stats, window_from) VALUES (%s, %s, %s, %s, %s::jsonb, %s)",
                (d, bk, st["n"], st["n_days"], _dump(st), BACKDROP_FROM),
            )
        conn.commit()
    return {"date": str(d), "rows": len(stats), "n_all": stats.get("all", {}).get("n")}


@scheduled_job(trigger="cron", operation="reg_line_backdrop", hour=10, minute=30, day_of_week="sat")
def job_reg_line_backdrop() -> dict[str, Any]:
    """每周六 10:30 · 控线历史回看(2023-04-10 起 · 只作背景 · 0-LLM)."""
    from src.db.job_receipts import note_receipt

    out = run_backdrop()
    note_receipt(
        rows_written=out["rows"],
        covers_date=_dt.date.fromisoformat(out["date"]),
        source="reg_line_backdrop",
    )
    return out


__all__ = [
    "BOARDS",
    "DEV_LINES",
    "NEAR_RATIO",
    "backdrop_segments",
    "backdrop_stats",
    "board_of",
    "build",
    "calendar",
    "cap_price",
    "cap_tomorrow_flat",
    "dev_value",
    "evaluate_stock",
    "evidence",
    "fingerprints",
    "job_reg_line_close",
    "job_reg_line_tail",
    "line_series",
    "load_world",
    "run_reg_line",
    "wake_candidates",
    "who_inside",
]
