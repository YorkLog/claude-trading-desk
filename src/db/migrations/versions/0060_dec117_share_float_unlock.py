"""DEC-117 · share_float_unlock 限售解禁表(tushare share_float · Tier3 治理 · 2026-06-05)

Revision ID: 0060
Revises: 0059
Create Date: 2026-06-05

✅ DEC-117 钦定 Tier3 治理(暗雷防御 · 解禁抛压前瞻 · Fisher/段永平 风险)· 北极星 tushare 接通

## 为什么(限售解禁:大小非解禁=抛压暗雷 · 前瞻 timing 防御)

tushare share_float = 限售股解禁明细(解禁日 + 解禁股数 + 占总股本比 + 解禁股东 + 类型)·
**大解禁(float_ratio 高)+ 近期 float_date = 抛压暗雷**· 喂暗雷防御 / 持仓体检 / 卖出时机。

## 单位(真测确认)· float_share = 股(688570 解禁 2.448亿股)· float_ratio = 占总股本 %(56.54)→ 无换算

## 拉法 · ann_date 日增量(新解禁公告 · 含未来 float_date · allow_empty 非公告日 0 行)

## PK(code, float_date, holder_name)· 一股一解禁日一股东一条 · 铁律33 N/A · 防回归铁律11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "share_float_unlock",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column("float_date", sa.Date, nullable=False, comment="解禁日(PK · 前瞻 timing)"),
        sa.Column("holder_name", sa.Text, nullable=False, comment="解禁股东(PK)"),
        sa.Column("ann_date", sa.Date, comment="公告日"),
        sa.Column("float_share", sa.Numeric(20, 2), comment="解禁股数(股)"),
        sa.Column("float_ratio", sa.Numeric(10, 4), comment="解禁占总股本 %"),
        sa.Column("share_type", sa.Text, comment="解禁类型(首发原始股/股权激励/定增...)"),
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
        sa.PrimaryKeyConstraint("code", "float_date", "holder_name"),
        comment=(
            "DEC-117 Tier3 · tushare share_float 限售解禁表(解禁日+股数+占比 · 股/%)· "
            "暗雷防御抛压前瞻 · query_share_float_unlock"
        ),
    )
    op.create_index("ix_share_float_code", "share_float_unlock", ["code", "float_date"])
    # 前瞻查询(某窗口内全市场解禁 · float_date 升序)
    op.create_index("ix_share_float_date", "share_float_unlock", ["float_date"])


def downgrade() -> None:
    op.drop_index("ix_share_float_date", table_name="share_float_unlock")
    op.drop_index("ix_share_float_code", table_name="share_float_unlock")
    op.drop_table("share_float_unlock")
