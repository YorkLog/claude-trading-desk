"""飞书推送 dispatch(A-8.5 阶段 3 v2 · client + queue 组合层 · DEC-040 + RFC 002 + B0-10 R2/R21)

send_card 是面向系统调用方的统一入口 · 屏蔽 push_card 的"成功 / 永久错 / 瞬时错"三态 ·
对调用方变成"成功 / 失败(永久 · 不会再发)"两态:

- push_card 成功 → 静默 return None
- push_card 永久错(凭据未配 / 凭据占位 / 230xxx / 卡片超 30KB / lark 永久异常)
  → 抛 FeishuPushFailedError(root_cause 含"永久错") ·
  阶段 3 daemon worker 已无能为力 · 调用方决定写日志
- push_card 瞬时错(本端 retry 用尽) → 入队 + 静默 return None ·
  阶段 3 daemon worker 接力重试 · 调用方不知情

⚠️ v7.1 R2+R21 钦定(B0-10 · 2026-04-29)· 重大变更需用户当场拍板
对接 ProtectedCall(circuit_breaker)· 飞书 API 连续 5 次失败 → 熔断 60s ·
熔断期间所有 send_card 调用直接降级到队列(不走真 push)· daemon 接力补偿。
详见 docs/archive/master_plan_v2.md 附录 C R2 + master_plan_v2 第 18 章

idempotency_key 在 send_card 内部自动算 · 调用方不感知。

A-8.5 阶段 3 v2 简化(对齐 lark-oapi client.py):
- 永久错关键字统一为单一 "永久错"(client.py 所有永久错 root_cause 一律含此字符串)
- 删除 v1 凭感觉硬编码的 "19021 / 19024 / 占位字符串 / HTTP 4xx / 非 JSON" 多关键字
"""

from __future__ import annotations

import re
from pathlib import Path

from config.schemas.feishu_schema import FeishuConfigSchema
from src.core.circuit_breaker import (
    CircuitBreakerConfig,
    CircuitBreakerOpenError,
    ProtectedCall,
)
from src.core.exceptions import FeishuPushFailedError
from src.core.logging import get_logger
from src.feishu.cards import CardPayload, compute_idempotency_key
from src.feishu.client import load_feishu_config, push_card
from src.feishu.queue import UndeliveredQueue
from src.feishu.tiers import explain as tier_explain
from src.feishu.tiers import routed_status, tier_for

logger = get_logger("feishu")

# ============================================================================
# 飞书 API 熔断器(B0-10 · v7.1 R2+R21 钦定)
# ============================================================================
# 熔断单例 · 模块加载时构造 · 跨 send_card 调用共享状态
# 永久错 / 瞬时错 都计入失败(client.py 抛 FeishuPushFailedError 统一)
# 连续 5 次失败 → open · 60s 后试探 half_open · 一次成功 → 回 closed
#
# 熔断打开期间:send_card 直接降级到队列(daemon 接力)· 不走真 push_card
# · 用户感知:卡片延迟 60s+(daemon 重试间隔)· 但不丢失
#
# 凭感觉项立即落定(用户 2026-04-29 钦定 · 不留 1-2 周观察期):
# - failure_threshold=5(超过 5 次连续失败 = 飞书 API 真不可用 · 不是偶发)
# - recovery_timeout=60(1 min 后试探 · 跟 daemon 重试节奏对齐)
# - 月度审计 · 熔断打开次数 / 总持续时间 · 月度审计阈值触发 RFC 调
_FEISHU_BREAKER_CONFIG = CircuitBreakerConfig(
    name="feishu_push_card",
    failure_threshold=5,
    recovery_timeout=60,
    expected_exception=FeishuPushFailedError,
)
_FEISHU_BREAKER = ProtectedCall(_FEISHU_BREAKER_CONFIG)


def get_feishu_breaker() -> ProtectedCall:
    """飞书熔断单例(audit / 监控 / 测试用)"""
    return _FEISHU_BREAKER


def reset_feishu_breaker_for_testing() -> None:
    """测试 fixture · 重置熔断到 closed 状态(生产禁调)"""
    _FEISHU_BREAKER.reset()


def _is_permanent_error(err: FeishuPushFailedError) -> bool:
    """区分永久错和瞬时错 · root_cause 文本分类(对齐 lark-oapi client.py 抛点)

    A-8.5 阶段 3 v2 简化:
    - client.py 所有永久错 root_cause 一律含 "永久错" 关键字
    - 单关键字检测 · 不再查 "占位字符串 / 19021 / HTTP 4xx" 等多关键字(凭感觉错已撤回)
    - 凭据未配置 / 凭据占位 / 卡片超 30KB / 230xxx code / lark-oapi 业务永久错 全部含"永久错"

    其他 root_cause(本端 retry N 次仍失败 / lark-oapi 抛瞬时异常 / unknown code)→ 瞬时错
    """
    return "永久错" in err.root_cause


def _open_queue(config: FeishuConfigSchema) -> UndeliveredQueue:
    return UndeliveredQueue(Path(config.undelivered_db_path)).connect()


def _enqueue_for_daemon(
    payload: CardPayload,
    config: FeishuConfigSchema,
    queue: UndeliveredQueue | None,
    last_error: str,
    reason: str,
    alert_key: str | None = None,
) -> None:
    """统一入队工具(瞬时错 / 熔断降级 共用)· 复用 idempotency_key 60s 窗口去重

    reason · log 级别区分 · "transient" / "breaker_open" 等 · 给后续 audit 用
    alert_key(W1-3)· 这张卡在 `alert_history` 的身份 —— daemon 四个终态出口靠它回写台账
    """
    own_queue = queue is None
    q = queue if queue is not None else _open_queue(config)
    try:
        idempotency_key = compute_idempotency_key(payload.template, payload.info_lines)
        row_id = q.enqueue(payload, idempotency_key, last_error=last_error, alert_key=alert_key)
        if row_id is None:
            logger.info(
                f"feishu_dispatch · 去重命中(60s 窗口同消息已在队列)· reason={reason} · "
                f"template={payload.template} title={payload.title!r}"
            )
        else:
            logger.warning(
                f"feishu_dispatch · {reason} 入队 id={row_id} · "
                f"template={payload.template} title={payload.title!r} err={last_error}"
            )
    finally:
        if own_queue:
            q.close()


#: 调用方自己会写台账时传这个值 —— 唯一合法的「不落痕」出口(见 `_trace_delivery`)。
#: 目前只有 `alerts._safe_send` 用它(它写的行更全:带 falsify_condition + digest 分流)。
CALLER_WRITES_HISTORY = "__caller_writes_history__"


def _auto_alert_key(payload: CardPayload) -> str:
    """没有告警语义的卡怎么起 `alert_key` —— `card:<template>:<抹掉数字的标题>`.

    两个坑各躲一次:

    - 🔴 **不能只用 `template`**:它是 `A`~`H` 的**卡片样式**,不是卡片身份
      (现查全表 8 个值)⇒ 只用它会把几十张不同的卡糊成一个 key。
    - 🔴 **不能直接用 `title`**:标题里带日期和计数
      (现查真样本:`⏳ Cowork 会话卡死/漏产 · 2026-07-29 · 2 任务`)
      ⇒ 直接用会**每天换一个 key**,而 `#262` 要答的正是「这张卡最近推过几次」。

    ⇒ 把数字整体抹成 `#`,剩下的骨架跨日稳定。
    """
    stem = re.sub(r"\d+", "#", payload.title)
    stem = re.sub(r"[\s·|]+", " ", stem).strip()
    return f"card:{payload.template}:{stem[:80]}"


def _trace_delivery(
    payload: CardPayload,
    history_alert_key: str | None,
    delivery_status: str,
    error_detail: str | None = None,
) -> None:
    """ISSUE `#262` · 把每一次推卡结局落进 `alert_history` · **任何异常只吞不冒泡**.

    ## 为什么落在 `send_card` 里,而不是让 10 个调用方各自去调 `send_card_with_history`

    `send_card_with_history`(2026-08-20 · AUDIT B1)已经存在,但它是**可绕过的** ——
    调用方少写一次就又是一张查不到的卡,而「少写一次」不会有任何东西报。
    现查直接调 `send_card` 的模块 10 个(claims_job / council_watchdog ×2 /
    event_sentinel / gap_selfheal / market_fuse / schedule_reconcile ×2 /
    sector_state;做T 两件已随 DEC-218 D5 删 · anti_lazy_parser 2026-10-29 删)——
    **它们全都没写台账**,这不是谁偷懒,是把一个高频低注意力的动作交给了人
    (铁律 43.2:此时该换载体,不该加纪律)。

    ⚠️ **落痕失败绝不允许影响推卡** —— 台账是审计,卡是业务。
    PG 挂掉的时候,能推的卡必须照推。
    """
    if history_alert_key == CALLER_WRITES_HISTORY:
        return
    try:
        from src.feishu.alerts import _persist_alert_attempt  # 局部 import 防循环

        # 🔴 走 `_persist_alert_attempt` 而不是直接调 `_write_alert_history_row`,两个理由:
        # ① 它本来就是「写台账失败只 log 不冒泡」的防御封装,不必再造一个;
        # ② **pytest 的「永不写真 alert_history」全局 mock 挂在它身上**
        #    (`tests/conftest.py::_block_real_feishu_send`,opt-out marker `real_alert_persist`)
        #    —— 绕过它就等于给测试开了一条往生产库写行的暗道,而 `test_feishu_dispatch.py`
        #    正好带着 `real_feishu_dispatch` marker 真调 `send_card`。
        _persist_alert_attempt(
            payload,
            history_alert_key or _auto_alert_key(payload),
            delivery_status,
            error_detail,
        )
    except Exception as e:  # noqa: BLE001 · 台账写不进不许挡住卡
        logger.warning(
            f"feishu_dispatch · alert_history 留痕失败(不影响推卡)· "
            f"template={payload.template} status={delivery_status} · "
            f"{type(e).__name__}: {e}"
        )


def _same_day_already_pushed(alert_key: str) -> bool:
    """同 alert_key 同一北京自然日已有台账行 ⇒ True.

    🔴 **fail-open**:查不出来一律返 False(照推)—— 漏推是事故,多推只是噪声(红线 9)。
    """
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            row = conn.execute(
                "SELECT 1 FROM alert_history WHERE alert_key = %s"
                "  AND (created_at AT TIME ZONE 'Asia/Shanghai')::date ="
                "      (now() AT TIME ZONE 'Asia/Shanghai')::date LIMIT 1",
                (alert_key,),
            ).fetchone()
        return row is not None
    except Exception as e:  # noqa: BLE001 · fail-open · 判不出就照推
        logger.debug(f"send_card · 同日去重判定失败(照推)· {type(e).__name__}: {e}")
        return False


def send_card(
    payload: CardPayload,
    *,
    config: FeishuConfigSchema | None = None,
    queue: UndeliveredQueue | None = None,
    receive_id: str | None = None,
    history_alert_key: str | None = None,
    dedupe_same_day: bool = False,
    queue_alert_key: str | None = None,
    tier: str | None = None,
) -> str:
    """统一发送入口 · 成功 / 瞬时错入队 / 熔断降级入队 都静默 return · 永久错抛 FeishuPushFailedError

    (ISSUE-1011E ① 的 `queue_on_failure=False` 码卡特例已随 DEC-287 D-2 拆 6 位码一并删除 · 2026-10-14:
    再没有「带一次性秘密的卡」,四种结局全部照常入队 / 落台账。)

    🔴 W1-3(2026-09-11 · AUDIT-2026-09-11 N1)· **返回结局串**(`sent` / `queued_transient` /
    `queued_breaker_open` / `digest_only`),此前恒返 None ⇒ `alerts._safe_send` 只能把「入队了」
    也记成 `sent`,而 daemon 四个终态出口又不回写 ⇒ `query_pushed_cards` 对超窗卡撒谎。
    既有调用方忽略返回值 · 向后兼容。`queue_alert_key`:调用方自己写台账(`CALLER_WRITES_HISTORY`)
    时把真 alert_key 带给队列,daemon 终态才回写得到那一行。

    B0-10 R2+R21 升级:外层包熔断器 ProtectedCall · 连续 5 次失败 → 熔断 60s
    · 熔断期间所有调用直接降级到队列(daemon 接力)· 不走真 push_card

    🪦 `enable_anti_lazy` 形参与 `src/feishu/anti_lazy_parser.py` 前置拦截已删(2026-10-29 · 规则时效收尾):默认关、
    全仓零调用方传过 True;它按五件套旧数量格(理由条数 / 训练数据占比)判卡片,那套数量格已随 DEC-287 E-2(五件套改内容门)退役 ——
    接回去 = 用退役规则拦卡。五件套现在只在写口判(`record_decision` 闸门 1 · `FALSIFICATION_MIN_CHARS`)。

    queue 参数:测试可注入 · 生产传 None 自动从 config.undelivered_db_path 打开
    receive_id:测试可注入 · 生产传 None 自动从 keyring feishu_receive_id 读

    ⭐ ISSUE `#262`(2026-08-28)· **四种结局全部落 `alert_history`**:
    `sent` / `queued_transient` / `queued_breaker_open` / `failed_permanent`。
    `history_alert_key` 不传则按 `card:<template>` 自动起名;
    传 `CALLER_WRITES_HISTORY` 表示调用方自己写(只有 `alerts._safe_send` 该这么用)。
    留痕失败只 warning,**永不挡住推卡**。

    🔴 **`dedupe_same_day`(2026-08-30 新增 · 默认 False = 行为不变)**

    `alerts._safe_send` 有一层 `_digest_route` 同日降频,而**直调 `send_card` 的 12 处
    完全绕过它** —— 分流决策因此散在 12 个调用方手里,**不可审计**。
    实证:`gap_selfheal._push_gap_card` 在 **scheduler 每次启动**时推一张「整日数据缺口」卡,
    而 2026-08-30 我重启了 4 次 pm2 ⇒ 当天 4 张一字不差的卡,**其中 3 张是纯噪声**。

    传 `True` = 同 `alert_key` 同一自然日已有台账行 ⇒ 本次只落 `digest_only` 不推卡
    (18:20 运维日报承载 · DEC-171 决议 7「载体收敛非静默」)。
    🔴 **判定失败一律 fail-open 照推**(宁多勿漏 · 红线 9)。
    ⚠️ **别给执行链卡和 P0 传 True**:做T 卡 / 熔断 / 断流终态 一天可能合法地推多次,
    吞掉第二张就是漏事故。哪个调用点该传什么,**声明在 `tests` 的登记表里并有守卫钉住**,
    不靠人记(铁律 43.2)。
    """
    # 🔴 DEC-287 G-1 三档路由(2026-10-13 用户拍板)· `src/feishu/tiers.py` 单一真相:
    #    面板 / 文件档**不推飞书**,只落 `alert_history`(`routed_panel` / `routed_file`)—— 换载体不砍数量(红线 9);
    #    面板档的行照样被作战台事件流按台账新行唤醒执行官。`tier=` 显式传(推送器按 task_id)优先于前缀。
    #    未登记的键 = phone(fail-open · 宁多勿漏)。
    # 🔴 2026-10-14 · 台账身份一处算(三档路由 / 同日去重 / 重试队列 同用它):
    #    此前同日去重查的是 `_auto_alert_key`,而台账写的是 `history_alert_key` ⇒ 同时传两者时去重**永远查不到**
    #    (W2-1 交回:直调点补语义键时现查发现 · 当时还没有调用方两者同传,所以从没响过)。
    _ledger_key = (
        queue_alert_key
        if history_alert_key == CALLER_WRITES_HISTORY
        else (history_alert_key or _auto_alert_key(payload))
    )
    _tier_key = _ledger_key
    # 🔴 卡片 2.0(全盘复盘 12-03 · 路 D · D-1):台账键带进载荷 ⇒ 渲染按卡键族定标题颜色(同一类卡同一个颜色)、页脚印卡键;
    #    调用方自己给过就不覆盖(重试队列里的载荷也带着它)
    if _ledger_key and not payload.card_key:
        payload = payload.model_copy(update={"card_key": _ledger_key})
    _routed = routed_status(tier or tier_for(_tier_key, payload.title))  # type: ignore[arg-type]
    if _routed:
        _trace_delivery(
            payload,
            history_alert_key,
            _routed,
            f"tier · {tier or tier_explain(_tier_key, payload.title)}",
        )
        logger.info(f"send_card · 三档路由 → {_routed}(不推飞书 · 台账已落)· {payload.title[:40]}")
        return _routed
    if dedupe_same_day and _same_day_already_pushed(_ledger_key or _auto_alert_key(payload)):
        _trace_delivery(payload, history_alert_key, "digest_only")
        logger.info(f"send_card · 同日重复 → digest_only · {payload.title[:40]}")
        return "digest_only"
    # W1-3 · 队列里这张卡的台账身份:调用方自写台账时用它传来的 key,否则与 `_trace_delivery` 同键
    _queue_key = _ledger_key
    if config is None:
        config = load_feishu_config()

    try:
        # B0-10 · 经熔断器调用 push_card
        # · 熔断 closed:正常调用 · 失败计数累加
        # · 熔断 open:直接抛 CircuitBreakerOpenError(不真调 push_card)
        # · 熔断 half_open:试探一次 · 成功回 closed · 失败回 open
        ids = _FEISHU_BREAKER.call(push_card, payload, config=config, receive_id=receive_id)
        _trace_delivery(payload, history_alert_key, "sent")
        # 🔴 全盘复盘 12-03 路 D(D-2):指令卡记下 message_id;成交 / 撤回 / 收盘一页推出 ⇒ 原地改指令卡的状态标签(best-effort)
        from src.feishu.card_update import on_sent

        on_sent(_ledger_key, payload, ids if isinstance(ids, list) else None)
        return "sent"
    except CircuitBreakerOpenError as e:
        # B0-10 · 熔断打开 · 直接降级到队列 · daemon 接力
        # 不抛(对齐"瞬时错入队" 行为 · 保持 send_card 调用方契约不变)
        logger.warning(
            f"feishu_dispatch · 熔断打开降级入队 · breaker={_FEISHU_BREAKER.name} "
            f"state={_FEISHU_BREAKER.state} failures={_FEISHU_BREAKER.failure_count} · "
            f"root_cause={e.root_cause}"
        )
        _enqueue_for_daemon(
            payload,
            config,
            queue,
            last_error=f"breaker_open: {e.root_cause}",
            reason="breaker_open",
            alert_key=_queue_key,
        )
        _trace_delivery(
            payload, history_alert_key, "queued_breaker_open", f"breaker_open: {e.root_cause}"
        )
        return "queued_breaker_open"
    except FeishuPushFailedError as e:
        if _is_permanent_error(e):
            logger.error(
                f"feishu_dispatch · 永久错不入队 · template={payload.template} "
                f"title={payload.title!r} root_cause={e.root_cause}"
            )
            _trace_delivery(
                payload, history_alert_key, "failed_permanent", f"永久错: {e.root_cause}"
            )
            raise
        # 瞬时错 · 入队 · daemon worker 接力(熔断器内部已计 1 次失败)
        _enqueue_for_daemon(
            payload,
            config,
            queue,
            last_error=str(e),
            reason="transient",
            alert_key=_queue_key,
        )
        _trace_delivery(payload, history_alert_key, "queued_transient", str(e))
        return "queued_transient"


__all__ = [
    "CALLER_WRITES_HISTORY",
    "get_feishu_breaker",
    "reset_feishu_breaker_for_testing",
    "send_card",
]
