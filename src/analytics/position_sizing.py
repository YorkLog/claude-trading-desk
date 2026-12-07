"""仓位计算 · 风险预算定量纯函数(DEC-181 建 · DEC-193 P3 主算法 · DEC-198 RR 前置开关已随 DEC-218 D7 退役)

治 ISSUE-0815K:**全系统没有任何仓位计算函数**。N 笔买入决策里只有 N 笔填了
`kelly_fraction`,8 月下注单平均目标权重 N(上限 20%)——
而那个数**不由任何规则产生,是 LLM 每晚自由裁量的结果**。

同时落哲学层第 7 条第 4 款「建议侧无偏」(DEC-181 · 用户 2026-08-15 拍板):

    系统给出的目标权重必须是对最优的**无偏估计**。禁止因为「用户可能执行不成 /
    可能不照做」而预先打折。执行侧的不确定性属于人在环中那一侧,不得反向传导进建议侧。

🔴 **本模块对第 4 款的机械保证 = 函数签名里没有任何执行侧输入。**
没有「历史成交率」「用户照做概率」「上次是不是没执行」这类参数,
所以**在结构上不可能**为执行不确定性打折。这不是靠自觉,是靠接口面。
⚠️ 后人加参数时:任何描述「人会不会照做」的入参一律拒收 —— 那是第 4 款禁止的反向传导。

---

## 2026-08-21 · DEC-198(PLAN-2026-08-20 晚 2)· 前置开关换 RR 判(该 RR 闸 DEC-218 D7 退役)

**主算法一个字没动**(DEC-193 P3 · 2026-08-16 起):`仓位 = 单笔风险预算 ÷ 止损宽度`,
签名里没有 p —— 结构上不可能被历史盈亏影响,止损宽的票自然买得少,每笔亏损金额相同。

**换掉的是前置三道开关**(p 缺→fallback / f*≤0→no_edge / ev≤0→ev_gate):
它们全依赖校准概率与轨道先验赔率,而 R2 第一性重审实证两者都不是测量值
(p 三轨全 0.50 · BSS 全负 · swing 21 行同一个 EV 0.33)。换上的「几何闸」(`rr < 几何线` ⇒ size=0 ·
rr 算不出 ⇒ fallback)也已随 **DEC-218 D7** 退役 —— RR 只上卡面,不是闸也不是排序键。现行只剩一道:
- `stop_distance_pct` 缺 → fallback(止损宽度是风险预算主算法的分母,买入必有止损 ——
  record_trade_plan 落库下限闸与本模块同一把尺 `analytics.volatility`)

**凯利整链退役**(kelly_star / 分数凯利档 / kelly fallback 路径):它的每一条路径都要 p,
而 p 已无决策读方。🔴 **`kelly_raw` / `kelly_fraction` 两个恒 None 字段已于 DEC-208
(2026-08-31)整删** —— 它们零真实读方,只有一条测试在断言「它们是 None」;
留一个恒 None 的字段 = 邀请下一个人去把它填上(同「不留全零成本表」的判据)
(落库与读方向后兼容 · 勿删:删列式收缩走 expand/contract 另批)。

## 输出契约(不变)

永远返回 `PositionSizeResult`,**不返回裸 float、不抛业务异常**:
- `size` 为 None ⇒ 算不出(原因在 `reason`),调用方走 `fallback_cap` 并把
  `sizing_basis='fallback'` 落库 —— **这是可度量的降级,不是静默**。
- `size` 非 None ⇒ 全部中间量在结果里,**任何一笔事后都能复算**。

⚠️ DEC-181 + DEC-193 P3 + DEC-198 钦定 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from src.analytics.volatility import risk_based_size  # DEC-193 P3 · 波动率定量
from src.core.const_probe import probe_value
from src.core.logging import get_logger

logger = get_logger("db")

SINGLE_CAP: float = 0.25
#: 🔴 DEC-341 · 单只上限的成交额那一半(规则 `sizing.single_cap`):这只票近 20 个已收盘交易日日均成交额 × 本值 ÷ 权益,与 `SINGLE_CAP` 取小
#:   ① 定义:一只票的仓位不超过它 20 日日均成交额的 2%(出得去才算装得下 · 按比例 · 不出现绝对金额)
#:   ② 口径:日均成交额 = `liquidity_share.read_adv`(个股 `daily_quotes.amount` · ETF `etf_daily_quotes.amount_yuan` · 今天之前 20 根 · 不足 5 根 = 读不到)
#:   ③ 初值来源:规则 `sizing.single_cap` 原文 2%(DEC-341 · 主会话 2026-11-26 定);读不到 ⇒ 只用 25% 那一半并在回执写明
#:   ④ 修正触发:成交回报里同一只票一笔成交量占当日成交量 >5% 的次数每周 >1 ⇒ 复审(冲击成本读数)
#:   ⑤ 🔴 A 类(程序底线 · 主稿 L424「2% 与 10 两个数属 A 类底线」· 只由用户改 · 不进任何滚动)
SINGLE_CAP_ADV_PCT: float = 0.02
MAX_HOLDINGS_MIN = 4
MAX_HOLDINGS_MAX = 10

CASH_LINE: float = 1.0


# rule:env.gear_system_new_only
def headroom_pct(
    exposure_used_pct: float | None,
    gear_cap_pct: float | None = None,
) -> float:
    """组合侧「今日可装下」= min(现金线, 环境档总仓上限) − 实仓市值占比 · **全系统唯一算式**(DEC-215 D-1).

    🔴 2026-10-13(pending_work #898 · DEC-283 R1):`gear_cap_pct` = 环境档总仓位上限(正常 70% 等 ·
    `env_gear.GEAR_CAP_PCT`)。DEC-283 起快核按档位拦新买,而本算式原来只认现金线 ⇒ 10-12 夜实仓 78.6% >
    正常档 70%、快核会拦一切新买,证据包却仍印「今日可装下 9.6%」两口径并排矛盾。不传 = 旧口径(只认现金线)。
    ⚠️ 它是**上限**不是在途:与下面「在途不是入参」不冲突(档位是已拍板的程序底线,不是读数)。

    入参只有一个:`exposure_used_pct` = `holdings.active_exposure()["total_pct"]`(实仓市值面 · 0-1)。
    🔴 **在途预案不是入参**:它没花钱(DEC-215 §1.1);在途合计 / 全成交最坏敞口是读数不是闸。
    任何「现金线 − 实仓 − 在途」的写法都是把读数读回成上限 —— 2026-09-10 pm 槽正是这么算出
    「组合侧今天装不下任何新仓」(实仓 42.29% + 在途 62.30% = 104.59%),而真值是 57.71%。
    ⇒ `compute_position_size` 的 headroom 夹取 / 证据包 `_band_budget_lines` / 三份就绪包
    `render_capacity_lines` **全走这一个函数**,不许各带一份减法(签名无在途入参 · 单测钉住)。

    🔴 **DEC-332 §5.3(2026-11-11 · 用户拍板(略))**:已退役 DEC-287 H-2 的系统口径(自主仓不占档 ·
    `system_used_pct` / `user_pct` 两参已删) ⇒ 档位那一侧 = 档位 − 全部实仓,与快核同一把尺。
    """
    used = float(exposure_used_pct or 0.0)
    cash_side = CASH_LINE - used
    if gear_cap_pct is None:
        return max(0.0, cash_side)
    return max(0.0, min(cash_side, float(gear_cap_pct) - used))


# 算不出时给调用方的保守顶(闸门 18 light 档同档位)· 必须配 sizing_basis='fallback' 落库
FALLBACK_CAP = 0.03

RISK_BUDGET_PCT: float = 3.0


@dataclass(frozen=True)
class PositionSizeResult:
    """仓位计算结果 · 全部中间量随行(事后可复算)."""

    size: float | None
    """目标总权重 0-1 小数(= target_position_pct 口径)· None = 算不出"""
    reason: str
    """'computed' 或算不出的具体原因(现行只有 stop_unavailable · rr 两个原因随 DEC-218 D7 退役)"""
    sizing_basis: Literal["computed", "fallback"]
    fallback_cap: float
    """算不出时调用方应使用的保守顶"""
    binding_constraint: str | None = None
    """最终夹住 size 的那一条(risk_budget=没被夹 · 其余 single_cap / headroom / concentration)·
    🔴 `track_cap`(DEC-214 C-3)与 `rr_gate`(DEC-218 D7)已删,不会再出现(历史行里仍可能看到)"""
    solo_size: float | None = None
    """⭐ **独立仓位**(AUDIT-2026-08-31 A-03/A-06 · 建议侧解绑)——
    只被**候选自身属性**夹过的目标权重:风险预算 × 折价 + 单只上限。
    **不含任何组合侧夹取**(headroom / concentration)。

    🔴 治本原则(AUDIT-2026-08-31 §1):
    **建议侧只回答「值不值得买、该买多大」,永不打折;组合与时间只回答「今天能不能装下」。**
    `solo_size` 是前一个答案,`size` 是后一个答案 —— 两个必须并排出现,
    后者不许把前者改写成 0,也不许把它从清单里删掉。

    ⚠️ `single_cap` 留在 solo 侧是**刻意的**:单只上限是「一笔下注最大能有多大」的风控纪律,
    是这一笔自己的属性;而 headroom / concentration 以「组合现在装了多少」为分母,
    换一个账户/换一天,答案就变 —— 那才是「今天能不能装下」。
    """
    solo_binding: str | None = None
    """夹住 `solo_size` 的那一条(risk_budget / single_cap)· 二选一,不会有别的(`rr_gate` 随 DEC-218 D7 删)"""
    inputs: dict[str, Any] = field(default_factory=dict)
    """全部入参快照 · 落库用(可复算的前提)"""


# rule:sizing.single_cap
def compute_position_size(
    *,
    rr: float | None,
    exposure_used_pct: float = 0.0,
    same_chain_pct: float = 0.0,
    chain_cap: float | None = None,
    stop_distance_pct: float | None = None,
    size_discount: float = 1.0,
    gear_cap_pct: float | None = None,
    probe: bool = True,
) -> PositionSizeResult:
    """算目标总权重(0-1 小数)· 风险预算主算法 + 单只上限/敞口/集中度夹取.

    `gear_cap_pct`(#898 · DEC-283 R1)只进组合侧 headroom 夹取(「今日可装下」),**不碰 `solo_size`**(建议侧在单只上限处定格)。

    - 🪦 市场级仓位系数形参 `risk_factor` / `risk_factor_basis`(DEC-261 D1 / DEC-270 ② · DEC-283 R8 起恒按 1.0 算 · 只留痕)
      DEC-342 死件确认删(12-03):环境只由环境档管一次(用户 2026-10-11(略)),风险预算不乘任何市场级系数。

    入参(**全部是标的与组合侧的量 · 无任何执行侧输入 —— 见模块 docstring 第 4 款保证**):
    - rr:该笔真实价位的盈亏比 (目标−入场)/(入场−止损)· **只进 `inputs` 留痕上卡面**
      (🔴 DEC-218 D7:RR 不再是闸也不是排序键 —— 几何闸 `rr_gate` 与「rr 缺 ⇒ fallback」
      两条随 RR 线退役;缺目标价不再是落选理由,仓位照算)。
    - exposure_used_pct:组合当前已用敞口(0-1 · **权益口径,账户全现金无融资**)
    - same_chain_pct / chain_cap:同产业链已占比与其上限(None = 不夹)
    - stop_distance_pct:**止损宽度(百分数)= 风险预算主算法的分母**(DEC-193 P3)。
      缺它 = 算不出 → fallback(可度量的降级,不是静默)。
    - size_discount:市值折价(0-1 · DEC-272 ⑧ 起恒 1.0)· **乘在 size 上,不进资格判定**;
      位置折价 D 自 DEC-314 A-3 起只印不乘(调用方不再把它传进来 · 仓位只按风险预算 ÷ 止损宽度)。
    🔴 `track` 形参随 DEC-218 D5 三轨退净删除(DEC-214 起它就不改变任何数值)。

    返回:恒为 PositionSizeResult(不抛业务异常)
    """
    inputs: dict[str, Any] = {
        "rr": rr,  # 只上卡面(DEC-218 D7)
        "exposure_used_pct": exposure_used_pct,
        # 🔴 DEC-214 C-3b:杠杆整体移除 ⇒ 总敞口只对**现金线**(满仓 = 100% 权益)。
        #    留这一行是为了落库可复算时看得见「当时的线是 1.0」,不是留一个可调参数。
        "cash_line": CASH_LINE,
        "same_chain_pct": same_chain_pct,
        "chain_cap": chain_cap,
        "stop_distance_pct": stop_distance_pct,
        "size_discount": size_discount,
    }

    def _fail(reason: str) -> PositionSizeResult:
        return PositionSizeResult(
            size=None,
            reason=reason,
            sizing_basis="fallback",
            fallback_cap=FALLBACK_CAP,
            inputs=inputs,
        )

    if stop_distance_pct is None:
        # 止损宽度是主算法分母 · 缺它算不出(可度量的降级 · 不是静默)
        return _fail("stop_unavailable")
    # 🔴 DEC-218 D7:`rr_gate`(几何闸 · size=0)与「rr 缺 ⇒ fallback」已删 —— RR 只上卡面。

    # ── DEC-193 P3 · 主算法 = 风险预算 ÷ 止损宽度(签名里没有 p · 不读任何历史胜率)──
    # 🔴 DEC-283 R8:市场级仓位系数退役(环境只由环境档管一次)· 风险预算不乘任何系数(形参 DEC-342 删)
    base = risk_based_size(
        risk_budget_pct=RISK_BUDGET_PCT,  # DEC-214 C-1 单值
        stop_distance_pct=stop_distance_pct,
    )
    if base is None:
        return _fail("stop_unavailable")
    # ⭐ 位置/市值折价乘在 size 上(0-1 · 夹取前)—— 折价的语义是「少买」,不是「不许买」。
    _disc = min(max(float(size_discount), 0.0), 1.0)
    size, binding = base * _disc, "risk_budget"
    inputs["sizer"] = "risk_budget"
    if _disc < 1.0:
        inputs["size_discount_applied"] = round(_disc, 4)

    # ── 逐条夹取 · 记住是哪一条夹住的(卡面要显示"为什么只有这么多")──
    def _clamp(cap: float | None, name: str) -> None:
        nonlocal size, binding
        if cap is not None and size > cap:
            size, binding = cap, name

    _clamp(SINGLE_CAP, "single_cap")
    # ⭐ AUDIT-2026-08-31 A-03/A-06 · **建议侧在这里定格**:上面两步(风险预算 × 折价 →
    #    单只上限)读的全是这一笔自己的属性;下面两步读的全是「组合现在装了多少」。
    #    分界线画在这里 = 治本原则的机械形态,不是一个方便的中间量。
    solo_size, solo_binding = round(size, 4), binding
    # `probe=False`(重大修复 · 2026-11-23):盯盘面成员表每拍对上千只票算「上限股数」,那不是一笔决策,
    # 每只都打一行会把 17:50 解析的常量遥测淹掉(W2a 评审 H 节)—— 批量读数的调用方关掉,决策路径照旧缺省打。
    if probe:
        probe_value(  # ISSUE-0817C 轨2:风险预算常量落成的独立仓位分布(%)· 哪一条夹住随行
            "position_sizing.RISK_BUDGET_PCT",
            value=round(solo_size * 100.0, 3),
            binding=solo_binding,
            risk_budget_pct=RISK_BUDGET_PCT,
            stop_distance_pct=stop_distance_pct,
        )

    # 🔴 DEC-214 C-3:分带 cap(`track_cap`)整删 —— 组合侧只剩现金线与集中度两条。
    _clamp(headroom_pct(exposure_used_pct, gear_cap_pct), "headroom")  # 唯一算式 · 在途不是减数
    if gear_cap_pct is not None:
        inputs["gear_cap_pct"] = gear_cap_pct
    if chain_cap is not None:
        _clamp(max(0.0, chain_cap - same_chain_pct), "concentration")

    return PositionSizeResult(
        size=round(size, 4),
        reason="computed",
        sizing_basis="computed",
        fallback_cap=FALLBACK_CAP,
        binding_constraint=binding,
        solo_size=solo_size,
        solo_binding=solo_binding,
        inputs=inputs,
    )


# ══ 🔴 DEC-341 · 程序底线的仓位三件(单只上限两半取小 · 持仓只数随单只上限 · 股数上限四个数取最小)══════════════
#: 哪个数在起作用 ⇒ 回执一句
SHARE_CAP_BINDING_CN: dict[str, str] = {
    "risk_budget": "以损定仓(风险预算 ÷ 灾难止损宽度)在起作用",
    "single_cap_equity": "单只上限(权益 25%)在起作用",
    "single_cap_adv": "单只上限(成交额)在起作用",
    "gear": "环境档余量(顺势账)在起作用",
    "lot": "最小申报单位在起作用(一手都装不下)",
}


# rule:sizing.single_cap
def single_cap_pct(equity: float | None, adv20_amount: float | None) -> dict[str, Any]:
    """这只票的单只上限(纯函数)= min(权益 × `SINGLE_CAP`, 20 日日均成交额 × `SINGLE_CAP_ADV_PCT`)÷ 权益
    ⇒ `{pct, binding: 'equity' | 'adv', adv_pct, note}` · 日均成交额读不到 ⇒ 只用 25% 那一半(`note` 写明)."""
    if adv20_amount is None or not adv20_amount > 0:
        return {
            "pct": SINGLE_CAP,
            "binding": "equity",
            "adv_pct": None,
            "note": "20 日日均成交额读不到 ⇒ 单只上限只用权益 25% 那一半",
        }
    if equity is None or not equity > 0:
        return {
            "pct": SINGLE_CAP,
            "binding": "equity",
            "adv_pct": None,
            "note": "权益读不到 ⇒ 成交额那一半折不成比例",
        }
    adv_pct = float(adv20_amount) * SINGLE_CAP_ADV_PCT / float(equity)
    if adv_pct < SINGLE_CAP:
        return {"pct": adv_pct, "binding": "adv", "adv_pct": adv_pct, "note": None}
    return {"pct": SINGLE_CAP, "binding": "equity", "adv_pct": adv_pct, "note": None}


# rule:sizing.holdings_count_dynamic
def max_holdings_actual(
    gear_cap_pct: float | None,
    *,
    equity: float | None,
    positions: Sequence[Mapping[str, Any]],
    empty_single_pct: float | None,
) -> dict[str, Any]:
    """持仓只数上限(纯函数 · 🔴 全盘复盘 12-03 B-6 · 用户 12-03 13:11 拍板 · #1416 · M034 · M135)
    = ceil(当拍生效档上限 ÷ 当前全部持仓的**实际**平均仓位)夹在 [`MAX_HOLDINGS_MIN`, `MAX_HOLDINGS_MAX`].

    - 平均仓位 = Σ 全部持仓市值 ÷ 权益 ÷ 持仓只数(按市值 · **不含正在核的这一单** · 三本账的仓都算 · 在途未成交买单不算 ·
      今天卖光的仓不算 —— 调用方只传 `shares > 0` 的仓);
    - `positions` 每项 `{code, market_value, cost_value, price_basis}`:`price_basis='cost'` 或市值读不到 ⇒ 那一只按成本算,
      `line` 印「按成本算」;
    - 空仓 ⇒ 平均仓位取本单的单只上限 `empty_single_pct`(权益 25% 与 20 日日均额 2% 取小 · `single_cap_pct`);
    - 权益读不到 ⇒ 按旧算法(本单的单只上限 `empty_single_pct` · 调用方传 `single_cap_pct` 的结果)并印「权益缺」;
      单只上限也没给 ⇒ 平均仓位为 0 ⇒ 下限;
    - 档位读不到 ⇒ 下限(`raw=None`)。
    ⇒ `{n, gear_cap_pct, avg_pos_pct, avg_basis, n_positions, raw, line}`(`avg_basis` ∈ market / cost / empty_single /
    equity_missing)。旧口径「除以平均**单只上限**」的结果总落在下限 4(11-30 11:24 起 266 条叫醒被它挡 · 实仓平均约
    6.4%)⇒ 已改;旧函数 `max_holdings` 三处展示读方换完后已删(DEC-342 死件 · 12-04)。
    """
    gear = None if gear_cap_pct is None else float(gear_cap_pct)
    n_pos = len(positions)
    if gear is None or not gear > 0:
        return {
            "n": MAX_HOLDINGS_MIN,
            "gear_cap_pct": gear_cap_pct,
            "avg_pos_pct": None,
            "avg_basis": None,
            "n_positions": n_pos,
            "raw": None,
            "line": f"只数上限 {MAX_HOLDINGS_MIN}(档位读不到 ⇒ 取下限)",
        }
    single = float(empty_single_pct) if empty_single_pct and empty_single_pct > 0 else 0.0
    if n_pos == 0:
        avg, basis = single, "empty_single"
        note = f"空仓 ⇒ 平均仓位取单只上限 {single:.1%}"
    elif equity is None or not float(equity) > 0:
        avg, basis = single, "equity_missing"
        note = f"权益缺 ⇒ 按单只上限 {single:.1%} 算"
    else:
        total = 0.0
        n_cost = 0
        for p in positions:
            mv = p.get("market_value")
            if mv is None or p.get("price_basis") == "cost":
                cv = p.get("cost_value")
                n_cost += 1
                total += float(cv if cv is not None else (mv or 0.0))
            else:
                total += float(mv)
        avg = total / float(equity) / n_pos
        basis = "cost" if n_cost else "market"
        note = f"{n_pos} 只持仓实际平均仓位 {avg:.1%}" + (
            f"(其中 {n_cost} 只市值读不到 · 按成本算)" if n_cost else ""
        )
    if not avg > 0:
        return {
            "n": MAX_HOLDINGS_MIN,
            "gear_cap_pct": gear,
            "avg_pos_pct": avg,
            "avg_basis": basis,
            "n_positions": n_pos,
            "raw": None,
            "line": f"只数上限 {MAX_HOLDINGS_MIN}(平均仓位为 0 ⇒ 取下限 · {note})",
        }
    raw = math.ceil(gear / avg - 1e-9)
    n = max(MAX_HOLDINGS_MIN, min(MAX_HOLDINGS_MAX, raw))
    return {
        "n": n,
        "gear_cap_pct": gear,
        "avg_pos_pct": round(avg, 6),
        "avg_basis": basis,
        "n_positions": n_pos,
        "raw": raw,
        "line": f"只数上限 {n}(档位 {gear:.0%} ÷ 平均仓位 {avg:.1%} = {raw}"
        + (f" ⇒ 夹到 {n}" if n != raw else "")
        + f" · {note})",
    }


# rule:sizing.risk_budget_only
def share_cap(
    *,
    equity: float | None,
    price: float | None,
    lot: int,
    risk_pct: float | None,
    single: dict[str, Any],
    used_pct: float,
    gear_room_pct: float | None,
) -> dict[str, Any]:
    """股数上限(纯函数)= 四个数取最小:① 以损定仓 `risk_pct`(风险预算 ÷ 灾难止损宽度)② 单只上限 `single['pct']`
    ③ 这本账的预算余量 `gear_room_pct`(顺势账 = 环境档余量 · 逆向 / 事件 = None 没有这一项)④ 按最小申报单位 `lot` 取整。
    ①② 扣掉这只票的持仓与在途 `used_pct`;③ 已是「档位 − 全部持仓 − 在途」。⇒ `{risk_room_pct, single_room_pct, gear_room_pct,
    lot, max_shares, binding, binding_cn}`(算不出的格 None · 权益或价读不到 ⇒ max_shares None)。"""
    # 次序 = 并列时认谁在起作用:单只上限 → 档位余量 → 以损定仓(以损定仓本身已被单只 25% 夹过 · 并列 = 单只上限在夹)
    rooms: dict[str, float] = {}
    s_key = "single_cap_adv" if single.get("binding") == "adv" else "single_cap_equity"
    rooms[s_key] = float(single["pct"]) - used_pct
    if gear_room_pct is not None:
        rooms["gear"] = float(gear_room_pct)
    if risk_pct is not None:
        rooms["risk_budget"] = float(risk_pct) - used_pct
    out: dict[str, Any] = {
        "risk_room_pct": None if "risk_budget" not in rooms else round(rooms["risk_budget"], 6),
        "single_room_pct": round(rooms[s_key], 6),
        "single_cap": single,
        "gear_room_pct": None if gear_room_pct is None else round(float(gear_room_pct), 6),
        "lot": int(lot),
        "max_shares": None,
        "binding": None,
        "binding_cn": None,
    }
    if not equity or not price or not equity > 0 or not price > 0:
        return out
    binding = min(rooms, key=lambda k: rooms[k])
    room = max(0.0, rooms[binding])
    lots = int(room * float(equity) / float(price) / int(lot) + 1e-6)  # 比例折回股数的浮点舍入余量
    out["max_shares"] = lots * int(lot)
    if lots == 0:
        binding = "lot"
    out["binding"] = binding
    out["binding_cn"] = SHARE_CAP_BINDING_CN[binding]
    return out


__all__ = [
    "CASH_LINE",
    "FALLBACK_CAP",
    "MAX_HOLDINGS_MAX",
    "MAX_HOLDINGS_MIN",
    "PositionSizeResult",
    "RISK_BUDGET_PCT",
    "SHARE_CAP_BINDING_CN",
    "SINGLE_CAP",
    "SINGLE_CAP_ADV_PCT",
    "compute_position_size",
    "headroom_pct",
    "max_holdings_actual",
    "share_cap",
    "single_cap_pct",
]
