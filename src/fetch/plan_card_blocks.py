"""券商条件单参数块渲染器(v6 组T · T2-⑤ · 2026-08-27 · 纯函数零 IO)

⚠️ v6 拍板钦定(2026-08-27)· (略)——此前条件单参数
(票/方向/触发价/数量)由 LLM 手写进卡面,抄错一位就是真钱;本模块把渲染变成
从 `trigger_ledger` 行到文本的纯函数,数字零转录。

消费方:作战台就绪包 09:15 · 尾盘就绪包 13:55 · t_plan 产物 · (后续)扳机卡。

**留给 LLM 的是什么**:要不要按这张条件单出指令(执行官裁 · 指令过快核即按行情记成交 · DEC-332);
委托价保护带宽的临场调整。本模块只把腿行的数字如实排版。
"""

from __future__ import annotations

import math
from typing import Any

#: 委托限价保护带(机械建议:买入上浮 / 卖出下浮,防触发后打不进)
_PROTECT_PCT = 0.002


def render_trigger_condition(trigger_type: Any, value: Any) -> str:
    """一条腿的**触发条件**怎么念(全仓唯一写法 · 纯函数).

    🔴 **为什么必须只有一处**(2026-09-09 · `pending_work #506` 同批 ·用户看卡抓到)

    「event 型腿没有价位」这件事已经被**分别**踩过两次并**分别**修过两次:
    `pending_work #481` 修的是本文件的券商块(印成「价 ≥ 0.00」= 一条恒真买入条件单),
    `#448` 修的是 10:25 就绪包。而 `trigger_scan_job` 里的**两张卡各自手拼
    `f"{type} {value}"`**,于是同一个病第三次出现在飞书上:
    「某股(XXXXXX)· **event None** · event 类(trigger_scan 无法 auto-fire)」。
    ⇒ 修法不是再补第三处,是**把这句话的写法收成一个函数**,谁要印条件都调它。

    判据是 `trigger_type` 不是「value 有没有值」:event 腿落库的 `value`
    **可能是 NULL 也可能是 0**(migration 0090 的列注是「event 可空」= 允许空,不是保证空),
    而 `_trigger_matches` 判的是 `trigger_type` —— 卡面必须跟机械层用同一把尺。
    """
    ttype = str(trigger_type or "")
    if ttype == "event":
        return "事件型(无价格触发 · 人工/LLM 判催化)"
    # 🔴 `#625`(2026-09-17):价格腿 ∧ 没有价 **不是事件型** —— 那是一条永不 fire 的脏行
    #   (09-14 603267 #2141 就被这一句印成「事件型 · 人工盯盘」,50 分钟零响应没人看出来)。
    #   写入侧 `_arm_one` 已拒收新的;这里印出来是给存量与绕过写口的行留一双眼睛。
    if value is None:
        return "⚠️ 价格腿缺触发价 · 台账脏行(永不 fire · #625 · 补价或重挂)"
    cond = "≤" if ttype == "below" else "≥"
    try:
        return f"价 {cond} {float(value):.2f}"
    except (TypeError, ValueError):
        # 值不是数(脏行)⇒ 如实印出来,不吞成「事件型」:两者的处置完全不同
        return f"{ttype} {value!r}(⚠️ 价位不是数字 · 台账脏行)"


def render_broker_block(
    leg: dict[str, Any],
    *,
    name: str | None = None,
    shares: int | None = None,
) -> str:
    """一条 armed 腿 → 券商条件单参数行(单行 · 数字全取自腿行不改写).

    leg 需含:trigger_id / code / trigger_type('below'|'above') / value /
    tier / expiry;可选 leg(腿名)/ arm_side / suggested_position_pct / stop_price。
    """
    code = str(leg.get("code") or "?")
    ttype = str(leg.get("trigger_type") or "")
    value = leg.get("value")
    side = str(leg.get("arm_side") or ("buy" if ttype == "below" else "sell"))
    side_cn = "买入" if side == "buy" else "卖出"
    tier = str(leg.get("tier") or "advisory")
    # 🔴 **事件型腿按 `trigger_type` 认,不按 `value is None` 认**(`pending_work #481` · 2026-09-08)
    #
    # 原判据只看 `value is None`,而 event 腿的 `value` **落库常常是 `0`(不是 NULL)** ——
    # migration 0090 的列注写的是「event 可空」= **允许**空,不是**保证**空。
    # 真核 `#1609` 300750:`trigger_type='event'` · `value=0.0000` ⇒ 掉进下面的价格分支,
    # 卡面印出「触发:价 **≥ 0.00**」。读方看到的是一条**恒真的买入条件单**,
    # 而机械层 `_trigger_matches` 对 event 一律返 False(**永不 auto-fire**)——
    # 卡面说的和系统做的正好相反,两边都不报错。
    # 🔑 单一真相是 `trigger_type`(`_trigger_matches` 判的也是它),不是「价位有没有值」。
    if ttype == "event":
        return (
            f"【条件单】{code} {name or ''} · {side_cn} · 事件型腿(无价格触发)· "
            f"扳机 #{leg.get('trigger_id')} · ⚠️人工盯盘"
        )
    if value is None:  # `#625`:价格腿没有价 = 脏行,不许印成事件型
        return (
            f"【条件单】{code} {name or ''} · {side_cn} · ⚠️ 价格腿缺触发价 · 台账脏行"
            f"(永不 fire · 扳机 #{leg.get('trigger_id')} · 补价或重挂 · #625)"
        )
    v = float(value)
    cond = "≤" if ttype == "below" else "≥"
    # ⚠️ 上面两支与 `render_trigger_condition` 同源同判据(先 `ttype == "event"`,再 `value is None` 脏行);
    #    本函数还要接着算委托保护价与数量,故不能直接 return 那个函数的字符串 ——
    #    但**判据只有一份**:改 event / 脏行的认法要同时改两处,守卫已钉住(#506 批 · #625 批)。
    if side == "buy":
        protect = math.ceil(v * (1 + _PROTECT_PCT) * 100) / 100
    else:
        protect = math.floor(v * (1 - _PROTECT_PCT) * 100) / 100
    qty = (
        f"{shares} 股"
        if shares
        # ⚠️ suggested_position_pct 是**比例小数**(0.094 = 9.4% 权益 · trigger_ledger
        # 实测),渲染必须 ×100——首版按百分数直渲把 9.4% 显示成 0.1%,差两个数量级,
        # 正是本模块要防的那类真金白银错(2026-08-27 验收当场抓到)。
        else (
            f"权益×{float(leg['suggested_position_pct']) * 100:.1f}%(按当前权益换算)"
            if leg.get("suggested_position_pct") is not None
            else "数量按裁决/授权令"
        )
    )
    stop = (
        f" · 止损参考 {float(leg['stop_price']):.2f}" if leg.get("stop_price") is not None else ""
    )
    # DEC-291(2026-10-16 · 取代 DEC-228 ①):庭止损窄于 A 类下限 ⇒ 落腿时已改写成下限价 · 卡面写明原止损
    _svf = (leg.get("mechanical_checks") or {}).get("stop_vol_floor") or {}
    if stop and _svf.get("reason") == "widened_to_floor" and _svf.get("court_stop") is not None:
        stop += (
            f"(庭止损 {_svf.get('court_stop')} 只有 {_svf.get('original_distance_atr')} ATR < 下限 "
            f"{_svf.get('k')} ATR ⇒ 已放宽到下限 · 仓位按此算 · DEC-291)"
        )
    elif stop and _svf.get("advisory"):  # DEC-291 之前落的腿(仍在场的存量):当时只提示未改写
        stop += (
            f"(⚠️ 止损 {_svf.get('original_distance_atr')} ATR < 下限 {_svf.get('k')} ATR · "
            f"噪声击穿风险高 · 下限价 {_svf.get('floor_price')} · DEC-291 之前落的腿未改写 · "
            f"执行官写的止损照收不改写 · 股数按下限宽度算 · DEC-338)"
        )
    tag = "" if tier == "executable" else " · ⚠️advisory 信息卡(不是照做卡)"
    from src.mcp_servers.trade_plan_tools import effective_stop_basis, leg_checks_with_basis

    _basis, _declared = effective_stop_basis(
        leg_checks_with_basis(leg), sell_down=side == "sell"
    )  # DEC-328 ①:卖出腿未声明兜底盘中
    # 2026-10-09:与 `stop_basis_gate` 同步第二刀 —— 只有**下穿**卖腿是止损;上穿兑现 / 中继腿盘中到价即响
    _dir = str(leg.get("trigger_type") or leg.get("type") or "").lower()
    if (
        side == "sell"
        and (leg.get("stop_price") is not None or _declared)
        and _basis == "close"
        and _dir != "above"
    ):
        # DEC-328 ①:卖出腿走到这里只可能是**明写** close(未声明兜底盘中)· 没有止损价的明写 close 卖腿同样等 14:48
        check_txt = (
            "机械核对 = **收盘口径 · 14:48 尾盘扳机按收盘价核一次** · 盘中不触发"
            "(stop_basis=close · 只有当日最低破位∧"
            "跌幅近跌停的灾难闸才盘中响 · DEC-175 §6.4 · 要看它有没有被核读 last_check_result)"
        )
    elif tier == "executable":
        check_txt = (
            "机械核对 = 每分钟现价采样(09:27 另按 09:25 撮合价核一次 · 最后一次 14:59)· "
            "两次采样之间的插针不算到价"
        )
    else:
        check_txt = (
            "机械核对 = 每 5 分钟按武装后 1 分钟 K 线区间最高 / 最低核(插针也算到价 · "
            "取不到分钟线退回采样现价)· 最后一次 14:55"
        )
    from src.core.exec_card import realize_price_pair, sell_stop_tag

    _rp = realize_price_pair(leg.get("mechanical_checks"), value)
    rp_txt = f"(🎯 兑现腿 {_rp})" if _rp else ""
    # 2026-10-09 ⑥(c):持仓止损腿印「🛡️ 持仓止损」(与尾盘买单的「🌙 隔夜止损」分开 · 卡三同一判据)
    _st = sell_stop_tag(leg)
    st_txt = f"{_st} · " if _st else ""
    return (
        f"【条件单】{code} {name or ''} · {side_cn} · {st_txt}触发:价 {cond} {v:.2f}{rp_txt}"
        f"({check_txt})· "
        f"委托:限价 {protect:.2f}(±{_PROTECT_PCT:.1%} 机械保护建议)· {qty} · "
        f"有效期至 {leg.get('expiry') or '当日'} · 扳机 #{leg.get('trigger_id')}"
        f"{stop}{tag}"
    )


def render_broker_blocks(
    legs: list[dict[str, Any]],
    *,
    names: dict[str, str] | None = None,
    shares_by_trigger: dict[int, int] | None = None,
) -> list[str]:
    """批量渲染(executable 置顶 · advisory 其后)."""
    names = names or {}
    shares_by_trigger = shares_by_trigger or {}
    ordered = sorted(
        legs, key=lambda r: (0 if str(r.get("tier")) == "executable" else 1, str(r.get("code")))
    )
    return [
        render_broker_block(
            r,
            name=names.get(str(r.get("code"))),
            shares=shares_by_trigger.get(int(r["trigger_id"])) if r.get("trigger_id") else None,
        )
        for r in ordered
    ]
