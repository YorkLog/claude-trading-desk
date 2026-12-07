"""窗口截断如实回报(批0 0.8 · 2026-08-09)· 纯函数零 IO

⚠️ 批0 钦定(2026-08-09 · 用户拍板(略))· 重大变更需当场拍板
   施工单 = docs/BATCH0-2026-08-09.md §0.8 · 来源 = 08-09 周日产业链深研自报 T-3

## 治的病:**参数被接受了,但没兑现,而且不报错**

08-09 深研实况:`query_research_reports(days=30, report_type='industry')` 的 `limit` 上限
500,真实只覆盖 **12 自然日 / 8 交易日**;`query_institution_survey(days_back=30)` 的
`limit` 上限 1000,真实只覆盖 **5 自然日 / 60 只**。
**传了 30 天,拿到 5-12 天,返回体一个字都不提。** LLM 于是按「近 30 天」的口径叙事,
而手里只有 5 天的数据 —— 这比查不到更坏:查不到会降信心,查到「假的 30 天」不会。

与 A-1(metric 名不在枚举)同族但更隐蔽:那个是「写了条件机器看不懂」,
这个是「**参数收下了却没做到**」。两者共同点都是 —— 两侧都不报错。

## 范式来源:不发明新的

DEC-166 P0-2 已在 `query_intraday` 的分位序列上立过同款契约(六字段:
`window_start` / `window_end` / `window_days` / `partial_window` / `partial_today` /
`series_source`),本模块把它抽成可复用函数,**不另造一套字段名**。

## 为什么按「返回行的真实日期跨度」算,而不是按 SQL 再查一次

再查一次 COUNT 会翻倍打 DB,且仍答不出「LLM 手里这批行覆盖了多久」——
后者才是叙事口径的真问题。行数触顶 `limit` 时 `truncated_by_limit=True`,
调用方据此知道「还有更早的数据没拿到」。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from src.mcp_shared.date_keys import ROW_DATE_KEYS

__all__ = ["annotate_window", "extract_row_date"]

# 各表日期列名不统一(历史遗留)· 按优先级取第一个存在的
# 🔴 2026-11-23(W1b):与证据包覆盖表的那份并成一份 `src/mcp_shared/date_keys.ROW_DATE_KEYS`(顺序与为什么见那里)
_DATE_KEYS = ROW_DATE_KEYS


def extract_row_date(row: dict[str, Any]) -> date | None:
    """从一行里取出它的业务日期(找不到返 None · 不猜不兜底)."""
    for k in _DATE_KEYS:
        v = row.get(k)
        if v is None:
            continue
        if isinstance(v, datetime):
            return v.date()
        if isinstance(v, date):
            return v
        if isinstance(v, str) and len(v) >= 10:
            try:
                return date.fromisoformat(v[:10])
            except ValueError:
                continue
    return None


def annotate_window(
    rows: list[dict[str, Any]],
    *,
    requested_days: int,
    limit: int,
) -> dict[str, Any]:
    """算出这批行的**真实**窗口 → 一个可并进返回体的 meta dict.

    字段(与 DEC-166 P0-2 同名,不另造):
    - `requested_days` / `actual_window_start` / `actual_window_end` / `actual_days`
    - `truncated_by_limit`:行数触顶 ⇒ 还有更早的数据没拿到
    - `partial_window`:真实覆盖天数 < 请求天数 ⇒ **别按请求口径叙事**

    ⚠️ 空结果 **不算截断**(那是「这段时间真的没有」,与「被 limit 砍了」语义相反 ——
    混为一谈会让「无数据」被读成「数据被截了」,反而制造出不存在的怀疑)。
    """
    dates = [d for d in (extract_row_date(r) for r in rows) if d is not None]
    truncated = len(rows) >= limit > 0
    if not dates:
        return {
            "requested_days": requested_days,
            "actual_window_start": None,
            "actual_window_end": None,
            "actual_days": 0,
            "truncated_by_limit": truncated,
            "partial_window": False,  # 空结果不是「部分窗口」,是「这段时间没有」
            "window_note": (
                f"请求 {requested_days} 天 · 返回 0 行"
                + ("(且行数触顶 limit)" if truncated else "(该窗口内确无数据)")
            ),
        }
    lo, hi = min(dates), max(dates)
    actual = (hi - lo).days + 1
    partial = actual < requested_days
    note = f"请求 {requested_days} 天 · 实得 {lo.isoformat()}~{hi.isoformat()}({actual} 自然日)"
    if truncated:
        note += f" · ⚠️ 行数触顶 limit={limit},**更早的数据没有拿到** —— 别按请求天数叙事"
    elif partial:
        note += " · 窗口内数据本身就只到这里(非截断)"
    return {
        "requested_days": requested_days,
        "actual_window_start": lo.isoformat(),
        "actual_window_end": hi.isoformat(),
        "actual_days": actual,
        "truncated_by_limit": truncated,
        "partial_window": partial,
        "window_note": note,
    }
