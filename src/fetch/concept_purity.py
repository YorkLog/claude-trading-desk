"""方向映射概念的**成员纯度**(`pending_work #591` / `#645` 机械面 · 2026-09-17 · 0-LLM · 只印不删).

## 病

`parallel_sectors[].concept_code` 把一个同花顺概念的**全体成员**挂进方向成员面(点火榜「来源 concept:码」)。
而同花顺概念是题材标签,不是产业环节:2026-09-11 研判场实测 `885946.TI` 挂进消费电子方向的六只票主营是
MLCC / PCB / 电感,无一做 MEMS 声学;超硬材料席 `885908.TI` 污染率 81.8%;09-15 农化链靠「磷化工 885863.TI」
进榜的 4 只无一是磷肥 / 磷化工 ⇒ 该链点火榜真密度 0/19,方向级 `cycle_phase` 连续 7 晚建在污染的候选面上。
⇒ 「方向成员缺口」一半是缺格,一半是**错名**:机器从没量过一个映射概念的成员到底是不是这条链的票。

## 量什么

对每条方向的每个映射概念:**成员里落在「本方向研究面(key_stocks ∪ 链图)申万 L3 集合」内的比例**。
- 分母 = 该概念在本方向的成员里**有申万 L3 归属**的只数(`src.core.industry.resolve` · 唯一出口);
- 参照集 = 研究面成员的 L3 集合(研究层自己点过名的票属于哪些环节);
- < `PURITY_RED_LINE` ⇒ 标 🔴,并印该概念成员的**主成分 L3**(它其实是哪几个环节的票)。

⚠️ **只印读数,不删映射、不剔成员、不设闸**(DEC-227「证据不设闸」)—— 重定概念码是研判场 / 深研的判断
(`#645` 归 09-20 ICR);本模块只让「这个映射其实挂的是另一批票」在点火榜上看得见。
⚠️ 研究面没有任何申万 L3 ⇒ 纯度 None(没有参照,不猜)。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 纯度红线:过半成员不在研究面环节里 ⇒ 这个映射挂的主要是别的票
PURITY_RED_LINE = 0.5
#: 主成分印几个 L3
TOP_L3_N = 2

_SQL_CONCEPT_NAMES = "SELECT ts_code, name FROM ths_concept_index WHERE ts_code = ANY(%(codes)s)"


@dataclass(frozen=True)
class ConceptPurity:
    concept_code: str
    concept_name: str | None
    n_members: int
    n_tagged: int
    n_in_reference: int
    purity: float | None
    top_l3: list[tuple[str, float]] = field(default_factory=list)

    @property
    def red(self) -> bool:
        return self.purity is not None and self.purity < PURITY_RED_LINE


def _research_codes(members: dict[str, set[str]]) -> set[str]:
    return {c for c, s in members.items() if "key_stocks" in s or "chain" in s}


def concept_codes_of(members: dict[str, set[str]]) -> set[str]:
    """一条方向成员来源里出现过的映射概念码(`concept:<码>`)."""
    return {
        src.split(":", 1)[1]
        for srcs in members.values()
        for src in srcs
        if src.startswith("concept:") and ":" in src
    }


def purity_for_direction(
    members: dict[str, set[str]],
    l3_of: dict[str, str | None],
    concept_names: dict[str, str] | None = None,
) -> list[ConceptPurity]:
    """一条方向所有映射概念的纯度(纯函数 · 按纯度升序 · None 排最后).

    `members`:`DirectionMembers.members`(code → 来源集合);`l3_of`:code → 申万 L3 名(无归属 None)。
    """
    concept_names = concept_names or {}
    ref = {l3 for c in _research_codes(members) if (l3 := l3_of.get(c))}
    out: list[ConceptPurity] = []
    for cc in sorted(concept_codes_of(members)):
        mem = [c for c, s in members.items() if f"concept:{cc}" in s]
        tagged = [c for c in mem if l3_of.get(c)]
        in_ref = [c for c in tagged if l3_of.get(c) in ref]
        cnt = Counter(str(l3_of[c]) for c in tagged)
        top = [(l3, n / len(tagged)) for l3, n in cnt.most_common(TOP_L3_N)] if tagged else []
        purity = (len(in_ref) / len(tagged)) if (tagged and ref) else None
        out.append(
            ConceptPurity(
                concept_code=cc,
                concept_name=concept_names.get(cc),
                n_members=len(mem),
                n_tagged=len(tagged),
                n_in_reference=len(in_ref),
                purity=purity,
                top_l3=top,
            )
        )
    out.sort(
        key=lambda p: (p.purity is None, p.purity if p.purity is not None else 0.0, p.concept_code)
    )
    return out


def load_concept_purity(
    conn: Any,
    directions: Iterable[Any],
    *,
    resolve: Callable[[list[str]], dict[str, Any]] | None = None,
) -> dict[str, list[ConceptPurity]]:
    """`DirectionMembers` 列表 → `{direction_key: [ConceptPurity]}`(一次批量取 L3 与概念名)."""
    dirs = list(directions)
    all_codes = sorted({c for dm in dirs for c in dm.members})
    all_concepts = sorted({cc for dm in dirs for cc in concept_codes_of(dm.members)})
    if not all_codes or not all_concepts:
        return {}
    if resolve is None:
        from src.core.industry import resolve as _resolve

        resolve = _resolve
    tags = resolve(all_codes)
    l3_of = {c: getattr(t, "l3", None) for c, t in tags.items()}
    names: dict[str, str] = {}
    try:
        real = getattr(conn, "connection", conn)
        for r in real.execute(_SQL_CONCEPT_NAMES, {"codes": all_concepts}).fetchall():
            d = dict(r) if not isinstance(r, dict) else r
            names[str(d["ts_code"])] = str(d.get("name") or "")
    except Exception as e:  # noqa: BLE001 · 概念名读不到只少一列名字
        logger.warning(f"concept_purity · 概念名读取失败 · {type(e).__name__}: {e!s:.120}")
    return {dm.key: purity_for_direction(dm.members, l3_of, names) for dm in dirs}


def purity_line(rows: list[ConceptPurity], *, limit: int = 6) -> str | None:
    """点火榜每方向一行(无映射概念 ⇒ None 不印)."""
    if not rows:
        return None
    parts: list[str] = []
    for p in rows[:limit]:
        nm = f" {p.concept_name}" if p.concept_name else ""
        if p.purity is None:
            parts.append(f"{p.concept_code}{nm} —(研究面无申万参照)")
            continue
        pct = f"{p.purity:.0%}"
        if p.red:
            top = " / ".join(f"{l3} {s:.0%}" for l3, s in p.top_l3)
            parts.append(
                f"{p.concept_code}{nm} **{pct}** 🔴({p.n_in_reference}/{p.n_tagged} · 主成分:{top or '—'})"
            )
        else:
            parts.append(f"{p.concept_code}{nm} {pct}({p.n_in_reference}/{p.n_tagged})")
    more = f" …共 {len(rows)} 个" if len(rows) > limit else ""
    return (
        "- 🧪 **映射概念纯度**(成员落在本方向研究面申万 L3 里的比例 · <"
        f"{PURITY_RED_LINE:.0%} 标 🔴 · 只印不删 · #591):" + " · ".join(parts) + more
    )


__all__ = [
    "PURITY_RED_LINE",
    "ConceptPurity",
    "concept_codes_of",
    "load_concept_purity",
    "purity_for_direction",
    "purity_line",
]
