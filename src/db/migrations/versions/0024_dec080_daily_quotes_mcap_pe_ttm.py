r"""DEC-080 · daily_quotes 表加 mcap_yi + pe_ttm + total_shares + 重命名 pe→pe_static(2026-05-24 ship)

Revision ID: 0024
Revises: 0023
Create Date: 2026-05-24

✅ DEC-080 钦定(用户2026-05-24 周日拍板"按合适顺序一次性全部执行完毕")
   ⚠️ 触发:5/24 报告 reports/2026-05-24_storage_chain_ad_hoc_comprehensive.md
             8 只票 mcap/PE 错 5-7x ·用户当场抓出 · 投资被误导风险

## 真核根因(3-Why 完整 · 详 docs/decisions/DEC-080-*.md)

- Layer A · fetch_daily_quotes_eod 写 em "市盈率-动态" = pe_static 到 daily_quotes.pe
- Layer B · query_daily_quotes MCP description 0 标 pe_static 语义 · LLM 当 ttm 用
- Layer C · 28 SKILL.md/INSTRUCTIONS.md 0 mcap+PE_TTM verify hard gate

## 本 migration 改动(纯 schema · 不动数据)

1. RENAME COLUMN daily_quotes.pe → pe_static
   · 真核语义 = em "市盈率-动态"(用上年净利推 · 高增长股 Q1 暴增后跟 ttm 差 2-5x)
   · 已存 1,688,839 行数据 0 丢失 · 列名改 · 值不动

2. ADD COLUMN pe_ttm NUMERIC NULL
   · trailing 12 月真核 PE · 来源 get_realtime_quote_extended(腾讯 GBK)+ baostock peTTM 历史 backfill
   · 5/24 起新数据写入 · 历史 backfill 由 scripts/backfill_dec080_*.py 异步

3. ADD COLUMN mcap_yi NUMERIC NULL
   · 总市值(亿)真核 · 来源 get_realtime_quote_extended.mcap_yi 字段
   · 5/24 起新数据写入 · 历史 backfill 算 close × total_shares / 1e8 近似(1-2 天偏移 acceptable)

4. ADD COLUMN total_shares NUMERIC NULL
   · 总股本(股 · 不是亿)· get_realtime_quote_extended 真核 mcap_yi/price ratio 拼 · baostock 真核也含
   · 5/24 起新数据写入 · 历史 backfill 走 akshare stock_share_change_em + 5/24 当下 stock_individual_info_em 拼

## 兼容性

- daily_quotes 表当前 1,688,839 行 · 5,207 unique 股 · 1.5 年覆盖 97.9%
- RENAME pe → pe_static · PostgreSQL 16 真核 ALTER 0 数据丢失 · 列内值不动
- 3 新列 NULL allowed · 既有行真核全 NULL · 0 风险
- pe 列名改 · 真核 reader 全仓 grep 真核 16 file · Phase B 配套真核改

## PG 真核兼容性 verify(2026-05-24 真测)

- PG version: 16.13 ✅
- views referencing daily_quotes: **0**(grep "CREATE VIEW.*daily_quotes" 真核 0 匹配)
- 铁律 33 真核不触发(0 view refresh 风险)
- 真核 reader 全仓 grep daily_quotes.pe 真核 16 file · Phase B 同 commit 真核改

## 真测验证(post-upgrade)

```sql
-- 1. 列重命名成功 + 3 新列加成功
\d daily_quotes
-- 期望:code/trade_date/open/high/low/close/volume/amount/pe_static/pb/turnover_rate/pe_ttm/mcap_yi/total_shares

-- 2. 历史数据 0 丢失 + pe_static 值跟原 pe 相同
SELECT COUNT(*) FROM daily_quotes WHERE pe_static IS NOT NULL;
-- 期望:接近原 pe IS NOT NULL count

-- 3. 3 新列真核全 NULL(等 Phase C fetch_daily_quotes_eod 5/26 周一 fire 起新写)
SELECT COUNT(*) FROM daily_quotes WHERE pe_ttm IS NOT NULL;
-- 期望:0(等 5/26 fire 后非 0)
```

## 防回归铁律

- 铁律 11 · pe → pe_static 真核命名变更 · 任何 reader 改前 grep DEC-080
- 铁律 33 · 加列必 refresh view · 真核 verify 0 view 引用 daily_quotes · 不触发
- 铁律 32 · 已知 bug 绝不推后修复 · DEC-080 marathon ship 治本
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ────────────────────────────────────────────────────────────
    # 1 · RENAME COLUMN daily_quotes.pe → pe_static
    # PostgreSQL 真核 ALTER TABLE RENAME COLUMN 真核 0 数据丢失 · 仅列名改
    # ────────────────────────────────────────────────────────────
    op.alter_column("daily_quotes", "pe", new_column_name="pe_static")

    # ────────────────────────────────────────────────────────────
    # 2 · ADD COLUMN pe_ttm NUMERIC NULL
    # trailing 12 月 PE · get_realtime_quote_extended.pe_ttm 真核字段
    # ────────────────────────────────────────────────────────────
    op.add_column(
        "daily_quotes",
        sa.Column("pe_ttm", sa.Numeric, nullable=True),
    )

    # ────────────────────────────────────────────────────────────
    # 3 · ADD COLUMN mcap_yi NUMERIC NULL
    # 总市值(亿)· get_realtime_quote_extended.mcap_yi 真核字段
    # ────────────────────────────────────────────────────────────
    op.add_column(
        "daily_quotes",
        sa.Column("mcap_yi", sa.Numeric, nullable=True),
    )

    # ────────────────────────────────────────────────────────────
    # 4 · ADD COLUMN total_shares NUMERIC NULL
    # 总股本(股)· akshare stock_individual_info_em.总股本 真核字段
    # ────────────────────────────────────────────────────────────
    op.add_column(
        "daily_quotes",
        sa.Column("total_shares", sa.Numeric, nullable=True),
    )


def downgrade() -> None:
    # 反序 · 防 PG 残留
    op.drop_column("daily_quotes", "total_shares")
    op.drop_column("daily_quotes", "mcap_yi")
    op.drop_column("daily_quotes", "pe_ttm")
    op.alter_column("daily_quotes", "pe_static", new_column_name="pe")
