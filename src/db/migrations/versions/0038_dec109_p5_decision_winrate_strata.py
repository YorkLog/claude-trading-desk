"""DEC-109 Phase 5 · decision_winrate_strata 学习闭环证伪仪器分层胜率表(2026-06-02 ship)

Revision ID: 0038
Revises: 0037
Create Date: 2026-06-02

⚠️ DEC-109 Phase 5 钦定(2026-06-02 · 用户拍板:装证伪仪器 + 老 bug 一起修)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-109-*.md + docs/proposals/PHASE5_LEARNING_LOOP_FALSIFICATION_DESIGN_2026-06-02.md

## 为什么新建独立表(学习闭环证伪仪器)

支柱7(记档+证伪)= 检验「吃透产业链发现早期机会」edge 真假的证伪仪器。
EOD 把每个分层维度的真实胜率(对沪深300 超额 alpha>0=win)算出来持久化 →
- 目标1 分层胜率:早期 vs 主流(entry_stage)/ 龙头早期 vs 跟随(link_role)/ 确信梯队(position_role)
- 目标2 仓位校准检验:reader 端派生(梯队单调性 + confidence 校准 gap + action 整体 alpha)

## 数据源裁定(二次验证 2026-06-02)

权威源 = `decisions.t{N}_alpha`(DEC-087 回填 · t1=338/t5=294 真有数据 · alpha 基准更严)·
**不用 recommendation_outcomes**(0 行 · timestamptz=date bug + evening buy 结构性稀疏 → F-12 另修)。

## 「算完即弃」接通

原 `_aggregate_outcome_dimensions`(intel_jobs:3083)只算早期vs主流 + log 不入库 + 读空表 →
本表 = 算完入库的落地 · winrate_strata job 写 · MCP query_winrate_strata 读 · skill-82 仲裁消费。

## 铁律 33(view-table parity)不适用

decision_winrate_strata **新表 · 无任何 view 引用**(grep 仅本 migration 命中)· 无需配套 refresh view。
本 migration **0 ADD COLUMN 到带 view 的表** → 铁律33 N/A。

## Schema(score_date+stratum_dim+stratum_value+tn_field PK · EOD 快照 · upsert 幂等)

每 score_date = 计算日 · 指标 = 该日回看窗口(180d)内决策的分层聚合 · 日快照成时序(看 edge 漂移)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None

# 双层对齐:本元组 ↔ src/db/decision_winrate_strata.STRATUM_DIMS ↔ DB CHECK · 守护 test
_STRATUM_DIMS = ("entry_stage", "link_role", "position_role", "confidence_bucket", "action_type")
_TN_FIELDS = ("t1", "t5", "t20")


def upgrade() -> None:
    op.create_table(
        "decision_winrate_strata",
        sa.Column("score_date", sa.Date, nullable=False, comment="EOD 计算日(UTC+8 交易日)"),
        sa.Column(
            "stratum_dim",
            sa.Text,
            nullable=False,
            comment="分层维度 · entry_stage/link_role/position_role/confidence_bucket/action_type",
        ),
        sa.Column(
            "stratum_value",
            sa.Text,
            nullable=False,
            comment="层值 · early|mainstream / leader|upstream|... / observe|trial|... / 1-3|.. / buy|hold|..",
        ),
        sa.Column("tn_field", sa.Text, nullable=False, comment="t1/t5/t20 回报窗口"),
        sa.Column(
            "sample_n",
            sa.Integer,
            nullable=False,
            server_default="0",
            comment="该层总决策数(窗口内)",
        ),
        sa.Column(
            "matured_n",
            sa.Integer,
            nullable=False,
            server_default="0",
            comment="t{N}_alpha 已回填数(成熟样本 · L7 成熟度透明)",
        ),
        sa.Column("win_n", sa.Integer, nullable=True, comment="alpha>0 数(matured 内)"),
        sa.Column(
            "win_rate_pct",
            sa.Numeric,
            nullable=True,
            comment="win_n/matured_n*100 · matured<min_sample → NULL(L6 不造数)",
        ),
        sa.Column("avg_alpha", sa.Numeric, nullable=True, comment="该层平均超额 alpha(%)"),
        sa.Column("best_alpha", sa.Numeric, nullable=True),
        sa.Column("worst_alpha", sa.Numeric, nullable=True),
        sa.Column(
            "insufficient",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("true"),
            comment="matured_n < min_sample(默认5)· L6/L7 诚实标 · 证伪判决需 4-6 周成熟",
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("score_date", "stratum_dim", "stratum_value", "tn_field"),
        sa.CheckConstraint(
            "stratum_dim IN " + str(_STRATUM_DIMS),
            name="ck_winrate_strata_dim",
        ),
        sa.CheckConstraint(
            "tn_field IN " + str(_TN_FIELDS),
            name="ck_winrate_strata_tn",
        ),
        sa.CheckConstraint(
            "sample_n >= 0 AND matured_n >= 0",
            name="ck_winrate_strata_counts_nonneg",
        ),
        comment=(
            "DEC-109 Phase 5 · 学习闭环证伪仪器 · EOD 分层胜率(decisions.t_alpha alpha>0=win)· "
            "早期vs主流/龙头早期vs跟随/确信梯队 + 仓位校准检验 · skill-82 仲裁消费"
        ),
    )
    # 按维度查最新快照 + 时序(query_winrate_strata 主路径)
    op.create_index(
        "idx_winrate_strata_dim_date",
        "decision_winrate_strata",
        ["stratum_dim", sa.text("score_date DESC")],
    )


def downgrade() -> None:
    op.drop_index("idx_winrate_strata_dim_date", table_name="decision_winrate_strata")
    op.drop_table("decision_winrate_strata")
