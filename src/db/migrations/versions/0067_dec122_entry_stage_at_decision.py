"""DEC-122 批3-1 · decisions 加 entry_stage_at_decision 快照列 + refresh 3 view(铁律33)(2026-06-10 ship)

Revision ID: 0067
Revises: 0066
Create Date: 2026-06-10

⚠️ DEC-122 批3-1 钦定(2026-06-10 修复升级计划 · 用户已拍板)
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-122-*.md + docs/FULL-ISSUE-REPORT-2026-06-10.md C3

## 为什么加 entry_stage_at_decision(C3 · 北极星证伪仪器的根修)

审计 C3 坐实:candidate_pool.entry_stage 单行 in-place 更新(无时序快照)→ winrate_strata
的 early/mainstream 分层 cohort 不固定(06-05 n=47/35.71% → 06-08 n=66/50% → 06-09 n=48/64.29%
回看窗口只增不减下 sample_n 单日缩水 = 铁证)→ 证伪判决 3 个 run 内 -21pp→+9pp 翻转 ·
且 06-10 evening 把翻转当加仓证据 = 噪声进决策叙事。FINSABER(KDD 2026)论证的 look-ahead
偏差变体 — cohort 漂移正在吃掉「实时决策天然规避回测偏差」的核心优势。

治本:决策落库时**固化当刻 entry_stage 快照**(代码层从 candidate_pool 读 · 非 LLM 传)·
winrate_strata 分层改用快照列(COALESCE 快照优先 · 历史行 lateral 兜底随回看窗口自然衰减)
→ cohort 固化 · 判决可收敛。

## 设计选择

- TEXT nullable 无 CHECK:值由代码层从 candidate_pool 复制(已受 0025 CHECK 约束)·
  快照列不加 CHECK = candidate_pool enum 未来演进时历史快照仍合法(point-in-time 语义)
- 无 FK:快照就是要脱离 pool 行生命周期(pool 行 churn 正是本病根)
- 部分索引(非 NULL)对齐 0034 position_role / 0041 direction_key 同款

## 铁律 33 配套(历史真崩过 · 0022/0034/0041 同款)

decisions 3 view(view_stocks/futures/lh_decisions = SELECT * 展开存储)· ADD COLUMN 不传播
→ 必须同 migration DROP+CREATE 3 view · CI test_decisions_view_table_parity 守护。

## 真核现状(2026-06-10 动手前真核)

- alembic head = 0066(双库)· decisions 77 列无 entry_stage_at_decision · 3 view parity 干净
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision: str = "0067"
down_revision: str | Sequence[str] | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """ADD COLUMN entry_stage_at_decision + 部分 index · 然后 DROP+CREATE 3 view(铁律33)."""
    op.add_column(
        "decisions",
        sa.Column("entry_stage_at_decision", sa.Text, nullable=True),
    )
    op.create_index(
        "idx_decisions_entry_stage_at_decision",
        "decisions",
        ["entry_stage_at_decision"],
        postgresql_where=sa.text("entry_stage_at_decision IS NOT NULL"),
    )

    # 铁律33 · DROP + CREATE 3 view 重新展开 *(照抄 0041 模板)
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def downgrade() -> None:
    """逆操作 · 先 DROP 3 view · drop index/column · 重建 view."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")

    op.drop_index("idx_decisions_entry_stage_at_decision", table_name="decisions")
    op.drop_column("decisions", "entry_stage_at_decision")

    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")
