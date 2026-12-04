"""DEC-075 · decisions 加 task_id + candidate_source + parent_decision_id(2026-05-21 治本 P0-5b)

Revision ID: 0020
Revises: 0019
Create Date: 2026-05-21

✅ DEC-075 钦定(2026-05-21 ·用户当场拍板 · 体检 2026-05-21 治本 batch)
   ⚠️ 体检报告原诊"DuckDB decisions schema 老 缺三列"实为 PG decisions 真本身没这三列
   ⚠️ 真验证 2026-05-21:PG decisions 72 列 · DuckDB 72 列 · schema 真一致 · 不是 mirror 漏
   ⚠️ 真本质问题:evening SKILL.md `query_decisions(task_id=...)` 永远 fail(无此列)
   ⚠️ 治本:PG decisions 真核加三列 + record_decision MCP schema sync + evening SKILL.md query 走新列

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-075 + 读决策档案

## 为什么需要这三列(背景)

### 1 · task_id varchar(100) nullable

evening_recommendation SKILL.md 0.1 lineage chain 真核要求:
- `query_decisions(date=today, task_id='r4_consensus_round_1')` ~ round_5
- 走 task_id 追溯 R4 5 轮采样 + DAY1 上游 task reasoning + 决策来源审计

真核现状(2026-05-21 verify · grep migrations 0 命中):
- decisions 真核 72 列 · 无 task_id
- intraday_analysis 真核 14 列 · 有 task_id(0010 加)· 但 evening 真核引用 [PG:decisions@morning_strategy@...] 是 LLM 凭印象写的
- query_decisions(task_id=...) 永远 fail · 跨日 lineage chain 断

治本:decisions 加 task_id · 跟 intraday_analysis 平齐 · LLM 真核走 task_id 列追溯。

### 2 · candidate_source text nullable + 4 enum check

DEC-072 record_decision MCP 真核已接受 candidate_source 字段(user_self / user_friend / system / weekly_screen)
· 当前真核走 candidate_pool.source 写入 · 但 decisions 表本身没记
· 后续审计"这只股是哪来的"必从 candidate_pool 反查 · joins 多

治本:decisions 也记 candidate_source · LLM 一次 query_decisions 即可知股票来源 · 简化 audit。

### 3 · parent_decision_id uuid nullable + FK self

R4 5 轮 → evening_recommendation 综合 · DAY1 morning → DAY2 evening lineage
· 真核需要 chain 追溯"这个决策推翻/继承的上游决策是哪个"
· 现真核只能通过文本 "上游 round 3 reasoning" 模糊引用 · 不能机械 query

治本:parent_decision_id 自引 FK · evening 落档时填 [R4_round_3.decision_id] · 真核可机械追溯。

## Schema 真改动

```sql
ALTER TABLE decisions ADD COLUMN task_id VARCHAR(100) NULL;
ALTER TABLE decisions ADD COLUMN candidate_source TEXT NULL;
ALTER TABLE decisions ADD COLUMN parent_decision_id UUID NULL
  REFERENCES decisions(decision_id) ON DELETE SET NULL;
ALTER TABLE decisions ADD CONSTRAINT ck_decisions_candidate_source CHECK (
  candidate_source IS NULL OR candidate_source IN
  ('user_self','user_friend','system','weekly_screen')
);
CREATE INDEX idx_decisions_task_id ON decisions (task_id, decision_date DESC)
  WHERE task_id IS NOT NULL;
CREATE INDEX idx_decisions_parent ON decisions (parent_decision_id)
  WHERE parent_decision_id IS NOT NULL;
```

## 兼容性

- 三列均 NULL allowed · 历史 177 行 decisions 不破
- 新 record_decision 调用方可选传 · 默认 None(向后兼容)
- record_decision MCP DecisionInput 加 3 字段(默认 None · 现有调用 0 改动)
- evening SKILL.md 0.1 lineage chain 改用 query_decisions(task_id=...) 走新列
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · 加三列 NULL allowed(历史 decisions 不破)
    # ────────────────────────────────────────────────────────────
    op.add_column(
        "decisions",
        sa.Column(
            "task_id",
            sa.String(100),
            nullable=True,
            comment=(
                "DEC-075 NEW(2026-05-21)· cron task 标识 · "
                "如 'r4_consensus_round_1'~'r4_consensus_round_5' / 'morning_strategy' / "
                "'evening_recommendation' / 'phantom_reconcile' 等 · lineage chain query 走此列"
            ),
        ),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "candidate_source",
            sa.Text(),
            nullable=True,
            comment=(
                "DEC-075 NEW(2026-05-21)· 候选来源 · 跟 candidate_pool.source 对齐 · "
                "4 enum(user_self/user_friend/system/weekly_screen)· DEC-072 record_decision "
                "MCP 已接受此字段 · 现真核同步落 decisions"
            ),
        ),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "parent_decision_id",
            postgresql.UUID(as_uuid=False),
            nullable=True,
            comment=(
                "DEC-075 NEW(2026-05-21)· 上游决策 FK 自引 · "
                "evening 落档时填 R4 round 上游 decision_id · 机械追溯 lineage"
            ),
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 2 · FK self · decisions.parent_decision_id → decisions.decision_id
    # ────────────────────────────────────────────────────────────
    op.create_foreign_key(
        "fk_decisions_parent",
        "decisions",
        "decisions",
        ["parent_decision_id"],
        ["decision_id"],
        ondelete="SET NULL",
    )

    # ────────────────────────────────────────────────────────────
    # 3 · candidate_source check constraint(4 enum · DEC-072 真核对齐)
    # ────────────────────────────────────────────────────────────
    op.create_check_constraint(
        "ck_decisions_candidate_source",
        "decisions",
        "candidate_source IS NULL OR candidate_source IN "
        "('user_self','user_friend','system','weekly_screen')",
    )

    # ────────────────────────────────────────────────────────────
    # 4 · index(task_id 高频 query · parent FK 链遍历)
    # ────────────────────────────────────────────────────────────
    op.create_index(
        "idx_decisions_task_id",
        "decisions",
        ["task_id", sa.text("decision_date DESC")],
        postgresql_where=sa.text("task_id IS NOT NULL"),
    )
    op.create_index(
        "idx_decisions_parent",
        "decisions",
        ["parent_decision_id"],
        postgresql_where=sa.text("parent_decision_id IS NOT NULL"),
    )


def downgrade() -> None:
    # 反向真删 · 防跑错回滚
    # 铁律 33(2026-05-22 钦定 DEC-076 P11)· drop column 前必先 DROP VIEW(view CASCADE 依赖)
    # 真核痛点:0010 创建 3 view `SELECT * FROM decisions WHERE domain=...` · 0020 upgrade 加 3 列 ·
    #          0022 重建 view 后 view 真核含 0020 加的 3 列 · 0020 downgrade drop column 报
    #          DependentObjectsStillExist · 治本:先 DROP VIEW · drop column · 再 CREATE VIEW(0010 原 SELECT *)
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")

    op.drop_index("idx_decisions_parent", table_name="decisions")
    op.drop_index("idx_decisions_task_id", table_name="decisions")
    op.drop_constraint("ck_decisions_candidate_source", "decisions", type_="check")
    op.drop_constraint("fk_decisions_parent", "decisions", type_="foreignkey")
    op.drop_column("decisions", "parent_decision_id")
    op.drop_column("decisions", "candidate_source")
    op.drop_column("decisions", "task_id")

    # 重建 view(回到 0010 原 SELECT * · 此时 decisions 真核不含 0020 加的 3 列)
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
