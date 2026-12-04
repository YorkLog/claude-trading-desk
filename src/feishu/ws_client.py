"""飞书长连接客户端(A-8.5 阶段 4 · DEC-040 v3 决策 D §4 + 决策 F)

公开 API:
- build_default_handler() → EventDispatcherHandler
  默认事件处理器(注册卡片回调 + 用户消息回调 · 都用 default_*_handler)

- start_in_background(handler=None, ws_card_action_enabled=None) → threading.Thread
  启动 daemon 线程跑 lark.ws.Client.start() · 返回 Thread(daemon=True)
  · ws_enabled=False 时 raise(配置一致性 · feishu.yaml 控制)
  · 默认 handler · 用 build_default_handler()
  · 阻塞主程序 = 不阻塞(daemon 跟主程序退出而退出)

- default_card_handler(event) → P2CardActionTriggerResponse
  接收卡片按钮点击 · 0 AI 处理 · 复杂逻辑回 toast"已收到 · 请去 Project Y" + slash 命令引导
  支持 action 路由:
    · /today      · 今日决策摘要(占位 · 阶段 B-2 Hook 系统接入)
    · /skip       · 跳过当前提醒(占位 · 阶段 B-2 接入)
    · 推迟 1h     · enqueue undelivered_messages 1h 后再推(占位)
    · 已知道       · 标记 acknowledged(占位)

- default_message_handler(event) → None
  接收用户消息 · 简单 slash 命令路由:
    · /today · 同卡片回调
    · /sync · 触发立即同步
    · /help · 回返支持命令列表

- DEC-040 决策 F 守:
  零 AI 调用 · 长连接里只做"读 PG + 渲染回卡 + 引导去 Project" · 不调 Claude

凭感觉区域(2026-04-26 RFC 002 防"凭感觉"):
- start() 是阻塞的 · 内部用 asyncio.get_event_loop() 全局 loop · 跟 APScheduler 是否冲突
  → 用独立 daemon Thread 隔离 · 但 asyncio loop 全局共享可能导致 event loop already running
  → 真测时观察 · 如果有问题 改用 asyncio.run(client._connect()) 自建 loop

- card.action.value 字典结构没明确文档 · 实际飞书卡片 button 元素的 value 字段透传
  → 我们卡片渲染时填什么 · 这里就拿什么(协议自定义)

- 3 秒超时 · 若 default_handler 慢(如 PG 查询慢)会触发飞书重推
  → handler 内部不允许同步阻塞调用 · 只能读 PG 快查 + 简单回 toast
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import lark_oapi as lark
from lark_oapi.api.im.v1 import P2ImMessageReceiveV1
from lark_oapi.event.callback.model.p2_card_action_trigger import (
    CallBackToast,
    P2CardActionTrigger,
    P2CardActionTriggerResponse,
)

from src.core.exceptions import ChinaInvestError
from src.core.logging import get_logger
from src.feishu.client import _resolve_secret, load_feishu_config

logger = get_logger("feishu")


class WSClientError(ChinaInvestError):
    """长连接客户端错误"""


# 卡片 action 名称约定(DEC-040 §4 · cards.py 渲染时用同一字符串)
ACTION_TODAY = "today"
ACTION_SKIP = "skip"
ACTION_DEFER_1H = "defer_1h"
ACTION_ACKNOWLEDGE = "acknowledge"
_KNOWN_ACTIONS: frozenset[str] = frozenset(
    {ACTION_TODAY, ACTION_SKIP, ACTION_DEFER_1H, ACTION_ACKNOWLEDGE}
)


# ====== 默认处理器 ======


def default_card_handler(event: P2CardActionTrigger) -> P2CardActionTriggerResponse:
    """默认卡片按钮回调处理器(DEC-040 决策 F · 0 AI · 仅 toast 引导)

    解析 action.value 中的"name"字段(渲染时填的 action 名称) · 路由到不同 toast
    未知 action · 回通用 toast"已收到 · 请去 Claude Desktop 操作"

    返回 P2CardActionTriggerResponse · 含 toast(必须 3 秒内)
    """
    if event.event is None or event.event.action is None:
        return _toast_response("info", "已收到 · 但未识别 action")

    action_obj = event.event.action
    # action.value 是 dict · 渲染卡片时填的自定义字段
    # 命名约定:value = {"action": "today" / "skip" / "defer_1h" / "acknowledge", "ctx": {...}}
    action_name = ""
    if action_obj.value is not None and isinstance(action_obj.value, dict):
        action_name = str(action_obj.value.get("action") or "")
    if not action_name:
        action_name = action_obj.tag or ""

    operator_open_id = (
        event.event.operator.open_id
        if event.event.operator and event.event.operator.open_id
        else "<unknown>"
    )
    logger.info(
        f"ws_card_action · received action={action_name!r} operator={operator_open_id[:12]}..."
    )

    if action_name == ACTION_TODAY:
        # 占位 · 阶段 B-2 Hook 系统接入"今日决策摘要" zero-AI 拼接
        return _toast_response(
            "success",
            "/today 已收到 · v0.1 待 B-2 接入 · 请去 Claude Desktop `战略观察 host`(DEC-057 中文化)Project",
        )
    if action_name == ACTION_SKIP:
        return _toast_response("success", "已跳过本次提醒 · 决策档案记录'未跟进'")
    if action_name == ACTION_DEFER_1H:
        return _toast_response("success", "已推迟 1 小时 · 1h 后会重发")
    if action_name == ACTION_ACKNOWLEDGE:
        return _toast_response("success", "已知道")

    # 未知 action
    logger.warning(f"ws_card_action · unknown action={action_name!r} · 回通用 toast")
    return _toast_response(
        "info",
        f"已收到({action_name})· 请去 Claude Desktop 对应 Project 处理",
    )


def default_message_handler(event: P2ImMessageReceiveV1) -> None:
    """默认用户消息处理器(DEC-040 决策 F · 0 AI · 简单 slash 命令路由)

    支持命令(text 类型消息):
    - /today · log + 占位(等 B-2)
    - /sync  · 触发 sync.run_once()(若已实装)
    - /help  · log 命令列表

    注:不做回推消息(避免响应循环) · 真要回推用 push_card · 但 v0.1 只 log
    """
    if event.event is None or event.event.message is None:
        return

    msg = event.event.message
    msg_type = msg.message_type or ""
    content = msg.content or ""
    chat_id = msg.chat_id or ""

    if event.event.sender is None or event.event.sender.sender_id is None:
        sender_open_id = "<unknown>"
    else:
        sender_open_id = event.event.sender.sender_id.open_id or "<unknown>"

    logger.info(
        f"ws_message · received msg_type={msg_type} chat_id={chat_id[:12]}... "
        f"sender={sender_open_id[:12]}... content_len={len(content)}"
    )

    if msg_type != "text":
        # 非文本(图片 / 文件 / 卡片回执)v0.1 不处理
        return

    # 解析 text 内容(飞书消息 content 是 JSON 字符串 · 含 text 字段)
    import json as _json

    try:
        body = _json.loads(content)
        text = str(body.get("text") or "").strip()
    except (ValueError, TypeError):
        text = ""

    if text.startswith("/"):
        cmd = text.split()[0].lower()
        logger.info(f"ws_message · slash_command={cmd}")
        # v0.1 简单 log + 占位 · B-2 Hook 系统再接入
    # 普通文字:不再入队(`feishu_long_polling_dispatch` 随 2026-11-16 删 · 它的 `drain_*` 没有调用方 · 台账 #1213)


# ====== 工具 ======


def _toast_response(toast_type: str, content: str) -> P2CardActionTriggerResponse:
    """构造一个简单 toast P2CardActionTriggerResponse · 不更新卡片"""
    response = P2CardActionTriggerResponse({})
    response.toast = CallBackToast({})
    response.toast.type = toast_type
    response.toast.content = content
    response.card = None
    return response


def build_default_handler(
    *,
    card_handler: (Callable[[P2CardActionTrigger], P2CardActionTriggerResponse] | None) = None,
    message_handler: Callable[[P2ImMessageReceiveV1], None] | None = None,
    enable_card_action: bool = True,
    enable_message_receive: bool = True,
) -> Any:  # EventDispatcherHandler 但 lark-oapi 类型导出位置不一致 · 用 Any 兜底
    """构建 EventDispatcherHandler · 默认注册 default_card_handler + default_message_handler

    card_handler          : 自定义卡片回调(签名 P2CardActionTrigger → P2CardActionTriggerResponse)
                            None 用 default_card_handler
    message_handler       : 自定义消息回调(签名 P2ImMessageReceiveV1 → None)
                            None 用 default_message_handler
    enable_card_action    : 是否注册卡片回调(False 不注册)
    enable_message_receive: 是否注册消息回调(False 不注册)
    """
    builder = lark.EventDispatcherHandler.builder("", "")
    if enable_card_action:
        builder = builder.register_p2_card_action_trigger(
            card_handler if card_handler is not None else default_card_handler
        )
    if enable_message_receive:
        builder = builder.register_p2_im_message_receive_v1(
            message_handler if message_handler is not None else default_message_handler
        )
    return builder.build()


def start_in_background(
    *,
    handler: Any | None = None,  # EventDispatcherHandler
    ws_card_action_enabled: bool | None = None,
) -> threading.Thread:
    """启动 daemon 线程跑长连接 · 返回 Thread(daemon=True · 主程序退出跟着退)

    handler: 自定义 EventDispatcherHandler · None 用 build_default_handler()
    ws_card_action_enabled: 强制覆盖 feishu.yaml 配置(测试用)· None 走 yaml

    检查:
    - feishu.yaml ws_enabled=False → raise WSClientError(防误启)
    - 凭据缺(_resolve_secret 抛 FeishuPushFailedError 但被吞 · 这里再 raise)
    """
    config = load_feishu_config()
    if not config.ws_enabled:
        raise WSClientError(
            component="feishu/ws_client",
            operation="start_in_background",
            root_cause=(
                "永久错 · feishu.yaml ws_enabled=false · 不允许启动长连接 · 改 yaml 后重试"
            ),
        )

    enable_card = (
        ws_card_action_enabled
        if ws_card_action_enabled is not None
        else config.ws_card_action_enabled
    )

    app_id = _resolve_secret("feishu_app_id", "企业自建应用 App ID")
    app_secret = _resolve_secret("feishu_app_secret", "企业自建应用 App Secret")

    if handler is None:
        handler = build_default_handler(enable_card_action=enable_card)

    client = lark.ws.Client(
        app_id,
        app_secret,
        event_handler=handler,
        log_level=lark.LogLevel.WARNING,
    )

    def _runner() -> None:
        logger.info("ws_client · 后台线程启动 · 准备建立长连接")
        try:
            client.start()  # 阻塞 · 内部 asyncio loop · 自动重连
        except Exception as e:  # noqa: BLE001
            logger.error(f"ws_client · start() 退出 · err={type(e).__name__}: {e}")

    thread = threading.Thread(target=_runner, name="feishu_ws_client", daemon=True)
    thread.start()
    logger.info(
        f"ws_client · daemon thread started · enable_card={enable_card} thread_name={thread.name}"
    )
    return thread


__all__ = [
    "ACTION_ACKNOWLEDGE",
    "ACTION_DEFER_1H",
    "ACTION_SKIP",
    "ACTION_TODAY",
    "WSClientError",
    "build_default_handler",
    "default_card_handler",
    "default_message_handler",
    "start_in_background",
]
