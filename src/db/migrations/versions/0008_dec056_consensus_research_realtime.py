"""DEC-056 · 第三方数据源整合 · 3 新表 + stocks 加 5 列(2026-05-06)

Revision ID: 0008
Revises: 0007
Create Date: 2026-05-06

⚠️ DEC-056 钦定(2026-05-06)· 第三方数据源 12 整合面 D-2
   重大变更需用户当场拍板 · 不允许凭感觉删除任一字段
   详见 docs/decisions/DEC-056-third-party-data-max-integration.md

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案 + git blame

3 新表(同花顺一致预期 + 东财研报 + 财联社快讯)+ stocks 加 5 列:

**新表 1 · `consensus_history`**(每周一致预期 EPS 快照)
- 数据源 ak.stock_profit_forecast_ths · 来源 hook_33 helper · DEC-056 D-1 暴露给 MCP
- 用途:skill-83 逆共识雷达 + KB consensus-tracking 复活 + 月度审计共识 vs 实际偏差
- 主键 (code, week_iso) · 周日 9:00 scheduler routine 写入

**新表 2 · `research_reports`**(东财研报归档)
- 数据源 reportapi.eastmoney.com · DEC-056 D-1 真新
- 用途:覆盖度统计 + 评级跳变监控 + KB 自动归档 PDF
- 主键 info_code(东财唯一)+ 索引 (code, publish_date)

**新表 3 · `cls_telegraph`**(财联社快讯归档)
- 数据源 ak.stock_info_global_cls · DEC-056 D-1 真新
- 用途:Hook 关键词监控 + skill-72/88/90 D8.2 必查 + 突发事件秒级感知
- 主键 SERIAL id + 索引 publish_ts(分钟级电报 · 索引时序)

**stocks 表加 5 列**(估值锚 + 共识聚合)
- forward_pe(前向 PE = 当前价 / 一致 EPS)
- consensus_eps_2026 / consensus_eps_2027(年度共识 EPS 中位数)
- research_coverage_count(近 30 天研报覆盖度)
- pe_digestion_years(PE 消化年数 · target_pe=30 锚点)
- 全 nullable=True 向前兼容

**decisions 表 JSONB 子键**(不加 column · 避跟 0007 consensus_score 命名冲突):
- 已有字段 `data_timeliness_snapshot` JSONB(0006 line 100)
- 子键(决策时点写入 · 不在本 migration 加列)
  - analyst_consensus_eps_anchor: {2026: X, 2027: Y, org_count: 45, as_of: "..."}
  - analyst_research_coverage_anchor: {count_30d: N, rating_dist: {buy: X, ...}}
  - falsification_quantitative: "30d consensus drop >=8% OR actual/consensus <70%"

合计:**+3 表 + +5 stocks 列 + +6 索引**(+ 1 索引含 GIN consensus_history rating_dist)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ===== 新表 1 · consensus_history(一致预期 EPS 周快照) =====
    op.create_table(
        "consensus_history",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column(
            "week_iso",
            sa.Text,
            nullable=False,
            comment="ISO week 'YYYY-Www' 例 '2026-W18'",
        ),
        sa.Column("snapshot_date", sa.Date, nullable=False),
        sa.Column("indicator", sa.Text, nullable=False, server_default="预测年报每股收益"),
        sa.Column("year_2026", sa.Numeric(10, 4)),
        sa.Column("year_2027", sa.Numeric(10, 4)),
        sa.Column("year_2028", sa.Numeric(10, 4)),
        sa.Column("org_count", sa.Integer),
        sa.Column(
            "rating_dist",
            postgresql.JSONB,
            comment="评级分布 {buy, accumulate, hold, reduce, sell} 各家数",
        ),
        sa.Column("min_eps_2026", sa.Numeric(10, 4)),
        sa.Column("max_eps_2026", sa.Numeric(10, 4)),
        sa.Column("industry_avg", sa.Numeric(10, 4)),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("code", "week_iso"),
        comment=(
            "DEC-056 D-1 · 同花顺一致预期 EPS 周快照 · "
            "ak.stock_profit_forecast_ths · scheduler 周日 9:00 写入 · "
            "skill-83 + KB consensus-tracking 数据源"
        ),
    )
    op.create_index(
        "ix_consensus_history_code_snapshot",
        "consensus_history",
        ["code", "snapshot_date"],
    )
    op.create_index(
        "ix_consensus_history_rating_dist_gin",
        "consensus_history",
        ["rating_dist"],
        postgresql_using="gin",
    )

    # ===== 新表 2 · research_reports(东财研报归档) =====
    op.create_table(
        "research_reports",
        sa.Column(
            "info_code",
            sa.Text,
            primary_key=True,
            comment="东财 infoCode 全网唯一(用于拼 PDF URL)",
        ),
        sa.Column("code", sa.Text, nullable=False, comment="A 股 6 位代码"),
        sa.Column("publish_date", sa.Date, nullable=False),
        sa.Column("org", sa.Text, nullable=False, comment="券商简称"),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column(
            "rating",
            sa.Text,
            comment="评级:买入 / 增持 / 中性 / 减持 / 卖出 / 等",
        ),
        sa.Column("rating_change", sa.Text, comment="评级变化:首次 / 维持 / 上调 / 下调"),
        sa.Column("industry", sa.Text),
        sa.Column("eps_predict_this_year", sa.Numeric(10, 4)),
        sa.Column("eps_predict_next_year", sa.Numeric(10, 4)),
        sa.Column("eps_predict_two_year", sa.Numeric(10, 4)),
        sa.Column(
            "pdf_path",
            sa.Text,
            comment="KB 归档路径 knowledge-base/companies/<code>/research_pdf/<date>_<org>_<title>.pdf",
        ),
        sa.Column(
            "pdf_downloaded_at",
            sa.TIMESTAMP(timezone=True),
            comment="PDF 真下载完成时间(NULL=未归档)",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        comment=(
            "DEC-056 D-1 · 东财研报归档 · reportapi.eastmoney.com · "
            "覆盖度统计 + 评级跳变 + skill-13/19 D8.2 必查"
        ),
    )
    op.create_index(
        "ix_research_reports_code_publish",
        "research_reports",
        ["code", "publish_date"],
    )
    op.create_index(
        "ix_research_reports_publish_org",
        "research_reports",
        ["publish_date", "org"],
    )

    # ===== 新表 3 · cls_telegraph(财联社快讯归档) =====
    op.create_table(
        "cls_telegraph",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "publish_ts",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            comment="发布时间(分钟级电报 · 主索引)",
        ),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("content", sa.Text),
        sa.Column(
            "matched_keywords",
            postgresql.ARRAY(sa.Text),
            comment="Hook 关键词命中列表(可为空)",
        ),
        sa.Column(
            "matched_codes",
            postgresql.ARRAY(sa.Text),
            comment="提及的 A 股代码列表(NER 后填 · 当前留空)",
        ),
        sa.Column(
            "title_hash",
            sa.Text,
            nullable=False,
            comment="title sha256 前 16 位 · 防重复入库",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("title_hash", "publish_ts", name="uq_cls_title_hash"),
        comment=(
            "DEC-056 D-1 · 财联社快讯归档 · ak.stock_info_global_cls · "
            "Hook 关键词监控 + skill-72/88/90 D8.2 必查"
        ),
    )
    op.create_index("ix_cls_publish_ts", "cls_telegraph", ["publish_ts"])
    op.create_index(
        "ix_cls_matched_codes_gin",
        "cls_telegraph",
        ["matched_codes"],
        postgresql_using="gin",
    )

    # ===== stocks 表加 5 列 =====
    # 全 nullable=True 向前兼容(老数据不强制填)
    op.add_column(
        "stocks",
        sa.Column(
            "forward_pe",
            sa.Numeric(10, 4),
            nullable=True,
            comment="前向 PE = current_price / consensus_eps · DEC-056 D-2",
        ),
    )
    op.add_column(
        "stocks",
        sa.Column(
            "consensus_eps_2026",
            sa.Numeric(10, 4),
            nullable=True,
            comment="2026 年度机构一致预期 EPS 中位数 · DEC-056 D-2",
        ),
    )
    op.add_column(
        "stocks",
        sa.Column(
            "consensus_eps_2027",
            sa.Numeric(10, 4),
            nullable=True,
            comment="2027 年度机构一致预期 EPS 中位数 · DEC-056 D-2",
        ),
    )
    op.add_column(
        "stocks",
        sa.Column(
            "research_coverage_count",
            sa.Integer,
            nullable=True,
            comment="近 30 天研报数量 · DEC-056 D-2 · 突变监控信号",
        ),
    )
    op.add_column(
        "stocks",
        sa.Column(
            "pe_digestion_years",
            sa.Numeric(8, 2),
            nullable=True,
            comment=(
                "PE 消化年数 · target_pe=30 锚点 · log(forward_pe/30)/log(1+cagr) · DEC-056 D-2"
            ),
        ),
    )


def downgrade() -> None:
    # 严格逆操作 · 防回归铁律 11
    op.drop_column("stocks", "pe_digestion_years")
    op.drop_column("stocks", "research_coverage_count")
    op.drop_column("stocks", "consensus_eps_2027")
    op.drop_column("stocks", "consensus_eps_2026")
    op.drop_column("stocks", "forward_pe")

    op.drop_index("ix_cls_matched_codes_gin", table_name="cls_telegraph")
    op.drop_index("ix_cls_publish_ts", table_name="cls_telegraph")
    op.drop_table("cls_telegraph")

    op.drop_index("ix_research_reports_publish_org", table_name="research_reports")
    op.drop_index("ix_research_reports_code_publish", table_name="research_reports")
    op.drop_table("research_reports")

    op.drop_index("ix_consensus_history_rating_dist_gin", table_name="consensus_history")
    op.drop_index("ix_consensus_history_code_snapshot", table_name="consensus_history")
    op.drop_table("consensus_history")
