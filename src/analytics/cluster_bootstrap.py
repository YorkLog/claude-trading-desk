"""按日分簇自助 95% CI · 截尾均值(纯函数 · 零 IO · 2026-10-07 DEC-272 量尺体检).

## 为什么按日分簇

同一天的票吃同一个盘面(指数 / 情绪 / 主线),彼此相关 ⇒ 按票自助会把 CI 做窄、把噪声念成差异。
按决策日整簇重抽:每轮抽 k 天(放回)、把这些天里的全部观测带进来算统计量。
两组之差(a − b)每轮在**同一批抽中的日子**上算,两组共享日子的那部分盘面噪声就互相抵掉了。

## 确定性

`random.Random(seed)` 固定种子 ⇒ 同一份数据每次跑出同一个 CI(周会两次看到的数字必须一样)。
默认种子 / 次数沿用 `council_vs_research`(DEC-257 · 2026-09-29 审计脚本同一把尺),那个模块的读数不因搬家而变。

## 读法

CI 含 0 ⇒ 分不开,只报方向(与 `src/core/sample_size.SMALL_SAMPLE_N_EFF` 一起用:n 小时 CI 本来就宽)。
观测 < `MIN_OBS` 或有观测的日子 < `MIN_CLUSTERS` ⇒ 返 None(印「CI 不可算」,不填 0)。
⚠️ 日子很少(几天)时百分位 CI 会偏窄 —— 与 `SMALL_SAMPLE_N_EFF` 的 `small` 标记一起读。
"""

from __future__ import annotations

import datetime as _dt
import random
from collections.abc import Iterable, Mapping, Sequence

#: 自助次数与种子(与 `council_vs_research.BOOT_N / BOOT_SEED` 同值 · 搬家不改读数)
DEFAULT_BOOT_N = 2000
DEFAULT_SEED = 20260929
#: 任一组观测少于此 ⇒ 不算 CI
MIN_OBS = 3
#: 有观测的簇(日子)少于此 ⇒ 不算 CI —— 只有 1 天时整簇重抽每轮都是同一个数,CI 宽度恒 0,
#: 会被读成「显著」(2026-10-07 机会对账干跑实测:同一首见日 5 只 ⇒ CI [+21.78, +21.78])
MIN_CLUSTERS = 2
#: 截尾均值默认每端砍掉的比例(10% · 防「均值靠两三只票撑着」· DEC-272)
DEFAULT_TRIM_FRAC = 0.10


def quantile(sorted_vals: Sequence[float], q: float) -> float:
    """线性插值分位(与 numpy 默认 `linear` 同口径)· 输入须已排序且非空."""
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def by_day(pairs: Iterable[tuple[_dt.date, float]]) -> dict[_dt.date, list[float]]:
    """(簇键, 值) → {簇键: [值…]}."""
    out: dict[_dt.date, list[float]] = {}
    for d, v in pairs:
        out.setdefault(d, []).append(v)
    return out


def cluster_boot_mean_ci(
    by_day_vals: Mapping[_dt.date, Sequence[float]],
    *,
    n_boot: int = DEFAULT_BOOT_N,
    seed: int = DEFAULT_SEED,
) -> tuple[float, float] | None:
    """按日分簇自助的均值 95% CI · 观测 < MIN_OBS 或簇 < MIN_CLUSTERS ⇒ None."""
    days = sorted(d for d, v in by_day_vals.items() if v)
    if sum(len(by_day_vals[d]) for d in days) < MIN_OBS or len(days) < MIN_CLUSTERS:
        return None
    sums = [float(sum(by_day_vals[d])) for d in days]
    cnts = [len(by_day_vals[d]) for d in days]
    rng = random.Random(seed)
    idx = range(len(days))
    means: list[float] = []
    for _ in range(n_boot):
        pick = rng.choices(idx, k=len(days))
        means.append(sum(sums[j] for j in pick) / sum(cnts[j] for j in pick))
    means.sort()
    return quantile(means, 0.025), quantile(means, 0.975)


def cluster_boot_diff_ci(
    a_by_day: Mapping[_dt.date, Sequence[float]],
    b_by_day: Mapping[_dt.date, Sequence[float]],
    *,
    n_boot: int = DEFAULT_BOOT_N,
    seed: int = DEFAULT_SEED,
) -> tuple[float, float] | None:
    """两组均值差(a − b)的按日分簇自助 95% CI · 任一组观测 < MIN_OBS 或簇 < MIN_CLUSTERS ⇒ None.

    簇 = 两组日子的并集;每轮抽中的日子里某组恰好没有观测 ⇒ 这一轮不计(不拿 0 顶)。
    """
    if (
        sum(len(v) for v in a_by_day.values()) < MIN_OBS
        or sum(len(v) for v in b_by_day.values()) < MIN_OBS
    ):
        return None
    days = sorted({d for d, v in a_by_day.items() if v} | {d for d, v in b_by_day.items() if v})
    if len(days) < MIN_CLUSTERS:
        return None
    sa = [float(sum(a_by_day.get(d, ()))) for d in days]
    ca = [len(a_by_day.get(d, ())) for d in days]
    sb = [float(sum(b_by_day.get(d, ()))) for d in days]
    cb = [len(b_by_day.get(d, ())) for d in days]
    rng = random.Random(seed)
    idx = range(len(days))
    diffs: list[float] = []
    for _ in range(n_boot):
        pick = rng.choices(idx, k=len(days))
        na, nb = sum(ca[j] for j in pick), sum(cb[j] for j in pick)
        if na and nb:
            diffs.append(sum(sa[j] for j in pick) / na - sum(sb[j] for j in pick) / nb)
    if not diffs:
        return None
    diffs.sort()
    return quantile(diffs, 0.025), quantile(diffs, 0.975)


def trimmed_mean(values: Sequence[float], frac: float = DEFAULT_TRIM_FRAC) -> float | None:
    """两端各砍 floor(n × frac) 个后的均值 · 空 ⇒ None · n 太小砍不动时等于普通均值."""
    vals = sorted(float(v) for v in values)
    if not vals:
        return None
    k = int(len(vals) * frac)
    core = vals[k : len(vals) - k] if len(vals) - 2 * k > 0 else vals
    return sum(core) / len(core)


def ci_excludes_zero(ci: Sequence[float | None] | None) -> bool:
    """CI 两端同号(不含 0)⇒ True · 算不出 ⇒ False(算不出不等于显著)."""
    if not ci or ci[0] is None or ci[1] is None:
        return False
    return (ci[0] > 0 and ci[1] > 0) or (ci[0] < 0 and ci[1] < 0)


__all__ = [
    "DEFAULT_BOOT_N",
    "DEFAULT_SEED",
    "DEFAULT_TRIM_FRAC",
    "MIN_CLUSTERS",
    "MIN_OBS",
    "by_day",
    "ci_excludes_zero",
    "cluster_boot_diff_ci",
    "cluster_boot_mean_ci",
    "quantile",
    "trimmed_mean",
]
