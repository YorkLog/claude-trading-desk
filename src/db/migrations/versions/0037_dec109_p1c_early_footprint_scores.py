"""DEC-109 Phase 1c · early_footprint_scores 吸筹/领先脚印打分表(2026-06-02 ship)

Revision ID: 0037
Revises: 0036
Create Date: 2026-06-02

⚠️ DEC-109 Phase 1c 钦定(2026-06-02)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-109-*.md

## 为什么新建独立表

观察层(candidate_pool active)EOD 早期信号分的落地载体。每码一行 · 可按 composite_score 排序 ·
漏斗2(Phase 3)在 active 方向内按脚印分选股。镜像 Phase 1b active_directions(独立表 · 无 view)。

非塞 candidate_pool.early_signals(F-03 警告 COALESCE 覆盖 r1_early 富 bag · 44 码无 early_signals);
非塞 intraday_analysis blob(87 码挤一行 JSONB 列表 · 漏斗2 难按码取/排序)。

## 6 子信号(纯 SQL · 0 LLM · 红线安全 · 每源 DISTINCT ON 取最新)

① consensus 上修起点(头号 · consensus_history revision · 数周成熟)② 户数降+集中升(shareholders_history)
③ 折价大宗承接(block_trade_history premium_rate<0)④ 缩量(daily_quotes 量比)
⑤ 质押稳/低(share_pledge_history 安全门)⑥ 增持(insider_trades_history 净增持)

综合分 = 奖励多源印证(缺源=0 贡献 · 加权求和)· 另存 coverage_count/consensus_present(数据缺位 C 折中分级)。

## 铁律 33(view-table parity)不适用

early_footprint_scores **新表 · 无任何 view 引用**(grep 仅本 migration 命中)· 无需配套 refresh view。

## Schema(score_date + code PK · 每日一行 · upsert 幂等)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "early_footprint_scores",
        sa.Column("score_date", sa.Date, nullable=False, comment="EOD 打分日(UTC+8 交易日)"),
        sa.Column("code", sa.Text, nullable=False, comment="A 股 6 位代码(candidate_pool active)"),
        sa.Column(
            "composite_score",
            sa.Numeric,
            nullable=False,
            server_default="0",
            comment="综合脚印分 0-1 · 奖励多源印证(加权求和 · 缺源=0 贡献)· 漏斗2 排序锚",
        ),
        sa.Column(
            "signals",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="6 子信号留痕 {consensus_upward,chip_concentration,block_discount,"
            "volume_contraction,pledge_safety,insider_buying} 各 {value,sub_score,present}",
        ),
        sa.Column(
            "coverage_count",
            sa.Integer,
            nullable=False,
            server_default="0",
            comment="6 源中有数据的子信号个数(证据广度 · 数据缺位 C 折中分级)",
        ),
        sa.Column(
            "consensus_present",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
            comment="头号信号(consensus 上修)是否成熟有值(透明标 · writer 注册后数周累积)",
        ),
        sa.Column(
            "source",
            sa.Text,
            nullable=False,
            server_default="early_footprint_scoring",
            comment="写入方(EOD 打分 job)",
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("score_date", "code"),
        sa.CheckConstraint(
            "coverage_count >= 0 AND coverage_count <= 6",
            name="ck_early_footprint_coverage_range",
        ),
        sa.CheckConstraint(
            "composite_score >= 0",
            name="ck_early_footprint_score_nonneg",
        ),
        comment=(
            "DEC-109 Phase 1c · 观察层(candidate_pool active)EOD 吸筹/领先脚印打分 · "
            "6 源纯 SQL · 头号=consensus 上修起点 · 漏斗2 在 active 方向内按 composite_score 选股"
        ),
    )
    # 按码查历史(query_early_footprint(code=X) 取最新)
    op.create_index(
        "idx_early_footprint_code_date",
        "early_footprint_scores",
        ["code", sa.text("score_date DESC")],
    )


def downgrade() -> None:
    op.drop_index("idx_early_footprint_code_date", table_name="early_footprint_scores")
    op.drop_table("early_footprint_scores")
