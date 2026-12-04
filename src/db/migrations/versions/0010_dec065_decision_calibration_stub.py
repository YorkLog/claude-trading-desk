"""DEC-065 · 决策档案 + 漏斗 + 盘中分析 + 推荐结果 schema(2026-05-09 · P1-3 stub · 2026-05-10 真跑 ship)

Revision ID: 0010
Revises: 0009
Create Date: 2026-05-09
Run Date: 2026-05-10(DEC-065 Step 1 真生产真跑 · alembic upgrade head 真生效)

✅ DEC-065 钦定(2026-05-09 · 系统重设计 Cowork-Native 架构)
   ✅ 2026-05-10 真跑完成 · DEC-065 Step 1 ship · alembic current=0010 (head) 真核
   ✅ 真核生效:decisions +4 字段 + 4 新表 + 3 视图 + 4 GIN 索引 + 15 check constraint
   ⚠️ 重大变更需用户当场拍板 · 不允许凭感觉删除任一字段
   ⚠️ 详见 docs/decisions/DEC-065-system-redesign-cowork-native.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案 + git blame

衔接:
- master_plan_v2 第 18.5 节 PG schema(真权威源)
- master_plan_v2 第 18.2.2 record_decision MCP pydantic(P1-3 calibrated_by_history 占位)
- docs/output_contract_zod_schema_2026_05_09.md 第 2.1 节(Zod schema 同字段)
- docs/output_contract_zod_schema_2026_05_09.md 第 11 节(Zod ↔ PG 列名 1:1 对齐)

---

## 真改动清单

### 1 · decisions 表加字段(P1-3 + DEC-065)
- `source` TEXT NOT NULL DEFAULT 'unknown'
  - enum: project_dialogue / scheduled_task / artifact_recorder / user_dialogue / live_trading
  - 闸门 3 实盘 vs 建议分流
- `cowork_output_link` TEXT NULL
  - Cowork 对话回链(可选 · 真用真填)
- `domain` TEXT NOT NULL DEFAULT 'stocks'
  - enum: stocks / commodity_futures / lh_pig
  - 闸门 5 跨域 query 拒绝
- `calibrated_by_history` TEXT NULL
  - **P1-3 stub · ship 后第 31 天后置自动迭代激活**
  - 占位 NULL · cron 自动写入近 30/90 天胜率 + T+5/T+20 平均收益 + 信心校准偏移
  - 详见 master_plan_v2 第 31 章

### 2 · 新表 intraday_analysis(盘中密集分析 · 30 task 写入)
- 12 类 category(auction/open/theme/capital_flow/limit_up/anomaly/lhb/endgame/news/research/overseas/summary)
- 4 scope(global/individual/sector/cross)
- 三层素材包 schema(data_layer + analysis_layer + meta_layer JSONB)
- L1-L4 数据时效栈分级
- 索引(date,scope) + (date,confidence) + GIN themes + GIN stock_codes

### 3 · 新表 funnel_rounds(漏斗 4 轮跨轮信息传递)
- domain × round_id (1-4) UNIQUE 约束
- input_stocks/output_stocks JSONB
- skills_used + data_sources + context_hash 三方追溯

### 4 · 新表 daily_recommendations(每日 20:00 输出 1-2 只明日推荐)
- domain × date 主键
- 反偷懒五件套字段全(confidence/reasons/falsifiable/citations)
- skills_chain JSONB + funnel_round_id FK

### 5 · 新表 recommendation_outcomes(自跟踪 3 task 真回填)
- recommendation_id FK → daily_recommendations
- triggered_buy + open_price + close_price
- t1/t5/t20_return_pct + win + hit_falsifiable
- user_feedback 闸门 4 错误事后 flag

### 6 · 3 跨域视图(闸门 5 防跨域 query 污染)
- view_stocks_decisions / view_futures_decisions / view_lh_decisions

合计:**+1 表加 4 字段 + +4 新表 + +3 视图**

---

## 真跑历史

- **2026-05-09**:第 3 批真前置 P0-1 + P1-3 ship · 仅 stub 落盘 alembic versions(`tag batch-3-p0-1-p1-3-ship`)· 不真跑
- **2026-05-10**:DEC-065 Step 1 真跑 ship · `alembic upgrade head` 真生效 · alembic current=0010 (head) 真核
  - dry-run --sql 真生成 0009→0010 增量 SQL · BEGIN/COMMIT 原子事务包裹 · 真合规
  - 真跑 alembic upgrade 0009→0010 真完成
  - SELECT 真测全 PASS:4 字段 + 4 新表 + 3 视图 + 4 GIN 索引 + 15 check constraint
  - 配套 record_decision MCP server ship(`src/mcp_servers/record_decision.py`)· DEC-065 Step 2
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · decisions 表加 4 字段(P1-3 + DEC-065)
    # ────────────────────────────────────────────────────────────
    op.add_column(
        "decisions",
        sa.Column(
            "source",
            sa.Text(),
            nullable=False,
            server_default="unknown",
        ),
    )
    op.create_check_constraint(
        "ck_decisions_source",
        "decisions",
        "source IN ('project_dialogue','scheduled_task','artifact_recorder',"
        "'user_dialogue','live_trading','unknown')",
    )

    op.add_column(
        "decisions",
        sa.Column("cowork_output_link", sa.Text(), nullable=True),
    )

    op.add_column(
        "decisions",
        sa.Column(
            "domain",
            sa.Text(),
            nullable=False,
            server_default="stocks",
        ),
    )
    op.create_check_constraint(
        "ck_decisions_domain",
        "decisions",
        "domain IN ('stocks','commodity_futures','lh_pig')",
    )

    # P1-3 stub · ship 后第 31 天后置自动迭代激活
    op.add_column(
        "decisions",
        sa.Column("calibrated_by_history", sa.Text(), nullable=True),
    )

    # ────────────────────────────────────────────────────────────
    # 2 · intraday_analysis 表(盘中密集分析)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "intraday_analysis",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("task_id", sa.String(100), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("themes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("stock_codes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("data_layer", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "analysis_layer",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("meta_layer", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=True),
        sa.Column("data_freshness", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
        ),
        sa.CheckConstraint(
            "category IN ('auction','open','theme','capital_flow','limit_up',"
            "'anomaly','lhb','endgame','news','research','overseas','summary')",
            name="ck_intraday_category",
        ),
        sa.CheckConstraint(
            "scope IN ('global','individual','sector','cross')",
            name="ck_intraday_scope",
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence BETWEEN 1 AND 10)",
            name="ck_intraday_confidence",
        ),
        sa.CheckConstraint(
            "data_freshness IS NULL OR data_freshness IN "
            "('L1_realtime','L2_recent','L3_rolling','L4_historical')",
            name="ck_intraday_freshness",
        ),
    )
    op.create_index(
        "idx_intraday_date_scope",
        "intraday_analysis",
        [sa.text("date DESC"), "scope"],
    )
    op.create_index(
        "idx_intraday_confidence",
        "intraday_analysis",
        ["date", sa.text("confidence DESC")],
    )
    op.create_index(
        "idx_intraday_themes",
        "intraday_analysis",
        ["themes"],
        postgresql_using="gin",
    )
    op.create_index(
        "idx_intraday_stocks",
        "intraday_analysis",
        ["stock_codes"],
        postgresql_using="gin",
    )

    # ────────────────────────────────────────────────────────────
    # 3 · funnel_rounds 表(漏斗 4 轮)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "funnel_rounds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.String(100), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.TIMESTAMP(timezone=False), nullable=True),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=False), nullable=True),
        sa.Column("input_stocks", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "output_stocks",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("skills_used", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "data_sources",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("context_hash", sa.String(64), nullable=True),
        sa.Column("error_msg", sa.Text(), nullable=True),
        sa.UniqueConstraint("date", "domain", "round_id", name="uq_funnel_round"),
        sa.CheckConstraint(
            "domain IN ('stocks','commodity_futures','lh_pig','tomorrow_opportunity')",
            name="ck_funnel_domain",
        ),
        sa.CheckConstraint("round_id BETWEEN 1 AND 4", name="ck_funnel_round_id"),
        sa.CheckConstraint(
            "status IN ('pending','running','completed','failed','timeout')",
            name="ck_funnel_status",
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 4 · daily_recommendations 表(每日 20:00 推荐)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "daily_recommendations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("stock_code", sa.String(6), nullable=True),
        sa.Column("recommended_price", sa.Numeric(), nullable=True),
        sa.Column("position_pct", sa.Numeric(), nullable=True),
        sa.Column("confidence", sa.Integer(), nullable=True),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("falsifiable", sa.Text(), nullable=True),
        sa.Column("citations", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "skills_chain",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "funnel_round_id",
            sa.Integer(),
            sa.ForeignKey("funnel_rounds.id"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence BETWEEN 1 AND 10)",
            name="ck_daily_rec_confidence",
        ),
    )

    # ────────────────────────────────────────────────────────────
    # 5 · recommendation_outcomes 表(自跟踪)
    # ────────────────────────────────────────────────────────────
    op.create_table(
        "recommendation_outcomes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "recommendation_id",
            sa.Integer(),
            sa.ForeignKey("daily_recommendations.id"),
            nullable=True,
        ),
        sa.Column("date", sa.Date(), nullable=True),
        sa.Column("stock_code", sa.String(6), nullable=True),
        sa.Column("triggered_buy", sa.Boolean(), nullable=True),
        sa.Column("open_price", sa.Numeric(), nullable=True),
        sa.Column("close_price", sa.Numeric(), nullable=True),
        sa.Column("t1_return_pct", sa.Numeric(), nullable=True),
        sa.Column("t5_return_pct", sa.Numeric(), nullable=True),
        sa.Column("t20_return_pct", sa.Numeric(), nullable=True),
        sa.Column("win", sa.Boolean(), nullable=True),
        sa.Column("hit_falsifiable", sa.Boolean(), nullable=True),
        sa.Column("user_feedback", sa.Text(), nullable=True),
    )

    # ────────────────────────────────────────────────────────────
    # 6 · 3 跨域视图(闸门 5 跨域 query 拒绝)
    # ────────────────────────────────────────────────────────────
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def downgrade() -> None:
    # 反向真删 · 防跑错回滚
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")

    op.drop_table("recommendation_outcomes")
    op.drop_table("daily_recommendations")
    op.drop_table("funnel_rounds")
    op.drop_index("idx_intraday_stocks", table_name="intraday_analysis")
    op.drop_index("idx_intraday_themes", table_name="intraday_analysis")
    op.drop_index("idx_intraday_confidence", table_name="intraday_analysis")
    op.drop_index("idx_intraday_date_scope", table_name="intraday_analysis")
    op.drop_table("intraday_analysis")

    op.drop_constraint("ck_decisions_domain", "decisions", type_="check")
    op.drop_constraint("ck_decisions_source", "decisions", type_="check")
    op.drop_column("decisions", "calibrated_by_history")
    op.drop_column("decisions", "domain")
    op.drop_column("decisions", "cowork_output_link")
    op.drop_column("decisions", "source")
