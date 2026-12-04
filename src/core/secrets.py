"""Secrets 封装(DEC-006 / Round 2 E4 · keyring backend)

反偷懒:
- 禁硬编码密钥:全仓密钥走 keyring(本模块)· 不留明文(历史 audit_no_hardcoded_secrets.sh 已废)
- 禁明文 .env
- bound_user 绑定 os.getlogin(),换账户即时报错,不拖到解密

keyring 行为:
- Windows 下底层调 Credential Manager(本质 DPAPI)
- Mac 下调 Keychain
- Linux 下调 SecretService / kwallet
跨平台代码不改,换机只需重跑 scripts/setup_secrets.py
"""

from __future__ import annotations

import getpass
import os
from pathlib import Path

import keyring
import keyring.errors
import yaml

from config.schemas.secrets_schema import SecretsConfigSchema
from src.core.exceptions import (
    ConfigSchemaError,
    SecretBackendError,
    SecretMissingError,
)

DEFAULT_CONFIG_PATH = "config/secrets_config.yaml"
HEALTHCHECK_SERVICE = "china-invest-healthcheck"


def _current_user() -> str:
    try:
        return os.getlogin()
    except OSError:
        # CI / 无 tty 场景
        return getpass.getuser()


def load_secrets_config(
    path: str | Path = DEFAULT_CONFIG_PATH,
) -> SecretsConfigSchema:
    p = Path(path)
    if not p.exists():
        raise ConfigSchemaError(
            component="secrets",
            operation=f"load_config({p})",
            root_cause=f"{p} 不存在 · 请先跑 scripts/setup_secrets.py",
        )
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        return SecretsConfigSchema(**data)
    except Exception as e:
        raise ConfigSchemaError(
            component="secrets",
            operation=f"load_config({p})",
            root_cause=str(e),
        ) from e


def save_secrets_config(cfg: SecretsConfigSchema, path: str | Path = DEFAULT_CONFIG_PATH) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        yaml.safe_dump(cfg.model_dump(), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def _service_name(explicit: str | None) -> str:
    if explicit is not None:
        return explicit
    try:
        return load_secrets_config().service_name
    except ConfigSchemaError:
        return "china-invest"


def check_backend() -> None:
    """健康检查 · 试写读删一个 probe"""
    try:
        keyring.set_password(HEALTHCHECK_SERVICE, "_probe", "probe_value")
        got = keyring.get_password(HEALTHCHECK_SERVICE, "_probe")
        if got != "probe_value":
            raise RuntimeError(f"probe 读回不一致:{got!r}")
        keyring.delete_password(HEALTHCHECK_SERVICE, "_probe")
    except Exception as e:
        raise SecretBackendError(
            component="secrets",
            operation="check_backend",
            root_cause=(
                f"{type(keyring.get_keyring()).__name__} 不可用:{e}"
                f" · Windows 用户请检查『凭据管理』服务是否启动"
            ),
        ) from e


def check_bound_user(cfg: SecretsConfigSchema) -> None:
    """Windows 凭据管理按用户隔离 · 换账户即时报错"""
    current = _current_user()
    if cfg.bound_user is not None and cfg.bound_user != current:
        raise SecretBackendError(
            component="secrets",
            operation="check_bound_user",
            root_cause=(
                f"当前用户 {current!r} 与配置绑定用户 {cfg.bound_user!r} 不符 · "
                f"Windows 凭据按用户隔离 · 请重跑 scripts/setup_secrets.py"
            ),
        )


def set_secret(key: str, value: str, *, service: str | None = None) -> None:
    svc = _service_name(service)
    try:
        keyring.set_password(svc, key, value)
    except keyring.errors.KeyringError as e:
        raise SecretBackendError(
            component="secrets",
            operation=f"set_secret({key})",
            root_cause=str(e),
        ) from e


def get_secret(key: str, *, service: str | None = None) -> str:
    svc = _service_name(service)
    try:
        val = keyring.get_password(svc, key)
    except keyring.errors.KeyringError as e:
        raise SecretBackendError(
            component="secrets",
            operation=f"get_secret({key})",
            root_cause=str(e),
        ) from e
    if val is None:
        raise SecretMissingError(
            component="secrets",
            operation=f"get_secret({key})",
            root_cause=(f"service={svc} key={key} 未找到 · 请跑 scripts/setup_secrets.py"),
        )
    return val


def delete_secret(key: str, *, service: str | None = None) -> None:
    svc = _service_name(service)
    try:
        keyring.delete_password(svc, key)
    except keyring.errors.PasswordDeleteError as e:
        raise SecretMissingError(
            component="secrets",
            operation=f"delete_secret({key})",
            root_cause=str(e),
        ) from e
    except keyring.errors.KeyringError as e:
        raise SecretBackendError(
            component="secrets",
            operation=f"delete_secret({key})",
            root_cause=str(e),
        ) from e


def list_configured_keys(
    cfg: SecretsConfigSchema | None = None,
) -> list[str]:
    if cfg is None:
        cfg = load_secrets_config()
    configured = []
    for entry in cfg.entries:
        try:
            if keyring.get_password(cfg.service_name, entry.key) is not None:
                configured.append(entry.key)
        except keyring.errors.KeyringError:
            pass
    return configured


__all__ = [
    "set_secret",
    "get_secret",
    "delete_secret",
    "load_secrets_config",
    "save_secrets_config",
    "check_backend",
    "check_bound_user",
    "list_configured_keys",
    "DEFAULT_CONFIG_PATH",
]
