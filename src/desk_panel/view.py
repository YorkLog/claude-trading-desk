"""本地作战面板 · 数据层(DEC-283 D6-1 · 第二档 S3 · 0-LLM · 只读 · 不推飞书).

## 它是什么

一块屏常开的本地网页(入口 `scripts/desk/panel.py` · Streamlit),内容 = MCP `query_battle_plan` **同一份快照**
(`src/db/battle_plan.py::battle_plan_snapshot`)+ 几处只读补充(真名 · 各块 as_of · 现价实仓 · 指令账视图的成交时刻,
取数在 `src/desk_panel/load.py`)。本模块把「快照 + 补充」翻成渲染用的行 —— **全部纯函数**,
`tests/unit/test_desk_panel.py` 打桩快照测;Streamlit 只负责摆放,不做任何判断。

## 规矩

- **只印事实与剧本原文,不给建议**(与就绪包印面 `src/fetch/battle_plan_lines.py` 同口径 · 百分数复用它的 `_pct`)。
- **读不到 / 表空 ⇒ 如实印「无 · 不等于没有计划」**,不报错、不空白、不猜一个数。
- 缺位照读数格的缺失语义写(没采到 / 不适用 / 没发生 / 判不出),不写 0、不写空白(`src/desk_panel/lines.py`)。
- 底线状态(市场亏钱闸 / 停手线)的**权威判据在快核**(`src/core/quick_check.py` + `src/db/desk_floors.py`);
  面板只把同一批读数印出来,遇到未知态就写「未知 ⇒ 快核拒 AI 买入」,从不替快核放行。
- 不出现 confidence(LLM 写进 PG 的句子印之前过 `waiting.scrub_text`)· 不按数量截断 · 红涨绿跌永远配文字 / 箭头。

## 版式(2026-11-12 展示面重做 · DEC-338 W7a 换对象:「线 → 票」改画当下最强的线与线内成员表)

一句话状态条 → 现在要看的 → 线 → 票 → 账本 → 明细(可折叠):

| 块 | 函数 | 回答 |
|---|---|---|
| 顶条七格 | `top_bar` | 环境档(夜 → 有效)· 顺势账预算 / 已用 / 还能装 · 当日盈亏对停手线 · 市场亏钱闸(只管顺势账)· 持仓只数上限 · 组合热度 · 数据新鲜度(红绿灯 · 明细 `freshness_rows`)|
| 现在要看的 | `pending_rows` · `auto_sell_rows` · `rehand_rows` · `initiative_due_rows` · `met_condition_rows` · 告警 | 到价待判(倒计时 · 腿的类别 · 没裁会怎样)· 刚发生的机器代卖 · 暂不卖几点再交 · 到点没答的主动出手时点 · 刚成立的登记条件 |
| 今天的叫醒 | `wake_rows` | B2 新三种(盘中硬催化 · 回落守住 · 观察腿到价 + 形态)· 登记条件成立 · 主动出手时点 · 恐慌格 · 持仓的事(写方还没有的事件写明「未建」)|
| 今天的打法表一栏 | `playbook_panel_rows` · `condition_rows` · `answer_rows` · `hint_rows` · `disposal_rows` · `dispute_rows` | 打法表当前版(三本账开关 · 路径预案 · 候选池 · 各版改了哪几行)· 登记的条件 · 主动出手答了什么(用哪一档)·用户提示 · 哨兵落对象(正负面改写留痕)· (略)|
| 线 → 票 | `object_groups` | 两张榜(强度 · 容量)上的对象 ∪ 持仓所在对象一对象一框(状态 机器初判 ‖ 模型裁定 · 框内核心池与成员 · 归属两栏)· 被拦的另列 · 跷跷板对一行(推导 = `lines.objects_view`)· 原因词线成员表(`line_groups` · 与作战台终稿网页 B 块同一个)放明细 |
| 持仓 | `position_rows` | 成本 · 现价 · 当日 / 累计浮盈 · 两种止损(口径 · 生效日 · 次一交易日才生效标出)· 复核点 · 在途卖单 · 持有期读数 · 次日预期表三支此刻判到哪 · 恐慌半仓 |
| 指令账 | `directive_rows` | 每条指令的成交状态与依据类 · 哪本账(写的 / 实际)· 谁在推 · 把握档 · 止损锚与倍数 · 结构止损口径 · 四个上限数与哪个在起作用 · 上午买入靠什么扛到收盘 · 次日预期表三支 |
| 明细 | `holding_rows` · `arrival_rows` · `auction_line_rows` · `auction_code_rows` · `panel_card_rows` | 持仓剧本原文 · 到价全账 · 竞价全景(市场 · 各线三个数 · 逐票)· 盘中事件 |

HTML 表格(`html_table` · 固定列宽 · 5 秒刷新不跳)在这里拼成字符串,Streamlit 只负责摆放。

⚠️ DEC-283 钦定(2026-10-11)· 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md D6-1 / §4 S3
"""

from __future__ import annotations

import html
import json
import math
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from src.analytics import env_gear as eg
from src.core.arrival_router import AI_TIMEOUT_S, VERDICT_LABELS, WATCH_MAX_MIN
from src.core.logging import get_logger
from src.core.quick_check import DAY_STOP_PCT, WEEK_STOP_PCT, effective_gear
from src.db.desk_floors import QUICK_GATE_EXPECT_HHMM, QUICK_GATE_STALE_MIN
from src.db.env_gear_store import OPEN_RELEASE_PATH_ZH
from src.desk_panel import newsys as ns
from src.desk_panel.waiting import (
    BASIS_KIND_ZH,
    DESK_ACTION_ZH,
    DESK_BUY_ACTIONS,
    FILL_ZH,
    LEG_KIND_ZH,
    STATUS_ZH,
    UNRULED_SELL_TASK,
    scrub_text,
    texts,
    when,
)
from src.fetch.battle_plan_lines import (
    _pct,  # noqa: PLC2701 · 印面百分数单一口径(12.5% 不被四舍五入成 12%)
)

BJ = timezone(timedelta(hours=8))
logger = get_logger("db")

EMPTY = "无 · 不等于没有计划"

#: 刷新节奏:交易时段 5 秒(到价待判 90 秒倒计时要看得见)· 其余 60 秒
REFRESH_SESSION_S = 5
REFRESH_IDLE_S = 60
#: 「交易时段」= 竞价开始前 5 分钟 ~ 收盘后 5 分钟(上下午两段 · 午休 60 秒)· 北京时间
_SESSION_WINDOWS: tuple[tuple[time, time], ...] = (
    (time(9, 10), time(11, 35)),
    (time(12, 55), time(15, 5)),
)

#: 预案状态 → 中文 `STATUS_ZH`(在 `src/desk_panel/waiting.py` · 与 `src/feishu/dash_kit.STATUS_ZH` 同表 · 不 import 飞书栈 ·
#: 两处一致由 `tests/unit/test_desk_panel.py::test_status_labels_match_dash_kit` 钉住)
_PATH_ZH = {"intraday": "盘中", "auction": "竞价", "close": "尾盘", "near_miss": "到过未触发"}
#: 到价腿类(买入腿 · 兑现腿 · 保护腿〔含止损〕)· 词表在 `waiting.LEG_KIND_ZH`(作战台 HTML 看板同一张)
_LEG_ZH = LEG_KIND_ZH
#: DEC-332 · 直接成交期指令的成交状态(面板指令账那一格 · 中文同 `waiting.FILL_ZH` · 前面加个记号)
_FILL_MARK = {
    "filled": "✅",
    "resting": "⏳",
    "expired_unfilled": "⌛",
    "withdrawn": "↩",
    "voided": "⊘",  # 0336 · void_execution 冲正了指令自身那笔成交(记账更正 · 不是撤单)
}
#: 记号 + 中文的整句词表(面板重做前的名字 · 主批用例 `test_dec332_desk_auto_fill` 按它核「成交已冲正」那一格 ——
#:   重做时删掉它,并入主批后那条用例 ImportError;git 无冲突的语义冲突 · 2026-11-12 复评)
_FILL_ZH = {k: f"{_FILL_MARK.get(k, '')} {v}".strip() for k, v in FILL_ZH.items()}
#: 场次(指令账 / 机器代卖)
_TASK_ZH = {
    "endgame_plan_am": "上午场",
    "endgame_plan": "下午场",
    UNRULED_SELL_TASK: "机器代卖",
}
_GEAR_LOG_ZH = {"night": "夜里定档", "intraday_up": "盘中上调", "intraday_down": "盘中下调"}


# ── 小工具(纯函数)────────────────────────────────────────────────────


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def _dt(v: Any) -> datetime | None:
    """datetime / ISO 字符串(MCP 回执经 json default=str)→ 北京时区 datetime · 读不了 ⇒ None."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        d = v
    else:
        try:
            d = datetime.fromisoformat(str(v))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=BJ)
    return d.astimezone(BJ)


def _d(v: Any) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _hms(v: Any) -> str:
    d = _dt(v)
    return d.strftime("%H:%M:%S") if d else "—"


def _stamp(v: Any, now: datetime) -> str:
    """同日只印时刻,跨日带月-日(as_of 一眼看出是不是今天的)."""
    d = _dt(v)
    if d is None:
        return "—"
    return (
        d.strftime("%H:%M:%S")
        if d.date() == now.astimezone(BJ).date()
        else d.strftime("%m-%d %H:%M")
    )


def _latest_stamp(vals: list[Any], now: datetime) -> str:
    ds = [d for d in (_dt(v) for v in vals) if d is not None]
    return _stamp(max(ds), now) if ds else "—"


def _px(v: Any) -> str:
    x = _num(v)
    if x is None:
        return "—" if v in (None, "") else str(v)
    s = f"{x:.3f}"
    return s[:-1] if s.endswith("0") else s


def _money(v: Any) -> str:
    """权益金额 → 千分位整数(账本层如实记本金 · 只印不判)."""
    x = _num(v)
    return "—" if x is None else f"{x:,.0f}"


def _chg(v: Any) -> str:
    """已是百分数单位的涨跌幅(iFinD `changeRatio` · 2.35 = +2.35%)→ 带号文本."""
    x = _num(v)
    return "—" if x is None else f"{x:+.2f}%"


def _pctile(v: Any) -> str:
    x = _num(v)
    return "—" if x is None else f"P{round(x * 100)}"


def _jsonish(v: Any) -> Any:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return None
    return v


def name_of(code: Any, names: dict[str, str]) -> str:
    """真名只认库里的(`stocks.name` / `holdings.name`)· 查不到如实写「名缺」,不凭印象补."""
    n = (names or {}).get(str(code or ""))
    return n if n else "(名缺)"


# ── 刷新节奏 / 计划日(纯函数)──────────────────────────────────────────


def refresh_seconds(now: datetime, is_trading_day: bool | None) -> int:
    """交易日的交易时段 5 秒,其余 60 秒;日历读不到(None)⇒ 按周一~周五近似."""
    n = now.astimezone(BJ)
    if is_trading_day is False or (is_trading_day is None and n.weekday() >= 5):
        return REFRESH_IDLE_S
    t = n.time()
    return REFRESH_SESSION_S if any(a <= t <= b for a, b in _SESSION_WINDOWS) else REFRESH_IDLE_S


def parse_review_day(raw: object) -> date | None:
    """面板网址 `?day=YYYY-MM-DD` → 回看那一天(纯函数 · 解析不了 / 空 ⇒ None · 照常看当天)."""
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def pick_plan_date(today: date, is_trading_today: bool | None, next_trading_day: date) -> date:
    """交易日看当天;非交易日看下一交易日(夜庭落的是「庭日的下一交易日」那份)."""
    return today if is_trading_today is not False else next_trading_day


# ── 顶部:环境档三层 + 底线 ───────────────────────────────────────────────


def _card(
    label: str, value: str, note: str, level: str = "ok", short: str | None = None
) -> dict[str, str]:
    """level ∈ ok / warn / stop / unknown(渲染层按它挑颜色 · 不改文字)· `short` = 顶条那一格的一句(只在需要时给)."""
    out = {"label": label, "value": value, "note": note, "level": level}
    if short is not None:
        out["short"] = short
    return out


def _hits_n(hits: Any) -> int | None:
    h = _jsonish(hits)
    if not isinstance(h, dict):
        return None
    return sum(1 for v in h.values() if v is True)


# rule:env.signals_5_6
# rule:floors.stop_lines
def gear_cards(snap: dict[str, Any], extras: dict[str, Any]) -> list[dict[str, str]]:
    """机器锚 / 夜里定档 / 盘中有效档 / 顺势账预算 四张卡(+ 顺势账还能装)· 环境档只管顺势账(逆向 / 事件账不受档位锁 · 包 A)."""
    g = snap.get("gear") or {}
    floors = snap.get("floors") or {}
    plan_date = _d(snap.get("plan_date"))
    out: list[dict[str, str]] = []

    machine = g.get("machine")
    if not machine:
        out.append(
            _card(
                "机器锚",
                "缺",
                f"env_gear_daily 无服务 {plan_date} 的行 · {EMPTY} · 快核按未知态拒新开仓",
                "unknown",
            )
        )
    else:
        sig = g.get("env_signals") or {}
        ln, wn = _hits_n(sig.get("loss")), _hits_n(sig.get("win"))
        note = (
            f"数据日 {g.get('env_as_of') or '—'} · 亏钱 5 日均 {sig.get('loss5', '—')} · 赚钱 5 日均 {sig.get('win5', '—')}"
            f" · 当日亏钱 {'—' if ln is None else ln}/{len(eg.LOSS_SIGNALS)} 赚钱 {'—' if wn is None else wn}/{len(eg.WIN_SIGNALS)}"
        )
        level = "ok"
        env_for = _d((extras.get("env_meta") or {}).get("for_trade_date"))
        if plan_date is not None and env_for is not None and env_for != plan_date:
            note = f"⚠️ 非今日(这行服务 {env_for})· " + note
            level = "warn"
        out.append(
            _card("机器锚", f"{eg.gear_label(machine)} {_pct(eg.gear_cap(machine))}", note, level)
        )

    if not snap.get("has_plan"):
        # 行为表二「缺判断栏 / 计划行不在」:有效档取机器锚(快核与账户卡同一个函数 `desk_floors.effective_gear_of`)·
        #   机器锚也不是服务今天的 ⇒ 环境档未知 ⇒ 快核按未知态拒买入
        from src.db.desk_floors import effective_gear_of

        env_for = _d((extras.get("env_meta") or {}).get("for_trade_date"))
        anchor_today = bool(machine) and (
            bool(g.get("machine_for_today")) or (env_for is not None and env_for == plan_date)
        )
        eff, src = effective_gear_of(None, {"machine_gear": machine} if anchor_today else None)
        none_note = f"{plan_date} 无 battle_plan_daily 行 · {EMPTY} · 夜里没定档"
        out.append(_card("夜里定档", "无", none_note, "unknown"))
        if eff and src == "machine_anchor":
            out.append(
                _card(
                    "盘中有效档",
                    f"{eg.gear_label(eff)} {_pct(eg.gear_cap(eff))}",
                    "作战计划行不在 ⇒ 环境档取机器锚(快核同一处 · 行为表二)",
                    "warn",
                )
            )
            wk = bool(floors.get("week_stop_active"))
            qc_gear = effective_gear(eff, week_stop_active=wk)
            out.append(
                _card(
                    ns.TREND_BUDGET_LABEL,
                    _pct(eg.gear_cap(qc_gear)),
                    ("⛔ 周停手 ⇒ 快核按降一档核 · " if wk else "")
                    + "按机器锚档(作战计划行不在)· 逆向 / 事件账不受档位锁",
                    "stop" if wk else "warn",
                )
            )
        else:
            miss = "作战计划行与服务今天的机器锚都读不到 ⇒ 环境档未知 ⇒ 快核按未知态拒买入"
            out.append(_card("盘中有效档", "无", miss, "unknown"))
            out.append(_card(ns.TREND_BUDGET_LABEL, "无", "环境档未知 ⇒ 不出预算", "unknown"))
        return out

    night = g.get("night")
    reasons = [str(x) for x in (_jsonish(g.get("reasons")) or []) if str(x).strip()]
    out.append(
        _card(
            "夜里定档",
            f"{eg.gear_label(night)} {_pct(eg.gear_cap(night))}",
            ("调档理由:" + " / ".join(reasons)) if reasons else "与机器锚同档(无调档理由)",
            "warn" if machine and night and night != machine else "ok",
        )
    )
    eff = g.get("effective")
    moves = []
    for e in _jsonish(g.get("log")) or []:
        if not isinstance(e, dict) or e.get("kind") == "night":
            continue
        moves.append(
            f"{_hms(e.get('at'))} {_GEAR_LOG_ZH.get(str(e.get('kind')), e.get('kind'))} → {eg.gear_label(e.get('to'))}"
        )
    out.append(
        _card(
            "盘中有效档",
            f"{eg.gear_label(eff)} {_pct(eg.gear_cap(eff))}",
            (" · ".join(moves)) if moves else "盘中未改档",
            "warn" if eff and night and eff != night else "ok",
        )
    )
    wk = bool(floors.get("week_stop_active"))
    qc_gear = effective_gear(eff, week_stop_active=wk) if eff else None
    total_w = (extras.get("holdings_meta") or {}).get("total_weight")
    h2 = extras.get("h2") or {}
    note = (
        f"实仓合计 {_pct(total_w)}(全部持仓都算 · DEC-332 §5.3)"
        + f"(现价估 · 权益 {_money(floors.get('equity_now'))})"
    )
    if wk:
        note = f"⛔ 周停手 ⇒ 快核按 {eg.gear_label(qc_gear)} 档核 · " + note
    note += " · 环境档 = 顺势账的预算(逆向 / 事件账不受档位锁)"
    out.append(
        _card(ns.TREND_BUDGET_LABEL, _pct(eg.gear_cap(qc_gear)), note, "stop" if wk else "ok")
    )
    # 顺势账还能装(与快核同一把尺 · 含现金线 · DEC-332 §5.3 全部持仓都算)
    room = h2.get("room_pct")
    if room is not None:
        out.append(
            _card(
                "顺势账还能装",
                _pct(room),
                "min(现金线, 档位) − 全部实仓 · 与快核同一把尺 · 只拦顺势账",
                "stop" if room <= 0 else "ok",
            )
        )
    return out


def _in_session_for_gate(now: datetime) -> bool:
    hhmm = now.astimezone(BJ).strftime("%H:%M")
    return QUICK_GATE_EXPECT_HHMM <= hhmm <= "15:00" and not ("11:30" <= hhmm < "13:10")


#: 🔴 2026-11-16 R1 · 市场亏钱闸卡的标题(底线卡与顶条同一格 · 一把闸 = 一张卡)
LOSS_GATE_CARD = "市场亏钱闸"


# rule:env.signals_5_6
# rule:floors.new_exposure
# rule:floors.stop_lines
# rule:env.loss_gate
def floor_cards(
    snap: dict[str, Any], extras: dict[str, Any], now: datetime
) -> tuple[list[dict[str, str]], list[tuple[str, str]]]:
    """市场亏钱闸 / 当日盈亏 vs −5% / 周停手 三张卡 + 顶部横幅(level, 文本)."""
    f = snap.get("floors") or {}
    plan_date = _d(snap.get("plan_date"))
    is_today = plan_date == now.astimezone(BJ).date()
    alerts: list[tuple[str, str]] = []
    cards: list[dict[str, str]] = []

    # 🔴 2026-11-16 R1 · 市场亏钱闸(一把闸 · `env.loss_gate`):开盘锁(昨收亏钱信号 ≥3 · 快核键 ice_lock)+ 盘中锁
    #   (某一拍 ≥3 · 快核键 quick_gate)合成一张卡;锁着 > 读不准 > 今天放过 > 没锁。相邻两拍亏钱信号 0 个机器放
    st = extras.get("intraday") or None
    n_loss = f"{f.get('last_loss_n', '—') if f.get('last_loss_n') is not None else '—'}/{len(eg.LOSS_SIGNALS)}"
    env_for = _d((extras.get("env_meta") or {}).get("for_trade_date"))
    open_unknown = env_for is None or (plan_date is not None and env_for != plan_date)
    intra_unknown = ""
    if st is None:
        if is_today and now.astimezone(BJ).strftime("%H:%M") >= QUICK_GATE_EXPECT_HHMM:
            intra_unknown = "env_intraday_state 无当日行"
    else:
        last = _dt(st.get("last_at"))
        if (
            is_today
            and _in_session_for_gate(now)
            and (last is None or (now - last).total_seconds() > QUICK_GATE_STALE_MIN * 60)
        ):
            intra_unknown = (
                f"读数过期(最新 {_stamp(st.get('last_at'), now)} · 超 {QUICK_GATE_STALE_MIN} 分钟)"
            )
    rec = (
        _jsonish(f.get("ice_lock"))
        or _jsonish((extras.get("plan_meta") or {}).get("ice_lock"))
        or {}
    )
    rec = rec if isinstance(rec, dict) and rec.get("released") else {}
    intra_on = bool(f.get("quick_gate_hit"))
    open_on = bool(f.get("ice_lock_active")) and not open_unknown
    if intra_on or open_on:
        why = " · ".join(
            x
            for x in (
                "开盘锁(昨收亏钱信号 ≥3)" if open_on else "",
                f"盘中锁 @{_hms(f.get('quick_gate_at'))}" if intra_on else "",
            )
            if x
        )
        cards.append(
            _card(
                LOSS_GATE_CARD,
                "🔒 锁着",
                f"{why} · 停新开仓与加仓(持仓照剧本 · 相邻两拍亏钱信号 0 个机器自动放"
                + (" · 最早 09:40" if open_on else "")  # 只对还没放的开盘锁成立(A 路评审 ①)
                + f")· 最新亏钱信号 {n_loss}"
                + (f" · ⚠️ 盘中{intra_unknown} ⇒ 快核按未知态拒 AI 买入" if intra_unknown else ""),
                "stop",
            )
        )
        alerts.append(
            (
                "stop",
                f"🔒 市场亏钱闸锁着({why})⇒ 停新开仓与加仓,不改档位 · 相邻两拍亏钱信号 0 个机器自动放",
            )
        )
    elif open_unknown or intra_unknown:
        cards.append(
            _card(
                LOSS_GATE_CARD,
                "未知",
                " · ".join(
                    x
                    for x in (
                        "机器锚非今日 / 缺 ⇒ 开盘锁读不准" if open_unknown else "",
                        f"盘中{intra_unknown}" if intra_unknown else "",
                    )
                    if x
                )
                + " ⇒ 快核按未知态拒 AI 买入",
                "unknown",
            )
        )
    elif rec or f.get("quick_gate_releases"):
        how = OPEN_RELEASE_PATH_ZH.get(str(rec.get("path") or ""), "已放行") if rec else ""
        rels = f.get("quick_gate_releases") or []
        last_at = (rels[-1].get("at") if rels else None) or rec.get("at")
        cards.append(
            _card(
                LOSS_GATE_CARD,
                "🌤 已放",
                f"@{_hms(last_at)}"
                + (f" · 开盘锁 {how}" if rec else "")
                + (
                    f" · {f.get('quick_gate_text')}"
                    if any((r or {}).get("locked_at") for r in rels)
                    else ""
                )
                + f" · 最新亏钱信号 {n_loss}(再有一拍 ≥3 会再锁)",
                "ok",
            )
        )
    else:
        cards.append(
            _card(
                LOSS_GATE_CARD,
                "没锁",
                (
                    f"最新亏钱信号 {n_loss} @{_stamp(st.get('last_at'), now)}(某一拍 ≥3 锁)"
                    if st
                    else "盘中读数 09:35 起每 5 分钟一拍(尚无当日行)"
                ),
                "ok",
            )
        )

    # 当日盈亏 vs −5% 停手线
    dp = _num(f.get("day_pnl_pct"))
    prev = f.get("prev_close_equity")
    prev_date = (extras.get("equity_meta") or {}).get("prev_date")
    if dp is None:
        cards.append(
            _card(
                "当日盈亏",
                "—",
                f"昨收权益缺(account_equity_daily)或现价权益缺 ⇒ 停手线判不出 ⇒ 快核拒 AI 买入 · 线 {_pct(DAY_STOP_PCT)}",
                "unknown",
                short=f"— / 停手线 {_pct(DAY_STOP_PCT)}",
            )
        )
    else:
        hit = dp <= DAY_STOP_PCT
        cards.append(
            _card(
                "当日盈亏",
                f"{dp * 100:+.2f}%",
                f"停手线 {_pct(DAY_STOP_PCT)} · 昨收权益 {_money(prev)}({prev_date or '—'})· 剔当日本金流",
                "stop" if hit else "ok",
                short=f"{'▲' if dp > 0 else ('▼' if dp < 0 else '')}{dp * 100:+.2f}% / 停手线 {_pct(DAY_STOP_PCT)}",
            )
        )
        if hit:
            alerts.append(
                (
                    "stop",
                    f"⛔ 当日 {dp * 100:+.2f}% ≤ {_pct(DAY_STOP_PCT)} 停手线 ⇒ 停新开仓与加仓(按实时权益 · 回到线内即恢复)",
                )
            )

    # 周停手(−12% ⇒ 有效档降一档 · 收盘碰到锁到周末 · 盘中触及按实时 · `week_stop_active`)
    wk = bool(f.get("week_stop_active"))
    wp = _num((extras.get("equity_meta") or {}).get("week_pnl_pct"))
    wtxt = "—" if wp is None else f"{wp * 100:+.2f}%"
    base_date = (extras.get("equity_meta") or {}).get("week_base_date")
    cards.append(
        _card(
            "周停手",
            "⛔ 已触发" if wk else "未触发",
            f"本周 {wtxt}(基准 {base_date or '—'} 收盘 · 剔本金流)· 线 {_pct(WEEK_STOP_PCT)} ⇒ 有效档降一档(收盘碰到锁到周末 · 盘中触及按实时)",
            "stop" if wk else "ok",
            short=f"本周 {wtxt} / 周停手线 {_pct(WEEK_STOP_PCT)}"
            + (" ⛔ 已触发 ⇒ 档降一档" if wk else ""),
        )
    )
    if wk:
        alerts.append(
            (
                "stop",
                f"⛔ 本周停手线({_pct(WEEK_STOP_PCT)})已触发 ⇒ 有效档降一档(收盘碰到锁到周末 · 盘中触及按实时)",
            )
        )
    return cards, alerts


def auction_market_line(snap: dict[str, Any]) -> str:
    """09:25:40 竞价全景的市场段(昨停竞价溢价 · 竞价涨跌停家数 · 开盘锁着时那一句「竞价不放行 · 最早 09:40 放」)."""
    auc = _jsonish(snap.get("auction"))
    if not isinstance(auc, dict) or not auc:
        return "竞价全景未出(交易日 09:25:40 落 · auction_panorama)"
    m = auc.get("market") or {}
    return (
        f"昨停竞价溢价 {_chg(m.get('prev_limit_up_auction_premium_pct'))}"
        f"(昨停 {m.get('prev_limit_up_n', '—')} 只 · 有报价 {m.get('prev_limit_up_quoted_n', '—')})"
        f" · 竞价跌停 {m.get('auction_limit_down_n', '—')} 家(昨收 {m.get('prev_close_limit_down_n', '—')})"
        f" · 竞价涨停 {m.get('auction_limit_up_n', '—')} 家"
        + (
            f" · {m.get('loss_gate_note')}"
            if m.get("ice_lock_active") and m.get("loss_gate_note")
            else ""
        )
    )


# ── 竞价全景(09:25:40)逐票 ──────────────────────────────────────────────


def _auction_by_code(snap: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """竞价全景的逐票行(DEC-338 W2b 起 = 持仓 · 执行官点名的票 · 恐慌那一段 · 旧形状的 `battle_plan` / `bench` 段已不写)."""
    auc = _jsonish(snap.get("auction"))
    if not isinstance(auc, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for r in [
        *(auc.get("holdings") or []),
        *(auc.get("focus") or []),
    ]:
        if isinstance(r, dict) and r.get("code"):
            out.setdefault(str(r["code"]), r)
    return out


def auction_text(r: dict[str, Any] | None) -> str:
    """竞价涨幅 · 竞价额 / 昨日全天额 · 全市场分位 · 本票历史分位(存档 <20 日不算)· 昨日涨停票另印同类分位(判爆量用它)."""
    if not r:
        return "—(竞价全景未出)"
    own = (
        _pctile(r.get("ratio_pctile_own"))
        if r.get("ratio_pctile_own") is not None
        else f"—(存档 {r.get('own_hist_n', 0)} 日 <20)"
    )
    peer = ""
    if r.get("prev_limit_up"):
        peer = (
            f" · 昨日涨停同类 {_pctile(r.get('ratio_pctile_peer'))}"
            if r.get("ratio_pctile_peer") is not None
            else f" · 昨日涨停同类 —(仅 {r.get('peer_n', 0)} 只)"
        )
    # 2026-10-14 夜(`#939` ①):判爆量用的分位印在最前(`burst_pctile` · 机器已按口径选好),其余作参考
    burst = ""
    if r.get("burst_pctile") is not None:
        _b = str(r.get("burst_pctile_basis") or "")
        _lbl = "同类" if _b == "peer" else ("本票历史" if _b.startswith("own") else "全市场")
        burst = f" · 判爆量 {_pctile(r.get('burst_pctile'))}({_lbl})"
    return (
        f"{_chg(r.get('auction_pct'))} · 额/昨日 {_pct(r.get('amount_ratio_vs_prev_day'))}{burst}"
        f" · 全市场 {_pctile(r.get('ratio_pctile_market'))} · 本票 {own}{peer}"
    )


#: Streamlit 的 st.table / st.markdown / st.caption / st.warning 都把字符串当 Markdown 渲染(含 `~删除线~` 与 `$公式$`)
_MD_SPECIAL = ("\\", "~", "*", "_", "`", "$")


def md_escape(text: Any) -> str:
    """剧本原文按字面印(转义 Markdown 特殊字符).

    🔴 2026-10-12 实发:XXXXXX 持仓剧本「竞价 N~N → 持有;冲到 N~N」里的一对「~」被渲染成删除线,
    面板上读出来是「36.9038.0 … 38.6438.99」且中段被划掉 —— 印给用户看价的地方价位是错的。
    """
    out = str(text)
    for ch in _MD_SPECIAL:
        out = out.replace(ch, "\\" + ch)
    return out


def md_escape_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """表格每格按字面印(列名不动)."""
    return [{k: md_escape(v) for k, v in r.items()} for r in rows]


def plan_status_text(item: dict[str, Any], arrivals: list[dict[str, Any]]) -> str:
    """一张预案单的状态格(旧日子的单 · 已响时并上最近一次到价的执行官裁定 · 已放弃今天的先说放弃).

    🪦 DEC-338 起夜里不再出买单,面板自己不再调它(那一块已删);收盘一页 `src/fetch/desk_face_cards.py` 还在 import
    (那是 W7b 的文件)⇒ 留着,列进 W7a 回执「留给接缝清扫删」。
    """
    sk = str(item.get("skipped_today") or "").strip()
    if sk:
        parts = [x.strip() for x in sk.split("·")]
        when = parts[0][11:16] if len(parts[0]) >= 16 else ""
        why = " · ".join(x for x in parts[1:-1] if x) if len(parts) > 2 else ""
        if why[
            :6
        ].isdigit():  # 旧日子的留痕:写口记「<替它的票> HH:MM」(DEC-338 起退场 · 收盘一页还在读)
            why = f"梯队换车(已退役)→ {why[:6]}"
        return "⏸ 今天已放弃" + (f" {when}" if when else "") + (f" · {why}" if why else "")
    st = item.get("plan_status")
    if not st:
        return "—(单缺)"
    base = STATUS_ZH.get(str(st), str(st))
    if str(st) != "triggered":
        return base
    pid = str(item.get("plan_id") or "")
    mine = [a for a in arrivals if pid and str(a.get("plan_id") or "") == pid]
    if not mine:
        return base  # 没有到价行 = 窗口腿(竞价 / 尾盘 · 不走到价队列)或旧路径 ⇒ 照旧(10-30 评审建议改「到价记录缺」· 与此冲突未采纳)
    last = max(mine, key=lambda a: _dt(a.get("fired_at")) or datetime(1970, 1, 1, tzinfo=BJ))
    status = str(last.get("status") or "")
    if status == "ai_resolved":
        return f"已响 · {VERDICT_LABELS.get(str(last.get('verdict')), last.get('verdict') or '—')}"
    if status == "awaiting_ai":
        return "已响 · ⏳ 待执行官裁定"
    if status == "watching":
        return "已响 · 👀 执行官看窗中"
    if status == "timeout_pushed":
        # 2026-11-12:直接成交期没有「待用户」—— 执行官没在窗内裁 ⇒ 买入腿不成交(执行官回来可补判)
        # 🔴 2026-11-16 R3②(#1216 · 11-13 #62):看窗到期 ≠ 没裁;到期之后的补判 / 尾盘必答按实际回答念(收盘一页同一个函数)
        from src.core.arrival_router import timeout_status_text

        return "已响 · " + timeout_status_text(last)
    return base


# ── 持仓明日剧本 ──────────────────────────────────────────────────────


def holding_rows(
    snap: dict[str, Any], extras: dict[str, Any], names: dict[str, str]
) -> list[dict[str, str]]:
    """每仓一行:档位 X% vs 实仓 Y%(夜里原文)· 实仓(现价)· 剧本止损 · 次日预期表三支(剧本 `expect` · 旧剧本只写了竞价几句 ⇒
    包 C `expect_settlement.fold_auction` 折成 不及 / 符合)· 剧本条款;有仓无剧本也列出来(如实标)."""
    from src.db.expect_settlement import compile_expect, fold_auction

    live = {str(h.get("code")): h for h in (extras.get("holdings") or [])}
    auc = _auction_by_code(snap)
    rows = []
    seen: set[str] = set()
    for h in snap.get("holdings_scripts") or []:
        c = str(h.get("code") or "")
        seen.add(c)
        exp = h.get("expect") if isinstance(h.get("expect"), dict) and h.get("expect") else None
        folded = exp is None and bool(h.get("auction"))
        if exp is None:
            exp = fold_auction(h.get("auction") or {})
        lv = live.get(c) or {}
        rows.append(
            {
                "代码": c,
                "名称": name_of(c, names),
                "持有理由": f"{'仍成立' if h.get('thesis_holds') else '⚠️ 不成立'} · {h.get('basis') or '—'}",
                "档位 vs 实仓(夜里)": str(h.get("gear_vs_actual") or "—"),
                "实仓(现价)": _pct(lv.get("weight")) if lv else "—(已不在持仓)",
                "剧本止损": _px(h.get("stop")),
                "次日预期表三支": "\n".join(
                    ns.expect_lines(exp, h.get("expect_compiled") or compile_expect(exp or {}))
                )
                + ("\n(旧剧本只写了竞价几句 · 已折成 不及 / 符合)" if folded else ""),
                "卖出纪律": " · ".join(str(x) for x in (h.get("sell_plan") or [])) or "—",
                "今日竞价": auction_text(auc.get(c)) if auc else "—(竞价全景未出)",
                # DEC-288:做T 由执行官盘中定(夜里不再写 can_t)· 庭判要清的仓快核拒做T 买腿
                "做T": "不做(庭判要清)" if h.get("thesis_holds") is False else "执行官盘中定",
                # 2026-10-18 · 持仓研究链格(研究 → 持仓接缝 · 庭段 A 必答 · 不在链上的仓为空)
                "研究链": _research_view_text(h.get("research_view")),
            }
        )
    for c, lv in live.items():
        if c in seen:
            continue
        rows.append(
            {
                "代码": c,
                "名称": name_of(c, names),
                "持有理由": "⚠️ 无明日剧本" + ("" if snap.get("has_plan") else "(无作战计划)"),
                "档位 vs 实仓(夜里)": "—",
                "实仓(现价)": _pct(lv.get("weight")),
                "剧本止损": "—",
                "次日预期表三支": "—(没有剧本)",
                "卖出纪律": "—",
                "今日竞价": auction_text(auc.get(c)) if auc else "—(竞价全景未出)",
                "做T": "—",
                "研究链": "—",
            }
        )
    return rows


def _research_view_text(rv: Any) -> str:
    """持仓研究链格一句(2026-10-18):一致 / ⚔️ 冲突(听谁的)/ 今夜无研究判断 + note 前 60 字 · 没写(不在链上)⇒ 空."""
    if not isinstance(rv, dict) or not rv.get("stance"):
        return ""
    stance = str(rv.get("stance"))
    head = {
        "agree": "一致",
        "conflict": "⚔️ 冲突 · "
        + {"research": "听研究链", "script": "听剧本"}.get(
            str(rv.get("follows") or ""), "未写听谁"
        ),
        "no_view": "研究层今夜无判断",
    }.get(stance, stance)
    note = str(rv.get("note") or "").strip()
    dk = str(rv.get("direction_key") or "")
    # 2026-10-30:原样截 60 字不加省略号 ⇒ 面板上读成「…单季 gm」一句话断在半截;放宽到 RESEARCH_NOTE_MAX 并标「…」
    cut = note if len(note) <= RESEARCH_NOTE_MAX else note[: RESEARCH_NOTE_MAX - 1] + "…"
    return f"{head}({dk})" + (f" · {cut}" if note else "")


#: 持仓研究链格 note 最多印几个字(超出标「…」· 全文在作战计划 `holdings_scripts[].research_view.note`)
RESEARCH_NOTE_MAX = 120


# ── 到价待判(90 秒倒计时)─────────────────────────────────────────────


#: 「等执行官」的到价态(DEC-287 D-5 · 假设 W1-A 迁移 0297:awaiting_ai / watching / ai_resolved / timeout_pushed / expired)
PENDING_STATUSES: frozenset[str] = frozenset({"awaiting_ai", "watching"})


# rule:desk.two_stage_window
def arrival_status_text(
    row: dict[str, Any], now: datetime, facts: dict[str, Any] | None = None
) -> str:
    """待判倒计时 / 已裁定 / 超时 —— 计时按每次到价的 deadline_at(R9 · 不按会话心跳).

    `facts` = 这次到价的机器留痕(`load_extras.arrival_facts` · 2026-11-12 钱的路径):`auto_sell`(卖出腿没裁 ⇒ 机器照腿代卖)·
    `rehanded_to` / `rehand_stop`(保护腿裁「暂不卖」后 5 分钟仍在线下再交 / 不再交)· `rehand_of`(这一行是再交出来的)。"""
    fx = facts or {}
    status = str(row.get("status") or "")
    auto = fx.get("auto_sell") if isinstance(fx.get("auto_sell"), dict) else None
    if auto:
        sh = auto.get("shares")
        try:
            sh_txt = f" {int(float(sh)):,} 股" if sh not in (None, "") else ""
        except (TypeError, ValueError):
            sh_txt = ""
        return f"⚠️ 执行官未裁 · 机器已照腿代卖{sh_txt}({_auto_sell_state(auto)})"
    tag = f"(再交 · 原到价 #{fx.get('rehand_of')})" if fx.get("rehand_of") else ""
    if status == "awaiting_ai":
        dl = _dt(row.get("deadline_at"))
        if dl is None:
            return "⏳ 待执行官裁定(截止时刻缺)" + tag
        left = (dl - now.astimezone(BJ)).total_seconds()
        if left > 0:
            return f"⏳ 待执行官裁定 · 剩 {math.ceil(left)} 秒" + tag
        # 2026-11-12(DEC-332):过了窗没裁 ⇒ 买入腿当日不成交 / 卖出腿机器照腿代卖(不再有「直推原卡等用户」)
        return (
            f"⏱ 已过 {AI_TIMEOUT_S} 秒未裁(超 {math.floor(-left)} 秒)⇒ {default_action(row)}" + tag
        )
    if status == "watching":
        # DEC-287 D-5 两段窗(假设 · W1-A 0297 五态):执行官裁「看 N 分钟」· 腿不消耗 · 到点仍没裁 ⇒ 不成交
        until = _dt(row.get("watch_until")) or _dt(row.get("deadline_at"))
        return f"👀 看窗中 · 到 {until.astimezone(BJ):%H:%M}" if until else "👀 看窗中(截止时刻缺)"
    if status == "ai_resolved":
        txt = (
            f"✅ 已裁定 · {VERDICT_LABELS.get(str(row.get('verdict')), row.get('verdict') or '—')}"
            + tag
        )
        if str(row.get("verdict") or "") == "hold" and row.get("leg_kind") == "protect":
            if fx.get("rehanded_to"):
                txt += f" · 已再交 #{fx.get('rehanded_to')}"
            elif fx.get("rehand_stop"):
                txt += f" · 不再交({str(fx.get('rehand_stop'))[:30]})"
            else:
                va = _dt(row.get("verdict_at"))
                if va is not None:
                    due = va.astimezone(BJ) + timedelta(minutes=WATCH_MAX_MIN)
                    txt += f" · {due:%H:%M} 起仍在线下将再交"
        return txt
    if status == "timeout_pushed":
        # 2026-11-12:直接成交期没有「待用户」;卖出腿没裁走机器代卖(上面)· DEC-338 W4d 起买入腿到价不再交执行官 ⇒
        # 走到这一支的只剩旧日子的买入腿行(当时超时记未成交 · 照原样念)
        # 🔴 2026-11-16 R3②:看窗到期 ≠ 没裁;到期之后答过 ⇒ 念那次回答(与收盘一页同一个函数)
        from src.core.arrival_router import late_answer, timeout_kind, timeout_status_text

        rf: dict[str, Any] = row["facts"] if isinstance(row.get("facts"), dict) else {}
        merged = {**row, "facts": {**rf, **fx}}
        if late_answer(merged) is not None or timeout_kind(merged) == "watch":
            return timeout_status_text(merged) + tag
        return f"⏱ 执行官未裁 · 未成交({AI_TIMEOUT_S} 秒 / 看窗到期 · 回来可补判)" + tag
    if status == "expired":
        return "过期"
    return status or "—"


def default_action(row: Mapping[str, Any], category: Any = None) -> str:
    """到价腿没被执行官裁会怎样(纯函数 · DEC-332 · DEC-341 包 C):买入腿 ⇒ 当日不成交;卖出腿按类别(到价行 `facts.category`):
    结构止损 ⇒ 照腿上写的比例代卖(没写全清)· 灾难止损 ⇒ 全清 · 复核点 ⇒ 兜底卖持仓的三分之一 · 认不出类别的旧腿 ⇒ 通用一句."""
    return ns.unruled_text(
        category if category is not None else row.get("category"), row.get("side")
    )


#: 机器代卖结果(`desk_fill.auto_sell_unruled` 的 status · 与 P0 卡标题同一套说法)
_AUTO_SELL_ZH: dict[str, str] = {
    "filled": "已成交",
    "resting": "挂单中",
    "already": "已代卖过",
    "t1": "今日不可卖 · 未成交",
    "no_holding": "没有持仓 · 未成交",
    "no_shares": "腿上没写卖多少 · 未成交",
    "inflight": "已有卖出指令在途 · 不重复代卖",
    "review": "庭写的条件没过 · 未成交",
    "error": "代卖指令已落 · 挂单扫下一拍再核",
    "failed": "机器代卖失败 · 未成交",
    # 2026-11-12 评审补:写方(`desk_fill.auto_sell_unruled`)还会写这两个状态,词表里没有时面板印出英文原词
    "after_close": "已收盘 · 没有代卖(进当晚庭必办)",
    "skipped": "不在代卖范围 · 没有代卖",
}


def _auto_sell_state(auto: Mapping[str, Any] | None) -> str:
    """机器代卖那一格的状态词.

    报价过期 / 读不到价的那一拍,写方把到价行记成 `inflight` 并带 `quote_stale` 原因(保守:不撤单、不代卖、下一拍重核)——
    面板照词表会印「已有卖出指令在途 · 不重复代卖」,和真实情况不符(2026-11-12 钱的路径评审)⇒ 这种行如实写。"""
    st = str((auto or {}).get("status") or "")
    if st == "inflight" and (auto or {}).get("quote_stale"):
        return "报价过期或读不到 · 这一拍没卖 · 下一拍重核"
    return _AUTO_SELL_ZH.get(st, st or "—")


def arrival_rows(
    snap: dict[str, Any],
    names: dict[str, str],
    now: datetime,
    facts_of: dict[int, dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    arr = list(snap.get("arrivals") or [])
    # 待判在前(倒计时要先看见),其余按到价时刻新 → 旧
    arr.sort(
        key=lambda r: (
            0 if r.get("status") in PENDING_STATUSES else 1,
            -(_dt(r.get("fired_at")) or datetime(1970, 1, 1, tzinfo=BJ)).timestamp(),
        )
    )
    return [
        {
            "到价": _hms(r.get("fired_at")),
            "代码": str(r.get("code") or ""),
            "名称": name_of(r.get("code"), names),
            "腿": f"{'买' if r.get('side') == 'buy' else '卖'} · "
            + leg_label(
                r,
                (facts_of or {}).get(int(r["arrival_id"])) if r.get("arrival_id") else None,
            ),
            "路径": _PATH_ZH.get(str(r.get("path")), str(r.get("path") or "—")),
            "到价价": _px(r.get("fired_price")),
            "状态": arrival_status_text(
                r, now, (facts_of or {}).get(int(r["arrival_id"])) if r.get("arrival_id") else None
            ),
        }
        for r in arr
    ]


def arrivals_empty_text() -> str:
    return "今日无到价 · 无 ≠ 没有扳机(兑现 / 保护卖出腿〔含止损〕到价都进这张表 · 先交执行官 · DEC-338 起夜里不再武装可执行买入腿)"


# ── 当日指令账 ────────────────────────────────────────────────────────


def directive_view(
    d: Mapping[str, Any], extra: Mapping[str, Any] | None, day: date
) -> dict[str, Any]:
    """快照指令行 + 指令补充(`load_extras.directive_extra`)→ 一条指令的事实(纯函数).

    形状与作战台 HTML 看板 `dash_endgame_data.directive_view` 同键(`waiting.stock_states` 读的那几个:side · superseded · withdrawn ·
    fill_status · fill_price · range{hi} · price · reported_fills · at · action_label · basis_label · playbook_ref · fill_later)·
    面板按此刻读 ⇒ 不做截点 as-of(`fill_later` 恒空)。"""
    x = extra or {}
    action = str(d.get("action") or "") or None
    rng = _jsonish(x.get("rng"))
    rng = rng if isinstance(rng, dict) else {}
    lo, hi = _num(rng.get("lo")), _num(rng.get("hi"))
    px = _num(x.get("px_used"))
    if px is None:
        px = _num(x.get("sc_price"))
    shares = _num(x.get("sc_shares"))
    if shares is None:
        shares = _num(x.get("qc_shares"))
    created = _dt(x.get("created_at")) or _dt(d.get("card_sent_at"))
    reported = [
        {"price": _num(e.get("fill_price")), "shares": _num(e.get("quantity_shares"))}
        for e in (_jsonish(x.get("reported_fills")) or [])
        if isinstance(e, dict)
    ]
    kind = str(d.get("basis_kind") or "") or None
    fs = str(d.get("fill_status") or "") or None
    return {
        "decision_id": str(d.get("decision_id") or "") or None,
        "task_id": str(d.get("task_id") or "") or None,
        "auto_sell": str(d.get("task_id") or "") == UNRULED_SELL_TASK,
        "code": str(d.get("code") or ""),
        "at": when(created, day) if created else None,
        "at_hms": created.strftime("%H:%M:%S") if created else None,
        "action": action,
        "action_label": DESK_ACTION_ZH.get(str(action), str(action or "—")),
        "side": "buy" if action in DESK_BUY_ACTIONS else "sell",
        "is_t": bool(x.get("t_isolated")),
        "range": {"lo": lo, "hi": hi} if lo is not None and hi is not None else None,
        "price": px,
        "shares": shares,
        "basis_kind": kind,
        "basis_label": BASIS_KIND_ZH.get(str(kind), str(kind)) if kind else None,
        "intent": scrub_text(x.get("intent"), 80),
        "playbook_ref": scrub_text(d.get("playbook_ref"), 60),
        "quick_line": scrub_text(d.get("quick_line"), 160),
        # 执行官撤回(battle_plan_snapshot 同口径:撤回后又回报了成交 ⇒ 撤回态已被清)⇒ 成交状态按撤回(HTML 看板同一处理)
        "fill_status": "withdrawn" if d.get("withdrawn") else fs,
        "fill_tracked": bool(fs),
        "fill_price": _num(d.get("fill_price")),
        "fill_at": _hms(d.get("filled_at")) if d.get("filled_at") else None,
        "fill_later": None,
        "fill_rest_reason": scrub_text(d.get("fill_rest_reason"), 80),
        "withdrawn": bool(d.get("withdrawn")),
        "withdraw_reason": scrub_text(d.get("withdraw_reason"), 100),
        "superseded": bool(d.get("superseded")),
        "reported_fills": reported,
    }


def _shares_txt(v: Any) -> str:
    x = _num(v)
    return "—" if x is None else f"{x:,.0f} 股"


def fill_text(dv: Mapping[str, Any], first_fill_at: Any = None) -> str:
    """指令账「成交状态」一格(纯函数):已成交 @价 时刻 / 挂单中(原因)/ 当日未成交 / 撤回 / 成交已冲正 · 机器代卖与用户坚持另标在前;
    直接成交期(2026-11-12)之前的行没有成交状态 ⇒ 印那时回报的首笔成交时刻(视图 `v_desk_directive_ledger` · 撤回单不认)或「—」."""
    tags = [
        t
        for t in (
            "机器代卖" if dv.get("auto_sell") else "",
            "用户坚持" if dv.get("basis_kind") == "user_insist" else "",
        )
        if t
    ]
    fs = dv.get("fill_status")
    if fs:
        body = f"{_FILL_MARK.get(str(fs), '')} {FILL_ZH.get(str(fs), str(fs))}".strip()
        if fs == "filled":
            body += (f" @{_px(dv.get('fill_price'))}" if dv.get("fill_price") else "") + (
                f" {dv['fill_at']}" if dv.get("fill_at") else ""
            )
        elif fs == "resting" and dv.get("fill_rest_reason"):
            body += f"({dv['fill_rest_reason']})"
        elif fs == "expired_unfilled" and dv.get("side") == "buy" and dv.get("fill_rest_reason"):
            # 买单当日失效印原因(价到止损之下 / 首封封死 …)· 卖出侧照旧(回修第一轮 H3 · 评审 R4)
            body += f"({dv['fill_rest_reason']})"
    elif first_fill_at and not dv.get("withdrawn"):
        # 🔴 2026-10-31:视图按「同码 · 同日 · 指令之后」算首笔成交,不看撤没撤 ⇒ 撤回单不认这一列
        body = f"回报成交 {_hms(first_fill_at)}(直接成交期之前)"
    else:
        body = "—(直接成交期 2026-11-12 起才有成交状态)"
    return " · ".join([*tags, body])


def directive_rows(
    snap: dict[str, Any], extras: dict[str, Any], names: dict[str, str], now: datetime
) -> list[dict[str, str]]:
    """当日指令账一行一条(新的在上):时刻 · 票 · 动作 / 条款 · 价或区间 · 股数 · 依据类与意图 · 快核 · 成交状态 · 场次 · 撤回 / 取代."""
    led = extras.get("ledger") or {}
    dx = extras.get("directive_extra") or {}
    dn = extras.get("directive_new")
    day = _d(snap.get("plan_date")) or now.astimezone(BJ).date()
    rows = []
    for d in snap.get("directives") or []:
        did = str(d.get("decision_id"))
        dv = directive_view(d, dx.get(did), day)
        x = led.get(did) or {}
        nw = (dn or {}).get(did) if isinstance(dn, Mapping) else None
        rng = dv.get("range")
        rows.append(
            {
                "时刻": dv.get("at_hms") or "—",
                "票": f"{dv['code']} {name_of(dv['code'], names)}",
                "动作": ("做T · " if dv.get("is_t") else "")
                + str(dv.get("action_label") or "—")
                + (f" · 条款 {dv['playbook_ref']}" if dv.get("playbook_ref") else ""),
                "价 / 区间": (
                    f"{_px(rng['lo'])} ~ {_px(rng['hi'])}" if rng else _px(dv.get("price"))
                ),
                "股数": _shares_txt(dv.get("shares")),
                "依据": " · ".join(
                    x for x in (dv.get("basis_label") or "—", dv.get("intent") or "") if x
                ),
                "快核": str(dv.get("quick_line") or "—"),
                "成交状态": fill_text(dv, x.get("first_fill_at")),
                "账 · 谁在推 · 把握档": book_cell(dv, nw, dn is not None),
                "止损锚 · 上限 · 扛到收盘 · 次日三支": risk_cell(dv, nw, dn is not None),
                "场次": _TASK_ZH.get(str(dv.get("task_id") or ""), str(dv.get("task_id") or "—")),
                "状态": directive_state(d),
                "_tone": _fill_tone(dv),
                "_sort": dv.get("at_hms") or "",
            }
        )
    rows.sort(key=lambda r: r["_sort"], reverse=True)
    for r in rows:
        r.pop("_sort", None)
    return rows


def _mp(v: Any) -> Mapping[str, Any]:
    v = _jsonish(v)
    return v if isinstance(v, Mapping) else {}


def book_cell(dv: Mapping[str, Any], nw: Mapping[str, Any] | None, read_ok: bool = True) -> str:
    """指令账「哪本账 · 谁在推 · 把握档」一格(纯函数 · 买入才有 · 卖出 ⇒「—」):写的账 → 核过后实际按哪本(不一致写明「引用核不过 ⇒
    按顺势账过闸」)· 五行第 ① 行对象(人话名)· 把握档(试错 / 确认 / 主升 · 只是说法)· 改判后 30 分钟内买入另标."""
    if dv.get("side") != "buy":
        return "—"
    if not read_ok:
        return "—(指令账新几格读不到)"
    if not nw:
        return "—(这条指令没有新系统几格 · 0345 之前的旧指令)"
    book, eff = nw.get("book"), nw.get("book_effective")
    txt = f"{ns.zh_of(ns.BOOK_ZH, book)}账" if book else "账 —"
    if eff and book and eff != book:
        why = _mp(nw.get("book_check")).get("why") or _mp(nw.get("book_check")).get("note")
        txt += (
            f" → 实际按{ns.zh_of(ns.BOOK_ZH, eff)}账过闸(引用核不过"
            + (f":{why}" if why else "")
            + ")"
        )
    elif eff:
        txt += "(核过)"
    risk = _mp(nw.get("risk"))
    lines = [
        txt,
        f"谁在推 {ns.obj_label(nw.get('line_key'))}",
        f"把握档 {ns.zh_of(ns.CONVICTION_ZH, risk.get('conviction'))}",
    ]
    if nw.get("rejudged_within_30m") is True:
        lines.append("⚠️ 派发确认被改判后 30 分钟内买入")
    return "\n".join(lines)


def risk_cell(dv: Mapping[str, Any], nw: Mapping[str, Any] | None, read_ok: bool = True) -> str:
    """指令账「止损锚 · 上限 · 扛到收盘 · 次日三支」一格(纯函数 · 买入才有):止损锚种类与离入场几个日波幅(机器核过的真值优先 ·
    没核注「未核」)· 结构止损口径 · 快核回执四个上限数与哪个在起作用 · 上午买入「靠什么扛到收盘」· 次日预期表三支."""
    if dv.get("side") != "buy":
        return "—"
    if not read_ok:
        return "—(指令账新几格读不到)"
    if not nw:
        return "—(这条指令没有新系统几格)"
    risk = _mp(nw.get("risk"))
    sa_in, chk = _mp(risk.get("stop_anchor")), _mp(nw.get("stop_anchor_check"))
    kind = sa_in.get("kind") or chk.get("kind")
    truth, cited = _num(chk.get("truth")), _num(sa_in.get("atr_multiple") or chk.get("cited"))
    if kind or truth is not None or cited is not None:
        mult = (
            f"{truth:.2f} 个日波幅(机器核)"
            if truth is not None
            else (f"{cited:.2f} 个日波幅(写的 · 未核)" if cited is not None else "倍数 —")
        )
        anchor = f"止损锚 {ns.zh_of(ns.STOP_ANCHOR_ZH, kind)} · 离入场 {mult}"
    else:
        anchor = "止损锚 —(没写)"
    lines = [
        anchor,
        f"结构止损口径 {ns.zh_of(ns.STOP_BASIS_ZH, nw.get('stop_basis') or 'hold_15m')}",
    ]
    sz = _mp(nw.get("sizing"))
    if sz:

        def pc(v: Any) -> str:
            x = _num(v)
            return "—" if x is None else f"{x * 100:.1f}%"

        lines.append(
            f"上限:以损定仓 {pc(sz.get('risk_room_pct'))} · 单只 {pc(sz.get('single_room_pct'))}"
            f" · 顺势账余量 {pc(sz.get('gear_room_pct')) if sz.get('gear_room_pct') is not None else '—(逆向 / 事件账没有这一项)'}"
            f" · 整手 {sz.get('lot') or '—'} ⇒ 最多 {_shares_txt(sz.get('max_shares'))}"
            f" · 起作用的是 {sz.get('binding_cn') or sz.get('binding') or '—'}"
        )
    else:
        lines.append("上限:快核回执没有四个上限数(旧回执 / 没过快核)")
    ht = scrub_text(risk.get("hold_today"), 120)
    if ht:
        lines.append(f"靠什么扛到收盘:{ht}")
    ndp = _mp(nw.get("next_day_plan"))
    exp = ndp.get("expect") if isinstance(ndp.get("expect"), Mapping) else ndp
    if exp and any(b in exp for b in ns.EXPECT_BRANCHES):
        lines += ns.expect_lines(exp)
    return "\n".join(lines)


def _fill_tone(dv: Mapping[str, Any]) -> str:
    fs = dv.get("fill_status")
    if fs == "filled":
        return "up" if dv.get("side") == "buy" else "down"
    if fs == "resting":
        return "warn"
    return "mut" if fs in ("expired_unfilled", "withdrawn", "voided") else ""


def directives_empty_text() -> str:
    return "今日无指令 · 无 ≠ 执行官不在场(指令落库后才进账 · 现查 query_battle_plan.directives)"


# ── 数据新鲜度 ────────────────────────────────────────────────────────

#: 盘中读数表 / 线脉搏多久没新一拍算过期(`intraday_readings.STALE_READING_MIN` 同值 · 5 分钟一拍 · 漏两拍以上)
READING_STALE_MIN = 15
#: 持仓现价(持仓表 15 分钟一刷)多久没更新算过期 · 🔴 #1417:原 35 分钟 ⇒ 现价落后 15 ~ 35 分钟灯仍绿;改成刷新间隔 + 5 分钟余量
HOLDING_PRICE_STALE_MIN = 20
#: 持仓现价取自哪 → (人话, 这一源多久没新值算过期)· 格上印的价与灯判的龄同源(#1417)
PRICE_SOURCES: dict[str, tuple[str, int]] = {
    "readings": ("5 分钟读数", 15),
    "holdings": ("持仓表 15 分钟一刷", HOLDING_PRICE_STALE_MIN),
    "fallback": ("成本价兜底", 0),
}


def holding_price(
    h: Mapping[str, Any], rd: Mapping[str, Any]
) -> tuple[float | None, datetime | None, str]:
    """一只持仓此刻印的现价(纯函数 · 持仓格与新鲜度灯同一个函数):盘中读数表与持仓表现价取新的 · 都没有 ⇒ 成本价兜底 ⇒ (价, 时刻, 源)."""
    px, px_at, src = _num(h.get("cur_price")), _dt(h.get("last_updated_at")), "holdings"
    if _num(rd.get("price")) is not None and (
        px_at is None or (_dt(rd.get("ts")) or px_at) >= px_at
    ):
        px, px_at, src = _num(rd.get("price")), _dt(rd.get("ts")), "readings"
    if px is None:
        px, px_at, src = _num(h.get("price")), None, "fallback"
    return px, px_at, src


def price_age_text(px_at: datetime | None, src: str, now: datetime) -> str:
    """现价格的小字:几点 · 几分钟前 · 哪个源(落后超过这一源的刷新间隔 ⇒ 前面加 ⚠)."""
    zh, stale = PRICE_SOURCES.get(src, (src, 0))
    if px_at is None:
        return f"@— · {zh}"
    mins = max(0, int((now - px_at).total_seconds() // 60))
    warn = "⚠ " if stale and _live_window(now) and mins > stale else ""
    return f"{warn}@{px_at.astimezone(BJ):%H:%M} · {mins} 分钟前 · {zh}"


def basket_text(code: str, hold_rd: Any, ruler_open: Any) -> str:
    """持仓「我的篮子」一行 + 「这一笔 vs 篮子 vs 中证1000」(纯函数 · D-4):篮子那一格读每拍持有期读数(`basket_readings`)·
    这一笔读第一把尺在持那一行(截至昨晚)· 读不到的格写「—」不写 0."""
    rd = (hold_rd or {}).get(code) if isinstance(hold_rd, Mapping) else None
    br = _jsonish((rd or {}).get("basket_readings"))
    br = br if isinstance(br, Mapping) else {}
    out = []
    if br:
        from src.desk_panel.lines import LINE_STATE_ZH as _LS

        st = str(br.get("state") or "")
        gap = _num(br.get("stock_minus_median"))
        out.append(
            f"篮子 {_LS.get(st, st) or '—'} · 中位 {_chg(br.get('median_pct'))} · 票减中位 "
            + ("—" if gap is None else f"{_arrow(gap)}{gap:+.2f}pp")
            + (f" · 落后 {int(br['behind_ticks'])} 拍" if _num(br.get("behind_ticks")) else "")
        )
    else:
        out.append("篮子 —(这一拍没有篮子读数 · 没冻篮子或读数表没出)")
    ro = (ruler_open or {}).get(code) if isinstance(ruler_open, Mapping) else None
    if ro:
        out.append(
            f"这一笔 {_chg(ro.get('ret_pct'))} · 篮子 {_chg(ro.get('basket_ret_pct'))} · 中证1000 {_chg(ro.get('bench_ret_pct'))}"
            f"(截至 {ro.get('as_of_date') or '昨晚'} · 未扣费)"
        )
    else:
        out.append("这一笔 vs 篮子 vs 中证1000:—(第一把尺还没有这一仓的在持行)")
    return "\n".join(out)


def next_expect_text(expects_next: Any, code: str) -> str:
    """明天那一张次日预期表三支(#1417 ④ · 今天买入的仓 · 成交钩子已存)· 没有 ⇒ 写明."""
    if not isinstance(expects_next, Mapping):
        return "—(明天的预期表没读到)"
    e = expects_next.get(code)
    if not isinstance(e, Mapping):
        return "明天还没有这只的预期表"
    exp = e.get("expect") if isinstance(e.get("expect"), Mapping) else e
    bits = []
    for k, zh in (("beat", "超预期"), ("meet", "符合"), ("miss", "不及")):
        v = exp.get(k) if isinstance(exp, Mapping) else None
        t = (
            v
            if isinstance(v, str)
            else ((v or {}).get("text") or (v or {}).get("do") if isinstance(v, Mapping) else "")
        )
        if t:
            bits.append(f"{zh}:{t}")
    return "\n".join(bits) or "明天的预期表三支都没写"


#: 新鲜度灯:🟢 新鲜 · 🟡 要看一眼(非今日 / 过期 / 该出未出)· 🔴 缺(快核按未知拒 / 读不到)· ⚪ 不适用(没到时点 / 不是今天)
LIGHT_OK, LIGHT_WARN, LIGHT_BAD, LIGHT_NA = "🟢", "🟡", "🔴", "⚪"


#: 灯的轻重(🔴 > 🟡 > 🟢 > ⚪)
_LIGHT_RANK = {LIGHT_BAD: 3, LIGHT_WARN: 2, LIGHT_OK: 1, LIGHT_NA: 0}


def worst_light(lights: Sequence[str]) -> str:
    """几只持仓各自的灯 ⇒ 最重的那一盏(一只落后就黄 · 空 ⇒ ⚪)."""
    return max(lights, key=lambda x: _LIGHT_RANK.get(x, 0)) if lights else LIGHT_NA


def _live_window(now: datetime) -> bool:
    """盘中读数该有新一拍的时段(09:35 ~ 11:30 · 13:05 ~ 15:00 · 北京时间)."""
    t = now.astimezone(BJ).time()
    return time(9, 35) <= t <= time(11, 30) or time(13, 5) <= t <= time(15, 0)


def _age_light(at: Any, now: datetime, is_today: bool, stale_min: int) -> str:
    """一个盘中读数的灯:不是今天 ⇒ ⚪;今天盘中时段里没有 / 超过 stale_min 分钟 ⇒ 🟡;其余 🟢."""
    if not is_today:
        return LIGHT_NA
    d = _dt(at)
    if d is None:
        return LIGHT_WARN if _live_window(now) else LIGHT_NA
    if _live_window(now) and (now - d).total_seconds() > stale_min * 60:
        return LIGHT_WARN
    return LIGHT_OK


def freshness_rows(
    snap: dict[str, Any], extras: dict[str, Any], now: datetime
) -> list[dict[str, str]]:
    """每块的 as_of(读数是哪一刻的)· 非今日 / 过期如实标 · 每行一盏灯(顶条第五格按灯数)."""
    plan_date = _d(snap.get("plan_date"))
    is_today = plan_date == now.astimezone(BJ).date()
    errs = " ".join(extras.get("errors") or [])
    rows: list[dict[str, str]] = []

    em = extras.get("env_meta") or {}
    if em:
        ok = _d(em.get("for_trade_date")) == plan_date
        rows.append(
            {
                "灯": LIGHT_OK if ok else LIGHT_WARN,
                "块": "环境档机器锚",
                "as_of": f"数据日 {em.get('as_of_date')} · 算于 {_stamp(em.get('computed_at'), now)}",
                "状态": "✅ 服务本计划日" if ok else f"⚠️ 非今日(服务 {em.get('for_trade_date')})",
            }
        )
    else:
        rows.append({"灯": LIGHT_BAD, "块": "环境档机器锚", "as_of": "—", "状态": f"缺 · {EMPTY}"})

    pm = extras.get("plan_meta") or {}
    if snap.get("has_plan") and pm:
        rows.append(
            {
                "灯": LIGHT_OK,
                "块": "作战计划",
                "as_of": f"v{pm.get('version')} · 庭日 {pm.get('court_day')} · 落于 {_stamp(pm.get('updated_at'), now)}",
                "状态": f"✅ {pm.get('recorded_by') or ''}".strip(),
            }
        )
    else:
        rows.append({"灯": LIGHT_BAD, "块": "作战计划", "as_of": "—", "状态": f"缺 · {EMPTY}"})

    st = extras.get("intraday") or {}
    qg_light = LIGHT_NA
    if is_today and now.astimezone(BJ).strftime("%H:%M") >= QUICK_GATE_EXPECT_HHMM:
        last = _dt(st.get("last_at")) if st else None
        stale = _in_session_for_gate(now) and (
            last is None or (now - last).total_seconds() > QUICK_GATE_STALE_MIN * 60
        )
        qg_light = LIGHT_BAD if stale else LIGHT_OK
    elif st:
        qg_light = LIGHT_OK
    rows.append(
        {
            "灯": qg_light,
            "块": "市场亏钱闸盘中读数(5 分钟)",
            "as_of": _stamp(st.get("last_at"), now) if st else "—",
            "状态": ("当日行存在" if st else "无当日行(09:35 起)")
            + (" · 过期 ⇒ 快核按未知拒 AI 买入" if qg_light == LIGHT_BAD else ""),
        }
    )
    am = extras.get("auction_meta") or {}
    late = is_today and now.astimezone(BJ).strftime("%H:%M") >= "09:26"
    rows.append(
        {
            "灯": LIGHT_OK if am else (LIGHT_WARN if late else LIGHT_NA),
            "块": "竞价全景(09:25:40)",
            "as_of": _stamp(am.get("at"), now) if am else "—",
            "状态": "✅ 已出" if am else "未出",
        }
    )
    eqm = extras.get("equity_meta") or {}
    rows.append(
        {
            "灯": LIGHT_OK if eqm.get("prev_date") else LIGHT_BAD,
            "块": "停手线基准(昨收权益)",
            "as_of": str(eqm.get("prev_date") or "—"),
            "状态": "✅" if eqm.get("prev_date") else "缺 ⇒ 停手线判不出",
        }
    )
    hm = extras.get("holdings_meta") or {}
    # 🔴 #1417:灯按持仓格实际印的那个价的龄判(与格同一个函数 `holding_price`)· 门槛按那个价的源(5 分钟读数 15 · 持仓表 20)·
    #    取最旧的那只(一只落后就黄)—— 原先按持仓表最新更新时刻 + 35 分钟判,现价落后 15 ~ 35 分钟灯仍绿
    _rd_all = extras.get("readings") if isinstance(extras.get("readings"), Mapping) else {}
    _shown = [
        holding_price(h, (_rd_all or {}).get(str(h.get("code"))) or {})
        for h in extras.get("holdings") or []
    ]
    _lights = [
        _age_light(
            at,
            now,
            is_today,
            PRICE_SOURCES.get(src, ("", READING_STALE_MIN))[1] or READING_STALE_MIN,
        )
        for _px_, at, src in _shown
    ]
    _oldest = min((at for _px_, at, _s in _shown if at is not None), default=None)
    rows.append(
        {
            "灯": (LIGHT_NA if not hm.get("n") else worst_light(_lights)),
            "块": "持仓现价(格上印的那个价 · 按它自己的源判龄)",
            "as_of": _stamp(_oldest, now) if _oldest else "—",
            "状态": f"{hm.get('n', 0)} 只持仓 · "
            + " / ".join(
                sorted({PRICE_SOURCES.get(s, (s, 0))[0] for _p, _a, s in _shown}) or {"—"}
            ),
        }
    )
    ra = extras.get("readings_at")
    rows.append(
        {
            "灯": LIGHT_BAD
            if "readings" in errs
            else _age_light(ra, now, is_today, READING_STALE_MIN),
            "块": "盘中读数表(现价 · 5 分钟)",
            "as_of": _stamp(ra, now),
            "状态": "读取失败" if "readings" in errs else ("有" if ra else "今日还没有行"),
        }
    )
    # 线表 / 成员表(DEC-338 · W2a 每 5 分钟一拍 · 「线 → 票」读它)—— 读挂与「今天还没有拍」分开写
    sf = extras.get("surface") or {}
    s_err = "surface" in errs
    for blk, at_key in (
        ("线表(line_tick_5min · 5 分钟)", "tick_ts"),
        ("成员表(line_member_tick · 5 分钟)", "member_tick_ts"),
    ):
        at = sf.get(at_key)
        rows.append(
            {
                "灯": LIGHT_BAD if s_err else _age_light(at, now, is_today, READING_STALE_MIN),
                "块": blk,
                "as_of": _stamp(at, now) if at else "—",
                "状态": "读取失败" if s_err else ("有" if at else "今天还没有拍"),
            }
        )
    arr = snap.get("arrivals") or []
    rows.append(
        {
            "灯": LIGHT_NA,
            "块": "到价待判",
            "as_of": _latest_stamp([r.get("fired_at") for r in arr], now),
            "状态": f"今日 {len(arr)} 条" if arr else "今日无",
        }
    )
    dirs = snap.get("directives") or []
    rows.append(
        {
            "灯": LIGHT_NA,
            "块": "指令账",
            "as_of": _latest_stamp([d.get("card_sent_at") for d in dirs], now),
            "状态": f"今日 {len(dirs)} 条" if dirs else "今日无",
        }
    )
    rows.append(
        {
            "灯": LIGHT_OK if extras.get("readonly") == "on" else LIGHT_BAD,
            "块": "面板本次刷新",
            "as_of": now.astimezone(BJ).strftime("%H:%M:%S"),
            "状态": f"只读连接 {extras.get('readonly') or '?'}",
        }
    )
    return rows


# ── 汇总 ─────────────────────────────────────────────────────────────


def panel_card_rows(extras: dict[str, Any]) -> list[dict[str, str]]:
    """「盘中事件」区(DEC-287 G-1 第 ② 档):最新在上 · 时刻 · 族 · 标题(全文在作战台事件流 / alert_history)."""
    return [
        {
            "时刻": _hms(r.get("created_at")),
            "族": str(r.get("alert_key") or "").split(":", 1)[0],
            "标题": str(r.get("title") or "")[:90],
        }
        for r in extras.get("panel_cards") or []
    ]


def directive_state(d: dict[str, Any]) -> str:
    """指令账一行的状态格(纯函数):↩ 执行官撤回(#1017 · 时刻 + 理由)· ↻ 被改挂取代 · 其余「在账」(在不在途看成交状态那一格)."""
    if d.get("withdrawn"):
        at = str(d.get("withdrawn_at") or "")[11:16] or "?"
        reason = scrub_text(d.get("withdraw_reason"), 40) or ""
        return f"↩ 已撤回 {at} · {reason}".rstrip(" ·")
    if d.get("superseded"):
        return "↻ 已被取代"
    return "在账"


# ── 顶条(一行五格)────────────────────────────────────────────────────

_LEVEL_RANK = {"ok": 0, "warn": 1, "unknown": 2, "stop": 3}


def _worst(*levels: Any) -> str:
    ls = [str(x) for x in levels if x]
    return max(ls, key=lambda x: _LEVEL_RANK.get(x, 0)) if ls else "unknown"


def _by_label(cards: Sequence[Mapping[str, str]], label: str) -> Mapping[str, str]:
    return next((c for c in cards if c.get("label") == label), {})


def top_bar(
    gear: Sequence[Mapping[str, str]],
    floors: Sequence[Mapping[str, str]],
    snap: dict[str, Any],
    extras: dict[str, Any],
    fresh: Sequence[Mapping[str, str]],
) -> list[dict[str, str]]:
    """顶条五格(纯函数 · 只拿 `gear_cards` / `floor_cards` / `freshness_rows` 已出的读数重排,不另判):
    环境档(夜 → 有效)· 顺势账预算 / 已用 / 还能装 · 当日盈亏对停手线 · 市场亏钱闸(只管顺势账)· 持仓只数上限 · 组合热度 ·
    数据新鲜度(灯)."""
    night, eff, mach = (
        _by_label(gear, "夜里定档"),
        _by_label(gear, "盘中有效档"),
        _by_label(gear, "机器锚"),
    )
    cap, room = _by_label(gear, ns.TREND_BUDGET_LABEL), _by_label(gear, "顺势账还能装")
    cells: list[dict[str, str]] = []
    if not night or night.get("value") in ("无", "?"):
        if eff and eff.get("value") not in (None, "无", "?"):
            cells.append(
                _card(
                    "环境档 · 机器锚(无计划行)",
                    str(eff.get("value")),
                    str(eff.get("note") or ""),
                    str(eff.get("level") or "warn"),
                )
            )
        else:
            cells.append(
                _card(
                    "环境档",
                    "无档位" if night.get("value") == "无" else "?",
                    str(
                        eff.get("note")
                        or night.get("note")
                        or "无作战计划且机器锚读不到 ⇒ 环境档未知 ⇒ 快核按未知态拒买入"
                    ),
                    "unknown",
                )
            )
    else:
        cells.append(
            _card(
                "环境档 · 夜 → 有效",
                f"{night.get('value')} → {eff.get('value') or '—'}",
                f"机器锚 {mach.get('value') or '—'} · {eff.get('note') or ''}".strip(" ·"),
                _worst(night.get("level"), eff.get("level"), mach.get("level")),
            )
        )
    h2 = extras.get("h2") or {}
    used = h2.get("pos_pct")
    if used is None:
        used = (extras.get("holdings_meta") or {}).get("total_weight")
    resting_buys = sum(
        1
        for d in snap.get("directives") or []
        if d.get("fill_status") == "resting"
        and str(d.get("action") or "") in DESK_BUY_ACTIONS
        and not d.get("withdrawn")
        and not d.get("superseded")
    )
    cells.append(
        _card(
            f"{ns.TREND_BUDGET_LABEL} · 预算 / 已用 / 还能装",
            f"{cap.get('value') or '—'} / {_pct(used)} / {room.get('value') or '—'}",
            f"顺势账:全部持仓 + 在途买入 + 本单 ≤ 预算(DEC-332)· 在途买入 {resting_buys} 笔 · "
            + str(cap.get("note") or ""),
            _worst(cap.get("level"), room.get("level") if room else "ok"),
        )
    )
    day, wk = _by_label(floors, "当日盈亏"), _by_label(floors, "周停手")
    cells.append(
        _card(
            "当日盈亏 · 对停手线",
            str(day.get("short") or day.get("value") or "—"),
            str(wk.get("short") or wk.get("value") or ""),
            _worst(day.get("level"), wk.get("level")),
        )
    )
    lg = _by_label(floors, LOSS_GATE_CARD)
    cells.append(
        _card(
            f"{LOSS_GATE_CARD} · {ns.LOSS_GATE_SCOPE}",
            str(lg.get("value") or "—"),
            str(lg.get("note") or ""),
            str(lg.get("level") or "unknown"),
        )
    )
    cells += newsys_top_cells(snap, extras)
    bad = [r for r in fresh if r.get("灯") == LIGHT_BAD]
    warn = [r for r in fresh if r.get("灯") == LIGHT_WARN]
    if bad:
        value, level = f"{LIGHT_BAD} {len(bad)} 项缺 / 过期", "stop"
    elif warn:
        value, level = f"{LIGHT_WARN} {len(warn)} 项要看", "warn"
    else:
        value, level = f"{LIGHT_OK} 都新鲜", "ok"
    cells.append(
        _card(
            "数据新鲜度",
            value,
            " · ".join(f"{r.get('灯')} {r.get('块')}" for r in [*bad, *warn])
            or "点「明细」看每块读数是哪一刻的",
            level,
        )
    )
    return cells


# ── 现在要看的 ──────────────────────────────────────────────────────────


def _code_name(code: Any, names: dict[str, str]) -> str:
    c = str(code or "")
    return f"{c} {name_of(c, names)}" if c else "—"


def _facts_of(extras: dict[str, Any], row: Mapping[str, Any]) -> dict[str, Any] | None:
    aid = row.get("arrival_id")
    if aid is None or aid == "":
        return None
    try:
        return (extras.get("arrival_facts") or {}).get(int(str(aid)))
    except (TypeError, ValueError):
        return None


def pending_rows(
    snap: dict[str, Any], extras: dict[str, Any], names: dict[str, str], now: datetime
) -> list[dict[str, str]]:
    """到价待判(待执行官裁 / 看窗中)一行一次到价 · 截止早的在上:倒计时 · 票 · 腿 · 到价 · 没裁会怎样."""
    arr = [r for r in snap.get("arrivals") or [] if r.get("status") in PENDING_STATUSES]
    arr.sort(
        key=lambda r: (
            _dt(r.get("watch_until"))
            or _dt(r.get("deadline_at"))
            or datetime.max.replace(tzinfo=BJ)
        )
    )
    out = []
    for r in arr:
        fx = _facts_of(extras, r) or {}
        cat = fx.get("category")
        out.append(
            {
                "倒计时": arrival_status_text(r, now, fx or None),
                "票": _code_name(r.get("code"), names),
                "腿": f"{'买' if r.get('side') == 'buy' else '卖'} · {leg_label(r, fx)}"
                + f" · {_PATH_ZH.get(str(r.get('path')), str(r.get('path') or '—'))}",
                "到价": f"{_px(r.get('fired_price'))} @{_hms(r.get('fired_at'))}",
                "没裁会怎样": default_action(r, cat),
                "_tone": "up" if r.get("side") == "buy" else "down",
            }
        )
    return out


def leg_label(row: Mapping[str, Any], facts: Mapping[str, Any] | None) -> str:
    """到价腿一格:类别(结构止损 · 口径 / 灾难止损 / 复核点 · 到价行 `facts.category`)· 没有类别的旧行 ⇒ 腿类(兑现腿 / 保护腿)."""
    fx = facts or {}
    cat = str(fx.get("category") or "")
    if cat in ns.LEG_KIND_ZH:
        txt = ns.LEG_KIND_ZH[cat]
        if cat == "structure_stop":
            txt += f"({ns.zh_of(ns.STOP_BASIS_ZH, fx.get('stop_basis'))})"
        return txt
    return str(_LEG_ZH.get(str(row.get("leg_kind")), str(row.get("leg_kind") or "腿")))


def auto_sell_rows(
    snap: dict[str, Any], extras: dict[str, Any], names: dict[str, str], now: datetime
) -> list[dict[str, str]]:
    """刚发生的机器代卖(卖出腿到价执行官没裁 ⇒ 机器照腿代卖 · 2026-11-12 起)· 新的在上:
    到价行 `facts.auto_sell`(代卖结果)⋈ 指令账 `task_id='desk_unruled_auto_sell'` 那条(代卖价 · 股数 · 挂着还是已成交)."""
    day = _d(snap.get("plan_date")) or now.astimezone(BJ).date()
    dx = extras.get("directive_extra") or {}
    led = extras.get("ledger") or {}
    dirs = {
        str(d.get("decision_id") or ""): d
        for d in snap.get("directives") or []
        if str(d.get("task_id") or "") == UNRULED_SELL_TASK
    }
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _row(a: Mapping[str, Any] | None, au: Mapping[str, Any] | None, d: Any) -> dict[str, Any]:
        dv = directive_view(d, dx.get(str(d.get("decision_id"))), day) if d else None
        created = _dt((dx.get(str(d.get("decision_id"))) or {}).get("created_at")) if d else None
        at = _dt((au or {}).get("at")) or created or _dt((a or {}).get("fired_at"))
        code = (a or {}).get("code") or (dv or {}).get("code")
        shares = (dv or {}).get("shares")
        if shares is None:
            shares = _num((au or {}).get("shares"))
        px = (
            (dv or {}).get("fill_price")
            or (dv or {}).get("price")
            or _num((a or {}).get("fired_price"))
        )
        st = str((au or {}).get("status") or "")
        if dv:
            state = fill_text(
                {**dv, "auto_sell": False},
                (led.get(str(d.get("decision_id"))) or {}).get("first_fill_at"),
            )
        else:
            state = _auto_sell_state(au)
            note = scrub_text((au or {}).get("note"), 80)
            if note and st not in ("filled", "resting"):
                state += f"({note})"
        if st in ("filled", "resting"):
            # 台账 #1174 D10:已成交 / 挂单中的行也印代卖那句(「先撤到不了价的挂单 N 张 · 撤单余 N 股现在没有挂单」只写在这里)
            full = scrub_text((au or {}).get("note"), 240)
            if full:
                state += "\n" + full
        leg = ""
        if a:
            leg = f"{_LEG_ZH.get(str(a.get('leg_kind')), str(a.get('leg_kind') or '腿'))} 到价 {_px(a.get('fired_price'))} @{_hms(a.get('fired_at'))}"
        return {
            "时刻": at.astimezone(BJ).strftime("%H:%M:%S") if at else "—",
            "票": _code_name(code, names),
            "哪条腿": leg or "—(指令账里有 · 到价行没对上)",
            "代卖": f"卖 {_shares_txt(shares)} @{_px(px)}",
            "挂着还是已成交": state,
            "_tone": "down",
            "_sort": at.isoformat() if at else "",
        }

    for a in snap.get("arrivals") or []:
        fx = _facts_of(extras, a) or {}
        au = fx.get("auto_sell")
        au = _jsonish(au) if isinstance(au, str) else au
        if not isinstance(au, dict) or not au.get("status"):
            continue
        did8 = str(au.get("did") or "")[:8]
        d = next((v for k, v in dirs.items() if did8 and k.startswith(did8)), None)
        if d is not None:
            seen.add(str(d.get("decision_id")))
        rows.append(_row(a, au, d))
    for k, d in dirs.items():
        if k not in seen:
            rows.append(_row(None, None, d))
    rows.sort(key=lambda r: r["_sort"], reverse=True)
    for r in rows:
        r.pop("_sort", None)
    return rows


def _withdrew_remainder(au: Mapping[str, Any]) -> tuple[int, list[Mapping[str, Any]]]:
    """facts.auto_sell.withdrew_remainder → (余多少股没有挂单, 被撤的单)· 键缺 / 形状不认 ⇒ (0, [])(旧行照旧 · 不报错).

    写方 desk_fill.auto_sell_unruled(钱的路径低项 M2b):withdrew_remainder = {shares, orders: [{did, shares, limit,
    hard_clause}], limits} · 被撤的单另在 withdrawn(同形)· 只写了股数(数字)也认。"""
    raw = au.get("withdrew_remainder")
    orders: Any = None
    if isinstance(raw, Mapping):
        sh = _num(raw.get("shares"))
        orders = raw.get("orders")
    else:
        sh = _num(raw)
    if not isinstance(orders, list):
        orders = au.get("withdrawn") if isinstance(au.get("withdrawn"), list) else []
    rem = int(round(sh)) if sh is not None and sh > 0 else 0
    return rem, [o for o in orders if isinstance(o, Mapping)]


def withdrew_rows(
    snap: dict[str, Any], extras: dict[str, Any], names: dict[str, str], now: datetime
) -> list[dict[str, str]]:
    """机器代卖撤了在途卖单让路、撤掉的股数没用完 ⇒ 余下的股数现在没有任何挂单(机器不重挂 · 只叫醒执行官)·
    一次代卖一行:哪只 · 哪张单被撤(指令号 · 股数 · 原限价 · 是不是硬条款单)· 余多少股没有挂单 · 原限价。

    列到什么时候:执行官对这只票在代卖之后又发了卖出指令(不是机器代卖 · 没撤回 · 没被取代)⇒ 视为已重挂、不再列;
    否则一直列到收盘(此刻 ≥ 15:00 不再列)。读不到这些键(旧行)⇒ 不列、不报错(台账 #1174 D10)。"""
    if now.astimezone(BJ).time() >= time(15, 0):
        return []
    dx = extras.get("directive_extra") or {}
    later_sells: dict[str, list[datetime]] = {}
    for d in snap.get("directives") or []:
        if (
            str(d.get("action") or "") in DESK_BUY_ACTIONS
            or str(d.get("task_id") or "") == UNRULED_SELL_TASK
            or d.get("withdrawn")
            or d.get("superseded")
        ):
            continue
        made = _dt((dx.get(str(d.get("decision_id"))) or {}).get("created_at")) or _dt(
            d.get("card_sent_at")
        )
        if made is not None:
            later_sells.setdefault(str(d.get("code") or ""), []).append(made)
    out: list[dict[str, Any]] = []
    for a in snap.get("arrivals") or []:
        fx = _facts_of(extras, a) or {}
        au = fx.get("auto_sell")
        au = _jsonish(au) if isinstance(au, str) else au
        if not isinstance(au, Mapping):
            continue
        rem, orders = _withdrew_remainder(au)
        if rem <= 0:
            continue
        code = str(a.get("code") or "")
        at = _dt(au.get("at")) or _dt(a.get("fired_at"))
        if at is not None and any(t > at for t in later_sells.get(code, [])):
            continue  # 执行官已重挂
        cut = [
            f"{str(o.get('did') or '')[:8] or '?'} · {_shares_txt(o.get('shares'))} · 限价 {_px(o.get('limit'))}"
            + (" · 硬条款单" if o.get("hard_clause") else "")
            for o in orders
        ]
        limits = [_px(o.get("limit")) for o in orders if o.get("limit") is not None]
        out.append(
            {
                "票": _code_name(code, names),
                "被撤的单": ";".join(cut) or "—(撤单明细没写)",
                "余多少股没有挂单": f"{rem:,} 股",
                "原限价": " / ".join(limits) or "—",
                "代卖": f"{at.astimezone(BJ).strftime('%H:%M:%S') if at else '—'} · 卖 {_shares_txt(au.get('shares'))}"
                + f" · {_auto_sell_state(au)}",
                "_tone": "warn",
                "_sort": at.isoformat() if at else "",
            }
        )
    out.sort(key=lambda r: r["_sort"], reverse=True)
    for r in out:
        r.pop("_sort", None)
    return out


def rehand_rows(
    snap: dict[str, Any], extras: dict[str, Any], names: dict[str, str], now: datetime
) -> list[dict[str, str]]:
    """保护腿裁「暂不卖」、还没再交也没停止再交的到价 ⇒ 几点起仍在线下将再交(时刻由 `arrival_status_text` 同一处算)."""
    out: list[dict[str, str]] = []
    for a in snap.get("arrivals") or []:
        fx = _facts_of(extras, a) or {}
        if (
            a.get("status") == "ai_resolved"
            and str(a.get("verdict") or "") == "hold"
            and a.get("leg_kind") == "protect"
            and not fx.get("rehanded_to")
            and not fx.get("rehand_stop")
        ):
            out.append(
                {
                    "票": _code_name(a.get("code"), names),
                    "腿": f"保护腿 到价 {_px(a.get('fired_price'))} @{_hms(a.get('fired_at'))}",
                    "裁暂不卖": _hms(a.get("verdict_at")),
                    "接下来": arrival_status_text(a, now, fx),
                    "_tone": "warn",
                }
            )
    return out


# ── 线 → 票 ───────────────────────────────────────────────────────────


def _arrow(pct: float | None) -> str:
    if pct is None:
        return ""
    return "▲" if pct > 0 else ("▼" if pct < 0 else "")


def _stop_dist(stop: Any, px: Any) -> str:
    s, p = _num(stop), _num(px)
    if s is None or p is None or p <= 0:
        return ""
    return f"(距 {(s / p - 1.0) * 100:+.1f}%)"


#: 可买性 → 行色(红 = 封死买不到 · 蓝 = 开着 / 回封窗可挂 · 绿 = 跌停 · 灰 = 停牌 / 判不出)
_BUY_TONE: dict[str, str] = {
    "sealed": "up",
    "open": "watch",
    "reseal_window": "watch",
    "limit_down": "down",
}
#: 线状态 → 框头芯片色(待分流 / 派发确认 = 底线会拦新买)
_STATE_CHIP_TONE: dict[str, str] = {
    "ok": "up",
    "pending_split": "unknown",
    "distribute_confirmed": "unknown",
    "unknown": "unknown",
}


def conclusion_text(c: Mapping[str, Any] | None) -> str:
    """执行官最新结论一格(`lines.conclusion_text` · 两屏同一句)."""
    from src.desk_panel.lines import conclusion_text as _ct

    return _ct(c)


def line_groups(surf: Mapping[str, Any]) -> list[dict[str, Any]]:
    """主体「线 → 票」(纯函数):`lines.surface_view` 的结构(作战台终稿网页 B 块同一个推导)→ 面板一线一框.

    框头 = 几家封 · 几家炸 · 近 15 分钟新增封板 · 线状态 · 龙头 · 夜里判断栏有没有、怎么说;框内 = 成员表那一拍的全部成员,按角色序(不截断)。"""
    out: list[dict[str, Any]] = []
    for g in surf.get("groups") or []:
        head = [
            ("封板", g["sealed"], "up"),
            ("炸板", g["broken"], ""),
            ("近 15 分钟新增封板", g["new15"], ""),
            ("线状态", g["state"], _STATE_CHIP_TONE.get(str(g.get("state_key")), "")),
            ("龙头", g["leader"], ""),
            ("执行官最新结论", conclusion_text(g.get("desk")), "watch" if g.get("desk") else "mut"),
        ]
        rows = [_member_row(m) for m in g.get("members") or []]
        out.append(
            {
                "kind": "line",
                "title": str(g.get("name") or "—"),
                "sub": " · ".join(
                    x for x in (g.get("why"), g.get("line_key"), f"@{g.get('tick') or '—'}") if x
                ),
                "head": head,
                "note": "夜里判断栏:" + str((g.get("judgement") or {}).get("text") or "夜里判断缺"),
                "rows": rows,
                "empty": g.get("members_empty") or "成员表这一拍没有这条线的票",
            }
        )
    orphans = surf.get("orphans") or []
    if orphans:
        out.append(
            {
                "kind": "orphan",
                "title": "持仓 / 点名的票 · 所在线不在上面",
                "sub": f"成员表 @{surf.get('member_tick') or '—'}",
                "head": [],
                "note": "",
                "rows": [_member_row(m) for m in orphans],
                "empty": "—",
            }
        )
    return out


def _member_row(m: Mapping[str, Any]) -> dict[str, Any]:
    """成员一行:列与表头都出自 `lines.MEMBER_COLUMNS`(网页 B 块同一份 · 角色 · 票 · 涨幅与可买性 · 三个距离 · 形态 ·
    机器算的股数上限与生效止损 · 所属线(裁定 / 推断)· 执行官最新结论与夜里票卡)."""
    from src.desk_panel.lines import MEMBER_HEAD, member_cells

    row: dict[str, Any] = {
        h: main + (f"{sep}{sub}" if sub else "")
        for h, (main, sub, sep) in zip(MEMBER_HEAD, member_cells(m), strict=True)
    }
    row["_tone"] = _BUY_TONE.get(str(m.get("buy_key") or ""), "mut")
    return row


def line_groups_empty_text(surf: Mapping[str, Any] | None) -> str:
    """「线 → 票」整块空的那一句(没有任何线表行 ⇒ 写明还没出第一拍 · 读挂 ⇒ 写明读不到)."""
    if not surf:
        return "线表 / 成员表读不到(补充读数失败 · 不等于没有线)"
    return str(surf.get("empty") or "今天线表有拍,但最强的线与持仓所在线都没有行")


# ── 持仓 ──────────────────────────────────────────────────────────────


def _money_signed(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{_arrow(v)}{v:+,.0f}"


#: 回看模式下持仓的今日涨跌 / 当日浮盈(此刻的持仓 × 那天的价 = 两天的数混用 ⇒ 不算)
REVIEW_NO_DAY_PNL = "—(回看模式不算当日盈亏)"


def position_rows(
    snap: dict[str, Any], extras: dict[str, Any], names: dict[str, str], now: datetime
) -> list[dict[str, str]]:
    """持仓每仓一行(纯函数):股数 · 成本 · 现价 · 今日 · 当日浮盈 · 累计浮盈 · 两种止损(距离)· 复核点 / 下一个卖出位 · 在途卖单 ·
    持有期读数 · 次日预期表三支此刻判到哪.

    现价 = 盘中读数表(5 分钟)与持仓表现价取新的;当日浮盈 = 股数 ×(现价 − 昨收)—— 今天有买入的仓按成交才拆得开,
    面板不拆(印「—」写明);两种止损 = 卖出侧活腿按类别分(`newsys.sell_leg_buckets` · 类别只经 `arrival_router.arrival_category`):
    结构止损(口径 · 生效日)· 灾难止损(盘中一碰 · 生效日)· 生效日晚于今天的标「次一交易日才生效」;两种都没有 ⇒ 别的跌破腿
    (保护位)· 再没有 ⇒ 剧本止损;复核点 = 卖出 above 腿里类别是复核点的(没有 ⇒ 现价之上最近的突破卖出腿 · 再没有 ⇒ 剧本卖出纪律第一句);
    持有期读数 = `holding_readings_tick` 每仓最新一拍(包 C);次日预期 = `expect_settlement.expects_for`(剧本优先)⋈ 当天结算
    `holding_expect_settlement`;恐慌半仓(此刻版账户卡 `account.panic_half`)另起一行写明。

    🔴 回看(`extras.review` · URL `?day=`):持仓与持仓表现价是**此刻**的,读数表价 / 昨收是**那天**的 —— 两天的数不混:
    现价只用持仓表现价,今日涨跌与当日浮盈印「—(回看模式不算当日盈亏)」。"""
    review = bool(extras.get("review"))
    day = _d(snap.get("plan_date")) or now.astimezone(BJ).date()
    readings = {} if review else (extras.get("readings") or {})
    prevs = {} if review else (extras.get("prev_close") or {})
    scripts = {str(h.get("code")): h for h in snap.get("holdings_scripts") or []}
    legs: dict[str, list[dict[str, Any]]] = {}
    for lg in extras.get("sell_legs") or []:
        legs.setdefault(str(lg.get("code")), []).append(lg)
    dx = extras.get("directive_extra") or {}
    hold_rd = extras.get("hold_readings")
    expects = extras.get("expects")
    settles: dict[str, list[dict[str, Any]]] = {}
    for x in extras.get("expect_settle") or []:
        settles.setdefault(str(x.get("code")), []).append(x)
    ph, _ph_why = ns.panic_half_of(extras.get("account_now") or {})
    panic_codes = {str(x.get("code")) for x in ph or []}
    rows: list[dict[str, Any]] = []
    for h in extras.get("holdings") or []:
        c = str(h.get("code") or "")
        rd = readings.get(c) or {}
        qty = _num(h.get("qty"))
        cost = _num(h.get("cost"))
        px, px_at, px_src = holding_price(h, rd)
        prev = _num(rd.get("prev_close"))
        if prev is None:
            prev = _num((prevs.get(c) or {}).get("close"))
        day_pct = _num(rd.get("pct"))
        if day_pct is None and px is not None and prev:
            day_pct = (px / prev - 1.0) * 100.0
        bought_today = _d(h.get("last_buy_date")) == day
        if review:
            day_pnl = REVIEW_NO_DAY_PNL
        elif bought_today:
            day_pnl = "—(今天有买入 · 按成交才拆得开 · 看作战台看板持仓今日)"
        elif qty is not None and px is not None and prev is not None:
            day_pnl = _money_signed(qty * (px - prev))
        else:
            day_pnl = "—(昨收或现价缺)"
        if qty is not None and px is not None and cost:
            cum = f"{_money_signed(qty * (px - cost))}({(px / cost - 1.0) * 100:+.2f}%)"
        else:
            cum = "—(成本或现价缺)"
        below = [
            lg
            for lg in legs.get(c, [])
            if str(lg.get("trigger_type") or "") in ("below", "close_below")
        ]
        above = [
            lg
            for lg in legs.get(c, [])
            if str(lg.get("trigger_type") or "") in ("above", "close_above")
        ]
        bk = ns.sell_leg_buckets(legs.get(c, []))
        st_leg, ds_leg = bk["structure"], bk["disaster"]
        oth = [dict(o) for o in bk["others"]]
        below_o = [lg for lg in below if dict(lg) in oth]
        stop_leg = max(below_o, key=lambda lg: _num(lg.get("value")) or 0.0) if below_o else None
        sc = scripts.get(c) or {}
        if st_leg or ds_leg:
            stop = ns.stops_text(st_leg, ds_leg, today=day)
            dists = [
                f"{zh} {_stop_dist(x['px'], px)}"
                for zh, x in (("距结构", st_leg), ("距灾难", ds_leg))
                if x and _stop_dist(x["px"], px)
            ]
            if dists:
                stop += "\n" + " · ".join(d.replace("(距 ", "").rstrip(")") for d in dists)
            if stop_leg is not None:
                src = "保护位" if stop_leg.get("armed_by") == "position_guard" else "别的跌破腿"
                stop += f"\n另有{src} {_px(stop_leg.get('value'))}{_stop_dist(stop_leg.get('value'), px)}"
        elif stop_leg is not None:
            src = "保护位" if stop_leg.get("armed_by") == "position_guard" else "腿"
            stop = (
                f"{_px(stop_leg.get('value'))}({src}){_stop_dist(stop_leg.get('value'), px)}"
                "\n两种止损腿都没有(结构止损 / 灾难止损 · 08:50 按剧本 / 指令补挂)"
            )
        elif sc.get("stop") is not None:
            stop = (
                f"{_px(sc.get('stop'))}(剧本){_stop_dist(sc.get('stop'), px)}"
                "\n两种止损腿都没有(08:50 按剧本 / 指令补挂)"
            )
        else:
            stop = "—(两种止损腿与剧本止损都没有)"
        if bk["review"] is not None:
            v = _num(bk["review"])
            dist = f"(距 {(v / px - 1.0) * 100:+.1f}%)" if v and px else ""
            nxt = (
                f"复核点 {_px(v)}{dist} · {ns.effective_note(bk.get('review_effective_from'), day)}"
                "\n到了必答重判 · 没裁兜底卖持仓的三分之一"
            )
        else:
            above_o = [lg for lg in above if dict(lg) in oth]
            ups = [lg for lg in above_o if px is None or (_num(lg.get("value")) or 0.0) > px]
            nxt_leg = min(ups, key=lambda lg: _num(lg.get("value")) or 0.0) if ups else None
            if nxt_leg is not None:
                v = _num(nxt_leg.get("value"))
                dist = f"(距 {(v / px - 1.0) * 100:+.1f}%)" if v and px else ""
                nxt = f"{_px(v)} 突破卖出腿{dist}"
            else:
                sp = texts(sc.get("sell_plan"), 120)
                nxt = f"剧本:{sp[0]}" if sp else "—(没有活的卖出腿 · 剧本没写)"
        resting = []
        for d in snap.get("directives") or []:
            if str(d.get("code") or "") != c or d.get("fill_status") != "resting":
                continue
            if (
                str(d.get("action") or "") in DESK_BUY_ACTIONS
                or d.get("withdrawn")
                or d.get("superseded")
            ):
                continue
            dv = directive_view(d, dx.get(str(d.get("decision_id"))), day)
            resting.append(
                f"{dv['action_label']} {_shares_txt(dv.get('shares'))} @{_px(dv.get('price'))}"
                + ("(机器代卖)" if dv.get("auto_sell") else "")
                + (f"(挂着:{dv['fill_rest_reason']})" if dv.get("fill_rest_reason") else "")
            )
        rows.append(
            {
                "票": _code_name(c, names)
                + (f"\n🧯 {ns.PANIC_POSITION_NOTE}" if c in panic_codes else ""),
                "股数": _shares_txt(qty),
                "成本": _px(cost),
                "现价": f"{_px(px)}\n{price_age_text(px_at, px_src, now)}",
                "今日": REVIEW_NO_DAY_PNL
                if review
                else ("—" if day_pct is None else f"{_arrow(day_pct)}{day_pct:+.2f}%"),
                "当日浮盈": day_pnl,
                "累计浮盈": cum,
                "两种止损(距离)": stop,
                "复核点 / 下一个卖出位": nxt,
                "在途卖单": ";".join(resting) or "无",
                "持有期读数": hold_reading_text(hold_rd, c),
                "我的篮子 · 这一笔": basket_text(c, hold_rd, extras.get("ruler_open")),
                "次日预期 · 此刻": "\n".join(
                    expect_now_lines(
                        (expects or {}).get(c) if isinstance(expects, Mapping) else None,
                        settles.get(c) or [],
                        expects is not None,
                    )
                ),
                "明日预期表": next_expect_text(extras.get("expects_next"), c),
                "_tone": "up" if (day_pct or 0) > 0 else ("down" if (day_pct or 0) < 0 else ""),
            }
        )
    return rows


#: 持有期读数里同伴的口径(`holding_readings_tick.peer_basis`)
_PEER_BASIS_ZH = {"same_role": "同角色", "line": "全线(同角色不足 3 只)"}
#: 大单方向
_BIG_DIR_ZH = {
    "buy": "大单净买",
    "sell": "大单净卖",
    "flat": "大单持平",
    "in": "大单净流入",
    "out": "大单净流出",
}
#: 结算时点(`holding_expect_settlement.check_point`)
_CHECK_POINT_ZH = {"auction": "竞价后", "10:00": "10:00", "night": "夜里定格"}
_VERDICT_ZH = {"met": "成立", "not_met": "不成立", "unknown": "判不出"}


def hold_reading_text(rd_all: Any, code: str) -> str:
    """持有期读数一格(包 C `holding_readings_tick` 最新一拍 · 纯函数):相对同伴 · 相对宽基 · 均价上方占比 · 自高点回撤 · 大单方向 ·
    该强不强连续拍 · 线状态 · 那一拍时刻;整项读不到 / 这只没有行 ⇒ 写明缺什么."""
    if rd_all is None:
        return "—(持有期读数读不到 · holding_readings_tick)"
    r = rd_all.get(code) if isinstance(rd_all, Mapping) else None
    if not r:
        return "—(这一只今天还没有持有期读数 · 分钟盯盘出线表新拍才写)"

    def pp(v: Any) -> str:
        x = _num(v)
        return "—" if x is None else f"{x:+.2f} 个点"

    def pc(v: Any) -> str:
        x = _num(v)
        return "—" if x is None else f"{x:+.2f}%"

    av = _num(r.get("above_vwap_share"))
    bits = [
        f"@{_hms(r.get('tick_ts'))[:5] or '—'}",
        f"相对{_PEER_BASIS_ZH.get(str(r.get('peer_basis') or ''), '同伴')} {pp(r.get('rel_peer_pct'))}"
        f"(同伴中位 {pc(r.get('peer_median_pct'))} · {r.get('peer_n') if r.get('peer_n') is not None else '—'} 只)",
        f"相对宽基 {pp(r.get('rel_index_pct'))}",
        f"均价上方 {'—' if av is None else f'{av * 100:.0f}%'}",
        f"自高点回撤 {pc(r.get('drawdown_from_high_pct'))}",
        _BIG_DIR_ZH.get(str(r.get("big_order_dir") or ""), f"大单 {r.get('big_order_dir') or '—'}"),
    ]
    streak = r.get("underperform_streak")
    if streak:
        bits.append(f"⚠️ 该强不强连续 {streak} 拍")
    if r.get("line_state"):
        bits.append(f"线 {ns.zh_of(ns.OBJ_STATE_ZH, r.get('line_state'))}")
    return " · ".join(bits)


def expect_now_lines(
    exp: Mapping[str, Any] | None, settled: Sequence[Mapping[str, Any]], read_ok: bool = True
) -> list[str]:
    """次日预期表三支此刻判到哪(纯函数):每支一句(`newsys.expect_lines`)+ 最近一次结算(竞价后 / 10:00 / 夜里定格 · 成立 / 不成立 / 判不出)·
    读不到 / 没有预期表 ⇒ 写明."""
    if not read_ok:
        return ["—(次日预期表读不到)"]
    if not exp:
        return ["—(今天没有这只的预期表 · 剧本没写 expect · 成交钩子也没存)"]
    lines = ns.expect_lines(exp.get("expect"), exp.get("compiled"))
    last: dict[str, Mapping[str, Any]] = {}
    for sx in settled:
        last[str(sx.get("branch"))] = sx
    out = []
    for b, ln in zip(ns.EXPECT_BRANCHES, lines, strict=False):
        x = last.get(b)
        tag = (
            f" ⇒ {_CHECK_POINT_ZH.get(str(x.get('check_point')), x.get('check_point'))} {_VERDICT_ZH.get(str(x.get('verdict')), x.get('verdict'))}"
            if x
            else " ⇒ 还没结算"
        )
        out.append(ln + tag)
    src = {"battle_plan": "剧本", "fill": "成交钩子第一版"}.get(
        str(exp.get("source") or ""), exp.get("source") or "—"
    )
    return [*out, f"(来源 {src})"]


# ── 派工单 F2-2(DEC-341 · 2026-11-27)· 新系统几块(纯函数)──────────────────────────────────

#: 场次
_SESSION_ZH = {"am": "上午场", "pm": "下午场"}
#: 今天的叫醒事件 → 中文(`line_pulse` 名单 · 包 B2 · 包 C · 包 D)
WAKE_EVENT_ZH: dict[str, str] = {
    "catalyst_hit": "盘中硬催化(事件账)",
    "no_new_low": "回落守住",
    "research_ignition": "观察腿到价",
    "condition_met": "登记条件成立",
    "initiative_point": "主动出手时点",
    "panic_grid": "恐慌格成立",
    "panic_topup": "恐慌半仓补不补",
    "holding_structure_broken": "持仓已破结构位(当天买入 · 只读数)",
    "holding_underperform": "持仓该强不强",
    "holding_positive": "持仓正面事件",
    "holding_expect_miss": "持仓次日预期不及",
    "state_rejudge": "状态重判",
    "line_state_initial": "机器初判派发确认 · 模型没裁",
    "review_point": "复核点到了",
    "seesaw_flip": "跷跷板大翻转",
}
#: B2 第二段才有写方的事件(面板先排好版 · 没有行时写明「未建」· 不自己算)
WAKE_PENDING_B2: dict[str, str] = {
    "no_new_low": "回落守住(`tactic_events` · 成员表 `form_no_new_low`)",
    "reseal_window": "回封窗(`tactic_events` · 成员表 `form_reseal`)",
    "initiative_point": "主动出手时点叫醒(`desk_wake_points` · 前缀 init#)",
    "state_rejudge": "状态重判(`object_wakes` · 读 `object_rejudge_facts`)",
    "line_state_initial": "机器初判派发确认模型没裁(`object_wakes`)",
    "review_point": "线卡坏条件 / 票卡复核点到了(`object_wakes`)",
    "seesaw_flip": "跷跷板大翻转(`object_wakes` · 门槛 `rolling_thresholds`)",
}


def _block_missing(v: Any) -> str | None:
    """快照里包 D 那几块读失败时是 `{missing, note}`(`battle_plan.desk_d_blocks`)⇒ 一句原因;正常 ⇒ None."""
    if isinstance(v, Mapping) and v.get("missing") and "has_playbook" not in v and "items" not in v:
        return str(v.get("note") or v.get("missing"))
    return None


def newsys_top_cells(snap: dict[str, Any], extras: dict[str, Any]) -> list[dict[str, str]]:
    """顶条新加两格(纯函数):持仓只数上限(动态 · 快核回执优先 · 没有 ⇒ `position_sizing.max_holdings_actual` 现算 · 实际平均仓位)· 组合热度(此刻版账户卡
    `account.portfolio_heat` · 只印不拦)."""
    from src.desk_panel.lines import cell_text

    out: list[dict[str, str]] = []
    hc = extras.get("holdings_cap")
    n_now = (extras.get("holdings_meta") or {}).get("n")
    if isinstance(hc, Mapping) and hc.get("n") is not None:
        src = (
            "快核回执"
            if hc.get("source") == "quick_check"
            else "现算(同一个纯函数 max_holdings_actual)"
        )
        note = f"{hc.get('line') or ''} · 出处 {src}"
        if hc.get("week_stop"):
            note += " · ⛔ 周停手触发 ⇒ 快核按降一档核(以快核回执为准)"
        full = n_now is not None and int(n_now) >= int(hc["n"])
        out.append(
            _card(
                "持仓只数上限",
                f"现 {n_now if n_now is not None else '—'} 只 / 上限 {hc['n']} 只",
                note.strip(" ·"),
                "warn" if full else "ok",
            )
        )
    else:
        # 现算读不到(有持仓市值与成本都读不到)⇒ 照登那一句「读不到 · 记缺」(评审 12-04 S-6)· 连现算都没成 ⇒ 原句
        why = (
            str(hc.get("line"))
            if isinstance(hc, Mapping) and hc.get("line")
            else "读不到(快核回执没有 · 现算也没成)"
        )
        out.append(_card("持仓只数上限", "—", why, "unknown"))
    cells = extras.get("account_now")
    c = (cells or {}).get("account.portfolio_heat") if isinstance(cells, Mapping) else None
    if isinstance(c, Mapping) and c.get("v") is not None:
        v = _num(c.get("v"))
        out.append(
            _card(
                "组合热度",
                "—" if v is None else f"{v * 100:.2f}%",
                f"全部持仓都打到灾难止损一共亏权益几成 · 只印不拦 · {c.get('basis') or c.get('note') or ''}".strip(
                    " ·"
                ),
                "ok",
            )
        )
    else:
        why = (
            cell_text(c)
            if isinstance(c, Mapping)
            else ("此刻版账户卡读不到" if cells is None else "账户卡没有这一格")
        )
        out.append(_card("组合热度", "—", why, "unknown"))
    return out


def initiative_due_rows(extras: dict[str, Any]) -> list[dict[str, str]]:
    """到点没答的主动出手时点(包 D `desk_initiative.unanswered` · 时点 ≤ 此刻 · 没答)· 读不到 ⇒ 一行写明(不是没有)."""
    un = extras.get("initiative_unanswered")
    if not isinstance(un, Mapping):
        return [
            {
                "时点": "—",
                "场次": "—",
                "状态": "读不到(desk_initiative.unanswered)· 不等于都答了",
                "_tone": "unknown",
            }
        ]
    return [
        {
            "时点": str(pt),
            "场次": _SESSION_ZH.get(str(sess), str(sess)),
            "状态": "⏰ 到点没答 · 三本账各答一只此刻最值得买的(没有就写缺哪条读数)· 答法 desk_act(op='initiative_answer')",
            "_tone": "warn",
        }
        for sess in ("am", "pm")
        for pt in un.get(sess) or []
    ]


def _cond_target(c: Mapping[str, Any], names: Mapping[str, str] | None = None) -> str:
    """登记条件 / 提示的对象 → 票印「码 名」(名从库里核 · `extras.names`)· 线 / 簇 / 板块印「名(种类)」."""
    t = c.get("target") or {}
    key = t.get("key") if isinstance(t, Mapping) else t
    if ns.obj_kind(key) == "stock":
        return _code_name(key, dict(names or {}))
    return ns.obj_label(key)


def condition_rows(
    snap: dict[str, Any], names: Mapping[str, str] | None = None, *, only_met: bool = False
) -> list[dict[str, str]]:
    """登记的条件(包 D `desk_conditions.of_day` · 快照 `conditions`)逐条:原话 · 对象 · 条件 · 有效到 · 状态与成立时刻 ·
    `only_met` ⇒ 只留已成立的(「刚成立的登记条件」· 新的在上)."""
    conds = snap.get("conditions")
    miss = _block_missing(conds)
    if miss:
        return [{"状态": f"登记条件读不到({miss})· 不等于没有", "_tone": "unknown"}]
    st_zh = {"active": "盯着", "met": "✅ 成立", "expired": "⌛ 过期", "cancelled": "↩ 撤了"}
    rows = []
    for c in conds or []:
        if not isinstance(c, Mapping):
            continue
        if only_met and c.get("status") != "met":
            continue
        rows.append(
            {
                "成立": _hms(c.get("met_at"))[:5] if c.get("met_at") else "—",
                "对象": _cond_target(c, names),
                "条件": str(c.get("text") or f"{c.get('metric')} {c.get('op')} {c.get('value')}"),
                "原话": scrub_text(c.get("words"), 80) or "—",
                "要答": scrub_text(c.get("on_met"), 60) or "—",
                "有效到 · 状态": f"{c.get('valid_until') or '—'} · {st_zh.get(str(c.get('status')), str(c.get('status') or '—'))}",
                "来源": {
                    "register": "登记",
                    "initiative": "主动出手",
                    "pass": "放过时写的 buy_if",
                }.get(str(c.get("source") or ""), str(c.get("source") or "—")),
                "_tone": "warn"
                if c.get("status") == "met"
                else ("mut" if c.get("status") in ("expired", "cancelled") else ""),
                "_sort": str(c.get("met_at") or c.get("created_at") or ""),
            }
        )
    rows.sort(key=lambda r: r["_sort"], reverse=only_met)
    for r in rows:
        r.pop("_sort", None)
    return rows


def answer_rows(snap: dict[str, Any]) -> list[dict[str, str]]:
    """主动出手答了什么(包 D `desk_initiative.answers_of` · 快照 `initiative`)· 一个时点三本账各一行:票 · 买 / 等 · 用哪一档 · 为什么 / 缺哪条读数."""
    ans = snap.get("initiative")
    miss = _block_missing(ans)
    if miss:
        return [{"时点": "—", "内容": f"主动出手答法读不到({miss})", "_tone": "unknown"}]
    rows = []
    for a in ans or []:
        if not isinstance(a, Mapping):
            continue
        for pk in _jsonish(a.get("picks")) or []:
            if not isinstance(pk, Mapping):
                continue
            code = pk.get("code")
            rows.append(
                {
                    "时点": f"{a.get('point')} · {_SESSION_ZH.get(str(a.get('session')), a.get('session') or '—')}"
                    + (f" · 第 {a.get('revision')} 版" if (a.get("revision") or 1) > 1 else ""),
                    "账": f"{ns.zh_of(ns.BOOK_ZH, pk.get('book'))}账",
                    "票": str(code) if code else "没有(缺读数)",
                    "买 / 等": {"buy": "买", "wait": "等(写成条件)"}.get(
                        str(pk.get("act") or ""), str(pk.get("act") or "—")
                    ),
                    "用哪一档": ns.zh_of(ns.CONVICTION_ZH, pk.get("conviction")) if code else "—",
                    "为什么 / 缺哪条读数": scrub_text(pk.get("why"), 100)
                    or scrub_text(pk.get("missing_reading"), 80)
                    or "—",
                }
            )
    return rows


def hint_rows(snap: dict[str, Any], names: Mapping[str, str] | None = None) -> list[dict[str, str]]:
    """用户的提示(包 D `user_hints.active_targets`)逐条:时刻 · 对象 · 原话 · 之后怎样(记分等 E2 第二段 · 未建)."""
    hs = snap.get("user_hints")
    miss = _block_missing(hs)
    if miss:
        return [{"时刻": "—", "原话": f"用户提示读不到({miss})", "_tone": "unknown"}]
    return [
        {
            "时刻": str(h.get("at") or "—"),
            "对象": _cond_target(h, names),
            "原话": scrub_text(h.get("words"), 120) or "—",
            "之后怎样": f"{ns.NOT_BUILT}(提示之后的走势记分等 E2 第二段)",
        }
        for h in hs or []
        if isinstance(h, Mapping)
    ]


def disposal_rows(snap: dict[str, Any], extras: dict[str, Any]) -> list[dict[str, str]]:
    """哨兵落对象(包 D `catalyst_disposals.disposals_block` · 快照 `catalyst_disposals`)逐条:事实 · 落到哪 · 正负面(机器标 ‖ 哨兵裁 ·
    执行官盘中改写的 `polarity_log` 逐条)· 竞价后资金确认 · 漏的条目点名."""
    blk = snap.get("catalyst_disposals")
    miss = _block_missing(blk)
    if miss:
        return [{"事实": "—", "落到哪": f"落对象读不到({miss})", "_tone": "unknown"}]
    blk = blk if isinstance(blk, Mapping) else {}
    hints = extras.get("fact_hints") if isinstance(extras.get("fact_hints"), Mapping) else {}
    rows = []
    for x in blk.get("items") or []:
        if not isinstance(x, Mapping):
            continue
        tgt = (x.get("target") or {}).get("key") if isinstance(x.get("target"), Mapping) else None
        where = ns.zh_of(ns.DISPOSAL_ZH, x.get("disposal"))
        if x.get("book"):
            where += f" · {ns.zh_of(ns.BOOK_ZH, x.get('book'))}账"
        if tgt or x.get("codes"):
            where += f" · {ns.obj_label(tgt) if tgt else '、'.join(x.get('codes') or [])}"
        log = [
            f"{_hms(e.get('at'))[:5] or '—'} {e.get('by') or '—'}:{ns.zh_of(ns.POLARITY_ZH, e.get('from'))} → {ns.zh_of(ns.POLARITY_ZH, e.get('to'))}"
            + (f"({scrub_text(e.get('why'), 40)})" if e.get("why") else "")
            for e in (_jsonish(x.get("polarity_log")) or [])
            if isinstance(e, Mapping)
        ]
        hint = (hints or {}).get(str(x.get("fact_ref")))
        money = _mp(x.get("confirmed_by_money")).get("verdict")
        rows.append(
            {
                "事实": f"{x.get('fact_ref')} · {scrub_text(x.get('title'), 60) or '—'}",
                "级别 · 新鲜度": f"{ns.zh_of(ns.LEVEL_ZH, x.get('level'))} · {ns.zh_of(ns.FRESH_ZH, x.get('freshness'))}",
                "正负面(机器标 ‖ 哨兵裁)": f"{ns.zh_of(ns.POLARITY_ZH, hint) if hint else '—(机器没标 / 读不到)'} ‖ {ns.zh_of(ns.POLARITY_ZH, x.get('polarity'))}"
                + (f"\n{ns.prior_ruling_text(x)}" if ns.prior_ruling_text(x) else "")
                + ("\n改写:" + ";".join(log) if log else ""),
                "落到哪": where,
                "资金确认": ns.zh_of(ns.MONEY_VERDICT_ZH, money)
                if money
                else "—(09:27 才补 · 或不在补的范围)",
                "_tone": "warn" if log else "",
            }
        )
    for m in blk.get("missing_refs") or []:
        if isinstance(m, Mapping):
            rows.append(
                {
                    "事实": f"🔴 {m.get('fact_ref')} · {scrub_text(m.get('title'), 60) or '—'}",
                    "级别 · 新鲜度": "—",
                    "正负面(机器标 ‖ 哨兵裁)": "—",
                    "落到哪": "🔴 漏 · 哨兵没落对象",
                    "资金确认": "—",
                    "_tone": "stop",
                }
            )
    return rows


def dispute_rows(snap: dict[str, Any]) -> list[dict[str, str]]:
    """「这个数取错了」(包 D `fact_disputes.of_day`)逐条:时刻 · 对象 · 读数 · 机器值 → 模型认的值 · 出处(不改数 · 只留痕)."""
    ds = snap.get("fact_disputes")
    miss = _block_missing(ds)
    if miss:
        return [{"时刻": "—", "读数": f"「这个数取错了」读不到({miss})", "_tone": "unknown"}]
    out = []
    for x in ds or []:
        if not isinstance(x, Mapping):
            continue
        obj = x.get("object") or {}
        out.append(
            {
                "时刻": _hms(x.get("created_at"))[:5] or "—",
                "对象": ns.obj_label(obj.get("key") if isinstance(obj, Mapping) else obj),
                "读数": str(x.get("reading_key") or "—"),
                "机器值 → 模型认的值": f"{_jsonish(x.get('machine_value'))} → {_jsonish(x.get('model_value'))}",
                "出处": scrub_text(x.get("source"), 60) or "—",
            }
        )
    return out


def path_hit_text(hits: Any) -> str:
    """路径预案每一支此刻成没成立(`load.path_hits` · 截点前任一拍成立 = 确认)→ 一句;读不到 ⇒ 写明."""
    if hits is None:
        return "此刻命中哪一支:读不到(这一格读挂了)"
    if not hits:
        return "此刻命中哪一支:—(打法表没写路径预案)"
    zh = {"met": "已确认", "not_met": "还没确认", "unknown": "判不出"}
    bits = []
    for h in hits:
        if not isinstance(h, Mapping):
            continue
        tag = "主情形" if h.get("idx") == 0 else f"备选 {h.get('idx')}"
        r = zh.get(str(h.get("result") or ""), str(h.get("result") or "—"))
        extra = f" @{_hms(h.get('tick'))[:5]}" if h.get("tick") and h.get("result") == "met" else ""
        why = (
            f"({scrub_text(h.get('why'), 60)})"
            if h.get("result") == "unknown" and h.get("why")
            else ""
        )
        bits.append(f"{tag}「{h.get('name') or '—'}」{r}{extra}{why}")
    return "此刻命中哪一支:" + ";".join(bits)


def playbook_panel_rows(
    snap: dict[str, Any], hits: list[dict[str, Any]] | None = None
) -> list[dict[str, str]]:
    """今天的打法表(包 D `playbook.snapshot_block` · 快照 `playbook`)一项一行:当前版 · 三本账开关 · 路径预案(主情形 + 备选 ·
    此刻命中 = `load.path_hits`)· 候选池 · 买在哪一刻 · 各版改了哪几行 · 与前一天逐字相同几行(持有风格 DEC-342 A-5 删 · 不印)."""
    pb = snap.get("playbook")
    miss = _block_missing(pb)
    if miss:
        return [{"项": "打法表", "内容": f"读不到({miss})· 不等于没有"}]
    if not isinstance(pb, Mapping) or not pb.get("has_playbook"):
        return [
            {"项": "打法表", "内容": str((pb or {}).get("missing") or "今天没有打法表(无夜版)")}
        ]
    rows = [
        {
            "项": "当前版",
            "内容": f"v{pb.get('version')} · {ns.zh_of(ns.PB_KIND_ZH, pb.get('kind'))} · 写方 {pb.get('written_by') or '—'}"
            f" · {_hms(pb.get('written_at'))[:5] or '—'}"
            + (" · ⚠️ 无夜版(执行官自写简版)" if pb.get("no_night_version") else ""),
        },
        {"项": "市场一句话", "内容": scrub_text(pb.get("market_line"), 160) or "—"},
        {
            "项": "三本账",
            "内容": ns.books_text(pb)
            + "".join(
                f"\n{ns.BOOK_ZH[k]}:{scrub_text(((pb.get('books') or {}).get(k) or {}).get('why'), 80) or '—'}"
                for k in ("trend", "contra", "event")
                if isinstance(pb.get("books"), Mapping)
            ),
        },
        {
            "项": "路径预案",
            "内容": "\n".join(ns.path_lines(pb) or ["—(没写)"]) + "\n" + path_hit_text(hits),
        },
        {"项": "三本账候选池", "内容": "\n".join(ns.pool_lines(pb))},
    ]
    wb = _mp(pb.get("when_to_buy"))
    moment = {"auction": "竞价", "open_30m": "开盘半小时", "pullback": "回踩", "tail": "尾盘"}.get(
        str(wb.get("moment") or ""), str(wb.get("moment") or "—")
    )
    rows.append({"项": "买在哪一刻", "内容": f"{moment} · {wb.get('why') or '—'}"})
    revs = [r for r in pb.get("revisions") or [] if isinstance(r, Mapping)]
    if revs:
        rows.append(
            {
                "项": "各版时刻与改了哪几行",
                "内容": "\n".join(
                    f"v{r.get('version')} {ns.zh_of(ns.PB_KIND_ZH, r.get('kind'))} · {r.get('written_by') or '—'} {_hms(r.get('written_at'))[:5] or '—'}"
                    + (
                        f" · 改了 {'、'.join(str(x) for x in r.get('changed_rows') or [])}"
                        if r.get("changed_rows")
                        else ""
                    )
                    + (f" · {scrub_text(r.get('note'), 60)}" if r.get("note") else "")
                    for r in revs
                ),
            }
        )
    same = pb.get("rows_same_as_prev") or []
    if same:
        rows.append(
            {"项": "与前一天逐字相同", "内容": f"{len(same)} 行:{'、'.join(str(x) for x in same)}"}
        )
    return rows


def wake_rows(extras: dict[str, Any], names: dict[str, str]) -> list[dict[str, str]]:
    """今天的叫醒(`intraday_analysis` 事件行 · 新的在上 · 不截断):时刻 · 事件 · 对象 · 答法 · 一句 · 观察腿到价没有「形态成立」范围标的写明未建."""
    rows = []
    for r in extras.get("wakes") or []:
        ev = str(r.get("event_type") or "")
        wake = _mp(r.get("wake"))
        obj = _mp(wake.get("object"))
        codes = r.get("stock_codes") or []
        who = (
            ns.obj_label(obj.get("key"), obj.get("name"))
            if obj.get("key") and obj.get("kind") not in ("stock", "holding")
            else (_code_name(codes[0], names) if codes else (str(obj.get("key") or "—")))
        )
        scope = wake.get("scope") or []
        note = ""
        if ev == "research_ignition":
            note = (
                "(到价 · 形态成立 ⇒ 必答)" if "form_ok" in scope else "(到价 · 形态没成立 ⇒ 可不答)"
            )
        if wake.get("buyable") is True or wake.get("buyable") is False:
            note += "(此刻买得到)" if wake.get("buyable") is True else "(此刻买不到)"
            if wake.get("buyable_why"):
                note += f"〔{scrub_text(wake.get('buyable_why'), 60)}〕"
        if wake.get("ruler"):
            note += f"〔这把尺:{scrub_text(wake.get('ruler'), 80)}〕"
        if ev == "catalyst_hit":
            note = f"(事件账 {wake.get('book_state') or '—'} · 买不买得到 {'是' if _mp(_mp(r.get('wake')).get('buyable')).get('ok') else '见快讯行'})"
        rows.append(
            {
                "时刻": _hms(r.get("created_at"))[:8] or "—",
                "事件": WAKE_EVENT_ZH.get(ev, ev or "—"),
                "对象": who,
                "答法": str(wake.get("answer") or "—"),
                "一句": (scrub_text(r.get("summary"), 140) or "—") + note,
                "_tone": "warn" if wake.get("answer") == "必答" else "",
            }
        )
    return rows


def wake_pending_notes(extras: dict[str, Any]) -> list[str]:
    """B2 第二段那几类叫醒:今天一条都没有 ⇒ 写明「今天还没有这一类」(有行就不印 · 不自己算 · 不是没建)."""
    have = {str(r.get("event_type") or "") for r in extras.get("wakes") or []}
    return [f"今天还没有:{v}" for k, v in WAKE_PENDING_B2.items() if k not in have]


#: 对象框的成员表列宽(%)· 在 `GROUP_WIDTHS` 的八列后面加「归属 机器 ‖ 模型」一列
OBJECT_WIDTHS = (6, 8, 10, 13, 15, 9, 9, 14, 16)


def object_groups(surf: Mapping[str, Any] | None) -> dict[str, Any]:
    """「线 → 票」主体(纯函数):`lines.objects_view` → 面板一对象一框 ⇒ {frames, blocked, seesaw, why, notes} ·
    读挂 / 没取 ⇒ `why` 写明(调用方退回原因词线的框 · `line_groups`)."""
    ov = (surf or {}).get("objects") if isinstance(surf, Mapping) else None
    if not isinstance(ov, Mapping):
        return {
            "frames": [],
            "blocked": [],
            "seesaw": None,
            "why": "两张榜上的对象读不到(不等于没有)",
            "notes": [],
        }

    def frame(f: Mapping[str, Any]) -> dict[str, Any]:
        rows = []
        for m in f.get("members") or []:
            r = _member_row(m)
            r["归属 机器 ‖ 模型"] = str(m.get("home_pair") or "—")
            tone = r.pop("_tone", "mut")
            r["_tone"] = tone
            rows.append(r)
        pool = [
            f"{x.get('code')} {x.get('name') or '(名缺)'} · {x.get('role')} · 来源 {x.get('source')}"
            + ("" if x.get("in_members") else " · 成员表这一拍没有")
            for x in f.get("pool") or []
        ]
        return {
            "kind": "object",
            "title": str(f.get("title") or "—"),
            "sub": " · ".join(
                x
                for x in (
                    " · ".join(f.get("where") or []),
                    "持仓所在" if f.get("holding") else "",
                    str(f.get("key") or ""),
                    f"@{f.get('tick') or '—'}",
                )
                if x
            ),
            "head": [
                *list(f.get("head") or []),
                ("状态", f.get("state_text") or "—", f.get("state_tone") or ""),
            ],
            "note": ("核心池:" + ";".join(pool))
            if pool
            else ("" if f.get("kind") != "cluster" else "核心池:空(机器初归与模型增删都没有)"),
            "rows": rows,
            "empty": f.get("empty") or "—",
            "blocked_why": f.get("blocked_why"),
        }

    return {
        "frames": [frame(f) for f in ov.get("frames") or []],
        "blocked": [frame(f) for f in ov.get("blocked") or []],
        "seesaw": ov.get("seesaw"),
        "why": ov.get("why"),
        "notes": list(ov.get("notes") or []),
        "tick": ov.get("tick"),
    }


def object_html(g: Mapping[str, Any]) -> str:
    """一个对象一个框(框头读数 + 状态两栏 · 核心池一行 · 成员表多一列归属两栏)."""
    head = "".join(
        f'<span><b>{_esc(lab)}</b><span class="dp-chip {_esc(tone)}">{_esc(val)}</span></span>'
        for lab, val, tone in g.get("head") or []
    )
    note = f'<div class="dp-note">{_esc(g["note"])}</div>' if g.get("note") else ""
    blk = (
        f'<div class="dp-note">⛔ 被拦:{_esc(g.get("blocked_why") or "此刻买入会被硬拦")}</div>'
        if g.get("blocked_why")
        else ""
    )
    return (
        f'<div class="dp-line"><h4>{_esc(g.get("title"))}<span class="sub">{_esc(g.get("sub"))}</span></h4>'
        f'<div class="dp-head">{head}</div>{blk}{note}'
        + html_table(g.get("rows") or [], OBJECT_WIDTHS, empty=str(g.get("empty") or "无"))
        + "</div>"
    )


# ── 竞价全景(逐线三个数 · 逐票)────────────────────────────────────────


def auction_line_rows(snap: dict[str, Any]) -> list[dict[str, str]]:
    """09:25:40 竞价全景里各线竞价强度三个数(`lines_auction` · 只出三个数,不出「确认 / 未确认」结论 · 缺位照缺失语义)."""
    from src.desk_panel.lines import count_cell, pct_cell

    auc = _jsonish(snap.get("auction"))
    out: list[dict[str, str]] = []
    for r in (auc or {}).get("lines_auction") or [] if isinstance(auc, dict) else []:
        if not isinstance(r, dict):
            continue
        out.append(
            {
                "线": f"{scrub_text(r.get('line_name'), 40) or '—'} · {r.get('line_key') or '—'}",
                "成员": count_cell(r, "n_members", "只"),
                "竞价涨停": count_cell(r, "auction_n_limit_up"),
                "高开≥5%": count_cell(r, "auction_n_gap_ge5"),
                "跳空中位": pct_cell(r, "auction_median_gap_pct"),
            }
        )
    return out


def auction_code_rows(snap: dict[str, Any], names: dict[str, str]) -> list[dict[str, str]]:
    """竞价全景逐票(持仓 · 执行官点名的票)· 读法与持仓剧本「今日竞价」那一格同一个函数(`auction_text`)·
    🪦 夜里写的宽基买入那一段随 DEC-341 退场(恒空 · 死件普查 §8 删)· 恐慌半仓看此刻版账户卡 `account.panic_half`."""
    auc = _jsonish(snap.get("auction"))
    if not isinstance(auc, dict):
        return []
    out: list[dict[str, str]] = []
    for part, zh in (("holdings", "持仓"), ("focus", "点名")):
        for r in auc.get(part) or []:
            if isinstance(r, dict) and r.get("code"):
                out.append(
                    {
                        "类": zh,
                        "票": _code_name(r.get("code"), names),
                        "竞价": auction_text(r),
                    }
                )
    return out


# ── 汇总 ─────────────────────────────────────────────────────────────

#: 每块用到的补充读数(那几项读挂 ⇒ 块脚注写明「本块部分读数取数失败」)
_BLOCK_EXTRAS: dict[str, tuple[str, ...]] = {
    "now": ("arrival_facts", "directive_extra"),
    "groups": ("surface",),
    "positions": (
        "holdings",
        "readings",
        "prev_close",
        "sell_legs",
        "directive_extra",
        "hold_readings",
        "expects",
        "expect_settle",
        "account_now",
    ),
    "directives": ("directive_extra", "ledger", "directive_new"),
    "newsys": ("initiative_unanswered", "wakes", "fact_hints"),
    "top": ("holdings_cap", "account_now"),
}


def block_errors(extras: dict[str, Any]) -> dict[str, str]:
    """{块: 「本块部分读数取数失败:…」}(只列这一块用到的那几项 · 其余格照出)."""
    errs = [str(e) for e in extras.get("errors") or []]
    out: dict[str, str] = {}
    for blk, keys in _BLOCK_EXTRAS.items():
        hit = [e for e in errs if e.split(":", 1)[0] in keys]
        if hit:
            out[blk] = "本块部分读数取数失败(那几格印「—」):" + " · ".join(hit)
    return out


#: 块失败那一句的开头(渲染层见到它就用醒目的错误样式 · 其余块照出)
BLOCK_FAILED = "本块读取 / 排版失败"


#: 主线度三档 → 人话(只是读数 · 不当开关 · `mainline_degree.TIERS`)
MAINLINE_TIER_ZH: dict[str, str] = {
    "wide": "有宽主线",
    "rotating": "有线不持续",
    "none": "无主线",
    "unknown": "判不了",
}


def market_three_lines(extras: dict[str, Any]) -> list[str]:
    """市场卡三行(纯函数 · D-4 · 与晨间底图同一组读口):① 主线度(读数)② 赚亏效应(五亏六赚 · 两种计数 · 亏钱闸)③ 多周市道(背景)."""
    if "market3" in " ".join(str(e) for e in extras.get("errors") or []):
        return ["市场三行读不到(这一拍读挂 · 不等于没有数)"]
    m3 = extras.get("market3")
    if not isinstance(m3, Mapping):
        return []

    def mp(x: Any) -> Mapping[str, Any]:
        return x if isinstance(x, Mapping) else {}

    deg = mp(m3.get("degree"))
    w = mp(deg.get("widest"))
    ret = _num(deg.get("retention"))
    l1 = (
        f"① 主线度(读数):{MAINLINE_TIER_ZH.get(str(deg.get('tier') or ''), '—')}"
        + (f" · 最宽 {ns.obj_label(w.get('key'))} 宽 {w.get('width')}" if w.get("key") else "")
        + (f" · 已连续在前三 {w.get('streak_top3')} 天" if w.get("streak_top3") is not None else "")
        + (f" · 名次留存 {ret * 100:.0f}%" if ret is not None else "")
        + (f"({deg.get('as_of_note')})" if deg.get("as_of_note") else "")
    )
    env = mp(m3.get("env"))
    l2 = (
        f"② 赚亏效应:亏钱信号 {env.get('loss_n', '—')}/5 · 赚钱信号 {env.get('win_n', '—')}/6"
        + (f" · {m3.get('two_counts')}" if m3.get("two_counts") else "")
        + (" · 亏钱闸 昨收命中" if env.get("quick_gate_close") else " · 亏钱闸 昨收没命中")
        if env
        else "② 赚亏效应:环境档机器锚没读到"
    )
    rd = mp(mp(m3.get("multiweek")).get("readings"))
    l3 = "③ 多周市道(背景 · 滞后 · 不当开关):" + (
        " · ".join(f"{str(k).replace('market.', '')} {_chg(v)}" for k, v in rd.items()) or "—"
    )
    return [l1, l2, l3]


def market_card_line(extras: dict[str, Any]) -> str:
    """顶条下面的市场卡一行(对象卡 `kind='market'` · 此刻版 · 每格缺位照缺失语义写)."""
    from src.desk_panel.lines import market_line

    if "market_card" in " ".join(str(e) for e in extras.get("errors") or []):
        return "市场卡读不到(对象卡读口这一拍读挂 · 不等于市场没有数)"
    return market_line(extras.get("market_card"))


#: 夜里产物的五种形态(W0-SPEC 行为表二)→ 一句
NIGHT_FORM_ZH: dict[str, str] = {
    "full": "齐(计划行 · 线卡判断栏 · 每只持仓的剧本都在)",
    "no_judgement": "缺判断栏(今晚没有线判断 · 以盘面认线)",
    "no_script": "缺持仓剧本(卖出侧回退到最近一份带这只票剧本的计划行 · 往回至多 5 个交易日)",
    "no_base": "机器底图也缺(夜版对象卡这一天一张都没有 ⇒ 档位读不到时买入侧按未知态拒)",
    "panic": "带恐慌半仓(上一交易日尾盘按恐慌格买了一半的宽基 · 09:25:40 答补不补另一半)",
}


def night_base_rows(
    snap: dict[str, Any], extras: dict[str, Any], now: datetime
) -> list[dict[str, str]]:
    """明细「夜里底图」(纯函数):夜里产物是哪一种形态 · 计划行 · 机器底图 · 线卡与票卡判断栏的要点(带写入时刻与缺席标注)·
    每只持仓的剧本日期 · 恐慌半仓(此刻版账户卡 `account.panic_half`)。只印落库事实,缺的那一行写明缺什么。"""
    from src.desk_panel.lines import judgement_view, stock_judgement_view

    names = extras.get("names") or {}
    raw = extras.get("surface") if isinstance(extras.get("surface"), Mapping) else {}
    lj = dict((raw or {}).get("line_judgements") or {})
    sj = dict((raw or {}).get("stock_judgements") or {})
    cards = extras.get("night_cards")
    pm = extras.get("plan_meta") or {}
    held = [str(h.get("code")) for h in extras.get("holdings") or [] if h.get("code")]
    scripts = extras.get("script_dates") if isinstance(extras.get("script_dates"), Mapping) else {}
    plan_date = snap.get("plan_date")
    ph, ph_why = ns.panic_half_of(extras.get("account_now") or {})
    panic = list(ph or [])
    forms: list[str] = []
    if isinstance(cards, Mapping) and not cards:
        forms.append("no_base")
    if not lj:
        forms.append("no_judgement")
    if held and any(
        (scripts or {}).get(c) is None or (scripts or {}).get(c, {}).get("fallback") for c in held
    ):
        forms.append("no_script")
    if not forms and snap.get("has_plan"):
        forms.append("full")
    if panic:
        forms.append("panic")
    rows: list[dict[str, str]] = [
        {
            "项": "形态",
            "内容": " · ".join(NIGHT_FORM_ZH[f] for f in forms) or "—(计划行不在 · 见下)",
        },
        {
            "项": "作战计划",
            "内容": (
                f"v{pm.get('version')} · 庭日 {pm.get('court_day')} · 落于 {_stamp(pm.get('updated_at'), now)}"
                if snap.get("has_plan") and pm
                else f"缺(battle_plan_daily 没有服务 {plan_date} 的行 ⇒ 没有持仓剧本 · 环境档按行为表二回退:机器锚在 ⇒ 取机器锚)"
            ),
        },
        {
            "项": "机器底图(夜版对象卡)",
            "内容": (
                "读不到(补充读数失败 · 不等于没有)"
                if not isinstance(cards, Mapping)
                else (
                    " · ".join(f"{k} {n} 张" for k, n in sorted(cards.items()))
                    if cards
                    else f"缺(object_card_night 没有服务 {plan_date} 的卡)"
                )
            ),
        },
    ]
    if lj:
        for k, j in sorted(lj.items()):
            jv = judgement_view(j)
            rows.append(
                {
                    "项": f"线卡 · {k}",
                    "内容": f"{jv['text']} · 写于 {jv.get('at') or '—'} · {jv.get('by_task') or '—'}",
                }
            )
    else:
        rows.append(
            {
                "项": "线卡判断栏",
                "内容": "夜里判断缺(card_judgement 没有服务这一天的线卡 · 以盘面认线)",
            }
        )
    if sj:
        for k, j in sorted(sj.items()):
            jv = stock_judgement_view(j)
            rows.append(
                {
                    "项": f"票卡 · {k} {name_of(k, names)}",
                    "内容": f"{jv['text']} · 写于 {jv.get('at') or '—'} · {jv.get('by_task') or '—'}",
                }
            )
    else:
        rows.append(
            {
                "项": "票卡判断栏",
                "内容": "夜里没写票卡(card_judgement kind='stock' 没有服务这一天的行)",
            }
        )
    for c in held:
        sc = (scripts or {}).get(c)
        if not isinstance(scripts, Mapping) or "script_dates" in " ".join(
            extras.get("errors") or []
        ):
            txt = "剧本日期读不到(补充读数失败)"
        elif sc is None:
            txt = "缺持仓剧本(往回 5 个交易日的计划行都没有这只)"
        else:
            txt = f"剧本日期 {sc.get('plan_date')}" + (
                "(当日计划行没有这只 · 用的是之前最近一份)" if sc.get("fallback") else "(当日)"
            )
        rows.append({"项": f"持仓剧本 · {_code_name(c, names)}", "内容": txt})
    if panic:
        for p_ in panic:
            rows.append(
                {
                    "项": f"恐慌半仓 · {_code_name(p_.get('code'), names)}",
                    "内容": f"{_shares_txt(p_.get('shares'))} · 买于 {p_.get('bought_on') or '—'} @{_px(p_.get('bought_price'))}"
                    + f" · {ns.panic_exit_text(p_)} · {ns.PANIC_POSITION_NOTE}",
                }
            )
    else:
        rows.append(
            {
                "项": "恐慌半仓",
                "内容": ns.NO_PANIC_HALF_TEXT
                if ph is not None
                else f"读不到({ph_why or '账户卡读不到'})· 不等于没有",
            }
        )
    return rows


def _surface(snap: dict[str, Any], extras: dict[str, Any]) -> dict[str, Any] | None:
    """补充读数里的线表 / 成员表原始行(`lines.load_surface`)→ 两屏共用的结构(`lines.surface_view`)· 读挂 ⇒ None."""
    from src.desk_panel.lines import surface_view

    raw = extras.get("surface")
    if not isinstance(raw, Mapping):
        return None
    at = _dt(raw.get("as_of"))
    day = _d(snap.get("plan_date")) or (at.date() if at else None)
    if day is None:
        return None
    return surface_view(raw, day=day)


def build_view(snap: dict[str, Any], extras: dict[str, Any], now: datetime) -> dict[str, Any]:
    """快照 + 补充 → 面板全部块(渲染层逐块摆放 · 不再做判断).

    🔴 2026-11-12 评审:逐块各自圈住 —— 一块的读数畸形 / 排版抛错只让那一块印「本块读取 / 排版失败:原因」
    (`block_failed[块]`),其余块照出;尤其「现在要看的」(到价待判 · 机器代卖 · 暂不卖再交 · 告警)不被别的块连累。"""
    names = extras.get("names") or {}
    failed: dict[str, str] = {}

    def guard(block: str, fn: Any, fallback: Any) -> Any:
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 · 一块坏只让那一块缺位(写明原因)
            # 页面上只印 120 字;面板没开着就没人看见 ⇒ 日志里留全栈(2026-11-12 复评建议)
            #   本仓日志是 loguru:`exc_info=True` 会被当成格式化参数吞掉、日志里没有栈 ⇒ 用 `opt(exception=True)`
            logger.opt(exception=True).warning(f"desk_panel · 块 {block} 读取 / 排版失败")
            msg = f"{BLOCK_FAILED}:{type(e).__name__}: {str(e)[:120]}"
            failed[block] = f"{failed[block]} · {msg}" if block in failed else msg
            return fallback

    surf = guard("groups", lambda: _surface(snap, extras), None)
    fc = guard("top", lambda: floor_cards(snap, extras, now), None)
    fcards, alerts = fc if fc is not None else ([], [])
    if fc is None:
        alerts.append(
            ("unknown", f"⚠️ 底线读数(市场亏钱闸 / 停手线){failed.get('top')} ⇒ 这几样此刻看不到")
        )
    if not snap.get("has_plan"):
        alerts.insert(
            0,
            (
                "unknown",
                f"⚠️ 无作战计划({snap.get('plan_date')})· {EMPTY} · 没有持仓剧本 · "
                "环境档看顶条(机器锚在 ⇒ 取机器锚;也读不到 ⇒ 快核按未知态拒买入)",
            ),
        )
    # 2026-10-14:「要你先定的事」(庭段 A 第 0 格 `portfolio_line` · 与今日作战面卡同源)置顶
    if snap.get("portfolio_line"):
        alerts.insert(0, ("warn", f"❗ 要你先定(庭段 A):{snap.get('portfolio_line')}"))
    gcards = guard("top", lambda: gear_cards(snap, extras), [])
    fresh = guard("fresh", lambda: freshness_rows(snap, extras, now), [])
    bar = guard("top", lambda: top_bar(gcards, fcards, snap, extras, fresh), None)
    if bar is None or "top" in failed:
        msg = failed.get("top") or BLOCK_FAILED
        bar = [
            _card(k, "?", msg, "unknown")
            for k in (
                "环境档",
                f"{ns.TREND_BUDGET_LABEL} · 预算 / 已用 / 还能装",
                "当日盈亏 · 对停手线",
                f"{LOSS_GATE_CARD} · {ns.LOSS_GATE_SCOPE}",
                "持仓只数上限",
                "组合热度",
            )
        ] + [_card("数据新鲜度", f"{LIGHT_BAD} ?", failed.get("fresh") or msg, "stop")]
    og = guard("groups", lambda: object_groups(surf), None) or {
        "frames": [],
        "blocked": [],
        "seesaw": None,
        "why": failed.get("groups") or "两张榜上的对象读不到",
        "notes": [],
    }
    view = {
        "plan_date": str(snap.get("plan_date")),
        "has_plan": bool(snap.get("has_plan")),
        "review": bool(extras.get("review")),
        "gear_cards": gcards,
        "floor_cards": fcards,
        "top_bar": bar,
        "alerts": alerts,
        "pending_rows": guard("now", lambda: pending_rows(snap, extras, names, now), []),
        "auto_sell_rows": guard("now", lambda: auto_sell_rows(snap, extras, names, now), []),
        "withdrew_rows": guard("now", lambda: withdrew_rows(snap, extras, names, now), []),
        "rehand_rows": guard("now", lambda: rehand_rows(snap, extras, names, now), []),
        "groups": guard("groups", lambda: line_groups(surf or {}), []),
        "groups_empty": line_groups_empty_text(surf),
        # 派工单 F2-2:两张榜上的对象 ∪ 持仓所在对象(主体)· 被拦的另列 · 跷跷板对
        "object_frames": og.get("frames") or [],
        "object_blocked": og.get("blocked") or [],
        "seesaw_rows": og.get("seesaw"),
        "objects_why": og.get("why"),
        "objects_notes": og.get("notes") or [],
        "initiative_due_rows": guard("newsys", lambda: initiative_due_rows(extras), []),
        "met_condition_rows": guard(
            "newsys", lambda: condition_rows(snap, names, only_met=True), []
        ),
        "wake_rows": guard("newsys", lambda: wake_rows(extras, names), []),
        "wake_notes": guard("newsys", lambda: wake_pending_notes(extras), []),
        "playbook_rows": guard(
            "playbook", lambda: playbook_panel_rows(snap, (extras or {}).get("path_hits")), []
        ),
        "condition_rows": guard("playbook", lambda: condition_rows(snap, names), []),
        "answer_rows": guard("playbook", lambda: answer_rows(snap), []),
        "hint_rows": guard("playbook", lambda: hint_rows(snap, names), []),
        "disposal_rows": guard("playbook", lambda: disposal_rows(snap, extras), []),
        "dispute_rows": guard("playbook", lambda: dispute_rows(snap), []),
        # 线表 / 成员表取数里有几段没读成(判断栏 · 指令 · 放过 · 真名 …)⇒ 那几格按缺位印,这里写明哪几段
        "groups_notes": list((surf or {}).get("notes") or []),
        "market_line": guard("top", lambda: market_card_line(extras), "市场卡读不到"),
        "market3_lines": guard("top", lambda: market_three_lines(extras), []),
        "night_base_rows": guard("night_base", lambda: night_base_rows(snap, extras, now), []),
        "position_rows": guard("positions", lambda: position_rows(snap, extras, names, now), []),
        "positions_empty": "无持仓"
        + ("" if extras.get("holdings") is not None else "(持仓读取失败)"),
        "auction_market": guard("auction", lambda: auction_market_line(snap), "—"),
        "auction_line_rows": guard("auction", lambda: auction_line_rows(snap), []),
        "auction_code_rows": guard("auction", lambda: auction_code_rows(snap, names), []),
        "holding_rows": guard("hold_script", lambda: holding_rows(snap, extras, names), []),
        "arrival_rows": guard(
            "arrivals",
            lambda: arrival_rows(snap, names, now, extras.get("arrival_facts")),
            [],
        ),
        "arrivals_empty": arrivals_empty_text(),
        "awaiting_n": sum(
            1 for r in snap.get("arrivals") or [] if r.get("status") in PENDING_STATUSES
        ),
        "directive_rows": guard("directives", lambda: directive_rows(snap, extras, names, now), []),
        "panel_card_rows": guard("events", lambda: panel_card_rows(extras), []),
        "directives_empty": directives_empty_text(),
        "freshness_rows": fresh,
        "block_errors": guard("errors", lambda: block_errors(extras), {}),
    }
    view["block_failed"] = failed
    return view


def _rows_text(rows: Sequence[Mapping[str, Any]], empty: str) -> list[str]:
    if not rows:
        return [f"  {empty}"]
    out: list[str] = []
    for r in rows:
        cells = [
            f"{k}:{str(v).replace(chr(10), ' / ')}"
            for k, v in r.items()
            if not str(k).startswith("_")
        ]
        out.append("  · " + " | ".join(cells))
    return out


def screen_text(v: Mapping[str, Any], *, now: datetime) -> str:
    """面板一屏 → 纯文本(`scripts/desk/panel.py --once` 用 · 与网页同一个 `build_view` 结果 · 不截断 · 不折叠)."""
    out: list[str] = [
        f"=== 作战面板 · 计划日 {v.get('plan_date')} · 北京 {now.astimezone(BJ):%H:%M:%S} · 只读 ==="
    ]
    out.append("【顶条】")
    out += [
        f"  · {c.get('label')}:{c.get('value')} —— {c.get('note')}" for c in v.get("top_bar") or []
    ]
    out.append(f"  {v.get('market_line') or '—'}")
    out += [f"  {x}" for x in v.get("market3_lines") or []]
    out.append("【现在要看的】")
    for title, key, empty in (
        ("到价待判", "pending_rows", "现在没有待裁的到价"),
        ("刚发生的机器代卖", "auto_sell_rows", "今天没有机器代卖"),
        ("撤单余股没有挂单", "withdrew_rows", "没有"),
        ("保护腿暂不卖再交", "rehand_rows", "没有"),
    ):
        out.append(f" {title}")
        out += _rows_text(v.get(key) or [], empty)
    for title, key, empty in (
        ("到点没答的主动出手时点", "initiative_due_rows", "没有到点没答的时点"),
        ("刚成立的登记条件", "met_condition_rows", "今天还没有成立的登记条件"),
    ):
        out.append(f" {title}")
        out += _rows_text(v.get(key) or [], empty)
    out += [f"  ⚠ {t}" for _lvl, t in v.get("alerts") or []]
    for title, key, empty_key in (
        ("持仓", "position_rows", "positions_empty"),
        ("指令账", "directive_rows", "directives_empty"),
    ):
        out.append(f"【{title}】")
        out += _rows_text(v.get(key) or [], str(v.get(empty_key) or "—"))
    out.append("【今天的叫醒】")
    out += _rows_text(v.get("wake_rows") or [], "今天还没有这几类叫醒")
    out += [f"  · {n}" for n in v.get("wake_notes") or []]
    out.append("【今天的打法表 · 登记条件 · 主动出手 ·用户提示 · 哨兵落对象 · 这个数取错了】")
    for title, key, empty in (
        ("打法表", "playbook_rows", "打法表读不到"),
        ("登记的条件", "condition_rows", "今天没有登记条件"),
        ("主动出手答了什么", "answer_rows", "今天还没有主动出手的答法"),
        ("用户提示", "hint_rows", "今天没有用户提示"),
        ("哨兵落对象", "disposal_rows", "今天没有落对象"),
        ("这个数取错了", "dispute_rows", "今天没有登记取错的数"),
    ):
        out.append(f" {title}")
        out += _rows_text(v.get(key) or [], empty)
    out.append("【线 → 票 · 两张榜上的对象 ∪ 持仓所在对象】")
    if not v.get("object_frames"):
        out.append(f"  {v.get('objects_why') or '两张榜上没有对象'}")
    for g in [*(v.get("object_frames") or []), *(v.get("object_blocked") or [])]:
        out.append(f" ■ {g.get('title')} · {g.get('sub')}")
        out.append("   " + " · ".join(f"{lab} {val}" for lab, val, _t in g.get("head") or []))
        if g.get("blocked_why"):
            out.append(f"   ⛔ 被拦:{g['blocked_why']}")
        if g.get("note"):
            out.append(f"   {g['note']}")
        out += _rows_text(g.get("rows") or [], str(g.get("empty") or "—"))
    out.append(" 跷跷板")
    sw = v.get("seesaw_rows")
    out += (
        [f"  · {x}" for x in sw]
        if sw
        else [f"  {'跷跷板读不到' if sw is None else '今天没有跷跷板对'}"]
    )
    out += [f"  ⚠ {n}" for n in v.get("objects_notes") or []]
    out.append("【明细 · 原因词线成员表(最强原因词线 ∪ 持仓所在线)】")
    if not v.get("groups"):
        out.append(f"  {v.get('groups_empty')}")
    for g in v.get("groups") or []:
        out.append(f" ■ {g.get('title')} · {g.get('sub')}")
        out.append("   " + " · ".join(f"{lab} {val}" for lab, val, _t in g.get("head") or []))
        if g.get("note"):
            out.append(f"   {g['note']}")
        out += _rows_text(g.get("rows") or [], str(g.get("empty") or "—"))
    out += [f"  ⚠ {n}" for n in v.get("groups_notes") or []]
    out.append("【明细 · 竞价全景】")
    out.append(f"  {v.get('auction_market')}")
    out += _rows_text(v.get("auction_line_rows") or [], "竞价全景里没有各线竞价行")
    out += _rows_text(
        v.get("auction_code_rows") or [], "竞价全景里没有持仓 / 点名 / 恐慌半仓的逐票行"
    )
    out.append("【明细 · 持仓明日剧本】")
    out += _rows_text(v.get("holding_rows") or [], "无持仓 · 也无持仓剧本")
    out.append("【明细 · 夜里底图】")
    out += _rows_text(v.get("night_base_rows") or [], "夜里底图读不到")
    out.append("【明细 · 到价全账】")
    out += _rows_text(v.get("arrival_rows") or [], str(v.get("arrivals_empty") or "—"))
    out.append("【明细 · 盘中事件】")
    out += _rows_text(v.get("panel_card_rows") or [], "今日还没有面板档卡")
    out.append("【明细 · 新鲜度】")
    out += _rows_text(v.get("freshness_rows") or [], "—")
    for blk, why in (v.get("block_failed") or {}).items():
        out.append(f"  ✗ 块 {blk}:{why}")
    return "\n".join(out)


def failure_view(plan_date: date | None, err: str, now: datetime) -> dict[str, Any]:
    """取数整体失败时的面板(不空白、不抛):每块都写「读取失败 · 不等于没有计划」."""
    msg = f"读取失败({err})· {EMPTY} · 现查 query_battle_plan"
    fresh = [
        {
            "灯": LIGHT_BAD,
            "块": "面板本次刷新",
            "as_of": now.astimezone(BJ).strftime("%H:%M:%S"),
            "状态": msg,
        }
    ]
    gcards = [
        _card(k, "?", msg, "unknown")
        for k in ("机器锚", "夜里定档", "盘中有效档", ns.TREND_BUDGET_LABEL)
    ]
    fcards = [_card(k, "?", msg, "unknown") for k in (LOSS_GATE_CARD, "当日盈亏", "周停手")]
    return {
        "plan_date": str(plan_date or "—"),
        "has_plan": False,
        "gear_cards": gcards,
        "floor_cards": fcards,
        "top_bar": [
            _card(k, "?", msg, "unknown")
            for k in (
                "环境档",
                f"{ns.TREND_BUDGET_LABEL} · 预算 / 已用 / 还能装",
                "当日盈亏 · 对停手线",
                f"{LOSS_GATE_CARD} · {ns.LOSS_GATE_SCOPE}",
                "持仓只数上限",
                "组合热度",
            )
        ]
        + [_card("数据新鲜度", f"{LIGHT_BAD} 读取失败", msg, "stop")],
        "object_frames": [],
        "object_blocked": [],
        "seesaw_rows": None,
        "objects_why": msg,
        "objects_notes": [],
        "initiative_due_rows": [],
        "met_condition_rows": [],
        "wake_rows": [],
        "wake_notes": [],
        "playbook_rows": [],
        "condition_rows": [],
        "answer_rows": [],
        "hint_rows": [],
        "disposal_rows": [],
        "dispute_rows": [],
        "alerts": [("unknown", f"⚠️ {msg}")],
        "pending_rows": [],
        "auto_sell_rows": [],
        "withdrew_rows": [],
        "rehand_rows": [],
        "groups": [],
        "groups_empty": msg,
        "groups_notes": [],
        "market_line": msg,
        "market3_lines": [],
        "night_base_rows": [],
        "position_rows": [],
        "positions_empty": msg,
        "auction_market": msg,
        "auction_line_rows": [],
        "auction_code_rows": [],
        "holding_rows": [],
        "arrival_rows": [],
        "arrivals_empty": msg,
        "awaiting_n": 0,
        "directive_rows": [],
        "directives_empty": msg,
        "panel_card_rows": [],
        "freshness_rows": fresh,
        "block_errors": {},
        "block_failed": {},
        "review": False,
    }


# ── HTML 排版(纯函数 · Streamlit 用 `st.html` 摆 · 固定列宽 · 5 秒刷新不跳)────────────────────

#: 面板样式(颜色配文字 / 箭头 · 浅色深色主题都看得清 · 红涨 / 买 · 绿跌 / 卖)
PANEL_CSS = """
<style>
.dp-bar{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:8px;margin:2px 0 6px}
.dp-cell{border:1px solid rgba(128,128,128,.35);border-left-width:5px;border-radius:8px;padding:6px 10px;
  height:108px;overflow:hidden}
.dp-cell .l{font-size:12px;opacity:.75}
.dp-cell .v{font-size:17px;font-weight:700;line-height:1.3;max-height:2.6em;overflow:hidden}
.dp-cell .n{font-size:11.5px;opacity:.75;line-height:1.3;max-height:2.6em;overflow:hidden}
.dp-ok{border-left-color:#2f9e62}.dp-warn{border-left-color:#d97706}.dp-stop{border-left-color:#e5484d}
.dp-unknown{border-left-color:#8b8d98}
.dp-t{width:100%;table-layout:fixed;border-collapse:collapse;font-size:13px;margin:2px 0 4px}
.dp-t th{text-align:left;font-weight:600;font-size:12px;opacity:.8;padding:4px 6px;
  background:rgba(128,128,128,.12);border-bottom:1px solid rgba(128,128,128,.35)}
.dp-t td{padding:4px 6px;vertical-align:top;border-bottom:1px solid rgba(128,128,128,.18);
  word-break:break-word;overflow-wrap:anywhere;line-height:1.4}
.dp-t td small{opacity:.7}
.dp-t tr.up td:first-child{box-shadow:inset 4px 0 #e5484d}
.dp-t tr.down td:first-child{box-shadow:inset 4px 0 #2f9e62}
.dp-t tr.warn td:first-child{box-shadow:inset 4px 0 #d97706}
.dp-t tr.watch td:first-child{box-shadow:inset 4px 0 #3b82f6}
.dp-t tr.mut td{opacity:.72}
.dp-line{border:1px solid rgba(128,128,128,.35);border-radius:8px;padding:6px 10px 4px;margin:0 0 10px}
.dp-line h4{margin:0;font-size:16px}
.dp-line .sub{font-size:12px;opacity:.7;margin-left:6px;font-weight:400}
.dp-head{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:12.5px;margin:4px 0}
.dp-head b{font-weight:600;opacity:.75;margin-right:4px}
.dp-note{font-size:12px;opacity:.72;margin:2px 0 4px}
.dp-chip{display:inline-block;border-radius:10px;padding:0 7px;border:1px solid rgba(128,128,128,.4)}
.dp-chip.up{color:#e5484d;border-color:#e5484d}.dp-chip.watch{color:#3b82f6;border-color:#3b82f6}
.dp-chip.unknown{color:#8b8d98}.dp-chip.mut{opacity:.75}
.dp-one{font-size:13px;opacity:.8;margin:2px 0}
.dp-up{color:#e5484d}.dp-down{color:#2f9e62}
</style>
"""


def _esc(v: Any) -> str:
    return html.escape(str(v if v is not None else "—"), quote=True)


def _arrows(t: str) -> str:
    return t.replace("▲", '<span class="dp-up">▲</span>').replace(
        "▼", '<span class="dp-down">▼</span>'
    )


def _cell_html(v: Any, lead: str | None = None) -> str:
    """一格文本 → HTML:按字面转义 · 换行 ⇒ <br>(第二行起小字)· ▲ 红 / ▼ 绿(颜色永远配箭头)·
    `lead` = 这一行的状态词(那一格以它开头 ⇒ 加粗,一眼先看到状态)."""
    lines = str(v if v not in (None, "") else "—").split("\n")
    out = []
    for i, ln in enumerate(lines):
        if i == 0 and lead and ln.startswith(lead):
            t = f"<b>{_arrows(_esc(lead))}</b>{_arrows(_esc(ln[len(lead) :]))}"
        else:
            t = _arrows(_esc(ln))
        out.append(t if i == 0 else f"<small>{t}</small>")
    return "<br>".join(out)


def html_table(
    rows: Sequence[Mapping[str, Any]],
    widths: Sequence[int] | None = None,
    *,
    empty: str = "无",
) -> str:
    """行 → 固定列宽的 HTML 表(`_` 开头的键是排版提示不成列 · `_tone` 给行色)· 空 ⇒ 一行灰字."""
    if not rows:
        return f'<p class="dp-one">{_esc(empty)}</p>'
    cols = [k for k in rows[0] if not str(k).startswith("_")]
    ws = list(widths or [])
    colgroup = "".join(
        f'<col style="width:{ws[i]}%">' if i < len(ws) else "<col>" for i in range(len(cols))
    )
    head = "".join(f"<th>{_esc(c)}</th>" for c in cols)
    body = "".join(
        f'<tr class="{_esc(r.get("_tone") or "")}">'
        + "".join(f"<td>{_cell_html(r.get(c), r.get('_lead'))}</td>" for c in cols)
        + "</tr>"
        for r in rows
    )
    return f'<table class="dp-t"><colgroup>{colgroup}</colgroup><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def top_bar_html(cells: Sequence[Mapping[str, str]]) -> str:
    """顶条五格 → HTML(固定高度 · 长注释截断,鼠标悬停看全文)."""
    return (
        '<div class="dp-bar">'
        + "".join(
            f'<div class="dp-cell dp-{_esc(c.get("level") or "unknown")}" title="{_esc(c.get("note"))}">'
            f'<div class="l">{_esc(c.get("label"))}</div><div class="v">{_cell_html(c.get("value"))}</div>'
            f'<div class="n">{_esc(c.get("note"))}</div></div>'
            for c in cells
        )
        + "</div>"
    )


#: 线 → 票表的列宽(%)· 角色 · 票 · 涨幅与可买性 · 三个距离 · 形态 · 股数上限与生效止损 · 所属线 · 执行官最新结论
GROUP_WIDTHS = (6, 8, 9, 9, 8, 8, 11, 12, 8, 8, 13)


def group_html(g: Mapping[str, Any]) -> str:
    """一条线一个框:线名 + 副标题 · 框头读数芯片(几家封 · 几家炸 · 近 15 分钟新增 · 线状态 · 龙头)· 备注 · 成员表."""
    head = "".join(
        f'<span><b>{_esc(lab)}</b><span class="dp-chip {_esc(tone)}">{_esc(val)}</span></span>'
        for lab, val, tone in g.get("head") or []
    )
    note = f'<div class="dp-note">{_esc(g["note"])}</div>' if g.get("note") else ""
    return (
        f'<div class="dp-line"><h4>{_esc(g.get("title"))}<span class="sub">{_esc(g.get("sub"))}</span></h4>'
        f'<div class="dp-head">{head}</div>{note}'
        + html_table(g.get("rows") or [], GROUP_WIDTHS, empty=str(g.get("empty") or "无"))
        + "</div>"
    )


__all__ = [
    "OBJECT_WIDTHS",
    "WAKE_EVENT_ZH",
    "WAKE_PENDING_B2",
    "answer_rows",
    "book_cell",
    "condition_rows",
    "dispute_rows",
    "disposal_rows",
    "expect_now_lines",
    "hint_rows",
    "hold_reading_text",
    "initiative_due_rows",
    "leg_label",
    "newsys_top_cells",
    "object_groups",
    "object_html",
    "path_hit_text",
    "playbook_panel_rows",
    "risk_cell",
    "wake_pending_notes",
    "wake_rows",
    "BLOCK_FAILED",
    "EMPTY",
    "GROUP_WIDTHS",
    "PANEL_CSS",
    "REFRESH_IDLE_S",
    "REFRESH_SESSION_S",
    "STATUS_ZH",
    "arrival_rows",
    "arrival_status_text",
    "auction_code_rows",
    "auction_line_rows",
    "auction_market_line",
    "auction_text",
    "auto_sell_rows",
    "block_errors",
    "build_view",
    "default_action",
    "directive_rows",
    "directive_state",
    "directive_view",
    "failure_view",
    "fill_text",
    "floor_cards",
    "freshness_rows",
    "gear_cards",
    "group_html",
    "holding_rows",
    "html_table",
    "line_groups",
    "line_groups_empty_text",
    "md_escape",
    "md_escape_rows",
    "name_of",
    "parse_review_day",
    "pending_rows",
    "pick_plan_date",
    "plan_status_text",
    "position_rows",
    "refresh_seconds",
    "rehand_rows",
    "top_bar",
    "top_bar_html",
    "withdrew_rows",
]
