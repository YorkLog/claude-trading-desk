"""DEC-076 · TRUNCATE rule_engine_logs 22845 死行(2026-05-21 治本 P2)

Revision ID: 0021
Revises: 0020
Create Date: 2026-05-21

✅ DEC-076 钦定(2026-05-21)· 体检 2026-05-21 § 5 #8 治本
   ⚠️ DEC-065 (2026-05-09) 砍 rule_engine 写入路径 · rule_engine_logs 真核 2026-05-09 后死透
   ⚠️ 22845 行死数据真核占 DuckDB 空间 + 周月复盘 grep 噪声
   ⚠️ 重大变更需用户当场拍板 · 已拍板治本(2026-05-21)

防回归铁律 11:任何"看似冗余"字段删除前必先 grep DEC-* + 读决策档案

## 设计

走 TRUNCATE 而非 DROP:
- TRUNCATE 真核保留 schema(downgrade 真核 no-op 即可)
- 数据真核清空 · 22845 → 0 行
- DEC-065 砍了写入路径 · 表真核**不再有新数据**(future-proof)
- 历史 audit 真核走 weekly_pg_dump(每周日 02:00 · git lineage)

## 真测 verify

`uv run alembic upgrade head` 真核 ship 后:
- PG rule_engine_logs 真核 0 行
- 5/22 0:30 CST mirror cron 真核 sync 0 行(DuckDB rule_engine_logs 也清空)
- DEC-076 P2 治本完成

## 兼容性

- DEC-076 治本前 22845 行死数据 → 治本后 0 行
- DEC-065 砍 hook system 后真核**无新写入** · 永久空表
- DuckDB mirror 真核继续 sync(MIRROR_TABLES 仍含 rule_engine_logs 真核空表 · 1273 → 0 行真核 expected)
"""

from __future__ import annotations

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # TRUNCATE 真核清 22845 死行 · 保留 schema(downgrade no-op)
    # DEC-065 砍 rule_engine 后真核无新写入 · 永久空表
    op.execute("TRUNCATE TABLE rule_engine_logs RESTART IDENTITY CASCADE")


def downgrade() -> None:
    # downgrade no-op · 22845 死数据真核已清 · 无法 recreate(数据已死)
    # 真核需要历史 audit · 走 weekly_pg_dump 真核 git lineage(每周日 02:00)
    pass
