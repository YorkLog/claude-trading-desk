"""DEC-121 · institution_survey 机构调研明细表(东财 stock_jgdy_detail_em · 2026-06-07)

Revision ID: 0066
Revises: 0065
Create Date: 2026-06-07

✅ DEC-121 钦定 Tier3(用户拍板四 Tier 全做)· 工业级 OSINT 产业验证数据层

## 为什么(真测纠偏 · 替 DEC-117 坏掉的 tushare stk_surv)

DEC-117 真测 tushare `stk_surv`(机构调研)「全 0 不可靠」(档案明载)→ 决策纠偏弃用。
本 DEC 真测 akshare 东财 `stock_jgdy_detail_em(date)` = **267 行/日**(20260604 · 含调研机构/
机构类型/调研人员/接待人员/接待地点)· full-market-by-date 单调用 · 远好于 stk_surv。

机构密集调研 = 产业景气/拐点的先行信号(谁在调研 + 调研频次突变)· 喂 industry_chain_research
Phase 0 主线存续(调研热度跃迁)+ skill-19 管理层评估 + skill-13 initiate-coverage。

## 数据源 · ak.stock_jgdy_detail_em(date='YYYYMMDD')· 13 列(真测 2026-06-07)

序号/代码/名称/最新价/涨跌幅/调研机构/机构类型/调研人员/接待方式/接待人员/接待地点/调研日期/公告日期

## PK 设计

(code, survey_date, org_name)· 一股一天可被多机构调研 · 同机构同日同股取首条(do_nothing 偏序累积)。

## conflict_mode = do_nothing(原始 feed 偏序累积 · 不覆盖)

## 单位 · N/A · 铁律 33 · N/A(新表无 view)· 防回归铁律 11(列删前 grep DEC-121 + 读本档)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0066"
down_revision = "0065"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "institution_survey",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column("survey_date", sa.Date, nullable=False, comment="调研日期"),
        sa.Column("org_name", sa.Text, nullable=False, comment="调研机构(PK 一部分)"),
        sa.Column("stock_name", sa.Text, comment="股票名称"),
        sa.Column("org_type", sa.Text, comment="机构类型(基金/券商/保险/私募等)"),
        sa.Column("surveyors", sa.Text, comment="调研人员(机构方)"),
        sa.Column("reception_way", sa.Text, comment="接待方式(电话/现场/网络业绩说明会等)"),
        sa.Column("reception_staff", sa.Text, comment="接待人员(公司方 · 董事长/董秘/财务总监等)"),
        sa.Column("reception_place", sa.Text, comment="接待地点"),
        sa.Column("announce_date", sa.Date, comment="公告日期"),
        sa.Column(
            "source_vendor",
            sa.Text,
            nullable=False,
            server_default="akshare",
            comment="DEC-121 · 数据来源",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "survey_date", "org_name"),
        comment=(
            "DEC-121 Tier3 · 机构调研明细(东财 ak.stock_jgdy_detail_em · 替 DEC-117 坏掉的 tushare stk_surv)· "
            "调研热度跃迁=产业景气先行 · industry_chain_research Phase0 主线存续 + skill-19 管理层"
        ),
    )
    op.create_index(
        "ix_institution_survey_code_date",
        "institution_survey",
        ["code", sa.text("survey_date DESC")],
    )
    op.create_index(
        "ix_institution_survey_date",
        "institution_survey",
        [sa.text("survey_date DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_institution_survey_date", table_name="institution_survey")
    op.drop_index("ix_institution_survey_code_date", table_name="institution_survey")
    op.drop_table("institution_survey")
