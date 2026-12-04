"""指令账计数与卖出侧判定(作战台终稿网页数据层与手机卡同一口径 · 纯函数 · 0-LLM)+ 新系统词表的转出口.

本模块只做两件事:

1. **指令账一行怎么归类、怎么数**(各处同一个函数 · 2026-11-12 主会话定口径):

       is_sell_action("trim")                     # 判卖出侧的唯一一处(裁决动作 ∪ 指令写口动作 · 别各留一份)
       directive_bucket(row)                      # 互斥归类:superseded / withdrawn / auto_sell / sent
       directive_counts(rows, trade_day=d)        # 指令账计数(机器代卖单列 · 不进成交也不进发):
       # {sent 发, filled 成交, resting 挂单中, expired_unfilled 当日未成交, unfilled, voided 成交冲正, no_status,
       #  withdrawn 撤回, auto_sell 机器代卖, superseded 被改挂取代, user_insist, auto_era}
       withdrew_remainder_of(facts_auto_sell)     # 机器代卖撤单让路后的余量 ⇒ {shares, limits} | None
       withdrew_remainder_text(rem)               # 「余 500 股没有挂单 · 原限价 172.5」

   读方:`dash_endgame_data`(作战台终稿网页数据层)· `desk_face_cards`(手机卡)。

2. **新系统词表与一句话拼法的转出口**:词表住 `src/core/newsys_words.py`(一个家 · 本地作战面板也从那里取),
   这里只 import 不复制(`directive_view` / `night_base_map` / `desk_face_cards` / `trigger_dashboard` 从这里取)。

纪律:不读库、不调 LLM、不出现 confidence(v7.1 第 4 条)。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import cache
from typing import Any

# 🔴 词表与文本版拼法只住 `src/core/newsys_words.py`(一个家)· 这里只转出口,不复制。
from src.core.newsys_words import (
    BOOK_OPEN_ZH,
    BOOK_ZH,
    CONVICTION_ZH,
    FACT_SOURCE_ZH,
    FRESH_ZH,
    LEVEL_ZH,
    MONEY_VERDICT_ZH,
    OBJ_KIND_ZH,
    PASS_PLACEHOLDER_ZH,
    POLARITY_ZH,
    STOP_ANCHOR_ZH,
    STOP_BASIS_ZH,
    UNRULED_LEG_RULE,
    effective_note,
    expect_lines,
    obj_kind,
    obj_label,
    panic_exit_text,
    playbook_rows,
    state_pair_text,
    stops_text,
)

# ════════════════════════════════════════ 指令账一行 → 状态键 ════════════════════════════════════════


# ════════════════════════════════════════ 卖出侧 · 指令账计数(各处同一口径)════════════════════════════════════════

#: 卖出腿到价执行官没裁 ⇒ 机器照腿代卖的指令 task_id(写方 `desk_fill.UNRULED_SELL_TASK_ID` 同值 · 这里不 import 写方模块)
UNRULED_SELL_TASK = "desk_unruled_auto_sell"


@cache
def sell_side_actions() -> frozenset[str]:
    """判「卖出侧」的唯一一处(终稿网页数据层与手机卡都调它 · 不各留一份):
    裁决动作的卖出侧 `action_semantics.SELL_SIDE_ACTION_SET`(sell / reduce_30 / reduce_50 / clear / residual / short_sell)
    ∪ 执行官指令写口的卖出动作 `desk_act.DESK_SELL_ACTIONS`(公开名 · 多 trim / stop_loss)。"""
    from src.db.action_semantics import SELL_SIDE_ACTION_SET
    from src.db.desk_act import DESK_SELL_ACTIONS

    return frozenset(SELL_SIDE_ACTION_SET | DESK_SELL_ACTIONS)


def is_sell_action(action: Any) -> bool:
    return str(action or "") in sell_side_actions()


def directive_bucket(r: Any) -> str:
    """指令账一行归哪一类(互斥):superseded 被改挂取代 · withdrawn 撤回 · auto_sell 机器代卖 · sent 执行官发出且仍算数."""
    if r.get("superseded"):
        return "superseded"
    if r.get("withdrawn") or r.get("fill_status") == "withdrawn":
        return "withdrawn"
    if r.get("auto_sell") is True or str(r.get("task_id") or "") == UNRULED_SELL_TASK:
        return "auto_sell"
    return "sent"


def directive_counts(rows: Iterable[Any], *, trade_day: Any = None) -> dict[str, Any]:
    """指令账计数 · 作战台终稿网页数据层与手机卡同一个函数(2026-11-12 主会话定口径).

    - **机器代卖单列一格**,不计入「成交」也不计入「发 / 指令」;被改挂取代、撤回各自一格,也不计入「发」;
    - 「发」= 其余各行;按成交状态分 成交 / 挂单中 / 当日未成交 / 成交冲正 / 无成交状态;用户坚持按依据类数(与成交状态交叉);
    - ``auto_era`` = 这一交易日是否直接成交期(`exec_era.auto_fill_on` · 按日期认,不按有没有带成交状态的行认)· 没给日子 ⇒ None。

    行的键:``superseded`` / ``withdrawn`` / ``auto_sell``(或 ``task_id``)/ ``fill_status`` / ``user_insist``(或 ``basis_kind``)。
    """
    keys = (
        "sent",
        "filled",
        "resting",
        "expired_unfilled",
        "voided",
        "no_status",
        "withdrawn",
        "auto_sell",
        "auto_sell_filled",
        "superseded",
        "user_insist",
    )
    n: dict[str, Any] = dict.fromkeys(keys, 0)
    for r in rows:
        b = directive_bucket(r)
        if b != "sent":
            n[b] += 1
            if b == "auto_sell" and r.get("fill_status") == "filled":
                n["auto_sell_filled"] += 1
            continue
        n["sent"] += 1
        fs = str(r.get("fill_status") or "")
        if fs in ("filled", "resting", "expired_unfilled", "voided"):
            n[fs] += 1
        else:
            n["no_status"] += 1
        if r.get("user_insist") is True or str(r.get("basis_kind") or "") == "user_insist":
            n["user_insist"] += 1
    n["unfilled"] = n["resting"] + n["expired_unfilled"]
    era: bool | None = None
    if trade_day is not None:
        from src.core.exec_era import auto_fill_on

        era = auto_fill_on(trade_day)
    n["auto_era"] = era
    return n


def withdrew_remainder_of(auto_sell: Any) -> dict[str, Any] | None:
    """到价行 `facts.auto_sell` 里「代卖先撤到不了价的在途卖单 · 撤掉的比代卖的多 ⇒ 余量现在没有挂单」→
    ``{shares, limits}``(D11 · 台账 #1174 · 写方 `desk_fill` 的 `withdrew_remainder` 键:``shares`` 余多少股 ·
    ``limits`` 被撤那几张的原限价 · 缺时从 ``orders[].limit`` 取)· 没有这个键(旧行 / 没撤单 / 撤的都用掉了)⇒ None."""
    if not isinstance(auto_sell, Mapping):
        return None
    wr = auto_sell.get("withdrew_remainder")
    if not isinstance(wr, Mapping):
        return None
    try:
        shares = int(round(float(wr.get("shares"))))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if shares <= 0:
        return None
    raw = wr.get("limits")
    if not isinstance(raw, list):
        raw = [o.get("limit") for o in wr.get("orders") or [] if isinstance(o, Mapping)]
    limits: list[float] = []
    for x in raw:
        try:
            limits.append(float(x))
        except (TypeError, ValueError):
            continue
    return {"shares": shares, "limits": limits}


def withdrew_remainder_text(rem: Mapping[str, Any]) -> str:
    """「余 500 股没有挂单 · 原限价 172.5」(纯函数 · 收盘一页那一句)."""
    lim = " / ".join(f"{x:g}" for x in rem.get("limits") or []) or "—"
    return f"余 {int(rem['shares']):,} 股没有挂单 · 原限价 {lim}"


__all__ = [
    "BOOK_OPEN_ZH",
    "BOOK_ZH",
    "CONVICTION_ZH",
    "FACT_SOURCE_ZH",
    "FRESH_ZH",
    "LEVEL_ZH",
    "MONEY_VERDICT_ZH",
    "OBJ_KIND_ZH",
    "PASS_PLACEHOLDER_ZH",
    "POLARITY_ZH",
    "STOP_ANCHOR_ZH",
    "STOP_BASIS_ZH",
    "UNRULED_LEG_RULE",
    "directive_bucket",
    "directive_counts",
    "effective_note",
    "expect_lines",
    "is_sell_action",
    "obj_kind",
    "obj_label",
    "panic_exit_text",
    "playbook_rows",
    "sell_side_actions",
    "state_pair_text",
    "stops_text",
    "withdrew_remainder_of",
    "withdrew_remainder_text",
]
