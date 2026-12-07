"""五类终稿网页的版面骨架(全盘复盘 12-03 · 路 D · 规范 §4 · 只拼版面 · 数从 `final_pages_data.gather` 来).

每个 `page_<类>(inp, brief)` ⇒ `{kpis, sections, chips, tag, sub, as_of, card_kpis, card_tags}`:
- `kpis` 页上浮起的数字格(4 格)· `card_kpis` 摘要卡第一屏(`card_kit.kpi_cell` · ≤3 格一行)· `card_tags` 卡标题条状态词;
- `sections` = 「过程」那一段(按类各一套)+ 专属零件;「一分钟看懂」与原文折叠由 `final_pages.build_page` 统一放。
库里读不到的那一路一律退到终稿原文那一路(原文里有的照抄 · 没有的印「—」/「本场终稿没有写这一段」),不编。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.feishu import page_kit as pk
from src.feishu.card_kit import LINE_STATE_ZH, MAINLINE_TIER_ZH, kpi_cell
from src.feishu.final_pages import (
    MISSING_TEXT,
    PageInput,
    _f,
    _l,
    _line_name,
    _m,
    _state_word,
    md_bullets,
    md_section,
    md_table_rows,
    md_timed_lines,
    say_of,
)

#: 账 → 中文
BOOK_ZH: dict[str, str] = {"trend": "顺势账", "contra": "逆向账", "event": "事件账"}
#: 成交状态 → (状态签, 类)
FILL_PILL: dict[str, tuple[str, str]] = {
    "filled": ("已成交", ""),
    "resting": ("挂单中", "pw"),
    "expired_unfilled": ("当日未成交", "pn"),
    "withdrawn": ("已撤回", "pn"),
    "voided": ("成交已冲正", "pn"),
}


def _hhmm(v: Any) -> str:
    s = str(v or "")
    for i in range(len(s) - 4):
        seg = s[i : i + 5]
        if seg[2] == ":" and seg[:2].isdigit() and seg[3:].isdigit():
            return seg
    return s[:5] or "—"


def _pct_txt(v: Any, nd: int = 2) -> str:
    x = _f(v)
    return "—" if x is None else f"{x:.{nd}f}%"


def _frac_text(used: Any, cap: Any) -> str:
    u, c = _f(used), _f(cap)
    if u is None or c is None or c <= 0:
        return "—"
    r = u / c
    return f"约 {round(r * 10)} 成" if r < 0.95 else "用满"


def _name(data: Mapping[str, Any], code: Any, fallback: Any = None) -> str:
    c = str(code or "")
    return str(_m(data.get("names")).get(c) or fallback or c or "—")


def _state_pill(word: str | None) -> str:
    if not word:
        return ""
    return pk.pill(word, pk.STATE_PILL.get(word, "pn"))


# ════════════════════════════════════════ 作战台(上午场 / 下午场)════════════════════════════════════════


def _buy_ticket(
    d: Mapping[str, Any], data: Mapping[str, Any], *, prev_close: Any, equity: Any
) -> str:
    from src.feishu.directive_view import entry_class_text

    code = str(d.get("code") or "")
    fs = str(d.get("fill_status") or "")
    word, cls = FILL_PILL.get(fs, (str(d.get("fill_label") or "—"), "pn"))
    px = _f(d.get("fill_price")) or _f(d.get("price"))
    sh = _f(d.get("shares"))
    pc = _f(prev_close)
    off = (px / pc - 1.0) * 100.0 if (px and pc) else None
    eq = _f(equity)
    pos = (sh * px / eq * 100.0) if (sh and px and eq) else None
    cap = _m(d.get("share_cap"))
    whys = [
        ("怎么进", pk.esc(entry_class_text(d.get("entry_class")))),
        (
            "谁在推",
            pk.esc(
                " · ".join(
                    x
                    for x in (
                        BOOK_ZH.get(str(d.get("book_effective") or d.get("book") or ""), ""),
                        _line_name(str(d.get("line_key") or "")) if d.get("line_key") else "",
                    )
                    if x
                )
                or "—"
            ),
        ),
    ]
    ex = _m(_m(data.get("exits")).get(code))
    g = pk.gauge(
        px,
        _m(ex.get("structure")).get("px"),
        _m(ex.get("disaster")).get("px"),
        _m(data.get("atr")).get(code),
    )
    return pk.ticket(
        name=_name(data, code, d.get("name")),
        code=code,
        pill_html=pk.pill(word, cls or "pb"),
        side="buy",
        trio=[
            ("买时离昨收", pk.signed(off)),
            ("仓位", pk.num(pos, 2, "%")),
            ("用上限", pk.esc(_frac_text(sh, cap.get("max_shares")))),
        ],
        whys=whys,
        gauge_html=g,
    )


def _sell_ticket(
    d: Mapping[str, Any], data: Mapping[str, Any], ruler_by_code: Mapping[str, Any]
) -> str:
    code = str(d.get("code") or "")
    fs = str(d.get("fill_status") or "")
    word, cls = FILL_PILL.get(fs, (str(d.get("fill_label") or "—"), "pn"))
    r = _m(ruler_by_code.get(code))
    px = _f(d.get("fill_price")) or _f(d.get("price"))
    return pk.ticket(
        name=_name(data, code, d.get("name")),
        code=code,
        pill_html=pk.pill("已清仓" if r else word, cls or "ps"),
        side="sell",
        trio=[
            ("成交价", pk.num(px, 2)),
            ("股数", pk.num(d.get("shares"), 0)),
            ("这一仓", pk.signed(r.get("ret_pct")) if r else '<span class="mut">还在手</span>'),
        ],
        whys=[("为什么", pk.esc(str(d.get("action_label") or "—")))],
    )


def page_endgame(inp: PageInput, b: Mapping[str, Any]) -> dict[str, Any]:
    data = inp.data
    dash = _m(data.get("dash"))
    desk = _m(dash.get("desk"))
    dirs = [
        d for d in _l(desk.get("directives")) if isinstance(d, Mapping) and not d.get("superseded")
    ]
    buys_f = [d for d in dirs if d.get("side") == "buy" and d.get("fill_status") == "filled"]
    sells_f = [d for d in dirs if d.get("side") == "sell" and d.get("fill_status") == "filled"]
    dp = _m(dash.get("day_pnl"))
    holds = [h for h in _l(dash.get("holdings")) if isinstance(h, Mapping)]
    hold_by = {str(h.get("code")): h for h in holds}
    hc = next((_m(d.get("holdings_cap")) for d in reversed(dirs) if d.get("holdings_cap")), {})
    in_hand = dp.get("in_hand_n")
    ruler = [r for r in _l(data.get("ruler")) if isinstance(r, Mapping)]
    ruler_by_code = {str(r.get("code")): r for r in ruler}
    have_db = bool(dash)
    buy_times = [str(d.get("at") or "") for d in buys_f]
    kpis = [
        (
            "买入",
            f"{len(buys_f)}<small>笔</small>" if have_db else "—",
            (
                f"{_hhmm(min(buy_times))} — {_hhmm(max(buy_times))}"
                if buy_times
                else "这一场没有成交的买入"
            ),
            "g-up",
        ),
        (
            "卖出",
            f"{len(sells_f)}<small>笔</small>" if have_db else "—",
            f"指令 {len(dirs)} 张" if have_db else "库里没读到",
            "g-down",
        ),
        (
            "持仓 / 上限",
            (
                f"{in_hand if in_hand is not None else '—'}<small>/ {hc.get('n') if hc.get('n') is not None else '—'}</small>"
            ),
            "上限按实际平均仓位(4 ~ 10)",
            "g-acc",
        ),
        ("落袋", pk.signed(dp.get("realized_pct")), "今天了结的那部分(对昨收权益)", ""),
    ]
    # ── 时间线 ──
    events: list[dict[str, str]] = []
    for d in sorted(dirs, key=lambda x: str(x.get("at_sort") or x.get("at") or "")):
        side = d.get("side")
        nm = _name(data, d.get("code"), d.get("name"))
        sh = _f(d.get("shares"))
        px = _f(d.get("fill_price")) or _f(d.get("price"))
        verb = "买" if side == "buy" else "卖"
        what = (
            f"<b>{verb} {pk.esc(nm)} {'' if sh is None else f'{int(sh):,} 股'}{'' if px is None else f' @{px:g}'}</b>"
            f" · {pk.esc(str(d.get('fill_label') or d.get('action_label') or ''))}"
        )
        if d.get("withdrawn"):
            what += " · 已撤回"
        extra = (
            _buy_ticket(
                d,
                data,
                prev_close=_m(hold_by.get(str(d.get("code")))).get("prev_close"),
                equity=dp.get("prev_equity"),
            )
            if side == "buy"
            else _sell_ticket(d, data, ruler_by_code)
        )
        events.append(
            {
                "tm": _hhmm(d.get("at")),
                "cls": "b" if side == "buy" else "s",
                "what": what,
                "extra": extra,
            }
        )
    for a in _l(desk.get("arrivals")):
        if not isinstance(a, Mapping):
            continue
        events.append(
            {
                "tm": _hhmm(a.get("at") or a.get("arrived_at")),
                "cls": "w",
                "what": f"到价 · {pk.esc(_name(data, a.get('code'), a.get('name')))} · {pk.esc(str(a.get('verdict_label') or a.get('status_label') or a.get('verdict') or '待裁'))}",
            }
        )
    events.sort(key=lambda e: e["tm"])
    counts = _m(desk.get("counts"))
    # 本场截点前执行官写的放过账条数(数据层 `dash_endgame_data` 的 `counts.passes` · 读挂 ⇒ 没有这个键 ⇒ 不印)
    n_pass = counts.get("passes")
    if n_pass is not None:
        events.append(
            {
                "tm": _hhmm(dash.get("as_of_hhmm") or dash.get("as_of")),
                "cls": "n",
                "what": f'到截点为止这一场放过了 <b class="num">{int(n_pass):,}</b> 条(每条带读数 · 放过账)',
            }
        )
    src_note = "按时刻 · 指令账"
    if not events:
        concl = md_section(inp.md, "结论")
        events = [{"tm": t, "cls": "n", "what": pk.esc(line)} for t, line in md_timed_lines(concl)]
        src_note = "按时刻 · 库里没读到 ⇒ 照终稿结论段原文"
    tl_body = (
        pk.timeline(events)
        if events
        else f'<div class="empty">{MISSING_TEXT}(这一场没有成交、到价与放过的时刻记录)</div>'
    )
    sections = [
        pk.section("这一场怎么走过来的", "timeline", tl_body + say_of(b, "时间线"), hint=src_note)
    ]
    # ── 第一把尺 ──
    if ruler:
        blocks = []
        for r in ruler:
            nm = _name(data, r.get("code"))
            blocks.append(
                pk.cmp_bars(
                    [
                        (nm, r.get("ret_pct"), "self"),
                        ("篮子", r.get("basket_ret_pct"), "ref"),
                        ("中证1000", r.get("bench_ret_pct"), "ref"),
                    ]
                )
            )
        sections.append(
            pk.section(
                "这一仓到底赚了多少",
                "bars",
                "".join(blocks) + say_of(b, "第一把尺"),
                hint="第一把尺 · 今天了结的每一笔",
            )
        )
    # ── 手里的票 ──
    rows = []
    bks = _m(data.get("baskets"))
    by_code = _m(dp.get("by_code"))
    for h in holds:
        code = str(h.get("code") or "")
        bc = _m(by_code.get(code))
        if bc and (bc.get("in_hand_shares") or 0) <= 0:
            continue
        bd = _m(_m(bks.get(code)).get("daily"))
        st = LINE_STATE_ZH.get(str(bd.get("state") or ""), None) if bd else None
        ex = _m(_m(data.get("exits")).get(code))
        atr = _f(_m(data.get("atr")).get(code))
        sp = _f(_m(ex.get("structure")).get("px"))
        last = _f(h.get("last")) or _f(h.get("prev_close"))
        width = ((last - sp) / last * 100.0 / atr) if (sp and last and atr) else None
        meta = [
            ("今天", pk.signed(h.get("day_pct"))),
            ("仓位", pk.num(h.get("weight_pct"), 2, "%")),
            (
                "票对篮子",
                pk.signed(bd.get("stock_minus_eq"), 2, "pp")
                if bd
                else '<span class="mut">篮子没读到</span>',
            ),
            (
                "止损宽",
                f'<span class="num warn">{width:.2f}</span> 个日波幅' if width is not None else "—",
            ),
        ]
        if h.get("new_today"):
            meta.append(("T+1", "明天才能卖"))
        rows.append(
            {
                "name": _name(data, code, h.get("name")),
                "code": code,
                "pill_html": pk.pill(
                    f"篮子{st}" if st else "篮子 —", pk.STATE_PILL.get(st or "", "pn")
                ),
                "meta": meta,
            }
        )
    sections.append(
        pk.section(
            "手里的票",
            "bag",
            pk.items(rows, empty="截点时空仓(或持仓没读到)") + say_of(b, "手里"),
            hint="截点时",
        )
    )
    # ── 市场在炒什么 ──
    bd_ = _m(_m(data.get("boards")).get("strength"))
    mrows = []
    top_w = max(
        [_f(r.get("width")) or 0 for r in _l(bd_.get("rows")) if isinstance(r, Mapping)] or [0]
    )
    for r in [x for x in _l(bd_.get("rows")) if isinstance(x, Mapping)][:3]:
        st = _state_word(r.get("state"))
        w = _f(r.get("width"))
        mrows.append(
            {
                "name": r.get("name") or _line_name(str(r.get("object_key") or "")),
                "code": {"cluster": "题材簇", "board": "板块", "line": "原因词线"}.get(
                    str(r.get("object_kind")), r.get("object_kind")
                ),
                "pill_html": _state_pill(st),
                "meter": (w / top_w * 100.0) if (w is not None and top_w) else None,
                "meta": [
                    ("宽度", pk.num(w, 0)),
                    ("封", pk.num(r.get("n_limit_up"), 0, " 家")),
                    ("连续在前列", pk.num(r.get("front_streak"), 0, " 天")),
                ],
            }
        )
    sections.append(
        pk.section(
            "市场在炒什么",
            "trend",
            pk.items(mrows, empty="两张榜这一拍没读到 —— 看终稿「盘面对照」原文")
            + say_of(b, "市场"),
            hint="强度榜前三",
        )
    )
    deg = _m(data.get("degree"))
    tier = MAINLINE_TIER_ZH.get(str(deg.get("tier") or ""), None)
    widest = _m(deg.get("widest"))
    chips = []
    if tier:
        chips.append(("主线度", tier, pk.CHIP_PINK))
    if widest.get("width") is not None:
        chips.append(
            (
                "最宽的线",
                f"{_line_name(str(widest.get('key') or ''))} · 宽 {widest.get('width')}",
                pk.CHIP_UP,
            )
        )
    gate = _m(desk.get("loss_gate"))
    if gate:
        chips.append(
            (
                "亏钱闸",
                "锁着" if gate.get("locked") else "没锁",
                pk.CHIP_WARN if gate.get("locked") else pk.CHIP_DOWN,
            )
        )
    if hc.get("n") is not None and in_hand is not None:
        chips.append(
            (
                "持仓",
                f"{in_hand} / {hc['n']}" + (" 已满" if int(in_hand) >= int(hc["n"]) else ""),
                pk.CHIP_WARN,
            )
        )
    as_of = dash.get("as_of_hhmm") or None
    return {
        "kpis": kpis,
        "sections": sections,
        "chips": chips,
        "tag": "终稿",
        "sub": f"截点 {as_of}" if as_of else "",
        "as_of": f"{inp.day} {as_of}" if as_of else None,
        "card_kpis": [
            kpi_cell("买入 / 卖出", f"{len(buys_f)} / {len(sells_f)} 笔" if have_db else "—"),
            kpi_cell("落袋", dp.get("realized_pct"), sign=True, nd=2, unit="%"),
            kpi_cell(
                "持仓 / 上限",
                f"{in_hand if in_hand is not None else '—'} / {hc.get('n') if hc.get('n') is not None else '—'}",
            ),
        ],
        "card_tags": [tier] if tier else [],
    }


# ════════════════════════════════════════ 夜链(研判场 · 庭)════════════════════════════════════════


def _market_rows(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    deg = _m(data.get("degree"))
    env = _m(data.get("env"))
    mw = _m(data.get("multiweek"))
    tier = MAINLINE_TIER_ZH.get(str(deg.get("tier") or ""), None)
    widest = _m(deg.get("widest"))
    r1 = {
        "name": "主线度",
        "code": "第一行",
        "pill_html": pk.pill(tier, "pi") if tier else pk.pill("读不到", "pn"),
        "meta": [
            ("最宽的线", pk.esc(_line_name(str(widest.get("key") or ""))) if widest else "—"),
            ("宽度", pk.num(widest.get("width"), 0)),
            ("在前三", pk.num(widest.get("streak_top3"), 0, " 天")),
            (
                "名次留存",
                pk.num(
                    (_f(deg.get("retention")) or 0) * 100
                    if deg.get("retention") is not None
                    else None,
                    0,
                    "%",
                ),
            ),
        ],
    }
    from src.analytics import env_gear as eg

    gl = eg.gear_label(str(env.get("machine_gear"))) if env.get("machine_gear") else None
    r2 = {
        "name": "赚亏效应",
        "code": "第二行",
        "pill_html": pk.pill(f"机器锚 {gl}", "pi") if gl else pk.pill("读不到", "pn"),
        "meta": [
            ("亏钱信号", f"{pk.num(env.get('loss_n'), 0)} / 5"),
            ("赚钱信号", f"{pk.num(env.get('win_n'), 0)} / 6"),
            ("亏钱闸", "收盘命中" if env.get("quick_gate_close") else ("没命中" if env else "—")),
        ],
        "extra": pk.esc(str(data.get("env_two_counts") or ""))
        if data.get("env_two_counts")
        else "",
    }
    rd = _m(mw.get("readings"))
    r3 = {
        "name": "多周市道",
        "code": "第三行 · 背景",
        "pill_html": pk.pill("背景", "pn"),
        "meta": [(str(k).replace("market.", ""), pk.signed(v)) for k, v in list(rd.items())[:4]],
        "extra": pk.esc(str(mw.get("note") or "")) if mw.get("note") else "",
    }
    return [r1, r2, r3]


def _wall_cards(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    from src.feishu.night_base_map import conds_human

    out = []
    for c in _l(data.get("line_cards"))[:12]:
        if not isinstance(c, Mapping):
            continue
        cells = _m(c.get("cells"))
        j = _m(c.get("judgement"))
        st = _state_word(_cell_v_safe(cells, "line.line_state"))
        out.append(
            {
                "name": _line_name(str(c.get("line_key") or ""), cells),
                "kind": "主攻" if c.get("attack") else ("观察" if j else "机器底图"),
                "state": st,
                "strong": conds_human(j.get("strong_if")) if j.get("strong_if") else "",
                "bad": conds_human(j.get("weak_if")) if j.get("weak_if") else "",
                "note": "" if j else "夜里没判 · 只有机器栏",
            }
        )
    return out


def _cell_v_safe(cells: Mapping[str, Any], key: str) -> Any:
    return _m(cells.get(key)).get("v")


def _script_cards(data: Mapping[str, Any]) -> str:
    out = []
    ex_all = _m(data.get("exits"))
    for code in _l(data.get("held")):
        ex = _m(ex_all.get(code))
        exp = _m(ex.get("expect"))
        br = []
        for k, zh in (("beat", "超预期"), ("meet", "符合"), ("miss", "不及")):
            v = exp.get(k)
            txt = (
                v
                if isinstance(v, str)
                else (_m(v).get("text") or _m(v).get("do") or (str(v) if v else ""))
            )
            br.append((zh, str(txt or "—")))
        bd = _m(_m(_m(data.get("baskets")).get(code)).get("daily"))
        st = LINE_STATE_ZH.get(str(bd.get("state") or ""), None) if bd else None
        s_px, d_px = _m(ex.get("structure")).get("px"), _m(ex.get("disaster")).get("px")
        whys = [
            (
                "篮子",
                pk.esc(f"{st or '—'} · 票对篮子 ") + pk.signed(bd.get("stock_minus_eq"), 2, "pp")
                if bd
                else '<span class="mut">篮子没读到</span>',
            ),
            (
                "两条止损",
                f"结构 {pk.num(s_px, 2)} · 灾难 {pk.num(d_px, 2)} · 复核点 {pk.num(ex.get('review'), 2)}",
            ),
        ]
        out.append(
            pk.ticket(
                name=_name(data, code),
                code=str(code),
                pill_html=_state_pill(st) if st else pk.pill("剧本", "pn"),
                side="",
                trio=[],
                whys=whys,
                gauge_html=pk.branches(br),
            )
        )
    return "".join(out) or '<div class="empty">今晚没有持仓(或持仓没读到)</div>'


def page_night(inp: PageInput, b: Mapping[str, Any]) -> dict[str, Any]:
    from src.feishu.headline import parse_strongest_picks

    data = inp.data
    deg = _m(data.get("degree"))
    env = _m(data.get("env"))
    tier = MAINLINE_TIER_ZH.get(str(deg.get("tier") or ""), None)
    widest = _m(deg.get("widest"))
    held = _l(data.get("held"))
    cards = _wall_cards(data)
    from src.analytics import env_gear as eg

    gl = eg.gear_label(str(env.get("machine_gear"))) if env.get("machine_gear") else None
    kpis = [
        (
            "主线度",
            pk.esc(tier or "—"),
            f"最宽 {_line_name(str(widest.get('key') or ''))}" if widest else "读不到",
            "g-acc",
        ),
        (
            "亏钱信号",
            f"{env.get('loss_n') if env.get('loss_n') is not None else '—'}<small>/ 5</small>",
            f"赚钱 {env.get('win_n') if env.get('win_n') is not None else '—'} / 6",
            "g-warn",
        ),
        ("环境档", pk.esc(gl or "—"), "机器锚 · 顺势账的预算表", ""),
        (
            "持仓",
            f"{len(held)}<small>只</small>" if data.get("held") is not None else "—",
            "每只明天的剧本在下面",
            "",
        ),
    ]
    sec_market = pk.items(_market_rows(data), empty="市场三行没读到")
    sec_wall = pk.wall(cards, empty="今晚没有线卡(或没读到)")
    pb = [str(x) for x in _l(data.get("playbook"))]
    sec_pb = (
        pk.fold(
            "打法表全文",
            '<div class="raw"><ul>' + "".join(f"<li>{pk.esc(x)}</li>" for x in pb) + "</ul></div>",
            open_=True,
        )
        if pb
        else '<div class="empty">打法表没读到 —— 看原文「打法表」段</div>'
    )
    from src.feishu.headline import LINE_PICK_KINDS

    picks = [
        p
        for p in (parse_strongest_picks(inp.md) if inp.md else [])
        if p.get("pick_kind") in LINE_PICK_KINDS
    ]

    def _subject(dk: str) -> str:
        body = dk.split(":", 1)[-1].strip() if ":" in dk else dk
        parts = body.split(" ", 1)
        if len(parts) == 2 and parts[0].lstrip("#").isdigit():
            return parts[1].strip()
        return f"簇 {body}" if body.lstrip("#").isdigit() else body

    prow = [
        {
            "name": str(p.get("name") or p.get("code") or "—"),
            "code": str(p.get("code") or ""),
            "pill_html": pk.pill(_subject(str(p.get("direction_key") or "")) or "—", "pi"),
            "extra": pk.esc(str(p.get("basis") or "")),
        }
        for p in picks
    ]
    sections = [
        pk.section("推理链 ① 市场三行", "wave", sec_market + say_of(b, "市场"), hint="收盘口径"),
        pk.section(
            "推理链 ② 各条线明天怎样算强 / 坏",
            "chain",
            sec_wall + say_of(b, "线卡"),
            hint=f"线卡 {len(cards)} 张",
        ),
        pk.section("推理链 ③ 打法表", "flag", sec_pb + say_of(b, "打法表")),
        pk.section(
            "推理链 ④ 每仓剧本",
            "bag",
            _script_cards(data) + say_of(b, "剧本"),
            hint="次日预期表三支 · 两条止损",
        ),
        pk.section(
            "推理链 ⑤ 线级最强票",
            "eye",
            pk.items(prow, empty="终稿里没有线级 STRONGEST_PICK 行") + say_of(b, "最强票"),
            hint="论点与复核点 · 到了重判",
        ),
    ]
    chips = []
    if tier:
        chips.append(("主线度", tier, pk.CHIP_PINK))
    if gl:
        chips.append(("环境档", gl, pk.CHIP_UP))
    if env:
        chips.append(
            (
                "亏钱闸",
                "收盘命中" if env.get("quick_gate_close") else "没命中",
                pk.CHIP_WARN if env.get("quick_gate_close") else pk.CHIP_DOWN,
            )
        )
    sd = data.get("service_date")
    return {
        "kpis": kpis,
        "sections": sections,
        "chips": chips,
        "tag": "终稿",
        "sub": f"服务 {sd}" if sd else "",
        "as_of": str(sd) if sd else None,
        "card_kpis": [
            kpi_cell("主线度", tier or "—"),
            kpi_cell("最宽线", _line_name(str(widest.get("key") or "")) if widest else "—"),
            kpi_cell("环境档", gl or "—"),
        ],
        "card_tags": [tier] if tier else [],
    }


# ════════════════════════════════════════ 隔夜哨兵 ════════════════════════════════════════


def page_sentinel(inp: PageInput, b: Mapping[str, Any]) -> dict[str, Any]:
    data = inp.data
    facts = _m(data.get("facts"))
    rows = []
    for f in _l(facts.get("rows")):
        if not isinstance(f, Mapping):
            continue
        disp = _m(f.get("disposal"))
        objs = [str(x) for x in _l(disp.get("objects") or disp.get("object_keys"))] or (
            [str(disp.get("object_key"))] if disp.get("object_key") else []
        )
        change = str(disp.get("playbook_change") or disp.get("action") or disp.get("why") or "")
        if f.get("missing"):
            change = "🔴 漏 · 哨兵没落对象"
        rows.append(
            {
                "fact": f"{f.get('code') or ''} {f.get('title') or ''}".strip(),
                "objects": objs,
                "change": change,
            }
        )
    ov = _m(data.get("overnight"))
    spot = _m(_m(ov.get("spot")).get("quotes"))
    orow = [[pk.esc(k), pk.signed(v)] for k, v in spot.items()]
    if ov.get("a50_pct") is not None:
        orow.append(["A50", pk.signed(ov.get("a50_pct"))])
    if ov.get("futures_worst_pct") is not None:
        orow.append(["期货最差", pk.signed(ov.get("futures_worst_pct"))])
    revs = [r for r in _l(data.get("revisions")) if isinstance(r, Mapping)]
    rev_html = "".join(
        f'<div class="fl"><p class="f">{pk.esc(str(rr.get("label") or rr.get("row_id") or "一行"))}</p>'
        + pk.before_after(str(rr.get("before") or "—"), str(rr.get("after") or "—"))
        + (f'<p class="x">{pk.esc(str(rr.get("reading")))}</p>' if rr.get("reading") else "")
        + "</div>"
        for r in revs
        for rr in _l(r.get("rows"))
        if isinstance(rr, Mapping)
    )
    if not rows:
        # 库里没读到 ⇒ 原文「落对象」表那一路
        head, trows = md_table_rows(md_section(inp.md, "结论") or inp.md)
        for tr in trows[:30]:
            rows.append(
                {"fact": " · ".join(tr[:2]), "objects": tr[2:3], "change": " · ".join(tr[3:])}
            )
    held = _l(data.get("held"))
    kpis = [
        (
            "隔夜事实",
            f"{facts.get('n_list') if facts.get('n_list') is not None else '—'}<small>条</small>",
            f"落对象 {facts.get('n_disposed') if facts.get('n_disposed') is not None else '—'} 条",
            "g-acc",
        ),
        (
            "漏的",
            f"{facts.get('n_missing') if facts.get('n_missing') is not None else '—'}<small>条</small>",
            "清单里有、落对象没有",
            "g-warn" if facts.get("n_missing") else "",
        ),
        (
            "打法表改了",
            f"{sum(len(_l(r.get('rows'))) for r in revs)}<small>行</small>"
            if data.get("revisions") is not None
            else "—",
            "哨兵改的那几行",
            "",
        ),
        (
            "冲击档",
            pk.esc(str(ov.get("shock_band") or "无")) if ov else "—",
            "隔夜外盘",
            "g-up" if ov.get("shock_band") not in (None, "", "none") else "",
        ),
    ]
    sections = [
        pk.section(
            "事实 → 对象 → 改动",
            "chain",
            pk.flow(rows, empty="隔夜没有事实进清单(或没读到)") + say_of(b, "事实"),
            hint=f"{len(rows)} 条",
        ),
        pk.section(
            "外盘映射",
            "wave",
            pk.table(
                ["品种", "涨跌"], orow, right=(1,), empty="外盘行没读到(06:57 预核包没有市场行)"
            )
            + say_of(b, "外盘"),
        ),
        pk.section(
            "打法表改了哪几行",
            "flag",
            (
                f'<div class="flow">{rev_html}</div>'
                if rev_html
                else '<div class="empty">哨兵今天没改打法表(或没读到)</div>'
            )
            + say_of(b, "改动"),
        ),
    ]
    return {
        "kpis": kpis,
        "sections": sections,
        "chips": [("持仓", f"{len(held)} 只", pk.CHIP_ACC)] if data.get("held") is not None else [],
        "tag": "终稿",
        "sub": f"服务交易日 {inp.day}",
        "as_of": inp.day,
        "card_kpis": [
            kpi_cell("隔夜事实", f"{facts.get('n_list', '—')} 条"),
            kpi_cell("漏落对象", f"{facts.get('n_missing', '—')} 条"),
            kpi_cell("冲击档", str(ov.get("shock_band") or "无") if ov else "—"),
        ],
        "card_tags": [],
    }


# ════════════════════════════════════════ 周会 ════════════════════════════════════════


#: 第一把尺三种分组(`trade_ruler.GROUP_BYS` 同序)→ 中文
GROUP_ZH: dict[str, str] = {
    "book": "按哪本账",
    "tier_at_buy": "按买入时主线度",
    "entry_class": "按入场类别",
}


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def weekly_numbers(data: Mapping[str, Any]) -> dict[str, Any]:
    """周会第一把尺读数(纯函数):三种分组小计 · 右尾捕获 · 卖早了多少 · 改写对错(样本数照印 · 没有 ⇒ None)."""
    ruler = _m(data.get("ruler"))
    subs = _m(ruler.get("subtotals"))
    closed = [
        r for r in _l(ruler.get("rows")) if isinstance(r, Mapping) and r.get("row_kind") == "closed"
    ]
    cap = [float(r["capture"]) for r in closed if _f(r.get("capture")) is not None]
    early = [
        float(r["post5_stock_pct"]) for r in closed if _f(r.get("post5_stock_pct")) is not None
    ]
    jd = [j for j in _l(_m(data.get("rewrite")).get("judgements")) if isinstance(j, Mapping)]
    mr = [j.get("model_right") for j in jd if j.get("model_right") is not None]
    return {
        "subs": {by: [x for x in _l(subs.get(by)) if isinstance(x, Mapping)] for by in GROUP_ZH},
        "n_closed": len(closed),
        "capture": _mean(cap),
        "capture_n": len(cap),
        "early": _mean(early),
        "early_n": len(early),
        "rewrite_right": sum(1 for x in mr if x),
        "rewrite_n": len(mr),
        "missing": ruler.get("missing"),
    }


def page_weekly(inp: PageInput, b: Mapping[str, Any]) -> dict[str, Any]:
    data = inp.data
    wn = weekly_numbers(data)
    blocks = []
    for by, zh in GROUP_ZH.items():
        rows = wn["subs"].get(by) or []
        if not rows:
            continue
        blocks.append(f'<p class="mut">{pk.esc(zh)}(只算已了结的笔 · 未扣费)</p>')
        blocks.append(
            pk.cmp_bars([(str(x.get("key") or "—"), x.get("mean"), "self") for x in rows[:6]])
            + pk.table(
                ["组", "笔数", "均", "对篮子", "对中证1000"],
                [
                    [
                        pk.esc(str(x.get("key") or "—")),
                        pk.num(x.get("n"), 0),
                        pk.signed(x.get("mean")),
                        pk.signed(x.get("vs_basket")),
                        pk.signed(x.get("vs_bench")),
                    ]
                    for x in rows
                ],
                right=(1, 2, 3, 4),
            )
        )
    if not blocks:
        blocks.append(
            f'<div class="empty">{pk.esc(wn.get("missing") or "第一把尺这周没有已了结的笔(或没读到)")} —— 看原文「下注记分卡」段</div>'
        )
    wl = [x for x in _l(data.get("week_lines")) if isinstance(x, tuple | list)]
    lines_html = (
        pk.two_lines([(str(x[0]), x[1], x[2]) for x in wl], a="权益", b="中证1000") if wl else ""
    )
    trio_rows = [
        [
            "右尾捕获",
            (
                f'约 <b class="num">{wn["capture"] * 100:.0f}%</b>(拿到篮子最大涨幅的几成 · n{wn["capture_n"]})'
                if wn["capture"] is not None
                else "—"
            ),
        ],
        [
            "卖早了多少",
            (
                pk.signed(wn["early"]) + f"(卖后 5 日票涨跌均 · n{wn['early_n']} · + = 卖早了)"
                if wn["early"] is not None
                else "—"
            ),
        ],
        [
            "改写对错",
            (
                f'对 <b class="num">{wn["rewrite_right"]}</b> / {wn["rewrite_n"]}(执行官改写机器初判 · 次日事实判)'
                if wn["rewrite_n"]
                else "—"
            ),
        ],
    ]
    concl = md_section(inp.md, "结论") or ""
    proposals = md_bullets(md_section(inp.md, "论点") or "", limit=12)
    decide = md_bullets(_sub_section(concl, "拍板清单")) or [
        x for x in md_bullets(concl) if "拍板" in x
    ]
    sections = [
        pk.section(
            "记分 · 第一把尺",
            "bars",
            "".join(blocks) + lines_html + say_of(b, "第一把尺"),
            hint="三种分组小计",
        ),
        pk.section(
            "归因",
            "scale",
            pk.table(["读数", "这周"], trio_rows)
            + pk.items([{"name": x[:120]} for x in proposals], empty=MISSING_TEXT)
            + say_of(b, "归因"),
            hint="右尾 · 卖早 · 改写 · 论点",
        ),
        pk.section(
            "提案与拍板清单",
            "check",
            pk.items(
                [{"name": x[:160]} for x in decide], empty="这周没有要拍板的(或原文没写拍板清单)"
            )
            + say_of(b, "提案"),
        ),
    ]
    n = len(decide)
    card_kpis = []
    for by, zh in GROUP_ZH.items():
        rows = wn["subs"].get(by) or []
        top = ", ".join(
            f"{x.get('key')} {(_f(x.get('mean')) or 0):+.1f}%(n{x.get('n')})"
            for x in rows[:2]
            if _f(x.get("mean")) is not None
        )
        card_kpis.append(kpi_cell(zh, top or "—"))
    from src.feishu import card_kit as ck

    return {
        "kpis": [
            ("了结", f"{wn['n_closed']}<small>笔</small>", "第一把尺 · 未扣费", "g-acc"),
            (
                "右尾捕获",
                pk.num(wn["capture"] * 100 if wn["capture"] is not None else None, 0, "%"),
                f"n{wn['capture_n']}",
                "",
            ),
            ("卖早了", pk.signed(wn["early"]), "卖后 5 日票涨跌均", ""),
            ("要拍板", f"{n}<small>题</small>", "拍板清单", "g-warn" if n else ""),
        ],
        "sections": sections,
        "chips": [("要你拍板", f"{n} 题", pk.CHIP_PINK)] if n else [],
        "tag": "终稿",
        "sub": "交易周复盘",
        "as_of": inp.day,
        "card_kpis": card_kpis,
        "card_tags": [],
        "card_blocks": [
            {
                "table": {
                    "title": "右尾捕获 · 卖早了多少 · 改写对错",
                    "columns": [ck.col("读数"), ck.col("这周")],
                    "rows": [
                        [
                            "右尾捕获",
                            f"约 {wn['capture'] * 100:.0f}%(n{wn['capture_n']})"
                            if wn["capture"] is not None
                            else "—",
                        ],
                        [
                            "卖早了多少",
                            (ck.signed_md(wn["early"]) + f"(n{wn['early_n']})")
                            if wn["early"] is not None
                            else "—",
                        ],
                        [
                            "改写对错",
                            f"对 {wn['rewrite_right']} / {wn['rewrite_n']}"
                            if wn["rewrite_n"]
                            else "—",
                        ],
                    ],
                }
            }
        ],
        "card_folds": [{"title": "拍板清单", "lines": decide or ["这周没有要拍板的"]}],
    }


def _sub_section(text: str, name: str) -> str:
    """节内 `### 名` 那一小节原文(`###` / `####` 级 · 名字在去掉前缀符号与序号后的节头里 · #1472 续)."""
    from src.feishu.headline import heading_parts

    out, on = [], False
    for ln in str(text or "").splitlines():
        hp = heading_parts(ln)
        if hp and hp[0] >= 3:
            on = name in hp[1]
            continue
        if on:
            out.append(ln)
    return "\n".join(out)


# ════════════════════════════════════════ 周锚轻会 · 维护会 ════════════════════════════════════════


def _md_table_html(text: str | None, *, empty: str) -> str:
    head, rows = md_table_rows(text)
    if not head:
        return f'<div class="empty">{pk.esc(empty)}</div>'
    return pk.table(head, [[pk.inline_md(c) for c in r] for r in rows])


def page_anchor(inp: PageInput, b: Mapping[str, Any]) -> dict[str, Any]:
    concl = md_section(inp.md, "结论") or ""
    rank = _sub_section(concl, "研究面排序前三") or _sub_section(concl, "排序")
    nxt = _sub_section(concl, "预判下周")
    debt = md_section(inp.md, "未完成") or ""
    sections = [
        pk.section(
            "扫描 → 排序",
            "list",
            (
                pk.items([{"name": x[:140]} for x in md_bullets(rank)], empty=MISSING_TEXT)
                if md_bullets(rank)
                else _md_table_html(rank, empty=MISSING_TEXT)
            )
            + say_of(b, "排序"),
            hint="研究面前三",
        ),
        pk.section(
            "结论 · 下周预判",
            "trend",
            _md_table_html(nxt, empty="")
            if md_table_rows(nxt)[0]
            else pk.items([{"name": x[:160]} for x in md_bullets(nxt)], empty=MISSING_TEXT),
        ),
        pk.section(
            "欠账",
            "tool",
            pk.items([{"name": x[:160]} for x in md_bullets(debt)], empty=MISSING_TEXT)
            + say_of(b, "欠账"),
        ),
    ]
    return {
        "kpis": [
            ("前三", f"{len(md_bullets(rank))}<small>条</small>", "研究面排序", "g-acc"),
            ("欠账", f"{len(md_bullets(debt))}<small>条</small>", "未完成清单", "g-warn"),
        ],
        "sections": sections,
        "chips": [],
        "tag": "终稿",
        "sub": "周锚日",
        "as_of": inp.day,
        "card_kpis": [
            kpi_cell("研究面前三", f"{len(md_bullets(rank))} 条"),
            kpi_cell("欠账", f"{len(md_bullets(debt))} 条"),
        ],
        "card_tags": [],
    }


def page_maint(inp: PageInput, b: Mapping[str, Any]) -> dict[str, Any]:
    fix = md_section(inp.md, "要修清单") or ""
    decide = md_section(inp.md, "等用户拍板") or ""
    dead = md_section(inp.md, "建议删除") or ""
    later = md_section(inp.md, "没查完") or ""
    sections = [
        pk.section(
            "分诊 → 根因 → 去向",
            "tool",
            (
                _md_table_html(fix, empty=MISSING_TEXT)
                if md_table_rows(fix)[0]
                else pk.items([{"name": x[:200]} for x in md_bullets(fix)], empty=MISSING_TEXT)
            )
            + say_of(b, "清单"),
            hint="要修清单",
        ),
        pk.section(
            "等你拍板",
            "check",
            pk.items([{"name": x[:200]} for x in md_bullets(decide)], empty="这周没有要你拍板的"),
        ),
        pk.section(
            "建议删除的死件",
            "list",
            pk.items([{"name": x[:200]} for x in md_bullets(dead)], empty="这周没有建议删除的"),
        ),
        pk.section(
            "欠账",
            "flag",
            pk.items([{"name": x[:200]} for x in md_bullets(later)], empty=MISSING_TEXT)
            + say_of(b, "欠账"),
        ),
    ]
    n_fix = len(md_table_rows(fix)[1]) or len(md_bullets(fix))
    return {
        "kpis": [
            ("要修", f"{n_fix}<small>条</small>", "要修清单", "g-warn"),
            ("等拍板", f"{len(md_bullets(decide))}<small>题</small>", "等用户", "g-acc"),
            ("死件", f"{len(md_bullets(dead))}<small>件</small>", "建议删除", ""),
        ],
        "sections": sections,
        "chips": [],
        "tag": "终稿",
        "sub": "周锚日 · 开发会话",
        "as_of": inp.day,
        "card_kpis": [
            kpi_cell("要修", f"{n_fix} 条"),
            kpi_cell("等拍板", f"{len(md_bullets(decide))} 题"),
        ],
        "card_tags": [],
    }


__all__ = [
    "page_anchor",
    "page_endgame",
    "page_maint",
    "page_night",
    "page_sentinel",
    "page_weekly",
]
