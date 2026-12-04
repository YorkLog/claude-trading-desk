"""日内路径结构 · 做T 的「物理前提」统计(2026-09-24 · 回答「做T 到底有多少空间、高低点几点出现」).

## 它回答什么(不产判断 · 只给先验)
在观察面 1 分钟线(≥200 个交易日的码 · 2025-09-10 起)上逐票逐日算:
1. **日内振幅** `(高−低)/昨收`:分位与「≥1% / 2% / 3%」的天数占比 —— 做T 一来一回摩擦 11bp,振幅不到 1% 的日子结构上没肉;
2. **高点 / 低点几点出现**:按 30 分钟桶统计全天最高价 / 最低价落在哪个时段,以及「先高后低」占比;
3. **两条时点基线**(与指标无关 · 只看开盘 30 分钟):
   - T1 早盘冲高卖:10:00 价 ≥ 昨收 × (1+1.5%) ⇒ 10:02 卖 · 14:55 接回,净 = `sell/rebuy − 1 − 11bp`;
   - T2 早盘急跌买:10:00 价 ≤ 昨收 × (1−1.5%) ⇒ 10:02 买 · 14:55 卖底仓,净 = `sell/buy − 1 − 11bp`;
   分组:沪深 300 **10:00** 时点涨跌(动作前已知)· 全天涨跌(只诊断)。
判「正」同 09-05:均值 > 0 且 t ≥ 2。
用法:`uv run python scripts/eval_intraday_path_structure.py [--codes N] [--out docs/audits/RESULT-2026-09-24-intraday-path-structure.md]`
"""

from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import math
import sys
import time
from collections import Counter, defaultdict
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
T_1000 = 10 * 60
T_1002 = 10 * 60 + 2
T_1455 = 14 * 60 + 55
SURGE = 0.015
BUCKETS = [
    (570, 600, "09:30-10:00"),
    (600, 630, "10:00-10:30"),
    (630, 660, "10:30-11:00"),
    (660, 690, "11:00-11:30"),
    (780, 810, "13:00-13:30"),
    (810, 840, "13:30-14:00"),
    (840, 870, "14:00-14:30"),
    (870, 900, "14:30-15:00"),
]


def _minute(t: Any) -> int:
    if isinstance(t, _dt.time):
        return t.hour * 60 + t.minute
    s = str(t)
    return int(s[0:2]) * 60 + int(s[3:5])


def _bucket(m: int) -> str:
    for lo, hi, lab in BUCKETS:
        if lo < m <= hi or (lo == 570 and m <= 600):
            return lab
    return "其他"


def _f(v: Any) -> float:
    return float(v) if v is not None else float("nan")


def _px(day: dict[int, float], m: int) -> float | None:
    for k in (m, m + 1, m + 2, m + 3):
        if k in day:
            return day[k]
    return None


def index_1000(conn: Any) -> dict[_dt.date, str]:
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


def pct(v: list[float], q: float) -> float:
    if not v:
        return float("nan")
    s = sorted(v)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return s[i]


def run(codes_limit: int | None, out: Path) -> None:
    from src.db.pool import db_session

    t0 = time.time()
    ranges: list[float] = []
    hi_b: Counter[str] = Counter()
    lo_b: Counter[str] = Counter()
    hi_first = 0
    n_days = 0
    ev: dict[str, list[dict[str, Any]]] = defaultdict(list)
    cond_close: list[float] = []  # 冲高日 · 10:00 → 14:55 的走势
    cond_drop: list[float] = []
    with db_session() as conn:
        reg_close = _base._regimes(conn)
        reg_1000 = index_1000(conn)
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
                "SELECT trade_date, bar_time, high, low, close FROM intraday_bars_daily "
                "WHERE code=%s AND granularity='1min' AND instrument_kind='stock' ORDER BY trade_date, bar_time",
                (code,),
            ).fetchall()
            by_day: dict[_dt.date, list[dict[str, Any]]] = defaultdict(list)
            for b in bars:
                by_day[b["trade_date"]].append(b)
            prev_close: float | None = None
            for d in sorted(by_day):
                rows = by_day[d]
                closes = {
                    _minute(r["bar_time"]): _f(r["close"]) for r in rows if r["close"] is not None
                }
                if len(rows) < 200 or prev_close is None or prev_close <= 0:
                    prev_close = _f(rows[-1]["close"]) if rows else prev_close
                    continue
                hi = max(rows, key=lambda r: _f(r["high"]))
                lo = min(rows, key=lambda r: _f(r["low"]))
                hv, lv = _f(hi["high"]), _f(lo["low"])
                if math.isnan(hv) or math.isnan(lv):
                    prev_close = _f(rows[-1]["close"])
                    continue
                n_days += 1
                ranges.append((hv - lv) / prev_close)
                th, tl = _minute(hi["bar_time"]), _minute(lo["bar_time"])
                hi_b[_bucket(th)] += 1
                lo_b[_bucket(tl)] += 1
                hi_first += th < tl
                p1000, p1002, p1455 = _px(closes, T_1000), _px(closes, T_1002), closes.get(T_1455)
                if p1000 and p1002 and p1455:
                    r1000 = p1000 / prev_close - 1
                    base = {
                        "reg_1000": reg_1000.get(d, "中性"),
                        "reg_close": reg_close.get(d, "中性"),
                        "d": d,
                        "code": code,
                    }
                    if r1000 >= SURGE:
                        ev["T1_surge_sell"].append({**base, "net": p1002 / p1455 - 1 - FRICTION})
                        cond_close.append(p1455 / p1000 - 1)
                    elif r1000 <= -SURGE:
                        ev["T2_drop_buy"].append({**base, "net": p1455 / p1002 - 1 - FRICTION})
                        cond_drop.append(p1455 / p1000 - 1)
                prev_close = _f(rows[-1]["close"])
            if ci % 100 == 0:
                print(
                    f"  · {ci}/{len(codes)} · days={n_days:,} · {time.time() - t0:.0f}s", flush=True
                )

    out_lines: list[str] = []
    out_lines.append("# RESULT · 日内路径结构 · 做T 的物理前提 · 观察面 1 分钟线 · 2026-09-24\n")
    out_lines.append(
        f"> 判据见 `scripts/eval_intraday_path_structure.py` 文件头。样本:{len(codes)} 只 · {n_days:,} 个票日 · 生成 {_dt.datetime.now().isoformat(timespec='seconds')} · 耗时 {time.time() - t0:.0f}s。\n"
    )
    out_lines.append("## 1 · 日内振幅(高−低)/昨收\n")
    out_lines.append("| 分位 | 值 |")
    out_lines.append("|---|---:|")
    for q, lab in ((0.25, "p25"), (0.5, "中位"), (0.75, "p75"), (0.9, "p90")):
        out_lines.append(f"| {lab} | {pct(ranges, q):.2%} |")
    for thr in (0.01, 0.02, 0.03, 0.05):
        out_lines.append(
            f"| 振幅 ≥ {thr:.0%} 的票日占比 | {sum(1 for r in ranges if r >= thr) / max(1, len(ranges)):.1%} |"
        )
    out_lines.append("")
    out_lines.append("## 2 · 全天最高价 / 最低价出现的时段(票日占比)\n")
    out_lines.append("| 时段 | 最高价落在此段 | 最低价落在此段 |")
    out_lines.append("|---|---:|---:|")
    for _, _, lab in BUCKETS:
        out_lines.append(
            f"| {lab} | {hi_b[lab] / max(1, n_days):.1%} | {lo_b[lab] / max(1, n_days):.1%} |"
        )
    out_lines.append(
        f"\n先出最高价再出最低价(先高后低)的票日占比:**{hi_first / max(1, n_days):.1%}**。\n"
    )
    out_lines.append("## 3 · 两条时点基线(与指标无关)\n")
    out_lines.append("| 基线 | 分组 | n | 均值 bp | 中位 bp | 胜率 | t | 裁定 |")
    out_lines.append("|---|---|---:|---:|---:|---:|---:|---|")
    names = {
        "T1_surge_sell": "T1 早盘冲高 ≥1.5% ⇒ 10:02 卖 · 14:55 接回",
        "T2_drop_buy": "T2 早盘急跌 ≥1.5% ⇒ 10:02 买 · 14:55 卖底仓",
    }
    for key, cn in names.items():
        rows = ev.get(key, [])
        groups = [("全样本", [e["net"] for e in rows])]
        for lab in ("强势", "弱势", "中性"):
            groups.append(
                (f"沪深300@10:00 {lab}(可用)", [e["net"] for e in rows if e["reg_1000"] == lab])
            )
        for lab in ("强势", "弱势", "中性"):
            groups.append(
                (f"全天 {lab}(只诊断)", [e["net"] for e in rows if e["reg_close"] == lab])
            )
        for lab, v in groups:
            st = _base._stats(v)
            if st["n"]:
                out_lines.append(
                    f"| {cn} | {lab} | {st['n']} | {st['mean_bp']:+.1f} | {st['median_bp']:+.1f} | {st['win']:.1%} | {st['t']:.2f} | {_base.verdict(st)} |"
                )
            else:
                out_lines.append(f"| {cn} | {lab} | 0 | — | — | — | — | 样本不足 |")
    if cond_close:
        out_lines.append(
            f"\n冲高日(10:00 ≥ +1.5%)从 10:00 到 14:55 的走势:均值 {sum(cond_close) / len(cond_close) * 1e4:+.1f}bp · 中位 {pct(cond_close, 0.5) * 1e4:+.1f}bp · n={len(cond_close)}。"
        )
    if cond_drop:
        out_lines.append(
            f"急跌日(10:00 ≤ −1.5%)从 10:00 到 14:55 的走势:均值 {sum(cond_drop) / len(cond_drop) * 1e4:+.1f}bp · 中位 {pct(cond_drop, 0.5) * 1e4:+.1f}bp · n={len(cond_drop)}。\n"
        )
    out_lines.append("## 口径限制\n")
    out_lines.append("- 观察面(持仓 ∪ 候选池 ∪ armed 腿 ∪ 覆盖宇宙)不是全市场;2025-09 起一年。")
    out_lines.append("- 高低点时段按 1 分钟线的 high / low 所在分钟;同价取先出现的分钟。")
    out_lines.append("- 基线只算 10:00 一个时点、1.5% 一个阈值,不做参数扫描,避免挖数据。")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print("\n".join(out_lines[:40]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", type=int, default=None)
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "docs" / "audits" / "RESULT-2026-09-24-intraday-path-structure.md",
    )
    a = ap.parse_args()
    run(a.codes, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
