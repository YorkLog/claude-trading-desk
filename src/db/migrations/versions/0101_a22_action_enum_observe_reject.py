"""A22-P2-2/3(REPAIR-PLAN-2026-07-23 拍板② 案A · FIX-21)· action_type_enum 扩 observe/reject(2026-07-23)

Revision ID: 0101
Revises: 0100
Create Date: 2026-07-23

⚠️ REPAIR-PLAN-2026-07-23 拍板② 案A(用户拍板(略))· 铁律 11:
   重大变更需用户当场拍板 · 不允许凭感觉删除。

## 为什么
   LLM 侧 ActionLiteral 早有 observe/reject,但 `_map_action_to_pg` 把
   hold/observe/wait_catalyst/reject 全折叠 PG 'hold'(P0-1 时代 8-enum 限制 ·
   原注「v2 留 ship 后第 31 天加 action_subtype 列」)→ 三天 22 条 verdict 全落 hold ·
   winrate_strata 无法区分「观察」与「拒绝」(A22-P2-3 分层失真)· 代班下注单
   conditional_buy 曾被降 observe→hold(A22-P2-2)。
   案A:PG enum 直扩 observe/reject(校准分层天然获益 · T+1/EV 闸不受影响——
   observe/reject 非交易动作)· supersede 旧注 action_subtype v2 方案(DEC-167 登记)。

## 改动(纯 expand · 铁律 35)
   ALTER TYPE action_type_enum ADD VALUE 'observe' / 'reject'。
   - PG 16:ALTER TYPE ADD VALUE 可在事务内执行(新值同事务不可用 · 本 migration 不用即安全)。
   - 铁律 33 核:3 个 decisions view 引用列非枚举值 · enum 扩值不需 refresh view(真核:
     view 定义不展开 enum 值域)。
   - 映射矩阵改动在 record_decision.py(批3 同窗 · Cowork app 重启激活);旧代码对新 enum
     零感知零破坏(旧值全保留 · 只增不改)。
   - ⚠️ 计划原文「1 次 alembic 0100」→ 实际 2 个 migration:深检报告方案句未核 PG 列真实类型
     (action_type 是 enum 非 text)· 扩枚举必须 DDL · 属拍板② 案A 的必要实现(DEC-167 登记)。

## downgrade
   PG 不支持 DROP VALUE(官方限制)· downgrade 为 no-op + 注记(值残留无害:
   旧代码映射矩阵不产生这两值)。
"""

from __future__ import annotations

from alembic import op

revision = "0101"
down_revision = "0100"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE action_type_enum ADD VALUE IF NOT EXISTS 'observe'")
    op.execute("ALTER TYPE action_type_enum ADD VALUE IF NOT EXISTS 'reject'")


def downgrade() -> None:
    # PG 无 ALTER TYPE DROP VALUE · 值残留无害(回滚映射矩阵后不再写这两值)
    pass
