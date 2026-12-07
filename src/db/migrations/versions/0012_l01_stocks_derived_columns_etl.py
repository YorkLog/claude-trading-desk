"""L-01 stocks 真核 8 业务衍生字段 · DEC-067 后 ship · 真生产真观察前

Revision ID: 0012
Revises: 0011
Create Date: 2026-05-12

加 stocks 表 8 业务衍生字段(全 NULL · 不阻塞现有 r1_physical_filter 退化版 SQL):
- combined_signal_score · 综合信号分(走 6 因子加权 · TODO ETL ship)
- consecutive_loss_years · 连续亏损年数(走 financial_statement 真核 net_profit < 0 真核 count)
- user_special_request · 用户特殊关注(NULL / 'watch' / 'avoid' · 人工标)
- avg_daily_amount_yi · 30 天日均成交额(亿)(走 stocks_daily 真核 amount 平均 / 1e8)
- avg_turnover_rate · 30 天日均换手率(走 stocks_daily 真核 turnover_rate 平均)
- debt_ratio · 资产负债率(走 balance_sheet 真核 total_liab / total_assets)
- goodwill_to_equity · 商誉/净资产(走 balance_sheet 真核 goodwill / total_equity)
- consecutive_red_label_days · 连续红标天数(走 stocks_daily 真核 close > prev_close 真核 streak)

⚠️ 真核当前 ETL pipeline 真核**未 ship**(L-01 known_limitation) · 真核**字段全 NULL** ·
真核 ETL ship 完毕(future)· r1_physical_filter SKILL.md 真核**升级到全字段版** SQL.

铁律 11 reference:
- DEC-065 r1_physical_filter 钦定漏斗第 1 关
- L-2026-05-12-01 known_limitation 钦定(r1 退化版 SQL · 等 ETL pipeline ship)
- 本 migration · ship schema · ETL 走 src/etl/stocks_derived.py(分批 ship)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """加 stocks 表 8 业务衍生字段 · 全 NULL · 不破坏 prod data."""
    op.add_column(
        "stocks",
        sa.Column("combined_signal_score", sa.Numeric(precision=6, scale=2), nullable=True),
    )
    op.add_column(
        "stocks",
        sa.Column("consecutive_loss_years", sa.Integer(), nullable=True),
    )
    op.add_column(
        "stocks",
        sa.Column("user_special_request", sa.Text(), nullable=True),
    )
    op.add_column(
        "stocks",
        sa.Column("avg_daily_amount_yi", sa.Numeric(precision=10, scale=4), nullable=True),
    )
    op.add_column(
        "stocks",
        sa.Column("avg_turnover_rate", sa.Numeric(precision=6, scale=4), nullable=True),
    )
    op.add_column(
        "stocks",
        sa.Column("debt_ratio", sa.Numeric(precision=6, scale=4), nullable=True),
    )
    op.add_column(
        "stocks",
        sa.Column("goodwill_to_equity", sa.Numeric(precision=6, scale=4), nullable=True),
    )
    op.add_column(
        "stocks",
        sa.Column("consecutive_red_label_days", sa.Integer(), nullable=True),
    )
    # check constraint · consecutive_loss_years 真核 0-50 真核合理范围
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
    # 索引 · combined_signal_score 真核 r1 真核 ORDER BY 真核 partial(NOT NULL 真核**真核 ETL ship 后**真核**有值**)
    op.create_index(
        "ix_stocks_combined_signal_score",
        "stocks",
        ["combined_signal_score"],
        postgresql_where=sa.text("combined_signal_score IS NOT NULL"),
    )


def downgrade() -> None:
    """rollback · 删 8 列 + 3 check + 1 index."""
    op.drop_index("ix_stocks_combined_signal_score", table_name="stocks")
    op.drop_constraint("ck_stocks_user_special_request_enum", "stocks", type_="check")
    op.drop_constraint("ck_stocks_consecutive_red_label_days_range", "stocks", type_="check")
    op.drop_constraint("ck_stocks_consecutive_loss_years_range", "stocks", type_="check")
    op.drop_column("stocks", "consecutive_red_label_days")
    op.drop_column("stocks", "goodwill_to_equity")
    op.drop_column("stocks", "debt_ratio")
    op.drop_column("stocks", "avg_turnover_rate")
    op.drop_column("stocks", "avg_daily_amount_yi")
    op.drop_column("stocks", "user_special_request")
    op.drop_column("stocks", "consecutive_loss_years")
    op.drop_column("stocks", "combined_signal_score")
