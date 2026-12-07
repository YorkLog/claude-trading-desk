"""DEC-117 · repurchase_announcements 股票回购公告表(Tier3 治理 · tushare repurchase · 2026-06-06)

Revision ID: 0061
Revises: 0060
Create Date: 2026-06-06

✅ DEC-117 钦定(2026-06-05 · 用户拍板 Tier1+2+3 全做)· 北极星 tushare 数据接通 · §21

## 为什么(回购 = 管理层信心信号)

tushare `repurchase`(ann_date 日增量 · 全市场回购公告 · 零反爬)= 管理层信心 + 价值低估信号:
- 回购预案/实施/完成 生命周期(proc)· 回购金额/数量/价格区间
- 段永平「管理层用真金白银回购 = 强烈低估信号」· skill-19 management-eval / skill-55 护城河

## 单位(真测 20260604 · 无换算)

- amount = 回购金额(元 · 真测 126433300=1.26亿)· vol = 回购数量(股)
- high_limit / low_limit = 回购价格上下限(元)

## PK(真测唯一性)

- (code, ann_date, proc):真测 20260604 dup(code,ann_date,proc)=0 · proc 区分 预案/实施/完成/停止 生命周期阶段

## 铁律 33 · N/A(新表无 view 引用 → 0 view refresh)

## 防回归 · 铁律 11:列删除前 grep DEC-117 + 读本档 + DEC-117 §21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "repurchase_announcements",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码"),
        sa.Column("ann_date", sa.Date, nullable=False, comment="公告日"),
        sa.Column("proc", sa.Text, nullable=False, comment="进度(预案/实施中/完成/停止实施)"),
        sa.Column("end_date", sa.Date, comment="回购期限截止日"),
        sa.Column("exp_date", sa.Date, comment="过期日"),
        sa.Column("vol", sa.Numeric(20, 2), comment="回购数量(股)"),
        sa.Column("amount", sa.Numeric(20, 2), comment="回购金额(元)"),
        sa.Column("high_limit", sa.Numeric(14, 4), comment="回购价格上限(元)"),
        sa.Column("low_limit", sa.Numeric(14, 4), comment="回购价格下限(元)"),
        sa.Column(
            "source_vendor",
            sa.Text,
            nullable=False,
            server_default="tushare",
            comment="DEC-117 · 数据来源",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "ann_date", "proc"),
        comment="DEC-117 · 股票回购公告(tushare repurchase · 管理层信心信号 · skill-19/55)",
    )
    op.create_index(
        "ix_repurchase_code_date", "repurchase_announcements", ["code", sa.text("ann_date DESC")]
    )
    op.create_index("ix_repurchase_date", "repurchase_announcements", [sa.text("ann_date DESC")])


def downgrade() -> None:
    op.drop_index("ix_repurchase_date", table_name="repurchase_announcements")
    op.drop_index("ix_repurchase_code_date", table_name="repurchase_announcements")
    op.drop_table("repurchase_announcements")
