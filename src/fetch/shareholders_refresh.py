"""DEC-109 Phase 6 · 股东户数(命门②)增量保鲜 job(F-04 治本)

北极星支撑:户数下降 = 主力悄悄吸筹 = 最纯净左侧吸筹脚印(命门②)· early_footprint ② 已消费。
F-04 现状(二次验证 2026-06-02):shareholders_history MAX snapshot_date=2026-05-15(主体 Q1 04-30 季报)·
无增量 cron → 数据冻结。

## 先真测 gate 结论(用户钦定"先真测有新数据就保鲜")
- akshare `stock_zh_a_gdhs(symbol=季度末日 YYYYMMDD)` = 一次拉全 A(快 · 非按股代码慢路径)。
- 户数本质**季度披露**(Q1 数据 04-28~30 trickle · 下次 Q2 ~7 月)→ 7 月前无更新的全市场新数据。
- 故本 job = **轻量周度保鲜**:动态算"最近已结束季度末 + 上一季末"刷新 → 7 月 Q2 一披露自动入库
  (近期多为 no-op upsert · 季报窗口期 + 晚披露/更正时真更新 · 命门②不冻结)。

## 设计
- `_recent_quarter_ends(today)` 动态算季末(today=06-02→[Q1,Q4];过 06-30→自动[Q2,Q1])· 不 hardcode。
- upsert 镜像 `scripts/backfill_shareholders.py:backfill_one_period`(savepoint 逐行隔离 · 幂等
  ON CONFLICT(code,snapshot_date))· top10/institution 留 NULL(stock_zh_a_gdhs 不提供 · F-05)。
- L6:单期 akshare 失败 log warning + 继续(不裸吞成功假象)· 全失败 job result 反映 0。
- 红线 7:0 LLM 纯 fetch + SQL。

详见 docs/decisions/DEC-109-v9-comprehensive-upgrade-blueprint-2026-06-02.md
"""

from __future__ import annotations

import contextlib
import math
from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger
from src.core.reading_calibers import (  # noqa: F401 · 户数可信下限与守卫 2026-10-31 起住 core · 此处照旧再导出同名(既有 import 不动)
    MIN_PLAUSIBLE_HOLDERS,
    plausible_holder_count,
)
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.mcp_servers._helpers import ak_call, df_to_records
from src.scheduler.registry import scheduled_job


logger = get_logger("fetch")


def _recent_quarter_ends(today: date_type) -> list[str]:
    """最近已结束季度末 + 上一季末(YYYYMMDD)· 户数季度披露 · 刷新这两期防冻结。

    today=2026-06-02 → ['20260331', '20251231'](Q2 0630 未结束无数据)
    today=2026-07-15 → ['20260630', '20260331'](Q2 已结束 · 自动开始刷)
    """
    m = today.month
    q_start_month = ((m - 1) // 3) * 3 + 1  # 本季度起始月 1/4/7/10
    ends: list[str] = []
    cur_y, cur_q_start = today.year, q_start_month
    for _ in range(2):
        # 上一个季度末 = cur_q_start 月之前那个季末
        if cur_q_start == 1:
            qe_y, qe_m = cur_y - 1, 12
        else:
            qe_y, qe_m = cur_y, cur_q_start - 1  # 3/6/9
        qe_day = 31 if qe_m in (3, 12) else 30  # 季末日 3→31 6→30 9→30 12→31
        ends.append(f"{qe_y}{qe_m:02d}{qe_day:02d}")
        cur_q_start = qe_m - 2  # 下一个季度起始月 3→1 6→4 9→7 12→10
        cur_y = qe_y
    return ends


def _safe(rec: dict[str, Any], key: str) -> float | None:
    v = rec.get(key)
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def upsert_gdhs_period(ak_date: str) -> tuple[int, int]:
    """拉 stock_zh_a_gdhs(symbol=ak_date) 全 A → upsert shareholders_history · 返 (fetched, inserted)。

    镜像 backfill_shareholders.backfill_one_period 的 upsert(savepoint 逐行隔离 · 幂等)。
    L6:akshare 失败 log warning + 返 (0,0)(scheduler 记 job result · 不伪造成功)。
    """
    try:
        df = ak_call("stock_zh_a_gdhs", symbol=ak_date)
    except Exception as e:  # noqa: BLE001 · L6 单期失败不阻塞其它期 · 诚实 log
        logger.warning(f"stock_zh_a_gdhs({ak_date}) failed: {type(e).__name__}: {e!s:.150}")
        return 0, 0

    records = df_to_records(df)
    if not records:
        return 0, 0

    inserted = 0
    skipped_no_date = 0
    skipped_implausible = 0
    with db_session() as conn, conn.cursor() as cur:
        for r in records:
            code = str(r.get("代码") or "").strip()
            if not code:
                continue
            ann_date = r.get("公告日期")
            # code-review HIGH 治本(DEC-109 Phase 6):snapshot_date 是 PK 一部分(NOT NULL)·
            # 公告日缺失/NaT → 显式跳过 + 计数(区分"无日期"vs"真失败")· 不靠 PK 违反 savepoint 兜底
            if not isinstance(ann_date, date_type):
                skipped_no_date += 1
                continue
            shareholders_count_raw = _safe(r, "股东户数-本次")
            if not plausible_holder_count(shareholders_count_raw):
                skipped_implausible += 1
                continue
            try:
                cur.execute("SAVEPOINT sp_row")
                cur.execute(
                    """
                    INSERT INTO shareholders_history
                    (code, snapshot_date, shareholders_count, avg_holdings, avg_holdings_value)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (code, snapshot_date) DO UPDATE SET
                        shareholders_count = EXCLUDED.shareholders_count,
                        avg_holdings = EXCLUDED.avg_holdings,
                        avg_holdings_value = EXCLUDED.avg_holdings_value
                    """,
                    (
                        code,
                        ann_date,
                        int(shareholders_count_raw) if shareholders_count_raw is not None else None,
                        _safe(r, "户均持股数量"),
                        _safe(r, "户均持股市值"),
                    ),
                )
                cur.execute("RELEASE SAVEPOINT sp_row")
                inserted += 1
            except Exception as e:  # noqa: BLE001 · 单行坏不 nuke 整批
                with contextlib.suppress(Exception):
                    cur.execute("ROLLBACK TO SAVEPOINT sp_row")
                logger.warning(f"upsert({code},{ak_date}) failed: {type(e).__name__}: {e!s:.150}")

    if skipped_no_date or skipped_implausible:
        logger.info(
            f"shareholders_refresh({ak_date}) · {skipped_no_date} 行无公告日跳过(非失败)"
            f" · 名册口径跳过 {skipped_implausible}(`#710` ⑤)"
        )
    return len(records), inserted


def refresh_shareholders(today: date_type | None = None) -> dict[str, Any]:
    """刷新最近 2 个季末户数 · 返统计(命门②保鲜 · 7 月 Q2 自动入库)。"""
    d = today or today_cn()
    periods = _recent_quarter_ends(d)
    total_fetched = 0
    total_inserted = 0
    per_period: list[dict[str, Any]] = []
    for ak_date in periods:
        fetched, inserted = upsert_gdhs_period(ak_date)
        per_period.append({"period": ak_date, "fetched": fetched, "inserted": inserted})
        total_fetched += fetched
        total_inserted += inserted
    return {
        "periods": periods,
        "fetched": total_fetched,
        "inserted": total_inserted,
        "per_period": per_period,
    }


@scheduled_job(
    trigger="cron",
    operation="shareholders_refresh_weekly",
    trading_day_only=False,  # 周六跑 · 户数季频 · 周度快照足够(命门②保鲜)
    minute="0",
    hour="21",  # 周六 21:00(share_pledge 20:00 之后 · 错峰)
    day_of_week="sat",
)
def job_shareholders_refresh_weekly() -> dict[str, object]:
    """每周六 21:00 · 股东户数(命门②)增量保鲜(F-04 治本 · DEC-109 Phase 6)

    动态刷最近 2 季末 · 7 月 Q2 一披露自动入库 · 命门②吸筹脚印不冻结。
    近期多 no-op upsert(Q1/Q4 已在库 · 数据未变)· 季报窗口期 + 晚披露真更新。
    """
    result = refresh_shareholders(today_cn())
    logger.info(
        f"shareholders_refresh_weekly · periods={result['periods']} "
        f"fetched={result['fetched']} inserted={result['inserted']}"
    )
    return result


__all__ = [
    "_recent_quarter_ends",
    "job_shareholders_refresh_weekly",
    "refresh_shareholders",
    "upsert_gdhs_period",
]
