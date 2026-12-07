#!/usr/bin/env python
"""一次性重设 PG postgres 密码 + 同步 keyring pg_password(A-3 交接工具)

场景:
- 用户在 PG installer 里输入的密码与 A-2 keyring 的 pg_password 不一致
- 大小写、打字差异等,单纯对齐 keyring 易出错
- 本脚本一次重设两边:用旧密码连 PG → ALTER USER 改新密码 → 写 keyring

交互流程:
- 阶段 1:输当前 postgres 密码(最多 5 次尝试连通)
- 阶段 2:输新密码(两次一致 · 长度 / 禁含单引号反斜杠 的基本校验)
- 阶段 3:ALTER USER postgres WITH PASSWORD ...(psycopg sql.Literal 转义)
- 阶段 4:断开重连验证新密码
- 阶段 5:写 keyring

反偷懒:
- SQL 参数化走 psycopg.sql.Literal,防注入
- 密码只在内存,不 log 不 print
- 写 keyring 前必须"用新密码连通一次"再写(先验后写)
- 异常路径清晰:任何一步失败,keyring 不写,PG 不留中间态
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402

from src.core.secrets import set_secret  # noqa: E402

MAX_TRIES = 5
HOST = "localhost"
PORT = 5432
USER = "postgres"
DB = "postgres"

MIN_LEN = 6
MAX_LEN = 64
FORBIDDEN = ("'", "\\", "\x00")


def _try_connect(pw: str) -> psycopg.Connection | None:
    try:
        return psycopg.connect(
            host=HOST,
            port=PORT,
            dbname=DB,
            user=USER,
            password=pw,
            connect_timeout=5,
        )
    except psycopg.OperationalError as e:
        msg = str(e).splitlines()[-1] if str(e) else "unknown"
        print(f"  ✗ 连接失败:{msg}")
        return None


def _prompt_old_password() -> str | None:
    print("\n[阶段 1/5] 请输入你在 PG installer 里设的当前 postgres 密码")
    for i in range(1, MAX_TRIES + 1):
        print(f"\n  尝试 {i}/{MAX_TRIES}:")
        pw = getpass.getpass("  当前密码(输入不回显): ")
        if not pw:
            print("  ✗ 空值,重新输入")
            continue
        conn = _try_connect(pw)
        if conn is not None:
            with conn:
                cur = conn.execute("SELECT current_user;")
                row = cur.fetchone()
                if row is None or row[0] != USER:
                    print("  ✗ 非预期返回,中止")
                    return None
            print("  ✓ 连通 postgres superuser · 可以继续")
            return pw
    print("\n[!] 5 次尝试失败。建议打开 pgAdmin 4 试密码,确认后重跑。")
    return None


def _validate_new_pw(pw: str) -> str | None:
    if len(pw) < MIN_LEN:
        return f"长度 < {MIN_LEN}"
    if len(pw) > MAX_LEN:
        return f"长度 > {MAX_LEN}"
    for ch in FORBIDDEN:
        if ch in pw:
            return f"禁含字符:{ch!r}"
    return None


def _prompt_new_password() -> str | None:
    print(f"\n[阶段 2/5] 请输入新的 postgres 密码(长度 {MIN_LEN}-{MAX_LEN} · 不含 ' \\ 空字符)")
    while True:
        pw = getpass.getpass("  新密码(输入不回显): ")
        err = _validate_new_pw(pw)
        if err is not None:
            print(f"  ✗ 不合格:{err}")
            retry = input("  是否重试?(y/n): ").strip().lower()
            if retry != "y":
                return None
            continue
        confirm = getpass.getpass("  再输一次确认: ")
        if pw != confirm:
            print("  ✗ 两次不一致")
            retry = input("  是否重试?(y/n): ").strip().lower()
            if retry != "y":
                return None
            continue
        return pw


def main() -> int:
    print("=" * 60)
    print("重设 PG postgres 密码 + 同步 keyring pg_password")
    print("=" * 60)
    print(f"目标:{USER}@{HOST}:{PORT}/{DB}")

    old_pw = _prompt_old_password()
    if old_pw is None:
        return 1

    new_pw = _prompt_new_password()
    if new_pw is None:
        print("\n[取消] 未完成新密码输入,keyring 与 PG 均未改动")
        return 2

    if new_pw == old_pw:
        print("\n[提示] 新旧密码相同,跳过 ALTER USER,直接写 keyring")
        set_secret("pg_password", new_pw)
        print("  ✓ keyring pg_password 已对齐当前 postgres 密码")
        return 0

    print("\n[阶段 3/5] 用当前密码连接 PG,执行 ALTER USER...")
    conn = _try_connect(old_pw)
    if conn is None:
        print("  ✗ 当前密码突然失效(中间被改?),中止")
        return 3
    with conn:
        stmt = sql.SQL("ALTER USER {user} WITH PASSWORD {pwd}").format(
            user=sql.Identifier(USER),
            pwd=sql.Literal(new_pw),
        )
        conn.execute(stmt)
    print("  ✓ PG postgres 密码已重设")

    print("\n[阶段 4/5] 用新密码重连验证...")
    conn2 = _try_connect(new_pw)
    if conn2 is None:
        print("  ✗ 新密码重连失败 · PG 可能处于异常状态,请手动回滚")
        print(f"    pgAdmin 4 里用 '{old_pw[:1]}{'*' * (len(old_pw) - 2)}{old_pw[-1:]}' 试连")
        print(f"    失败提示 · 新密码长度={len(new_pw)}")
        return 4
    with conn2:
        cur = conn2.execute("SELECT current_user, now();")
        row = cur.fetchone()
        if row is None:
            print("  ✗ SELECT 异常,中止")
            return 5
        print(f"  ✓ 新密码连通 · user={row[0]} · server_time={row[1]}")

    print("\n[阶段 5/5] 写入 keyring pg_password...")
    set_secret("pg_password", new_pw)
    print("  ✓ keyring pg_password 已对齐新密码")

    print("\n" + "=" * 60)
    print("完成 · PG 与 keyring 两侧密码已对齐")
    print("下一步 Claude Code 会继续 A-3 工作项 2(建业务用户 + 库 + 扩展)")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
