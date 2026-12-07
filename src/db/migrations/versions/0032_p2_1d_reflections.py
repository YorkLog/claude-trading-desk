"""P2 1d 失败反思学习闭环 · reflections 表(2026-05-30 · DEC-090)

Revision ID: 0032
Revises: 0031
Create Date: 2026-05-30

⚠️ DEC-090 钦定(2026-05-30)· post-V8 胜率优化 P2 子项 1d
   重大变更需用户当场拍板 · 不允许凭感觉删除
   详见 docs/decisions/DEC-090-winrate-p2-1d-failure-reflection-2026-05-30.md

## 为什么建 reflections 表
   学习闭环第四块(P1 管道 / 1b 校准 / 1c 先验 之后):失败反思。
   把失败决策概念化成可复用教训(Reflexion/FinCon:去掉反思闭环掉 ~1.5 Sharpe)·
   决策前 query 同类教训避免重蹈覆辙。
   红线 8 分界:失败识别(纯 SQL · 本批 Claude)↔ 概念化提炼 lesson_text(LLM · part C 用户触发 task)。

## Schema(8 列 · 镜像既有 enum/CHECK 范式)
   reflections(id / decision_id / failure_pattern / lesson_text / applicable_setup
               / confidence_1_10 / created_by / created_at)
   - id            UUID PK · uuid_generate_v4()(对齐 decisions/seats/traders 惯例 · 0001)
   - decision_id   UUID nullable · **无硬 FK**(镜像 recommendation_outcomes.decision_id · 0026 钦定
                   "避免跨表硬耦合")· decision_learning_llm 路径必填 · 逻辑 join d.decision_id
   - failure_pattern  TEXT CHECK 6 类(DEC-090 钦定枚举)
   - lesson_text      TEXT CHECK char_length>=50(PG char_length 按字符 = 中文「字」· 反偷懒硬底)
   - applicable_setup JSONB NOT NULL default '{}' · 泛化 setup {code?,stage?,theme?,domain?}
                      part C LLM 概念化产出(decisions 无 entry_stage/theme 列)· query @> 匹配
   - confidence_1_10  SMALLINT CHECK 1-10
   - created_by       TEXT CHECK 2 值(decision_learning_llm / user_manual)
   - created_at       TIMESTAMPTZ default now()

## 索引
   - idx_reflections_decision_id(btree · FK-less join + NOT EXISTS 去重查询)
   - idx_reflections_setup_gin(GIN · applicable_setup @> containment · 对齐 0007/0010 plain GIN 写法)

## 铁律 33(view-table parity)不适用
   reflections 是**新表** · 无任何 view 引用(grep "reflections" src/db/migrations 仅本 migration 命中
   · 0 view 依赖)· 故无需配套 refresh view。

## 真测验证(post-upgrade)
```sql
SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'reflections';
SELECT conname FROM pg_constraint WHERE conrelid = 'reflections'::regclass AND contype = 'c';
SELECT indexname FROM pg_indexes WHERE tablename = 'reflections';
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reflections",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
            comment="反思 ID",
        ),
        sa.Column(
            "decision_id",
            postgresql.UUID(as_uuid=False),
            nullable=True,
            comment=(
                "来源失败决策 · 无硬 FK(镜像 recommendation_outcomes.decision_id · 0026 "
                "避跨表耦合)· decision_learning_llm 路径必填 · 逻辑 join decisions.decision_id"
            ),
        ),
        sa.Column("failure_pattern", sa.Text, nullable=False, comment="失败模式 6 类(CHECK)"),
        sa.Column(
            "lesson_text", sa.Text, nullable=False, comment="概念化教训 >=50 字(part C LLM 产出)"
        ),
        sa.Column(
            "applicable_setup",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="泛化 setup {code?,stage?,theme?,domain?} · query_reflections @> 匹配",
        ),
        sa.Column(
            "confidence_1_10", sa.SmallInteger, nullable=False, comment="教训置信度 1-10(CHECK)"
        ),
        sa.Column(
            "created_by",
            sa.Text,
            nullable=False,
            comment="decision_learning_llm / user_manual(CHECK)",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
            comment="创建时间(timestamptz)",
        ),
        sa.CheckConstraint(
            "failure_pattern IN ("
            "'entry_stage_weight_error','fundamental_signal_miss','technical_overfit',"
            "'sentiment_trap','liquidity_trap','external_shock')",
            name="ck_reflections_failure_pattern",
        ),
        sa.CheckConstraint("char_length(lesson_text) >= 50", name="ck_reflections_lesson_min_len"),
        sa.CheckConstraint(
            "confidence_1_10 BETWEEN 1 AND 10", name="ck_reflections_confidence_range"
        ),
        sa.CheckConstraint(
            "created_by IN ('decision_learning_llm','user_manual')",
            name="ck_reflections_created_by",
        ),
        comment=(
            "P2-1d 失败反思学习闭环 · 失败决策概念化教训(Reflexion/FinCon)· "
            "决策前 query 同类教训 · DEC-090"
        ),
    )
    op.create_index("idx_reflections_decision_id", "reflections", ["decision_id"])
    op.create_index(
        "idx_reflections_setup_gin",
        "reflections",
        ["applicable_setup"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("idx_reflections_setup_gin", table_name="reflections")
    op.drop_index("idx_reflections_decision_id", table_name="reflections")
    op.drop_table("reflections")
