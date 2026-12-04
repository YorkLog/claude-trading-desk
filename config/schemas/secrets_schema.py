"""secrets 配置 schema(Round 2 E4 · keyring backend)"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SecretBackend = Literal["keyring"]


class SecretEntrySchema(BaseModel):
    """Secrets 仓库中单个 entry 的元数据(不含密码本身)"""

    key: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=200)
    required: bool = True


class SecretsConfigSchema(BaseModel):
    """config/secrets_config.yaml 顶层 schema"""

    service_name: str = "china-invest"  # keyring service namespace
    backend: SecretBackend = "keyring"
    bound_user: str | None = None  # os.getlogin() 绑定,迁移提醒
    entries: list[SecretEntrySchema]


__all__ = ["SecretsConfigSchema", "SecretEntrySchema", "SecretBackend"]
