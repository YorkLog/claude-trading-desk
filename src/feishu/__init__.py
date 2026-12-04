"""飞书推送 + 协同模块(A-8.5 阶段 4 · DEC-040 v3 + RFC 002 · lark-oapi)

公开 API · 阶段 3 v3 已就位:
- CardPayload / CardTemplate / CardUrgency · 卡片 pydantic 模型
- compute_idempotency_key · 60s 窗口去重 key
- render_card / render_card_content · 渲染 interactive 卡片 dict / JSON 字符串
- push_card · 直接推送(失败抛 FeishuPushFailedError · 不入队)
- send_card · dispatch 包装(永久错抛 · 瞬时错入队 + 静默 return)
- UndeliveredQueue / UndeliveredRecord / UndeliveredStatus · 重试队列

阶段 4 档 2 协同新增:
- bitable.* · 多维表格 OpenAPI 包装(create_app + create_field + create_record + list_records + ...)
- docs.* · 飞书文档 OpenAPI 包装(create_document + write_outline + read_outline)
- ws_client.* · 长连接 + 卡片回调 + 用户消息路由
"""

from __future__ import annotations

from src.feishu.cards import (
    CardPayload,
    CardTemplate,
    CardUrgency,
    compute_idempotency_key,
    render_card,
    render_card_content,
)
from src.feishu.client import push_card
from src.feishu.dispatch import send_card
from src.feishu.queue import UndeliveredQueue, UndeliveredRecord, UndeliveredStatus

__all__ = [
    "CardPayload",
    "CardTemplate",
    "CardUrgency",
    "UndeliveredQueue",
    "UndeliveredRecord",
    "UndeliveredStatus",
    "compute_idempotency_key",
    "push_card",
    "render_card",
    "render_card_content",
    "send_card",
]
