"""可下注邻近度 —— 「这只票离能下注还有几个交易日」(2026-08-17 · R1 配套).

## 它治什么

2026-08-17 真核出的那一组数,把「覆盖档案」的问题从容量问题改判成了排序问题:

| 量 | 真值 @2026-08-17 |
|---|---|
| 51 只 active `key_stocks` 里,**2 个交易日内**能走到进场价的 | **37 只** |
| 其中系统**手上零档案**的 | **12 只**(含宁德时代 / 紫金矿业 / 洛阳钼业 / 天赐材料 / 某股) |
| 档案生产周期 | 中位 0.94 天 · **p90 9.28 天** |

🔑 **行情比档案快一个数量级。** ⇒ 两条结论:

1. **不能等射程信号才开工** —— 那就是「行情闸」:行情到位才开始研究,而研究要 5~10 天。
   方向地图给的票**进名单就该做**,射程只决定**先做谁**,不决定**做不做**。
2. **排序键必须是「离可下注多远」,不是「档案多老」**。现行 `monthly_baseline` 的
   staleness bonus(每超期 1 天 +5)是纯年龄量 —— 它让一只三周没动、离进场价还有
   两周的票,排在一只今天就能触发进场的龙头前面。

## 为什么按波动率自适应(用户2026-08-17 拍板)

同一个「差 5%」对不同的票意思完全不同:真核 51 只 key_stocks 的日波动率
**σ 中位 4.78% · 范围 1.92%~7.83%(差 4 倍)** ——
差 5% 对 `600760`(σ=1.92%)要走好几天,对 `688300`(σ=7.83%)半天就到。
固定阈值会**同时**犯两个方向的错:低波动票拉进来太早、高波动票发现太晚。

⇒ 判据换成**时间**而不是**距离**:`到达所需交易日 ≈ (距边% / 日波动%)²`
(随机游走首达时间:N 日累计位移 ≈ σ√N ⇒ 反解 N = (gap/σ)²)。

⚠️ **两条如实标注的近似**:
- 用 `atr_pct`(日均真实波幅)当 σ —— 它比收盘价对数收益的 σ **偏大**(含盘中高低),
  ⇒ 算出的到达天数**偏小** ⇒ 偏向「早点做档案」。**这个偏向是有意的**
  (载体不静默 · 买点与卖点同为机会 · 哲学 7;而进场触发本来就是盘中触碰,不是收盘价)。
- 随机游走假设忽略趋势与均值回复。它答的是「大致几天量级」,不是精确概率。
  用途是**排序**,不是闸门 —— 排错一位的代价远小于用错模型去卡闸。

⚠️ 2026-08-17 R1 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/audits/DESIGN-2026-08-17-FINAL-research-chain-remediation.md R1/R3
"""

from __future__ import annotations

from typing import Any

#: 邻近度加成的分档(到达所需交易日 → 供单优先级加成)
#  🔴 分档边界锚在**档案生产周期**上,不是拍脑袋:
#     生产周期 p90 = 9.28 天 ⇒ 10 日之外才开工必然来不及 ⇒ >10 日不给加成;
#     中位 0.94 天 ⇒ 2 日内可达的必须最优先(否则做完时行情已经走过)。
PROXIMITY_BANDS: tuple[tuple[float, int, str], ...] = (
    (0.0, 150, "已在可下注区"),
    (2.0, 120, "≤2 日可达"),
    (5.0, 80, "2~5 日可达"),
    (10.0, 40, "5~10 日可达"),
)
#: 超出最后一档 → 0 加成(不是负分:它仍然该被日历兜底刷到,只是不插队)
PROXIMITY_BONUS_FAR = 0
#: 波动率拿不到时的加成 —— 🔴 取**中间档**而不是 0。
#  取 0 = 「算不出就当它很远」,那会让新上市/停牌复牌/数据缺口的票**系统性排最后**,
#  而那批恰恰是最可能出机会的。取满档也不对(会让缺数据的票插队)。
PROXIMITY_BONUS_UNKNOWN = 40


def entry_gap_pct(px: float | None, sweet: float | None, confirm: float | None) -> float | None:
    """现价到**最近一条进场边**还差百分之几 · 已在可下注区返 0.0 · 算不出返 None.

    可下注区 = 现价 ≤ `forward_sweet_price`(回调甜点已到)
             或 现价 ≥ `breakout_confirm_price`(放量突破已确认)。
    夹在两边中间 = 还没到任何一个进场条件 ⇒ 取到两条边的较小距离。
    """
    if px is None or px <= 0 or sweet is None or confirm is None:
        return None
    if sweet <= 0 or confirm <= 0:
        return None
    if px <= sweet or px >= confirm:
        return 0.0
    return min(px / sweet - 1.0, confirm / px - 1.0) * 100.0


def days_to_reach(gap_pct: float | None, vol_pct: float | None) -> float | None:
    """到达进场价大致还需几个交易日 = (距边% / 日波动%)² · 算不出返 None."""
    if gap_pct is None:
        return None
    if gap_pct <= 0:
        return 0.0
    if vol_pct is None or vol_pct <= 0:
        return None
    return round((gap_pct / vol_pct) ** 2, 2)


def proximity_bonus(days: float | None) -> int:
    """到达所需交易日 → 供单优先级加成(0~150)."""
    if days is None:
        return PROXIMITY_BONUS_UNKNOWN
    for limit, bonus, _ in PROXIMITY_BANDS:
        if days <= limit:
            return bonus
    return PROXIMITY_BONUS_FAR


def proximity_label(days: float | None) -> str:
    """给卡面/日志用的人话档位(与 `proximity_bonus` 同一张表,不另写一份)."""
    if days is None:
        return "波动率未知"
    for limit, _, label in PROXIMITY_BANDS:
        if days <= limit:
            return label
    return ">10 日可达"


def assess(
    *, px: float | None, sweet: float | None, confirm: float | None, vol_pct: float | None
) -> dict[str, Any]:
    """一次算完 · 返 {gap_pct, days, bonus, label}(供单侧与卡面侧共用同一份判据)."""
    gap = entry_gap_pct(px, sweet, confirm)
    days = days_to_reach(gap, vol_pct)
    return {
        "gap_pct": None if gap is None else round(gap, 2),
        "days": days,
        "bonus": proximity_bonus(days),
        "label": proximity_label(days),
    }


__all__ = [
    "PROXIMITY_BANDS",
    "PROXIMITY_BONUS_FAR",
    "PROXIMITY_BONUS_UNKNOWN",
    "assess",
    "days_to_reach",
    "entry_gap_pct",
    "proximity_bonus",
    "proximity_label",
]
