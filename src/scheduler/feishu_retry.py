"""飞书重试 daemon worker(A-8 阶段 3 · Round 2 E3)

调度:
- @scheduled_job interval=10s · trading_day_only=False(系统告警跨周末必发)
- 单次最多处理 daemon_max_per_tick=20 条 · 防 daemon 一次卡很久

每条 pending 消息处理逻辑:
1. 超时 guard:first_enqueued_at + daemon_total_window_sec < now → mark_failed + 写 log
2. 次数 guard:retry_count >= daemon_max_retries → mark_failed + 写 log
3. 都没超 → 重发(裸 push_card · 不入队 · 失败再 increment_retry)
   - 成功 → mark_delivered
   - 永久错(占位/19021/HTTP 4xx/...) → mark_failed + 写 log(daemon 已无能为力)
   - 瞬时错 → increment_retry(下次 daemon 触发再发)

并发:
- 单 daemon worker · scheduler max_instances=1(已在 main.py 配)
- queue 操作走 SQLite WAL · 跨线程乐观锁(virtually 单进程)

反偷懒:
- 每条消息处理结果 logger 记录(delivered / failed / retry / skipped)
- 处理过程中 push_card 自身异常不允许冒泡到 daemon · 兜底 catch + logger.error
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from src.core.exceptions import FeishuPushFailedError
from src.core.logging import get_logger
from src.feishu.client import load_feishu_config, push_card
from src.feishu.dispatch import _is_permanent_error
from src.feishu.queue import UndeliveredQueue, UndeliveredRecord
from src.feishu.undelivered_log import write_failed_record
from src.scheduler.registry import scheduled_job

if TYPE_CHECKING:
    from config.schemas.feishu_schema import FeishuConfigSchema

logger = get_logger("feishu")

DAEMON_MAX_PER_TICK = 20  # 单次 daemon 触发最多处理多少条 · 防 daemon 卡


def _is_window_expired(record: UndeliveredRecord, total_window_sec: int) -> bool:
    """first_enqueued_at + window < now"""
    elapsed = (datetime.now(UTC) - record.first_enqueued_at).total_seconds()
    return elapsed > total_window_sec


#: W1-3 · 回写只改这些「非终态」行;已是 failed_* 的行(例如 alerts 侧永久错)不动
_BACKFILL_FROM_STATUSES: tuple[str, ...] = ("sent", "queued_transient", "queued_breaker_open")


def _backfill_alert_history(
    record: UndeliveredRecord, delivery_status: str, error_detail: str | None
) -> int:
    """W1-3(2026-09-11 · AUDIT-2026-09-11 N1)· daemon 终态回写 `alert_history` · 返改了几行.

    病:`alerts._safe_send` 在入队那一刻写台账,daemon 的 delivered / failed_window / failed_retries /
    failed_permanent 只写 SQLite 队列与 `undelivered.log`,**不回写** ⇒ `query_pushed_cards`
    (DEC-209 专为「让 LLM 知道系统今天说过什么」而建)对超窗卡撒谎(09-11 14:01 两张
    「数据源全挂」P0 卡台账 `sent`,实为 window_expired);18:20 日报另读 `undelivered.db` 所以日报是对的。

    匹配键 = `alert_key` ∧ `created_at` 落在 `first_enqueued_at ± 60s`(入队与写台账同一秒级)。
    旧行(`alert_key` NULL · 本列上线前入队)回写不到,如实 info 一行。
    🔴 纯观测,写失败只 warning,绝不影响 daemon 处理下一条。
    """
    if not record.alert_key:
        logger.info(
            f"feishu_retry · id={record.id} 无 alert_key(本列上线前入队)· alert_history 不回写"
        )
        return 0
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            cur = conn.execute(
                """
                UPDATE alert_history
                   SET delivery_status = %s,
                       error_detail = left(coalesce(%s, error_detail), 500)
                 WHERE alert_key = %s
                   AND created_at BETWEEN %s::timestamptz - interval '60 seconds'
                                      AND %s::timestamptz + interval '60 seconds'
                   AND delivery_status = ANY(%s)
                """,
                (
                    delivery_status,
                    error_detail,
                    record.alert_key,
                    record.first_enqueued_at.isoformat(),
                    record.first_enqueued_at.isoformat(),
                    list(_BACKFILL_FROM_STATUSES),
                ),
            )
            n = int(cur.rowcount or 0)
        if n == 0:
            logger.info(
                f"feishu_retry · id={record.id} alert_key={record.alert_key} 回写 0 行"
                f"(台账无同键 ±60s 行,或已是终态)"
            )
        return n
    except Exception as e:  # noqa: BLE001 · 观测写失败绝不阻断 daemon
        logger.warning(
            f"feishu_retry · alert_history 回写失败 id={record.id} status={delivery_status} · "
            f"{type(e).__name__}: {e!s:.120}"
        )
        return 0


def _process_one(
    record: UndeliveredRecord,
    queue: UndeliveredQueue,
    config: FeishuConfigSchema,
    log_path: Path,
) -> str:
    """处理单条 pending · 返回结果状态字符串(给上层日志聚合)

    结果 ∈ {"delivered", "failed_window", "failed_retries", "failed_permanent",
            "retried_transient", "skipped_already_done"}
    """
    # 1. 窗口超时
    if _is_window_expired(record, config.daemon_total_window_sec):
        ok = queue.mark_failed(
            record.id,
            f"window_expired · 超 {config.daemon_total_window_sec}s · "
            f"retry_count={record.retry_count} last_error={record.last_error}",
        )
        if ok:
            # 重读 record 拿最新 failed_at(write_failed_record 用)
            updated = queue.get_by_id(record.id)
            if updated is not None:
                write_failed_record(updated, log_path)
            logger.warning(
                f"feishu_retry · failed_window id={record.id} template={record.template} "
                f"retry={record.retry_count}"
            )
            _backfill_alert_history(
                record,
                "failed_window",
                f"window_expired · 超 {config.daemon_total_window_sec}s · "
                f"retry={record.retry_count} · {record.last_error}",
            )
            return "failed_window"
        return "skipped_already_done"

    # 2. 次数超限
    if record.retry_count >= config.daemon_max_retries:
        ok = queue.mark_failed(
            record.id,
            f"max_retries · {record.retry_count}/{config.daemon_max_retries} · "
            f"last_error={record.last_error}",
        )
        if ok:
            updated = queue.get_by_id(record.id)
            if updated is not None:
                write_failed_record(updated, log_path)
            logger.warning(
                f"feishu_retry · failed_retries id={record.id} template={record.template} "
                f"retry={record.retry_count}/{config.daemon_max_retries}"
            )
            _backfill_alert_history(
                record,
                "failed_retries",
                f"max_retries · {record.retry_count}/{config.daemon_max_retries} · {record.last_error}",
            )
            return "failed_retries"
        return "skipped_already_done"

    # 3. 重发
    try:
        payload = record.to_payload()
    except Exception as e:  # noqa: BLE001
        # payload_json 损坏 · 直接标 failed(永久 · 重试无意义)
        queue.mark_failed(record.id, f"payload_json_corrupt · {type(e).__name__}: {e}")
        updated = queue.get_by_id(record.id)
        if updated is not None:
            write_failed_record(updated, log_path)
        logger.error(f"feishu_retry · payload_corrupt id={record.id} err={e}")
        _backfill_alert_history(record, "failed_permanent", f"payload_json_corrupt · {e!s:.120}")
        return "failed_permanent"

    try:
        push_card(payload, config=config)
        # 成功 · 标 delivered
        if queue.mark_delivered(record.id):
            logger.info(
                f"feishu_retry · delivered id={record.id} template={record.template} "
                f"retry={record.retry_count}"
            )
            # 终态 = sent(query_pushed_cards 的「说过」口径不变)· 留痕它是重试后才送达的
            _backfill_alert_history(
                record, "sent", f"delivered_by_retry · retry={record.retry_count}"
            )
            return "delivered"
        # 已被并发标了(几乎不可能 · max_instances=1)
        return "skipped_already_done"
    except FeishuPushFailedError as e:
        if _is_permanent_error(e):
            queue.mark_failed(record.id, f"permanent_during_retry · {e.root_cause}")
            updated = queue.get_by_id(record.id)
            if updated is not None:
                write_failed_record(updated, log_path)
            logger.error(
                f"feishu_retry · failed_permanent id={record.id} template={record.template} "
                f"err={e.root_cause}"
            )
            _backfill_alert_history(
                record, "failed_permanent", f"permanent_during_retry · {e.root_cause!s:.200}"
            )
            return "failed_permanent"
        # 瞬时错 · 计数 +1 · 等下次 daemon 触发再发
        new_count = queue.increment_retry(record.id, str(e))
        logger.info(
            f"feishu_retry · retried_transient id={record.id} template={record.template} "
            f"retry={new_count}/{config.daemon_max_retries}"
        )
        return "retried_transient"


def run_feishu_retry(
    *,
    config: FeishuConfigSchema | None = None,
    queue: UndeliveredQueue | None = None,
) -> dict[str, int]:
    """单轮 daemon 触发 · 处理 ≤DAEMON_MAX_PER_TICK 条 pending · 返回结果直方图"""
    if config is None:
        config = load_feishu_config()

    own_queue = queue is None
    q = queue if queue is not None else UndeliveredQueue(config.undelivered_db_path).connect()
    log_path = Path(config.undelivered_log_path)

    histogram: dict[str, int] = {
        "delivered": 0,
        "failed_window": 0,
        "failed_retries": 0,
        "failed_permanent": 0,
        "retried_transient": 0,
        "skipped_already_done": 0,
    }
    try:
        records = q.get_pending(limit=DAEMON_MAX_PER_TICK)
        if not records:
            return histogram
        for rec in records:
            try:
                result = _process_one(rec, q, config, log_path)
                histogram[result] = histogram.get(result, 0) + 1
            except Exception as e:  # noqa: BLE001 · daemon 兜底 · 单条失败不阻塞下一条
                logger.error(
                    f"feishu_retry · unexpected error id={rec.id} err={type(e).__name__}: {e}"
                )
        # 处理完一轮 · 若有任何失败 · 汇总日志
        total = sum(histogram.values())
        if total > 0:
            logger.info(f"feishu_retry · tick done · {histogram} (total={total})")
    finally:
        if own_queue:
            q.close()
    return histogram


@scheduled_job(
    trigger="interval",
    operation="feishu_retry",
    seconds=10,
    trading_day_only=False,
)
def job_feishu_retry() -> None:
    """scheduler 每 10 秒触发(Round 2 E3 daemon_interval_sec)"""
    run_feishu_retry()


__all__ = [
    "DAEMON_MAX_PER_TICK",
    "job_feishu_retry",
    "run_feishu_retry",
]
