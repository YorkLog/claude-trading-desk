"""F1 · 倒T「早盘宽基方向闸」区分力检验 —— 预注册留出集检验(2026-08-15).

🔴 **规则全部由 `docs/audits/PREREG-2026-08-15-daot-gate-holdout.md` 事前写死**(commit 32a3807a,
落盘早于任何收益计算)。本脚本只执行,不发明规则。**改本脚本的判据 = 破坏预注册,不许。**

上游:DEC-176(倒T 基线负期望 · 147 万股票-日)· 本检验只回答它留的那个口子 ——
「加闸只能减少笔数,不能把负数变正数,**除非闸真有区分力**」⇒ 这一个市场级日过滤器有没有?

实现取舍:**按交易日循环**(不是一条大 SQL)。理由 —— 已有索引是 `(trade_date, granularity)`,
按日取正好走它;内存有界(每日 ~6 万行);进度可见;且「日」本就是闸的作用单位。

用法:
    uv run python scripts/prereg_daot_gate_holdout.py                    # 主口径 000300.SH
    uv run python scripts/prereg_daot_gate_holdout.py --index 000905.SH  # 稳健性变体
"""

from __future__ import annotations

import argparse
import json
from datetime import date as date_type
from typing import Any

import numpy as np
import pandas as pd

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

# ── 事前写死(预注册 §5)· 改这些 = 破坏预注册 ──────────────────
TRIGGER_X_PP = [1.0, 1.5, 2.0, 3.0]
GATE_THETA_PCT = [0.2, 0.4, 0.6, 0.8, 1.0]  # 放行 ⟺ idx_ret30 < θ
TRAIN_FRAC = 0.60
N_PERMUTATIONS = 1000  # D2 · **按日置换**
MIN_HOLDOUT_TRADES = 100  # D4
MIN_T_STAT = 2.0  # D3
SELL_T0, SELL_T1 = "10:01:00", "14:30:00"  # 卖腿触发窗
GATE_TIME = "10:00:00"
MIN_BARS_PER_DAY = 200  # §3 剔除 1/2
DEFAULT_INDEX = "000300.SH"
INDEX_CODES = ("000300.SH", "000905.SH", "000852.SH", "399006.SZ", "000001.SH", "000688.SH")

_SQL_DAY = """
SELECT code, bar_time, open, close, high, low
FROM intraday_bars_daily
WHERE trade_date = %(d)s AND granularity = '1min'
ORDER BY code, bar_time
"""
_SQL_DAYS = """
SELECT DISTINCT trade_date FROM intraday_bars_daily
WHERE granularity = '1min' ORDER BY trade_date
"""
_SQL_U1 = "SELECT code FROM holdings UNION SELECT code FROM candidate_pool"


def _day_features(day_df: pd.DataFrame, index_code: str) -> pd.DataFrame | None:
    """单日 → 每只票一行:首触各触发距离的卖价 + 收盘价 + 当日指数早盘涨幅所需分量.

    返 None = 整日剔除(§3-2 指数缺数)。
    """
    idx = day_df[day_df["code"] == index_code]
    if len(idx) < MIN_BARS_PER_DAY:
        return None
    # 🔴 2026-08-15 修 bug:原写 iloc[0]["close"],与预注册 §2「open(09:30)」不符。
    # 全量对账证据(58,188 标的-日):09:30 那根 bar = 集合竞价单一成交价,open==close,
    # 所以 99.95% 的行两者等价 —— 但**缺 09:30 bar 的 27 行**(2026-08-12~14 · 9 只票)
    # 首 bar 变成 09:31(真实连续竞价分钟),两者差可达 1.45pp,与触发阈值同量级。
    # 那 27 行全在 F1 样本窗(止于 08-11)之外,故本次结果不受影响;修它是为了让代码
    # 符合预注册、且 F2 影子(实时)不会踩。
    idx_open = float(idx.iloc[0]["open"])
    idx_at_gate = idx[idx["bar_time"] >= GATE_TIME]
    if idx_at_gate.empty:
        return None
    idx_gate_px = float(idx_at_gate.iloc[0]["close"])
    idx_last = float(idx.iloc[-1]["close"])
    # 指数分钟涨幅序列(用于 rel_intraday)
    idx_ret = idx.set_index("bar_time")["close"].astype(float) / idx_open - 1.0

    stk = day_df[~day_df["code"].isin(INDEX_CODES)]
    rows: list[dict[str, Any]] = []
    for code, g in stk.groupby("code", sort=False):
        if len(g) < MIN_BARS_PER_DAY:  # §3-1 停牌/缺数
            continue
        hi, lo = float(g["high"].max()), float(g["low"].min())
        if hi <= lo:  # §3-3 一字板 · 不可交易
            continue
        stk_open = float(g.iloc[0]["open"])  # 同上 bug 修正 · 预注册 §2 要的是 open(09:30)
        if stk_open <= 0:
            continue
        w = g[(g["bar_time"] >= SELL_T0) & (g["bar_time"] <= SELL_T1)]
        if w.empty:
            continue
        # §3-4 卖腿不可成交:该根 bar 封死(high==low)不计
        tradable = w[w["high"].astype(float) > w["low"].astype(float)]
        if tradable.empty:
            continue
        rel_pp = (
            (tradable["close"].astype(float) / stk_open - 1.0)
            - tradable["bar_time"].map(idx_ret).astype(float)
        ) * 100.0
        rec: dict[str, Any] = {
            "code": code,
            "stk_last": float(g.iloc[-1]["close"]),
            "idx_gate_px": idx_gate_px,
            "idx_last": idx_last,
        }
        px = tradable["close"].astype(float).to_numpy()
        rp = rel_pp.to_numpy()
        for x in TRIGGER_X_PP:
            hit = np.flatnonzero(rp >= x)
            rec[f"px_{x}"] = float(px[hit[0]]) if hit.size else np.nan
        rows.append(rec)
    return pd.DataFrame(rows) if rows else None


def load_features(index_code: str) -> pd.DataFrame:
    with db_session() as conn:
        days = [r["trade_date"] for r in conn.execute(_SQL_DAYS).fetchall()]
        u1 = {str(r["code"]) for r in conn.execute(_SQL_U1).fetchall()}
        logger.info(f"交易日 {len(days)} 天 · U1 池 {len(u1)} 只 · 开始按日扫")
        out: list[pd.DataFrame] = []
        prev_idx_close: float | None = None
        prev_day: date_type | None = None
        for i, d in enumerate(days):
            rows = conn.execute(_SQL_DAY, {"d": d}).fetchall()
            if not rows:
                continue
            day_df = pd.DataFrame([dict(r) for r in rows])
            day_df["bar_time"] = day_df["bar_time"].astype(str)
            feat = _day_features(day_df, index_code)
            if feat is None:
                prev_idx_close, prev_day = None, d
                continue
            if prev_idx_close is not None and prev_day is not None:
                # 修正 A1:前收 = 该指数前一交易日最后一根 bar(daily_quotes 不含指数)
                feat["trade_date"] = d
                feat["idx_ret30_pct"] = (feat["idx_gate_px"] / prev_idx_close - 1.0) * 100.0
                out.append(feat)
            prev_idx_close = float(feat.iloc[0]["idx_last"])
            prev_day = d
            if (i + 1) % 40 == 0:
                logger.info(f"  ...{i + 1}/{len(days)} 日")
    df = pd.concat(out, ignore_index=True) if out else pd.DataFrame()
    if not df.empty:
        df["in_u1"] = df["code"].isin(u1)
    logger.info(f"特征表 rows={len(df)}")
    return df


def build_trades(df: pd.DataFrame, x_pp: float) -> pd.DataFrame:
    """ret_bp = (卖价 − 收盘买回价)/卖价 × 10000 · 正 = 倒T 赚(卖高买低)."""
    col = f"px_{x_pp}"
    t = df[df[col].notna()].copy()
    t["ret_bp"] = (t[col] - t["stk_last"]) / t[col] * 10000.0
    return t[["code", "trade_date", "ret_bp", "idx_ret30_pct"]]


def _tstat(a: np.ndarray) -> float:
    if len(a) < 2 or a.std(ddof=1) == 0:
        return 0.0
    return float(a.mean() / (a.std(ddof=1) / np.sqrt(len(a))))


def discriminative_power(trades: pd.DataFrame, theta: float, *, permute: bool) -> dict[str, Any]:
    """D1/D3/D4 + D2 按日随机闸对照(§6)· permute=False 用于训练集网格(省时)."""
    m = trades["idx_ret30_pct"] < theta
    passed = trades.loc[m, "ret_bp"].to_numpy(dtype=float)
    blocked = trades.loc[~m, "ret_bp"].to_numpy(dtype=float)
    if len(passed) == 0 or len(blocked) == 0:
        return {"D": None, "n_pass": int(len(passed)), "n_block": int(len(blocked))}
    d_real = float(passed.mean() - blocked.mean())
    res: dict[str, Any] = {
        "D": round(d_real, 2),
        "n_pass": int(len(passed)),
        "n_block": int(len(blocked)),
        "mean_pass": round(float(passed.mean()), 2),
        "mean_block": round(float(blocked.mean()), 2),
        "t_pass": round(_tstat(passed), 2),
        "win_pass": round(float((passed > 0).mean()), 4),
    }
    if not permute:
        return res
    # 🔴 D2 按【日】置换:闸作用在日层面。按笔置换会破坏同日相关性 → 零分布过窄 → 假显著
    day_key = trades["trade_date"].to_numpy()
    days = np.array(sorted(set(day_key.tolist())))
    k = len(set(trades.loc[m, "trade_date"].tolist()))
    ret = trades["ret_bp"].to_numpy(dtype=float)
    rng = np.random.default_rng(20260815)  # 固定种子 · 可复现
    null = np.empty(N_PERMUTATIONS)
    for i in range(N_PERMUTATIONS):
        sel = set(rng.choice(days, size=k, replace=False).tolist())
        mm = np.fromiter((d in sel for d in day_key), dtype=bool, count=len(day_key))
        null[i] = ret[mm].mean() - ret[~mm].mean() if mm.any() and (~mm).any() else 0.0
    res["p_perm"] = round(float((null >= d_real).sum() + 1) / (N_PERMUTATIONS + 1), 4)
    return res


def run(index_code: str) -> dict[str, Any]:
    df = load_features(index_code)
    if df.empty:
        return {"error": "empty_feature_table"}
    all_days = np.array(sorted(df["trade_date"].unique().tolist()))
    split_at = all_days[int(len(all_days) * TRAIN_FRAC)]
    logger.info(f"交易日 {len(all_days)} · 切分点 {split_at}")

    out: dict[str, Any] = {
        "index": index_code,
        "n_days": int(len(all_days)),
        "n_stock_days": int(len(df)),
        "split_at": str(split_at),
        "universes": {},
    }
    for uname, sub in (("U1_pool", df[df["in_u1"]]), ("U2_all", df)):
        grid: list[dict[str, Any]] = []
        for x in TRIGGER_X_PP:
            tr = build_trades(sub, x)
            tr_train = tr[tr["trade_date"] < split_at]
            for th in GATE_THETA_PCT:
                grid.append(
                    {"x_pp": x, "theta": th, **discriminative_power(tr_train, th, permute=False)}
                )
        cand = [g for g in grid if g["D"] is not None]
        best = max(cand, key=lambda g: g["D"]) if cand else None

        holdout: dict[str, Any] | None = None
        verdict = "no_train_candidate"
        if best is not None:
            tr = build_trades(sub, best["x_pp"])
            tr_hold = tr[tr["trade_date"] >= split_at]
            holdout = discriminative_power(tr_hold, best["theta"], permute=True)
            hb = tr_hold["ret_bp"].to_numpy(dtype=float)  # 无闸对照(辅助 · 非判据)
            holdout["nogate_mean"] = round(float(hb.mean()), 2) if len(hb) else None
            holdout["nogate_t"] = round(_tstat(hb), 2) if len(hb) else None
            holdout["nogate_n"] = int(len(hb))
            d1 = bool(holdout.get("D") is not None and holdout["D"] > 0)
            d2 = bool(holdout.get("p_perm") is not None and holdout["p_perm"] < 0.05)
            d3 = bool(holdout.get("t_pass", 0) >= MIN_T_STAT)
            d4 = bool(holdout.get("n_pass", 0) >= MIN_HOLDOUT_TRADES)
            holdout |= {"D1": d1, "D2": d2, "D3": d3, "D4": d4}
            verdict = (
                "DISCRIMINATIVE"
                if (d1 and d2 and d3 and d4)
                else ("INCONCLUSIVE_low_n" if not d4 else "NOT_DISCRIMINATIVE")
            )
        out["universes"][uname] = {
            "train_grid": grid,
            "train_best": best,
            "holdout": holdout,
            "verdict": verdict,
        }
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
        logger.info(f"结果写入 {args.out}")
    print(txt)
