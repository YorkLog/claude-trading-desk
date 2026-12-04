"""卖方券商层级读口(DEC-263 E2 · 2026-10-03)· 表在 `config/sellside_tiers.yaml`(单一真相).

票级「卖方覆盖阶段」的三维之一「首发券商层级」:tier1 = 头部券商 · tier2 = 其余。
匹配宽松:去掉「股份有限公司 / 有限公司 / 证券 / 公司」后缀后取前缀相等或包含(`research_reports.org` 写法不统一:
「中信证券」/「中信证券股份有限公司」/「中金公司」/「中国国际金融」都要认得出)。
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "sellside_tiers.yaml"
TIERS: tuple[str, ...] = ("tier1", "tier2")
_SUFFIX_RE = re.compile(r"(股份有限公司|有限责任公司|有限公司|证券|公司)$")


def _norm(name: str) -> str:
    s = str(name or "").strip()
    prev = None
    while s and s != prev:
        prev = s
        s = _SUFFIX_RE.sub("", s)
    return s


@lru_cache(maxsize=1)
def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict) or not isinstance(data.get("tier1"), list):
        raise ValueError(f"sellside_tiers.yaml 结构非法 · 需 tier1 列表 · {CONFIG_PATH}")
    return data


@lru_cache(maxsize=1)
def tier1_prefixes() -> tuple[str, ...]:
    return tuple(sorted({_norm(x) for x in load_config()["tier1"] if _norm(x)}))


def tier_of(org: str | None) -> str | None:
    """券商名 → `tier1` / `tier2`;空名 ⇒ None(不是 tier2 · 「没名字」不等于「小券商」)."""
    n = _norm(org or "")
    if not n:
        return None
    for p in tier1_prefixes():
        if n == p or n.startswith(p) or (p.startswith(n) and len(n) >= 2):
            return "tier1"
    return "tier2"


__all__ = ["CONFIG_PATH", "TIERS", "load_config", "tier1_prefixes", "tier_of"]
