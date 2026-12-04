"""资金主体画像(DEC-263 E3 · 2026-10-03)· 常量 / 画像行渲染 · 单一出处.

方向级 `active_directions.capital_sponsor`(20:03 `research_layer_fill` 机器写)=
{sw_l1, fund_overweight_x, fund_alloc_end_date, fund_alloc_scope, fund_float_share_pct_median, members_accumulate_sig,
 supply_calendar_max_pct, supply_calendar_max_code, nt_relevance, crowded, rebalance_room, as_of}。
读方共用这里:C8 减档(行业公募超配 ≥ CROWD_X)· 方向页画像行(原第三处「写口闸:方向级 `cycle_phase_basis` 必含其一」随 DEC-313 方向段位停收而停)。
"""

from __future__ import annotations

from typing import Any

FUND_OVERWEIGHT_CROWD_X = 1.5
#: 行业公募超配倍数 ≤ 此 ⇒ 方向图 `rebalance_room=True`(公募若向基准靠拢就是增量 · 银行 0.25 / 石化 0.28 / 公用 0.34 在线下)
FUND_UNDERWEIGHT_ROOM_X = 0.4


def _num(v: Any, fmt: str, dash: str = "—") -> str:
    try:
        return format(float(v), fmt) if v is not None else dash
    except (TypeError, ValueError):
        return dash


def capital_sponsor_line(cs: dict[str, Any] | None) -> str:
    """方向页画像行一句(机械读数 · 不打分)· 无格 ⇒ 「画像 —(20:03 未写)」."""
    if not isinstance(cs, dict) or not cs:
        return "画像 —(20:03 research_layer_fill 未写)"
    ow = cs.get("fund_overweight_x")
    tag = ""
    if cs.get("crowded"):
        tag = " 🔴拥挤"
    elif cs.get("rebalance_room"):
        tag = " 🟢补配空间"
    sig = cs.get("members_accumulate_sig") or {}
    sig_txt = (
        f"建仓✔{sig.get('true', 0)}/✘{sig.get('false', 0)}/?{sig.get('unknown', 0)}"
        if isinstance(sig, dict)
        else "建仓 —"
    )
    sup = cs.get("supply_calendar_max_pct")
    sup_txt = (
        f"30 日解禁最大 {_num(sup, '.1f')}%({cs.get('supply_calendar_max_code') or '—'})"
        if sup is not None
        else "30 日解禁 —"
    )
    nt = cs.get("nt_relevance")
    return (
        f"画像:{cs.get('sw_l1') or '—'} 公募超配 {_num(ow, '.2f')}×{tag}"
        f"({cs.get('fund_alloc_scope') or '—'} @{str(cs.get('fund_alloc_end_date') or '—')}) · "
        f"票级公募占流通中位 {_num(cs.get('fund_float_share_pct_median'), '.1f')}% · {sig_txt} · {sup_txt} · "
        f"宽基篮子成员 {_num((nt or 0) * 100 if nt is not None else None, '.0f')}%"
    )


__all__ = [
    "FUND_OVERWEIGHT_CROWD_X",
    "FUND_UNDERWEIGHT_ROOM_X",
    "capital_sponsor_line",
]
