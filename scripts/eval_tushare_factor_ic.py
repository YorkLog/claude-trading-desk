"""tushare 两套因子的预测力检验(2026-09-24 · 用户:(略)).

## 判据
- 截面日:两年窗口内每月最后一个交易日(以本地 tushare 日线缓存 `var/research/tushare_daily_2024_2026.parquet` 为日历与价格源)。
- 因子源:① `factor_value`(因子库 · 每因子每日全市场一调 · ⚠️ 2026-09-24 真测 15000 档限 **1000 次/天**,全量 281 因子 × 23 截面要分七天跑)② `stk_factor_pro`(技术因子 · 每日全市场一调 · 取不复权 `_bfq` 列与基础列)。
- 前瞻收益:截面日收盘 → 之后第 5 / 20 个交易日收盘(未复权;跨除权用 `pre_close` 链核对,不一致的票该期剔除;停牌无行剔除)。
- IC = 截面 Spearman 秩相关(因子值 vs 前瞻收益);报 **IC 均值 · IC 标准差 · ICIR(均值/标准差)· IC>0 的月份占比 · 五分位多空(Q5−Q1)20 日收益均值**。
- 只报不判;|IC 均值| ≥ 0.03 且 ICIR ≥ 0.5 才算「值得看」,这是业界常用的粗线,不是拍板阈值。
- 与决策链的对应由人标(报告末尾按因子族分组):短期反转 / 动量 / 流动性 → 点火与派发读数;成长 / 质量 / 估值 → 十倍股筛选与 strata;波动 / Beta → 仓位与止损宽度。
用法:`uv run python scripts/eval_tushare_factor_ic.py [--months N] [--out docs/audits/RESULT-2026-09-24-tushare-factor-ic.md]`
"""

from __future__ import annotations

import argparse
import datetime as _dt
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CACHE = Path("var/research/tushare_daily_2024_2026.parquet")
HORIZONS = (5, 20)
TECH_EXCLUDE = {"ts_code", "trade_date"}


def month_ends(dates: list[str]) -> list[str]:
    out: list[str] = []
    for i, d in enumerate(dates):
        if i + 1 == len(dates) or dates[i + 1][:6] != d[:6]:
            out.append(d)
    return out


def forward_returns(
    daily: pd.DataFrame, dates: list[str], anchors: list[str]
) -> dict[str, pd.DataFrame]:
    """{anchor: DataFrame[ts_code, r5, r20]}(除权链断裂或缺行的票为 NaN)."""
    daily = daily[["ts_code", "trade_date", "close", "pre_close"]].copy()
    daily["ts_code"] = daily["ts_code"].astype(str)
    pos = {d: i for i, d in enumerate(dates)}
    piv_close = daily.pivot(index="trade_date", columns="ts_code", values="close").reindex(dates)
    piv_pre = daily.pivot(index="trade_date", columns="ts_code", values="pre_close").reindex(dates)
    # 除权链:每日 pre_close 与前一日 close 相对差 >0.1% 记断点
    prev_close = piv_close.shift(1)
    broken = (
        (piv_pre - prev_close).abs() / prev_close.abs().clip(lower=1e-9) > 1e-3
    ) | piv_close.isna()
    out: dict[str, pd.DataFrame] = {}
    for a in anchors:
        i = pos[a]
        rec: dict[str, Any] = {"ts_code": piv_close.columns}
        base = piv_close.iloc[i]
        for h in HORIZONS:
            j = i + h
            if j >= len(dates):
                rec[f"r{h}"] = np.full(len(base), np.nan)
                continue
            fut = piv_close.iloc[j]
            bad = broken.iloc[i + 1 : j + 1].any(axis=0)
            r = fut / base - 1
            r[bad] = np.nan
            rec[f"r{h}"] = r.to_numpy()
        out[a] = pd.DataFrame(rec)
    return out


def spearman(x: pd.Series, y: pd.Series) -> float:
    m = x.notna() & y.notna()
    if m.sum() < 200:
        return float("nan")
    return float(x[m].rank().corr(y[m].rank()))


def quintile_spread(x: pd.Series, y: pd.Series) -> float:
    m = x.notna() & y.notna()
    if m.sum() < 500:
        return float("nan")
    q = pd.qcut(x[m].rank(method="first"), 5, labels=False)
    g = y[m].groupby(q).mean()
    return float(g.iloc[-1] - g.iloc[0])


def run(months: int, out: Path, *, skip_lib: bool = False, lib_limit: int | None = None) -> None:
    import tushare as ts

    from src.core.secrets import get_secret

    ts.set_token(get_secret("tushare_token"))
    pro = ts.pro_api()
    t0 = time.time()
    daily = pd.read_parquet(CACHE)
    dates = sorted(daily["trade_date"].unique().tolist())
    anchors = [d for d in month_ends(dates) if dates.index(d) + 20 < len(dates)][-months:]
    print(f"anchors={len(anchors)} {anchors[0]}..{anchors[-1]}", flush=True)
    fwd = forward_returns(daily, dates, anchors)

    # ── 技术因子:每截面日一调 ──
    tech_rows: list[dict[str, Any]] = []
    tech_cols: list[str] | None = None
    for a in anchors:
        for _attempt in range(3):
            try:
                df = pro.stk_factor_pro(trade_date=a)
                break
            except Exception as e:  # noqa: BLE001
                time.sleep(3)
                df = None
                err = str(e)[:80]
        if df is None or not len(df):
            print(f"  stk_factor_pro {a} 无数据 {err if df is None else ''}", flush=True)
            continue
        cols = [
            c
            for c in df.columns
            if c not in TECH_EXCLUDE
            and (c.endswith("_bfq") or not any(c.endswith(s) for s in ("_hfq", "_qfq")))
        ]
        tech_cols = cols
        df = df[["ts_code"] + cols].merge(fwd[a], on="ts_code")
        for c in cols:
            x = pd.to_numeric(df[c], errors="coerce")
            rec = {"factor": c, "date": a, "src": "stk_factor_pro"}
            for h in HORIZONS:
                rec[f"ic{h}"] = spearman(x, df[f"r{h}"])
            rec["spread20"] = quintile_spread(x, df["r20"])
            tech_rows.append(rec)
        time.sleep(0.2)
    print(f"tech done · {len(tech_cols or [])} cols · {time.time() - t0:.0f}s", flush=True)

    # ── 因子库:每因子每截面日一调 ──
    fnames: list[str] = []
    jobs: list[tuple[str, str]] = []
    if not skip_lib:
        try:
            sample = pro.factor_value(ts_code="600519.SH", trade_date=anchors[-1])
            fnames = sorted(sample["factor_name"].unique().tolist()) if len(sample) else []
        except Exception as e:  # noqa: BLE001
            print(f"factor_value 不可用:{str(e)[:80]}", flush=True)
        print(f"factor_value names={len(fnames)}", flush=True)
        jobs = [(a, f) for a in anchors for f in fnames]
        if lib_limit:
            jobs = jobs[:lib_limit]

    def _one(job: tuple[str, str]) -> tuple[str, str, pd.DataFrame | None]:
        a, f = job
        for attempt in range(3):
            try:
                df = pro.factor_value(trade_date=a, factor_name=f, fields="ts_code,factor_value")
                return a, f, df
            except Exception:  # noqa: BLE001
                time.sleep(2 + 3 * attempt)
        return a, f, None

    lib_rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_one, j) for j in jobs]
        for i, fu in enumerate(as_completed(futs), 1):
            a, f, df = fu.result()
            if df is None or not len(df):
                continue
            df = df.merge(fwd[a], on="ts_code")
            x = pd.to_numeric(df["factor_value"], errors="coerce")
            rec = {"factor": f, "date": a, "src": "factor_value"}
            for h in HORIZONS:
                rec[f"ic{h}"] = spearman(x, df[f"r{h}"])
            rec["spread20"] = quintile_spread(x, df["r20"])
            lib_rows.append(rec)
            if i % 500 == 0:
                print(f"  · factor_value {i}/{len(jobs)} · {time.time() - t0:.0f}s", flush=True)
    print(f"lib done · {time.time() - t0:.0f}s", flush=True)

    allrows = pd.DataFrame(tech_rows + lib_rows)
    summ = (
        allrows.groupby(["src", "factor"])
        .agg(
            n=("ic20", lambda s: int(s.notna().sum())),
            ic5=("ic5", "mean"),
            ic20=("ic20", "mean"),
            ic20_std=("ic20", "std"),
            hit20=("ic20", lambda s: float((s.dropna() > 0).mean()) if s.notna().any() else np.nan),
            spread20=("spread20", "mean"),
        )
        .reset_index()
    )
    summ["icir20"] = summ["ic20"] / summ["ic20_std"]
    summ["abs_ic20"] = summ["ic20"].abs()
    summ = summ.sort_values("abs_ic20", ascending=False)
    out.parent.mkdir(parents=True, exist_ok=True)
    summ.to_csv(out.with_suffix(".csv"), index=False, encoding="utf-8-sig")

    out_lines: list[str] = []
    out_lines.append("# RESULT · tushare 两套因子的截面预测力(IC)· 全市场两年 · 2026-09-24\n")
    out_lines.append(
        f"> 判据见 `scripts/eval_tushare_factor_ic.py` 文件头。截面 {len(anchors)} 个月末({anchors[0]} ~ {anchors[-1]})· 全市场约 {daily['ts_code'].nunique():,} 只 · "
        f"技术因子 {len(tech_cols or [])} 列 · 因子库 {len(fnames)} 个 · 生成 {_dt.datetime.now().isoformat(timespec='seconds')} · 耗时 {time.time() - t0:.0f}s。全表 CSV 同名。\n"
    )
    out_lines.append(
        "> 读法:IC 为正 = 因子值越大未来收益越高;为负 = 反向(反转类因子天然为负)。**|IC20| ≥ 0.03 且 |ICIR| ≥ 0.5** 是值得看的粗线;hit20 = 20 日 IC 与均值同号的月份占比。\n"
    )
    good = summ[(summ["abs_ic20"] >= 0.03) & (summ["icir20"].abs() >= 0.5)]
    out_lines.append(f"## 1 · 过线的因子(|IC20| ≥ 0.03 ∧ |ICIR| ≥ 0.5 · 共 {len(good)} 个)\n")
    out_lines.append("| 源 | 因子 | 月数 | IC5 | IC20 | ICIR20 | 同号月占比 | Q5−Q1 20 日 |")
    out_lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for _, r in good.head(60).iterrows():
        out_lines.append(
            f"| {r.src} | `{r.factor}` | {r.n} | {r.ic5:+.3f} | {r.ic20:+.3f} | {r.icir20:+.2f} | {r.hit20:.0%} | {r.spread20 * 100:+.2f}% |"
        )
    out_lines.append("")
    out_lines.append("## 2 · |IC20| 前 40(不设 ICIR 线 · 看方向与稳定性)\n")
    out_lines.append("| 源 | 因子 | 月数 | IC5 | IC20 | ICIR20 | 同号月占比 | Q5−Q1 20 日 |")
    out_lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for _, r in summ.head(40).iterrows():
        out_lines.append(
            f"| {r.src} | `{r.factor}` | {r.n} | {r.ic5:+.3f} | {r.ic20:+.3f} | {r.icir20:+.2f} | {r.hit20:.0%} | {r.spread20 * 100:+.2f}% |"
        )
    out_lines.append("")
    out_lines.append("## 3 · 我们关心的几族(按名字归族 · 只列有数据的)\n")
    fam = {
        "短期反转 / 动量(点火 · 派发读数)": [
            "return_",
            "reversal",
            "mom",
            "roc_",
            "mtm_",
            "bias",
            "rsi_",
            "psy_",
            "updays",
            "downdays",
            "topdays",
            "lowdays",
            "kdj",
            "macd",
            "wr_",
            "cci_",
        ],
        "流动性 / 换手(拥挤 · 派发)": [
            "turnover",
            "amount",
            "avg_turnover",
            "volume",
            "vr_",
            "amount_ma",
            "liq",
        ],
        "成长 / 质量(十倍股 · strata)": [
            "yoy",
            "growth",
            "roe",
            "roa",
            "gpm",
            "npm",
            "opm",
            "eps",
            "np_",
            "quality",
            "cash",
            "asset",
        ],
        "估值(strata · 兑现)": [
            "earnings_to_price",
            "book_to_market",
            "pe",
            "pb",
            "ps",
            "dv_",
            "value",
            "ep_",
            "bp_",
        ],
        "波动 / Beta(仓位 · 止损宽度)": [
            "std",
            "beta",
            "atr_",
            "volatility",
            "sharpe",
            "boll",
            "swing",
        ],
    }
    for name, keys in fam.items():
        sub = summ[summ["factor"].str.lower().str.contains("|".join(keys), regex=True)].head(12)
        out_lines.append(f"### {name}\n")
        out_lines.append("| 源 | 因子 | IC5 | IC20 | ICIR20 | 同号月占比 | Q5−Q1 20 日 |")
        out_lines.append("|---|---|---:|---:|---:|---:|---:|")
        for _, r in sub.iterrows():
            out_lines.append(
                f"| {r.src} | `{r.factor}` | {r.ic5:+.3f} | {r.ic20:+.3f} | {r.icir20:+.2f} | {r.hit20:.0%} | {r.spread20 * 100:+.2f}% |"
            )
        out_lines.append("")
    out_lines.append("## 口径限制\n")
    out_lines.append(
        "- 两年 24 个月末截面,样本环境只有 2024-09 暴涨后的这一段;IC 的正负与大小在别的环境里可能不同。"
    )
    out_lines.append("- 未复权收益,跨除权日的票该期剔除;不含交易成本与可交易性(一字板 / 停牌)。")
    out_lines.append(
        "- IC 是截面排序相关,不是单票信号;它回答「全市场里这个因子排前的票之后是否更强」,不回答「这只票现在能不能买」。"
    )
    out.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print("\n".join(out_lines[:50]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "docs" / "audits" / "RESULT-2026-09-24-tushare-factor-ic.md",
    )
    ap.add_argument(
        "--skip-lib",
        action="store_true",
        help="只跑技术因子(因子库 factor_value 在 15000 档限 1000 次/天)",
    )
    ap.add_argument("--lib-limit", type=int, default=None)
    a = ap.parse_args()
    run(a.months, a.out, skip_lib=a.skip_lib, lib_limit=a.lib_limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
