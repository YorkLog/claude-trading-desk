"""一句「读数」最起码长什么样(纯函数 · 0-LLM · W1-E E.11 · 2026-10-14).

执行官写口(`desk_act` · A.11-9 M-7)早有一条:四样读数每样至少一个数字或时点 ——「--」「强」「好」这种占位不是读数。
盘中改档(`env_gear.intraday_change_violation`)此前只数 `reasons` 条数,两条「强」「好」就能把档位抬一档(REVIEW-W1-C §5 不一致 2)。
同一把尺抽到这里,两边共用:**带数字(含 HH:MM 时点)才算一句读数**。

⚠️ 这是形态核不是内容核:「涨停 95 家」「09:41 回踩不破」过,「市场很强」不过;数字对不对归庭 / 段 C 复盘,不归这里。
"""

from __future__ import annotations

import re
from collections.abc import Iterable

#: 至少一个数字(时点 HH:MM 自带数字 · 中文数字不算 —— 与执行官四样读数同一口径)
HAS_DIGIT_RE = re.compile(r"\d")


def has_digit_or_time(text: object) -> bool:
    """一句里有没有数字或时点(`None` / 空 ⇒ False)."""
    return bool(HAS_DIGIT_RE.search(str(text or "")))


def reasons_without_digit(reasons: Iterable[object]) -> list[str]:
    """`reasons` 里**不带数字或时点**的那几条(原样返回 · 去首尾空白 · 空条跳过 · 调用方拿去写拒收文案)."""
    out: list[str] = []
    for r in reasons:
        s = str(r or "").strip()
        if s and not has_digit_or_time(s):
            out.append(s)
    return out


__all__ = ["HAS_DIGIT_RE", "has_digit_or_time", "reasons_without_digit"]
