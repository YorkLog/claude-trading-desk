"""0188 · 概念分类派生列 + 点火线索簇面(2026-08-30 · 用户当场拍板两件)

## 件一 · `ths_concept_index` 加两列派生分类(**不动 vendor 原值 `type`**)

用户:「应该不止融资融券/深股通/沪股通三个,看看其他的还有没有类似的情况
导致颗粒度太粗影响分析的可以一起改」。

现查 `type='N'` 共 770 个,其中**结构上不是产业题材**的 14 个:
指数成份/标的池 6 个(融资融券 3,973 = 全市场 71.6% · 深股通 1,903 · 沪股通 1,661 ·
中证500/上证380/上证180 成份股)+ 财务状态 8 个(预增 ×3 / 高股息精选 / 回购增持 /
股权转让 / ST板块 / 摘帽)。另有 39 个「地域政策宽概念」(国企改革 1,494 / 专精特新 1,325)
—— 它们**是真题材,只是极宽**,不能剔除,只能降权。

🔴 **为什么不直接改 `type`**(我先给用户的建议是改 type,现查后改了做法):
1. `ths_concept_index` **每天从 tushare/iFinD 刷新** ⇒ 一次性 UPDATE 明天就被冲掉;
2. 「融资融券/深股通」在**雷达资金流**(`sector_state`)里是有用的流动性读数 ——
   改 `type` 会把那个用途一并切掉,而我们只想让它**不当题材共振用**;
3. 改 vendor 原值 = 以后跟供应商对账对不上。
⇒ 加派生列,vendor 原值一个字不动;归类由 `concept_taxonomy` job 每日重算
(判据是**机器可算的函数**,不是人工维护的黑名单 —— 铁律 43.2)。

- `theme_class` — `'industry'`(真产业题材)/ `'pool'`(标的池/指数成份)/
  `'financial_state'`(财务状态)/ `'macro_policy'`(地域政策宽)
- `specificity` — `log(全市场只数 / 本概念成员数)`,**共振信息量的机器读数**:
  3,973 只的板块 ≈ 0.33,11 只的环节板块 ≈ 6.2。宽概念不删,按它降权。

## 件二 · `ignition_cluster_leads`(DEC-203 那条**从没接上的**反馈回路)

DEC-203 设计三段:研究池 / 点火池 / **反馈回路(点火池 − 研究池 = 研究线索 → 口①)**。
前两段已实现,**第三段是空的** —— 实测 2026-08-28:研究池 54 只 · 点火池 228 只 ·
**差集 215 只无任何去处**(既不能买[要研究背书],又不回流给研究)。

于是长出了 `f0_nomination._mechanical_rows` 这个**第三池**:用三道机械闸自己挑 12 只
直接塞进庭的桌面,绕过研究背书 —— 那正是用户说的(略),本批同步拆掉。

**本表接回正路**:差集按**环节级概念**聚类(而不是散票),产出「今天哪个环节点火密集、
而它不在任何 active 主线里」⇒ 送研判场**新簇立项位**(≤3/晚),**不进庭的买入清单**。
🔑 消费方是研判场不是庭 —— 这是「不否决、不提权」的结构保证。

Revision ID: 0188
Revises: 0187
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0188"
down_revision = "0187"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ths_concept_index", sa.Column("theme_class", sa.Text(), nullable=True))
    op.add_column("ths_concept_index", sa.Column("specificity", sa.Numeric(6, 3), nullable=True))
    op.execute(
        "COMMENT ON COLUMN ths_concept_index.theme_class IS "
        "$c$派生分类(concept_taxonomy job 每日重算 · vendor 原值 type 不动)· "
        "industry=真产业题材 / pool=标的池或指数成份 / financial_state=财务状态 / "
        "macro_policy=地域政策宽概念。题材共振只认 industry。$c$"
    )
    op.execute(
        "COMMENT ON COLUMN ths_concept_index.specificity IS "
        "$c$log(全市场只数 / 本概念成员数) = 共振信息量。融资融券(3973只)≈0.33 · "
        "环节级板块(11只)≈6.2。宽概念不剔除,按本列降权。$c$"
    )
    op.create_table(
        "ignition_cluster_leads",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("concept_code", sa.Text(), nullable=False),
        sa.Column("concept_name", sa.Text(), nullable=False),
        sa.Column("n_members", sa.Integer(), nullable=False),
        sa.Column("n_ignited", sa.Integer(), nullable=False),
        sa.Column("ignite_ratio", sa.Numeric(6, 4), nullable=False),
        sa.Column("specificity", sa.Numeric(6, 3), nullable=True),
        sa.Column("lead_score", sa.Numeric(10, 4), nullable=False),
        sa.Column("member_codes", sa.dialects.postgresql.JSONB(), nullable=False),
        sa.Column("in_active_direction", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()")),
        sa.UniqueConstraint("trade_date", "concept_code", name="uq_icl_date_concept"),
    )
    op.create_index("ix_icl_date_score", "ignition_cluster_leads", ["trade_date", "lead_score"])
    op.execute(
        "COMMENT ON TABLE ignition_cluster_leads IS "
        "$c$DEC-203 反馈回路的落点:点火池 − 研究池 差集按环节级概念聚类 ⇒ "
        "研判场新簇立项位的第三条来源。🔴 **消费方是研判场不是裁决庭** —— "
        "本表任何一行都不构成买入资格(F0 不否决不提权 · 2026-08-30 用户拍板)。"
        "in_active_direction 非空 = 该簇已在某条 active 主线里,不算新簇线索。$c$"
    )


def downgrade() -> None:
    op.drop_index("ix_icl_date_score", table_name="ignition_cluster_leads")
    op.drop_table("ignition_cluster_leads")
    op.drop_column("ths_concept_index", "specificity")
    op.drop_column("ths_concept_index", "theme_class")
