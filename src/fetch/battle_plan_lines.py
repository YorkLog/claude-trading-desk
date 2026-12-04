"""作战计划 / 环境档的印面(DEC-283 · 0-LLM)· 就绪包(09:15 / 09:55 / 13:55)与证据包环境档锚页共用.

只印事实与剧本原文,不给建议;读数缺 ⇒ 如实印「缺」(不猜)。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from src.analytics import env_gear as eg
from src.core.logging import get_logger

logger = get_logger("fetch")
_BJ = timezone(timedelta(hours=8))


def _pct(v: Any) -> str:
    """比例 → 百分数:整数不带小数(0.7 → 70%),非整数最多两位(0.125 → 12.5% · 0.0625 → 6.25%)——
    12.5% · 6.25% 这类比例不被四舍五入成 12% / 6%(卡面数要能对回剧本原值)."""
    try:
        x = float(v) * 100
    except (TypeError, ValueError):
        return "—"
    if x != x:
        return "—"
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return f"{'0' if s == '-0' else s}%"


def _hhmm(v: Any) -> str:
    """时刻读数 → HH:MM(datetime / ISO 串都收 · 读不出原样)."""
    if isinstance(v, datetime):
        return v.astimezone(_BJ).strftime("%H:%M")
    t = str(v or "")
    return t[11:16] if len(t) >= 16 and t[10] in "T " else (t or "—")


# rule:env.ice_repair_fast_lane
def _fast_lane_note(env: dict[str, Any]) -> str:
    """机器锚被冰点修复快通道抬过 ⇒ 一句说明(DEC-330 B2 · 说明在 `readings`)· 没抬 ⇒ ''.

    2026-11-12 起说明句自带「均值剔除冰点日重算 = X(原 5 日均 = Y)」⇒ 不再前缀慢档;此前写的旧行没有「原 5 日均」照旧前缀。
    """
    from src.db.env_gear_store import READ_FAST_LANE, READ_SLOW_GEAR

    rd = env.get("readings") or {}
    note = rd.get(READ_FAST_LANE)
    if not note:
        return ""
    if "原 5 日均" in str(note):
        return f" · 🧊→🌤 **冰点修复快通道**:{note}"
    return f" · 🧊→🌤 **冰点修复快通道**:慢档 {eg.gear_label(rd.get(READ_SLOW_GEAR))} → {note}"


# rule:env.signals_5_6
# rule:env.ice_repair_fast_lane
def env_gear_lines(conn: Any, plan_date: date) -> list[str]:
    """环境档三层:机器锚(收盘口径环境档信号 · 近 5 日均)· 夜里定档 · 盘中有效档 + 市场亏钱闸(开盘锁 / 盘中锁)/ 停手线."""
    from src.db.battle_plan import read_plan
    from src.db.desk_floors import equity_baselines, pnl_vs, week_stop_active
    from src.db.env_gear_store import intraday_state, latest_daily, quick_gate_status_text

    out = ["## 🎚 环境档(DEC-283 · 风险上限,不是预测)"]
    env = latest_daily(conn, for_trade_date=plan_date)
    if env:
        loss = [s.label for s in eg.LOSS_SIGNALS if (env.get("loss_hits") or {}).get(s.key) is True]
        win = [s.label for s in eg.WIN_SIGNALS if (env.get("win_hits") or {}).get(s.key) is True]
        out.append(
            f"- 机器锚(数据日 {env.get('as_of_date')}):**{eg.gear_label(env.get('machine_gear'))}**"
            f"(上限 {_pct(env.get('machine_cap_pct'))})· 亏钱 5 日均 {env.get('loss5')} · 赚钱 5 日均 {env.get('win5')} · "
            f"当日亏钱 {env.get('loss_n')}/{len(eg.LOSS_SIGNALS)}({' · '.join(loss) or '无'})· 赚钱 {env.get('win_n')}/{len(eg.WIN_SIGNALS)}({' · '.join(win) or '无'})"
            + _fast_lane_note(env)
            + (
                " · 🧊 **收盘亏钱信号 ≥3 ⇒ 今日开盘锁**(市场亏钱闸 · 竞价不放行 · 09:35 起相邻两拍亏钱信号 0 个机器自动放 · 最早 09:40 ·"
                " 放行当天空仓 → 防守不受 10:00 / 当天第一次限制 · DEC-330 B2)"
                if env.get("quick_gate_close")
                else ""
            )
        )
    else:
        out.append(
            f"- 机器锚:**缺**(env_gear_daily 无服务 {plan_date} 的行 · 快核按未知态拒新开仓)"
        )
    plan = read_plan(conn, plan_date)
    if plan:
        out.append(
            f"- 夜里定档:**{eg.gear_label(plan.get('gear'))}** · 盘中有效档:**{eg.gear_label(plan.get('gear_effective'))}**"
            f"(总仓位上限 {_pct(eg.gear_cap(plan.get('gear_effective')))})"
            + (
                f" · 调档理由:{' / '.join(str(x) for x in plan.get('gear_reasons') or [])}"
                if plan.get("gear_reasons")
                else ""
            )
        )
        if (plan.get("ice_lock") or {}).get("released"):
            from src.db.env_gear_store import OPEN_RELEASE_PATH_ZH

            _ice = plan.get("ice_lock") or {}
            _how = OPEN_RELEASE_PATH_ZH.get(str(_ice.get("path") or ""))
            out.append(f"- 🌤 开盘锁已放 @{_hhmm(_ice.get('at'))}" + (f"({_how})" if _how else ""))
    else:
        out.append(
            f"- 作战计划行:**缺**({plan_date} 无 battle_plan_daily 行)⇒ 环境档取机器锚"
            "(机器锚也缺才是无档位 ⇒ 买入拒 `data_unknown` · 卖出照常)"
        )
    st = intraday_state(conn, plan_date) or {}
    if st:
        out.append(
            f"- 市场亏钱闸盘中锁:{quick_gate_status_text(st)}"
            f" · 最新亏钱信号 {st.get('last_loss_n')}/{len(eg.LOSS_SIGNALS)} @{_hhmm(st.get('last_at'))}"
        )
    try:
        from src.db.accounts import account_equity

        b = equity_baselines(conn, "main", plan_date)
        eq = account_equity("main")
        dp = pnl_vs(b.get("prev_equity"), eq, b.get("flow_today") or 0.0)
        out.append(
            f"- 停手线:当日 {('%+.2f%%' % (dp * 100)) if dp is not None else '—(昨收权益缺)'}(−5% 停新开仓与加仓)· "
            f"本周停手 {'⛔ 已触发(有效档降一档 · 收盘碰到锁到周末 · 盘中触及按实时)' if week_stop_active(b, eq) else '未触发'}(−12%)"
        )
    except Exception as e:  # noqa: BLE001
        out.append(f"- 停手线:读取失败({type(e).__name__})")
    return out


def exposure_block(conn: Any, plan_date: date) -> list[str]:
    """敞口组(DEC-289 W4 · 持仓现权重 · 只印不拦)· 读失败印「没读成」不塌页."""
    from src.analytics.main_driver import holding_positions, render_exposure_lines

    pos = holding_positions(conn, plan_date)
    if len(pos) < 2:
        return []
    ex = render_exposure_lines(conn, plan_date, pos)
    if not ex:
        return []
    return [
        "### 敞口组(持仓按现权重 · 主驱动相同 ∨ 20 日超额收益 ρ ≥0.5(各减全 A 等权)· 只印不拦)",
        *[f"- {x}" for x in ex],
    ]


#: 作战计划段的读法一句(DEC-338 · 夜里交来的是底图,不是买单 · 三份就绪包首屏同一句)
PLAN_READ_LINE = (
    "- 读法:夜里交来的是**底图**,不是买单 —— 环境档 = 顺势账的预算表(上一段 · 只管顺势账 · `env.gear_system_new_only`)· "
    "每只持仓的明日剧本(下)· 恐慌日的宽基由执行官当天尾盘按逆向账买(`etf.beta_rebound` · 夜里不写)· "
    "线与票的夜里判断栏在对象卡(`query_object_card` 线卡 / 票卡 `when='night'`);"
    "**买不买、买哪只、何时、何价、买多少由执行官当场按盘面定,每笔写五行**(规格 §1.1)"
)


def battle_plan_lines(conn: Any, plan_date: date) -> list[str]:
    """作战计划段(DEC-338 · 夜里的底图):读法一句 + 敞口组 + 持仓明日剧本(旧恐慌腿存量那一块 DEC-342 删 · 列恒空).

    夜里不再出买单 ⇒ 旧的清单行 / 主攻线与梯队 / 在途单不续列三块随数据源一起删(`battle_plan_daily` 的
    `items` · `lines` · `demoted` 三列 DEC-338 起恒空)。没有买单不是「今晚没有买点」—— 不印那句话。
    """
    from src.db.battle_plan import read_plan

    plan = read_plan(conn, plan_date)
    if not plan:
        return [
            "## 🗺 作战计划",
            f"- **缺**({plan_date} 夜庭没有落 record_battle_plan)⇒ 环境档取机器锚 · 持仓剧本回退到最近一份带这只票的"
            "计划行(账户卡每仓印剧本日期)· 买入照常按五行",
        ]
    out = [
        f"## 🗺 作战计划({plan_date} · v{plan.get('version')} · 庭日 {plan.get('court_day')})",
        PLAN_READ_LINE,
    ]
    out += exposure_block(conn, plan_date)
    hs = plan.get("holdings_scripts") or []
    out.append("### 持仓明日剧本")
    if not hs:
        out.append(
            "- (计划行里没有持仓剧本 —— 空仓,或今晚没写;每仓剧本是哪天写的看账户卡 `account.pos_script_date:<代码>`)"
        )
    for h in hs:
        auc = h.get("auction") or {}
        out.append(
            f"- {h.get('code')} · 持有理由{'仍成立' if h.get('thesis_holds') else '**不成立**'}({h.get('basis')})· "
            f"竞价不及 {auc.get('miss')} ∣ 符合 {auc.get('meet')} · 止损 {h.get('stop')} · "
            f"卖出:{' · '.join(str(x) for x in (h.get('sell_plan') or [])) or '—(剧本未写)'} · "
            f"做T:执行官盘中定(DEC-288){' · 庭判要清 ⇒ 不做T' if h.get('thesis_holds') is False else ''}"
            f" · {h.get('gear_vs_actual')}"
        )
    return out


def readiness_block(conn: Any, plan_date: date) -> list[str]:
    try:
        return [*env_gear_lines(conn, plan_date), "", *battle_plan_lines(conn, plan_date)]
    except Exception as e:  # noqa: BLE001 · 印面失败不阻断就绪包(缺 ≠ 没有计划 · 说破)
        logger.warning(f"battle_plan_lines · 印面失败 · {type(e).__name__}: {e!s:.120}")
        return [
            f"## 🗺 作战计划 / 环境档 · 读取失败({type(e).__name__})· **这不等于今天没有计划** · 现查 query_battle_plan"
        ]


# rule:env.signals_5_6
# rule:env.ice_repair_fast_lane
def env_gear_page_lines(conn: Any, as_of: date) -> list[str]:
    """证据包「环境档锚页」(夜庭定档用 · DEC-283 R1):近 5 个数据日逐日环境档信号 + 慢档均值 + 机器锚 + AI 定档规则."""
    from src.db.env_gear_store import recomputed_recent

    # 🔴 全盘复盘 12-03 续做:庭拿近 5 日逐日信号定明天的档 = 拿它当输入 ⇒ 读每天最新重算版(B 类读口 · 补数后的数)
    rows = recomputed_recent(conn, as_of, 5)
    out = [
        "## 🎚 环境档锚页(环境档 = 顺势账的预算表 · 顺势账的买入:全部持仓 + 在途买入 + 本单 ≤ 档 · "
        "逆向账 / 事件账只受程序底线 · `env.gear_system_new_only` · 风险控制不是预测 · 与情绪五相无关)",
        "- 规则:慢档 = 近 5 日亏钱 / 赚钱信号均值(亏钱 ≥2.0 空仓 ≤10% 不开新仓 · ≥1.2 防守 30% · "
        "亏钱 ≤0.4 且赚钱 ≥2.5 进攻 100% · 其余正常 70%)· 窗口里的冰点已被修复(之后某天收盘亏钱 0 ∧ 赚钱 ≥2)且无新冰点 ⇒ "
        f"均值剔除冰点日重算一档(非冰点日 ≥{eg.ICE_REPAIR_MIN_CLEAN_DAYS} 天才重算 · 重算档最高到{eg.gear_label(eg.ICE_REPAIR_RECALC_CAP)}),"
        "机器锚 = 原 5 日均档 · 防守地板 · 剔冰点重算档三者取高"
        "(冰点修复快通道 · DEC-330 B2)· **你可在机器锚上上下调一档,必须写 ≥2 条读数理由**"
        "(`record_battle_plan.gear_reasons` · 例:单日冲击已修复 · 主线强度)· 当天收盘 ≥3 个亏钱信号 ⇒ 明日开盘锁(市场亏钱闸 · 竞价不放行 · 09:35 起相邻两拍亏钱信号 0 个机器自动放 · 最早 09:40 · `env.loss_gate`)",
        # 信号清单从 `env_gear` 信号表现算(单一真相 · 不在这里复述)
        f"- 亏钱信号 {len(eg.LOSS_SIGNALS)} 个:{' · '.join(s.label for s in eg.LOSS_SIGNALS)} ∣ "
        f"赚钱信号 {len(eg.WIN_SIGNALS)} 个:{' · '.join(s.label for s in eg.WIN_SIGNALS)}",
    ]
    if not rows:
        out.append(
            "- **机器锚缺**(env_gear_daily 无 ≤ 数据日的行 · market_panorama 20:01 未跑?)⇒ 定档写 ≥2 条读数理由"
        )
        return out
    out += [
        "",
        "| 数据日 | 机器锚 | 亏钱 | 赚钱 | 亏 5 日均 | 赚 5 日均 | 命中 |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        loss = [s.label for s in eg.LOSS_SIGNALS if (r.get("loss_hits") or {}).get(s.key) is True]
        win = [s.label for s in eg.WIN_SIGNALS if (r.get("win_hits") or {}).get(s.key) is True]
        out.append(
            f"| {r['as_of_date']} | {eg.gear_label(r.get('machine_gear'))}{'(快通道)' if _fast_lane_note(r) else ''} | {r.get('loss_n')} | {r.get('win_n')} | "
            f"{r.get('loss5')} | {r.get('win5')} | {' · '.join(loss + win) or '—'}"
            + (" · 🧊快闸" if r.get("quick_gate_close") else "")
            + " |"
        )
    head = rows[0]
    out.append(
        f"- **服务 {head.get('for_trade_date')} 的机器锚 = {eg.gear_label(head.get('machine_gear'))}**"
        f"(上限 {_pct(head.get('machine_cap_pct'))})" + _fast_lane_note(head)
    )
    return out


__all__ = ["battle_plan_lines", "env_gear_lines", "env_gear_page_lines", "readiness_block"]
