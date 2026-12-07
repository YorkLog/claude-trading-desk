"""博弈状态 · 共用文案(DEC-261 批 3 后半 · 2026-10-02 · 0-LLM · 只渲染不判断)

四个读方都从这里取文案 —— 深页一行(`evidence_pack.build_pack`)· 回踩窗页两格(`research_window.render_lines`)·
两份盘中就绪包首屏「资金主导方」行(`readiness_packs_job`)· 组合侧四数段「仓位档」行(`evidence_pack_render.render_capacity_lines`)。
**口径只写在这一处**(铁律 40.3 #1):改一个缩写、一个单位,四个读方同时变。

读数全是读数,不进闸(DEC-227);缺位印「—」不猜;签名三值印 ✔ / ✘ / ?(unknown 不是「否」· ✘ 带「成立 / 可算」条数,✘4/5 ≠ 没有派发)。
"""

from __future__ import annotations

from typing import Any

#: 身份词表(与 `evidence_pack_render._IDENTITY_ZH` 同值 · 那边是 F0 行的局部副本,改这里要同步 · 守卫见 tests)
IDENTITY_ZH: dict[str, str] = {
    "inst": "机构",
    "hotmoney": "游资",
    "foreign": "外资",
    "passive": "被动",
    "margin_retail": "融资盘",
    "none": "无",
    "unknown": "?",
}
SIG_MARK: dict[str, str] = {"true": "✔", "false": "✘", "unknown": "?"}
#: DEC-263 E2 · 卖方覆盖阶段 / 机构关注度 中文(单一副本 · 深页 / 回踩窗页 / 方向页共用)
SELLSIDE_ZH: dict[str, str] = {
    "undiscovered": "未被发现",
    "just_discovered": "刚被发现",
    "consensus": "共识中",
    "over_consensus": "过度共识",
}
INST_ATT_ZH: dict[str, str] = {"none": "无调研", "light": "零星", "warm": "升温", "heavy": "扎堆"}
SUPPORT_KIND_ZH: dict[str, str] = {
    "chip_dense": "筹码峰",
    "ma5": "MA5",
    "ma10": "MA10",
    "ma20": "MA20",
    "vwap_1sigma": "VWAP−1σ",
    "margin_liq": "强平带",
    "strong_cost_hi": "强手带上沿",
}


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _num(v: Any, fmt: str, dash: str = "—") -> str:
    x = _f(v)
    return dash if x is None else format(x, fmt)


def sig_mark(v: Any) -> str:
    return SIG_MARK.get(str(v), "?") if v is not None else "—"


def sig_text(row: dict[str, Any] | None, side: str) -> str:
    """签名三值 + ✘ 时的「成立 / 可算」条数(2026-10-03 升级质量复核).

    病:签名是**全真才 ✔** 的合取,✘ 覆盖 0/5 ~ 4/5(09-30 派发 ✘ 339 只里 4/5 有 11 只、3/5 有 45 只),
    只印 ✘ 会被读成「没有派发」—— 而派发只认 DEC-253 三判据,签名 ✘ 只说明「五条没全中」。
    `sig_basis` 缺(旧行 / 预裁子集没带)⇒ 只印符号。
    """
    r = row or {}
    v = r.get(f"{side}_sig")
    mark = sig_mark(v)
    if str(v) not in ("false", "true"):
        return mark
    b = r.get("sig_basis")
    if isinstance(b, str):
        import json

        try:
            b = json.loads(b)
        except ValueError:
            b = None
    conds = b.get(side) if isinstance(b, dict) else None
    if not isinstance(conds, dict):
        return mark
    known = [c for c in conds.values() if c is not None]
    if not known:
        return mark
    # 🔴 2026-10-31 评审:强手第一条没有真来源时 = 不可算,✔ 可能只有 3~4 条全中 ⇒ ✔ 也印 k/n;全可算且全中才只印 ✔(与原来同形)
    if str(v) == "true" and len(known) == len(conds):
        return mark
    return f"{mark}{sum(1 for c in known if c)}/{len(known)}"


#: 签名各条的人话名(2026-10-20 · #983 ⑨:就绪包只印「✘2/5」计数,看不出中的是哪几条)
SIG_COND_ZH: dict[str, str] = {
    "price_up_20d": "20 日价涨",
    "elg_net_sell_20d": "特大单 20 日净卖",
    "seller_is_strong": "卖方是强手",
    "retail_absorb_high": "散户接盘高",
    "above_strong_cost_1board": "高于强手成本一板",  # 只认真强手来源(用户 2026-10-30 · 没有 ⇒ 这条不可算)
    "survey_up": "调研升温",
    "holders_down": "户数降",
    "buyer_is_inst": "买方是机构",
    "block_inst_takeover": "大宗机构接盘",
    "chip_peak_converge_down": "筹码峰下移收敛",
    "flat_or_shrink_pullback": "缩量横盘 / 回踩",
}


def sig_hits(row: dict[str, Any] | None, side: str) -> str:
    """签名里**已成立**的那几条(纯函数)→「(中:特大单 20 日净卖 · 散户接盘高)」· 一条没中 / 没有 basis ⇒ 空串."""
    b = (row or {}).get("sig_basis")
    if isinstance(b, str):
        import json

        try:
            b = json.loads(b)
        except ValueError:
            return ""
    conds = b.get(side) if isinstance(b, dict) else None
    if not isinstance(conds, dict):
        return ""
    hits = [SIG_COND_ZH.get(str(k), str(k)) for k, v in conds.items() if v is True]
    return f"(中:{' · '.join(hits)})" if hits else ""


def cost_vs_cell(row: dict[str, Any] | None) -> str:
    """现价 vs 两条成本带(纯函数 · 🔴 用户 2026-10-30:强手 = 机构席 / 大宗 / 定增 / 增持 / 回购 · 筹码均价 = 模型估算 · 不混)."""
    r = row or {}
    pv = r.get("px_vs_strong_cost_pct")
    strong = f"现价 vs 强手成本 {_num(pv, '+.1f')}%" if pv is not None else "强手成本 —(无真来源)"
    return f"{strong} · 现价 vs 筹码均价 {_num(r.get('px_vs_chip_cost_pct'), '+.1f')}%"


def cost_band_cell(row: dict[str, Any] | None) -> str:
    """两条成本带的价位(纯函数 · 就绪包博弈价位行):强手带没有真来源 ⇒ 明说,止损锚不用它."""
    r = row or {}
    lo, hi = r.get("strong_cost_lo"), r.get("strong_cost_hi")
    strong = (
        f"强手成本带 {_num(lo, '.2f')}~{_num(hi, '.2f')}(中 {_num(r.get('strong_cost_mid'), '.2f')} · 收盘 vs 中 "
        f"{_num(r.get('px_vs_strong_cost_pct'), '+.1f')}%)"
        if lo is not None and hi is not None
        else "强手成本带 —(无真来源 · 不作止损锚)"
    )
    chip = (
        f"筹码均价带 {_num(r.get('chip_cost_lo'), '.2f')}~{_num(r.get('chip_cost_hi'), '.2f')}"
        f"(收盘 vs 中 {_num(r.get('px_vs_chip_cost_pct'), '+.1f')}%)"
    )
    return f"{strong} · {chip}"


def game_deep_line(row: dict[str, Any] | None, *, data_date: Any = None) -> str:
    """深页「博弈」一行(七段之外 · 与出场质量行同位)· 无行 ⇒ 一句「无」不是空串."""
    if not row:
        return "博弈(DEC-261):—(该票当日无博弈状态行 · 19:57 job 未跑或不在宇宙里)"
    basis = str(row.get("eff_float_basis") or "")
    basis_zh = {
        "top10_locked": "锁定扣减",
        "top10_locked_overshoot": "扣过头兜底",
        "free_share_fallback": "iFinD 自由流通",
        "float_share_only": "名义流通",
        "no_share_data": "无股本",
    }.get(basis, basis or "—")
    roles = (
        f"{IDENTITY_ZH.get(str(row.get('buyer_20d')), '?')}买/"
        f"{IDENTITY_ZH.get(str(row.get('seller_20d')), '?')}卖"
    )
    # 台账 #1250 第三轮:派系表有、龙虎榜明细无的游资 / 外资席位(金额不拿派系表兜底)⇒ 身份读数后写明
    _gap = ((row.get("as_of") or {}) if isinstance(row.get("as_of"), dict) else {}).get(
        "identity_faction_gap"
    )
    if _gap:
        roles += f"({_gap})"
    qp = row.get("quant_parts") or {}
    quant = _num(row.get("quant_participation"), ".0f")
    if quant != "—":
        quant += (
            f"(半衰 {_num(qp.get('vwap_halflife_min'), '.0f')}m · "
            f"尾盘 {_num((_f(qp.get('last15_amt_share')) or 0) * 100, '.0f')}%)"
        )
    sup = _num(row.get("pullback_support"), ".2f")
    if sup != "—":
        sup += f"({SUPPORT_KIND_ZH.get(str(row.get('pullback_support_kind')), str(row.get('pullback_support_kind') or '?'))})"
    d = row.get("trade_date")
    stamp = f" @{str(d)[5:]}" if (d and data_date and str(d) != str(data_date)) else ""
    oh_warn = overhead_understate_note(row)
    return (
        f"博弈(DEC-261{stamp}):有效换手 {_num(row.get('eff_turnover_pct'), '.1f')}%({basis_zh})· "
        f"{cost_vs_cell(row)} · {roles} · "
        f"弱手 {_num(row.get('retail_absorb_score'), '.0f')} · 量化 {quant} · "
        f"上方筹码 +5% {_num(row.get('overhead_chip_pct_5'), '.1f')}% / +10% {_num(row.get('overhead_chip_pct_10'), '.1f')}%"
        f"{f'({oh_warn})' if oh_warn else ''} · "
        f"回踩支撑 {sup} · 强平带 {_num(row.get('margin_liq_price'), '.2f')} · "
        f"30 日解禁 {_num(row.get('supply_calendar_30d_pct'), '.1f')}%{supply_gap_note(row)} · "
        f"签名 派发{sig_text(row, 'distribute')} 建仓{sig_text(row, 'accumulate')} · "
        f"{sellside_cell(row)} · {inst_attention_cell(row)}"
    )


def overhead_understate_note(row: dict[str, Any] | None) -> str:
    """⑦b 筹码模型可能低估上方套牢(2026-11-12 · 只印不否决)· 读 `sig_basis.overhead_check`(19:57 写)·
    真实 − 模型 ≥ 20pp ⇒ 一句带两数的提示;没有核对 / 没低估 / 模型缺 ⇒ 空串.

    深页「博弈」行(证据包)与执行官快审包(`query_quick_review` money 段)同一句。
    """
    chk = _overhead_chk(row)
    if chk is None:
        return ""
    return (
        f"⚠ 模型可能低估上方套牢:近 {_num(chk.get('window_n'), '.0f')} 日上方 10% 区间真实成交占流通 "
        f"{_num(chk.get('real_turn_10_pct'), '.1f')}%(模型 {_num(chk.get('model_10_pct'), '.1f')}%)"
    )


def _overhead_chk(row: dict[str, Any] | None) -> dict[str, Any] | None:
    b = (row or {}).get("sig_basis")
    if isinstance(b, str):
        try:
            import json as _json

            b = _json.loads(b)
        except (TypeError, ValueError):
            return None
    chk = b.get("overhead_check") if isinstance(b, dict) else None
    return chk if isinstance(chk, dict) and chk.get("understate") is True else None


def overhead_real_short(row: dict[str, Any] | None) -> str:
    """F0「博弈」格的短版(压5 后面):「⚠真实上方10% 26%」· 没低估 ⇒ 空串(全句见 `overhead_understate_note`)."""
    chk = _overhead_chk(row)
    if chk is None:
        return ""
    return f"⚠真实上方10% {_num(chk.get('real_turn_10_pct'), '.0f')}%"


def supply_gap_note(row: dict[str, Any] | None) -> str:
    """供给日历的缺源注(纯函数 · 2026-10-20 · #983 §2-⑤):减持预披露无源 ⇒ 「0」不等于没有供给."""
    parts = (row or {}).get("supply_calendar_parts")
    if isinstance(parts, dict) and parts.get("holder_sell_plan") == "data_gap":
        return "(减持预披露缺源 · 0 ≠ 无供给)"
    return ""


def game_price_line(row: dict[str, Any] | None) -> str:
    """盘中就绪包「博弈价位」一行(DEC-270 3.1-C ② · 价位类读数 · T-1)· 无行 ⇒ 一句「无」不是空串.

    只摆价位锚:强手成本带 ‖ 筹码均价带(低~高 · 中 · 两条分开)· 回踩支撑(哪一类)· 融资强平带 · 上下方 5% 筹码 · 两个签名;
    盘中价相对它们在哪,由读的人对着读数表现价比,这里不算「离支撑还有几 %」(现价随时在变,T-1 底图不该冒充现价)。
    """
    if not row:
        return "博弈价位 —(该票无博弈状态行 · 19:57 job 未跑或不在宇宙里)"
    sup = _num(row.get("pullback_support"), ".2f")
    if sup != "—":
        kind = str(row.get("pullback_support_kind") or "")
        sup += f"({SUPPORT_KIND_ZH.get(kind, kind or '?')})"
    d = row.get("trade_date")
    return (
        f"博弈价位(T-1{f' @{str(d)[5:]}' if d else ''}):{cost_band_cell(row)} · "
        f"回踩支撑 {sup} · 强平带 {_num(row.get('margin_liq_price'), '.2f')} · "
        f"上方 +5% 筹码 {_num(row.get('overhead_chip_pct_5'), '.1f')}% / 下方 −5% {_num(row.get('below_chip_pct_5'), '.1f')}% · "
        f"{IDENTITY_ZH.get(str(row.get('buyer_20d')), '?')}买/{IDENTITY_ZH.get(str(row.get('seller_20d')), '?')}卖 · "
        f"签名 派发{sig_text(row, 'distribute')}{sig_hits(row, 'distribute')} "
        f"建仓{sig_text(row, 'accumulate')}{sig_hits(row, 'accumulate')}"
    )


def sellside_cell(row: dict[str, Any] | None) -> str:
    """DEC-263 E2 ① · 「卖方 过度共识(5 家 · 30 日 +3 · 首发 tier1 · 停更 50%)」· 阶段 None ⇒ 「卖方 —(研报表落后)」."""
    if not row:
        return "卖方 —"
    st = row.get("sellside_stage")
    if st is None:
        return "卖方 —(研报表落后或无读数)"
    bits = [f"{_num(row.get('sellside_cov_90d'), '.0f')} 家"]
    d = row.get("sellside_cov_30d_delta")
    if d is not None:
        bits.append(f"30 日 {int(d):+d}")
    if row.get("sellside_first_tier"):
        bits.append(f"首发 {row.get('sellside_first_tier')}")
    sr = _f(row.get("sellside_stale_ratio"))
    if sr is not None:
        bits.append(f"停更 {sr * 100:.0f}%")
    return f"卖方 {SELLSIDE_ZH.get(str(st), str(st))}({' · '.join(bits)})"


def inst_attention_cell(row: dict[str, Any] | None) -> str:
    """DEC-263 E2 ③ · 「调研 升温(21 家 · 30 日 +7 · 基金保险 62%)」."""
    if not row:
        return "调研 —"
    st = row.get("inst_attention_stage")
    if st is None:
        return "调研 —"
    mix = row.get("survey_type_mix") or {}
    bits = [f"{_num(row.get('survey_orgs_90d'), '.0f')} 家"]
    d = row.get("survey_orgs_30d_delta")
    if d is not None:
        bits.append(f"30 日 {int(d):+d}")
    fs = _f(mix.get("fund_share")) if isinstance(mix, dict) else None
    if fs is not None:
        bits.append(f"基金保险 {fs * 100:.0f}%")
    return f"调研 {INST_ATT_ZH.get(str(st), str(st))}({' · '.join(bits)})"


def game_window_cells(row: dict[str, Any] | None) -> tuple[str, str]:
    """回踩窗页两格:(支撑 · 量化 · 上方筹码, 签名 · 身份)· 无行 ⇒ ('—', '—')."""
    if not row:
        return "—", "—"
    sup = _num(row.get("pullback_support"), ".2f")
    if sup != "—":
        sup += f" {SUPPORT_KIND_ZH.get(str(row.get('pullback_support_kind')), '?')}"
    left = (
        f"支撑 {sup} · 量化 {_num(row.get('quant_participation'), '.0f')} · "
        f"上方 {_num(row.get('overhead_chip_pct_5'), '.1f')}%"
    )
    right = (
        f"派发{sig_text(row, 'distribute')} 建仓{sig_text(row, 'accumulate')} · "
        f"{IDENTITY_ZH.get(str(row.get('buyer_20d')), '?')}买/{IDENTITY_ZH.get(str(row.get('seller_20d')), '?')}卖 · "
        f"弱手 {_num(row.get('retail_absorb_score'), '.0f')} · "
        f"{sellside_cell(row)} · {inst_attention_cell(row)}"
    )
    return left, right


def _yi(v: Any) -> str:
    x = _f(v)
    return "—" if x is None else f"{x / 1e8:+.1f} 亿"


def as_of_lag_note(state: dict[str, Any] | None, key: str) -> str:
    """某格读数日(`as_of.<key>`)早于行日 ⇒「(@10-23 · 当日值未落)」· 同日 / 缺 ⇒ 空串(证据包与就绪包同一读口).

    #980 ① 先给证据包的宽基 ETF / 国家队两格补了这一句;2026-10-26 夜同型又撞一次:期指基差 16:10 取数时新浪近月合约
    当日行未出,19:54 博弈表按 `trade_date <= td` 取到 10-23 的基差,两处都当 10-26 当日印(读到旧的不报错)。
    """
    a = (state or {}).get("as_of")
    if isinstance(a, str):
        try:
            import json as _json

            a = _json.loads(a)
        except (TypeError, ValueError):
            a = None
    d = a.get(key) if isinstance(a, dict) else None
    td = (state or {}).get("trade_date")
    if d and td and str(d)[:10] < str(td)[:10]:
        return f"(@{str(d)[5:10]} · 当日值未落)"
    return ""


def inst_inst_note(state: dict[str, Any] | None) -> str:
    """「其中机↔机 X%」一格(`#924` ③ · 用户 2026-10-14 拍(略)· 读 `label_basis.cells` · 缺 ⇒ 空串)."""
    lb = (state or {}).get("label_basis")
    if isinstance(lb, str):
        try:
            import json as _json

            lb = _json.loads(lb)
        except (TypeError, ValueError):
            lb = None
    v = (
        _f(((lb or {}).get("cells") or {}).get("block_inst_inst_ratio"))
        if isinstance(lb, dict)
        else None
    )
    return "" if v is None else f"(其中机↔机 {v * 100:.0f}%)"


def market_regime_header_line(state: dict[str, Any] | None) -> str:
    """就绪包首屏一行:资金主导方标签 + 七格摘要(DEC-261 D1 · 只印不判 · 不改仓位:市场级仓位系数 DEC-283 R8 撤 · 读口 DEC-342 删)."""
    if not state:
        return "🏷 资金主导方:—(market_game_state_daily 无行 · 19:54 job 未跑)"
    nt_ret = state.get("nt_return")
    nt_txt = "回归" if nt_ret else ("无回归" if nt_ret is not None else "回归?")
    return (
        f"🏷 资金主导方(当日读数 · 不改仓位):**{state.get('regime_label') or '不定段'}**(@{str(state.get('trade_date'))[5:]} · "
        f"有效换手分位 {_num(state.get('eff_turnover_pctile_60d'), '.2f')} · "
        f"两融 5 日 Δ {_num(state.get('margin_delta5_pct'), '+.2f')}% · "
        f"游资−机构/涨停池 {_num(state.get('lhb_hot_minus_inst_ratio'), '+.3f')} · "
        f"机构接盘 {_num((_f(state.get('block_inst_take_ratio')) or 0) * 100, '.0f')}%{inst_inst_note(state)} · "
        f"宽基 ETF {_yi(state.get('passive_broad_yuan'))}{as_of_lag_note(state, 'etf')} · "
        f"国家队 {_yi(state.get('nt_flow_yuan'))} {nt_txt}{as_of_lag_note(state, 'etf')} · "
        f"IM {_num(state.get('im_basis_annualized_pct'), '+.1f')}% / IC {_num(state.get('ic_basis_annualized_pct'), '+.1f')}%"
        f"{as_of_lag_note(state, 'basis')})"
    )


__all__ = [
    "IDENTITY_ZH",
    "SIG_MARK",
    "SUPPORT_KIND_ZH",
    "as_of_lag_note",
    "game_deep_line",
    "game_price_line",
    "game_window_cells",
    "market_regime_header_line",
    "sig_mark",
]
