"""飞书长连接启动 helper(A-8.5 阶段 4 · DEC-040 v3 决策 E)

🪦 2026-11-16:`feishu_sync_inbound`(多维表 → PG 每 60 秒同步 · 三张 bitable app_token 全 null 从没写进过一行 · 2026-10-13 停用 ·
停用满回滚期)整个 job 已删(台账 #1212);它调的 `src/feishu/sync.py`(`run_sync_once` 与只给它用的入站同步函数)没有别的调用方,
2026-11-16 用户确认后连同单测一并删除(DEC-337)。

helper:
- start_ws_if_enabled() · scheduler.start() 后调一次 · 若 feishu.yaml ws_enabled=True 启动长连接
  · 不写成 @scheduled_job(因为 ws_client.start() 阻塞 · 且只跑一次不重复)
  · 调用 src.feishu.ws_client.start_in_background() 返回 daemon Thread
"""

from __future__ import annotations

import threading

from src.core.logging import get_logger
from src.feishu.client import load_feishu_config

logger = get_logger("feishu")


_WS_THREAD: threading.Thread | None = None


def start_ws_if_enabled() -> threading.Thread | None:
    """若 feishu.yaml ws_enabled=True · 启动 ws_client daemon thread

    返回:Thread(已启动) · 或 None(ws_enabled=False · 跳过)
    幂等:已启动则不重复启动(检查全局 _WS_THREAD)
    """
    global _WS_THREAD
    config = load_feishu_config()
    if not config.ws_enabled:
        logger.info("feishu_collab_jobs · ws_enabled=False · 跳过长连接启动")
        return None
    if _WS_THREAD is not None and _WS_THREAD.is_alive():
        logger.info("feishu_collab_jobs · ws_client 已运行 · 跳过重复启动")
        return _WS_THREAD

    from src.feishu.ws_client import start_in_background

    _WS_THREAD = start_in_background()
    logger.info(f"feishu_collab_jobs · ws_client started thread={_WS_THREAD.name}")
    return _WS_THREAD


__all__ = ["start_ws_if_enabled"]
