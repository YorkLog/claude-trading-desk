"""高管/股东增减持的前瞻信息(2026-08-18 · `seg2.disposal_90d` 接线后的方向性验证).

🔴 **判据事前写死在 `docs/audits/PREREG-2026-08-18-insider-disposal-forward.md`,
   跑完不许改。** 本脚本只算。

## 为什么要问这一步

`seg2.disposal_90d` 2026-08-17 接进证据包,但**只报事实**(元/占流通%/笔数/披露日),
没有任何方向性解读。不验证就给解读 = 比不给更坏;不验证就一直只报事实 =
20:30 裁决庭看到一堆数字不知道该怎么用。

## 🔴 最关键的设计:组内比较

`insider_trades_history` **只覆盖已发生披露的票**。把没事件的当 0 拉进来跨票比,
会系统性偏向已异动票 —— 与北极星「早期埋伏」方向**相反**(阶段4 风险台第 1 条)。
⇒ **只在「当期有披露事件」的票内部比增持组 vs 减持组**,天然免疫这个陷阱。

用法:uv run python scripts/probe_insider_disposal_forward.py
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

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FWD = 20
BAD = -10.0
BETA_WIN = 60
ALPHA_BONF = 0.05 / 3
MIN_GAP_TD = 20  # PREREG §3-1:同 code 事件间隔 <20 交易日只取第一条(治重叠窗)

# ⚠️ change_shares 单位 = 万股(ISSUE-0817M 治本口径)· holder_trade.change_vol 是股,
#    两表**不许 UNION 求和**(差 1 万倍)。本脚本只用 insider,不混表。
_EVENT_SQL = """
SELECT i.announce_date AS ev_date, i.code, i.change_type,
       i.change_shares, b.circ_mv_yi, q.close
  FROM insider_trades_history i
  JOIN daily_quotes q       ON q.code = i.code AND q.trade_date = i.announce_date
  LEFT JOIN daily_basic_daily b ON b.code = i.code AND b.trade_date = i.announce_date
 WHERE i.announce_date >= '2024-04-01' AND i.change_shares IS NOT NULL
   AND i.change_type IN ('增持','减持') AND q.close > 0
"""

_PANEL_SQL = """
SELECT q.code, q.trade_date, q.close
  FROM daily_quotes q
 WHERE q.code IN (SELECT DISTINCT code FROM insider_trades_history
                   WHERE announce_date >= '2024-01-01')
"""

_BENCH_SQL = (
    "SELECT trade_date, close FROM benchmark_quotes WHERE code='000300' ORDER BY trade_date"
)


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(abs(z) / math.sqrt(2.0))


def _z_from_tail(tail: float) -> float:
    lo, hi = 0.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if _norm_sf(mid) > tail:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def build() -> pd.DataFrame:
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_BENCH_SQL)
        bench = pd.DataFrame(cur.fetchall())
        cur.execute(_PANEL_SQL)
        panel = pd.DataFrame(cur.fetchall())
        cur.execute(_EVENT_SQL)
        ev = pd.DataFrame(cur.fetchall())

    bench["trade_date"] = pd.to_datetime(bench["trade_date"])
    bench = bench.sort_values("trade_date").reset_index(drop=True)
    bench["bc"] = bench["close"].astype(float)
    bench["bc_fwd"] = bench["bc"].shift(-FWD)
    bench["bret1"] = bench["bc"].pct_change()

    panel["trade_date"] = pd.to_datetime(panel["trade_date"])
    panel["close"] = pd.to_numeric(panel["close"], errors="coerce")
    panel = panel.sort_values(["code", "trade_date"]).reset_index(drop=True)
    g = panel.groupby("code", sort=False)
    panel["close_fwd"] = g["close"].shift(-FWD)
    panel["ret1"] = g["close"].pct_change()
    panel = panel.merge(
        bench[["trade_date", "bc", "bc_fwd", "bret1"]], on="trade_date", how="inner"
    )
    panel["excess_t20_pp"] = (
        (panel["close_fwd"] / panel["close"] - 1) - (panel["bc_fwd"] / panel["bc"] - 1)
    ) * 100

    # beta_60 / vol_60
    panel["_xy"] = panel["ret1"] * panel["bret1"]
    g = panel.groupby("code", sort=False)
    roll = lambda s: s.rolling(BETA_WIN, min_periods=40)  # noqa: E731
    mx = g["ret1"].transform(lambda s: roll(s).mean())
    my = g["bret1"].transform(lambda s: roll(s).mean())
    mxy = g["_xy"].transform(lambda s: roll(s).mean())
    vy = g["bret1"].transform(lambda s: roll(s).var())
    panel["beta_60"] = (mxy - mx * my) / vy.replace(0, np.nan)
    panel["td_seq"] = panel.groupby("code", sort=False).cumcount()

    ev["ev_date"] = pd.to_datetime(ev["ev_date"])
    for c in ("change_shares", "circ_mv_yi", "close"):
        ev[c] = pd.to_numeric(ev[c], errors="coerce")
    # 同 code 同日多条(多个高管)合并成一个事件:按方向净额
    ev["signed_wan"] = np.where(ev["change_type"] == "增持", 1.0, -1.0) * ev["change_shares"]
    agg = ev.groupby(["code", "ev_date"], as_index=False).agg(
        signed_wan=("signed_wan", "sum"),
        circ_mv_yi=("circ_mv_yi", "first"),
        close=("close", "first"),
        n_rows=("signed_wan", "size"),
    )
    # 事件规模 = 净变动股数(万股)× 价格 / 流通市值(亿元)
    agg["scale_pct_circ"] = (
        100.0 * (agg["signed_wan"] * 1e4 * agg["close"]) / (agg["circ_mv_yi"] * 1e8)
    )
    agg = agg[agg["signed_wan"] != 0]

    m = agg.merge(
        panel[["code", "trade_date", "excess_t20_pp", "beta_60", "td_seq"]],
        left_on=["code", "ev_date"],
        right_on=["code", "trade_date"],
        how="inner",
    )
    m = m.merge(
        panel[["code", "trade_date"]].assign(dummy=1).drop(columns="dummy").drop_duplicates(),
        on=["code", "trade_date"],
        how="left",
    )
    m = m.dropna(subset=["excess_t20_pp", "beta_60", "circ_mv_yi", "scale_pct_circ"])
    m = m[(m["circ_mv_yi"] > 0) & np.isfinite(m["beta_60"])]

    # PREREG §3-1:同 code 事件间隔 <20 交易日只取第一条(治重叠窗 · 事前写死)
    m = m.sort_values(["code", "td_seq"]).reset_index(drop=True)
    keep = []
    last: dict[str, float] = {}
    for r in m.itertuples():
        prev = last.get(r.code)
        if prev is None or (r.td_seq - prev) >= MIN_GAP_TD:
            keep.append(True)
            last[r.code] = r.td_seq
        else:
            keep.append(False)
    m = m[pd.Series(keep, index=m.index)].reset_index(drop=True)

    m["bad"] = (m["excess_t20_pp"] < BAD).astype(int)
    m["is_buy"] = (m["signed_wan"] > 0).astype(int)
    return m


def strat_prop(d: pd.DataFrame) -> tuple[float, float, int]:
    d = d.copy()
    d["bq"] = pd.qcut(d["beta_60"], 5, labels=False, duplicates="drop")
    d["mq"] = pd.qcut(np.log(d["circ_mv_yi"]), 3, labels=False, duplicates="drop")
    num = den = var = 0.0
    k = 0
    for _, s in d.groupby(["bq", "mq"], observed=True):
        n1 = int((s["is_buy"] == 0).sum())  # 减持组
        n2 = int((s["is_buy"] == 1).sum())  # 增持组
        if n1 < 20 or n2 < 20:
            continue
        p1 = float(s.loc[s.is_buy == 0, "bad"].mean())
        p2 = float(s.loc[s.is_buy == 1, "bad"].mean())
        w = n1 * n2 / (n1 + n2)
        num += w * (p1 - p2)
        den += w
        var += w**2 * (p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
        k += 1
    if den == 0:
        return (float("nan"), float("nan"), 0)
    delta = num / den
    se = math.sqrt(var) / den
    return (delta * 100, 2 * _norm_sf(delta / se) if se > 0 else float("nan"), k)


def strat_mean(d: pd.DataFrame) -> tuple[float, float, int]:
    d = d.copy()
    d["bq"] = pd.qcut(d["beta_60"], 5, labels=False, duplicates="drop")
    d["mq"] = pd.qcut(np.log(d["circ_mv_yi"]), 3, labels=False, duplicates="drop")
    num = den = var = 0.0
    k = 0
    for _, s in d.groupby(["bq", "mq"], observed=True):
        a = s.loc[s.is_buy == 1, "excess_t20_pp"]
        b = s.loc[s.is_buy == 0, "excess_t20_pp"]
        if len(a) < 20 or len(b) < 20:
            continue
        w = len(a) * len(b) / (len(a) + len(b))
        num += w * (a.mean() - b.mean())
        den += w
        var += w**2 * (a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
        k += 1
    if den == 0:
        return (float("nan"), float("nan"), 0)
    delta = num / den
    se = math.sqrt(var) / den
    return (delta, 2 * _norm_sf(delta / se) if se > 0 else float("nan"), k)


def main() -> int:
    print("=== 高管/股东增减持前瞻信息 · 判据见 PREREG-2026-08-18-insider-disposal-forward.md ===")
    m = build()
    n_sell = int((m["is_buy"] == 0).sum())
    n_buy = int((m["is_buy"] == 1).sum())
    base = float(m["bad"].mean())
    print(
        f"\n样本(去重后):{len(m):,} 个事件 · {m['code'].nunique():,} 码 · "
        f"{m['ev_date'].min().date()} ~ {m['ev_date'].max().date()}"
    )
    print(f"  减持组 n={n_sell:,} · 增持组 n={n_buy:,}(不平衡比 {n_sell / max(n_buy, 1):.1f}:1)")
    print(f"  基率(实测 P(t20超额<-10%)) = {base:.4f}")

    # MDE(PREREG §2 · 基率实测填)
    za, zb = _z_from_tail(ALPHA_BONF / 2), _z_from_tail(1 - 0.8)
    mde_p = (za + zb) * math.sqrt(base * (1 - base) * (1 / n_sell + 1 / n_buy)) * 100
    sd = float(m["excess_t20_pp"].std())
    mde_m = (za + zb) * sd * math.sqrt(1 / n_sell + 1 / n_buy)
    print(f"  MDE(比例型) = {mde_p:.3f}pp · MDE(均值型) = {mde_m:.3f}pp(σ={sd:.2f})")

    print("\n--- B1 · 减持组踩雷率 − 增持组(分层后)---")
    d1, p1, k1 = strat_prop(m)
    unstrat = (m.loc[m.is_buy == 0, "bad"].mean() - m.loc[m.is_buy == 1, "bad"].mean()) * 100
    print(f"  未分层 Δ = {unstrat:+.2f}pp | 分层({k1} 层)后 Δ = {d1:+.3f}pp · p={p1:.3g}")
    b1 = (
        "SUPPORTED"
        if (abs(d1) >= mde_p and p1 < ALPHA_BONF and d1 > 0)
        else "SUPPORTED_REVERSED"
        if (abs(d1) >= mde_p and p1 < ALPHA_BONF and d1 < 0)
        else "INCONCLUSIVE"
        if (p1 == p1 and ALPHA_BONF <= p1 < 0.05)
        else "NOT_SUPPORTED"
    )
    print(f"  ⇒ B1 = **{b1}**")

    print("\n--- B2 · 增持组均值超额 − 减持组(分层后)---")
    d2, p2, k2 = strat_mean(m)
    um = m.loc[m.is_buy == 1, "excess_t20_pp"].mean() - m.loc[m.is_buy == 0, "excess_t20_pp"].mean()
    print(f"  未分层 Δ = {um:+.2f}pp | 分层({k2} 层)后 Δ = {d2:+.3f}pp · p={p2:.3g}")
    b2 = (
        "SUPPORTED"
        if (abs(d2) >= mde_m and p2 < ALPHA_BONF and d2 > 0)
        else "SUPPORTED_REVERSED"
        if (abs(d2) >= mde_m and p2 < ALPHA_BONF and d2 < 0)
        else "INCONCLUSIVE"
        if (p2 == p2 and ALPHA_BONF <= p2 < 0.05)
        else "NOT_SUPPORTED"
    )
    print(f"  ⇒ B2 = **{b2}**")

    print("\n--- B3 · 规模单调性(按 scale_pct_circ 五档 · 减持为负)---")
    m2 = m.copy()
    m2["q"] = pd.qcut(m2["scale_pct_circ"], 5, labels=False, duplicates="drop")
    rows = []
    for q, s in m2.groupby("q"):
        rows.append(
            (
                int(q),
                len(s),
                float(s["scale_pct_circ"].median()),
                float(s["bad"].mean()) * 100,
                float(s["excess_t20_pp"].mean()),
            )
        )
    for q, n, med, badr, exc in rows:
        print(
            f"  档{q}(规模中位 {med:+.3f}% 流通 · n={n:,}):踩雷率 {badr:.2f}% · 均超额 {exc:+.2f}pp"
        )
    badrs = [r[3] for r in rows]
    mono = sum(1 for i in range(len(badrs) - 1) if badrs[i] >= badrs[i + 1])
    b3 = "SUPPORTED" if mono >= 4 else "NOT_SUPPORTED"
    print(f"  单调(规模越负踩雷率越高)段数 = {mono}/{len(badrs) - 1} · 门 ≥4/5 ⇒ B3 = **{b3}**")

    print("\n=== 照 PREREG §7 判定表填 ===")
    print(f"  B1={b1} · B2={b2} · B3={b3}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
