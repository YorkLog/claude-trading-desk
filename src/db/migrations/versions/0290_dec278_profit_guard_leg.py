"""0290 · DEC-278 ④ R1 浮盈保护腿:`ck_trigger_ledger_leg` + `profit_guard`(纯 expand · 铁律 35)

R1(2026-10-09用户拍板方向 + 全历史回测定参 · 报告 `INTRADAY-REPORT-2026-10-09.md` §8):持仓本周期浮盈峰值
(盘中真实高点)≥ 成本 × 1.03 ⇒ 在该票活卖出单里挂一条 executable `below · sell` 腿,保护位 = max(峰值 − 2×ATR20, 成本),
跌破卖一半。它与止损腿(`conditional_exit`)、残仓保护位(`position_guard` 无腿名)同为下穿卖腿,
给它自己的腿名:① 幂等键 `(code, armer, below, sell, leg)` 不与庭的止损腿互相覆盖;② 读方(卡面 / 同花顺 / 体检)按腿名认得出它。

干跑实证(2026-10-09 12:2x 生产只读 · 事务回滚):XXXXXX 首挂被本 CHECK 拒(`CheckViolation`)。
铁律 33:`trigger_ledger` 无 view,不需 refresh。

Revision ID: 0290
Revises: 0289
Create Date: 2026-10-09
"""

from __future__ import annotations

from alembic import op

revision = "0290"
down_revision = "0289"
branch_labels = None
depends_on = None

#: 0285 `_LEG_NEW` 原样(单测钉相等)
_LEG_OLD = (
    "auction_entry",
    "pullback_entry",
    "tail_entry",
    "tail_exit",
    "overnight_stop",
    "intraday_stop",
    "conditional_exit",
    "strength_exit",
    "breakout_entry",
    "sweet",
    "challenge_watch",
    "retest_entry",
    "relay_exit",
)
_LEG_NEW = (*_LEG_OLD, "profit_guard")


def _set_leg(values: tuple[str, ...]) -> None:
    op.drop_constraint("ck_trigger_ledger_leg", "trigger_ledger", type_="check")
    vals = ",".join(f"'{v}'" for v in values)
    op.create_check_constraint(
        "ck_trigger_ledger_leg",
        "trigger_ledger",
        f"leg IS NULL OR leg IN ({vals}) OR leg ~ '^kill_[1-9][0-9]*$'",
    )


def upgrade() -> None:
    _set_leg(_LEG_NEW)


def downgrade() -> None:
    # 回滚前先撤掉已落的浮盈保护腿(语义退回「没有 R1」的旧世界 · 不改成别的腿名冒充止损)
    op.execute(
        "UPDATE trigger_ledger SET status = 'disarmed', disarm_reason = '0290 downgrade · R1 回滚' "
        "WHERE leg = 'profit_guard' AND status IN ('armed', 'pending_arm')"
    )
    op.execute("UPDATE trigger_ledger SET leg = NULL WHERE leg = 'profit_guard'")
    _set_leg(_LEG_OLD)
