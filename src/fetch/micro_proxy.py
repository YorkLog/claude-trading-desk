"""微盘代理集月快照(DEC-171 批1 ④ · design_D §3.1 · 自建可复算 proxy)

⚠️ DEC-171 钦定(2026-08-01)· 中证 2000/万得微盘无稳定免费成分源 → 自建代理:
   每月初快照全市场流通市值最小 400 只(剔 ST / 上市 <60d)· 存 micro_proxy_snapshot ·
   口径自主可复算 · 包内标 proxy(design_D §8-6 推荐自建)。
   消费方:market_fuse 踩踏信号(§3.1 代理集口径)+ chip_persona quant 信号 3 微盘加分。
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/redesign-2026-08/modules/design_D_datalayer.md §3.1

结构:
- 常量层:快照规模 / 新上市剔除窗
- 编排层:ensure_current_month_snapshot()(幂等:本月已有行则跳过 · fuse/首跑共用入口)
  + job 每月 day 1-7 · 20:00(trading_day_only=True 自动跳非交易日 · day 放宽 1-7 防
  1-3 全非交易日 · 「本月不存在才写」保证只落一次)

snapshot_date 语义:daily_basic 最新交易日若在本月 → 用它(=本月首个有数据交易日);
否则(月初数据还停留上月末)用今天占位 · 保证幂等键落在本月。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# 代理集规模(design_D §3.1 钦定:市值最小 400 只)
SNAPSHOT_SIZE = 400
# 新上市剔除窗(自然日)
_NEW_LISTING_DAYS = 60

# 本月是否已有快照(幂等键 = 月)
_MONTH_EXISTS_SQL = """
SELECT 1 FROM micro_proxy_snapshot
WHERE date_trunc('month', snapshot_date) = date_trunc('month', %(today)s::date)
LIMIT 1
"""

# 快照选股:daily_basic 最新交易日行 JOIN stocks · 剔 ST/新上市 · 流通市值升序 400
_PICK_SQL = """
SELECT d.code, d.circ_mv_yi
FROM daily_basic_daily d
JOIN stocks s ON s.code = d.code
WHERE d.trade_date = %(data_date)s
  AND d.circ_mv_yi IS NOT NULL AND d.circ_mv_yi > 0
  AND s.name NOT ILIKE '%%ST%%'
  AND (s.list_date IS NULL OR s.list_date <= %(list_cutoff)s)
ORDER BY d.circ_mv_yi ASC, d.code
LIMIT %(limit)s
"""

_UPSERT_SQL = """
INSERT INTO micro_proxy_snapshot (snapshot_date, code, circ_mv_yi, rank_n)
VALUES (%(snapshot_date)s, %(code)s, %(circ_mv_yi)s, %(rank_n)s)
ON CONFLICT (snapshot_date, code) DO UPDATE SET
    circ_mv_yi = EXCLUDED.circ_mv_yi,
    rank_n = EXCLUDED.rank_n
"""


def ensure_current_month_snapshot(today: date_type | None = None) -> dict[str, Any]:
    """本月快照不存在才写(幂等入口 · market_fuse 依赖方与 job/首跑共用)

    返回:
    - 已有 → {"skipped": True, "month": "YYYY-MM"}
    - 新写 → {"snapshot_date": iso, "rows": n}
    - daily_basic 无数据 → {"error": ...}(registry C7 软失败告警 · 不裸吞)
    """
    t = today or today_cn()
    with db_session() as conn:
        with conn.execute(_MONTH_EXISTS_SQL, {"today": t}) as cur:
            if cur.fetchone() is not None:
                return {"skipped": True, "month": t.strftime("%Y-%m")}
        with conn.execute("SELECT MAX(trade_date) AS md FROM daily_basic_daily") as cur:
            row = cur.fetchone()
        data_date: date_type | None = row["md"] if row else None
        if data_date is None:
            return {"error": "micro_proxy_snapshot: daily_basic_daily 无数据 · 无法建代理集"}
        # snapshot_date:数据日在本月 = 本月首个有数据交易日;否则今天占位(幂等键必落本月)
        snapshot_date = data_date if (data_date.year, data_date.month) == (t.year, t.month) else t
        with conn.execute(
            _PICK_SQL,
            {
                "data_date": data_date,
                "list_cutoff": data_date.fromordinal(data_date.toordinal() - _NEW_LISTING_DAYS),
                "limit": SNAPSHOT_SIZE,
            },
        ) as cur:
            picks = cur.fetchall()
        if not picks:
            return {"error": f"micro_proxy_snapshot: {data_date} daily_basic 行选股 0 只"}
        for rank_n, r in enumerate(picks, start=1):
            conn.execute(
                _UPSERT_SQL,
                {
                    "snapshot_date": snapshot_date,
                    "code": str(r["code"]),
                    "circ_mv_yi": r["circ_mv_yi"],
                    "rank_n": rank_n,
                },
            )
    logger.info(
        f"micro_proxy_snapshot · snapshot_date={snapshot_date} data_date={data_date} "
        f"rows={len(picks)}"
    )
    return {"snapshot_date": snapshot_date.isoformat(), "rows": len(picks)}


@scheduled_job(
    trigger="cron",
    operation="micro_proxy_snapshot",
    trading_day_only=True,
    day="1-7",
    hour=20,
    minute=0,
)
def job_micro_proxy_snapshot() -> dict[str, Any]:
    """每月 1-7 日 20:00 建微盘代理集快照(trading_day_only 自动跳非交易日 ·
    design_D §5 钦定(略)→ day 放宽 1-7 防 1-3 全非交易日 · 月幂等只落一次)"""
    result = ensure_current_month_snapshot(today_cn())
    logger.info(f"micro_proxy_snapshot · {result}")
    return result


__all__ = [
    "SNAPSHOT_SIZE",
    "ensure_current_month_snapshot",
    "job_micro_proxy_snapshot",
]
