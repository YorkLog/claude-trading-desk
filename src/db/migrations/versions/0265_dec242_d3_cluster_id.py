"""0265 · expand:`market_mainline_daily.cluster_id` —— 市场主线簇的跨日整数句柄(DEC-239 D3 · 用户选 A · 2026-09-25)

## 病(AUDIT-2026-09-25 §6.3 病根 ④ · 第 2 批段一验证 `RECEIPT-2026-09-25-batch2-d3-d4.md` §2 / §3)

簇只有 `cluster_key`(概念码 / `reason:<词>`)。两槽撤腿要引「读数行 id」、周会簇级记分要按簇聚合、D1 / D2 要按簇写机械读数行 ——
全都没有一个整数句柄。段一验证把拍板字面(略)量了一遍:在写方口径(概念全体成员)下它与
「同 `cluster_key`」完全同值(top-12 持续率 37%);跨概念 fallback 能把真持续簇召回拉到 96% 但 21~26% 的新簇会误继承。
用户选 **A**:`cluster_id` **只按同 key 继承**(前一数据日同 key 行的 id;否则新 id)· 零误链;`streak_days` / `cluster_history`
照旧按概念成员算(它们本来就不依赖前日行);D4 的龙头断板改读今日行 `cluster_history` 的昨日项。

## 表

- `cluster_id BIGINT NULL`:写方 16:20 / 20:02 同日两班保持同 id(同日重写先读回已有 id);存量行由
  `market_mainline_daily.backfill_cluster_ids` 按同一规则回填(只 UPDATE 这一列,不重算行)。
- 序列 `market_mainline_cluster_id_seq` = 新 id 的唯一来源。
- 索引 `(trade_date, cluster_id)`:两槽 `distribution:<cluster_id>` / 周会按 id 聚合的读口。

expand-only(铁律 35);2026-09-25 现查无 view 引用本表(铁律 33 不触发)。downgrade 只删列 / 索引 / 序列。

Revision ID: 0265
Revises: 0264
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0265"
down_revision: str | Sequence[str] | None = "0264"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "market_mainline_daily"
_SEQ = "market_mainline_cluster_id_seq"
_IDX = "ix_market_mainline_daily_date_cluster_id"


def upgrade() -> None:
    op.execute(f"CREATE SEQUENCE IF NOT EXISTS {_SEQ}")
    op.add_column(
        _TABLE,
        sa.Column(
            "cluster_id",
            sa.BigInteger(),
            nullable=True,
            comment=(
                "簇跨日整数句柄(DEC-239 D3 选 A · 2026-09-25):前一数据日同 cluster_key 行的 id 继承,否则取序列新值;"
                "同日两班保持同 id;不做跨概念 fallback(段一验证 21~26% 误链)"
            ),
        ),
    )
    op.create_index(_IDX, _TABLE, ["trade_date", "cluster_id"])


def downgrade() -> None:
    op.drop_index(_IDX, table_name=_TABLE)
    op.drop_column(_TABLE, "cluster_id")
    op.execute(f"DROP SEQUENCE IF EXISTS {_SEQ}")
