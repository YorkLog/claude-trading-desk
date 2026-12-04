"""作业连续软失败 → 18:20 日报红项(0-LLM · 只读 · 台账 M027 · 2026-12-03 · 路 E E-2).

## 它守什么

本地作业返回 `error` ⇒ 注册表记 `soft_fail` 回执(`job_run_receipts`)+ 一张 `job_soft_fail:<作业>` 告警;告警按 §2.B 分流
首日只进日报的告警账(琥珀),3 日窗内 ≥2 个不同自然日才升即时卡 —— **升的是卡,不是红**:日报上它照旧是琥珀、不进「需处置」,
也就不会被 `ops_digest_streak` 连红 3 份转台账。实证:`morning_backfill` 11-30 ~ 12-03 连续 4 个交易日软失败
(`futures_basis_daily` 停在 11-26 · 生意社多了一个 akshare 不认识的品种),没有一个人处置。

## 口径

- 每个作业每个自然日只看**当天最后一次**跑的状态(`skipped` 不算一次跑);从最近一个跑过的日子往回数,
  连续几个跑过的日子最后一次都是 `soft_fail` / `fail` ⇒ 连续天数(没跑的日子 —— 周末 / 休市 / 作业只在交易日跑 —— 跳过不断链)。
- 连续天数 ≥ `STREAK_MIN_DAYS` ⇒ 段内 🔴 一行(作业 · 天数 · 起于哪天 · 最近一次的原因)⇒ 进「需处置」;
  连红 3 份由 `ops_digest_streak` 照常转台账(不另造登记口)。最近一次跑成功 ⇒ 链断、自动消失。
- 读不到 ⇒ 段里如实说「本轮没查成」(不是 0 条)。

🔴 红线 8:纯规则 · 只读 · 不推卡(日报一段)。
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 连续几个跑过的日子最后一次都失败 ⇒ 日报红(行为表 E-2:「连续软失败 ≥2 天进 18:20 日报红项」· 判据五件见回执)
STREAK_MIN_DAYS = 2
#: 往回看几个自然日(够覆盖一个长假后的连续失败 · 只读一张回执表)
LOOKBACK_DAYS = 14
#: 算失败的状态
FAIL_STATUSES = frozenset({"soft_fail", "fail"})


def compute_streaks(
    rows: Iterable[tuple[str, date, str, str | None]], *, min_days: int = STREAK_MIN_DAYS
) -> list[dict[str, Any]]:
    """`rows` = (作业, 日, 当天最后一次的状态, 原因) → 连续失败 ≥ min_days 的作业(纯函数 · 按连续天数降序)."""
    by_job: dict[str, list[tuple[date, str, str | None]]] = {}
    for job, d, status, reason in rows:
        by_job.setdefault(str(job), []).append((d, str(status), reason))
    out: list[dict[str, Any]] = []
    for job, days in by_job.items():
        days.sort(key=lambda x: x[0], reverse=True)
        n = 0
        for _d, st, _r in days:
            if st not in FAIL_STATUSES:
                break
            n += 1
        if n >= min_days:
            out.append(
                {
                    "job": job,
                    "days": n,
                    "since": days[n - 1][0],
                    "last": days[0][0],
                    "reason": str(days[0][2] or "")[:160],
                }
            )
    return sorted(out, key=lambda x: (-x["days"], x["job"]))


_SQL = """
SELECT job_id, day, status, reason FROM (
  SELECT job_id, (started_at AT TIME ZONE 'Asia/Shanghai')::date AS day, status,
         COALESCE(detail->>'soft_fail_reason', detail->>'error') AS reason,
         row_number() OVER (PARTITION BY job_id, (started_at AT TIME ZONE 'Asia/Shanghai')::date
                            ORDER BY started_at DESC) AS rn
  FROM job_run_receipts
  WHERE started_at >= %(since)s AND status <> 'skipped'
) t WHERE rn = 1
"""


def read_streaks(now: datetime, *, min_days: int = STREAK_MIN_DAYS) -> list[dict[str, Any]]:
    """现读回执表 → 连续失败的作业(只读 · 读不成抛给调用方)."""
    from src.db.pool import db_session

    with db_session() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute(_SQL, {"since": now - timedelta(days=LOOKBACK_DAYS)}).fetchall()
    return compute_streaks(
        ((r["job_id"], r["day"], r["status"], r["reason"]) for r in rows), min_days=min_days
    )


def digest_lines(items: list[dict[str, Any]] | None) -> list[str]:
    """18:20 日报一段(纯函数)· None = 没查成."""
    head = "──────────\n【作业连续软失败】"
    if items is None:
        return [head + "⚠️ 本轮没查成(不是 0 个)"]
    if not items:
        return [
            head + f"✅ 没有作业连续 ≥{STREAK_MIN_DAYS} 个跑过的日子失败(回看 {LOOKBACK_DAYS} 天)"
        ]
    out = [
        head + f"🔴 {len(items)} 个作业连续 ≥{STREAK_MIN_DAYS} 个跑过的日子失败"
        "(告警账里是琥珀、升了卡也没人处置 ⇒ 这里标红 · 连红 3 份自动转台账)"
    ]
    for it in items:
        out.append(
            f"　🔴 {it['job']} · 连续 {it['days']} 天(起 {it['since']} · 最近 {it['last']})"
            f" · {it['reason'] or '(无原因字段)'}"
        )
    return out


def render_digest_section(now: datetime) -> tuple[list[str], int | None]:
    """日报段 + 红项数(读不成 ⇒ (没查成一行, None))."""
    try:
        items = read_streaks(now)
    except Exception as e:  # noqa: BLE001 · 读不成不毁日报
        logger.warning(f"job_fail_streak · 回执表读不成 · {type(e).__name__}: {e!s:.120}")
        return digest_lines(None), None
    return digest_lines(items), len(items)


__all__ = [
    "FAIL_STATUSES",
    "LOOKBACK_DAYS",
    "STREAK_MIN_DAYS",
    "compute_streaks",
    "digest_lines",
    "read_streaks",
    "render_digest_section",
]
