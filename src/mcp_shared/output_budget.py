"""MCP 返回体字符预算(DEC-252 · 2026-09-27)· 超预算按行截断并在末尾追加一行说明,不整条被宿主拦下

## 为什么

Cowork 宿主对单次工具返回有字符上限(实测 54K / 59K / 63K / 70K 字符的返回全部被整条拦下 · 本周 14 份终稿
执行偏差里出现「返回超工具上限」:`query_decisions` · `list_trigger_ledger` · `query_intraday(market_mainline_daily)` ·
`query_limit_list_daily`)。被拦下的后果不是「少看几行」而是**一行都没有**:子代理只能逐码重查或落盘 grep,
09-21 研判场 ai_compute 席因此只现查了 15 只里的 3 只,其余 12 只沿用上夜判据(分链文件自述)。

⇒ 服务端先按预算截断(保留排序靠前的行)+ 追加 `_row_kind='truncated_by_budget'` 一行(总行数 / 保留行数 / 怎么缩窄),
读方拿得到前 N 行并**知道**被截了 —— 与 `list_trigger_ledger` 的 `__TRUNCATED__` 行、`query_daily_basic` 的 `_meta` 行同一纪律:
截断是载体收敛(合法),不说被截了多少是信息丢失(不合法)。

🔴 **说明行永不截**:带 `_row_kind`(分母行 / 截断说明)或 `_truncated`(`list_trigger_ledger` 的 `__TRUNCATED__` 总数行)的行
是给读方算分母用的,按原位置语义放回(头部的仍在头部、尾部的仍在尾部),预算只砍数据行 —— 否则「台账共 300 条」那一行
恰好是最先被砍掉的(它在末尾)。

预算 40,000 字符(按 FastMCP 实际序列化形态 · 每行 `json.dumps(indent=2, ensure_ascii=False)` 估)· 低于宿主拦截线留余量。
"""

from __future__ import annotations

import json
from typing import Any

#: 单次返回的字符预算(实测宿主拦截线 ≥54K · 留余量)
OUTPUT_CHAR_BUDGET = 40_000


def _size(row: Any) -> int:
    return len(json.dumps(row, ensure_ascii=False, indent=2, default=str)) + 2


def _is_meta(row: Any) -> bool:
    return isinstance(row, dict) and (bool(row.get("_row_kind")) or bool(row.get("_truncated")))


def fit_rows(
    rows: list[dict[str, Any]],
    *,
    hint: str,
    budget: int = OUTPUT_CHAR_BUDGET,
) -> list[dict[str, Any]]:
    """按预算截断数据行(保留前面的)· 说明行原位保留 · 真截断时末尾追加一行说明;没超预算原样返回(不加行)."""
    if sum(_size(r) for r in rows) <= budget:
        return rows
    head: list[dict[str, Any]] = []
    tail: list[dict[str, Any]] = []
    data: list[dict[str, Any]] = []
    for r in rows:
        if _is_meta(r):
            (tail if data else head).append(r)
        else:
            data.append(r)
    room = budget - sum(_size(r) for r in head + tail)
    kept: list[dict[str, Any]] = []
    total = 0
    for r in data:
        s = _size(r)
        if kept and total + s > room:
            break
        kept.append(r)
        total += s
    if len(kept) == len(data):
        return rows
    return [
        *head,
        *kept,
        *tail,
        {
            "_row_kind": "truncated_by_budget",
            "rows_total": len(data),
            "rows_returned": len(kept),
            "char_budget": budget,
            "note": (
                f"🔴 本行不是数据:返回体超 {budget:,} 字符预算,数据行只保留前 {len(kept)} / {len(data)} 行"
                "(按工具原排序 · 其它说明行已原样保留)。**计数 / 算比例前剔除本行,别把截断当样本少**。"
                f"缩窄:{hint}"
            ),
        },
    ]


__all__ = ["OUTPUT_CHAR_BUDGET", "fit_rows"]
