"""Job 注册装饰器(A-5 · 反偷懒核心)

使用:
    from src.scheduler.registry import scheduled_job

    @scheduled_job(trigger="cron", operation="weekly_pg_dump",
                   day_of_week="sun", hour=2, minute=0, trading_day_only=False)
    def job_weekly_pg_dump() -> None:
        ...

硬约束:
- operation 必填(非空串 · 空白串 ValueError)· 审计用 · 同时作为 job_id
- 被装饰的 func 必须是 def 具名函数(禁 lambda · __name__ == '<lambda>' ValueError)
- kwargs 只收 APScheduler 原生 trigger 参数 + trading_day_only(特殊开关)

trading_day_only 行为:
- True  · 触发时先查 is_trading_day(today)· 非交易日 logger.info + skip
- False · 无条件触发

作业回执(W1a · W0-SPEC §1.12 · 2026-11-23):每个作业结束(ok / soft_fail / fail)与每次被跳过(非交易日 /
休市段停机窗)都往 `job_run_receipts` 写一行(`_write_receipt` · fail-open:写不进只留 warning,作业照常);
作业体内可调 `src.db.job_receipts.note_receipt(rows_written=…, covers_date=…, degraded=…, source=…)` 自报。

注:registry 不直接调 scheduler.add_job · 而是把"注册意图"存在模块变量 _REGISTRY,
由 src.scheduler.main.register_all(sch) 在启动时批量注入 scheduler。好处:
- 测试可独立校验 registry 内容,不用真 scheduler
- 业务代码 import 时 scheduler 未必已启动 · 解耦注册和启动
"""

from __future__ import annotations

import datetime as _dt
import functools
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn

logger = get_logger("db")


@dataclass(frozen=True)
class RegisteredJob:
    func: Callable[..., Any]
    trigger: str
    operation: str
    trading_day_only: bool
    trigger_kwargs: dict[str, Any]
    #: ⭐ DEC-203 第 3 步(2026-08-29)· 停用 job 的**一等公民**表达
    #  铁律 31 v4 要求「停用 = disabled 可回滚,非删除」,而此前 registry 里没有这个概念 ⇒
    #  唯一的停法是把装饰器注释掉,那等于**从 registry 里消失** ——
    #  `docs/generated/JOBS.md` 会直接少一行,`orphan_output_patrol` 也看不见它,
    #  于是「这个 job 为什么没了」变成没有任何机器面能回答的问题(= 标退役的最坏形态)。
    #  ⇒ 停用的 job **仍然在册**、仍然出现在生成文档里、带停用理由,只是不注入 scheduler。
    #  回滚 = `enabled=False` 改回 `True`,一个词。
    enabled: bool = True
    disabled_reason: str | None = None


_REGISTRY: list[RegisteredJob] = []


def _is_trading_day_guard(today: _dt.date, operation: str) -> bool:
    """非交易日是否跳过 · 延迟 import src.calendar(避免循环)

    查询失败(日历未加载)→ 不 silent True · 记 error 跳过(保守 · 防抓取误跑)。
    """
    try:
        from src.calendar import is_trading_day

        return is_trading_day(today)
    except Exception as e:
        logger.error(
            f"job {operation} · trading_day check failed: {type(e).__name__}: {e} · "
            f"SKIP this fire(conservative · 防抓取误跑)"
        )
        return False


BREAK_GUARD_IN_PYTEST = False


def _break_window_skip(operation: str) -> bool:
    """休市段停机窗内按政策表不跑(`skip` / `defer` / `advance` · 2026-10-16)· 判不出 ⇒ 照常跑.

    政策单一真相 `src/scheduler/market_break_policy.py`;`defer` 由 P 开机后 `break_catchup` 补跑,
    `advance` 由 L 当天 20:22 `break_eve` 先跑 —— 两者都调原函数,不经本包装。
    """
    try:
        from src.scheduler.market_break_policy import RUN, policy_of

        pol = policy_of(operation)
        if pol == RUN:
            return False
        if not BREAK_GUARD_IN_PYTEST:
            from src.db.db_safety import pytest_running

            if pytest_running():
                return False
        from src.core.market_break import in_break_window

        if in_break_window():
            logger.info(f"job skip(break-window · {pol}) id={operation}")
            return True
    except Exception as e:  # noqa: BLE001 · 守卫自身故障不许停任务
        logger.warning(
            f"停机窗守卫判定失败 · 照常跑 · {operation} · {type(e).__name__}: {e!s:.120}"
        )
    return False


_SOFT_FAIL_REASON_MARKERS = ("error", "failed")


def _detect_soft_fail(result: Any) -> str | None:
    """检测 job 返回 dict 是否软失败(显式 error 标记)· 返原因 str / None(非 dict 或合法结果)。

    ⚠️ DEC-123(2026-06-10)补第三类:裸 `error` 键(非空 str)。
    实证盲区:job_fetch_individual_cap_flow_eod 返 {"fetched":0,"error":...} 无 skipped_reason
    无 *_failed → C7 漏检 · 列名 bug 静默 13 个交易日(详 DEC-123-funnel-tune-2026-06-10.md)。
    """
    if not isinstance(result, dict):
        return None
    # 🔴 2026-08-19(consensus_rc 08-18 整天 0 行复盘)· 告警文本带上 error 原文:
    #   旧 reason 只有 `<key>=True` 布尔旗,飞书卡上看不到异常类型与 message,排障要人肉翻日志。
    #   job 返回 dict 里若同时带 `error` 串(约定:异常类型+message),拼进 reason(前 200 字)。
    #   检测语义(什么算软失败)一字不变 —— 只是 reason 变富。
    err = result.get("error")
    err_txt = f" · {err[:200]}" if isinstance(err, str) and err else ""
    for k, v in result.items():
        if isinstance(k, str) and k.endswith("_failed") and v is True:
            return f"{k}=True{err_txt}"
    reason = result.get("skipped_reason")
    if isinstance(reason, str) and any(m in reason.lower() for m in _SOFT_FAIL_REASON_MARKERS):
        return f"skipped_reason={reason}{err_txt}"
    if isinstance(err, str) and err:
        # DEC-123 第三类:裸 error 键 · 截断 80→200(2026-08-19:与 alert 卡 reason[:200] 对齐)
        return f"error={err[:200]}"
    return None


#: 供应商接口失败账在 pytest 进程里默认不落库(单测跑 job 不能往测试库写 · 也不能抢测试库互斥锁)· 守卫自己的用例显式打开
VENDOR_LEDGER_IN_PYTEST = False


def _record_vendor_failures(operation: str, result: Any) -> None:
    """AUDIT-2026-10-30 T9 · L3:递归扫 job 返回值里的 fail 明细,按 (日, 供应商, 接口) 落 `vendor_call_failure_daily`.

    `_detect_soft_fail` 只认顶层三种键 ⇒ `supplement_all` 的 `fail: N` · 宏观 `indicators.PMI = "fail"` 一类嵌套 / 计数形态
    连续十几个交易日 0 告警;本函数不替代它(那条路照旧出飞书软失败卡),只把**所有层**的失败账记下来,
    由 18:20 日报【接口失败账】按连续天数分档(处置 / 观察)。fail-open:记账失败只留日志,绝不影响 job。
    """
    if not isinstance(result, (dict, list, tuple)):
        return
    try:
        if not VENDOR_LEDGER_IN_PYTEST:
            from src.db.db_safety import pytest_running

            if pytest_running():
                return
        from src.fetch.vendor_fail_ledger import record_job_result

        record_job_result(operation, result)
    except Exception as e:  # noqa: BLE001 · 记账失败绝不能拖垮 job
        logger.warning(
            f"vendor_fail_ledger 记账失败 op={operation} · {type(e).__name__}: {e!s:.120}"
        )


#: 作业回执在 pytest 进程里默认不落库(单测直调 job 不能往测试库写回执 · 与 VENDOR_LEDGER_IN_PYTEST 同理)· 回执自己的用例显式打开
RECEIPTS_IN_PYTEST = False

#: 🔴 W1a 补 2(2026-11-23 · 主会话拍板):触发间隔 ≤ 本值(秒)的作业 = 高频作业,回执不每拍写
#: (到价超时扫描每 15 秒 · 分钟盯盘 / 宽基脉搏 / 挂单扫每分钟 —— 每拍一行等于每次多一次写库)。按注册时的触发参数认,不写作业名单。
HIGH_FREQ_MAX_INTERVAL_S = 60
#: 高频作业的心跳:距它上一条同状态回执满本值(秒)才再写一条「跑了没事」(ok / skipped)
RECEIPT_HEARTBEAT_S = 300
#: 写回执取连接的超时(秒 · 回修 7):池满时最多拖作业这么久就放弃这条回执(连接池缺省 30 秒)
RECEIPT_ACQUIRE_TIMEOUT_S = 3.0


def _field_step(v: Any) -> int | None:
    """cron 单字段的最小步长:'*' → 1 · '*/N' → N · 'a-b' → 1 · 'a-b/N' → N · 'a,b,c' → 最小相邻差;定值 / 认不出 → None."""
    if v is None or isinstance(v, int):
        return None
    t = str(v).strip()
    if t == "*":
        return 1
    if "," in t:
        try:
            nums = sorted(int(x) for x in t.split(","))
        except ValueError:
            return None
        diffs = [b - a for a, b in zip(nums, nums[1:], strict=False) if b > a]
        return min(diffs) if diffs else None
    base, _, step = t.partition("/")
    if step:
        return int(step) if step.isdigit() and (base == "*" or "-" in base) else None
    if "-" in base:
        a, _, b = base.partition("-")
        return 1 if a.isdigit() and b.isdigit() and int(b) > int(a) else None
    return None


def trigger_interval_s(trigger: str, kwargs: dict[str, Any]) -> float | None:
    """注册时的触发参数 → 相邻两拍最短间隔(秒)· 认不出(定点 cron / date / 怪写法)⇒ None(回执每拍都写)."""
    if trigger == "interval":
        total = (
            float(kwargs.get("weeks") or 0) * 604800
            + float(kwargs.get("days") or 0) * 86400
            + float(kwargs.get("hours") or 0) * 3600
            + float(kwargs.get("minutes") or 0) * 60
            + float(kwargs.get("seconds") or 0)
        )
        return total if total > 0 else None
    if trigger != "cron":
        return None
    sec = _field_step(kwargs.get("second"))
    if sec is not None:
        return float(sec)
    if (
        "second" in kwargs
        and kwargs.get("second") is not None
        and not isinstance(kwargs["second"], int)
    ):
        try:
            int(str(kwargs["second"]))
        except ValueError:
            return None  # 秒字段写法认不出
    mn = _field_step(kwargs.get("minute"))
    return float(mn * 60) if mn is not None else None


def is_high_freq(trigger: str, kwargs: dict[str, Any]) -> bool:
    """触发间隔 ≤ HIGH_FREQ_MAX_INTERVAL_S ⇒ 高频 · 解析出错一律当不是高频(每拍都写 · 不许拖垮注册)."""
    try:
        iv = trigger_interval_s(trigger, kwargs)
    except (TypeError, ValueError):
        return False
    return iv is not None and iv <= HIGH_FREQ_MAX_INTERVAL_S


_clock = time.monotonic
_HF_LOCK = threading.Lock()
#: (operation, status) → 上一条回执写入时刻(单调钟)· 进程内存(重启后第一拍必写)
_HF_LAST: dict[tuple[str, str], float] = {}
#: (operation, status) → 自上一条回执以来没写的拍数(下一条回执带上 · detail.suppressed_beats)
_HF_SUPPRESSED: dict[tuple[str, str], int] = {}


def _self_reported(slot: dict[str, Any] | None) -> bool:
    """这一拍作业自己补了回执:写了行(rows_written > 0)· 报了降级 / 覆盖日 / 来源 / 明细键(只报 rows_written=0 不算)."""
    s = slot or {}
    return bool(
        (s.get("rows_written") or 0) > 0
        or s.get("degraded")
        or s.get("covers_date") is not None
        or s.get("source")
        or s.get("detail")
    )


def _receipt_gate(
    operation: str, status: str, slot: dict[str, Any] | None, high_freq: bool
) -> tuple[bool, int]:
    """高频作业这一拍写不写回执 · 返 (写不写, 上一条之后没写的拍数).

    非高频 ⇒ 每拍写;高频只在三种情形写:状态是 soft_fail / fail · 这一拍作业自己补了回执 · 距上一条同状态回执满心跳。
    skipped 与 ok 同走心跳(假日里 15 秒一拍的「被跳过」同样不每拍写 · 心跳行照样证明「它在、它在跳过」)。
    """
    if not high_freq or status in ("soft_fail", "fail"):
        return True, 0
    key = (operation, status)
    now = _clock()
    with _HF_LOCK:
        last = _HF_LAST.get(key)
        if _self_reported(slot) or last is None or now - last >= RECEIPT_HEARTBEAT_S:
            _HF_LAST[key] = now
            return True, _HF_SUPPRESSED.pop(key, 0)
        _HF_SUPPRESSED[key] = _HF_SUPPRESSED.get(key, 0) + 1
        return False, 0


def _write_receipt(
    operation: str,
    *,
    started_at: _dt.datetime,
    status: str,
    slot: dict[str, Any] | None = None,
    high_freq: bool = False,
    **detail: Any,
) -> None:
    """写一行作业回执(W1a · W0-SPEC §1.12 · `job_run_receipts`)· 🔴 fail-open:写不进只留日志,绝不影响作业本身.

    高频作业(`is_high_freq` · 触发间隔 ≤ 60 秒)按 `_receipt_gate` 降频;被降掉的拍数记进下一条的 `detail.suppressed_beats`。
    """
    try:
        if not RECEIPTS_IN_PYTEST:
            from src.db.db_safety import pytest_running

            if pytest_running():
                return
        write, suppressed = _receipt_gate(operation, status, slot, high_freq)
        if not write:
            return
        from src.db.job_receipts import write_receipt
        from src.db.pool import get_pool

        s = slot or {}
        det = {**(s.get("detail") or {}), **{k: v for k, v in detail.items() if v is not None}}
        if suppressed:
            det["suppressed_beats"] = suppressed
        # 回修 7:取连接限时 RECEIPT_ACQUIRE_TIMEOUT_S(db_session 的 30 秒会让池满那一拍的作业多等 30 秒 · 超时即放弃 · 只留 warning)
        with get_pool().connection(timeout=RECEIPT_ACQUIRE_TIMEOUT_S) as conn:
            write_receipt(
                conn,
                job_id=operation,
                started_at=started_at,
                ended_at=_dt.datetime.now(_dt.UTC) if status != "skipped" else started_at,
                status=status,
                rows_written=s.get("rows_written"),
                covers_date=s.get("covers_date"),
                degraded=s.get("degraded"),
                source=s.get("source"),
                detail=det,
            )
    except Exception as e:  # noqa: BLE001 · 写回执失败绝不能拖垮 job
        logger.warning(f"作业回执写入失败 op={operation} · {type(e).__name__}: {e!s:.120}")


def _alert_soft_fail(operation: str, reason: str, took_ms: float, *, hard: bool = False) -> None:
    """lazy import 调飞书告警(registry 不在顶层依赖 feishu · 避循环 + 测试隔离)· 告警失败不拖垮 job。

    🔴 `hard=True`(PLAN 1.9 / DEC-210 · 拍板 2026-09-02)= 下面 except 分支的硬崩溃路径,
    alert_key 走 `job_fail:<op>`。复用同一个出口(而不是另起一套)是为了共用节流 / 分流 /
    3 日升级判据 —— 另起一套就是再造一个会各自漂的镜像。
    """
    try:
        from src.feishu.alerts import alert_job_soft_fail

        alert_job_soft_fail(operation, reason, took_ms, hard=hard)
    except Exception as e:  # noqa: BLE001 · 告警失败绝不能拖垮 job
        kind = "job_fail" if hard else "job_soft_fail"
        logger.warning(f"{kind} 告警调用失败 op={operation} · {type(e).__name__}: {e}")


def scheduled_job(
    *,
    trigger: str,
    operation: str,
    trading_day_only: bool = False,
    enabled: bool = True,
    disabled_reason: str | None = None,
    **trigger_kwargs: Any,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """装饰器 · 把函数注册成定时任务

    参数:
        trigger          · APScheduler trigger 类型('cron' / 'interval' / 'date')
        operation        · 业务操作名 · 必填非空 · 同时作 job_id
        trading_day_only · True 则非交易日跳过触发
        enabled          · False = **在册但不注入 scheduler**(铁律 31 v4「停用可回滚」)
        disabled_reason  · `enabled=False` 时必填 · 停用依据 + 功能迁移去向(去哪了)
        **trigger_kwargs · 传给 trigger 的参数(如 hour=0, minute=30)

    被装饰函数签名:
        def func() -> None  (无参数 · scheduler 回调不传参)

    抛:
        ValueError · operation 空 · lambda · trigger 非法 · 停用未写理由
    """
    if not operation or not operation.strip():
        raise ValueError("@scheduled_job operation 必填 · 审计需要业务标识")
    if trigger not in ("cron", "interval", "date"):
        raise ValueError(f"@scheduled_job trigger 非法: {trigger!r}")
    if not enabled and not (disabled_reason or "").strip():
        raise ValueError(
            f"@scheduled_job {operation} · enabled=False 必须写 disabled_reason"
            "(停用依据 + 功能迁移去向 · 铁律 31 v4 硬条款)"
        )

    high_freq = is_high_freq(trigger, trigger_kwargs)  # W1a 补 2 · 回执降频按注册时的触发间隔认

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        if func.__name__ == "<lambda>":
            raise ValueError("@scheduled_job 禁裸 lambda · 请使用具名函数以便审计")

        @functools.wraps(func)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            job_id = operation
            started_at = _dt.datetime.now(_dt.UTC)
            if trading_day_only:
                today = today_cn()  # DEC-047 D-5 · UTC+8 北京交易日(防 OS 本地时区凭感觉错)
                if not _is_trading_day_guard(today, operation):
                    logger.info(f"job skip(non-trading-day) id={job_id} date={today}")
                    _write_receipt(
                        operation,
                        started_at=started_at,
                        status="skipped",
                        high_freq=high_freq,
                        skip_reason=f"non_trading_day:{today}",
                    )
                    return None
            if _break_window_skip(operation):
                _write_receipt(
                    operation,
                    started_at=started_at,
                    status="skipped",
                    high_freq=high_freq,
                    skip_reason="break_window",
                )
                return None
            t0 = time.perf_counter()
            logger.info(f"job_start id={job_id} op={operation}")
            # W1a · 作业回执收集槽(作业体内 `job_receipts.note_receipt` 往这里补行数 / 覆盖日 / 降级)
            from src.db.job_receipts import begin_collect, end_collect

            slot, token = begin_collect()
            try:
                result = func(*args, **kwargs)
                took_ms = round((time.perf_counter() - t0) * 1000, 2)
                # ⚠️ C7 治本(DEC-117)· 软失败检测 · job 不抛但返 error 结果 → 告警(治 freshness 盲区)
                soft_fail = _detect_soft_fail(result)
                _record_vendor_failures(
                    operation, result
                )  # L3 · 所有层的失败明细进账(与软失败告警并行)
                if soft_fail is not None:
                    logger.error(
                        f"job_soft_fail id={job_id} op={operation} "
                        f"took_ms={took_ms} reason={soft_fail}"
                    )
                    _alert_soft_fail(operation, soft_fail, took_ms)
                else:
                    logger.info(f"job_end id={job_id} op={operation} took_ms={took_ms}")
                _write_receipt(
                    operation,
                    started_at=started_at,
                    status="soft_fail" if soft_fail is not None else "ok",
                    slot=slot,
                    high_freq=high_freq,
                    took_ms=took_ms,
                    soft_fail_reason=soft_fail,
                )
                return result
            except Exception as e:
                took_ms = round((time.perf_counter() - t0) * 1000, 2)
                logger.error(
                    f"job_fail id={job_id} op={operation} took_ms={took_ms} "
                    f"err={type(e).__name__}: {e}"
                )
                # 🔴 PLAN 1.9 / DEC-210(拍板 2026-09-02)· 硬崩溃也要出告警。
                #   在此之前这里只 log + raise ⇒ `alert_history` 14 天 **0 条 job_fail 行**,
                #   而同期真有四个 job 各崩过(t_plan_job 06:40 / signal_rd_monthly 09:02 /
                #   (⚠️ `signal_rd_monthly` 已随 DEC-170 信号研发链整条退役 · 2026-09-03 —— 这里留的是**当时的事故证据**,别去找那个 job)
                #   unexecuted_exec_reminder 14:35 / winrate_strata 16:15)—— 三个连崩数日
                #   无人知晓。荒谬处:**软失败反而有卡 + 3 日升级,硬崩溃一声不吭**,越严重越安静。
                #   `_alert_soft_fail` 内部已吞掉自身异常 ⇒ 告警失败不会盖掉原始异常;
                #   `raise` 一个字不动:APScheduler 侧的 job_fail 语义与既有行为完全不变。
                _alert_soft_fail(operation, f"{type(e).__name__}: {e}", took_ms, hard=True)
                _write_receipt(
                    operation,
                    started_at=started_at,
                    status="fail",
                    slot=slot,
                    high_freq=high_freq,
                    took_ms=took_ms,
                    error=f"{type(e).__name__}: {e!s:.300}",
                )
                raise
            finally:
                end_collect(token)

        _REGISTRY.append(
            RegisteredJob(
                func=wrapped,
                trigger=trigger,
                operation=operation,
                trading_day_only=trading_day_only,
                trigger_kwargs=dict(trigger_kwargs),
                enabled=enabled,
                disabled_reason=(disabled_reason or None),
            )
        )
        return wrapped

    return decorator


def collect_registered(*, include_disabled: bool = False) -> list[RegisteredJob]:
    """取 job 清单 · 默认**只给启用的**(`main.register_all` 用).

    `include_disabled=True` 给全量(在册含停用)—— 文档生成器 / 自检器用它,
    这样停用的 job **仍然在生成文档里露面并带停用理由**,而不是凭空消失。
    """
    if include_disabled:
        return list(_REGISTRY)
    return [j for j in _REGISTRY if j.enabled]


def clear_registry() -> None:
    """清空 registry(仅测试 teardown 使用 · 生产禁调)"""
    _REGISTRY.clear()


__all__ = [
    "RegisteredJob",
    "clear_registry",
    "collect_registered",
    "scheduled_job",
]
