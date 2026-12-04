"""日内做T · 量价指标作盘中触发(进与出都由指标定)· 与理论上限对照(2026-09-24 ·用户:(略)).

## 判据
数据:观察面 1 分钟线(≥200 个交易日的码 · 2025-09-10 起 · 509 只 · 约 2,870 万根)。5 / 15 分钟线由 1 分钟线聚合;
指标**跨日连续**计算(09:35 起就有值),前 40 根预热不出信号。摩擦 11bp。**每票每日每腿只算首触发**,触发窗 09:35 ~ 14:30,成交 = 触发 K 线收盘后 2 分钟那根 1 分钟线的收盘。
市场势 = 沪深 300 10:00 vs 前日 14:55(±0.5% 三档 · 盘中已知);触发早于 10:00 的信号归「未判」档。

腿(S = 有底仓先卖后接回 · B = 先买后卖底仓;每腿三种出场:**指标出场** / **指标出场 + 逆向 1% 止损** / 兜底 14:55):
| 腿 | 进场触发 | 指标出场 |
|---|---|---|
| S_vwap / B_vwap | 现价 ≥ 分时均价 × 1.015 / ≤ × 0.985 | 现价回到分时均价 |
| S_rsi1 / kdj1 / macd1 / boll1(1 分钟线原生)| 与下面同名 5 分规则相同,指标直接算在 1 分钟线上 | 同 |
| S_rsi5 / B_rsi5 | 5 分 RSI(14) > 80 / < 20 | RSI 回到 50 |
| S_kdj5 / B_kdj5 | 5 分 KDJ J > 100 / J < 0 | J 回到 50 |
| S_kdj15 / B_kdj15 | 15 分 KDJ J > 100 / J < 0 | J 回到 50 |
| S_macd5 / B_macd5 | 5 分 MACD 死叉 / 金叉 | 反向叉 |
| S_boll5 / B_boll5 | 5 分收盘 > 布林(20,2)上轨 / < 下轨 | 收盘回到中轨 |
| S_vol / B_vol | 5 分量 ≥ 前 12 根均量 × 3 且该根涨 ≥ +1% / 跌 ≤ −1% | 现价回到分时均价 |
净收益:S 腿 `sell/rebuy − 1 − 11bp`;B 腿 `sell/buy − 1 − 11bp`;指标出场未触发一律 14:55 兜底。

理论上限(每票日):10:00 之后完美高抛低吸一次能赚多少 —— S 侧 = max_{i<j}(p_i / p_j − 1),B 侧 = max_{i<j}(p_j / p_i − 1),报中位与均值;
指标腿的均值 ÷ 上限中位 = 「抓到几成」。判「正」= 均值 > 0 且 t ≥ 2。
用法:`uv run python scripts/eval_intraday_triggers.py [--codes N] [--out docs/audits/RESULT-2026-09-24-intraday-triggers.md]`
"""

from __future__ import annotations

# ruff: noqa: B023  # 闭包只在同一轮循环内使用,不逃逸
import argparse
import datetime as _dt
import importlib.util
import math
import sys
import time
from collections import defaultdict, deque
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
WARMUP = 40
T_OPEN = 9 * 60 + 30
T_1000 = 10 * 60
T_1455 = 14 * 60 + 55
TRIG_START = 9 * 60 + 35
TRIG_END = 14 * 60 + 30
NOON = 11 * 60 + 30
PM = 13 * 60
RULES = ["vwap", "rsi1", "kdj1", "macd1", "boll1", "rsi5", "kdj5", "kdj15", "macd5", "boll5", "vol"]
_RULE_CN = {
    "vwap": "分时均价偏离 ±1.5%",
    "rsi1": "1 分 RSI(14) 80 / 20",
    "kdj1": "1 分 KDJ J 100 / 0",
    "macd1": "1 分 MACD 死叉 / 金叉",
    "boll1": "1 分布林(20,2) 上轨 / 下轨",
    "rsi5": "5 分 RSI(14) 80 / 20",
    "kdj5": "5 分 KDJ J 100 / 0",
    "kdj15": "15 分 KDJ J 100 / 0",
    "macd5": "5 分 MACD 死叉 / 金叉",
    "boll5": "5 分布林(20,2) 上轨 / 下轨",
    "vol": "5 分放量 3× 且 ±1%",
}


def _minute(t: Any) -> int:
    if isinstance(t, _dt.time):
        return t.hour * 60 + t.minute
    s = str(t)
    return int(s[0:2]) * 60 + int(s[3:5])


def _f(v: Any) -> float:
    return float(v) if v is not None else float("nan")


def bar_end(m: int, n: int) -> int:
    """1 分钟 m 属于哪根 n 分钟线(按收盘分钟标)."""
    if m <= NOON:
        k = (m - T_OPEN + n - 1) // n
        return min(T_OPEN + k * n, NOON) if m > T_OPEN else T_OPEN + n
    k = (m - PM + n - 1) // n
    return min(PM + k * n, 15 * 60)


class Ind:
    """跨日连续的指标状态(每码一个)."""

    def __init__(self) -> None:
        self.n = 0
        self.k = self.d = 50.0
        self.hs: deque[float] = deque(maxlen=9)
        self.ls: deque[float] = deque(maxlen=9)
        self.e12: float | None = None
        self.e26: float | None = None
        self.dea: float | None = None
        self.prev_dif: float | None = None
        self.prev_dea: float | None = None
        self.ag: float | None = None
        self.al: float | None = None
        self.prev_c: float | None = None
        self.cl: deque[float] = deque(maxlen=20)
        self.vols: deque[float] = deque(maxlen=12)
        self.out: dict[str, Any] = {}

    def push(self, o: float, h: float, lo: float, c: float, v: float) -> dict[str, Any]:
        self.n += 1
        self.hs.append(h)
        self.ls.append(lo)
        hh, ll = max(self.hs), min(self.ls)
        rsv = 50.0 if hh == ll else (c - ll) / (hh - ll) * 100
        self.k = (rsv + 2 * self.k) / 3
        self.d = (self.k + 2 * self.d) / 3
        j = 3 * self.k - 2 * self.d
        self.e12 = c if self.e12 is None else (2 * c + 11 * self.e12) / 13
        self.e26 = c if self.e26 is None else (2 * c + 25 * self.e26) / 27
        dif = self.e12 - self.e26
        self.dea = dif if self.dea is None else (2 * dif + 8 * self.dea) / 10
        cross = None
        if self.prev_dif is not None and self.prev_dea is not None and self.n > WARMUP:
            if dif > self.dea and self.prev_dif <= self.prev_dea:
                cross = "gold"
            elif dif < self.dea and self.prev_dif >= self.prev_dea:
                cross = "dead"
        self.prev_dif, self.prev_dea = dif, self.dea
        # RSI(14) Wilder
        if self.prev_c is not None:
            ch = c - self.prev_c
            g, l_ = max(ch, 0.0), max(-ch, 0.0)
            if self.ag is None or self.al is None:
                self.ag, self.al = g, l_
            else:
                self.ag = (self.ag * 13 + g) / 14
                self.al = (self.al * 13 + l_) / 14
        self.prev_c = c
        rsi = (
            float("nan")
            if self.ag is None or self.al is None
            else (100.0 if self.al == 0 else 100 - 100 / (1 + self.ag / self.al))
        )
        self.cl.append(c)
        mid = sum(self.cl) / len(self.cl)
        sd = (
            math.sqrt(sum((x - mid) ** 2 for x in self.cl) / len(self.cl))
            if len(self.cl) == 20
            else float("nan")
        )
        vol_avg = sum(self.vols) / len(self.vols) if len(self.vols) == 12 else float("nan")
        self.vols.append(v)
        ready = self.n > WARMUP
        return {
            "j": j,
            "cross": cross,
            "rsi": rsi,
            "mid": mid,
            "up": mid + 2 * sd,
            "dn": mid - 2 * sd,
            "vol_avg": vol_avg,
            "v": v,
            "ret": (c / o - 1) if o else 0.0,
            "ready": ready,
        }


def regimes_1000(conn: Any) -> dict[_dt.date, str]:
    rows = conn.execute(
        "SELECT trade_date, bar_time, close FROM intraday_bars_daily WHERE code='000300.SH' AND granularity='1min' "
        "AND bar_time IN (%s, %s) ORDER BY trade_date, bar_time",
        (_dt.time(10, 0), _dt.time(14, 55)),
    ).fetchall()
    out: dict[_dt.date, str] = {}
    prev: float | None = None
    for r in rows:
        m = _minute(r["bar_time"])
        c = _f(r["close"])
        if m == T_1000 and prev:
            ret = c / prev - 1
            out[r["trade_date"]] = "强势" if ret >= 0.005 else ("弱势" if ret <= -0.005 else "中性")
        elif m == T_1455:
            prev = c
    return out


def run(codes_limit: int | None, out: Path) -> None:
    from src.db.pool import db_session

    t0 = time.time()
    ev: dict[tuple[str, str, str, str], list[float]] = defaultdict(
        list
    )  # (side, rule, exit, regime)
    oracle_s: list[float] = []
    oracle_b: list[float] = []
    n_days = 0
    with db_session() as conn:
        regs = regimes_1000(conn)
        codes = [
            r["code"]
            for r in conn.execute(
                "SELECT code FROM intraday_bars_daily WHERE granularity='1min' AND instrument_kind='stock' "
                "GROUP BY code HAVING count(DISTINCT trade_date) >= 200 ORDER BY code"
            ).fetchall()
        ]
        if codes_limit:
            codes = codes[:codes_limit]
        for ci, code in enumerate(codes, 1):
            bars = conn.execute(
                "SELECT trade_date, bar_time, open, high, low, close, volume, amount FROM intraday_bars_daily "
                "WHERE code=%s AND granularity='1min' AND instrument_kind='stock' ORDER BY trade_date, bar_time",
                (code,),
            ).fetchall()
            by_day: dict[_dt.date, list[dict[str, Any]]] = defaultdict(list)
            for b in bars:
                by_day[b["trade_date"]].append(b)
            ind1, ind5, ind15 = Ind(), Ind(), Ind()
            for d in sorted(by_day):
                rows = by_day[d]
                if len(rows) < 200:
                    continue
                n_days += 1
                reg_full = regs.get(d, "中性")
                # 1 分钟序列 + 分时均价
                mins: list[int] = []
                closes: dict[int, float] = {}
                vwap: dict[int, float] = {}
                cum_a = cum_v = 0.0
                for r in rows:
                    m = _minute(r["bar_time"])
                    c = _f(r["close"])
                    if math.isnan(c) or c <= 0:
                        continue
                    mins.append(m)
                    closes[m] = c
                    cum_a += _f(r["amount"]) if r["amount"] is not None else 0.0
                    cum_v += _f(r["volume"]) if r["volume"] is not None else 0.0
                    vwap[m] = cum_a / cum_v if cum_v > 0 else c
                p1455 = closes.get(T_1455)
                if p1455 is None:
                    continue
                # 理论上限(10:00 后)
                run_max: float | None = None
                run_min: float | None = None
                best_s = best_b = 0.0
                for m in mins:
                    if m < T_1000:
                        continue
                    c = closes[m]
                    if run_max is not None and run_min is not None:
                        best_s = max(best_s, run_max / c - 1)
                        best_b = max(best_b, c / run_min - 1)
                    run_max = c if run_max is None else max(run_max, c)
                    run_min = c if run_min is None else min(run_min, c)
                oracle_s.append(best_s)
                oracle_b.append(best_b)
                # 聚合 5 / 15 分钟线并逐根产指标
                sig1: dict[int, dict[str, Any]] = {}
                sig5: dict[int, dict[str, Any]] = {}
                sig15: dict[int, dict[str, Any]] = {}
                for n, ind, sig in ((1, ind1, sig1), (5, ind5, sig5), (15, ind15, sig15)):
                    cur: dict[str, Any] | None = None
                    for r in rows:
                        m = _minute(r["bar_time"])
                        c = _f(r["close"])
                        if math.isnan(c) or c <= 0:
                            continue
                        e = bar_end(m, n)
                        if cur is None or cur["e"] != e:
                            if cur is not None:
                                sig[cur["e"]] = ind.push(
                                    cur["o"], cur["h"], cur["l"], cur["c"], cur["v"]
                                )
                            cur = {
                                "e": e,
                                "o": _f(r["open"]) if r["open"] is not None else c,
                                "h": _f(r["high"]) if r["high"] is not None else c,
                                "l": _f(r["low"]) if r["low"] is not None else c,
                                "c": c,
                                "v": _f(r["volume"]) if r["volume"] is not None else 0.0,
                            }
                        else:
                            cur["h"] = max(cur["h"], _f(r["high"]) if r["high"] is not None else c)
                            cur["l"] = min(cur["l"], _f(r["low"]) if r["low"] is not None else c)
                            cur["c"] = c
                            cur["v"] += _f(r["volume"]) if r["volume"] is not None else 0.0
                    if cur is not None:
                        sig[cur["e"]] = ind.push(cur["o"], cur["h"], cur["l"], cur["c"], cur["v"])

                def px_after(m: int) -> tuple[int, float] | None:
                    for k in (m + 2, m + 3, m + 4, m + 5):
                        if k in closes:
                            return k, closes[k]
                    return None

                def regime_at(m: int) -> str:
                    return reg_full if m >= T_1000 else "未判"

                # ── 各腿:首触发 · 指标出场 / 14:55 出场 ──
                def trig_and_exit(
                    side: str,
                    rule: str,
                    entry_test,
                    exit_test,
                    series: dict[int, dict[str, Any]] | None,
                ) -> None:
                    ent = None
                    if series is None:  # 1 分钟级(vwap)
                        for m in mins:
                            if TRIG_START <= m <= TRIG_END and entry_test(m, None):
                                ent = m
                                break
                    else:
                        for e in sorted(series):
                            if (
                                TRIG_START <= e <= TRIG_END
                                and series[e]["ready"]
                                and entry_test(e, series[e])
                            ):
                                ent = e
                                break
                    if ent is None:
                        return
                    pa = px_after(ent)
                    if pa is None:
                        return
                    m_in, p_in = pa
                    # 指标出场(记分钟)
                    m_ind: int | None = None
                    p_ind: float = float(p1455)
                    if series is None:
                        for m in mins:
                            if m > m_in and m < T_1455 and exit_test(m, None):
                                m_ind, p_ind = m, closes[m]
                                break
                    else:
                        for e in sorted(series):
                            if e > m_in and e < T_1455 - 2 and exit_test(e, series[e]):
                                pa2 = px_after(e)
                                if pa2:
                                    m_ind, p_ind = pa2
                                break
                    # 止损 1%(逆向走 1% 立即出)
                    m_stop: int | None = None
                    p_stop: float = float(p1455)
                    for m in mins:
                        if m <= m_in or m >= T_1455:
                            continue
                        c = closes[m]
                        if (side == "S" and c >= p_in * 1.01) or (side == "B" and c <= p_in * 0.99):
                            m_stop, p_stop = m, c
                            break
                    if m_stop is not None and (m_ind is None or m_stop < m_ind):
                        p_ind_stop = p_stop
                    else:
                        p_ind_stop = p_ind
                    rg = regime_at(ent)
                    for ex, po in (
                        ("指标出场", p_ind),
                        ("指标出场+止损1%", p_ind_stop),
                        ("14:55", float(p1455)),
                    ):
                        net = (
                            (p_in / po - 1 - FRICTION)
                            if side == "S"
                            else (po / p_in - 1 - FRICTION)
                        )
                        ev[(side, rule, ex, rg)].append(net)

                trig_and_exit(
                    "S",
                    "vwap",
                    lambda m, _s: closes[m] >= vwap[m] * 1.015,
                    lambda m, _s: closes[m] <= vwap[m],
                    None,
                )
                trig_and_exit(
                    "B",
                    "vwap",
                    lambda m, _s: closes[m] <= vwap[m] * 0.985,
                    lambda m, _s: closes[m] >= vwap[m],
                    None,
                )
                trig_and_exit(
                    "S", "rsi1", lambda e, s: s["rsi"] > 80, lambda e, s: s["rsi"] < 50, sig1
                )
                trig_and_exit(
                    "B", "rsi1", lambda e, s: s["rsi"] < 20, lambda e, s: s["rsi"] > 50, sig1
                )
                trig_and_exit(
                    "S", "kdj1", lambda e, s: s["j"] > 100, lambda e, s: s["j"] < 50, sig1
                )
                trig_and_exit("B", "kdj1", lambda e, s: s["j"] < 0, lambda e, s: s["j"] > 50, sig1)
                trig_and_exit(
                    "S",
                    "macd1",
                    lambda e, s: s["cross"] == "dead",
                    lambda e, s: s["cross"] == "gold",
                    sig1,
                )
                trig_and_exit(
                    "B",
                    "macd1",
                    lambda e, s: s["cross"] == "gold",
                    lambda e, s: s["cross"] == "dead",
                    sig1,
                )
                trig_and_exit(
                    "S",
                    "boll1",
                    lambda e, s: not math.isnan(s["up"]) and closes.get(e, 0) > s["up"],
                    lambda e, s: closes.get(e, 1e9) <= s["mid"],
                    sig1,
                )
                trig_and_exit(
                    "B",
                    "boll1",
                    lambda e, s: not math.isnan(s["dn"]) and closes.get(e, 1e9) < s["dn"],
                    lambda e, s: closes.get(e, 0) >= s["mid"],
                    sig1,
                )
                trig_and_exit(
                    "S", "rsi5", lambda e, s: s["rsi"] > 80, lambda e, s: s["rsi"] < 50, sig5
                )
                trig_and_exit(
                    "B", "rsi5", lambda e, s: s["rsi"] < 20, lambda e, s: s["rsi"] > 50, sig5
                )
                trig_and_exit(
                    "S", "kdj5", lambda e, s: s["j"] > 100, lambda e, s: s["j"] < 50, sig5
                )
                trig_and_exit("B", "kdj5", lambda e, s: s["j"] < 0, lambda e, s: s["j"] > 50, sig5)
                trig_and_exit(
                    "S", "kdj15", lambda e, s: s["j"] > 100, lambda e, s: s["j"] < 50, sig15
                )
                trig_and_exit(
                    "B", "kdj15", lambda e, s: s["j"] < 0, lambda e, s: s["j"] > 50, sig15
                )
                trig_and_exit(
                    "S",
                    "macd5",
                    lambda e, s: s["cross"] == "dead",
                    lambda e, s: s["cross"] == "gold",
                    sig5,
                )
                trig_and_exit(
                    "B",
                    "macd5",
                    lambda e, s: s["cross"] == "gold",
                    lambda e, s: s["cross"] == "dead",
                    sig5,
                )
                trig_and_exit(
                    "S",
                    "boll5",
                    lambda e, s: not math.isnan(s["up"]) and closes.get(e, 0) > s["up"],
                    lambda e, s: closes.get(e, 1e9) <= s["mid"],
                    sig5,
                )
                trig_and_exit(
                    "B",
                    "boll5",
                    lambda e, s: not math.isnan(s["dn"]) and closes.get(e, 1e9) < s["dn"],
                    lambda e, s: closes.get(e, 0) >= s["mid"],
                    sig5,
                )
                trig_and_exit(
                    "S",
                    "vol",
                    lambda e, s: (
                        not math.isnan(s["vol_avg"])
                        and s["vol_avg"] > 0
                        and s["v"] >= 3 * s["vol_avg"]
                        and s["ret"] >= 0.01
                    ),
                    lambda e, s: closes.get(e, 1e9) <= vwap.get(e, 0),
                    sig5,
                )
                trig_and_exit(
                    "B",
                    "vol",
                    lambda e, s: (
                        not math.isnan(s["vol_avg"])
                        and s["vol_avg"] > 0
                        and s["v"] >= 3 * s["vol_avg"]
                        and s["ret"] <= -0.01
                    ),
                    lambda e, s: closes.get(e, 0) >= vwap.get(e, 1e9),
                    sig5,
                )
            if ci % 50 == 0:
                print(
                    f"  · {ci}/{len(codes)} · days={n_days:,} · {time.time() - t0:.0f}s", flush=True
                )

    out_lines: list[str] = []
    out_lines.append(
        "# RESULT · 日内做T · 量价指标作盘中触发(进出都由指标定)· 与理论上限对照 · 2026-09-24\n"
    )
    out_lines.append(
        f"> 判据见 `scripts/eval_intraday_triggers.py` 文件头。样本:{len(codes)} 只 · {n_days:,} 个票日 · 生成 {_dt.datetime.now().isoformat(timespec='seconds')} · 耗时 {time.time() - t0:.0f}s。\n"
    )

    def pct(v: list[float], q: float) -> float:
        s = sorted(v)
        return s[min(len(s) - 1, int(q * (len(s) - 1)))] if s else float("nan")

    out_lines.append("## 1 · 理论上限(每票日 10:00 后完美做一次)\n")
    out_lines.append("| 侧 | 中位 | 均值 | p25 | p75 |")
    out_lines.append("|---|---:|---:|---:|---:|")
    out_lines.append(
        f"| 先卖后接回(S) | {pct(oracle_s, 0.5) * 1e4:.0f}bp | {sum(oracle_s) / len(oracle_s) * 1e4:.0f}bp | {pct(oracle_s, 0.25) * 1e4:.0f}bp | {pct(oracle_s, 0.75) * 1e4:.0f}bp |"
    )
    out_lines.append(
        f"| 先买后卖(B) | {pct(oracle_b, 0.5) * 1e4:.0f}bp | {sum(oracle_b) / len(oracle_b) * 1e4:.0f}bp | {pct(oracle_b, 0.25) * 1e4:.0f}bp | {pct(oracle_b, 0.75) * 1e4:.0f}bp |"
    )
    out_lines.append("\n摩擦 11bp。上限是事后才知道的,任何实时规则只能抓到它的一部分。\n")
    out_lines.append("## 2 · 各腿全样本(两种出场)\n")
    out_lines.append("| 侧 | 腿 | 出场 | n | 均值 bp | 中位 bp | 胜率 | t | 抓到上限几成 | 裁定 |")
    out_lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---|")
    med_s, med_b = pct(oracle_s, 0.5), pct(oracle_b, 0.5)
    for side in ("S", "B"):
        for rule in RULES:
            for ex in ("指标出场", "指标出场+止损1%", "14:55"):
                v = [x for rg in ("强势", "弱势", "中性", "未判") for x in ev[(side, rule, ex, rg)]]
                st = _base._stats(v)
                cap = (
                    (st["mean_bp"] / 1e4) / (med_s if side == "S" else med_b)
                    if st["n"]
                    else float("nan")
                )
                out_lines.append(
                    f"| {side} | {_RULE_CN[rule]} | {ex} | {st['n']} | {st['mean_bp']:+.1f} | {st['median_bp']:+.1f} | {st['win']:.1%} | {st['t']:.2f} | {cap:+.0%} | {_base.verdict(st)} |"
                    if st["n"]
                    else f"| {side} | {_RULE_CN[rule]} | {ex} | 0 | — | — | — | — | — | 样本不足 |"
                )
    out_lines.append("")
    out_lines.append("## 3 · 按沪深 300 十点市场势分组(指标出场 · 只报不判)\n")
    out_lines.append(
        "| 侧 | 腿 | 强势 n / 均值 / t | 弱势 n / 均值 / t | 中性 n / 均值 / t | 10:00 前触发(未判)n / 均值 / t |"
    )
    out_lines.append("|---|---|---|---|---|---|")
    for side in ("S", "B"):
        for rule in RULES:
            cells = []
            for rg in ("强势", "弱势", "中性", "未判"):
                st = _base._stats(ev[(side, rule, "指标出场+止损1%", rg)])
                cells.append(
                    f"{st['n']} / {st['mean_bp']:+.0f} / {st['t']:.1f}" if st["n"] else "0 / — / —"
                )
            out_lines.append(f"| {side} | {_RULE_CN[rule]} | " + " | ".join(cells) + " |")
    out_lines.append("")
    out_lines.append("## 口径限制\n")
    out_lines.append(
        "- 指标跨日连续,所以 09:35 就有信号;09:30 到 10:00 触发的归「未判」档(市场势 10:00 才有)。"
    )
    out_lines.append(
        "- 首触发一次,不做回合叠加;出场只认「回到中线 / 反向叉 / 回到分时均价」这一种,没有止损腿。"
    )
    out_lines.append("- 上限用 1 分钟收盘价、事后全知,实盘不可达;用它只为量「指标抓到了几成」。")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print("\n".join(out_lines[:45]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", type=int, default=None)
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "docs" / "audits" / "RESULT-2026-09-24-intraday-triggers.md",
    )
    a = ap.parse_args()
    run(a.codes, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
