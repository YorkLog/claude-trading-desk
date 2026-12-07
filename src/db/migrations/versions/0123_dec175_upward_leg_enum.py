"""DEC-175 §6.1 · `trigger_ledger.leg` 枚举补两个上行腿型

Revision ID: 0123
Revises: 0122
Create Date: 2026-08-11

⚠️ DEC-175 钦定(2026-08-11 · 用户当场拍板)· 重大变更需当场拍板
   施工权威 = docs/decisions/DEC-175-intraday-t-regularization-2026-08-11.md §6.1

## 为什么有这条(端到端验证抓出来的,不是设计时想到的)

§6.1 在**应用层** `_LEDGER_LEGS` 加了 `strength_exit` / `breakout_entry`,
但 `ck_trigger_ledger_leg` 这个 **DB 层 CHECK 约束**的枚举没跟着改 ⇒
上行腿写库直接 `CheckViolation`。

单测全绿(纯函数层不碰 DB)、类型检查全绿 —— **只有真写一次库才会暴露**。
若不是收尾时做了端到端衔接验证,`intraday_t_plan` 明早 07:00 首跑会当场崩,
且崩在 `record_trade_plan` 事务里(做T 腿一条也落不下)。

⇒ 与本轮反复出现的同一教训同型:「改了应用层没改约束层」/「挂上了但从没真跑过一次」。
   **应用层枚举与 DB CHECK 是同一份契约的两个副本,改一个必须改另一个。**

## 安全性

纯 expand:只**放宽**枚举(原本合法的仍合法),不 drop、不收紧 ⇒ 存量零违反。
"""

from __future__ import annotations

from alembic import op

revision = "0123"
down_revision = "0122"
branch_labels = None
depends_on = None

_CK = "ck_trigger_ledger_leg"
_OLD = (
    "auction_entry",
    "pullback_entry",
    "tail_entry",
    "tail_exit",
    "overnight_stop",
    "intraday_stop",
    "conditional_exit",
)
# DEC-175 §6.1:strength_exit = 上行卖出(做T 卖出腿/纪律位减仓)
#                breakout_entry = 上行买入(做T 强制回补腿/突破进场)
_NEW = (*_OLD, "strength_exit", "breakout_entry")


def _sql_in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.drop_constraint(_CK, "trigger_ledger", type_="check")
    op.create_check_constraint(_CK, "trigger_ledger", f"leg IS NULL OR leg IN ({_sql_in(_NEW)})")


def downgrade() -> None:
    op.drop_constraint(_CK, "trigger_ledger", type_="check")
    op.create_check_constraint(_CK, "trigger_ledger", f"leg IS NULL OR leg IN ({_sql_in(_OLD)})")
