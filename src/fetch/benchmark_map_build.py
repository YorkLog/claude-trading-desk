"""构建 `stock_benchmark_map` —— 个股→行业对照物 权威映射(0128 · 2026-08-15).

触发:用户(略)。

## 三层设计(见 migration 0128 docstring 的完整论证)

| 层 | 作用 | 关键性质 |
|---|---|---|
| ① 候选组 | 申万 **L3** / **L2** 分组(同组 ≥`MIN_PEERS` 只有分钟线) | **分类表只定候选,不定采用** |
| ② 实证校验 | 该股 vs **组内其余等权**(不含自己)的 30min 收益相关 | **数据定采用** · 低于阈值 ⇒ `none` |
| ③ 双源抬旗 | 第二份分类 vs tushare 不一致 ⇒ 抬旗 | **不自动改 · 人裁** · ⏳ 未实现,见下 |

🔑 **②消解「哪个分类源对」这个无解争论**:归错 ⇒ 相关低 ⇒ 降级 `none` ⇒ **看得见**。

### ⏳ 关于 ③ 双源(2026-08-15 真核后的结论)

- **iFinD 路被堵**:申万 `.SI` 后缀在 free tier 返 `-4210 NO_PERMISSION`(`ifind_supplement.py:153` 早有实测)
- 🔑 **更关键:②已经覆盖了双源要防的东西,而且覆盖得更好** ——
  实测 **XXXXXX 汉钟精机**:申万归「通用设备」,**任何分类源都会这么归且都"正确"**,
  但残差相关只有 **0.152** ⇒ 它跟其他通用设备公司根本不同步。
  **双源对账抓不到这个(两源都会说它对),相关性检验抓到了。**
- ⇒ ③ 降为**抬旗增强项**(候选源:AKShare 东财行业 —— 免费且是真不同的分类体系),
  **不是本表可用性的前提**。`sw_source_conflict` 列已建好,填它是后续增量。

## 🔴 必须先剔市场 beta,再看行业(2026-08-15 首跑实测订正)

首版直接用原始 30min 收益算相关,结果 **随机组零分布 p50=0.347 / p95=0.575** ——
**随便挑 3 只 A 股,日内相关就有 0.35**。那不是行业,是**市场 beta**(A 股日内齐涨齐跌)。
用它当基准 ⇒ 等于要求行业对照物打败市场 beta ⇒ 61% 的票被误判成「无对照物」。

**订正**:先算 `resid_i = r_i − r_market`(市场 = 全样本等权),再用**残差**算相关。
这样度量的才是「**扣掉大盘之后,它还跟不跟同行一起动**」—— 那才是行业对照物该有的性质。
零分布同法在残差上重算(随机组的残差相关应 ≈ 0)。

## 🔴 阈值不拍脑袋(机器② · 常量必须绑定它度量的分布)

采用阈值 = **随机组残差相关零分布的 p95**,每次重建重算并落库(`corr_null_p95`)。

## 为什么用 30min 而不是 1min

1min 上的**非同步交易**会系统性压低相关(Epps 效应),把真实同板块股判成不相关。
30min(8 根/日 × 60 日 ≈ 480 观测)是噪声与样本量的平衡点。

⚠️ 0128 钦定(2026-08-15)· 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

MIN_PEERS = 3  # 组内除自己外至少 3 只才算一组
LOOKBACK_DAYS = 60
BAR_MINUTES = 30
MIN_OBS = 100  # 观测不足 ⇒ none
N_NULL_TRIALS = 200  # 随机组零分布试验数
_RNG_SEED = 20260815

_SQL_UNIVERSE = """
SELECT DISTINCT code FROM intraday_bars_daily
WHERE granularity = '1min' AND instrument_kind = 'stock'
"""
# 🔴 原判据是 `code !~ '[.]'`(「不带点 = 个股」)· 0155 改读显式列。
#   改的理由不是洁癖:ETF 分钟线按裸码落库(与 etf_quote_daily / etf_fund_daily 同域),
#   旧判据会**把 ETF 当成个股**放进基准图谱 —— 而基准图谱是做T 中性化的分母,
#   混进一只跟踪指数的 ETF 等于拿指数自己当自己的基准,**且不报错**。
#   码域与类型的自洽由 DB CHECK `ck_ibd_kind_code_domain` 钉死(带后缀 ⟺ index),
#   交叉校验见 `tests/integration/test_instrument_kind_pg.py`。
_SQL_SW = """
SELECT code, l1_name, l2_name, l3_name
FROM sw_industry_member
WHERE out_date IS NULL
"""
_SQL_BARS = """
SELECT code, trade_date, bar_time, close
FROM intraday_bars_daily
WHERE granularity = '1min' AND code = ANY(%(codes)s)
  AND trade_date >= (SELECT MAX(trade_date) - %(look)s FROM intraday_bars_daily)
ORDER BY code, trade_date, bar_time
"""


def _bucket(bt: str) -> str:
    """1min bar_time → 30min 桶标签(用桶末 bar 的 close 算收益)."""
    hh, mm = int(bt[:2]), int(bt[3:5])
    return f"{hh:02d}:{(mm // BAR_MINUTES) * BAR_MINUTES:02d}"


def load_returns(codes: list[str]) -> pd.DataFrame:
    """返 wide 表:index=(trade_date, 30min桶) · columns=code · 值=该桶收益."""
    with db_session() as conn:
        rows = conn.execute(_SQL_BARS, {"codes": codes, "look": LOOKBACK_DAYS * 2}).fetchall()
    df = pd.DataFrame([dict(r) for r in rows])
    if df.empty:
        return df
    df["bar_time"] = df["bar_time"].astype(str)
    df["bucket"] = df["bar_time"].map(_bucket)
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    # 每个 (code, date, bucket) 取桶内最后一根 close
    last = df.groupby(["code", "trade_date", "bucket"], sort=True)["close"].last().reset_index()
    wide = last.pivot_table(index=["trade_date", "bucket"], columns="code", values="close")
    wide = wide.sort_index()
    return wide.pct_change().iloc[1:]  # 桶间收益(跨日首桶含隔夜 · 下面按日剔)


def _corr_beta(y: np.ndarray, x: np.ndarray) -> tuple[float, float, int]:
    m = np.isfinite(y) & np.isfinite(x)
    n = int(m.sum())
    if n < MIN_OBS or x[m].std() == 0 or y[m].std() == 0:
        return float("nan"), float("nan"), n
    c = float(np.corrcoef(y[m], x[m])[0, 1])
    # ⚠️ 2026-08-15 单测抓到:np.cov 默认 ddof=1 而 np.var 默认 ddof=0,
    # 分母不一致会让 beta 系统性偏高 n/(n−1) 倍(n=500 时 2.000→2.004)。必须对齐 ddof。
    b = float(np.cov(y[m], x[m])[0, 1] / np.var(x[m], ddof=1))
    return c, b, n


def build() -> dict[str, Any]:
    with db_session() as conn:
        universe = [str(r["code"]) for r in conn.execute(_SQL_UNIVERSE).fetchall()]
        sw = {
            str(r["code"]): (r["l1_name"], r["l2_name"], r["l3_name"])
            for r in conn.execute(_SQL_SW).fetchall()
        }
    logger.info(f"universe={len(universe)} · 申万有分类的={sum(1 for c in universe if c in sw)}")

    rets = load_returns(universe)
    if rets.empty:
        return {"error": "no_bars"}
    # 剔除跨日首桶(隔夜跳空不属日内同步性)
    first_bucket = rets.index.get_level_values("bucket").min()
    rets = rets[rets.index.get_level_values("bucket") != first_bucket]
    # 🔴 剔市场 beta:resid = r_i − r_market(全样本等权)· 见模块 docstring 的实测理由
    mkt = rets.mean(axis=1)
    rets = rets.sub(mkt, axis=0)
    logger.info(f"残差矩阵 {rets.shape[0]} 桶 × {rets.shape[1]} 只(已剔市场等权)")

    groups: dict[str, dict[str, list[str]]] = {"L3": {}, "L2": {}}
    for c in universe:
        if c not in sw:
            continue
        _, l2, l3 = sw[c]
        if l3:
            groups["L3"].setdefault(str(l3), []).append(c)
        if l2:
            groups["L2"].setdefault(str(l2), []).append(c)

    # ── 零分布:随机组(同规模)的相关 p95 —— 阈值锚,不拍脑袋 ──
    rng = np.random.default_rng(_RNG_SEED)
    cols = [str(col) for col in rets.columns if rets[col].notna().sum() >= MIN_OBS]
    null_vals: list[float] = []
    for _ in range(N_NULL_TRIALS):
        pick = rng.choice(cols, size=min(MIN_PEERS + 1, len(cols)), replace=False)
        tgt, peers = pick[0], list(pick[1:])
        rho, _b, _n = _corr_beta(
            rets[tgt].to_numpy(dtype=float), rets[peers].mean(axis=1).to_numpy(dtype=float)
        )
        if np.isfinite(rho):
            null_vals.append(rho)
    null_p95 = float(np.percentile(null_vals, 95)) if null_vals else 0.5
    logger.info(
        f"随机组零分布 n={len(null_vals)} · p50={np.median(null_vals):.3f} · p95={null_p95:.3f}"
    )

    out: list[dict[str, Any]] = []
    for code in universe:
        l1, l2, l3 = sw.get(code, (None, None, None))
        rec: dict[str, Any] = {
            "code": code,
            "sw_l1": l1,
            "sw_l2": l2,
            "sw_l3": l3,
            "corr_null_p95": round(null_p95, 4),
            "bench_level": "none",
            "bench_group": None,
            "peer_codes": None,
            "peers_n": 0,
            "corr_30m": None,
            "beta_30m": None,
            "n_obs": None,
            "degrade_reason": None,
        }
        if code not in sw:
            rec["degrade_reason"] = "无申万分类"
            out.append(rec)
            continue
        if code not in rets.columns:
            rec["degrade_reason"] = "无分钟线"
            out.append(rec)
            continue
        # 候选:L3 与 L2 两组都算,取相关更高者(分类定候选,数据定采用)
        best: dict[str, Any] | None = None
        why_no_bench: list[str] = []  # 逐层记下**为什么没成**,不让两种原因混成一句
        for lvl in ("L3", "L2"):
            gname = (l3 if lvl == "L3" else l2) or ""
            peers = [p for p in groups[lvl].get(str(gname), []) if p != code and p in rets.columns]
            if len(peers) < MIN_PEERS:
                why_no_bench.append(f"{lvl} 组内同伴 {len(peers)} < {MIN_PEERS}")
                continue
            rho, beta, nobs = _corr_beta(
                rets[code].to_numpy(dtype=float), rets[peers].mean(axis=1).to_numpy(dtype=float)
            )
            if not np.isfinite(rho):
                why_no_bench.append(
                    f"{lvl} 同伴 {len(peers)} 只但重叠观测 {nobs} < {MIN_OBS}(数据不足,非同伴不足)"
                )
                continue
            if best is None or rho > best["corr_30m"]:
                best = {
                    "bench_level": lvl,
                    "bench_group": str(gname),
                    "peer_codes": peers,
                    "peers_n": len(peers),
                    "corr_30m": round(rho, 4),
                    "beta_30m": round(beta, 4),
                    "n_obs": nobs,
                }
        if best is None:
            rec["degrade_reason"] = (
                " / ".join(why_no_bench) if why_no_bench else "无 L3/L2 候选组(申万分类缺失)"
            )
        elif best["corr_30m"] < null_p95:
            rec |= {"corr_30m": best["corr_30m"], "n_obs": best["n_obs"]}
            rec["degrade_reason"] = (
                f"相关 {best['corr_30m']:.3f} 未超随机组 p95 {null_p95:.3f}"
                f"(候选组 {best['bench_group']})"
            )
        else:
            rec |= best
        out.append(rec)

    with db_session() as conn:
        conn.execute("TRUNCATE stock_benchmark_map")
        for r in out:
            conn.execute(
                """
                INSERT INTO stock_benchmark_map
                    (code, bench_level, bench_group, peer_codes, peers_n, corr_30m, beta_30m,
                     n_obs, corr_null_p95, degrade_reason, sw_l1, sw_l2, sw_l3)
                VALUES (%(code)s, %(bench_level)s, %(bench_group)s, %(peer_codes)s, %(peers_n)s,
                        %(corr_30m)s, %(beta_30m)s, %(n_obs)s, %(corr_null_p95)s,
                        %(degrade_reason)s, %(sw_l1)s, %(sw_l2)s, %(sw_l3)s)
                """,
                r,
            )
    lv = pd.Series([r["bench_level"] for r in out]).value_counts().to_dict()

    # 🔴 定时炸弹的提前预警(2026-08-16 · ISSUE-0815Z 下游):
    #   `_SQL_UNIVERSE` **无日期过滤** ⇒ universe 恒 256 只、看起来永远健康;
    #   真正会衰减的是「窗口内有足够观测的票」。而 `intraday_bars_daily` 的采集面已从
    #   **264 掉到 9**(DEC-187 回收过期 armed 腿后暴露:264 本就是过期腿堆积撑出来的虚高)。
    #   逐日模拟:窗口滑到 **2026-11-25** 时 253 → 22,11-27 后只剩那 9 只。
    #   ⚠️ 断崖来临前**没有任何读数会变**(universe 不缩、degrade_reason 也不变)⇒
    #   不主动量它,就只能在做T 对照物集体失效那天才发现。这一行就是那个「提前量」。
    usable = int((rets.notna().sum() >= MIN_OBS).sum())
    thin = len(universe) - usable
    if thin:
        logger.warning(
            f"benchmark_map · **{thin}/{len(universe)} 只窗口内观测 < {MIN_OBS}**"
            f"(可用 {usable})· `intraday_bars_daily` 采集面收窄会让这个数持续上升,"
            "涨到接近 universe 时做T 对照物集体失效 —— 这是提前量,不是故障"
        )
    return {
        "n": len(out),
        "by_level": lv,
        "corr_null_p95": round(null_p95, 4),
        "n_buckets": int(rets.shape[0]),
        # 下游/日报可读的两个数:可用面与瘦身面(**别只看 n=256,那个数不会动**)
        "usable_codes": usable,
        "thin_codes": thin,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(build(), ensure_ascii=False, indent=2, default=str))
