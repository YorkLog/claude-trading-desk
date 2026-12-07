"""影子做T · 持仓票三类信号 → `shadow_t_signals` + 信息卡(0-LLM · DEC-218 追加拍板 ⑩ · 阶段 3 第 0 批 · 2026-09-05).

## 它是什么,不是什么

做T 换代步① 评估(`docs/audits/RESULT-2026-09-05-intraday-t-rules.md`):形态腿 A / B 判死,唯一稳健为正 =
事件腿 D「龙头炸板 ⇒ 当日兑现」。用户 09-05 拍板:**影子期正常推卡,执行归你**,两本账记分 20 个交易日后判。

- **对象只有真实持仓票**(T+1 下无底仓无法当日卖出再买回);读数表照记另两类票只为撑样本,可执行结论只对持仓票下。
- **卡是信息卡不是照做卡**:标「影子期 · 记分中 · 执行归你」· 带影子编号与读数原文;人真实成交走 `record_execution`(人账)。
- **按回合推**(用户 09-05 订正):一个回合 = 卖出卡 → 接回卡;一天几个回合推几张;**唯一去重** = 上一回合未接回前不推第二张
  卖出卡;新回合条件 = 新的冲高(价回到上一次接回价之上或创日内新高);不设数量上限(红线 9);14:50 后仍未接回 ⇒ 推「尾盘接回 · 回合收口」。
- **突破禁做**:`breakout_no_t`(突破压力位 ∧ 近 30 分钟成交额 ≥ 前 30 分钟 × 1.5 ∧ 上涨占比在升)⇒ 不推卖出卡,改推一张「突破中 · 勿做T」
  (回测实证:强势日卖新高 −17~−23bp · 14:00 后 −13bp)。
- **机器账**:信号 · 假设成交 = **卡后 2 分钟价**(1 分钟线现取 · `hypo_fill_rule` 记口径)· 对照持有到当日 14:55;摩擦按回合乘倍如实记
  (`FRICTION_BP` 每回合 11bp · 回合越多期望为零的腿亏得越确定)。
- **判据事前写死**(⑩-4):20 个交易日后按「均值 > 0 且 t ≥ 2 · n ≥ 60 持仓日」判是否升格为夜庭可挂的 executable 读数腿;
  n 不够延期不降线;分组只报不判。回看脚本 `scripts/review_shadow_t.py`。
- **市场势日卡**(用户 2026-09-28 拍板 · 载体不静默):十点市场势一取到就推一张 —— 沪深300 十点 ⇒ 势 ⇒ 今日放行哪几条腿 ·
  每只持仓现价 vs ±1.5% 门槛 · 最近压力 / 承接位;**无触发也推**,一天一张(`alert_history` 键 `shadow_t_regime:<日>`)。
  起因:09-28 首个交易日判弱势而三只持仓十点都在深跌 ⇒ 零信号零卡,「今天判了什么、为什么没动作」无处可看。

## 纪律

- 本模块**永不下单、永不产生判断**(红线 8 · DEC-171):三类信号全部是机械条件;卖出 / 接回读数条件是「真主买主卖衰减版」
  (`big_net_5m` 真读数 · 缺则退回上涨占比斜率并在 `readings.proxy` 如实标)。
- 写方唯一 = `intraday_readings_job`(每 5 分钟 fire 末尾调 `run_shadow`);回合去重靠库层唯一键 `(code, trade_date, signal_kind, round_no)`。
- 推卡直调 `send_card`,登记在 `tests/unit/test_direct_send_card_routing.py` 为 `immediate`(一天多回合合法推多张)。
"""

from __future__ import annotations

import datetime as _dt
import json
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.fetch import intraday_readings as ir

logger = get_logger("fetch")
_CN = ZoneInfo("Asia/Shanghai")

SIGNAL_EVENT_BLOWUP = "event_blowup"
SIGNAL_SELL = "sell_high"
SIGNAL_REBUY = "rebuy_low"
SIGNAL_BREAKOUT = "breakout_no_t"
# ── W6(D10 · 拍板 8 · DEC-249 · 2026-09-26)· 两条时点腿(RESULT-2026-09-24-intraday-path-structure.md §5.3)──
#: T1:弱势日早盘冲高 ≥ T_EARLY_MOVE_PCT ⇒ 10:0x 卖 · 14:50 后接回(+40.6bp t 7.6 · n 2,892)
SIGNAL_T1_SELL = "t1_sell"
SIGNAL_T1_REBUY = "t1_rebuy"
#: T2:中性日早盘急跌 ≥ T_EARLY_MOVE_PCT ⇒ 10:0x 买 · 14:50 后卖底仓(+27.1bp t 11.0 · n 14,765)
SIGNAL_T2_BUY = "t2_buy"
SIGNAL_T2_SELL = "t2_sell"
SIGNAL_KINDS: tuple[str, ...] = (
    SIGNAL_EVENT_BLOWUP,
    SIGNAL_SELL,
    SIGNAL_REBUY,
    SIGNAL_BREAKOUT,
    SIGNAL_T1_SELL,
    SIGNAL_T1_REBUY,
    SIGNAL_T2_BUY,
    SIGNAL_T2_SELL,
)
_KIND_SHORT = {
    SIGNAL_EVENT_BLOWUP: "E",
    SIGNAL_SELL: "S",
    SIGNAL_REBUY: "B",
    SIGNAL_BREAKOUT: "X",
    SIGNAL_T1_SELL: "T1S",
    SIGNAL_T1_REBUY: "T1B",
    SIGNAL_T2_BUY: "T2B",
    SIGNAL_T2_SELL: "T2S",
}
_KIND_CN = {
    SIGNAL_EVENT_BLOWUP: "事件腿 · 炸板兑现",
    SIGNAL_SELL: "卖出卡(压力位下方 · 买盘衰减)",
    SIGNAL_REBUY: "接回卡(承接位上方 · 卖压衰减)",
    SIGNAL_T1_SELL: "T1 · 弱势日早盘冲高 ⇒ 卖",
    SIGNAL_T1_REBUY: "T1 · 尾盘接回(收口)",
    SIGNAL_T2_BUY: "T2 · 中性日早盘急跌 ⇒ 买",
    SIGNAL_T2_SELL: "T2 · 尾盘卖底仓(收口)",
    SIGNAL_BREAKOUT: "突破中 · 勿做T",
}

#: 卖出 / 接回信号只在此窗内评估(与评估脚本 `T_START` / `T_END` 同口径);事件腿全天
T_START = _dt.time(10, 0)
T_END = _dt.time(14, 30)
#: 14:50 后回合仍未接回 ⇒ 推「尾盘接回 · 回合收口」
FORCE_REBUY_T = _dt.time(14, 50)
#: 当日对照价 = 14:55 那根 bar 的收盘(避开集合竞价 · 与评估脚本同口径)
CLOSE_T = _dt.time(14, 55)
#: 价距结构位 ≤ 本比例算「压力位下方 / 承接位上方」
NEAR_LEVEL_PCT = 0.01
#: 假设成交 = 卡后 N 分钟价
HYPO_FILL_DELAY_MIN = 2
#: 每回合摩擦(一卖一买合计 · 与 DEC-218 D5 一致)
FRICTION_BP = 11.0
#: W6 · 沪深 300 十点市场势:从这一刻起的首次 fire 捕获并写 `shadow_t_regime_daily`(一日一行)
REGIME_CAPTURE_T = _dt.time(10, 0)
REGIME_RECHECK_T = _dt.time(13, 20)
#: W6 · T1 / T2 只在十点档的首个窗口开腿(09-24 回测口径 10:02 · fire 每 5 分钟 ⇒ 10:00 / 10:05 那一班)
T_LEG_OPEN_END_T = _dt.time(10, 10)
#: W6 · 早盘冲高 / 急跌的门槛(相对昨收 · 回测口径 ≥1.5%)
T_EARLY_MOVE_PCT = 0.015
#: 市场势三档(与 `entry_band.tone_of` 同口径 · 阈值 = `entry_band.TONE_PCT` ±0.5)
REGIME_STRONG, REGIME_NEUTRAL, REGIME_WEAK = "strong", "neutral", "weak"
#: 市场势日卡(用户 2026-09-28 拍板 · 载体不静默):市场势一取到就推一张,无触发也推 · 一天一张。
#: 去重 = `alert_history` 键 `shadow_t_regime:<日>`(跨重启)+ 进程内备忘(台账写失败时不连推);
#: 不走 `dedupe_same_day`(本模块登记为 immediate,信号卡一天多回合合法多推)。
REGIME_CARD_KEY_PREFIX = "shadow_t_regime:"
#: 🔴 DEC-288 ②(2026-10-14 用户拍):做T 全交作战台执行官 ⇒ 本模块**停所有卡**(信号卡 · 市场势日卡 · 午后更正卡 · 突破禁做卡),
#:   信号与市场势**照算照记**(`shadow_t_signals` / `shadow_t_regime_daily` · 机器账照回填),作为一行读数进执行官巡检行
#:   (`tactic_digest.shadow_t_line`)· 以后拿执行官的做T 与机器规则并排比。改回推卡 = 改这一个开关(须用户拍)
CARDS_ENABLED = False
_REGIME_CARD_PUSHED: set[_dt.date] = set()


def _f(v: Any) -> float | None:
    return ir._f(v)


def _hhmm(ts: Any) -> str:
    return ir._hhmm(ts) or "?"


# ══ 回合状态(从当日已落信号重建 · 无进程内状态 · 重启安全)═══════════════════


@dataclass
class DayState:
    round_no: int = 0
    open_sell: dict[str, Any] | None = None
    last_rebuy_px: float | None = None
    event_done: bool = False
    breakout_active: bool = False
    breakout_no: int = 0
    signals: list[dict[str, Any]] = field(default_factory=list)
    # W6 · 两条时点腿各自一天一次;开腿后等 14:50 收口
    open_t1: dict[str, Any] | None = None
    open_t2: dict[str, Any] | None = None
    t1_done: bool = False
    t2_done: bool = False


def state_from_rows(rows: list[dict[str, Any]]) -> DayState:
    """当日该票已落信号(按 id ASC)→ 回合状态.

    突破态是否仍活由**最新读数行**决定(见 `evaluate`),这里只数已推过几张突破卡。
    """
    st = DayState(signals=list(rows))
    for r in rows:
        k = r.get("signal_kind")
        if k == SIGNAL_SELL:
            st.round_no = max(st.round_no, int(r.get("round_no") or 0))
            st.open_sell = r
        elif k == SIGNAL_REBUY:
            st.open_sell = None
            st.last_rebuy_px = _f(r.get("trigger_px"))
        elif k == SIGNAL_EVENT_BLOWUP:
            st.event_done = True
        elif k == SIGNAL_BREAKOUT:
            st.breakout_no = max(st.breakout_no, int(r.get("round_no") or 0))
        elif k == SIGNAL_T1_SELL:
            st.open_t1, st.t1_done = r, True
        elif k == SIGNAL_T1_REBUY:
            st.open_t1 = None
        elif k == SIGNAL_T2_BUY:
            st.open_t2, st.t2_done = r, True
        elif k == SIGNAL_T2_SELL:
            st.open_t2 = None
    return st


def regime_gate(regime: str | None) -> dict[str, bool]:
    """市场势 → 各腿放行(纯函数 · 拍板 8):弱势 = S 回合 + T1 · 中性 = T2 · 强势 = 只 D · 未知(十点前 / 取不到)= 不闸(旧行为 · 如实印 None)."""
    if regime == REGIME_WEAK:
        return {"sell_round": True, "t1": True, "t2": False}
    if regime == REGIME_NEUTRAL:
        return {"sell_round": False, "t1": False, "t2": True}
    if regime == REGIME_STRONG:
        return {"sell_round": False, "t1": False, "t2": False}
    return {"sell_round": True, "t1": False, "t2": False}


def pressure_levels(row: dict[str, Any]) -> list[tuple[str, float]]:
    """卖出锚:前高 / 昨高 + **筹码 85% / 95% 分位成本**(W5 拍板 7 · tushare 模型 · 2026-09-26)(日内高单独当(略)判 · 不进带).

    筹码两位由 `run_shadow` 从 `chip_cost_tushare_daily` 最新行贴进 `row`(`chip_cost_85pct` / `chip_cost_95pct`);
    读数表没这两列时(表未建 / 该票无行)自然不进带 —— 与前高 / 昨高同一条「缺则不进」纪律。
    """
    out = []
    for col, cn in (
        ("lvl_prev_high", "前高"),
        ("lvl_yday_high", "昨高"),
        ("chip_cost_85pct", "筹码85%"),
        ("chip_cost_95pct", "筹码95%"),
    ):
        v = _f(row.get(col))
        if v is not None and v > 0:
            out.append((cn, v))
    return out


def support_levels(row: dict[str, Any]) -> list[tuple[str, float]]:
    """接回锚:VWAP / 开盘 / 昨收 / 前低."""
    out = []
    for col, cn in (
        ("vwap", "VWAP"),
        ("lvl_open", "开盘"),
        ("lvl_prev_close", "昨收"),
        ("lvl_prev_low", "前低"),
    ):
        v = _f(row.get(col))
        if v is not None and v > 0:
            out.append((cn, v))
    return out


def _yi(v: Any) -> str:
    """成交额 元 → 「N.NN 亿」· 缺位「未取」(`pending_work #478`:此前直接印原始元).

    `amt_30m` / `amt_prev_30m` 是 5 分钟 bar `amount` 之和,单位**元**
    (`intraday_readings.compute_structure_readings` 头注)· 全系统金额口径是亿。
    """
    fv = _f(v)
    return "未取" if fv is None else f"{fv / 1e8:.2f}亿"


def _near_below(price: float, levels: list[tuple[str, float]]) -> str | None:
    for cn, lv in levels:
        if lv * (1.0 - NEAR_LEVEL_PCT) <= price <= lv:
            return cn
    return None


def _near_above(price: float, levels: list[tuple[str, float]]) -> str | None:
    for cn, lv in levels:
        if lv <= price <= lv * (1.0 + NEAR_LEVEL_PCT):
            return cn
    return None


def _readings_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "price",
        "pct_change",
        "vwap",
        "vwap_rel",
        "new_high_cnt",
        "up_min_share",
        "up_min_share_slope",
        "big_net_5m",
        "big_net_day",
        "buy_sell_ratio",
        "blowup_cnt",
        "boards",
        "amt_30m",
        "amt_prev_30m",
        "breakout_no_t",
        *ir.LEVEL_COLUMNS,
    )
    return {k: (_f(row.get(k)) if k != "breakout_no_t" else row.get(k)) for k in keys}


def shadow_id(d: _dt.date, code: str, kind: str, round_no: int) -> str:
    return f"S{d:%Y%m%d}-{code}-{_KIND_SHORT[kind]}{round_no}"


def evaluate(
    row: dict[str, Any],
    prev_row: dict[str, Any] | None,
    state: DayState,
    *,
    now: _dt.datetime,
    regime: str | None = None,
    hs300_pct: float | None = None,
) -> tuple[list[dict[str, Any]], DayState]:
    """一票一 fire:读数行 + 上一行 + 回合状态(+ 市场势)→ 本次要落的信号(0~2 条)+ 新状态 · 纯函数.

    顺序:突破态 → 事件腿(全天 · 三档皆放)→ 收口(S 回合接回 / T1 接回 / T2 卖底仓)→ 开腿(S 回合 · T1 · T2)。
    W6(拍板 8):`regime` 由 `regime_gate` 决定哪些腿能开;None(十点前 / 取不到)= 不闸,信号如实带 regime=None。
    """
    sigs: list[dict[str, Any]] = []
    price = _f(row.get("price"))
    if price is None or price <= 0:
        return sigs, state
    d: _dt.date = row["trade_date"]
    code = str(row["code"])
    ts = row["ts"]
    t = now.astimezone(_CN).time() if getattr(now, "tzinfo", None) else now.time()
    snap = _readings_snapshot(row)
    slope = _f(row.get("up_min_share_slope"))
    big5 = _f(row.get("big_net_5m"))
    proxy = big5 is None  # 真主买主卖缺 ⇒ 只用上涨占比斜率(如实标)
    gate = regime_gate(regime)

    def _sig(kind: str, round_no: int, note: str, **extra: Any) -> dict[str, Any]:
        return {
            "code": code,
            "trade_date": d,
            "ts": ts,
            "signal_kind": kind,
            "round_no": round_no,
            "shadow_id": shadow_id(d, code, kind, round_no),
            "trigger_px": price,
            "regime": regime,
            "readings": {
                **snap,
                "proxy": proxy,
                "anchor": extra.get("anchor"),
                "regime": regime,
                "hs300_1000": hs300_pct,
            },
            "paired_signal_id": extra.get("paired_signal_id"),
            "note": note,
        }

    # ① 突破态(只由最新读数决定 · 活着就禁卖出卡;首次进入推一张提示)
    flag = row.get("breakout_no_t")
    if flag is True:
        if not state.breakout_active:
            state.breakout_no += 1
            state.breakout_active = True
            sigs.append(
                _sig(
                    SIGNAL_BREAKOUT,
                    state.breakout_no,
                    "突破压力位 ∧ 近 30 分钟成交额 ≥ 前 30 分钟 × 1.5 ∧ 上涨占比在升 ⇒ 勿做T(亏的是整段涨幅)",
                    anchor="前高/昨高",
                )
            )
    else:
        state.breakout_active = False

    # ② 事件腿 D:炸板 ⇒ 当日兑现(每日一次 · 全天)
    bc = row.get("blowup_cnt")
    if not state.event_done and bc is not None and int(bc) >= 1:
        state.event_done = True
        sigs.append(
            _sig(
                SIGNAL_EVENT_BLOWUP,
                0,
                f"触及涨停后炸板 {int(bc)} 次 ⇒ 当日兑现(D 腿 · 回测 +44.6bp t 6.4 vs 持有到收盘)",
                anchor="涨停价",
            )
        )

    # ③a W6 · T1 / T2 尾盘收口(14:50 后 · 与 S 回合的强制接回同一时刻)
    if t >= FORCE_REBUY_T:
        if state.open_t1 is not None:
            sigs.append(
                _sig(
                    SIGNAL_T1_REBUY,
                    0,
                    "T1 尾盘接回(弱势日早盘冲高卖出 · 14:50 后收口)",
                    anchor="尾盘",
                    paired_signal_id=state.open_t1.get("id"),
                )
            )
            state.open_t1 = None
        if state.open_t2 is not None:
            sigs.append(
                _sig(
                    SIGNAL_T2_SELL,
                    0,
                    "T2 尾盘卖底仓(中性日早盘急跌买入 · 14:50 后收口)",
                    anchor="尾盘",
                    paired_signal_id=state.open_t2.get("id"),
                )
            )
            state.open_t2 = None
        if sigs and state.open_sell is None:
            return sigs, state

    # ③ 接回(先收口)
    if state.open_sell is not None:
        sell_px = _f(state.open_sell.get("trigger_px"))
        sell_ts = state.open_sell.get("ts")
        same_bar = sell_ts is not None and ts is not None and sell_ts >= ts
        forced = t >= FORCE_REBUY_T
        anchor = _near_above(price, support_levels(row))
        decay_ok = (slope is None or slope >= 0) and (big5 is None or big5 >= 0)
        natural = anchor is not None and sell_px is not None and price < sell_px and decay_ok
        if not same_bar and (forced or natural):
            rn = int(state.open_sell.get("round_no") or state.round_no)
            note = (
                "尾盘接回 · 回合收口(14:50 后未接回)"
                if forced and not natural
                else f"回到承接位({anchor})上方 ∧ 卖压衰减 ⇒ 接回"
            )
            sigs.append(
                _sig(
                    SIGNAL_REBUY,
                    rn,
                    note,
                    anchor=anchor or "尾盘",
                    paired_signal_id=state.open_sell.get("id"),
                )
            )
            state.open_sell = None
            state.last_rebuy_px = price
        return sigs, state

    # ③b W6 · T1 / T2 开腿(十点档首个窗口 · 相对昨收 ±T_EARLY_MOVE_PCT · 一天各一次 · 按市场势放行)
    prev_close = _f(row.get("lvl_prev_close"))
    if REGIME_CAPTURE_T <= t <= T_LEG_OPEN_END_T and prev_close and prev_close > 0:
        move = price / prev_close - 1.0
        if gate["t1"] and not state.t1_done and move >= T_EARLY_MOVE_PCT:
            state.t1_done = True
            sig = _sig(
                SIGNAL_T1_SELL,
                0,
                f"弱势日(沪深300 十点 {hs300_pct:+.2f}%)∧ 早盘冲高 {move * 100:+.2f}% ≥ {T_EARLY_MOVE_PCT * 100:.1f}% ⇒ 卖 · 14:50 后接回(T1 · 回测 +40.6bp t 7.6)"
                if hs300_pct is not None
                else f"弱势日 ∧ 早盘冲高 {move * 100:+.2f}% ⇒ 卖 · 14:50 后接回(T1)",
                anchor="昨收",
            )
            sigs.append(sig)
            state.open_t1 = sig
        if gate["t2"] and not state.t2_done and move <= -T_EARLY_MOVE_PCT:
            state.t2_done = True
            sig = _sig(
                SIGNAL_T2_BUY,
                0,
                f"中性日(沪深300 十点 {hs300_pct:+.2f}%)∧ 早盘急跌 {move * 100:+.2f}% ≤ −{T_EARLY_MOVE_PCT * 100:.1f}% ⇒ 买 · 14:50 后卖底仓(T2 · 回测 +27.1bp t 11.0)"
                if hs300_pct is not None
                else f"中性日 ∧ 早盘急跌 {move * 100:+.2f}% ⇒ 买 · 14:50 后卖底仓(T2)",
                anchor="昨收",
            )
            sigs.append(sig)
            state.open_t2 = sig

    # ④ 卖出(开新回合)· 只在窗内 · 突破态禁做 · 新回合 = 新的冲高 · W6:市场势不放行卖出侧 ⇒ 不开
    if not (T_START <= t <= T_END) or state.breakout_active or not gate["sell_round"]:
        return sigs, state
    prev_nh = int((prev_row or {}).get("new_high_cnt") or 0)
    cur_nh = int(row.get("new_high_cnt") or 0)
    day_high = _f(row.get("lvl_day_high"))
    is_new_high = (prev_row is not None and cur_nh > prev_nh) or (
        day_high is not None and price >= day_high * (1.0 - 1e-4)
    )
    new_round_ok = state.last_rebuy_px is None or price > state.last_rebuy_px or is_new_high
    anchor = _near_below(price, pressure_levels(row))
    at_anchor = is_new_high or anchor is not None
    decay = slope is not None and slope < 0 and (big5 is None or big5 <= 0)
    if new_round_ok and at_anchor and decay:
        state.round_no += 1
        sig = _sig(
            SIGNAL_SELL,
            state.round_no,
            (
                f"{'创日内新高' if is_new_high else '压力位(' + str(anchor) + ')下方'} ∧ "
                f"上涨占比衰减{'' if proxy else ' ∧ 大单 5m 净卖'} ⇒ 卖出(接回后成回合)"
            ),
            anchor=anchor or "日内高",
        )
        sigs.append(sig)
        state.open_sell = sig
    return sigs, state


# ══ 读写口 ═════════════════════════════════════════════════════════════════

#: W5(拍板 7 · DEC-247)· 每票最新一行 tushare 筹码分位成本(≤ 当日 · 20 天内)· 表未建 / 读失败 ⇒ {}(不进带)
_SQL_CHIP_LEVELS = """
SELECT DISTINCT ON (code) code, trade_date, cost_85pct, cost_95pct
FROM chip_cost_tushare_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '20 days'
ORDER BY code, trade_date DESC
"""


def load_chip_levels(conn: Any, codes: list[str], d: _dt.date) -> dict[str, dict[str, Any]]:
    """{code: {chip_cost_85pct, chip_cost_95pct, chip_cost_date}} · 读失败 / 表未建返 {}(卖出锚少两位,不炸做T)."""
    if not codes:
        return {}
    try:
        with conn.transaction():  # savepoint · 读失败不毒化同轮读数表的写(见 run_shadow 逐票注释)
            with conn.execute("SELECT to_regclass('public.chip_cost_tushare_daily') AS t") as cur:
                r0 = cur.fetchone()
            if not r0 or not (r0["t"] if isinstance(r0, dict) else r0[0]):
                return {}
            with conn.execute(_SQL_CHIP_LEVELS, {"codes": codes, "d": d}) as cur:
                rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读数细化失败不拖垮做T
        logger.warning(f"shadow_t · 筹码分位读取失败(不进带)· {type(e).__name__}: {e!s:.100}")
        return {}
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        out[str(r["code"])] = {
            "chip_cost_85pct": _f(r.get("cost_85pct")),
            "chip_cost_95pct": _f(r.get("cost_95pct")),
            "chip_cost_date": str(r.get("trade_date") or ""),
        }
    return out


_SQL_DAY_ROWS = (
    "SELECT * FROM shadow_t_signals WHERE code = %(code)s AND trade_date = %(d)s ORDER BY id"
)
_SQL_INSERT = """
INSERT INTO shadow_t_signals
  (code, trade_date, ts, signal_kind, round_no, shadow_id, trigger_px, paired_signal_id, readings, note, regime)
VALUES
  (%(code)s, %(trade_date)s, %(ts)s, %(signal_kind)s, %(round_no)s, %(shadow_id)s, %(trigger_px)s,
   %(paired_signal_id)s, %(readings)s, %(note)s, %(regime)s)
ON CONFLICT (code, trade_date, signal_kind, round_no) DO NOTHING
RETURNING id
"""

#: W6 · 一日一行市场势(10:00 起首次 fire 写 · 取不到不写)
_SQL_REGIME_GET = "SELECT hs300_pct_1000, regime, hs300_pct_pm, regime_pm FROM shadow_t_regime_daily WHERE trade_date = %(d)s"
#: #919 · 午后复判(只写一次 · 已有值不覆盖)
_SQL_REGIME_PM_PUT = """
UPDATE shadow_t_regime_daily SET hs300_pct_pm = %(pct)s, regime_pm = %(regime)s, captured_pm_at = %(at)s
WHERE trade_date = %(d)s AND regime_pm IS NULL
"""
_SQL_REGIME_PUT = """
INSERT INTO shadow_t_regime_daily (trade_date, hs300_pct_1000, regime, captured_at)
VALUES (%(d)s, %(pct)s, %(regime)s, %(at)s)
ON CONFLICT (trade_date) DO NOTHING
"""


def hs300_now() -> float | None:
    """沪深 300 当前涨跌(百分点)· 扳机扫描的指数上下文(`trigger_scan_job._index_ctx_cached`)· 取失败 None(不阻断 · 当轮不写).

    原住入场带账本模块,那个模块 DEC-342 死件确认删(12-03)后搬到这里(取数口不变)。"""
    try:
        from src.scheduler.trigger_scan_job import _index_ctx_cached

        v = _index_ctx_cached().get("000300")
        return None if v is None else float(v)
    except Exception as e:  # noqa: BLE001 · 取不到 ⇒ None(调用方当轮不写 · 下轮再试)
        logger.warning(f"shadow_t · 沪深300 取失败 · {type(e).__name__}: {e!s:.80}")
        return None


def ensure_regime(conn: Any, d: _dt.date, now: _dt.datetime) -> tuple[str | None, float | None]:
    """W6 · 十点市场势:10:00 前 ⇒ (None, None);已有当日行 ⇒ 读;否则现取沪深 300 写一行(取不到当轮不写 · 下轮再试).

    #919:≥ `REGIME_CAPTURE_T` 之后再过 `REGIME_RECHECK_T`(13:20)⇒ 午后复判一次写 `regime_pm`(只写一次);
    有 `regime_pm` ⇒ 返午后的势(午后的 S 回合 / D 卡按它判)· 午后取不到 ⇒ 当轮照十点的返(下轮再试)。
    """
    from src.core.entry_band import tone_of

    t = now.astimezone(_CN).time() if getattr(now, "tzinfo", None) else now.time()
    if t < REGIME_CAPTURE_T:
        return None, None
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:  # savepoint(同上)
            cur.execute(_SQL_REGIME_GET, {"d": d})
            row = cur.fetchone()
        if row and row.get("regime"):
            if t < REGIME_RECHECK_T:
                return str(row["regime"]), _f(row.get("hs300_pct_1000"))
            if row.get("regime_pm"):
                return str(row["regime_pm"]), _f(row.get("hs300_pct_pm"))
            pct_pm = hs300_now()
            regime_pm = tone_of(pct_pm)
            if regime_pm is None:  # 午后取不到 ⇒ 当轮照十点的(下轮再试)
                return str(row["regime"]), _f(row.get("hs300_pct_1000"))
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(
                    _SQL_REGIME_PM_PUT, {"d": d, "pct": pct_pm, "regime": regime_pm, "at": now}
                )
            logger.info(
                f"shadow_t · 午后市场势复判 {d} 沪深300 {pct_pm:+.2f}% ⇒ {regime_pm}"
                f"(十点 {row.get('regime')})"
            )
            return regime_pm, pct_pm
        pct = hs300_now()
        regime = tone_of(pct)
        if regime is None:
            return None, None
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(_SQL_REGIME_PUT, {"d": d, "pct": pct, "regime": regime, "at": now})
        logger.info(f"shadow_t · 十点市场势 {d} 沪深300 {pct:+.2f}% ⇒ {regime}")
        return regime, pct
    except Exception as e:  # noqa: BLE001 · 市场势读写失败 ⇒ 不闸(旧行为)· 如实印 None
        logger.warning(f"shadow_t · 市场势读写失败(本轮不闸)· {type(e).__name__}: {e!s:.100}")
        return None, None


_SQL_EXISTING = """
SELECT id FROM shadow_t_signals
WHERE code = %(code)s AND trade_date = %(trade_date)s AND signal_kind = %(signal_kind)s AND round_no = %(round_no)s
"""
_SQL_MARK_CARD = (
    "UPDATE shadow_t_signals SET card_sent_at = %(at)s, card_alert_key = %(key)s WHERE id = %(id)s"
)
_SQL_PENDING_FILL = """
SELECT id, code, ts FROM shadow_t_signals
WHERE trade_date = %(d)s AND hypo_fill_px IS NULL AND ts <= %(cutoff)s
ORDER BY code, ts
"""
_SQL_SET_FILL = """
UPDATE shadow_t_signals SET hypo_fill_px = %(px)s, hypo_fill_rule = %(rule)s, hypo_fill_ts = %(at)s
WHERE id = %(id)s
"""
_SQL_SET_CLOSE = (
    "UPDATE shadow_t_signals SET close_1455 = %(px)s "
    "WHERE trade_date = %(d)s AND code = %(code)s AND close_1455 IS NULL"
)


def load_day_rows(conn: Any, code: str, d: _dt.date) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_DAY_ROWS, {"code": code, "d": d})
        return [dict(r) for r in cur.fetchall()]


def insert_signal(conn: Any, sig: dict[str, Any]) -> tuple[int, bool]:
    """幂等落一条信号 → (id, 是否新落)· 撞唯一键 = 同回合已推过,返旧 id 且 False."""
    params = {
        "code": sig["code"],
        "trade_date": sig["trade_date"],
        "ts": sig["ts"],
        "signal_kind": sig["signal_kind"],
        "round_no": int(sig.get("round_no") or 0),
        "shadow_id": sig["shadow_id"],
        "trigger_px": sig.get("trigger_px"),
        "paired_signal_id": sig.get("paired_signal_id"),
        "readings": Jsonb(json.loads(json.dumps(sig.get("readings") or {}, default=str))),
        "note": sig.get("note"),
        "regime": sig.get("regime"),
    }
    # 铁律 26 对偶条款:tuple conn(MCP 直连)与 dict_row(scheduler pool)双端都可能调 ⇒ 游标级收口
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_INSERT, params)
        row = cur.fetchone()
        if row is not None:
            return int(row["id"]), True
        cur.execute(_SQL_EXISTING, params)
        old = cur.fetchone()
        return (int(old["id"]) if old else -1), False


def mark_card_sent(conn: Any, sig_id: int, alert_key: str, at: _dt.datetime) -> None:
    with conn.cursor() as cur:
        cur.execute(_SQL_MARK_CARD, {"id": sig_id, "key": alert_key, "at": at})


def _bar_dt(b: dict[str, Any]) -> _dt.datetime | None:
    raw = str(b.get("datetime") or "")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return _dt.datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def pick_hypo_fill(
    bars_1min: list[dict[str, Any]], sig_ts: _dt.datetime, *, delay_min: int = HYPO_FILL_DELAY_MIN
) -> tuple[float | None, str]:
    """卡后 N 分钟价:第一根 `datetime ≥ ts + N 分钟` 的 1 分钟 bar 收盘 → (价, 口径)· 纯函数."""
    if sig_ts.tzinfo is not None:
        sig_ts = sig_ts.astimezone(_CN).replace(tzinfo=None)
    target = sig_ts + _dt.timedelta(minutes=delay_min)
    for b in bars_1min or []:
        bt = _bar_dt(b)
        c = _f(b.get("close"))
        if bt is not None and c is not None and bt >= target:
            return c, f"1min_close_t+{delay_min}"
    return None, "missing"


def fill_hypo_prices(conn: Any, router: Any, d: _dt.date, now: _dt.datetime) -> int:
    """回填当日待定的假设成交价(卡后 2 分钟 · 1 分钟线现取)· 取不到留 NULL 下次再试(14:55 后仍缺 = 回看时按缺记)."""
    cutoff = now - _dt.timedelta(minutes=HYPO_FILL_DELAY_MIN)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PENDING_FILL, {"d": d, "cutoff": cutoff})
        pending = [dict(r) for r in cur.fetchall()]
    if not pending:
        return 0
    bars_cache: dict[str, list[dict[str, Any]]] = {}
    n = 0
    for p in pending:
        code = str(p["code"])
        if code not in bars_cache:
            try:
                bars_cache[code] = [dict(b) for b in router.fetch_intraday(code, d, "1min")]
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"shadow_t · 1 分钟线取数失败 {code} · {type(e).__name__}: {e!s:.80}"
                )
                bars_cache[code] = []
        px, rule = pick_hypo_fill(bars_cache[code], p["ts"])
        if px is None:
            continue
        with conn.cursor() as cur:
            cur.execute(_SQL_SET_FILL, {"id": p["id"], "px": px, "rule": rule, "at": now})
        n += 1
    return n


def fill_close(conn: Any, d: _dt.date, close_by_code: dict[str, float]) -> int:
    n = 0
    with conn.cursor() as cur:
        for code, px in close_by_code.items():
            if px is None:
                continue
            cur.execute(_SQL_SET_CLOSE, {"d": d, "code": code, "px": px})
            n += cur.rowcount
    return n


# ══ 卡 ═════════════════════════════════════════════════════════════════════


_REGIME_CN = {REGIME_STRONG: "强势", REGIME_NEUTRAL: "中性", REGIME_WEAK: "弱势"}


def _tone_label() -> str:
    from src.core.entry_band import TONE_PCT

    return f"{TONE_PCT:.1f}%"


TONE_PCT_LABEL = _tone_label()


def script_t_line(can_t: bool | None) -> str:
    """卡顶一行:昨夜庭给本仓的持仓剧本允不允许做T(DEC-283「做T 只对剧本没坏的持仓」).

    🔴 N-10-12:10:00~N:N 三张「T2 · 中性日早盘急跌 ⇒ 买」推给用户(XXXXXX / XXXXXX / XXXXXX),
    而三只的持仓剧本都写 `can_t=false`(XXXXXX 的浮盈保护卖半卡 8 分钟前刚推)—— 卡上只有「⇒ 买」。
    信号照推、影子账照记(这是测量);只是把剧本那一条印在最前面。
    """
    if can_t is False:
        return "🚫 今日持仓剧本:本仓**不做T**(昨夜庭 `can_t=false`)⇒ 本卡只记影子账,**不是做T建议**"
    if can_t is True:
        return "✅ 今日持仓剧本允许做T(昨夜庭 `can_t=true`)"
    return "持仓剧本做T 开关未取到(今日无作战计划或本仓无剧本)⇒ 按影子卡读"


def holding_can_t(conn: Any, d: _dt.date, code: str) -> bool | None:
    """当日作战计划持仓剧本里本仓的 `can_t` · 读不到 ⇒ None(不猜)."""
    try:
        from src.db.desk_floors import battle_plan_row

        plan = battle_plan_row(conn, d) or {}
    except Exception as e:  # noqa: BLE001 · 读不到只少一行,不拖垮推卡
        logger.warning(f"shadow_t · 持仓剧本读取失败 · {type(e).__name__}: {e!s:.100}")
        return None
    for h in plan.get("holdings_scripts") or []:
        if isinstance(h, dict) and str(h.get("code")) == str(code):
            v = h.get("can_t")
            return v if isinstance(v, bool) else None
    return None


def render_card(sig: dict[str, Any], name: str, *, can_t: bool | None = None) -> Any:
    """信息卡(不是照做卡)· 标「影子期 · 记分中 · 执行归你」· 带影子编号与读数原文 · 卡顶印持仓剧本的做T 开关."""
    from src.feishu.cards import CardPayload

    kind = sig["signal_kind"]
    r = sig.get("readings") or {}
    code = sig["code"]
    px = _f(sig.get("trigger_px"))
    rn = int(sig.get("round_no") or 0)
    head = {
        SIGNAL_SELL: f"卖出卡 · 回合 {rn}",
        SIGNAL_REBUY: f"接回卡 · 回合 {rn} 收口",
        SIGNAL_EVENT_BLOWUP: "事件腿 · 炸板兑现",
        SIGNAL_BREAKOUT: "突破中 · 勿做T",
        SIGNAL_T1_SELL: "T1 · 弱势日早盘冲高 ⇒ 卖",
        SIGNAL_T1_REBUY: "T1 · 尾盘接回 · 收口",
        SIGNAL_T2_BUY: "T2 · 中性日早盘急跌 ⇒ 买",
        SIGNAL_T2_SELL: "T2 · 尾盘卖底仓 · 收口",
    }[kind]
    title = f"🧪 影子做T · {code} {name} · {head} · {_hhmm(sig.get('ts'))}"[:200]
    row_for_levels = {**r, "vwap": r.get("vwap")}
    lines = [
        script_t_line(can_t),
        f"影子编号 {sig['shadow_id']} · 影子期 · 记分中 · **执行归你**(信息卡,不是照做卡)",
        f"触发价 {px:.2f}(涨幅 {ir.cell(r.get('pct_change'))}%)· "
        f"vs VWAP {ir.cell(r.get('vwap_rel'))}% · 锚 {r.get('anchor') or '—'}",
        ir.level_lines(row_for_levels),
        f"买盘:涨分钟占比 {ir.cell(r.get('up_min_share'), '{:.2f}')}"
        f"(Δ{ir.cell(r.get('up_min_share_slope'))})· "
        f"大单 5m {'未取(占比斜率代理)' if r.get('proxy') else ir.cell(r.get('big_net_5m')) + '亿'} · "
        f"日 {'未取' if r.get('big_net_day') is None else ir.cell(r.get('big_net_day')) + '亿'} · "
        f"新高 {ir.cell(r.get('new_high_cnt'), '{:.0f}')} 次 · "
        f"炸板 {ir.cell(r.get('blowup_cnt'), '{:.0f}')} 次",
        f"量能:近 30 分钟 {_yi(r.get('amt_30m'))} vs 前 30 分钟 {_yi(r.get('amt_prev_30m'))}",
        f"条件原文:{sig.get('note') or '—'}",
        # W6 · 市场势一行(闸的读数 · 十点前 / 取不到如实印)
        (
            f"市场势:沪深300 十点 {r.get('hs300_1000'):+.2f}% ⇒ {_REGIME_CN.get(str(r.get('regime')), r.get('regime'))}"
            f"(弱势放行 S + T1 · 中性放行 T2 · 强势只放 D · ±{TONE_PCT_LABEL})"
            if r.get("hs300_1000") is not None and r.get("regime")
            else "市场势:十点前 / 沪深300 未取到 ⇒ 本轮不闸(旧行为)"
        ),
    ]
    if kind in (SIGNAL_SELL, SIGNAL_EVENT_BLOWUP, SIGNAL_T1_SELL):
        lines.append(
            "机器账:假设卡后 2 分钟价成交 · 对照持有到 14:55"
            + (" · 接回卡到时另推(未接回不推第二张卖出卡)" if kind == SIGNAL_SELL else "")
        )
    elif kind in (SIGNAL_REBUY, SIGNAL_T1_REBUY):
        lines.append(
            f"机器账:本回合净收益 = 卖出价 / 接回价 − 1 − {FRICTION_BP:.0f}bp(摩擦按回合乘倍)"
        )
    elif kind == SIGNAL_T2_BUY:
        lines.append("机器账:假设卡后 2 分钟价买入 · 14:50 后卖底仓收口(T2 · 只对已有底仓的持仓票)")
    elif kind == SIGNAL_T2_SELL:
        lines.append(f"机器账:本腿净收益 = 卖出价 / 买入价 − 1 − {FRICTION_BP:.0f}bp")
    else:
        lines.append("本回合不推卖出卡;突破态解除后再评估(回测:强势日卖新高 −17~−23bp)")
    return CardPayload(
        template="A",
        urgency="normal",
        title=title,
        info_lines=lines,
        guidance=[
            "影子期两本账:机器账 = 信号假设成交;人账 = 你真实成交(record_execution 入账)· 20 个交易日后一起回看",
            "判据事前写死:均值 > 0 且 t ≥ 2 · n ≥ 60 持仓日 才升格为夜庭可挂的 executable 读数腿;n 不够延期不降线",
        ],
        project_action_block=(
            "🟢 要真做:进 Claude Code「盘中作战台」(Code 标签页新会话说「开作战台」) 输入「影子做T 回合:<影子编号> 我已按 <价> 成交 <股数>」"
            "· 系统用 record_execution 记人账(T+1:当日买入禁卖 · 只对已有底仓的持仓票)"
        ),
        priority="urgent",
    )


#: 市场势 → (今日放行 · 不开)· 与 `regime_gate` 同义,只是人话
_REGIME_LEGS_CN = {
    REGIME_WEAK: (
        "卖出回合 S(10:00~14:30 · 压力位下方 ∧ 买盘衰减)+ T1(十点档冲高 ≥1.5% ⇒ 卖 · 14:50 后接回)"
        "· D 炸板兑现全天",
        "T2(回测只在中性日为正)",
    ),
    REGIME_NEUTRAL: (
        "T2(十点档急跌 ≥1.5% ⇒ 买 · 14:50 后卖底仓)· D 炸板兑现全天",
        "卖出回合 S · T1",
    ),
    REGIME_STRONG: (
        "只放 D 炸板兑现",
        "S · T1 · T2(回测:强势日卖新高 −17~−23bp)",
    ),
}


def _regime_holding_line(
    code: str, name: str, row: dict[str, Any] | None, regime: str
) -> tuple[str, bool]:
    """一只持仓在市场势日卡上的一行 → (行, 是否已满足本势的 T 腿条件) · 纯函数."""
    price = _f((row or {}).get("price"))
    prev_close = _f((row or {}).get("lvl_prev_close"))
    if not row or price is None or price <= 0 or not prev_close or prev_close <= 0:
        return f"{code} {name} · 本轮无读数(停牌 / 未取到)", False
    move = price / prev_close - 1.0
    head = f"{code} {name} · 现价 {price:.2f}({move * 100:+.2f}% vs 昨收)"
    thr = T_EARLY_MOVE_PCT * 100
    hit = False
    if regime == REGIME_WEAK:
        hit = move >= T_EARLY_MOVE_PCT
        leg = (
            f"✅ 冲高 ≥+{thr:.1f}% ⇒ T1 卖出卡另推"
            if hit
            else f"T1 未触发(需 ≥+{thr:.1f}% · 差 {thr - move * 100:.2f}pp)"
        )
        ups = [(cn, v) for cn, v in pressure_levels(row) if v > price]
        near = min(ups, key=lambda x: x[1]) if ups else None
        tail = (
            f"最近压力位 {near[0]} {near[1]:.2f}(+{(near[1] / price - 1) * 100:.1f}%)"
            if near
            else "上方无压力位读数"
        )
    elif regime == REGIME_NEUTRAL:
        hit = move <= -T_EARLY_MOVE_PCT
        leg = (
            f"✅ 急跌 ≤−{thr:.1f}% ⇒ T2 买入卡另推"
            if hit
            else f"T2 未触发(需 ≤−{thr:.1f}% · 差 {move * 100 + thr:.2f}pp)"
        )
        downs = [(cn, v) for cn, v in support_levels(row) if v < price]
        near = max(downs, key=lambda x: x[1]) if downs else None
        tail = (
            f"最近承接位 {near[0]} {near[1]:.2f}({(near[1] / price - 1) * 100:.1f}%)"
            if near
            else "下方无承接位读数"
        )
    else:
        leg, tail = "强势日不做T(只放 D)", "炸板则另推 D 卡"
    return f"{head} · {leg} · {tail}", hit


def render_regime_card(
    d: _dt.date,
    regime: str,
    hs300_pct: float | None,
    rows_by_code: dict[str, dict[str, Any]],
    names: dict[str, str],
    *,
    now: _dt.datetime,
) -> Any:
    """市场势日卡(信息卡 · 无触发也推)· 纯函数(除 CardPayload 构造)."""
    from src.feishu.cards import CardPayload

    cn = _REGIME_CN.get(regime, regime)
    pct_txt = f"{hs300_pct:+.2f}%" if hs300_pct is not None else "未取"
    t = now.astimezone(_CN).time() if getattr(now, "tzinfo", None) else now.time()
    allow, deny = _REGIME_LEGS_CN.get(regime, ("—", "—"))
    lines = [
        f"市场势:沪深300 十点 {pct_txt} ⇒ **{cn}**(±{TONE_PCT_LABEL} 分档 · `entry_band.tone_of`)",
        f"今日放行:{allow}",
        f"今日不开:{deny}",
    ]
    hits = 0
    if rows_by_code:
        for code in sorted(rows_by_code):
            line, hit = _regime_holding_line(code, names.get(code, ""), rows_by_code[code], regime)
            hits += int(hit)
            lines.append(line)
    else:
        lines.append("当前无持仓 ⇒ 今日无做T 对象")
    late = t > T_LEG_OPEN_END_T
    if regime == REGIME_STRONG:
        lines.append("强势日不开 T1 / T2 / S;持仓炸板时另推 D 卡")
    elif late:
        lines.append(
            f"市场势 {t:%H:%M} 才取到 ⇒ 十点档(10:00~{T_LEG_OPEN_END_T:%H:%M})T1 / T2 窗口已过,今日不开 T 腿"
        )
    else:
        lines.append(
            f"十点档(10:00~{T_LEG_OPEN_END_T:%H:%M})T 腿:{hits} 只满足(满足的另推卡)"
            f"· 过 {T_LEG_OPEN_END_T:%H:%M} 今日不再开 T1 / T2"
        )
    if regime == REGIME_WEAK:
        lines.append(
            "卖出回合 S 全天 10:00~14:30 盯压力位,条件到了另推卖出卡 / 接回卡;没有卡 = 条件没到"
        )
    lines.append("影子期 · 记分中 · **执行归你**(信息卡,不是照做卡)· 判据未改(DEC-249)")
    return CardPayload(
        template="A",
        urgency="normal",
        title=f"🧪 影子做T · 今日市场势 · {cn} · 沪深300 十点 {pct_txt} · {d:%m-%d}"[:200],
        info_lines=lines,
        guidance=[
            "回测依据:T1 弱势日 +40.6bp t 7.6(n 2,892)· T2 中性日 +27.1bp t 11.0(n 14,765)"
            "· 强势日卖新高 −17~−23bp ⇒ 强势只放 D",
            "每个交易日市场势取到即推一张(无触发也推 · 载体不静默 · 用户 2026-09-28 拍板)",
        ],
        project_action_block=(
            "🟢 要真做:进 Claude Code「盘中作战台」(Code 标签页新会话说「开作战台」) 输入「影子做T 回合:<影子编号> 我已按 <价> 成交 <股数>」"
            "· 系统用 record_execution 记人账(T+1:当日买入禁卖 · 只对已有底仓的持仓票)"
        ),
    )


_SQL_REGIME_CARD_SENT = "SELECT 1 FROM alert_history WHERE alert_key = %(k)s LIMIT 1"


def maybe_push_regime_card(
    conn: Any,
    d: _dt.date,
    now: _dt.datetime,
    regime: str | None,
    hs300_pct: float | None,
    *,
    rows_by_code: dict[str, dict[str, Any]],
    names: dict[str, str],
) -> str | None:
    """市场势取到后推一张日卡(一天一张)→ alert_key · 已推 / 未取到 / 判不出 ⇒ None.

    判不出是否已推(台账读失败)⇒ 本轮不推、下一轮再试 —— 这张是信息卡,宁晚五分钟不连推。
    """
    if regime is None or d in _REGIME_CARD_PUSHED:
        return None
    key = f"{REGIME_CARD_KEY_PREFIX}{d.isoformat()}"
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_REGIME_CARD_SENT, {"k": key})
            if cur.fetchone() is not None:
                _REGIME_CARD_PUSHED.add(d)
                return None
    except Exception as e:  # noqa: BLE001 · 判不出 ⇒ 本轮不推
        logger.warning(f"shadow_t · 市场势日卡台账读失败(下轮再试)· {type(e).__name__}: {e!s:.100}")
        return None
    from src.feishu.dispatch import send_card

    try:
        send_card(
            render_regime_card(d, regime, hs300_pct, rows_by_code, names, now=now),
            history_alert_key=key,
        )
    except Exception as e:  # noqa: BLE001 · 推卡失败不拖垮读数 job;台账已由 dispatch 落
        logger.error(f"shadow_t · 市场势日卡推送失败 {d} · {type(e).__name__}: {e!s:.100}")
        _REGIME_CARD_PUSHED.add(d)  # 永久错已落台账,不在同进程里每 5 分钟重撞
        return None
    _REGIME_CARD_PUSHED.add(d)
    logger.info(f"shadow_t · 市场势日卡已推 {d} {regime} 沪深300 {hs300_pct}")
    return key


def render_regime_flip_card(
    d: _dt.date,
    am: str,
    am_pct: float | None,
    pm: str,
    pm_pct: float | None,
    *,
    now: _dt.datetime,
) -> Any:
    """#919 · 午后市场势翻转更正卡(纯函数 · 除 CardPayload 构造)."""
    from src.feishu.cards import CardPayload

    am_cn, pm_cn = _REGIME_CN.get(am, am), _REGIME_CN.get(pm, pm)
    allow, deny = _REGIME_LEGS_CN.get(pm, ("—", "—"))
    pm_txt = f"{pm_pct:+.2f}%" if pm_pct is not None else "未取"
    am_txt = f"{am_pct:+.2f}%" if am_pct is not None else "未取"
    lines = [
        f"市场势更正:十点 {am_txt} ⇒ {am_cn} · {REGIME_RECHECK_T:%H:%M} 沪深300 {pm_txt} ⇒ **{pm_cn}**",
        f"午后起按 {pm_cn} 判:放行 {allow} · 不开 {deny}",
        f"十点档 T1 / T2 窗口({REGIME_CAPTURE_T:%H:%M}~{T_LEG_OPEN_END_T:%H:%M})已过,不补开;午后只影响卖出回合 S 与炸板 D 卡",
        "影子期 · 记分中 · **执行归你**(信息卡,不是照做卡)",
    ]
    return CardPayload(
        template="A",
        urgency="normal",
        title=f"🧪 影子做T · 午后市场势更正 · {am_cn} → {pm_cn} · 沪深300 {pm_txt} · {d:%m-%d}"[
            :200
        ],
        info_lines=lines,
        guidance=[
            "10-13 实证(#919):十点 N 弱势,13:20 已 N,下午的提示方向仍按弱势日给 —— 这张卡就是治这个的"
        ],
        project_action_block="🟢 要真做:同十点日卡 —— 进「盘中作战台」报影子编号与成交(record_execution 记人账 · T+1 只对已有底仓)",
    )


def maybe_push_regime_flip_card(conn: Any, d: _dt.date, now: _dt.datetime) -> str | None:
    """午后复判与十点不同 ⇒ 推一张更正卡(一天至多一张 · `alert_history` 键 `shadow_t_regime:<日>:pm`)· 相同 / 未复判 ⇒ None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_REGIME_GET, {"d": d})
        row = cur.fetchone()
    if not row or not row.get("regime_pm") or row.get("regime_pm") == row.get("regime"):
        return None
    key = f"{REGIME_CARD_KEY_PREFIX}{d.isoformat()}:pm"
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_REGIME_CARD_SENT, {"k": key})
        if cur.fetchone() is not None:
            return None
    from src.feishu.dispatch import send_card

    send_card(
        render_regime_flip_card(
            d,
            str(row["regime"]),
            _f(row.get("hs300_pct_1000")),
            str(row["regime_pm"]),
            _f(row.get("hs300_pct_pm")),
            now=now,
        ),
        history_alert_key=key,
    )
    logger.info(f"shadow_t · 午后市场势更正卡已推 {d} {row['regime']} → {row['regime_pm']}")
    return key


def push_signal_card(
    conn: Any, sig_id: int, sig: dict[str, Any], name: str, now: _dt.datetime
) -> str | None:
    """推信息卡并留痕(直调 send_card · 唯一 alert_key = 影子编号 ⇒ 不同回合各自成卡 · 红线 9)."""
    from src.feishu.dispatch import send_card

    key = f"shadow_t:{sig['shadow_id']}"
    can_t = holding_can_t(conn, now.date(), str(sig.get("code")))
    try:
        send_card(render_card(sig, name, can_t=can_t), history_alert_key=key)
    except Exception as e:  # noqa: BLE001 · 推卡失败不拖垮读数 job;台账已由 dispatch 落
        logger.error(f"shadow_t · 推卡失败 {sig['shadow_id']} · {type(e).__name__}: {e!s:.100}")
        return None
    mark_card_sent(conn, sig_id, key, now)
    return key


# ══ 一次 fire ═══════════════════════════════════════════════════════════════


def run_shadow(
    conn: Any,
    d: _dt.date,
    now: _dt.datetime,
    *,
    rows_by_code: dict[str, dict[str, Any]],
    prev_rows_by_code: dict[str, dict[str, Any]],
    bars_by_code: dict[str, list[dict[str, Any]]],
    names: dict[str, str],
    router: Any,
) -> dict[str, Any]:
    """持仓票逐票评估 → 落信号 → 推卡 → 回填假设成交 → 14:55 后落对照价 · 返统计."""
    stats: dict[str, Any] = {"evaluated": 0, "signals": 0, "cards": 0, "fills": 0, "closes": 0}
    chip_levels = load_chip_levels(conn, list(rows_by_code), d)  # W5 · 筹码 85 / 95 分位(缺 ⇒ {})
    regime, hs300_pct = ensure_regime(
        conn, d, now
    )  # W6 · 十点市场势(十点前 None · 取不到 None = 不闸)
    stats["regime"] = regime
    for code, row in sorted(rows_by_code.items()):
        stats["evaluated"] += 1
        try:
            with conn.transaction():
                state = state_from_rows(load_day_rows(conn, code, d))
                if code in chip_levels:
                    row = {**row, **chip_levels[code]}
                sigs, _ = evaluate(
                    row,
                    prev_rows_by_code.get(code),
                    state,
                    now=now,
                    regime=regime,
                    hs300_pct=hs300_pct,
                )
                for sig in sigs:
                    sig_id, fresh = insert_signal(conn, sig)
                    if not fresh:
                        continue
                    stats["signals"] += 1
                    if CARDS_ENABLED and push_signal_card(
                        conn, sig_id, sig, names.get(code, ""), now
                    ):
                        stats["cards"] += 1
        except Exception as e:  # noqa: BLE001 · 单票失败不拖垮其他票
            logger.error(f"shadow_t · {code} 评估失败 · {type(e).__name__}: {e!s:.120}")
    # 市场势日卡(用户 2026-09-28 拍板 · 无触发也推 · 一天一张)· 与信号同一轮读数(筹码位并进压力带)
    try:
        with conn.transaction():  # savepoint(同上)
            stats["regime_card"] = CARDS_ENABLED and maybe_push_regime_card(
                conn,
                d,
                now,
                regime,
                hs300_pct,
                rows_by_code={c: {**r, **chip_levels.get(c, {})} for c, r in rows_by_code.items()},
                names=names,
            )
    except Exception as e:  # noqa: BLE001 · 日卡失败不拖垮信号与回填
        logger.warning(f"shadow_t · 市场势日卡失败(下轮再试)· {type(e).__name__}: {e!s:.100}")
    # #919 · 午后复判翻转 ⇒ 更正卡(一天至多一张)
    try:
        with conn.transaction():  # savepoint(同上)
            stats["regime_flip_card"] = CARDS_ENABLED and maybe_push_regime_flip_card(conn, d, now)
    except Exception as e:  # noqa: BLE001 · 更正卡失败不拖垮信号与回填(下轮再试)
        logger.warning(f"shadow_t · 午后市场势更正卡失败(下轮再试)· {type(e).__name__}: {e!s:.100}")
    try:
        with conn.transaction():  # savepoint(同上)
            stats["fills"] = fill_hypo_prices(conn, router, d, now)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"shadow_t · 假设成交回填失败 · {type(e).__name__}: {e!s:.100}")
    t = now.astimezone(_CN).time() if getattr(now, "tzinfo", None) else now.time()
    if t >= CLOSE_T:
        closes: dict[str, float] = {}
        for code in rows_by_code:
            bars = bars_by_code.get(code) or []
            last = [b for b in bars if _f(b.get("close")) is not None]
            if last:
                closes[code] = float(last[-1]["close"])
        try:
            with conn.transaction():  # savepoint(同上)
                stats["closes"] = fill_close(conn, d, closes)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"shadow_t · 对照价回填失败 · {type(e).__name__}: {e!s:.100}")
    if stats["signals"] or stats["fills"] or stats["closes"]:
        logger.info(f"shadow_t · @{now:%H:%M} {stats}")
    return stats


__all__ = [
    "CLOSE_T",
    "FORCE_REBUY_T",
    "FRICTION_BP",
    "REGIME_CAPTURE_T",
    "CARDS_ENABLED",
    "REGIME_RECHECK_T",
    "REGIME_CARD_KEY_PREFIX",
    "SIGNAL_BREAKOUT",
    "SIGNAL_EVENT_BLOWUP",
    "SIGNAL_KINDS",
    "SIGNAL_REBUY",
    "SIGNAL_SELL",
    "SIGNAL_T1_REBUY",
    "SIGNAL_T1_SELL",
    "SIGNAL_T2_BUY",
    "SIGNAL_T2_SELL",
    "T_EARLY_MOVE_PCT",
    "T_LEG_OPEN_END_T",
    "ensure_regime",
    "regime_gate",
    "DayState",
    "evaluate",
    "fill_close",
    "fill_hypo_prices",
    "insert_signal",
    "load_chip_levels",
    "load_day_rows",
    "maybe_push_regime_card",
    "maybe_push_regime_flip_card",
    "pick_hypo_fill",
    "pressure_levels",
    "render_card",
    "render_regime_card",
    "run_shadow",
    "shadow_id",
    "state_from_rows",
    "support_levels",
]
