"""F4 · 市场级资金曲线「两机制」检验 —— 预注册执行(2026-08-15).

🔴 规则由 `docs/audits/PREREG-2026-08-15-F4-market-flow-two-mechanism.md` 事前写死
(commit 3a1efbb7 · 落盘早于任何 F4 计算)。本脚本只执行,不发明规则。

假设(用户 2026-08-13 提出 / 08-15 澄清):
- H1 弹药耗尽:10:30 前市场级累计净买入【水平高 ∧ 斜率转降】⇒ 下午回落
- H2 持续买入:10:30 前净买入【斜率为正】⇒ 后市偏涨

前三轮把它翻译错三次(买入→成交额 / 整体→单只 / 正相关→反向闸),
第四层是用一个线性相关去测两个机制 ⇒ 本次改用【水平 × 斜率】分桶 + 测机制中间环节 T3。

用法:
    uv run python scripts/prereg_f4_market_flow.py --index 000300.SH
"""

from __future__ import annotations

import argparse
import json
from typing import Any

import numpy as np
import pandas as pd

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

# ── 事前写死(预注册 §2/§4/§5)──────────────────────────────
DEFAULT_INDEX = "000300.SH"
GATE_TIME = "10:30:00"
MID_TIME = "10:00:00"
AM_END = "11:30:00"
PM_START = "13:00:00"
BASELINE_DAYS = 20  # 归一化基线:过去 20 个交易日同时段均值
TRAIN_FRAC = 0.60
N_PERM = 1000
MIN_BARS_PER_DAY = 200
MIN_CELL_N = 10  # §6-3 · n<10 的格子标「不可用」

_SQL = """
SELECT trade_date, bar_time, open, high, close, amount
FROM intraday_bars_daily
WHERE code = %(idx)s AND granularity = '1min'
ORDER BY trade_date, bar_time
"""


def build_daily(index_code: str) -> pd.DataFrame:
    """每交易日一行:签名净流入分段 + 三个目标."""
    with db_session() as conn:
        rows = [dict(r) for r in conn.execute(_SQL, {"idx": index_code}).fetchall()]
    df = pd.DataFrame(rows)
    df["bar_time"] = df["bar_time"].astype(str)
    for c in ("open", "high", "close", "amount"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    # 签名净流入(主口径):sign(close − open) × amount
    df["nf"] = np.sign(df["close"] - df["open"]) * df["amount"]

    out: list[dict[str, Any]] = []
    for d, g in df.groupby("trade_date", sort=True):
        if len(g) < MIN_BARS_PER_DAY:
            continue
        bt = g["bar_time"]
        seg_a = g.loc[bt <= MID_TIME, "nf"].sum() / 1e8  # 09:30→10:00 亿元
        seg_b = g.loc[(bt > MID_TIME) & (bt <= GATE_TIME), "nf"].sum() / 1e8  # 10:00→10:30
        nf_am = g.loc[bt <= AM_END, "nf"].sum() / 1e8
        nf_pm = g.loc[bt >= PM_START, "nf"].sum() / 1e8
        at_gate = g.loc[bt >= GATE_TIME]
        if at_gate.empty:
            continue
        px_gate = float(at_gate.iloc[0]["close"])
        px_last = float(g.iloc[-1]["close"])
        hi_idx = g["high"].astype(float).idxmax()
        hi_bt = str(g.loc[hi_idx, "bar_time"])
        out.append(
            {
                "trade_date": d,
                "L_raw": seg_a + seg_b,  # 10:30 前累计净流入(亿)
                "S_raw": seg_b - seg_a,  # 斜率:后半 30min − 前半 30min
                "nf_am": nf_am,
                "nf_pm": nf_pm,
                "T1": (px_last / px_gate - 1.0) * 100.0,  # 10:30→收盘 %
                "T2": int(hi_bt <= GATE_TIME),  # 当日高点在上午?
                "close": px_last,
            }
        )
    r = pd.DataFrame(out).sort_values("trade_date").reset_index(drop=True)
    # 归一化基线:过去 20 日 |L_raw| 均值(同一分母用于 L / S / T3 · 保持可比)
    base = r["L_raw"].abs().rolling(BASELINE_DAYS, min_periods=BASELINE_DAYS).mean().shift(1)
    r["base"] = base
    r["L"] = r["L_raw"] / base
    r["S"] = r["S_raw"] / base
    # T3 机制中间环节:下午净流入增量(归一化差 · ratio 会在分母近 0 时爆炸,故用差)
    r["T3"] = (r["nf_pm"] - r["nf_am"]) / base
    # 负对照:前一日全天收益(实测应不显著 · 若显著 = 流水线坏了)
    r["ctrl_prev_ret"] = r["close"].pct_change().shift(1) * 100.0
    return r.dropna(subset=["base", "L", "S", "T3"]).reset_index(drop=True)


def _perm_p(vals: np.ndarray, mask: np.ndarray, *, lower: bool) -> float:
    """按日置换:随机挑同样天数当目标格,1000 次 · lower=True 检下侧."""
    k = int(mask.sum())
    n = len(vals)
    if k == 0 or k == n:
        return 1.0
    d_real = vals[mask].mean() - vals[~mask].mean()
    rng = np.random.default_rng(20260815)
    null = np.empty(N_PERM)
    for i in range(N_PERM):
        sel = rng.permutation(n)[:k]
        m = np.zeros(n, dtype=bool)
        m[sel] = True
        null[i] = vals[m].mean() - vals[~m].mean()
    hits = (null <= d_real).sum() if lower else (null >= d_real).sum()
    return float(hits + 1) / (N_PERM + 1)


def _cell_report(df: pd.DataFrame, mask: np.ndarray, target: str, *, lower: bool) -> dict[str, Any]:
    v = df[target].to_numpy(dtype=float)
    if mask.sum() == 0 or (~mask).sum() == 0:
        return {"n": int(mask.sum()), "usable": False}
    return {
        "n": int(mask.sum()),
        "n_other": int((~mask).sum()),
        "mean_cell": round(float(v[mask].mean()), 4),
        "mean_other": round(float(v[~mask].mean()), 4),
        "diff": round(float(v[mask].mean() - v[~mask].mean()), 4),
        "p_perm": round(_perm_p(v, mask, lower=lower), 4),
        "usable": bool(mask.sum() >= MIN_CELL_N),
    }


def run(index_code: str) -> dict[str, Any]:
    r = build_daily(index_code)
    n_days = len(r)
    split_i = int(n_days * TRAIN_FRAC)
    split_at = r.loc[split_i, "trade_date"]
    train, hold = r.iloc[:split_i], r.iloc[split_i:]
    # L 分桶切点由【训练集】定,留出集沿用(§4)
    q1, q2 = train["L"].quantile([1 / 3, 2 / 3]).tolist()

    def band(x: pd.Series) -> pd.Series:
        return pd.cut(x, [-np.inf, q1, q2, np.inf], labels=["低", "中", "高"])

    out: dict[str, Any] = {
        "index": index_code,
        "n_days": n_days,
        "split_at": str(split_at),
        "L_cutpoints_from_train": [round(q1, 4), round(q2, 4)],
        "descriptive": {
            "L_raw_亿_median": round(float(r["L_raw"].median()), 1),
            "L_raw_亿_p90": round(float(r["L_raw"].quantile(0.9)), 1),
            "T2_rate_all": round(float(r["T2"].mean()), 4),
            "T1_mean_all": round(float(r["T1"].mean()), 4),
        },
    }

    for label, part in (("train", train), ("holdout", hold)):
        b = band(part["L"])
        s_down = part["S"] < 0
        h1 = ((b == "高") & s_down).to_numpy()
        res: dict[str, Any] = {
            "n": len(part),
            # H1 弹药耗尽:高 L × 降 S ⇒ T1 更低 / T2 更高 / T3 更低
            "H1_T1": _cell_report(part, h1, "T1", lower=True),
            "H1_T2": _cell_report(part, h1, "T2", lower=False),
            "H1_T3": _cell_report(part, h1, "T3", lower=True),
            # H2 持续买入:升 S ⇒ T1 更高
            "H2_T1": _cell_report(part, (~s_down).to_numpy(), "T1", lower=False),
            # 负对照:前一日收益高的那半 ⇒ T1 应无差异
            "NEGCTRL_T1": _cell_report(
                part,
                (part["ctrl_prev_ret"] > part["ctrl_prev_ret"].median()).to_numpy(),
                "T1",
                lower=False,
            ),
            "cells": {},
        }
        for lv in ("低", "中", "高"):
            for sd, sname in ((True, "降S"), (False, "升S")):
                m = ((b == lv) & (s_down == sd)).to_numpy()
                res["cells"][f"{lv}L×{sname}"] = {
                    "n": int(m.sum()),
                    "T1": round(float(part.loc[m, "T1"].mean()), 4) if m.sum() else None,
                    "T2": round(float(part.loc[m, "T2"].mean()), 4) if m.sum() else None,
                    "T3": round(float(part.loc[m, "T3"].mean()), 4) if m.sum() else None,
                }
        out[label] = res

    h = out["holdout"]
    p1 = h["H1_T1"]["diff"] < 0 if h["H1_T1"].get("usable") else False
    p2 = h["H1_T1"].get("p_perm", 1.0) < 0.05
    p3 = h["H1_T1"].get("usable", False)
    out["verdict_H1"] = (
        "SUPPORTED" if (p1 and p2 and p3) else ("UNUSABLE_low_n" if not p3 else "NOT_SUPPORTED")
    )
    h2 = h["H2_T1"]
    out["verdict_H2"] = (
        "SUPPORTED"
        if (h2.get("usable") and h2.get("diff", 0) > 0 and h2.get("p_perm", 1.0) < 0.05)
        else "NOT_SUPPORTED"
    )
    out["negctrl_ok"] = bool(h["NEGCTRL_T1"].get("p_perm", 0) >= 0.05)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default=DEFAULT_INDEX)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    result = run(args.index)
    txt = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    if args.out:
        from pathlib import Path

        Path(args.out).write_text(txt, encoding="utf-8")
    print(txt)
