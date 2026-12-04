"""t1 快道作业层(DEC-199 · PLAN-2026-08-20 §4.2 · 2026-08-21 晚 3)

两个 0-LLM 纯事实 job(红线 8 合规 · 与既有机械 job 同类):
1. `t1_gene_daily_job` 每交易日 **19:50** 全市场基因表。秒级单条 SQL,~5500 码。

   🔴 **19:50 这个时刻是数据依赖定的,别随手往前挪**(`pending_work #484` · 2026-09-08):
   * `stocks.name` 的 ST 戴帽/摘帽要等 **17:30** `refresh_stock_names`(否则拿昨日名字判
     `is_st`,漏当日戴帽票 · DEC-199 原始理由,仍然成立);
   * 🔴 **筹码 `chip_cost_tushare_daily`(2026-11-06 换源后的唯一筹码表)真实落库是 19:40~19:43**
     (2026-10-08 ~ 11-06 现查 `created_at`;写方 `tushare_supplement_evening` **19:40**;10-28 源端晚到 21:40、
     11-04 19:40 只到 1,943 / 5,572 行 21:40 补齐班才齐 —— 这两种日子本 job 读到的是 T−1,`chip_as_of` 照实记)。
     2026-09-08 立排班时的写方也是 tushare 19:40;09-17 ~ 11-06 中间那段是 iFinD 问财 18:40(已停)。
   ⇒ 原来排 **17:40 的 job 比它自己的输入早两个小时**,于是行戳着 D、
   `winner_rate`/`chip_range_pct` 却是 T−1(10 天回看窗静默回退)。
   真核 002916 @09-07:榜上获利 14%(= chip 09-04 的值),当日真值 **50.94**(差 36.7pp),
   当晚研判场据此写下「极致惜售无派发形状」—— **读数方向相反**。
   ⇒ 后移到 19:50:在 `tushare_supplement_evening`(19:40)之后,
   在 `redflag_daily`(20:05)/ `ignition_cluster_leads`(20:12)/ `evidence_pack_render_late`
   (20:15)之前。
   ⚠️ **排班顺序只是约定不是判据** —— chip 哪天晚到几分钟,回看窗会**静默**回退到 T−1、
   形态一模一样且不报错。所以同批加了 `t1_gene_daily.chip_as_of`(0231)把「这一行的筹码
   取自哪一天」变成一句 SQL 就能核的事实。
2. `t1_qualifier_final` 每交易日 **15:35** 资格单终版(15:15 收盘槽已写、15:12 五相
   intraday 已出)。⚠️ 这是**补版不是首版**(PLAN 失败模式 #7):盘中首版由事件哨兵
   每 5min 增量物化(src/fetch/event_sentinel.py 钩子),盘中作战台两场(上午场 / 下午场)读得到(执行官盘中买入时点火读数的查口 · DEC-338)。

判断零参与:两 job 只合成客观事实(基因/点火/资格),永不产生判断、永不下单。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.db.t1_fast_lane import materialize_t1_qualifier, upsert_t1_gene_for_date
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


def run_t1_gene_daily() -> dict[str, Any]:
    """全市场基因表当日灌(幂等 UPSERT)· 当日 daily_basic 未灌 ⇒ 0 行 + 软失败可见"""
    today = today_cn()
    try:
        with db_session() as conn:
            n = upsert_t1_gene_for_date(conn, today)
    except Exception as e:  # noqa: BLE001
        logger.error(f"t1_gene_daily · 灌库失败 · {type(e).__name__}: {e!s:.200}")
        return {"status": "error", "error": f"gene upsert failed: {e!s:.150}"}
    if n == 0:
        # daily_basic_daily 当日行还没灌(17:00 轮失败/延迟)⇒ 软失败告警链可见,不静默
        logger.error(f"t1_gene_daily · 当日 0 行(daily_basic_daily {today} 无数据?)")
        return {"status": "error", "error": f"gene rows=0 for {today}(上游 daily_basic 未灌?)"}
    logger.info(f"t1_gene_daily · {today} 灌 {n} 行")
    return {"status": "success", "rows": n, "trade_date": today.isoformat()}


def run_t1_qualifier_final() -> dict[str, Any]:
    """资格单 15:35 终版(全量重合成幂等 UPSERT · 收盘槽/五相已定型)· 双源当日零点火=空单如实"""
    today = today_cn()
    try:
        with db_session() as conn:
            stats = materialize_t1_qualifier(conn, today)
    except Exception as e:  # noqa: BLE001
        logger.error(f"t1_qualifier_final · 合成失败 · {type(e).__name__}: {e!s:.200}")
        return {"status": "error", "error": f"qualifier materialize failed: {e!s:.150}"}
    logger.info(
        f"t1_qualifier_final · {today} 候选 {stats['candidates']} · "
        f"写 {stats['written']} · qualified {stats['qualified']}"
    )
    return {"status": "success", "trade_date": today.isoformat(), **stats}


@scheduled_job(
    trigger="cron",
    operation="t1_gene_daily",
    trading_day_only=True,
    hour=19,
    minute=50,
    day_of_week="mon-fri",
)
def job_t1_gene_daily() -> dict[str, Any]:
    """每交易日 19:50 · t1 全市场基因表(0-LLM 秒级 SQL · DEC-199 · `#484` 后移)

    ⚠️ **19:50 不是随手定的**:要在 `refresh_stock_names`(17:30 · is_st)**与**
    `tushare_supplement_evening`(19:40 · 写 chip/limit,实测 19:41~19:44 落库)**之后**,
    在 `redflag_daily`(20:05)与 `evidence_pack_render_late`(20:15)之前。
    原 17:40 比自己的输入早两小时 ⇒ 筹码两列恒 T−1(模块 docstring 有实证)。
    """
    return run_t1_gene_daily()


@scheduled_job(
    trigger="cron",
    operation="t1_qualifier_final",
    trading_day_only=True,
    hour=15,
    minute=35,
    day_of_week="mon-fri",
)
def job_t1_qualifier_final() -> dict[str, Any]:
    """每交易日 15:35 · t1 资格单终版(补版 · 盘中首版由事件哨兵物化 · DEC-199)"""
    return run_t1_qualifier_final()


__all__ = [
    "job_t1_gene_daily",
    "job_t1_qualifier_final",
    "run_t1_gene_daily",
    "run_t1_qualifier_final",
]
