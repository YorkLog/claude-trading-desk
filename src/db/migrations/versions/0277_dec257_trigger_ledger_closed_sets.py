"""0277 · DEC-257:`trigger_ledger` 两个闭集各加一项(纯 expand)

## ① `valid_window` 加 `session_reprice`(DEC-257 ② · 回踩腿每日按前收 −3% 重定价)

DEC-257 ②(2026-09-29 用户拍板(略))
的载体 = 一条活的 `below` 买腿,时点 `session_reprice`(今日盘中随时 · 价每天 06:50 由 `pullback_reprice`
按上一交易日收盘 −3% 重定)。`valid_window` 是闭集 —— 代码侧 `trigger_ledger.VALID_WINDOWS` 与本 CHECK
(0093 建 · 0109 扩 `t+1_tail`)同一份;新值不进闭集会被 `_arm_one` 静默降成 advisory + NULL
(executable 回踩腿变信息腿 · 2026-09-29 集成测试当场抓到),写库时也过不了 CHECK。

## ② `leg` 加 `challenge_watch`(DEC-243 D9.1 潜伏缺陷 · 同批治本)

`challenge_watch_materialize`(09-25 上线)写 `leg='challenge_watch'`,而 `ck_trigger_ledger_leg`
(0156 / 0210)闭集里没有它;它的武装身份也不在 `_V3_ARMER_WHITELIST`(本批同改)。上线后一直没出现降档票,
两道闸都没被碰到 ⇒ 第一张降档票到来时整组腿挂不上,而且不报错到任何日报(铁律 43.1「断了会不会有人知道」)。

回滚:先把两个新值的行改回旧值(`session` / NULL)再收窄。

Revision ID: 0277
Revises: 0276
"""

from __future__ import annotations

from alembic import op

revision = "0277"
down_revision = "0276"
branch_labels = None
depends_on = None

_VW_OLD = ("session", "today", "t+1_auction", "t+1_tail")
_VW_NEW = (*_VW_OLD, "session_reprice")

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
)
_LEG_NEW = (*_LEG_OLD, "challenge_watch")


def _set_valid_window(values: tuple[str, ...]) -> None:
    op.drop_constraint("ck_trigger_ledger_valid_window", "trigger_ledger", type_="check")
    vals = ",".join(f"'{v}'" for v in values)
    op.create_check_constraint(
        "ck_trigger_ledger_valid_window",
        "trigger_ledger",
        f"valid_window IS NULL OR valid_window IN ({vals})",
    )


def _set_leg(values: tuple[str, ...]) -> None:
    op.drop_constraint("ck_trigger_ledger_leg", "trigger_ledger", type_="check")
    vals = ",".join(f"'{v}'" for v in values)
    # kill 腿按条款编号(0210 · `kill_<n>`)那一支照原样保留
    op.create_check_constraint(
        "ck_trigger_ledger_leg",
        "trigger_ledger",
        f"leg IS NULL OR leg IN ({vals}) OR leg ~ '^kill_[1-9][0-9]*$'",
    )


def upgrade() -> None:
    _set_valid_window(_VW_NEW)
    _set_leg(_LEG_NEW)


def downgrade() -> None:
    op.execute(
        "UPDATE trigger_ledger SET valid_window = 'session' WHERE valid_window = 'session_reprice'"
    )
    op.execute("UPDATE trigger_ledger SET leg = NULL WHERE leg = 'challenge_watch'")
    _set_leg(_LEG_OLD)
    _set_valid_window(_VW_OLD)
