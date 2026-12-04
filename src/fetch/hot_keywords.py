"""东财个股热搜概念热度落表(DEC-261 · 批 3 · 「雪球热词 job 落表」· 19:52 · 0-LLM)

AKShare `stock_hot_keyword_em(symbol="SZ000665")` 一票一调,返「时间 / 股票代码 / 概念名称 / 概念代码 / 热度」几行(2026-10-02 真调)。
它是**个股 → 概念热度**,不是全市场热词榜 ⇒ 只对宇宙取(持仓 + 当日候选面 + 主线页龙头 · 上限 `MAX_CODES`),
一票失败记一笔继续,全部失败才算 job 失败。弱手接盘度第 ④ 件(`game_state.retail_absorb`)读它;MCP `get_xueqiu_hot_keywords` 仍是即时读口。
"""

from __future__ import annotations

import time
from datetime import date
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.game_state import upsert_hot_keywords
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 一晚最多取多少只(每只一次 HTTP · 东财接口无官方限流说明 · 120 只 ≈ 1 分钟)
MAX_CODES = 120
#: 两次调用间隔(秒)
CALL_GAP_SEC = 0.25


def _symbol(code: str) -> str:
    c = str(code)[:6]
    return ("SZ" if c[0] in "03" else ("BJ" if c[0] in "489" else "SH")) + c


def universe_codes(conn: Any, td: date, cap: int = MAX_CODES) -> list[str]:
    """持仓 → 候选面(shortlist_daily)→ 主线页龙头,去重保序,截到 cap."""
    out: list[str] = []
    seen: set[str] = set()

    def _add(c: Any) -> None:
        s = str(c or "")[:6]
        if len(s) == 6 and s not in seen:
            seen.add(s)
            out.append(s)

    for r in conn.execute(
        "SELECT code FROM holdings WHERE closed_at IS NULL ORDER BY code"
    ).fetchall():
        _add(r["code"])
    for r in conn.execute(
        "SELECT DISTINCT code FROM shortlist_daily WHERE trade_date = %s ORDER BY code", (td,)
    ).fetchall():
        _add(r["code"])
    for r in conn.execute(
        "SELECT leader_code FROM market_mainline_daily WHERE trade_date = %s AND leader_code IS NOT NULL ORDER BY rank",
        (td,),
    ).fetchall():
        _add(r["leader_code"])
    return out[:cap]


def parse_records(code: str, td: date, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """接口行 → 表行(纯函数)· 列名按东财中文原文认."""
    out: list[dict[str, Any]] = []
    for rec in records or []:
        cc = str(rec.get("概念代码") or "").strip()
        if not cc:
            continue
        hot_raw = rec.get("热度")
        try:
            hot = float(hot_raw) if hot_raw is not None else None
        except (TypeError, ValueError):
            hot = None
        out.append(
            {
                "trade_date": td,
                "code": code,
                "concept_code": cc,
                "concept_name": (str(rec.get("概念名称") or "") or None),
                "hot": hot,
                "snapshot_ts": (str(rec.get("时间") or "") or None),
                "source_vendor": "akshare_em",
            }
        )
    return out


def run_hot_keywords(td: date | None = None, *, cap: int = MAX_CODES) -> dict[str, Any]:
    from src.mcp_servers._helpers import ak_call, df_to_records

    d = td or today_cn()
    with db_session() as conn:
        row = conn.execute(
            "SELECT MAX(trade_date) AS d FROM daily_quotes WHERE trade_date <= %s", (d,)
        ).fetchone()
        trade_d = row["d"] if row and row["d"] else d
        codes = universe_codes(conn, trade_d, cap)
    rows: list[dict[str, Any]] = []
    failed: list[str] = []
    for i, c in enumerate(codes):
        try:
            df = ak_call("stock_hot_keyword_em", symbol=_symbol(c))
            rows.extend(parse_records(c, trade_d, df_to_records(df)))
        except Exception as e:  # noqa: BLE001 · 一票失败不毁整轮
            failed.append(f"{c}:{type(e).__name__}")
        if i + 1 < len(codes):
            time.sleep(CALL_GAP_SEC)
    written = upsert_hot_keywords(rows)
    res = {
        "trade_date": trade_d.isoformat(),
        "codes": len(codes),
        "rows": written,
        "failed": failed[:10],
        "failed_n": len(failed),
    }
    if codes and len(failed) == len(codes):
        res["error"] = f"hot_keywords · 全部 {len(codes)} 只取数失败 · {failed[0]}"
    logger.info(f"hot_keywords · {res}")
    return res


@scheduled_job(trigger="cron", operation="hot_keywords_daily", hour=19, minute=52)
def job_hot_keywords() -> dict[str, Any]:
    """北京 19:52 · 宇宙个股热搜概念热度落表(弱手接盘度第 ④ 件 · 19:57 票级博弈状态表之前)."""
    return run_hot_keywords()


__all__ = ["MAX_CODES", "job_hot_keywords", "parse_records", "run_hot_keywords", "universe_codes"]
