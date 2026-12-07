"""行情池重置后补缺(设计稿 2026-11-01 A9 · 0-LLM)

iFinD 行情池周一 00:00 重置。上一周烧穿期间缺的东西(`#1057`:日线写方的估值列 · 概念板块成交额 · 六大指数分钟线 · 宽基估值)
原来要人记着补。现在每周一 00:03 跑一遍:按上一周缺口逐日调现成写方,全部幂等,没缺就是空转一次。
补了东西就重建一次证据包:夜链 00:10 起跑(2026-11-01 用户),研判场才读得到补过的数。
没烧穿的周不打接口:日线与板块只在 `daily_basic_daily.pe` / `ths_concept_daily.amount` 当日空值占比超线时才重取。
"""

from __future__ import annotations

import datetime as _dt
import subprocess
import sys
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
LOOKBACK_TD = 10
#: 当日空值占比超过它算「烧穿期缺」(平时有少量停牌空值)
NULL_SHARE_MAX = 0.2
_TIMEOUT_S = 1800


def days_to_fill(rows: list[dict[str, Any]]) -> list[_dt.date]:
    """{d, n, nulls} → 空值占比超线的日子(纯函数 · 当天没行也算缺 · 调用方给窗内交易日)."""
    return [
        r["d"] for r in rows if not r.get("n") or (r.get("nulls") or 0) / r["n"] > NULL_SHARE_MAX
    ]


def _recent_days(conn: Any, today: _dt.date) -> list[_dt.date]:
    rows = conn.execute(
        "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date < %s "
        "ORDER BY trade_date DESC LIMIT %s",
        (today, LOOKBACK_TD),
    ).fetchall()
    return sorted(r["trade_date"] for r in rows)


def _gaps(conn: Any, days: list[_dt.date], table: str, col: str) -> list[_dt.date]:
    rows = conn.execute(
        f"SELECT trade_date AS d, count(*) AS n, count(*) FILTER (WHERE {col} IS NULL) AS nulls "  # noqa: S608 · 表列名常量
        f"FROM {table} WHERE trade_date = ANY(%s) GROUP BY 1",
        (days,),
    ).fetchall()
    got = {r["d"]: dict(r) for r in rows}
    return days_to_fill([got.get(d) or {"d": d, "n": 0, "nulls": 0} for d in days])


def _run(args: list[str]) -> int:
    """跑一个写方 · 超时记 -1,不让后面几步陪葬."""
    try:
        return subprocess.run(  # noqa: S603 · 命令全部来自本模块字面量
            [sys.executable, "-m", *args],
            cwd=ROOT,
            capture_output=True,
            timeout=_TIMEOUT_S,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).returncode
    except subprocess.TimeoutExpired:
        logger.warning(f"post_quota_reset · 超时 · {args}")
        return -1


def fill_commands(label: str, d: _dt.date) -> list[str]:
    """各写方的命令行(纯函数)· `ifind_boards --backfill-k` 只认 --start / --end."""
    iso = d.isoformat()
    if label == "daily_basic":
        return ["src.fetch.ifind_eod", "--date", iso]
    return ["src.fetch.ifind_boards", "--backfill-k", "--start", iso, "--end", iso]


def run_fill(today: _dt.date | None = None) -> dict[str, Any]:
    t = today or today_cn()
    with db_session() as conn:
        days = _recent_days(conn, t)
        basic = _gaps(conn, days, "daily_basic_daily", "pe")
        boards = _gaps(conn, days, "ths_concept_daily", "amount")
    out: dict[str, Any] = {"window": [d.isoformat() for d in days]}
    for label, gaps in (("daily_basic", basic), ("concept_k", boards)):
        out[label] = {d.isoformat(): _run(fill_commands(label, d)) for d in gaps}
    failed = [
        f"{k}:{d}" for k in ("daily_basic", "concept_k") for d, rc in out[k].items() if rc != 0
    ]
    # 分钟线 upsert 幂等 · 窗口 10 自然日 ⇒ 不用判缺
    try:
        from src.fetch.intraday_bars_backfill import run_index_daily

        out["index_bars"] = dict(run_index_daily())
    except Exception as e:  # noqa: BLE001 · 单步隔离
        failed.append(f"index_bars:{type(e).__name__}")
    if basic:
        # 个股估值回来之后重算申万 / 宽基估值(只读库里的个股估值)
        try:
            from src.fetch.ifind_sw_index import recompute_valuations

            out["valuations"] = recompute_valuations(min(basic), max(basic))
        except Exception as e:  # noqa: BLE001 · 单步隔离
            failed.append(f"valuations:{type(e).__name__}")
    if basic or boards:
        # 研判场读的证据包是 23:35 建的,早于本次补数 ⇒ 补了东西就在它开工(00:10)前再建一次;
        # 非开庭夜 / 研判场已收工由重建函数自己跳过(收工后那次重建给庭)· 约 2 分钟
        try:
            from src.fetch.night_chain_jobs import job_evidence_pack_pre_mr_rebuild

            out["pack_rebuild"] = job_evidence_pack_pre_mr_rebuild()
            if out["pack_rebuild"].get("error"):
                failed.append("pack_rebuild")
        except Exception as e:  # noqa: BLE001 · 单步隔离
            failed.append(f"pack_rebuild:{type(e).__name__}")
    if failed:
        out["error"] = f"补缺失败 {failed}"  # registry 软失败把它拼进告警卡
    logger.info(f"post_quota_reset · {out}")
    return out


@scheduled_job(
    trigger="cron", operation="post_quota_reset_fill", day_of_week="mon", hour=0, minute=3
)
def job_post_quota_reset_fill() -> dict[str, Any]:
    """每周一 00:03(行情池 00:00 重置后)· 补上一周烧穿期缺的估值 · 概念成交额 · 指数分钟线."""
    return run_fill()


if __name__ == "__main__":  # pragma: no cover
    print(run_fill())


__all__ = ["days_to_fill", "fill_commands", "job_post_quota_reset_fill", "run_fill"]
