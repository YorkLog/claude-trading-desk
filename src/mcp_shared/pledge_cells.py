"""质押平仓线那一格(重大修复 W1b 第 6 组 · 2026-11-23 · W0-SPEC §1.10 · inventory/B2 §13)· 纯函数.

三张质押表(`share_pledge_history` · `pledge_stat_weekly` · `pledge_holder_latest`)与两个质押读口
(`query_share_pledge` · `get_share_pledge_status`)都没有平仓线 / 预警线;`warning_level` 是按质押比例分档的
四档字,不是价格线。⇒ 两个读口的返回里单列一格 `close_line`(读数格 · `src/mcp_shared/cells.py`),恒缺位:
确知无当期质押 ⇒ `not_applicable`;其余 ⇒ `not_collected`(库里没采)—— 不编价位。两个读口共用这一处。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.mcp_shared.cells import CellError, cell

__all__ = ["PLEDGE_CLOSE_LINE_NOTE", "pledge_close_line_cell", "status_close_line"]

PLEDGE_CLOSE_LINE_NOTE = (
    "库里没有平仓线 / 预警线(share_pledge_history · pledge_stat_weekly · pledge_holder_latest 三张表都没这一列)· "
    "warning_level 是按比例分档的四档字,不是价格线"
)


def pledge_close_line_cell(
    *, source: str, data_date: Any = None, no_pledge: bool = False
) -> dict[str, Any]:
    """`close_line` 读数格:`no_pledge=True`(确知无当期质押)⇒ not_applicable;否则 not_collected.

    `data_date` 认不成 ISO 日期(上游给了空串 / 怪格式)⇒ 那一格不带数据日,不让读口因为一个日期格式炸掉。
    """
    kw: dict[str, Any] = {
        "note": "无当期质押 ⇒ 无平仓线可言" if no_pledge else PLEDGE_CLOSE_LINE_NOTE
    }
    miss = "not_applicable" if no_pledge else "not_collected"
    try:
        return cell(None, "price_yuan", data_date or None, None, source, miss, **kw)
    except CellError:
        return cell(None, "price_yuan", None, None, source, miss, **kw)


def status_close_line(result: Mapping[str, Any]) -> dict[str, Any]:
    """`get_share_pledge_status` 返回体 → 那一格(pledge_count=0 且比例为 0 = 确知无当期质押)."""
    no_pledge = result.get("pledge_count") == 0 and not result.get("total_pledge_pct")
    return pledge_close_line_cell(
        source=str(result.get("_data_source") or "get_share_pledge_status"),
        data_date=result.get("recent_pledge_date"),
        no_pledge=no_pledge,
    )
