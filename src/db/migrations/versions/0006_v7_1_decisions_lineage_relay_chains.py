"""Phase B 第 0 批 B0-6 · v7.1 R10 整合升级 · decisions 25 新字段 + seat_relay_chains 表

Revision ID: 0006
Revises: 0005
Create Date: 2026-04-29

⚠️ v7.1 R10 钦定(2026-04-29)· 整合多个 R 修订的字段 schema 升级 · 防"凭感觉简化"
重大变更需用户当场拍板 · 不允许凭感觉删除任一字段
历史背景:Phase AA 4 维度审计 + v7.1 36 项修订 + Agent 3 字段整理

整合的 v7.1 R 修订(每字段标 R# 防回归):
- R1+R36 数据时效性 9 层栈 · L9 数据淘汰窗口期(fetched_at / age_seconds / freshness_grade /
  source_chain / data_timeliness_snapshot / data_freshness_layer = 6 字段)
- R3 max drawdown 多档 + 板块硬警示 override(max_drawdown_threshold / override_constraint /
  override_reason = 3 字段)
- R7 LHB 接力链建模(新建 seat_relay_chains 表 · Skill 11/24/68 用)
- R12 决策档案 t60/t120/t250 长尾 + thesis-tracker 9 字段(thesis_statement / pillars / risks /
  catalysts / stop_loss_trigger / update_log / scorecard / actually_executed /
  execution_gap_reason / t60_pnl_pct / t120_pnl_pct / t250_pnl_pct = 12 字段)
- R16 4 档置信度全弹卡(confidence_color = 1 字段 · 4 档:high/medium/low/extreme_low)
- v6 升级(routine_source / hook_source / multi_session_id = 3 字段)

跟 0001-0005 冲突避免(防回归铁律 11):
  ❌ 砍 falsification_conditions:0001 已有 falsification(TEXT) · 复用不重复加
  ❌ 砍 target_price:0001 已有 target_prices(JSONB · 多目标价数组) · 取 first 即可
  ✅ thesis_target_price 等单值合并到 target_prices JSONB(向前兼容)

合计:**25 字段**(decisions)+ **seat_relay_chains 1 表**
索引设计:8 个(2 个 GIN JSONB + 6 个 btree)

留 Phase B 后续批字段(本次不动):
  - R28 intrinsic_value / margin_of_safety_pct(B1-13)
  - R26 moat_score / moat_type(B2-9 · 在 companies/ profile 不在 decisions)
  - R33 benchmark_pnl_diff(B1-15 · Brinson 4 维归因)

红线对齐(防回归):
- 红线 1:无新依赖(纯 alembic + sqlalchemy)
- 红线 2:不加 FK to actions/traders 子表(防 upsert 阻断 · 后续 NOT VALID FK)
- 红线 7:无任何 LLM 调用 · 纯 SQL DDL
- 红线 9:24/7 可跑 · 不写时段判断

详见 docs/master_plan_v2.md 附录 C R1+R3+R7+R12+R16+R36
详见 docs/master_plan_v2.md 第 30 章 第 19 节 B0-6
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ============================================================
    # Group 1 · R12 thesis-tracker 9 字段(决策档案 · Anthropic 借鉴)
    # 防回归:scorecard 含 t60/t120/t250 评估 · update_log 含修订历史
    # ============================================================
    op.add_column("decisions", sa.Column("thesis_statement", sa.Text, nullable=True))
    op.add_column("decisions", sa.Column("pillars", postgresql.JSONB, nullable=True))
    op.add_column("decisions", sa.Column("risks", postgresql.JSONB, nullable=True))
    op.add_column("decisions", sa.Column("catalysts", postgresql.JSONB, nullable=True))
    op.add_column("decisions", sa.Column("stop_loss_trigger", sa.Numeric, nullable=True))
    op.add_column("decisions", sa.Column("update_log", postgresql.JSONB, nullable=True))
    op.add_column("decisions", sa.Column("scorecard", postgresql.JSONB, nullable=True))
    op.add_column(
        "decisions",
        sa.Column("actually_executed", sa.Boolean, nullable=True),
    )
    op.add_column("decisions", sa.Column("execution_gap_reason", sa.Text, nullable=True))

    # ============================================================
    # Group 2 · R12 t60/t120/t250 长尾(R10 整合)
    # 防回归:0001 已有 t1/t5/t20_return + t1/t5/t20_alpha · 这里加长尾不冲突
    # ============================================================
    op.add_column("decisions", sa.Column("t60_pnl_pct", sa.Numeric, nullable=True))
    op.add_column("decisions", sa.Column("t120_pnl_pct", sa.Numeric, nullable=True))
    op.add_column("decisions", sa.Column("t250_pnl_pct", sa.Numeric, nullable=True))

    # ============================================================
    # Group 3 · R1+R36 数据时效性 9 层栈(横切 75 Skill · L9 数据淘汰窗口期)
    # 防回归:每个 Skill 输出顶部强制标 freshness_grade · 月度审计 Skill 47 第 9 项
    # ============================================================
    op.add_column(
        "decisions",
        sa.Column("fetched_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.add_column("decisions", sa.Column("age_seconds", sa.Integer, nullable=True))
    op.add_column(
        "decisions",
        sa.Column("freshness_grade", sa.String(20), nullable=True),
    )
    op.add_column("decisions", sa.Column("source_chain", postgresql.JSONB, nullable=True))
    op.add_column(
        "decisions",
        sa.Column("data_timeliness_snapshot", postgresql.JSONB, nullable=True),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "data_freshness_layer",
            sa.String(8),
            nullable=False,
            server_default="L8",
        ),
    )

    # ============================================================
    # Group 4 · R3+R22 板块硬警示 + Kelly 半凯利软上限 override
    # 防回归:R22 = C 选项用户拍板软上限 25% + override + 月度审计标记
    # ============================================================
    op.add_column(
        "decisions",
        sa.Column(
            "override_constraint",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column("decisions", sa.Column("override_reason", sa.Text, nullable=True))
    op.add_column(
        "decisions",
        sa.Column("max_drawdown_threshold", sa.String(50), nullable=True),
    )

    # ============================================================
    # Group 5 · R16 v7.1 4 档置信度全弹卡(配套 confidence INT 1-10)
    # 防回归:5 类违规第 4 项"低置信度不弹卡" · 全弹卡 · 4 档颜色 hard-code
    # 取值:high(>=8) · medium(5-7) · low(3-4) · extreme_low(1-2)
    # ============================================================
    op.add_column(
        "decisions",
        sa.Column("confidence_color", sa.String(16), nullable=True),
    )

    # ============================================================
    # Group 6 · v6 多源追溯(routine_source / hook_source / multi_session_id)
    # 防回归:决策来源可追溯 · 月度审计按来源分组统计胜率
    # ============================================================
    op.add_column(
        "decisions",
        sa.Column("routine_source", sa.String(50), nullable=True),
    )
    op.add_column(
        "decisions",
        sa.Column("hook_source", sa.String(100), nullable=True),
    )
    op.add_column(
        "decisions",
        sa.Column("multi_session_id", sa.String(100), nullable=True),
    )

    # ============================================================
    # Group 7 · 索引(8 个 · btree + GIN)
    # ============================================================
    op.create_index("idx_decisions_freshness_grade", "decisions", ["freshness_grade"])
    op.create_index("idx_decisions_data_freshness_layer", "decisions", ["data_freshness_layer"])
    op.create_index(
        "idx_decisions_override_constraint",
        "decisions",
        ["override_constraint"],
        postgresql_where=sa.text("override_constraint = true"),
    )
    op.create_index("idx_decisions_routine_source", "decisions", ["routine_source"])
    op.create_index(
        "idx_decisions_data_timeliness_snapshot",
        "decisions",
        ["data_timeliness_snapshot"],
        postgresql_using="gin",
    )
    op.create_index(
        "idx_decisions_source_chain",
        "decisions",
        ["source_chain"],
        postgresql_using="gin",
    )

    # ============================================================
    # Group 8 · seat_relay_chains 表(R7 LHB 接力链建模)
    # 防回归:Skill 11/24/68 用 · auto_profile.md 周汇总数据基础
    # 不加 FK to seats/traders/actions(红线 2 + 防 backfill 阻断)
    # ============================================================
    op.create_table(
        "seat_relay_chains",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("stock_code", sa.String(10), nullable=False),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("seat_in", sa.String(200), nullable=False),
        sa.Column("seat_out", sa.String(200), nullable=False),
        sa.Column("amount_in", sa.BigInteger, nullable=True),
        sa.Column("amount_out", sa.BigInteger, nullable=True),
        sa.Column("net_amount", sa.BigInteger, nullable=True),
        # relay / coupling / dupe(接力 / 抱团 / 对倒)
        sa.Column("relay_type", sa.String(20), nullable=True),
        sa.Column(
            "confidence",
            sa.Numeric(3, 2),
            sa.CheckConstraint(
                "confidence IS NULL OR confidence BETWEEN 0 AND 1",
                name="ck_seat_relay_confidence",
            ),
            nullable=True,
        ),
        sa.Column("chain_depth", sa.Integer, nullable=True),
        sa.Column("chain_position", sa.Integer, nullable=True),
        sa.Column("prev_seat_id", sa.String(200), nullable=True),
        sa.Column("next_seat_id", sa.String(200), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "idx_relay_chains_stock_date",
        "seat_relay_chains",
        ["stock_code", "trade_date"],
    )
    op.create_index("idx_relay_chains_seat_in", "seat_relay_chains", ["seat_in"])
    op.create_index("idx_relay_chains_relay_type", "seat_relay_chains", ["relay_type"])


def downgrade() -> None:
    # === Group 8 · seat_relay_chains 表(反向) ===
    op.drop_index("idx_relay_chains_relay_type", table_name="seat_relay_chains")
    op.drop_index("idx_relay_chains_seat_in", table_name="seat_relay_chains")
    op.drop_index("idx_relay_chains_stock_date", table_name="seat_relay_chains")
    op.drop_table("seat_relay_chains")

    # === Group 7 · 索引(反向) ===
    op.drop_index("idx_decisions_source_chain", table_name="decisions")
    op.drop_index("idx_decisions_data_timeliness_snapshot", table_name="decisions")
    op.drop_index("idx_decisions_routine_source", table_name="decisions")
    op.drop_index("idx_decisions_override_constraint", table_name="decisions")
    op.drop_index("idx_decisions_data_freshness_layer", table_name="decisions")
    op.drop_index("idx_decisions_freshness_grade", table_name="decisions")

    # === Group 6 · v6 多源追溯(反向) ===
    op.drop_column("decisions", "multi_session_id")
    op.drop_column("decisions", "hook_source")
    op.drop_column("decisions", "routine_source")

    # === Group 5 · R16 4 档置信度(反向) ===
    op.drop_column("decisions", "confidence_color")

    # === Group 4 · R3+R22 override(反向) ===
    op.drop_column("decisions", "max_drawdown_threshold")
    op.drop_column("decisions", "override_reason")
    op.drop_column("decisions", "override_constraint")

    # === Group 3 · R1+R36 数据时效性 9 层栈(反向) ===
    op.drop_column("decisions", "data_freshness_layer")
    op.drop_column("decisions", "data_timeliness_snapshot")
    op.drop_column("decisions", "source_chain")
    op.drop_column("decisions", "freshness_grade")
    op.drop_column("decisions", "age_seconds")
    op.drop_column("decisions", "fetched_at")

    # === Group 2 · R12 t60/t120/t250 长尾(反向) ===
    op.drop_column("decisions", "t250_pnl_pct")
    op.drop_column("decisions", "t120_pnl_pct")
    op.drop_column("decisions", "t60_pnl_pct")

    # === Group 1 · R12 thesis-tracker 9 字段(反向) ===
    op.drop_column("decisions", "execution_gap_reason")
    op.drop_column("decisions", "actually_executed")
    op.drop_column("decisions", "scorecard")
    op.drop_column("decisions", "update_log")
    op.drop_column("decisions", "stop_loss_trigger")
    op.drop_column("decisions", "catalysts")
    op.drop_column("decisions", "risks")
    op.drop_column("decisions", "pillars")
    op.drop_column("decisions", "thesis_statement")
