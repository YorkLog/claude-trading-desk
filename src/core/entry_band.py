"""大盘势三档尺 `tone_of`(沪深 300 当日涨跌 ±`TONE_PCT` ⇒ 强 / 中 / 弱)· 纯函数零 IO.

读方:影子做T 的十点市场势与午后复判(`src/fetch/shadow_t.py` · `shadow_t_regime_daily.regime`)。

🪦 本模块原是弹性入场带(DEC-244 D12 · 2026-09-25:VWAP 锚 × (1 ± 半宽按板幅)的带 + 机器账 `entry_band_daily`)。
带只对夜里武装的 executable 买腿算,夜里不再武装买入腿(DEC-338)⇒ 写方 11-20 起零调用;带的纯函数
(`compute_entry_band` · `render_entry_band_line` · `pick_anchor` · `half_width_pct` · `price_position` · `EntryBand` ·
`HALF_WIDTH_PCT_MAIN` 等)与入场带账本模块 DEC-342 死件确认删(12-03 · 普查第 7 项)。
留下的只有 tone 这一把尺(影子做T 与原入场带同一口径 · 阈值登记 `constant_registry:entry_band.TONE_PCT`)。

- 不是闸:tone 只印档名与读数,不改任何触发价、不撤腿、不拦卡。
"""

from __future__ import annotations

from typing import Any

#: 大盘 tone 档位阈值(百分点)· 与 RESULT-2026-09-05 做T 评估件的强弱势分组(沪深 300 当日 ±0.5%)同口径
TONE_PCT = 0.5

TONE_STRONG = "strong"
TONE_NEUTRAL = "neutral"
TONE_WEAK = "weak"


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def tone_of(hs300_pct: float | None, threshold: float = TONE_PCT) -> str | None:
    """沪深 300 当日涨跌 → 三档(±threshold)· 无读数 ⇒ None(不猜)."""
    v = _f(hs300_pct)
    if v is None:
        return None
    if v >= threshold:
        return TONE_STRONG
    if v <= -threshold:
        return TONE_WEAK
    return TONE_NEUTRAL


__all__ = [
    "TONE_NEUTRAL",
    "TONE_PCT",
    "TONE_STRONG",
    "TONE_WEAK",
    "tone_of",
]
