"""逐股波动率 · 单一真相 —— 止损宽度 / 仓位 / 赔率**共用同一把尺子**。

## 为什么建这个模块(2026-08-16 ·用户授权全局重做)

真核 6 笔已平仓的系统下注,**全部止损出局**,而止损距离按该股日波动折算:

| 票 | 止损距离 | 日 σ | = 几个 σ |
|---|---|---|---|
| 688019 | 4.56% | 6.65% | **0.68σ** |
| 002463 | N | N | **Nσ** |
| 002422 | 5.29% | 5.61% | **0.94σ** |
| 600988 | N | N | **Nσ** |
| 301307 | 11.75% | 8.21% | **1.43σ** |
| 600183 | 12.32% | 6.21% | 1.98σ |

**6 笔里 5 笔的止损设在 1.5σ 以内。** 而止损之后:600183 最高 +29.8% / 688019 +19.0% /
301307 +10.4% —— **不是选股差,是止损比噪声还窄,被随机波动打掉。**

🔴 **根因不是 LLM 违规**:当时的 spec(`HARD_RULES` §分轨止损参数 · 2026-09-05 已归档 · DEC-218 D11)写的是 swing 走「结构止损
(跌破入场结构低点)· 非固定百分比」。而**短期结构低点在高波动股上天然就落在 1σ 附近** ——
是 spec 缺一条**波动率下限**,不是执行者填错。

⇒ 本模块提供那把尺子。**判断仍归 LLM**(结构在哪、估值锚在哪),
**核对归机器**(不管你怎么定的,不得窄于 k×ATR)—— 哲学第 3 条原话。

## 大样本复核(2026-10-16 · DEC-289 W15 C 类重审 · 上面 6 笔是起因,下面是刻度的依据)

全市场 ①~④ 买法(⑤ ⑥ 随 DEC-300 B-3 加入 · 不在本回测)代理入场 82,989 笔(2024-02 ~ 2026-09 · 640 个入场日 · 前复权 · ATR 用本模块 `atr_pct`)·
脚本 `scripts/research/stop_floor_atr_k.py` · 结果件 `docs/audits/RESULT-2026-10-16-stop-floor-atr-k.md`。
系统三种买法(首板次日开盘 / 首板后回踩点火位 / 断板次日收回)合并 n=51,641、持有 10 日:

| 止损口径 | 最终赢家的最大不利偏移 p90 | k=1.5 打掉的赢家 | k=2.0 打掉的赢家 |
|---|---|---|---|
| 收盘(系统缺省 · 带灾难合取) | 1.49 ATR | 11.1% | 5.2% |
| 盘中 | 1.94 ATR | 18.6% | 9.1% |

- 6 笔的教训**在大样本里成立**:止损窄于 1.5 ATR 时,收盘口径一成多、盘中口径近两成的最终赢家先被扫出去。
- **期望分不出 k**:合并桶 k ∈ [1.0, 4.0] 的每股期望与 k=2.0 的差全部 ≤ 0.08pp、|t| < 2(按入场日聚类 · 检出下限约 0.1~0.2pp),
  分年方向还会翻 ⇒ k 不能按「哪个 k 赚得多」定,只能按「止损放在大多数最终赢家的不利偏移之外」(Sweeney MAE 法)定。
  随机入场基线(持有 10 日)里 k=1.0 比 2.0 显著更差(四格中三格 t ≤ −2.4)。
- 🔴 **以损定仓下 k 也是杠杆旋钮**:仓位 = 预算 ÷ 宽度 ⇒ k 从 2.0 降到 1.5 仓位放大 1/3(顶到单只上限为止)、而每股期望分不出 ——
  那是改下注量(`RISK_BUDGET_PCT` 的事 ·用户拍板),不是改止损噪声底线。**别拿(略)把 k 调小**:
  它只在边际为正时成立,等于押注边际的符号。
- 20cm 板的分布更宽,在 ATR 单位里已被吸收(首板次日 20cm 赢家 p90 1.80 vs 10cm 1.54 · 回踩买法反过来 1.15 vs 1.34)⇒ 一个 k,不按板幅分。

## 来历(铁律 36.3:复用不重造)

ATR20 的口径与计算此前埋在做T 参考卡 job 里跟 ret5/换手混在一起;本模块把它抽成纯函数
⇒ **全系统一个 ATR20 定义**(本项目已栽过 4 次「同一概念两份实现」)。
做T 固定价格子系统(含它那边的「做T 可行性地板」)已随 DEC-218 D5 换代删除(2026-09-04)。

## 口径

ATR(Average True Range,Wilder)· 真实波幅 = `max(高−低, |高−前收|, |低−前收|)`,
除以前收取百分比,再取 N 日均值。**用 ATR 而不是收益标准差**:ATR 含跳空,
而 A 股一字板/跳空正是止损被瞬间穿透的主要形态。
"""

from __future__ import annotations

from typing import Any

from src.core.const_probe import probe_gate

STOP_FLOOR_ATR_K: float = 2.0


# rule:stop.floor_atr
def stop_floor_k(track: str | None = None) -> float:
    """止损下限系数 · **恒为 `STOP_FLOOR_ATR_K`**(DEC-214 C-1 起不再分轨).

    `track` 形参保留是为了调用面不动(证据包按窗口带、`record_decision` 按标签各有一个调用点),
    **但它不再改变答案** —— 留形参不留分支,与 `expected_value.mcap_win_factor` 同款处置。
    """
    del track  # DEC-214:分轨已退役 —— 保留形参只为调用面兼容
    return STOP_FLOOR_ATR_K


#: 算 ATR 的窗口(交易日)。20 日 = 与 `t_card` 既有口径一致,不另起炉灶。
#: 🔴 STOP_FLOOR_ATR_K · STOP_ANCHOR_NARROW_ATR · 扫赢家表都在 ATR20 上量 ⇒ 不许单改窗口(判据五件登 `constant_registry` · M032)
ATR_WINDOW = 20

STOP_FLOOR_FALLBACK_PCT = 8.0
#: 兜底宽度的滚动键(`rolling_thresholds` 登记 · 取样 `_sample_stop_fallback`)
FALLBACK_ROLLING_KEY = "stop.atr_fallback_pct"
_FALLBACK_CACHE: dict[Any, float] = {}


# rule:stop.floor_atr
def fallback_pct() -> float:
    """ATR 读不到时的止损宽度兜底(%)= max(`STOP_FLOOR_FALLBACK_PCT`, 滚动键当天值)· 一天读一次库(进程内缓存)·
    读不到 / 单测进程 ⇒ `STOP_FLOOR_FALLBACK_PCT`(单测进程不连库 · 用例另钉读库那条路)."""
    from src.core.time_utils import today_cn

    d = today_cn()
    if d in _FALLBACK_CACHE:
        return _FALLBACK_CACHE[d]
    try:
        from src.db.db_safety import pytest_running

        if pytest_running():
            return STOP_FLOOR_FALLBACK_PCT
        from src.analytics.rolling_thresholds import current
        from src.db.pool import db_session

        with db_session() as conn:
            v = current(FALLBACK_ROLLING_KEY, STOP_FLOOR_FALLBACK_PCT, conn=conn, as_of=d)
    except Exception:  # noqa: BLE001 · 读不到 ⇒ 下限值(不缓存 · 下次再读)
        return STOP_FLOOR_FALLBACK_PCT
    _FALLBACK_CACHE[d] = max(STOP_FLOOR_FALLBACK_PCT, float(v))
    return _FALLBACK_CACHE[d]


def true_range_pct(high: float, low: float, prev_close: float) -> float | None:
    """单日真实波幅(占前收 %)· 前收 ≤0 或缺任一 → None(算不出不猜)。"""
    if prev_close is None or prev_close <= 0 or high is None or low is None:
        return None
    return max(high - low, abs(high - prev_close), abs(low - prev_close)) / prev_close * 100.0


def atr_pct(bars: list[dict[str, Any]], window: int = ATR_WINDOW) -> float | None:
    """ATR%(N 日均真实波幅)。

    `bars` 需按 **trade_date DESC**(最新在前)· 每行含 `high` / `low` / `close`。
    需要 `window+1` 根才能算满 `window` 个 TR(每个 TR 要用到前一根的收盘)。
    不足则用现有的算并如实返回(**不补零、不外推**);一根都算不出返 None。
    """
    trs: list[float] = []
    for i in range(min(window, len(bars) - 1)):
        cur, prev = bars[i], bars[i + 1]
        tr = true_range_pct(
            float(cur["high"]) if cur.get("high") is not None else None,  # type: ignore[arg-type]
            float(cur["low"]) if cur.get("low") is not None else None,  # type: ignore[arg-type]
            float(prev["close"]) if prev.get("close") is not None else None,  # type: ignore[arg-type]
        )
        if tr is not None:
            trs.append(tr)
    if not trs:
        return None
    return round(sum(trs) / len(trs), 4)


def min_stop_distance_pct(atr20: float | None, k: float = STOP_FLOOR_ATR_K) -> float:
    """止损宽度下限(%)= k × ATR20 · ATR 拿不到走**偏宽**的兜底。

    🔴 兜底方向是有意的:拿不到波动率时放宽止损,比放窄安全
    —— 放窄的代价是被噪声打掉(实测已发生 5 次),放宽的代价只是少赚一点。
    """
    if atr20 is None or atr20 <= 0:
        return fallback_pct()
    return round(k * atr20, 4)


DISASTER_BELOW_STRUCTURE_ATR: float = 0.5


# rule:sizing.risk_budget_only
# rule:stop.floor_atr
# rule:stop.two_kinds
def disaster_width_pct(
    structure_pct: float | None, atr20: float | None, k: float = STOP_FLOOR_ATR_K
) -> dict[str, Any]:
    """灾难止损宽度(占入场价的 % · 纯函数 · 股数也按它算)= max(k × ATR20 下限, 结构止损宽度 + 余量).

    余量 = `DISASTER_BELOW_STRUCTURE_ATR` × ATR20;ATR 读不到时下限走偏宽兜底,余量按同一比例从兜底下限折
    (下限 × 余量倍数 ÷ k)。结构止损没给 / ≤0 ⇒ 就是下限。
    返 {width_pct, floor_pct, margin_pct, structure_pct, binding ∈ floor / structure}。
    """
    floor_pct = float(min_stop_distance_pct(atr20, k))
    margin_pct = round(floor_pct * DISASTER_BELOW_STRUCTURE_ATR / float(k), 4) if k else 0.0
    s = float(structure_pct) if structure_pct is not None and float(structure_pct) > 0 else None
    by_structure = None if s is None else round(s + margin_pct, 4)
    if by_structure is not None and by_structure > floor_pct + 1e-9:
        width, binding = by_structure, "structure"
    else:
        width, binding = floor_pct, "floor"
    return {
        "width_pct": round(width, 4),
        "floor_pct": round(floor_pct, 4),
        "margin_pct": margin_pct,
        "structure_pct": s,
        "binding": binding,
    }


STOP_WIDTH_MIN_ATR = 1.0
"""止损宽度的 ATR 下限(ISSUE-0823D 建议值 ·用户未另拍则用它)· 低于它的 RR 视为不可信"""


def stop_width_in_atr(
    entry: float | None, stop: float | None, atr20_pct: float | None
) -> float | None:
    """止损宽度等于几倍 ATR20 · 三个入参任一缺 / 非正 ⇒ None(如实缺,不猜).

    `atr20_pct` 是**百分数**(3.5 = 3.5%),与 `atr_pct()` 的返回同口径。
    多头语义:`entry > stop`;反向(stop ≥ entry)返回 ≤0,由调用方自己判怎么读。
    """
    try:
        e, s, a = float(entry), float(stop), float(atr20_pct)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if e <= 0 or a <= 0:
        return None
    atr_abs = e * a / 100.0
    if atr_abs <= 0:
        return None
    return round((e - s) / atr_abs, 3)


def apply_stop_floor(
    *,
    entry_price: float,
    stop_price: float | None,
    atr20: float | None,
    track: str | None = None,
    k: float | None = None,
    direction: int = 1,
) -> tuple[float | None, dict[str, Any]]:
    """把止损价抬到波动率下限之外 → `(调整后止损价, 留痕)`。

    - `direction=1` 多头(止损在下方)· `-1` 空头(止损在上方)
    - 传 `stop_price=None` ⇒ 直接**按下限生成**一个(治「根本没设止损」)
    - **只放宽,不收紧**:比下限更宽的止损原样保留(LLM 的结构/估值判断优先)

    🔴 **只动宽度,不动触发口径**:止损是按收盘还是按盘中判(`stop_basis`),
    是 ISSUE-19(b) 已拍板的另一件事(常规收盘 / 极端盘中且需合取),本函数一概不碰。
    """
    k_used = k if k is not None else stop_floor_k(track)
    floor_pct = min_stop_distance_pct(atr20, k_used)
    if entry_price is None or entry_price <= 0:
        return stop_price, {"applied": False, "reason": "no_entry_price"}
    floor_price = entry_price * (1 - direction * floor_pct / 100.0)
    trace: dict[str, Any] = {
        "atr20_pct": atr20,
        "track": track,
        "k": k_used,
        "floor_pct": floor_pct,
        "floor_price": round(floor_price, 4),
        "original_stop": stop_price,
        "atr_available": atr20 is not None and atr20 > 0,
    }
    if stop_price is None:
        trace.update({"applied": True, "reason": "generated_from_floor"})
        return round(floor_price, 4), trace
    orig_pct = (1 - stop_price / entry_price) * 100.0 * direction
    trace["original_distance_pct"] = round(orig_pct, 4)
    trace["original_distance_atr"] = round(orig_pct / atr20, 2) if atr20 else None
    same_tick = round(stop_price, 2) == round(floor_price, 2)
    probe_gate(  # ISSUE-0817C 轨2:下限起没起作用(hit = 原止损比下限窄,被放宽 · 同一价位不算)
        "volatility.STOP_FLOOR_ATR_K",
        value=round(orig_pct / atr20, 3) if atr20 else None,
        threshold=k_used,
        hit=orig_pct < floor_pct and not same_tick,
    )
    if orig_pct >= floor_pct:
        trace.update({"applied": False, "reason": "already_wide_enough"})
        return stop_price, trace
    # 🔴 同一价位不算放宽(2026-10-16 收尾核查):庭常直接取夜价表的 `atr_floor` 锚(按 3 位小数取整),
    #    它与这里现算的下限价只差取整误差 ⇒ 不到一个最小价位(0.01 元)就是「止损就在下限上」,
    #    不改写、卡面也不印「已放宽到下限」(否则机器自己给的锚被说成太窄)。
    if same_tick:
        trace.update({"applied": False, "reason": "at_floor_same_tick"})
        return stop_price, trace
    trace.update({"applied": True, "reason": "widened_to_floor"})
    return round(floor_price, 4), trace


def risk_based_size(
    *,
    risk_budget_pct: float,
    stop_distance_pct: float | None,
) -> float | None:
    """波动率定量:**仓位 = 单笔风险预算 ÷ 止损宽度**(不需要任何胜率估计)。

    例:风险预算 1%(这一笔最多亏组合的 1%)· 止损 −10% ⇒ 仓位 10%
        同样预算 · 止损 −20%(高波动票)⇒ 仓位 5% —— **每笔亏损金额相同**。

    🔴 它与凯利的分工:**本式当主算法,凯利当上限**。
    凯利要求你**知道** p 和赔率;我们两个都不知道(p 不显著、赔率是先验常量),
    拿不可靠输入喂一个对输入极敏感的公式,输出要么荒谬地小(实测 0.68%)要么荒谬地大(98%)。
    见 `docs/audits/DESIGN-2026-08-16-edge-odds-sizing.md` §1.4。
    """
    if stop_distance_pct is None or stop_distance_pct <= 0:
        return None
    return round(risk_budget_pct / stop_distance_pct, 6)


__all__ = [
    "ATR_WINDOW",
    "STOP_FLOOR_ATR_K",
    "FALLBACK_ROLLING_KEY",
    "STOP_FLOOR_FALLBACK_PCT",
    "fallback_pct",
    "apply_stop_floor",
    "atr_pct",
    "min_stop_distance_pct",
    "risk_based_size",
    "stop_floor_k",
    "true_range_pct",
]
