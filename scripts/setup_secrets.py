#!/usr/bin/env python
"""首次 / 增量交互式配置 Secrets(DEC-006 · Round 2 E4)

用法:
    uv run python scripts/setup_secrets.py                              # 缺什么补什么(幂等)
    uv run python scripts/setup_secrets.py --rewrite                    # 全部覆盖
    uv run python scripts/setup_secrets.py --rewrite --key pg_password  # 只覆盖指定 key

初版默认 entries:
- pg_password       PostgreSQL 主库密码(A-3 开始用)
- tushare_token     Tushare Pro Token(A-6 开始用)
- feishu_webhook    飞书 Bot Webhook URL(A-8 开始用)

未来增 key 直接改 config/secrets_config.yaml 或本文件的 DEFAULT_ENTRIES。
"""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

# 允许脚本直接运行
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.schemas.secrets_schema import (  # noqa: E402
    SecretEntrySchema,
    SecretsConfigSchema,
)
from src.core.exceptions import (  # noqa: E402
    ConfigSchemaError,
    SecretBackendError,
    SecretMissingError,
)
from src.core.secrets import (  # noqa: E402
    check_backend,
    get_secret,
    load_secrets_config,
    save_secrets_config,
    set_secret,
)

DEFAULT_ENTRIES: list[SecretEntrySchema] = [
    SecretEntrySchema(
        key="pg_password",
        description="PostgreSQL 主库密码(A-3 开始使用)",
        required=True,
    ),
    SecretEntrySchema(
        key="tushare_token",
        description="Tushare Pro Token(A-6 数据抓取使用)",
        required=False,
    ),
    # A-8.5 阶段 3 v2(2026-04-25 RFC 002 · DEC-021 v2 + DEC-040)·
    # 飞书企业自建应用三独立凭据(替代 v1 单 webhook URL · v1 凭感觉错已撤回 · 见 L-A8-99)
    SecretEntrySchema(
        key="feishu_app_id",
        description=(
            "飞书企业自建应用 App ID(开发者后台 · 凭据与基础信息)· "
            "格式 cli_xxxxxxxxxxxxxxxx · 跟 App Secret 配对"
        ),
        required=True,
    ),
    SecretEntrySchema(
        key="feishu_app_secret",
        description=(
            "飞书企业自建应用 App Secret(开发者后台 · 凭据与基础信息)· "
            "敏感凭据 · 32 位字符 · 用于 lark.Client.builder() 鉴权"
        ),
        required=True,
    ),
    SecretEntrySchema(
        key="feishu_receive_id",
        description=(
            "飞书消息接收人 ID(默认用户自己的 open_id · ou_xxxxxxxxxxxxxxxxxxxxxxxxxxx)· "
            "通过 open-apis 通讯录或用户个人主页获取"
        ),
        required=True,
    ),
    SecretEntrySchema(
        key="fred_api_key",
        description="FRED API Key(macro-mcp 使用 · 免费注册 https://fred.stlouisfed.org/)",
        required=False,
    ),
    # DEC-058 钦定(2026-05-07)· 商品期货扩展 2 国际联动数据源
    SecretEntrySchema(
        key="usda_nass_api_key",
        description=(
            "USDA NASS Quick Stats API Key(usda-nass-mcp 使用 · 免费 Email 注册 "
            "https://quickstats.nass.usda.gov/api · DEC-058 钦定)"
        ),
        required=False,
    ),
    SecretEntrySchema(
        key="eia_api_key",
        description=(
            "EIA Open Data API Key(eia-mcp 使用 · 免费 Email 注册 "
            "https://www.eia.gov/opendata/register.php · DEC-058 钦定)"
        ),
        required=False,
    ),
]


def _current_user() -> str:
    try:
        return os.getlogin()
    except OSError:
        return getpass.getuser()


def _load_or_init_config() -> SecretsConfigSchema:
    try:
        return load_secrets_config()
    except ConfigSchemaError:
        cfg = SecretsConfigSchema(
            service_name="china-invest",
            backend="keyring",
            bound_user=_current_user(),
            entries=DEFAULT_ENTRIES,
        )
        save_secrets_config(cfg)
        print(f"[初始化] 创建 config/secrets_config.yaml · 绑定用户 {cfg.bound_user}")
        return cfg


def _prompt_password(key: str, description: str) -> str:
    print(f"\n请输入 · {key}")
    print(f"  说明:{description}")
    while True:
        val = getpass.getpass("  密码(输入不回显): ")
        if not val:
            print("  [ERR] 不允许空,重新输入")
            continue
        confirm = getpass.getpass("  再输一次确认: ")
        if val != confirm:
            print("  [ERR] 两次不一致,重新输入")
            continue
        return val


def _parse_target_key(argv: list[str]) -> tuple[str | None, int]:
    """解析 --key KEY 参数 · 返回 (target_key, exit_code_if_error)"""
    if "--key" not in argv:
        return None, 0
    idx = argv.index("--key")
    if idx + 1 >= len(argv):
        print("[错误] --key 需要指定 key 名(如:--key pg_password)")
        return None, 2
    return argv[idx + 1], 0


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    rewrite = "--rewrite" in argv
    target_key, exit_code = _parse_target_key(argv)
    if exit_code != 0:
        return exit_code

    print("=" * 60)
    print("china-invest · Secrets 首次 / 增量配置")
    print("=" * 60)

    print("\n[1/3] 检查 keyring backend 可用性...")
    try:
        check_backend()
    except SecretBackendError as e:
        print(f"  [ERR] {e}")
        return 1
    print("  [OK] keyring backend 可用")

    print("\n[2/3] 加载 / 初始化 secrets 配置...")
    cfg = _load_or_init_config()
    print(f"  [OK] service={cfg.service_name} backend={cfg.backend} bound_user={cfg.bound_user}")
    print(f"  配置条目数:{len(cfg.entries)}")

    if target_key is not None:
        known_keys = [e.key for e in cfg.entries]
        if target_key not in known_keys:
            print(f"\n[错误] --key {target_key} 不在已配置 entries 中")
            print(f"  已知 key:{', '.join(known_keys)}")
            return 3
        print(f"\n[过滤] 仅处理 --key {target_key}")

    print("\n[3/3] 写入密钥(幂等 · 已存在自动跳过,--rewrite 强制覆盖)...")
    touched = 0
    for entry in cfg.entries:
        if target_key is not None and entry.key != target_key:
            continue

        already = False
        try:
            _ = get_secret(entry.key, service=cfg.service_name)
            already = True
        except SecretMissingError:
            already = False

        if already and not rewrite:
            print(f"  [跳过] {entry.key} 已配置(--rewrite 可强制重配)")
            continue

        action = "覆盖" if already else "新建"
        print(f"  [{action}] {entry.key}")
        val = _prompt_password(entry.key, entry.description)
        set_secret(entry.key, val, service=cfg.service_name)
        touched += 1
        print(f"  [OK] 已写入 {entry.key}")

    print("\n" + "=" * 60)
    print(f"完成 · 本次写入 {touched} 条")
    print(
        "验证:uv run python -c "
        "\"from src.core.secrets import get_secret; print(get_secret('pg_password'))\""
    )
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
