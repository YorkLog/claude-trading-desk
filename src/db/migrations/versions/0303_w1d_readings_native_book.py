"""0303 · `intraday_readings_5min` 加三列:原生委比 + 全量委买 / 委卖(DEC-287 F-2 V1 · 纯 expand · 铁律 35)

同一次十档调用(`ifind_adapter.fetch_order_book` · `ths_rq`)多带 `totalBuyVolume` / `totalSellVolume`,零新调用。
2026-10-14 真调:XXXXXX totalBuy N / totalSell N ⇒ (B−S)/(B+S) = N ≈ iFinD `committee`(差 0.0004 个百分点)
⇒ iFinD 委比的分母是**全量委托**,不是十档(`#900`「委比与十档量合计矛盾」的真因 = 两个口径,不是反号)。

部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ `intraday_readings.upsert_rows` 查 information_schema 不见三列就不写它们(主列照写);
迁移先跑而代码未上 ⇒ 三列空。铁律 33:本表无 view 依赖(现查 pg_views 无引用)。

⚠️ revision 号 W1-D 自取;合并时总控按实际链改 `down_revision`。

Revision ID: 0303
Revises: 0302
Create Date: 2026-10-14
"""

from __future__ import annotations

from alembic import op

revision = "0303"
down_revision = "0302"
branch_labels = None
depends_on = None

_COLS = (
    (
        "committee_native",
        "iFinD 原生委比(%)= (全量委买 − 全量委卖) / (全量委买 + 全量委卖) × 100 · 分母是全量委托不是十档(DEC-287 F-2 · #900)",
    ),
    ("total_bid_vol", "全量委买量(手 · iFinD totalBuyVolume · 同一次十档调用 · DEC-287 F-2 V1)"),
    ("total_ask_vol", "全量委卖量(手 · iFinD totalSellVolume · 同上)"),
)


def upgrade() -> None:
    for col, comment in _COLS:
        op.execute(f"ALTER TABLE intraday_readings_5min ADD COLUMN IF NOT EXISTS {col} numeric")
        op.execute(f"COMMENT ON COLUMN intraday_readings_5min.{col} IS '{comment}'")


def downgrade() -> None:
    for col, _c in _COLS:
        op.execute(f"ALTER TABLE intraday_readings_5min DROP COLUMN IF EXISTS {col}")
