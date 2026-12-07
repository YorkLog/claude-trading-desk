"""P3 regime 前置 + 三源合一 · regime_context 表(2026-05-30 · DEC-091)

Revision ID: 0033
Revises: 0032
Create Date: 2026-05-30

⚠️ DEC-091 钦定(2026-05-30)· post-V8 胜率优化 P3 · 触 DEC-085 哲学层(拍板-1 regime 前置)
   重大变更需用户当场拍板 · 不允许凭感觉删除
   详见 docs/decisions/DEC-091-winrate-p3-regime-prepend-2026-05-30.md

## 为什么新建独立表(而非混入 daily_regime)
   daily_regime(date PK)由 regime_check 06:00 写 · 是**战术 breadth 单源**(全 A 涨跌比 + 5 维)。
   P3 要做的是**三源合一**:breadth(战术)+ 宏观 four-box(战略 · 孤儿 regime_classifier 找归宿)
   + 汇金 ETF 代理(国家队护盘背离)→ 合成攻防档喂 r4_early_scan 链头(拍板-1)。
   两源时点/语义不同(daily_regime 是 06:00 morning · regime_context 是 16:30 evening 收盘后),
   且 daily_regime PK=date 会跟 regime_check 撞 ON CONFLICT · 混入会污染 breadth 单源语义。
   用户 2026-05-30 拍板:三源合一存**独立 regime_context 表**(镜像 DEC-087 benchmark_quotes 独立表范式)。

## 三源范围(用户 2026-05-30 拍板:三源 · 两融延 P5)
   - breadth(战术·PG 真):复用 regime_check 的 _compute_regime + up_pct
   - four-box(战略·孤儿归宿):china_macro_monthly CPI/PPI/M2(PG)+ PMI(akshare live)→ classify_regime
   - 汇金 ETF(国家队·代理):etf_fund_daily 宽基 + 沪深300 vs breadth 护盘背离 → accumulate/neutral/distribute
   - 两融余额:本期**不接**(PG 无日度融资融券表)· margin_signal 恒 NULL · source_presence 标缺位 · 延 P5 补 fetch

## Schema(date PK · 合成输出 + 三源 breakdown + 缺位元数据)
   合成输出(r4_early_scan 链头消费):composite_stance / offensive_defensive / composite_confidence
   三源 breakdown(可追溯 + 缺位 nullable):breadth_* / macro_* / national_team_signal / margin_signal
   元数据:source_presence JSONB(红线 9 不静默 + D8.5 缺位分级)/ reasons JSONB / computed_at

## 铁律 33(view-table parity)不适用
   regime_context 是**新表** · 无任何 view 引用(grep "regime_context" src/db/migrations
   仅本 migration 命中 · 0 view 依赖)· 故无需配套 refresh view。

## 真测验证(post-upgrade · 双库 china_invest + china_invest_test)
```sql
SELECT column_name FROM information_schema.columns WHERE table_name = 'regime_context';
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'regime_context'::regclass;
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "regime_context",
        sa.Column(
            "date",
            sa.Date,
            primary_key=True,
            comment="收盘日(summarize 此日收盘的 regime · r4_early_scan 次晨 03:30 读 latest)",
        ),
        # ── 合成输出(r4_early_scan 链头消费 · 拍板-1)──
        sa.Column(
            "composite_stance",
            sa.Text,
            nullable=False,
            comment="市场风险方向 risk_on/neutral/risk_off(三源加权)",
        ),
        sa.Column(
            "offensive_defensive",
            sa.Text,
            nullable=False,
            comment="找十倍股攻防档 offensive/balanced/defensive(攻防 = 风险方向 × 宏观风格)",
        ),
        sa.Column(
            "composite_confidence",
            sa.Integer,
            nullable=False,
            comment="1-10 · 按缺位源数 D8.5 降级",
        ),
        # ── 三源 breakdown(可追溯 · 缺位 nullable)──
        sa.Column(
            "breadth_regime",
            sa.Text,
            nullable=True,
            comment="战术 breadth bull/bear/sideways(复用 regime_check · None=daily_quotes 缺)",
        ),
        sa.Column(
            "breadth_up_pct",
            sa.Numeric,
            nullable=True,
            comment="全 A 涨股比例 0-1",
        ),
        sa.Column(
            "macro_quadrant",
            sa.Text,
            nullable=True,
            comment="four-box Q1/Q2/Q3/Q4 · None=宏观数据缺(china_macro/PMI 都缺)",
        ),
        sa.Column(
            "macro_label",
            sa.Text,
            nullable=True,
            comment="理想/过热/滞胀/衰退",
        ),
        sa.Column(
            "macro_growth_score",
            sa.Integer,
            nullable=True,
            comment="增长轴 -10~10(PMI+工业增加值+GDP)",
        ),
        sa.Column(
            "macro_inflation_score",
            sa.Integer,
            nullable=True,
            comment="通胀轴 -10~10(CPI+PPI)",
        ),
        sa.Column(
            "national_team_signal",
            sa.Text,
            nullable=True,
            comment="汇金代理 accumulate/neutral/distribute(护盘背离)· None=etf/指数缺",
        ),
        sa.Column(
            "margin_signal",
            sa.Text,
            nullable=True,
            comment="两融 risk_on/risk_off · P3 恒 NULL(延 P5 补 fetch)",
        ),
        # ── 元数据 ──
        sa.Column(
            "source_presence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="哪源在/缺 {breadth/macro/national_team/margin: bool}(红线 9 不静默 + D8.5)",
        ),
        sa.Column(
            "reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="人读理由 list(LLM 直接消费)",
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "composite_stance IN ('risk_on', 'neutral', 'risk_off')",
            name="ck_regime_ctx_stance",
        ),
        sa.CheckConstraint(
            "offensive_defensive IN ('offensive', 'balanced', 'defensive')",
            name="ck_regime_ctx_offdef",
        ),
        sa.CheckConstraint(
            "composite_confidence BETWEEN 1 AND 10",
            name="ck_regime_ctx_conf",
        ),
        sa.CheckConstraint(
            "macro_quadrant IS NULL OR macro_quadrant IN ('Q1', 'Q2', 'Q3', 'Q4')",
            name="ck_regime_ctx_quadrant",
        ),
        sa.CheckConstraint(
            "national_team_signal IS NULL "
            "OR national_team_signal IN ('accumulate', 'neutral', 'distribute')",
            name="ck_regime_ctx_nt",
        ),
        sa.CheckConstraint(
            "margin_signal IS NULL OR margin_signal IN ('risk_on', 'risk_off')",
            name="ck_regime_ctx_margin",
        ),
        comment=(
            "P3 三源合一 regime feed(DEC-091)· breadth 战术 + four-box 战略 + 汇金代理 "
            "→ 攻防档 · regime_context_build 16:30 写 · r4_early_scan 03:30 链头前置读"
        ),
    )


def downgrade() -> None:
    op.drop_table("regime_context")
