"""0125 · consensus_report_rc(券商盈利预测明细 · 一致预期上修的真时序源)

## 为什么建这张表(2026-08-11 数据能力边界重审 · L2-2)

方法论层把「consensus 上修起点」写成**头号早期信号**
(`industry_chain_research/SKILL.md` §3 · DEC-109 命门#1「EPS 上修起点唯一时序源」)。
DEC-109 学术底引 Cohen-Frazzini 经济链可预测(150bps/月)+「**盈利修正领先股价**」——
这是**唯一跨全行业适用**的 lead-lag 传导链路(商品/期货数据只覆盖 10 条活跃方向里的 3 条)。

**数据层实况(真核 2026-08-11)**:`consensus_history` = 每周**自拍快照** ·
`snapshot_date` 仅 2026-05-06 ~ 2026-08-10(**3 个月**)· 314 只票 ·
无券商维 / 无目标价 / 无评级 / **无原始 report_date**。

**化石前提**:DEC-109 Phase 1c 钦定 writer 时写(略)——
那句话对**当时的源(akshare/东财)**为真,对**系统今天的能力**为假
(与「日内 K 线不可回补」完全同型 · 这类结论有保质期)。

**真调证据(tushare `report_rc` · 2026-08-11)**:

| 探针 | 结果 |
|---|---|
| 单票历史 XXXXXX 2022-07 | **253 行**(⇒ 可回溯 ≥4 年) |
| 全市场按日 `report_date=20260807` | 195 行 / 47 票 |
| 跨 30 天全市场 | **5,000 行(单次上限)** / 948 票 ⇒ **必须按周分片** |
| 限频 | **1 次/分钟** |

每行 = 「某券商 × 某报告日 × 某预测年度」的 EPS/净利/目标价/评级
⇒ 能重建「**谁在哪天把哪一年的 EPS 从多少改到多少**」,而且能回补历史做**双集合检验** ——
这是本轮唯一一个既能进信息面、又有路径进闸门的数据。

## 谁写 / 谁读 / 怎么用(DEC-173 §16)

- 写 = `src/fetch/consensus_rc.py`:日更 job(EOD 19:50 后)+ 一次性历史回补
- 读 = ① MCP `query_consensus_revision`(query-intraday)② 覆盖流水线档案的估值锚
       ③ 周日 `industry_chain_research` Phase 0a 判方向真伪(资金流之外的正交第二维)
- 用 = 「**首次上修日**」事件:某券商把某标的某年度 EPS 上调 ⇒ 领先均值 2-6 周。
       资金流入 ∧ 预期上修 = 吸筹;资金流入 ∧ 预期平/下修 = **派发嫌疑**。

## schema 说明

PK = `(ts_code, report_date, org_name, quarter)` —— 同一券商同一天可对多个预测年度出数
(真核 601339 一份点评同时给 2026Q4 与 2027Q4),故 quarter 必须进 PK。
`author_name` 不进 PK(同机构同日同年度只留一条 · 换分析师覆盖不算新事件)。

铁律 33 不触发:纯新建表,无 view 依赖。
铁律 35:纯 expand(新建表 · 零存量影响)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0125"
down_revision = "0124"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "consensus_report_rc",
        sa.Column("ts_code", sa.Text(), nullable=False, comment="6 位裸码(已剥 .SH/.SZ 后缀)"),
        sa.Column(
            "report_date", sa.Date(), nullable=False, comment="研报发布日 = 上修事件的真时点"
        ),
        sa.Column("org_name", sa.Text(), nullable=False, comment="券商名 · 首家上修往往领先均值"),
        sa.Column("quarter", sa.Text(), nullable=False, comment="预测年度期 如 2026Q4"),
        sa.Column("stock_name", sa.Text(), nullable=True),
        sa.Column("author_name", sa.Text(), nullable=True),
        sa.Column("report_title", sa.Text(), nullable=True),
        sa.Column("report_type", sa.Text(), nullable=True, comment="点评/深度/首次覆盖 等"),
        sa.Column("classify", sa.Text(), nullable=True),
        sa.Column("eps", sa.Numeric(16, 4), nullable=True, comment="预测 EPS(元)"),
        sa.Column(
            "np", sa.Numeric(20, 4), nullable=True, comment="预测净利润(万元 · tushare 原单位)"
        ),
        sa.Column("op_rt", sa.Numeric(20, 4), nullable=True, comment="预测营业收入"),
        sa.Column("op_pr", sa.Numeric(20, 4), nullable=True, comment="预测营业利润"),
        sa.Column("tp", sa.Numeric(16, 4), nullable=True, comment="目标价"),
        sa.Column("max_price", sa.Numeric(16, 4), nullable=True),
        sa.Column("min_price", sa.Numeric(16, 4), nullable=True),
        sa.Column("pe", sa.Numeric(16, 4), nullable=True),
        sa.Column("roe", sa.Numeric(16, 4), nullable=True),
        sa.Column("ev_ebitda", sa.Numeric(16, 4), nullable=True),
        sa.Column("rd", sa.Numeric(16, 4), nullable=True),
        sa.Column("rating", sa.Text(), nullable=True, comment="评级原文(买入/增持/…)"),
        sa.Column("source_vendor", sa.Text(), nullable=True, server_default="tushare"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint(
            "ts_code", "report_date", "org_name", "quarter", name="pk_consensus_report_rc"
        ),
        comment=(
            "DEC-177 · 券商盈利预测明细(tushare report_rc)· 一致预期上修的真时序源 · "
            "替代 consensus_history 的自拍周快照(后者保留:它有 org_count/industry_avg 截面口径)"
        ),
    )
    # 研究侧最常用两种切法:按票取上修时序 / 按日取全市场事件面
    op.create_index("idx_consensus_rc_code_date", "consensus_report_rc", ["ts_code", "report_date"])
    op.create_index("idx_consensus_rc_date", "consensus_report_rc", ["report_date"])


def downgrade() -> None:
    op.drop_index("idx_consensus_rc_date", table_name="consensus_report_rc")
    op.drop_index("idx_consensus_rc_code_date", table_name="consensus_report_rc")
    op.drop_table("consensus_report_rc")
