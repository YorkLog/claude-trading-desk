"""🪦 「用没用」账 `design_usage_ledger`(整链 1.10 · DEC-331 · 2026-11-09)—— 作业 2026-11-23 退役(DEC-338 · W3)· 读写函数 W8 第 9 组删.

> 🪦 **接替者 = 读数用没用账**(`src/fetch/reading_usage.py` · 表 `reading_usage_ledger` · 作业 `reading_usage_ledger` 交易日 18:15);
> 18:20 日报那一段改读新账(`ops_digest.read_reading_usage_digest` / `_reading_usage_lines` · W8 第 9 组)。
> 旧账(已退役)的十个元素(确认表过门 · 冒头槽 · 冒头叫醒 · 新爆线先验 · 新来源入席 …)全挂在随夜里买单退场的对象上;表 `design_usage_ledger`
> 留作历史(迁移 0330 · 不删表 · CHECK 照留)。

本文件只剩:
- 三个空壳 `compute_counts` / `run_design_usage_ledger` / `usage_ledger_lines` —— 规则登记表 `meta.usage_ledger` 的 enforced_at 与
  DEC-331 §1.6 / DEC-334 §1.6 点名它们 ⇒ 行为删、名字留,**留给文本主包删**(W8 回执);
- 停用作业 `job_design_usage_ledger`(在册 `enabled=False` · W3 停用的回滚期内照留)—— 🔴 它调的 `run_design_usage_ledger` 已是空壳,
  **回滚旧账 = revert W8 第 9 组提交,不是只把 enabled 翻回去**(W8 回执偏离 · 局限)。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 空壳返回里的一句话(读方看得出这不是「今天 0 个动作」)
RETIRED_NOTE = (
    "🪦 旧「用没用」账已退役(DEC-338 · W3 停写 · W8 删读写)⇒ 不再计数;"
    "读数用没用看 reading_usage_ledger(src/fetch/reading_usage.py · 日报【读数用没用】段)"
)


# rule:meta.usage_ledger
def compute_counts(
    conn: Any, d: date, skipped: dict[str, str] | None = None
) -> dict[str, tuple[date, int, dict[str, Any]]]:
    """🪦 空壳(W8 第 9 组):旧账不再计数 ⇒ 恒返 {}(`skipped` 给了 ⇒ 写一条 `retired` 说明)· 名字为登记表执行点留着."""
    del conn, d
    if skipped is not None:
        skipped["retired"] = RETIRED_NOTE
    return {}


# rule:meta.usage_ledger
def run_design_usage_ledger(as_of: date | None = None) -> dict[str, Any]:
    """🪦 空壳(W8 第 9 组):不连库 · 不写表 · 返 {status: retired} · 名字为登记表执行点留着."""
    return {
        "status": "retired",
        "trade_date": str(as_of) if as_of else None,
        "counts": {},
        "note": RETIRED_NOTE,
    }


# rule:meta.usage_ledger
def usage_ledger_lines(x: dict[str, Any] | None) -> list[str]:
    """🪦 空壳(W8 第 9 组):日报那一段改由 `ops_digest._reading_usage_lines` 印读数用没用账 ⇒ 恒返 [] · 名字为登记表执行点留着."""
    del x
    return []


@scheduled_job(
    trigger="cron",
    operation="design_usage_ledger",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=18,
    minute=15,
    # 🪦 重大修复 W3(2026-11-23 · DEC-338 · 设计稿 §14.6 F11):十个元素全挂在退场对象上 ⇒ 停写、作业退役(在册可回滚 · 表留作历史)
    enabled=False,
    disabled_reason=(
        "DEC-338(重大修复 W3 · 2026-11-23):用没用账的十个元素(确认表过门 · 冒头槽 · 冒头叫醒 · 新爆线先验 …)都挂在随夜里买单退场的对象上 ⇒ 停写;"
        "功能去向 = 读数用没用账 `src/fetch/reading_usage.py`(作业 reading_usage_ledger 交易日 18:15 · 表 reading_usage_ledger · 读函数 unused_readings);"
        "表 design_usage_ledger 留作历史;W8 第 9 组起日报改读新账、本作业调的计数函数已是空壳(回滚 = revert 那一组提交)"
    ),
)
def job_design_usage_ledger() -> dict[str, Any]:
    """🪦 停用作业(在册 · 回滚期内照留)· 调空壳 ⇒ 不写表."""
    return run_design_usage_ledger()


__all__ = [
    "RETIRED_NOTE",
    "compute_counts",
    "job_design_usage_ledger",
    "run_design_usage_ledger",
    "usage_ledger_lines",
]
