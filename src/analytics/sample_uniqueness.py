"""有效独立样本数 · 标签重叠 / 横截面聚簇两级折减(DEC-193 P4 · 2026-08-16)

## 它回答的问题

`model_calibration` 的成熟度判据一直读**行数**:`matured_n >= 10` 进收缩档、
`min_samples=30` 进 beta 拟合、`k=40` 定收缩权重 —— 三个数全部假设行与行之间独立。

**它们不独立。** 2026-08-16 真核 90 天窗(456 行 · 三轨):

| 冗余源 | core | swing | t1 |
|---|---|---|---|
| R1 · 同(日,票)被多任务各记一条 | **50.0%** 是重复 | 21.6% | 6.2% |
| R2 · 同票跨日标签窗互相覆盖 | 唯一性 **0.215** | 0.453 | 0.938 |
| R3 · 同日跨票共同因子(win ICC) | **0.328** | 0.085 | ~0(负,截断 0) |

R1 实例:2026-07-03 一天里 `XXXXXX` 被 4 个任务各记一条 core 决策,
四行的 `t20_alpha` **全是 −19.06** —— 那是**一个**结果被数了四次。

⇒ 名义 90 / 334 / 32 的真实信息量约为 **15 / 107 / 30**。

## 🔴 口径:并发度只在**同一标的内**计,不跨标的

López de Prado(AFML ch.4)的 concurrency 是**单一价格序列**上标签窗重叠 ——
重叠意味着两个标签**共用同一段收益数据**。

我们是**跨标的面板**,而且标签是 **alpha(已剔基准)**。
把「不同票同一天」当冗余是错口径:2026-08-16 首版这么算,读出
core N_eff=2.1 / swing 7.3(平均并发度 43~46),**那个数是假的** ——
它把「同一天下注 40 只不同的票」当成了「同一笔下注记了 40 次」。

正解是两级分开测,各用各的标准做法:
- **R1+R2 时间维** → LdP 平均唯一性,**按 `key`(标的)分组算并发度**
- **R3 横截面维** → 聚簇设计效应 `DEFF = 1 + (n̄−1)·ICC`(Kish),簇 = 决策日

⚠️ **两级是相乘近似,不是联合估计**:`N_eff = Σū / DEFF`。
真正的联合估计要建整个协方差结构,样本量远不够。这个近似的方向是对的
(两级都只会减少有效样本),量级可信到一位有效数字,**不要拿它做两位小数的判据**。

🔴 **两级必须切分冗余,不能重叠** —— 级 2 的 ICC 在 **(cluster, key) 去重后**估,
因为级 1 已经把同(日,票)的重复行折掉了。首版没去重,core ICC 读出 0.773 / N_eff 6.5,
而真值是 0.328 / 15.4:**同一笔冗余被扣了两次**。见 `effective_sample_size` 内注释。

## 本模块无法区分的情况(铁律 42.2)

① **ICC 估到负值**:小 k 时 ANOVA 估计量本就会越过 0,截断到 0 ⇒
   `DEFF=1`「无横截面冗余」与「样本不足以测出横截面冗余」**读起来一样**。
   看 `icc_k`(簇数)区分:k<10 时那个 DEFF≈1 是没测出来,不是没有。
② **同票不同方向**:同一只票同日既有 buy 又有 reduce,标签窗完全重叠 ⇒
   被判为高度冗余。但两条决策的 win 判据方向相反,信息其实是**互补**的。
   本模块按标的合并,不看方向 —— 这会**低估**有效样本数。
③ 簇内相关随 regime 变(暴跌日 ICC→1,分化日 ICC→0)· 本模块给窗口内的**平均**。

红线:纯算法零 DB 零 LLM。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from src.core.const_probe import probe_gate

#: ICC 估计需要的最小簇数 —— 低于它 DEFF 不可信(读数是「没测出来」不是「没有」)
MIN_CLUSTERS_FOR_ICC = 10


@dataclass(frozen=True)
class Label:
    """一个带标签窗的样本.

    key:     并发度的分组键 = 标的(**不跨标的算并发**· 见模块 docstring 口径段)
    start:   标签窗起始 bar 序号(含)
    end:     标签窗结束 bar 序号(含)· end < start 视为单 bar
    cluster: 横截面簇键(通常 = 决策日)
    outcome: 用于估 ICC 的结果值(win 用 0/1)
    """

    key: str
    start: int
    end: int
    cluster: str
    outcome: float


@dataclass(frozen=True)
class EffectiveSampleSize:
    """有效独立样本数的完整读数(**故意把中间量全带出来** · 只给一个 n_eff 无法判它可不可信)."""

    n_nominal: int
    n_eff: float
    #: 时间维折减后(LdP 平均唯一性加总)· 尚未除横截面 DEFF
    n_time_eff: float
    #: 平均唯一性 = n_time_eff / n_nominal · 1.0 = 无时间重叠
    mean_uniqueness: float
    icc: float | None
    #: 簇均规模 n̄(Kish n0)
    cluster_mean_n: float
    #: 簇数 · < MIN_CLUSTERS_FOR_ICC 时 DEFF 不可信
    icc_k: int
    design_effect: float
    #: ICC 是否可信(簇数够)· False 时 design_effect 被强制为 1.0
    icc_reliable: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "n_nominal": self.n_nominal,
            "n_eff": round(self.n_eff, 2),
            "n_time_eff": round(self.n_time_eff, 2),
            "mean_uniqueness": round(self.mean_uniqueness, 4),
            "icc": (round(self.icc, 4) if self.icc is not None else None),
            "cluster_mean_n": round(self.cluster_mean_n, 2),
            "icc_k": self.icc_k,
            "design_effect": round(self.design_effect, 3),
            "icc_reliable": self.icc_reliable,
        }


def average_uniqueness(labels: Sequence[Label]) -> list[float]:
    """LdP(AFML ch.4)平均唯一性 · **并发度按 `key` 分组**(同标的内才算重叠).

    对标签 i:`ū_i = mean_t( 1 / c_t )`,其中 c_t = 同 key 下覆盖 bar t 的标签数。
    完全独立 → 1.0;两个标签窗完全重合 → 各 0.5(合计仍是 1 个有效样本)。
    """
    if not labels:
        return []
    # 同 key 内逐 bar 并发度
    conc: dict[tuple[str, int], int] = {}
    for lb in labels:
        hi = max(lb.end, lb.start)
        for t in range(lb.start, hi + 1):
            conc[(lb.key, t)] = conc.get((lb.key, t), 0) + 1
    out: list[float] = []
    for lb in labels:
        hi = max(lb.end, lb.start)
        n_bars = hi - lb.start + 1
        out.append(sum(1.0 / conc[(lb.key, t)] for t in range(lb.start, hi + 1)) / n_bars)
    return out


def intra_cluster_correlation(
    clusters: Sequence[Sequence[float]],
) -> tuple[float | None, float, int]:
    """单因素 ANOVA 组内相关系数 ICC(1,1) · 返 (icc, n0, k).

    `icc = (MSB − MSW) / (MSB + (n0−1)·MSW)` · n0 = Kish 有效簇均规模。
    簇数 <2 或总数 ≤ 簇数 → (None, 0.0, k)(测不出 · 不编造)。
    ⚠️ 小 k 时估计量会落到负值 —— 那是估计噪声,**不是负相关**;截断交给 `design_effect`。
    """
    groups = [list(g) for g in clusters if len(g) > 0]
    k = len(groups)
    n_tot = sum(len(g) for g in groups)
    if k < 2 or n_tot <= k:
        return None, 0.0, k
    grand = sum(sum(g) for g in groups) / n_tot
    msb = sum(len(g) * (sum(g) / len(g) - grand) ** 2 for g in groups) / (k - 1)
    ssw = sum(sum((x - sum(g) / len(g)) ** 2 for x in g) for g in groups)
    msw = ssw / (n_tot - k)
    n0 = (n_tot - sum(len(g) ** 2 for g in groups) / n_tot) / (k - 1)
    denom = msb + (n0 - 1) * msw
    if denom == 0:
        return 0.0, n0, k
    return (msb - msw) / denom, n0, k


def design_effect(icc: float | None, cluster_mean_n: float) -> float:
    """Kish 设计效应 `DEFF = 1 + (n̄−1)·max(ICC,0)` · ICC 缺失 → 1.0(不折减).

    ICC 截断到 0:负 ICC 在有限簇数下是估计噪声,若照负值算会**放大**有效样本数
    (DEFF<1 ⇒ N_eff>N)—— 那是拿噪声当信息,方向反了。
    """
    if icc is None:
        return 1.0
    return 1.0 + max(cluster_mean_n - 1.0, 0.0) * max(icc, 0.0)


def effective_sample_size(labels: Sequence[Label]) -> EffectiveSampleSize:
    """两级折减 → 有效独立样本数 `N_eff = Σū / DEFF`.

    级 1(时间)· LdP 平均唯一性,同标的内算并发 —— 治「同票标签窗重叠」+「同(日,票)重复计数」
    级 2(横截面)· 聚簇设计效应,簇 = `cluster` —— 治「同日多票共同因子」
    """
    n = len(labels)
    if n == 0:
        return EffectiveSampleSize(0, 0.0, 0.0, 0.0, None, 0.0, 0, 1.0, False)

    us = average_uniqueness(labels)
    n_time_eff = sum(us)

    dedup: dict[tuple[str, str], list[float]] = {}
    for lb in labels:
        dedup.setdefault((lb.cluster, lb.key), []).append(lb.outcome)
    by_cluster: dict[str, list[float]] = {}
    for (cl, _key), vals in dedup.items():
        by_cluster.setdefault(cl, []).append(sum(vals) / len(vals))
    icc, n0, k = intra_cluster_correlation(list(by_cluster.values()))

    reliable = k >= MIN_CLUSTERS_FOR_ICC and icc is not None
    probe_gate(  # ISSUE-0817C 轨2:簇数够不够(hit = 够)
        "sample_uniqueness.MIN_CLUSTERS_FOR_ICC",
        value=float(k),
        threshold=float(MIN_CLUSTERS_FOR_ICC),
        hit=k >= MIN_CLUSTERS_FOR_ICC,
    )
    deff = design_effect(icc, n0) if reliable else 1.0

    return EffectiveSampleSize(
        n_nominal=n,
        n_eff=n_time_eff / deff if deff > 0 else n_time_eff,
        n_time_eff=n_time_eff,
        mean_uniqueness=n_time_eff / n,
        icc=icc,
        cluster_mean_n=n0,
        icc_k=k,
        design_effect=deff,
        icc_reliable=reliable,
    )


__all__ = [
    "MIN_CLUSTERS_FOR_ICC",
    "EffectiveSampleSize",
    "Label",
    "average_uniqueness",
    "design_effect",
    "effective_sample_size",
    "intra_cluster_correlation",
]
