"""博弈四问(DEC-262 C6 · 2026-10-02 用户拍板(略)· 🔴 口径变更日期 2026-10-14 · DEC-287 M-4 用户拍板
「票级与方向级都必答 · 撤「≥2 问非 unknown」配额 · unknown 的那一问必须在同一答案里带『缺哪条读数』」)

| 键 | 问 | 答什么(一句带读数) |
|---|---|---|
| `q1_who_made_this` | 谁造成现状 | 这一段是谁推上来 / 砸下来的(20 日边际买方 / 卖方 · 游资席 / 机构席 / 被动 / 融资盘) |
| `q2_who_sells_to_me` | 谁卖给我 | 在我的腿价上对手盘是谁(被迫卖 = 可买;主动派发 / 上方套牢盘 = 不买) |
| `q3_who_is_with_me` | 谁与我同向 | 同向的资金是谁(机构建仓签名 / 调研机构类型 `survey_type_mix.fund_share` 基金保险占比 · DEC-263 E2 ③ / 所在行业公募超配倍数 `capital_sponsor` / 国家队 / 被动申购 / 游资接力) |
| `q4_who_takes_over` | 谁来接 | 我卖的时候谁接(弱手接盘度 · 融资买入占比 · 人气 · 量化反转区) |

答案格式(写口硬核 · 单一出处本文件):每问一句 ≥ `GAME_Q_MIN_CHARS` 字带读数;答不出写 **`unknown · 缺 <哪条读数>`**
(或 `unknown · 无读数:<为什么>`)—— 裸 `unknown` 拒收(缺键也拒);没有「≥N 问非 unknown」配额(原 `GAME_Q_MIN_ANSWERED=2` 退役)。
票级 `record_decision(game_q=)`(闸门 20e · daily_council 候选 / 持仓行答了段就必答)与方向级 `record_active_direction(game_q=)`
(研判场 / ICR 答了段就必答)同一校验;预裁第三行按同序印机械读数。
"""

from __future__ import annotations

from typing import Any

GAME_Q_KEYS: tuple[str, ...] = (
    "q1_who_made_this",
    "q2_who_sells_to_me",
    "q3_who_is_with_me",
    "q4_who_takes_over",
)
GAME_Q_ZH: dict[str, str] = {
    "q1_who_made_this": "谁造成现状",
    "q2_who_sells_to_me": "谁卖给我",
    "q3_who_is_with_me": "谁与我同向",
    "q4_who_takes_over": "谁来接",
}
UNKNOWN = "unknown"
# 🪦 `GAME_Q_MIN_ANSWERED = 2`(闸门 20e「≥2 问非 unknown」配额)于 2026-10-14 随 DEC-287 M-4 退役:配额逼人凑两句(违哲学 7),
#    改成「每问必答 · unknown 要说缺哪条读数」—— 缺读数本身就是读数。注册表条目随 seed `RETIRED` 删。
#: 一问答案最少字数(`len()` 口径 · 一句带读数写不到 6 字说明没写读数;unknown 答案同样 ≥ 此 —— 「unknown · 缺 X」)
GAME_Q_MIN_CHARS = 6
#: unknown 答案必须带的「缺哪条读数」标记(任一出现即可)
UNKNOWN_GAP_MARKERS: tuple[str, ...] = ("缺", "无读数")


def is_unknown_answer(v: Any) -> bool:
    """一问的答案是不是 unknown 态(`unknown` / `unknown · 缺 …` / `UNKNOWN:…`)· 卡面与计数共用."""
    return str(v or "").strip().lower().startswith(UNKNOWN)


def validate_game_q(
    game_q: Any, cycle_phase: str | None = None
) -> tuple[dict[str, str], str | None]:
    """返 (规范化后的四问, 拒收理由 | None)· 纯函数 · 🔴 DEC-287 M-4(2026-10-14)口径.

    合法 = dict · 四键齐(缺键拒)· 每值为 str:≥GAME_Q_MIN_CHARS 字的一句读数,或 `unknown · 缺 <哪条读数>`
    (unknown 答案 ≥GAME_Q_MIN_CHARS 字且含 `UNKNOWN_GAP_MARKERS` 之一;裸 `unknown` 拒)。多余键拒(写错键名 = 答到别处去了)。
    没有配额:四问全是 unknown 带缺读数也过 —— 缺什么读数本身就是段位依据的一部分。`cycle_phase` 形参留给调用方签名兼容,不参与判据。
    """
    if not isinstance(game_q, dict):
        return {}, "game_q 必须是 dict(四问 · 键 " + " / ".join(GAME_Q_KEYS) + ")"
    extra = sorted(set(game_q) - set(GAME_Q_KEYS))
    if extra:
        return {}, f"game_q 有未知键 {extra} · 合法键 = {list(GAME_Q_KEYS)}"
    out: dict[str, str] = {}
    for k in GAME_Q_KEYS:
        v = game_q.get(k)
        txt = str(v).strip() if v is not None else ""
        if not txt:
            return (
                {},
                f"game_q 缺 `{k}`({GAME_Q_ZH[k]})—— 四问全部必答(票级 / 方向级同 · DEC-287 M-4),"
                "答不出写 'unknown · 缺 <哪条读数>'(缺键 / 空值拒收)",
            )
        if is_unknown_answer(txt):
            if len(txt) < GAME_Q_MIN_CHARS or not any(m in txt for m in UNKNOWN_GAP_MARKERS):
                return (
                    {},
                    f"game_q.{k}({GAME_Q_ZH[k]})写了 unknown 但没说缺哪条读数 —— 写成 "
                    "'unknown · 缺 20 日边际卖方身份' / 'unknown · 无读数:博弈表无行'(≥"
                    f"{GAME_Q_MIN_CHARS} 字 · 含「缺」或「无读数」· DEC-287 M-4);裸 unknown 拒收",
                )
            out[k] = txt
            continue
        if len(txt) < GAME_Q_MIN_CHARS:
            return (
                {},
                f"game_q.{k}『{txt}』太短(<{GAME_Q_MIN_CHARS} 字)—— 一句带读数,或 'unknown · 缺 <哪条读数>'",
            )
        out[k] = txt
    return out, None


def game_q_summary(game_q: dict[str, Any] | None) -> str:
    """卡面一句:谁造成现状 … / 谁来接 …(unknown 印 ?)."""
    if not game_q:
        return "四问 —"
    parts = [
        f"{GAME_Q_ZH[k][-2:]}:{('?' + str(game_q.get(k)).strip()[len(UNKNOWN) :].strip(' ·:：') if is_unknown_answer(game_q.get(k)) else str(game_q.get(k) or '?'))[:24]}"
        for k in GAME_Q_KEYS
    ]
    return " · ".join(parts)


__all__ = [
    "GAME_Q_KEYS",
    "GAME_Q_MIN_CHARS",
    "GAME_Q_ZH",
    "UNKNOWN",
    "UNKNOWN_GAP_MARKERS",
    "game_q_summary",
    "is_unknown_answer",
    "validate_game_q",
]
