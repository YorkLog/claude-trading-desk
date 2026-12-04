"""DEC-125 收尾审计 3 修(真灌数暴露的 schema 边界 + call_mode 错配)

Revision ID: 0072
Revises: 0071
Create Date: 2026-06-11

⚠️ DEC-125 收尾钦定(2026-06-11 凌晨 · 真灌数暴露 · 铁律32 本会话治本)
1. hot_rank_daily.hot_rank SmallInteger → Integer(ths 部分榜单 rank 值 >32767 · 104 行被拒实证)
2. earnings_express.yoy_net_profit Numeric(12,4) → Numeric(20,4)(低基数股净利同比可达
   Ne9% · 真灌 18 行极值被 clamp NULL 实证 · 20260415 回填日志)
3. stk_surv 改 by_stock_pool 在 yaml(本 migration 仅 schema · 模式改配套 commit)
两表均无 view(铁律 33 N/A)。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0072"
down_revision: str | Sequence[str] | None = "0071"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "hot_rank_daily",
        "hot_rank",
        type_=sa.Integer,
        existing_type=sa.SmallInteger,
        comment="排名(tushare rank 避保留字 · 0072 扩 Integer:部分榜单值 >32767)",
    )
    op.alter_column(
        "earnings_express",
        "yoy_net_profit",
        type_=sa.Numeric(20, 4),
        existing_type=sa.Numeric(12, 4),
        comment="净利同比 %(0072 扩位:低基数股同比可达 1e9% 量级)",
    )


def downgrade() -> None:
    op.alter_column("hot_rank_daily", "hot_rank", type_=sa.SmallInteger, existing_type=sa.Integer)
    op.alter_column(
        "earnings_express",
        "yoy_net_profit",
        type_=sa.Numeric(12, 4),
        existing_type=sa.Numeric(20, 4),
    )
