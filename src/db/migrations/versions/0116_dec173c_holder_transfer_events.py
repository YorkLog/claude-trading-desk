"""DEC-173 批3 A3 · 询价转让/协议转让 进减持监控口径(ISSUE-O · 最强治理信号的系统性漏检)

Revision ID: 0116
Revises: 0115
Create Date: 2026-08-08

⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md §12 A3

## 问题(2026-08-06 dossier_pipeline 实证 · 300776 帝尔激光)

实控人 2026-07-10 以**询价转让**方式减持 **11.22 亿元**(转让价 146.08)。
两路减持监控 **双双未返回该笔**:
- `get_insider_trades` → PG `insider_trades_history`(ak.stock_ggcg_em 董监高级)· 该票最新一行停在 2025-05-14
- `query_holder_trade` → tushare `stk_holdertrade`(集中竞价/大宗类)

根因:**询价转让走的是另一套披露通道**(《股东询价转让计划书》→《定价情况提示性公告》→
《询价转让结果暨权益变动提示性公告》+《简式权益变动报告书》+ 券商核查报告),
两路接口的口径都不含它。

后果最刺眼的一句:**金额越大、越可能走这条通道、也就越查不到**
(一次可走 10 亿量级 · 而实控人高位主动套现是治理维度最强的单条信号)。

## 铁律 14 六步全核结论(2026-08-08 · 逐步真跑,不是「查不到就说接不了」)

| 步 | 结论 |
|---|---|
| ① grep config 全仓 | 无任何询价转让配置 |
| ② grep scheduled task | 无对应 job |
| ③ grep keyring | 不需要新凭据(cninfo 免费公开) |
| ④ grep PG schema | `insider_trades_history`(董监高)/ `holder_trade`(tushare 股东)均不含 · 真查 300776 证实 |
| ⑤ 官方文档 | akshare 1131 个函数**无**询价转让接口;tushare 文档同样没有;`stock_hold_change_cninfo` 是**股本结构变动**(可转债转股/限售解禁/股权激励),不是股东间转让 |
| ⑥ 真测 | ✅ **接得上** —— `ak.stock_zh_a_disclosure_report_cninfo('300776','沪深京','20260625','20260725')` 真返 9 行,其中 **5 行就是这次询价转让全过程**(07-03 计划书 / 07-06 定价 / 07-10 结果+权益变动+核查报告) |

⇒ 路径 = **公告披露通道**(不是行情类结构化接口)。零新依赖(akshare 已装 · 红线 1 不触)。

## 本表定位

`holder_transfer_events` = 「走另一套披露通道的股东转让事件」落点。
**不并进 `insider_trades_history`**:那张表的粒度是「董监高个人 × 变动股数」,
本表的粒度是「一份公告 × 转让类型 × 阶段」,强行同表会把两种口径搅在一起
(正是 ISSUE-D「用推导值冒充真值」的同型错误)。读侧由 MCP 负责合并呈现。

## 分母陷阱(必须随数一起说 · 08-06 真核)

该笔公告口径写「持股降至 36.65%」,但**同分母可比实为 39.8419% → 37.8502%**,
真实主动减持只有 **1.9917pct**,其余是可转债转股 + 股权激励把总股本撑大的**被动稀释**。
⇒ 本表**不存百分比**,只存公告原文与链接 + 可解析到的股数/金额/价格,
让调用方拿原始股数与当时总股本自己算同分母比例。字段注释里写死这条。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0116"
down_revision = "0115"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "holder_transfer_events",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("ann_date", sa.Date, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        # 询价转让 / 协议转让 / 转融通出借 / 权益变动 / 大宗转让(关键词分型 · 见 holder_transfer_scan)
        sa.Column("transfer_type", sa.Text, nullable=False),
        # plan(计划书)/ pricing(定价情况)/ result(结果+权益变动)/ review(券商核查)/ other
        sa.Column("stage", sa.Text, nullable=False, server_default="other"),
        sa.Column("url", sa.Text, nullable=True),
        # 下面三列尽力从标题解析;解析不出一律 NULL(不推导、不编造 —— ISSUE-D 的教训)
        sa.Column("change_shares", sa.BigInteger, nullable=True),
        sa.Column("change_amount", sa.Numeric(20, 2), nullable=True),
        sa.Column("transfer_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("holder_name", sa.Text, nullable=True),
        sa.Column("is_controller", sa.Boolean, nullable=True),
        sa.Column("source", sa.Text, nullable=False, server_default="cninfo_disclosure"),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("code", "ann_date", "title", name="pk_holder_transfer_events"),
    )
    op.create_index(
        "ix_holder_transfer_code_date",
        "holder_transfer_events",
        ["code", sa.text("ann_date DESC")],
    )
    op.create_index(
        "ix_holder_transfer_date_desc", "holder_transfer_events", [sa.text("ann_date DESC")]
    )
    op.execute(
        "COMMENT ON TABLE holder_transfer_events IS "
        "'DEC-173 A3 · 走公告通道的股东转让事件(询价转让/协议转让/转融通出借)· "
        "insider_trades_history 与 holder_trade 两路接口的口径盲区 · 300776 N 亿实证'"
    )
    op.execute(
        "COMMENT ON COLUMN holder_transfer_events.change_shares IS "
        "'公告标题可解析到的转让股数(股)· 解析不出 = NULL 不推导。"
        "⚠️ 禁用公告里的持股百分比裸比 —— 分母会因可转债转股/股权激励变动(300776:公告写降至 36.65%,"
        "同分母可比实为 39.8419%%→37.8502%%,真实主动减持仅 1.9917pct)'"
    )


def downgrade() -> None:
    op.drop_index("ix_holder_transfer_date_desc", table_name="holder_transfer_events")
    op.drop_index("ix_holder_transfer_code_date", table_name="holder_transfer_events")
    op.drop_table("holder_transfer_events")
