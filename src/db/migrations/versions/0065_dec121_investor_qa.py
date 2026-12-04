"""DEC-121 · investor_qa 投资者互动问答表(深交所互动易 + 上证e互动 · 2026-06-07)

Revision ID: 0065
Revises: 0064
Create Date: 2026-06-07

✅ DEC-121 钦定 Tier1(用户拍板四 Tier 全做 · 沪市先查东财端点)· 工业级 OSINT 产业验证数据层
   接北极星「吃透产业链 · 发现早期机会」+ DEC-116 卡点透镜一手验证面(起因:用户自评
   DEC-116「我们只从机构研报和数据角度出发」= 缺一手 OSINT 产业 scuttlebutt)。

## 为什么(真缺口 · 4-agent 审计 + 真测坐实)

alt-data 6 tool 全是情绪/资金/舆论面(同花顺人气/雪球/央视/ETF/集思录/抖音)· 产业一手
验证面 0 采集(src 全仓 grep `irm_cninfo|sns_sseinfo` 0 命中)。互动易 = 公司董秘**直接
回答**投资者关于产能/订单/客户/在手订单的问题 = Phil Fisher scuttlebutt 的中国官方版 ·
喂 industry_chain_research Phase 3 沿链 scuttlebutt 验证 + 卡点真伪 + 订单 forward 佐证。

## 数据源(真测 2026-06-07 · 零号铁律不凭印象)

- **深市**(000/002/300/301)· ak.stock_irm_cninfo · 真测 5/5 股全通(002594=302行/107答 ·
  300750=85/56 · 002475=106/80 · 000001=26/23 · <1.5s · 回答内联 35-88% 已答)· JSON robust
- **沪市**(600/601/603/605/688)· 自建 sns.sseinfo type=11 爬虫(akshare wrapper 真测 4/4 空
  =`len<300 break` bug · 底层源对活跃股可取:601127=193KB/603259=40KB 真测)· HTML robust 自建

## PK 设计(深沪统一 · 偏序 do_update)

(code, platform, qa_id):
- platform = 'szse_irm'(深市互动易)/ 'sse_einteraction'(上证e互动)
- qa_id = 深市「问题编号」(tushare 稳定数字串)/ 沪市 sha1(question_time+question)[:16]
  (HTML 无稳定 id · 合成确定性 id · 同问重拉幂等 → do_update 回答晚于提问时补 answer)

## conflict_mode = do_update(回答晚于提问到达 · 重拉时已答问题更新 answer + answer_time)

## 单位 · N/A(全文本)· 铁律 33 · N/A(新表无 view)· 防回归铁律 11(列删前 grep DEC-121 + 读本档)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0065"
down_revision = "0064"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "investor_qa",
        sa.Column("code", sa.Text, nullable=False, comment="股票代码(6 位 · 剥后缀)"),
        sa.Column(
            "platform",
            sa.Text,
            nullable=False,
            comment="平台 szse_irm(深市互动易)/ sse_einteraction(上证e互动)",
        ),
        sa.Column(
            "qa_id",
            sa.Text,
            nullable=False,
            comment="问答 id · 深市=问题编号 / 沪市=sha1(question_time+question)[:16]",
        ),
        sa.Column("stock_name", sa.Text, comment="公司简称"),
        sa.Column("industry", sa.Text, comment="行业(深市 cninfo 有 · 沪市 NULL)"),
        sa.Column("question", sa.Text, nullable=False, comment="投资者提问原文"),
        sa.Column("answer", sa.Text, comment="公司回答原文(未回答 NULL · scuttlebutt 金矿)"),
        sa.Column("asker", sa.Text, comment="提问者/用户名"),
        sa.Column("answerer", sa.Text, comment="回答者(深市董秘等 · 沪市 NULL)"),
        sa.Column("source", sa.Text, comment="来源(网站/APP)"),
        sa.Column("question_time", sa.TIMESTAMP(timezone=False), comment="提问时间"),
        sa.Column("answer_time", sa.TIMESTAMP(timezone=False), comment="回答/更新时间"),
        sa.Column(
            "source_vendor",
            sa.Text,
            nullable=False,
            server_default="akshare",
            comment="DEC-121 · 数据来源(深市 akshare / 沪市 sse_crawl)",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "platform", "qa_id"),
        comment=(
            "DEC-121 Tier1 · 投资者互动问答(深交所互动易 ak.stock_irm_cninfo + 上证e互动 sns 自建爬虫)· "
            "一手产业 scuttlebutt(产能/订单/客户)· industry_chain_research Phase3 沿链验证 + 卡点真伪 + 订单 forward"
        ),
    )
    op.create_index(
        "ix_investor_qa_code_qtime",
        "investor_qa",
        ["code", sa.text("question_time DESC")],
    )
    op.create_index(
        "ix_investor_qa_code_atime",
        "investor_qa",
        ["code", sa.text("answer_time DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_investor_qa_code_atime", table_name="investor_qa")
    op.drop_index("ix_investor_qa_code_qtime", table_name="investor_qa")
    op.drop_table("investor_qa")
