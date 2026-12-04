"""本地作战面板 · 新系统的词表与一句话拼法(派工单 F2-2 · 2026-11-27 · 纯函数 · 不读库 · 不 import 飞书栈).

面板进程只读、不推卡 —— 守卫用例 `tests/unit/test_desk_panel.py::test_panel_sources_have_no_writes_and_no_feishu` 不许面板文件
`import src.feishu` ⇒ 词表与一句话拼法(三本账 · 谁在推 · 两种止损 · 复核点 · 次日预期表三支 · 打法表 · 机器初判 ‖ 模型裁定)
住 `src/core/newsys_words.py`(一个家 · 看板共用件 `dash_cards` 同取 · 这里只 import 不复制)。

面板自己用的几件:`sell_leg_buckets`(持仓活腿按类别分:结构止损 / 灾难止损 / 复核点 / 其余 · 类别只经
`arrival_router.arrival_category`,到价行与唤醒卡同一个判法)· `unruled_text`(到价没裁机器怎么办 · 按类别一句)·
`path_lines` / `pool_lines`(打法表路径预案与候选池逐句)· `panic_half_of`(账户卡恐慌半仓一格)· `not_effective`。
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any

from src.core.newsys_words import (  # 词表与一句话拼法住 core(一个家 · 看板共用件同取)
    BOOK_OPEN_ZH,
    BOOK_ZH,
    CONVICTION_ZH,
    DASH,
    DISPOSAL_ZH,
    EXPECT_BRANCH_ZH,
    EXPECT_BRANCHES,
    FRESH_ZH,
    LEG_KIND_ZH,
    LEVEL_ZH,
    LOSS_GATE_SCOPE,
    MONEY_VERDICT_ZH,
    NO_PANIC_HALF_TEXT,
    NOT_BUILT,
    OBJ_KIND_ZH,
    OBJ_STATE_ZH,
    PANIC_POSITION_NOTE,
    PASS_PLACEHOLDER_ZH,
    PB_KIND_ZH,
    POLARITY_ZH,
    POOL_ROLE_ZH,
    SOURCE_ZH,
    STOP_ANCHOR_ZH,
    STOP_BASIS_ZH,
    TREND_BUDGET_LABEL,
    UNRULED_LEG_RULE,
    books_text,
    cond_short,
    effective_note,
    expect_lines,
    main_path_text,
    obj_kind,
    obj_label,
    panic_exit_text,
    prior_ruling_text,
    state_pair_parts,
    state_pair_text,
    stops_text,
    zh_of,
)

# ── 词表(与 `src/feishu/dash_cards.py` 新系统段逐字一致 · 用例钉)──
# 与 `src/feishu/night_base_map.py` 同两句(用例钉)

# ── 到价没裁机器怎么办(按类别 · 包 C `desk_fill.unruled_leg_shares`)──
UNRULED_BY_CATEGORY: dict[str, str] = {
    "structure_stop": "没裁 ⇒ 机器照腿办:结构止损按腿上写的比例代卖(没写 ⇒ 全清)",
    "disaster_stop": "没裁 ⇒ 机器照腿办:灾难止损全清",
    "review_point": "没裁 ⇒ 机器照腿办:复核点兜底卖持仓的三分之一(一手取整 · 不足一手不卖)",
}


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def path_lines(body: Mapping[str, Any] | None) -> list[str]:
    """路径预案逐支一句(主情形在前 · 各自「看到什么算确认」)."""
    out = []
    for i, p in enumerate((body or {}).get("paths") or []):
        if not isinstance(p, Mapping):
            continue
        act = p.get("action") or p.get("buy_when") or p.get("holdings_do") or DASH
        tag = "主情形" if i == 0 else f"备选 {i}"
        out.append(
            f"{tag}「{p.get('name') or DASH}」看到 {cond_short(p.get('confirm_if'))} 算确认 ⇒ {act}"
        )
    return out


def pool_lines(body: Mapping[str, Any] | None) -> list[str]:
    """三本账候选池各一句(对象人话名 · 为什么)."""
    pools = (body or {}).get("pools")
    pools = pools if isinstance(pools, Mapping) else {}
    out = []
    for b in ("trend", "contra", "event"):
        xs = [x for x in (pools.get(b) or []) if isinstance(x, Mapping)]
        body_txt = ";".join(f"{obj_label(x.get('key'))}:{x.get('why') or DASH}" for x in xs) or "空"
        out.append(f"{BOOK_ZH[b]}账 {len(xs)} 个:{body_txt}")
    return out


def panic_half_of(cells: Mapping[str, Any]) -> tuple[list[dict[str, Any]] | None, str | None]:
    """账户卡 `account.panic_half` 一格 ⇒ (列表, None) · 读失败 / 卡上没有这一格 ⇒ (None, 原因)
    (`night_base_map.panic_half_of` 同一读法 · 空列表 = 没有恐慌半仓 · 不是缺)."""
    from src.desk_panel.lines import cell_text

    c = cells.get("account.panic_half") if isinstance(cells, Mapping) else None
    if not isinstance(c, Mapping):
        return None, "账户卡没有恐慌半仓这一格"
    v = c.get("v")
    if isinstance(v, list):
        return [dict(x) for x in v if isinstance(x, Mapping)], None
    return None, cell_text(c)


# ── 持仓活腿按类别分(面板自己的 · 类别只经 `arrival_router.arrival_category`)──


def _jsonish(v: Any) -> Any:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def leg_category(leg: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """一条卖出侧活腿 ⇒ (类别 ∈ structure_stop / disaster_stop / review_point / None, 结构止损口径)(到价行与唤醒卡同一个判法)."""
    from src.core.arrival_router import arrival_category

    row = dict(leg)
    row["mechanical_checks"] = _jsonish(row.get("mechanical_checks"))
    try:
        facts, _lines = arrival_category(row)
    except Exception:  # noqa: BLE001 · 腿上 mechanical_checks 畸形 ⇒ 当认不出
        return None, None
    cat = str(facts.get("category") or "") or None
    return cat, (str(facts.get("stop_basis")) if facts.get("stop_basis") else None)


def sell_leg_buckets(legs: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """一只持仓的卖出侧活腿 ⇒ {structure: {px, basis, effective_from} | None, disaster: {px, effective_from, binding, below_structure_pct} | None,
    review: 价 | None, review_effective_from, others: [别的腿]}(结构止损取最紧 = 最高 · 复核点取最近 = 最低 · 纯函数)."""
    out: dict[str, Any] = {
        "structure": None,
        "disaster": None,
        "review": None,
        "review_effective_from": None,
        "others": [],
    }
    for lg in legs:
        try:
            v = float(lg["value"]) if lg.get("value") is not None else None
        except (TypeError, ValueError):
            v = None
        if v is None:
            continue
        cat, basis = leg_category(lg)
        mc = _jsonish(lg.get("mechanical_checks"))
        mc = mc if isinstance(mc, Mapping) else {}
        _es = mc.get("exit_structure")
        es: Mapping[str, Any] = _es if isinstance(_es, Mapping) else {}
        if cat == "structure_stop":
            if out["structure"] is None or v >= float(out["structure"]["px"]):
                out["structure"] = {
                    "px": v,
                    "basis": basis or mc.get("stop_basis"),
                    "effective_from": lg.get("effective_from"),
                }
        elif cat == "disaster_stop":
            if out["disaster"] is None or v >= float(out["disaster"]["px"]):
                out["disaster"] = {
                    "px": v,
                    "effective_from": lg.get("effective_from"),
                    "binding": es.get("binding"),
                    "below_structure_pct": es.get("below_structure_pct"),
                }
        elif cat == "review_point":
            try:
                rv = float(es["realize_target"]) if es.get("realize_target") else v
            except (TypeError, ValueError):
                rv = v
            if out["review"] is None or rv < float(out["review"]):
                out["review"] = rv
                out["review_effective_from"] = lg.get("effective_from")
        else:
            out["others"].append(dict(lg))
    return out


def unruled_text(category: Any, side: Any = "sell") -> str:
    """到价腿没被执行官裁机器会怎样(按类别一句 · 买入腿 ⇒ 当日不成交 · 认不出类别的旧腿 ⇒ 通用一句)."""
    if str(side or "") == "buy":
        return "当日不成交(买入腿)"
    return UNRULED_BY_CATEGORY.get(str(category or ""), UNRULED_LEG_RULE)


def _d(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def not_effective(eff: Any, today: date) -> bool:
    """生效日晚于今天(次一交易日才生效 · 当天买入的仓)· 生效日空 = 已生效."""
    e = _d(eff)
    return e is not None and e > today


__all__ = [
    "BOOK_OPEN_ZH",
    "BOOK_ZH",
    "CONVICTION_ZH",
    "DISPOSAL_ZH",
    "EXPECT_BRANCHES",
    "EXPECT_BRANCH_ZH",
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
    "UNRULED_BY_CATEGORY",
    "UNRULED_LEG_RULE",
    "books_text",
    "cond_short",
    "effective_note",
    "expect_lines",
    "leg_category",
    "main_path_text",
    "not_effective",
    "obj_kind",
    "obj_label",
    "panic_exit_text",
    "prior_ruling_text",
    "panic_half_of",
    "path_lines",
    "pool_lines",
    "sell_leg_buckets",
    "state_pair_parts",
    "state_pair_text",
    "stops_text",
    "unruled_text",
    "zh_of",
]
