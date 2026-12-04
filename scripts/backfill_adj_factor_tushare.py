"""复权因子全史回写 · iFinD 基数 → tushare 官方 `adj_factor`(DEC-321 · 2026-10-31用户拍板)

## 它做什么(一件事)

把 `daily_quotes.adj_factor` 全史(2024-01-02 起 · 683 个交易日 · 约 370 万行)换成 tushare 官方因子序列。
**必须整段同基数**(tushare 基数 ≠ iFinD 基数 · 600018 tushare 1.737 vs iFinD 20.85):`daily_quotes_qfq` 以「该码最新一行的因子」做分母,
只回写一段 ⇒ 整段错倍。⇒ 本脚本跑完之前**不要**让新写方(15:30 `ifind_eod` 延续值 / 17:00 yaml `daily_quotes_adj_factor`)上线,
或者上线与本脚本同一个窗口做(脚本幂等,晚一个交易日再跑一次即把当日行换齐)。

读方只按比值用(`close × adj_factor` 之比)—— 全仓读方现查见回报;换基数对所有「比值」读方是恒等变换(同一码整段同乘一个常数)。

## 取数与限频

按交易日 `pro.adj_factor(trade_date=)` 全市场(单次上限 5000 ⇒ 每日 2 次调用 · 共约 1,370 次)· **滑动窗 ≤ 55 次/分钟**(`tushare_throttle`)·
每日结果落 `--cache-dir/adj_YYYYMMDD.csv`(断点续传 = 已有缓存的日子不再取 · 中断后原命令重跑即可)· 零 iFinD。

## 口径(逐行)

对 `daily_quotes` 每一行 (code, trade_date):
1. tushare 该日有该码 ⇒ 用官方值;
2. 该日没有(停牌日 tushare 也给因子,极少缺)⇒ **同码最近一个有值的前一日**(因子是累计量,无除权的缺口日不变);
3. 该码在窗内更早没有值 ⇒ 最近一个后一日;
4. 该码 tushare 全程没有 ⇒ **不动**(保留原值,如实报「无覆盖码」清单 —— B 股 / 个别退市码)。
只写 `IS DISTINCT FROM`(相对差 > 1e-9)的行;只 UPDATE · 不 INSERT。

## 用法

    uv run python scripts/backfill_adj_factor_tushare.py --dry-run                 # 取数落缓存 + 统计会改多少行,不写库
    uv run python scripts/backfill_adj_factor_tushare.py --apply                   # 写库(按月分段提交 · 可中断重跑)
    uv run python scripts/backfill_adj_factor_tushare.py --verify --verify-days 250 # 只读对账:近 N 日 qfq 日收益 vs 官方 pct_chg,>1pp 的事件数
    --start 2024-01-02 --end 2026-10-30 --cache-dir <目录> --rpm 55

`--verify` 同时算两个版本的 >1pp 事件数:**库里现值**(iFinD 基数)与**tushare 缓存因子**(= 回写后)· 官方 pct_chg 取 `pro.daily`(每日 1 次 · 同样缓存)。
对账口径:码 / 日两侧都有 volume>0 的行;qfq 日收益 = close_t × af_t ÷ (close_{t-1} × af_{t-1}) − 1;官方 pct_chg 为百分数。
退出码:0 完成 · 1 缓存缺日(取数失败)· 2 参数错。
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402

logger = get_logger("fetch")

DEFAULT_CACHE = ROOT / "var" / "adj_factor_tushare_cache"
EPS = 1e-9


def _ymd(d: dt.date) -> str:
    return d.strftime("%Y%m%d")


def trading_days(start: dt.date, end: dt.date) -> list[dt.date]:
    """库里 `daily_quotes` 实际有行的交易日(升序 · 与要回写的行同一个分母)."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date BETWEEN %s AND %s ORDER BY 1",
            (start, end),
        ).fetchall()
    return [r["trade_date"] for r in rows]


def fetch_days_to_cache(days: list[dt.date], cache: Path, *, kind: str = "adj") -> int:
    """逐日取官方因子(或 `pro.daily` 的 pre_close / pct_chg)落缓存 · 已有缓存跳过 · 返新取天数."""
    from src.fetch import tushare_eod_fill as ef

    cache.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for i, d in enumerate(days):
        f = cache / f"{kind}_{_ymd(d)}.csv"
        if f.exists():
            continue
        rows: list[tuple[Any, ...]]
        if kind == "adj":
            data = ef.fetch_adj_factor(d)
            rows = [(c, v) for c, v in sorted(data.items())]
        else:
            pro = ef._pro()
            df = pro.daily(trade_date=_ymd(d), fields="ts_code,pre_close,close,pct_chg")
            rows = []
            for r in df.to_dict("records") if df is not None and len(df) else []:
                c = ef._code6(r.get("ts_code"))
                if c:
                    rows.append((c, r.get("pct_chg"), r.get("close"), r.get("pre_close")))
        if not rows:
            logger.warning(
                f"adj_factor 回写 · {d} tushare {kind} 返 0 行(未发布 / 非交易日)· 不落缓存"
            )
            continue
        tmp = f.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)
        tmp.replace(f)
        fetched += 1
        if fetched % 50 == 0:
            logger.info(f"adj_factor 回写 · 已取 {fetched} 天(进度 {i + 1}/{len(days)})")
    return fetched


def load_adj_cache(days: list[dt.date], cache: Path) -> dict[str, list[tuple[dt.date, float]]]:
    """缓存 → `{code: [(日期, 因子)…] 升序}`."""
    out: dict[str, list[tuple[dt.date, float]]] = {}
    for d in days:
        f = cache / f"adj_{_ymd(d)}.csv"
        if not f.exists():
            continue
        with f.open(encoding="utf-8") as fh:
            for c, v in csv.reader(fh):
                out.setdefault(c, []).append((d, float(v)))
    return out


def resolve_factor(
    series: list[tuple[dt.date, float]] | None, day: dt.date
) -> tuple[float | None, str]:
    """某码某日应写的因子(纯函数)· 返 (值, 来源 exact / carry_prev / carry_next / none)· series 须升序."""
    if not series:
        return None, "none"
    lo, hi = 0, len(series)
    while lo < hi:  # 第一个 日期 >= day
        mid = (lo + hi) // 2
        if series[mid][0] < day:
            lo = mid + 1
        else:
            hi = mid
    if lo < len(series) and series[lo][0] == day:
        return series[lo][1], "exact"
    if lo > 0:
        return series[lo - 1][1], "carry_prev"
    return series[lo][1], "carry_next"


#: 一天的全市场因子少于这么多行 ⇒ 当没取全(683 日缓存最少一天 5,363 行 · 现查 2026-10-31)
MIN_CACHE_ROWS = 3000


def short_cache_days(days: list[dt.date], cache: Path) -> list[str]:
    """缓存文件在但行数不够的日子(纯读文件 · tushare 当日返半截时文件照样落)."""
    out: list[str] = []
    for d in days:
        p = cache / f"adj_{_ymd(d)}.csv"
        if p.exists() and sum(1 for _ in p.open(encoding="utf-8")) < MIN_CACHE_ROWS:
            out.append(d.isoformat())
    return out


def backup_factors(start: dt.date, end: dt.date, cache: Path) -> Path:
    """回写前把现值全段落盘(iFinD 基数覆盖后只能烧行情池取回 · 回滚用 `--restore`)."""
    path = cache.parent / f"adj_factor_backup_{dt.datetime.now():%Y%m%d_%H%M%S}.csv.gz"
    with db_session() as conn, gzip.open(path, "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        cur = conn.cursor()
        cur.execute(
            "SELECT code, trade_date, adj_factor FROM daily_quotes WHERE trade_date BETWEEN %s AND %s",
            (start, end),
        )
        n = 0
        for row in cur:
            r = (
                row
                if not isinstance(row, dict)
                else (row["code"], row["trade_date"], row["adj_factor"])
            )
            w.writerow([r[0], r[1], "" if r[2] is None else r[2]])
            n += 1
    logger.info(f"adj_factor 现值备份 {n} 行 → {path}")
    return path


def apply_stage(stage: Sequence[tuple[str, dt.date, float | None]]) -> int:
    """一个事务全量换完(读方要么全旧要么全新 · 中途失败整体回滚 · 不留混基数窗口)."""
    with db_session() as conn, conn.transaction():
        conn.execute("SET LOCAL statement_timeout = 0")
        conn.execute(
            "CREATE TEMP TABLE _af_ts_stage (code text, trade_date date, adj_factor numeric) ON COMMIT DROP"
        )
        with conn.cursor().copy(
            "COPY _af_ts_stage (code, trade_date, adj_factor) FROM STDIN"
        ) as cp:
            for row in stage:
                cp.write_row(row)
        conn.execute("ANALYZE _af_ts_stage")
        cur = conn.execute(
            "UPDATE daily_quotes q SET adj_factor = s.adj_factor FROM _af_ts_stage s "
            "WHERE q.code = s.code AND q.trade_date = s.trade_date AND q.adj_factor IS DISTINCT FROM s.adj_factor"
        )
        return max(cur.rowcount or 0, 0)


def restore_backup(path: Path) -> int:
    """从 `backup_factors` 的文件把因子整段换回(同样一个事务)."""
    stage: list[tuple[str, dt.date, float | None]] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        for code, d, v in csv.reader(f):
            stage.append((code, dt.date.fromisoformat(d), float(v) if v else None))
    return apply_stage(stage)


def run_backfill(
    start: dt.date, end: dt.date, cache: Path, *, apply: bool, rpm: int
) -> dict[str, Any]:
    from src.fetch.tushare_throttle import install_global_limit

    install_global_limit(rpm)
    days = trading_days(start, end)
    fetched = fetch_days_to_cache(days, cache, kind="adj")
    series = load_adj_cache(days, cache)
    missing_days = [d.isoformat() for d in days if not (cache / f"adj_{_ymd(d)}.csv").exists()]
    short_days = short_cache_days(days, cache)
    if apply and (missing_days or short_days):
        # 🔴 缺的若是除权日,延续值会造出假跳变 ⇒ 缺一天都不写(评审 2026-10-31)
        return {
            "refused": "缓存缺日 / 短日,一行没写;重跑取数后再 --apply",
            "cache_missing_days": missing_days,
            "cache_short_days": short_days,
        }
    stats = {"exact": 0, "carry_prev": 0, "carry_next": 0, "none": 0}
    changed = 0
    no_cover_codes: set[str] = set()
    months = sorted({(d.year, d.month) for d in days})
    all_stage: list[tuple[str, dt.date, float]] = []
    for y, m in months:
        lo = dt.date(y, m, 1)
        hi = (dt.date(y + (m == 12), (m % 12) + 1, 1)) - dt.timedelta(days=1)
        with db_session() as conn:
            rows = conn.execute(
                "SELECT code, trade_date, adj_factor FROM daily_quotes WHERE trade_date BETWEEN %s AND %s",
                (max(lo, start), min(hi, end)),
            ).fetchall()
            stage: list[tuple[str, dt.date, float]] = []
            for r in rows:
                val, how = resolve_factor(series.get(str(r["code"])), r["trade_date"])
                stats[how] += 1
                if val is None:
                    no_cover_codes.add(str(r["code"]))
                    continue
                cur = r["adj_factor"]
                if cur is None or abs(float(cur) - val) > EPS * max(1.0, abs(val)):
                    stage.append((str(r["code"]), r["trade_date"], val))
            changed += len(stage)
            if apply:
                all_stage.extend(stage)
        logger.info(f"adj_factor 回写 · {y}-{m:02d} · 待改 {len(stage)} 行 · apply={apply}")
    written = backup_path = None
    if apply and all_stage:
        backup_path = str(backup_factors(start, end, cache))
        written = apply_stage(all_stage)
    return {
        "backup": backup_path,
        "rows_written": written,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "trading_days": len(days),
        "fetched_days": fetched,
        "cache_missing_days": missing_days,
        "rows_by_source": stats,
        "rows_to_change": changed,
        "no_coverage_codes": sorted(no_cover_codes)[:50],
        "no_coverage_n": len(no_cover_codes),
        "applied": apply,
    }


def run_verify(
    start: dt.date, end: dt.date, cache: Path, *, days_n: int, rpm: int
) -> dict[str, Any]:
    """只读对账:近 N 个交易日 qfq 日收益 vs 官方 pct_chg · >1pp 事件数(库现值 vs tushare 缓存因子两版)."""
    from src.fetch.tushare_throttle import install_global_limit

    install_global_limit(rpm)
    all_days = trading_days(start, end)
    days = all_days[-(days_n + 1) :]
    fetch_days_to_cache(days, cache, kind="adj")
    fetch_days_to_cache(days[1:], cache, kind="daily")
    ts_series = load_adj_cache(days, cache)
    ts_by_code_day: dict[tuple[str, dt.date], float] = {
        (c, d): v for c, s in ts_series.items() for d, v in s
    }
    official: dict[tuple[str, dt.date], float] = {}
    for d in days[1:]:
        f = cache / f"daily_{_ymd(d)}.csv"
        if f.exists():
            with f.open(encoding="utf-8") as fh:
                for row in csv.reader(fh):
                    try:
                        official[(row[0], d)] = float(row[1])
                    except (ValueError, IndexError):
                        continue
    with db_session() as conn:
        rows = conn.execute(
            "SELECT code, trade_date, close, adj_factor, volume FROM daily_quotes "
            "WHERE trade_date BETWEEN %s AND %s AND close > 0 AND adj_factor > 0 ORDER BY code, trade_date",
            (days[0], days[-1]),
        ).fetchall()
    prev: dict[str, tuple[dt.date, float, float, int]] = {}
    prev_day = {
        days[i]: days[i - 1] for i in range(1, len(days))
    }  # 只比相邻交易日(库里缺行 ⇒ 跨日收益 ≠ 官方单日 pct_chg · 不算因子错)
    n = bad_db = bad_ts = 0
    samples_db: list[str] = []
    samples_ts: list[str] = []
    codes_db: set[str] = set()
    codes_ts: set[str] = set()
    for r in rows:
        c, d = str(r["code"]), r["trade_date"]
        close, af_db, vol = float(r["close"]), float(r["adj_factor"]), int(r["volume"] or 0)
        p = prev.get(c)
        prev[c] = (d, close, af_db, vol)
        off = official.get((c, d))
        af_ts_now = ts_by_code_day.get((c, d))
        af_ts_prev = ts_by_code_day.get((c, p[0])) if p else None
        if (
            not p
            or p[0] != prev_day.get(d)
            or off is None
            or vol <= 0
            or p[3] <= 0
            or af_ts_now is None
            or af_ts_prev is None
        ):
            continue
        n += 1
        r_db = (close * af_db) / (p[1] * p[2]) * 100 - 100
        r_ts = (close * af_ts_now) / (p[1] * af_ts_prev) * 100 - 100
        if abs(r_db - off) > 1.0:
            bad_db += 1
            codes_db.add(c)
            if len(samples_db) < 10:
                samples_db.append(f"{c} {d} qfq {r_db:+.2f}% vs 官方 {off:+.2f}%")
        if abs(r_ts - off) > 1.0:
            bad_ts += 1
            codes_ts.add(c)
            if len(samples_ts) < 10:
                samples_ts.append(f"{c} {d} qfq {r_ts:+.2f}% vs 官方 {off:+.2f}%")
    return {
        "window": [days[0].isoformat(), days[-1].isoformat()],
        "compared_code_days": n,
        "gt_1pp_db_current": bad_db,
        "gt_1pp_db_codes": len(codes_db),
        "gt_1pp_tushare_cache": bad_ts,
        "gt_1pp_tushare_codes": len(codes_ts),
        "samples_db": samples_db,
        "samples_tushare": samples_ts,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="复权因子全史回写为 tushare 官方值(DEC-321)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="写库(默认 dry-run:取数落缓存 + 统计,不写)")
    g.add_argument("--dry-run", action="store_true", help="不写库(默认)")
    g.add_argument("--verify", action="store_true", help="只读对账 qfq 日收益 vs 官方 pct_chg")
    g.add_argument("--restore", type=Path, default=None, help="从备份文件把因子整段换回(回滚)")
    ap.add_argument("--start", type=dt.date.fromisoformat, default=dt.date(2024, 1, 2))
    ap.add_argument("--end", type=dt.date.fromisoformat, default=None)
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    ap.add_argument("--rpm", type=int, default=55, help="每分钟调用上限(默认 55)")
    ap.add_argument("--verify-days", type=int, default=250)
    a = ap.parse_args(argv)
    end = a.end or dt.date.today()
    if a.restore:
        print(json.dumps({"restored": restore_backup(a.restore)}, ensure_ascii=False))
        return 0
    if a.verify:
        res = run_verify(a.start, end, a.cache_dir, days_n=a.verify_days, rpm=a.rpm)
    else:
        res = run_backfill(a.start, end, a.cache_dir, apply=a.apply, rpm=a.rpm)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    return 1 if res.get("cache_missing_days") or res.get("refused") else 0


if __name__ == "__main__":
    raise SystemExit(main())
