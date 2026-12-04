"""主线度收盘行 · 交易日 19:50 夜作业(DEC-342 批 1 · 全盘复盘 12-03 路 A · A1).

守的对象:`market_mainline_degree` 收盘行(`kind='close'`)—— 市场卡第一行「主线度」、20:45 滚动门槛的主线度取样
与第二天竞价拍「昨收」读它。算法住 `src/analytics/mainline_degree.py::build_close`(本文件只挂调度器 ·
`src/analytics` 不在调度器的作业目录里,单放一个文件让依赖审计按这一班自己的读写归属)。
上游:当天最后一个常规拍线表(`line_tick_5min`)· 19:45 `cross_day_readings` 的板块跨日读数当晚行(依赖表登 gap)。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


@scheduled_job(
    trigger="cron",
    operation="mainline_close",  # 字面量:job_registration_drift 静态扫 operation= 字面
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=19,
    minute=50,
)
def job_mainline_close_daily() -> dict[str, Any]:
    """交易日 19:50 · 主线度收盘行(幂等 · 当天收盘行覆盖)."""
    from src.analytics.mainline_degree import job_mainline_close

    try:
        return job_mainline_close()
    except Exception as e:  # noqa: BLE001 · 硬崩转软失败告警,不拖垮调度器
        logger.exception("mainline_close · 19:50 失败")
        return {"status": "error", "error": f"{type(e).__name__}: {str(e)[:180]}"}


__all__ = ["job_mainline_close_daily"]
