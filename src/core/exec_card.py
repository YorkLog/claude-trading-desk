"""执行卡「照着就能下单」的要素(批2 A-1 · 2026-08-09)· 纯函数零 IO

⚠️ 批2 钦定(2026-08-09 ·用户拍板(略))· 施工单 = docs/BATCH2-2026-08-09.md A-1
   上游依据 = `design_C §2.4 规则②`「执行参数**四要素**(限价 / 仓位%折算金额 / 止损 / **距板**)
   一个不缺 ——用户不需要打开任何其他东西即可下单」+ `§6` 卡一样板明写「限价≤21.35」。

## 为什么限价是**推导**出来的,不是让写入侧多写一个字段

生产真核 @2026-08-09 17:26:近 40 天 23 条 executable 腿,
`trigger_price / stop / 仓位 / expiry` **23/23 都有**,而 `limit_price` / `price_band` **0/23**。
⇒ 若改成「要求裁决庭再写一个限价」,存量 23 条一条都用不上,还要新加一道写入侧闸,
而写入侧(LLM)恰恰是最容易漏的一环 —— 那是把成本推给最不可靠的环节。
限价本来就是「计划价 + 一个滑点」,系统里**已经有那个滑点常量**,直接算即可。

## 滑点常量与反事实台账**共用一个数**(刻意)

`close_trigger` 的反事实回填假设「照卡执行会成交在 fired_price × 1.002(买)/ ×0.998(卖)」
—— 那是 `design_C §4.1` 用 20 笔真实成交校准出来的。
执行卡的限价用**同一个数**,于是:**台账假设你付的价 = 卡让你挂的价**。
两处各写一份就会出现「台账按 +0.2% 记账、卡让你挂 +0.5%」这种没人发现的口径分裂
—— 同一概念两处定义,正是本轮全批在治的病。故常量住这里,`close_trigger` 从这里 import。

## 限价基准 = **触发价**,不是现价(刻意)

`DEC-161 拍板1`(略)预授权的是**计划里的那个价**,不是「此刻不管多少钱」。
以现价为基准 = 系统默默替你追高。故基准取触发价;若现价已越过限价,**卡上如实标出来**,
追不追由你决定(哲学 1)。不设「超过 X% 就不推」之类的阈值 —— 那是替你做决定。

## 命名避坑

`plan_triggers.limit_prices`(复数)= **涨跌停价**,与本模块 `order_limit_price` = **挂单限价**
是两个概念。两者都简称「限价」正是本轮在治的「同名不同义」,故本模块一律用 `order_limit_*` 全名。
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from datetime import date as date_type
from typing import Any, cast

from src.core.cash_gap import cash_gap


def decision_cycle_context(decision_id: object) -> dict[str, Any]:
    """武装决策的「主力周期段 + 依据 + 证伪条款」(DEC-218 D0 步 10 · **卡面段的唯一取数口**).

    返 `{cycle_phase, basis, clauses, decided_on}`;无 `decision_id` / 读失败 ⇒ 全空
    (卡面印「未判」,**不猜**)。读失败**留 warning**,不让一张卡因为这一行没出。

    🔴 **2026-09-08 从 `trigger_scan_job` 提升到本模块**(`pending_work #451`)——
    原来它是 `trigger_scan_job` 的私有函数,于是 D0 卡面段**只长在执行卡与就绪包上**,
    09:26 竞价扳机卡二与 14:48 尾盘扳机卡三**印不出主力周期段**(首夜 N8 只半绿)。
    ⇒ 与 `fill_priority_order` 同一条纪律:**共用一个渲染口,不在各自的 job 里另写一份**。
    """
    from src.core.logging import get_logger
    from src.db.pool import db_session

    _log = get_logger("db")
    out: dict[str, Any] = {"cycle_phase": None, "basis": [], "clauses": [], "decided_on": None}
    if not decision_id:
        return out
    # DEC-245 8.2(2026-09-26):同一行顺手把「谁来推、什么时候推」三列取出来(兑现行与周期段行同一取数口)
    out.update({"realize_basis": None, "realize_window_td": None, "realize_deadline": None})
    try:
        with db_session() as conn:
            row = conn.execute(
                "SELECT cycle_phase, decision_date, update_log,"
                " realize_basis, realize_window_td, realize_deadline FROM decisions"
                " WHERE decision_id = %s::uuid",
                (str(decision_id),),
            ).fetchone()
    except Exception as e:  # noqa: BLE001 · 卡面一行取不到不阻断出卡
        _log.warning(f"exec_card · 周期段取数失败 · {type(e).__name__}: {e!s:.100}")
        return out
    if not row:
        return out
    r = dict(row) if not isinstance(row, dict) else row
    out["cycle_phase"] = r.get("cycle_phase")
    out["decided_on"] = r.get("decision_date")
    out["realize_basis"] = r.get("realize_basis")
    out["realize_window_td"] = r.get("realize_window_td")
    out["realize_deadline"] = r.get("realize_deadline")
    for entry in r.get("update_log") or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("audit") == "dec218_cycle_phase_basis":
            out["basis"] = list(entry.get("basis") or [])
        elif entry.get("audit") == "dec218_falsification_clauses":
            out["clauses"] = list(entry.get("clauses") or [])
    return out


#: `realize_basis` 四选一 → 人话(DEC-119 门槛① 原文 · `record_decision` 闸门 15 同一份名单)
REALIZE_BASIS_CN: dict[str, str] = {
    "earnings_window": "业绩/预告窗",
    "chain_leadlag": "产业链传导",
    "capital_accumulation": "主力建仓完成",
    "theme_ignition": "题材点火",
}
REALIZE_UNSET_LINE = (
    "兑现依据 未声明 ⇒ close(母决策无兑现窗:本腿只由 `expiry` 到期与止损口径收口 · "
    "买入类母决策必带兑现两问 · 闸门 15)"
)


def render_realize_line(realize_basis: object, realize_window_td: object, deadline: object) -> str:
    """执行卡「谁来推、什么时候推」一行(DEC-245 8.2 · 纯函数)· 缺则印「未声明 ⇒ close」(不猜).

    哲学 7「每一笔必须回答谁来推、什么时候推」在 `record_decision` 是闸门 15;卡面此前只印 `expiry`,
    读卡的人看不到这条腿是按哪条兑现依据挂的、T 还剩几天 —— 到期日与兑现依据是**两件事**
    (到期 ⇒ 必办终态:离场 / 以新判断续期 · DEC-214 C-4 · 四类同)。
    """
    basis = str(realize_basis or "").strip()
    td = None
    try:
        td = int(cast(Any, realize_window_td)) if realize_window_td is not None else None
    except (TypeError, ValueError):
        td = None
    if not basis and td is None:
        return REALIZE_UNSET_LINE
    cn = REALIZE_BASIS_CN.get(basis, basis or "未声明")
    parts = [f"兑现依据 {cn}"]
    parts.append(f"T≤{td} 个交易日" if td is not None else "T 未声明")
    if deadline is not None:
        dl = deadline.isoformat() if hasattr(deadline, "isoformat") else str(deadline)[:10]
        parts.append(f"到期 {dl}")
    # 到期未兑现:四类一律必办终态(DEC-214 C-4 · 单一真相 `realization.DEADLINE_ACTION` / `DEADLINE_TERMINAL_CN`)
    from src.analytics.realization import DEADLINE_TERMINAL_CN

    parts.append("到期未兑现 ⇒ " + DEADLINE_TERMINAL_CN)
    return " · ".join(parts)


# rule:stop.two_kinds
def render_stop_basis_label(mechanical_checks: object, *, sell_down: bool = False) -> str:
    """止损那一句里的**口径**(DEC-173 批4 F3(b) · DEC-175 §6.4 · 单一渲染口 · DEC-245 8.2 起卡二 / 卡三同印).

    未声明时明写兜底口径,**不假装是作者选的**:卖出侧的腿(`sell_down=True`)兜底盘中触及(DEC-328 ①),其余兜底收盘。
    """
    from src.mcp_servers.trade_plan_tools import effective_stop_basis

    basis, declared = effective_stop_basis(
        mechanical_checks if isinstance(mechanical_checks, dict) else None, sell_down=sell_down
    )
    if not declared:
        if basis == "intraday":
            return "⚠️ 口径未声明 · 卖出腿按盘中触及(要收盘口径须明写)"
        return "⚠️ 口径未声明 · 按收盘价 · 保守侧"
    if basis == "hold_15m":
        # 派工单 C 组 C2(规则 `stop.two_kinds`):结构止损缺省口径 —— 跌破后连续 15 分钟没收回才算到价
        from src.db.trigger_ledger import STRUCT_STOP_HOLD_MIN

        return f"跌破后 {STRUCT_STOP_HOLD_MIN} 分钟没收回"
    return "日收盘跌破" if basis == "close" else "盘中触及"


def latest_phase_decision_id(decision_id: object) -> str | None:
    """卖出侧卡面的段位读这只票**最新**一次答过的段(同码 · 未冲正 · 不早于武装决策),不读建仓那天的.

    🔴 2026-10-12 实发:XXXXXX 浮盈保护腿 09:57 卖出卡印「主力周期段 early_markup @2026-10-08」(建仓决策),
    而昨夜段 A(10-12 05:13)对本仓答的是 unknown —— 卖出卡上的旧「拉升早段」会被读成「还在拉升、别卖」。
    读失败 / 没有更新的 ⇒ None(调用方退回武装决策 · 照旧印带日期的那一行)。
    """
    if not decision_id:
        return None
    from src.core.logging import get_logger
    from src.db.pool import db_session

    try:
        with db_session() as conn:
            row = conn.execute(
                "SELECT d2.decision_id::text AS did FROM decisions d1 JOIN decisions d2 "
                "ON d2.stock_code = d1.stock_code AND d2.created_at >= d1.created_at "
                "WHERE d1.decision_id = %s::uuid AND d2.cycle_phase IS NOT NULL AND d2.voided_at IS NULL "
                "ORDER BY d2.created_at DESC LIMIT 1",
                (str(decision_id),),
            ).fetchone()
    except Exception as e:  # noqa: BLE001 · 卡面一行取不到不阻断出卡
        get_logger("db").warning(f"exec_card · 最新段位取数失败 · {type(e).__name__}: {e!s:.100}")
        return None
    if not row:
        return None
    return str(row["did"] if isinstance(row, dict) else row[0])


def cycle_lines_for_decision(decision_id: object, *, buy_side: bool | None = None) -> list[str]:
    """卡面「主力周期段」行 + 「证伪条款」行(后者无子句不占行)+ **「兑现依据 + T」行**(DEC-245 8.2)· **三类卡共用**。

    消费方:执行卡 / 复核卡(`trigger_scan_job`)· **竞价扳机卡二** · **尾盘扳机卡三**。
    `buy_side=False`(卖出腿)段位读本票最新一次答的段(`latest_phase_decision_id` · 10-12 起);不印兑现行 —— 兑现两问是买入类母决策的字段,卖腿的母决策没有这两列,
    印「未声明」反而误导;`None`(不知道侧)照印。
    """
    if buy_side is False:
        decision_id = latest_phase_decision_id(decision_id) or decision_id
    ctx = decision_cycle_context(decision_id)
    lines = [
        render_cycle_phase_line(ctx["cycle_phase"], ctx["basis"], decided_on=ctx["decided_on"])
    ]
    if (fl := render_falsification_line(ctx["clauses"])) is not None:
        lines.append(fl)
    if buy_side is not False:
        lines.append(
            render_realize_line(
                ctx.get("realize_basis"), ctx.get("realize_window_td"), ctx.get("realize_deadline")
            )
        )
    return lines


__all__ = [
    "FILL_PRIORITY_TAG_PREFIX",
    "HOLDING_STOP_TAG",
    "OVERNIGHT_STOP_TAG",
    "REALIZE_BASIS_CN",
    "REALIZE_UNSET_LINE",
    "cycle_lines_for_decision",
    "decision_cycle_context",
    "latest_phase_decision_id",
    "render_cycle_phase_line",
    "render_falsification_line",
    "render_realize_line",
    "render_stop_basis_label",
    "parse_court_priority",
    "read_court_priorities",
    "realize_price_pair",
    "render_overnight_gap_stop",
    "sell_stop_tag",
    "SLIP_BUY",
    "SLIP_SELL",
    "WINDOW_CN",
    "fill_priority_order",
    "order_limit_price",
    "render_board_distance_line",
    "cash_gap",
    "render_cash_shortfall_line",
    "render_gap_open_above_line",
    "render_order_limit_line",
    "render_protective_gap_line",
    "render_ref_line",
    "render_window_line",
]

# ⚠️ design_C §4.1(20 笔真实成交后校准)· `close_trigger._SLIP` 从这里 import,勿另立一份
SLIP_BUY = 1.002  # 买入:最多愿意多付 0.2%
SLIP_SELL = 0.998  # 卖出:最少愿意少收 0.2%

# ⚠️ A 股最小价位 0.01 元(主板/创业板/科创板/北交所一致)· 限价必须落在报价档上
_TICK_DIGITS = 2

# 时点枚举 → 人话(卡面禁止直印英文枚举 · `session` 这种字样没法照着操作)
WINDOW_CN: dict[str, str] = {
    "session": "今日盘中随时(至 14:57 收盘集合竞价前)",
    "today": "今日收盘前",
    "t+1_auction": "次日 09:25 集合竞价",
    "t+1_tail": "次日 14:48 尾盘窗",
    # 🪦 W7b / DEC-338:回踩买腿每日重定价那个时点(DEC-257 ② / DEC-262 C5 ③)只服务夜里买入腿 ⇒ 中文名删
    #    (旧腿已不再到价 · 万一读到原样印英文码)
}
_WINDOW_CN_UNSET = "未声明 · 按今日盘中处理(保守侧)"


def order_limit_price(trigger_price: float | None, *, is_sell: bool) -> float | None:
    """计划价 + 滑点 → 可直接填进下单框的**挂单限价**· None 输入返 None(不臆造)."""
    if trigger_price is None:
        return None
    try:
        p = float(trigger_price)
    except (TypeError, ValueError):
        return None
    if p <= 0:
        return None
    return round(p * (SLIP_SELL if is_sell else SLIP_BUY), _TICK_DIGITS)


def render_order_limit_line(
    trigger_price: float | None, last_price: float | None, *, is_sell: bool
) -> str:
    """挂单限价行 · 现价已越过限价时如实告警(不替用户决定追不追)."""
    lim = order_limit_price(trigger_price, is_sell=is_sell)
    plan_px = _num(trigger_price)
    if lim is None or plan_px is None:
        return "限价:触发价未写 ⇒ 无法推导(见依据)"
    side_op = "≥" if is_sell else "≤"
    slip_txt = f"计划价 {plan_px:g} {'−' if is_sell else '+'}0.2% 滑点"
    line = f"限价 {side_op}{lim}({slip_txt})"
    lp = _num(last_price)
    if lp is None:
        return line
    # 买入:现价高于限价 = 按此限价挂不上;卖出:现价低于限价 = 同理
    if (lp > lim) if not is_sell else (lp < lim):
        gap = abs(lp / lim - 1) * 100
        line += (
            f" · ⚠️ 现价 {lp:g} 已越限价 {gap:.1f}% —— 按此限价可能不成交;"
            "武装时写的是计划价,追不追由执行官当场裁(到价先交执行官 · DEC-332)"
        )
    return line


def render_board_distance_line(
    last_price: float | None, limit_up: float | None, limit_down: float | None
) -> str | None:
    """距板行(`design_C §2.4 规则②` 四要素之一)· 数据不全返 None 让调用方省略该行.

    为什么算「离钱最近」的一行:贴板时你的限价单**根本挂不上**,
    卡上不写这件事,人照着挂了才发现成交不了 —— 那正是「判断对了但拿不到」。
    """
    lp, up, dn = _num(last_price), _num(limit_up), _num(limit_down)
    if lp is None or lp <= 0:
        return None
    parts: list[str] = []
    if up is not None and up > 0:
        d = (up / lp - 1) * 100
        parts.append("**已封涨停**" if d <= 0 else f"距涨停 {d:.1f}%(涨停价 {up:g})")
    if dn is not None and dn > 0:
        d = (1 - dn / lp) * 100
        parts.append("**已封跌停**" if d <= 0 else f"距跌停 {d:.1f}%(跌停价 {dn:g})")
    return " · ".join(parts) if parts else None


def render_protective_gap_line(
    trigger_type: str | None,
    trigger_price: float | None,
    last_price: float | None,
    *,
    is_sell: bool,
) -> str | None:
    """保护腿被跳空击穿时的纪律口径行(2026-10-11用户拍板(略))· 只印信息不改腿.

    ## 它补的是什么

    限价行的「⚠️ 现价已越限价 · 按此限价可能不成交 · 追不追由你定」是按**买入跳空上穿**(别追高)写的(批 2 ·
    08-09 · `#1604`),09-03 起的兑现腿、10-09 起的 R1 浮盈保护腿 / 隔夜止损腿原样继承了这句话。对**向下触发的卖腿**
    (止损 / R1 / 隔夜止损 —— 跌破即卖的保护腿)它说反了一半:不卖 = 继续扛着保护位本来要切掉的那段风险,而 R1
    回测(`INTRADAY-REPORT-2026-10-09` §8 局限 ③)的执行假设是「跳空低开按开盘价成交」。实证:XXXXXX R1 below N,
    周五收 36.73 ⇒ 周一竞价开在 36.83 以下,卡上「限价 ≥36.83」挂不进去。

    ⇒ 只在 **卖腿 ∧ 向下触发 ∧ 现价已在限价下方** 时印一行回测口径与按现价可挂的限价;卖不卖仍由人定(哲学 1)。
    """
    if not is_sell or str(trigger_type or "") != "below":
        return None
    lim = order_limit_price(trigger_price, is_sell=True)
    lp, tp = _num(last_price), _num(trigger_price)
    if lim is None or lp is None or tp is None or lp <= 0 or lp >= lim:
        return None
    now_lim = round(lp * SLIP_SELL, _TICK_DIGITS)
    return (
        f"🛡️ **保护腿已被击穿**:现价 {lp:g} 已在保护位 {tp:g} 下方 {(1 - lp / tp) * 100:.1f}% —— "
        f"回测口径 = 按开盘价 / 现价成交(按计划价限价大概率不成交);守纪律可按现价挂 **≥{now_lim}**"
        "(现价 −0.2%)· 卖不卖由执行官当场裁(执行官没裁 ⇒ 机器照这条腿代卖 · DEC-334)"
    )


def render_gap_open_above_line(
    trigger_type: str | None,
    value: float | None,
    open_price: float | None,
    *,
    is_sell: bool = False,
) -> str | None:
    """跳空上穿标记(`gap_open_above_line`)· PLAN 1.16 / DEC-210(L1 F-10)· 只标不拦.

    ## 它标的是什么

    `above` 型进场腿的本意是「**盘中向上穿过**这条线 ⇒ 突破确认」。而当**开盘价就已经在线上方**时,
    根本没有发生「穿过」这件事:线在开盘那一刻就被跳过去了,你买到的是跳空后的价格。
    实证:`#1604` 000807 `above N`,09-01 fired_at **09:30:00**(当日首扫)、
    fired_price **27.29 = 开盘价**,卡面同时写着「限价 ≤27.25 · 现价 27.29 已越限价 0.1%」。

    ## 为什么只标不拦

    跳空上穿不必然是坏事(强势启动常常这样开),但它与「回踩到位再买」是**两笔完全不同的下注**,
    而卡面此前一个字都没说 ⇒ 人照着「突破确认」的心理预期执行了一笔追高单。
    ⇒ 先把事实印上去(哲学 1:判断留给人);要不要变成闸,归追高闸那一批设计(L11)。

    🔴 2026-10-28:`above` 型**卖出**腿(兑现 / 反抽卖)开盘就在线上方 = 开盘即到价、卖在跳空后的更高价 —— 对卖方是好事,
    此前也套用买入的「突破确认没发生 · 你买到的是跳空后的价」(10-28 XXXXXX 两张执行卡)⇒ `is_sell` 印卖出说法。
    """
    if str(trigger_type or "") != "above":
        return None
    v, op = _num(value), _num(open_price)
    if v is None or op is None or v <= 0 or op <= 0 or op <= v:
        return None
    if is_sell:
        return (
            f"跳空越线(gap_open_above_line):今开 {op:g} 已在卖出线 {v:g} 上方 "
            f"{(op / v - 1) * 100:.1f}% —— 开盘即到价,卖在跳空后的更高价(只标 · 执行官判断)"
        )
    return (
        f"⚠️ **跳空上穿**(gap_open_above_line):今开 {op:g} 已在触发线 {v:g} 上方 "
        f"{(op / v - 1) * 100:.1f}% —— 本腿的「盘中突破确认」没有真正发生,"
        f"买到的是跳空后的价(只标不拦 · 执行官判断)"
    )


def render_entry_below_stop_line(
    *, is_sell: bool, entry_price: float | None, stop_price: float | None
) -> str | None:
    """买入价不高于止损的醒目行(`pending_work #854` 同族 · 2026-10-09)· 只标不拦.

    🔴 为什么要它:603188 #2778 被 06:50 回踩重定价改到 4.86,而腿止损 / 预案证伪都是 4.88
    ⇒ 一旦成交,买入那刻就已在止损线下(当日收盘不回 4.88 = 证伪 + 止损)。卡面原本只并排印
    「现价」与「止损」两个数,不说两者的关系。写口(重定价 / 改价 / 庭落腿)已各自拦,本行是
    执行窗前最后一眼:任何路径漏进来的「入场 ≤ 止损」都在卡上说清楚,判断留给人(哲学 1)。
    """
    if is_sell:
        return None
    e, s = _num(entry_price), _num(stop_price)
    if e is None or s is None or e <= 0 or s <= 0 or e > s:
        return None
    return (
        f"🔴 **入场价 {e:g} ≤ 止损 {s:g}**:照此成交即在止损线下(收盘不回 {s:g} 即证伪 + 止损)"
        "· 只标不拦 · 执行官判断"
    )


def render_window_line(valid_window: str | None, expiry: date_type | str | None) -> str:
    """时点 + 有效期行(两者都在四要素配套里,库里本来就有,只是卡上不印)."""
    key = str(valid_window or "").strip()
    when = WINDOW_CN.get(key, _WINDOW_CN_UNSET if not key else f"{key}(未登记时点 · 按今日盘中)")
    if expiry is None:
        return f"时点 {when} · 有效期:未写"
    exp = expiry.isoformat() if isinstance(expiry, date_type) else str(expiry)[:10]
    return f"时点 {when} · 有效期至 {exp}"


def render_ref_line(decision_id: object, plan_id: object) -> str:
    """回报凭据行 —— **批2 A-2 的上游**.

    卡上原本只写「执行后走 record_execution 回报」却不给 `decision_id`,
    于是成交后 Cowork 侧 LLM 不知道该传什么,只能新开一条 user_dialogue 记账,
    `trade_plans` 永远等不到回写(生产真核 @2026-08-09:executed **历史 0**)。
    """
    parts: list[str] = []
    if decision_id:
        parts.append(f"决策 {str(decision_id)[:8]}")
    if plan_id:
        parts.append(f"预案 {str(plan_id)[:8]}")
    if not parts:
        return "裁决凭据:武装时未落 decision_id(需人工检索)"
    return "裁决凭据 " + " · ".join(parts)


#: 板块 → 指数(`sh000300` 前缀码 · 实时行情按前缀转 iFinD 代码)· DEC-176 §6.6
#: 科创板本应用科创50(sh000688)· 它在 `benchmark_quotes` 只有 56 bars 历史,
#: 但**实时报价完全可用** —— 历史短只妨碍回测,不妨碍上卡。
BOARD_INDEX: dict[str, tuple[str, str]] = {
    "主板": ("sh000300", "沪深300"),
    "创业板": ("sz399006", "创业板指"),
    "科创板": ("sh000688", "科创50"),
    "北交所": ("sz399001", "深证成指"),  # 无北证50 实时源 · 退一步用深成指(卡面标代理)
}


def board_of(code: str) -> str:
    """股票代码 → 板块(纯函数)· PLAN 1.14:分类走 `core.board_rules` 单一真相。

    ⚠️ 原实现按前缀 `("8","4")` 认北交所 ⇒ **漏 920 号段**(现役北交所票全在那儿),
    920xxx 会落到兜底的「主板」—— 卡面会告诉用户一只 30cm 的票是 10cm 主板。
    认不出板仍兜底「主板」(卡面文案不能空),与 `board_rules.board_of` 返 None 的
    语义差别刻意留在这一层:**展示层要有话说,判据层不许猜**。
    """
    from src.core.board_rules import board_of as _board_of

    return _board_of(code) or "主板"


def render_market_context_line(
    code: str,
    stock_chg_pct: float | None,
    index_chg: dict[str, float | None] | None,
) -> str | None:
    """大盘 + 本板块 + 相对强弱行(DEC-176 §6.6 · 2026-08-11用户拍板(略)).

    ## 为什么这一行是信息不是闸

    实测(DEC-176 §6.5):大盘全天 <−2.5% 的日子正T 胜率塌到 16~20%(−144~−228bp),
    >+2.5% 的日子 87~98%(+748~+778bp) ⇒ **大盘状态压倒性地决定做T 结果**。
    但**开盘时看不出来**(过半大跌日开盘跳空在 ±0.4% 内),所有开盘代理闸在留出集翻转
    ⇒ **不能做机械闸**。

    然而扳机是**盘中**触发的 —— 碰线那一刻大盘已经走了多少是**已知事实**。
    把它印在卡上零成本、无法过拟合,而且正是「人在环中」需要的东西:
    机器负责把两个数摆上来,判断留给人(哲学 1)。

    ⚠️ 刻意**不写**「建议放弃 / 建议执行」这类结论 —— 那会变成没有证据的软闸。
    相对强弱也只报数不下判语(Z5 的因果在 07:00 层解释过,卡面不重复论证)。
    """
    idx = index_chg or {}
    board = board_of(code)
    mkt = _num(idx.get("000300"))
    bd_code, bd_name = BOARD_INDEX.get(board, BOARD_INDEX["主板"])
    bd = _num(idx.get(bd_code[2:]))
    parts: list[str] = []
    parts.append(f"大盘 沪深300 {mkt:+.2f}%" if mkt is not None else "大盘 沪深300 —")
    proxy = "(代理)" if board == "北交所" else ""
    if board == "主板":
        pass  # 主板的板块指数就是沪深300,不重复印
    elif bd is not None:
        parts.append(f"本板块 {bd_name}{proxy} {bd:+.2f}%")
    else:
        parts.append(f"本板块 {bd_name}{proxy} —")
    s = _num(stock_chg_pct)
    ref = bd if board != "主板" else mkt
    if s is not None and ref is not None:
        rel = s - ref
        # ⚠️ 卡面只用 GBK 可编码字符:`→` 在 GBK(0xA1AE)· `⇒`(U+21D2)**不在**。
        #   本项目有过「emoji 撞 GBK 让 job 永远没成功过」的先例(2026-08-11 巡检修的两个 job 之一),
        #   卡文虽走 UTF-8 HTTP,但同串可能进日志/控制台 ⇒ 一律走安全集。
        parts.append(f"本票 {s:+.2f}% → 相对{'强' if rel >= 0 else '弱'} {rel:+.2f}pp")
    elif s is not None:
        parts.append(f"本票 {s:+.2f}%")
    return "盘面 " + " · ".join(parts)


def _num(v: object) -> float | None:
    try:
        return float(v) if v is not None else None  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


# ══ DEC-218 D0(2026-09-04 · 步 10)· 卡面「主力周期段」段 + 证伪条款段(纯函数)═══════════
#
# 「每张下注单与每个持仓行印『主力周期段:X · 依据 2 条』」(D0 卡面)。执行卡 / 复核卡从武装时的
# `source_decision_id` 取 `decisions.cycle_phase` 与 `update_log(dec218_cycle_phase_basis)`;
# 作战台就绪包持仓行取该仓最近一笔带段的决策。**没答就印「未判」**,不猜 —— 段是判断不是派生量。
_CYCLE_PHASE_CN: dict[str, str] = {
    "accumulate": "吸筹",
    "early_markup": "拉升早段",
    "distribute": "派发",
    "unknown": "判不出",
}


def render_cycle_phase_line(
    cycle_phase: str | None,
    basis: Sequence[object] | None = None,
    *,
    decided_on: object = None,
    max_basis: int = 2,
) -> str:
    """「主力周期段:X(中文)· 依据 n 条:… · @日期」· 未答 ⇒ 「未判」(不猜 · D0 三处必答归庭)."""
    if not cycle_phase:
        return "主力周期段:**未判**(武装时未答 · D0 三处必答归庭 · 段是判断不是派生量)"
    cn = _CYCLE_PHASE_CN.get(str(cycle_phase), "")
    head = f"主力周期段:**{cycle_phase}**" + (f"({cn})" if cn else "")
    items = [str(b).strip() for b in (basis or []) if str(b).strip()]
    if items:
        shown = " ; ".join(x[:60] for x in items[:max_basis])
        more = f" …共{len(items)}条" if len(items) > max_basis else ""
        head += f" · 依据 {len(items)} 条:{shown}{more}"
    else:
        head += " · 依据缺(未传 cycle_phase_basis)"
    if decided_on:
        head += f" · @{str(decided_on)[:10]}"
    if str(cycle_phase) == "distribute":
        head += " · 🔴 派发段:禁新买 · 持仓必出终态(兑现腿上移 / 减仓议案)"
    return head


def render_falsification_line(clauses: Sequence[object] | None, *, max_show: int = 2) -> str | None:
    """「证伪条款 n 条:①… ②…(due Nd)」· 无子句 ⇒ None(不占行 · 「没写」不等于「没有」由 spec 管)."""
    items = [c for c in (clauses or []) if isinstance(c, dict) and str(c.get("text") or "").strip()]
    if not items:
        return None
    parts = []
    for c in items[:max_show]:
        no = c.get("clause_no")
        due = c.get("due_days")
        txt = str(c.get("text") or "").strip()[:60]
        parts.append(
            f"{'#' + str(no) if no is not None else ''}{txt}" + (f"(due {due}d)" if due else "")
        )
    more = f" …共{len(items)}条" if len(items) > max_show else ""
    return (
        f"证伪条款 {len(items)} 条:"
        + " ; ".join(parts)
        + more
        + "(成交后 seed 持仓论点 kill · DEC-218 §4.1)"
    )



#: 庭给成交优先级的**写槽**:`trade_plans.applied_rules` 数组里一条 `fill_priority:<n>` 标签
#: (与 `EXIT_STRUCTURE_TAG` 同一个载体 · n 越小越先 · 同码多单取最小)。
#: ⚠️ 阶段 3 spec 写「庭在下注单上给序号」时,落的就是这个标签;这里是它的唯一解析口。
FILL_PRIORITY_TAG_PREFIX = "fill_priority:"
_FILL_PRIORITY_RE = re.compile(r"^fill_priority:(\d+)$")

#: tier → 序(main 先;watch 次;无方向 / 未定 tier 最后)· 单一真相
_TIER_RANK: dict[str, int] = {"main": 0, "watch": 1}

#: 兑现日期近者优先 · 庭优先级取自 `trade_plans.applied_rules` 的 `fill_priority:<n>` 标签
_SQL_COURT_PRIORITY = """
SELECT p.code,
       min((regexp_match(t, '^fill_priority:(\\d+)$'))[1]::int) AS court_priority
FROM trade_plans p,
     jsonb_array_elements_text(COALESCE(p.applied_rules, '[]'::jsonb)) AS t
WHERE p.code = ANY(%(codes)s) AND p.side IN ('buy', 'add')
  AND p.status IN ({live})
  AND t LIKE 'fill_priority:%%'
GROUP BY p.code
"""


def parse_court_priority(tags: Sequence[object] | None) -> int | None:
    """从一张预案的 `applied_rules` 标签里读庭给的序号(纯函数)· 没给返 None,不猜。"""
    best: int | None = None
    for t in tags or ():
        m = _FILL_PRIORITY_RE.match(str(t))
        if m:
            v = int(m.group(1))
            best = v if best is None or v < best else best
    return best


def read_court_priorities(conn: Any, codes: Sequence[str]) -> dict[str, int]:
    """批量读庭给的成交优先级(`trade_plans.applied_rules` 的 `fill_priority:<n>` 标签)。

    只看**在途买侧预案**;同码多张取最小 n(最靠前的那张说了算)。读失败**传播**(调用方决定
    是否整段不印 —— 不在这里吞成「都没给」,那会让庭给了序号却被机器默认盖掉)。
    """
    if not codes:
        return {}
    from src.db.pending_rulings import _PLAN_LIVE_SQL_IN  # 在途 = 非终态(单一真相)

    out: dict[str, int] = {}
    rows = conn.execute(
        _SQL_COURT_PRIORITY.format(live=_PLAN_LIVE_SQL_IN), {"codes": list(codes)}
    ).fetchall()
    for r in rows:
        code = str(r["code"] if isinstance(r, dict) else r[0])
        v = r["court_priority"] if isinstance(r, dict) else r[1]
        if v is not None:
            out[code] = int(v)
    return out


def fill_priority_order(legs: Sequence[Mapping[str, object]], *, salt: str = "") -> list[str]:
    """在途可成交买腿的**默认成交顺序**(纯函数)· 返回 key 列表,下标 +1 = 优先级 #k。

    判据(DEC-218 追加拍板 ⑥ · 取代 DEC-215 拍板 D-1 的(略)):
    1. **庭给的优先级**(`court_priority` · 小者先 · 没给的排在给了的后面)
    2. **方向 tier**(`tier` · `main` 明日主攻先 · `watch` 次 · 不在方向内 / 未定最后)
    3. **兑现日期近者优先**(`deadline` · 钱先给快要到期的那张 · 无日期排在有日期后面)
    4. **日期盐**(`md5(key + salt)` · 同日稳定、跨日轮转 —— 必须有终局 tie-break,
       否则同一批单每次算出来的顺序不同,而卡上印的 #k 会在两次 fire 之间自己变化)

    🔴 **RR 不在任何一级**(D7):它不是闸也不是排序键。每个 leg 需要:`key`(唯一)·
    `court_priority`(可空 int)· `tier`(可空 · main/watch)· `deadline`(可空 · date 或 ISO)。
    缺任何一键都**不出局**,只是落到后面(哲学 7 数据缺位分级:如实排后,不是删掉)。
    """

    def _cp(lg: Mapping[str, object]) -> tuple[int, int]:
        v = lg.get("court_priority")
        try:
            iv = int(v) if isinstance(v, (int, str)) else None
        except ValueError:
            iv = None
        return (1, 0) if iv is None else (0, iv)

    def _tier(lg: Mapping[str, object]) -> int:
        return _TIER_RANK.get(str(lg.get("tier") or ""), len(_TIER_RANK))

    def _dl(lg: Mapping[str, object]) -> str:
        d = lg.get("deadline")
        if d is None:
            return "9999-12-31"  # 无兑现日期 ⇒ 排在有日期的后面(不是排最前)
        return d.isoformat() if isinstance(d, date_type) else str(d)[:10]

    def _salt(lg: Mapping[str, object]) -> str:
        return hashlib.md5((str(lg.get("key")) + salt).encode("utf-8")).hexdigest()  # noqa: S324

    ordered = sorted(legs, key=lambda lg: (_cp(lg), _tier(lg), _dl(lg), _salt(lg)))
    return [str(lg.get("key")) for lg in ordered]


def render_cash_shortfall_line(
    *,
    cash_now: float | None,
    committed_notional: float,
    this_notional: float | None,
    priority: int | None = None,
    n_total: int | None = None,
) -> str | None:
    """现金可行性**事实核对**行(纯函数)· 够则返 None,不够返一行提示。

    `cash_now` = 账户当前可用现金(⚠️ **已扣掉今日已回报成交** —— `record_cash_for_execution_raw`
    在记 `cash_ledger` 的同一事务里 `UPDATE accounts SET cash = cash + delta`)。
    `committed_notional` = **今日已 fire 但尚未回报入账**的买腿名义额合计
    —— 刻意只算「未入账」那部分:已入账的早就从 `cash_now` 里扣过了,再加一次就是重复计数。
    🔑 这正是要治的场景:两张卡同日 fire、都还没回报 ⇒ `accounts.cash` 对两张卡都显示满额,
    第二张会说「买得起」,而第一张已经把钱许出去了。

    ⚠️ **不拦、不改量、不指定卖哪只**(红线 8 · 拍板 D-1(略))。
    """
    gap = cash_gap(
        cash_now=cash_now, committed_notional=committed_notional, this_notional=this_notional
    )
    if gap is None or cash_now is None:
        return None  # 够,或算不出就不说话(不编一个数,也不假装核过了)
    _pri = ""
    if priority is not None:
        _pri = f" · 本单优先级 **#{priority}**" + (f"/{n_total} 张在途" if n_total else "")
    _committed = (
        f"(今日已 fire 未回报 {committed_notional:,.0f} + 本单 {this_notional:,.0f})"
        if committed_notional > 0
        else ""
    )
    return (
        f"⚠️ **现金不足 {gap:,.0f} 元**{_committed} · 可用现金 {cash_now:,.0f}{_pri} · "
        "若要成交需先卖/减一笔腾出现金 —— **卖哪只、卖不卖由执行官判断**"
        "(本行只是事实核对:无融资 ⇒ 现金是物理天花板;**本单未被拦下,照样可以执行**)"
    )


def render_held_vs_target_line(
    *,
    held_shares: float | None,
    price: float | None,
    equity: float | None,
    leg_pct: float | None,
    target_pct: float | None,
    code: str | None = None,
) -> str | None:
    """买入执行卡的「已持 vs 预案目标」事实行(纯函数)· 没持仓 / 算不出 ⇒ None。

    🔴 2026-10-09 实证(XXXXXX):用户竞价按庭单方向先买了 N 股(约 N),没走腿价 ⇒
    单翻 partial、回踩腿 #2797(回踩腿已随 DEC-338 退役 · 占 100% = 14.9%)仍 armed。腿若响,仓位行按腿的
    `suggested_position_pct` 折股数 = 再买满 14.9%,**合计约 22.8%,超出庭定目标** ——
    仓位行只认腿,不认账上已经有的仓。⇒ 已持时把三个数并排印出(已持 / 目标 / 还差)。

    口径:`leg_pct` / `target_pct` = 账户权益占比 0-1 小数(与仓位行同口径);已持按**现价**市值折。
    ⚠️ 只印不拦、不改仓位行(建议侧不打折 · DEC-181:腿量是庭的估计,差多少由人看着办)。
    """
    if not held_shares or held_shares <= 0 or not price or price <= 0 or not equity or equity <= 0:
        return None
    held_pct = float(held_shares) * float(price) / float(equity)
    parts = [f"📌 已持 {float(held_shares):,.0f} 股(按现价占权益 {held_pct * 100:.1f}%)"]
    if target_pct is not None and target_pct > 0:
        gap = float(target_pct) - held_pct
        if gap <= 0.001:
            parts.append(f"已达预案目标 {float(target_pct) * 100:.1f}%")
        else:
            raw_sh = int(gap * float(equity) / float(price))
            if code:
                # #1155:按板块的合法申报单位取整(科创板 ≥200 股、1 股递增 · 主板 / 创业板 100 股整数倍)
                from src.core.quick_check import round_buy_lot

                gap_sh = round_buy_lot(str(code), raw_sh)
            else:
                gap_sh = raw_sh // 100 * 100  # 没给码(旧调用方)⇒ 按 100 股整手(原口径)
            parts.append(
                f"预案目标 {float(target_pct) * 100:.1f}% ⇒ 还差 {gap * 100:.1f}%(≈{gap_sh:,} 股)"
            )
        if leg_pct is not None and held_pct + float(leg_pct) > float(target_pct) + 0.005:
            parts.append(
                f"⚠️ 本腿按 {float(leg_pct) * 100:.1f}% 成交将合计约 "
                f"{(held_pct + float(leg_pct)) * 100:.1f}%,超目标"
            )
    parts.append("只印不拦 · 股数由以损定仓机器算(哲学 3)")
    return " · ".join(parts)


def render_rr_at_fire_line(
    *,
    entry: float | None,
    stop: float | None,
    target: float | None,
    rr_at_ruling: float | None,
) -> str | None:
    """买腿开火价下的 RR 与保本胜率(纯函数 · 只印不拦 · DEC-218 D7「RR 照印卡面,概率判断权给人」).

    🔴 2026-10-09 实证:002733 #2796 庭裁时 RR N(入场按收盘 N · 目标 N · 止损 N),
    突破腿竞价以 20.66 响 ⇒ 按开火价 RR = (20.78−20.66)/(20.66−17.45) ≈ 0.04,保本胜率 96% ——
    卡上一个字没有,作战台现场手算。RR = (目标−入场)/(入场−止损),保本胜率 = 1/(1+RR)。
    算不出(缺目标 / 缺止损 / 入场 ≤ 止损)⇒ None;入场已到或越过目标 ⇒ 明说「已到目标」。
    """
    if entry is None or stop is None or target is None or entry <= 0:
        return None
    risk = entry - stop
    if risk <= 0:
        return None  # 入场 ≤ 止损另有醒目行(`render_entry_below_stop_line`)
    ruling = f"(庭裁时 {rr_at_ruling:.2f})" if rr_at_ruling is not None else ""
    if target <= entry:
        return (
            f"⚠️ 按现价 {entry:g} 已到 / 越过兑现目标 {target:g}{ruling} —— 这一注在开火价下没有剩余空间"
            "(只印不拦 · 执行官判断)"
        )
    rr = (target - entry) / risk
    be = 1 / (1 + rr)
    warn = "⚠️ " if rr < 0.5 else ""
    return (
        f"{warn}RR 按现价 {rr:.2f}{ruling} · 保本胜率 {be * 100:.0f}% · 目标 {target:g} / 止损 {stop:g}"
        "(只印不拦 · 概率判断归执行官 · DEC-218 D7)"
    )




def realize_price_pair(mechanical_checks: object, trigger_value: object) -> str | None:
    """兑现腿 → 「目标 44.00 · 到 43.78 即卖」· 非兑现腿 / 缺任一数 ⇒ None(调用方省略)."""
    mc: object = mechanical_checks
    if isinstance(mc, str):
        import json

        try:
            mc = json.loads(mc)
        except ValueError:
            return None
    if not isinstance(mc, Mapping):
        return None
    es = mc.get("exit_structure")
    if not isinstance(es, Mapping) or str(es.get("role") or "") != "realize":
        return None
    tgt, val = _num(es.get("realize_target")), _num(trigger_value)
    if tgt is None or val is None:
        return None
    return f"目标 {tgt:.2f} · 到 {val:.2f} 即卖"



HOLDING_STOP_TAG = "🛡️ 持仓止损"
OVERNIGHT_STOP_TAG = "🌙 隔夜止损"
_HOLDING_STOP_LEG_NAMES = frozenset({"conditional_exit", "intraday_stop"})


def sell_stop_tag(leg: Mapping[str, Any]) -> str | None:
    """卖出侧向下止损腿的卡面前缀(「🛡️ 持仓止损」/「🌙 隔夜止损」)· 其余腿 ⇒ None.

    `leg` 可以是台账行(`trigger_type` / `arm_side`)也可以是镜像触发器(`type` / `action_on_fire`)。
    """
    side = str(leg.get("arm_side") or "")
    if not side:
        from src.db.trigger_ledger import arm_side_of

        side = arm_side_of(leg.get("action_on_fire"))
    direction = str(leg.get("trigger_type") or leg.get("type") or "").lower()
    if side != "sell" or direction != "below":
        return None
    name = str(leg.get("leg") or "")
    if name == "overnight_stop":
        return OVERNIGHT_STOP_TAG
    mc = leg.get("mechanical_checks")
    es = mc.get("exit_structure") if isinstance(mc, Mapping) else None
    role = str(es.get("role") or "") if isinstance(es, Mapping) else ""
    if role == "stop" or name in _HOLDING_STOP_LEG_NAMES:
        return HOLDING_STOP_TAG
    return None


def render_overnight_gap_stop(gap_stop_pct: object, holding_stop: object = None) -> str:
    """尾盘买单卡三行里的隔夜风险段 · 「🌙 隔夜止损 -6%(…)」并排「🛡️ 持仓止损 27.60(…)」.

    `gap_stop_pct` 按「低开幅度」印 −|值|(pm 槽写入的符号不统一:实测 −6 / 5.8 都有;语义唯一 · DEC-278 ⑦
    读法单一真相 `overnight_guard.gap_stop_down_pct`)。成交当晚 19:05 挂成次日 09:26 竞价 `overnight_stop` 腿(DEC-278 ⑦)。
    """
    from src.fetch.overnight_guard import gap_stop_down_pct

    g = gap_stop_down_pct(gap_stop_pct)
    gap = "—" if g is None else f"{g:g}"
    head = f"{OVERNIGHT_STOP_TAG} {gap}%(尾盘买单的次日竞价低开线 · 成交当晚挂次日 09:26 竞价腿)"
    hs = _num(holding_stop)
    if hs is None:
        return head
    return f"{head} · {HOLDING_STOP_TAG} {hs:.2f}(本单止损价 · 成交后挂成持仓止损腿)"
