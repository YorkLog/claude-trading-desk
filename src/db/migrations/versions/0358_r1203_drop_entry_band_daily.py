"""0358 · contract:DROP 退役表 entry_band_daily(DEC-342 A-12 死件确认 · 普查 DEAD-CENSUS 第 7 项 · 写方 11-20 起零调用 · 读方 DEC-342 删)

按铁律 35 expand / contract:DEC-342 的 0355 ~ 0357 都是 expand,已于 12-04 05:48 合入部署;调度器(06:43)与桌面应用(10:02 · 用户)
都已重启、旧代码不再跑之后,本迁移单独合入部署。

表现状(收口评审 §A1 · 生产只读现查 @2026-12-04):132 行(09-30 ~ 11-20)纯历史 · 外键出向入向 0 · 视图 / 物化视图依赖 0 ·
触发器 0 · 引用它的函数 0 · 索引三个(`pk_entry_band_daily` · `ix_entry_band_daily_pending_tn` · `ix_entry_band_daily_code`)与 0268 一致。
DROP 前已导出 132 行 37 列留底:`docs/audits/review-1203/evidence/entry_band_daily-20261204.csv`(COPY … CSV HEADER · 按 trade_date, trigger_id 排序)。
回滚 = downgrade(照 0268 原样建空表 + 两个索引 + 表注释)→ 用 `COPY entry_band_daily FROM STDIN WITH (FORMAT csv, HEADER true)` 把那份 csv 导回。

同一次部署摘掉的读方:`src/fetch/data_vitals.py` 停写表排除名单那一项 · `config/data_dictionary.yaml` 那一段 ·
`config/expected_set_baseline.json` 那一行 · `tests/unit/fetch/test_r1203_e_task_stopped.py` 入场带那条改钉「名单里不在 · src 无写方」·
`docs/MAP-DATA.md` 那一行改「已删表」。`docs/generated/TABLES.md` 由 18:05 定时生成按库现状重出。

Revision ID: 0358
Revises: 0357
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0358"
down_revision: str | Sequence[str] | None = "0357"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "entry_band_daily"


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_entry_band_daily_pending_tn")
    op.execute("DROP INDEX IF EXISTS ix_entry_band_daily_code")
    op.drop_table(_TABLE)  # 连 pk_entry_band_daily


def downgrade() -> None:
    from importlib import import_module

    # 原样建表 + 两个索引 + 表注释(0268 的 upgrade 可导入可调用 · 收口评审 §A1 实测)· 数据不回
    import_module("src.db.migrations.versions.0268_dec244_entry_band_daily").upgrade()
