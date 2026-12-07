"""Phase Top-Tier-Audit · v3 · decisions 25 → 45 字段 + seat_relay_chains 13 → 17 + 索引升级

Revision ID: 0007
Revises: 0006
Create Date: 2026-05-05

⚠️ Top-Tier-Audit v3 钦定(2026-05-05)· 全脑深度审计 plan v1.0 + Part 7 修复版 ship
   `~/.claude/plans/china-invest-top-tier-audit-2026-05-05.md` Part 3.9 + Part 7
   用户 2026-05-05 当晚 fast-track A 同意 · 跳 RFC 24h 冷静期(plan 已审过)

   防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案 + git blame
   不允许凭感觉删任一字段 · 所有字段都对应 plan 具体 alpha 来源

整合 plan Part 3.9 + Part 7 + 顶级心智(14 位综合)+ A 股本土主导 60%:

**Group 1 · Annie Duke 决策质量框架**(plan E.2 + Part 7)
- decision_quality_score(过程 1-10 · 反偷懒 + 多视角 + Citations 完整度)
- outcome_score(结果 1-10 · 实际 PnL vs 预期)
- analysis_hours(决策耗时 · 仓促 vs 充分)
区分"好决策 + 坏结果"(运气背)和"坏决策 + 好结果"(运气好)· 系统不应从坏运气学错误教训

**Group 2 · Brinson 4 维归因**(plan T.1 + Part 7 · Bridgewater Pure Alpha 标杆)
- brinson_allocation_pct(板块配置能力)
- brinson_stock_pct(选股能力 · 最强)
- brinson_timing_pct(时点能力)
- brinson_sector_pct(行业贡献)
取代原 0006 单 benchmark_pnl_diff(留 Phase B 后续) · 0007 真生效 4 维

**Group 3 · Bayesian 决策更新**(plan B.2 + Part 7 · 创新 2)
- prior_confidence(先验 · Skill 38 初次输出)
- posterior_confidence(后验 · 新 evidence 后 Skill 81 update)
- bayes_factor(更新强度)
跟创新 2 "Bayesian event-driven"绑定 · 持仓股新事件后自动 trigger Skill 81

**Group 4 · Kelly 仓位**(plan C.1 + Part 7 · Druckenmiller 半 Kelly)
- kelly_fraction(理论 Kelly 仓位)
- kelly_leverage_applied(实际应用仓位)
R22 v7.1 钦定 25% 软上限对照真理论 Kelly · 偏离过大 → Skill 47 月度审计警示

**Group 5 · Fama-French 5 因子 + Citadel 6 维之外 2**(plan T.1 + Part 7)
- ff5_exposures JSONB · {size, value, profitability, investment, momentum} 5 因子
- quality_factor(Citadel 第 6 维 · 利润质量 · ST 股票防御)
- liquidity_factor(Citadel 第 7 维 · 流动性陷阱防御 · 北交所必查)

**Group 6 · 历史相似案例**(plan E.3 + Part 7 · 创新 6 Pattern 召回)
- similar_cases_count(历史 N 次相似情境)
- similar_win_rate(N 次后视镜胜率)
跟创新 6 "Pattern 相似度自动召回" 绑定 · Skill 95 NEW 强制查 5 个最相似

**Group 7 · 反共识 + 偏见**(plan B.5 + F.4 + Part 7 · 创新 3 反共识雷达)
- contrarian_ratio(反共识比例 · Skill 83 NEW)
- consensus_score(N Skill 共识度)
- bias_flags JSONB(Skill 49 偏见 hit 列表 · 锚定/确认/过度自信/损失厌恶/FOMO 等)

防回归(铁律 11):
- ❌ 不删任一 0001-0006 字段(防"看似冗余"凭感觉删)
- ❌ 不复用 0006 已有字段(scorecard / pillars / risks 等不动)
- ✅ 所有 NEW 字段 nullable=True(向前兼容 · 老调用方不挂)

合计:**+20 字段**(decisions 25 → 45)+ **+4 字段**(seat_relay_chains 13 → 17)+ **+5 索引**

详见 docs/master_plan_v2.md 附录 C(老 36 项)
详见 ~/.claude/plans/china-invest-top-tier-audit-2026-05-05.md Part 3.9 + Part 7(本审计)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ============================================================
    # Group 1 · Annie Duke 决策质量框架(3 字段)
    # 防回归:跟 0006 scorecard JSONB 不冲突 · scorecard 是综合 · 这 3 是分立打分
    # ============================================================
    op.add_column("decisions", sa.Column("decision_quality_score", sa.Integer, nullable=True))
    op.add_column("decisions", sa.Column("outcome_score", sa.Integer, nullable=True))
    op.add_column("decisions", sa.Column("analysis_hours", sa.Numeric(8, 2), nullable=True))

    # ============================================================
    # Group 2 · Brinson 4 维归因(4 字段)
    # 防回归:Skill 50 alpha attribution 升级 · 月度算填
    # ============================================================
    op.add_column("decisions", sa.Column("brinson_allocation_pct", sa.Numeric(8, 4), nullable=True))
    op.add_column("decisions", sa.Column("brinson_stock_pct", sa.Numeric(8, 4), nullable=True))
    op.add_column("decisions", sa.Column("brinson_timing_pct", sa.Numeric(8, 4), nullable=True))
    op.add_column("decisions", sa.Column("brinson_sector_pct", sa.Numeric(8, 4), nullable=True))

    # ============================================================
    # Group 3 · Bayesian 决策更新(3 字段)
    # 防回归:跟 confidence_score(0001 已有 · 1-10)不冲突 · prior/posterior 是动态更新
    # ============================================================
    op.add_column("decisions", sa.Column("prior_confidence", sa.Numeric(8, 4), nullable=True))
    op.add_column("decisions", sa.Column("posterior_confidence", sa.Numeric(8, 4), nullable=True))
    op.add_column("decisions", sa.Column("bayes_factor", sa.Numeric(8, 4), nullable=True))

    # ============================================================
    # Group 4 · Kelly 仓位(2 字段)
    # 防回归:跟 R22 v7.1 25% 软上限对照 · Skill 47 月度审计偏离警示
    # ============================================================
    op.add_column("decisions", sa.Column("kelly_fraction", sa.Numeric(8, 4), nullable=True))
    op.add_column("decisions", sa.Column("kelly_leverage_applied", sa.Numeric(8, 4), nullable=True))

    # ============================================================
    # Group 5 · Fama-French 5 因子 + Citadel 6 维之外 2(3 字段)
    # 防回归:JSONB ff5_exposures 含 5 因子 · quality + liquidity 单独
    # ============================================================
    op.add_column("decisions", sa.Column("ff5_exposures", postgresql.JSONB, nullable=True))
    op.add_column("decisions", sa.Column("quality_factor", sa.Numeric(8, 4), nullable=True))
    op.add_column("decisions", sa.Column("liquidity_factor", sa.Numeric(8, 4), nullable=True))

    # ============================================================
    # Group 6 · 历史相似案例(2 字段)
    # 防回归:跟创新 6 "Pattern 相似度自动召回" 绑定 · Skill 95 NEW 强制查 5
    # ============================================================
    op.add_column("decisions", sa.Column("similar_cases_count", sa.Integer, nullable=True))
    op.add_column("decisions", sa.Column("similar_win_rate", sa.Numeric(8, 4), nullable=True))

    # ============================================================
    # Group 7 · 反共识 + 偏见 hit(3 字段)
    # 防回归:跟 Skill 83 反共识雷达 + Skill 49 偏见检查 绑定
    # ============================================================
    op.add_column("decisions", sa.Column("contrarian_ratio", sa.Numeric(8, 4), nullable=True))
    op.add_column("decisions", sa.Column("consensus_score", sa.Integer, nullable=True))
    op.add_column("decisions", sa.Column("bias_flags", postgresql.JSONB, nullable=True))

    # ============================================================
    # seat_relay_chains 升级 · 4 字段(plan H.1 + Part 7)
    # 防回归:0006 已建表 13 字段 · 这里加 4 真深度建模
    # ============================================================
    op.add_column("seat_relay_chains", sa.Column("days_gap", sa.Integer, nullable=True))
    op.add_column("seat_relay_chains", sa.Column("decay_weight", sa.Numeric(8, 4), nullable=True))
    op.add_column("seat_relay_chains", sa.Column("board_day_seq", sa.Integer, nullable=True))
    op.add_column("seat_relay_chains", sa.Column("dupe_signature", sa.Numeric(8, 4), nullable=True))

    # ============================================================
    # 索引升级(5 个 · plan R.4 + Part 7)
    # 防回归:GIN(JSONB)+ BRIN(time-series)真高效查询
    # ============================================================
    op.create_index(
        "ix_decisions_ff5_exposures_gin",
        "decisions",
        ["ff5_exposures"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_decisions_bias_flags_gin",
        "decisions",
        ["bias_flags"],
        postgresql_using="gin",
    )
    # GIN on varchar 需要 pg_trgm extension · 用复合 btree 替代(更兼容)
    op.create_index(
        "ix_seat_relay_prev_next",
        "seat_relay_chains",
        ["prev_seat_id", "next_seat_id"],
    )
    op.create_index(
        "ix_seat_relay_created_brin",
        "seat_relay_chains",
        ["created_at"],
        postgresql_using="brin",
    )
    op.create_index(
        "ix_decisions_quality_outcome",
        "decisions",
        ["decision_quality_score", "outcome_score"],
    )

    # CHECK 约束(数据完整性)
    op.create_check_constraint(
        "ck_decisions_decision_quality_range",
        "decisions",
        "decision_quality_score IS NULL OR (decision_quality_score >= 1 AND decision_quality_score <= 10)",
    )
    op.create_check_constraint(
        "ck_decisions_outcome_range",
        "decisions",
        "outcome_score IS NULL OR (outcome_score >= 1 AND outcome_score <= 10)",
    )
    op.create_check_constraint(
        "ck_decisions_consensus_range",
        "decisions",
        "consensus_score IS NULL OR (consensus_score >= -10 AND consensus_score <= 10)",
    )
    op.create_check_constraint(
        "ck_decisions_kelly_range",
        "decisions",
        "kelly_fraction IS NULL OR (kelly_fraction >= 0 AND kelly_fraction <= 1)",
    )
    op.create_check_constraint(
        "ck_seat_relay_decay_weight_range",
        "seat_relay_chains",
        "decay_weight IS NULL OR (decay_weight >= 0 AND decay_weight <= 1)",
    )


def downgrade() -> None:
    # CHECK 约束删
    op.drop_constraint("ck_seat_relay_decay_weight_range", "seat_relay_chains")
    op.drop_constraint("ck_decisions_kelly_range", "decisions")
    op.drop_constraint("ck_decisions_consensus_range", "decisions")
    op.drop_constraint("ck_decisions_outcome_range", "decisions")
    op.drop_constraint("ck_decisions_decision_quality_range", "decisions")

    # 索引删
    op.drop_index("ix_decisions_quality_outcome", table_name="decisions")
    op.drop_index("ix_seat_relay_created_brin", table_name="seat_relay_chains")
    op.drop_index("ix_seat_relay_prev_next", table_name="seat_relay_chains")
    op.drop_index("ix_decisions_bias_flags_gin", table_name="decisions")
    op.drop_index("ix_decisions_ff5_exposures_gin", table_name="decisions")

    # seat_relay_chains 4 字段删
    op.drop_column("seat_relay_chains", "dupe_signature")
    op.drop_column("seat_relay_chains", "board_day_seq")
    op.drop_column("seat_relay_chains", "decay_weight")
    op.drop_column("seat_relay_chains", "days_gap")

    # decisions 20 字段删(逆 7 个 Group)
    op.drop_column("decisions", "bias_flags")
    op.drop_column("decisions", "consensus_score")
    op.drop_column("decisions", "contrarian_ratio")
    op.drop_column("decisions", "similar_win_rate")
    op.drop_column("decisions", "similar_cases_count")
    op.drop_column("decisions", "liquidity_factor")
    op.drop_column("decisions", "quality_factor")
    op.drop_column("decisions", "ff5_exposures")
    op.drop_column("decisions", "kelly_leverage_applied")
    op.drop_column("decisions", "kelly_fraction")
    op.drop_column("decisions", "bayes_factor")
    op.drop_column("decisions", "posterior_confidence")
    op.drop_column("decisions", "prior_confidence")
    op.drop_column("decisions", "brinson_sector_pct")
    op.drop_column("decisions", "brinson_timing_pct")
    op.drop_column("decisions", "brinson_stock_pct")
    op.drop_column("decisions", "brinson_allocation_pct")
    op.drop_column("decisions", "analysis_hours")
    op.drop_column("decisions", "outcome_score")
    op.drop_column("decisions", "decision_quality_score")
