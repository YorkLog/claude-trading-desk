"""飞书企业自建应用 client(A-8.5 阶段 3 v2 · DEC-040 + DEC-021 v2 + RFC 002)

替代 v1 凭感觉错(L-A8-99):用群自定义机器人 webhook + requests POST 整体替换为
lark-oapi 1.5.5 + 企业自建应用 + im_v1 message create + open_id 单聊。

push_card 三种结果:
- 成功 → return None · errors.db 无 ERROR
- 瞬时错(网络错 / 飞书 5xx / 飞书 code 在 _RETRYABLE_FEISHU_CODES / unknown code 默认瞬时)
  → 本端 retry client_retry_n 次指数退避(0/1/3 秒) · 仍失败抛 FeishuPushFailedError
  → 调用方(dispatch 层)负责入队
- 永久错(凭据未配 / 凭据占位 / 飞书 code 在 _PERMANENT_FEISHU_CODES / 卡片超 30KB / HTTP 4xx)
  → 立即抛 FeishuPushFailedError(root_cause 含"永久错"关键字 · dispatch 直接 raise)

群镜像双发(2026-07-28 用户拍板"全部卡都发"):config.group_chat_ids 非空时 ·
主发单聊成功后逐群镜像(chat_id + 独立 uuid 后缀)· 群失败 logger.error 不抛(best-effort)·
三态契约只由单聊主发决定 · 详 push_card 第 6 步注释。

凭据(三独立 keyring · DEC-006 + DEC-021 v2):
- feishu_app_id      · cli_xxx 企业自建应用 ID(开发者后台凭据基础信息)
- feishu_app_secret  · 32 位 Secret(同上)
- feishu_receive_id  · ou_xxx 用户默认 open_id(单聊接收人)

频控(RateLimiter · 来源 https://open.feishu.cn/document/server-docs/api-call-guide/frequency-control):
- 飞书硬上限:同用户 5 QPS · 同群 5 QPS · 接口 1000/min · 50/s
- 我们默认 rate_limit_qps=0.2(200ms 间隔 · 留 buffer)
- 触发限频返回 99991400 + HTTP 429 · 当瞬时错走 retry

飞书 code 表(2026-04-25 WebSearch + WebFetch 官方 im_v1 message create + 通用错码):
来源 https://open.feishu.cn/document/server-docs/im-v1/message/create?lang=zh-CN
来源 https://open.feishu.cn/document/server-docs/api-call-guide/generic-error-code
- 0 成功
- 永久错(_PERMANENT_FEISHU_CODES):
  · 230001  请求参数无效
  · 230002  机器人不在群组中
  · 230006  应用未启用机器人能力
  · 230013  目标用户不在机器人可用范围内
  · 230027  缺少必要权限
  · 230035  无发送消息权限
  · 232009  群已被解散
  · 230099  卡片内容创建失败(JSON 格式错)
  · 9499    bad request / invalid param(通用)
  · 4000    参数格式错误
  · 11205   应用无机器人能力
- 瞬时错(_RETRYABLE_FEISHU_CODES):
  · 230020   im_v1 频率限制
  · 99991400 通用频率限制
  · 99991663 tenant token 过期(SDK 自动刷新 · 偶有漏网)
  · 1500/1668/2200/5000 内部错
- 未知 code:默认瞬时错 retry(保守防漏发) + logger.warning 提醒人工核对

凭感觉区域(2026-04-25 RFC 002 防"凭感觉" 5 步验证 · 诚实标记):
- v1 硬编码的 19021/19024 已确认 **不在 im_v1 message create 错误码表** · 已删除
- lark-oapi 内部异常类型(LarkException 子类)文档不全 · 用通用 Exception 兜底走瞬时
- header.template 颜色具体可选值 · cardkit 文档没列完整 · 需 smoke test 视觉对照
"""

from __future__ import annotations

import time
from pathlib import Path
from threading import Lock

import lark_oapi as lark
import yaml
from lark_oapi.api.im.v1 import (
    CreateMessageRequest,
    CreateMessageRequestBody,
    CreateMessageResponse,
)
from pydantic import ValidationError

from config.schemas.feishu_schema import FeishuConfigSchema
from src.core.exceptions import (
    ConfigSchemaError,
    FeishuPushFailedError,
    SecretMissingError,
)
from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.feishu.cards import CardPayload, render_card_content

logger = get_logger("feishu")

DEFAULT_CONFIG_PATH = "config/feishu.yaml"

# 凭据占位字符串(setup_secrets 时输入这种 = 永久错)
_PLACEHOLDER_PREFIXES = ("PLACEHOLDER", "TODO", "<", "未配置", "placeholder")

# 飞书 im_v1 message create 永久错码 · 立即抛 · 不本端 retry · 调用方也不重试
# 来源 https://open.feishu.cn/document/server-docs/im-v1/message/create?lang=zh-CN
_PERMANENT_FEISHU_CODES: frozenset[int] = frozenset(
    {
        230001,  # 请求参数无效
        230002,  # 机器人不在群组中
        230006,  # 应用未启用机器人能力
        230013,  # 目标用户不在机器人可用范围内
        230027,  # 缺少必要权限
        230035,  # 无发送消息权限
        232009,  # 群已被解散
        230099,  # 卡片内容创建失败(JSON 格式错)
        9499,  # bad request / invalid param(通用)
        4000,  # 参数格式错误
        11205,  # 应用无机器人能力
    }
)

# 飞书已知瞬时错码 · 走 retry(其他未知 code 默认瞬时 · 保守防漏发)
# 来源 https://open.feishu.cn/document/server-docs/api-call-guide/generic-error-code
_RETRYABLE_FEISHU_CODES: frozenset[int] = frozenset(
    {
        230020,  # im_v1 频率限制
        99991400,  # 通用频率限制
        99991663,  # tenant token 过期(SDK 自动刷新 · 偶有漏网)
        1500,  # 内部错
        1668,  # 内部错
        2200,  # 频繁调用
        5000,  # 内部错
    }
)


class _ClientCache:
    """thread-safe singleton lark.Client + RateLimiter

    SDK 内部 token 缓存依赖单例 · 避免每次 build 浪费鉴权请求。
    凭据轮换时调 clear_for_test() 强制刷新(仅测试用)。
    """

    _instance: lark.Client | None = None
    _signature: tuple[str, str] | None = None  # (app_id, secret_hash)
    _lock = Lock()
    _last_send_at: float = 0.0
    _rl_lock = Lock()

    @classmethod
    def get(cls, app_id: str, app_secret: str) -> lark.Client:
        """单例 lark.Client · 凭据变化(测试场景)自动重建"""
        sig = (app_id, app_secret[:8] + str(len(app_secret)))  # 不存全量 secret
        with cls._lock:
            if cls._instance is None or cls._signature != sig:
                cls._instance = (
                    lark.Client.builder()
                    .app_id(app_id)
                    .app_secret(app_secret)
                    .log_level(lark.LogLevel.WARNING)  # 默认 WARNING · 减少 SDK 日志噪音
                    .build()
                )
                cls._signature = sig
            return cls._instance

    @classmethod
    def acquire_rate_token(cls, qps: float) -> None:
        """阻塞到下一个允许发送时刻 · 防 99991400 / 230020 频控

        qps=0.2 → interval=5.0s
        qps=5.0 → interval=0.2s(飞书硬上限)
        """
        if qps <= 0:
            raise ValueError(f"rate_limit_qps 必须 >0 · 当前 {qps}")
        interval = 1.0 / qps
        with cls._rl_lock:
            now = time.monotonic()
            wait = cls._last_send_at + interval - now
            if wait > 0:
                time.sleep(wait)
                cls._last_send_at = cls._last_send_at + interval
            else:
                cls._last_send_at = now

    @classmethod
    def clear_for_test(cls) -> None:
        """测试 teardown · 重置单例(生产禁调)"""
        with cls._lock:
            cls._instance = None
            cls._signature = None
        with cls._rl_lock:
            cls._last_send_at = 0.0


def load_feishu_config(path: str | Path = DEFAULT_CONFIG_PATH) -> FeishuConfigSchema:
    """读取 + pydantic 校验 feishu.yaml"""
    p = Path(path)
    if not p.exists():
        raise ConfigSchemaError(
            component="feishu",
            operation=f"load_config({p})",
            root_cause=f"{p} 不存在",
        )
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        return FeishuConfigSchema(**(data or {}))
    except (yaml.YAMLError, ValidationError) as e:
        raise ConfigSchemaError(
            component="feishu",
            operation=f"load_config({p})",
            root_cause=str(e),
        ) from e


def _resolve_secret(key: str, friendly: str) -> str:
    """从 keyring 读 secret · 占位字符串 / 未配置当永久错

    凭据三件套对齐 setup_secrets.py DEFAULT_ENTRIES:
    - feishu_app_id      · 必填
    - feishu_app_secret  · 必填
    - feishu_receive_id  · 必填
    """
    try:
        val = get_secret(key)
    except SecretMissingError as e:
        raise FeishuPushFailedError(
            component="feishu",
            operation=f"resolve_secret({key})",
            root_cause=(
                f"永久错 · 凭据未配置 · keyring entry {key!r}({friendly}) 不存在 · "
                f"跑 'uv run python scripts/setup_secrets.py --key {key}' 配置"
            ),
        ) from e
    if not val or not val.strip():
        raise FeishuPushFailedError(
            component="feishu",
            operation=f"resolve_secret({key})",
            root_cause=f"永久错 · 凭据为空 · keyring entry {key!r}({friendly}) 值是空字符串",
        )
    if any(val.startswith(p) for p in _PLACEHOLDER_PREFIXES):
        raise FeishuPushFailedError(
            component="feishu",
            operation=f"resolve_secret({key})",
            root_cause=(
                f"永久错 · 凭据是占位字符串 {val[:30]!r} · "
                f"跑 'uv run python scripts/setup_secrets.py --rewrite --key {key}' 配真值"
            ),
        )
    return val


def _classify_feishu_code(code: int, msg: str) -> tuple[str, bool]:
    """分类飞书业务 code · 返回 (kind, is_retryable)

    kind ∈ {"success", "permanent", "retryable_known", "retryable_unknown"}
    """
    if code == 0:
        return "success", False
    if code in _PERMANENT_FEISHU_CODES:
        return "permanent", False
    if code in _RETRYABLE_FEISHU_CODES:
        return "retryable_known", True
    # 未知 code 默认瞬时(保守 · 防漏发) · 但 logger.warning 提醒人工核对
    logger.warning(
        f"feishu_unknown_code · code={code} msg={msg!r} · 默认按瞬时错重试 · 人工核对官方文档"
    )
    return "retryable_unknown", True


def _send_once(
    client: lark.Client,
    receive_id: str,
    receive_id_type: str,
    content: str,
    idempotency_uuid: str,
) -> str | None:
    """单次调 lark-oapi message.create · 成功返 message_id(取不到 ⇒ None · 原地更新指令卡要它)· 失败按 code / 异常类型分类抛

    抛(交给上层 retry 决策):
        FeishuPushFailedError(永久错 · root_cause 含"永久错") → 上层不重试 · 直接 raise
        FeishuPushFailedError(瞬时错 · root_cause 不含"永久错") → 上层 retry
    """
    request: CreateMessageRequest = (
        CreateMessageRequest.builder()
        .receive_id_type(receive_id_type)
        .request_body(
            CreateMessageRequestBody.builder()
            .receive_id(receive_id)
            .msg_type("interactive")
            .content(content)
            .uuid(idempotency_uuid)
            .build()
        )
        .build()
    )
    try:
        response: CreateMessageResponse = client.im.v1.message.create(request)
    except Exception as e:  # noqa: BLE001 · lark-oapi 异常类型不全 · 兜底当瞬时错
        # 网络错 / 内部错 / 解析错 → 当瞬时错让上层 retry
        raise FeishuPushFailedError(
            component="feishu",
            operation="lark_send",
            root_cause=(f"lark-oapi raised · {type(e).__name__}: {e} · 当瞬时错重试"),
        ) from e

    if response.success():
        return str(getattr(getattr(response, "data", None), "message_id", None) or "") or None

    code = int(response.code or -1)
    msg = str(response.msg or "")
    log_id = response.get_log_id()
    kind, _ = _classify_feishu_code(code, msg)

    if kind == "permanent":
        raise FeishuPushFailedError(
            component="feishu",
            operation=f"feishu_code({code})",
            root_cause=(
                f"永久错 code={code} msg={msg!r} log_id={log_id} · 不重试 · "
                f"参考 https://open.feishu.cn/document/server-docs/im-v1/message/create"
            ),
        )
    # 瞬时错(已知 / 未知)→ 当瞬时错让上层 retry
    raise FeishuPushFailedError(
        component="feishu",
        operation=f"feishu_code({code})",
        root_cause=(f"feishu retryable code={code} msg={msg!r} log_id={log_id} · 当瞬时错重试"),
    )


def _send_with_retry(
    client: lark.Client,
    config: FeishuConfigSchema,
    receive_id: str,
    receive_id_type: str,
    content: str,
    idempotency_uuid: str,
    payload: CardPayload,
) -> str | None:
    """单目标发送 + 本端 retry 循环(仅瞬时错 retry · 永久错立即抛)· 成功返 message_id

    从 push_card 抽出 · 群镜像双发(2026-07-28)复用同一套 retry/频控节奏
    """
    last_err: FeishuPushFailedError | None = None
    for attempt in range(config.client_retry_n + 1):
        if attempt > 0:
            backoff = config.client_retry_base * (2 ** (attempt - 1) - 1)
            # attempt=1 时 backoff=0 · attempt=2 时 backoff=1.0 · attempt=3 时 backoff=3.0
            # 实际生效:0 / 1 / 3 秒(总 4 秒) · 对齐 Round 2 E3 "本端瞬时" 节奏
            if backoff > 0:
                time.sleep(backoff)
        try:
            _ClientCache.acquire_rate_token(config.rate_limit_qps)
            mid = _send_once(client, receive_id, receive_id_type, content, idempotency_uuid)
            if attempt > 0:
                logger.info(
                    f"feishu_push · 成功(本端 retry 第 {attempt} 次)· "
                    f"template={payload.template} title={payload.title}"
                )
            else:
                logger.info(
                    f"feishu_push · 成功 · template={payload.template} title={payload.title}"
                )
            return mid
        except FeishuPushFailedError as e:
            if "永久错" in e.root_cause:
                # 永久错 · 直接抛 · 不重试
                raise
            # 瞬时错 · 记录并 retry
            last_err = e
            logger.warning(
                f"feishu_push · 瞬时错重试 attempt={attempt + 1}/{config.client_retry_n + 1} · "
                f"err={e.root_cause}"
            )
            continue

    # 本端 retry 用尽 · 包装抛(调用方负责入队)
    last_root = last_err.root_cause if last_err is not None else "<no last_err>"
    raise FeishuPushFailedError(
        component="feishu",
        operation="push_card",
        root_cause=(f"本端 retry {config.client_retry_n} 次仍失败 · last_err={last_root}"),
    )


def push_card(
    payload: CardPayload,
    *,
    config: FeishuConfigSchema | None = None,
    receive_id: str | None = None,
) -> list[tuple[str, str]]:
    """推送卡片 · 成功返 [(接收方, message_id)](主发 + 群镜像里成功且拿到 id 的 · 原地更新指令卡用)· 失败抛 FeishuPushFailedError

    本端 retry 仅瞬时错(异常 root_cause 不含"永久错") · 指数退避 0/1/3 秒
    永久错(凭据 / 卡片超 30KB / 230xxx 等)立即抛 · 不重试
    阶段 1 不自动入队 · 调用方(dispatch.send_card)负责入队失败消息

    receive_id:测试可显式传 · 生产传 None 自动从 keyring feishu_receive_id 读

    群镜像双发(2026-07-28 用户拍板"全部卡都发"):主发成功后逐个镜像到
    config.group_chat_ids(receive_id_type 固定 chat_id · uuid 加 -g{i} 后缀防飞书
    全局 uuid 去重吞掉群消息)· 群失败只 logger.error 不抛 —— 抛会让 dispatch 误判
    整体失败入队 → daemon 重发 → 单聊重复卡。镜像 = best-effort · 单聊 = 保证通道。
    """
    import os

    from src.db.db_safety import (
        pytest_running as _pytest_running,
    )

    if (os.environ.get("CHINA_INVEST_PYTEST_RUN") == "1" or _pytest_running()) and os.environ.get(
        "CHINA_INVEST_REAL_FEISHU_OK"
    ) != "1":
        logger.warning(
            f"feishu_push · pytest 双保险拦截 · template={payload.template} "
            f"title={payload.title} · 防 e2e 漏 mock 真发到用户飞书 · "
            "如真测真发请显式 export CHINA_INVEST_REAL_FEISHU_OK=1"
        )
        return []

    if config is None:
        config = load_feishu_config()

    # 1. 渲染卡片(30KB 超限 → ValueError → 包成永久错抛)
    try:
        content = render_card_content(payload)
    except ValueError as e:
        raise FeishuPushFailedError(
            component="feishu",
            operation="render_card_content",
            root_cause=f"永久错 · {e}",
        ) from e

    # 2. 凭据 · 三独立 keyring(凭据缺失 / 占位 → 永久错)
    app_id = _resolve_secret("feishu_app_id", "企业自建应用 App ID")
    app_secret = _resolve_secret("feishu_app_secret", "企业自建应用 App Secret")
    real_receive_id = (
        receive_id
        if receive_id is not None
        else _resolve_secret("feishu_receive_id", "接收人 open_id")
    )

    # 3. 单例 client + RateLimiter
    client = _ClientCache.get(app_id, app_secret)

    # 4. 幂等 uuid · 用 idempotency_key 当 SDK 的 .uuid()(60s 窗口内同 uuid 不重发)
    from src.feishu.cards import compute_idempotency_key

    idempotency_uuid = compute_idempotency_key(payload.template, payload.info_lines)

    # 5. 主发(单聊 = 保证通道)· 失败按原契约抛(dispatch 负责入队 · daemon 接力)
    sent: list[tuple[str, str]] = []
    mid = _send_with_retry(
        client,
        config,
        real_receive_id,
        config.receive_id_type,
        content,
        idempotency_uuid,
        payload,
    )
    if mid:
        sent.append((real_receive_id, mid))

    # 6. 群镜像双发(2026-07-28 用户拍板"全部卡都发")· best-effort:
    #    - uuid 必须逐群不同(-g{i} 后缀):飞书 uuid 去重是应用级全局 · 同 uuid 第二次
    #      发送(哪怕换接收方)会被吞 · 不加后缀 = 群永远收不到
    #    - 群失败不抛:主发已成功 · 抛会让 dispatch 入队 → daemon 重发 → 单聊重复卡
    #    - daemon 补发路径(feishu_retry → push_card)自然带镜像 · 队列无需存接收方
    for i, group_chat_id in enumerate(config.group_chat_ids):
        try:
            gmid = _send_with_retry(
                client,
                config,
                group_chat_id,
                "chat_id",
                content,
                f"{idempotency_uuid}-g{i}",
                payload,
            )
            if gmid:
                sent.append((group_chat_id, gmid))
        except FeishuPushFailedError as e:
            logger.error(
                f"feishu_push · 群镜像失败(不影响单聊主发)· chat_id={group_chat_id} · "
                f"template={payload.template} title={payload.title!r} · {e.root_cause}"
            )
    return sent


__all__ = [
    "DEFAULT_CONFIG_PATH",
    "load_feishu_config",
    "push_card",
]
