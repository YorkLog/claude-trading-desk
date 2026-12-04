"""0166 · 审计意见年表(2026-08-27 · v6-construction 组A · 红旗门 hard② 数据面)

`audit_opinion_annual`:tushare fina_audit 年度审计意见(标准无保留/保留/否定/无法表示)。
红旗 audit_opinion 旗的强源腿;接口权限仅支持逐票拉 ⇒ 数据由
scripts/backfill_audit_opinion.py 一次性回补 + 年报季后年补。
覆盖 <3000 只期间,红旗 job 用 ST 状态代理(审计否定/无法表示 → 交易所强制 ST
是上市规则的机械映射)并 detail 如实标 proxy;覆盖达标自动切真值。

铁律 33:新表零 view。铁律 35:纯 expand。

⚠️ 0166 · v6 拍板 2026-08-27 · AUDIT §2 hard② 逐项裁定
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0166"
down_revision = "0165"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_opinion_annual",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("report_period", sa.Text(), nullable=False),
        sa.Column("audit_result", sa.Text(), nullable=True),
        sa.Column("audit_sign_date", sa.Date(), nullable=True),
        sa.Column("audit_agency", sa.Text(), nullable=True),
        sa.Column("source_vendor", sa.Text(), nullable=False, server_default="tushare"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("code", "report_period", name="pk_audit_opinion_annual"),
    )


def downgrade() -> None:
    op.drop_table("audit_opinion_annual")
