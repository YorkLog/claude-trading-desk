"""0182 · 公司公告表(B2 · 数据源单一主源 §4)· 2026-08-29

## 它推翻了一条写进矩阵表的「能力边界」

`PAID-SOURCE-INTERFACE-MATRIX-2026-08-11.md` 判:

> 🔴 `anns_d` 与 `stk_auction_c` 是**真正想要而拿不到**的两个 ……
> **不是设计疏漏,是能力边界。**

2026-08-29 真调:**iFinD `report_query` 可用**,返回公告日 / 发布时刻 / **标题** /
PDF 直链 / 唯一序号。⇒ 那条结论是**从「我们的接线」推出来的,不是从 iFinD 的能力推的**
—— iFinD 12 个接口我们只接了 10 个,没接的两个正是它和 `get_trade_dates`。

## 在此之前,证据包 §1.6 的「公告」读的是财联社快讯

`evidence_pack.ANN_SOURCE_TAG` 原文:「源:财联社快讯(官方公告增量批2接)」——
快讯是**新闻**不是**公告**:它有编辑取舍、有延迟、也不覆盖全部披露。
拿它当公告用,等于把「媒体报道了什么」当成「公司披露了什么」。

## 🔴 `pdf_url` 刻意**不落库**

真调可见 `pdfURL` 里带 `token` + `userid` + `ip`,是**短时效签名链接**:
存下来的那一刻就在过期,而一个过期的链接**看起来和有效的一模一样**。
⇒ 只存 `seq`(iFinD 唯一序号),需要原文时按 seq 重取。

## 幂等键 = `seq`

同一条公告在多次拉取里 `seq` 恒定;用 (code, ann_date, title) 做键会被
「同日同名多份」打败(实测 000001 一天三条同名「投资者关系管理信息」)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0182"
down_revision = "0181"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "company_announcement",
        # iFinD 唯一序号 —— 幂等键。**不用 (code,date,title)**:实测同日同名多份存在
        sa.Column("seq", sa.Text(), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("ann_date", sa.Date(), nullable=False, comment="公告日(reportDate)"),
        sa.Column("published_at", sa.DateTime(timezone=True), comment="发布时刻(ctime · 秒级)"),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("sec_name", sa.Text(), comment="iFinD 返的证券简称(与 stocks.name 对照用)"),
        # 行级留痕(方案 §3 规则 3):免费源应急启用时必须看得出来
        sa.Column(
            "source_vendor",
            sa.Text(),
            nullable=False,
            server_default="ifind",
            comment="ifind = 主源 · 其余值一律是应急降级,必须能被查出来",
        ),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_index(
        "ix_company_ann_code_date", "company_announcement", ["code", sa.text("ann_date DESC")]
    )
    op.create_index("ix_company_ann_date", "company_announcement", ["ann_date"])


def downgrade() -> None:
    op.drop_index("ix_company_ann_date", table_name="company_announcement")
    op.drop_index("ix_company_ann_code_date", table_name="company_announcement")
    op.drop_table("company_announcement")
