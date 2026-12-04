#!/usr/bin/env python
"""futures_daily_archive 表回填(L4a · 2026-05-17 DEC-069)

数据源:akshare futures_zh_daily_sina(symbol="LH0" 等主力连续合约)
策略:30 核心期货品种 × 1 次 ak 调用拉全历史 · backfill 2025-01-01 起

品种清单(投资版核心 · skill-104 D6 服务):
- 农产品: LH0 c0 m0 p0 y0 OI0 RM0 SR0 CF0 AP0
- 黑色: i0 jm0 j0 rb0 hc0
- 有色: cu0 al0 zn0 ni0 sn0
- 贵金: au0 ag0
- 化工: TA0 MA0 PP0 v0 ru0
- 能源: SC0 fu0
- 期指: IF0 IC0 IH0 IM0
- 国债: TS0 TF0 T0 TL0

时长估算:35 品种 × 1.5s rate = ~60 秒 ak 调用 + 写库 ~1 分钟 = ~2 分钟

用法:
    uv run python scripts/backfill_futures_daily.py
    uv run python scripts/backfill_futures_daily.py --start 2025-01-01
    uv run python scripts/backfill_futures_daily.py --symbols LH0,c0,m0 --start 2025-01-01
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.mcp_servers._helpers import ak_call, df_to_records  # noqa: E402

logger = get_logger("db")

# 主力连续合约 symbol → exchange 映射(D8.2 skill-104 服务)
SYMBOL_EXCHANGE = {
    # 农产品
    "LH0": "DCE",
    "c0": "DCE",
    "m0": "DCE",
    "p0": "DCE",
    "y0": "DCE",
    "OI0": "CZCE",
    "RM0": "CZCE",
    "SR0": "CZCE",
    "CF0": "CZCE",
    "AP0": "CZCE",
    # 黑色
    "i0": "DCE",
    "jm0": "DCE",
    "j0": "DCE",
    "rb0": "SHFE",
    "hc0": "SHFE",
    # 有色
    "cu0": "SHFE",
    "al0": "SHFE",
    "zn0": "SHFE",
    "ni0": "SHFE",
    "sn0": "SHFE",
    # 贵金
    "au0": "SHFE",
    "ag0": "SHFE",
    # 化工
    "TA0": "CZCE",
    "MA0": "CZCE",
    "PP0": "DCE",
    "v0": "DCE",
    "ru0": "SHFE",
    # 能源
    "SC0": "INE",
    "fu0": "SHFE",
    # 期指
    "IF0": "CFFEX",
    "IC0": "CFFEX",
    "IH0": "CFFEX",
    "IM0": "CFFEX",
    # 国债
    "TS0": "CFFEX",
    "TF0": "CFFEX",
    "T0": "CFFEX",
    "TL0": "CFFEX",
}


def _safe(rec: dict, key: str) -> float | None:
    v = rec.get(key)
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


def backfill_one_symbol(symbol: str, start: _dt.date, *, dry_run: bool) -> tuple[int, int]:
    """单品种 backfill · 拉全历史 · 过滤 start 起 · 返 (fetched, inserted)"""
    try:
        df = ak_call("futures_zh_daily_sina", symbol=symbol)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"futures_zh_daily_sina({symbol}) failed: {type(e).__name__}: {e!s:.150}")
        return 0, 0

    records = df_to_records(df)
    if not records:
        return 0, 0

    exchange = SYMBOL_EXCHANGE.get(symbol, "")
    fetched = 0
    inserted = 0
    if dry_run:
        for r in records:
            d = r.get("date")
            if isinstance(d, str):
                try:
                    td = _dt.date.fromisoformat(d[:10])
                except ValueError:
                    continue
            elif isinstance(d, _dt.date):
                td = d
            else:
                continue
            if td >= start:
                fetched += 1
        return fetched, 0

    with db_session() as conn, conn.cursor() as cur:
        prev_close: float | None = None
        for r in records:
            d_raw = r.get("date")
            if isinstance(d_raw, str):
                try:
                    td = _dt.date.fromisoformat(d_raw[:10])
                except ValueError:
                    continue
            elif isinstance(d_raw, _dt.date):
                td = d_raw
            else:
                continue
            if td < start:
                # 仍要更新 prev_close · 否则跨 start 边界第一天 change_pct 算错
                close = _safe(r, "close")
                if close is not None:
                    prev_close = close
                continue
            fetched += 1
            close = _safe(r, "close")
            change_pct = None
            if close is not None and prev_close is not None and prev_close != 0:
                change_pct = (close - prev_close) / prev_close * 100
            try:
                cur.execute("SAVEPOINT sp_row")
                cur.execute(
                    """
                    INSERT INTO futures_daily_archive
                    (symbol, trade_date, open, high, low, close, settle,
                     volume, open_interest, change_pct, exchange)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (symbol, trade_date) DO UPDATE SET
                        open = EXCLUDED.open,
                        high = EXCLUDED.high,
                        low = EXCLUDED.low,
                        close = EXCLUDED.close,
                        settle = EXCLUDED.settle,
                        volume = EXCLUDED.volume,
                        open_interest = EXCLUDED.open_interest,
                        change_pct = EXCLUDED.change_pct,
                        exchange = EXCLUDED.exchange
                    """,
                    (
                        symbol,
                        td,
                        _safe(r, "open"),
                        _safe(r, "high"),
                        _safe(r, "low"),
                        close,
                        _safe(r, "settle"),
                        int(r.get("volume") or 0),
                        int(r.get("hold") or 0),
                        change_pct,
                        exchange,
                    ),
                )
                cur.execute("RELEASE SAVEPOINT sp_row")
                inserted += 1
            except Exception as e:  # noqa: BLE001
                with contextlib.suppress(Exception):  # SAVEPOINT rollback 失败不阻塞
                    cur.execute("ROLLBACK TO SAVEPOINT sp_row")
                logger.warning(f"upsert({symbol},{td}) failed: {type(e).__name__}: {e!s:.150}")

            if close is not None:
                prev_close = close

    return fetched, inserted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="futures_daily_archive backfill · DEC-069 L4a")
    parser.add_argument(
        "--symbols",
        type=str,
        default=",".join(SYMBOL_EXCHANGE.keys()),
        help=f"逗号分隔 symbol · 默认 {len(SYMBOL_EXCHANGE)} 核心品种",
    )
    parser.add_argument("--start", type=str, default="2025-01-01")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    start = _dt.date.fromisoformat(args.start)
    print(f"\n=== futures_daily backfill · {len(symbols)} symbols · start={start} ===\n")

    total_fetched = 0
    total_inserted = 0
    for sym in symbols:
        fetched, inserted = backfill_one_symbol(sym, start, dry_run=args.dry_run)
        ex = SYMBOL_EXCHANGE.get(sym, "")
        print(f"  [{sym:6s} {ex:6s}] fetched={fetched} · inserted={inserted}")
        total_fetched += fetched
        total_inserted += inserted

    print(f"\n=== done · fetched {total_fetched} · inserted {total_inserted} ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
