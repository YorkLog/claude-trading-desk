"""全市场集合竞价历史(问财 · 收盘后补进 `auction_snapshot_daily` · 只补 09:26 没存的票)

## 为什么要它

09:26 `auction_archiver` 只存覆盖集(持仓 ∪ armed ∪ 证据包宇宙 · 每天约 320 只)。一只票第一次上清单时自身竞价存档 0 日,
09:25 竞价全景算不出「本票历史分位」,竞价爆量只能退回全市场分位(10-30 300223:「自身存档 0 日 < 20」)。
而全市场分位对首板次日这类票几乎恒高(`desk_jobs.auction_panorama` 头注 · 10-12 300364 / 300821 被判爆量放弃即此),
剧本「竞价爆量 ⇒ 放弃今天」读的正是这个数。

## 口径(2026-11-01 真调 · 先核再上)

问财 `{YYYYMMDD} 集合竞价成交额 竞价涨幅` → 全市场 5,580 行(`竞价金额` 元 · `竞价涨幅` %)· 不占数据池(周调用上限 15,000)。
对生产 09:26 真实存档:10-29 318 只 · 10-15 318 只,额相差 >1% 的 0 只 · 涨幅差中位 0.0002 个百分点 ⇒ 同一个数。

- 真实存档优先:`ON CONFLICT DO NOTHING`(那一行还带撤单率、盘中价),本模块只补缺的票;
- 行标 `source='wencai_hist'`,`auction_price` / `auction_volume` 留空(问财没给,不反推)· `amt_ratio` 与存档同式(竞价额 ÷ 昨日全天额)。

## 判据无法区分的情况

问财事后修订过的值与当时不同分不出来(两天对账无差异)· 上市不足一日的票没有昨日额 ⇒ `amt_ratio` 为空,不进本票分位。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.fetch.auction_archiver import compute_amt_ratio
from src.fetch.ifind_http import IfindAPIError, ths_wc
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

QUERY = "{d} 集合竞价成交额 竞价涨幅"
SOURCE = "wencai_hist"
#: 一天的行数低于这个数 ⇒ 问财还没出全 ⇒ 不写(下一班再取)
MIN_ROWS = 3000
#: 收盘后班回看几个交易日(含今天)· 补前几天没写成的
LOOKBACK_TRADE_DAYS = 4
#: 问财「no data.」错码(同类问财 job 一律读成未就绪)
_NO_DATA_ERRORCODE = -4001

_SQL_PREV = """
SELECT code, amount::float8 AS amount, close::float8 AS close FROM daily_quotes
WHERE trade_date = (SELECT max(trade_date) FROM daily_quotes WHERE trade_date < %(d)s)
"""
_SQL_INSERT = """
INSERT INTO auction_snapshot_daily
    (trade_date, code, auction_amount, prev_close, gap_pct, amt_ratio, source)
VALUES (%(trade_date)s, %(code)s, %(auction_amount)s, %(prev_close)s, %(gap_pct)s, %(amt_ratio)s, %(source)s)
ON CONFLICT (trade_date, code) DO NOTHING
"""
_SQL_WINDOW = """
SELECT c.trade_date, (SELECT count(*) FROM auction_snapshot_daily a
                      WHERE a.trade_date = c.trade_date AND a.source = %(src)s) AS n
FROM trade_calendar c
WHERE c.is_trading_day AND c.trade_date <= %(today)s
ORDER BY c.trade_date DESC LIMIT %(n)s
"""


class AuctionHistoryNotReadyError(RuntimeError):
    """这一天问财还没有全市场竞价(返回日期对不上 / 行数不够)."""


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def build_rows(
    day: _dt.date, vendor_rows: list[dict[str, Any]], prev: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """问财行 → 表行(纯函数)· 没成交的(竞价额空或 0)不写 · 代码不是 6 位不写."""
    out: list[dict[str, Any]] = []
    for r in vendor_rows:
        code = str(r.get("股票代码") or "").split(".")[0]
        amount = _num(r.get("竞价金额"))
        if len(code) != 6 or not code.isdigit() or not amount or amount <= 0:
            continue
        p = prev.get(code) or {}
        out.append(
            {
                "trade_date": day,
                "code": code,
                "auction_amount": round(amount, 2),
                "prev_close": p.get("close"),
                "gap_pct": _num(r.get("竞价涨幅")),
                "amt_ratio": compute_amt_ratio(amount, p.get("amount")),
                "source": SOURCE,
            }
        )
    return out


def fetch_day(day: _dt.date) -> list[dict[str, Any]]:
    want = day.strftime("%Y%m%d")
    try:
        rows, td = ths_wc(QUERY.format(d=want), caller="auction_history")
    except IfindAPIError as e:
        if e.errorcode == _NO_DATA_ERRORCODE:
            raise AuctionHistoryNotReadyError(f"{day} 问财 -4001") from e
        raise
    if td and str(td) != want:
        raise AuctionHistoryNotReadyError(f"问财回报交易日 {td} ≠ {want}")
    if len(rows) < MIN_ROWS:
        raise AuctionHistoryNotReadyError(f"{day} 只回 {len(rows)} 行 < {MIN_ROWS}")
    return rows


def run_day(day: _dt.date, *, dry_run: bool = False) -> dict[str, Any]:
    vendor_rows = fetch_day(day)
    with db_session() as conn:
        prev = {
            str(r["code"]): {"amount": r["amount"], "close": r["close"]}
            for r in conn.execute(_SQL_PREV, {"d": day}).fetchall()
        }
        rows = build_rows(day, vendor_rows, prev)
        out: dict[str, Any] = {"trade_date": day.isoformat(), "rows": len(rows)}
        if dry_run:
            out["dry_run"] = True
            return out
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(_SQL_INSERT, rows)
    return out


def pending_days(conn: Any, today: _dt.date, n: int = LOOKBACK_TRADE_DAYS) -> list[_dt.date]:
    """最近 n 个交易日(含今天)里还没补过的日子 · 旧→新(`amt_ratio` 读昨日额 · 先补早的不影响后面)."""
    rows = conn.execute(_SQL_WINDOW, {"src": SOURCE, "today": today, "n": n}).fetchall()
    return sorted(r["trade_date"] for r in rows if int(r["n"] or 0) == 0)


def run_pending(today: _dt.date) -> dict[str, Any]:
    with db_session() as conn:
        days = pending_days(conn, today)
    out: dict[str, Any] = {"pending": [d.isoformat() for d in days], "written": {}, "not_ready": []}
    for d in days:
        try:
            out["written"][d.isoformat()] = run_day(d)["rows"]
        except AuctionHistoryNotReadyError as e:
            out["not_ready"].append(d.isoformat())
            logger.info(f"auction_history · {d} 未就绪 · {e}")
    older = [x for x in out["not_ready"] if x != today.isoformat()]
    if older:
        out["error"] = f"全市场竞价 {older} 取不到(疑似问法失效 / 源断流)"
    return out


@scheduled_job(
    trigger="cron", operation="auction_history_eod", trading_day_only=True, hour=15, minute=40
)
def job_auction_history_eod() -> dict[str, Any]:
    """每交易日 15:40 · 全市场集合竞价补进存档(明早 09:25 竞价全景的本票分位就有历史了)."""
    return run_pending(today_cn())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="全市场集合竞价历史(问财)")
    ap.add_argument("--date", help="单日 YYYY-MM-DD")
    ap.add_argument("--start", help="区间起 YYYY-MM-DD(按交易日历 · 旧→新)")
    ap.add_argument("--end", help="区间止 YYYY-MM-DD")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.date:
        days = [_dt.date.fromisoformat(a.date)]
    elif a.start and a.end:
        from src.db.trading_days import trading_days_in_range

        with db_session() as conn:
            days = trading_days_in_range(
                conn, _dt.date.fromisoformat(a.start), _dt.date.fromisoformat(a.end)
            )
    else:
        ap.error("需要 --date 或 --start + --end")
    bad = 0
    for d in sorted(days):
        try:
            print(json.dumps(run_day(d, dry_run=a.dry_run), ensure_ascii=False), flush=True)
        except AuctionHistoryNotReadyError as e:
            bad += 1
            print(
                json.dumps({"trade_date": d.isoformat(), "not_ready": str(e)}, ensure_ascii=False)
            )
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
