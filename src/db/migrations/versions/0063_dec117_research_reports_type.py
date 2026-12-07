"""DEC-117 §22 · research_reports 加 report_type(个股/行业/策略研报 · 2026-06-06)

Revision ID: 0063
Revises: 0062
Create Date: 2026-06-06

✅ DEC-117 §22 钦定(2026-06-06 · 用户拍板(略))

## 为什么(qType 覆盖缺口治本)

阶段C 核东财 reportapi:**分页逻辑无 bug**(live 真测 30天 10页迭代正确)·
真根因 = `qType="0"` EOD 只抓**个股研报** · 漏 qType=1 行业研报(最大类 · 北极星产业链核心)+
qType=2 策略报告(宏观/regime)。本列区分 stock/industry/strategy · EOD 循环 qType 0/1/2 灌全。

## 铁律 33 · N/A(research_reports 无 view 引用 → pg_views 真核 0 命中)

## 防回归 · 铁律 11:列删除前 grep DEC-117 §22 + 读档
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 存量行(qType=0 个股)→ DEFAULT 'stock' 自动正确
    op.add_column(
        "research_reports",
        sa.Column(
            "report_type",
            sa.Text,
            nullable=False,
            server_default="stock",
            comment="DEC-117 §22 · 研报类型(stock 个股/industry 行业/strategy 策略)",
        ),
    )
    op.create_index("ix_research_reports_type", "research_reports", ["report_type"])


def downgrade() -> None:
    op.drop_index("ix_research_reports_type", table_name="research_reports")
    op.drop_column("research_reports", "report_type")
