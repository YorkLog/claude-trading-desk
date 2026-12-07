"""DEC-122 批8 · financial_statements 加 goodwill 列(R1 方案 A · 2026-06-10 ship)

Revision ID: 0069
Revises: 0068
Create Date: 2026-06-10

⚠️ DEC-122 批8 钦定(2026-06-10 · 用户拍板②"R1 = 方案 A")
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-122-*.md + docs/FULL-ISSUE-REPORT-2026-06-10.md DSGN-3

## 为什么加 goodwill(R1 设计版财务硬阈值的缺失原料)

master_plan §20.2 R1 设计版要求 `goodwill_to_equity < 50`(skill-6 财务硬阈值 · 商誉暗雷
防御)· 因 goodwill 无 ETL 灌数搁浅 3 周 → R1 退化为流动性倒序(DSGN-3)。
tushare balancesheet_vip.goodwill 真测可取(2026Q1 6920 行)· 加列 + yaml 映射 →
批 2-5 既有 EOD by_period 管道自动常新。

- 单位:万元(÷10000 对齐 total_assets/shareholders_equity · 0014 schema 口径)
- nullable(无商誉公司 tushare 返 NaN → NULL 诚实)
- financial_statements 无任何 view(0064 已核 · 铁律 33 N/A)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision: str = "0069"
down_revision: str | Sequence[str] | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "financial_statements",
        sa.Column(
            "goodwill",
            sa.Numeric(20, 4),
            nullable=True,
            comment="商誉(万元 · tushare balancesheet_vip · DEC-122 批8)",
        ),
    )


def downgrade() -> None:
    op.drop_column("financial_statements", "goodwill")
