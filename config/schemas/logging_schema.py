"""logging.yaml 的 pydantic schema(DEC-006 / DEC-007 / Round 2 E4)"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
#: 🪦 2026-10-29(AUDIT A16)删 `hook` / `skill` / `error`:全仓零写方,ERROR 级只落 errors.db(全局 sink)
LoggerName = Literal[
    "fetch",
    "rule_engine",
    "mcp",
    "feishu",
    "audit",
    "db",
]


class LoggerSchema(BaseModel):
    """单个 logger 的配置"""

    name: LoggerName
    level: LogLevel = "INFO"
    retention_days: int = Field(default=90, ge=1, le=3650)
    rotation: str = "00:00"  # 每天零点切分
    compression: str | None = "gz"
    enqueue: bool = True


class LoggingConfigSchema(BaseModel):
    """config/logging.yaml 顶层 schema"""

    logs_dir: str = "logs"
    # ⚠️ 2026-08-10 删 archive_dir:真核 src/ **零读方**、`logs/archive` 目录也不存在
    # ⇒ 配了三个月没有任何东西读它。留着只会让人以为「有归档功能」。
    # 日志清理真正在做的是 `job_prune_dup_logs`(每天 03:30 · 删有完好 gz 的双存 .log)。
    errors_db_path: str = "data/errors.db"
    mask_keywords: list[str] = Field(
        default_factory=lambda: [
            "password",
            "token",
            "webhook",
            "api_key",
            "secret",
            "credential",
        ]
    )
    loggers: list[LoggerSchema]

    @field_validator("loggers")
    @classmethod
    def _must_have_all_required(cls, v: list[LoggerSchema]) -> list[LoggerSchema]:
        names = {logger.name for logger in v}
        expected = {
            "fetch",
            "rule_engine",
            "mcp",
            "feishu",
            "audit",
            "db",
        }
        missing = expected - names
        if missing:
            raise ValueError(f"缺少必需 logger:{sorted(missing)}")
        return v


__all__ = ["LoggingConfigSchema", "LoggerSchema", "LogLevel", "LoggerName"]
