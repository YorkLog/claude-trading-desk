"""批2 B-4 · trigger_ledger 加 `pending_arm` 状态(provisional/born 预案的腿不进扫描面)

Revision ID: 0120
Revises: 0119
Create Date: 2026-08-09

⚠️ 批2 钦定(2026-08-09 ·用户拍板(略))· 重大变更需当场拍板
   施工单 = docs/BATCH2-2026-08-09.md B-4

## 治的病:同一条规矩挂在一个执行面上,另一个执行面是敞的

`design_A:283` 钦定「provisional 预案在 06:15 哨兵核对『加急刷新已完成且 bet_eligible
仍为 true』**后才转 armed**」+ `review_R1 §5 #6`「F1 改为『**不产 armed 预案**』」+ `#7`。

竞价扳机**实现了**(`auction_trigger.py` born/provisional 明确跳过并出「⏸【未放行】」行),
而 `_arm_one` 的 INSERT **硬写 `'armed'`**,不看所属 plan 的状态 ⇒ 盘中扳机照扫照推。
**两个执行面各写一份判据**,正是 DEC-173 全批在治的病。

## 活体(真核 @2026-08-09 17:29 · 生产库)

    trigger #1317  002463 pullback_entry · armed + executable
                   触发价 112.5 · 止损 105 · 仓位 0.018 · expiry 08-14
    所属 plan 4f8859ad  status = **born**(从未经哨兵放行)
    ⇒ 跌到 112.5 就会推一张执行卡,而那张卡的授权链是断的

## 为什么加状态值,而不是在 `sync_mirror` 里过滤(FIXPLAN 的「最省」方案)

`sync_mirror` 只喂 `trigger_scan`。竞价扳机的 ledger 腿走 `_ledger_auction_legs`
(直查 `status='armed' AND valid_window='t+1_auction'`),**不经镜像** ——
只改镜像等于又造一个「一个面修了另一个面没修」。
加一个真状态值,则**每一个按 `status='armed'` 过滤的读方自动正确**,不用逐个去找。

## 本 migration 只做 expand(铁律35)

只放宽 CHECK 允许多一个取值,不动任何既有行、不加不删列。
旧代码从不写 `pending_arm` ⇒ 迁移先跑、代码后上线的窗口里零影响(与 0078 事故相反的方向)。
真核 @2026-08-09:`trigger_ledger` 无任何 view 引用(铁律33 不适用)。
"""

from __future__ import annotations

from alembic import op

revision = "0120"
down_revision = "0119"
branch_labels = None
depends_on = None

# ⚠️ 逐值取自生产 `ck_trigger_ledger_status` 真核 @2026-08-09(不凭印象写):
#   armed / fired / expired / disarmed / replaced / vetoed
_OLD = ("armed", "fired", "expired", "disarmed", "replaced", "vetoed")
_NEW = (*_OLD, "pending_arm")


def _recreate(values: tuple[str, ...]) -> None:
    op.drop_constraint("ck_trigger_ledger_status", "trigger_ledger", type_="check")
    vals = ", ".join(f"'{v}'" for v in values)
    op.create_check_constraint(
        "ck_trigger_ledger_status", "trigger_ledger", f"status = ANY (ARRAY[{vals}])"
    )


def upgrade() -> None:
    _recreate(_NEW)


def downgrade() -> None:
    # 回滚前把 pending_arm 归回 armed(不能留下违反新 CHECK 的行 —— 那会让 downgrade 自己失败)
    op.execute("UPDATE trigger_ledger SET status='armed' WHERE status='pending_arm'")
    _recreate(_OLD)
