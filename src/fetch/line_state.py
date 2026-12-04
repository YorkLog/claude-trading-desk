"""线状态(DEC-312 · 2026-10-28 · 铁律 51)—— 派发 / 待分流按**这条线自己的读数**判 · 0-LLM 纯函数 · 夜里与白天同一把尺

## 它治的病

R3 原来用**昨日龙头一只票**的价格判整条线是否派发(断板当天待分流 · 次日分流失败 = 派发确认)。10-28 机器人线:
昨日龙头 603528 最低 −9.85%,线内封板 13 → 53 家、000678 晋级 5 板(高于昨日 4 板)、炸板率 35% → 21% —— 线在扩张,
R3 冻了它一天;同日午后线真的退潮(封板峰值 59 → 34 · 炸板率 51%),R3 拦对了也只是因为那一只票恰好跌停。
判的是线,量的就得是线(铁律 51)。龙头断板只是「高度」里的一个事实。

## 五类读数(同一条线 · 一天 · 与前一天比)

- **H 高度**:今日线内最高封板 < 昨日线内最高板(今日没人封到昨天的高度 · 断层)· 昨日最高 < 2 板不判(首板线不谈高度)。
  龙头断板而有人接上 = 换龙 ⇒ 不成立。🔴 今日一只都没封 ⇒ 不计 H(和 B 是同一个事实 · 评审回修 · 否则早盘还没封板的小线两类白送)。
  🔴 **停牌的票今天不带任何信息,不是断板**(台账 #1250 C · 2026-11-23 主会话取(甲)):「昨日最高板」剔掉今天停牌的票;
  停牌期间它的高度挂在每天的 `LineDay.halted_heights` 上,复牌那天没封 ⇒ 照常算进昨日高度(复牌首日断板照常成立)。
  实例 605255 天普股份:11-13 4 板(算力 #912 线龙头)· 11-16 ~ 11-18 停牌核查 · 11-19 复牌一字跌停 ——
  旧判法 11-16 印「H 高度断层(今日最高 1 板 < 昨日 4 板)」(4 板就是停牌的它)。「真成交」= 量 · 额 · 最高价都 > 0(`analytics.consensus.is_traded`)。
- **B 广度**:今日线内封板家数 ≤ 昨日 × `LINE_SHRINK_FRAC`(昨日 ≥ `LINE_BREADTH_MIN_PREV` 家才判)· 盘中昨日按此刻累积系数折算,
  另比**今日峰值**(冲高后当天回落过半同样成立)。
- **L 亏钱效应**:线内炸板率 ≥ `LINE_BLOWUP_RATE_MIN`(封 + 炸 ≥ `LINE_BLOWUP_MIN_DENOM`)∨ 线内跌停 ≥ `LINE_LIMIT_DOWN_MIN`。
- **M 昨停股今日亏钱**:线内昨日涨停股今日溢价显著转负(DEC-272 ② 口径 · 线 − 全市场 < −2·sd/√n ∧ n ≥ 5 · sd = 全市场昨停股横截面)
  ∨ 其中大面(≤ −半个板幅)≥ `LINE_BIG_LOSS_MIN` 只 —— 🔴 两样量的是同一批票今天怎样,合成一类(评审回修 ·用户2026-10-28(略):
  分开算会一跌就白送两类、盘中两拍确认也成假的)。

- **价**(全盘复盘 12-03 · DEC-342 · `price_class`):P 价格广度转弱 ∧ T 跨日破位两条同时成立才算一类(题材线与簇共五类);
  板块与当天 0 封 0 炸的对象**只看价**(`rule_set_for`)。

## 状态(机器初判 · 夜里一天一拍 · 盘中 5 分钟一拍 · 同一把尺 `judge_state` · 规则 `phase.line_state`)

- **待分流** = ≥ `LINE_PENDING_MIN_CLASSES` 类成立(进出各要连续两拍)⇒ **必答读数,不拦**(买入第 ① 行所认的对象处在待分流 ⇒
  五行里多答一句分流往哪边走的读数)
- **派发确认** = 连续两日 ≥2 类(盘中:昨夜待分流、今天连续两拍 ≥2 类)⇒ 题材簇 / 原因词线**默认拦**(先改判再买 · 持仓必出终态);
  板块的派发确认是**必答读数、不拦**(DEC-342 A-10)
- **再吸筹** = 待分流后 <2 类且封板家数不少于昨日 ⇒ 恢复
机器给的是初判,最终裁定归模型(研判场夜里 · 执行官盘中 · `judge.machine_initial_model_final`);多读数本身不贴着一个价位抖,
连续两拍是保险。快照未出(09:35 前)⇒ 按昨夜的态。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from typing import Any

#: B 广度:今日封板 ≤ 昨日 × 本值 ⇒ 收缩过半(逻辑初值 0.5 = 人话「线缩了一半」· 判据五件 `constant_registry`)
LINE_SHRINK_FRAC = 0.5
#: B 广度:昨日封板 < 本值的线不判广度(2 → 1 也算「过半」是噪声)
LINE_BREADTH_MIN_PREV = 3
#: L 亏钱效应:线内炸板率门槛(与环境档 `BLOWUP_LOSS_MIN` 同一把尺)与分母下限(DEC-272 `BLOWUP_MIN_DENOM` 同值)
LINE_BLOWUP_RATE_MIN = 0.40
LINE_BLOWUP_MIN_DENOM = 5
#: M 昨停股今日亏钱:线内昨日涨停股今日大面 ≥ 本值 · L 亏钱效应:线内跌停 ≥ 本值(两只以上 = 不是个股事故)
LINE_BIG_LOSS_MIN = 2
LINE_LIMIT_DOWN_MIN = 2
#: 几类同时成立才判待分流(逻辑初值 2:一类是一个面向的读数,两类独立读数同指一个方向才是线的状态)
LINE_PENDING_MIN_CLASSES = 2
#: H 高度:昨日线内最高板 < 本值不判(首板线不谈高度 · 与 R3 `LEADER_BREAK_MIN_BOARDS` 同值)
LINE_HEIGHT_MIN_PREV_BOARD = 2
#: 盘中:状态要连续几拍(快照 5 分钟一拍)一致才翻
LINE_LIVE_CONFIRM_TICKS = 2
#: M 溢价显著性(DEC-272 ② 同口径:线 − 全市场 < −Z·sd/√n ∧ n ≥ N)
LINE_PREMIUM_SIG_Z = 2.0
LINE_PREMIUM_SIG_MIN_N = 5

#: 待分流依据句的开头(预裁机械段位 why · 写口闸门 20 按它认 · 单一出处)
PENDING_MARK = "线待分流"
#: 派发确认的派发信号值(写口 `distribute_signal` 取值表 · 取代 `leader_break_confirmed`)
DISTRIBUTE_SIGNAL = "line_state_confirmed"
CLASS_ORDER = ("H", "B", "L", "M", "P")


@dataclass(frozen=True)
class LineDay:
    """一条线一天(或盘中一拍)的读数 · 缺 = None(该类判不了 · 不成立)."""

    n_up: int
    max_board: int
    n_blow: int | None = None
    n_limit_down: int | None = None
    big_loss: int | None = None
    premium_neg: bool | None = None
    #: 本线这一天的涨停票 ((码, 板数), …) · 次日判 H 时剔掉次日停牌的那几只(空 = 调用方没给 ⇒ 按 `max_board` 旧口径)
    boards: tuple[tuple[str, int], ...] = ()
    #: 本线这一天**停牌**的票 + 停牌前最后一个成交日的涨停板数(高度挂在停牌里 · 复牌那天照常比)
    halted_heights: tuple[tuple[str, int], ...] = ()
    #: 这一天停牌的全部票(不分线 · 判 H 时从昨日高度里剔掉)
    halted_codes: frozenset[str] = frozenset()
    #: 🔴 全盘复盘 12-03 · B3「价」一类的输入(P 价格广度转弱 · T 跨日破位)· None = 调用方没给 ⇒ 价类记「缺」
    price: PriceDay | None = None


#: 「价」一类的键(行为表 B3 · 与 H / B / L / M 并列)
PRICE_CLASS = "P"
#: 规矩两套(行为表 B3):题材线与簇 = 五类(H · B · L · M · 价)· 板块与当天成员 0 涨停 0 炸板的对象 = 只看价
RULE_LIMIT_AND_PRICE = "limit_and_price"
RULE_PRICE_ONLY = "price_only"


@dataclass(frozen=True)
class PriceDay:
    """对象一天(或盘中一拍)的价格读数 —— 「价」一类的输入(行为表 B3 · 缺 = None).

    - `med_pct` 成员涨幅中位(%)· `up_share` 上涨占比(0~100)· `up_floor` 这个对象自己近 20 日同一时刻上涨占比的滚动下尾
    - `eq_index` 对象等权指数此刻(20 个交易日前 = 100 · 成员按当天)· `eq_ma5` 它的 5 日均线 · `eq_high10` 近 10 日高点 ·
      `eq_atr20` 等权指数的 ATR20(指数点)· `atr_k` 回撤门槛倍数
    """

    med_pct: float | None = None
    up_share: float | None = None
    up_floor: float | None = None
    up_floor_basis: str = ""
    eq_index: float | None = None
    eq_ma5: float | None = None
    eq_high10: float | None = None
    eq_atr20: float | None = None
    atr_k: float | None = None


def _fmt(x: float | None, nd: int = 2) -> str:
    return "缺" if x is None else f"{x:.{nd}f}"


# rule:phase.line_state
def price_class(p: PriceDay | None) -> tuple[bool | None, str, dict[str, Any]]:
    """「价」一类成不成立(纯函数 · 行为表 B3)⇒ (True 成立 / False 不成立 / None 缺, 依据句, 读数).

    P 价格广度转弱 = 成员涨幅中位 < 0 ∧ 上涨占比 < 这个对象自己的滚动下尾;T 跨日破位 = 等权指数 < 5 日均线 ∨
    自近 10 日高点回撤 > k × ATR20。**P 与 T 同时成立才算「价」一类**(普通回落日两者一起动 · 分开计会把一次回落数成两类)。
    任一半判定为不成立 ⇒ 不成立;两半都没有判定为不成立而有一半读不到 ⇒ None(缺 · 不当不成立)。"""
    if p is None:
        return None, "价:读数缺", {}
    vals: dict[str, Any] = {
        "med_pct": p.med_pct,
        "up_share": p.up_share,
        "up_floor": p.up_floor,
        "up_floor_basis": p.up_floor_basis,
        "eq_index": p.eq_index,
        "eq_ma5": p.eq_ma5,
        "eq_high10": p.eq_high10,
        "eq_atr20": p.eq_atr20,
        "atr_k": p.atr_k,
    }
    # P 价格广度转弱
    p_hit: bool | None
    if (
        p.med_pct is not None
        and p.med_pct >= 0
        or p.up_share is not None
        and p.up_floor is not None
        and p.up_share >= p.up_floor
    ):
        p_hit = False
    elif p.med_pct is None or p.up_share is None or p.up_floor is None:
        p_hit = None
    else:
        p_hit = True
    below = None if p.up_share is None or p.up_floor is None else p.up_share < p.up_floor
    p_txt = (
        f"中位 {_fmt(p.med_pct)}% · 上涨占比 {_fmt(p.up_share, 1)}% "
        f"{'<' if below else '≥' if below is False else 'vs'} "
        f"下尾 {_fmt(p.up_floor, 1)}%({p.up_floor_basis or '口径缺'})"
    )
    # T 跨日破位
    t_ma: bool | None = None
    if p.eq_index is not None and p.eq_ma5 is not None:
        t_ma = p.eq_index < p.eq_ma5
    t_dd: bool | None = None
    dd = None
    if p.eq_index is not None and p.eq_high10 is not None and p.eq_atr20 is not None:
        k = p.atr_k if p.atr_k is not None else 1.5
        dd = p.eq_high10 - p.eq_index
        t_dd = dd > k * p.eq_atr20
    vals["drawdown_pts"] = round(dd, 4) if dd is not None else None
    t_hit: bool | None = (
        True
        if (t_ma is True or t_dd is True)
        else (False if (t_ma is False and t_dd is False) else None)
    )
    t_txt = (
        f"等权指数 {_fmt(p.eq_index)} {'<' if t_ma else '≥' if t_ma is False else 'vs'} 5 日线 {_fmt(p.eq_ma5)}"
        f" · 近 10 日高 {_fmt(p.eq_high10)} 回撤 {_fmt(dd)} vs {_fmt(p.atr_k, 1)} × ATR20 {_fmt(p.eq_atr20)}"
    )
    vals["P"], vals["T"] = p_hit, t_hit
    if p_hit is False or t_hit is False:
        return False, f"价不成立(P {p_txt} · T {t_txt})", vals
    if p_hit is True and t_hit is True:
        return True, f"价格转弱(P 广度:{p_txt} · T 破位:{t_txt})", vals
    return None, f"价:读数缺(P {p_txt} · T {t_txt})", vals


def prev_height(today: LineDay, prev: LineDay) -> tuple[int, str]:
    """H 类的「昨日线内最高板」与一句说明(纯函数 · 台账 #1250 C):剔掉**今天停牌**的票;昨天还在停牌、今天复牌的票按停牌前的板数算.

    调用方没给逐票板数(`boards` 与 `halted_heights` 都空)⇒ 原口径 `prev.max_board`、说明空。
    """
    if not prev.boards and not prev.halted_heights:
        return prev.max_board, ""
    gone = today.halted_codes
    kept = [(c, b) for c, b in prev.boards if c not in gone]
    carry = [(c, b) for c, b in prev.halted_heights if c not in gone]
    h = max([b for _c, b in kept] + [b for _c, b in carry], default=0)
    notes: list[str] = []
    dropped = sorted((c, b) for c, b in (*prev.boards, *prev.halted_heights) if c in gone and b > h)
    if dropped:
        notes.append(
            "昨日 " + " / ".join(f"{c} {b} 板" for c, b in dropped) + " 今日停牌 · 不是断板 · 不算"
        )
    if carry and max(b for _c, b in carry) >= h and h > max((b for _c, b in kept), default=0):
        notes.append(
            "含复牌票 "
            + " / ".join(f"{c} 停牌前 {b} 板" for c, b in carry if b == h)
            + " · 复牌首日照常比"
        )
    return h, (" · " + " · ".join(notes)) if notes else ""


def premium_significant_negative(
    line_pcts: Sequence[float], market_mean: float | None, market_sd: float | None
) -> bool | None:
    """线内昨日涨停股今日均值相对全市场是否显著转负(DEC-272 ② 口径 · 纯函数)· n 不够 / 全市场均值或 sd 缺 ⇒ None.

    sd = **全市场**昨日涨停股今日涨跌的横截面 sd(与夜里主线页 `premium_negative_sig` 同一把尺 · 评审回修:
    原用本线样本自己的 sd ⇒ 线内很齐时阈值趋零、白天与夜里两把尺)。
    """
    xs = [float(x) for x in line_pcts if x is not None and math.isfinite(float(x))]
    if len(xs) < LINE_PREMIUM_SIG_MIN_N or market_mean is None or market_sd is None:
        return None
    if not math.isfinite(market_sd) or market_sd <= 0:
        return None
    m = sum(xs) / len(xs)
    return (m - market_mean) < -LINE_PREMIUM_SIG_Z * market_sd / math.sqrt(len(xs))


# rule:phase.line_state
def class_thresholds(thresholds: Mapping[str, float] | None = None) -> dict[str, float]:
    """四类门槛(纯函数):调用方给的滚动现值(`rolling_thresholds.current` · 键见 `THRESHOLD_KEYS`)缺哪个 ⇒ 模块常量."""
    t = dict(thresholds or {})
    return {
        "shrink_frac": float(t.get("shrink_frac", LINE_SHRINK_FRAC)),
        "blowup_rate_min": float(t.get("blowup_rate_min", LINE_BLOWUP_RATE_MIN)),
        "limit_down_min": float(t.get("limit_down_min", LINE_LIMIT_DOWN_MIN)),
        "big_loss_min": float(t.get("big_loss_min", LINE_BIG_LOSS_MIN)),
    }


#: 四类门槛的滚动键(`rolling_thresholds.REGISTRY` · 线表每拍 / 夜里一次取现值 · 缺省 = 上面的模块常量)
THRESHOLD_KEYS: dict[str, str] = {
    "shrink_frac": "line_state.shrink_frac",
    "blowup_rate_min": "line_state.blowup_rate_min",
    "limit_down_min": "line_state.limit_down_min",
    "big_loss_min": "line_state.big_loss_min",
}


def line_classes(
    today: LineDay,
    prev: LineDay | None,
    *,
    prev_scale: float = 1.0,
    peak_up: int | None = None,
    thresholds: Mapping[str, float] | None = None,
    height_judged: bool = True,
) -> dict[str, str]:
    """今日成立的类 {H/B/L/M: 一句读数}(纯函数)· `prev_scale` = 盘中累积系数(夜里 1.0)· `peak_up` = 盘中今日峰值封板家数 ·
    `thresholds` = 四类门槛的滚动现值(缺 ⇒ 常量)· `height_judged=False` = 此刻还不到判高度的时刻(按同一时刻比 · H 不计)."""
    th = class_thresholds(thresholds)
    shrink, blow_min = th["shrink_frac"], th["blowup_rate_min"]
    ld_min, bl_min = th["limit_down_min"], th["big_loss_min"]
    out: dict[str, str] = {}
    if (
        height_judged and prev is not None and today.n_up > 0
    ):  # 0 封板 ⇒ 只算 B(同一个事实不计两类 · 评审回修)
        # 🔴 台账 #1250 C:昨日高度剔掉今天停牌的票(停牌不是断板)· 复牌票按停牌前板数照常比
        ph, ph_note = prev_height(today, prev)
        if ph >= LINE_HEIGHT_MIN_PREV_BOARD and today.max_board < ph:
            out["H"] = f"高度断层(今日最高 {today.max_board} 板 < 昨日 {ph} 板{ph_note})"
    b: list[str] = []
    # 🔴 全盘复盘 12-03 · B3 必修 ①(M094):依据句印**这一拍真用的门槛**(滚动值 · 累积系数),不写死「的一半」
    if prev is not None and prev.n_up >= LINE_BREADTH_MIN_PREV:
        base = prev.n_up * prev_scale
        if today.n_up <= base * shrink:
            sc = f" × 累积 {prev_scale:.2f}" if prev_scale < 1.0 else ""
            b.append(
                f"封板 {today.n_up} ≤ 昨日 {prev.n_up}{sc} × 门槛 {shrink:.2f} = {base * shrink:.1f}"
            )
    if peak_up is not None and peak_up >= LINE_BREADTH_MIN_PREV and today.n_up <= peak_up * shrink:
        b.append(
            f"存量 {today.n_up} ≤ 今日峰值 {peak_up} × 门槛 {shrink:.2f} = {peak_up * shrink:.1f}"
        )
    if b:
        out["B"] = "广度收缩(" + " · ".join(b) + ")"
    lo: list[str] = []
    if today.n_blow is not None:
        denom = today.n_up + today.n_blow
        if denom >= LINE_BLOWUP_MIN_DENOM and today.n_blow / denom >= blow_min:
            lo.append(
                f"炸板率 {today.n_blow / denom:.0%}({today.n_blow}/{denom})≥ 门槛 {blow_min:.0%}"
            )
    if today.n_limit_down is not None and today.n_limit_down >= ld_min:
        lo.append(f"线内跌停 {today.n_limit_down} 只 ≥ 门槛 {ld_min:g}")
    if lo:
        out["L"] = "亏钱效应(" + " · ".join(lo) + ")"
    mo: list[str] = []
    if today.premium_neg is True:
        mo.append("昨停溢价显著转负")
    if today.big_loss is not None and today.big_loss >= bl_min:
        mo.append(f"昨日涨停今日大面 {today.big_loss} 只 ≥ 门槛 {bl_min:g}")
    if mo:
        out["M"] = "昨停股今日亏钱(" + " · ".join(mo) + ")"
    # 🔴 全盘复盘 12-03 · B3:第五类「价」(P 价格广度转弱 ∧ T 跨日破位 · `price_class`)
    p_hit, p_txt, _pv = price_class(today.price)
    if p_hit is True:
        out[PRICE_CLASS] = p_txt
    return out


def classes_missing(
    today: LineDay, prev: LineDay | None, *, height_judged: bool = True
) -> list[str]:
    """这一拍读不到、判不了的类(纯函数 · 行为表 B3「读不到数」:该类记「缺」不当「不成立」)⇒ 按 `CLASS_ORDER` 的键列表.

    H:没有昨日读数 ∨ 此刻还不到判高度的时刻 · B:没有昨日读数 · L:炸板与跌停都读不到 · M:溢价与大面都读不到 · P:价格读数缺。"""
    miss: list[str] = []
    if prev is None or not height_judged:
        miss.append("H")
    if prev is None:
        miss.append("B")
    if today.n_blow is None and today.n_limit_down is None:
        miss.append("L")
    if today.premium_neg is None and today.big_loss is None:
        miss.append("M")
    if price_class(today.price)[0] is None:
        miss.append(PRICE_CLASS)
    return miss


def classes_text(cls: Mapping[str, str]) -> str:
    return " · ".join(f"{k} {cls[k]}" for k in CLASS_ORDER if k in cls) or "无一类成立"


# ══ 🔴 DEC-341 · 派工单 B1 组 B1 / B2 · 机器初判一把尺(夜里与盘中同一个函数)══════════════════════════════

#: 机器初判闭集(`line_tick_5min.machine_state` · `desk_floors.object_state` 的 machine_state)
MACHINE_STATES: tuple[str, ...] = (
    "normal",
    "pending_split",
    "distribution",
    "reaccumulate",
    "unknown",
)
#: 一拍的粒度:盘中一拍(线表 5 分钟)· 一天(收盘读数 · 夜里那把尺)
BEAT_TICK = "tick"
BEAT_DAY = "day"
#: 出「待分流」也要连续几拍不成立(台账 #1312 · 与进同一个数)
LINE_EXIT_CONFIRM_TICKS = LINE_LIVE_CONFIRM_TICKS


@dataclass(frozen=True)
class StateMemo:
    """一把尺的防抖记忆(上一拍 / 上一天判完留下的 · 落 `machine_basis` · 下一拍原样带回).

    - `state`:上一拍的机器初判 · `beat`:那一拍的粒度 · `day`:那一拍属于哪个交易日(ISO)
    - `in_streak` / `out_streak`:连续几拍 ≥2 类 / <2 类 · `entered_at` / `entered_sealed`:进「待分流」那一拍的时刻与封板家数
    - `day_classes`:那一天收盘(或最后一拍)成立的类数(跨日判「次日仍成立」用)
    """

    state: str = "normal"
    beat: str = BEAT_TICK
    day: str | None = None
    in_streak: int = 0
    out_streak: int = 0
    entered_at: str | None = None
    entered_sealed: int | None = None
    day_classes: int | None = None
    #: 进「待分流」是哪一天(跨日 ⇒ 次日仍成立 = 派发确认 · 出的时候封板按进入那天的家数 × 此刻累积系数比)
    entered_day: str | None = None
    #: 🔴 全盘复盘 12-03 · B3 必修 ②:连续几拍一类都没成立(出待分流的第二条路:连续两拍 0 类 ⇒ 出 · 即使封板为 0)
    zero_streak: int = 0


@dataclass(frozen=True)
class MachineVerdict:
    """一次判定的结果 ⇒ 机器初判 + 依据读数 + 新记忆(`basis()` 落 `machine_basis`)."""

    state: str
    classes: dict[str, str]
    values: dict[str, Any]
    memo: StateMemo
    why: str

    def basis(self) -> dict[str, Any]:
        """落 `line_tick_5min.machine_basis` 的形状(下一拍 `memo_from_basis` 原样读回)."""
        m = self.memo
        return {
            "classes": [
                {"class": k, "reading": self.classes[k], "values": self.values.get(k)}
                for k in CLASS_ORDER
                if k in self.classes
            ],
            "values": self.values,
            "n_classes": len(self.classes),
            "beat": m.beat,
            "day": m.day,
            "in_streak": m.in_streak,
            "out_streak": m.out_streak,
            "entered_at": m.entered_at,
            "entered_sealed": m.entered_sealed,
            "entered_day": m.entered_day,
            "day_classes": m.day_classes,
            "zero_streak": m.zero_streak,
            "why": self.why,
        }


# rule:phase.line_state
def judge_state(
    today: LineDay | None,
    prev: LineDay | None,
    *,
    memo: StateMemo | None,
    beat: str,
    at: str,
    day: str,
    prev_scale: float = 1.0,
    peak_up: int | None = None,
    height_judged: bool = True,
    thresholds: Mapping[str, float] | None = None,
    rule_set: str = RULE_LIMIT_AND_PRICE,
) -> MachineVerdict:
    """🔴 线状态机器初判 —— 夜里(`beat=BEAT_DAY` · 收盘读数)与盘中(`beat=BEAT_TICK` · 那一拍的读数)同一个函数、同一组门槛.

    五类读数 = `line_classes`(H · B · L · M · 价 · 门槛走 `thresholds` · 缺键 ⇒ 模块常量);`height_judged=False` ⇒ 此刻还不到判高度的时刻;
    两套规矩(全盘复盘 12-03 · B3):
    - `limit_and_price`(题材线与簇):≥2 类 = 待分流 · 待分流的次日仍 ≥2 类 = 派发确认 · 之后 <2 类且封板不少于昨日 = 再吸筹;
    - `price_only`(板块 · 当天成员 0 涨停 0 炸板的对象 · 篮子):只看「价」—— 价成立 = 待分流 · 次日仍成立 = 派发确认 ·
      价不成立且等权指数站回 5 日线 = 再吸筹。
    两条防抖(#1312):进要连续 `LINE_LIVE_CONFIRM_TICKS` 拍(一天 = 一拍);出要连续 `LINE_EXIT_CONFIRM_TICKS` 拍不成立且
    (五类:此刻封板 ≥ 进入那一拍并 > 0 · 只看价:等权指数站回 5 日线);🔴 B3 必修 ②:**连续两拍一类都没成立 ⇒ 出**(即使封板为 0 ·
    0 类即没有亏钱 L / M · MLCC 那种封板归零而无亏钱的线不再粘住)。读不到的类记「缺」,依据句写「另有 N 类缺数」。

    `today=None`(这一拍读数数不出)⇒ 带过来的派发确认 / 待分流照旧,否则 `unknown`(记忆原样带回 · 不当正常)。"""
    price_only = rule_set == RULE_PRICE_ONLY
    k = 1 if price_only else LINE_PENDING_MIN_CLASSES
    m0 = memo or StateMemo(day=None, beat=beat)
    new_day = m0.day != day
    base = m0.state if m0.state in RULING_STATES_ALL else "normal"
    if today is None:
        held: str = base if base in ("distribution", "pending_split") else "unknown"
        why = "这一拍读数数不出 ⇒ " + (f"沿用{STATE_CN[held]}" if held != "unknown" else "判不出")
        return MachineVerdict(held, {}, {}, replace(m0, beat=beat), why)
    cls = line_classes(
        today,
        prev,
        prev_scale=prev_scale,
        peak_up=peak_up,
        thresholds=thresholds,
        height_judged=height_judged,
    )
    vals = class_values(today, prev, peak_up=peak_up)
    missing = classes_missing(today, prev, height_judged=height_judged)
    vals["missing"] = missing
    vals["rule_set"] = rule_set
    counted = (
        {PRICE_CLASS: cls[PRICE_CLASS]}
        if price_only and PRICE_CLASS in cls
        else ({} if price_only else cls)
    )
    hit = len(counted) >= k
    zero = len(cls) == 0
    n_up = int(today.n_up)
    txt = classes_text(cls)
    if price_only:
        txt = f"只看价 · {txt}"
    if not hit and missing:
        txt += f" · 另有 {len(missing)} 类缺数({'/'.join(missing)})"
    pr = today.price
    above_ma5 = (
        pr is not None
        and pr.eq_index is not None
        and pr.eq_ma5 is not None
        and pr.eq_index >= pr.eq_ma5
    )
    kk = "价" if price_only else f"≥{k} 类"
    if beat == BEAT_DAY:
        # 一天 = 一拍(收盘读数)· 规则原文:≥2 类 = 待分流;待分流的次日仍 ≥2 类 = 派发确认;之后 <2 类且封板不少于昨日 = 再吸筹;
        # 🔴 #1312 防抖的日尺度:<2 类而封板没恢复(少于昨日或为 0)⇒ 维持原态(不当恢复)· B3 ②:连续两天 0 类 ⇒ 出
        p_up = int(prev.n_up) if prev is not None else 0
        # 🔴 批 1 评审必改 1(两轮):夜里的记忆是上一交易日盘中最后一拍(`beat=tick` · `zero_streak` 是拍数 · 夜里的结论不落线表)
        #    ⇒ 折成日尺度:那天收盘那一拍处在 0 类连拍里 = 那天算 1 个 0 类日(不把 40 拍当 40 天 · 也不把它当 0 天 ——
        #    当 0 天的话 `zs` 恒为 1、「连续两天 0 类 ⇒ 出」在夜里永远走不到,封板为 0 的派发确认线一直被拦)
        prior_zero_days = (
            m0.zero_streak if m0.beat == BEAT_DAY else min(int(m0.zero_streak or 0), 1)
        )
        zs = (prior_zero_days + 1) if zero else 0
        if hit:
            st = "distribution" if base in ("pending_split", "distribution") else "pending_split"
            why = (
                f"派发确认(待分流次日仍 {kk}):{txt}"
                if st == "distribution"
                else f"{PENDING_MARK}(收盘 {kk}):{txt}"
            )
            carried = base in ("pending_split", "distribution")
            memo2 = StateMemo(
                st,
                beat,
                day,
                0,
                0,
                m0.entered_at if carried else at,
                m0.entered_sealed if carried else n_up,
                len(cls),
                (m0.entered_day or day) if carried else day,
                0,
            )
            return MachineVerdict(st, cls, vals, memo2, why)
        if base in ("pending_split", "distribution"):
            if price_only and above_ma5:
                st = "reaccumulate"
                why = f"再吸筹(价不成立 · 等权指数站回 5 日线):{txt}"
            elif not price_only and n_up > 0 and n_up >= p_up:
                st = "reaccumulate"
                why = f"再吸筹(<{k} 类 · 封板 {n_up} ≥ 昨日 {p_up}):{txt}"
            elif zs >= LINE_EXIT_CONFIRM_TICKS:
                st = "reaccumulate"
                why = f"再吸筹(连续 {zs} 天一类都没成立 · 没有亏钱 L / M):{txt}"
            else:
                st = base
                why = (
                    f"维持{STATE_CN[base]}(价不成立但等权指数没站回 5 日线):{txt}"
                    if price_only
                    else f"维持{STATE_CN[base]}(<{k} 类但封板 {n_up} 没恢复到昨日 {p_up} 或为 0):{txt}"
                )
            memo2 = StateMemo(
                st,
                beat,
                day,
                0,
                0,
                m0.entered_at if st == base else None,
                m0.entered_sealed if st == base else None,
                len(cls),
                m0.entered_day if st == base else None,
                zs,
            )
            return MachineVerdict(st, cls, vals, memo2, why)
        memo2 = StateMemo("normal", beat, day, 0, 0, None, None, len(cls), None, zs)
        return MachineVerdict("normal", cls, vals, memo2, f"正常:{txt}")
    # ── 盘中一拍 ──
    if new_day:
        # 当天第一拍:接昨夜(一天那一拍)的结论 · 连拍计数归零(🔴 #1379:午休后第一拍不是新的一天 ⇒ 接 11:30 那一拍的计数)
        m0 = StateMemo(
            base,
            beat,
            day,
            0,
            0,
            m0.entered_at,
            m0.entered_sealed,
            m0.day_classes,
            m0.entered_day,
            0,
        )
    n_in = m0.in_streak + 1 if hit else 0
    n_out = m0.out_streak + 1 if not hit else 0
    zs = m0.zero_streak + 1 if zero else 0
    if base == "distribution":
        why = f"派发确认(全天沿用 · 收盘再判):此刻 {txt}"
        memo2 = replace(m0, state="distribution", in_streak=n_in, out_streak=n_out, zero_streak=zs)
        return MachineVerdict("distribution", cls, vals, memo2, why)
    if base == "pending_split":
        carried = m0.entered_day is not None and m0.entered_day != day
        if carried and n_in >= LINE_LIVE_CONFIRM_TICKS:
            why = f"派发确认(待分流次日仍成立 · 连续 {n_in} 拍 {kk}):{txt}"
            memo2 = replace(m0, state="distribution", in_streak=n_in, out_streak=0, zero_streak=zs)
            return MachineVerdict("distribution", cls, vals, memo2, why)
        need = int(m0.entered_sealed or 0)
        if carried:
            need = math.ceil(need * prev_scale)
        exit_by: str | None = None
        if n_out >= LINE_EXIT_CONFIRM_TICKS:
            if price_only and above_ma5:
                exit_by = f"连续 {n_out} 拍价不成立 · 等权指数站回 5 日线"
            elif not price_only and n_up > 0 and n_up >= need:
                exit_by = f"连续 {n_out} 拍 <{k} 类 · 封板 {n_up} ≥ 进入时 {need} 且 >0"
            elif zs >= LINE_EXIT_CONFIRM_TICKS:
                exit_by = f"连续 {zs} 拍一类都没成立 · 没有亏钱 L / M"
        if exit_by:
            st = "reaccumulate" if carried else "normal"
            why = f"{STATE_CN[st]}({exit_by}):{txt}"
            memo2 = StateMemo(st, beat, day, 0, n_out, None, None, m0.day_classes, None, zs)
            return MachineVerdict(st, cls, vals, memo2, why)
        why = (
            f"维持{PENDING_MARK}(出要连续 {LINE_EXIT_CONFIRM_TICKS} 拍不成立且"
            + (
                "等权指数站回 5 日线"
                if price_only
                else f"封板 ≥ 进入时 {need} 并 >0(或连续 {LINE_EXIT_CONFIRM_TICKS} 拍 0 类)"
            )
            + f" · 现连续 {n_out} 拍 · 封板 {n_up}):{txt}"
        )
        memo2 = replace(m0, state="pending_split", in_streak=n_in, out_streak=n_out, zero_streak=zs)
        return MachineVerdict("pending_split", cls, vals, memo2, why)
    if n_in >= LINE_LIVE_CONFIRM_TICKS:
        why = f"{PENDING_MARK}(连续 {n_in} 拍 {kk}):{txt}"
        memo2 = StateMemo("pending_split", beat, day, n_in, 0, at, n_up, m0.day_classes, day, zs)
        return MachineVerdict("pending_split", cls, vals, memo2, why)
    st = base if base in ("normal", "reaccumulate") else "normal"
    why = (
        f"{STATE_CN[st]}(此刻 {len(counted)} 类 · 进待分流要连续 {LINE_LIVE_CONFIRM_TICKS} 拍 {kk} · "
        f"现 {n_in} 拍):{txt}"
    )
    memo2 = replace(m0, state=st, in_streak=n_in, out_streak=n_out, zero_streak=zs)
    return MachineVerdict(st, cls, vals, memo2, why)


#: 一天 = 一拍的机器初判(持仓篮子夜里用 · 全盘复盘 12-03 B4)—— 就是 `judge_state` 绑上 `beat=BEAT_DAY · at="15:00"`,
#:   同一个函数、同一组门槛(模块级绑定 · 登记原文:`phase.line_state` 的 enforced_at 另登 `src/fetch/holding_basket.py::daily_state`)
judge_day = partial(judge_state, beat=BEAT_DAY, at="15:00")


#: 机器初判里的四态(unknown 不算一个「态」· 记忆里读到别的 ⇒ 当正常)
RULING_STATES_ALL: tuple[str, ...] = ("normal", "pending_split", "distribution", "reaccumulate")
#: 状态人话
STATE_CN: dict[str, str] = {
    "normal": "正常",
    "pending_split": "待分流",
    "distribution": "派发确认",
    "reaccumulate": "再吸筹",
    "unknown": "判不出",
}


def class_values(
    today: LineDay, prev: LineDay | None, *, peak_up: int | None = None
) -> dict[str, Any]:
    """四类各自的原始读数(纯函数 · 落 `machine_basis.values` · 不管成不成立都印)."""
    denom = today.n_up + (today.n_blow or 0)
    return {
        "H": {
            "max_board": today.max_board,
            "prev_height": (prev_height(today, prev)[0] if prev is not None else None),
        },
        "B": {
            "n_up": today.n_up,
            "prev_n_up": (prev.n_up if prev is not None else None),
            "peak_up": peak_up,
        },
        "L": {
            "blowup_rate": (
                round(today.n_blow / denom, 4) if today.n_blow is not None and denom > 0 else None
            ),
            "n_blow": today.n_blow,
            "n_limit_down": today.n_limit_down,
        },
        "M": {"premium_neg": today.premium_neg, "big_loss": today.big_loss},
        # 🔴 全盘复盘 12-03 · B3:价类的原始读数(中位 · 上涨占比 · 下尾 · 等权指数 · 5 日线 · 近 10 日高 · ATR20 · P / T 各自真假)
        PRICE_CLASS: price_class(today.price)[2],
    }


def rule_set_for(today: LineDay | None, *, kind: str = "reason", had_limit: bool = False) -> str:
    """这一拍按哪套规矩(纯函数 · 行为表 B3):板块对象 ⇒ 只看价;题材线与簇当天成员 0 涨停 0 炸板 ⇒ 只看价;其余 ⇒ 五类.

    `had_limit` = 当天更早的快照里本对象有人封过 / 炸过(盘中:此刻 0 封 0 炸而早盘封过 ⇒ 仍是有涨停股的对象)。
    🔴 保守处置(回执「行为表有疑问的格子」第 1 条):0 封 0 炸而当天仍有涨跌停池读数(线内跌停 · 昨日本线涨停今日大面 / 溢价转负)
    的题材对象**仍走五类** —— DEC-326 照昨日成员算四类的那种线(一家没封 · 跌停 2 + 大面 2 ⇒ 派发确认)不因改只看价而静默解除。"""
    if kind == "board":
        return RULE_PRICE_ONLY
    if today is None or had_limit or today.n_up > 0 or (today.n_blow or 0) > 0:
        return RULE_LIMIT_AND_PRICE
    if (today.n_limit_down or 0) > 0 or (today.big_loss or 0) > 0 or today.premium_neg is True:
        return RULE_LIMIT_AND_PRICE
    return RULE_PRICE_ONLY


def _int_or_none(x: Any) -> int | None:
    try:
        return int(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def memo_from_basis(basis: Mapping[str, Any] | None, state: str | None) -> StateMemo | None:
    """线表上一拍的 `machine_basis` + `machine_state` ⇒ 防抖记忆(读不到 ⇒ None · 纯函数)."""
    if not isinstance(basis, Mapping) or not basis or state is None:
        return None
    return StateMemo(
        state=str(state),
        beat=str(basis.get("beat") or BEAT_TICK),
        day=basis.get("day"),
        in_streak=_int_or_none(basis.get("in_streak")) or 0,
        out_streak=_int_or_none(basis.get("out_streak")) or 0,
        entered_at=basis.get("entered_at"),
        entered_sealed=_int_or_none(basis.get("entered_sealed")),
        day_classes=_int_or_none(basis.get("day_classes")),
        entered_day=basis.get("entered_day"),
        zero_streak=_int_or_none(basis.get("zero_streak")) or 0,
    )


__all__ = [
    "RULING_STATES_ALL",
    "STATE_CN",
    "THRESHOLD_KEYS",
    "class_thresholds",
    "class_values",
    "memo_from_basis",
    "BEAT_DAY",
    "BEAT_TICK",
    "LINE_EXIT_CONFIRM_TICKS",
    "MACHINE_STATES",
    "MachineVerdict",
    "StateMemo",
    "judge_day",
    "judge_state",
    "rule_set_for",
    "CLASS_ORDER",
    "DISTRIBUTE_SIGNAL",
    "LINE_BIG_LOSS_MIN",
    "LINE_BLOWUP_MIN_DENOM",
    "LINE_BLOWUP_RATE_MIN",
    "LINE_BREADTH_MIN_PREV",
    "LINE_HEIGHT_MIN_PREV_BOARD",
    "LINE_LIMIT_DOWN_MIN",
    "LINE_LIVE_CONFIRM_TICKS",
    "LINE_PENDING_MIN_CLASSES",
    "LINE_PREMIUM_SIG_MIN_N",
    "LINE_PREMIUM_SIG_Z",
    "LINE_SHRINK_FRAC",
    "LineDay",
    "PENDING_MARK",
    "PRICE_CLASS",
    "PriceDay",
    "RULE_LIMIT_AND_PRICE",
    "RULE_PRICE_ONLY",
    "price_class",
    "classes_missing",
    "classes_text",
    "line_classes",
    "premium_significant_negative",
]
