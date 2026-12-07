"""DEC-117 · main_business_segment 主营构成分段表(tushare fina_mainbz_vip · 阶段B 域③ · 2026-06-05)

Revision ID: 0056
Revises: 0055
Create Date: 2026-06-05

✅ DEC-117 钦定 阶段B Tier2 域③(用户 §12 全认可)· DEC-116 卡点透镜(略)核心喂料

## 为什么新表(§12 域③:DEC-116 分段毛利率定价权 · 多期历史)

现有 `get_company_profile` MCP 给 live akshare top-5 分段(skill-55 在用)· 但**无分段历史表** ·
做不到 DEC-116 Phase 5「毛利率多期序列下行 = 伪定价权(硅料式)」。tushare fina_mainbz_vip 给
全市场分产品主营收入/利润/成本多期 → 算分段毛利率 (bz_sales-bz_cost)/bz_sales 找皇冠明珠环。

## 单位(真测确认 · 零号铁律)

bz_sales/bz_profit/bz_cost = **元**(真测 XXXXXX 2025H1 bz_sales 合计=N亿=Ne11 · 茅台酒段
755.9亿)· curr_type 多为 CNY(出口型可能 USD · 入列不入 PK)· **无 unit_conversions**。

## ⚠️ 真测纠偏(推翻 §12「0 框架改动」假设)

fina_mainbz_vip(period) **单调用硬上限 10000 行**(真测 offset 0/10000/20000 满页 · 30000=1072 末页 ·
全市场 31072 行)→ 框架加 offset 分页(paginate:true · 否则静默丢 2/3 市场 · 维度10)。

## PK 设计

(code, report_period, bz_item)· report_period=YYYYQn(end_date 20251231→2025Q4 · 半年报/年报)·
bz_item=分段名(产品维度 type='P')· bz_code=维度类型常量 P(入列不入 PK)。

## 铁律 33 · N/A(新表无 view) · 防回归铁律 11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "main_business_segment",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column("report_period", sa.Text, nullable=False, comment="报告期 YYYYQn(2025Q4/2025Q2)"),
        sa.Column("bz_item", sa.Text, nullable=False, comment="分段名(产品维度 · PK 一部分)"),
        sa.Column("bz_code", sa.Text, comment="维度类型(P 产品/D 地区/I 行业 · 本表 P)"),
        sa.Column("bz_sales", sa.Numeric(20, 2), comment="分段主营收入(元)"),
        sa.Column("bz_profit", sa.Numeric(20, 2), comment="分段主营利润(元 · 可负)"),
        sa.Column("bz_cost", sa.Numeric(20, 2), comment="分段主营成本(元)"),
        sa.Column("curr_type", sa.Text, comment="货币代码(CNY/USD · 出口型多币种)"),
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
        sa.PrimaryKeyConstraint("code", "report_period", "bz_item"),
        comment=(
            "DEC-117 阶段B · tushare fina_mainbz_vip 主营构成分段表(单位元 · 产品维度)· "
            "DEC-116 皇冠明珠分段毛利率 · industry_chain_research 卡点定价权"
        ),
    )
    op.create_index(
        "ix_main_business_segment_code_period",
        "main_business_segment",
        ["code", "report_period"],
    )


def downgrade() -> None:
    op.drop_index("ix_main_business_segment_code_period", table_name="main_business_segment")
    op.drop_table("main_business_segment")
