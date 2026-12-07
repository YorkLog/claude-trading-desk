"""做T 换代 步① 追加评估 · 「日线 KDJ 定方向 · N 分钟 MACD 找买卖点」四条腿(2026-09-24 · 用户提议 · 通达信专家系统口径).

## 判据(写在文件头 · 报告只引用不复制)
数据面:`intraday_bars_daily` `granularity='1min'` `instrument_kind='stock'`(≥200 个交易日的码 · 2025-09-10 起);
日线 `daily_quotes`(OHLC · `mcap_yi`);市场势两种口径(`--regime`):
- `close`:沪深 300 当日 14:55 分钟收 vs 前日(沿用 `eval_intraday_t_rules._regimes`)—— **收盘才知道,只作诊断**;
- `1030`:沪深 300 当日 10:30 分钟收 vs 前日 14:55 —— **盘中 10:30 起已知,可当动作前过滤**;此口径下只算 10:30 及之后收盘的 K 线上的信号。

指标(通达信公式逐字):
- 日线 KDJ(9,3,3):`RSV=(C-LLV(L,9))/(HHV(H,9)-LLV(L,9))*100 · K=SMA(RSV,3,1) · D=SMA(K,3,1) · J=3K-2D`,SMA(X,N,M)=(M·X+(N-M)·Y')/N,初值 50。
  **只用 D-1 收盘的 K/D**(当天的 K/D 收盘才定,盘中用它是未来函数)。
- N 分钟 MACD(12,26,9)(`--bar 60|30|15`):K 线由 1 分钟线本地聚合,60 分钟四根(≤10:30 · ≤11:30 · ≤14:00 · ≤15:00),
  30 分钟八根、15 分钟十六根,按 A 股惯例从 09:30 起等分;`DIF=EMA(C,12)-EMA(C,26) · DEA=EMA(DIF,9)`,
  跨日连续计算,前 40 根预热不出信号。金叉 = DIF 上穿 DEA(收盘确认)· 死叉 = DIF 下穿 DEA。

动作时点:K 线**收盘确认**后 2 分钟成交(那根 1 分钟线的收盘);11:30 收盘的 K 线 13:02 动作;15:00 收盘的 K 线当天不可动作。
接回 / 平仓的 14:55 与 09-05 评估一致。摩擦 **11bp**(一买一卖合计)。**每票每日每腿只算首触发**。

四条腿(全部要求有底仓 · T+1 下「先卖后接回」与「先买后卖底仓」都合法):
| 腿 | 触发 | 动作 | 对照 | 净收益 |
|---|---|---|---|---|
| S1 卖出日内 | MACD 死叉(当天可动作的 K 线) | +2 分钟卖 · 当日 14:55 接回 | 持有不动 | `sell/rebuy − 1 − 11bp` |
| S2 卖出跨日 | 同上 | +2 分钟卖 · 接回 = 之后第一个金叉 +2 分钟(限当日与次日可动作 K 线)· 否则次日 14:55 | 持有不动 | 同上 |
| B1 买入日内 | MACD 金叉(同上) | +2 分钟买 · 当日 14:55 卖底仓 | 不买 | `sell/buy − 1 − 11bp` |
| B2 买入跨日 | 同上 | +2 分钟买 · 卖 = 之后第一个死叉 +2 分钟(同窗)· 否则次日 14:55 | 不买 | 同上 |

日线 KDJ 过滤五档(每腿各算一遍 · 看过滤有没有贡献):
- `none`:不看日线;
- `trend`:卖腿要求 D-1 `K<D`(日线空头)· 买腿要求 D-1 `K>D`(日线多头);
- `extreme`:卖腿要求 D-1 `K>80`(超买)· 买腿要求 D-1 `K<20`(超卖)—— 专家系统常用阈值;
- `expert`:通达信交易系统 KDJ 原样 —— 卖腿要求 D-1 当天 `CROSS(D,K) AND K>80`(日线死叉于超买区)· 买腿要求 D-1 当天 `CROSS(K,D) AND K<20`;
- `expert_any`:D-1 当天日线 KDJ 死叉(卖腿)/ 金叉(买腿),不设阈值。

判「正」:全样本 **均值 > 0 且 t ≥ 2**;分组(强势 / 弱势 / 中性 × 大盘 / 小盘)只报不判。
用法:`uv run python scripts/eval_intraday_t_kdj_macd.py [--bar 60|30|15] [--regime close|1030] [--codes N] [--out <md>]`
"""

from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import math
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "eval_base", ROOT / "scripts" / "eval_intraday_t_rules.py"
)
_base = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
assert _spec and _spec.loader
_spec.loader.exec_module(_base)  # type: ignore[union-attr]

FRICTION = 0.0011
ACT_DELAY = 2
CLOSE_MIN = 14 * 60 + 55
BIG_CAP_YI = 300.0
WARMUP_BARS = 40
NOON_END = 11 * 60 + 30
DAY_END = 15 * 60
AFTERNOON_FIRST_ACT = 13 * 60 + 2
REGIME_1030_MIN = 10 * 60 + 30
RULES = ("S1_sell_intraday", "S2_sell_crossday", "B1_buy_intraday", "B2_buy_crossday")
MODES = ("none", "trend", "extreme", "expert", "expert_any")
_RULE_CN = {
    "S1_sell_intraday": "S1 卖出日内(MACD 死叉 ⇒ 卖 · 14:55 接回)",
    "S2_sell_crossday": "S2 卖出跨日(MACD 死叉 ⇒ 卖 · 下一金叉接回 · 兜底次日 14:55)",
    "B1_buy_intraday": "B1 买入日内(MACD 金叉 ⇒ 买 · 14:55 卖底仓)",
    "B2_buy_crossday": "B2 买入跨日(MACD 金叉 ⇒ 买 · 下一死叉卖 · 兜底次日 14:55)",
}
_MODE_CN = {
    "none": "不看日线",
    "trend": "日线 KDJ 趋势过滤(卖 K<D · 买 K>D)",
    "extreme": "日线 KDJ 极值过滤(卖 K>80 · 买 K<20)",
    "expert": "通达信 KDJ 交易系统原样(卖 = 昨日死叉且 K>80 · 买 = 昨日金叉且 K<20)",
    "expert_any": "昨日日线 KDJ 死叉 / 金叉(不设阈值)",
}


def bar_ends(bar: int) -> list[int]:
    """N 分钟 K 线的收盘分钟序列(09:30 起等分 · 午休跳过)."""
    ends: list[int] = []
    m = 9 * 60 + 30
    while m < NOON_END:
        m += bar
        ends.append(min(m, NOON_END))
    m = 13 * 60
    while m < DAY_END:
        m += bar
        ends.append(min(m, DAY_END))
    return ends


def act_minute(end: int) -> int | None:
    if end >= DAY_END:
        return None
    if end == NOON_END:
        return AFTERNOON_FIRST_ACT
    return end + ACT_DELAY


def _f(v: Any) -> float:
    return float(v) if v is not None else float("nan")


def _sma(prev: float, x: float, n: int, m: int) -> float:
    return (m * x + (n - m) * prev) / n


def _ema(prev: float | None, x: float, n: int) -> float:
    return x if prev is None else (2 * x + (n - 1) * prev) / (n + 1)


def daily_kdj(rows: list[dict[str, Any]]) -> dict[_dt.date, tuple[float, float, float, bool, bool]]:
    """通达信 KDJ(9,3,3) · 返回 {日期: (K, D, J, 当日金叉, 当日死叉)}(该日收盘后的值)."""
    out: dict[_dt.date, tuple[float, float, float, bool, bool]] = {}
    highs: list[float] = []
    lows: list[float] = []
    k = d = 50.0
    for r in rows:
        hi, lo, cl = _f(r["high"]), _f(r["low"]), _f(r["close"])
        if any(math.isnan(v) for v in (hi, lo, cl)):
            continue
        highs.append(hi)
        lows.append(lo)
        hh, ll = max(highs[-9:]), min(lows[-9:])
        rsv = 50.0 if hh == ll else (cl - ll) / (hh - ll) * 100.0
        pk, pd_ = k, d
        k = _sma(k, rsv, 3, 1)
        d = _sma(d, k, 3, 1)
        gold = k > d and pk <= pd_
        dead = k < d and pk >= pd_
        out[r["trade_date"]] = (k, d, 3 * k - 2 * d, gold, dead)
    return out


def _minute(t: Any) -> int:
    if isinstance(t, _dt.time):
        return t.hour * 60 + t.minute
    s = str(t)
    return int(s[0:2]) * 60 + int(s[3:5])


def build_bars(
    bars: list[dict[str, Any]], ends: list[int]
) -> tuple[list[dict[str, Any]], dict[_dt.date, dict[int, float]]]:
    """1 分钟 → N 分钟 K 线 + 每日 {分钟: 收盘} 索引."""
    hb: list[dict[str, Any]] = []
    by_day_min: dict[_dt.date, dict[int, float]] = {}
    cur: dict[str, Any] | None = None
    for b in bars:
        d = b["trade_date"]
        m = _minute(b["bar_time"])
        c = _f(b["close"])
        if math.isnan(c) or c <= 0:
            continue
        by_day_min.setdefault(d, {})[m] = c
        end = next((e for e in ends if m <= e), ends[-1])
        if cur is None or cur["d"] != d or cur["end"] != end:
            if cur is not None:
                hb.append(cur)
            cur = {"d": d, "end": end, "close": c}
        else:
            cur["close"] = c
    if cur is not None:
        hb.append(cur)
    return hb, by_day_min


def macd_crosses(hb: list[dict[str, Any]]) -> None:
    """就地写入 `cross` ∈ {'gold','dead',None}(预热期 None)."""
    e12 = e26 = dea = None
    prev_diff: float | None = None
    prev_dea: float | None = None
    for i, b in enumerate(hb):
        e12 = _ema(e12, b["close"], 12)
        e26 = _ema(e26, b["close"], 26)
        diff = e12 - e26
        dea = _ema(dea, diff, 9)
        cross = None
        if i >= WARMUP_BARS and prev_diff is not None and prev_dea is not None:
            if diff > dea and prev_diff <= prev_dea:
                cross = "gold"
            elif diff < dea and prev_diff >= prev_dea:
                cross = "dead"
        b["diff"], b["dea"], b["cross"] = diff, dea, cross
        prev_diff, prev_dea = diff, dea


def _px_at(day_min: dict[int, float], m: int) -> float | None:
    for k in (m, m + 1, m + 2, m + 3):
        if k in day_min:
            return day_min[k]
    return None


def _first_opposite(
    hb: list[dict[str, Any]], start_idx: int, want: str, d: _dt.date, next_d: _dt.date | None
) -> dict[str, Any] | None:
    for j in range(start_idx + 1, len(hb)):
        b = hb[j]
        if b["d"] != d and b["d"] != next_d:
            break
        if act_minute(b["end"]) is None:
            continue
        if b.get("cross") == want:
            return b
    return None


def _bisect_lt(days: list[_dt.date], d: _dt.date) -> int:
    lo, hi = 0, len(days)
    while lo < hi:
        mid = (lo + hi) // 2
        if days[mid] < d:
            lo = mid + 1
        else:
            hi = mid
    return lo - 1


def code_events(
    code: str,
    kdj: dict[_dt.date, tuple[float, float, float, bool, bool]],
    daily: dict[_dt.date, dict[str, float]],
    hb: list[dict[str, Any]],
    by_day_min: dict[_dt.date, dict[int, float]],
    regimes: dict[_dt.date, str],
    *,
    regime_mode: str,
) -> list[dict[str, Any]]:
    days = sorted(by_day_min)
    next_day = {d: days[i + 1] if i + 1 < len(days) else None for i, d in enumerate(days)}
    kdj_days = sorted(kdj)
    events: list[dict[str, Any]] = []
    done: set[tuple[_dt.date, str, str]] = set()
    for i, b in enumerate(hb):
        cross = b.get("cross")
        am = act_minute(b["end"])
        if cross is None or am is None:
            continue
        if regime_mode == "1030" and b["end"] < REGIME_1030_MIN:
            continue
        d = b["d"]
        act_px = _px_at(by_day_min[d], am)
        close_px = by_day_min[d].get(CLOSE_MIN)
        if act_px is None or close_px is None:
            continue
        j = _bisect_lt(kdj_days, d)
        if j < 0:
            continue
        k, dd, _jv, gold_y, dead_y = kdj[kdj_days[j]]
        regime = regimes.get(d, "中性")
        mcap = daily.get(d, {}).get("mcap", float("nan"))
        size = "大盘" if (not math.isnan(mcap) and mcap >= BIG_CAP_YI) else "小盘"
        nd = next_day.get(d)
        nd_close = by_day_min[nd].get(CLOSE_MIN) if nd else None

        if cross == "dead":
            rules: tuple[tuple[str, float], ...] = (("S1_sell_intraday", close_px),)
            opp = _first_opposite(hb, i, "gold", d, nd)
            rb = (
                _px_at(by_day_min[opp["d"]], act_minute(opp["end"]) or 0)
                if opp is not None
                else nd_close
            )
            if rb is not None:
                rules = rules + (("S2_sell_crossday", rb),)
            for rule, rebuy in rules:
                net = act_px / rebuy - 1.0 - FRICTION
                for mode in MODES:
                    if mode == "trend" and not (k < dd):
                        continue
                    if mode == "extreme" and not (k > 80):
                        continue
                    if mode == "expert" and not (dead_y and k > 80):
                        continue
                    if mode == "expert_any" and not dead_y:
                        continue
                    key = (d, rule, mode)
                    if key in done:
                        continue
                    done.add(key)
                    events.append(
                        {
                            "rule": rule,
                            "mode": mode,
                            "net": net,
                            "regime": regime,
                            "size": size,
                            "code": code,
                            "d": d,
                        }
                    )
        else:
            rules = (("B1_buy_intraday", close_px),)
            opp = _first_opposite(hb, i, "dead", d, nd)
            sp = (
                _px_at(by_day_min[opp["d"]], act_minute(opp["end"]) or 0)
                if opp is not None
                else nd_close
            )
            if sp is not None:
                rules = rules + (("B2_buy_crossday", sp),)
            for rule, sell in rules:
                net = sell / act_px - 1.0 - FRICTION
                for mode in MODES:
                    if mode == "trend" and not (k > dd):
                        continue
                    if mode == "extreme" and not (k < 20):
                        continue
                    if mode == "expert" and not (gold_y and k < 20):
                        continue
                    if mode == "expert_any" and not gold_y:
                        continue
                    key = (d, rule, mode)
                    if key in done:
                        continue
                    done.add(key)
                    events.append(
                        {
                            "rule": rule,
                            "mode": mode,
                            "net": net,
                            "regime": regime,
                            "size": size,
                            "code": code,
                            "d": d,
                        }
                    )
    return events


def regimes_1030(conn: Any) -> dict[_dt.date, str]:
    """沪深 300 当日 10:30 分钟收 vs 前日 14:55 收 · 盘中已知的市场势."""
    rows = conn.execute(
        "SELECT trade_date, bar_time, close FROM intraday_bars_daily WHERE code='000300.SH' AND granularity='1min' "
        "AND bar_time IN (%s, %s) ORDER BY trade_date, bar_time",
        (_dt.time(10, 30), _dt.time(14, 55)),
    ).fetchall()
    out: dict[_dt.date, str] = {}
    prev_close: float | None = None
    for r in rows:
        m = _minute(r["bar_time"])
        c = _f(r["close"])
        if m == REGIME_1030_MIN and prev_close:
            ret = c / prev_close - 1.0
            out[r["trade_date"]] = "强势" if ret >= 0.005 else ("弱势" if ret <= -0.005 else "中性")
        elif m == CLOSE_MIN:
            prev_close = c
    return out


def aggregate(events: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, dict[str, float]]]]:
    out: dict[str, dict[str, dict[str, dict[str, float]]]] = {}
    for rule in RULES:
        out[rule] = {}
        for mode in MODES:
            rows = [e for e in events if e["rule"] == rule and e["mode"] == mode]
            groups: dict[str, list[float]] = {"全样本": [e["net"] for e in rows]}
            for reg in ("强势", "弱势", "中性"):
                groups[reg] = [e["net"] for e in rows if e["regime"] == reg]
            for sz in ("大盘", "小盘"):
                groups[sz] = [e["net"] for e in rows if e["size"] == sz]
            out[rule][mode] = {g: _base._stats(v) for g, v in groups.items()}
    return out


def render_report(agg: dict[str, Any], meta: dict[str, Any]) -> str:
    out_lines: list[str] = []
    out_lines.append(
        f"# RESULT · 做T 追加评估 · 日线 KDJ 定方向 × {meta['bar']} 分钟 MACD 买卖点 · 四条腿 × 五档过滤 · 市场势口径 {meta['regime']} · 2026-09-24\n"
    )
    out_lines.append(
        f"> 判据与摩擦见 `scripts/eval_intraday_t_kdj_macd.py` 文件头(唯一全文 · 本报告只引用)。数据:{meta['codes']} 只 · "
        f"{meta['days']} 个交易日 · {meta['bars']:,} 根分钟线 · 耗时 {meta['secs']:.0f}s · 生成 {meta['ts']}。\n"
    )
    if meta["regime"] == "1030":
        out_lines.append(
            "> 市场势 = 沪深 300 **10:30** vs 前日 14:55(盘中已知,可当动作前过滤);只算 10:30 及之后收盘的 K 线上的信号。\n"
        )
    else:
        out_lines.append("> 市场势 = 沪深 300 **14:55** vs 前日(收盘才知道,分组只作诊断)。\n")
    out_lines.append("## 结论(D5 步②「正的才上线」· 与 09-05 A/B/C/D 四条腿同一把尺)\n")
    for rule in RULES:
        out_lines.append(f"### {_RULE_CN[rule]}\n")
        out_lines.append("| 过滤 | n | 均值 bp | 中位 bp | 胜率 | t | 裁定 |")
        out_lines.append("|---|---:|---:|---:|---:|---:|---|")
        for mode in MODES:
            st = agg[rule][mode]["全样本"]
            out_lines.append(
                f"| {_MODE_CN[mode]} | {st['n']} | {st['mean_bp']:+.1f} | {st['median_bp']:+.1f} | "
                f"{st['win']:.1%} | {st['t']:.2f} | {_base.verdict(st)} |"
                if st["n"]
                else f"| {_MODE_CN[mode]} | 0 | — | — | — | — | 样本不足 |"
            )
        out_lines.append("")
    out_lines.append("## 分组(只报不判 · 强弱势 = 沪深 300 ±0.5% · 大盘 = mcap ≥ 300 亿)\n")
    for rule in RULES:
        for mode in MODES:
            out_lines.append(f"### {_RULE_CN[rule]} · {_MODE_CN[mode]}\n")
            out_lines.append("| 组 | n | 均值 bp | 中位 bp | 胜率 | t |")
            out_lines.append("|---|---:|---:|---:|---:|---:|")
            for g, st in agg[rule][mode].items():
                if st["n"]:
                    out_lines.append(
                        f"| {g} | {st['n']} | {st['mean_bp']:+.1f} | {st['median_bp']:+.1f} | {st['win']:.1%} | {st['t']:.2f} |"
                    )
                else:
                    out_lines.append(f"| {g} | 0 | — | — | — | — |")
            out_lines.append("")
    out_lines.append("## 口径限制(如实)\n")
    out_lines.append(
        "- N 分钟线由 1 分钟线本地聚合(09:30 起等分 · 午休跳过);MACD 跨日连续,与通达信同周期同构,首根 EMA 初值不同,前 40 根已剔除。"
    )
    out_lines.append(
        "- 只算**首触发**;不做仓位、不做滑点分布;「有底仓」是前提(S 腿卖的是底仓、B 腿卖底仓对冲)。"
    )
    out_lines.append(
        "- 跨日腿的接回 / 平仓窗口限当日与次日可动作 K 线;没等到反向叉一律次日 14:55 兜底 —— 最保守口径,不是最优参数。"
    )
    out_lines.append(
        "- 结果是**方向**不是精度:n 大、t 高的那条才有资格进影子期;t < 2 一律「看不出」。"
    )
    return "\n".join(out_lines) + "\n"


def run(codes_limit: int | None, out_path: Path, *, bar: int, regime_mode: str) -> dict[str, Any]:
    from src.db.pool import db_session

    t0 = time.time()
    ends = bar_ends(bar)
    events: list[dict[str, Any]] = []
    n_bars = 0
    days_all: set[_dt.date] = set()
    with db_session() as conn:
        regimes = regimes_1030(conn) if regime_mode == "1030" else _base._regimes(conn)
        codes = [
            r["code"]
            for r in conn.execute(
                "SELECT code FROM intraday_bars_daily WHERE granularity='1min' AND instrument_kind='stock' "
                "GROUP BY code HAVING count(DISTINCT trade_date) >= 200 ORDER BY code"
            ).fetchall()
        ]
        if codes_limit:
            codes = codes[:codes_limit]
        for idx, code in enumerate(codes, 1):
            drows = conn.execute(
                "SELECT trade_date, high, low, close FROM daily_quotes WHERE code=%s ORDER BY trade_date",
                (code,),
            ).fetchall()
            kdj = daily_kdj(drows)
            daily = _base._load_daily(conn, code)
            bars = conn.execute(
                "SELECT trade_date, bar_time, close FROM intraday_bars_daily "
                "WHERE code=%s AND granularity='1min' AND instrument_kind='stock' ORDER BY trade_date, bar_time",
                (code,),
            ).fetchall()
            n_bars += len(bars)
            hb, by_day_min = build_bars(bars, ends)
            days_all.update(by_day_min)
            macd_crosses(hb)
            events.extend(
                code_events(code, kdj, daily, hb, by_day_min, regimes, regime_mode=regime_mode)
            )
            if idx % 50 == 0:
                print(
                    f"  · {idx}/{len(codes)} codes · events={len(events)} · {time.time() - t0:.0f}s",
                    flush=True,
                )
    agg = aggregate(events)
    meta = {
        "codes": len(codes),
        "days": len(days_all),
        "bars": n_bars,
        "secs": time.time() - t0,
        "ts": _dt.datetime.now().isoformat(timespec="seconds"),
        "bar": bar,
        "regime": regime_mode,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_report(agg, meta), encoding="utf-8")
    print(f"=== bar={bar} regime={regime_mode} ===")
    for rule in RULES:
        for mode in MODES:
            st = agg[rule][mode]["全样本"]
            print(
                f"{rule:18s} {mode:10s} n={st['n']:6d} mean={st['mean_bp']:+7.1f}bp med={st['median_bp']:+7.1f} win={st['win']:.1%} t={st['t']:+.2f} → {_base.verdict(st)}"
            )
    return {"agg": agg, "meta": meta}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", type=int, default=None)
    ap.add_argument("--bar", type=int, default=60, choices=(15, 30, 60))
    ap.add_argument("--regime", default="close", choices=("close", "1030"))
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    out = a.out or (
        ROOT
        / "docs"
        / "audits"
        / f"RESULT-2026-09-24-intraday-t-kdj-macd{'' if (a.bar == 60 and a.regime == 'close') else f'-{a.bar}m-{a.regime}'}.md"
    )
    run(a.codes, out, bar=a.bar, regime_mode=a.regime)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
