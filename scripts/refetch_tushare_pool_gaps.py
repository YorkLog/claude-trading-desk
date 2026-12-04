"""逐码接口超限缺口补拉(DEC-321 · 2026-10-31 · W3 项 4)· 查哪些票缺 + 按真实限频补

## 病与范围

`top10_floatholders` / `top10_holders` / `stk_managers` 三个按码调用的接口真实限频 **500 次/分钟**;`_per_code_loop` 原来零节流,
10-29 起每晚 215 ~ 346 次「频率超限」被当单码失败吞掉(日志 `logs/fetch-20261029.log` / `20261030.log`),被打回的票当晚缺行、没有重试。
写方已治(`tushare_throttle` · 滑动窗 450 次/分钟 + 整分钟退避重试 + 仍失败点名);**本脚本补存量缺口**。

## 「缺」的判据(口径写死 · 不凭印象)

| 表 | 缺 = |
|---|---|
| `top10_floatholders_periodic` / `top10_holders_periodic` | 池里的码在 `--period`(默认最近一个已到的季末)**没有任何行**(⚠️ 该期年报 / 季报尚未披露的票同样没有行 ⇒ 补拉对它是 1 次空调用,无害;不是错) |
| `stk_managers_roster` | 池里的码**从没有行**,或该码最近一次拉取时间 `ifind_pulled_at` 早于 `--since`(默认最近一个交易日 00:00 北京)|

池 = yaml `pool_source` 同一口径(`_stock_pool_ts_codes`:持仓 ∪ 候选池 ∪ `game_universe`)。

## 用法

    uv run python scripts/refetch_tushare_pool_gaps.py --table top10_floatholders_periodic            # 只查缺口(默认 dry-run)· 打印缺多少 / 样例
    uv run python scripts/refetch_tushare_pool_gaps.py --table top10_floatholders_periodic --apply    # 按限频补拉缺口(只对缺的码调接口)
    --period 20260930 --since 2026-10-30 --list   # --list 打印全部缺码
断点续拉 = 缺口判据本身(补过的码下次不再缺):中断后原命令重跑即可 · 幂等 upsert。
退出码:0 完成 · 1 补拉后仍有缺口 · 2 参数错。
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

from src.core.time_utils import today_cn  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch import tushare_supplement as ts  # noqa: E402

TABLES = {
    "top10_floatholders_periodic": "period",
    "top10_holders_periodic": "period",
    "stk_managers_roster": "since",
}


def _strip(ts_code: str) -> str:
    return ts_code.split(".", 1)[0]


def find_gaps(
    table: str, pool: list[str], *, period: str | None, since: dt.datetime | None
) -> list[str]:
    """池 ts_code 清单里缺数据的码(纯读 · 口径见模块头)."""
    codes6 = [_strip(c) for c in pool]
    with db_session() as conn:
        if TABLES[table] == "period":
            rows = conn.execute(
                f"SELECT DISTINCT code FROM {table} WHERE end_date = %s AND code = ANY(%s)",  # noqa: S608 · 常量表名
                (period, codes6),
            ).fetchall()
            have = {str(r["code"]) for r in rows}
        else:
            rows = conn.execute(
                f"SELECT code, max(ifind_pulled_at) AS last FROM {table} WHERE code = ANY(%s) GROUP BY code",  # noqa: S608
                (codes6,),
            ).fetchall()
            have = {
                str(r["code"])
                for r in rows
                if r["last"] is not None and (since is None or r["last"] >= since)
            }
    return [c for c in pool if _strip(c) not in have]


def _latest_period(today: dt.date) -> str:
    return ts._recent_report_periods(today, 1)[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="逐码接口超限缺口补拉(DEC-321)")
    ap.add_argument("--table", required=True, choices=sorted(TABLES))
    ap.add_argument("--apply", action="store_true", help="补拉缺口(默认只查)")
    ap.add_argument("--period", help="季末 YYYYMMDD(top10 两表 · 默认最近一个季末)")
    ap.add_argument(
        "--since", type=dt.date.fromisoformat, help="stk_managers:拉取时间早于此日 00:00 北京算缺"
    )
    ap.add_argument("--list", action="store_true", help="打印全部缺码")
    a = ap.parse_args(argv)
    today = today_cn()
    cfg = (ts._load_config().get("tables") or {}).get(a.table) or {}
    pool = ts._stock_pool_ts_codes(cfg.get("pool_source"))
    period = a.period or _latest_period(today)
    since_dt = (
        dt.datetime.combine(
            a.since or today - dt.timedelta(days=1),
            dt.time(0, 0),
            tzinfo=dt.timezone(dt.timedelta(hours=8)),  # 北京时间 · 不跟本机时区(本机日志是 +1100)
        )
        if TABLES[a.table] == "since"
        else None
    )
    gaps = find_gaps(a.table, pool, period=period, since=since_dt)
    out: dict[str, Any] = {
        "table": a.table,
        "pool": len(pool),
        "criterion": f"end_date={period} 无行"
        if TABLES[a.table] == "period"
        else f"拉取时间 < {since_dt}",
        "gaps": len(gaps),
        "sample": gaps[:15],
    }
    if a.list:
        out["all_gaps"] = gaps
    if a.apply and gaps:
        res = ts.supplement_table(a.table, target_date=today, pool_codes_override=gaps)
        out["refetch"] = {
            k: res.get(k)
            for k in ("status", "fetched_rows", "upserted", "failed_codes_n", "failed_codes")
        }
        out["gaps_after"] = len(find_gaps(a.table, pool, period=period, since=since_dt))
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return 1 if out.get("gaps_after") else 0


if __name__ == "__main__":
    raise SystemExit(main())
