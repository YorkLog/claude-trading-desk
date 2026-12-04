"""0285 · 批 4 / 批 6 台账清理补做(施工计划 §4 · `pending_work #784`)· 腿名闭集 + `relay_exit`(纯 expand · 铁律 35)

| 项 | 改什么 | 为什么 |
|---|---|---|
| `#784` 中继兑现腿 | `ck_trigger_ledger_leg` + `relay_exit` | DEC-255 P2 后半的**中继兑现位**与 DEC-213 §1.2 的**单键兑现腿**同为 `above · sell`,此前共用腿名 `strength_exit` ⇒ ① 幂等键 `(code, armer, above, sell, leg)` 让两腿互相覆盖,庭只能二选一;② `realize_target_split` 把中继位当兑现价分裂每晚复现(09-28 XXXXXX #2333 225 vs 单键 257)。给中继位自己的腿名,两件病同治;`realize_target_split` / `holding_realize_carrier_unruled` 按腿名(结构)排除它,不是 armer 白名单 |

同批应用层:`trade_plan_tools._UPWARD_LEGS` + `relay_exit`(算子推不出时腿型兜底 ⇒ above)· `final_dashboard_data.LEG_LABELS` 标签 ·
`record_trade_plan` 同日已 armed 卖出预案**追加腿**(`_leg_append_eligibility`)· `record_decision` 中继位闸提示腿名改 `relay_exit`。
铁律 33:`trigger_ledger` 无 view,不需 refresh。

Revision ID: 0285
Revises: 0284
Create Date: 2026-10-03
"""

from __future__ import annotations

from alembic import op

revision = "0285"
down_revision = "0284"
branch_labels = None
depends_on = None

#: 0282 `_LEG_NEW` 原样(单测钉相等)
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
)
_LEG_NEW = (*_LEG_OLD, "relay_exit")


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
    # 回滚前把已落的中继腿改回旧腿名(否则 CHECK 收窄会被存量行拦住)· 语义退回「中继与单键同名」的旧世界
    op.execute("UPDATE trigger_ledger SET leg = 'strength_exit' WHERE leg = 'relay_exit'")
    _set_leg(_LEG_OLD)
