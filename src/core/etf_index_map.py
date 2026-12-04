"""ETF → 跟踪指数映射读口(DEC-261 · 批 3 · F3 D-5 · 2026-10-02)

单一真相 = `config/etf_index_map.yaml`:`manual`(宽基旗舰逐只 · 国家队口径那七只在此)+ `rules`(按简称正则 · 顺序即优先级)。
给三类读方:票级被动盘(`game_state.passive_flow`)· 市场级 ETF Δ 宽基 / 行业分列 · 国家队七只(`national_team_codes`)。
没命中 ⇒ `(None, <按 fund_type 的类别或 'other'>, 'unmapped')` —— 读数如实标 unmapped,不猜。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_ROOT = Path(__file__).resolve().parents[2]
MAP_PATH = _ROOT / "config" / "etf_index_map.yaml"

#: `etf_fund_daily.fund_type` → 类别(规则没命中时的兜底 · 只给类别不给指数)
_TYPE_CATEGORY = {
    "股票型ETF": "other",
    "跨境型ETF": "cross_border",
    "债券型ETF": "bond",
    "货币型ETF": "money",
    "商品型ETF": "commodity",
}


@dataclass(frozen=True)
class EtfIndex:
    index_code: str | None
    index_name: str | None
    category: str
    basis: str  # manual / rule:<pattern> / unmapped
    national_team: bool = False


@lru_cache(maxsize=1)
def _load(path: str | None = None) -> dict[str, Any]:
    p = Path(path) if path else MAP_PATH
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    rules = []
    for r in raw.get("rules") or []:
        rules.append((re.compile(str(r["pattern"]), re.I), r))
    return {
        "manual": {str(k): v for k, v in (raw.get("manual") or {}).items()},
        "rules": rules,
        "as_of": raw.get("as_of"),
    }


def map_as_of(path: str | None = None) -> str | None:
    return str(_load(path).get("as_of") or "") or None


def index_code_of(
    fund_code: str,
    fund_name: str | None = None,
    fund_type: str | None = None,
    *,
    path: str | None = None,
) -> EtfIndex:
    """基金代码(+ 简称 + 类型)→ 指数归属 · 先 manual 再 rules 再按类型兜底."""
    m = _load(path)
    code = str(fund_code or "").strip()[:6]
    man = m["manual"].get(code)
    if man:
        return EtfIndex(
            str(man.get("index_code")),
            str(man.get("index_name") or ""),
            str(man.get("category") or "broad"),
            "manual",
            bool(man.get("national_team")),
        )
    name = str(fund_name or "")
    for rx, r in m["rules"]:
        if name and rx.search(name):
            return EtfIndex(
                str(r["index_code"]),
                str(r.get("index_name") or ""),
                str(r.get("category") or "other"),
                f"rule:{r['pattern']}",
            )
    return EtfIndex(None, None, _TYPE_CATEGORY.get(str(fund_type or ""), "other"), "unmapped")


def national_team_codes(path: str | None = None) -> tuple[str, ...]:
    """国家队口径的旗舰 ETF(manual 里 `national_team: true` 的)· 四只 300 + 50 + 500 + 1000."""
    return tuple(sorted(k for k, v in _load(path)["manual"].items() if v.get("national_team")))


def broad_index_codes(path: str | None = None) -> tuple[str, ...]:
    m = _load(path)
    out = {str(v.get("index_code")) for v in m["manual"].values() if v.get("category") == "broad"}
    out |= {str(r["index_code"]) for _rx, r in m["rules"] if r.get("category") == "broad"}
    return tuple(sorted(out))


__all__ = [
    "EtfIndex",
    "MAP_PATH",
    "broad_index_codes",
    "index_code_of",
    "map_as_of",
    "national_team_codes",
]
