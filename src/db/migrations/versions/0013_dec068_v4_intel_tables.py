"""DEC-068 · Cowork v4 数据/决策解耦架构 PG schema(2026-05-15 · Batch 1 Step 1.1 ship)

Revision ID: 0013
Revises: 0012
Create Date: 2026-05-15

✅ DEC-068 钦定(2026-05-14 · Cowork v4 重新设计 + 板块约束取消)
   ⚠️ 重大变更需用户当场拍板 · 不允许凭感觉删除任一字段
   ⚠️ 详见 docs/decisions/DEC-068-cowork-tasks-v4-redesign-2026-05-14.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案 + git blame

衔接:
- DEC-068 第 4 章决策质量提升设计(daily_regime / outcome_review / pattern_analogy)
- DEC-068 第 6 章 Batch 1 ship plan
- 0010 既有 intraday_analysis 表 + 4 档 freshness(本次方案 A 完全替换为 9 档)
- record_intraday_analysis MCP 第 79-84 行 DataFreshnessLiteral 同步改 9 档(下一 commit)

---

## 真改动清单

### 1 · intraday_analysis · freshness enum 4 档 → 9 档(方案 A 完全替换)

用户 2026-05-15 当场拍板方案 A · 73 行历史数据迁移映射:
- L1_realtime (63 行) → L1
- L2_recent (9 行)   → L2_recent(不变)
- L3_rolling (0 行)  → 无数据
- L4_historical (1 行) → L9_historical

操作顺序:
1. DROP 旧 check constraint(必须先 DROP · 否则 UPDATE 违反 check)
2. UPDATE 旧值 → 新值
3. ADD 新 9 档 check constraint

新 9 档:
- L1            实时(分钟级 · 当日生效)
- L2_recent     近期(小时级 · 最近 1-3 日)
- L3_today      今日(日级)
- L4_yesterday  昨日
- L5_week       本周
- L6_month      本月
- L7_quarter    本季
- L8_year       本年
- L9_historical 历史(已结束 · 跨年)

### 2 · intraday_analysis 加 source_type 字段(区分采集方式)

source_type VARCHAR(20) NOT NULL DEFAULT 'llm_analysis'
enum:
- local_fetch   12 fetch job(纯 akshare API · 0 LLM)
- llm_analysis  20 LLM task 写盘中分析(默认 · 兼容历史 73 行)
- llm_decision  决策类 task 写

### 3 · 加 2 索引(支持 query MCP 高频过滤)

- idx_intraday_analysis_freshness  ON intraday_analysis (data_freshness)
- idx_intraday_analysis_source_type ON intraday_analysis (source_type)

### 4 · 新表 daily_regime(regime_check 每天 6:00 写)

date PK + regime(6 enum)+ confidence(1-10)+ analogies JSONB + reasons JSONB + computed_at
全 LLM task 必读 · 解决"R2 牛市 / R3 震荡 / evening 熊市"不一致问题

### 5 · 新表 model_calibration(outcome_review 每天 6:30 写)

date PK + 4 胜率字段 + by_theme JSONB + by_action_type JSONB + sample_n + lookback_days(20)+ computed_at
evening_recommendation 必读 · 自我校准信心

### 6 · 新表 daily_analogy(pattern_analogy_precompute 每天 18:00 写)

date PK + analogies JSONB(top 5 [{historical_date, similarity_score, t5_pct, t20_pct, themes}])+ computed_at
evening_recommendation 必读 · GATE 3 历史对照

---

## 真跑历史

- **2026-05-15 待跑**:Batch 1 Step 1.1 ship · alembic upgrade head 真生效
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


# ────────────────────────────────────────────────────────────
# 9 档 freshness enum(DEC-068 钦定)+ 3 档 source_type
# ────────────────────────────────────────────────────────────

NEW_FRESHNESS_VALUES = (
    "L1",
    "L2_recent",
    "L3_today",
    "L4_yesterday",
    "L5_week",
    "L6_month",
    "L7_quarter",
    "L8_year",
    "L9_historical",
)

OLD_FRESHNESS_VALUES = (
    "L1_realtime",
    "L2_recent",
    "L3_rolling",
    "L4_historical",
)

SOURCE_TYPE_VALUES = ("local_fetch", "llm_analysis", "llm_decision")

REGIME_VALUES = (
    "early_bull",
    "main_rise",
    "top",
    "correction",
    "late_bear",
    "oscillation",
)


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · intraday_analysis · freshness enum 4 档 → 9 档(方案 A 完全替换)
    # ────────────────────────────────────────────────────────────
    # 1.1 DROP 旧 check(必须先 DROP · 否则 UPDATE 违反 check)
    op.drop_constraint("ck_intraday_freshness", "intraday_analysis", type_="check")

    # 1.2 UPDATE 旧值 → 新值(73 行真实数据迁移)
    op.execute(
        "UPDATE intraday_analysis SET data_freshness = 'L1' WHERE data_freshness = 'L1_realtime'"
    )
    # L2_recent 不变 · 不需 UPDATE
    op.execute(
        "UPDATE intraday_analysis SET data_freshness = 'L3_today' "
        "WHERE data_freshness = 'L3_rolling'"
    )
    op.execute(
        "UPDATE intraday_analysis SET data_freshness = 'L9_historical' "
        "WHERE data_freshness = 'L4_historical'"
    )

    # 1.3 ADD 新 9 档 check
    new_fresh_in = ",".join(f"'{v}'" for v in NEW_FRESHNESS_VALUES)
    op.create_check_constraint(
        "ck_intraday_freshness",
        "intraday_analysis",
        f"data_freshness IS NULL OR data_freshness IN ({new_fresh_in})",
    )

    # ────────────────────────────────────────────────────────────
    # 2 · intraday_analysis · 加 source_type 字段
    # ────────────────────────────────────────────────────────────
    op.add_column(
        "intraday_analysis",
        sa.Column(
            "source_type",
            sa.String(length=20),
            nullable=False,
            server_default="llm_analysis",
        ),
    )
    src_in = ",".join(f"'{v}'" for v in SOURCE_TYPE_VALUES)
    op.create_check_constraint(
        "ck_intraday_source_type",
        "intraday_analysis",
        f"source_type IN ({src_in})",
    )

    # ────────────────────────────────────────────────────────────
    # 3 · 加 2 索引(支持 query MCP 高频过滤)
    # ────────────────────────────────────────────────────────────
    op.create_index(
        "idx_intraday_analysis_freshness",
        "intraday_analysis",
        ["data_freshness"],
    )
    op.create_index(
        "idx_intraday_analysis_source_type",
        "intraday_analysis",
        ["source_type"],
    )

    # ────────────────────────────────────────────────────────────
    # 4 · 新表 daily_regime(regime_check 6:00 写)
    # ────────────────────────────────────────────────────────────
    regime_in = ",".join(f"'{v}'" for v in REGIME_VALUES)
    op.create_table(
        "daily_regime",
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("regime", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=False),
        sa.Column("analogies", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"regime IN ({regime_in})",
            name="ck_daily_regime_value",
        ),
        sa.CheckConstraint(
            "confidence BETWEEN 1 AND 10",
            name="ck_daily_regime_confidence",
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 5 · 新表 model_calibration(outcome_review 6:30 写)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "model_calibration",
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("overall_winrate_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("overall_hit_falsifiable_pct", sa.Numeric(5, 2), nullable=True),
        sa.Column("confidence_calibration", sa.Numeric(5, 2), nullable=True),
        sa.Column("by_theme", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("by_action_type", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("sample_n", sa.Integer(), nullable=False),
        sa.Column(
            "lookback_days",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("20"),
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sample_n >= 0",
            name="ck_model_calib_sample_n",
        ),
        sa.CheckConstraint(
            "lookback_days > 0",
            name="ck_model_calib_lookback",
        ),
        sa.CheckConstraint(
            "overall_winrate_pct IS NULL OR (overall_winrate_pct BETWEEN 0 AND 100)",
            name="ck_model_calib_winrate",
        ),
        sa.CheckConstraint(
            "overall_hit_falsifiable_pct IS NULL "
            "OR (overall_hit_falsifiable_pct BETWEEN 0 AND 100)",
            name="ck_model_calib_hit_falsifiable",
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 6 · 新表 daily_analogy(pattern_analogy_precompute 18:00 写)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "daily_analogy",
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column(
            "analogies",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    # 反向真删 · 顺序跟 upgrade 反向 · 防 FK / check 顺序错位
    # ────────────────────────────────────────────────────────────
    # 6 · drop daily_analogy
    op.drop_table("daily_analogy")

    # 5 · drop model_calibration
    op.drop_table("model_calibration")

    # 4 · drop daily_regime
    op.drop_table("daily_regime")

    # 3 · drop 2 索引
    op.drop_index(
        "idx_intraday_analysis_source_type",
        table_name="intraday_analysis",
    )
    op.drop_index(
        "idx_intraday_analysis_freshness",
        table_name="intraday_analysis",
    )

    # 2 · drop source_type 字段 + check
    op.drop_constraint("ck_intraday_source_type", "intraday_analysis", type_="check")
    op.drop_column("intraday_analysis", "source_type")

    # 1 · 反向 freshness enum 9 档 → 4 档
    # 1.3 DROP 新 9 档 check
    op.drop_constraint("ck_intraday_freshness", "intraday_analysis", type_="check")

    # 1.2 反向 UPDATE 新值 → 旧值(防数据落到 4 档之外)
    op.execute(
        "UPDATE intraday_analysis SET data_freshness = 'L1_realtime' WHERE data_freshness = 'L1'"
    )
    op.execute(
        "UPDATE intraday_analysis SET data_freshness = 'L3_rolling' "
        "WHERE data_freshness = 'L3_today'"
    )
    op.execute(
        "UPDATE intraday_analysis SET data_freshness = 'L4_historical' "
        "WHERE data_freshness = 'L9_historical'"
    )
    # 新增 4 个值(L4_yesterday / L5_week / L6_month / L7_quarter / L8_year)
    # 在 0013 期间不可能存在(因为 upgrade 后才允许)· downgrade 不需处理
    # 但防御:若有(被人手动 INSERT)· 强制 NULL
    op.execute(
        "UPDATE intraday_analysis SET data_freshness = NULL "
        "WHERE data_freshness IN "
        "('L4_yesterday','L5_week','L6_month','L7_quarter','L8_year')"
    )

    # 1.1 ADD 旧 4 档 check
    old_fresh_in = ",".join(f"'{v}'" for v in OLD_FRESHNESS_VALUES)
    op.create_check_constraint(
        "ck_intraday_freshness",
        "intraday_analysis",
        f"data_freshness IS NULL OR data_freshness IN ({old_fresh_in})",
    )
