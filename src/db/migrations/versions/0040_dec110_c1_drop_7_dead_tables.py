"""DEC-110 C1 · drop 7 张死表(已砍机制遗留 · 北极星升级清理批)

钦定:2026-06-03 ·用户授权北极星升级清理批 C1。
依据:NORTHSTAR_UPGRADE_2026-06-03 PHASE2B §2.1 + PHASE3 C1 · 7 表真核 0 行 + 0 view。

7 死表(prod + test 双库真核 0 行 · 0 view 引用):
  1. rule_engine_logs        — rule_engine 砍(DEC-065/076)
  2. decision_hooks          — Hook 砍(DEC-065)
  3. hook_triggers           — Hook 砍(DEC-065)
  4. daily_recommendations   — DEC-085 改 decisions 出口(FK→funnel_rounds·先 drop)
  5. funnel_rounds           — r4_aggregate 砍(DEC-085)
  6. northbound_flow_history — 北向死(2024-08-19 政策中断)
  7. weekly_reverse_info_log — 0 消费

⚠️ 执行真核推翻方案「0 reader」3 处(§0.7 现实>方案 · 根因4「砍机制不删引用」):
  (A) 4 表(rule_engine_logs/decision_hooks/hook_triggers/weekly_reverse_info_log)是
      mirror_pg_to_duckdb.py MIRROR_TABLES 的活 reader(每日00:30真cron)→ 本批已从
      MIRROR_TABLES 移除 + 改 DEC-075 防回归 test(否则 drop 后 mirror SELECT 报错 exit 4)。
  (B) recommendation_outcomes.recommendation_id(int·全NULL·v8 改 decision_id·DEC-085 0026 注释
      明说"为避免FK暂不drop daily_recommendations")仍 FK→daily_recommendations → 本 migration
      前置 drop 该 FK + drop 该死列(0 活读写·真核 grep recommendation_id 仅 intel_jobs 注释)。
  (C) intel_jobs.py 对 daily_recommendations/recommendation_id 全是注释(DEC-079/085 治本说明)·非活。

铁律33:7 表 + recommendation_outcomes 均无 view(PG view_table_usage 真核 0 命中)· N/A。
铁律11:已读 DEC-065/076/085/075 P0-5a 档案 · 确认死机制 + mirror 残留可回收。

enum 类型保留:card_template_enum / user_feedback_enum 不 drop(仅这 2 死表引用·downgrade 重建
        表需引用·drop 表后成孤儿 type·无害·登记知情)。

先例:stocks_themes 已 0039 drop(DEC-109 Phase6 · 同类死表退役做法)。
downgrade 完整重建 7 表 schema + recommendation_id 列/FK(可逆·镜像 PG 真实 DDL)· 不恢复数据。

详见 docs/decisions/DEC-110-meta-file-northstar-alignment-2026-06-03.md
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 前置(B):解开活表 recommendation_outcomes 对死表 daily_recommendations 的死 FK + 死列
    # recommendation_id 全 NULL · DEC-085 v8 改用 decision_id · 0 活读写(grep 仅注释)
    op.drop_constraint(
        "recommendation_outcomes_recommendation_id_fkey",
        "recommendation_outcomes",
        type_="foreignkey",
    )
    op.drop_column("recommendation_outcomes", "recommendation_id")

    # drop 顺序:先 drop 引用方(daily_recommendations FK→funnel_rounds)再 drop 被引用方
    op.drop_table("daily_recommendations")
    op.drop_table("funnel_rounds")
    op.drop_table("rule_engine_logs")
    op.drop_table("decision_hooks")
    op.drop_table("hook_triggers")
    op.drop_table("northbound_flow_history")
    op.drop_table("weekly_reverse_info_log")


def downgrade() -> None:
    # 可逆:重建 7 表 schema(原生 SQL 镜像 PG 真实 DDL · 不恢复数据)
    # 建表顺序:先建被引用方(funnel_rounds)再建引用方(daily_recommendations)

    # 1. funnel_rounds(被 daily_recommendations FK 引用 · 先建)
    op.execute(
        """
        CREATE TABLE funnel_rounds (
            id SERIAL PRIMARY KEY,
            date date NOT NULL,
            domain text NOT NULL,
            round_id integer NOT NULL,
            task_id varchar(100) NOT NULL,
            status text NOT NULL,
            started_at timestamp,
            completed_at timestamp,
            input_stocks jsonb,
            output_stocks jsonb,
            skills_used jsonb,
            data_sources jsonb,
            context_hash varchar(64),
            error_msg text,
            CONSTRAINT ck_funnel_domain CHECK (domain = ANY (ARRAY['stocks','commodity_futures','lh_pig','tomorrow_opportunity'])),
            CONSTRAINT ck_funnel_round_id CHECK (round_id >= 1 AND round_id <= 4),
            CONSTRAINT ck_funnel_status CHECK (status = ANY (ARRAY['pending','running','completed','failed','timeout'])),
            CONSTRAINT uq_funnel_round UNIQUE (date, domain, round_id)
        )
        """
    )

    # 2. daily_recommendations(FK→funnel_rounds)
    op.execute(
        """
        CREATE TABLE daily_recommendations (
            id SERIAL PRIMARY KEY,
            date date NOT NULL,
            domain text NOT NULL,
            rank integer,
            stock_code varchar(6),
            recommended_price numeric,
            position_pct numeric,
            confidence integer,
            reasons jsonb,
            falsifiable text,
            citations jsonb,
            skills_chain jsonb,
            funnel_round_id integer,
            CONSTRAINT ck_daily_rec_confidence CHECK (confidence IS NULL OR (confidence >= 1 AND confidence <= 10)),
            CONSTRAINT daily_recommendations_funnel_round_id_fkey FOREIGN KEY (funnel_round_id) REFERENCES funnel_rounds(id)
        )
        """
    )

    # 3. rule_engine_logs(引用现存 card_template_enum)
    op.execute(
        """
        CREATE TABLE rule_engine_logs (
            log_id uuid NOT NULL DEFAULT uuid_generate_v4(),
            event_type text NOT NULL,
            matched_rule_id text,
            fallback_triggered boolean NOT NULL DEFAULT false,
            card_template card_template_enum,
            pushed_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT rule_engine_logs_pkey PRIMARY KEY (log_id)
        )
        """
    )
    op.execute("CREATE INDEX idx_rule_engine_matched_rule ON rule_engine_logs (matched_rule_id)")
    op.execute("CREATE INDEX idx_rule_engine_pushed_at ON rule_engine_logs (pushed_at)")

    # 4. decision_hooks(FK→decisions 活表)
    op.execute(
        """
        CREATE TABLE decision_hooks (
            decision_id uuid NOT NULL,
            hook_id text NOT NULL,
            triggered_at timestamptz NOT NULL,
            CONSTRAINT pk_decision_hooks PRIMARY KEY (decision_id, hook_id),
            CONSTRAINT fk_decision_hooks_decisions FOREIGN KEY (decision_id) REFERENCES decisions(decision_id)
        )
        """
    )

    # 5. hook_triggers(引用现存 user_feedback_enum)
    op.execute(
        """
        CREATE TABLE hook_triggers (
            trigger_id uuid NOT NULL DEFAULT uuid_generate_v4(),
            hook_id text NOT NULL,
            triggered_at timestamptz NOT NULL DEFAULT now(),
            stock_code text,
            context jsonb,
            rule_matched text,
            pushed_to_feishu boolean NOT NULL DEFAULT false,
            user_feedback user_feedback_enum,
            CONSTRAINT hook_triggers_pkey PRIMARY KEY (trigger_id)
        )
        """
    )
    op.execute("CREATE INDEX idx_hook_triggers_hook_id ON hook_triggers (hook_id)")
    op.execute("CREATE INDEX idx_hook_triggers_triggered_at ON hook_triggers (triggered_at)")

    # 6. northbound_flow_history
    op.execute(
        """
        CREATE TABLE northbound_flow_history (
            code text NOT NULL,
            snapshot_date date NOT NULL,
            holding_shares bigint,
            holding_value numeric(18,2),
            holding_pct_of_circulation numeric(8,4),
            daily_change_shares bigint,
            daily_change_value numeric(18,2),
            rank_in_hsgt integer,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT northbound_flow_history_pkey PRIMARY KEY (code, snapshot_date)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_northbound_code_date_desc ON northbound_flow_history (code, snapshot_date DESC)"
    )
    op.execute(
        "CREATE INDEX ix_northbound_date_desc ON northbound_flow_history (snapshot_date DESC)"
    )

    # 7. weekly_reverse_info_log(FK→stocks 活表)
    op.execute(
        """
        CREATE TABLE weekly_reverse_info_log (
            log_id uuid NOT NULL DEFAULT uuid_generate_v4(),
            stock_code text NOT NULL,
            week_start date NOT NULL,
            reverse_info text[],
            user_response text,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT weekly_reverse_info_log_pkey PRIMARY KEY (log_id),
            CONSTRAINT fk_weekly_reverse_stocks FOREIGN KEY (stock_code) REFERENCES stocks(code)
        )
        """
    )

    # 8. 重建 recommendation_outcomes.recommendation_id 死列 + FK(指向已重建的 daily_recommendations)
    op.add_column(
        "recommendation_outcomes",
        sa.Column("recommendation_id", sa.Integer, nullable=True),
    )
    op.create_foreign_key(
        "recommendation_outcomes_recommendation_id_fkey",
        "recommendation_outcomes",
        "daily_recommendations",
        ["recommendation_id"],
        ["id"],
    )
