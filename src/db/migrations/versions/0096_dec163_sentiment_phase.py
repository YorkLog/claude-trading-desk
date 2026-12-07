"""DEC-163 批 3 · 情绪五相状态机独立表 sentiment_phase_daily(2026-07-12)

Revision ID: 0096
Revises: 0095
Create Date: 2026-07-12

⚠️ DEC-163 钦定(2026-07-12 · 用户四题拍板 Q4a)· 情绪相位调制三轨信封与赔率先验
   重大变更需用户当场拍板 · 不允许凭感觉删除
   详见 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §5 批 3 + §6 相位调制细则

## 为什么新建独立表(而非扩 regime_context)
   regime_context(0033)= 三源合一「风险方向/攻防档」(breadth+宏观+汇金 · 18:00/20:30 双槽),
   语义是**中长期 risk-on/off**;情绪五相(冰点/修复/发酵/高潮/退潮)是**打板/短线情绪周期**
   (涨停生态指标 · 15:12/20:00 双槽),两者时点/输入/消费方都不同。混入 regime_context 会
   污染三源加权语义(margin P3-3 信息性接入时同理由拆分)。镜像 0033 独立表先例。

## 双槽写入(镜像 regime 18:00 + 20:30 rebuild 范式)
   - 15:12 intraday 槽:ak.stock_zt_pool_em + stock_zt_pool_zbgc_em(炸板池)+ spot em 实时
     (溢价 = T-1 limit_list_daily 涨停股 × 实时价)· 赶上全链下游(eod_log 15:30 起)
   - 20:00 verified 槽:limit_list_daily T-0 真值(tushare 19:40 已灌)ON CONFLICT 刷新
   - slot 列标记最后写入槽 · 消费方可辨读到的是实时版还是真值版

## 5 输入指标(主档 §6 机器判定输入)
   limit_up_count(涨停家数)/ max_board_height(最高连板)/ blowup_rate(炸板率 0-1)/
   yesterday_limit_premium(昨涨停今日平均溢价 % = 赚钱效应)/ theme_top1_share(题材集中度 0-1)

## 铁律 33(view-table parity)不适用
   sentiment_phase_daily 是**新表** · 0 view 依赖 · 无需配套 refresh view。
   铁律 35:纯 expand(新表)· 部署 = migration → pm2 重启 →(query MCP 改动)用户重启 app。

## 真测验证(post-upgrade · 双库 china_invest + china_invest_test)
```sql
SELECT column_name FROM information_schema.columns WHERE table_name = 'sentiment_phase_daily';
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'sentiment_phase_daily'::regclass;
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0096"
down_revision = "0095"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sentiment_phase_daily",
        sa.Column(
            "date",
            sa.Date,
            primary_key=True,
            comment="交易日(15:12 intraday 槽写 · 20:00 verified 槽 ON CONFLICT 刷新)",
        ),
        sa.Column(
            "phase",
            sa.Text,
            nullable=False,
            comment="五相 ice冰点/repair修复/ferment发酵/climax高潮/ebb退潮(机器判定 · 主档 §6)",
        ),
        sa.Column(
            "slot",
            sa.Text,
            nullable=False,
            comment="最后写入槽 intraday(15:12 实时)/ verified(20:00 limit_list_daily T-0 真值)",
        ),
        # ── 5 输入指标(可追溯 · 缺位 nullable · 红线 9 不静默)──
        sa.Column(
            "limit_up_count",
            sa.Integer,
            nullable=True,
            comment="涨停家数(intraday=zt_pool_em · verified=limit_list_daily U 行数)",
        ),
        sa.Column(
            "max_board_height",
            sa.Integer,
            nullable=True,
            comment="最高连板数(intraday=zt_pool 连板数 max · verified=limit_times max)",
        ),
        sa.Column(
            "blowup_rate",
            sa.Numeric,
            nullable=True,
            comment="炸板率 0-1 = 炸板数/(涨停+炸板)(intraday=zbgc 池 · verified=Z 行)",
        ),
        sa.Column(
            "yesterday_limit_premium",
            sa.Numeric,
            nullable=True,
            comment="昨涨停今日平均溢价 %(T-1 U 股 × T-0 价)= 赚钱效应核心标尺",
        ),
        sa.Column(
            "theme_top1_share",
            sa.Numeric,
            nullable=True,
            comment="涨停池 top1 行业占比 0-1(题材集中度 · 发酵判定输入)",
        ),
        # ── 元数据 ──
        sa.Column(
            "inputs_presence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="哪指标在/缺 {zt_pool/blowup_pool/premium/theme/history: bool}(D8.5 缺位分级)",
        ),
        sa.Column(
            "reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="判定理由 list(LLM 直接消费 · 含命中条款与数值)",
        ),
        sa.Column(
            "computed_at",
            sa.TIMESTAMP(timezone=False),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "phase IN ('ice', 'repair', 'ferment', 'climax', 'ebb')",
            name="ck_sentiment_phase_enum",
        ),
        sa.CheckConstraint(
            "slot IN ('intraday', 'verified')",
            name="ck_sentiment_phase_slot",
        ),
        sa.CheckConstraint(
            "blowup_rate IS NULL OR (blowup_rate >= 0 AND blowup_rate <= 1)",
            name="ck_sentiment_phase_blowup",
        ),
        sa.CheckConstraint(
            "theme_top1_share IS NULL OR (theme_top1_share >= 0 AND theme_top1_share <= 1)",
            name="ck_sentiment_phase_theme",
        ),
        comment=(
            "DEC-163 批 3 · 情绪五相状态机(冰点/修复/发酵/高潮/退潮)· "
            "sentiment_phase_daily 15:12+20:00 双槽写 · 调制三轨信封/赔率先验/哨兵升级/兑现窗 · "
            "调制走「降级不撤防+必推卡」· 相位恢复不自动升档(次日 r4_final 重新武装)"
        ),
    )


def downgrade() -> None:
    op.drop_table("sentiment_phase_daily")
