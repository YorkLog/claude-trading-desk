"""审计 I 组 · contract DROP stocks 8 衍生列 + 3 check + 1 index(stocks_derived ETL 退役)

Revision ID: 0084
Revises: 0083
Create Date: 2026-06-17

⚠️ 全系统审计 I 组钦定(2026-06-17 · 用户拍板"每周空转 ETL ... 清理")· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/FULL_SYSTEM_AUDIT_2026-06-17_REPORT.md §7② + docs/proposals/AUDIT_FIX_EXECUTION_PLAN_2026-06-17.md I 组
   + .claude/rules/development.md 铁律 33(refresh view)/ 铁律 35(expand/contract)

## 为什么(审计 §7② · stocks_derived ETL 全链冗余-已替代)

stocks 8 业务衍生列(0012 v L-01 加 · framework + 1 字段 demo)从未全量 ship:
- ETL pipeline 仅 demo `consecutive_loss_years`(5213 行全填)· rest 7 列恒 NULL(2026-06-17 真库 probe 实证)。
- R1 物理筛(funnel_jobs.py)早已改读 `daily_quotes` / `early_footprint` **现算**等价信号
  (avg_daily_amount_yi / combined_signal_score 等都是 CTE 别名 · 非 SELECT stocks.<列>)。
- 全仓 grep 坐实 **0 live reader** 读 stocks.{8 列}(funnel_jobs.py:216 已"诚实登记"consecutive_loss_years
  为未落地项)· `user_special_request`(人工标·走前台)在本 Cowork-native 系统 0 行(无前台 UI)。
- 步1(本 migration 同批 commit)已删 src/etl/stocks_derived.py + src/scheduler/etl_jobs.py
  + scripts/scheduler/main.py 的 etl_jobs import + tests → **停写代码已删**。

## 铁律35 expand/contract(本 = contract 段)

DROP 列前坐实「已无运行中代码写/读这 8 列」:
- writer = stocks_derived ETL(本批已删模块 + 摘 main.py import)· scheduler 重启后无 job 写。
- reader = 0(全仓 grep + R1 现算 · 真库 probe)。
- 部署序:步1 代码删 commit → pm2 重启 scheduler(停写 live)→ **再** alembic upgrade 0084(本步)。
  测试库(china_invest_test)无运行中写 · 可随时升。

## 铁律33(带 view 表 DROP COLUMN 必同 migration refresh view)

stocks 表 **0 view 依赖**(2026-06-17 真库 pg_depend probe 实证:`views depending on stocks = []`)
→ 无 view 需 refresh · 铁律 33 由"无依赖"满足。

## 0 MCP reader → 无需 Cowork app 重启(区别 0078/0083)

这 8 列 0 个 MCP server SELECT(全仓 grep)· 故 contract DROP 不需 Cowork app 重启
(不同于 decisions 列被 record_decision INSERT)· 仅 scheduler 重启即足(审计 I 组列为批1 用户零动作)。

downgrade 完整可逆(= 0012 upgrade 原样还原 8 列 + 3 check + 1 partial index)。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0084"
down_revision: str | Sequence[str] | None = "0083"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 8 衍生列(DROP 顺序与 0012 add 顺序相反 · 对称)
_DERIVED_COLS: tuple[str, ...] = (
    "consecutive_red_label_days",
    "goodwill_to_equity",
    "debt_ratio",
    "avg_turnover_rate",
    "avg_daily_amount_yi",
    "user_special_request",
    "consecutive_loss_years",
    "combined_signal_score",
)


def upgrade() -> None:
    """contract · DROP 8 衍生列 + 3 check + 1 partial index(= 0012 downgrade)。"""
    # 1 · DROP partial index(combined_signal_score · 0012 建)
    op.drop_index("ix_stocks_combined_signal_score", table_name="stocks")
    # 2 · DROP 3 check 约束(0012 建)
    op.drop_constraint("ck_stocks_user_special_request_enum", "stocks", type_="check")
    op.drop_constraint("ck_stocks_consecutive_red_label_days_range", "stocks", type_="check")
    op.drop_constraint("ck_stocks_consecutive_loss_years_range", "stocks", type_="check")
    # 3 · DROP 8 衍生列(stocks 0 view 依赖 · 无需先 DROP view · 铁律33 由"无依赖"满足)
    for col in _DERIVED_COLS:
        op.drop_column("stocks", col)


def downgrade() -> None:
    """还原 · 加回 8 列 + 3 check + 1 partial index(= 0012 upgrade · 完整可逆)。"""
    op.add_column(
        "stocks",
        sa.Column("combined_signal_score", sa.Numeric(precision=6, scale=2), nullable=True),
    )
    op.add_column("stocks", sa.Column("consecutive_loss_years", sa.Integer(), nullable=True))
    op.add_column("stocks", sa.Column("user_special_request", sa.Text(), nullable=True))
    op.add_column(
        "stocks",
        sa.Column("avg_daily_amount_yi", sa.Numeric(precision=10, scale=4), nullable=True),
    )
    op.add_column(
        "stocks", sa.Column("avg_turnover_rate", sa.Numeric(precision=6, scale=4), nullable=True)
    )
    op.add_column(
        "stocks", sa.Column("debt_ratio", sa.Numeric(precision=6, scale=4), nullable=True)
    )
    op.add_column(
        "stocks", sa.Column("goodwill_to_equity", sa.Numeric(precision=6, scale=4), nullable=True)
    )
    op.add_column("stocks", sa.Column("consecutive_red_label_days", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_stocks_consecutive_loss_years_range",
        "stocks",
        "consecutive_loss_years IS NULL OR (consecutive_loss_years >= 0 AND consecutive_loss_years <= 50)",
    )
    op.create_check_constraint(
        "ck_stocks_consecutive_red_label_days_range",
        "stocks",
        "consecutive_red_label_days IS NULL OR (consecutive_red_label_days >= 0 AND consecutive_red_label_days <= 365)",
    )
    op.create_check_constraint(
        "ck_stocks_user_special_request_enum",
        "stocks",
        "user_special_request IS NULL OR user_special_request IN ('watch', 'avoid', 'hold_long', 'short_term')",
    )
    op.create_index(
        "ix_stocks_combined_signal_score",
        "stocks",
        ["combined_signal_score"],
        postgresql_where=sa.text("combined_signal_score IS NOT NULL"),
    )
