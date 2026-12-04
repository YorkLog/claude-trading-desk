"""回补中金所会员持仓榜(B4-5 · 2026-09-08)。

三个商品所每天 21:00 都在存,**中金所此前一行都没有** ⇒ 股指期货席位层零覆盖。
akshare `get_cffex_rank_table` 真调可服务历史日(2025-09-01 亦返 23 个合约),
所以这份历史**买得回来** —— 与商品所那份「停写一天就永久丢失」的处境不同。

⚠️ 复用 `archive_futures_position_rank(on_date=..., only={"CFFEX"})`,**不另写一份行写入口径**:
多头行 `rank` / 空头行 `rank+100` / 合计行(会员名 null)跳过 —— 这套语义只能有一份。

🔴 **`only={"CFFEX"}` 不是优化,是正确性**:`get_rank_table_czce()` / `get_shfe_rank_table()`
**不接受日期参数、永远返当天** ⇒ 拿它们回补会把**今天的榜写成历史日**且不报任何错。
函数侧已加 raise 拦住这条路。

用法:`uv run python scripts/backfill_cffex_position_rank.py [天数]`(默认 60 个交易日)
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.calendar.trade_calendar import load_calendar_into_memory  # noqa: E402
from src.core.time_utils import today_cn  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.scheduler.commodity_futures_archive import archive_futures_position_rank  # noqa: E402


def _trading_days(n: int) -> list:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %s "
            "ORDER BY trade_date DESC LIMIT %s",
            (today_cn(), n),
        ).fetchall()
    return [r["trade_date"] for r in rows]


def main() -> int:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    load_calendar_into_memory([today_cn().year, today_cn().year - 1])
    days = _trading_days(n)
    print(f"回补 {len(days)} 个交易日:{days[-1]} ~ {days[0]}")
    total = 0
    for d in sorted(days):
        with db_session() as conn:
            _r = conn.execute(
                "SELECT count(*) n FROM futures_position_rank_archive "
                "WHERE date = %s AND exchange = 'CFFEX'",
                (d,),
            ).fetchone()
            have = int(_r["n"]) if _r else 0
        if have:
            continue
        got = archive_futures_position_rank(on_date=d, only={"CFFEX"})
        total += got
        print(f"  {d} · CFFEX 写入 {got} 行")
    with db_session() as conn:
        cov = conn.execute(
            "SELECT count(DISTINCT date) days, count(*) rows FROM futures_position_rank_archive "
            "WHERE exchange = 'CFFEX'"
        ).fetchone()
    print(f"CFFEX 现有 {cov['days'] if cov else 0} 个交易日 / {cov['rows'] if cov else 0} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
