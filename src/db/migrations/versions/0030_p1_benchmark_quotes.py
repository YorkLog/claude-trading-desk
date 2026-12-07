"""P1 学习闭环总闸 · benchmark_quotes 指数日线表(2026-05-30 · DEC-087)

Revision ID: 0030
Revises: 0029
Create Date: 2026-05-30

⚠️ DEC-087 钦定(2026-05-30)· post-V8 胜率优化 P1 总闸 refresh_tn_returns 配套
   重大变更需用户当场拍板 · 不允许凭感觉删除
   详见 docs/decisions/DEC-087-winrate-p1-tn-returns-closed-loop-2026-05-30.md

## 为什么新建独立表(而非混入 daily_quotes)
   alpha = 个股 T+N return − 沪深300(000300)T+N return(decisions.py:321 钦定单一基准)。
   但 daily_quotes 只存个股(数据源 ak.stock_zh_a_spot_em 是个股接口 · 不含指数)·
   alpha 算不出 → backtest_aggregator.recommended_priors(读 t20_alpha)恒空 → 1c 真先验空转。
   用户 2026-05-30 拍板:指数日线存**独立 benchmark_quotes 表**(不污染个股表语义)·
   benchmark_quotes.get_benchmark_tn_return 复用 daily_quotes 同款 OFFSET 交易日逻辑算基准 return。

## Schema(镜像 daily_quotes 但精简 · 指数无 pe/pb/mcap 语义)
   benchmark_quotes(code / name / trade_date / open / high / low / close / volume / amount)
   复合 PK (code, trade_date) · 正好支撑 get_benchmark_tn_return 的
   `WHERE code=%s AND trade_date>%s ORDER BY trade_date LIMIT 1 OFFSET n-1` 点查。
   P1 alpha 只用 000300 · 同时 seed 一组宽基(000905/399006/000852/000001)为 P3 regime 复用。

## 铁律 33(view-table parity)不适用
   benchmark_quotes 是**新表** · 无任何 view 引用(grep "benchmark_quotes" src/db/migrations
   仅本 migration 命中 · 0 view 依赖)· 故无需配套 refresh view。

## 真测验证(post-upgrade)
```sql
SELECT column_name FROM information_schema.columns WHERE table_name = 'benchmark_quotes';
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'pk_benchmark_quotes';
```
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "benchmark_quotes",
        sa.Column("code", sa.Text, nullable=False, comment="指数代码(裸 6 位 · 如 000300)"),
        sa.Column("name", sa.Text, comment="指数名(人读 · 如 沪深300)"),
        sa.Column("trade_date", sa.Date, nullable=False, comment="交易日"),
        sa.Column("open", sa.Numeric, comment="开盘点位"),
        sa.Column("high", sa.Numeric, comment="最高点位"),
        sa.Column("low", sa.Numeric, comment="最低点位"),
        sa.Column("close", sa.Numeric, comment="收盘点位(算 T+N return 用此列)"),
        sa.Column("volume", sa.BigInteger, comment="成交量(指数成分加总 · BIGINT 防溢出)"),
        sa.Column("amount", sa.Numeric, comment="成交额(元)"),
        sa.PrimaryKeyConstraint("code", "trade_date", name="pk_benchmark_quotes"),
        comment=(
            "P1 学习闭环总闸 · 指数日线(alpha 基准源 · DEC-087)· "
            "refresh_tn_returns 算 alpha=个股 return−000300 return 用"
        ),
    )


def downgrade() -> None:
    op.drop_table("benchmark_quotes")
