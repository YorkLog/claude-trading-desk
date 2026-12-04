"""交易几何单一真相(DEC-198 · 2026-08-21 起 · 其 RR 闸已随 DEC-218 D7 退役)—— 曾为「EV 口径单一真相」(DEC-181)

## 2026-08-21 · 几何闸替代 EV 闸(DEC-198 · PLAN-2026-08-20 晚 2 ·用户拍板 R3)

**为什么换**(R2 第一性重审 `DESIGN-2026-08-20-first-principles-rebuild.md` A1):
- EV = 校准概率 × 轨道赔率 的两个因子**都不是测量值**:
  p 三轨全 = 0.50(t1 n=1 / core n=0 / swing 收缩归 0.5)、BSS 全轨全窗为负
  (概率项不强于「永远报基率」);赔率是轨级先验常数(swing +12/−8 · PD7 拍的)
  ⇒ **swing 22 行过门 EV 只有 2 个不同值 / 21 行同一个 0.33** —— 它从未分辨过任何东西。
- p≡0.50 时 EV>0 ⇔ win>loss ⇔ RR>1 —— 旧闸**实际上一直是一个退化的 RR 闸**,
  换成 RR 判据是从退化条件回到显式条件,不是换哲学(那道 RR 闸本身又随 DEC-218 D7 退役)。
- 校准(model_calibration / winrate_strata / BSS)**照算照存,决策读方清零**:
  温度计不拆,拆的是它对油门的控制权(A1 原文)。

**新闸**:盈亏比 RR = (目标−入场)/(入场−止损) ≥ 该笔的几何线,
入场/止损/目标全为**该笔真实价格**(止损经波动率下限 `analytics.volatility`)。
保本胜率 p* = 1/(1+RR) 纯几何,升卡面展示(「这笔需要 X% 胜率才不亏」,判断权给人)。

## 已退役(2026-08-21 · 别再引用)

`expected_value()` / `edge_pp()` / `phase_odds()` / `phase_bucket_label()` / `ODDS` /
`PHASE_BUCKET` —— 全部决策读方已摘除。轨道先验赔率常数随之退役
(几何闸的 win/loss 距离来自真实价位,不再有轨级常数)。
实测赔率对照(`realized_odds`)保留 —— 它读真实平仓周期,是温度计不是先验。

## 🔴 2026-09-04 · DEC-218 D7:RR 线整体退役 —— RR 只上卡面与兑现腿

`RR_MIN_BY_TRACK`(轨道线 → 锚点常量)随 `realization` 的 RR 线族一并删除:
**RR 不再是任何闸也不是排序键**。本模块只剩纯几何恒等式(`rr_from_prices` / `breakeven_p`)
与市值折价(只进 size)。不许在这里再立任何「线」。

## 保留的两件(DEC-198 时期留下 · RR 闸已随 DEC-218 D7 退役)

- `mcap_win_factor`:市值折价 —— 2026-08-19 起**已只进 size**(乘 `size_discount` 压仓位,
  不进资格判定 · DEC-197 G1),RR 判据时期语义也不变:巨市值买得少,不是不买(哲学 7①)。
  🔴 DEC-214:**`core` 豁免整条删** —— 唯一调用方 `evidence_pack_render` 传的是窗口带的
  派生标签,而窗口带在 DEC-214 之后只产 `t1`/`swing` ⇒ 那个分支不可达,
  且它本身就是一条「按带切换的常量」(DEC-214 §1.3 明令不再有)。
- `breakeven_p`:保本胜率(纯几何恒等式 · 赌徒破产闭式解)—— 从 (win,loss) 或 RR 都能算,
  几何闸时代它是卡面主展示字段之一。

## 🔴 沿革裁定原样保留(照字面改会闯祸)

- **不计交易摩擦**(用户2026-08-15 拍板 · DEC-181):(略)。
  RR 的三价里**不要加滑点/佣金修正** —— 加之前先看 `DESIGN-2026-08-15-C` §6.2 判定表。
- 刻意不留全零成本表:留一个全零的表 = 邀请下一个人去把它填上。

⚠️ DEC-198 钦定(2026-08-21)· 重大变更需用户当场拍板 · 不允许凭感觉删除
⚠️ **不许在别处复制 RR 公式与轨道线常数** —— 两份并存正是 DEC-181 建本模块要根治的病。
"""

from __future__ import annotations

# 🔴 `RR_MIN_BY_TRACK`(轨道线锚点)随 DEC-218 D7 删除(2026-09-04)—— RR 无线。


def mcap_win_factor(mcap_yi: float | None, track: str) -> float:
    """市值折价系数(**只进 size_discount 压仓位 · 不进资格判定** · DEC-197 G1).

    🔴 DEC-272 ⑧(2026-10-07)起阶梯清空 ⇒ **恒返 1.0**(全市场长历史里大票不比小票差 · 证据见 `_MCAP_WIN_FACTOR_LADDER` 注释)。
    原依据(2026-08-19 自家买入分桶:>3000 亿 n=33 −10.01pp / 1000-3000 亿 n=29 +0.30pp)是系统自己的小样本,已被推翻。
    🔴 否掉的方案(别再提):硬闸「≤1000 亿才许首建」—— 与哲学 7「不限市值」冲突。
    🔴 DEC-214:`track` 已不改变本函数的答案(原 `core` 豁免随 core 退出下注层删),
    形参保留是为了调用面不动 + 将来若再出现按标签的折价能有位置放。
    """
    del track  # DEC-214:不再按标签分叉 —— 留形参不留分支
    if mcap_yi is None or mcap_yi <= 0:
        return 1.0
    for threshold, factor in _MCAP_WIN_FACTOR_LADDER:
        if float(mcap_yi) >= threshold:
            return factor
    return 1.0


_MCAP_WIN_FACTOR_LADDER: tuple[tuple[float, float], ...] = ()


def rr_from_prices(entry: float | None, stop: float | None, target: float | None) -> float | None:
    """盈亏比 RR = (目标−入场)/(入场−止损) · **三价全为真实价格** · 算不出返 None(不猜).

    None 的四种成因(全部如实降级,调用方标 `rr_basis`):
    - 任一价缺失 / 非正
    - 止损 ≥ 入场(止损价必须在入场下方 —— 买入侧几何的定义域)
    - 目标 ≤ 入场(目标必须在入场上方;目标已越过 = 该口径给不出正赔率,是结论不是 bug,
      与 `core_odds_from_anchor` 的 above_mid 语义同族)
    """
    if entry is None or stop is None or target is None:
        return None
    e, s, t = float(entry), float(stop), float(target)
    if e <= 0 or s <= 0 or t <= 0 or s >= e or t <= e:
        return None
    return round((t - e) / (e - s), 4)


def breakeven_p(win_pct: float, loss_pct: float) -> float | None:
    """**保本胜率** `p* = loss/(win+loss)` —— 纯几何恒等式(赌徒破产闭式解 · DEC-193 P2)。

    无漂移随机游走下先碰止盈/止损的概率有闭式解:上轨距 a、下轨距 b ⇒ P(先碰上)=b/(a+b)。
    🔴 它为什么重要:赔率是我们**自己放的**(止损放哪、止盈放哪),保本胜率是赔率**算出来的**
    —— 卡面显示「这笔需要 X% 胜率才不亏」,判断权给人(DEC-198:几何闸时代的主展示字段)。
    赔率非正 → None(算不出不猜;不抛 —— 它上卡面,不该因一行坏数据带挂整包)。
    """
    if win_pct is None or loss_pct is None or win_pct <= 0 or loss_pct <= 0:
        return None
    return round(loss_pct / (win_pct + loss_pct), 6)


def breakeven_p_from_rr(rr: float | None) -> float | None:
    """保本胜率的 RR 形式 · p* = 1/(1+RR)(与 breakeven_p(win,loss) 恒等 · 单测钉住)."""
    if rr is None or rr <= 0:
        return None
    return round(1.0 / (1.0 + float(rr)), 6)


__all__ = [
    "breakeven_p",
    "breakeven_p_from_rr",
    "mcap_win_factor",
    "rr_from_prices",
]
