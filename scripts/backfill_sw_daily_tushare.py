"""申万行业日线回写(DEC-321 · 2026-10-31 · W3 项 5)· tushare `sw_daily` 整日一次取 · 零 iFinD

## 病

`sw_industry_daily.close` 10-16 / 10-23 / 10-29 / 10-30 全空、10-20 只有 155 / 414 行有收盘(17:25 tushare 申万日线未发布 ⇒ 写 0 行,
估值写方照写行 ⇒ 表「有今天的行」⇒ 补数班判不出缺口 · 写方与补数检测已由 `600cd950f` 治:应急口整日一次取 + 检测只数有收盘的行)。
**本脚本补存量**:对给定日期 `eod_emergency.hq_rows(.SL 码, d, d)`(= `sw_daily(trade_date)` 整日一次 · 实测 498 码 7 秒 414 行)→
`ifind_sw_index.write_sw_kline`(同一条 upsert · 只写 close / pct_change)。幂等。

## 用法

    uv run python scripts/backfill_sw_daily_tushare.py --detect --start 2026-10-01          # 只查:每日有收盘行数 vs 当日应有(中位数)· 列缺口日
    uv run python scripts/backfill_sw_daily_tushare.py --dates 2026-10-16 2026-10-20 ...     # dry-run:取数 + 对比,不写
    uv run python scripts/backfill_sw_daily_tushare.py --dates ... --apply                   # 写
限频:每日 1 次 `sw_daily` 调用(远低于 50 次 / 分钟)。退出码:0 完成 · 1 仍有日期取不到行。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.db.pool import db_session  # noqa: E402


def detect(start: dt.date, end: dt.date) -> dict[str, Any]:
    """每日有收盘行数 · 低于「窗内中位数 × 0.95」= 缺口日."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT trade_date, count(*) FILTER (WHERE close IS NOT NULL) AS n_close, count(*) AS n_all "
            "FROM sw_industry_daily WHERE trade_date BETWEEN %s AND %s GROUP BY 1 ORDER BY 1",
            (start, end),
        ).fetchall()
    counts = sorted(int(r["n_close"]) for r in rows)
    median = counts[len(counts) // 2] if counts else 0
    gaps = [
        {
            "date": r["trade_date"].isoformat(),
            "n_close": int(r["n_close"]),
            "n_all": int(r["n_all"]),
        }
        for r in rows
        if int(r["n_close"]) < median * 0.95
    ]
    return {"median_close_rows": median, "days": len(rows), "gap_days": gaps}


def backfill_day(d: dt.date, *, apply: bool) -> dict[str, Any]:
    from src.fetch.eod_emergency import hq_rows
    from src.fetch.ifind_sw_index import current_sw_codes, to_si, to_sl, write_sw_kline

    with db_session() as conn:
        names = current_sw_codes(conn)
        have = conn.execute(
            "SELECT count(*) AS n FROM sw_industry_daily WHERE trade_date = %s AND close IS NOT NULL",
            (d,),
        ).fetchone()
    sl = [to_sl(c) for c in sorted(names)]
    raw = hq_rows(sl, d.isoformat(), d.isoformat())
    kline: list[dict[str, Any]] = []
    for r in raw:
        close, t = r.get("close"), str(r.get("time") or "")[:10]
        if close is None or not t:
            continue
        kline.append(
            {
                "ts_code": to_si(str(r.get("thscode"))),
                "trade_date": dt.date.fromisoformat(t),
                "close": float(close),
                "pct_change": float(r["changeRatio"]) if r.get("changeRatio") is not None else None,
            }
        )
    out: dict[str, Any] = {
        "date": d.isoformat(),
        "close_rows_before": int(have["n"]) if have else 0,
        "tushare_rows": len(kline),
    }
    if apply and kline:
        with db_session() as conn:
            out["written"] = write_sw_kline(conn, kline, names)
    return out


def main(argv: list[str] | None = None) -> int:
    from src.calendar import load_calendar_into_memory

    ap = argparse.ArgumentParser(description="申万行业日线回写(tushare sw_daily · DEC-321)")
    ap.add_argument("--detect", action="store_true", help="只查缺口日")
    ap.add_argument("--start", type=dt.date.fromisoformat, default=dt.date(2026, 10, 1))
    ap.add_argument("--end", type=dt.date.fromisoformat, default=None)
    ap.add_argument("--dates", nargs="*", type=dt.date.fromisoformat, default=[])
    ap.add_argument("--apply", action="store_true", help="写库(默认 dry-run)")
    a = ap.parse_args(argv)
    load_calendar_into_memory()
    if a.detect:
        print(json.dumps(detect(a.start, a.end or dt.date.today()), ensure_ascii=False, indent=1))
        return 0
    if not a.dates:
        ap.error("--dates 必给(或用 --detect 先查缺口日)")
    rc = 0
    for d in a.dates:
        res = backfill_day(d, apply=a.apply)
        print(json.dumps(res, ensure_ascii=False))
        if not res["tushare_rows"]:
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
