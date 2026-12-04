"""融资 kill 侧效应的 beta / 市值 中性化复验(2026-08-18 · `pending_work #181`).

>> **判据事前写死在 `docs/audits/PREREG-2026-08-18-margin-kill-side-beta-neutral.md`,
   跑完不许改**(铁律 44 反向条款)。本脚本只负责算,不负责定判据。

复验对象 = 2026-08-17 阶段3 增补跑出的**唯一一个显著资金流效应**:
候选池面 `P(t20超额 < −10%)` 融资净买 46.30% vs 净卖 38.82%(Δ=+7.48pp · p=5.5e-06),
当时标为「线索不是结论」,因为**未做 beta 中性化** —— 融资标的天然高 beta,
效应可能只是波动率的代理。

铁律 44 三行(全文见 PREREG §0):
- 对谁    = 曾进过 `candidate_pool` 的票(主口径)+ 全部两融标的(稳健口径)
- 干什么  = kill / 风险侧 `P(t20超额 < −10%)`,非对称损失,**不开仓**
- 和什么一起 = 在 beta / 市值 / 行业**之上**的增量

只用 numpy + pandas(红线 1:不引入新重型依赖)· logistic 用 IRLS 自实现 ·
p 值走 `math.erfc`(正态与 chi2(1) 都够)。

用法:uv run python scripts/probe_margin_kill_beta_neutral.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.db.pool import db_session  # noqa: E402

# Windows 控制台默认 GBK,而本脚本输出含 R² / Δ 等字符 —— 不重配会在打印时炸,
# 而那时统计已经算完了(白跑一遍)。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FWD = 20  # t20 视界(交易日)
BAD_THRESHOLD = -10.0  # 「踩雷」= t20 超额 < −10pp
BETA_WIN = 60  # beta / vol 滚动窗(交易日)
ALPHA_BONF = 0.05 / 3  # 三假设 Bonferroni(PREREG §6)
MIN_INCR_R2 = 0.003  # A2 增量 R² 门(PREREG §1)

_SQL = """
SELECT m.trade_date,
       m.code,
       (m.rzmre - m.rzche)          AS net_margin,
       b.circ_mv_yi,
       q.close,
       s.industry
  FROM margin_detail_daily m
  JOIN daily_quotes q       ON q.code = m.code AND q.trade_date = m.trade_date
  LEFT JOIN daily_basic_daily b ON b.code = m.code AND b.trade_date = m.trade_date
  LEFT JOIN stocks s        ON s.code = m.code
 WHERE m.rzmre IS NOT NULL AND m.rzche IS NOT NULL AND q.close > 0
"""

_BENCH_SQL = (
    "SELECT trade_date, close FROM benchmark_quotes WHERE code='000300' ORDER BY trade_date"
)
_POOL_SQL = "SELECT DISTINCT code FROM candidate_pool"


# ════════════════════ 统计工具(numpy/math 自实现 · 无 scipy) ════════════════════


def _norm_sf(z: float) -> float:
    """标准正态上尾 P(Z > z)"""
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def two_prop_z(x1: int, n1: int, x2: int, n2: int) -> tuple[float, float, float]:
    """双样本比例差 z 检验 → (Δ_pp, z, 双尾 p)"""
    if n1 == 0 or n2 == 0:
        return (float("nan"), float("nan"), float("nan"))
    p1, p2 = x1 / n1, x2 / n2
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return ((p1 - p2) * 100, float("nan"), float("nan"))
    z = (p1 - p2) / se
    return ((p1 - p2) * 100, z, 2 * _norm_sf(abs(z)))


def mde_two_prop(base_rate: float, n1: int, n2: int, alpha: float, power: float = 0.8) -> float:
    """双样本比例差最小可检出效应(pp)· >> 基率必须实测传入,不许猜(铁律 42.1)"""
    if n1 == 0 or n2 == 0:
        return float("nan")
    z_a = _z_from_tail(alpha / 2)
    z_b = _z_from_tail(1 - power)
    v = base_rate * (1 - base_rate) * (1 / n1 + 1 / n2)
    return (z_a + z_b) * math.sqrt(v) * 100


def _z_from_tail(tail: float) -> float:
    """P(Z > z) = tail 的 z(二分 · 够精度)"""
    lo, hi = 0.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if _norm_sf(mid) > tail:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def logistic_irls(xm: np.ndarray, y: np.ndarray, iters: int = 40) -> tuple[np.ndarray, float]:
    """IRLS logistic → (beta, 对数似然)· X 已含截距列"""
    n, k = xm.shape
    b: np.ndarray = np.zeros(k)
    ll = -np.inf
    for _ in range(iters):
        eta = np.clip(xm @ b, -30, 30)
        p = 1.0 / (1.0 + np.exp(-eta))
        w = np.clip(p * (1 - p), 1e-9, None)
        z = eta + (y - p) / w
        xw = xm * w[:, None]
        try:
            b_new = np.linalg.solve(xm.T @ xw + 1e-8 * np.eye(k), xw.T @ z)
        except np.linalg.LinAlgError:
            break
        if not np.all(np.isfinite(b_new)):
            break
        b = b_new
        eta = np.clip(xm @ b, -30, 30)
        p = 1.0 / (1.0 + np.exp(-eta))
        ll_new = float(
            np.sum(y * np.log(np.clip(p, 1e-12, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-12, 1)))
        )
        if abs(ll_new - ll) < 1e-7:
            ll = ll_new
            break
        ll = ll_new
    return b, ll


def chi2_1_sf(x: float) -> float:
    """chi2(1) 上尾 = erfc(sqrt(x/2))"""
    return math.erfc(math.sqrt(max(x, 0.0) / 2.0))


# ════════════════════ 取数 + 构造 ════════════════════


def load() -> tuple[pd.DataFrame, set[str]]:
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_BENCH_SQL)
        bench = pd.DataFrame(cur.fetchall())
        cur.execute(_POOL_SQL)
        pool = {str(r["code"]) for r in cur.fetchall()}
        cur.execute(_SQL)
        df = pd.DataFrame(cur.fetchall())
    bench["trade_date"] = pd.to_datetime(bench["trade_date"])
    bench = bench.sort_values("trade_date").reset_index(drop=True)
    bench["bench_close"] = bench["close"].astype(float)
    bench["bench_fwd"] = bench["bench_close"].shift(-FWD)
    bench["bench_ret_1d"] = bench["bench_close"].pct_change()
    bench = bench[["trade_date", "bench_close", "bench_fwd", "bench_ret_1d"]]

    df["trade_date"] = pd.to_datetime(df["trade_date"])
    for c in ("net_margin", "circ_mv_yi", "close"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.sort_values(["code", "trade_date"]).reset_index(drop=True)

    g = df.groupby("code", sort=False)
    df["close_fwd"] = g["close"].shift(-FWD)
    df["ret_1d"] = g["close"].pct_change()

    df = df.merge(bench, on="trade_date", how="inner")

    # t20 超额(pp)
    stock_ret = df["close_fwd"] / df["close"] - 1.0
    bench_ret = df["bench_fwd"] / df["bench_close"] - 1.0
    df["excess_t20_pp"] = (stock_ret - bench_ret) * 100.0

    # beta_60 / vol_60(滚动 · 与基准协方差 / 基准方差)
    df["_xy"] = df["ret_1d"] * df["bench_ret_1d"]
    g = df.groupby("code", sort=False)
    roll = lambda s: s.rolling(BETA_WIN, min_periods=40)  # noqa: E731
    df["_mx"] = g["ret_1d"].transform(lambda s: roll(s).mean())
    df["_my"] = g["bench_ret_1d"].transform(lambda s: roll(s).mean())
    df["_mxy"] = g["_xy"].transform(lambda s: roll(s).mean())
    df["_vy"] = g["bench_ret_1d"].transform(lambda s: roll(s).var())
    df["beta_60"] = (df["_mxy"] - df["_mx"] * df["_my"]) / df["_vy"].replace(0, np.nan)
    df["vol_60"] = g["ret_1d"].transform(lambda s: roll(s).std()) * 100.0

    # 融资净买入占流通市值 %(与 evidence_pack._lev_pct_circ 同口径)
    df["lev_pct_circ"] = 100.0 * df["net_margin"] / (df["circ_mv_yi"] * 1e8)

    df = df.dropna(subset=["excess_t20_pp", "lev_pct_circ", "beta_60", "circ_mv_yi"])
    df = df[np.isfinite(df["beta_60"]) & (df["circ_mv_yi"] > 0)]
    df["bad"] = (df["excess_t20_pp"] < BAD_THRESHOLD).astype(int)
    df["buy_side"] = (df["lev_pct_circ"] > 0).astype(int)
    df["in_pool"] = df["code"].isin(pool).astype(int)
    return df, pool


# ════════════════════ 三条判据 ════════════════════


def a1_stratified(d: pd.DataFrame, label: str) -> dict[str, float]:
    """A1 · beta 五分位 × 市值三分位分层后加权 Δ"""
    d = d.copy()
    d["beta_q"] = pd.qcut(d["beta_60"], 5, labels=False, duplicates="drop")
    d["mv_q"] = pd.qcut(np.log(d["circ_mv_yi"]), 3, labels=False, duplicates="drop")
    num = 0.0
    den = 0.0
    var = 0.0
    strata = 0
    for _, s in d.groupby(["beta_q", "mv_q"], observed=True):
        n1 = int((s["buy_side"] == 1).sum())
        n2 = int((s["buy_side"] == 0).sum())
        if n1 < 30 or n2 < 30:
            continue
        p1 = float(s.loc[s["buy_side"] == 1, "bad"].mean())
        p2 = float(s.loc[s["buy_side"] == 0, "bad"].mean())
        w = n1 * n2 / (n1 + n2)  # Cochran-Mantel-Haenszel 型权
        num += w * (p1 - p2)
        den += w
        var += (w**2) * (p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
        strata += 1
    if den == 0:
        return {"delta_pp": float("nan"), "p": float("nan"), "strata": 0}
    delta = num / den
    se = math.sqrt(var) / den
    z = delta / se if se > 0 else float("nan")
    n1 = int((d["buy_side"] == 1).sum())
    n2 = int((d["buy_side"] == 0).sum())
    base = float(d["bad"].mean())
    print(f"\n--- A1 分层({label})---")
    print(f"  层数(n≥30 双侧) = {strata} · 净买 n={n1:,} · 净卖 n={n2:,}")
    print(f"  基率(实测) = {base:.4f}")
    print(
        f"  未分层 Δ = {two_prop_z(int(d.loc[d.buy_side == 1, 'bad'].sum()), n1, int(d.loc[d.buy_side == 0, 'bad'].sum()), n2)[0]:+.2f}pp"
    )
    print(f"  >> 分层后加权 Δ = {delta * 100:+.3f}pp · z={z:.2f} · p={2 * _norm_sf(abs(z)):.3g}")
    print(f"  MDE(分层前 · α={ALPHA_BONF:.4f}) = {mde_two_prop(base, n1, n2, ALPHA_BONF):.3f}pp")
    return {"delta_pp": delta * 100, "p": 2 * _norm_sf(abs(z)), "strata": strata, "base": base}


def a2_incremental(d: pd.DataFrame, label: str) -> dict[str, float]:
    """A2 · logistic 增量 R²(McFadden)+ LR 检验"""
    d = d.copy()
    ind = d["industry"].fillna("NA").astype(str)
    top = ind.value_counts().head(20).index
    dummies = pd.get_dummies(ind.where(ind.isin(top), "OTHER"), prefix="ind", drop_first=True)
    base_cols = [
        np.ones(len(d)),
        d["beta_60"].to_numpy(float),
        np.log(d["circ_mv_yi"].to_numpy(float)),
        d["vol_60"].fillna(d["vol_60"].median()).to_numpy(float),
    ]
    x0 = np.column_stack(base_cols + [dummies[c].to_numpy(float) for c in dummies.columns])
    lev = d["lev_pct_circ"].to_numpy(float)
    lev = np.clip(lev, np.nanpercentile(lev, 1), np.nanpercentile(lev, 99))  # 去极值
    x1 = np.column_stack([x0, lev])
    y = d["bad"].to_numpy(float)
    _, ll0 = logistic_irls(x0, y)
    b1, ll1 = logistic_irls(x1, y)
    p_null = float(y.mean())
    ll_null = float(len(y) * (p_null * math.log(p_null) + (1 - p_null) * math.log(1 - p_null)))
    r2_0 = 1 - ll0 / ll_null
    r2_1 = 1 - ll1 / ll_null
    lr = 2 * (ll1 - ll0)
    p = chi2_1_sf(lr)
    print(f"\n--- A2 增量 R²({label})---")
    print(f"  基线(beta+log市值+vol+行业) McFadden R² = {r2_0:.5f}")
    print(f"  加 lev_pct_circ 后               R² = {r2_1:.5f}")
    print(
        f"  >> 增量 R² = {(r2_1 - r2_0) * 100:.4f}% (门 {MIN_INCR_R2 * 100:.1f}%) · LR={lr:.2f} · p={p:.3g}"
    )
    print(f"  lev 系数 = {b1[-1]:+.5f}(正 = 融资净买抬高踩雷概率)")
    return {"incr_r2": r2_1 - r2_0, "lr_p": p, "coef": float(b1[-1])}


def a3_stability(d: pd.DataFrame, label: str) -> dict[str, float]:
    """A3 · 按季度切段看方向一致性"""
    d = d.copy()
    d["q"] = d["trade_date"].dt.to_period("Q").astype(str)
    print(f"\n--- A3 分段稳定性({label})---")
    signs = []
    for q, s in d.groupby("q"):
        n1 = int((s["buy_side"] == 1).sum())
        n2 = int((s["buy_side"] == 0).sum())
        if n1 < 100 or n2 < 100:
            print(f"  {q}: 样本不足(n1={n1} n2={n2})· 跳过")
            continue
        dd, _, p = two_prop_z(
            int(s.loc[s.buy_side == 1, "bad"].sum()),
            n1,
            int(s.loc[s.buy_side == 0, "bad"].sum()),
            n2,
        )
        signs.append(1 if dd > 0 else -1)
        print(f"  {q}: Δ={dd:+.2f}pp p={p:.3g} (n1={n1:,} n2={n2:,})")
    if not signs:
        return {"pos_frac": float("nan"), "segments": 0}
    pos = sum(1 for s in signs if s > 0) / len(signs)
    print(
        f"  >> 方向为正的段占比 = {pos:.0%}({sum(1 for s in signs if s > 0)}/{len(signs)})· 门 ≥2/3"
    )
    return {"pos_frac": pos, "segments": len(signs)}


def main() -> int:
    print(
        "=== 融资 kill 侧 beta 中性化复验 · 判据见 PREREG-2026-08-18-margin-kill-side-beta-neutral.md ==="
    )
    df, pool = load()
    print(
        f"\n样本:{len(df):,} 行 · {df['code'].nunique():,} 码 · "
        f"{df['trade_date'].min().date()} ~ {df['trade_date'].max().date()} "
        f"({df['trade_date'].nunique()} 交易日)· 曾进池码 {len(pool)}"
    )
    out = {}
    for label, d in [
        ("主口径 · 曾进候选池", df[df["in_pool"] == 1]),
        ("稳健口径 · 全部两融标的", df),
    ]:
        if len(d) < 500:
            print(f"\n### {label}:样本 {len(d)} 不足,跳过")
            continue
        print(f"\n{'=' * 66}\n### {label}  n={len(d):,}\n{'=' * 66}")
        out[label] = {
            "a1": a1_stratified(d, label),
            "a2": a2_incremental(d, label),
            "a3": a3_stability(d, label),
        }
    print("\n\n=== 照 PREREG §7 判定表填 ===")
    for label, r in out.items():
        a1, a2, a3 = r["a1"], r["a2"], r["a3"]
        a1_ok = a1["p"] < ALPHA_BONF and abs(a1["delta_pp"]) > 0
        a2_ok = a2["incr_r2"] >= MIN_INCR_R2 and a2["lr_p"] < 0.01
        verdict = (
            "SUPPORTED"
            if (a1_ok and a1["delta_pp"] > 0 and a2_ok)
            else "SUPPORTED_REVERSED"
            if (a1_ok and a1["delta_pp"] < 0 and a2_ok)
            else "NOT_SUPPORTED"
            if not a2_ok
            else "INCONCLUSIVE"
        )
        print(
            f"  [{label}] A1 Δ={a1['delta_pp']:+.3f}pp p={a1['p']:.3g} | "
            f"A2 增量R²={a2['incr_r2'] * 100:.4f}% p={a2['lr_p']:.3g} | "
            f"A3 正向段占比={a3['pos_frac']:.0%} ⇒ **{verdict}**"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
