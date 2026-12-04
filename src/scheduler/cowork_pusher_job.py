"""Cowork outputs pusher PM2 cron job(BUG 13 v4 真最优)

每 60 秒扫 var/cowork_outputs/*.md · 推飞书 · 移 archived/ 或 failed/。
对齐 src/scheduler/feishu_retry.py @scheduled_job 范式。

由 src/scheduler/main.py 通过 register_all 自动注册到 BackgroundScheduler。
"""

from __future__ import annotations

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("feishu")


@scheduled_job(
    trigger="interval",
    operation="cowork_outputs_pusher",
    seconds=60,
    trading_day_only=False,  # 24/7 跑(周末 task 也要推飞书)
)
def job_cowork_pusher() -> None:
    """每 60 秒扫 var/cowork_outputs/ · 推飞书

    跟 v4 53 task 配套:Cowork task 写 .md 文件 · 本 job 推 + archive。
    详见 docs/archive/v4_53_tasks_spec.md 全局规则 6(2026-05-06 已归档 · 当前真生效是 18_TASK_PROMPTS_v3.0)
    """
    # lazy import 防 server 启动时 import 错触发 scheduler 整体挂
    from scripts.cowork_outputs_pusher import run_pusher

    # 🔴 2026-08-15 · 误投产物巡检**必须在 run_pusher 之前**:归位与推送同一轮完成,
    # 否则归位的产物要等下一个 60s 才推(卡一在竞价窗前每一分钟都算数)。
    # 治 ISSUE-0814A/0815AB2:产物写进 outputs/ ⇒ 内容正确但零人可见(两周内复发两次)。
    # 独立 try:巡检自己挂掉不得连累推送本体(观测层不能成为新故障源)。
    try:
        from src.scheduler.orphan_output_patrol import run_orphan_patrol

        run_orphan_patrol()
    except Exception as e:  # noqa: BLE001 · scheduler job 不能抛
        logger.warning(f"job_cowork_pusher · 误投巡检异常 {type(e).__name__}: {str(e)[:200]}")

    try:
        stats = run_pusher()
        if stats["scanned"] > 0:
            logger.info(
                f"job_cowork_pusher · 扫到 {stats['scanned']} 文件 · "
                f"推 {stats['pushed']} · 失败 {stats['failed']}"
            )
    except Exception as e:  # noqa: BLE001 · scheduler job 不能抛
        logger.warning(f"job_cowork_pusher · 异常 {type(e).__name__}: {str(e)[:200]}")
