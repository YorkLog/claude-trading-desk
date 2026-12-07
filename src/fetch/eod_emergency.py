"""iFinD 行情池烧穿(-4302)时的**日 K** 应急 —— 收盘后写方用 tushare 认证日线顶上(2026-10-15 夜 · 用户(略))

`ths_hq` 日 K 与盘中 `ths_rq` 同一个行情池 ⇒ 周五收盘后基准指数 / 资金流大盘行的指数列 / 申万日线 / ETF 日线 /
AH 溢价的 H 股收盘 / 大宗的上证指数列全会 `-4302`。本模块按 `ths_hq` 原始行形状出数(`thscode` / `time` /
`open` / `high` / `low` / `close` / `volume` / `amount` / `changeRatio`)⇒ 调用点只换来源,下游一字不改;每行带 `_source`。

| iFinD 码 | tushare | 单位换算(10-15 夜真调)|
|---|---|---|
| 沪深指数 `000300.SH` / `399006.SZ` / `932000.CSI` | `index_daily` | `vol` 手(= iFinD 指数口径)· `amount` 千元 ⇒ ×N 元 |
| 海外指数 `SPX.GI` / `IXIC.GI` / `DJI.GI` / `HSI.HK` | `index_global` | 无成交额;量不给(口径未核)|
| 申万 `801010.SL` | `sw_daily`(`801010.SI`)| 只用收盘 / 涨跌幅 |
| ETF `510300.SH` | `fund_daily` | `vol` 手 ⇒ ×100 = 份(= iFinD ETF 口径)· `amount` 千元 ⇒ ×N 元 |
| H 股收盘 | `rt_hk_k`(当日 · 港股收盘后)| `hk_daily` 两次调用后限「1 次/小时」不可用 |

周一 00:00 重置后由各写方的 iFinD 主路径自然覆盖(它们都是 upsert 单写方)。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

SOURCE = "tushare_eod_emergency"
GLOBAL_INDEX_TS: dict[str, str] = {
    "SPX.GI": "SPX",
    "IXIC.GI": "IXIC",
    "DJI.GI": "DJI",
    "HSI.HK": "HSI",
}


def _iso(d: Any) -> str:
    s = str(d or "").replace("-", "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 and s.isdigit() else ""


def _ymd(iso: str) -> str:
    return iso.replace("-", "")


def _dt_iso(iso: str) -> Any:
    from datetime import date

    return date.fromisoformat(iso)


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def tushare_row_to_hq(
    r: dict[str, Any], thscode: str, *, vol_mult: float | None, amount_mult: float | None
) -> dict[str, Any] | None:
    """一行 tushare 日线 → `ths_hq` 行形状(纯函数)· 收盘为空 ⇒ None."""
    close = _num(r.get("close"))
    t = _iso(r.get("trade_date"))
    if close is None or not t:
        return None
    vol, amt = _num(r.get("vol")), _num(r.get("amount"))
    pct = _num(r.get("pct_chg"))
    if pct is None:
        pct = _num(r.get("pct_change"))
    return {
        "thscode": thscode,
        "time": t,
        "open": _num(r.get("open")),
        "high": _num(r.get("high")),
        "low": _num(r.get("low")),
        "close": close,
        "volume": vol * vol_mult if vol is not None and vol_mult else None,
        "amount": amt * amount_mult if amt is not None and amount_mult else None,
        "changeRatio": pct,
        "_source": SOURCE,
    }


def _frame(fn: Any, **kw: Any) -> list[dict[str, Any]]:
    """取一段 · 空表重试一次(10-15 夜实测:连续密集调用时 `index_daily` 偶发静默返空表,隔一秒再调就有)."""
    import time

    for attempt in range(2):
        df = fn(**kw)
        if df is not None and len(df) and "trade_date" in df:
            return list(df.to_dict("records"))
        if attempt == 0:
            time.sleep(1.5)
    return []


#: 申万整日取数的区间上限(自然日)· 超过 ⇒ 退回逐码(长区间回补按码一次取完更省调用)
SW_WHOLE_DAY_MAX_SPAN = 31


def _sw_whole_day_rows(pro: Any, sl_codes: list[str], start: str, end: str) -> list[dict[str, Any]]:
    """申万 `.SL` 按交易日整日取 `sw_daily(trade_date)` ⇒ 一天一次调用(`ths_hq` 形状).

    🔴 2026-10-30:原来逐码取 · 498 码各调两次(空表重试)⇒ 17:25 tushare 申万日线还没发布时空转 15 分钟、写 0 行(10-16 / 10-29 / 10-30 三天
    `sw_industry_daily.close` 全空 · 19:3x 同一接口已有数)。整日一次取:没发布就当场返空,由 19:47 / 06:30 补数班再取。
    """
    from datetime import date, timedelta

    want = {c.upper().partition(".")[0]: c for c in sl_codes}
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    out: list[dict[str, Any]] = []
    for i in range((d1 - d0).days + 1):
        d = d0 + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        for r in _frame(pro.sw_daily, trade_date=d.strftime("%Y%m%d")):
            ths = want.get(str(r.get("ts_code") or "").upper().partition(".")[0])
            row = tushare_row_to_hq(r, ths, vol_mult=None, amount_mult=None) if ths else None
            if row:
                out.append(row)
    return out


def hq_rows(ths_codes: list[str], start: str, end: str) -> list[dict[str, Any]]:
    """指数 / 申万 / ETF 日 K 的 tushare 应急行(`ths_hq` 形状)· 认不出的码跳过并记一条 warning."""
    from src.fetch.tushare_backup import _pro

    pro = _pro()
    out: list[dict[str, Any]] = []
    skipped: list[str] = []
    codes = list(dict.fromkeys(ths_codes))
    sl = [c for c in codes if c.upper().endswith(".SL")]
    if len(sl) > 1 and (_dt_iso(end) - _dt_iso(start)).days < SW_WHOLE_DAY_MAX_SPAN:
        try:
            out.extend(_sw_whole_day_rows(pro, sl, start, end))
        except Exception as e:  # noqa: BLE001 · 取不到只少申万这一类(补数班再取)
            logger.warning(f"eod_emergency · 申万整日取数失败 · {type(e).__name__}: {e!s:.100}")
        codes = [c for c in codes if c not in set(sl)]
    for ths in codes:
        raw, _, mkt = ths.upper().partition(".")
        try:
            if ths.upper() in GLOBAL_INDEX_TS:
                recs = _frame(
                    pro.index_global,
                    ts_code=GLOBAL_INDEX_TS[ths.upper()],
                    start_date=_ymd(start),
                    end_date=_ymd(end),
                )
                vm, am = None, None
            elif mkt == "SL":
                recs = _frame(
                    pro.sw_daily, ts_code=f"{raw}.SI", start_date=_ymd(start), end_date=_ymd(end)
                )
                vm, am = None, None
            elif raw.startswith(("51", "52", "56", "58", "15", "16", "18")):
                recs = _frame(
                    pro.fund_daily, ts_code=ths.upper(), start_date=_ymd(start), end_date=_ymd(end)
                )
                vm, am = 100.0, 1000.0
            elif mkt in ("SH", "SZ", "CSI"):
                recs = _frame(
                    pro.index_daily, ts_code=ths.upper(), start_date=_ymd(start), end_date=_ymd(end)
                )
                vm, am = 1.0, 1000.0
            else:
                skipped.append(ths)
                continue
        except Exception as e:  # noqa: BLE001 · 单码失败只少这一码
            logger.warning(f"eod_emergency · {ths} 取数失败 · {type(e).__name__}: {e!s:.100}")
            skipped.append(ths)
            continue
        for r in sorted(recs, key=lambda x: str(x.get("trade_date"))):
            row = tushare_row_to_hq(r, ths, vol_mult=vm, amount_mult=am)
            if row:
                out.append(row)
    if skipped:
        logger.warning(f"eod_emergency · 无应急源 / 取数失败 {len(skipped)} 码 · {skipped[:10]}")
    return out


def hq_or_emergency(
    fetch: Any, ths_codes: list[str], start: str, end: str
) -> tuple[list[dict[str, Any]], bool]:
    """`fetch()` 走 iFinD `ths_hq`;闩住中 / 报 -4302 ⇒ `hq_rows` → (rows, used_emergency)."""
    from src.fetch.quote_emergency import or_emergency

    rows, used = or_emergency(fetch, lambda: hq_rows(ths_codes, start, end))
    if used:
        logger.warning(
            f"eod_emergency · 行情池烧穿 ⇒ tushare 日线顶上 · {len(ths_codes)} 码 → {len(rows)} 行"
        )
    return rows, used


def h_closes_rt(codes5: list[str]) -> dict[str, float]:
    """H 股当日收盘 `{5 位码: 收盘}`(tushare `rt_hk_k` · 港股收盘后调用 = 当日收盘价)."""
    from src.fetch.tushare_backup import _pro

    pro = _pro()
    out: dict[str, float] = {}
    for i in range(0, len(codes5), 500):
        df = pro.rt_hk_k(ts_code=",".join(f"{c}.HK" for c in codes5[i : i + 500]))
        for r in df.to_dict("records") if df is not None and len(df) else []:
            c = str(r.get("ts_code") or "").upper().removesuffix(".HK")
            v = _num(r.get("close"))
            if c and v:
                out[c] = v
    return out


__all__ = [
    "GLOBAL_INDEX_TS",
    "SOURCE",
    "h_closes_rt",
    "hq_or_emergency",
    "hq_rows",
    "tushare_row_to_hq",
]
