"""PG 连接池 + 事务装饰器(A-3 · DEC-010 · Round 2 E4)

反偷懒约束:
- @transactional 的 operation 参数必填(不填 ValueError)· 审计要标识业务
- 禁裸 cursor.execute · 走 db_session 上下文管理器
- SERIALIZABLE / REPEATABLE READ 走装饰器参数(写死在调用方,不允许运行时切)
- 密码从 keyring 读 · 禁 os.environ / .env
- DB 错误统一包装成 DatabaseError / TransactionError(src.core.exceptions)

隔离级别(DEC-010):
- READ COMMITTED · 默认(PG 默认 · 读多写少性能)
- REPEATABLE READ · Action 表 T+N 回填(防中途数据变)
- SERIALIZABLE   · 决策档案 / All-in / 强制中断 Hook 触发(最严)

环境变量(默认 · 集成测试可覆盖):
- CHINA_INVEST_DB_HOST  (default 127.0.0.1)
- CHINA_INVEST_DB_PORT  (default 5432)
- CHINA_INVEST_DB_USER  (default china_invest)
- CHINA_INVEST_DB_NAME  (default china_invest · 测试由 conftest 指定 `db_safety.resolve_test_db_name()` · 旧名 PG_DB 兼容读 · 只经 `db_safety.db_name_from_env` 读)
- CHINA_INVEST_POOL_MIN (default 2)
- CHINA_INVEST_POOL_MAX (default 10)
"""

from __future__ import annotations

import functools
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Concatenate, Literal, ParamSpec, TypeVar

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from src.core.exceptions import DatabaseError, TransactionError
from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.db import db_safety as _dbs
from src.db.db_safety import guard_not_prod_during_pytest

logger = get_logger("db")

IsolationLevel = Literal["READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"]

ACQUIRE_TIMEOUT_SEC = 30.0

_ISO_MAP: dict[IsolationLevel, psycopg.IsolationLevel] = {
    "READ COMMITTED": psycopg.IsolationLevel.READ_COMMITTED,
    "REPEATABLE READ": psycopg.IsolationLevel.REPEATABLE_READ,
    "SERIALIZABLE": psycopg.IsolationLevel.SERIALIZABLE,
}

_pool: ConnectionPool | None = None


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _db_name() -> str:
    """库名 = `db_safety.db_name_from_env`(AUDIT-2026-10-29 A20 唯一读口 · 新名优先 · 旧名 `PG_DB` 兼容).

    🔴 新旧混跑(铁律 40.1 · 独立评审 2026-10-29 #7):MCP 进程启动时可能已载入没有这个读口的旧 `db_safety`,
    而本模块常在第一次 `db_session` 时才被惰性 import ⇒ 不许 `from src.db.db_safety import db_name_from_env`
    (ImportError 会让该进程所有 `db_session` 断到重启)。旧版在场 ⇒ 生产库(长驻生产进程本来就连它;测试进程永远是新代码)。
    """
    reader = getattr(_dbs, "db_name_from_env", None)
    return reader() if reader is not None else _dbs.PROD_DB_NAME


def _build_conninfo() -> str:
    host = _env("CHINA_INVEST_DB_HOST", "127.0.0.1")
    port = _env("CHINA_INVEST_DB_PORT", "5432")
    user = _env("CHINA_INVEST_DB_USER", "china_invest")
    dbname = _db_name()
    # ⚠️ DEC-132 Phase A 防呆(2026-06-15)· pytest 运行期拒连生产库(防误连污染单一真相)
    # 生产运行时不设 CHINA_INVEST_PYTEST_RUN → inert · 详见 src/db/db_safety.py
    guard_not_prod_during_pytest(dbname)
    pw = get_secret("pg_password")
    return f"host={host} port={port} dbname={dbname} user={user} password={pw}"


def get_pool() -> ConnectionPool:
    """单例 ConnectionPool · 首次调用创建"""
    global _pool
    if _pool is None:
        min_size = int(_env("CHINA_INVEST_POOL_MIN", "2"))
        max_size = int(_env("CHINA_INVEST_POOL_MAX", "10"))
        dbname = _db_name()
        _pool = ConnectionPool(
            conninfo=_build_conninfo(),
            min_size=min_size,
            max_size=max_size,
            open=True,
            kwargs={"row_factory": dict_row},
        )
        # DEBUG(审计 A9 · 2026-10-29):每个脚本建池都打一行 INFO,109 个会话手加 `grep -v` 过滤 —— 它不是事件,是噪声
        logger.debug(f"PG pool created db={dbname} min={min_size} max={max_size}")
    return _pool


def close_pool() -> None:
    """关闭 pool(测试 teardown · 切库时必须先关再重建)"""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
        logger.debug("PG pool closed")


@contextmanager
def db_session(
    isolation: IsolationLevel = "READ COMMITTED",
) -> Iterator[psycopg.Connection[Any]]:
    """取连接 + 设隔离级别 + 自动 commit / rollback

    用法:
        with db_session() as conn:
            conn.execute("SELECT 1")

        with db_session(isolation="SERIALIZABLE") as conn:
            conn.execute("INSERT ...")

    注:psycopg3 pool.connection() 自带事务管理 · 退出 commit/rollback。
    """
    pool = get_pool()
    try:
        with pool.connection(timeout=ACQUIRE_TIMEOUT_SEC) as conn:
            conn.isolation_level = _ISO_MAP[isolation]
            yield conn
    except PoolTimeout as e:
        raise DatabaseError(
            component="db/pool",
            operation="acquire",
            root_cause=(f"pool exhausted (timeout {ACQUIRE_TIMEOUT_SEC}s): {e}"),
        ) from e


P = ParamSpec("P")
R = TypeVar("R")


def transactional(
    *,
    operation: str,
    level: IsolationLevel = "READ COMMITTED",
    retries: int = 3,
    retry_backoff_sec: float = 0.1,
) -> Callable[
    [Callable[Concatenate[psycopg.Connection[Any], P], R]],
    Callable[P, R],
]:
    """装饰器:把函数包进事务(commit / rollback / SERIALIZABLE retry)

    参数:
        operation          业务操作名 · **必填** · 反偷懒审计标识
        level              隔离级别(DEC-010)· 默认 READ COMMITTED
        retries            SERIALIZABLE 冲突时重试次数
        retry_backoff_sec  初始退避(指数)

    被装饰函数签名:第 1 个参数必须是 conn: psycopg.Connection
    调用装饰后函数:不传 conn(装饰器自动注入)

    用法:
        @transactional(level="SERIALIZABLE", operation="write_decision")
        def insert_decision(conn, decision):
            conn.execute("INSERT INTO decisions ...")

        insert_decision(decision)  # conn 由装饰器传
    """
    if not operation or not operation.strip():
        raise ValueError("@transactional 的 operation 参数必填 · 审计需要业务标识")

    def decorator(
        func: Callable[Concatenate[psycopg.Connection[Any], P], R],
    ) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            attempt = 0
            last_error: Exception | None = None
            while attempt <= retries:
                try:
                    with db_session(isolation=level) as conn:
                        return func(conn, *args, **kwargs)
                except psycopg.errors.SerializationFailure as e:
                    last_error = e
                    attempt += 1
                    if attempt > retries:
                        raise TransactionError(
                            component="db/transactional",
                            operation=operation,
                            root_cause=(f"SERIALIZABLE conflict after {retries} retries: {e}"),
                        ) from e
                    sleep_sec = retry_backoff_sec * (2 ** (attempt - 1))
                    logger.warning(
                        f"serialization failure op={operation} "
                        f"attempt={attempt}/{retries} backoff={sleep_sec:.3f}s"
                    )
                    time.sleep(sleep_sec)
                except (DatabaseError, TransactionError):
                    raise
                except psycopg.Error as e:
                    raise TransactionError(
                        component="db/transactional",
                        operation=operation,
                        root_cause=f"{type(e).__name__}: {e}",
                    ) from e
            raise TransactionError(
                component="db/transactional",
                operation=operation,
                root_cause=f"unexpected retry-loop exit: {last_error}",
            )

        return wrapper

    return decorator


__all__ = [
    "IsolationLevel",
    "close_pool",
    "db_session",
    "get_pool",
    "transactional",
]
