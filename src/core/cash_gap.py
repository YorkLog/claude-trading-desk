"""现金缺口算式(纯函数 · 单一真相 · DEC-296 · 2026-10-19).

缺口 = 已许出未入账的买入名义额 + 本单 − 可用现金;够 / 算不出 ⇒ None。
扳机执行卡现金行(`exec_card.render_cash_shortfall_line` · DEC-215 D-1)与作战台快核(`quick_check` 的 `cash` 提示)
共用这一条,不各写一套判据(B2:改判据改全部副本)。

⚠️ 单独成文件而不放在 `exec_card` / `quick_check` 里:合入主线到进程重启之间是「新旧混跑」窗(铁律 40.1 · `#934`)——
进程里已载入的是旧 `exec_card`,若新 `quick_check` 被惰性导入时去旧 `exec_card` 里找新函数 ⇒ ImportError。
新文件在旧进程里一定是从盘上新读的,两边都能安全引用它。
"""

from __future__ import annotations


def cash_gap(
    *, cash_now: float | None, committed_notional: float, this_notional: float | None
) -> float | None:
    """现金缺口(元);够 / 算不出 ⇒ None(不编一个数,也不假装核过了)."""
    if cash_now is None or this_notional is None:
        return None
    gap = committed_notional + this_notional - cash_now
    return gap if gap > 0 else None


__all__ = ["cash_gap"]
