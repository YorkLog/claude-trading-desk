"""运维 job 定义(A-5 · 清 L-A3-04 + L-A4-04)

2 个运维 job(⚠️ DuckDB 镜像整链已退役 · 审计 I 组 2026-06-17 · 0 OLAP reader · DEC-011 边界登记退役):
- weekly_pg_dump · 每周日 06:30 · 调 scripts/backup/weekly_pg_dump.py 主函数(2026-10-16 起落 NAS)
- health_check   · 每 5 分钟 · check_pg · 结果写 db logger(原 check_duckdb 已随镜像退役删)

触发参数对齐 DEC-022 任务清单。所有 job 均 trading_day_only=False(运维 job
周末也跑 · 与盘中抓取 job 区分 · 后者将在 A-6 注册)。

job_id 即 operation · 审计需要业务标识 · 反偷懒强约束。
"""

from __future__ import annotations

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("db")


@scheduled_job(
    trigger="cron",
    operation="weekly_pg_dump",
    trading_day_only=False,
    day_of_week="sun",
    # ⚠️ DEC-180 钦定(2026-08-12)· 周日 02:00 → 06:30:dossier_pipeline 已移到每日 00:30
    # (盒 02:45 · 含周末),周日 02:00 会落在它的写入窗内。06:30 在其后且周日上午无任务。
    # 重大变更需用户当场拍板。
    hour=6,
    minute=30,
    misfire_grace_time=21600,
)
def job_weekly_pg_dump() -> dict[str, object]:
    """每周日 06:30 · PG 全量 dump + gzip + sha256 → NAS(2026-10-16 起 · 清 L-A3-04)· misfire 容忍 6h(DEC-122)

    非零 ⇒ 返错误键(registry 软失败卡)—— 原先只打一行 warning,NAS 不通 / dump 失败一周都没人知道。
    """
    from scripts.backup.weekly_pg_dump import EXIT_NAS_UNREACHABLE, NAS_DIR, STAGE_DIR
    from scripts.backup.weekly_pg_dump import main as dump_main

    exit_code = dump_main()
    if exit_code == 0:
        return {"exit": 0, "nas_dir": str(NAS_DIR)}
    why = (
        f"NAS 不通 · 本周备份暂存本机 {STAGE_DIR} · 下次先补传"
        if exit_code == EXIT_NAS_UNREACHABLE
        else f"pg_dump / 压缩失败 exit={exit_code}"
    )
    logger.warning(f"weekly_pg_dump · {why}")
    return {"exit": exit_code, "error": f"周备份未落 NAS · {why}"}


@scheduled_job(
    trigger="interval",
    operation="health_check",
    trading_day_only=False,
    minutes=5,
)
def job_health_check() -> dict[str, object]:
    """每 5 分钟 · PG 健康 ping · 失败只记 log

    注:不外抛 · scheduler 不因健康检查失败中止其他 job(A-8 接飞书告警)
    ⚠️ DuckDB 健康检查已随镜像退役删(审计 I 组 2026-06-17 · 0 OLAP reader)
    """
    from src.db.health import check_pg

    pg = check_pg()
    if not pg["ok"]:
        logger.error(f"health_check PG FAIL · {pg['error']}")
    else:
        logger.info(f"health_check OK · pg_took={pg['took_ms']}ms")
    return {"pg": pg}


__all__ = [
    "job_health_check",
    "job_weekly_pg_dump",
    # DEC-058 商品期货扩展 routine wrapper 仅剩日 K EOD 增量(2026-06-11)· 其余四个存档包装 2026-11-16 删(停用满回滚期 · 台账 #1205 ~ #1208)
    "wrapper_futures_daily_archive",
]


# ============= DEC-058 商品期货扩展 · routine wrapper(2026-05-07 · 四个存档包装 2026-11-16 删 · 仅剩日 K EOD) =============
#
# ⚠️ DEC-058 钦定(2026-05-07)· 商品期货扩展 · 重大变更需用户当场拍板
#
# routine = scheduler 直调 ak 写 PG 表 · 不通过 LLM · 不打扰用户
# Hook_206 用扫库 · 命中关键词才推送(详见 Phase 4)


@scheduled_job(
    trigger="cron",
    operation="futures_daily_archive_eod",
    trading_day_only=True,
    hour=17,
    minute=10,
    day_of_week="mon-fri",
)
def wrapper_futures_daily_archive() -> None:
    """期货主力连续日 K EOD 增量(2026-06-11 新建 · 治 DEC-069 设计缺口)

    根因:futures_daily_archive 表自 DEC-069(2026-05-17)起只有一次性 backfill 脚本 ·
    无增量 job(设计缺口非回归)· 表冻结 2026-05-15 而 query_futures_daily MCP 仍以
    "期货主力日 K"语义服务。本 job 复用 scripts/backfill_futures_daily.backfill_one_symbol
    (单一真相 · 同 job_mirror_pg_to_duckdb 复用 scripts 范式)· start=近 10 自然日 ·
    ON CONFLICT DO UPDATE 幂等 · 37 品种 × ~1.5s ≈ 1 分钟。
    """
    import datetime as _dt

    try:
        from scripts.backfill_futures_daily import SYMBOL_EXCHANGE, backfill_one_symbol

        start = _dt.date.today() - _dt.timedelta(days=10)
        total_fetched = 0
        total_inserted = 0
        failed: list[str] = []
        for sym in SYMBOL_EXCHANGE:
            try:
                fetched, inserted = backfill_one_symbol(sym, start, dry_run=False)
                total_fetched += fetched
                total_inserted += inserted
            except Exception as e:  # noqa: BLE001 · 单品种失败隔离 · 不破坏整批
                failed.append(sym)
                logger.warning(
                    f"futures_daily_archive · {sym} fail · {type(e).__name__}: {e!s:.100}"
                )
        logger.info(
            f"futures_daily_archive · fetched={total_fetched} upserted={total_inserted} "
            f"fail={len(failed)}{' ' + ','.join(failed) if failed else ''}"
        )
    except Exception as e:
        logger.warning(f"wrapper_futures_daily_archive · {type(e).__name__}: {str(e)[:120]}")
