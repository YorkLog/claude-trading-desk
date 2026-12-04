"""DEC-172 v4 首日缺口治本 · 三处枚举/约束对齐(纯 expand · 零破坏)

Revision ID: 0111
Revises: 0110
Create Date: 2026-08-04

⚠️ DEC-172 钦定(2026-08-04)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-172-v4-firstday-gaps.md

v4 全链切换首日(2026-08-03)三条产线各自撞到「spec 要求的值 DB 不认」:

1. **trigger_ledger.leg 缺 'conditional_exit'**(ISSUE-03)
   daily_council spec §段1 S4-C 明写 `legs=[{leg:'conditional_exit', ...}]` 自动进
   trigger_ledger,而 0109 的 ck_trigger_ledger_leg 白名单不含该值 → CheckViolation。
   08-03 现场被迫改写 'intraday_stop' 落库(#1290/#1291/#1294 语义等价但腿型失真:
   条件卖与盘中止损在反事实归因里是两类)。**修法取「DB 认 spec」**:spec 是 DEC-171
   钦定文本,DB 白名单是实现遗漏。

2. **reflections.failure_pattern 缺 'execution_gap'**(ISSUE-06)
   08-03 最大教训 = 「kill 命中但连续 3 天没执行」= 传导断层,7 个枚举里没有一类描述
   执行断层,被迫归入 fundamental_signal_miss → 归因统计污染(认知类失败与执行类失败
   混在一起,查不出真因)。DEC-171 使命段「决议必达终态」本就把执行断层列为一类独立
   失败,枚举缺位是实现遗漏。

3. **dossier_queue 无 pre_bet 别名**:不动 schema —— ck_dq_reason 已含 'pre_bet_gate',
   问题在 spec 文本写 'pre_bet' 与 MCP 无入队工具(ISSUE-02),两者都在代码/文档层修,
   本 migration 不碰(记录于此防下次误判为 schema 缺口)。

## 铁律 33 · view 核查
- trigger_ledger:pg_views 实查无挂 view(镜像走 candidate_pool.armed_triggers JSONB · 非 view)
- reflections:无挂 view(query_reflections 直读表)
⇒ N/A,无需 refresh。

## 铁律 35 · expand/contract
纯 expand(仅放宽 CHECK 白名单,不删列不改语义)· 旧值全部继续合法 · 旧代码零感知。
回滚(downgrade)会把白名单收回原值 —— 回滚前必须先清理新值行,否则约束创建失败,
downgrade 内已带前置断言。

## 真测验证(post-upgrade · 双库)
```sql
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='ck_trigger_ledger_leg';
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='ck_reflections_failure_pattern';
```
"""

from __future__ import annotations

from alembic import op

revision = "0111"
down_revision = "0110"
branch_labels = None
depends_on = None

# 新旧白名单常量(downgrade 复原用 · 与 0109 / 0093 原文一致)
_LEG_OLD = (
    "'auction_entry','pullback_entry','tail_entry','tail_exit','overnight_stop','intraday_stop'"
)
_LEG_NEW = _LEG_OLD + ",'conditional_exit'"

_FP_OLD = (
    "'entry_stage_weight_error','fundamental_signal_miss','technical_overfit',"
    "'sentiment_trap','liquidity_trap','external_shock','missed_opportunity'"
)
_FP_NEW = _FP_OLD + ",'execution_gap'"


def upgrade() -> None:
    # ① trigger_ledger.leg + conditional_exit(ISSUE-03)
    op.drop_constraint("ck_trigger_ledger_leg", "trigger_ledger", type_="check")
    op.create_check_constraint(
        "ck_trigger_ledger_leg",
        "trigger_ledger",
        f"leg IS NULL OR leg IN ({_LEG_NEW})",
    )
    # ② reflections.failure_pattern + execution_gap(ISSUE-06)
    op.drop_constraint("ck_reflections_failure_pattern", "reflections", type_="check")
    op.create_check_constraint(
        "ck_reflections_failure_pattern",
        "reflections",
        f"failure_pattern IN ({_FP_NEW})",
    )


def downgrade() -> None:
    # 回滚前置断言:新值行存在则拒绝回滚(否则 CHECK 创建必失败 · 静默失败比报错更坏)
    op.execute(
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM trigger_ledger WHERE leg='conditional_exit') THEN "
        "RAISE EXCEPTION '存在 leg=conditional_exit 行 · 回滚前须先迁移为 intraday_stop'; "
        "END IF; "
        "IF EXISTS (SELECT 1 FROM reflections WHERE failure_pattern='execution_gap') THEN "
        "RAISE EXCEPTION '存在 failure_pattern=execution_gap 行 · 回滚前须先改归类'; "
        "END IF; END $$;"
    )
    op.drop_constraint("ck_reflections_failure_pattern", "reflections", type_="check")
    op.create_check_constraint(
        "ck_reflections_failure_pattern",
        "reflections",
        f"failure_pattern IN ({_FP_OLD})",
    )
    op.drop_constraint("ck_trigger_ledger_leg", "trigger_ledger", type_="check")
    op.create_check_constraint(
        "ck_trigger_ledger_leg",
        "trigger_ledger",
        f"leg IS NULL OR leg IN ({_LEG_OLD})",
    )
