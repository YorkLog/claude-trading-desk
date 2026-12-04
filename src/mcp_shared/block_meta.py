"""读口返回体的块级元信息(重大修复 W1b · 2026-11-23 · W0-SPEC §1.1 · 设计稿 §14.6 F10)· 纯函数零 IO.

## 治的病

白天高频的三个读口(`query_battle_plan` · `query_quick_review` · `query_event_calendar`)返回的每一块
都没写「这是哪一天的数 · 几点的 · 从哪来 · 旧没旧」(`inventory/B2` §3:显式陈旧标只有 `gear.machine_for_today`
与催化文件状态两处)。夜里那一行没写、读口宽松地退到更早一行时,执行官读到的是旧数而不知道;
一块整个缺了,读方看到的是 `null` / 空列表,分不清「没有」与「没取到」。

## 它给什么

`block_meta(...)` → `{data_date, as_of, source, stale, missing}`(+ 可选 `note` · 判不出陈旧时 `stale=None` + `stale_missing`)—— 与读数格(`src/mcp_shared/cells.py`)
同一套字段名与同一个陈旧判法(`cells.is_stale`),只是挂在「块」上而不是「格」上。读口把它们收进返回体顶层的
`block_meta: {块名: 元信息}`(只加键 · 不动已有键)。

- 陈旧:盘中块按保鲜分钟数(`fresh_minutes`)· 夜版块按期望数据日(`expect_data_date` · 通常 = 上一交易日;
  数据日**早于**它才算陈旧)· 两个都不给 ⇒ 抛(不猜判法)· 也可由调用方直接给 `stale`(它自己有更准的判据时)。
- 缺:`missing` 只许缺失语义五值去 `true_zero`(`cells.CELL_MISSING`);缺的块不判陈旧。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from src.mcp_shared.cells import CELL_MISSING, is_stale

__all__ = ["block_meta"]


def _iso(x: Any) -> str | None:
    if x is None:
        return None
    if isinstance(x, datetime | date):
        return x.isoformat()
    return str(x)


def block_meta(
    *,
    source: str,
    now: datetime,
    data_date: Any = None,
    as_of: Any = None,
    fresh_minutes: int | float | None = None,
    expect_data_date: Any = None,
    missing: str | None = None,
    stale: bool | None = None,
    note: str | None = None,
    stale_unknown: str | None = None,
) -> dict[str, Any]:
    """一块的元信息(不合法抛 ValueError)。

    - `data_date`:这一块的数据日 · `as_of`:截点时刻(盘中块)· `source`:真实来源(表名 / 函数名 / 口径一句)
    - `stale=None` ⇒ 按 `fresh_minutes` / `expect_data_date` 现判;给了 `stale` ⇒ 用调用方的判定
    - `missing` 非空 ⇒ 这一块整个缺(值不可用)· `stale` 恒 False
    - `stale_unknown`(原因一句)⇒ 陈旧与否判不出(例:上一交易日取不到):`stale=None` 且 `stale_missing='unknown'`,
      不许硬判成陈旧或新鲜(回修 M3)
    """
    if not isinstance(source, str) or not source.strip():
        raise ValueError("block_meta.source 必填")
    if missing is not None and missing not in CELL_MISSING:
        raise ValueError(f"block_meta.missing={missing!r} 不在 {list(CELL_MISSING)}")
    dd, ao = _iso(data_date), _iso(as_of)
    stale_missing = None
    if missing is not None:
        st: bool | None = False
    elif stale_unknown:
        st, stale_missing = None, "unknown"
        note = f"{note} · {stale_unknown}" if note else stale_unknown
    elif stale is not None:
        st = bool(stale)
    else:
        probe = {"missing": None, "data_date": dd, "as_of": ao}
        st = is_stale(probe, now, fresh_minutes=fresh_minutes, expect_data_date=expect_data_date)
    out: dict[str, Any] = {
        "data_date": dd[:10] if dd else None,
        "as_of": ao if (ao and len(ao) > 10) else None,
        "source": source,
        "stale": st,
        "missing": missing,
    }
    if stale_missing:
        out["stale_missing"] = stale_missing
    if note:
        out["note"] = note
    return out
