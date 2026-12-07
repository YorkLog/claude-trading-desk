"""DB 安全防呆(DEC-132 Phase A · 2026-06-15 · 2026-11-12 测试库按工作树分库)

> ⚠️ DEC-132 Phase A 钦定(2026-06-15)· 防 Workflow / 子 agent / 人误连生产库
> 重大变更需用户当场拍板 · 不允许凭感觉删除
> 详见 docs/decisions/DEC-132-capital-aware-multi-account-ledger-2026-06-15.md §A

## 为什么(根因 · 2026-06-15 险情)

DEC-132 Phase 1 ship 期间,一个对抗审查 sub-agent **没设 CHINA_INVEST_DB_NAME=china_invest_test**
就跑了 `alembic upgrade head` / pytest,直接把**生产库** china_invest 从 0077 迁到 0078
(已核验干净,但属险情:生产单一真相表本可被测试套件 DELETE/seed 污染)。

根因:`src/db/pool.py` / 5 个 MCP `_build_pg_conn_str` / alembic env.py 的 DB 名都**默认生产**
(`china_invest`),env 漏设就静默连生产。靠"记得 export env"是人/agent 自觉,必然复发。

## 治本(三道防呆 · 都钉在代码层 · 不靠自觉)

1. **alembic 拦生产迁移**(env.py 调 `assert_migration_target_allowed`):
   对生产库执行 upgrade/downgrade/stamp 等**变更类**命令时,除非显式 opt-in
   `CHINA_INVEST_ALLOW_PROD_MIGRATION=1`,否则**硬 raise**。只读命令(current/history)放行
   (不影响 `alembic current` 核验生产 head)。
2. **pytest 期间只许连本检出的测试库**(pool.py + 5 MCP `_build_pg_conn_str` + alembic env.py 调 `guard_not_prod_during_pytest`):
   测试运行期库名 ≠ 本检出派生的测试库(`own_test_db_name`)⇒ **硬 raise** —— 生产库名、空名、非测试库形态、
   主检出或别的工作树的测试库一律拒(2026-11-12 起由「只拒生产名」收紧成「只认本工作树的库」)。
3. **pytest_configure 强制测试库**(tests/conftest.py):session 启动即把
   `CHINA_INVEST_DB_NAME` + `PG_DB` 强制成 `resolve_test_db_name()`,覆盖 pool / alembic-in-test /
   5 MCP own-connect 全路径。即使 agent 漏设 env,测试也只打测试库。

## 测试库按工作树分库(2026-11-12 · 用户(略))

全部工作树原先共用一个 `china_invest_test`,靠 `tests/conftest.py` 一把库级互斥锁防互踩(ISSUE-0816D)
⇒ 多路并行施工与评审的连库测试互相排队。现在:**主检出**(`.git` 是目录)照旧用 `china_invest_test`;
**linked worktree**(`.git` 是文件)用 `china_invest_test_<仓库根绝对路径 sha256 前 8 位>`(稳定派生 ·
`CHINA_INVEST_TEST_DB_NAME` 由 conftest 写回给子进程 · 手设只许等于本检出派生的名字)。互斥锁照留:Postgres advisory lock 按库隔离 ⇒
不同工作树自然不互等,同一工作树内两次并发仍互斥。库不存在时由 `scripts/test_db_admin.py::ensure_test_db` 自动建。

生产运行时(PM2 / MCP server)**不设** `CHINA_INVEST_PYTEST_RUN` → 防呆 2 完全 inert,
正常连生产;只在 pytest / 误迁生产时才触发。零号铁律:防呆不改变正常生产行为。
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import psycopg

# DB 名单一真相(pool.py docstring / tests/integration/conftest.py 同源)
PROD_DB_NAME = "china_invest"
#: 主检出的测试库 · 也是工作树建库时复制的模板库(工作树自己的库名由 `resolve_test_db_name` 给)
TEST_DB_BASE_NAME = "china_invest_test"
#: 测试库名唯一合法形态(全串匹配):主检出 `china_invest_test` · 工作树 `china_invest_test_<8 位小写十六进制>`
TEST_DB_NAME_PATTERN = r"china_invest_test(?:_[0-9a-f]{8})?"
_TEST_DB_NAME_RE = re.compile(TEST_DB_NAME_PATTERN)
#: 显式指定本次测试用哪个测试库(值必须符合 `TEST_DB_NAME_PATTERN`,否则当场报错 · conftest 也把解析结果写回它,子进程同名)
TEST_DB_OVERRIDE_ENV = "CHINA_INVEST_TEST_DB_NAME"

# 显式 opt-in env(生产迁移 / pytest sentinel)
PROD_MIGRATION_OPT_IN_ENV = "CHINA_INVEST_ALLOW_PROD_MIGRATION"
PYTEST_RUN_ENV = "CHINA_INVEST_PYTEST_RUN"

# alembic 只读命令(连库但不改 schema · 对生产放行 · 让 `alembic current` 核验生产 head 仍可用)
# 注:命令名 None(programmatic command.upgrade(cfg) · 测试用)→ 不在白名单 → fail-safe 按变更类处理
_READONLY_ALEMBIC_CMDS = frozenset({"current", "history", "heads", "show", "branches", "check"})

_TRUTHY = frozenset({"1", "true", "yes", "on"})


#: 🔴 库名环境变量的**唯一读口**(AUDIT-2026-10-29 A20):本仓曾有两套名字 —— `CHINA_INVEST_DB_NAME`(pool / alembic /
#:   写口 MCP / 调度器)与 `PG_DB`(三个读口 MCP `holdings_read` / `query_decisions` / `query_intraday` · 05-11 起)。
#:   两个名字各管一半 ⇒ 只设一个就会出现「写去测试库、读还在生产库」的半边切换(08-30 点过名未合并)。
#:   现以 `CHINA_INVEST_DB_NAME` 为准,`PG_DB` 只作旧名兼容读(两个都没设 ⇒ 生产库);两个都设且不一致 ⇒ 以新名为准。
DB_NAME_ENV = "CHINA_INVEST_DB_NAME"
DB_NAME_ENV_LEGACY = "PG_DB"


#: 在工作树里**显式**放行「没指明库名就连生产库」(只读核对 · 对生产出命中清单这类 · 设成 1 才放)
PROD_FROM_WORKTREE_OPT_IN_ENV = "CHINA_INVEST_ALLOW_PROD_FROM_WORKTREE"


def db_name_from_env(default: str = PROD_DB_NAME) -> str:
    """当前进程要连的库名(唯一读口 · 新名优先 · 旧名兼容).

    🔴 工作树里的缺省不是生产库(重大修复 · 2026-11-23):两个环境变量都没设时,
    - 这份代码在**主检出**(`.git` 是目录 · 调度器 / MCP 服务 / 部署都从这里跑)⇒ 照旧 = 生产库;
    - 在**工作树**(`.git` 是文件 · 施工与评审都在这里)⇒ 这棵工作树自己的测试库,除非设了
      `CHINA_INVEST_ALLOW_PROD_FROM_WORKTREE=1`。
    实证(同一天两路施工各出一次,DEC-132 那次是第一回):在 pytest 之外跑临时脚本没切库,连接串缺省落到生产库
    (都只读、没写)。pytest 期有 `guard_not_prod_during_pytest`,pytest 之外原先没有任何一道。
    测试库没建过 ⇒ 连接报「库不存在」,响亮地失败,不会静默落到生产库(`scripts/test_db_admin.py ensure` 建它)。
    显式写了库名的照写的连(包括显式写生产库名)—— 本函数只管「没说」的那一种。
    """
    explicit = os.environ.get(DB_NAME_ENV) or os.environ.get(DB_NAME_ENV_LEGACY)
    if explicit:
        return explicit
    if default == PROD_DB_NAME and not _truthy(os.environ.get(PROD_FROM_WORKTREE_OPT_IN_ENV)):
        root = checkout_root()
        if not is_main_checkout(root):
            return derive_test_db_name(root, main_checkout=False)
    return default


def is_test_db_name(name: object) -> bool:
    """库名是不是测试库形态(全串匹配 · 大写 / 位数不对 / 尾随换行都不算)."""
    return isinstance(name, str) and _TEST_DB_NAME_RE.fullmatch(name) is not None


def checkout_root() -> Path:
    """本份代码所在检出的根(主检出或某个工作树):按本文件位置认 —— `src` 是可编辑安装,各工作树 .venv 指回各自的根."""
    return Path(__file__).resolve().parents[2]


def is_main_checkout(root: Path | str) -> bool:
    """`.git` 是目录 = 主检出;linked worktree 的 `.git` 是文件(与 `scripts/land_worktree._is_linked_worktree` 同一判据)."""
    return (Path(root) / ".git").is_dir()


def _root_key(root: Path | str) -> str:
    """派生用的路径键:绝对 · 解析符号链接 · Windows 不分大小写 · 统一正斜杠 ⇒ 同一目录怎么写都同一个键."""
    return os.path.normcase(str(Path(root).resolve())).replace("\\", "/").rstrip("/")


def derive_test_db_name(root: Path | str, *, main_checkout: bool | None = None) -> str:
    """仓库根 → 测试库名:主检出 `china_invest_test`;其它 `china_invest_test_<路径键 sha256 前 8 位>`(稳定 · 同根同名)."""
    main = is_main_checkout(root) if main_checkout is None else main_checkout
    if main:
        return TEST_DB_BASE_NAME
    digest = hashlib.sha256(_root_key(root).encode("utf-8")).hexdigest()[:8]
    return f"{TEST_DB_BASE_NAME}_{digest}"


def own_test_db_name() -> str:
    """本检出派生的测试库名(不看任何环境变量 · 测试期唯一许连的库)."""
    return derive_test_db_name(checkout_root())


def _other_worktree_db_text(name: str, own: str) -> str:
    who = "主检出的库" if name == TEST_DB_BASE_NAME else "别的工作树的库"
    return (
        f"{name!r} 是{who}(不是本工作树派生的库)—— 测试期只许连本工作树的库 {own!r}"
        "(各工作树各用各的库 · 连别人的库 = 又回到共用一个库互踩;管理工具 scripts/test_db_admin.py 的列出 / 清理不走这道守卫)"
    )


def resolve_test_db_name() -> str:
    """本检出这次测试该用的库名(读测试库名的**唯一函数** · conftest / 集成夹具 / 建库工具全走它).

    = 本检出派生的库名。`CHINA_INVEST_TEST_DB_NAME`(conftest 把解析结果写回它,子进程同名)只许等于这个名字:
    不符合测试库形态 ⇒ raise;符合形态但是别的工作树(或主检出)的库 ⇒ raise(2026-11-12 收紧 · 不猜、不改指)。
    """
    own = own_test_db_name()
    override = (os.environ.get(TEST_DB_OVERRIDE_ENV) or "").strip()
    if override:
        if not is_test_db_name(override):
            raise RuntimeError(
                f"[测试库守卫] {TEST_DB_OVERRIDE_ENV}={override!r} 不是测试库形态 —— 只认 "
                f"`{TEST_DB_BASE_NAME}` 或 `{TEST_DB_BASE_NAME}_<8 位小写十六进制>`(生产库名与别的名字一律拒)"
            )
        if override != own:
            raise RuntimeError(
                f"[测试库守卫] {TEST_DB_OVERRIDE_ENV}={_other_worktree_db_text(override, own)}"
            )
    return own


def _truthy(value: str | None) -> bool:
    return value is not None and value.strip().lower() in _TRUTHY


def assert_migration_target_allowed(db_name: str, *, command_name: str | None = None) -> None:
    """alembic 防呆:对生产库执行变更类迁移命令时,无显式 opt-in 则硬 raise。

    放行(不 raise):
    - db_name != 生产库(测试库 / 任意非 china_invest)→ 随便迁(测试期另有 `guard_not_prod_during_pytest` 只认本检出的测试库)
    - 只读命令(current/history/heads/show/branches/check)→ 即便生产也放行(核验用)
    - 显式 opt-in CHINA_INVEST_ALLOW_PROD_MIGRATION=1 → 生产变更放行(部署用)

    fail-safe:command_name 未知(programmatic / None)→ 按变更类处理(对生产 raise)。
    生产部署 0079 等真迁移:`CHINA_INVEST_ALLOW_PROD_MIGRATION=1 alembic upgrade head`。
    """
    if db_name != PROD_DB_NAME:
        return
    if command_name is not None and command_name.lower() in _READONLY_ALEMBIC_CMDS:
        return
    if _truthy(os.environ.get(PROD_MIGRATION_OPT_IN_ENV)):
        return
    cmd = command_name or "<programmatic>"
    raise RuntimeError(
        f"[DEC-132 Phase A 防呆] 拒绝对生产库 {PROD_DB_NAME!r} 执行 alembic '{cmd}' 变更命令。\n"
        f"  · 测试请用测试库(本检出 = {_safe_test_db_name()})\n"
        f"  · 确需迁移生产请显式 {PROD_MIGRATION_OPT_IN_ENV}=1\n"
        f"  根因:防 Workflow/子 agent 漏设 env 误迁生产单一真相表(2026-06-15 险情)。"
    )


def _safe_test_db_name() -> str:
    """报错文案用的本检出测试库名 · 覆盖变量坏了也不许让报错本身再抛."""
    try:
        return own_test_db_name()
    except Exception:  # noqa: BLE001 · 报错文案里的读数,自己不许再抛
        return f"{TEST_DB_BASE_NAME}(或 {TEST_DB_BASE_NAME}_<8 位十六进制>)"


def pytest_running() -> bool:
    """本进程是不是在跑 pytest(三路任一 · 不依赖 conftest):conftest 置位 `CHINA_INVEST_PYTEST_RUN` ·
    pytest 自己在每条用例执行期置的 `PYTEST_CURRENT_TEST` · 进程里已导入 `_pytest`(生产进程不导入).

    🔴 2026-10-16 实证:为绕开测试库互斥锁用 `--noconftest` 跑单测 ⇒ conftest 的 env 不置位 ⇒
    飞书外发守卫与「测试期禁连生产库」防呆**同时失效** —— 测试把假卡与文件真发到用户飞书,
    并把一行假告警写进生产 `alert_history`。守卫只认 conftest 置的 env = 绕开 conftest 就没有守卫。
    """
    return (
        _truthy(os.environ.get(PYTEST_RUN_ENV))
        or "PYTEST_CURRENT_TEST" in os.environ
        or "_pytest" in sys.modules
    )


def guard_not_prod_during_pytest(db_name: str) -> None:
    """pytest 防呆:测试运行期**只许连本检出派生的那个测试库**(`own_test_db_name`),其余一律硬 raise ——
    生产库 · 非测试库形态的名字 · 主检出或别的工作树的测试库(2026-11-12 收紧:原先只认形态,别的工作树的库照样放行)。

    钉在 pool.py + 5 个 MCP `_build_pg_conn_str` + alembic env.py 入口 · 任何连库路径都拦。
    生产运行时不在 pytest 里 → inert(正常连生产)。
    """
    if not pytest_running():
        return
    own = _safe_test_db_name()
    if db_name == own and is_test_db_name(db_name):
        return
    if db_name == PROD_DB_NAME:
        raise RuntimeError(
            f"[DEC-132 Phase A 防呆] pytest 运行期(CHINA_INVEST_PYTEST_RUN=1)拒绝连接生产库 "
            f"{PROD_DB_NAME!r}。测试库由 tests/conftest.py 自动指定(本检出 = {own})。\n"
            f"  根因:防测试套件 DELETE/seed 污染生产单一真相表(2026-06-15 险情)。"
        )
    if is_test_db_name(db_name):
        raise RuntimeError(
            f"[测试库守卫] pytest 运行期拒绝连接 {_other_worktree_db_text(db_name, own)}"
        )
    raise RuntimeError(
        f"[测试库守卫] pytest 运行期拒绝连接非测试库 {db_name!r}:只认本工作树的库 {own!r}"
        f"(形态 `{TEST_DB_BASE_NAME}` / `{TEST_DB_BASE_NAME}_<8 位小写十六进制>`)。"
    )


def missing_columns(
    conn: psycopg.Connection[Any], table: str, expected: Iterable[str]
) -> list[str]:
    """返回 expected 中在 table 实际不存在的列(schema-code 漂移检测 · 只读 · 不抛)。

    ⚠️ DEC-132 §19 防复发(2026-06-16 · 事故A 治本)· 用途:MCP server 启动时核对自己
    INSERT 写的列是否都还在 DB,catch「migration 把列 drop 了但运行中的旧 MCP 代码仍写该列」
    的 schema-code 错位窗(2026-06-15 事故A:0078 drop override_constraint,Cowork app 内
    旧 record_decision 代码仍 INSERT 该列 → UndefinedColumn 全失败 15h40m)。

    row-factory 兼容:pool 走 dict_row / MCP 走 raw tuple,两者都解。
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s",
            (table,),
        )
        actual = {(r["column_name"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()}
    return [c for c in expected if c not in actual]


__all__ = [
    "DB_NAME_ENV",
    "DB_NAME_ENV_LEGACY",
    "PROD_DB_NAME",
    "PROD_MIGRATION_OPT_IN_ENV",
    "PYTEST_RUN_ENV",
    "TEST_DB_BASE_NAME",
    "TEST_DB_NAME_PATTERN",
    "TEST_DB_OVERRIDE_ENV",
    "assert_migration_target_allowed",
    "checkout_root",
    "db_name_from_env",
    "derive_test_db_name",
    "guard_not_prod_during_pytest",
    "is_main_checkout",
    "is_test_db_name",
    "missing_columns",
    "own_test_db_name",
    "resolve_test_db_name",
]
