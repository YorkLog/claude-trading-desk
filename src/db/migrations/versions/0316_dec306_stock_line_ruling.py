"""0316 · expand:新表 `stock_line_ruling` —— 模型裁「这只票市场按哪条线交易」的登记账(DEC-306 一票一源 v2 · 2026-10-26)

## 病

「这只票归哪条线」是判断(市场把它当什么标的交易)。机器按落库说法认(`home_line.home_of`:涨停原因 · 板块异动快讯 ·
自家快讯 / 公告 · 主驱动),拿不准的(只有快讯 / 只有主驱动 · 原因靠后面的词定的 · 同一场说法指向两条线 · 与之前的裁定不一致)
标「待裁」—— 待裁的要模型裁,裁了要成为全系统的标准(用户 10-26(略))。

## 表

一次裁定一行:`(trade_date, code, source_task)` 唯一(同场同票再裁 = 覆盖)。
- `trade_date` = 裁的是哪一个数据日的归属(研判场 = 数据日;作战台盘中 = 当天场次)
- 裁到的线:`cluster_key` / `cluster_id` / `cluster_name`(主线页的线或当天强概念);`is_none` = 裁「个股行情」(不归任何线)
- `evidence` = 带来源标的依据(jsonb 文本数组 · ≥1 条);`falsifier` = 证伪一句
- `prev_*` = 裁之前的归属(机器认的或更早的裁定 · 周会念「改了机器 m」)
写方 = MCP `record_line_ruling`(研判场市场主线席 · 作战台执行官);读方 = `home_line.load_evidence`(档 −1 证据 · 全系统认线同一入口)
+ MCP `query_line_attribution`(归属总表 · 周会)。

expand-only(铁律 35)。

Revision ID: 0316
Revises: 0315
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0316"
down_revision: str | Sequence[str] | None = "0315"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "stock_line_ruling"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trade_date", sa.Date(), nullable=False, comment="裁的是哪个数据日 / 场次的归属"),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("source_task", sa.Text(), nullable=False),
        sa.Column("cluster_key", sa.Text(), nullable=True, comment="裁到的线(簇码 · is_none 时空)"),
        sa.Column("cluster_id", sa.BigInteger(), nullable=True),
        sa.Column("cluster_name", sa.Text(), nullable=True),
        sa.Column(
            "is_none",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="裁「个股行情」= 不归任何线",
        ),
        sa.Column("evidence", sa.dialects.postgresql.JSONB(), nullable=False),
        sa.Column("falsifier", sa.Text(), nullable=False),
        sa.Column("prev_cluster_key", sa.Text(), nullable=True),
        sa.Column("prev_basis", sa.Text(), nullable=True),
        sa.Column("prev_pending", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.UniqueConstraint("trade_date", "code", "source_task", name="uq_stock_line_ruling"),
        sa.CheckConstraint(
            "(is_none AND cluster_key IS NULL) OR (NOT is_none AND cluster_key IS NOT NULL)",
            name="ck_slr_line_or_none",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(evidence) = 'array' AND jsonb_array_length(evidence) >= 1",
            name="ck_slr_evidence_nonempty",
        ),
        sa.CheckConstraint("length(falsifier) >= 6", name="ck_slr_falsifier"),
    )
    op.create_index("ix_stock_line_ruling_code_date", _TABLE, ["code", "trade_date"])
    op.create_index("ix_stock_line_ruling_date", _TABLE, ["trade_date"])
    op.execute(
        f"COMMENT ON TABLE {_TABLE} IS "
        "'DEC-306 一票一源 v2 · 模型裁「这只票市场按哪条线交易」的登记账 · 一次裁定一行 · 裁了 = 全系统认线的档 −1 证据 · "
        "写方 MCP record_line_ruling(研判场市场主线席 / 作战台)· 读方 home_line.load_evidence + query_line_attribution'"
    )


def downgrade() -> None:
    op.drop_index("ix_stock_line_ruling_date", table_name=_TABLE)
    op.drop_index("ix_stock_line_ruling_code_date", table_name=_TABLE)
    op.drop_table(_TABLE)
