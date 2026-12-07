"""DEC-150 · 盘中催化打板分支 Step B:校准分账(model_calibration account 维度)+ candidate_source 枚举扩 11

Revision ID: 0087
Revises: 0086
Create Date: 2026-06-24

⚠️ DEC-150 钦定(2026-06-24 · 用户拍板 PB1/PB2/PB3 + 使命扩写 DEC-149)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-150-intraday-catalyst-dazban-branch-2026-06-24.md
   + docs/proposals/intraday-catalyst-branch-execution-plan.md §9 B

## 为什么(根因 · 反懦弱)

打板 = 独立 100 万 sleeve(account_id='intraday_catalyst' · DEC-132 capital-aware)· t1 轨盘中实操。
若打板决策(source='scheduled_task' · holding_horizon='t1')与主仓【共用】 model_calibration:
- 打板快进快出的 t1 结果会【污染】主仓 by_horizon['t1'] 校准;
- 且打板会【反过来继承】主仓 t1 校准 —— 若主仓 t1 记录差 → 把打板 EV 压到负 → 系统又变懦弱
  (正是 DEC-150 要治的"抓到凶猛标的却不敢买"的病 · 用户 2026-06-24 钦定不能优化回去)。
治本:model_calibration 加 account_id 维度 · 每个 system-managed 账户【各算各的】 by_horizon ·
打板读自己的轨(冷启动 null → 0.50 中性先验 → EV>0 → 敢打 · DEC-134/139 不设硬下限)。

## 改动(本 migration = expand · 配套代码同批原子部署 · 铁律35)

1. model_calibration 加 account_id(NOT NULL default 'main' · 存量行回填 main)· PK (date) → (date, account_id)。
   - compute 缓存表 · 无 view 依赖 → 不触铁律33(铁律33 只管 ADD COLUMN 到【带 view】的表)。
   - 无 FK(同 risk_circuit_breaker_state · compute 表不与 accounts 硬耦合 · 账户增删不阻塞校准写)。
   - ⚠️ PK 改造对【运行中代码】非向后兼容(旧 _upsert ON CONFLICT(date) 撞新复合 PK)→ 必须与
     intel_jobs._aggregate/_upsert/job_outcome_review + query_calibration + record_decision._compute_ev_advisory
     同批部署 + scheduler/app 重启(铁律35 原子部署单元)。
2. ck_decisions_candidate_source CHECK 10 → 11(加 'intraday_catalyst' · 打板候选/决策 lineage)。
   - 五层对齐(同批改):record_decision.CandidateSourceLiteral + candidate_pool._VALID_SOURCES +
     decisions.VALID_CANDIDATE_SOURCES_V1 + holdings_read.CandidateSourceLiteral · test_candidate_source_alignment 守护。
   - CHECK 非列变更 → decisions 3 view【不需】 refresh(铁律33 只管 ADD COLUMN)。

## 不做(本 migration · 归后续步)

- accounts seed 'intraday_catalyst' + 100 万 funding → Step F(子账户创建)。
- risk_circuit_breaker_state account 维度 → Step F(与 funnel writer/reader 同批原子 · 铁律35)。
- decision_winrate_strata 不加 account 列:打板 EV 不读 strata(EV 读 model_calibration by_horizon)·
  winrate_strata.py _FETCH_SQL 加 `AND d.account_id='main'` 即排除打板污染主仓 edge · 打板无 strata reader。

## 真核现状(动手前 · live PG 2026-06-24)

head=0086 · model_calibration PK=(date) 单列无 account_id · ck_decisions_candidate_source=10 值 · accounts 仅 main。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0087"
down_revision: str | Sequence[str] | None = "0086"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECK_NAME = "ck_decisions_candidate_source"
# 11 值 · 五层对齐(record_decision.CandidateSourceLiteral + candidate_pool._VALID_SOURCES
# + decisions.VALID_CANDIDATE_SOURCES_V1 + holdings_read.CandidateSourceLiteral + 本 PG CHECK
# · test_candidate_source_alignment 守护)
_SOURCES_11 = (
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    "r1_early",
    "sunday_briefing",
    "narrative_radar",
    "earnings_pivot",
    "industry_chain",
    "leader_channel",
    "intraday_catalyst",  # DEC-150 · 盘中催化打板候选/决策来源
)
_SOURCES_10 = _SOURCES_11[:-1]


def _check_sql(sources: tuple[str, ...]) -> str:
    vals = ", ".join(f"'{s}'" for s in sources)
    return (
        f"ALTER TABLE decisions ADD CONSTRAINT {_CHECK_NAME} "
        f"CHECK (candidate_source IS NULL OR candidate_source IN ({vals}))"
    )


def upgrade() -> None:
    # ===== 1 · model_calibration 加 account_id + 复合 PK(分账校准 · 反懦弱核心)=====
    op.add_column(
        "model_calibration",
        sa.Column("account_id", sa.Text, nullable=False, server_default=sa.text("'main'")),
    )
    # 存量行回填 main(server_default 已兜底 · 防御性显式 UPDATE)
    op.execute("UPDATE model_calibration SET account_id = 'main' WHERE account_id IS NULL")
    op.execute("ALTER TABLE model_calibration DROP CONSTRAINT IF EXISTS model_calibration_pkey")
    op.create_primary_key("model_calibration_pkey", "model_calibration", ["date", "account_id"])

    # ===== 2 · ck_decisions_candidate_source 10 → 11(+ intraday_catalyst)=====
    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    op.execute(_check_sql(_SOURCES_11))


def downgrade() -> None:
    # 逆序:CHECK 11 → 10 · model_calibration PK 复原 (date)
    op.execute(f"ALTER TABLE decisions DROP CONSTRAINT IF EXISTS {_CHECK_NAME}")
    op.execute(_check_sql(_SOURCES_10))

    op.execute("ALTER TABLE model_calibration DROP CONSTRAINT IF EXISTS model_calibration_pkey")
    # 单列 PK 复原前去重:同 date 多 account 行会阻止单列 PK · downgrade = 回退打板前(仅留 main)
    # ⚠️ 非 main 账户校准行数据不可逆丢失(回退打板分支语义 · 同 0078 override 复原注释)
    op.execute("DELETE FROM model_calibration WHERE account_id <> 'main'")
    op.create_primary_key("model_calibration_pkey", "model_calibration", ["date"])
    op.drop_column("model_calibration", "account_id")
