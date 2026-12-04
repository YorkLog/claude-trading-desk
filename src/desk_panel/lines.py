"""「当下最强的线 → 线内成员表」推导 · 本地作战面板与作战台终稿网页 B 块**共用的唯一一处**(DEC-338 · 重大修复 W7a).

## 换了什么对象

原来这两屏画的是「授权线 → 清单 / 梯队 / 冒头票此刻在等什么」—— 那几样夜里的名单随买单退场了(作战计划读口不再有
`items` / `lines` / `emergent`)。现在画盘面上真有的对象:

| 层 | 对象 | 取法(只读 · 截至 `as_of`) |
|---|---|---|
| 线 | 当下最强的 10 条线(`line_facts.strongest_lines` · 唯一排序)∪ 持仓所在的线 | `line_tick_5min` 那一拍 |
| 票 | 每条线的成员,按成员表最新一拍的角色序(龙头 → 前排 → 中军 → 跟风 → 判不出) | `line_member_tick` 最新一拍 |
| 夜里 | 线卡 / 票卡的判断栏(有没有、怎么说) | `card_judgement`(服务日 = 当天) |
| 执行官 | 每条线、每只票他最后一次怎么说、几点 | `desk_directives` · `desk_pass_ledger` · `desk_watch_names` · `desk_quick_check_rejections` |

🔴 派工单 F2-2(DEC-341 · 2026-11-27):另加**两张榜上的对象**(`load_surface(...)["objects"]` → `surface_view(...)["objects"]` · 加法 ·
原有键一个不动 —— 作战台终稿网页 B 块照旧读 `groups`):

| 层 | 对象 | 取法 |
|---|---|---|
| 对象 | 强度榜 ∪ 容量榜前 `BOARD_TOP_N` 名(被拦的另列)∪ 持仓所在对象(归属线 · 题材簇 · 板块)| `line_facts.strength_board` / `capacity_board` · 线表那一拍 |
| 状态 | 机器初判 ‖ 模型裁定 两栏(谁判的 · 几点 · 依据几条)| `desk_floors.object_state`(唯一入口)+ `line_state_ruling.effective_rulings` + 线表 `machine_basis` |
| 框内 | 簇 = 核心池(`theme_cluster.pool_of` · 角色 · 来源)∪ 成员线的成员;板块 = 成员表 `board_keys` 含它的;原因词线 = 归属它的 | `line_member_tick` 最新一拍 |
| 归属 | 机器推断 ‖ 模型裁定(有效的 `stock_line_ruling` · 裁之前机器认的那条 `prev_cluster_key`)| `line_state_ruling.effective_home_rulings` |
| 跷跷板 | 对 · 短窗 / 长窗相关 · 此刻强弱差 · 翻没翻 | `seesaw_pairs.live_spread` |

## 规矩

- **缺位照缺失语义写,不写 0、不写空白**:格是 NULL ⇒ 读 `cell_missing[列]`(没采到 / 不适用 / 没发生 / 判不出)·
  有 `_why` 一句就并在后面;连缺失语义都没写 ⇒ 写「缺 · 写方没写缺失语义」。数出来是 0 就写 0。
- 不判断、不排第二套:线的先后只用 `strongest_lines` 给的名次;一票归哪条线只读成员表那一拍的 `line_key`(与 `homes_asof` 同源)。
- 不按数量截断(最强线的成员全列)· 不读也不印任何 confidence(LLM 写的句子过 `waiting.scrub_text`)。
- 本模块不 import 飞书栈(面板进程只读、不推卡)· 取数函数只 SELECT。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.desk_panel.waiting import (
    DESK_ACTION_ZH,
    DESK_BUY_ACTIONS,
    FILL_ZH,
    _dict,  # noqa: PLC2701 · 同一个 JSONB 读法
    _list,  # noqa: PLC2701
    parse_ts,
    scrub_text,
    when,
)

# ════════════════════════════════════ 词表 ════════════════════════════════════

#: 成员表角色(`line_member_tick.role` 闭集)· 线内先后就按这个序
ROLE_ORDER: tuple[str, ...] = ("leader", "front", "core", "follower", "unknown")
ROLE_ZH: dict[str, str] = {
    "leader": "龙头",
    "front": "前排",
    "core": "中军",
    "follower": "跟风",
    "unknown": "角色判不出",
}
#: 角色是谁定的(`role_basis`)
ROLE_BASIS_ZH: dict[str, str] = {"night": "夜里线卡定", "machine": "机器按首封与成交额排"}
#: 所属线是裁定的还是推断的(`home_basis`)
HOME_BASIS_ZH: dict[str, str] = {"ruled": "裁定", "inferred": "推断"}
#: 可买性六态(`buyability`)
BUYABILITY_ZH: dict[str, str] = {
    "sealed": "封死",
    "open": "开着",
    "reseal_window": "回封窗(开板后回封 10 分钟内)",
    "limit_down": "跌停",
    "suspended": "停牌",
    "unknown": "可买性判不出",
}
#: 它为什么在盯盘面里(`surface_reason`)
SURFACE_ZH: dict[str, str] = {"line": "线成员", "holding": "持仓", "named": "执行官点名"}
#: 形态五格(列 → 中文)
FORM_COLS: tuple[tuple[str, str], ...] = (
    ("form_reseal", "回封"),
    ("form_absorb", "承接"),
    ("form_weak_to_strong", "弱转强"),
    ("form_breakout", "突破"),
    ("form_tail", "尾盘"),
)
FORM_ZH: dict[str, str] = {"yes": "成立", "no": "不成立", "unknown": "判不出"}
#: 缺失语义(读数格五值去掉 true_zero · `src/mcp_shared/cells.CELL_MISSING`)→ 中文(MCP 读口说明同一组说法)
MISSING_ZH: dict[str, str] = {
    "not_collected": "没采到",
    "not_applicable": "不适用",
    "no_event": "没发生",
    "unknown": "判不出",
}
#: 格是 NULL、写方又没写缺失语义时印的话(不许画成空白)
MISSING_UNSAID = "缺 · 写方没写缺失语义"
#: 线状态(`line_tick_5min.line_state`)→ 中文(`line_pulse.LINE_STATE_CN` 同词 · 单测钉住两处一致)
LINE_STATE_ZH: dict[str, str] = {
    "ok": "正常",
    "pending_split": "待分流",
    "distribute_confirmed": "派发确认",
    "unknown": "判不出",
}
#: 龙头状态(`leader_state`)
LEADER_STATE_ZH: dict[str, str] = {
    "sealed": "封着",
    "broken": "炸板",
    "resealed": "回封",
    "open": "没封",
}
#: 入场类别(`price_trace.entry_class`)的中文名只有一份:`opportunity_ledger.ENTRY_CLASS_ZH`(与闭集 `ENTRY_CLASSES` 同文件 ·
#:   2026-11-23 从本模块挪过去 · `entry_text` 引它)
#: 快核底线键(`quick_check.FLOOR_KEYS` · 中文取 `config/desk_guards.yaml` 注释)+ 写口拒单的所引读数不符 · 查不到原样印
FLOOR_ZH: dict[str, str] = {
    "lot_rule": "申报数量规则",
    "price_band": "涨跌停价带",
    "limit_sealed": "涨停封死不买",
    "single_cap": "单只 ≤25%",
    "max_holdings": "同时持仓只数上限(档位 ÷ 实际平均仓位 · 4 ~ 10)",
    "gear_cap": "顺势账预算(环境档 · 只管顺势账)",
    "gear_new_open": "档位新开名额",
    "quick_gate": "市场亏钱闸 · 盘中锁",
    "ice_lock": "市场亏钱闸 · 开盘锁",
    "day_stop": "当日停手线 −5%",
    "no_add_on_loss": "亏损仓不加",
    "stop_in_place": "买入必带止损",
    "leader_break": "本线待分流 / 派发",
    "same_line": "同线已有 2 只",
    "t_buy_first": "做T 先买腿",
    "t_exit_holding": "要清的仓不做T 买",
    "risk_sizing": "以损定仓股数",
    "data_unknown": "读数未知 ⇒ 买入侧拒",
    "cited_mismatch": "所引读数与事实不符",
    "cited_gap": "所引读数缺位没写 gaps / 截点不对",
    "cited_unknown_key": "引了读数字典里没有(或不按拍落表)的键",
}
#: 执行官结论的种类 → 中文
DESK_KIND_ZH: dict[str, str] = {
    "buy": "买入指令",
    "sell": "卖出侧指令",
    "pass": "放过",
    "named": "点名",
    "blocked": "被拦",
}
#: 读数的立场
STANCE_ZH: dict[str, str] = {"support": "支持", "against": "反对"}


# ════════════════════════════════════ 格 ════════════════════════════════════


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def missing_text(row: Mapping[str, Any], col: str) -> str:
    """一格是 NULL 时印什么:`cell_missing[列]` 的中文 + `_why` 一句;都没写 ⇒ `MISSING_UNSAID`(纯函数)."""
    cm = _dict(row.get("cell_missing"))
    sem = str(cm.get(col) or "")
    why = _dict(cm.get("_why")).get(col)
    head = MISSING_ZH.get(sem, sem or MISSING_UNSAID)
    return f"{head}({scrub_text(why, 80)})" if why else head


def count_cell(row: Mapping[str, Any], col: str, unit: str = "家") -> str:
    """家数类格:有数印「N 家」(0 就是 0)· NULL 印缺失语义."""
    v = row.get(col)
    if v is None:
        return missing_text(row, col)
    return f"{int(v)} {unit}"


def pct_cell(row: Mapping[str, Any], col: str, *, signed: bool = True) -> str:
    v = _num(row.get(col))
    if v is None:
        return missing_text(row, col)
    return f"{v:+.2f}%" if signed else f"{v:.2f}%"


def hm(v: Any, day: date | None = None) -> str | None:
    """时刻 → HH:MM(跨日带月-日 · `waiting.when` 同口径)."""
    ts = parse_ts(v)
    if ts is None:
        return None
    return when(ts, day or ts.date())


# ════════════════════════════════════ 读数格(对象卡的一格)════════════════════════════════════


def cell_text(c: Any) -> str:
    """一格读数(`src/mcp_shared/cells` 的形状 {v, unit, data_date, as_of, missing, stale})→ 一句(纯函数):
    值空 ⇒ 缺失语义;个数照印;比例按单位换成百分数;陈旧另标数据日。"""
    if not isinstance(c, Mapping):
        return MISSING_UNSAID
    v = c.get("v")
    if v is None:
        sem = str(c.get("missing") or "")
        out = MISSING_ZH.get(sem, sem or MISSING_UNSAID)
        note = scrub_text(c.get("note"), 60)
        return out + (f"({note})" if note else "")
    unit = str(c.get("unit") or "")
    x = _num(v)
    if unit == "pct_0_1" and x is not None:
        txt = f"{x * 100:.1f}%"
    elif unit == "pct_0_100" and x is not None:
        txt = f"{x:+.2f}%"
    elif unit == "count" and x is not None:
        txt = f"{int(x)}"
    elif unit == "bool":
        txt = "是" if v else "否"
    elif isinstance(v, Mapping):
        txt = (
            scrub_text(
                next(
                    (
                        v.get(k)
                        for k in ("sentence", "text", "verdict", "stance", "why")
                        if v.get(k)
                    ),
                    None,
                )
                or ";".join(f"{k} {vv}" for k, vv in v.items() if vv not in (None, "", [], {})),
                160,
            )
            or "—"
        )
    elif isinstance(v, list):
        txt = (
            "、".join(
                (
                    f"{str(x.get('board') or '').removeprefix('board:')}"
                    + (
                        f"(中位 {x['med_pct']:+.2f}%"
                        if _num(x.get("med_pct")) is not None
                        else "(中位 —"
                    )
                    + (f" · 涨停 {x['limit_up']})" if x.get("limit_up") is not None else ")")
                )
                if isinstance(x, Mapping)
                else str(x)
                for x in v
            )
            or "—"
        )
    else:
        txt = scrub_text(v, 80) or "—"
    if c.get("stale"):
        txt += f"(陈旧 · 数据日 {c.get('data_date') or '—'})"
    return txt


#: 市场卡一行印哪几格(读数字典键 · 先后照这里)
MARKET_LINE_CELLS: tuple[tuple[str, str], ...] = (
    ("market.limit_up_n", "涨停"),
    ("market.limit_down_n", "跌停"),
    ("market.blowup_rate", "炸板率"),
    ("market.premium_pct", "昨停溢价"),
    ("market.up_ratio", "上涨占比"),
    ("market.high_ladder_n", "≥4 板"),
    ("market.promote_rate", "一进二"),
    ("market.loss_n", "亏钱信号"),
    ("market.gear_machine", "机器锚"),
    ("market.sentiment_phase", "情绪"),
    ("market.state_smoothed_label", "市场状态"),
    ("market.state_ruling", "研判场状态句"),
    ("market.board_strength_top", "板块强度前列"),
)


def market_line(card: Mapping[str, Any] | None) -> str:
    """市场卡(对象卡 `kind='market'` · 此刻版)→ 顶条下面那一行(每格照缺失语义写 · 不截断)."""
    if not card:
        return "市场卡读不到(对象卡读口 query_object_card(kind='market') 这一拍没读成)"
    cells = card.get("cells") or {}
    at = hm(card.get("as_of"))
    bits = [f"{zh} {cell_text(cells.get(k))}" for k, zh in MARKET_LINE_CELLS]
    head = f"市场卡 @{at or '—'}"
    if card.get("judgement_missing"):
        head += f" · 研判场{card['judgement_missing']}"
    return head + ":" + " · ".join(bits)


# ════════════════════════════════════ 执行官最新结论 ════════════════════════════════════


#: 读数列表里机器追加的、不是读数字典键的条目 → 人话名(写口 `desk_act` 放过账:理由引底线 ∧ 同刻换仓试算能过)
READING_EXTRA_ZH: dict[str, str] = {"rotation_trial_at_pass": "换仓试算能过"}


def _reading_name(key: str) -> str | None:
    from src.core.reading_dictionary import reading

    ent = reading(key) or {}
    return str(ent.get("name") or "") or None


def _display_value(key: str, v: Any) -> str:
    """值按读数字典的单位取位(与指令卡同一个函数 · 台账 #1305)."""
    from src.core.reading_dictionary import display_value

    return display_value(key, v)


def reading_null_text(r: Mapping[str, Any]) -> str:
    """一条读数的值是 null ⇒ 按缺失语义写(读数自己的 `missing` → 读数字典这个键的 `missing_rule.values` → 「缺 · 写方没写缺失语义」)."""
    m = str(r.get("missing") or "")
    if m:
        return MISSING_ZH.get(m, m)
    from src.core.reading_dictionary import missing_values

    vals = [MISSING_ZH.get(x, x) for x in missing_values(str(r.get("key") or ""))]
    return " / ".join(vals) if vals else MISSING_UNSAID


def _extra_value_text(k: str, v: Any) -> str:
    if k == "rotation_trial_at_pass":
        items = [x for x in _list(v) if isinstance(x, Mapping)]
        return (
            " · ".join(
                f"{x.get('code') or '?'} 配 {x.get('from_code') or '?'} 卖单 {x.get('via') or '?'}"
                for x in items
            )
            or "—"
        )
    return scrub_text(json.dumps(v, ensure_ascii=False, default=str), 80) or "—"


def reading_text(r: Any) -> str:
    """一条读数 → 一句(面板与作战台网页同一个函数 · 回修第一轮 H3 · 评审 R3):
    {key, v, as_of, stance, missing?} ⇒ 「人话名 键=值@截点(支持 / 反对)」(读数字典没有人话名 ⇒ 只印键名);
    值是 null ⇒ 按缺失语义写(不印「null」);没有 `key` 的条目(机器追加的对照)⇒ 印它自己的键名(有人话名印人话名)与内容。"""
    if not isinstance(r, Mapping):
        return scrub_text(r, 80) or ""
    k = str(r.get("key") or "")
    if not k:
        extra = [x for x in r if x not in ("v", "as_of", "stance", "missing")]
        return (
            ";".join(
                f"{READING_EXTRA_ZH.get(str(x), str(x))}:{_extra_value_text(str(x), r.get(x))}"
                for x in extra
            )
            or "—"
        )
    v = r.get("v")
    name = _reading_name(k)
    st = STANCE_ZH.get(str(r.get("stance") or ""), "")
    return (
        (f"{name} " if name else "")
        + f"{k}={reading_null_text(r) if v is None else _display_value(k, v)}"
        + (f"@{r['as_of']}" if r.get("as_of") else "")
        + (f"({st})" if st else "")
    )


def _readings_text(rs: Any) -> str:
    """五行 / 放过账里的读数 [{key, v, as_of, stance}] → 「封板家数 line.n_sealed=5@10:05(支持)」一串(全列 · 不截条数)."""
    return ";".join(t for t in (reading_text(r) for r in _list(rs) if isinstance(r, Mapping)) if t)


#: 所引读数核对行的三态 → 中文(W7b 回修 H1 · 卡面 / 面板 / 网页同一套)
CITED_STATE_ZH: dict[str, str] = {"ok": "过", "bad": "不过", "gap": "缺位没比较"}


def cited_state(c: Mapping[str, Any]) -> str:
    """一条所引读数核对行 → 三态(纯函数):`gap` = 那一拍真值缺,**没比较过**(不论 `ok`)· `ok` = 比过且在容差内 ·
    `bad` = 比过而超容差.

    🔴 写口 `cited_readings.check_one` 对「那一拍缺位、他照规矩写了 v: null 并在 gaps 说明」的行返回
    `ok=True ∧ cited=None ∧ truth=None`(放行 · 但这一行没有比较过)—— 按 `ok` 认会把它数进「过」(W7b 评审 R1)。
    """
    if c.get("truth") is None:
        return "gap"
    return "ok" if c.get("ok") is True else "bad"


def cited_text(c: Mapping[str, Any]) -> str:
    """一条所引读数的机器核对结果({key, cited, truth, as_of, diff, ok, stance} · 写口 `cited_readings.check_one` 的行)→ 一句.

    买入指令的在 `price_trace.cited`;被拒单的在拒单行的行级 `desk_quick_check_rejections.facts.cited`(写口只写这里 ·
    `reasons[]` 里只有 {key, msg})。飞书指令卡 · 庭页指令复盘 · 面板 · 作战台网页都只经这一个函数印(W7b 回修 H1)。
    三态见 `cited_state`:缺位没比较的那一行写明 gaps 写没写(写了 = 写口放行 · 没写 = 写口拒),不印成「过」。"""
    st = cited_state(c)
    cited, truth = c.get("cited"), c.get("truth")
    if st == "gap":
        mark = CITED_STATE_ZH["gap"] + ("(gaps 已写)" if c.get("ok") is True else "(gaps 没写)")
    else:
        mark = CITED_STATE_ZH[st]
    as_of = str(c["as_of"])[-5:] if c.get("as_of") else ""
    return (
        f"{c.get('key') or '?'} 他写 {'—' if cited is None else cited} · 真值 {'缺' if truth is None else truth}"
        + (f"@{as_of}" if as_of else "")
        + (f" · 差 {c['diff']}" if c.get("diff") is not None else "")
        + f" · {mark}"
    )


def cited_summary(rows: Any) -> str | None:
    """所引读数核对一句汇总(N 条 · 过 a · 不过 b · 缺位没比较 c · 三态同 `cited_state`)· 没有 ⇒ None."""
    rs = [c for c in (rows if isinstance(rows, list) else []) if isinstance(c, Mapping)]
    if not rs:
        return None
    n = {k: sum(1 for c in rs if cited_state(c) == k) for k in CITED_STATE_ZH}
    return f"所引读数 {len(rs)} 条 · 过 {n['ok']} · 不过 {n['bad']} · 缺位没比较 {n['gap']}"


def rejection_cited(r: Mapping[str, Any]) -> list[dict[str, Any]]:
    """拒单行 → 所引读数核对行(只读行级 `facts.cited` · 写口写的位置 · 回修第一轮 H2:原来读 `reasons[].facts` 恒空)."""
    return [dict(c) for c in _list(_dict(r.get("facts")).get("cited")) if isinstance(c, Mapping)]


def entry_text(ec: Any) -> str:
    from src.fetch.opportunity_ledger import ENTRY_CLASS_ZH

    e = str(ec or "")
    if not e:
        return "入场类别 —"
    zh = ENTRY_CLASS_ZH.get(e)
    return f"入场类别 {e}" + (f"({zh})" if zh else "")


def directive_conclusion(d: Mapping[str, Any], day: date | None = None) -> dict[str, Any]:
    """一条指令 → 执行官结论一条(买入:五行要点与入场类别 · 卖出侧:动作与依据 · 都带成交状态)."""
    action = str(d.get("action") or "")
    is_buy = action in DESK_BUY_ACTIONS
    br = _dict(d.get("basis_readings"))
    pt = _dict(d.get("price_trace"))
    bits: list[str] = [DESK_ACTION_ZH.get(action, action or "指令")]
    line_key: str | None = None
    if is_buy:
        five = br if br.get("entry_class") or br.get("line") else {}
        bits.append(entry_text(pt.get("entry_class") or five.get("entry_class")))
        ln = _dict(five.get("line"))
        line_key = str(ln.get("line_key") or "") or None
        if ln:
            bits.append(f"① 线 {line_key or '—'} {_readings_text(ln.get('readings'))}".strip())
        st = _dict(five.get("stock"))
        if st:
            role = ROLE_ZH.get(str(st.get("role") or ""), str(st.get("role") or "—"))
            bits.append(
                f"② 票 {role} · 段 {st.get('cycle_phase') or '—'} {_readings_text(st.get('readings'))}".strip()
            )
        rk = _dict(five.get("risk"))
        if rk.get("size_note"):
            bits.append(f"④ 风险 {scrub_text(rk.get('size_note'), 80)}")
        ct = _dict(five.get("counter"))
        if ct:
            cr = _dict(ct.get("reading"))
            bits.append(
                "⑤ 反向 "
                + " ".join(
                    x
                    for x in (
                        _readings_text([cr]) if cr else "",
                        scrub_text(ct.get("note"), 80) or "",
                    )
                    if x
                )
            )
        if not five and d.get("basis_kind") == "user_insist":
            bits.append("用户坚持(不要求五行)")
    else:
        kind = str(d.get("basis_kind") or "")
        if kind:
            bits.append(
                {"hard_clause": "硬条款", "discretion": "裁量", "user_insist": "用户坚持"}.get(
                    kind, kind
                )
            )
        if d.get("playbook_ref"):
            bits.append(f"条款 {scrub_text(d.get('playbook_ref'), 40)}")
    fs = "withdrawn" if d.get("withdrawn") else str(d.get("fill_status") or "")
    if fs:
        why = scrub_text(d.get("fill_reason"), 80) if fs == "expired_unfilled" and is_buy else ""
        bits.append(FILL_ZH.get(fs, fs) + (f"({why})" if why else ""))
    at = parse_ts(d.get("created_at") or d.get("at"))
    return {
        "kind": "buy" if is_buy else "sell",
        "at_dt": at,
        "at": hm(at, day),
        "line_key": line_key,
        "code": str(d.get("code") or "") or None,
        "text": " · ".join(b for b in bits if b),
    }


def pass_conclusion(p: Mapping[str, Any], day: date | None = None) -> dict[str, Any]:
    from src.desk_panel.newsys import PASS_PLACEHOLDER_ZH

    at = parse_ts(p.get("created_at") or p.get("at"))
    rd = _readings_text(p.get("readings"))
    ref = str(p.get("event_ref") or "")
    # 放过账占位线键(没有线键的叫醒被放过时记的 · `single_stock_event` 单票事件 · `panic_leg` · `tail_must_answer`)⇒ 印白话(不当成一条线)
    ph = PASS_PLACEHOLDER_ZH.get(str(p.get("line_key") or ""))
    text = " · ".join(
        x
        for x in (
            "放过" + (f" {ref}" if ref else "") + (f"({ph})" if ph else ""),
            scrub_text(p.get("reason"), 200) or "",
            f"读数 {rd}" if rd else "",
            # 记在哪本账(迁移 0353 `desk_pass_ledger.book` · 列没有 / 空 ⇒ 没标)
            f"{_BOOK_ZH[str(p['book'])]}账"
            if str(p.get("book") or "") in _BOOK_ZH
            else "没标哪本账",
        )
        if x
    )
    return {
        "kind": "pass",
        "at_dt": at,
        "at": hm(at, day),
        "line_key": str(p.get("line_key") or "") or None,
        "codes": [str(c) for c in _list(p.get("codes")) if c],
        "machine": str(p.get("task_id") or "") == "line_pulse",
        "text": text,
    }


def named_conclusion(n: Mapping[str, Any], day: date | None = None) -> dict[str, Any]:
    at = parse_ts(n.get("created_at"))
    note = scrub_text(n.get("note"), 120)
    return {
        "kind": "named",
        "at_dt": at,
        "at": hm(at, day),
        "code": str(n.get("code") or "") or None,
        "text": "点名盯"
        + (f" · {note}" if note else "")
        + (f" · {n.get('by_task')}" if n.get("by_task") else ""),
    }


def rejection_conclusion(r: Mapping[str, Any], day: date | None = None) -> dict[str, Any]:
    at = parse_ts(r.get("created_at"))
    floors = [
        FLOOR_ZH.get(str(x.get("key") or ""), str(x.get("key") or "—"))
        for x in _list(r.get("reasons"))
        if isinstance(x, Mapping)
    ]
    act = DESK_ACTION_ZH.get(str(r.get("action") or ""), str(r.get("action") or "指令"))
    cited = rejection_cited(r)
    bad = [cited_text(c) for c in cited if c.get("ok") is not True]
    return {
        "kind": "blocked",
        "at_dt": at,
        "at": hm(at, day),
        "code": str(r.get("code") or "") or None,
        "cited": cited,
        "text": f"{act}被拦 · "
        + (" · ".join(floors) or "底线键缺")
        + (f"({';'.join(bad)})" if bad else ""),
    }


def desk_latest(
    *,
    directives: Iterable[Mapping[str, Any]] = (),
    passes: Iterable[Mapping[str, Any]] = (),
    named: Iterable[Mapping[str, Any]] = (),
    rejections: Iterable[Mapping[str, Any]] = (),
    day: date | None = None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """执行官每条线 / 每只票最后一次怎么说(纯函数):{by_line: {线键: 结论}, by_code: {码: 结论}}.

    来源四样:指令(买入五行 · 卖出侧)· 放过账(线键 / 票码 · 线脉搏机器记的「没答」不算他说的)· 点名 · 快核与写口拒单。
    同一对象取时刻最晚的一条;时刻读不出的排最前(不会盖住有时刻的)。"""
    by_line: dict[str, dict[str, Any]] = {}
    by_code: dict[str, dict[str, Any]] = {}

    def _put(slot: dict[str, dict[str, Any]], k: str | None, c: dict[str, Any]) -> None:
        if not k:
            return
        old = slot.get(k)
        t_new = c.get("at_dt")
        t_old = (old or {}).get("at_dt")
        if old is None or (t_new is not None and (t_old is None or t_new >= t_old)):
            slot[k] = c

    for d in directives:
        c = directive_conclusion(d, day)
        _put(by_code, c.get("code"), c)
        _put(by_line, c.get("line_key"), c)
    for p in passes:
        c = pass_conclusion(p, day)
        if c.get("machine"):
            continue
        _put(by_line, c.get("line_key"), c)
        for code in c.get("codes") or []:
            _put(by_code, code, c)
    for n in named:
        c = named_conclusion(n, day)
        _put(by_code, c.get("code"), c)
    for r in rejections:
        c = rejection_conclusion(r, day)
        _put(by_code, c.get("code"), c)
    return {"by_line": by_line, "by_code": by_code}


def conclusion_text(c: Mapping[str, Any] | None, none_text: str = "今天还没说过") -> str:
    """一条结论 → 「HH:MM 买入指令 · …」(没有 ⇒ `none_text`)."""
    if not c:
        return none_text
    return f"{c.get('at') or '时刻缺'} {DESK_KIND_ZH.get(str(c.get('kind')), '')} · {c.get('text')}".strip()


# ════════════════════════════════════ 夜里判断栏 ════════════════════════════════════


def _sentences(v: Any) -> list[str]:
    out: list[str] = []
    for x in _list(v) if not isinstance(v, str) else [v]:
        t = x.get("text") if isinstance(x, Mapping) else x
        s = scrub_text(t, 160)
        if s:
            out.append(s)
    return out


def judgement_view(
    j: Mapping[str, Any] | None, *, service_date: date | None = None
) -> dict[str, Any]:
    """线卡判断栏 → {has, text, attack, strong_if, weak_if, counter, roles, by_task, at}(没有 ⇒ has=False 并写明缺)."""
    if not j:
        return {
            "has": False,
            "text": "夜里判断缺"
            + (f"(card_judgement 没有服务 {service_date} 的这条线的线卡)" if service_date else ""),
        }
    f = _dict(j.get("fields"))
    strong, weak = _sentences(f.get("strong_if")), _sentences(f.get("weak_if"))
    counter = scrub_text(f.get("counter"), 160)
    attack = bool(f.get("attack"))
    roles = f.get("roles")
    bits = [
        "明日主攻" if attack else "非主攻",
        ("怎样算强:" + ";".join(strong)) if strong else "",
        ("怎样算坏:" + ";".join(weak)) if weak else "",
        f"最强反方:{counter}" if counter else "",
    ]
    return {
        "has": True,
        "attack": attack,
        "strong_if": strong,
        "weak_if": weak,
        "counter": counter,
        "roles": roles,
        "by_task": j.get("by_task"),
        "at": hm(j.get("written_at")),
        "text": " · ".join(b for b in bits if b),
    }


def stock_judgement_view(j: Mapping[str, Any] | None) -> dict[str, Any]:
    """票卡判断栏 → {has, text}(论点 · 复核点 · 所属线)· 复核点读 `review_point`(包 D 新键 · 到了必答重判)· 没有 ⇒ 改名前的旧键."""
    if not j:
        return {"has": False, "text": "夜里没写票卡"}
    f = _dict(j.get("fields"))
    thesis = scrub_text(f.get("thesis"), 200)
    dead = _sentences(f.get("review_point") if f.get("review_point") else f.get("dead_line"))
    bits = [
        f"论点:{thesis}" if thesis else "",
        ("复核点:" + ";".join(dead)) if dead else "",
        f"所属线 {f.get('line_key')}" if f.get("line_key") else "",
    ]
    return {
        "has": True,
        "by_task": j.get("by_task"),
        "at": hm(j.get("written_at")),
        "text": " · ".join(b for b in bits if b),
    }


# ════════════════════════════════════ 线 → 成员 ════════════════════════════════════


def member_sort_key(r: Mapping[str, Any]) -> tuple[int, int, int, float, str]:
    """线内先后(纯函数):角色序 → 首封名次(没封过排后)→ 涨幅高的在前 → 代码."""
    role = str(r.get("role") or "unknown")
    ri = ROLE_ORDER.index(role) if role in ROLE_ORDER else len(ROLE_ORDER)
    sr = r.get("seal_rank")
    pc = _num(r.get("pct_change"))
    return (
        ri,
        0 if sr is not None else 1,
        int(sr) if sr is not None else 0,
        -(pc or 0.0),
        str(r.get("code") or ""),
    )


def forms_text(r: Mapping[str, Any]) -> str:
    """形态五格一串(成立 / 不成立 / 判不出 · NULL ⇒ 缺失语义)."""
    out: list[str] = []
    for col, zh in FORM_COLS:
        v = r.get(col)
        out.append(
            f"{zh} {FORM_ZH.get(str(v), str(v))}"
            if v is not None
            else f"{zh} {missing_text(r, col)}"
        )
    return " · ".join(out)


def member_view(
    r: Mapping[str, Any],
    *,
    names: Mapping[str, Any],
    desk: Mapping[str, Mapping[str, Any]] | None = None,
    stock_judgements: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """成员表一行 → 一只票(角色 · 可买性 · 三个距离 · 形态 · 股数上限与生效止损 · 所属线来历 · 执行官最新结论)."""
    code = str(r.get("code") or "")
    role = str(r.get("role") or "unknown")
    basis = ROLE_BASIS_ZH.get(str(r.get("role_basis") or ""))
    buy = str(r.get("buyability") or "")
    size = r.get("size_cap_shares")
    stop = _num(r.get("effective_stop"))
    hb = str(r.get("home_basis") or "")
    sj = (stock_judgements or {}).get(code)
    return {
        "code": code,
        "name": names.get(code),
        "role": role,
        "role_text": ROLE_ZH.get(role, role) + (f"({basis})" if basis else ""),
        "surface": SURFACE_ZH.get(
            str(r.get("surface_reason") or ""), str(r.get("surface_reason") or "—")
        ),
        "pct": pct_cell(r, "pct_change"),
        "buy_key": buy or None,
        "buyability": BUYABILITY_ZH.get(buy, buy) if buy else missing_text(r, "buyability"),
        "dist": " · ".join(
            (
                f"距均价 {pct_cell(r, 'dist_vwap_pct')}",
                f"距昨收 {pct_cell(r, 'dist_prev_close_pct')}",
                f"距点火位 {pct_cell(r, 'dist_ignition_pct')}",
            )
        ),
        "forms": forms_text(r),
        "size": (f"≤ {int(size):,} 股" if size is not None else missing_text(r, "size_cap_shares")),
        "stop": (f"{stop:g}" if stop is not None else missing_text(r, "effective_stop")),
        "home": (HOME_BASIS_ZH.get(hb, hb) if hb else missing_text(r, "home_basis")),
        # 🔴 全盘复盘 12-03 路 D(D-4):路 A / B 的成员表新列上面板 —— 此刻相对线 · 5 / 20 日相对强度 · 新高标 · 离起点 · 能走的入场类别
        "rel": " · ".join(
            (
                f"此刻相对线 {pct_cell(r, 'rel_obj_now_pct').replace('%', 'pp')}",
                f"5 日 {pct_cell(r, 'rs5_obj').replace('%', 'pp')} · 20 日 {pct_cell(r, 'rs20_obj').replace('%', 'pp')}",
            )
        ),
        "high": " · ".join(
            x
            for x in (
                "60 日新高"
                if r.get("new_high60") is True
                else ("20 日新高" if r.get("new_high20") is True else ""),
                f"离起点 {pct_cell(r, 'dist_wave_start_pct')}",
            )
            if x
        ),
        "entry_fit": entry_fit_text(r.get("entry_fit")),
        "line_key": str(r.get("line_key") or "") or None,
        "night": stock_judgement_view(sj) if sj else None,
        "desk": (desk or {}).get(code),
    }


# ── 成员表的列(面板与作战台网页同一份:表头与每一行都从 `MEMBER_COLUMNS` 生成 · 不许两边各写一份)──
# 2026-11-23 回修第一轮 H1:网页那份表头 8 列、每行只排了 7 格 ⇒ 「执行官最新结论」整列空白(面板有)。
# 每列 = (表头, 取值函数 → (主文, 小字), 面板里主文与小字之间的分隔);网页把小字排成换行小字或行内小字(同一个分隔判)。


def _col_role(m: Mapping[str, Any]) -> tuple[str, str]:
    return str(m.get("role_text") or "—"), ""


def _col_stock(m: Mapping[str, Any]) -> tuple[str, str]:
    surface = m.get("surface")
    return (
        f"{m.get('code') or ''} {m.get('name') or '(名缺)'}".strip(),
        str(surface) if surface not in (None, "线成员") else "",
    )


def _col_pct(m: Mapping[str, Any]) -> tuple[str, str]:
    return str(m.get("pct") or "—"), str(m.get("buyability") or "—")


def _col_dist(m: Mapping[str, Any]) -> tuple[str, str]:
    return str(m.get("dist") or "—"), ""


def _col_forms(m: Mapping[str, Any]) -> tuple[str, str]:
    return str(m.get("forms") or "—"), ""


def _col_size(m: Mapping[str, Any]) -> tuple[str, str]:
    return str(m.get("size") or "—"), f"生效止损 {m.get('stop') or '—'}"


def entry_fit_text(v: Any) -> str:
    """当下能走的入场类别(`line_member_tick.entry_fit` · 只是读数 · 不拦)→ 中文;空 / 缺 ⇒「—」."""
    from src.fetch.opportunity_ledger import ENTRY_CLASS_ZH

    xs = [str(x) for x in (v or []) if str(x or "").strip()] if isinstance(v, list | tuple) else []
    return "、".join(ENTRY_CLASS_ZH.get(x, x) for x in xs) or "—"


def _col_rel(m: Mapping[str, Any]) -> tuple[str, str]:
    rel = str(m.get("rel") or "—")
    head, _sep, tail = rel.partition(" · ")
    return head, tail


def _col_high(m: Mapping[str, Any]) -> tuple[str, str]:
    return str(m.get("high") or "—"), ""


def _col_entry(m: Mapping[str, Any]) -> tuple[str, str]:
    return str(m.get("entry_fit") or "—"), ""


def _col_home(m: Mapping[str, Any]) -> tuple[str, str]:
    return str(m.get("home") or "—"), str(m.get("line_key") or "")


def _col_desk(m: Mapping[str, Any]) -> tuple[str, str]:
    night = m.get("night") or {}
    return conclusion_text(m.get("desk")), (
        f"夜里票卡:{night.get('text')}" if night.get("has") else ""
    )


MemberColumn = tuple[str, Callable[[Mapping[str, Any]], tuple[str, str]], str]
#: 成员表的列(唯一一份):表头 · 取值 · 主文与小字的分隔(`\n` = 另起一行 · 其余 = 行内接在后面)
MEMBER_COLUMNS: tuple[MemberColumn, ...] = (
    ("角色", _col_role, "\n"),
    ("票", _col_stock, "\n"),
    ("涨幅 · 可买性", _col_pct, " · "),
    ("相对线 · 5 / 20 日", _col_rel, "\n"),
    ("新高 · 离起点", _col_high, "\n"),
    ("能走的入场", _col_entry, "\n"),
    ("三个距离", _col_dist, "\n"),
    ("形态", _col_forms, "\n"),
    ("股数上限 · 生效止损", _col_size, "\n"),
    ("所属线", _col_home, " · "),
    ("执行官最新结论", _col_desk, "\n"),
)
#: 成员表表头(由 `MEMBER_COLUMNS` 生成)
MEMBER_HEAD: tuple[str, ...] = tuple(h for h, _, _ in MEMBER_COLUMNS)


def member_cells(m: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """一只票 → 每列 (主文, 小字, 分隔)(纯函数 · 与 `MEMBER_HEAD` 等长 · 面板与网页都只经这里取格)."""
    out: list[tuple[str, str, str]] = []
    for _h, fn, sep in MEMBER_COLUMNS:
        main, sub = fn(m)
        out.append((main, sub, sep))
    return out


def line_view(
    row: Mapping[str, Any],
    *,
    rank: int | None,
    in_top: bool,
    judgement: Mapping[str, Any] | None,
    desk: Mapping[str, Any] | None,
    names: Mapping[str, Any],
    service_date: date | None = None,
) -> dict[str, Any]:
    """线表一行 → 一条线的读数(几家封 · 几家炸 · 近 15 分钟新增 · 线状态 · 龙头 · 夜里判断栏 · 执行官最新结论)."""
    st = str(row.get("line_state") or "unknown")
    classes = [
        f"{c.get('class')}:{scrub_text(c.get('reading'), 60) or ''}".rstrip(":")
        for c in _list(row.get("state_classes"))
        if isinstance(c, Mapping)
    ]
    leader = str(row.get("leader_code") or "")
    lstate = LEADER_STATE_ZH.get(str(row.get("leader_state") or ""))
    return {
        "line_key": str(row.get("line_key") or ""),
        "name": scrub_text(row.get("line_name"), 40) or str(row.get("line_key") or "—"),
        "rank": rank,
        "in_top": in_top,
        "why": (
            f"最强第 {rank} 条" if in_top and rank is not None else "持仓所在线 · 不在最强 10 条"
        ),
        "tick": hm(row.get("tick_ts")),
        "sealed": count_cell(row, "n_sealed"),
        "broken": count_cell(row, "n_broken"),
        "new15": count_cell(row, "n_new_sealed_15m"),
        "limit_down": count_cell(row, "n_limit_down"),
        "members_n": count_cell(row, "n_members", "只"),
        "state": LINE_STATE_ZH.get(st, st) + (f"({' · '.join(classes)})" if classes else ""),
        "state_key": st,
        "leader": (
            f"{leader} {names.get(leader) or ''}".strip() + (f" · {lstate}" if lstate else "")
            if leader
            else missing_text(row, "leader_code")
        ),
        "judgement": judgement_view(judgement, service_date=service_date),
        "desk": desk,
    }


def surface_view(raw: Mapping[str, Any], *, day: date) -> dict[str, Any]:
    """`load_surface` 的原始行 → 两屏共用的「线 → 成员」结构(纯函数):

    {tick, member_tick, empty(没有任何线表行时那一句), groups: [线 + members], orphans(点名 / 持仓里所在线不在上面的票), notes}。"""
    names = dict(raw.get("names") or {})
    lines = list(raw.get("lines") or [])
    tick = hm(raw.get("tick_ts"), day)
    as_of_hm = hm(raw.get("as_of"), day) or "—"
    if not lines:
        why = (
            raw.get("empty_why")
            or f"今天线表还没出第一拍(line_tick_5min 截至 {as_of_hm} 没有当天的行)"
        )
        return {
            "tick": None,
            "member_tick": None,
            "empty": why,
            "groups": [],
            "orphans": [],
            "notes": list(raw.get("notes") or []),
            "objects": objects_view(raw, day=day, latest=None),
        }
    latest = desk_latest(
        directives=raw.get("directives") or [],
        passes=raw.get("passes") or [],
        named=raw.get("named") or [],
        rejections=raw.get("rejections") or [],
        day=day,
    )
    judgements = dict(raw.get("line_judgements") or {})
    sj = dict(raw.get("stock_judgements") or {})
    members_by_line: dict[str, list[Mapping[str, Any]]] = {}
    for m in raw.get("members") or []:
        members_by_line.setdefault(str(m.get("line_key") or ""), []).append(m)
    shown: set[str] = set()
    groups: list[dict[str, Any]] = []
    for ln in lines:
        lk = str(ln.get("line_key") or "")
        mem = sorted(members_by_line.get(lk) or [], key=member_sort_key)
        shown.update(str(m.get("code")) for m in mem)
        g = line_view(
            ln,
            rank=ln.get("rank"),
            in_top=bool(ln.get("in_top")),
            judgement=judgements.get(lk),
            desk=latest["by_line"].get(lk),
            names=names,
            service_date=day,
        )
        g["members"] = [
            member_view(m, names=names, desk=latest["by_code"], stock_judgements=sj) for m in mem
        ]
        g["members_empty"] = (
            f"成员表这一拍没有这条线的票(line_member_tick @{hm(raw.get('member_tick_ts'), day) or '—'})"
        )
        groups.append(g)
    orphans = [
        member_view(m, names=names, desk=latest["by_code"], stock_judgements=sj)
        for m in sorted(raw.get("members") or [], key=member_sort_key)
        if str(m.get("code")) not in shown
        and str(m.get("surface_reason") or "") in ("holding", "named")
    ]
    return {
        "tick": tick,
        "member_tick": hm(raw.get("member_tick_ts"), day),
        "empty": None,
        "groups": groups,
        "orphans": orphans,
        "latest": latest,
        "notes": list(raw.get("notes") or []),
        "objects": objects_view(raw, day=day, latest=latest),
    }


# ════════════════════════════════════ 取数(只 SELECT · 截至 as_of) ════════════════════════════════════

_SQL_LINE_ROWS = """/* eg:w7a_line_rows */
SELECT * FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_ts = %(t)s AND line_key = ANY(%(keys)s)
"""
_SQL_MEMBER_TICK = """/* eg:w7a_member_tick */
SELECT max(tick_ts) AS t FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts <= %(t)s
"""
_SQL_MEMBERS = """/* eg:w7a_members */
SELECT * FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts = %(t)s
"""
_SQL_DIRECTIVES = """/* eg:w7a_directives */
SELECT dd.decision_id::text AS decision_id, dd.code, dd.action, dd.task_id, dd.basis_kind, dd.initiative_kind,
       dd.basis_readings, dd.price_trace, dd.playbook_ref, dd.fill_status, dd.created_at,
       dd.fill_detail->>'reason_cn' AS fill_reason,
       (d.voided_at IS NOT NULL AND COALESCE(d.void_reason, '') LIKE 'desk_withdraw%%') AS withdrawn
  FROM desk_directives dd LEFT JOIN decisions d ON d.decision_id = dd.decision_id
 WHERE dd.trade_date = %(d)s AND dd.created_at <= %(t)s
 ORDER BY dd.created_at
"""
_SQL_PASSES = """/* eg:w7a_passes */
SELECT id, task_id, line_key, event_ref, codes, kind, reason, readings, created_at FROM desk_pass_ledger
 WHERE trade_date = %(d)s AND created_at <= %(t)s ORDER BY id
"""
#: 放过账「哪本账」一列(记分那一路迁移 0353 `desk_pass_ledger.book`)· 先看列在不在 ⇒ 不在就不读(不报错 · 印「没标哪本账」)
_SQL_PASS_BOOK_COL = """/* eg:w7a_pass_book_col */
SELECT 1 AS ok FROM information_schema.columns
 WHERE table_schema = current_schema() AND table_name = 'desk_pass_ledger' AND column_name = 'book' LIMIT 1
"""
_SQL_PASS_BOOK = """/* eg:w7a_pass_book */
SELECT id, book FROM desk_pass_ledger WHERE trade_date = %(d)s AND created_at <= %(t)s
"""
#: 三本账中文(一个家 `src/core/newsys_words.BOOK_ZH`)
from src.core.newsys_words import BOOK_ZH as _BOOK_ZH  # noqa: E402

_SQL_NAMED = """/* eg:w7a_named */
SELECT trade_date, code, by_task, note, created_at FROM desk_watch_names
 WHERE trade_date = %(d)s AND created_at <= %(t)s ORDER BY created_at
"""
_SQL_REJECTIONS = """/* eg:w7a_rejections */
SELECT id, task_id, code, action, reasons, facts, created_at FROM desk_quick_check_rejections
 WHERE trade_date = %(d)s AND created_at <= %(t)s ORDER BY id
"""
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def unreadable_positions(positions: Iterable[Mapping[str, Any]]) -> list[str]:
    """市值与成本**都**读不到的持仓(展示读方不拿 0 充数 · 评审 12-04 S-6 · 住面板这边:面板源码不许 import `src.feishu` · 底图 / 日报经 `night_base_map.holdings_cap` 引这里)."""
    return [
        str(p.get("code"))
        for p in positions
        if p.get("market_value") is None and p.get("cost_value") is None
    ]


def cap_missing(missing: list[str], gear_cap_pct: Any = None) -> dict[str, Any]:
    """只数上限这一格「读不到 · 记缺」(有持仓市值与成本都读不到 ⇒ 不算 · 不当 0 · 不标「按成本算」)·
    与 `max_holdings_actual` 同形(`n=None` · 各读方见 None 印「—」并照登 `line`)."""
    return {
        "n": None,
        "gear_cap_pct": gear_cap_pct,
        "avg_pos_pct": None,
        "avg_basis": "missing",
        "n_positions": None,
        "raw": None,
        "missing_codes": list(missing),
        "line": f"只数上限读不到 · 记缺({len(missing)} 只持仓市值与成本都读不到:"
        + "、".join(missing[:6])
        + (" 等" if len(missing) > 6 else "")
        + " · 不拿 0 充数)",
    }


def pool_asof(
    conn: Any, cluster_key: str, as_of: datetime, *, include_removed: bool = False
) -> list[dict[str, Any]]:
    """簇核心池「那一刻是谁」(全盘复盘 12-03 · 路 C 回执 C-3 交路 D):机器行读版本库 `theme_cluster.machine_pool_asof`
    (现行表里机器行每次刷新先删后插 ⇒ 过去截点的机器行在现行表里已经没了)· 模型行与被删的行照读现行表(截至 as_of)。
    版本库那天还没有任何一版(0357 上线前的日子)⇒ 退回现行表的机器行并在每行标 `pool_basis='current_table'`(不假装是当时)。"""
    from src.db import theme_cluster as tc

    # 评审 12-04 S-7:截点先归一成带时区(与 `pool_of` 同一个 `_aware` · 无时区 = 北京时间)· 版本库数据日按**北京日历**取
    #   (传进来的是 UTC 等别的时区时 `as_of.date()` 会差一天)
    as_of = tc._aware(as_of)
    data_day = as_of.astimezone(tc._CN).date()
    rows = tc.pool_of(conn, cluster_key, as_of, include_removed=True)
    keep = [r for r in rows if str(r.get("source")) != "machine" or r.get("removed")]
    snap = tc.machine_pool_asof(conn, cluster_key, data_day, as_of=as_of)
    if snap is None:
        mach = [
            {**r, "pool_basis": "current_table"}
            for r in rows
            if str(r.get("source")) == "machine" and not r.get("removed")
        ]
    else:
        have = {str(r["code"]) for r in keep}
        mach = [
            {
                "code": str(p.get("code")),
                "role": p.get("role"),
                "source": "machine",
                "trade_date": snap.get("from_date"),
                "basis": p.get("basis"),
                "removed": False,
                "updated_at": snap.get("computed_at"),
                "pool_basis": "versions",
            }
            for p in snap.get("pool") or []
            if str(p.get("code")) not in have
        ]
    out = [*keep, *mach]
    out = [r for r in out if include_removed or not r.get("removed")]
    order = getattr(tc, "_ROLE_ORDER", {})
    return sorted(out, key=lambda r: (order.get(str(r.get("role")), 9), str(r.get("code"))))


def load_market3(conn: Any, plan_date: date, now: datetime) -> dict[str, Any]:
    """市场卡三行的读数(D-4 · 只读):主线度此刻(`mainline_degree.market_mainline_degree`)· 多周市道 · 服务日机器锚(五亏六赚计数 · 亏钱闸收盘)."""
    from src.analytics import env_gear as eg
    from src.analytics.mainline_degree import market_mainline_degree, multiweek
    from src.db.env_gear_store import latest_daily

    env = latest_daily(conn, for_trade_date=plan_date)
    out: dict[str, Any] = {
        "degree": market_mainline_degree(conn, now),
        "multiweek": multiweek(conn, now.date()),
        "env": env,
    }
    if env:
        out["two_counts"] = eg.two_counts(env.get("readings") or None)
    return out


def _try(conn: Any, notes: list[str], what: str, fn: Any, default: Any) -> Any:
    """一段一层保存点:读挂只让那一段缺位(notes 记一句 · 不当成「没有」)."""
    try:
        with conn.transaction():
            return fn()
    except Exception as e:  # noqa: BLE001 · 旁路读数 · 一段挂只少一段
        notes.append(f"{what}读不到({type(e).__name__}: {str(e)[:80]})")
        return default


def load_surface(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    *,
    held_codes: Sequence[str] = (),
    n: int | None = None,
) -> dict[str, Any]:
    """两屏共用的取数(只读 · 截至 `as_of`):最强的线(`strongest_lines`)∪ 持仓所在线的那一拍 · 成员表最新一拍 ·
    当天的判断栏 · 执行官的指令 / 放过 / 点名 / 拒单 · 真名 · 两张榜上的对象(`objects` · 派工单 F2-2 · 加法)。
    每段一层保存点,读挂写进 `notes`(那一段缺位,不是「没有」)。"""
    out = _load_surface_core(conn, trade_date, as_of, held_codes=held_codes, n=n)
    notes: list[str] = out["notes"]
    out["objects"] = _try(
        conn,
        notes,
        "两张榜上的对象",
        lambda: load_objects(
            conn, trade_date, as_of, held_codes=held_codes, members=out.get("members") or []
        ),
        None,
    )
    return out


def _load_surface_core(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    *,
    held_codes: Sequence[str] = (),
    n: int | None = None,
) -> dict[str, Any]:
    from src.db.card_judgement import list_judgements
    from src.fetch.line_facts import STRONGEST_SURFACE_N, strongest_lines

    notes: list[str] = []
    top_n = STRONGEST_SURFACE_N if n is None else n
    out: dict[str, Any] = {"as_of": as_of, "notes": notes, "lines": [], "members": []}
    top = _try(
        conn, notes, "最强的线", lambda: strongest_lines(conn, trade_date, as_of, top_n), None
    )
    if top is None:
        out["empty_why"] = "线表读不到(" + (notes[-1] if notes else "原因缺") + ")—— 不等于没有线"
        return out
    mt = _try(
        conn,
        notes,
        "成员表最新一拍",
        lambda: (_rows(conn, _SQL_MEMBER_TICK, {"d": trade_date, "t": as_of}) or [{}])[0].get("t"),
        None,
    )
    out["member_tick_ts"] = mt
    members = (
        _try(
            conn, notes, "成员表", lambda: _rows(conn, _SQL_MEMBERS, {"d": trade_date, "t": mt}), []
        )
        if mt is not None
        else []
    )
    out["members"] = members
    if not top:
        return out
    tick = top[0].get("tick_ts")
    out["tick_ts"] = tick
    held = {str(c) for c in held_codes}
    held_lines = [
        str(m.get("line_key"))
        for m in members
        if m.get("line_key")
        and (str(m.get("code")) in held or m.get("surface_reason") == "holding")
    ]
    keys = [str(r["line_key"]) for r in top]
    extra = [k for k in dict.fromkeys(held_lines) if k not in keys]
    rows = _try(
        conn,
        notes,
        "线表那一拍",
        lambda: _rows(conn, _SQL_LINE_ROWS, {"d": trade_date, "t": tick, "keys": keys + extra}),
        [],
    )
    by_key = {str(r.get("line_key")): r for r in rows}
    rank_of = {str(r["line_key"]): r.get("rank") for r in top}
    lines: list[dict[str, Any]] = []
    for k in keys + extra:
        r = by_key.get(k) or next(
            (dict(t) for t in top if str(t.get("line_key")) == k), {"line_key": k}
        )
        lines.append({**r, "rank": rank_of.get(k), "in_top": k in rank_of})
    out["lines"] = lines

    def _judgements() -> tuple[dict[str, Any], dict[str, Any]]:
        js = list_judgements(conn, service_date=trade_date, as_of=as_of)
        return (
            {str(j["object_key"]): j for j in js if j.get("kind") == "line"},
            {str(j["object_key"]): j for j in js if j.get("kind") == "stock"},
        )

    lj, sj = _try(conn, notes, "判断栏", _judgements, ({}, {}))
    out["line_judgements"], out["stock_judgements"] = lj, sj
    p = {"d": trade_date, "t": as_of}
    out["directives"] = _try(conn, notes, "指令账", lambda: _rows(conn, _SQL_DIRECTIVES, p), [])
    out["passes"] = _try(conn, notes, "放过账", lambda: _rows(conn, _SQL_PASSES, p), [])
    if out["passes"] and _try(
        conn, notes, "放过账哪本账一列(在不在)", lambda: _rows(conn, _SQL_PASS_BOOK_COL, {}), []
    ):
        bk = {
            r["id"]: r.get("book")
            for r in _try(conn, notes, "放过账哪本账", lambda: _rows(conn, _SQL_PASS_BOOK, p), [])
        }
        for x in out["passes"]:
            x["book"] = bk.get(x.get("id"))
    out["named"] = _try(conn, notes, "点名", lambda: _rows(conn, _SQL_NAMED, p), [])
    out["rejections"] = _try(conn, notes, "拒单留痕", lambda: _rows(conn, _SQL_REJECTIONS, p), [])
    codes = sorted(
        {str(m.get("code")) for m in members}
        | {str(r.get("leader_code")) for r in lines if r.get("leader_code")}
    )
    out["names"] = _try(
        conn,
        notes,
        "真名",
        lambda: {str(r["code"]): r.get("name") for r in _rows(conn, _SQL_NAMES, {"codes": codes})},
        {},
    )
    return out


# ════════════════════════════════════ 两张榜上的对象(派工单 F2-2 · DEC-341 · 加法)════════════════════════════════════

#: 对象状态(机器初判 / 模型裁定)的严重度 → 框头芯片色(派发确认 / 待分流 = 黄 · 要看一眼)
_OBJ_STATE_TONE: dict[str, str] = {
    "distribution": "unknown",
    "pending_split": "unknown",
    "normal": "up",
    "reaccumulate": "watch",
}


def holding_object_keys(members: Iterable[Mapping[str, Any]], held: set[str]) -> list[str]:
    """持仓所在对象(纯函数):每只持仓在成员表那一拍的归属线 · 题材簇 · 板块(去重保序)."""
    out: list[str] = []
    for m in members:
        if not (str(m.get("code")) in held or m.get("surface_reason") == "holding"):
            continue
        for k in (m.get("line_key"), m.get("cluster_key"), *(m.get("board_keys") or [])):
            if k and str(k) not in out:
                out.append(str(k))
    return out


_SQL_OBJ_ROWS = """/* eg:f2_object_rows */
SELECT * FROM line_tick_5min WHERE trade_date = %(d)s AND tick_ts = %(t)s AND line_key = ANY(%(keys)s)
"""
_SQL_HOME_PREV = """/* eg:f2_home_prev */
SELECT id, prev_cluster_key, prev_basis, evidence FROM stock_line_ruling WHERE id = ANY(%(ids)s)
"""


def load_objects(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    *,
    held_codes: Sequence[str] = (),
    members: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """两张榜上的对象 ∪ 持仓所在对象(只读 · 截至 `as_of` · 每段一层保存点 · 读挂写进 `notes`)⇒
    {strength, capacity(两张榜原样), keys, rows{键: 线表那一拍}, states{键: object_state + machine_* + evidence_n},
    pools{簇键: [池成员]}, cluster_lines{簇键: [成员线]}, seesaw: [...], homes{码: 归属裁定 + prev}, notes}."""
    from src.db.desk_floors import object_state
    from src.db.line_state_ruling import effective_home_rulings, effective_rulings
    from src.fetch.line_facts import BOARD_TOP_N, capacity_board, strength_board

    notes: list[str] = []
    out: dict[str, Any] = {"notes": notes}
    sb = _try(conn, notes, "强度榜", lambda: strength_board(conn, as_of, BOARD_TOP_N), None)
    cb = _try(conn, notes, "容量榜", lambda: capacity_board(conn, as_of, BOARD_TOP_N), None)
    out["strength"], out["capacity"] = sb, cb
    held = {str(c) for c in held_codes}
    keys: list[str] = []
    for b in (sb, cb):
        for r in [*((b or {}).get("rows") or []), *((b or {}).get("blocked") or [])]:
            k = str(r.get("object_key") or "")
            if k and k not in keys:
                keys.append(k)
    hold_keys = holding_object_keys(members, held)
    out["holding_keys"] = hold_keys
    keys += [k for k in hold_keys if k not in keys]
    out["keys"] = keys
    tick = (sb or {}).get("tick_ts") or (cb or {}).get("tick_ts")
    rows = (
        _try(
            conn,
            notes,
            "对象那一拍的线表行",
            lambda: _rows(conn, _SQL_OBJ_ROWS, {"d": trade_date, "t": tick, "keys": keys}),
            [],
        )
        if tick is not None and keys
        else []
    )
    out["rows"] = {str(r.get("line_key")): r for r in rows}
    rul = (
        _try(conn, notes, "状态裁定", lambda: effective_rulings(conn, keys, as_of), {})
        if keys
        else {}
    )
    states: dict[str, Any] = {}
    for k in keys:
        st = _try(conn, notes, f"{k} 状态", lambda k=k: dict(object_state(conn, k, as_of)), None)
        if st is None:
            continue
        r = out["rows"].get(k) or {}
        mb = r.get("machine_basis")
        mb = json.loads(mb) if isinstance(mb, str) else mb
        st["machine_at"] = r.get("tick_ts")
        st["machine_basis"] = mb if isinstance(mb, Mapping) else None
        cls = (st["machine_basis"] or {}).get("classes")
        st["machine_n"] = len(cls) if isinstance(cls, list) else None
        ev = (rul.get(k) or {}).get("evidence")
        st["evidence_n"] = len(ev) if isinstance(ev, list) else None
        states[k] = st
    out["states"] = states
    clusters = [k for k in keys if k.startswith("cluster:")]
    if clusters:
        from src.db import theme_cluster as tc

        out["pools"] = {
            k: _try(conn, notes, f"{k} 核心池", lambda k=k: pool_asof(conn, k, as_of), [])
            for k in clusters
        }
        out["cluster_lines"] = {
            k: _try(conn, notes, f"{k} 成员线", lambda k=k: tc.lines_of_cluster(conn, k, as_of), [])
            for k in clusters
        }
    else:
        out["pools"], out["cluster_lines"] = {}, {}
    from src.fetch.seesaw_pairs import live_spread

    out["seesaw"] = _try(conn, notes, "跷跷板", lambda: live_spread(conn, as_of), None)
    codes = sorted({str(m.get("code")) for m in members if m.get("code")})
    homes = (
        _try(conn, notes, "归属裁定", lambda: effective_home_rulings(conn, codes, as_of), {})
        if codes
        else {}
    )
    ids = [int(h["id"]) for h in homes.values() if h.get("id") is not None]
    prev = (
        {
            int(r["id"]): r
            for r in _try(
                conn, notes, "归属裁定之前", lambda: _rows(conn, _SQL_HOME_PREV, {"ids": ids}), []
            )
        }
        if ids
        else {}
    )
    out["homes"] = {
        c: {**h, **{k: v for k, v in (prev.get(int(h["id"])) or {}).items() if k != "id"}}
        for c, h in homes.items()
        if h.get("id") is not None
    }
    pool_codes = sorted({str(p.get("code")) for ps in out["pools"].values() for p in ps or []})
    out["names"] = (
        _try(
            conn,
            notes,
            "核心池真名",
            lambda: {
                str(r["code"]): r.get("name")
                for r in _rows(conn, _SQL_NAMES, {"codes": pool_codes})
            },
            {},
        )
        if pool_codes
        else {}
    )
    return out


def home_pair_text(
    code: str,
    m: Mapping[str, Any],
    homes: Mapping[str, Any],
    obj_names: Mapping[str, Any] | None = None,
) -> str:
    """归属两栏(纯函数):机器推断 X ‖ 模型裁定 Y〔谁 · 几点 · 依据几条 · 待重判〕· 没有有效裁定 ⇒ 模型那栏写没裁."""
    from src.desk_panel.newsys import obj_label

    h = homes.get(code) if isinstance(homes, Mapping) else None
    lk = m.get("line_key")
    on = dict(obj_names or {})
    if not h:
        basis = HOME_BASIS_ZH.get(str(m.get("home_basis") or ""), "推断")
        return f"机器{basis} {obj_label(lk, on.get(str(lk))) if lk else '—'} ‖ 模型裁定 —(没裁)"
    tgt = h.get("cluster_key") or ("none" if h.get("is_none") else None)
    ev = h.get("evidence")
    ev = json.loads(ev) if isinstance(ev, str) else ev
    n_ev = len(ev) if isinstance(ev, list) else None
    bits = [
        str(h.get("source_task") or ""),
        hm(h.get("created_at")) or "",
        f"依据 {n_ev} 条" if n_ev is not None else "",
        f"待重判 {h.get('rejudge_trigger') or ''}".strip() if h.get("rejudge_due") else "",
    ]
    prev = h.get("prev_cluster_key")
    return (
        f"机器推断 {obj_label(prev, on.get(str(prev))) if prev else '—'} ‖ 模型裁定 "
        + ("个股行情(不归线)" if tgt == "none" else obj_label(tgt, on.get(str(tgt))))
        + f"〔{' · '.join(b for b in bits if b)}〕"
    )


def _board_where(
    k: str, strength: Any, capacity: Any
) -> tuple[list[str], dict[str, Any] | None, bool]:
    """对象在哪张榜(强度 #n / 容量 #n)· 榜上那一行 · 被拦没有."""
    where: list[str] = []
    row: dict[str, Any] | None = None
    blocked = False
    for zh, b in (("强度榜", strength), ("容量榜", capacity)):
        for r in (b or {}).get("rows") or []:
            if str(r.get("object_key")) == k:
                where.append(f"{zh} #{r.get('rank')}")
                row = row or dict(r)
        for r in (b or {}).get("blocked") or []:
            if str(r.get("object_key")) == k:
                where.append(f"{zh} · 被拦")
                row = row or dict(r)
                blocked = True
    return where, row, blocked


def _reading_chip(row: Mapping[str, Any] | None) -> list[tuple[str, str, str]]:
    r = row or {}

    def pct(v: Any) -> str:
        x = _num(v)
        return "—" if x is None else f"{x:.1f}%"

    def num(v: Any, unit: str = "") -> str:
        x = _num(v)
        return "—" if x is None else f"{x:g}{unit}"

    return [
        ("封板占比", pct(r.get("sealed_share")), "up"),
        ("成员涨幅中位", pct(r.get("member_pct_median")), ""),
        ("封板", num(r.get("n_sealed"), " 家"), ""),
        ("成员", num(r.get("n_members"), " 只"), ""),
        ("成交额", num(r.get("amount_yi"), " 亿"), ""),
        ("对近 10 日峰", num(r.get("peak10_ratio")), ""),
    ]


def objects_view(
    raw: Mapping[str, Any], *, day: date, latest: Mapping[str, Any] | None
) -> dict[str, Any] | None:
    """`load_surface(...)["objects"]` → 面板「线 → 票」的对象框(纯函数)· 读挂 / 没取 ⇒ None.

    ⇒ {tick, frames: [{key, title, kind, where, blocked, holding, state, state_text, head, pool, members, empty}], blocked: [...],
    seesaw: [一行一对], why(两张榜都没有一拍 ⇒ 原因), notes}。"""
    from src.desk_panel.newsys import (
        OBJ_KIND_ZH,
        POOL_ROLE_ZH,
        SOURCE_ZH,
        obj_kind,
        obj_label,
        state_pair_text,
    )

    ob = raw.get("objects") if isinstance(raw, Mapping) else None
    if not isinstance(ob, Mapping):
        return None
    names = {**dict(raw.get("names") or {}), **dict(ob.get("names") or {})}
    sj = dict(raw.get("stock_judgements") or {})
    by_code = (latest or {}).get("by_code") if latest else None
    members = list(raw.get("members") or [])
    homes = ob.get("homes") or {}
    strength, capacity = ob.get("strength"), ob.get("capacity")
    rows_by_key = ob.get("rows") or {}
    held_keys = set(ob.get("holding_keys") or [])
    obj_names: dict[str, Any] = {}
    for b in (strength, capacity):
        for r in [*((b or {}).get("rows") or []), *((b or {}).get("blocked") or [])]:
            if r.get("object_key") and r.get("name"):
                obj_names.setdefault(str(r["object_key"]), r.get("name"))
    for k, r in rows_by_key.items():
        if r.get("line_name"):
            obj_names.setdefault(str(k), r.get("line_name"))
    frames: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for k in ob.get("keys") or []:
        where, brow, is_blocked = _board_where(k, strength, capacity)
        trow = rows_by_key.get(k) or brow or {}
        st = (ob.get("states") or {}).get(k)
        kind = obj_kind(k)
        cl_lines = set((ob.get("cluster_lines") or {}).get(k) or [])
        if kind == "cluster":
            mem = [
                m
                for m in members
                if m.get("cluster_key") == k or str(m.get("line_key")) in cl_lines
            ]
        elif kind == "board":
            mem = [m for m in members if k in (m.get("board_keys") or [])]
        else:
            mem = [m for m in members if str(m.get("line_key")) == k]
        mem = sorted(mem, key=member_sort_key)
        views = []
        for m in mem:
            mv = member_view(m, names=names, desk=by_code, stock_judgements=sj)
            mv["home_pair"] = home_pair_text(str(m.get("code") or ""), m, homes, obj_names)
            views.append(mv)
        in_mem = {str(m.get("code")) for m in mem}
        pool = [
            {
                "code": str(p.get("code")),
                "name": names.get(str(p.get("code"))),
                "role": POOL_ROLE_ZH.get(str(p.get("role") or ""), str(p.get("role") or "—")),
                "source": SOURCE_ZH.get(str(p.get("source") or ""), str(p.get("source") or "—")),
                "in_members": str(p.get("code")) in in_mem,
            }
            for p in (ob.get("pools") or {}).get(k) or []
        ]
        st_key = str((st or {}).get("state") or "")
        name = scrub_text(trow.get("line_name") or trow.get("name"), 40) or None
        frame = {
            "key": k,
            "kind": kind,
            "kind_zh": OBJ_KIND_ZH.get(kind, kind),
            "title": obj_label(k, name),
            "where": where or (["持仓所在对象 · 不在两张榜前列"] if k in held_keys else []),
            "holding": k in held_keys,
            "blocked": is_blocked,
            "blocked_why": (brow or {}).get("blocked_why"),
            "tick": hm(trow.get("tick_ts"), day),
            "state_text": state_pair_text(st)
            if st
            else "机器初判 —(状态读不到) ‖ 模型裁定 —(没裁)",
            "state_tone": _OBJ_STATE_TONE.get(st_key, ""),
            "head": _reading_chip(trow),
            "members": views,
            "pool": pool,
            "empty": (
                f"成员表这一拍没有挂在这个对象下的票(line_member_tick @{hm(raw.get('member_tick_ts'), day) or '—'})"
            ),
        }
        (blocked if is_blocked else frames).append(frame)
    seesaw = ob.get("seesaw")
    seesaw_rows: list[str] | None = None
    if isinstance(seesaw, list):
        seesaw_rows = []
        for x in seesaw:
            if not isinstance(x, Mapping):
                continue
            sp = _num(x.get("spread"))
            ch = _num(x.get("change"))
            seesaw_rows.append(
                f"{x.get('a_name') or x.get('a_key')} ↔ {x.get('b_name') or x.get('b_key')}"
                f"({'此消彼长' if x.get('direction') == 'opposite' else '同涨同跌'}"
                f" · 短窗相关 {_num(x.get('corr20')) if x.get('corr20') is not None else '—'}"
                f" · 长窗相关 {_num(x.get('corr120')) if x.get('corr120') is not None else '—'})"
                f" · 此刻强弱差 {'—' if sp is None else f'{sp:+.2f}'}"
                f"{'' if ch is None else f'(较上一拍 {ch:+.2f})'}"
                + (" · 🔁 这一拍翻了" if x.get("flipped") else "")
                + (f" · 缺:{x.get('missing')}" if x.get("missing") else "")
            )
    why = None
    if not (strength or {}).get("rows") and not (capacity or {}).get("rows"):
        why = (strength or {}).get("why") or (capacity or {}).get("why") or "两张榜读不到"
    return {
        "tick": hm((strength or {}).get("tick_ts") or (capacity or {}).get("tick_ts"), day),
        "frames": frames,
        "blocked": blocked,
        "seesaw": seesaw_rows,
        "why": why,
        "notes": list(ob.get("notes") or []),
    }


__all__ = [
    "cap_missing",
    "load_market3",
    "entry_fit_text",
    "pool_asof",
    "unreadable_positions",
    "holding_object_keys",
    "home_pair_text",
    "load_objects",
    "objects_view",
    "MARKET_LINE_CELLS",
    "MEMBER_COLUMNS",
    "MEMBER_HEAD",
    "CITED_STATE_ZH",
    "cited_state",
    "cited_summary",
    "cited_text",
    "reading_null_text",
    "reading_text",
    "rejection_cited",
    "member_cells",
    "cell_text",
    "market_line",
    "BUYABILITY_ZH",
    "DESK_KIND_ZH",
    "FLOOR_ZH",
    "FORM_COLS",
    "FORM_ZH",
    "HOME_BASIS_ZH",
    "LINE_STATE_ZH",
    "MISSING_UNSAID",
    "MISSING_ZH",
    "ROLE_ORDER",
    "ROLE_ZH",
    "conclusion_text",
    "count_cell",
    "desk_latest",
    "directive_conclusion",
    "entry_text",
    "forms_text",
    "judgement_view",
    "line_view",
    "load_surface",
    "member_sort_key",
    "member_view",
    "missing_text",
    "pct_cell",
    "stock_judgement_view",
    "surface_view",
]
