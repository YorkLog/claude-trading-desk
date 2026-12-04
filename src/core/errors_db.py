"""errors.db · ERROR / CRITICAL 级日志的 SQLite 索引(DEC-007 / Round 2 E4)

反偷懒:
- insert 必须走 ErrorRecord pydantic model,8 字段齐全(缺字段 pydantic 校验失败)
- function / traceback / context_json 允许 None,但必须显式传 None,不得省略

并发:WAL 模式 + 10 秒锁超时(Plan 问 3 #2)
升级:独立 meta 表 schema_version,不走 Alembic 避免与 A-3 PG 混(Plan 问 3 #9)
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "v1"
LOCK_TIMEOUT_SEC = 10.0

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class ErrorRecord(BaseModel):
    """errors 表一行(反偷懒 · 8 字段齐全)"""

    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    logger: str = Field(min_length=1, max_length=64)
    level: LogLevel
    module: str = Field(min_length=1, max_length=200)
    function: str | None
    message: str = Field(min_length=1)
    traceback: str | None
    context_json: str | None


class ErrorsDB:
    """errors.db 访问层(同一进程可多实例,底层共享 SQLite 文件)"""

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
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._ensure_schema()
        return self

    def _ensure_schema(self) -> None:
        assert self._conn is not None
        c = self._conn
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS errors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                logger TEXT NOT NULL,
                level TEXT NOT NULL,
                module TEXT NOT NULL,
                function TEXT,
                message TEXT NOT NULL,
                traceback TEXT,
                context_json TEXT
            )
            """
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_errors_timestamp ON errors(timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_errors_logger ON errors(logger)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_errors_level ON errors(level)")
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

    def insert(self, record: ErrorRecord) -> int:
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        cur = self._conn.execute(
            """
            INSERT INTO errors
                (timestamp, logger, level, module, function, message, traceback, context_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.timestamp.astimezone(UTC).isoformat(),
                record.logger,
                record.level,
                record.module,
                record.function,
                record.message,
                record.traceback,
                record.context_json,
            ),
        )
        rowid = cur.lastrowid
        assert rowid is not None
        return rowid

    def count(self, *, level: LogLevel | None = None, logger: str | None = None) -> int:
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        sql = "SELECT COUNT(*) FROM errors WHERE 1=1"
        params: list[object] = []
        if level is not None:
            sql += " AND level = ?"
            params.append(level)
        if logger is not None:
            sql += " AND logger = ?"
            params.append(logger)
        row = self._conn.execute(sql, params).fetchone()
        return int(row[0])

    def query(
        self,
        *,
        level: LogLevel | None = None,
        logger: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[sqlite3.Row]:
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        self._conn.row_factory = sqlite3.Row
        sql = "SELECT * FROM errors WHERE 1=1"
        params: list[object] = []
        if level is not None:
            sql += " AND level = ?"
            params.append(level)
        if logger is not None:
            sql += " AND logger = ?"
            params.append(logger)
        if since is not None:
            sql += " AND timestamp >= ?"
            params.append(since.astimezone(UTC).isoformat())
        sql += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)
        return list(self._conn.execute(sql, params).fetchall())

    def explain_query_plan(self, sql: str, params: tuple[object, ...] = ()) -> list[str]:
        """验证索引生效(Plan 问 6 质量门)"""
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        rows = self._conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
        return [str(row) for row in rows]

    def schema_version(self) -> str:
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        row = self._conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        return str(row[0]) if row else "unknown"

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> Self:
        return self.connect()

    def __exit__(self, *args: object) -> None:
        self.close()


__all__ = ["ErrorsDB", "ErrorRecord", "LogLevel", "SCHEMA_VERSION"]
