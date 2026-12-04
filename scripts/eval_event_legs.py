"""做T 换代 · 三条事件腿在一年 1 分钟线上的预注册评估(DEC-218 追加拍板 ⑩-1 ① · 阶段 3 第 0 批 · 2026-09-05).

## 判据(写在文件头 · 预注册 `docs/audits/PREREG-2026-09-05-event-legs-intraday-t.md` 先于本脚本落笔 · 报告只引用)

数据面与评估脚本 `eval_intraday_t_rules.py` 同源:`intraday_bars_daily` 1 分钟线(403 只 · 2025-09-10 起)· 日线 `daily_quotes`
(昨收 / 市值)· 市场势 = `000300.SH` 当日 14:55 收 vs 前日。**首触发一次 / 每票每日 · 看到卡 2 分钟后动手(`t+2` 收盘成交)· 对照 = 持有到 14:55**。

| 腿 | 触发(全部机械 · 只用分钟 OHLCV + 昨收 + 涨停价) | 动作 | 净收益 |
|---|---|---|---|
| **E1 高开走弱** | 09:31 开盘价 ≥ 昨收 × (1 + `GAP_PCT`) ∧ 10:00 前某分钟收盘 < 开盘价 | `t+2` 卖 | `sell / close_1455 − 1 − 11bp` |
| **E2 冲高回落 + 量能峭峰** | 日内高 ≥ 昨收 × (1 + `SPIKE_PCT`)且高点所在 5 分钟成交量 ≥ `PEAK_MULT` × 此前 5 分钟成交量中位 ∧ 之后收盘 ≤ 高点 × (1 − `FADE_PCT`),`t ≤ 14:30` | `t+2` 卖 | 同上 |
| **E3 涨停开板未回封** | 触及涨停价后收盘 < 涨停价 × 0.995(炸板)∧ 随后 `RESEAL_WAIT_MIN` 分钟内无一分钟收盘 ≥ 涨停价 × 0.995 | 炸板 + 30 分钟处 `t+2` 卖 | 同上 |

摩擦 **11bp**(与 D5 / D 腿一致)。分组:强势 / 弱势 / 中性(沪深 300 ±0.5%)× 大盘 / 小盘(`mcap_yi` ≥ 300 亿)—— 只报不判。
**裁定**(每腿独立 · Bonferroni 三假设 ⇒ t 线 2.4):`SUPPORTED` = n ≥ 100 ∧ 均值 > 0 ∧ t ≥ 2.4 ∧ 均值 ≥ MDE;
`SUPPORTED_REVERSED` = n ≥ 100 ∧ 均值 < 0 ∧ t ≤ −2.4;`NOT_SUPPORTED` = |t| < 2.4 且 MDE ≤ 20bp(测得出但无效应);
`INCONCLUSIVE` = n < 100 或 MDE > 20bp(测不出)。MDE = 1.96 × σ / √n,σ 实测。
镜像检验:报每腿净收益与**当日**涨跌 ρ、与**次日**涨跌 ρ(ρ_day > 0.3 ∧ ρ_next < 0.05 ⇒ 同期镜像 · 只能当事实与否决型)。

用法:`uv run python scripts/eval_event_legs.py [--codes N] [--out docs/audits/RESULT-<日期>-event-legs.md]`
"""

from __future__ import annotations

import argparse
import datetime as _dt
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FRICTION = 0.0011
ACT_DELAY = 2
CLOSE_T = _dt.time(14, 55)
GAP_PCT = 0.05
GAP_DEADLINE = _dt.time(10, 0)
SPIKE_PCT = 0.03
FADE_PCT = 0.03
PEAK_MULT = 2.0
PEAK_WIN = 5
FADE_END = _dt.time(14, 30)
BLOWUP_BELOW = 0.995
RESEAL_WAIT_MIN = 30
BIG_CAP_YI = 300.0
MIN_N = 100
T_LINE = 2.4
MDE_LINE_BP = 20.0
LEGS = ("E1_gap_up_fail", "E2_spike_fade", "E3_blowup_no_reseal")
_LEG_CN = {
    "E1_gap_up_fail": "E1 高开 >5% 且 30 分钟内跌破开盘价 ⇒ 卖 vs 持有到 14:55",
    "E2_spike_fade": "E2 冲高 ≥3% 且量能峭峰后回落 ≥3% ⇒ 卖 vs 持有到 14:55",
    "E3_blowup_no_reseal": "E3 涨停炸板后 30 分钟未回封 ⇒ 卖 vs 持有到 14:55",
}


def limit_pct(code: str) -> float:
    if code.startswith(("30", "68")):
        return 0.20
    if code.startswith(("4", "8", "9")):
        return 0.30
    return 0.10


def _f(v: Any) -> float:
    return float(v) if v is not None else float("nan")


def day_events(
    times: list[_dt.time],
    o: list[float],
    h: list[float],
    lo: list[float],
    c: list[float],
    v: list[float],
    a: list[float],
    *,
    prev_close: float | None,
    next_close: float | None,
    limit_px: float | None,
) -> dict[str, dict[str, float]]:
    """一票一日的三条事件腿首触发 → {leg: {net, net_next?}} · 纯函数(只用分钟 OHLCV)."""
    n = len(c)
    out: dict[str, dict[str, float]] = {}
    if n < 40 or not prev_close or prev_close <= 0:
        return out
    try:
        i_close = max(i for i, t in enumerate(times) if t <= CLOSE_T)
    except ValueError:
        return out
    close_px = c[i_close]
    if not close_px or close_px <= 0:
        return out

    def _fill(i: int) -> float | None:
        j = i + ACT_DELAY
        return c[j] if j <= i_close else None

    def _net(i: int) -> dict[str, float] | None:
        px = _fill(i)
        if not px:
            return None
        d = {"net": px / close_px - 1.0 - FRICTION}
        if next_close:
            d["net_next"] = px / next_close - 1.0 - FRICTION
        return d

    # E1 高开走弱
    if o[0] >= prev_close * (1 + GAP_PCT):
        for i in range(n):
            if times[i] > GAP_DEADLINE:
                break
            if c[i] < o[0]:
                r = _net(i)
                if r:
                    out["E1_gap_up_fail"] = r
                break
    # E2 冲高回落 + 量能峭峰
    run_high = float("-inf")
    hi_i = -1
    hi_peak = False
    for i in range(n):
        if h[i] > run_high:
            run_high = h[i]
            hi_i = i
            if run_high >= prev_close * (1 + SPIKE_PCT) and i >= PEAK_WIN * 2:
                win = sum(v[i - PEAK_WIN + 1 : i + 1])
                prior = [sum(v[k : k + PEAK_WIN]) for k in range(0, i - PEAK_WIN + 1, PEAK_WIN)]
                prior = [p for p in prior if p > 0]
                if prior:
                    srt = sorted(prior)
                    med = srt[len(srt) // 2]
                    hi_peak = win >= PEAK_MULT * med
                else:
                    hi_peak = False
            else:
                hi_peak = False
        if hi_peak and i > hi_i and times[i] <= FADE_END and c[i] <= run_high * (1 - FADE_PCT):
            r = _net(i)
            if r:
                out["E2_spike_fade"] = r
            break
    # E3 涨停开板未回封
    if limit_px and limit_px > 0:
        thresh = limit_px * BLOWUP_BELOW
        touched = False
        for i in range(n):
            if h[i] >= limit_px - 1e-9:
                touched = True
            if touched and c[i] < thresh:
                # 炸板 @i · 之后 RESEAL_WAIT_MIN 分钟内有无回封
                j_end = min(n - 1, i + RESEAL_WAIT_MIN)
                resealed = any(c[k] >= thresh for k in range(i + 1, j_end + 1))
                if not resealed and j_end + ACT_DELAY <= i_close:
                    r = _net(j_end)
                    if r:
                        out["E3_blowup_no_reseal"] = r
                break
    return out


def _stats(vals: list[float]) -> dict[str, float]:
    n = len(vals)
    if n == 0:
        return {
            "n": 0,
            "mean_bp": float("nan"),
            "median_bp": float("nan"),
            "win": float("nan"),
            "t": float("nan"),
            "sd_bp": float("nan"),
            "mde_bp": float("nan"),
        }
    mean = sum(vals) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    srt = sorted(vals)
    med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2
    t = mean / (sd / math.sqrt(n)) if sd > 0 else float("nan")
    mde = 1.96 * sd / math.sqrt(n) if sd > 0 else float("nan")
    return {
        "n": n,
        "mean_bp": mean * 1e4,
        "median_bp": med * 1e4,
        "win": sum(1 for x in vals if x > 0) / n,
        "t": t,
        "sd_bp": sd * 1e4,
        "mde_bp": mde * 1e4,
    }


def ruling(st: dict[str, float]) -> str:
    """预注册判定表(§7)· 跑完不许改."""
    if (
        st["n"] < MIN_N
        or math.isnan(st["t"])
        or (not math.isnan(st["mde_bp"]) and st["mde_bp"] > MDE_LINE_BP)
    ):
        return "INCONCLUSIVE(测不出:n 或 MDE 不够)"
    if st["mean_bp"] > 0 and st["t"] >= T_LINE and st["mean_bp"] >= st["mde_bp"]:
        return "SUPPORTED"
    if st["mean_bp"] < 0 and st["t"] <= -T_LINE:
        return "SUPPORTED_REVERSED"
    return "NOT_SUPPORTED(测得出但无效应)"


def _corr(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 3:
        return float("nan")
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return float("nan")
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / math.sqrt(sxx * syy)


def aggregate(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for leg in LEGS:
        rows = [e for e in events if e["leg"] == leg]
        groups: dict[str, list[float]] = {"全样本": [e["net"] for e in rows]}
        for reg in ("强势", "弱势", "中性"):
            groups[reg] = [e["net"] for e in rows if e["regime"] == reg]
        for sz in ("大盘", "小盘"):
            groups[sz] = [e["net"] for e in rows if e["size"] == sz]
        groups["vs 次日 14:55"] = [e["net_next"] for e in rows if "net_next" in e]
        mirror = {
            "rho_day": _corr(
                [e["net"] for e in rows if e.get("ret_day") is not None],
                [e["ret_day"] for e in rows if e.get("ret_day") is not None],
            ),
            "rho_next": _corr(
                [e["net"] for e in rows if e.get("ret_next") is not None],
                [e["ret_next"] for e in rows if e.get("ret_next") is not None],
            ),
        }
        out[leg] = {"groups": {g: _stats(v) for g, v in groups.items()}, "mirror": mirror}
    return out


def render_report(agg: dict[str, Any], meta: dict[str, Any]) -> str:
    lines = [
        f"# RESULT · 三条事件腿预注册评估 · {meta['date']}",
        "",
        f"> 判据与摩擦见 `scripts/eval_event_legs.py` 文件头,预注册 `docs/audits/PREREG-2026-09-05-event-legs-intraday-t.md`(先于脚本落笔 · 跑完不改判据)。数据:{meta['codes']} 只 · {meta['days']} 个交易日 · {meta['bars']:,} 根分钟线 · 耗时 {meta['elapsed_s']:.0f}s · 生成 {meta['generated_at']}。",
        "",
        "## 裁定(每腿独立 · Bonferroni 三假设 t 线 2.4 · MDE 实测)",
        "",
    ]
    for leg in LEGS:
        g = agg[leg]["groups"]["全样本"]
        m = agg[leg]["mirror"]
        lines.append(
            f"- {_LEG_CN[leg]}:**{ruling(g)}** · n={g['n']} · 均值 {g['mean_bp']:+.1f}bp · 中位 {g['median_bp']:+.1f}bp · 胜率 {g['win']:.1%} · t={g['t']:.2f} · σ={g['sd_bp']:.0f}bp · MDE={g['mde_bp']:.1f}bp"
        )
        nx = agg[leg]["groups"]["vs 次日 14:55"]
        lines.append(
            f"  - 对照持有到次日 14:55:n={nx['n']} · 均值 {nx['mean_bp']:+.1f}bp · t={nx['t']:.2f}"
        )
        lines.append(
            f"  - 镜像检验:净收益与当日涨跌 ρ={m['rho_day']:.3f} · 与次日涨跌 ρ={m['rho_next']:.3f}"
            + (
                "(⚠️ 同期镜像形态 · 只能当事实与否决型)"
                if (
                    not math.isnan(m["rho_day"])
                    and m["rho_day"] > 0.3
                    and abs(m["rho_next"]) < 0.05
                )
                else ""
            )
        )
    lines += ["", "## 分组(只报不判 · 强弱势 = 沪深 300 当日 ±0.5% · 大盘 = mcap ≥ 300 亿)", ""]
    for leg in LEGS:
        lines += [
            f"### {_LEG_CN[leg]}",
            "",
            "| 组 | n | 均值 bp | 中位 bp | 胜率 | t |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for gname, st in agg[leg]["groups"].items():
            lines.append(
                f"| {gname} | {st['n']} | {st['mean_bp']:+.1f} | {st['median_bp']:+.1f} | {st['win']:.1%} | {st['t']:.2f} |"
            )
        lines.append("")
    lines += [
        "## 本判据无法区分的情况(铁律 42.2 · 与预注册 §3 同文)",
        "",
        "- 分钟线无买卖方向:E2 的「量能峭峰」是成交量代理,不是主动买卖;真读数腿上线后由读数表大单流水另评。",
        "- 首触发一次:同一天第二次冲高回落 / 第二次炸板不计,与影子期「一天多回合」口径不同 —— 本评估答的是「事件本身有没有信息」,不是回合数。",
        "- 单一 regime:样本只覆盖 2025-09 ~ 2026-09 一年;前后半年方向相反时全样本会抵消为零(分组表可见但不判)。",
        "- 涨停价按板别整数分位近似,ST / 新股窗口不单独处理;E3 的 30 分钟等待里若再触及但未收在阈值上,按「未回封」计。",
        "",
    ]
    return "\n".join(lines)


def _load_daily(conn: Any, code: str) -> dict[_dt.date, dict[str, float]]:
    rows = conn.execute(
        "SELECT trade_date, close, mcap_yi FROM daily_quotes WHERE code=%s ORDER BY trade_date",
        (code,),
    ).fetchall()
    out: dict[_dt.date, dict[str, float]] = {}
    prev_c: float | None = None
    for r in rows:
        cl = _f(r["close"])
        out[r["trade_date"]] = {
            "prev_close": prev_c if prev_c else float("nan"),
            "close": cl,
            "mcap": _f(r["mcap_yi"]),
        }
        prev_c = cl
    return out


def _regimes(conn: Any) -> dict[_dt.date, str]:
    rows = conn.execute(
        "SELECT trade_date, close FROM intraday_bars_daily WHERE code='000300.SH' AND bar_time=%s ORDER BY trade_date",
        (CLOSE_T,),
    ).fetchall()
    out: dict[_dt.date, str] = {}
    prev = None
    for r in rows:
        cl = _f(r["close"])
        if prev:
            ret = cl / prev - 1.0
            out[r["trade_date"]] = "强势" if ret >= 0.005 else ("弱势" if ret <= -0.005 else "中性")
        prev = cl
    return out


def run(codes_limit: int | None, out_path: Path) -> dict[str, Any]:
    import time

    from src.db.pool import db_session

    t0 = time.time()
    events: list[dict[str, Any]] = []
    n_bars = 0
    days_seen: set[_dt.date] = set()
    with db_session() as conn:
        regimes = _regimes(conn)
        codes = [
            str(r["code"])
            for r in conn.execute(
                "SELECT code, count(*) AS n FROM intraday_bars_daily WHERE instrument_kind='stock' AND granularity='1min' GROUP BY code ORDER BY code"
            ).fetchall()
        ]
        if codes_limit:
            codes = codes[:codes_limit]
        for k, code in enumerate(codes, 1):
            daily = _load_daily(conn, code)
            rows = conn.execute(
                "SELECT trade_date, bar_time, open, high, low, close, volume, amount FROM intraday_bars_daily WHERE code=%s AND granularity='1min' AND instrument_kind='stock' ORDER BY trade_date, bar_time",
                (code,),
            ).fetchall()
            n_bars += len(rows)
            by_day: dict[_dt.date, list[Any]] = {}
            for r in rows:
                by_day.setdefault(r["trade_date"], []).append(r)
            day_list = sorted(by_day)
            lp = limit_pct(code)
            for di, d in enumerate(day_list):
                dq = daily.get(d)
                if not dq or math.isnan(dq["prev_close"]):
                    continue
                bars = by_day[d]
                nxt = daily.get(day_list[di + 1]) if di + 1 < len(day_list) else None
                ev = day_events(
                    [r["bar_time"] for r in bars],
                    [_f(r["open"]) for r in bars],
                    [_f(r["high"]) for r in bars],
                    [_f(r["low"]) for r in bars],
                    [_f(r["close"]) for r in bars],
                    [_f(r["volume"]) for r in bars],
                    [_f(r["amount"]) for r in bars],
                    prev_close=dq["prev_close"],
                    next_close=(nxt["close"] if nxt else None),
                    limit_px=round(dq["prev_close"] * (1 + lp), 2),
                )
                if not ev:
                    continue
                days_seen.add(d)
                size = (
                    "大盘" if (not math.isnan(dq["mcap"]) and dq["mcap"] >= BIG_CAP_YI) else "小盘"
                )
                ret_day = dq["close"] / dq["prev_close"] - 1.0 if dq["close"] else None
                ret_next = (
                    (nxt["close"] / dq["close"] - 1.0)
                    if (nxt and dq["close"] and nxt["close"])
                    else None
                )
                for leg, e in ev.items():
                    events.append(
                        {
                            "leg": leg,
                            "code": code,
                            "date": d,
                            "regime": regimes.get(d, "中性"),
                            "size": size,
                            "ret_day": ret_day,
                            "ret_next": ret_next,
                            **e,
                        }
                    )
            if k % 25 == 0:
                print(
                    f"  {k}/{len(codes)} codes · events={len(events)} · {time.time() - t0:.0f}s",
                    flush=True,
                )
    agg = aggregate(events)
    meta = {
        "date": _dt.date.today().isoformat(),
        "codes": len(codes),
        "days": len(days_seen),
        "bars": n_bars,
        "elapsed_s": time.time() - t0,
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_report(agg, meta), encoding="utf-8")
    print(f"wrote {out_path} · events={len(events)} · {meta['elapsed_s']:.0f}s")
    return {"events": len(events), "agg": agg, "meta": meta}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", type=int, default=None, help="只跑前 N 只(冒烟)")
    ap.add_argument(
        "--out", default=f"docs/audits/RESULT-{_dt.date.today().isoformat()}-event-legs.md"
    )
    args = ap.parse_args()
    run(args.codes, ROOT / args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
