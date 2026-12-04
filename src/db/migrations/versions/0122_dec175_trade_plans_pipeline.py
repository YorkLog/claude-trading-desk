"""DEC-175 §6.3 · `trade_plans` 加 `pipeline` 维度(治 ISS-20260810-E 唯一键占位)

Revision ID: 0122
Revises: 0121
Create Date: 2026-08-11

⚠️ DEC-175 钦定(2026-08-11 ·用户当场拍板做T 三层架构)· 重大变更需当场拍板
   施工权威 = docs/decisions/DEC-175-intraday-t-regularization-2026-08-11.md §6.3

## 治的病:一张作废的旧单占着「这只票今天这个方向」的位置

唯一键 `(trade_date, account_id, code, side)` **在 expired / vetoed 状态下仍然占位**。
2026-08-10 实撞:当晚 court_dispose 掉 `9493ece3`(XXXXXX reduce)与 `0115d77d`(XXXXXX reduce)
之后,同键新单仍被拒(返 `action=rejected, existing_status=expired`),被迫把 `trade_date`
改写成 **08-12** —— 腿的 `valid_window` 每天有效所以功能不受影响,但**台账上的日期
从此对不上真实意图**,以后复盘会看糊涂。

## 为什么解法是加 `pipeline` 而不是「把 expired 排除出唯一键」

把 expired 排除(partial unique)只治了「同一条流水线内重复下单」这一半;
DEC-175 三层架构落地后会出现**真正需要并存**的一类:同一只票同一天,
既有裁决庭的减仓腿(`pipeline='main'`),又有做T 的卖出腿(`pipeline='intraday_t'`)——
它们**方向相同、语义完全不同**:前者改目标权重(投资决策),后者是权重不变的成本优化。
一刀切按 (code, side) 判重会让做T 永远挂不上,而这正是 08-10 那晚绕道改日期的根因。

⇒ 唯一键补 `pipeline` 维度,两类腿从此可并存且账面分得清。
   `trigger_ledger.pipeline` 早在 0109(DEC-171 批2 ①)就有这一列,本迁移是让
   预案头与台账在这个维度上口径一致。

## 安全性(铁律35 expand/contract)

- **纯 expand**:只加列 + **放宽**唯一约束(原本冲突的组合现在不冲突),
  不 drop 任何列、不收紧任何约束 ⇒ 存量行零违反,无需回填窗口
- 新列 `NOT NULL DEFAULT 'main'` ⇒ 存量 55 行全部落 'main'(= 裁决庭主线),语义正确
- 约束**改名**为 `..._pipeline` 并同步改 `src/db/trade_plans.py` 的
  `ON CONFLICT ON CONSTRAINT`(同批提交)—— 名字必须准,否则后人按旧名理解会判错重
- `trade_plans` **无任何 view 引用**(真核 @2026-08-11 `pg_views` 全扫)⇒ 铁律33 不适用
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0122"
down_revision = "0121"
branch_labels = None
depends_on = None

_OLD_UQ = "uq_trade_plans_date_account_code_side"
_NEW_UQ = "uq_trade_plans_date_account_code_side_pipeline"


def upgrade() -> None:
    op.add_column(
        "trade_plans",
        sa.Column(
            "pipeline",
            sa.Text(),
            nullable=False,
            server_default="main",
            comment="流水线:main=裁决庭主线 / intraday_t=做T(DEC-175 §6.3)",
        ),
    )
    op.create_check_constraint(
        "ck_trade_plans_pipeline",
        "trade_plans",
        "pipeline IN ('main','intraday_t')",
    )
    op.drop_constraint(_OLD_UQ, "trade_plans", type_="unique")
    op.create_unique_constraint(
        _NEW_UQ,
        "trade_plans",
        ["trade_date", "account_id", "code", "side", "pipeline"],
    )


def downgrade() -> None:
    op.drop_constraint(_NEW_UQ, "trade_plans", type_="unique")
    op.create_unique_constraint(
        _OLD_UQ,
        "trade_plans",
        ["trade_date", "account_id", "code", "side"],
    )
    op.drop_constraint("ck_trade_plans_pipeline", "trade_plans", type_="check")
    op.drop_column("trade_plans", "pipeline")
