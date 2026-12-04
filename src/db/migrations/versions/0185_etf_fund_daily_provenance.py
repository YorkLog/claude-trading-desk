"""0185 · `etf_fund_daily` 补 provenance 两列(2026-08-30 · `pending_work#285`)

## 为什么现在才需要

0184 给主表加了 `fund_scale_yuan`(ETF 规模 · ETF 申赎方向的分子),同批把
`config/ifind_field_mapping.yaml` 的 `etf_fund_daily` 改成 `target_table: etf_fund_daily`
—— iFinD 从写**镜像**改为直写主表。而 `ifind_supplement._upsert_rows` 会**无条件**
auto-fill `ifind_pulled_at`,主表没有这一列 ⇒ 每一行都 `UndefinedColumn` 失败。

⇒ 与 0183 给 `company_profile` / `actual_controller_snapshot` 补这两列**同一个动作、
同一个理由**:镜像本来就有 provenance,升格直写主表时不能把它丢了
(0183 原文:「provenance 不能在升格中丢」)。

## 为什么要改直写(镜像那张是纯空壳)

现查 2026-08-30:

| 表 | 行 | 内容列填充 | 读方 |
|---|---:|---|---|
| `ifind_etf_fund_daily`(镜像) | 93,895 | **5 个内容列全部 0%** | **零** |
| `etf_fund_daily`(主) | 108,002 | unit_nav 97.2% / fund_name 100%(06:30 sina backfill) | 有 |

⚠️ **B4 镜像表清单把 `etf_fund_daily` 归在 B 组「合并 · 主源 iFinD」是错的** ——
那条裁定的依据是「93,895 vs 108,002,两边日更」= **只数行数没看内容**,
与该文件订正横幅里 A 组那场事故(把 106 行真数据覆盖成 NULL)**是同一个错**。
照它执行会用 93,895 行空壳覆盖主表真数据。⇒ 镜像实为 D 组孤儿。

## 安全性

- 铁律 35 expand/contract:**纯 add column**,两列 nullable ⇒ 旧代码零影响
- 铁律 33:`etf_fund_daily` 现查 `pg_views` 零依赖 view
- 存量 108,002 行的两列为 NULL = 如实表示「这些行不是 iFinD 写的」(它们来自 sina backfill)

Revision ID: 0185
Revises: 0184
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0185"
down_revision = "0184"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("etf_fund_daily", sa.Column("source_vendor", sa.Text(), nullable=True))
    op.add_column(
        "etf_fund_daily",
        sa.Column("ifind_pulled_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN etf_fund_daily.source_vendor IS "
        "'行级溯源:哪一家写的这一行。NULL = 2026-08-30 之前的存量(06:30 sina backfill)。'"
    )


def downgrade() -> None:
    op.drop_column("etf_fund_daily", "ifind_pulled_at")
    op.drop_column("etf_fund_daily", "source_vendor")
