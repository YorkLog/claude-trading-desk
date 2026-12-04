"""DEC-111 U3 · decision_winrate_strata 扩 3 血缘分层维(2026-06-03 ship)

Revision ID: 0042
Revises: 0041
Create Date: 2026-06-03

⚠️ DEC-111 U3 追踪结构钦定(北极星升级 批4 · PHASE3 §0.4 D-3)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-111-*.md + docs/proposals/NORTHSTAR_UPGRADE_2026-06-03_PHASE3_DESIGN.md U3.2

## 为什么扩维(根因2 · 漏斗效力可数据层回答)

DEC-109 Phase 5 装的证伪仪器原 5 维(entry_stage/link_role/position_role/confidence_bucket/
action_type)只能答「早期 vs 主流 / 龙头早期 vs 跟随 / 确信梯队」· **答不了「漏斗推荐 alpha vs
ad-hoc alpha」「某产业方向的推荐胜率」「哪个 candidate_source 更准」**(根因2 核心症状)。

扩 3 维(blueprint U3.2 + 验收④):
- direction_key:产业方向血缘(0041 加的 decisions.direction_key)→ 按方向分层算胜率 = lead-lag edge 证伪
- candidate_source:推荐来源(8 enum)→ 哪个来源更准
- task_id:产出任务 → 漏斗集(r4_*/evening/...)vs 持仓集(user_dialogue/...)alpha 对比

## min sample 守卫防撑爆(已有范式)

新维度值散(task_id 三代混 27 种 · direction_key 随方向数)· 但 winrate_strata.MIN_SAMPLE=5 +
insufficient=True 诚实标已在(matured<5 → win_rate=NULL)· 不造数不撑爆判决。reader 端
derive_edge_verdicts 只挑老 4 维算 verdict · 新 3 维纯「可分层查询」数据 · 不影响 verdict。

## 铁律 33(view-table parity)不适用

decision_winrate_strata **新表 · 无任何 view 引用** · 本 migration **0 ADD COLUMN 到带 view 的表**
(纯改 CHECK 约束)→ 铁律33 N/A。

## 双层对齐(改 CHECK · 守护 test_check_constraints_match_python_tuples)

本 migration CHECK ↔ src/db/decision_winrate_strata.STRATUM_DIMS(加 3 维)· CI 守护遍历
STRATUM_DIMS 断言每个 dim 在 DB CHECK 定义里 · 漏改一处 → 测试 fail 立即捕获。
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers
revision: str = "0042"
down_revision: str | Sequence[str] | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 0038 原 5 维 ↔ downgrade 回滚目标
_OLD_DIMS = ("entry_stage", "link_role", "position_role", "confidence_bucket", "action_type")
# DEC-111 U3 扩后 8 维 ↔ src/db/decision_winrate_strata.STRATUM_DIMS
_NEW_DIMS = _OLD_DIMS + ("direction_key", "candidate_source", "task_id")


def upgrade() -> None:
    """DROP 旧 CHECK + ADD 含 3 新维的 CHECK(无 view · 铁律33 N/A)."""
    op.drop_constraint("ck_winrate_strata_dim", "decision_winrate_strata", type_="check")
    op.create_check_constraint(
        "ck_winrate_strata_dim",
        "decision_winrate_strata",
        "stratum_dim IN " + str(_NEW_DIMS),
    )


def downgrade() -> None:
    """先删新维度行(否则改回旧 CHECK 违反约束)· 再 DROP+ADD 旧 CHECK."""
    op.execute(
        "DELETE FROM decision_winrate_strata "
        "WHERE stratum_dim IN ('direction_key', 'candidate_source', 'task_id')"
    )
    op.drop_constraint("ck_winrate_strata_dim", "decision_winrate_strata", type_="check")
    op.create_check_constraint(
        "ck_winrate_strata_dim",
        "decision_winrate_strata",
        "stratum_dim IN " + str(_OLD_DIMS),
    )
