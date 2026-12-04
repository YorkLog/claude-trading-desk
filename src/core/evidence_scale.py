"""证据尺度字母(DEC-262 C2 · 2026-10-02)· 读口 · 单一真相 `config/evidence_scale.yaml`

d / w / m / q 四档:一条反证或段位依据**最快能被证伪的尺度**。闸门 20d 用它答两件事:
① `realize_window_td ≤ 10` 的下注单,反证里有没有一条 ≤ w(能在窗内被证伪)—— 全慢 ⇒ 下注照落、仓位按档减(不拒收);
② observe 的反证若全是 m / q ⇒ 慢尺度不能当「缩手」理由(拒收 · 改买〔慢尺度只印读数 · 不减档 · DEC-287 E-3〕,或补一条快尺度反证)。
研报 / 一致预期类读数在 `theme_ignition / chain_leadlag` 单的反证里**禁用**(指路 E2 温度计);硬事实闭集例外。
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = _ROOT / "config" / "evidence_scale.yaml"
LETTERS: tuple[str, ...] = ("d", "w", "m", "q")
SLOW_LETTERS: frozenset[str] = frozenset({"m", "q"})
_ORDER = {k: i for i, k in enumerate(LETTERS)}
#: 显式标签:〔d〕 / [d] / [尺度 d] / 【d】(全半角都认)
_TAG_RE = re.compile(r"[〔\[【]\s*(?:尺度\s*)?([dwmqDWMQ])\s*[〕\]】]")
_SPLIT_RE = re.compile(r"[\n;；]+|\s·\s|(?<=[。])")


@lru_cache(maxsize=1)
def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open(encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}
    assert set(cfg.get("letters") or []) == set(LETTERS), (
        "evidence_scale.yaml letters 与代码闭集不一致"
    )
    return cfg


def scale_of(text: str | None) -> str | None:
    """一条读数的尺度字母 · 显式标签优先 · 否则关键词(子串)∪ 价格语境正则(`keyword_patterns`)推(多命中取最快档)· 推不出 None(不是慢也不是快)."""
    if not text:
        return None
    m = _TAG_RE.search(text)
    if m:
        return m.group(1).lower()
    cfg = load_config()
    hits: list[str] = []
    low = text.lower()
    pats = cfg.get("keyword_patterns") or {}
    for letter in LETTERS:
        kws = cfg.get("keywords", {}).get(letter, []) or []
        if any(str(kw).lower() in low for kw in kws) or any(
            re.search(str(pt), text) for pt in (pats.get(letter) or [])
        ):
            hits.append(letter)
    if not hits:
        return None
    return min(hits, key=lambda k: _ORDER[k])


def split_lines(text: str | None) -> list[str]:
    """把一段反证散文切成条(换行 / 分号 / ` · ` / 句号)· 去空."""
    if not text:
        return []
    return [p.strip() for p in _SPLIT_RE.split(text) if p and p.strip()]


def is_research_evidence(text: str | None) -> bool:
    if not text:
        return False
    low = text.lower()
    return any(
        str(k).lower() in low for k in load_config().get("research_evidence_keywords", []) or []
    )


# rule:reading.fact_must_have_happened
def is_hard_fact(text: str | None) -> bool:
    """这条读数里有没有**确实发生了的**硬事实(闭集词 · R3 · 2026-11-12):提到闭集词还要过 `veto_class.fact_status` ——
    清楚的否定(「未停牌」「未见立案」)· 清楚的假设 / 担忧(「若被立案」「可能停牌核查」)· 没落点(既无日期也无数字 · 来源标签本身不算)都不算
    (闭集判法:只认闭集词,没有「拿不准」)。闸门 20d ② 研报类反证的硬事实例外 · 20g 慢尺度改判的硬事实例外 · 换人理由 `why_not_scale` 三处读它。
    (R3 v2 · 2026-11-12:原先先过一道「句里有没有闭集词」的 `mentions_hard_fact_term` —— 唯一调用方是这里,评审判死件,并进来删掉)"""
    terms = tuple(str(k) for k in load_config().get("hard_fact_keywords", []) or [])
    low = str(text or "").lower()
    if not low or not any(t.lower() in low for t in terms):
        return False
    from src.core.veto_class import factual_hard_fact_clauses

    return bool(factual_hard_fact_clauses(text, terms=terms))


def source_scale(table: str) -> str | None:
    return (load_config().get("source_scale") or {}).get(table)


def classify(lines: list[str]) -> dict[str, Any]:
    """一组反证的尺度画像 · 返 {letters, n_classified, n_slow, n_fast, all_slow, research, hard_fact}."""
    letters = [scale_of(x) for x in lines]
    known = [x for x in letters if x]
    n_slow = sum(1 for x in known if x in SLOW_LETTERS)
    return {
        "letters": letters,
        "n_classified": len(known),
        "n_slow": n_slow,
        "n_fast": len(known) - n_slow,
        "all_slow": bool(known) and n_slow == len(known),
        "research": any(is_research_evidence(x) for x in lines),
        "hard_fact": any(is_hard_fact(x) for x in lines),
    }


__all__ = [
    "CONFIG_PATH",
    "LETTERS",
    "SLOW_LETTERS",
    "classify",
    "is_hard_fact",
    "is_research_evidence",
    "load_config",
    "scale_of",
    "source_scale",
    "split_lines",
]
