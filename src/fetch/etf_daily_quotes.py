"""全部场内 ETF 日线(设计稿 2026-11-01 A7 · 0-LLM)

tushare `fund_daily` 一天一次拿全部场内基金 → `etf_daily_quotes`。ETF 不进 `daily_quotes`(那张表的读方按全 A 个股算广度)。
读方:恐慌腿的 ATR / 止损下限(`src/analytics/volatility` 的 ETF 分支)· 钱的结构读数。

涨跌停价只算股票型 ETF:宽基与行业 ±10%,创业板 / 科创 ±20%;跨境、商品、债券、货币留空(规则各异,系统也不交易它们)。
tushare `amount` 单位千元 ⇒ 存元;`vol` 单位手。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_WIDE_BAND_RE = re.compile(r"创业板|创业|科创|双创")
_COLS = (
    "trade_date",
    "code",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "pct_chg",
    "vol_shou",
    "amount_yuan",
    "up_limit",
    "down_limit",
    "source",
)
_UPSERT = (
    f"INSERT INTO etf_daily_quotes ({', '.join(_COLS)}) VALUES ({', '.join(f'%({c})s' for c in _COLS)}) "  # noqa: S608 · 列名常量
    "ON CONFLICT (trade_date, code) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in _COLS[2:])
    + ", pulled_at = now()"
)


def band_of(code: str, name: str | None, fund_type: str | None) -> float | None:
    """涨跌幅(0.10 / 0.20)· 只认股票型 ETF · 其余 None.

    `159915` 这类名字里带「创业板」;读不到类型的只有白名单之外的新基金,留空比猜错好。
    """
    if str(fund_type or "") != "股票型ETF":
        return None
    return 0.20 if _WIDE_BAND_RE.search(str(name or "")) else 0.10


def limit_prices(pre_close: float | None, band: float | None) -> tuple[float | None, float | None]:
    """涨跌停价(纯函数 · ETF 最小价位 0.001 · 四舍五入)."""
    if pre_close is None or band is None or pre_close <= 0:
        return None, None
    return round(pre_close * (1 + band), 3), round(pre_close * (1 - band), 3)


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def build_rows(
    d: _dt.date,
    raw: list[dict[str, Any]],
    meta: dict[str, tuple[str | None, str | None]],
    source: str = "tushare",
) -> list[dict[str, Any]]:
    """tushare 行 → 表行(纯函数)· 只留 5 / 1 开头的场内 ETF · 成交额换算成元."""
    out: list[dict[str, Any]] = []
    for r in raw:
        ts = str(r.get("ts_code") or "")
        code = ts[:6]
        if not code.startswith(("5", "1")) or not ts.endswith((".SH", ".SZ")):
            continue
        pre = _f(r.get("pre_close"))
        name, ftype = meta.get(code, (None, None))
        up, dn = limit_prices(pre, band_of(code, name, ftype))
        amt = _f(r.get("amount"))
        out.append(
            {
                "trade_date": d,
                "code": code,
                "open": _f(r.get("open")),
                "high": _f(r.get("high")),
                "low": _f(r.get("low")),
                "close": _f(r.get("close")),
                "pre_close": pre,
                "pct_chg": _f(r.get("pct_chg")),
                "vol_shou": _f(r.get("vol")),
                "amount_yuan": amt * 1000 if amt is not None else None,
                "up_limit": up,
                "down_limit": dn,
                "source": source,
            }
        )
    return out


def _meta(conn: Any, d: _dt.date) -> dict[str, tuple[str | None, str | None]]:
    rows = conn.execute(
        "SELECT fund_code, fund_name, fund_type FROM etf_fund_daily WHERE snapshot_date = "
        "(SELECT max(snapshot_date) FROM etf_fund_daily WHERE snapshot_date <= %s)",
        (d,),
    ).fetchall()
    return {str(r["fund_code"]): (r["fund_name"], r["fund_type"]) for r in rows}


def run_day(d: _dt.date) -> dict[str, Any]:
    from src.fetch.tushare_supplement import _ensure_pro

    df = _ensure_pro().fund_daily(trade_date=d.strftime("%Y%m%d"))
    if df is None or df.empty:
        return {"date": d.isoformat(), "rows": 0, "note": "tushare 当日未到 · 下一班补"}
    with db_session() as conn:
        rows = build_rows(d, df.to_dict("records"), _meta(conn, d))
        for r in rows:
            conn.execute(_UPSERT, r)
        conn.commit()
    return {"date": d.isoformat(), "rows": len(rows)}


def backfill_raw(raw_dir: Path, start: _dt.date) -> dict[str, Any]:
    """用研究下载的 `var/idxopt/raw_etf/px_*.pkl` 回填(一次性)."""
    import pandas as pd

    days = rows_n = 0
    with db_session() as conn:
        for f in sorted(raw_dir.glob("px_2*.pkl")):
            d = _dt.datetime.strptime(f.stem[3:], "%Y%m%d").date()
            if d < start:
                continue
            df = pd.read_pickle(f)
            if df is None or df.empty:
                continue
            rows = build_rows(d, df.to_dict("records"), _meta(conn, d), source="tushare_backfill")
            for r in rows:
                conn.execute(_UPSERT, r)
            conn.commit()
            days += 1
            rows_n += len(rows)
    return {"days": days, "rows": rows_n}


@scheduled_job(
    trigger="cron",
    operation="etf_daily_quotes",
    trading_day_only=True,
    hour="18,21",
    minute=30,
    day_of_week="mon-fri",
)
def job_etf_daily_quotes() -> dict[str, Any]:
    """交易日 18:30 / 21:30 · 全部场内 ETF 日线(幂等 · 21:30 接住晚到)."""
    return run_day(today_cn())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="全部场内 ETF 日线")
    ap.add_argument("--date", help="单日 YYYY-MM-DD(缺省今天)")
    ap.add_argument("--backfill-raw", help="研究数据目录(如 var/idxopt/raw_etf)")
    ap.add_argument("--start", default="2024-01-01", help="回填起点")
    a = ap.parse_args(argv)
    if a.backfill_raw:
        print(
            json.dumps(
                backfill_raw(Path(a.backfill_raw), _dt.date.fromisoformat(a.start)),
                ensure_ascii=False,
            )
        )
        return 0
    d = _dt.date.fromisoformat(a.date) if a.date else today_cn()
    print(json.dumps(run_day(d), ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["band_of", "build_rows", "job_etf_daily_quotes", "limit_prices", "run_day"]
