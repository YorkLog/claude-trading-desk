"""开板次数两家对账(设计稿 2026-11-01 A12 · 0-LLM)

涨停池主源问财;庭曾引「开板 16」作弃买依据之一,而另一家是 8(600118 · 没有分钟数据判不了谁对)。
判不了就并排印:tushare `limit_list_d.open_times` 写进 `limit_list_daily.open_times_alt`,差 ≥ `DIFF_MIN` 的票证据包印两个数。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

DIFF_MIN = 3


def run_day(d: _dt.date) -> dict[str, Any]:
    from src.fetch.tushare_supplement import _ensure_pro

    df = _ensure_pro().limit_list_d(trade_date=d.strftime("%Y%m%d"), limit_type="U")
    if df is None or df.empty:
        return {"date": d.isoformat(), "rows": 0, "note": "tushare 当日未到"}
    n = 0
    with db_session() as conn:
        for r in df.to_dict("records"):
            code = str(r.get("ts_code") or "")[:6]
            ot = r.get("open_times")
            if not code or ot is None or ot != ot:
                continue
            conn.execute(
                "UPDATE limit_list_daily SET open_times_alt = %s WHERE code = %s AND trade_date = %s",
                (int(ot), code, d),
            )
            n += 1
        conn.commit()
    return {"date": d.isoformat(), "rows": n}


def diff_line(conn: Any, d: _dt.date) -> str | None:
    """证据包一行:开板次数两家差 ≥3 的票 · 没有 ⇒ None."""
    rows = conn.execute(
        "SELECT code, open_times, open_times_alt FROM limit_list_daily "
        "WHERE trade_date = %s AND open_times_alt IS NOT NULL AND abs(open_times - open_times_alt) >= %s "
        "ORDER BY abs(open_times - open_times_alt) DESC LIMIT 12",
        (d, DIFF_MIN),
    ).fetchall()
    if not rows:
        return None
    body = " · ".join(f"{r['code']} {r['open_times']} vs {r['open_times_alt']}" for r in rows)
    return f"开板次数两家不一致(差 ≥{DIFF_MIN} · 主源 vs tushare · 不单独作否决依据):{body}"


@scheduled_job(
    trigger="cron",
    operation="limit_open_times_check",
    trading_day_only=True,
    hour=19,
    minute=35,
    day_of_week="mon-fri",
)
def job_limit_open_times_check() -> dict[str, Any]:
    """交易日 19:35 · 开板次数另一源写进对账列."""
    return run_day(today_cn())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="开板次数两家对账")
    ap.add_argument("--date", help="YYYY-MM-DD(缺省今天)")
    a = ap.parse_args(argv)
    d = _dt.date.fromisoformat(a.date) if a.date else today_cn()
    print(json.dumps(run_day(d), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["diff_line", "job_limit_open_times_check", "run_day"]
