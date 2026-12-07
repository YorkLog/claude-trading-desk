#!/usr/bin/env python
"""测试库按工作树分库的建库与清理(2026-11-12 · 用户(略))

## 为什么

全部工作树原先共用 `china_invest_test`,`tests/conftest.py` 一把库级互斥锁防互踩(ISSUE-0816D)⇒ 并行施工的
连库测试互相排队。现在主检出照旧用 `china_invest_test`,每个 linked worktree 用自己的
`china_invest_test_<8 位十六进制>`(名字只由 `src/db/db_safety.resolve_test_db_name` 给)。本工具管这些库的生死:

- `ensure_test_db`(`tests/conftest.py::pytest_configure` 每次会话开头调 · 也可手跑 `ensure`):
  库不存在 ⇒ 优先 `CREATE DATABASE … TEMPLATE china_invest_test`(模板库有活动连接复制不了 ⇒ 退回
  「空库 + 补扩展 + `alembic upgrade head`」),建好后对本库跑一次 `alembic upgrade head`(工作树可能带新迁移);
  库已存在但版本落后本工作树的迁移 ⇒ 只跑 `alembic upgrade head`。主检出的 `china_invest_test` **从不**自动建、自动迁(照旧)。
- `list`:列出全部 `china_invest_test_*` 库 · 记录的工作树路径还在不在 · 是不是某个现存工作树的库
- `drop-stale`:只删「记录的工作树路径已不存在、也不是任何现存工作树的库、没有活动连接」的那些(缺省只列 · `--apply` 才删)

守卫(删 / 建 / 迁之前都核):名字必须是 `china_invest_test_<8 位十六进制>`(带后缀的工作树库)——
生产库名、主检出的 `china_invest_test`、任何别的名字一律拒,且拒在发出 SQL 之前。

用法:
    uv run python scripts/test_db_admin.py list
    uv run python scripts/test_db_admin.py drop-stale            # 只列要删的
    uv run python scripts/test_db_admin.py drop-stale --apply    # 真删
    uv run python scripts/test_db_admin.py ensure [--recreate]   # 建 / 补迁本检出的测试库(--recreate 先删再建)
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import time
import zlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

from src.db import db_safety as dbs  # noqa: E402

#: 建 / 删库时连的维护库(只在这条连接上发 CREATE / DROP / COMMENT · 永不是生产库)
MAINTENANCE_DB = "postgres"
#: 建库串行锁(两 int 形态 · 第一个键固定 · 第二个键 = 库名 crc32)· 同一工作树两个会话同时开场时第二个等第一个建完
_PROVISION_LOCK_KEY = 0x0C11_1A5E
#: 模板库有活动连接时复制重试几次(每次隔 2 秒)再退回空库
TEMPLATE_TRIES = 3
#: 退回空库时模板库读不到扩展清单的缺省(与 `scripts/db/01_init_cluster.sql` 同口径 · `pg_stat_statements` 要超级用户 · 尽力而为)
DEFAULT_EXTENSIONS = ("uuid-ossp", "pg_trgm", "btree_gin", "pg_stat_statements")
_VERSION_FILE = re.compile(r"^(\d{4})_.*\.py$")
_BJ = timezone(timedelta(hours=8))

Say = Callable[[str], None]
Connect = Callable[[str], Any]
RunAlembic = Callable[[str, Path], tuple[int, str]]


class ProvisionError(RuntimeError):
    """测试库建不起来 / 迁不上去(文案给人看 · 说清下一步)."""


class PgUnreachableError(RuntimeError):
    """连不上 PG(纯单测环境 / 没凭据)⇒ 调用方放行,不当故障."""


# ── 守卫 ──────────────────────────────────────────────────────────────────────


def is_worktree_db_name(name: object) -> bool:
    """带 8 位十六进制后缀的工作树测试库(本工具只许建 / 删 / 迁这一种 · 主检出的 `china_invest_test` 不归它管)."""
    return dbs.is_test_db_name(name) and name != dbs.TEST_DB_BASE_NAME


def assert_worktree_db_name(name: str, *, action: str) -> None:
    if name == dbs.PROD_DB_NAME:
        raise ProvisionError(f"[测试库守卫] 拒绝对生产库 {name!r} {action}")
    if not is_worktree_db_name(name):
        raise ProvisionError(
            f"[测试库守卫] 拒绝对 {name!r} {action}:本工具只管 `{dbs.TEST_DB_BASE_NAME}_<8 位小写十六进制>`"
            f"(主检出的 `{dbs.TEST_DB_BASE_NAME}`、生产库与别的名字一律不碰)"
        )


def _ident(name: str) -> str:
    """库名标识符 · 只在 `is_test_db_name` 核过之后用(形态只含小写字母数字下划线 ⇒ 双引号即安全)."""
    if not dbs.is_test_db_name(name):
        raise ProvisionError(f"[测试库守卫] {name!r} 不是测试库形态,不拼进 SQL")
    return f'"{name}"'


def _sql_str(text: str) -> str:
    """SQL 字符串字面量(standard_conforming_strings 缺省 on ⇒ 只需把单引号双写)· COMMENT 不收绑定参数."""
    return "'" + text.replace("'", "''") + "'"


# ── 连库 ──────────────────────────────────────────────────────────────────────


def _conninfo(dbname: str) -> str:
    """与连接池同一份主机 / 端口 / 用户 / 口令(`src.db.pool._build_conninfo`),只换库名."""
    from psycopg.conninfo import make_conninfo

    from src.db.pool import _build_conninfo

    return make_conninfo(_build_conninfo(), dbname=dbname)


def default_connect(dbname: str) -> Any:
    """autocommit 直连(CREATE / DROP DATABASE 不能在事务里)· 连不上维护库 ⇒ `PgUnreachableError`."""
    import psycopg

    if (
        dbname == dbs.PROD_DB_NAME
    ):  # 本工具永远不连生产库(维护库 / 模板库 / 工作树库三种之外的名字都到不了这里)
        raise ProvisionError("[测试库守卫] 拒绝连接生产库")
    try:
        info = _conninfo(dbname)
    except Exception as e:  # noqa: BLE001 · 没凭据 / keyring 不可用 = 纯单测环境
        raise PgUnreachableError(f"取不到连接串:{type(e).__name__}: {e}") from e
    try:
        return psycopg.connect(info, autocommit=True, connect_timeout=10)
    except psycopg.OperationalError as e:
        if dbname == MAINTENANCE_DB:
            raise PgUnreachableError(f"连不上 PG:{e}") from e
        raise


def _scalar(conn: Any, query: str, params: Sequence[Any] | None = None) -> Any:
    row = conn.execute(query, params).fetchone()
    if row is None:
        return None
    return row[0] if isinstance(row, tuple | list) else next(iter(row.values()))


def _exists(m: Any, name: str) -> bool:
    return _scalar(m, "SELECT 1 FROM pg_database WHERE datname = %s", (name,)) is not None


def _err_code(e: BaseException) -> str | None:
    return getattr(e, "sqlstate", None)


# ── 迁移版本 ──────────────────────────────────────────────────────────────────


_REV_LINE = re.compile(r"^revision\b[^=\n]*=\s*[\"']([^\"']+)[\"']", re.M)
_DOWN_LINE = re.compile(r"^down_revision\b[^=\n]*=\s*[\"']([^\"']+)[\"']", re.M)


def local_head(root: Path) -> str | None:
    """本检出的迁移头 = 迁移图里**没有被任何一份 `down_revision` 指到**的那个修订号(读各文件的两行 · 不起 alembic)· 读不到 ⇒ None.

    🔴 2026-11-27 改:原先取 versions 目录里最大的 4 位前缀,前提是「文件号顺序 = 链的顺序」。几路并行施工各占一个号、
    并入时按实际依赖重排后链成了 `0346 → 0350 → 0347 → 0348`:最大前缀 0350 不是头 ⇒ 停在 0350 的库被判成「已是最新」不再补迁
    (集成工作树一轮全量 45 条连库用例红在「列不存在」),而已在真头 0348 的库每次连库都空跑一次补迁。头要从图上认,不从文件名猜。
    没有任何文件声明 `revision`(空壳夹具)⇒ 退回最大前缀;图上不止一个头 ⇒ None(交给 `alembic upgrade head` 自己报)。
    只用来判「要不要跑 alembic」:判错的代价是多跑一次 `upgrade head`(它自己是权威),不会少迁。
    """
    d = root / "src" / "db" / "migrations" / "versions"
    nums: list[str] = []
    revs: dict[str, str | None] = {}
    try:
        for p in d.iterdir():
            m = _VERSION_FILE.match(p.name)
            if not m:
                continue
            nums.append(m.group(1))
            text = p.read_text(encoding="utf-8", errors="replace")
            rev = _REV_LINE.search(text)
            if rev:
                down = _DOWN_LINE.search(text)
                revs[rev.group(1)] = down.group(1) if down else None
    except OSError:
        return None
    if not revs:
        return max(nums) if nums else None
    pointed = {v for v in revs.values() if v}
    heads = [r for r in revs if r not in pointed]
    return heads[0] if len(heads) == 1 else None


def db_revision(conn: Any) -> str | None:
    try:
        return _scalar(conn, "SELECT version_num FROM alembic_version LIMIT 1")
    except Exception:  # noqa: BLE001 · 没有 alembic_version 表 = 还没迁过
        return None


def run_alembic_upgrade(name: str, root: Path) -> tuple[int, str]:
    """子进程 `alembic upgrade head` 打到 `name`:库名三个变量同指它;`CHINA_INVEST_PYTEST_RUN=1` 让
    alembic env.py 里的测试期守卫生效(子进程里库名不是测试库形态 ⇒ 当场拒 · 双保险)."""
    assert_worktree_db_name(name, action="跑 alembic")
    env = dict(os.environ)
    env[dbs.DB_NAME_ENV] = name
    env[dbs.DB_NAME_ENV_LEGACY] = name
    env[dbs.TEST_DB_OVERRIDE_ENV] = name
    env[dbs.PYTEST_RUN_ENV] = "1"
    try:
        p = subprocess.run(  # noqa: S603 · 命令全是字面量
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1800,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, f"{type(e).__name__}: {e}"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _tail(out: str, n: int = 12) -> str:
    return "\n    ".join(out.strip().splitlines()[-n:])


# ── 建库 ──────────────────────────────────────────────────────────────────────


def _comment(m: Any, name: str, root: Path, via: str) -> None:
    """把工作树路径记进库注释(`list` / `drop-stale` 靠它认归属 · 写不进去不阻断建库)."""
    rec = {
        "worktree": Path(root).resolve().as_posix(),
        "via": via,
        "created": datetime.now(_BJ).isoformat(timespec="seconds"),
        "by": "scripts/test_db_admin.py",
    }
    with contextlib.suppress(Exception):
        m.execute(
            f"COMMENT ON DATABASE {_ident(name)} IS {_sql_str(json.dumps(rec, ensure_ascii=False))}"
        )


def _template_extensions(connect: Connect) -> list[str]:
    try:
        with contextlib.closing(connect(dbs.TEST_DB_BASE_NAME)) as t:
            rows = t.execute(
                "SELECT extname FROM pg_extension WHERE extname <> 'plpgsql' ORDER BY extname"
            ).fetchall()
        exts = [r[0] if isinstance(r, tuple | list) else next(iter(r.values())) for r in rows]
        return exts or list(DEFAULT_EXTENSIONS)
    except Exception:  # noqa: BLE001 · 模板库读不到 ⇒ 缺省清单
        return list(DEFAULT_EXTENSIONS)


def _create_empty(m: Any, connect: Connect, name: str, say: Say) -> None:
    m.execute(f"CREATE DATABASE {_ident(name)} ENCODING 'UTF8' TEMPLATE template0")
    missing: list[str] = []
    with contextlib.closing(connect(name)) as c:
        for ext in _template_extensions(connect):
            try:
                c.execute(f'CREATE EXTENSION IF NOT EXISTS "{ext.replace(chr(34), "")}"')
            except Exception as e:  # noqa: BLE001 · 要超级用户的扩展(pg_stat_statements)补不上 ⇒ 记一笔继续
                missing.append(f"{ext}({type(e).__name__})")
    if missing:
        # 2026-11-12 实测:pg_stat_statements 要超级用户 ⇒ 退回路径建的库缺它,
        # `tests/integration/test_db_connection.py::test_pg_stat_statements_extension_available` 在这个库上会红
        say(
            f"[测试库] {name} 空库补扩展没补上:{' · '.join(missing)}(要超级用户的扩展 · 不影响建库;"
            "集成测 test_pg_stat_statements_extension_available 会因此红 —— 模板库空闲时 "
            "`uv run python scripts/test_db_admin.py ensure --recreate` 改走复制即补齐)"
        )


def _create_from_template(
    m: Any, name: str, say: Say, tries: int, sleep: Callable[[float], None]
) -> bool:
    """模板复制 ⇒ True;模板库有活动连接 / 不存在 ⇒ False(调用方退回空库)."""
    for i in range(max(1, tries)):
        try:
            m.execute(f"CREATE DATABASE {_ident(name)} TEMPLATE {_ident(dbs.TEST_DB_BASE_NAME)}")
            return True
        except Exception as e:  # noqa: BLE001 · 只认两种可退回的错,其余原样抛
            code = _err_code(e)
            if code == "3D000":  # 模板库不存在
                say(f"[测试库] 模板库 {dbs.TEST_DB_BASE_NAME} 不存在 ⇒ 退回空库 + alembic")
                return False
            if code != "55006":  # 不是「源库正被别的会话访问」
                raise
            if i + 1 < tries:
                sleep(2.0)
    say(
        f"[测试库] 模板库 {dbs.TEST_DB_BASE_NAME} 有活动连接(别的会话在跑测试)复制不了 ⇒ 退回空库 + alembic upgrade head(一次性 · 较慢)"
    )
    return False


def _drop(m: Any, name: str) -> None:
    assert_worktree_db_name(name, action="删库")
    m.execute(f"DROP DATABASE IF EXISTS {_ident(name)}")


def ensure_test_db(
    name: str,
    *,
    root: Path,
    say: Say = print,
    connect: Connect | None = None,
    run_alembic: RunAlembic | None = None,
    template_tries: int = TEMPLATE_TRIES,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """保证工作树测试库在、且迁到本检出的头 ⇒ 'exists' / 'upgraded' / 'created:template' / 'created:empty'.

    主检出的 `china_invest_test` ⇒ 'base'(照旧不碰)。连不上 PG ⇒ `PgUnreachableError`(调用方放行);
    建不起来 / 迁不上 ⇒ `ProvisionError`(文案说清下一步)。
    """
    if name == dbs.TEST_DB_BASE_NAME:
        return "base"
    assert_worktree_db_name(name, action="建库")
    connect = connect or default_connect
    run_alembic = run_alembic or run_alembic_upgrade
    with contextlib.closing(connect(MAINTENANCE_DB)) as m:
        key2 = zlib.crc32(name.encode()) & 0x7FFF_FFFF
        m.execute("SELECT pg_advisory_lock(%s, %s)", (_PROVISION_LOCK_KEY, key2))
        try:
            return _ensure_locked(m, name, root, say, connect, run_alembic, template_tries, sleep)
        finally:
            with contextlib.suppress(Exception):
                m.execute("SELECT pg_advisory_unlock(%s, %s)", (_PROVISION_LOCK_KEY, key2))


def _ensure_locked(
    m: Any,
    name: str,
    root: Path,
    say: Say,
    connect: Connect,
    run_alembic: RunAlembic,
    template_tries: int,
    sleep: Callable[[float], None],
) -> str:
    if _exists(m, name):
        head = local_head(root)
        with contextlib.closing(connect(name)) as c:
            cur = db_revision(c)
        if head is not None and cur == head:
            return "exists"
        t0 = time.monotonic()
        rc, out = run_alembic(name, root)
        if rc != 0:
            hint = (
                f"库里的版本 {cur} 不在本检出的迁移链上(换过分支?)⇒ "
                "`uv run python scripts/test_db_admin.py ensure --recreate` 重建本工作树的测试库"
                if "Can't locate revision" in out
                else "多半是本工作树新写的迁移有错 —— 修好迁移再跑"
            )
            raise ProvisionError(
                f"[测试库] {name} 从 {cur} 迁到 {head} 失败(rc={rc})· {hint}\n    {_tail(out)}"
            )
        say(f"[测试库] {name}:{cur} → {head or 'head'} 已补迁({time.monotonic() - t0:.0f}s)")
        return "upgraded"

    t0 = time.monotonic()
    via = "template" if _create_from_template(m, name, say, template_tries, sleep) else "empty"
    if via == "empty":
        _create_empty(m, connect, name, say)
    _comment(m, name, root, via)
    t1 = time.monotonic()
    rc, out = run_alembic(name, root)
    if rc != 0 and via == "template" and "Can't locate revision" in out:
        # 模板库领先本工作树的迁移链(别的分支往主测试库上迁过本检出没有的版本)⇒ 模板这条路走不通,换空库
        say(
            f"[测试库] 模板库的版本不在本检出的迁移链上 ⇒ 删掉 {name} 改建空库 + alembic upgrade head"
        )
        _drop(m, name)
        via = "empty"
        _create_empty(m, connect, name, say)
        _comment(m, name, root, via)
        t1 = time.monotonic()
        rc, out = run_alembic(name, root)
    if rc != 0:
        raise ProvisionError(
            f"[测试库] {name} 建好了但 `alembic upgrade head` 失败(rc={rc} · 建法 {via})"
            f"—— 多半是本工作树的迁移有错,修好后重跑即补迁\n    {_tail(out)}"
        )
    say(
        f"[测试库] 本工作树测试库 {name} 已建:{'复制模板 ' + dbs.TEST_DB_BASE_NAME if via == 'template' else '空库'}"
        f"({t1 - t0:.0f}s)+ alembic upgrade head({time.monotonic() - t1:.0f}s)"
    )
    return f"created:{via}"


# ── 列表 / 清理 ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DbRow:
    """`list` 的一行:库名 · 库注释里记的工作树路径(没记 ⇒ None)· 活动连接数 · 大小."""

    name: str
    recorded_path: str | None
    connections: int
    size_mb: int


def list_test_dbs(m: Any) -> list[DbRow]:
    rows = m.execute(
        "SELECT d.datname, shobj_description(d.oid, 'pg_database'),"
        " (SELECT count(*) FROM pg_stat_activity a WHERE a.datname = d.datname),"
        " pg_database_size(d.datname) / 1048576"
        " FROM pg_database d WHERE d.datname LIKE 'china\\_invest\\_test%' ORDER BY 1"
    ).fetchall()
    out: list[DbRow] = []
    for r in rows:
        name, comment, conns, size = (r if isinstance(r, tuple | list) else tuple(r.values()))[:4]
        if not dbs.is_test_db_name(name):
            continue
        path: str | None = None
        with contextlib.suppress(Exception):
            path = json.loads(comment or "").get("worktree")
        out.append(DbRow(str(name), path, int(conns or 0), int(size or 0)))
    return out


def live_worktree_names(root: Path) -> dict[str, str]:
    """现存工作树(`git worktree list` · 含主检出)⇒ {派生库名: 路径}· git 不可用 ⇒ 空(调用方按「没有现存的」处理不删)."""
    try:
        p = subprocess.run(  # noqa: S603
            ["git", "worktree", "list", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if p.returncode != 0:
        return {}
    out: dict[str, str] = {}
    for ln in p.stdout.splitlines():
        if ln.startswith("worktree "):
            path = ln[len("worktree ") :].strip()
            if Path(path).exists():
                out[dbs.derive_test_db_name(path)] = path
    return out


def classify(
    rows: Iterable[DbRow],
    live: dict[str, str],
    *,
    path_exists: Callable[[str], bool] = os.path.exists,
) -> list[tuple[DbRow, str, bool]]:
    """每个测试库 ⇒ (行, 结论, 可删)· 可删只有一种:工作树库 ∧ 记录的路径不在了 ∧ 不是现存工作树的库 ∧ 没有活动连接."""
    out: list[tuple[DbRow, str, bool]] = []
    for r in rows:
        if not is_worktree_db_name(r.name):
            out.append((r, "主检出的测试库 / 模板库(不归本工具删)", False))
        elif r.name in live:
            out.append((r, f"现存工作树 {live[r.name]}", False))
        elif not r.recorded_path:
            out.append((r, "归属未知(库注释里没记路径)· 不删", False))
        elif path_exists(r.recorded_path):
            out.append((r, f"路径还在 {r.recorded_path}", False))
        elif r.connections > 0:
            out.append((r, f"路径已不在但有 {r.connections} 条活动连接 · 先不删", False))
        else:
            out.append((r, f"路径已不在 {r.recorded_path}", True))
    return out


def drop_stale(
    m: Any,
    live: dict[str, str],
    *,
    apply: bool,
    say: Say = print,
    path_exists: Callable[[str], bool] = os.path.exists,
) -> list[str]:
    """删(或只列)可删的工作树测试库 ⇒ 被删 / 将删的库名."""
    picked: list[str] = []
    for r, why, ok in classify(list_test_dbs(m), live, path_exists=path_exists):
        if not ok:
            continue
        picked.append(r.name)
        if apply:
            _drop(m, r.name)
            say(f"[删] {r.name} · {why}")
        else:
            say(f"[将删] {r.name} · {why}")
    return picked


# ── CLI ────────────────────────────────────────────────────────────────────────


def _cmd_list(m: Any, live: dict[str, str]) -> int:
    me = (
        dbs.own_test_db_name()
    )  # 只为标「←本检出」· 列出 / 清理不受测试期守卫限制(本来就要看别的库)
    rows = classify(list_test_dbs(m), live)
    if not rows:
        print("(没有测试库)")
    for r, why, ok in rows:
        mark = "←本检出" if r.name == me else ""
        print(
            f"{r.name:<32} {r.size_mb:>6}MB 连接{r.connections:>3} {'可删' if ok else '保留'} · {why} {mark}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="测试库按工作树分库:列出 / 清理 / 建库")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="列出全部测试库与对应工作树路径是否还在")
    ds = sub.add_parser("drop-stale", help="删路径已不存在的工作树测试库(缺省只列)")
    ds.add_argument("--apply", action="store_true", help="真删(缺省只列)")
    en = sub.add_parser("ensure", help="建 / 补迁本检出的测试库")
    en.add_argument("--recreate", action="store_true", help="先删本工作树的测试库再建(主检出不许)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "ensure":
            name = dbs.resolve_test_db_name()
            if name == dbs.TEST_DB_BASE_NAME:
                print(f"主检出用 {name}(照旧不自动建、不自动迁)")
                return 0
            if a.recreate:
                with contextlib.closing(default_connect(MAINTENANCE_DB)) as m:
                    _drop(m, name)
                print(f"[删] {name}(--recreate)")
            print(ensure_test_db(name, root=dbs.checkout_root()))
            return 0
        live = live_worktree_names(ROOT)
        with contextlib.closing(default_connect(MAINTENANCE_DB)) as m:
            if a.cmd == "list":
                return _cmd_list(m, live)
            picked = drop_stale(m, live, apply=a.apply)
            if not picked:
                print("没有可删的(路径都还在 / 归属未知的不删)")
            elif not a.apply:
                print(f"共 {len(picked)} 个 · 加 --apply 真删")
            return 0
    except (RuntimeError, OSError) as e:  # ProvisionError / PgUnreachableError / 覆盖变量不合形态
        print(str(e), file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001 · psycopg 错(如 --recreate 时库上还有连接)⇒ 一行说清,不吐栈
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
