"""小盘筛选的同一口径(台账 M075 · 2026-12-03 · 路 E E-15)· 纯函数 · 两个小盘工具共用.

## 治什么

小盘筛选三处口径打架:技能 `small-cap-tenbagger` 写的甜点区是 **50 ~ 200 亿总市值**;
china-market `get_small_cap_ranking` 默认 **≤30 亿**;query-intraday `query_small_cap_ranking` 按**成交额升序取最冷 200 只**
(不看市值)⇒ 同一天三处给三张名单(第一段审计实测覆盖 13 / 30 · 2 / 30 · 0 / 30)。
现在两个工具都走本模块:同一个市值区间(总市值 · 亿元 · 两端都含)· 同一个排序(总市值升序 · 同值按代码)。

## 口径

- 甜点区的数是技能自己写的经验假设(技能原文「待证 · 可按用户指定放宽」)—— 工具只是**同一个默认**,
  调用方照旧可以传别的区间(放宽 / 收窄都走同一个函数,不另写一套)。
- 总市值读不到的票不进名单(不当 0 · 不当甜点区内)。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

#: 甜点区下沿(总市值 · 亿元 · 含)· 出处:技能 `small-cap-tenbagger` 定范围一节「默认 50-200 亿总市值」
SWEET_SPOT_MIN_YI = 50.0
#: 甜点区上沿(总市值 · 亿元 · 含)
SWEET_SPOT_MAX_YI = 200.0


def in_sweet_spot(
    mcap_yi: Any, *, lo: float = SWEET_SPOT_MIN_YI, hi: float = SWEET_SPOT_MAX_YI
) -> bool:
    """总市值(亿元)在不在 [lo, hi] 里(读不到 / 非数 ⇒ False)."""
    try:
        v = float(mcap_yi)
    except (TypeError, ValueError):
        return False
    return v == v and lo <= v <= hi


def sweet_spot_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    mcap_key: str,
    lo: float = SWEET_SPOT_MIN_YI,
    hi: float = SWEET_SPOT_MAX_YI,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """行 → 甜点区内的行(总市值升序 · 同值按代码 · `mcap_key` 指向亿元口径那一列)· `limit` ≤ 0 / None ⇒ 全量."""
    out = [dict(r) for r in rows if in_sweet_spot(r.get(mcap_key), lo=lo, hi=hi)]
    out.sort(key=lambda r: (float(r[mcap_key]), str(r.get("code") or "")))
    return out[:limit] if limit and limit > 0 else out


__all__ = ["SWEET_SPOT_MAX_YI", "SWEET_SPOT_MIN_YI", "in_sweet_spot", "sweet_spot_rows"]
