"""方向标签的实证共振检验(挂起项 D 第③层 · 2026-08-16)· 纯计算,不设任何闸

## 它回答用户提的那个问题

> 「某股和 PCB 不能都简单地归集到 AI 产业链上,他两个虽然产业上都和 AI 相关,
> 但是**涨跌是不太同向的**…那电力股是不是也要归结到 AI 产业链上?那投资 AI 数据中心的
> 银行是不是也要归结到 AI 产业链上?这样我们可能很多股票都不能买了…
> 某股和某股都是做封测的但客户结构完全不同,
> **他的过去走势跟哪个板块相关性更强,还是怎么归类更合适**」

台账把它拆成三层标签,其中:

| 层 | 内容 | 性质 |
|---|---|---|
| ① 收入暴露 | 多标签带权重 | 慢变量 · 主营构成 + 客户集中度 |
| ② 风险事件敞口 | 受哪些管制/政策影响 | 跳变量 · 公告/政策 |
| **③ 实证共振** | **滚动 60/120 日残差相关 + 组内一致性** | **裁判层** |

**第③层的作用是判前两层对不对**:标签说同源而实证相关只有 N ⇒ 标签错了,以数据为准。
⚠️ **本模块只产读数,不产标签、不产闸门、不改任何现有数据。**
台账原话(略)——
**那个「若要设」不在本模块范围内**,本模块只把「实证聚类长什么样」算出来。

---

## 🔴 方法论直接沿用 `benchmark_map_build`(0128),不另起炉灶

那个模块 2026-08-15 已经把最难的两件事做完并实测过,**重写一遍只会得到更差的版本**
(铁律 36.3:真跑已有的,优于重写一个):

1. **必须先剔市场 beta**。0128 首版用原始收益算相关,随机组零分布 **p50=0.347 / p95=0.575**
   —— **随便挑 3 只 A 股相关就有 0.35**,那不是行业是**市场 beta**(A 股齐涨齐跌)。
   ⇒ `resid_i = r_i − r_market`(全样本等权),用**残差**算相关。
   🔑 这一步同时解掉台账自己提的**硬伤 2「危机时相关性趋同」**:
   大盘暴跌当天大家都是 −9%,那是市场项,剔掉之后才看得见「**扣掉大盘它还跟不跟你一起动**」。
2. **阈值 = 随机组零分布 p95**,每次重算(机器②:常量必须绑定它度量的分布),不拍脑袋。

**与 0128 的分工**(两个模块问的不是同一个问题,别合并):

| | `benchmark_map_build`(0128) | 本模块 |
|---|---|---|
| 分组来源 | **申万 L3/L2 分类** | **`active_directions.key_stocks` 叙事标签** |
| 问题 | 这只票跟它的**同行**同不同步 | 这个**方向**里的票彼此同不同步 |
| 频率 | 30min(日内同步性) | **日线**(「涨跌同不同向」是数周尺度的问题) |
| 用途 | 找对照物(做T 卡等) | **判叙事标签对不对** |

## 台账自己提的三个硬伤,逐条怎么处理(不许只讲好处)

| 硬伤 | 处理 |
|---|---|
| 1 · 相关性滚动会突变(FCC 前光模块与 PCB 高度相关,之后分层) | **60d 与 120d 都报,并报两者之差**。差得大 = 正在重构,**这本身就是信号**,不是噪声 |
| 2 · 危机时相关性趋同 ⇒ 平时相关性设闸会低估尾部风险 | **剔市场 beta**(见上)· 且本模块**不设闸**,读数交人 |
| 3 · 次新股无足够历史 | 逐票报 `n_obs`,不足 `MIN_OBS` 一律 `insufficient` —— **不给数**,不用短样本硬凑一个相关系数 |

⚠️ 挂起项 D · 第③层 · 2026-08-16 用户澄清(略)
"""

from __future__ import annotations

import itertools
from typing import Any

import numpy as np
import pandas as pd

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

#: 两个窗口都算 —— 台账硬伤 1(相关性会突变)要靠它们的差看出来
WINDOWS: tuple[int, ...] = (60, 120)
#: 少于它不给相关系数(台账硬伤 3:次新股)· 不用短样本硬凑
MIN_OBS = 40
#: 零分布随机试验次数(与 0128 同量级)
N_NULL_TRIALS = 400
#: 固定种子 —— 读数要可复现(同一天重跑必须得到同一个阈值)
_RNG_SEED = 20260816

_SQL_DIRECTIONS = """
SELECT direction_key, direction_name, key_stocks
FROM active_directions
WHERE retired_at IS NULL AND key_stocks IS NOT NULL
ORDER BY direction_key
"""

_SQL_RETURNS = """
SELECT code, trade_date, close
FROM daily_quotes
WHERE code = ANY(%(codes)s) AND trade_date > (CURRENT_DATE - %(days)s::int)
ORDER BY code, trade_date
"""


def load_resid_returns(codes: list[str], days: int) -> pd.DataFrame:
    """日收益**残差**矩阵(已剔全样本等权市场项)· index=trade_date, columns=code.

    🔴 剔市场是本模块可信度的前提,不是可选项 —— 见模块头 0128 的实测数字。
    """
    if not codes:
        return pd.DataFrame()
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL_RETURNS, {"codes": codes, "days": days})
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    px = df.pivot(index="trade_date", columns="code", values="close").astype(float)
    rets = px.pct_change().iloc[1:]
    if rets.empty:
        return rets
    mkt = rets.mean(axis=1)  # 市场 = 全样本等权
    return rets.sub(mkt, axis=0)


def _pairwise(resid: pd.DataFrame, members: list[str]) -> tuple[list[dict[str, Any]], int]:
    """组内两两残差相关 · 返 (逐对结果, 有效对数)"""
    out: list[dict[str, Any]] = []
    have = [m for m in members if m in resid.columns]
    for a, b in itertools.combinations(sorted(have), 2):
        x, y = resid[a].to_numpy(dtype=float), resid[b].to_numpy(dtype=float)
        m = np.isfinite(x) & np.isfinite(y)
        n = int(m.sum())
        if n < MIN_OBS or x[m].std() == 0 or y[m].std() == 0:
            out.append({"a": a, "b": b, "corr": None, "n_obs": n, "note": "insufficient"})
            continue
        out.append(
            {"a": a, "b": b, "corr": round(float(np.corrcoef(x[m], y[m])[0, 1]), 4), "n_obs": n}
        )
    return out, sum(1 for p in out if p["corr"] is not None)


def _null_p95(resid: pd.DataFrame, size: int, rng: np.random.Generator) -> float:
    """同规模随机组的两两残差相关 p95 —— 阈值锚(每次重算,不拍脑袋)"""
    cols = [str(c) for c in resid.columns if resid[c].notna().sum() >= MIN_OBS]
    if len(cols) < max(size, 2):
        return float("nan")
    vals: list[float] = []
    for _ in range(N_NULL_TRIALS):
        pick = list(rng.choice(cols, size=min(size, len(cols)), replace=False))
        pairs, _ = _pairwise(resid, pick)
        vals.extend(p["corr"] for p in pairs if p["corr"] is not None)
    return round(float(np.percentile(vals, 95)), 4) if vals else float("nan")


def compute(windows: tuple[int, ...] = WINDOWS) -> dict[str, Any]:
    """算全部活跃方向的实证共振读数 · **纯读,不写任何表**"""
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL_DIRECTIONS)
        dirs = [dict(r) for r in cur.fetchall()]
    if not dirs:
        return {"directions": [], "note": "无活跃方向"}

    members: dict[str, list[str]] = {}
    for d in dirs:
        ks = d.get("key_stocks") or []
        codes = [str(k.get("code")) for k in ks if isinstance(k, dict) and k.get("code")]
        if codes:
            members[str(d["direction_key"])] = sorted(set(codes))
    universe = sorted({c for v in members.values() for c in v})
    logger.info(f"direction_resonance · 方向 {len(members)} 个 · 去重成分 {len(universe)} 只")

    rng = np.random.default_rng(_RNG_SEED)
    result: dict[str, Any] = {
        "windows": list(windows),
        "universe_n": len(universe),
        "by_window": {},
    }

    for w in windows:
        # 日历天要留足:60 个交易日约 88 个日历天,再宽一档防停牌
        resid = load_resid_returns(universe, days=int(w * 1.6) + 20)
        if resid.empty:
            result["by_window"][w] = {"error": "no_returns"}
            continue
        resid = resid.tail(w)
        rows: list[dict[str, Any]] = []
        for dk, codes in members.items():
            pairs, n_ok = _pairwise(resid, codes)
            corrs = [p["corr"] for p in pairs if p["corr"] is not None]
            p95 = _null_p95(resid, size=len(codes), rng=rng)
            med = round(float(np.median(corrs)), 4) if corrs else None
            # 🔴 逐票「离群度」:该票与组内其余票的中位相关 —— 回答「谁不属于这个方向」
            per_stock: list[dict[str, Any]] = []
            for c in codes:
                mine = [p["corr"] for p in pairs if c in (p["a"], p["b"]) and p["corr"] is not None]
                per_stock.append(
                    {
                        "code": c,
                        "corr_median_vs_peers": round(float(np.median(mine)), 4) if mine else None,
                        "pairs_n": len(mine),
                    }
                )
            per_stock.sort(
                key=lambda x: (x["corr_median_vs_peers"] is None, x["corr_median_vs_peers"])
            )
            rows.append(
                {
                    "direction_key": dk,
                    "members_n": len(codes),
                    "pairs_ok": n_ok,
                    "corr_median": med,
                    "corr_min": round(min(corrs), 4) if corrs else None,
                    "corr_max": round(max(corrs), 4) if corrs else None,
                    "null_p95": None if np.isnan(p95) else p95,
                    "verdict": (
                        "insufficient"
                        if med is None or np.isnan(p95)
                        else ("coherent" if med > p95 else "not_coherent")
                    ),
                    "per_stock": per_stock,
                    "pairs": sorted(
                        (p for p in pairs if p["corr"] is not None),
                        key=lambda p: p["corr"],
                    )[:5],
                }
            )
        rows.sort(key=lambda r: (r["corr_median"] is None, -(r["corr_median"] or -9)))
        result["by_window"][w] = {"directions": rows}

    # 硬伤 1:60d 与 120d 的差 —— 差得大 = 该方向正在重构,**这本身是信号不是噪声**
    if len(windows) >= 2 and all(
        isinstance(result["by_window"].get(w), dict) and "directions" in result["by_window"][w]
        for w in windows[:2]
    ):
        a, b = windows[0], windows[1]
        m_a = {r["direction_key"]: r["corr_median"] for r in result["by_window"][a]["directions"]}
        m_b = {r["direction_key"]: r["corr_median"] for r in result["by_window"][b]["directions"]}
        shifts = [
            {
                "direction_key": k,
                f"corr_{a}d": m_a.get(k),
                f"corr_{b}d": m_b.get(k),
                "shift": round(m_a[k] - m_b[k], 4),
            }
            for k in m_a
            if m_a.get(k) is not None and m_b.get(k) is not None
        ]
        shifts.sort(key=lambda x: -abs(x["shift"]))
        result["regime_shift"] = shifts
    return result


def sector_affinity(codes: list[str], days: int = 120, top_n: int = 3) -> dict[str, Any]:
    """逐票:它的日收益残差跟**哪个申万行业指数**最同步(答「归类更合适」那一问)

    🔴 与叙事标签互不参照 —— 这里只问数据:**过去这段时间它跟着谁走**。
    行业指数收益取自 `sw_industry_daily.pct_change`(DEC-230 D3-B 起 iFinD 申万指数日线 · 2024-01-02 起 ·
    没有指数行情的二 / 三级行业该列为空,SQL 已按 `pct_change IS NOT NULL` 排除)。

    ## 🔴 必须做多重比较校正(首跑当场撞见的方法论漏洞)

    本函数在**全部有行情的申万行业**里取 argmax(首跑时 439 个)。**几百个噪声相关的最大值天然就高** ——
    首跑 n=50 时读出「某股 → **化学制品** N」「某股 → **数字媒体** N」
    「某股 → **玻璃制造** N」,这些不是发现,是**选择偏差**。

    ⇒ 零分布必须**同构**:随机挑一只票、同样在这批行业里取 max,重复 N 次,
    取那个 **max 分布**的 p95 当阈值。低于它的 `top1` 一律标 `not_significant`,
    **不许当成「它跟着谁走」的答案**。

    (这是铁律 42.1「判据必须附最小可检出效应」的同源要求:
    一个能从几百个候选里挑最大值的判据,它的噪声地板比单次比较高得多。)
    """
    if not codes:
        return {"rows": []}
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL_RETURNS, {"codes": codes, "days": int(days * 1.6) + 20})
        srows = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT ts_code, trade_date, pct_change FROM sw_industry_daily "
            "WHERE trade_date > (CURRENT_DATE - %(d)s::int) AND pct_change IS NOT NULL",
            {"d": int(days * 1.6) + 20},
        )
        irows = [dict(r) for r in cur.fetchall()]
    if not srows or not irows:
        return {"rows": [], "note": "个股或行业指数序列缺位"}

    px = pd.DataFrame(srows).pivot(index="trade_date", columns="code", values="close").astype(float)
    sret = px.pct_change().iloc[1:]
    idf = pd.DataFrame(irows)
    iret = (
        idf.pivot(index="trade_date", columns="ts_code", values="pct_change").astype(float) / 100.0
    )
    idx = sret.index.intersection(iret.index)
    sret, iret = sret.loc[idx].tail(days), iret.loc[idx].tail(days)
    if sret.empty or iret.empty:
        return {"rows": [], "note": "交易日交集为空"}
    # 剔市场:个股侧用个股等权,行业侧用行业等权(各自的市场项)
    sres = sret.sub(sret.mean(axis=1), axis=0)
    ires = iret.sub(iret.mean(axis=1), axis=0)

    def _score(y: np.ndarray) -> list[tuple[str, float, int]]:
        s: list[tuple[str, float, int]] = []
        for ind in ires.columns:
            x = ires[ind].to_numpy(dtype=float)
            m = np.isfinite(x) & np.isfinite(y)
            n = int(m.sum())
            if n < MIN_OBS or x[m].std() == 0 or y[m].std() == 0:
                continue
            s.append((str(ind), float(np.corrcoef(y[m], x[m])[0, 1]), n))
        s.sort(key=lambda t: -t[1])
        return s

    # ── 零分布(同构):随机票 → 同样在全部行业里取 max —— 见 docstring 的方法论说明 ──
    rng = np.random.default_rng(_RNG_SEED)
    pool = [str(c) for c in sres.columns if sres[c].notna().sum() >= MIN_OBS]
    max_null: list[float] = []
    for _ in range(min(N_NULL_TRIALS // 4, max(len(pool), 1) * 4)):
        if not pool:
            break
        cand = str(rng.choice(pool))
        sc = _score(sres[cand].to_numpy(dtype=float))
        if sc:
            max_null.append(sc[0][1])
    max_p95 = round(float(np.percentile(max_null, 95)), 4) if max_null else float("nan")

    out: list[dict[str, Any]] = []
    for c in codes:
        if c not in sres.columns:
            out.append({"code": c, "top": [], "note": "无个股序列"})
            continue
        scored = _score(sres[c].to_numpy(dtype=float))
        top1 = scored[0][1] if scored else None
        out.append(
            {
                "code": c,
                "top": [
                    {"sw_code": s, "corr": round(v, 4), "n_obs": n} for s, v, n in scored[:top_n]
                ],
                "max_null_p95": None if np.isnan(max_p95) else max_p95,
                # 🔴 低于「随机票取 max」的 p95 ⇒ **这不是发现,是选择偏差**
                "significant": (
                    None if (top1 is None or np.isnan(max_p95)) else bool(top1 > max_p95)
                ),
                "note": None if scored else "无可比行业序列(样本不足)",
            }
        )
    return {
        "days": days,
        "candidates_n": int(ires.shape[1]),
        "max_null_p95": None if np.isnan(max_p95) else max_p95,
        "rows": out,
        "note": (
            f"argmax 取自 {ires.shape[1]} 个行业 ⇒ 阈值用**同构零分布**"
            f"(随机票同样取 max 的 p95={max_p95})· 低于它的 top1 是选择偏差不是发现"
        ),
    }


__all__ = ["MIN_OBS", "WINDOWS", "compute", "load_resid_returns", "sector_affinity"]
