"""标准基率统计(DEC-309 · 2026-10-27用户拍板(略)· 纯函数 · 0-LLM)

## 治什么(2026-10-27 概率审计 · 报告 `docs/audits/INTRADAY-REPORT-2026-10-27.md` ②)

庭与作战台的「同形态 / 入场腿基率」此前有两个来源,两个都会把读数念得比实际更可信:

1. **庭 / 执行官现写 `adhoc_readonly_sql`**(10-26 夜庭终稿 9 处):口径每晚自定,`n` = 行数(同日 150 只票 = 150 行),
   不按交易日聚类,不扣持有期重叠;002881 买单的唯一依据是「反应日收盘确认 n=21 中位 +3.51%」—— 自己注明小样本仍当决定性依据。
2. **前瞻校准徽章**(`forward_calibration`):`n` 印行数(全样本平均 29,505 行 / 145 个信号日);T+5 的「按日聚类 t」把相邻信号日
   当独立,而 5 日持有期有 4 天重叠 —— 生产重算(一致看多形态维 · ~650 日)聚类 t 被放大约 1.5 ~ 2.5 倍
   (absorb −12.19 → 重叠校正 −8.85 · diverge −9.21 → −5.48)。

## 口径(本模块是唯一一处 · 读方只引用)

- **独立单位 = 信号日**:先按交易日取组内均值(日均),t 在日均序列上算;印 `n_days`(独立信号日)与 `n`(行)两个数,
  不许只印行数。
- **持有期重叠校正**:持有 h 个交易日的读数,相隔 < h 个交易日的两个信号日共享收益 ⇒ 长期方差用 Bartlett 权
  `w = 1 − Δ/h`(Δ = 两信号日相隔交易日数 · 按交易日序号算,不按列表位置 —— 信号日不连续时两点相隔可能远大于 1)。
  h = 1(次日开盘 / 最高 / 收盘)无重叠,退化为普通按日聚类 t。
- **有效样本** `n_eff = n_days × γ0 / LRV`(重叠越重越小 · 夹在 [1, n_days])· `n_eff < SMALL_SAMPLE_N_EFF` ⇒
  「样本不足 · 只报方向」(全仓唯一小样本线 `src/core/sample_size.py`,不另写数)。
- 均值 / 中位 / 胜率 / 分位按**行**算(每笔交易一样重 · 那是「买一只这样的票」的分布);**显著性只看日均上的校正 t**。

## 本模块无法区分的情况(铁律 42.2)

① 同日跨票的共同因子已被「先按日取均值」吸收;同一只票连续多日都入组(连板)是同一段行情 —— 本模块按日聚类后它在
  相邻信号日之间,由重叠校正部分覆盖,**不额外按票去重**。② 样本期只有一种市况时(如全在弱市)校正 t 照样大,
  但结论只对那种市况成立 —— 印 `sample_from / sample_to`,读的人自己看。③ 小样本线是「只看方向」不是「方向可信」。
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

from src.core.sample_size import SMALL_SAMPLE_LABEL, SMALL_SAMPLE_N_EFF, is_small_sample

#: t 至少要几个信号日才给(少于 ⇒ None · 与小样本线同一个数:不够 10 个独立日连方向都只能凑合看)
MIN_DAYS_FOR_T = SMALL_SAMPLE_N_EFF


def overlap_t(
    day_means: Sequence[tuple[int, float]], horizon_td: int
) -> tuple[float | None, float]:
    """[(交易日序号, 日均)] ⇒ (重叠校正 t, 有效样本数 n_eff).

    长期方差 LRV = γ0 + 2 Σ_{0<Δ<h} (1 − Δ/h) · γ(Δ)(Bartlett · 只在真实相隔 Δ 个交易日的信号日对之间累加)·
    t = 均值 ÷ √(LRV ÷ k) · n_eff = k · γ0 ÷ LRV(夹 [1, k])· k < `MIN_DAYS_FOR_T` 或方差 0 ⇒ t = None.
    """
    k = len(day_means)
    if k == 0:
        return None, 0.0
    vals = [x for _i, x in day_means]
    m = statistics.fmean(vals)
    dev = {i: x - m for i, x in day_means}
    g0 = sum(v * v for v in dev.values()) / k
    h = max(1, int(horizon_td))
    cross = 0.0
    if h > 1:
        for i, di in dev.items():
            for lag in range(1, h):
                dj = dev.get(i + lag)
                if dj is not None:
                    cross += (1.0 - lag / h) * di * dj
    lrv = g0 + 2.0 * cross / k
    if lrv <= 0:  # 负自相关把估计量压到 ≤0(小 k 常见)⇒ 退回不校正(偏保守:不让 t 因此变大)
        lrv = g0
    n_eff = k if lrv <= 0 or g0 <= 0 else max(1.0, min(float(k), k * g0 / lrv))
    if k < MIN_DAYS_FOR_T or lrv <= 0:
        return None, n_eff
    return m / math.sqrt(lrv / k), n_eff


def summarize(
    samples: Iterable[tuple[date, int, float]],
    horizon_td: int,
    *,
    thresholds: Sequence[float] = (),
) -> dict[str, Any] | None:
    """[(信号日, 交易日序号, 收益 · 小数)] ⇒ 统计行 · 空 ⇒ None.

    返回 {n, n_days, n_eff, mean_pct, median_pct, win_pct, p25_pct, p75_pct, t, small_sample, hit_pct{阈值: 占比}, sample_from, sample_to}。
    `thresholds`(小数)= 「≥ 该收益的样本占比」(如次日最高触 +7%)。
    """
    rows = [
        (d, int(i), float(x)) for d, i, x in samples if x is not None and not math.isnan(float(x))
    ]
    if not rows:
        return None
    xs = sorted(x for _d, _i, x in rows)
    by_day: dict[int, list[float]] = {}
    days: dict[int, date] = {}
    for d, i, x in rows:
        by_day.setdefault(i, []).append(x)
        days[i] = d
    day_means = [(i, statistics.fmean(v)) for i, v in sorted(by_day.items())]
    t, n_eff = overlap_t(day_means, horizon_td)
    n = len(xs)

    def _q(p: float) -> float:
        return xs[min(n - 1, max(0, int(round(p * (n - 1)))))]

    return {
        "n": n,
        "n_days": len(by_day),
        "n_eff": round(n_eff, 1),
        "mean_pct": round(statistics.fmean(xs) * 100, 2),
        "median_pct": round(statistics.median(xs) * 100, 2),
        "win_pct": round(sum(1 for x in xs if x > 0) / n * 100, 1),
        "p25_pct": round(_q(0.25) * 100, 2),
        "p75_pct": round(_q(0.75) * 100, 2),
        "t": None if t is None else round(t, 2),
        "small_sample": is_small_sample(n_eff, n),
        "hit_pct": {
            f"{th * 100:+.0f}%": round(sum(1 for x in xs if x >= th) / n * 100, 1)
            for th in thresholds
        },
        "sample_from": min(days.values()).isoformat(),
        "sample_to": max(days.values()).isoformat(),
    }


def summarize_agg(
    days: Iterable[tuple[date, int, int, float, int, Sequence[int]]],
    quantiles: Sequence[float] | None,
    horizon_td: int,
    *,
    thresholds: Sequence[float] = (),
) -> dict[str, Any] | None:
    """取数侧已聚合的读数 ⇒ 与 `summarize` 同一张统计行(同键 · 同口径)· 空 ⇒ None.

    `days` = [(信号日, 交易日序号, 行数, 收益和, 收益 > 0 的行数, (≥ 各阈值的行数 …))] · 行数为 0 的日不计 ·
    `quantiles` = (p25, 中位, p75):p25 / p75 与 `summarize` 同一最近秩 `xs[round(p·(n−1))]`(Python round = 五成双),
    中位偶数个取中间两数均值 —— 由取数方按这个口径算好传进来(`src/db/form_base_rate.py` 的 SQL 即如此)。
    为什么有这一版:行数到百万级时把每一行取回 Python 再排序本身就要几十秒(2026-10-28 #1020),聚合下推到取数侧,统计口径不变。
    """
    rows = [
        (d, int(i), int(c), float(s), int(p), tuple(int(h) for h in hs))
        for d, i, c, s, p, hs in days
        if c and int(c) > 0
    ]
    if not rows or not quantiles:
        return None
    n = sum(r[2] for r in rows)
    day_means = sorted((r[1], r[3] / r[2]) for r in rows)
    t, n_eff = overlap_t(day_means, horizon_td)
    p25, med, p75 = (float(x) for x in quantiles)
    return {
        "n": n,
        "n_days": len({r[1] for r in rows}),
        "n_eff": round(n_eff, 1),
        "mean_pct": round(math.fsum(r[3] for r in rows) / n * 100, 2),
        "median_pct": round(med * 100, 2),
        "win_pct": round(sum(r[4] for r in rows) / n * 100, 1),
        "p25_pct": round(p25 * 100, 2),
        "p75_pct": round(p75 * 100, 2),
        "t": None if t is None else round(t, 2),
        "small_sample": is_small_sample(n_eff, n),
        "hit_pct": {
            f"{th * 100:+.0f}%": round(sum(r[5][j] for r in rows) / n * 100, 1)
            for j, th in enumerate(thresholds)
        },
        "sample_from": min(r[0] for r in rows).isoformat(),
        "sample_to": max(r[0] for r in rows).isoformat(),
    }


def fmt_stat(label: str, s: Mapping[str, Any] | None, *, show_t: bool = True) -> str:
    """一格读数的标准印法:「次日收盘 中位 −0.63% · 均值 −0.40%(校正 t −1.3)· 独立 152 日 / 180 行」· 小样本加标."""
    if not s:
        return f"{label} 无样本"
    txt = f"{label} 中位 {float(s['median_pct']):+.2f}% · 均值 {float(s['mean_pct']):+.2f}%"
    if show_t:
        txt += f"(校正 t {'—' if s.get('t') is None else format(float(s['t']), '+.2f')})"
    txt += f" · 独立 {int(s['n_days'])} 日 / {int(s['n'])} 行"
    if s.get("small_sample"):
        txt += f" · ⚠ {SMALL_SAMPLE_LABEL}"
    return txt


__all__ = ["MIN_DAYS_FOR_T", "fmt_stat", "overlap_t", "summarize", "summarize_agg"]
