"""undelivered_messages SQLite 队列(A-8 阶段 2 · Round 2 E3)

Round 2 E3 钦定本地 SQLite 队列 + 10 分钟重试 · 不破坏单通道哲学(Round 1 C1)。

设计:
- WAL 模式 + 10s 锁超时(沿用 src/core/errors_db.py 范式)
- 同进程多实例 OK · 跨进程并发(daemon worker × 主线程 push)用乐观锁
- idempotency_key UNIQUE INDEX · 60s 窗口内同消息只入队一次
- 状态机:pending → delivered(成功)/ failed(超时 10min)· 不可逆向
- payload_json 存 CardPayload model_dump_json() · daemon worker 解析重发

API:
- enqueue(payload, idempotency_key, last_error) → row id 或 None(去重命中)
- get_pending(limit=10) → 按 first_enqueued_at 升序
- mark_delivered(id) · mark_failed(id, last_error) · increment_retry(id, last_error)
- count(status) · query_failed_since(datetime)(给 Session Opener)
- purge_delivered_older_than(days=7)(防 db 膨胀)

并发约束:
- mark_* / increment_retry 用 `WHERE id=? AND status='pending'` 乐观锁
- 状态从 pending → delivered/failed 后 retry_count 不再变(daemon 跳过)

反偷懒:
- enqueue 必须传 last_error · 即使首次入队也要标"首次失败错因" · 调用方禁止省略
- payload_json 用 CardPayload.model_dump_json() · 不允许塞任意 dict
"""

from __future__ import annotations

import contextlib
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict

from src.feishu.cards import CardPayload

SCHEMA_VERSION = "v1"
LOCK_TIMEOUT_SEC = 10.0

UndeliveredStatus = Literal["pending", "delivered", "failed"]


class UndeliveredRecord(BaseModel):
    """undelivered_messages 单行记录"""

    model_config = ConfigDict(frozen=True)

    id: int
    idempotency_key: str
    template: str
    urgency: str
    payload_json: str
    status: UndeliveredStatus
    retry_count: int
    first_enqueued_at: datetime
    last_attempted_at: datetime | None
    delivered_at: datetime | None
    failed_at: datetime | None
    last_error: str | None
    #: W1-3(2026-09-11 · AUDIT-2026-09-11 N1):这张卡在 `alert_history` 里的身份 ——
    #: 没有它,daemon 的 delivered / failed_* 终态回写不到台账,`query_pushed_cards` 对超窗卡撒谎
    #: (09-11 14:01 两张「数据源全挂」P0 卡台账 `sent`,实为 window_expired)。旧行 NULL。
    alert_key: str | None = None

    def to_payload(self) -> CardPayload:
        """payload_json → CardPayload(daemon worker 重发用)"""
        return CardPayload.model_validate_json(self.payload_json)


def _row_to_record(row: sqlite3.Row) -> UndeliveredRecord:
    return UndeliveredRecord(
        id=int(row["id"]),
        idempotency_key=str(row["idempotency_key"]),
        template=str(row["template"]),
        urgency=str(row["urgency"]),
        payload_json=str(row["payload_json"]),
        status=str(row["status"]),  # type: ignore[arg-type]
        retry_count=int(row["retry_count"]),
        first_enqueued_at=datetime.fromisoformat(row["first_enqueued_at"]),
        last_attempted_at=(
            datetime.fromisoformat(row["last_attempted_at"]) if row["last_attempted_at"] else None
        ),
        delivered_at=(datetime.fromisoformat(row["delivered_at"]) if row["delivered_at"] else None),
        failed_at=(datetime.fromisoformat(row["failed_at"]) if row["failed_at"] else None),
        last_error=row["last_error"],
        alert_key=_row_get(row, "alert_key"),
    )


def _row_get(row: sqlite3.Row, col: str) -> str | None:
    """取可选列(W1-3 `alert_key` · 旧库刚连上还没 ALTER 时缺列)· sqlite3.Row 缺列抛 IndexError."""
    try:
        v = row[col]
    except (IndexError, KeyError):
        return None
    return None if v is None else str(v)


class UndeliveredQueue:
    """undelivered_messages 队列(WAL · 同进程多实例 OK · 跨线程并发用乐观锁)"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> Self:
        if self._conn is not None:
            return self
        self._conn = sqlite3.connect(
            self.path,
            timeout=LOCK_TIMEOUT_SEC,
            isolation_level=None,  # autocommit
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=10000")
        self._ensure_schema()
        return self

    def _ensure_schema(self) -> None:
        assert self._conn is not None
        c = self._conn
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS undelivered_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                idempotency_key TEXT NOT NULL UNIQUE,
                template TEXT NOT NULL,
                urgency TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL,
                retry_count INTEGER NOT NULL DEFAULT 0,
                first_enqueued_at TEXT NOT NULL,
                last_attempted_at TEXT,
                delivered_at TEXT,
                failed_at TEXT,
                last_error TEXT,
                reviewed_at TEXT,
                review_note TEXT,
                alert_key TEXT
            )
            """
        )
        # 2026-08-15(阶段 0 C 收尾)· 存量库补列 —— `CREATE TABLE IF NOT EXISTS` 对已存在的表
        # 不会加列,而这个 SQLite 文件已经跑了几个月。SQLite 没有 `ADD COLUMN IF NOT EXISTS`,
        # 故用 try 吞 duplicate。
        # W1-3(2026-09-11)· `alert_key TEXT`:同款 try 吞 duplicate(存量库补列)
        for _col in ("reviewed_at TEXT", "review_note TEXT", "alert_key TEXT"):
            with contextlib.suppress(sqlite3.OperationalError):  # 列已存在 · 幂等
                c.execute(f"ALTER TABLE undelivered_messages ADD COLUMN {_col}")  # noqa: S608
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_status_first_enqueued "
            "ON undelivered_messages(status, first_enqueued_at)"
        )
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        c.execute(
            "INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)",
            ("schema_version", SCHEMA_VERSION),
        )

    def enqueue(
        self,
        payload: CardPayload,
        idempotency_key: str,
        last_error: str,
        *,
        alert_key: str | None = None,
    ) -> int | None:
        """入队 · idempotency_key 已存在(任何状态)→ 返回 None(去重命中)

        last_error 必填 · 入队即意味着首次推送已失败 · 不允许省略首次错因
        反偷懒:enqueue 调用方必须能讲清"为什么入队"
        alert_key(W1-3):这张卡在 `alert_history` 的身份 · daemon 终态回写靠它;不传 = 回写不到
        """
        if not last_error or not last_error.strip():
            raise ValueError("enqueue last_error 必填非空 · 入队即首次推送失败 · 必须记录错因")
        if self._conn is None:
            self.connect()
        assert self._conn is not None

        # 先查去重(同 idempotency_key 任何状态都跳过)
        existing = self._conn.execute(
            "SELECT id, status FROM undelivered_messages WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if existing is not None:
            return None

        now = datetime.now(UTC).isoformat()
        cur = self._conn.execute(
            """
            INSERT INTO undelivered_messages
                (idempotency_key, template, urgency, payload_json, status,
                 retry_count, first_enqueued_at, last_attempted_at, last_error, alert_key)
            VALUES (?, ?, ?, ?, 'pending', 0, ?, ?, ?, ?)
            """,
            (
                idempotency_key,
                payload.template,
                payload.urgency,
                payload.model_dump_json(),
                now,
                now,
                last_error,
                alert_key,
            ),
        )
        rowid = cur.lastrowid
        assert rowid is not None
        return rowid

    def get_pending(self, *, limit: int = 10) -> list[UndeliveredRecord]:
        """取 pending 消息 · 按 first_enqueued_at 升序(老的先发)"""
        if limit < 1 or limit > 100:
            raise ValueError(f"limit 必须 1-100 · 当前 {limit} · 防一次拉全表")
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        rows = self._conn.execute(
            """
            SELECT * FROM undelivered_messages
            WHERE status = 'pending'
            ORDER BY first_enqueued_at ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_row_to_record(r) for r in rows]

    def mark_delivered(self, message_id: int) -> bool:
        """标 delivered · 乐观锁 WHERE status='pending' · 返回是否真的更新了"""
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        now = datetime.now(UTC).isoformat()
        cur = self._conn.execute(
            """
            UPDATE undelivered_messages
            SET status = 'delivered', delivered_at = ?, last_attempted_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (now, now, message_id),
        )
        return cur.rowcount > 0

    def mark_failed(self, message_id: int, last_error: str) -> bool:
        """标 failed(达 max_retries 后)· 乐观锁"""
        if not last_error or not last_error.strip():
            raise ValueError("mark_failed last_error 必填非空")
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        now = datetime.now(UTC).isoformat()
        cur = self._conn.execute(
            """
            UPDATE undelivered_messages
            SET status = 'failed', failed_at = ?, last_attempted_at = ?, last_error = ?
            WHERE id = ? AND status = 'pending'
            """,
            (now, now, last_error, message_id),
        )
        return cur.rowcount > 0

    def increment_retry(self, message_id: int, last_error: str) -> int:
        """重试一次 · 返回新 retry_count(只对 pending 生效)· 0 表示行不存在或已结束"""
        if not last_error or not last_error.strip():
            raise ValueError("increment_retry last_error 必填非空")
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        now = datetime.now(UTC).isoformat()
        cur = self._conn.execute(
            """
            UPDATE undelivered_messages
            SET retry_count = retry_count + 1,
                last_attempted_at = ?,
                last_error = ?
            WHERE id = ? AND status = 'pending'
            """,
            (now, last_error, message_id),
        )
        if cur.rowcount == 0:
            return 0
        row = self._conn.execute(
            "SELECT retry_count FROM undelivered_messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        return int(row["retry_count"]) if row else 0

    def count(self, *, status: UndeliveredStatus | None = None) -> int:
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        if status is None:
            row = self._conn.execute("SELECT COUNT(*) AS c FROM undelivered_messages").fetchone()
        else:
            row = self._conn.execute(
                "SELECT COUNT(*) AS c FROM undelivered_messages WHERE status = ?",
                (status,),
            ).fetchone()
        return int(row["c"])

    def query_failed_since(self, since: datetime) -> list[UndeliveredRecord]:
        """Session Opener 用 · 取 since 之后状态 failed 的记录(永久未送达)"""
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        rows = self._conn.execute(
            """
            SELECT * FROM undelivered_messages
            WHERE status = 'failed' AND failed_at >= ?
            ORDER BY failed_at DESC
            """,
            (since.astimezone(UTC).isoformat(),),
        ).fetchall()
        return [_row_to_record(r) for r in rows]

    def purge_delivered_older_than(self, *, days: int = 7) -> int:
        """清掉 days 天前 status=delivered 的旧记录 · 防 db 膨胀 · 返回删除数"""
        if days < 1:
            raise ValueError("days 必须 ≥1")
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        cutoff = datetime.now(UTC).timestamp() - days * 86400
        cutoff_iso = datetime.fromtimestamp(cutoff, UTC).isoformat()
        cur = self._conn.execute(
            "DELETE FROM undelivered_messages WHERE status = 'delivered' AND delivered_at < ?",
            (cutoff_iso,),
        )
        return cur.rowcount

    def get_by_id(self, message_id: int) -> UndeliveredRecord | None:
        """测试 + Session Opener 用"""
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        row = self._conn.execute(
            "SELECT * FROM undelivered_messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        return _row_to_record(row) if row else None

    def schema_version(self) -> str:
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        row = self._conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        return str(row["value"]) if row else "unknown"

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> Self:
        return self.connect()

    def __exit__(self, *args: object) -> None:
        self.close()


__all__ = [
    "LOCK_TIMEOUT_SEC",
    "SCHEMA_VERSION",
    "UndeliveredQueue",
    "UndeliveredRecord",
    "UndeliveredStatus",
]
