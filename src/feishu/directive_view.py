"""执行官买入指令的读法(W7b · 2026-11-23 · 纯函数 · 指令卡 / 收盘一页 / 庭页指令复盘共用一处).

白天执行官按五行下买入指令(W0-SPEC §1.7 · W4d):第 ① 行线 · ② 票 · ③ 入场类别 · ④ 风险 · ⑤ 反向读数,另带三个距离、
首封类、缺位(`gaps`)。写口把五行落在决策行的 `basis_readings`,把所引读数的机器核对结果落在指令账 `price_trace.cited`
(`[{key, cited, truth, as_of, diff, ok, stance}]` · SEAMS §10)。本模块只把这两样翻成卡面 / 页面上的一句句人话,
不核、不判、不改任何值;读不到的格写「—」或缺失语义,不写 0。

派工单 F(DEC-341 · 2026-11-27)五行前加一行「哪本账 · 谁在推」(`basis_readings.book` · 写口核过之后实际按哪本 =
`price_trace.book.book_effective` · 第 ① 行对象 `line.line_key` 的人话名);第 ④ 行加把握档(`risk.conviction`)· 止损锚与离申报价
几个日波幅(`risk.stop_anchor` · 机器核的真值 `price_trace.stop_anchor.truth`)· 结构止损口径(`risk.stop_basis`)· 上午买入那一问
(`risk.hold_today`);五行后加股数上限四个数与哪个在起作用(快核回执 `facts.sizing` · `position_sizing.share_cap` 的形状)。
`price_trace` / `qc_facts` 是可选入参:调用方没给 ⇒ 那几格如实写「卡上没拿到 …」(不猜 · 不从别处现算)。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: 入场类别的中文名只有一份 = `opportunity_ledger.ENTRY_CLASS_ZH`(与闭集 `ENTRY_CLASSES` 同文件);
#:   十五类归哪种入口只有一份 = `fill_facts.ENTRY_DOOR_OF` / `ENTRY_DOOR_CN`(2026-11-23 删本模块自带的两份 · `entry_class_text` 引它们)
#: 首封三类(`first_seal.kind`)
FIRST_SEAL_ZH: dict[str, str] = {
    "emotion": "情绪首封",
    "one_day_hot_money": "一日游资首封",
    "hard_catalyst": "硬催化首封",
}
STANCE_ZH: dict[str, str] = {"support": "支持", "against": "反对", "oppose": "反对"}
ROLE_ZH: dict[str, str] = {
    "leader": "龙头",
    "front": "前排",
    "core": "中军",
    "follower": "跟风",
    "catch_up": "补涨",
}
PHASE_ZH: dict[str, str] = {
    "accumulate": "吸筹",
    "early_markup": "拉升早段",
    "distribute": "派发",
    "unknown": "unknown",
}


def entry_class_text(ec: Any) -> str:
    """入场类别一格:中文(键 · 归哪种入口)· 缺 ⇒「—」."""
    from src.db.fill_facts import ENTRY_DOOR_CN, ENTRY_DOOR_OF
    from src.fetch.opportunity_ledger import ENTRY_CLASS_ZH

    k = str(ec or "").strip()
    if not k:
        return "—"
    zh = ENTRY_CLASS_ZH.get(k, k)
    grp = ENTRY_DOOR_CN.get(ENTRY_DOOR_OF.get(k, ""))
    return f"{zh}({k}{' · ' + grp if grp else ''})"


def _pct(x: Any) -> str:
    """百分数格 · 缺(写口收 null + gaps)⇒「—」不带 %(W7b 回修 H1 · 原印成「—%」)."""
    return "—" if x is None else f"{_v(x)}%"


def _v(x: Any) -> str:
    if x is None:
        return "—"
    if isinstance(x, float):
        return f"{x:g}"
    if isinstance(x, bool):
        return "是" if x else "否"
    return str(x)


def reading_text(r: Any) -> str:
    """一条所引读数(五行里的 `{key, v, as_of, stance}`)→「封板家数 5 @10:05 支持」.

    印人话名与按单位取位的值(读数字典 `name` / `unit` · 台账 #1305:卡 #5423 印的是 `line.member_pct_median 5.6745`,
    同一笔的决策理由回填用的是人话名);字典里没有这个键 ⇒ 印键名(不吞)。
    """
    if not isinstance(r, Mapping):
        return str(r or "").strip() or "—"
    from src.core.reading_dictionary import display_value, reading

    k = str(r.get("key") or "")
    name = str((reading(k) or {}).get("name") or "") if k else ""
    bits = [name or k or "?", display_value(k, r.get("v"))]
    if r.get("as_of"):
        bits.append(f"@{str(r['as_of'])[-5:]}")
    st = STANCE_ZH.get(str(r.get("stance") or ""), "")
    if st:
        bits.append(st)
    return " ".join(bits)


def _rname(key: Any) -> str:
    """读数键 → 人话名(读数字典 `name`)· 字典里没有 ⇒ 印键名 · 空 ⇒「—」."""
    k = str(key or "").strip()
    if not k:
        return "—"
    from src.core.reading_dictionary import reading

    return str((reading(k) or {}).get("name") or "") or k


def _readings(xs: Any) -> str:
    items = [reading_text(r) for r in (xs if isinstance(xs, list) else [])]
    return " ∣ ".join(items) or "—"


def is_five_rows(br: Any) -> bool:
    """`basis_readings` 是不是买入五行形状(写口 `validate_buy_five_lines` 的输出)."""
    return (
        isinstance(br, Mapping)
        and bool(br.get("entry_class"))
        and isinstance(br.get("line"), Mapping)
    )


def _m(x: Any) -> Mapping[str, Any]:
    return x if isinstance(x, Mapping) else {}


def _ignition_td_text(ds: Mapping[str, Any]) -> str:
    """距点火几个交易日(五行 `distance.ignition_td` · 契约必答读数 · 写口核形状)· 缺 / null ⇒「—(缺位)」不当 0."""
    from src.db.cited_readings import IGNITION_TD_NAME

    v = ds.get(IGNITION_TD_NAME)
    return f"距点火 {_v(v)} 日" if v is not None else "距点火 —(缺位)"


#: 哪本账的依据种类(`basis_readings.book_basis.kind` · `book_basis` 核对器的键)→ 白话
BOOK_BASIS_ZH: dict[str, str] = {
    "panic_grid": "恐慌格",
    "drawdown": "大跌读数",
    "hard_fact": "硬事实",
    "catalyst": "隔夜落对象",
    "research_leg": "研究观察腿",
    "user_hint": "用户提示",
    "line_control": "控线腾空间",
}


def _book_basis_text(bb: Any) -> str:
    """依据一句:种类 + 记录号或所引读数(没有 ⇒ "")."""
    if not isinstance(bb, Mapping) or not bb.get("kind"):
        return ""
    kind = str(bb["kind"])
    bits = [BOOK_BASIS_ZH.get(kind, kind)]
    if bb.get("ref") is not None:
        bits.append(f"#{bb['ref']}")
    if isinstance(bb.get("reading"), Mapping):
        bits.append(reading_text(bb["reading"]))
    return " ".join(bits)


def book_line(br: Mapping[str, Any], *, price_trace: Mapping[str, Any] | None = None) -> str:
    """五行前那一行「哪本账 · 谁在推」(纯函数):写的账 · 依据 · 核过之后实际按哪本(核不过 ⇒ 按顺势账过闸的原因)· 第 ① 行对象人话名.

    旧指令(迁移 0345 之前)没有 `book` ⇒「—(这张指令没写账 · 旧指令)」;没拿到写口核对结论(`price_trace.book`)⇒ 如实说。
    """
    from src.feishu.dash_cards import BOOK_ZH, obj_label

    book = str(br.get("book") or "").strip()
    wrote = BOOK_ZH.get(book, book) if book else "—(这张指令没写账 · 旧指令)"
    basis = _book_basis_text(br.get("book_basis"))
    bt = _m(_m(price_trace).get("book"))
    eff = str(bt.get("book_effective") or "").strip()
    if not bt:
        actual = "实际按哪本 —(卡上没拿到写口核对结论 price_trace.book)"
    elif eff and eff != book:
        actual = (
            f"实际按 {BOOK_ZH.get(eff, eff)}(核不过:{bt.get('why') or '依据核不过'} ⇒ 按顺势账过闸)"
        )
    else:
        actual = f"实际按 {BOOK_ZH.get(eff or book, eff or book or '—')}(核过)"
    lk = _m(br.get("line")).get("line_key")
    return (
        f"哪本账:{wrote}"
        + (f" · 依据 {basis}" if basis else "")
        + f" · {actual} · 谁在推:{obj_label(lk) if lk else '—(第 ① 行没写对象)'}"
    )


def risk_extra_text(rk: Mapping[str, Any], *, price_trace: Mapping[str, Any] | None = None) -> str:
    """第 ④ 行新加的几格(纯函数):把握档 · 止损锚与倍数(他写的 / 机器核的)· 结构止损口径 · 上午买入那一问."""
    from src.feishu.dash_cards import CONVICTION_ZH, STOP_ANCHOR_ZH, STOP_BASIS_ZH

    cv = str(rk.get("conviction") or "").strip()
    bits = [f"把握档 {CONVICTION_ZH.get(cv, cv)}" if cv else "把握档 —(没写)"]
    sa = _m(rk.get("stop_anchor"))
    if sa:
        kind = str(sa.get("kind") or "")
        am = sa.get("atr_multiple")
        tr = _m(_m(price_trace).get("stop_anchor"))
        truth = tr.get("truth")
        mult = f"离申报价 {_v(am)} 个日波幅(他写)" if am is not None else "倍数 —"
        if truth is not None:
            mult += f" · 机器核 {_v(truth)}"
        elif tr and tr.get("checked") is False:
            mult += f" · 机器未核({tr.get('why') or 'ATR20 读不到'})"
        bits.append(f"止损锚 {STOP_ANCHOR_ZH.get(kind, kind or '—')} · {mult}")
    else:
        bits.append("止损锚 —(没写)")
    if rk.get("stop_note"):
        bits.append(f"止损为什么这么近:{rk.get('stop_note')}")
    sb = str(rk.get("stop_basis") or "").strip()
    bits.append(
        f"结构止损口径 {STOP_BASIS_ZH.get(sb, sb)}"
        if sb
        else "结构止损口径 —(没写 ⇒ 缺省跌破后 15 分钟没收回)"
    )
    ht = str(rk.get("hold_today") or "").strip()
    bits.append(
        f"上午买入靠什么扛到收盘:{ht}"
        if ht
        else "上午买入靠什么扛到收盘 —(没写 · 只有 09:30 ~ 11:30 的买入必答)"
    )
    return " · ".join(bits)


def _ratio(x: Any) -> str:
    """0~1 比值 → 百分数(缺 ⇒「—」)."""
    if x is None:
        return "—"
    try:
        return f"{float(x) * 100:.1f}%"
    except (TypeError, ValueError):
        return "—"


def sizing_line(sizing: Any) -> str:
    """股数上限四个数取最小(纯函数 · 快核回执 `facts.sizing` · `position_sizing.share_cap` 的形状)· 哪个在起作用.

    ① 以损定仓余量 ② 单只上限余量 ③ 这本账的预算余量(顺势账 = 环境档余量 · 逆向 / 事件账没有这一项)④ 最小申报单位;
    没有 ⇒「—(卡上没拿到快核回执 facts.sizing)」。"""
    sz = _m(sizing)
    if not sz:
        return "股数上限四个数:—(卡上没拿到快核回执 facts.sizing)"
    gear = sz.get("gear_room_pct")
    gear_txt = _ratio(gear) if gear is not None else "—(这本账没有档位预算 · 只有顺势账受环境档管)"
    mx = sz.get("max_shares")
    return (
        f"股数上限四个数:① 以损定仓余量 {_ratio(sz.get('risk_room_pct'))} · ② 单只上限余量 {_ratio(sz.get('single_room_pct'))}"
        f" · ③ 顺势账预算余量 {gear_txt} · ④ 一手 {_v(sz.get('lot'))} 股"
        f" ⇒ 上限 {f'{int(mx):,} 股' if mx is not None else '—(权益或价读不到)'}"
        f" · {sz.get('binding_cn') or '哪个在起作用 —'}"
    )


def five_row_lines(
    br: Mapping[str, Any],
    *,
    price_trace: Mapping[str, Any] | None = None,
    qc_facts: Mapping[str, Any] | None = None,
) -> list[str]:
    """买入五行 → 卡面逐行(纯函数):哪本账 · 谁在推 → ① 线 · ② 票 · ③ 入场类别 · ④ 风险(+ 把握档 · 止损锚 · 口径 · 上午那一问)·
    ⑤ 反向读数 · 距离 · 首封类 · 缺位 → 股数上限四个数(`price_trace` / `qc_facts` 不给 ⇒ 那几格写没拿到)."""
    ln, st, rk, ct, ds = (_m(br.get(k)) for k in ("line", "stock", "risk", "counter", "distance"))
    out = [
        book_line(br, price_trace=price_trace),
        f"① 线:{ln.get('line_key') or '—'} · 读数 {_readings(ln.get('readings'))}",
        (
            f"② 票:角色 {ROLE_ZH.get(str(st.get('role') or ''), st.get('role') or '—')}"
            f" · 段位 {PHASE_ZH.get(str(st.get('cycle_phase') or ''), st.get('cycle_phase') or '—')}"
            + (f" · 确认形态 {st.get('confirm_form')}" if st.get("confirm_form") else "")
            + f" · 读数 {_readings(st.get('readings'))}"
        ),
        f"③ 入场类别:{entry_class_text(br.get('entry_class'))}",
        (
            f"④ 风险:谁来推 {rk.get('driver') or '—'} · 兑现窗 {_v(rk.get('window_td'))} 个交易日"
            + (f" · 仓位为什么用这么多:{rk.get('size_note')}" if rk.get("size_note") else "")
            + f" · {risk_extra_text(rk, price_trace=price_trace)}"
        ),
        (
            f"⑤ 反向读数:{reading_text(ct.get('reading')) if ct.get('reading') else '—'}"
            + (f" · {ct.get('note')}" if ct.get("note") else "")
        ),
        (
            f"距离:离均价 {_pct(ds.get('vs_vwap_pct'))} · 离昨收 {_pct(ds.get('vs_prev_close_pct'))}"
            f" · 离点火位 {_pct(ds.get('vs_ignition_pct'))} · {_ignition_td_text(ds)}"
        ),
    ]
    fs = br.get("first_seal")
    if isinstance(fs, Mapping) and fs.get("kind"):
        out.append(
            f"首封类:{FIRST_SEAL_ZH.get(str(fs['kind']), str(fs['kind']))}"
            + (f" · 硬事实 #{fs['hard_fact_id']}" if fs.get("hard_fact_id") is not None else "")
        )
    gaps = [g for g in br.get("gaps") or [] if isinstance(g, Mapping)]
    if gaps:
        out.append(
            "缺位:"
            + " · ".join(
                f"缺 {_rname(g.get('missing'))} · 改读 {_rname(g.get('instead'))}" for g in gaps
            )
        )
    out.append(sizing_line(_m(qc_facts).get("sizing")))
    return out


def cited_lines(cited: Any) -> list[str]:
    """机器核对所引读数(`price_trace.cited`)→ 逐条一句 · 没有 ⇒ [] · 🔴 W7b 回修 H1:一句话只在
    `src/desk_panel/lines.cited_text` 一处拼(三态:过 / 不过 / 缺位没比较),面板与作战台网页同引."""
    from src.desk_panel.lines import cited_text

    return [
        cited_text(c) for c in (cited if isinstance(cited, list) else []) if isinstance(c, Mapping)
    ]


def cited_summary(cited: Any) -> str | None:
    """所引读数核对一句汇总(N 条 · 过 a · 不过 b · 缺位没比较 c)· 没有 ⇒ None · 同 `lines.cited_summary`."""
    from src.desk_panel.lines import cited_summary as _summary

    return _summary(cited)


# ════════════════════════════════════ 卡片 2.0 版面(全盘复盘 12-03 · 路 D · 行为表 D-2「执行官指令卡」)════════════════════════════════════


def _px_text(x: Any) -> str:
    try:
        return f"{float(x):g}"
    except (TypeError, ValueError):
        return "—"


def directive_card_view(
    *,
    side: str,
    code: str,
    name: str | None,
    task_id: str,
    decision_id: str,
    quantity_shares: int | None,
    price: float | None,
    stop: float | None,
    basis_readings: Any = None,
    price_trace: Mapping[str, Any] | None = None,
    qc_facts: Mapping[str, Any] | None = None,
    order_style: str | None = None,
    full_exit: bool = False,
    rng: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """执行官指令卡的版面(纯函数 · `cards.CardPayload.view`):第一屏 买 / 卖 · 票 · 股数价 · 状态标签(标题前缀 ⇒ 原地更新时改);
    表格 = 哪本账 · 入场类别 · 谁在推 · 用上限几成与为什么 · 结构止损(锚 · 几个日波幅 · 认法 · 约扫掉几成赢家)· 灾难止损;
    折叠 = 五行全文(卡的原文行 `info_lines` 一字不删 · 含机器核对所引读数与快核结论)。读不到的格写「—」,不写 0。"""
    from src.feishu import card_kit as ck
    from src.feishu.dash_cards import BOOK_ZH, CONVICTION_ZH, STOP_BASIS_ZH, obj_label

    is_buy = side == "买入"
    sd = "buy" if is_buy else "sell"
    br = _m(basis_readings)
    pt = _m(price_trace)
    rk = _m(br.get("risk"))
    facts = _m(qc_facts)
    sz_cap = _m(facts.get("sizing"))
    sw = _m(
        pt.get("sizing")
    )  # 以损定仓用的宽度(`desk_act._sizing_stop_width` · 灾难止损宽度 · ATR20)
    px_txt = (
        f"{_px_text(_m(rng).get('lo'))} ~ {_px_text(_m(rng).get('hi'))}"
        if rng
        else (
            "对手价" + (f"(参考 {_px_text(price)})" if price else "")
            if order_style == "counterparty"
            else _px_text(price)
        )
    )
    qty_txt = f"{int(quantity_shares):,} 股" if quantity_shares else ("整仓" if full_exit else "—")
    rows: list[list[Any]] = []
    if is_five_rows(br):
        bt = _m(pt.get("book"))
        book = str(bt.get("book_effective") or br.get("book") or "")
        rows.append(["哪本账", f"{BOOK_ZH.get(book, book)}账" if book else "—"])
        rows.append(["入场类别", entry_class_text(br.get("entry_class") or pt.get("entry_class"))])
        lk = _m(br.get("line")).get("line_key")
        rows.append(
            [
                "谁在推",
                (obj_label(lk) if lk else "—")
                + (f" · {rk.get('driver')}" if rk.get("driver") else ""),
            ]
        )
        mx = sz_cap.get("max_shares")
        frac = (
            f"约 {round(float(quantity_shares) / float(mx) * 10)} 成"
            if (quantity_shares and mx and float(mx) > 0)
            else "—"
        )
        cv = str(rk.get("conviction") or "")
        rows.append(
            [
                "用上限几成",
                f"{frac}(上限 {f'{int(mx):,} 股' if mx else '—'} · {sz_cap.get('binding_cn') or '哪个在起作用 —'})"
                + (f" · 把握档 {CONVICTION_ZH.get(cv, cv)}" if cv else "")
                + (f" · 为什么:{rk.get('size_note')}" if rk.get("size_note") else ""),
            ]
        )
    if stop is not None and not full_exit:
        sa = _m(rk.get("stop_anchor"))
        tr = _m(pt.get("stop_anchor"))
        k = tr.get("truth") if tr.get("truth") is not None else sa.get("atr_multiple")
        sweep = None
        try:
            from src.db.desk_act import stop_sweep_winners

            sweep = stop_sweep_winners(float(k)) if k is not None else None
        except Exception:  # noqa: BLE001 · 只少这一句读数
            sweep = None
        sb = str(rk.get("stop_basis") or "")
        dist = (float(price) - float(stop)) / float(price) * 100.0 if price else None
        rows.append(
            [
                "结构止损",
                f"{_px_text(stop)}"
                + (f"(−{dist:.2f}%)" if dist is not None else "")
                + f" · 锚 {sa.get('kind') or '—'} · {_v(k)} 个日波幅"
                + f" · 认法 {STOP_BASIS_ZH.get(sb, sb) if sb else '缺省跌破后 15 分钟没收回'}"
                + (
                    f" · 约扫掉 {sweep['close_pct']:.0f}% 的最终赢家(收盘口径 · 读数)"
                    if sweep
                    else ""
                ),
            ]
        )
        w = sw.get("width_pct")
        wf = float(w) if w is not None else None
        dis_px = float(price) * (1 - wf / 100.0) if (price and wf is not None) else None
        rows.append(
            [
                "灾难止损",
                (
                    f"{dis_px:.2f}(−{wf:.2f}%)"
                    if (dis_px is not None and wf is not None)
                    else "成交后机器挂"
                )
                + (
                    f" · ATR20 {float(sw['atr20_pct']):.1f}%"
                    if sw.get("atr20_pct") is not None
                    else ""
                )
                + " · 到价只能提前卖、不能裁暂不卖 · 次一交易日起生效",
            ]
        )
    elif full_exit:
        rows.append(["止损", "整仓卖出 ⇒ 该仓的两种止损随仓收口"])
    return {
        "category": sd,
        "side": sd,
        "subtitle": f"{task_id} · 指令 {decision_id[:8]}",
        "lead": f"**{ck.side_md(sd, '买' if is_buy else '卖')} {name or ''}({code}) · {qty_txt} · {px_txt}**",
        "kpis": [
            ck.kpi_cell("方向", "买入" if is_buy else "卖出"),
            ck.kpi_cell("股数", qty_txt),
            ck.kpi_cell("价", px_txt),
        ],
        "blocks": [
            {
                "table": {
                    "columns": [ck.col("项"), ck.col("内容")],
                    "rows": rows,
                    "empty": "(卖出指令:依据见下面原文)",
                }
            }
        ],
        "info_fold": "五行全文与机器核对(原文 · 一字不删)",
        "guide_fold": "这张卡怎么读",
        "footer": {"source": f"执行官指令 · {task_id}"},
        "overflow_pointer": "这一段超出卡片 30 KB 上限 · 原文在作战面板指令账与送达台账",
    }


__all__ = [
    "directive_card_view",
    "BOOK_BASIS_ZH",
    "FIRST_SEAL_ZH",
    "book_line",
    "cited_lines",
    "cited_summary",
    "entry_class_text",
    "five_row_lines",
    "is_five_rows",
    "reading_text",
    "risk_extra_text",
    "sizing_line",
]
