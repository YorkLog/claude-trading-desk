"""期指基差 · 取数与计算(`pending_work#192` 收官 · 2026-08-18)

## 分两段,原因见 `src/db/migrations/versions/0157_*.py`

1. **逐合约日线回补** → `futures_daily_archive`(原始行情 · PK `(symbol, trade_date)`)
   —— 84 个合约 × 1 次网络,拿到就不用再拉
2. **基差计算** → `index_futures_basis_daily`(派生量)
   —— 纯 SQL + 纯函数,换口径重算不必重拉

## 🔴 每天跑的是哪一段

日更 job 两段都跑,但第 1 段**只拉当月与次月两张合约**(不是 84 张):
近月每月只滚一次,而次月合约在滚之前就该有数据。
⇒ 稳态每日 **8 次网络调用**(4 品种 × 2 合约),不烧配额(新浪免费源)。

## ⚠️ 它不产生任何判断

基差是**事实**不是信号。本模块只落库,**不设阈值、不推卡、不进任何闸** ——
「贴水多少算恐慌」属研究问题,要接进决策面按判据五件直接上线(铁律 50 · 预注册已随 DEC-226 取消)并写清对谁 / 干什么(铁律 44)。
📍 现在把它落库的理由只有一条:**委托簿那种事后不可重建的量才需要抢时间,
基差是可回补的**(2026-08-17 已实证),所以它的价值在「有一份干净的历史可供研究」,
不在「今天就用上」。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import timedelta
from typing import Any

from src.analytics.index_futures_basis import (
    INDEX_FUTURES_SPOT,
    annualized_basis_pct,
    enumerate_contracts,
    expiry_date,
    near_month_symbol,
    reading_contract,
)
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 回补起点 —— 与 `futures_daily_archive` 主连历史同起点(2025-01),够算一整年季节性
BACKFILL_START = date_type(2025, 1, 1)


def _is_trading_day_fn() -> Any:
    """拿交易日历判定函数;日历不可用时返 None(纯函数层会降级为只跳周末)."""
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory

        load_calendar_into_memory()
        return is_trading_day
    except Exception as e:  # noqa: BLE001 · 日历缺失属可预期降级
        logger.warning(
            f"index_futures_basis · 交易日历降级(只跳周末)· {type(e).__name__}: {e!s:.100}"
        )
        return None


# ════════════════════════════════════════════════════════════════
# 第 1 段 · 逐合约日线 → futures_daily_archive
# ════════════════════════════════════════════════════════════════


def fetch_contract_daily(symbol: str) -> list[dict[str, Any]]:
    """单合约日线 → 规范化行(网络层 · 失败抛给调用方按单合约隔离)."""
    from src.mcp_servers._helpers import ak_call, df_to_records

    df = ak_call("futures_zh_daily_sina", symbol=symbol)
    rows = df_to_records(df) if df is not None else []
    out: list[dict[str, Any]] = []
    for r in rows:
        d = r.get("date")
        if not d:
            continue
        out.append(
            {
                "symbol": symbol,
                "trade_date": str(d)[:10],
                "open": r.get("open"),
                "high": r.get("high"),
                "low": r.get("low"),
                "close": r.get("close"),
                # ⚠️ 新浪该端点 settle 恒 0.0(2026-08-18 实测四品种全 0)⇒ 存 NULL 不存 0
                #    存 0 会让「结算价为零」看着像真数据,而它只是这个源没有这一列
                "settle": None,
                "volume": r.get("volume"),
                "open_interest": r.get("hold"),
                "exchange": "CFFEX",
            }
        )
    return out


def upsert_contract_rows(rows: list[dict[str, Any]]) -> int:
    """写 `futures_daily_archive`(PK symbol+trade_date · 幂等覆盖)."""
    if not rows:
        return 0
    with db_session() as conn, conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO futures_daily_archive
              (symbol, trade_date, open, high, low, close, settle, volume, open_interest, exchange)
            VALUES
              (%(symbol)s, %(trade_date)s, %(open)s, %(high)s, %(low)s, %(close)s,
               %(settle)s, %(volume)s, %(open_interest)s, %(exchange)s)
            ON CONFLICT (symbol, trade_date) DO UPDATE SET
              open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
              close = EXCLUDED.close, volume = EXCLUDED.volume,
              open_interest = EXCLUDED.open_interest, exchange = EXCLUDED.exchange
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def backfill_contracts(
    start: date_type | None = None, end: date_type | None = None
) -> dict[str, Any]:
    """回补 [start, end] 覆盖所需的全部近月合约日线.

    🔴 **单合约失败隔离**:一张合约拉不到不许拖垮整轮(84 张里有几张早已退市、
    新浪可能返空)—— 失败计数如实返回,**不静默**(no silent caps)。
    """
    s, e = start or BACKFILL_START, end or today_cn()
    contracts = enumerate_contracts(s, e)
    ok = rows_n = 0
    failed: list[str] = []
    for variety, y, m in contracts:
        sym = f"{variety}{y % 100:02d}{m:02d}"
        try:
            rows = fetch_contract_daily(sym)
            if not rows:
                failed.append(f"{sym}:empty")
                continue
            rows_n += upsert_contract_rows(rows)
            ok += 1
        except Exception as ex:  # noqa: BLE001 · 单合约隔离
            failed.append(f"{sym}:{type(ex).__name__}")
    res = {
        "contracts": len(contracts),
        "ok": ok,
        "rows": rows_n,
        "failed_n": len(failed),
        "failed": failed[:20],
    }
    logger.info(f"index_futures_basis · 回补 · {res}")
    return res


# ════════════════════════════════════════════════════════════════
# 第 2 段 · 基差计算 → index_futures_basis_daily
# ════════════════════════════════════════════════════════════════


def compute_basis(start: date_type, end: date_type) -> dict[str, Any]:
    """按交易日 × 品种算近月基差 → upsert.

    ⚠️ **缺腿要说得出缺哪条腿**:期货缺、现货缺、两条都缺是三件不同的事
    (期货缺 = 合约没回补 / 现货缺 = benchmark_quotes 那天没数),
    合成一个 `skipped` 会让下次排查从头再来。
    """
    itd = _is_trading_day_fn()
    written = 0
    miss_fut: list[str] = []
    miss_spot: list[str] = []
    with db_session() as conn:
        with conn.cursor() as cur:
            # 现货腿的交易日全集(它才是「哪些天该有基差」的权威 —— 期货腿可能缺合约)
            cur.execute(
                "SELECT DISTINCT trade_date FROM benchmark_quotes "
                "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s ORDER BY 1",
                (list(INDEX_FUTURES_SPOT.values()), start, end),
            )
            days = [dict(r)["trade_date"] for r in cur.fetchall()]

        payload: list[dict[str, Any]] = []
        for d in days:
            for variety, spot_code in INDEX_FUTURES_SPOT.items():
                sym, exp, dte = near_month_symbol(variety, d, itd)
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT close FROM futures_daily_archive WHERE symbol=%s AND trade_date=%s",
                        (sym, d),
                    )
                    fr = cur.fetchone()
                    cur.execute(
                        "SELECT close FROM benchmark_quotes WHERE code=%s AND trade_date=%s",
                        (spot_code, d),
                    )
                    sr = cur.fetchone()
                if fr is None:
                    miss_fut.append(f"{sym}@{d}")
                    continue
                if sr is None:
                    miss_spot.append(f"{spot_code}@{d}")
                    continue
                fut_c = float(dict(fr)["close"] or 0)
                spot_c = float(dict(sr)["close"] or 0)
                if fut_c <= 0 or spot_c <= 0:
                    miss_fut.append(f"{sym}@{d}:zero")
                    continue
                basis, basis_pct, ann = annualized_basis_pct(fut_c, spot_c, dte)
                payload.append(
                    {
                        "trade_date": d,
                        "variety": variety,
                        "contract": sym,
                        "expiry_date": exp,
                        "days_to_expiry": dte,
                        "spot_code": spot_code,
                        "spot_close": spot_c,
                        "futures_close": fut_c,
                        "basis": basis,
                        "basis_pct": basis_pct,
                        "annualized_pct": ann,
                    }
                )
        if payload:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO index_futures_basis_daily
                      (trade_date, variety, contract, expiry_date, days_to_expiry, spot_code,
                       spot_close, futures_close, basis, basis_pct, annualized_pct)
                    VALUES
                      (%(trade_date)s, %(variety)s, %(contract)s, %(expiry_date)s,
                       %(days_to_expiry)s, %(spot_code)s, %(spot_close)s, %(futures_close)s,
                       %(basis)s, %(basis_pct)s, %(annualized_pct)s)
                    ON CONFLICT (trade_date, variety) DO UPDATE SET
                      contract = EXCLUDED.contract, expiry_date = EXCLUDED.expiry_date,
                      days_to_expiry = EXCLUDED.days_to_expiry, spot_code = EXCLUDED.spot_code,
                      spot_close = EXCLUDED.spot_close, futures_close = EXCLUDED.futures_close,
                      basis = EXCLUDED.basis, basis_pct = EXCLUDED.basis_pct,
                      annualized_pct = EXCLUDED.annualized_pct
                    """,
                    payload,
                )
            written = len(payload)
            conn.commit()
    res = {
        "days": len(days),
        "written": written,
        "missing_futures_n": len(miss_fut),
        "missing_spot_n": len(miss_spot),
        "missing_futures": miss_fut[:10],
        "missing_spot": miss_spot[:10],
    }
    logger.info(f"index_futures_basis · 计算 · {res}")
    return res


def annualized_reading(
    conn: Any, variety: str, td: date_type, lookback_td: int = 5
) -> tuple[float | None, date_type | None]:
    """市场格的年化基差读数 → (年化 %, 读数日)· 取 ≤ td 最近一个两条腿都有行的交易日.

    合约按 `reading_contract` 换月,所以不读表 `index_futures_basis_daily`(表存的是近月事实)。
    """
    itd = _is_trading_day_fn()
    spot_code = INDEX_FUTURES_SPOT[variety]
    spots = conn.execute(
        "SELECT trade_date, close FROM benchmark_quotes WHERE code = %s AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT %s",
        (spot_code, td, lookback_td),
    ).fetchall()
    for s in spots:
        d, spot_c = s["trade_date"], float(s["close"] or 0)
        sym, _, dte = reading_contract(variety, d, itd)
        fr = conn.execute(
            "SELECT close FROM futures_daily_archive WHERE symbol = %s AND trade_date = %s",
            (sym, d),
        ).fetchone()
        fut_c = float(fr["close"] or 0) if fr else 0.0
        if fut_c > 0 and spot_c > 0:
            return annualized_basis_pct(fut_c, spot_c, dte)[2], d
    return None, None


# ════════════════════════════════════════════════════════════════
# job 注册(北京时区 · 交易日)
# ════════════════════════════════════════════════════════════════


@scheduled_job(
    trigger="cron",
    operation="index_futures_basis_eod",
    trading_day_only=True,
    hour="16,19",
    minute=10,
    day_of_week="mon-fri",
)
def job_index_futures_basis_eod() -> dict[str, Any]:
    """北京 16:10 / 19:10 · 拉当月+次月合约 → 算近月基差.

    🔴 **19:10 那班(2026-10-26 夜补)**:新浪逐合约日线 16:10 时常常还没有**近月**合约的当日行
    (实测 10-22 ~ 10-26 四个品种的近月行几乎都是次日 16:10 才写进来,而次月合约当天就有)⇒ 当日基差缺,
    19:54 `market_game_state` 按 `trade_date <= td` 取到上一日基差、证据包当日印。21:0x 现查新浪已有 10-26 近月行。
    19:10 再拉一遍让 19:54 读到当日;仍缺时博弈行 `as_of.basis` 早于行日,证据包 / 就绪包印「当日值未落」。

    🔴 **16:10 不是随手挑的**:`fetch_daily_quotes_eod` 15:30 起跑实测 **11m17s**(到 15:41),
    而现货腿 `benchmark_quotes` 的日更也在那一批里。16:10 留了近 30 分钟余量。
    ⚠️ 与 `t_card_eod_fill`(15:50)同族教训:**排在一个长任务后面时,余量要按实测耗时给,
    不是按它的起跑时刻给** —— 那次就是排在起跑后 5 分钟,两个交易日一行没写。
    ⇒ 同款兜底也照抄:本 job 算的是**近 7 天**而不是只算当天,漏一天下一次自愈。
    """
    today = today_cn()
    itd = _is_trading_day_fn()
    fetched: list[str] = []
    failed: list[str] = []
    # 当月 + 次月两张合约(近月每月只滚一次,次月要提前备好)
    for variety in INDEX_FUTURES_SPOT:
        sym_now, _, _ = near_month_symbol(variety, today, itd)
        exp_now = expiry_date(int("20" + sym_now[2:4]), int(sym_now[4:6]), itd)
        sym_next, _, _ = near_month_symbol(variety, exp_now + timedelta(days=1), itd)
        for sym in (sym_now, sym_next):
            try:
                n = upsert_contract_rows(fetch_contract_daily(sym))
                fetched.append(f"{sym}:{n}")
            except Exception as ex:  # noqa: BLE001 · 单合约隔离
                failed.append(f"{sym}:{type(ex).__name__}")
    calc = compute_basis(today - timedelta(days=7), today)
    res = {"fetched": fetched, "failed": failed, **calc}
    if failed:
        logger.warning(f"index_futures_basis_eod · {len(failed)} 张合约拉取失败 · {failed[:5]}")
    return res


__all__ = [
    "BACKFILL_START",
    "annualized_reading",
    "backfill_contracts",
    "compute_basis",
    "fetch_contract_daily",
    "job_index_futures_basis_eod",
    "upsert_contract_rows",
]
