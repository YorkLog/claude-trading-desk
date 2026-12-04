"""做T 换代 步① · 在 `intraday_bars_daily` 一年 1 分钟线上评估两条腿 + ⑧-4 两条读数腿基线(DEC-218 D5 / ⑧-4 · 阶段 2 步 14).

## 判据(写在文件头 · 报告只引用不复制)

数据面:`intraday_bars_daily` `granularity='1min'` · `instrument_kind='stock'`(现查 403 只 · 2025-09-10 起 ~238 交易日 ·
09:31~15:00 每分钟一根);日线 `daily_quotes`(昨收 · ATR20 · `mcap_yi`);市场势 = `000300.SH` 当日分钟线末收 vs 前日末收。

四条规则(**首触发一次 / 每票每日** · 看到卡 **2 分钟后动手** = 用 `t+2` 那根的收盘成交 · 收盘一律取 **14:55** 那根,避开集合竞价):

| 腿 | 触发(全部机械 · 只用分钟 OHLCV) | 动作 | 对照 | 净收益 |
|---|---|---|---|---|
| **A 卖出接回**(D5 步①) | `t ∈ [10:00, 14:30]` ∧ 价创日内新高 ∧ **上涨分钟成交占比**(近 30 分钟)≤ 0.8 × 前 30 分钟 ∧ **上涨分钟成交额**(主动买入增量的代理)≤ 0.8 × 前 30 分钟 | `t+2` 卖 · 14:55 接回 | 持有不动 | `sell/rebuy − 1 − 11bp` |
| **B 买入卖出**(D5 步①) | `t ∈ [10:00, 14:30]` ∧ 价 ∈ `[VWAP − 2·ATR20, VWAP − 1·ATR20]` ∧ **下跌分钟成交占比**(近 30)≤ 0.8 × 前 30 | `t+2` 买 · 14:55 卖 | 不买 | `sell/buy − 1 − 11bp` |
| **C 读数腿:大单净卖 + 破均价 ⇒ 减半**(⑧-4) | `t ≥ 10:30` ∧ 价 < VWAP ∧ 上涨分钟成交占比(近 30)≤ 0.8 × 前 30(**大单净卖的代理** —— 分钟线无买卖方向) | `t+2` 卖一半 | 持有到收盘 | `0.5 × (sell/close_1455 − 1) − 0.5 × 11bp` |
| **D 读数腿:龙头炸板 ⇒ 当日兑现**(⑧-4) | 当日曾触及涨停价(按板块涨跌幅 10% / 20% / 30%)后**首次**收盘跌到涨停价 × 0.995 以下(= 炸板) | `t+2` 卖 | 持有到当日 14:55 / 持有到**次日** 14:55(原 expiry 的代理) | `sell/close − 1 − 11bp` |

摩擦:**11bp**(一买一卖合计 · 与 DEC-218 D5 一致)。分组:**强势 / 弱势 / 中性**(沪深 300 当日 ≥ +0.5% / ≤ −0.5% / 其间)× **大盘 / 小盘**(`mcap_yi` ≥ 300 亿)。
判「正」:全样本 **均值 > 0 且 t ≥ 2**(t = 均值 / (标准差 / √n));分组只报不判。**为负的那条不进 spec 示例**,词汇表照扩(⑧-4)。

## 口径限制(如实)

- 分钟线**没有买卖方向**:「主动买入增量」「大单净卖」都用上涨分钟成交额 / 占比的变化做代理;真读数腿上线后由 `intraday_readings_5min`(大单流水)接管。
- 只算**首触发**;不做仓位、不做滑点分布;涨停价按整数分位四舍五入,ST / 新股首日不单独处理(它们在 403 只里极少)。
- 结果是**方向**不是精度:n 大、t 高的那条才有资格进步②;t < 2 一律「看不出」。

用法:`uv run python scripts/eval_intraday_t_rules.py [--codes N] [--out docs/audits/RESULT-<日期>-intraday-t-rules.md]`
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
WINDOW = 30
DECAY = 0.8
ACT_DELAY = 2
CLOSE_T = _dt.time(14, 55)
T_START = _dt.time(10, 0)
T_END = _dt.time(14, 30)
T_C_START = _dt.time(10, 30)
BIG_CAP_YI = 300.0
RULES = ("A_sell_rebuy", "B_buy_sell", "C_bignet_below_vwap_half", "D_blowup_sell")


def limit_pct(code: str) -> float:
    if code.startswith(("30", "68")):
        return 0.20
    if code.startswith(("4", "8", "9")):
        return 0.30
    return 0.10


def _f(v: Any) -> float:
    return float(v) if v is not None else float("nan")


# ══ 纯函数 · 一票一日 ═══════════════════════════════════════════════════════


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
    atr: float | None,
    next_close: float | None = None,
) -> dict[str, dict[str, float]]:
    """一票一日的四条规则首触发 → {rule: {net, net_next?}}(bp 口径的 net 为小数)· 纯函数."""
    n = len(c)
    out: dict[str, dict[str, float]] = {}
    if n < WINDOW * 2 + ACT_DELAY + 1:
        return out
    try:
        i_close = max(i for i, t in enumerate(times) if t <= CLOSE_T)
    except ValueError:
        return out
    close_px = c[i_close]
    if not close_px or close_px <= 0:
        return out
    cum_pv = 0.0
    cum_v = 0.0
    vwap = [0.0] * n
    up = [0] * n
    down = [0] * n
    for i in range(n):
        cum_pv += c[i] * v[i]
        cum_v += v[i]
        vwap[i] = cum_pv / cum_v if cum_v > 0 else c[i]
        ref = c[i - 1] if i > 0 else o[i]
        up[i] = 1 if c[i] > ref else 0
        down[i] = 1 if c[i] < ref else 0

    def _share(flag: list[int], end: int, w: int) -> tuple[float, float]:
        """(占比, 成交额) · 窗口 [end-w, end)"""
        s = max(0, end - w)
        vol = sum(v[s:end])
        amt_flag = sum(a[k] for k in range(s, end) if flag[k])
        vol_flag = sum(v[k] for k in range(s, end) if flag[k])
        return (vol_flag / vol if vol > 0 else 0.0), amt_flag

    run_high = float("-inf")
    a_done = b_done = c_done = d_done = False
    lim_px = round(prev_close * (1 + limit_pct_holder[0]), 2) if prev_close else None
    touched = False
    for i in range(n):
        t = times[i]
        run_high = max(run_high, h[i])
        if i + ACT_DELAY >= n or i + ACT_DELAY > i_close:
            continue
        act_px = c[i + ACT_DELAY]
        if act_px <= 0:
            continue
        # D · 炸板(与时段无关)
        if lim_px and not d_done:
            if h[i] >= lim_px - 0.005:
                touched = True
            if touched and c[i] < lim_px * 0.995:
                d_done = True
                ev = {"net": act_px / close_px - 1.0 - FRICTION}
                if next_close and next_close > 0:
                    ev["net_next"] = act_px / next_close - 1.0 - FRICTION
                out["D_blowup_sell"] = ev
        if i < WINDOW * 2:
            continue
        if not (T_START <= t <= T_END) and not (t >= T_C_START):
            continue
        up_now, upamt_now = _share(up, i + 1, WINDOW)
        up_prev, upamt_prev = _share(up, i + 1 - WINDOW, WINDOW)
        up_decay = up_prev > 0 and up_now <= DECAY * up_prev
        amt_decay = upamt_prev > 0 and upamt_now <= DECAY * upamt_prev
        if T_START <= t <= T_END:
            # A · 新高 ∧ 上涨占比衰减 ∧ 上涨成交额衰减
            if not a_done and c[i] >= run_high and up_decay and amt_decay:
                a_done = True
                out["A_sell_rebuy"] = {"net": act_px / close_px - 1.0 - FRICTION}
            # B · 价落 VWAP − 1~2 ATR ∧ 下跌占比衰减
            if not b_done and atr and atr > 0:
                lo_b, hi_b = vwap[i] - 2.0 * atr, vwap[i] - 1.0 * atr
                if lo_b <= c[i] <= hi_b:
                    dn_now, _ = _share(down, i + 1, WINDOW)
                    dn_prev, _ = _share(down, i + 1 - WINDOW, WINDOW)
                    if dn_prev > 0 and dn_now <= DECAY * dn_prev:
                        b_done = True
                        out["B_buy_sell"] = {"net": close_px / act_px - 1.0 - FRICTION}
        # C · 10:30 后 · 破均价 ∧ 买盘衰减(大单净卖代理)⇒ 减半 vs 持有
        if not c_done and t >= T_C_START and c[i] < vwap[i] and up_decay:
            c_done = True
            out["C_bignet_below_vwap_half"] = {
                "net": 0.5 * (act_px / close_px - 1.0) - 0.5 * FRICTION
            }
    return out


limit_pct_holder = [0.10]  # 由调用方按 code 设置(纯函数签名不变 · 单线程)


# ══ 聚合 ═══════════════════════════════════════════════════════════════════


def _stats(vals: list[float]) -> dict[str, float]:
    n = len(vals)
    if n == 0:
        return {
            "n": 0,
            "mean_bp": float("nan"),
            "median_bp": float("nan"),
            "win": float("nan"),
            "t": float("nan"),
        }
    mean = sum(vals) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    srt = sorted(vals)
    med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2
    t = mean / (sd / math.sqrt(n)) if sd > 0 else float("nan")
    return {
        "n": n,
        "mean_bp": mean * 1e4,
        "median_bp": med * 1e4,
        "win": sum(1 for x in vals if x > 0) / n,
        "t": t,
    }


def aggregate(events: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, float]]]:
    """events: [{rule, net, regime, size, net_next?}] → {rule: {group: stats}}."""
    out: dict[str, dict[str, dict[str, float]]] = {}
    for rule in RULES:
        rows = [e for e in events if e["rule"] == rule]
        groups: dict[str, list[float]] = {"全样本": [e["net"] for e in rows]}
        for reg in ("强势", "弱势", "中性"):
            groups[reg] = [e["net"] for e in rows if e["regime"] == reg]
        for sz in ("大盘", "小盘"):
            groups[sz] = [e["net"] for e in rows if e["size"] == sz]
        if rule == "D_blowup_sell":
            groups["vs 次日收盘"] = [e["net_next"] for e in rows if "net_next" in e]
        out[rule] = {g: _stats(v) for g, v in groups.items()}
    return out


def verdict(st: dict[str, float]) -> str:
    if st["n"] < 30:
        return "样本不足"
    if math.isnan(st["t"]):
        return "看不出"
    if st["mean_bp"] > 0 and st["t"] >= 2:
        return "**正**"
    if st["mean_bp"] < 0 and st["t"] <= -2:
        return "**负**"
    return "看不出(|t|<2)"


_RULE_CN = {
    "A_sell_rebuy": "A 卖出接回腿(新高 ∧ 买盘衰减 ⇒ 卖 · 14:55 接回)",
    "B_buy_sell": "B 买入卖出腿(VWAP −1~2 ATR ∧ 卖压衰减 ⇒ 买 · 14:55 卖)",
    "C_bignet_below_vwap_half": "C 读数腿基线:大单净卖(代理)+ 破均价 ⇒ 减半 vs 持有到收盘",
    "D_blowup_sell": "D 读数腿基线:龙头炸板 ⇒ 当日兑现 vs 持有到收盘 / 次日",
}


def render_report(agg: dict[str, Any], meta: dict[str, Any]) -> str:
    lines = [
        f"# RESULT · 做T 换代 步① 两条腿 + ⑧-4 两条读数腿基线 · {meta['date']}",
        "",
        f"> 判据与摩擦见 `scripts/eval_intraday_t_rules.py` 文件头(唯一全文 · 本报告只引用)。"
        f"数据:{meta['codes']} 只 · {meta['days']} 个交易日 · {meta['bars']:,} 根分钟线 · "
        f"耗时 {meta['elapsed_s']:.0f}s · 生成 {meta['generated_at']}。",
        "",
        "## 结论(D5 步②「正的才上线」· ⑧-4「为负的那条不进 spec 示例」)",
        "",
    ]
    for rule in RULES:
        st = agg[rule]["全样本"]
        lines.append(
            f"- {_RULE_CN[rule]}:{verdict(st)} · n={st['n']} · 均值 {st['mean_bp']:+.1f}bp · 中位 {st['median_bp']:+.1f}bp · 胜率 {st['win'] * 100:.1f}% · t={st['t']:.2f}"
        )
    d_next = agg["D_blowup_sell"].get("vs 次日收盘")
    if d_next and d_next["n"]:
        lines.append(
            f"  - D 对照「持有到次日 14:55」(原 expiry 代理):{verdict(d_next)} · n={d_next['n']} · 均值 {d_next['mean_bp']:+.1f}bp · t={d_next['t']:.2f}"
        )
    lines += ["", "## 分组(只报不判 · 强弱势 = 沪深 300 当日 ±0.5% · 大盘 = mcap ≥ 300 亿)", ""]
    for rule in RULES:
        lines += [
            f"### {_RULE_CN[rule]}",
            "",
            "| 组 | n | 均值 bp | 中位 bp | 胜率 | t |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for g, st in agg[rule].items():
            lines.append(
                f"| {g} | {st['n']} | {st['mean_bp']:+.1f} | {st['median_bp']:+.1f} | "
                f"{st['win'] * 100:.1f}% | {st['t']:.2f} |"
                if st["n"]
                else f"| {g} | 0 | — | — | — | — |"
            )
        lines.append("")
    lines += [
        "## 口径限制(与文件头一致 · 读结论前先读这段)",
        "",
        "- 分钟线无买卖方向:「主动买入增量」「大单净卖」均为上涨分钟成交额 / 占比的**代理**;真读数腿由 `intraday_readings_5min` 大单流水接管后另评。",
        "- 首触发一次 / 每票每日;看到卡 2 分钟后动手;收盘取 14:55;摩擦 11bp 合计;不做仓位与滑点分布。",
        "- 判「正」= 全样本均值 > 0 且 t ≥ 2;分组只报不判;t 在 (−2, 2) 一律「看不出」。",
        "",
        f"_generated_at={meta['generated_at']}_",
    ]
    return "\n".join(lines)


# ══ 取数与主流程 ═══════════════════════════════════════════════════════════


def _load_daily(conn: Any, code: str) -> dict[_dt.date, dict[str, float]]:
    rows = conn.execute(
        "SELECT trade_date, high, low, close, mcap_yi FROM daily_quotes WHERE code=%s ORDER BY trade_date",
        (code,),
    ).fetchall()
    out: dict[_dt.date, dict[str, float]] = {}
    trs: list[float] = []
    prev_c: float | None = None
    for r in rows:
        hi, lo, cl = _f(r["high"]), _f(r["low"]), _f(r["close"])
        tr = max(hi - lo, abs(hi - prev_c) if prev_c else 0.0, abs(lo - prev_c) if prev_c else 0.0)
        trs.append(tr)
        atr = sum(trs[-20:]) / len(trs[-20:]) if len(trs) >= 5 else float("nan")
        out[r["trade_date"]] = {
            "prev_close": prev_c if prev_c else float("nan"),
            "atr": atr,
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
        c = _f(r["close"])
        if prev:
            ret = c / prev - 1.0
            out[r["trade_date"]] = "强势" if ret >= 0.005 else ("弱势" if ret <= -0.005 else "中性")
        prev = c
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
                "SELECT trade_date, bar_time, open, high, low, close, volume, amount FROM intraday_bars_daily "
                "WHERE code=%s AND granularity='1min' AND instrument_kind='stock' ORDER BY trade_date, bar_time",
                (code,),
            ).fetchall()
            n_bars += len(rows)
            by_day: dict[_dt.date, list[Any]] = {}
            for r in rows:
                by_day.setdefault(r["trade_date"], []).append(r)
            day_list = sorted(by_day)
            limit_pct_holder[0] = limit_pct(code)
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
                    atr=None if math.isnan(dq["atr"]) else dq["atr"],
                    next_close=(nxt["close"] if nxt else None),
                )
                if not ev:
                    continue
                days_seen.add(d)
                size = (
                    "大盘" if (not math.isnan(dq["mcap"]) and dq["mcap"] >= BIG_CAP_YI) else "小盘"
                )
                for rule, e in ev.items():
                    events.append(
                        {
                            "rule": rule,
                            "code": code,
                            "date": d,
                            "regime": regimes.get(d, "中性"),
                            "size": size,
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
        "--out",
        default=f"docs/audits/RESULT-{_dt.date.today().isoformat()}-intraday-t-rules.md",
    )
    args = ap.parse_args()
    run(args.codes, ROOT / args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
