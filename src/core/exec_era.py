"""执行纪元(DEC-332 · 2026-11-11 用户拍板(略))—— 日期边界的唯一一处.

| 纪元 | 交易日 | 庭日(`time_utils.court_day` · 18:00 翻转) | 成交怎么来 |
|---|---|---|---|
| `user_exec` 人执行期 | < 2026-11-12 | < 2026-11-11 | 指令卡推给用户 · 他下单后回报(`record_execution` · 照做 / 否决 / 未回) |
| `auto_fill` 直接成交期 | ≥ 2026-11-12 | ≥ 2026-11-11 | 执行官指令过快核 ⇒ 行情可成交即由机器记成交(同一账本 · `src/db/desk_fill.py`) |

庭日 2026-11-11 = 11-11 夜庭 → 11-12 盘中,正是第一个直接成交交易日的全部决策(与 `post_0917`「09-17 夜链是第一场读 iFinD 的庭」同一种切法)。
分层胜率 / 段 C / 执行官自评 / 三段账按纪元**分段不相加**(施工单 §5.5)。
"""

from __future__ import annotations

from datetime import date

#: 第一个直接成交的交易日(指令账 / 三段账 / 自评 / 峰值回撤口径起点按它切)
AUTO_FILL_FIRST_TRADE_DAY = date(2026, 11, 12)
#: 同一边界的庭日口径(决策分层胜率按庭日切 · `decision_winrate_strata.data_era_of`)
AUTO_FILL_FIRST_COURT_DAY = date(2026, 11, 11)

ERA_USER_EXEC = "user_exec"
ERA_AUTO_FILL = "auto_fill"
ERA_CN: dict[str, str] = {ERA_USER_EXEC: "人执行期", ERA_AUTO_FILL: "直接成交期"}


# rule:score.data_era
def exec_era_of_trade_date(d: date | None) -> str | None:
    """交易日 → 执行纪元(纯函数 · 给不出返 None)."""
    if d is None:
        return None
    return ERA_AUTO_FILL if d >= AUTO_FILL_FIRST_TRADE_DAY else ERA_USER_EXEC


def auto_fill_on(d: date) -> bool:
    """这一交易日的指令是否走直接成交."""
    return d >= AUTO_FILL_FIRST_TRADE_DAY


__all__ = [
    "AUTO_FILL_FIRST_COURT_DAY",
    "AUTO_FILL_FIRST_TRADE_DAY",
    "ERA_AUTO_FILL",
    "ERA_CN",
    "ERA_USER_EXEC",
    "auto_fill_on",
    "exec_era_of_trade_date",
]
