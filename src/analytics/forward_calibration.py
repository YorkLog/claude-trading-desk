"""前瞻校准表(DEC-289 W7 · 纯函数 · 0-LLM)—— 画像 / 一致看多形态 / 主驱动 / 弹性分组的「同类历史」读数

## 它回答什么(设计稿 §13.3 / §13.4 C / §15 B 类 / §20.3)

「这一类票(散户主导 / 锁仓型 / 20cm 小盘高 β …)历史上 D 收盘后成立,D+1 开盘买进,T+1 / T+5 收盘相对同日全市场超额多少?」
**只印读数,不进任何闸**(B 类先验 · 庭 / 执行官带证据可推翻 · DEC-289);资金身份的信息在 5 日尺度不在明天(§13.3)。

## 口径(判据五件 ② · 与设计稿 §13.3 / §13.5 / §20.2 的现算脚本同一口径)

- 读数在 D 收盘后成立 ⇒ **D+1 开盘入场** ⇒ T+1 = D+1 收盘 · T+5 = D+5 收盘(入场日算第 1 天 · 持有 5 个交易日)
- 收益用前复权(`daily_quotes.adj_factor` 乘价)· **排除停牌**:入场日与持有期内每个交易日都要真成交(窗内断档的样本不算)
- **超额 = 个股收益 − 同日全体 A 股同口径均值**(全体 = 当日起同样能入场、同样持满的全部票 · 不剔一字)
- 组内样本剔除「D+1 一字板(开 = 高 = 低)」—— 买不进(与 §13.5 `trend_limitup_study` 同口径)
- 统计:均值 · 中位 · 胜率(超额 > 0)· n(行)· **n_days(独立信号日 · 卡面印它)**· **按交易日聚类、扣持有期重叠的校正 t**
  (先按日取组内均值;T+5 相隔 <5 个交易日的两个信号日共享收益 ⇒ Bartlett 长期方差 · `src/analytics/base_rate.overlap_t` · DEC-309);
  有效样本 n_eff <`sample_size.SMALL_SAMPLE_N_EFF` ⇒ t 写 NULL、徽章印「样本不足 · 只报方向」
  (🔴 2026-10-27 口径变更:此前 T+5 当相邻信号日独立、3 个信号日就给 t ⇒ 生产重算聚类 t 被放大约 1.5 ~ 2.5 倍 · 近 20 日栏 t −5 / −7 无意义)
- 三栏(设计稿 DESIGN-2026-10-20 M2 · 迁移 0312):`full` = 全部已到期样本 · `recent20` / `recent60` = 最近 20 / 60 个已到期信号日 ·
  `regime_<档>` = 信号日市况与 calc 日**同档**的样本(市况 = 信号日前 `REGIME_LOOKBACK_TD` 个交易日全市场等权累计涨跌,
  在样本期内按三分位切强 / 震荡 / 弱 —— 不手拍阈值;每次只写与 calc 日同档那一档)· **近期 / 同市况栏只看方向,和全样本冲突时以全样本校正 t 为准**
  (DEC-309 · 2026-10-27 用户拍板 · 近 20 日最多 20 个信号日、T+5 互不重叠的只有 4 段)
- 右尾 `tail_pct` = 组内超额 > `TAIL_EXCESS` 的样本占比(短线收益右偏 · 只看中位会系统性低估少数大涨)

## 分组维(group_dim · group_key)

| group_dim | group_key | 来源 |
|---|---|---|
| `persona_label` | `chip_persona_daily.label` 原词 | 画像宇宙(05-07 起) |
| `consensus_form` | lock / absorb / diverge / distribute / none | `stock_consensus_daily`(W6) |
| `fail_hits` | 0 / 1 / 2+ | 同上 |
| `main_driver` | has / none | `stock_main_driver_daily.has_driver`(W1 · 表空 ⇒ 本维如实跳过) |
| `board_mv` | `10cm|60~500` 板幅 × 流通市值档 | `stock_consensus_daily` 宇宙 × `daily_basic_daily.circ_mv_yi` |
| `elasticity` | `10cm|60~500|β0.8~1.5` 板幅 × 市值档 × 对线 β 档 | `stock_main_driver_daily.beta` 非空的行(W1 · 表空 ⇒ 跳过) |

板幅按代码前缀(创业板 / 科创板 20cm · 北交所 30cm · 其余 10cm · ST 不另分 —— 历史日的 ST 身份不可复原)。
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

# ──────────────────────── 常量(判据五件 ① · 登记 seed_constant_registry)────────────────────────
#: 尺度(交易日):T+1 / T+5
HORIZONS: dict[str, int] = {"t1": 1, "t5": 5}
#: 近窗:最近 N 个已到期信号日
RECENT_WINDOW_TD = 20
#: 聚类 t 至少要几个信号日(少于 ⇒ t = None)· 🔴 2026-10-27 3 → 10 = `sample_size.SMALL_SAMPLE_N_EFF`(DEC-309 · 3 个信号日给 t 没有意义)
CLUSTER_T_MIN_DAYS = 10
#: |t| ≥ 此 ⇒ 退化样本(表列 numeric(8,3) 上限 10^5)⇒ 写 NULL 不写截断值
T_CLUSTER_ABS_MAX = 99999.0
#: 流通市值档边界(亿 · 设计稿 §20.3「<60 / 60~500 / ≥500」)
MV_BAND_EDGES_YI: tuple[float, float] = (60.0, 500.0)
#: 对线 β 档边界(β < 0.8 低 · 0.8~1.5 中 · ≥1.5 高)
BETA_BAND_EDGES: tuple[float, float] = (0.8, 1.5)
#: 分组维闭集
GROUP_DIMS: tuple[str, ...] = (
    "persona_label",
    "consensus_form",
    "fail_hits",
    "main_driver",
    "board_mv",
    "elasticity",
)
#: 近窗二:最近 N 个已到期信号日(M2 三栏「最近 20~60 交易日」的长端)
RECENT60_WINDOW_TD = 60
#: 市况回看窗(交易日):信号日前 N 个交易日的全市场等权累计涨跌 ⇒ 三分位分档
REGIME_LOOKBACK_TD = 20
#: 右尾门槛(超额 · 小数):超额大于它的样本算右尾
TAIL_EXCESS = 0.10
#: 市况档 ⇒ window_kind(迁移 0312 的闭集 · 名字里不用冒号)
REGIME_WINDOW: dict[str, str] = {"强": "regime_strong", "震荡": "regime_range", "弱": "regime_weak"}
REGIME_LABEL: dict[str, str] = {v: k for k, v in REGIME_WINDOW.items()}
WINDOW_KINDS: tuple[str, ...] = ("full", "recent20", "recent60", *REGIME_WINDOW.values())


def board_key(code: str) -> str:
    c = str(code or "")
    if c.startswith(("30", "68")):
        return "20cm"
    if c.startswith(("4", "8", "92")):
        return "30cm"
    return "10cm"


def mv_band(circ_mv_yi: float | None) -> str | None:
    if circ_mv_yi is None or circ_mv_yi <= 0:
        return None
    lo, hi = MV_BAND_EDGES_YI
    if circ_mv_yi < lo:
        return f"<{lo:g}"
    if circ_mv_yi < hi:
        return f"{lo:g}~{hi:g}"
    return f"≥{hi:g}"


def beta_band(beta: float | None) -> str | None:
    if beta is None or math.isnan(beta):
        return None
    lo, hi = BETA_BAND_EDGES
    if beta < lo:
        return f"β<{lo:g}"
    if beta < hi:
        return f"β{lo:g}~{hi:g}"
    return f"β≥{hi:g}"


def fail_hits_key(n: int | None) -> str | None:
    if n is None:
        return None
    return "2+" if n >= 2 else str(int(n))


def board_mv_key(code: str, circ_mv_yi: float | None) -> str | None:
    band = mv_band(circ_mv_yi)
    return f"{board_key(code)}|{band}" if band else None


def elasticity_key(code: str, circ_mv_yi: float | None, beta: float | None) -> str | None:
    band, bb = mv_band(circ_mv_yi), beta_band(beta)
    return f"{board_key(code)}|{band}|{bb}" if (band and bb) else None


def cluster_t(day_means: Sequence[float]) -> float | None:
    """按交易日聚类的 t:日均序列的 均值 ÷ (标准差 ÷ √k) · k < `CLUSTER_T_MIN_DAYS` 或标准差 0 ⇒ None."""
    k = len(day_means)
    if k < CLUSTER_T_MIN_DAYS:
        return None
    sd = statistics.stdev(day_means)
    # 日均几乎恒等(浮点噪声级的标准差)⇒ t 没有意义且会撑爆表列 numeric(8,3) —— 不给(10-16 集成测抓到)
    if sd <= 1e-12:
        return None
    t = statistics.fmean(day_means) / (sd / math.sqrt(k))
    return t if math.isfinite(t) and abs(t) < T_CLUSTER_ABS_MAX else None


def summarize(
    samples: Iterable[tuple[date, float]],
    *,
    horizon_td: int = 1,
    day_index: Mapping[date, int] | None = None,
) -> dict[str, Any] | None:
    """[(信号日, 超额 · 小数)] ⇒ {n, n_days, mean_excess_pct, median_excess_pct, win_rate_pct, t_cluster, sample_from, sample_to} · 空 ⇒ None.

    百分数字段 = 小数 × 100(表列单位 %)。`day_index`(信号日 → 交易日序号)给了 ⇒ t 走持有期重叠校正
    (`base_rate.overlap_t` · `horizon_td` = 持有交易日数)且有效样本 <小样本线时 t = None;没给 ⇒ 旧的按日聚类 t(兼容读方)。
    """
    by_day: dict[date, list[float]] = {}
    xs: list[float] = []
    for d, x in samples:
        if x is None or math.isnan(x):
            continue
        xs.append(x)
        by_day.setdefault(d, []).append(x)
    if not xs:
        return None
    day_means = [statistics.fmean(v) for _d, v in sorted(by_day.items())]
    if day_index is not None:
        from src.analytics.base_rate import overlap_t
        from src.core.sample_size import is_small_sample

        pairs = [
            (int(day_index[d]), statistics.fmean(v))
            for d, v in sorted(by_day.items())
            if d in day_index
        ]
        t, n_eff = overlap_t(pairs, horizon_td)
        if is_small_sample(n_eff):
            t = None
    else:
        t = cluster_t(day_means)
    return {
        "n": len(xs),
        "n_days": len(by_day),
        "mean_excess_pct": round(100.0 * statistics.fmean(xs), 4),
        "median_excess_pct": round(100.0 * statistics.median(xs), 4),
        "win_rate_pct": round(100.0 * sum(1 for x in xs if x > 0) / len(xs), 2),
        "tail_pct": round(100.0 * sum(1 for x in xs if x > TAIL_EXCESS) / len(xs), 2),
        "t_cluster": (round(t, 3) if t is not None else None),
        "sample_from": min(by_day),
        "sample_to": max(by_day),
    }


def regime_buckets(m20_by_day: Mapping[date, float]) -> dict[date, str]:
    """纯函数:{日: 前 20 日全市场等权累计涨跌} ⇒ {日: 强 / 震荡 / 弱}(样本期三分位 · 少于 3 天 ⇒ 空)."""
    vals = sorted(v for v in m20_by_day.values() if v is not None and not math.isnan(v))
    if len(vals) < 3:
        return {}
    lo, hi = statistics.quantiles(vals, n=3)
    return {
        d: ("弱" if v <= lo else ("强" if v >= hi else "震荡"))
        for d, v in m20_by_day.items()
        if v is not None and not math.isnan(v)
    }


def recent_days(matured_days: Sequence[date], n: int = RECENT_WINDOW_TD) -> set[date]:
    """已到期信号日里最近 n 个."""
    return set(sorted(matured_days)[-n:])


def _fmt_pct(v: Any) -> str:
    return "—" if v is None else f"{float(v):+.2f}%"


def _fmt_t(v: Any) -> str:
    return "—" if v is None else f"{float(v):+.2f}"


def _n_text(row: Mapping[str, Any]) -> str:
    """样本量印法(DEC-309):独立信号日在前,行数在后;t 为空 = 有效样本不足 ⇒ 只报方向."""
    nd, n = row.get("n_days"), int(row.get("n") or 0)
    s = f"独立 {int(nd)} 日 / {n:,} 行" if nd is not None else f"{n:,} 行"
    if row.get("t_cluster") is None:
        from src.core.sample_size import SMALL_SAMPLE_LABEL

        s += f" · ⚠ {SMALL_SAMPLE_LABEL}"
    else:
        s += f" · 校正 t {_fmt_t(row.get('t_cluster'))}"
    return s


def _side(row: Mapping[str, Any], *, label: str) -> str:
    s = f"{label} {_fmt_pct(row.get('mean_excess_pct'))}"
    if row.get("median_excess_pct") is not None:
        s += f"(中位 {_fmt_pct(row.get('median_excess_pct'))})"
    if row.get("tail_pct") is not None:
        s += f" · 右尾 {float(row['tail_pct']):.0f}%"
    return s + f" · {_n_text(row)}"


# rule:reading.calibration_recent_columns(近期 / 同市况栏只看方向 · 全样本校正 t 为准 · DEC-309)
def render_badge(
    full: Mapping[str, Any] | None,
    recent: Mapping[str, Any] | None = None,
    *,
    horizon: str = "t5",
    recent60: Mapping[str, Any] | None = None,
    regime: Mapping[str, Any] | None = None,
    regime_label: str | None = None,
) -> str:
    """「同类历史 T+5 超额 −1.30%(中位 −2.10%)· 右尾 18% · 独立 145 日 / 1,234 行 · 校正 t −2.76(近 20 日 … ;近 60 日 … ;同市况〔强〕…)」· 无行 ⇒ 空串.

    中位 / 右尾只在行里有值时印(0312 前的旧行没有右尾);**近期 / 同市况栏只看方向,和全样本冲突时以全样本校正 t 为准**
    (DEC-309 · 读法写在证据包图例)· t 为空 = 有效样本不足 ⇒ 印「样本不足 · 只报方向」。
    """
    if not full:
        return ""
    from src.core.veto_class import BASE_RATE_BACKGROUND_TAG

    h = horizon.upper().replace("T", "T+")
    # rule:reading.base_rate_background_only(群体基率行首标背景 · DEC-316)
    s = f"{BASE_RATE_BACKGROUND_TAG}同类历史 {h} 超额 {_fmt_pct(full.get('mean_excess_pct'))}"
    if full.get("median_excess_pct") is not None:
        s += f"(中位 {_fmt_pct(full.get('median_excess_pct'))})"
    if full.get("tail_pct") is not None:
        s += f" · 右尾 {float(full['tail_pct']):.0f}%"
    s += f" · {_n_text(full)}"
    extra: list[str] = []
    if recent and recent.get("n"):
        extra.append(f"近 20 日 {_fmt_pct(recent.get('mean_excess_pct'))} · {_n_text(recent)}")
    if recent60 and recent60.get("n"):
        extra.append(_side(recent60, label="近 60 日"))
    if regime and regime.get("n"):
        extra.append(_side(regime, label=f"同市况〔{regime_label or '?'}〕"))
    if extra:
        s += "(" + ";".join(extra) + ")"
    return s


__all__ = [
    "BETA_BAND_EDGES",
    "CLUSTER_T_MIN_DAYS",
    "GROUP_DIMS",
    "HORIZONS",
    "MV_BAND_EDGES_YI",
    "RECENT60_WINDOW_TD",
    "REGIME_LABEL",
    "REGIME_LOOKBACK_TD",
    "REGIME_WINDOW",
    "TAIL_EXCESS",
    "RECENT_WINDOW_TD",
    "T_CLUSTER_ABS_MAX",
    "WINDOW_KINDS",
    "beta_band",
    "board_key",
    "board_mv_key",
    "cluster_t",
    "elasticity_key",
    "fail_hits_key",
    "mv_band",
    "recent_days",
    "regime_buckets",
    "render_badge",
    "summarize",
]
