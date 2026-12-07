"""0329 · expand:`chip_cost_tushare_daily` 加 (code, trade_date DESC) 索引(2026-11-06 筹码换源 · 用户 11-06 拍板)

## 为什么

筹码换源(审计 `docs/audits/AUDIT-2026-11-06-data-fetch-inventory.md` §四 A1):iFinD 问财 `chip_distribution_daily` 18:40 / 21:40
两班停用,全部读方改读 tushare `cyq_perf` 单写的 `chip_cost_tushare_daily`(0272 建 · 2019-01-02 起 1,902 个交易日 · ≈ 900 万行)。
那张表只有主键 (trade_date, code),而读方大半是「这几只票的近 N 日序列」(证据包 250 日宽度分位 · 深页 20 日 · MCP 单票 365 日 ·
kill 预核最近一日)。现查 @2026-11-06 20:1x:300 只 × 420 天窗口在本表 **12.7 秒**,同一查询在有 (code, trade_date DESC) 索引的
`chip_distribution_daily` 上 0.16 秒 ⇒ 补同形索引(与 `ix_chip_distribution_code_date` 同列序)。

## 怎么建

`CREATE INDEX CONCURRENTLY`(不锁写 · 唯一写方是 19:40 / 21:30 / 21:40 三班 tushare 晚间槽,部署窗避开即可)⇒ 必须在 autocommit 块里跑。
expand-only(铁律 35):只加索引,不动列 · 不动数据;downgrade 删索引。

Revision ID: 0329
Revises: 0328
"""

from __future__ import annotations

from alembic import op

revision = "0329"
down_revision = "0328"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_chip_cost_tushare_code_date "
            "ON chip_cost_tushare_daily (code, trade_date DESC)"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_chip_cost_tushare_code_date")
