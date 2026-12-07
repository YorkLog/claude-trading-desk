"""0268 · expand:新表 `entry_band_daily` —— 弹性入场带的机器账(DEC-244 D12 · 2026-09-25 用户拍板)

## 病(九月现查 · DEC-244 §3)

30 条 executable 买腿的固定触发价比执行日最低价高 1.9%(中位)、与当日 VWAP 持平;真 fired 的 15 条成交价比 VWAP
高 0.66%、比最低价高 2.1%;突破腿多在早盘冲高时 fired 然后回落,回踩腿常挂得太远没到;只有 13/30 条腿当日碰到触发价。
「带内买 vs 固定价买」此前**没有账**。

## 表

`entry_band_daily(trade_date, trigger_id)` 一腿一日一行:首次算带时刻 / 最新带 [floor, ceil] · 锚 · tone · 读数快照 ·
三个假设成交价(`fixed_px` = fired_price × SLIP_BUY · `band_px` = 首次落在 VWAP 锚带内的现价 · `close_px` = 当日收盘)
与各自的 t1 / t3 / t5(19:10 `playbook_outcomes_backfill` 同一班同一算式回填)。写方 `entry_band_ledger`(挂在
`intraday_readings_job` 每 5 分钟 + `auction_trigger` 09:26);读方 执行卡 / 卡二 / 就绪包 / 周会 §3。

expand-only(铁律 35):只建表;downgrade drop 表。

Revision ID: 0268
Revises: 0267
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0268"
down_revision: str | Sequence[str] | None = "0267"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "entry_band_daily"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("trigger_id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("trigger_type", sa.Text(), nullable=True),
        sa.Column("leg", sa.Text(), nullable=True),
        sa.Column("trigger_value", sa.Numeric(14, 4), nullable=True),
        sa.Column("playbook_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("first_band_at", sa.Text(), nullable=False, comment="首次算带时刻 HH:MM(北京)"),
        sa.Column("last_band_at", sa.Text(), nullable=False),
        sa.Column("ticks", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("band_floor", sa.Numeric(14, 4), nullable=True),
        sa.Column("band_ceil", sa.Numeric(14, 4), nullable=True),
        sa.Column("band_anchor", sa.Numeric(14, 4), nullable=True),
        sa.Column("anchor_kind", sa.Text(), nullable=True, comment="vwap / open / auction"),
        sa.Column("half_pct", sa.Numeric(6, 3), nullable=True),
        sa.Column(
            "tone", sa.Text(), nullable=True, comment="strong / neutral / weak · 沪深300 ±TONE_PCT"
        ),
        sa.Column("hs300_pct", sa.Numeric(8, 3), nullable=True),
        sa.Column("price_at_last", sa.Numeric(14, 4), nullable=True),
        sa.Column(
            "readings", postgresql.JSONB(), nullable=True, comment="最新一轮读数快照(只印不判)"
        ),
        sa.Column(
            "in_band_first_at", sa.Text(), nullable=True, comment="现价首次落在 VWAP 锚带内的时刻"
        ),
        sa.Column("band_px", sa.Numeric(14, 4), nullable=True, comment="带内口径假设成交价"),
        sa.Column(
            "fixed_px",
            sa.Numeric(14, 4),
            nullable=True,
            comment="固定口径 = fired_price × SLIP_BUY",
        ),
        sa.Column("fired_at_hhmm", sa.Text(), nullable=True),
        sa.Column("close_px", sa.Numeric(14, 4), nullable=True, comment="当日收盘(回填)"),
        sa.Column("t1_fixed", sa.Numeric(10, 4), nullable=True),
        sa.Column("t3_fixed", sa.Numeric(10, 4), nullable=True),
        sa.Column("t5_fixed", sa.Numeric(10, 4), nullable=True),
        sa.Column("t1_band", sa.Numeric(10, 4), nullable=True),
        sa.Column("t3_band", sa.Numeric(10, 4), nullable=True),
        sa.Column("t5_band", sa.Numeric(10, 4), nullable=True),
        sa.Column("t1_close", sa.Numeric(10, 4), nullable=True),
        sa.Column("t3_close", sa.Numeric(10, 4), nullable=True),
        sa.Column("t5_close", sa.Numeric(10, 4), nullable=True),
        sa.Column("backfilled_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", "trigger_id", name="pk_entry_band_daily"),
    )
    op.create_index(
        "ix_entry_band_daily_pending_tn",
        _TABLE,
        ["trade_date"],
        postgresql_where=sa.text("t5_close IS NULL"),
    )
    op.create_index("ix_entry_band_daily_code", _TABLE, ["code", "trade_date"])
    op.execute(
        f"COMMENT ON TABLE {_TABLE} IS "
        "'DEC-244 D12 · 弹性入场带机器账 · 一腿一日一行 · 固定 / 带内 / 收盘三口径 tN 由 19:10 回填同源算 · 只印不改扳机不下单'"
    )


def downgrade() -> None:
    op.drop_index("ix_entry_band_daily_code", table_name=_TABLE)
    op.drop_index("ix_entry_band_daily_pending_tn", table_name=_TABLE)
    op.drop_table(_TABLE)
