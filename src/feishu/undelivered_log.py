"""undelivered.log 永久日志(A-8 阶段 3 · Round 2 E3)

用途:
- 10 分钟重试窗口超时 / 达 max_retries 后 · daemon worker 把消息写这里
- Session Opener(阶段 4)新对话启动时扫最近 24h · 提醒用户有 X 条未送达

格式:JSONL · append-only · 每行一条 dict
- id                · undelivered_messages.id
- idempotency_key   · 60s 窗口去重 key
- template          · A/B/C/D/E
- urgency           · urgent/normal/low
- title             · 卡片标题(供 Session Opener 直接展示)
- first_enqueued_at · 首次入队时间(ISO UTC)
- failed_at         · 标 failed 时间(ISO UTC)
- retry_count       · 实际重试次数
- last_error        · 末次错因

并发:
- daemon worker 单线程 append + os.fsync · 同进程不并发
- Session Opener 只读 · 解析 line-by-line · 单行 truncated 跳过 + warning

反偷懒:
- 写入失败 logger.error · 不允许静默吞错
- 读取失败 line-by-line 跳过坏行 · 总数返回 + warning 列出跳过数
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.feishu.cards import CardPayload
from src.feishu.queue import UndeliveredRecord

logger = get_logger("feishu")


def _record_to_log_dict(record: UndeliveredRecord) -> dict[str, Any]:
    """把 UndeliveredRecord 转成 jsonl 一行的 dict · 抽 title 出来便于 Session Opener 展示"""
    title: str
    try:
        payload = CardPayload.model_validate_json(record.payload_json)
        title = payload.title
    except Exception:  # noqa: BLE001 · 解析失败用占位 · 不阻塞写日志
        title = "<title parse failed>"
    return {
        "id": record.id,
        "idempotency_key": record.idempotency_key,
        "template": record.template,
        "urgency": record.urgency,
        "title": title,
        "first_enqueued_at": record.first_enqueued_at.astimezone(UTC).isoformat(),
        "failed_at": (record.failed_at.astimezone(UTC).isoformat() if record.failed_at else None),
        "retry_count": record.retry_count,
        "last_error": record.last_error,
        "alert_key": record.alert_key,  # W1-3 · 回放 / 对账 alert_history 用
    }


def write_failed_record(record: UndeliveredRecord, log_path: Path) -> None:
    """append 一行 jsonl + fsync 防崩溃丢日志

    路径父目录自动创建。写入失败 logger.error 但不 raise(不阻塞 daemon worker 继续处理下一条)。
    """
    log_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(_record_to_log_dict(record), ensure_ascii=False)
    try:
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
    except OSError as e:
        logger.error(
            f"undelivered_log · 写入失败 path={log_path} id={record.id} err={type(e).__name__}: {e}"
        )


def read_failed_since(log_path: Path, since: datetime) -> list[dict[str, Any]]:
    """读 since 之后的失败记录 · 按 failed_at 倒序

    单行 JSON 解析失败(truncated / 损坏)→ 跳过 + logger.warning · 不抛
    log_path 不存在 → 返回 []
    """
    if not log_path.exists():
        return []
    since_iso = since.astimezone(UTC).isoformat()
    parsed: list[dict[str, Any]] = []
    bad_lines = 0
    with log_path.open("r", encoding="utf-8") as f:
        for lineno, raw in enumerate(f, start=1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError as e:
                bad_lines += 1
                logger.warning(
                    f"undelivered_log · line {lineno} 解析失败(truncated?) skip · "
                    f"err={type(e).__name__}: {e}"
                )
                continue
            failed_at = obj.get("failed_at")
            if failed_at is None or failed_at < since_iso:
                continue
            parsed.append(obj)
    if bad_lines > 0:
        logger.warning(f"undelivered_log · 共跳过 {bad_lines} 行损坏 jsonl · path={log_path}")
    parsed.sort(key=lambda x: x.get("failed_at") or "", reverse=True)
    return parsed


__all__ = ["read_failed_since", "write_failed_record"]
