"""结构价 · 夜价与盘中现价(DEC-289 P9 · 2026-10-16 · W21)· 纯函数.

⚠️ DEC-289 钦定(2026-10-16)· 四价按(略)分工 · 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-289-*.md

## 为什么

价格结构盘中会变(当日新封板 = 新点火位 · 新高 ⇒ 确认价已过 · 分时回踩形成新支撑),而锚冻结在昨收 —— 执行官看得见,只能在夜里的区间内买;
梯队 / 新主线的票夜里连价都没有(`research_layer_fill` 只算方向图 key_stocks)。⇒ 机器用**同一套公式**(`research_layer.sweet_fallback /
confirm_fallback` · 甜点 = 现价之下最近一档支撑 · 确认 = 本轮高点 × 1.005)夜里算一遍、盘中按当日读数叠一遍,夜价 ‖ 现价并排印。

- **结构价(甜点 / 确认 / 支撑)**:结构变了价就该变 ⇒ 机器重算,执行官选用
- **止损锚候选**:每档标「几个 ATR」与是否窄于 A 类下限 `STOP_FLOOR_ATR_K`(只印 · 止损由庭 / 执行官定 · 下限照核)
- 🔴 **机器首选锚 `stop_anchor_pref`(用户 2026-10-30 · 规则 `desk.stop_anchor_strong_cost`)**:按 `STOP_ANCHOR_ORDER` 取现价之下第一档 ——
  真强手带下沿在就用它;博弈表 `strong_cost_lo` 只来自真强手来源,没有真来源这一档根本不进 `supports`,机器回退 `chip_low` → `ma20` → `prior_low` 并写明回退原因
- 研究目标(目标 / 离场)不在这里(估值判断归研判场)

`supports` / `stop_anchors` 每项 `{kind, price}` · kind 与 `battle_plan.ANCHOR_KINDS` 同词(剧本 `entry_anchor_kind` / `stop_anchor_kind` 引的就是它)。
"""

from __future__ import annotations

from typing import Any

from src.analytics.research_layer import confirm_fallback, sweet_fallback


def _f(v: Any) -> float | None:
    try:
        x = float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
    return x if x is not None and x > 0 else None


def _r2(v: float | None) -> float | None:
    return None if v is None else round(v, 3)


#: 止损锚的机器回退序(用户 2026-10-30 拍板)· 词与 `battle_plan.ANCHOR_KINDS` 同
STOP_ANCHOR_ORDER: tuple[str, ...] = ("strong_cost", "chip_low", "ma20", "prior_low")


# rule:desk.stop_anchor_strong_cost
def preferred_stop_anchor(
    ref: float | None, supports: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """按序选首选止损锚(纯函数)→ {kind, price, fallback, why} · 现价之下一档都没有 ⇒ None.

    `fallback=True` = 首选不是真强手带(没有真来源 / 不在现价之下)⇒ `why` 说清退到了哪一档,庭 / 执行官照抄进剧本 `why`。
    """
    if ref is None:
        return None
    below = {
        str(s.get("kind")): _f(s.get("price"))
        for s in supports
        if (_f(s.get("price")) or 0) > 0 and (_f(s.get("price")) or 0) < ref
    }
    for kind in STOP_ANCHOR_ORDER:
        px = below.get(kind)
        if px is None:
            continue
        if kind == "strong_cost":
            return {"kind": kind, "price": _r2(px), "fallback": False, "why": "真强手成本带下沿"}
        has_real = any(str(s.get("kind")) == "strong_cost" for s in supports)
        return {
            "kind": kind,
            "price": _r2(px),
            "fallback": True,
            "why": (
                "真强手带下沿不在现价之下"
                if has_real
                else "无真强手来源(机构席 / 大宗 / 定增 / 增持 / 回购)"
            )
            + f" ⇒ 机器回退 {kind}",
        }
    return None


# rule:stop.floor_atr
def _stop_rows(
    ref: float | None, supports: list[dict[str, Any]], atr20_pct: float | None
) -> list[dict[str, Any]]:
    """止损锚候选:现价之下的各档 · 带「距现价几个 ATR」与是否窄于 A 类下限(只印 · 不改)."""
    from src.analytics.volatility import STOP_FLOOR_ATR_K

    out: list[dict[str, Any]] = []
    if ref is None:
        return out
    for s in supports:
        px = _f(s.get("price"))
        if px is None or px >= ref:
            continue
        dist_pct = (ref - px) / ref * 100.0
        atr_mult = round(dist_pct / atr20_pct, 2) if atr20_pct else None
        out.append(
            {
                "kind": s["kind"],
                "price": _r2(px),
                "dist_pct": round(dist_pct, 2),
                "atr_mult": atr_mult,
                "below_floor": (atr_mult is not None and atr_mult < STOP_FLOOR_ATR_K),
            }
        )
    if atr20_pct:
        floor_px = ref * (1 - STOP_FLOOR_ATR_K * atr20_pct / 100.0)
        out.append(
            {
                "kind": "atr_floor",
                "price": _r2(floor_px),
                "dist_pct": round(STOP_FLOOR_ATR_K * atr20_pct, 2),
                "atr_mult": STOP_FLOOR_ATR_K,
                "below_floor": False,
            }
        )
    out.sort(key=lambda r: -(r["price"] or 0))
    return out


def night_structure(
    *,
    close: float | None,
    ignition_px: float | None,
    ignition_date: Any,
    chip_lo70: float | None,
    chip_lo90: float | None,
    ma20: float | None,
    prior_low: float | None,
    prior_high: float | None,
    round_high: float | None,
    strong_cost_lo: float | None,
    atr20_pct: float | None,
) -> dict[str, Any]:
    """夜价(收盘口径)· 甜点 / 确认与 `research_layer_fill` 同一公式;另给支撑清单与止损锚候选."""
    close = _f(close)
    sweet, sweet_why = sweet_fallback(
        close,
        ignition_px=_f(ignition_px),
        chip_lo70=_f(chip_lo70),
        ma20=_f(ma20),
        chip_lo90=_f(chip_lo90),
        prior_low=_f(prior_low),
    )
    confirm, confirm_why = confirm_fallback(round_high=_f(round_high), prior_high=_f(prior_high))
    supports = [
        {"kind": k, "price": _r2(_f(v))}
        for k, v in (
            ("ignition", ignition_px),
            ("chip_low", chip_lo70),
            ("ma20", ma20),
            ("strong_cost", strong_cost_lo),
            ("prior_low", prior_low),
        )
        if _f(v) is not None
    ]
    return {
        "sweet_price": sweet,
        "sweet_anchor_kind": _anchor_kind(sweet_why),
        "sweet_why": sweet_why,
        "confirm_price": confirm,
        "confirm_anchor_kind": "prior_high" if confirm is not None else None,
        "confirm_why": confirm_why,
        "ignition_price": _r2(_f(ignition_px)),
        "ignition_date": ignition_date,
        "round_high": _r2(_f(round_high)),
        "prior_high": _r2(_f(prior_high)),
        "supports": supports,
        "stop_anchors": _stop_rows(close, supports, atr20_pct),
        "stop_anchor_pref": preferred_stop_anchor(close, supports),
        "atr20_pct": None if atr20_pct is None else round(float(atr20_pct), 3),
        "inputs_presence": {
            k: v is not None
            for k, v in (
                ("close", close),
                ("ignition", ignition_px),
                ("chip_lo70", chip_lo70),
                ("ma20", ma20),
                ("strong_cost_lo", strong_cost_lo),
                ("atr20", atr20_pct),
            )
        },
    }


def _anchor_kind(why: str) -> str | None:
    """`sweet_fallback` 的依据句 ⇒ 锚类词(与 battle_plan.ANCHOR_KINDS 同词)."""
    w = str(why or "")
    for needle, kind in (
        ("mechanical:ignition", "ignition"),
        ("mechanical:chip_lo70", "chip_low"),
        ("mechanical:chip_lo90", "chip_low"),
        ("mechanical:ma20", "ma20"),
        ("mechanical:prior_low", "prior_low"),
    ):
        if w.startswith(needle):
            return kind
    return None


def live_overlay(night: dict[str, Any] | None, snap: dict[str, Any]) -> dict[str, Any]:
    """盘中现价:夜价的支撑清单 + 当日读数(分时均价 · 开盘 · 今日低 · 封板价)· 现价之下最近一档 = 现甜点;本轮高点并入今高.

    `snap` = `minute_watch` 一拍快照(price / open / high / low / vwap / sealed / limit_up)。夜价缺 ⇒ 只用当日读数(如实标)。
    """
    night = night or {}
    price = _f(snap.get("price"))
    sup: list[dict[str, Any]] = [dict(s) for s in night.get("supports") or [] if _f(s.get("price"))]
    for kind, v in (("vwap", snap.get("vwap")), ("open", snap.get("open"))):
        if _f(v) is not None:
            sup.append({"kind": kind, "price": _r2(_f(v))})
    if snap.get("sealed") and _f(snap.get("limit_up")) is not None:
        sup.append({"kind": "limit_price", "price": _r2(_f(snap.get("limit_up")))})
    below = [s for s in sup if price is not None and (_f(s["price"]) or 0) < price]
    best = max(below, key=lambda s: _f(s["price"]) or 0) if below else None
    rh = (
        max(x for x in (_f(night.get("round_high")), _f(snap.get("high"))) if x is not None)
        if (_f(night.get("round_high")) is not None or _f(snap.get("high")) is not None)
        else None
    )
    confirm, _why = confirm_fallback(round_high=rh, prior_high=_f(night.get("prior_high")))
    stop_src = list(sup)
    if _f(snap.get("low")) is not None:
        stop_src.append(
            {"kind": "prior_low", "price": _r2(_f(snap.get("low")))}
        )  # 今日低当作最近的「前低」
    atr = night.get("atr20_pct")
    return {
        "sweet_price": None if best is None else best["price"],
        "sweet_anchor_kind": None if best is None else _kind_word(best["kind"]),
        "confirm_price": confirm,
        "confirm_anchor_kind": "prior_high" if confirm is not None else None,
        "ignition_price": night.get("ignition_price"),
        "ignition_date": night.get("ignition_date"),
        "supports": sup,
        "stop_anchors": _stop_rows(price, stop_src, _f(atr)),
        "stop_anchor_pref": preferred_stop_anchor(price, stop_src),
        "atr20_pct": atr,
        "inputs_presence": {
            "night": bool(night),
            "price": price is not None,
            "vwap": _f(snap.get("vwap")) is not None,
        },
    }


def _kind_word(kind: str) -> str:
    """支撑名 ⇒ `battle_plan.ANCHOR_KINDS` 词(开盘价 / 均价归 vwap · 其余同名)."""
    return {"open": "vwap", "vwap": "vwap"}.get(kind, kind)
