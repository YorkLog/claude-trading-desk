"""日线级跨日做T 评估 · 全市场 · tushare `daily` 2019 起(2026-09-24 · 用户(略)提议的大样本检验).

## 它补的是 60 分钟那版补不了的两件事
1. **样本环境**:本地分钟线只有 2025-09 起一年;这里用 tushare 全市场日线 2019-01 起(2019 上涨 · 2020 疫情 · 2021~23 熊 · 2024-09 暴涨 · 2025~26),
   每条规则数十万次触发,能看「跨环境稳不稳」而不只是「有没有」。
2. **问的是日线本身**:通达信 KDJ 交易系统卖点(昨日 `CROSS(D,K) AND K>80`)/ 买点(`CROSS(K,D) AND K<20`)、J 极值、日线 MACD 金叉死叉,
   以及「KDJ 与 MACD 同向」,直接当**跨日 T** 的信号:信号日 D 收盘定,**D+1 开盘动作,D+2 开盘或 D+1 收盘反向**。有底仓 ⇒ 先卖后接回、先买后卖底仓都合法(T+1)。

## 判据
- 指标全按通达信公式:KDJ(9,3,3) `SMA(X,N,M)` = 无调整 EWM(alpha=M/N);MACD(12,26,9) EMA = 无调整 EWM(alpha=2/(N+1));每票前 40 根预热不出信号。
- 净收益(bp):卖出腿 `open1/exit − 1 − 11bp`;买入腿 `exit/open1 − 1 − 11bp`;`exit` 两档:D+2 开盘(`o2`)/ D+1 收盘(`c1`)。摩擦 11bp 与 09-05 一致。
- 可执行过滤:D+1 与 D+2 的 `pre_close` 必须等于前一日 `close`(跨除权日剔除)· D+1 / D+2 不是一字板(`high != low`)· 成交量 > 0。
- 分组:**信号日市场势**(沪深 300 当日 ±0.5% · 动作前已知)· D+1 市场势(只作诊断,动作时不知道)· 板块(主板 / 创业板 / 科创板 / 北交所)· 年份。
- 判「正」:全样本 **均值 > 0 且 t ≥ 2**;n 数十万时 t 很容易过 2,**读均值 bp 与中位,别只读 t**。
用法:`uv run python scripts/eval_daily_t_kdj_macd_tushare.py [--start 20190102] [--end 20260924] [--cache <parquet>] [--out <md>]`
首跑要从 tushare 拉全市场日线(约 1,900 个交易日 · 每日一调 · 常规数据不计总量),落 parquet 缓存;之后直接读缓存。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FRICTION = 0.0011
WARMUP = 40
FIELDS = "ts_code,trade_date,open,high,low,close,pre_close,vol,amount"


def pull_daily(start: str, end: str, cache: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    import tushare as ts

    from src.core.secrets import get_secret

    ts.set_token(get_secret("tushare_token"))
    pro = ts.pro_api()
    idx_cache = cache.with_name(cache.stem + "_idx300.parquet")
    if cache.exists() and idx_cache.exists():
        return pd.read_parquet(cache), pd.read_parquet(idx_cache)
    cal = pro.trade_cal(exchange="SSE", start_date=start, end_date=end, is_open="1")
    dates = sorted(cal["cal_date"].tolist())
    part_dir = cache.with_name(cache.stem + "_parts")
    part_dir.mkdir(parents=True, exist_ok=True)
    done = {p.stem for p in part_dir.glob("*.parquet")}
    todo = [d for d in dates if d not in done]
    print(f"  · dates={len(dates)} cached={len(done)} todo={len(todo)}", flush=True)
    t0 = time.time()

    def _one(d: str) -> tuple[str, int]:
        for attempt in range(4):
            try:
                df = pro.daily(trade_date=d, fields=FIELDS)
                if len(df):
                    df.to_parquet(part_dir / f"{d}.parquet")
                return d, len(df)
            except Exception as e:  # noqa: BLE001
                time.sleep(2.0 + 3.0 * attempt)
                err = str(e)[:80]
        print(f"  daily {d} failed: {err}", flush=True)
        return d, -1

    from concurrent.futures import ThreadPoolExecutor, as_completed

    n_ok = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(_one, d) for d in todo]
        for i, f in enumerate(as_completed(futs), 1):
            _, n = f.result()
            n_ok += n > 0
            if i % 100 == 0:
                print(f"  · {i}/{len(todo)} days · {time.time() - t0:.0f}s", flush=True)
    frames = [pd.read_parquet(p) for p in sorted(part_dir.glob("*.parquet"))]
    daily = pd.concat(frames, ignore_index=True)
    for c in ("open", "high", "low", "close", "pre_close", "vol", "amount"):
        daily[c] = daily[c].astype("float32")
    daily["ts_code"] = daily["ts_code"].astype("category")
    cache.parent.mkdir(parents=True, exist_ok=True)
    daily.to_parquet(cache)
    idx = pro.index_daily(
        ts_code="000300.SH", start_date=start, end_date=end, fields="trade_date,close,pre_close"
    )
    idx.to_parquet(idx_cache)
    return daily, idx


def _ewm(s: pd.Series, alpha: float) -> pd.Series:
    return s.ewm(alpha=alpha, adjust=False).mean()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["ts_code", "trade_date"]).reset_index(drop=True)
    g = df.groupby("ts_code", observed=True, sort=False)
    df["n_in_grp"] = g.cumcount()
    hh = g["high"].transform(lambda s: s.rolling(9, min_periods=1).max())
    ll = g["low"].transform(lambda s: s.rolling(9, min_periods=1).min())
    rng = (hh - ll).replace(0, np.nan)
    df["rsv"] = ((df["close"] - ll) / rng * 100).fillna(50.0)
    df["K"] = g["rsv"].transform(lambda s: _ewm(s, 1 / 3))
    df["D"] = df.groupby("ts_code", observed=True, sort=False)["K"].transform(
        lambda s: _ewm(s, 1 / 3)
    )
    df["J"] = 3 * df["K"] - 2 * df["D"]
    e12 = g["close"].transform(lambda s: _ewm(s, 2 / 13))
    e26 = g["close"].transform(lambda s: _ewm(s, 2 / 27))
    df["dif"] = e12 - e26
    df["dea"] = df.groupby("ts_code", observed=True, sort=False)["dif"].transform(
        lambda s: _ewm(s, 2 / 10)
    )
    g = df.groupby("ts_code", observed=True, sort=False)
    for col in ("K", "D", "dif", "dea"):
        df[f"{col}_p"] = g[col].shift(1)
    df["kdj_gold"] = (df["K"] > df["D"]) & (df["K_p"] <= df["D_p"])
    df["kdj_dead"] = (df["K"] < df["D"]) & (df["K_p"] >= df["D_p"])
    df["macd_gold"] = (df["dif"] > df["dea"]) & (df["dif_p"] <= df["dea_p"])
    df["macd_dead"] = (df["dif"] < df["dea"]) & (df["dif_p"] >= df["dea_p"])
    for k in (1, 2):
        for col in ("open", "close", "high", "low", "pre_close", "vol"):
            df[f"{col}{k}"] = g[col].shift(-k)
    df["date1"] = g["trade_date"].shift(-1)
    return df


def build_events(df: pd.DataFrame, regimes: dict[str, str]) -> pd.DataFrame:
    ok = (
        (df["n_in_grp"] >= WARMUP)
        & df["open1"].notna()
        & df["open2"].notna()
        & (np.abs(df["pre_close1"] / df["close"] - 1) < 1e-3)
        & (np.abs(df["pre_close2"] / df["close1"] - 1) < 1e-3)
        & (df["high1"] != df["low1"])
        & (df["high2"] != df["low2"])
        & (df["vol1"] > 0)
        & (df["vol2"] > 0)
    )
    d = df[ok].copy()
    d["reg_sig"] = d["trade_date"].map(regimes).fillna("中性")
    d["reg_act"] = d["date1"].map(regimes).fillna("中性")
    code = d["ts_code"].astype(str)
    d["board"] = np.select(
        [code.str.startswith("30"), code.str.startswith("68"), code.str.match(r"^(4|8|9)")],
        ["创业板", "科创板", "北交所"],
        default="主板",
    )
    d["year"] = d["trade_date"].str[:4]
    return d


RULES: dict[str, tuple[str, str]] = {
    "S_kdj_expert": ("sell", "通达信 KDJ 卖点:昨日死叉且 K>80"),
    "S_kdj_dead_any": ("sell", "日线 KDJ 死叉(不设阈值)"),
    "S_J_gt100": ("sell", "日线 J>100"),
    "S_macd_dead": ("sell", "日线 MACD 死叉"),
    "S_kdj_expert_macd_bear": ("sell", "KDJ 卖点 ∧ MACD 空头态(DIF<DEA)"),
    "B_kdj_expert": ("buy", "通达信 KDJ 买点:昨日金叉且 K<20"),
    "B_kdj_gold_any": ("buy", "日线 KDJ 金叉(不设阈值)"),
    "B_J_lt0": ("buy", "日线 J<0"),
    "B_macd_gold": ("buy", "日线 MACD 金叉"),
    "B_kdj_expert_macd_bull": ("buy", "KDJ 买点 ∧ MACD 多头态(DIF>DEA)"),
}


def rule_mask(d: pd.DataFrame, name: str) -> pd.Series:
    if name == "S_kdj_expert":
        return d["kdj_dead"] & (d["K"] > 80)
    if name == "S_kdj_dead_any":
        return d["kdj_dead"]
    if name == "S_J_gt100":
        return d["J"] > 100
    if name == "S_macd_dead":
        return d["macd_dead"]
    if name == "S_kdj_expert_macd_bear":
        return d["kdj_dead"] & (d["K"] > 80) & (d["dif"] < d["dea"])
    if name == "B_kdj_expert":
        return d["kdj_gold"] & (d["K"] < 20)
    if name == "B_kdj_gold_any":
        return d["kdj_gold"]
    if name == "B_J_lt0":
        return d["J"] < 0
    if name == "B_macd_gold":
        return d["macd_gold"]
    if name == "B_kdj_expert_macd_bull":
        return d["kdj_gold"] & (d["K"] < 20) & (d["dif"] > d["dea"])
    raise KeyError(name)


def stats(v: np.ndarray) -> dict[str, float]:
    n = int(v.size)
    if n == 0:
        return {
            "n": 0,
            "mean_bp": float("nan"),
            "median_bp": float("nan"),
            "win": float("nan"),
            "t": float("nan"),
        }
    mean = float(v.mean())
    sd = float(v.std(ddof=1)) if n > 1 else 0.0
    return {
        "n": n,
        "mean_bp": mean * 1e4,
        "median_bp": float(np.median(v)) * 1e4,
        "win": float((v > 0).mean()),
        "t": mean / (sd / math.sqrt(n)) if sd > 0 else float("nan"),
    }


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


def fmt(st: dict[str, float]) -> str:
    if not st["n"]:
        return "| 0 | — | — | — | — |"
    return f"| {st['n']:,} | {st['mean_bp']:+.1f} | {st['median_bp']:+.1f} | {st['win']:.1%} | {st['t']:.1f} |"


def run(start: str, end: str, cache: Path, out: Path) -> None:
    t0 = time.time()
    daily, idx = pull_daily(start, end, cache)
    print(
        f"daily rows={len(daily):,} codes={daily['ts_code'].nunique()} days={daily['trade_date'].nunique()} · {time.time() - t0:.0f}s",
        flush=True,
    )
    idx = idx.sort_values("trade_date")
    r = idx["close"] / idx["pre_close"] - 1
    regimes = dict(
        zip(
            idx["trade_date"],
            np.where(r >= 0.005, "强势", np.where(r <= -0.005, "弱势", "中性")),
            strict=False,
        )
    )
    df = add_indicators(daily)
    print(f"indicators done · {time.time() - t0:.0f}s", flush=True)
    ev = build_events(df, regimes)
    print(f"events base rows={len(ev):,} · {time.time() - t0:.0f}s", flush=True)

    out_lines: list[str] = []
    out_lines.append(
        "# RESULT · 日线级跨日做T · 通达信 KDJ / MACD 规则 · 全市场 2019 起(tushare daily)· 2026-09-24\n"
    )
    out_lines.append(
        f"> 判据见 `scripts/eval_daily_t_kdj_macd_tushare.py` 文件头。数据:{daily['ts_code'].nunique():,} 只 · "
        f"{daily['trade_date'].nunique():,} 个交易日({daily['trade_date'].min()} ~ {daily['trade_date'].max()})· {len(daily):,} 行日线 · "
        f"可执行事件底表 {len(ev):,} 行 · 生成 {_dt.datetime.now().isoformat(timespec='seconds')}。\n"
    )
    out_lines.append("## 结论:每条规则 × 两种反向时点(全样本)\n")
    out_lines.append("| 规则 | 反向 | n | 均值 bp | 中位 bp | 胜率 | t | 裁定 |")
    out_lines.append("|---|---|---:|---:|---:|---:|---:|---|")
    detail: list[str] = []
    summary: list[str] = []
    for name, (side, cn) in RULES.items():
        m = rule_mask(ev, name)
        sub = ev[m]
        for ex, col in (("D+2 开盘", "open2"), ("D+1 收盘", "close1")):
            if side == "sell":
                net = (sub["open1"] / sub[col] - 1 - FRICTION).to_numpy(dtype="float64")
            else:
                net = (sub[col] / sub["open1"] - 1 - FRICTION).to_numpy(dtype="float64")
            st = stats(net)
            out_lines.append(f"| {cn} | {ex} {fmt(st)} {verdict(st)} |")
            summary.append(
                f"{name:26s} {ex} n={st['n']:8,d} mean={st['mean_bp']:+7.1f}bp med={st['median_bp']:+7.1f} win={st['win']:.1%} t={st['t']:+.1f} → {verdict(st)}"
            )
            # 分组
            detail.append(f"### {cn} · 反向 {ex}\n")
            detail.append("| 组 | n | 均值 bp | 中位 bp | 胜率 | t |")
            detail.append("|---|---:|---:|---:|---:|---:|")
            groups: list[tuple[str, np.ndarray]] = [("全样本", net)]
            for lab in ("强势", "弱势", "中性"):
                groups.append((f"信号日{lab}(可用)", net[(sub["reg_sig"] == lab).to_numpy()]))
            for lab in ("强势", "弱势", "中性"):
                groups.append((f"D+1 {lab}(只诊断)", net[(sub["reg_act"] == lab).to_numpy()]))
            for lab in ("主板", "创业板", "科创板", "北交所"):
                groups.append((lab, net[(sub["board"] == lab).to_numpy()]))
            for y in sorted(sub["year"].unique()):
                groups.append((f"{y} 年", net[(sub["year"] == y).to_numpy()]))
            for lab, v in groups:
                detail.append(f"| {lab} {fmt(stats(v))}")
            detail.append("")
    out_lines.append("")
    out_lines.append("## 分组(只报不判 · 信号日市场势动作前已知,D+1 市场势动作时不知道)\n")
    out_lines.extend(detail)
    out_lines.append("## 口径限制(如实)\n")
    out_lines.append(
        "- 用的是未复权日线,跨除权日的事件已剔除;一字板日剔除;开盘价成交假设,不含冲击成本。"
    )
    out_lines.append(
        "- 日线 KDJ / MACD 用 EWM 从每票首日起算(通达信从更早历史算),前 40 根已剔除,残差在小数点后。"
    )
    out_lines.append("- 每票每日一条规则最多一次触发;规则之间不去重(同一天可同时触发多条)。")
    out_lines.append(
        "- 这是「跨日 T」的日线检验;60 分钟找点那版见 `RESULT-2026-09-24-intraday-t-kdj-macd.md`。"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print("\n".join(summary))
    print(f"written {out} · {time.time() - t0:.0f}s")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="20190102")
    ap.add_argument("--end", default="20260924")
    ap.add_argument(
        "--cache", type=Path, default=Path("var/research/tushare_daily_2019_2026.parquet")
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "docs" / "audits" / "RESULT-2026-09-24-daily-t-kdj-macd-tushare.md",
    )
    a = ap.parse_args()
    run(a.start, a.end, a.cache, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
