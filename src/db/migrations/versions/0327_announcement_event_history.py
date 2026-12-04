"""公告事件历史表(设计稿 2026-11-01 A13 · `#1022`)

`company_announcement` 2026-08-24 才起且只抓在看的票,基率工具的「增持计划 / 终止定增」样本恒不足。
这张表只存五类事件,全市场,2024-01 起(源 = 巨潮 · `src/fetch/announcement_events.py`)。
"""

from __future__ import annotations

from alembic import op

revision = "0327"
down_revision = "0326"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS announcement_event_history (
            ann_id TEXT PRIMARY KEY,
            code TEXT NOT NULL,
            ann_date DATE NOT NULL,
            title TEXT NOT NULL,
            event TEXT NOT NULL,
            source_vendor TEXT NOT NULL DEFAULT 'cninfo',
            fetched_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_announcement_event_history_event_date "
        "ON announcement_event_history (event, ann_date)"
    )
    op.execute(
        "COMMENT ON TABLE announcement_event_history IS "
        "'公告事件历史:控股股东增持四段与终止定增 · 全市场 · 2024-01 起 · 巨潮标题分类(基率工具 event 读)'"
    )
    op.execute(
        "COMMENT ON COLUMN announcement_event_history.ann_date IS "
        "'巨潮披露日(T 日盘后发布的记 T+1)⇒ 反应日 = 不早于它的第一个交易日'"
    )
    op.execute(
        "COMMENT ON COLUMN announcement_event_history.event IS "
        "'holder_buy_plan / holder_buy_progress / holder_buy_done / holder_buy_stop / placement_stop'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS announcement_event_history")
