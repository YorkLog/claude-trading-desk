"""0261 · expand:新表 `volume_surge_daily` —— 盘中放量 T1 信息卡的结果账(DEC-239 G12 · 2026-09-25)

## 病(AUDIT-2026-09-25 收尾补记 · 总方案 2.C G12)

`volume_surge_watch` 每日推 11~17 张放量卡(09-16 起),命中票只落 `intraday_analysis(task_id='volume_surge_watch')`
的 data_layer JSON(每 5 分钟一行、含全部 hits · 只为当日去重与两槽读数),**没有一张按 (trade_date, code) 一行、
带 t1 / t5 的结果账** ⇒ 周会 §3 念不出「放量卡命中率 · 首次命中后 t5」,一张每天推 15 次的卡的价值从没被量过。

## 表

`volume_surge_daily(trade_date, code)` 一票一日一行 = **首次**命中那一刻的读数(时刻 / 比值 / 累计额 / 20 日均额 / 价 / 涨幅 /
桶 / 追高 / 红旗 / 距点火 / 早盘否),`t1_ret / t3_ret / t5_ret` 以 `price_at_hit` 为 basis、由 19:10 `playbook_outcomes_backfill`
同一班同一算式(`daily_quotes` 交易日序 close)回填。写方 `volume_surge_watch.persist_first_hits`(同票当日只写一次 ·
ON CONFLICT DO NOTHING);读方 周会 §3 + 18:20 日报可选。

expand-only(铁律 35):只建表;downgrade drop 表。

Revision ID: 0261
Revises: 0260
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0261"
down_revision: str | Sequence[str] | None = "0260"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "volume_surge_daily"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("first_hit_at", sa.Text(), nullable=False, comment="首次命中时刻 HH:MM(北京)"),
        sa.Column(
            "cum_amt_ratio",
            sa.Numeric(10, 3),
            nullable=True,
            comment="当日累计成交额 ÷ 前 20 日日均",
        ),
        sa.Column("cum_amount_yi", sa.Numeric(14, 3), nullable=True),
        sa.Column("avg20_amount_yi", sa.Numeric(14, 3), nullable=True),
        sa.Column(
            "price_at_hit", sa.Numeric(14, 4), nullable=True, comment="命中时现价 = tN 的 basis"
        ),
        sa.Column("change_pct_at_hit", sa.Numeric(8, 3), nullable=True),
        sa.Column("box", sa.Text(), nullable=True, comment="前提分桶(箱底 / …)· 只印不拦"),
        sa.Column("chase", sa.Boolean(), nullable=True),
        sa.Column("redflag_hard", sa.Boolean(), nullable=True),
        sa.Column("dist_td", sa.Integer(), nullable=True, comment="距点火(按昨收日线)"),
        sa.Column("early", sa.Boolean(), nullable=True, comment="早盘命中(< EARLY_UNTIL)"),
        sa.Column("t1_ret", sa.Numeric(10, 4), nullable=True),
        sa.Column("t3_ret", sa.Numeric(10, 4), nullable=True),
        sa.Column("t5_ret", sa.Numeric(10, 4), nullable=True),
        sa.Column("backfilled_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("trade_date", "code", name="pk_volume_surge_daily"),
    )
    op.create_index(
        "ix_volume_surge_daily_pending_tn",
        _TABLE,
        ["trade_date"],
        postgresql_where=sa.text("t5_ret IS NULL"),
    )
    op.execute(
        f"COMMENT ON TABLE {_TABLE} IS "
        "'DEC-239 G12 · 盘中放量 T1 卡结果账 · 一票一日一行 = 首次命中读数 · tN 以 price_at_hit 为 basis 由 19:10 回填同源算 · 信息卡不武装不下单'"
    )


def downgrade() -> None:
    op.drop_index("ix_volume_surge_daily_pending_tn", table_name=_TABLE)
    op.drop_table(_TABLE)
