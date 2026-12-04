"""线 ETF 与宽基 ETF 的每拍快照价(派工单 E1 · E6 · 台账 #1311 / #1323 · DEC-341)

## 查清的是哪一种

机会账「尾盘买线 ETF」基线(`opportunity_ledger._baselines` 的 `tail_etf`)按 `market_snapshot_5min` 里那只 ETF 的那一拍取价;
全市场快照的取数面是 `ifind_realtime.market_snapshot()` 的缺省宇宙 `a_share_codes()` = `stocks` 表里 `^(00|30|60|68|92|43|83|87)` 的票 ——
**ETF(15 / 51 / 56 / 58 打头)根本不在取数面里**,不是「在而取不到」(代码转 iFinD 码 `ifind_eod.to_ths_code` 对 5 / 15 打头的 ETF
本来就转得对 · 「深市 ETF 裸码判不出市场」那一处是大单作业走的另一个函数 `code_normalize.raw6`,与快照无关)。

## 修法(不动全 A 快照本身)

全 A 快照那一份同时喂市场组读数 · 快闸 · 涨跌停家数(`env_gear_live` 对快照里每一行数家数)⇒ 把 ETF 掺进去会改这些读数。
所以另起一个 0-LLM 作业:每个读数拍(同一分钟 · 晚 20 秒)只取「线映射的行业 ETF ∪ 国家队宽基 ∪ 恐慌腿三只」这一小圈,
用同一个取数函数(`ifind_realtime.quotes` · 行情池烧穿走同一个应急口)、同一个落库函数(`market_snapshot.persist_snapshot` · 同一拍同码覆盖)
写进 `market_snapshot_5min`(同一个 `tick_ts`)⇒ 机会账照原样读到价;另交读函数 `price_at` 给机会账(下一轮 E2 用)。
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 读价时最多往前找几分钟(与机会账 `TICK_SLACK_MIN` 同量级 · 一拍 5 分钟)
PRICE_SLACK_MIN = 6


def snapshot_etf_codes() -> list[str]:
    """要每拍取快照价的 ETF:线映射的行业 ETF(`config/etf_line_map.yaml`)∪ 国家队宽基 ∪ 恐慌腿三只."""
    from src.core.board_rules import BETA_REBOUND_ETFS
    from src.core.etf_index_map import national_team_codes
    from src.core.etf_line_map import etf_map

    return sorted(set(etf_map()) | set(national_team_codes()) | set(BETA_REBOUND_ETFS))


def run_etf_snapshot(
    now: datetime | None = None, *, codes: Sequence[str] | None = None
) -> dict[str, Any]:
    """取一拍 ETF 快照并落 `market_snapshot_5min`(tick_ts = 这一分钟 · 与全 A 快照同一拍)."""
    from src.db.market_snapshot import dominant_source, persist_snapshot
    from src.db.pool import db_session
    from src.fetch.ifind_realtime import SNAPSHOT_INDICATORS, quotes

    now = now or now_cn()
    ts = now.replace(second=0, microsecond=0)
    universe = list(codes) if codes is not None else snapshot_etf_codes()
    rows = quotes(universe, SNAPSHOT_INDICATORS)
    got = sorted(rows)
    out: dict[str, Any] = {
        "tick": ts.isoformat(),
        "expected": len(universe),
        "got": len(got),
        "missing": sorted(set(universe) - set(got)),
    }
    if not rows:
        out["error"] = "ETF 快照一行都没取到"
        return out
    with db_session() as conn:
        out["rows"] = persist_snapshot(
            conn,
            rows,
            trade_date=ts.date(),
            tick_ts=ts,
            tick_kind="regular",
            source=dominant_source(rows) or "ifind",
        )
        conn.commit()
    return out


@scheduled_job(
    trigger="cron",
    operation="etf_snapshot_tick",
    trading_day_only=True,
    minute="*/5",
    hour="9-14",
    second=20,
    day_of_week="mon-fri",
)
def job_etf_snapshot_tick(now: Any | None = None) -> dict[str, Any]:
    """交易时段每 5 分钟(读数拍那一分钟 · 晚 20 秒)· 线 ETF 与宽基 ETF 快照价 → market_snapshot_5min(0-LLM)."""
    from src.db.job_receipts import note_receipt
    from src.fetch.intraday_readings_job import in_window

    now = now or now_cn()
    if not in_window(now.time()):
        return {"skipped": "窗口外", "at": now.isoformat()}
    out = run_etf_snapshot(now)
    note_receipt(
        rows_written=int(out.get("rows") or 0),
        covers_date=now.date(),
        degraded=bool(out.get("missing")),
        source="market_snapshot_5min(ETF 小圈)← ifind_realtime.quotes",
    )
    return out


def price_at(conn: Any, d: date, code: str, at: datetime) -> dict[str, Any] | None:
    """这只 ETF 在 `at` 那一拍(往前最多 PRICE_SLACK_MIN 分钟)的快照价(读函数 · 给机会账)· 取不到 ⇒ None."""
    r = conn.execute(
        "SELECT tick_ts, price, source FROM market_snapshot_5min WHERE trade_date = %s AND code = %s "
        "AND tick_ts <= %s AND tick_ts >= %s AND price IS NOT NULL ORDER BY tick_ts DESC LIMIT 1",
        (d, code, at, at - _dt.timedelta(minutes=PRICE_SLACK_MIN)),
    ).fetchone()
    if not r:
        return None
    return {
        "code": code,
        "tick_ts": r["tick_ts"],
        "price": float(r["price"]),
        "source": r["source"],
    }


def coverage(
    conn: Any, d: date, at: datetime, codes: Sequence[str] | None = None
) -> dict[str, Any]:
    """那一拍线 ETF 有没有快照价(对账用):应有几只 · 有几只 · 缺哪几只."""
    universe = list(codes) if codes is not None else snapshot_etf_codes()
    rows = conn.execute(
        "SELECT DISTINCT code FROM market_snapshot_5min WHERE trade_date = %s AND code = ANY(%s) "
        "AND tick_ts <= %s AND tick_ts >= %s AND price IS NOT NULL",
        (d, universe, at, at - _dt.timedelta(minutes=PRICE_SLACK_MIN)),
    ).fetchall()
    have = sorted(str(r["code"]) for r in rows)
    return {
        "expected": len(universe),
        "present": len(have),
        "missing": sorted(set(universe) - set(have)),
    }


__all__ = [
    "PRICE_SLACK_MIN",
    "coverage",
    "job_etf_snapshot_tick",
    "price_at",
    "run_etf_snapshot",
    "snapshot_etf_codes",
]
