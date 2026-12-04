"""DEC-117 · hot_money_list 游资名录表(tushare hm_list · 阶段B · 2026-06-05)

Revision ID: 0051
Revises: 0050
Create Date: 2026-06-05

✅ DEC-117 钦定 阶段B Tier2(用户拍板(略))· 北极星 tushare 数据接通

## 为什么(游资名录 reference · 补 hot_money_detail 语义)

tushare `hm_list` = 110 游资名录(name + desc 操作风格 + orgs 常用席位)· 低频静态 ·
给 LLM 解读 hot_money_detail 的 hm_name(知道「宁波桑田路」=超短游资)。

## 字段

- hm_name = 游资名(PK · 对齐 hot_money_detail.hm_name)
- description = 操作风格描述(tushare desc)
- orgs = 常用席位(原始 JSON 串保真 · TEXT 不解析)

## 限频 / 摄取

hm_list 不限频 · 无 date 参数 → 框架 call_mode=full_static(无参 call)· 低频刷。

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hot_money_list",
        sa.Column("hm_name", sa.Text, nullable=False, comment="游资名(PK)"),
        sa.Column("description", sa.Text, comment="操作风格描述(tushare desc)"),
        sa.Column("orgs", sa.Text, comment="常用席位(原始 JSON 串保真)"),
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
        sa.PrimaryKeyConstraint("hm_name"),
        comment="DEC-117 阶段B · tushare hm_list 游资名录(110 游资画像 reference)",
    )


def downgrade() -> None:
    op.drop_table("hot_money_list")
