"""股指期权近月平值隐波日表(设计稿 2026-11-01 B6 · 0-LLM)

tushare `opt_daily(exchange='CFFEX')` 结算价 → Black-76 反推近月(到期 7~60 天)平值隐波,再算相对过去 60 日的滚动 z。
读方 = `src/fetch/money_structure.py`(恐慌格 · 高隐波提示 · 钱的结构一行)。只印读数,不进任何闸。

- 平值 = 认购认沽结算价差最小的行权价;远期按 `K + e^{rT} (C − P)` 从期权自己反推,不用现货(贴水不污染)。
- 单位:`iv_atm` 是百分数(25.3 = 25.3%)。
- 不占 iFinD。tushare 当日结算价晚到时当天没行,下一班补;读方看 `trade_date` 标日期,恐慌格缺隐波就不成立。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
from pathlib import Path
from typing import Any

from src.analytics.index_futures_basis import expiry_date
from src.core.exceptions import DataSourceError
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 期权品种 → 标的期指品种
OPT_TO_VARIETY = {"IO": "IF", "HO": "IH", "MO": "IM"}
RISK_FREE = 0.02
DTE_MIN, DTE_MAX = 7, 60
MIN_STRIKES = 5
Z_WINDOW, Z_MIN = 60, 40
#: 相邻两行最多隔几个自然日才算「日变化」(春节 / 国庆长假 9 天内)
MAX_GAP_DAYS = 10


def _ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def b76(f: float, k: float, t: float, s: float, cp: str) -> float:
    """Black-76 期权价(纯函数)."""
    d1 = (math.log(f / k) + 0.5 * s * s * t) / (s * math.sqrt(t))
    d2 = d1 - s * math.sqrt(t)
    df = math.exp(-RISK_FREE * t)
    if cp == "C":
        return df * (f * _ncdf(d1) - k * _ncdf(d2))
    return df * (k * _ncdf(-d2) - f * _ncdf(-d1))


def implied_vol(px: float, f: float, k: float, t: float, cp: str) -> float | None:
    """二分反推隐波 · 价格不合法或超出 1% ~ 300% ⇒ None."""
    if not (px > 0 and f > 0 and k > 0 and t > 0):
        return None
    lo, hi = 0.01, 3.0
    if b76(f, k, t, lo, cp) > px or b76(f, k, t, hi, cp) < px:
        return None
    for _ in range(40):
        mid = (lo + hi) / 2
        if b76(f, k, t, mid, cp) > px:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def parse_contract(ts_code: str) -> tuple[str, int, int, str, float] | None:
    """`MO2411-C-5600.CFX` → (MO, 2024, 11, C, 5600.0) · 认不出 ⇒ None."""
    try:
        head, cp, strike = str(ts_code).split(".")[0].split("-")
        prefix, yymm = head[:2], head[2:]
        if prefix not in OPT_TO_VARIETY or cp not in ("C", "P") or len(yymm) != 4:
            return None
        return prefix, 2000 + int(yymm[:2]), int(yymm[2:]), cp, float(strike)
    except (ValueError, AttributeError):
        return None


def atm_iv(
    rows: list[dict[str, Any]], d: _dt.date, *, is_trading_day: Any = None
) -> list[dict[str, Any]]:
    """一天的 opt_daily 行 → 每个品种一行近月平值隐波(纯函数)."""
    book: dict[str, dict[_dt.date, dict[float, dict[str, float]]]] = {}
    for r in rows:
        p = parse_contract(str(r.get("ts_code") or ""))
        settle = r.get("settle")
        if p is None or settle is None:
            continue
        try:
            px = float(settle)
        except (TypeError, ValueError):
            continue
        if not px > 0:
            continue
        prefix, y, m, cp, k = p
        exp = expiry_date(y, m, is_trading_day)
        book.setdefault(prefix, {}).setdefault(exp, {}).setdefault(k, {})[cp] = px
    out: list[dict[str, Any]] = []
    for prefix, by_exp in sorted(book.items()):
        near = [e for e in by_exp if DTE_MIN <= (e - d).days <= DTE_MAX]
        if not near:
            continue
        exp = min(near)
        pairs = {k: v for k, v in by_exp[exp].items() if "C" in v and "P" in v}
        if len(pairs) < MIN_STRIKES:
            continue
        k0 = min(pairs, key=lambda k: abs(pairs[k]["C"] - pairs[k]["P"]))
        dte = (exp - d).days
        t = dte / 365.0
        fwd = k0 + math.exp(RISK_FREE * t) * (pairs[k0]["C"] - pairs[k0]["P"])
        ivs = [
            v
            for v in (
                implied_vol(pairs[k0]["C"], fwd, k0, t, "C"),
                implied_vol(pairs[k0]["P"], fwd, k0, t, "P"),
            )
            if v is not None
        ]
        if not ivs:
            continue
        out.append(
            {
                "trade_date": d,
                "variety": OPT_TO_VARIETY[prefix],
                "expiry": exp,
                "dte": dte,
                "fwd": round(fwd, 4),
                "iv_atm": round(sum(ivs) / len(ivs) * 100, 4),
            }
        )
    return out


def rolling_z(history: list[float], value: float) -> float | None:
    """value 相对 history(不含当日 · 取最近 60 个 · 至少 40 个)的 z · 没波动 ⇒ None."""
    h = history[-Z_WINDOW:]
    if len(h) < Z_MIN:
        return None
    mu = sum(h) / len(h)
    sd = (sum((x - mu) ** 2 for x in h) / (len(h) - 1)) ** 0.5
    return round((value - mu) / sd, 3) if sd > 0 else None


_UPSERT = """
INSERT INTO index_option_iv_daily (trade_date, variety, expiry, dte, fwd, iv_atm, iv_z, iv_chg_z, source)
VALUES (%(trade_date)s, %(variety)s, %(expiry)s, %(dte)s, %(fwd)s, %(iv_atm)s, %(iv_z)s, %(iv_chg_z)s, %(source)s)
ON CONFLICT (trade_date, variety) DO UPDATE SET
  expiry = EXCLUDED.expiry, dte = EXCLUDED.dte, fwd = EXCLUDED.fwd, iv_atm = EXCLUDED.iv_atm,
  iv_z = EXCLUDED.iv_z, iv_chg_z = EXCLUDED.iv_chg_z, source = EXCLUDED.source, pulled_at = now()
"""


def _is_trading_day_fn() -> Any:
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory

        load_calendar_into_memory()

        def _safe(d: _dt.date) -> bool:
            # 日历只有 2024 起,研究数据从 2022-12 起:缺的年份只跳周末(与下面降级同口径)
            try:
                return bool(is_trading_day(d))
            except DataSourceError:
                return d.weekday() < 5

        return _safe
    except Exception as e:  # noqa: BLE001 · 日历缺 ⇒ 只跳周末(与 index_futures_basis 同)
        logger.warning(f"index_option_iv · 交易日历降级 · {type(e).__name__}: {e!s:.100}")
        return None


def write_rows(conn: Any, rows: list[dict[str, Any]], source: str = "tushare") -> int:
    """写一天的行 · z 用表里更早的日子算(幂等).

    iv_chg_z 相对历史「日变化」算;更早日子按 trade_date 取。
    """
    for r in rows:
        prior = conn.execute(
            "SELECT trade_date, iv_atm FROM (SELECT trade_date, iv_atm FROM index_option_iv_daily "
            "WHERE variety = %s AND trade_date < %s ORDER BY trade_date DESC LIMIT %s) t ORDER BY trade_date",
            (r["variety"], r["trade_date"], Z_WINDOW + 1),
        ).fetchall()
        hist = [float(x["iv_atm"]) for x in prior]
        chg_hist = [b - a for a, b in zip(hist, hist[1:], strict=False)]
        # 上一行隔了长假以外的缺口 ⇒ 这不是日变化,z 留空(恐慌格不成立)
        gap_ok = bool(prior) and (r["trade_date"] - prior[-1]["trade_date"]).days <= MAX_GAP_DAYS
        conn.execute(
            _UPSERT,
            {
                **r,
                "iv_z": rolling_z(hist, r["iv_atm"]),
                "iv_chg_z": rolling_z(chg_hist, r["iv_atm"] - hist[-1]) if gap_ok else None,
                "source": source,
            },
        )
    return len(rows)


def fetch_day(d: _dt.date) -> list[dict[str, Any]]:
    """tushare 一天的 CFFEX 期权日线 → 每品种一行(网络层)."""
    from src.fetch.tushare_supplement import _ensure_pro

    df = _ensure_pro().opt_daily(trade_date=d.strftime("%Y%m%d"), exchange="CFFEX")
    if df is None or df.empty:
        return []
    return atm_iv(df.to_dict("records"), d, is_trading_day=_is_trading_day_fn())


def backfill_raw(raw_dir: Path) -> dict[str, Any]:
    """用研究下载的 `var/idxopt/raw/opt_*.pkl` 回填(一次性)· 按日期升序保证 z 能用上更早的日子."""
    import pandas as pd

    itd = _is_trading_day_fn()
    n_days = n_rows = 0
    with db_session() as conn:
        for f in sorted(raw_dir.glob("opt_2*.pkl")):
            d = _dt.datetime.strptime(f.stem[4:], "%Y%m%d").date()
            df = pd.read_pickle(f)
            if df is None or df.empty:
                continue
            rows = atm_iv(df.to_dict("records"), d, is_trading_day=itd)
            n_rows += write_rows(conn, rows, source="tushare_backfill")
            n_days += 1
        conn.commit()
    return {"days": n_days, "rows": n_rows}


def run_day(d: _dt.date) -> dict[str, Any]:
    rows = fetch_day(d)
    if not rows:
        return {"date": d.isoformat(), "rows": 0, "note": "tushare 当日结算价未到 · 下一班补"}
    with db_session() as conn:
        n = write_rows(conn, rows)
        conn.commit()
    return {"date": d.isoformat(), "rows": n, "iv": {r["variety"]: r["iv_atm"] for r in rows}}


@scheduled_job(
    trigger="cron",
    operation="index_option_iv",
    trading_day_only=True,
    hour="19,21",
    minute=25,
    day_of_week="mon-fri",
)
def job_index_option_iv() -> dict[str, Any]:
    """交易日 19:25 / 21:25 · 股指期权近月平值隐波(幂等 · 21:25 接住结算价晚到)."""
    return run_day(today_cn())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="股指期权近月平值隐波日表")
    ap.add_argument("--date", help="单日 YYYY-MM-DD(缺省今天)")
    ap.add_argument("--backfill-raw", help="研究数据目录(如 var/idxopt/raw)· 一次性回填")
    a = ap.parse_args(argv)
    if a.backfill_raw:
        print(json.dumps(backfill_raw(Path(a.backfill_raw)), ensure_ascii=False))
        return 0
    d = _dt.date.fromisoformat(a.date) if a.date else today_cn()
    print(json.dumps(run_day(d), ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "atm_iv",
    "b76",
    "implied_vol",
    "job_index_option_iv",
    "parse_contract",
    "rolling_z",
    "run_day",
    "write_rows",
]
