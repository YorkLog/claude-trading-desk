"""竞价后给落对象补「资金确认没有」(派工单 D 组 D7 第 5 条 · 规则 `sentinel.catalyst_disposal` · 0-LLM · 只读库 · 不联网).

作业 `catalyst_money_confirm`:交易日 09:27(竞价存档 `auction_snapshot_daily` 09:26 落之后)· 判据在 `src/db/catalyst_disposals.py`
(`confirm_by_money` · `MONEY_CONFIRM_QUANTILE`)。只出读数,不改任何闸。
"""

from __future__ import annotations

from typing import Any

from src.scheduler.registry import scheduled_job


@scheduled_job(
    trigger="cron",
    operation="catalyst_money_confirm",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=9,
    minute=27,
)
def job_catalyst_money_confirm() -> dict[str, Any]:
    """交易日 09:27(竞价存档 09:26 落之后)· 给今天进候选池 / 点名盯盘的落对象补「资金确认没有」(0-LLM · 只读库)."""
    from src.core.time_utils import now_cn
    from src.db.catalyst_disposals import confirm_by_money
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    n = now_cn()
    with db_session() as conn:
        out = confirm_by_money(conn, n.date(), n)
        conn.commit()
    note_receipt(
        rows_written=int(out["n"]),
        covers_date=n.date(),
        source="catalyst_disposals × auction_snapshot_daily",
    )
    return out


__all__ = ["job_catalyst_money_confirm"]
