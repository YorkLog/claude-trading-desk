"""新系统展示面的词表与一句话拼法(派工单 F · 2026-11-27 · 纯函数 · 不读库 · 不依赖飞书栈).

三本账 · 谁在推(原因词线 / 题材簇 / 板块 / 单票事件)· 两种止损 + 复核点 · 次日预期表三支 · 打法表逐行 · 机器初判 ‖ 模型裁定。
**一个家**:看板共用件 `src/feishu/dash_cards.py`(加 html 版 `*_html`)与本地作战面板 `src/desk_panel/newsys.py`(面板守卫不许
`import src.feishu`)都从这里取 —— 要改词只改这里。读数的人话名走读数字典(`reading_dictionary.reading(key).name` · 值按单位取位
`display_value`)· 查不到 ⇒ 原键照印(不编)。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: 统一「没有值」(与 `dash_cards.DASH` 同一个字)
DASH = "—"


def is_blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


#: 三本账(与买入五行 `basis_readings.book` · `playbook.BOOKS` 同一个闭集)
BOOK_ZH: dict[str, str] = {"trend": "顺势", "contra": "逆向", "event": "事件"}
#: 账开不开(`playbook.BOOK_OPEN`)
BOOK_OPEN_ZH: dict[str, str] = {"on": "开", "half": "半开", "off": "关"}
#: 对象键前缀 → 种类(五行第 ① 行「谁在推」四类 · 候选池 `stock`)
OBJ_KIND_ZH: dict[str, str] = {
    "reason": "原因词线",
    "line": "原因词线",
    "cluster": "题材簇",
    "board": "板块",
    "event": "单票事件",
    "stock": "票",
}
#: 对象状态(机器初判 `line_tick_5min.machine_state` · 模型裁定 `line_state_ruling.state` · 旧线表 `line_state` 三个词一并认)
OBJ_STATE_ZH: dict[str, str] = {
    "normal": "正常",
    "ok": "正常",
    "pending_split": "待分流",
    "distribution": "派发确认",
    "distribute_confirmed": "派发确认",
    "reaccumulate": "再吸筹",
    "unknown": "判不出",
    "not_tracked": "没有状态表",
    "not_applicable": "不适用",
}
#: 簇核心池角色(`theme_cluster_pool.role`)· 线内角色(成员表 `role`)
POOL_ROLE_ZH: dict[str, str] = {
    "leader": "龙头",
    "front": "前排",
    "core": "中军",
    "elastic": "弹性",
    "catch_up": "补涨候选",
    "follower": "跟风",
}
#: 来源(机器初归 / 模型增删)
SOURCE_ZH: dict[str, str] = {"machine": "机器", "model": "模型", "pool": "核心池"}
#: 把握档(`risk.conviction` · 只是说法 · 机器不据它算上限)
CONVICTION_ZH: dict[str, str] = {"probe": "试错", "confirm": "确认", "full": "主升"}
#: 止损锚(`risk.stop_anchor.kind`)
STOP_ANCHOR_ZH: dict[str, str] = {
    "support_low": "支撑下沿",
    "breakout_level": "突破位",
    "day_low": "当日低点",
    "event_day_low": "事件日低点",
    "strong_cost": "强手成本带下沿",
    "ignition": "点火位",
    "ma5": "5 日均线",
    "ma10": "10 日均线",
    "ma20": "20 日均线",
    "vwap": "分时均价",
    "other": "其他",
}
#: 结构止损口径(`stop_basis` · 腿上 `mechanical_checks.stop_basis` 写 `intraday` = 盘中一碰)
STOP_BASIS_ZH: dict[str, str] = {
    "hold_15m": "跌破后 15 分钟没收回",
    "close": "收盘在其下",
    "touch": "盘中一碰",
    "intraday": "盘中一碰",
}
#: 次日预期表三支(`expect_settlement.BRANCHES` 同序)
EXPECT_BRANCHES: tuple[str, ...] = ("beat", "inline", "miss")
EXPECT_BRANCH_ZH: dict[str, str] = {"beat": "超预期", "inline": "符合", "miss": "不及"}
#: 卖出腿的类别(到价行 `facts.category` · 包 C)
LEG_KIND_ZH: dict[str, str] = {
    "structure_stop": "结构止损",
    "disaster_stop": "灾难止损",
    "review_point": "复核点",
}
#: 哨兵落对象四选一 · 级别 · 新鲜度 · 正负面(机器标 `polarity_hint` · 哨兵裁 `polarity`)· 竞价后资金确认
DISPOSAL_ZH: dict[str, str] = {
    "pool": "进候选池",
    "watch": "点名盯盘",
    "map": "映射到对象",
    "skip": "不做",
}
LEVEL_ZH: dict[str, str] = {"macro": "宏观", "industry": "产业", "company": "公司"}
FRESH_ZH: dict[str, str] = {"first": "首次", "reconfirm": "再确认"}
POLARITY_ZH: dict[str, str] = {
    "positive": "正面",
    "negative": "负面",
    "neutral": "中性",
    "maybe_positive": "可能正面",
    "maybe_negative": "可能负面",
    "unclear": "说不清",
}
MONEY_VERDICT_ZH: dict[str, str] = {
    "confirmed": "资金确认了",
    "not_confirmed": "资金没确认",
    "unknown": "判不出",
}
#: 隔夜事实的来源(`overnight_fact_list.source` · 快讯一路 `fact_ref='cls:<id>'`)
FACT_SOURCE_ZH: dict[str, str] = {
    "hard_facts": "硬事实",
    "event_inbox": "事件收件箱",
    "cls_telegraph": "财联社快讯",
}
#: 卖出腿到价执行官没裁时机器怎么办(取代旧说法 · 包 C 的 `desk_fill.unruled_leg_shares`)
UNRULED_LEG_RULE = "没裁 ⇒ 机器照腿办(止损类代卖 · 复核点兜底卖三分之一)"
#: 环境档在新系统里管的是哪本账(逆向 / 事件账不受档位锁 · 包 A)
TREND_BUDGET_LABEL = "顺势账预算"
LOSS_GATE_SCOPE = "只管顺势账"
#: 读不到上游函数 / 表还没建时的统一说法(卡面写明等什么 · 不自己算)
NOT_BUILT = "未建"


def zh_of(table: Mapping[str, str], v: Any) -> str:
    """词表取中文 · 查不到原样印 · 空 ⇒「—」."""
    if is_blank(v):
        return DASH
    return table.get(str(v), str(v))


def obj_kind(key: Any) -> str:
    """对象键 → 前缀(`reason` / `cluster` / `board` / `event`)· 6 位码 ⇒ `stock` · 认不出 ⇒ ""."""
    k = str(key or "").strip()
    if ":" in k:
        return k.split(":", 1)[0]
    return "stock" if len(k) == 6 and k.isdigit() else ""


#: 放过账里的占位线键(没有线键的叫醒被放过时记的 · 不是一条线 · `desk_act.EVENT_PASS_LINE_KEY` 等)→ 白话
PASS_PLACEHOLDER_ZH: dict[str, str] = {
    "single_stock_event": "单票事件",
    "panic_leg": "恐慌格叫醒",
    "tail_must_answer": "尾盘窗必答",
}


def obj_label(key: Any, name: Any = None) -> str:
    """对象键 → 给人看的一句「名(种类)」:`reason:机器人` ⇒「机器人(原因词线)」· `event:12` ⇒「单票事件 #12」·
    放过账占位键(`single_stock_event` 等)⇒ 白话(不当成一条不认识的线)."""
    k = str(key or "").strip()
    if not k:
        return DASH
    if k in PASS_PLACEHOLDER_ZH:
        return PASS_PLACEHOLDER_ZH[k]
    kind = obj_kind(k)
    body = k.split(":", 1)[1] if ":" in k else k
    if kind == "event":
        return f"单票事件 #{body}"
    shown = str(name).strip() if name and str(name).strip() else body
    kz = OBJ_KIND_ZH.get(kind, "")
    return f"{shown}({kz})" if kz else shown


def _hm(v: Any) -> str:
    """时刻 → HH:MM(datetime / ISO 串 / 已是 HH:MM)· 空 ⇒ ""."""
    if v is None or v == "":
        return ""
    if hasattr(v, "strftime"):
        try:
            from src.core.time_utils import _CN_TZ  # noqa: PLC2701

            vv = v.astimezone(_CN_TZ) if getattr(v, "tzinfo", None) else v
            return vv.strftime("%H:%M")
        except Exception:  # noqa: BLE001 · 时区换不动 ⇒ 原样取
            return v.strftime("%H:%M")
    s = str(v)
    if len(s) >= 16 and s[10] in ("T", " "):
        return s[11:16]
    return s[:5]


def reading_text(r: Any) -> str:
    """一条所引读数 `{key, v, as_of, obj?}` → 「人话名 值 @as_of(对象)」(字典里查不到 ⇒ 原键)· 不是读数形状 ⇒ 原样."""
    if not isinstance(r, Mapping):
        return DASH if is_blank(r) else str(r)
    key = str(r.get("key") or "")
    name, shown = key, r.get("v")
    try:
        from src.core import reading_dictionary as rd

        name = str((rd.reading(key) or {}).get("name") or "").strip() or key
        shown = rd.display_value(key, r.get("v"))
    except Exception:  # noqa: BLE001 · 字典读不出 ⇒ 原键原值
        shown = DASH if r.get("v") is None else str(r.get("v"))
    at = f" @{r['as_of']}" if r.get("as_of") else ""
    obj = f"({obj_label(r['obj'])})" if r.get("obj") else ""
    return f"{name or DASH} {shown}{at}{obj}"


def readings_text(rs: Any, *, sep: str = " · ") -> str:
    items = rs if isinstance(rs, list | tuple) else ([rs] if rs else [])
    return sep.join(reading_text(x) for x in items) or DASH


# ── 机器初判 ‖ 模型裁定(凡是状态 · 归属有两栏的地方并排印:谁判的 · 几点 · 依据几条)──


def state_pair_parts(st: Mapping[str, Any] | None) -> tuple[str, str]:
    """一个对象的状态两栏(纯函数)⇒ (机器初判一句, 模型裁定一句).

    认的键(宽容读 · 来自 `desk_floors.object_state` ∪ 线表那一拍 ∪ `line_state_ruling` 有效裁定):
    `machine_state` · `machine_n`(机器依据几条 · 缺 ⇒ 数 `machine_basis.classes`)· `machine_at`(那一拍)·
    `state` · `source`(`model` ⇔ 有有效模型裁定)· `ruled_by` · `ruled_at` · `evidence_n`(缺 ⇒ 数 `evidence`)· `valid_until`。
    """
    if not st:
        return (f"机器初判 {DASH}", "模型裁定 —(没裁)")
    ms = st.get("machine_state")
    if ms is None and st.get("source") != "model":
        ms = st.get("state")
    mn = st.get("machine_n")
    if mn is None:
        cls = (
            (st.get("machine_basis") or {}).get("classes")
            if isinstance(st.get("machine_basis"), Mapping)
            else None
        )
        mn = len(cls) if isinstance(cls, list) else None
    m_bits = [
        b for b in (_hm(st.get("machine_at")), f"依据 {mn} 条" if mn is not None else "") if b
    ]
    machine = f"机器初判 {zh_of(OBJ_STATE_ZH, ms)}" + (
        f"〔{' · '.join(m_bits)}〕" if m_bits else ""
    )
    if st.get("source") == "model":
        en = st.get("evidence_n")
        if en is None and isinstance(st.get("evidence"), list):
            en = len(st["evidence"])
        bits = [
            str(st.get("ruled_by") or "") or "",
            _hm(st.get("ruled_at")),
            f"依据 {en} 条" if en is not None else "",
        ]
        vu = st.get("valid_until")
        if vu:
            bits.append(f"有效到 {str(vu)[:16].replace('T', ' ')}")
        model = (
            f"模型裁定 {zh_of(OBJ_STATE_ZH, st.get('state'))}〔{' · '.join(b for b in bits if b)}〕"
        )
    else:
        model = "模型裁定 —(没裁 · 按机器初判)"
    return machine, model


def state_pair_text(st: Mapping[str, Any] | None) -> str:
    """「机器初判 X〔14:55 · 依据 2 条〕 ‖ 模型裁定 Y〔mainline_review · 22:10 · 依据 2 条〕」."""
    a, b = state_pair_parts(st)
    return f"{a} ‖ {b}"


# ── 两种止损 · 复核点 · 次日预期表三支 ──


def _px_txt(v: Any) -> str:
    try:
        return f"{float(v):.2f}"
    except (TypeError, ValueError):
        return DASH


def effective_note(eff: Any, today: Any) -> str:
    """腿的生效日一句:空 ⇒「已生效」· 晚于今天 ⇒「次一交易日才生效(生效日 X)」· 其余「生效日 X」."""
    if eff is None or eff == "":
        return "已生效"
    s = eff.isoformat() if hasattr(eff, "isoformat") else str(eff)[:10]
    t = today.isoformat() if hasattr(today, "isoformat") else str(today or "")[:10]
    if t and s > t:
        return f"次一交易日才生效(生效日 {s})"
    return f"生效日 {s}"


def stops_text(
    structure: Mapping[str, Any] | None,
    disaster: Mapping[str, Any] | None,
    *,
    review: Any = None,
    today: Any = None,
) -> str:
    """一仓的两种止损 + 复核点一句(纯函数):结构止损 价(口径 · 生效)· 灾难止损 价(盘中一碰 · 生效)· 先碰到哪条 · 复核点.

    `structure` = `{px, basis, effective_from}` · `disaster` = `{px, effective_from, binding?, below_structure_pct?}`;
    缺 ⇒ 写「没有活着的 … 腿」(不拿别的价顶)。灾难止损宽度的来历(`binding` ∈ floor / structure)有就印。
    """
    bits: list[str] = []
    st = structure or {}
    ds = disaster or {}
    if st.get("px") is not None:
        basis = STOP_BASIS_ZH.get(
            str(st.get("basis") or ""), str(st.get("basis") or "未声明 ⇒ 盘中一碰")
        )
        bits.append(
            f"结构止损 {_px_txt(st['px'])}({basis} · {effective_note(st.get('effective_from'), today)})"
        )
    else:
        bits.append("结构止损 —(没有活着的结构止损腿)")
    if ds.get("px") is not None:
        why = ""
        if ds.get("binding") == "structure":
            why = " · 宽度 = 结构止损下方 0.5×ATR"
        elif ds.get("binding") == "floor":
            why = " · 宽度 = 2×ATR 下限"
        bits.append(
            f"灾难止损 {_px_txt(ds['px'])}(盘中一碰 · {effective_note(ds.get('effective_from'), today)}{why})"
        )
    else:
        bits.append("灾难止损 —(没有活着的灾难止损腿)")
    if st.get("px") is not None and ds.get("px") is not None:
        try:
            first = "结构止损" if float(st["px"]) >= float(ds["px"]) else "灾难止损"
            bits.append(f"先碰到的是{first}")
        except (TypeError, ValueError):
            pass
    if review is not None and review != "":
        bits.append(f"复核点 {_px_txt(review)}(到了必答重判 · 没裁兜底卖三分之一)")
    return " · ".join(bits)


def expect_lines(expect: Any, compiled: Any = None) -> list[str]:
    """次日预期表三支 → 每支一句「超预期:<if> ⇒ <do>〔机器可判 / 判不出:原因〕」(纯函数 · 缺的支写「没写」)."""
    if not isinstance(expect, Mapping) or not expect:
        return ["次日预期表 —(没写)"]
    comp = compiled if isinstance(compiled, Mapping) else {}
    out: list[str] = []
    for b in EXPECT_BRANCHES:
        br = expect.get(b)
        if not isinstance(br, Mapping):
            out.append(f"{EXPECT_BRANCH_ZH[b]}:没写")
            continue
        c = comp.get(b) if isinstance(comp.get(b), Mapping) else None
        if c is None:
            tag = ""
        elif c.get("conds"):
            tag = "〔编成机器可判〕"
        else:
            why = str(c.get("why") or "编不成条件")
            tag = f"〔判不出 · {why}〕" if "只能人读" in why else f"〔判不出 · 只能人读:{why}〕"
        out.append(f"{EXPECT_BRANCH_ZH[b]}:{br.get('if') or DASH} ⇒ {br.get('do') or DASH}{tag}")
    return out


# ── 打法表(`playbook_versions` 当前版 · `playbook.snapshot_block` 的形状)──

#: 打法表行键 → 印面标签(行键同 `playbook.rows_of`)
_PB_LABELS: dict[str, str] = {
    "market_line": "市场一句话",
    "top3_readings": "最要紧的三条读数",
    "books.trend": "顺势账",
    "books.contra": "逆向账",
    "books.event": "事件账",
    "stock_type": "票型",
    "when_to_buy": "买在哪一刻",
    "pools.trend": "顺势账候选池",
    "pools.contra": "逆向账候选池",
    "pools.event": "事件账候选池",
}
_PB_MOMENT_ZH: dict[str, str] = {
    "auction": "竞价",
    "open_30m": "开盘半小时",
    "pullback": "回踩",
    "tail": "尾盘",
}
_OP_ZH: dict[str, str] = {">=": "≥", "<=": "≤", ">": ">", "<": "<", "==": "=", "!=": "≠"}


def cond_short(c: Any) -> str:
    """路径预案 / 换表条件 `{metric, op, value, by?, obj?}` → 一句(键换字典人话名 · 查不到原键)."""
    if not isinstance(c, Mapping):
        return DASH if is_blank(c) else str(c)
    key = str(c.get("metric") or c.get("key") or "")
    name = key
    try:
        from src.core import reading_dictionary as rd

        name = str((rd.reading(key) or {}).get("name") or "").strip() or key
    except Exception:  # noqa: BLE001
        name = key
    obj = f"{obj_label(c['obj'])} " if c.get("obj") else ""
    by = f" @{c['by']} 前" if c.get("by") else ""
    op = _OP_ZH.get(str(c.get("op") or ""), str(c.get("op") or ""))
    return f"{obj}{name} {op} {c.get('value')}{by}"


def _pool_text(items: Any) -> str:
    xs = [x for x in (items or []) if isinstance(x, Mapping)]
    if not xs:
        return "空"
    return ";".join(f"{obj_label(x.get('key'))}:{x.get('why') or DASH}" for x in xs)


def playbook_rows(body: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """一张打法表 → 行 `[{row_id, label, text, reading}]`(纯函数 · 行键同 `playbook.rows_of` · 印面顺序)."""
    b = body or {}
    out: list[dict[str, Any]] = []

    def add(rid: str, label: str, text: str, rd_: Any = None) -> None:
        out.append({"row_id": rid, "label": label, "text": text, "reading": rd_})

    if b.get("market_line") is not None:
        add("market_line", _PB_LABELS["market_line"], str(b.get("market_line") or DASH))
    if b.get("top3_readings") is not None:
        add("top3_readings", _PB_LABELS["top3_readings"], readings_text(b.get("top3_readings")))
    _bk = b.get("books")
    books: Mapping[str, Any] = _bk if isinstance(_bk, Mapping) else {}
    for x in ("trend", "contra", "event"):
        bk = books.get(x)
        if isinstance(bk, Mapping):
            add(
                f"books.{x}",
                _PB_LABELS[f"books.{x}"],
                f"{zh_of(BOOK_OPEN_ZH, bk.get('open'))} · {bk.get('why') or DASH}",
                bk.get("reading"),
            )
    stp = b.get("stock_type")
    if isinstance(stp, Mapping):
        add(
            "stock_type",
            _PB_LABELS["stock_type"],
            f"市值段 {stp.get('mcap_band') or DASH} · 谁在推 {stp.get('pusher') or DASH} · 位置 {stp.get('position') or DASH}",
            stp.get("reading"),
        )
    for f, lab in (("prefer_entries", "偏好的买法"), ("avoid_entries", "回避的买法")):
        for i, it in enumerate(b.get(f) or []):
            if isinstance(it, Mapping):
                add(
                    f"{f}[{i}]",
                    lab,
                    f"{it.get('entry_class') or DASH} · {it.get('why') or DASH}",
                    it.get("reading"),
                )
    wb = b.get("when_to_buy")
    if isinstance(wb, Mapping):
        add(
            "when_to_buy",
            _PB_LABELS["when_to_buy"],
            f"{zh_of(_PB_MOMENT_ZH, wb.get('moment'))} · {wb.get('why') or DASH}",
            wb.get("reading"),
        )
    # 🪦 持有风格(`hold_style`)DEC-342 A-5 删 —— 历史版本行里有也不印(收尾 A ⑤ · 拿多久跟篮子与票的状态走)
    for i, p in enumerate(b.get("paths") or []):
        if not isinstance(p, Mapping):
            continue
        act = p.get("action") or p.get("buy_when") or p.get("holdings_do") or DASH
        add(
            f"paths[{i}]",
            "路径预案 · 主情形" if i == 0 else f"路径预案 · 备选 {i}",
            f"「{p.get('name') or DASH}」看到 {cond_short(p.get('confirm_if'))} 算确认 ⇒ {act}",
        )
    _pl = b.get("pools")
    pools: Mapping[str, Any] = _pl if isinstance(_pl, Mapping) else {}
    for x in ("trend", "contra", "event"):
        if x in pools:
            add(f"pools.{x}", _PB_LABELS[f"pools.{x}"], _pool_text(pools.get(x)))
    for i, s in enumerate(b.get("switch_if") or []):
        if isinstance(s, Mapping):
            add(
                f"switch_if[{i}]",
                "换表条件",
                cond_short(s) + (f" ⇒ {s['then']}" if s.get("then") else ""),
            )
    return out


def books_text(body: Mapping[str, Any] | None) -> str:
    """「顺势 开 · 逆向 半开 · 事件 关」(没有打法表 ⇒「—」)."""
    books = (body or {}).get("books")
    if not isinstance(books, Mapping):
        return DASH
    return " · ".join(
        f"{BOOK_ZH[k]} {zh_of(BOOK_OPEN_ZH, (books.get(k) or {}).get('open'))}"
        for k in ("trend", "contra", "event")
    )


def main_path_text(body: Mapping[str, Any] | None) -> str:
    """路径预案主情形一句(没有 ⇒「—」)."""
    paths = (body or {}).get("paths") or []
    p = paths[0] if paths and isinstance(paths[0], Mapping) else None
    if not p:
        return DASH
    act = p.get("action") or p.get("buy_when") or p.get("holdings_do") or DASH
    more = f"(另 {len(paths) - 1} 个备选)" if len(paths) > 1 else ""
    return f"「{p.get('name') or DASH}」看到 {cond_short(p.get('confirm_if'))} ⇒ {act}{more}"


#: 版本种类 → 中文(`playbook.VERSION_KINDS`)
PB_KIND_ZH: dict[str, str] = {
    "night": "夜版",
    "revise": "修表",
    "still_holds": "复核「还成立」",
    "desk_base": "执行官自写简版(无夜版)",
    "catalyst_merge": "哨兵落对象并池",
}


#: 恐慌半仓在持仓面上的一行附注(规则说法 · 账户卡 `account.panic_half` 那一格)
PANIC_POSITION_NOTE = (
    "恐慌半仓(上一交易日尾盘按恐慌格买了一半 · 09:25:40 机器会叫醒执行官答补不补另一半)"
    " · 买入后第 3 个交易日 14:30 是复核点(先交执行官裁 · 没裁机器兜底卖持仓的三分之一 · 只这一次)"
)


def prior_ruling_text(d: Mapping[str, Any]) -> str:
    """落对象当时对此前那条模型裁定(庭 / 执行官 / 别的日子的落对象 · `catalyst_disposals.prior_ruling`)是沿用还是改判 ⇒ 一句:
    「裁决庭判 负面 → 哨兵改成 正面 · 为什么」/「沿用 裁决庭判 负面」;没有此前的裁定 ⇒ ""(谁的人话名只住 `catalyst_disposals.RULER_ZH`)."""
    pr = d.get("prior_ruling") if isinstance(d, Mapping) else None
    if not isinstance(pr, Mapping) or not pr.get("polarity"):
        return ""
    from src.db.catalyst_disposals import RULER_ZH

    who = RULER_ZH.get(str(pr.get("by")), str(pr.get("by") or "此前"))
    now_by = RULER_ZH.get(str(d.get("task_id")), str(d.get("task_id") or "哨兵"))
    a = zh_of(POLARITY_ZH, pr.get("polarity"))
    b = zh_of(POLARITY_ZH, pr.get("to") or d.get("polarity"))
    if pr.get("agreed") is True or (pr.get("agreed") is None and a == b):
        return f"沿用 {who}判 {a}"
    why = str(d.get("why") or "").strip()
    return f"{who}判 {a} → {now_by}改成 {b}" + (f" · {why[:60]}" if why else "")


def panic_exit_text(x: Mapping[str, Any]) -> str:
    """恐慌半仓一只的复核句(账户卡 `account.panic_half` 那一格的 `review_on` / `td_held` / `topup_due` · 全盘复盘 12-03 B-9:
    第 3 个交易日 14:30 是复核点 · 规则 `etf.beta_rebound`)· 没有复核日 ⇒ 写读不到(不自己数日历 · 旧键 `exit_by` 收尾 A ⑥ 删 · 不再兜底)."""
    rv = x.get("review_on") if isinstance(x, Mapping) else None
    s = f"{str(rv)[:10]} 14:30 复核点" if rv else "第 3 个交易日 14:30 复核点(复核日读不到)"
    td = x.get("td_held") if isinstance(x, Mapping) else None
    if td is not None:
        s += f"(已持 {td} 个交易日)"
    if isinstance(x, Mapping) and x.get("topup_due"):
        s += " · 今天 09:25:40 答补不补另一半"
    return s


#: 没有恐慌半仓时的说法(空列表 = 没有 · 不是缺 · 不让整段消失)
NO_PANIC_HALF_TEXT = "没有恐慌半仓"


__all__ = [
    "BOOK_OPEN_ZH",
    "BOOK_ZH",
    "CONVICTION_ZH",
    "DASH",
    "DISPOSAL_ZH",
    "EXPECT_BRANCHES",
    "EXPECT_BRANCH_ZH",
    "FACT_SOURCE_ZH",
    "FRESH_ZH",
    "LEG_KIND_ZH",
    "LEVEL_ZH",
    "LOSS_GATE_SCOPE",
    "MONEY_VERDICT_ZH",
    "NOT_BUILT",
    "NO_PANIC_HALF_TEXT",
    "OBJ_KIND_ZH",
    "OBJ_STATE_ZH",
    "PANIC_POSITION_NOTE",
    "PASS_PLACEHOLDER_ZH",
    "PB_KIND_ZH",
    "POLARITY_ZH",
    "POOL_ROLE_ZH",
    "SOURCE_ZH",
    "STOP_ANCHOR_ZH",
    "STOP_BASIS_ZH",
    "TREND_BUDGET_LABEL",
    "UNRULED_LEG_RULE",
    "books_text",
    "cond_short",
    "effective_note",
    "expect_lines",
    "is_blank",
    "main_path_text",
    "obj_kind",
    "obj_label",
    "panic_exit_text",
    "prior_ruling_text",
    "playbook_rows",
    "reading_text",
    "readings_text",
    "state_pair_parts",
    "state_pair_text",
    "stops_text",
    "zh_of",
]
