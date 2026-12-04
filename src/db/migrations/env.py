"""Alembic env.py · A 股 AI 投资决策系统(A-3 · DEC-010 / DEC-012)

动态配置:
- 从 keyring 读 pg_password(A-2 src.core.secrets · Round 2 E4)
- 环境变量切换主 / 测试库:
    CHINA_INVEST_DB_NAME=china_invest       → 主库(默认)
    CHINA_INVEST_DB_NAME=china_invest_test  → 主检出的测试库(工作树各有 china_invest_test_<8 位十六进制> ·
                                              pytest 自动指定 · 手迁本工作树的库用 scripts/test_db_admin.py ensure)
- psycopg3 dialect:postgresql+psycopg://
- 业务用户 china_invest(非 postgres superuser · DEC-010 最小权限)

反偷懒:
- 禁 alembic.ini 里静态 sqlalchemy.url(密码会进 git);本文件运行时动态覆盖
- 禁 os.environ 读密码
- target_metadata = None · 本项目所有 migration 手写,不 autogenerate
"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# allow `from src.core.secrets import get_secret`
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from src.core.secrets import get_secret  # noqa: E402
from src.db.db_safety import (  # noqa: E402
    assert_migration_target_allowed,
    db_name_from_env,
    guard_not_prod_during_pytest,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = None

DB_HOST = os.environ.get("CHINA_INVEST_DB_HOST", "127.0.0.1")
DB_PORT = os.environ.get("CHINA_INVEST_DB_PORT", "5432")
DB_USER = os.environ.get("CHINA_INVEST_DB_USER", "china_invest")
#: 库名走唯一读口(AUDIT-2026-10-29 A20 · 新名优先 · 旧名 `PG_DB` 兼容 · alembic 每次新进程 ⇒ 无新旧混跑)
DB_NAME = db_name_from_env()


def _alembic_command_name() -> str | None:
    """从 alembic cmd_opts 取被调命令名(upgrade/downgrade/current/...)。

    CLI 调用:config.cmd_opts.cmd = (fn, positional, kwargs) → fn.__name__。
    programmatic(command.upgrade(cfg) · 集成测试用):cmd_opts is None → 返 None
    (db_safety fail-safe 按变更类处理 · 但测试库不触发 prod 拦截)。
    """
    try:
        cmd_opts = getattr(config, "cmd_opts", None)
        cmd = getattr(cmd_opts, "cmd", None) if cmd_opts is not None else None
        if isinstance(cmd, tuple) and cmd:
            return getattr(cmd[0], "__name__", None)
        return getattr(cmd, "__name__", None)
    except Exception:  # noqa: BLE001 · 取不到命令名不阻断 · fail-safe 由 db_safety 决定
        return None


def _build_url() -> str:
    # ⚠️ DEC-132 Phase A 防呆(2026-06-15)· 对生产库变更类迁移无 opt-in 则硬 raise
    # 详见 src/db/db_safety.py + docs/decisions/DEC-132-*.md §A
    assert_migration_target_allowed(DB_NAME, command_name=_alembic_command_name())
    # 测试期(pytest 进程内 programmatic 迁移 · conftest 建库拉起的 alembic 子进程)只许测试库形态的库名
    # (2026-11-12 · 生产运行时 inert)
    guard_not_prod_during_pytest(DB_NAME)
    pw = get_secret("pg_password")
    return f"postgresql+psycopg://{DB_USER}:{pw}@{DB_HOST}:{DB_PORT}/{DB_NAME}"


def run_migrations_offline() -> None:
    """Offline mode · 不连 DB,生成 SQL 脚本"""
    url = _build_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Online mode · 连 DB 真实迁移"""
    config.set_main_option("sqlalchemy.url", _build_url())
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
