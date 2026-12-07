#!/usr/bin/env python
"""按被改模块量覆盖率 —— 只印读数,不设门(早期设计负担审计 A1 · 2026-10-29 · 用户拍板)

## 为什么

原来 `pyproject.toml` 的 pytest 默认参数带 `--cov=src --cov-fail-under=70`(DEC-009 · 04-24 按 74 个用例写):
统计面是**整个 `src`**,而每个会话只跑和改动相关的子集 ⇒ 局部覆盖率 2~8%,恒红(575 次假红 / 164 会话),
188 个会话靠 `--no-cov` 绕开,门槛自 09-05 起被正式绕开却没人回头问它对不对。
覆盖率真正回答的问题是「**我改的这几个模块,被我跑的这些测试走到了多少**」—— 分母应当是被改的模块,不是全仓。

## 它做什么

1. 模块:缺省 = 相对 `--base`(默认 `main`)的 merge-base 改过的 `src/**.py`(含未提交改动与未跟踪的新文件);
   `--module <路径>` 可多次给,给了就只量这些
2. 测试:位置参数给的测试路径;不给 = 同一 diff 里改过的 `tests/**/test_*.py`(一个都没有 ⇒ 退出码 2,请显式给)
3. 跑一次 `pytest <测试> --cov=<每个模块> --cov-report=json:<临时件>`(`--` 之后的参数原样交给 pytest)
4. 逐模块印「语句数 · 未覆盖 · 覆盖率 · 未覆盖行段」,末行印这批模块的合计
5. 没有要量的模块、却有测试(给了路径或改过测试文件)⇒ 照跑测试(不带 --cov)交回退出码;两样都没有才印说明退 0

🔴 **退出码 = pytest 的退出码**(测试红照红);**覆盖率高低永远不影响退出码** —— 这是读数,不是闸。

用法:
    uv run python scripts/cov_changed.py tests/unit/test_x.py
    uv run python scripts/cov_changed.py --module src/db/pool.py tests/unit/test_db_pool.py
    uv run python scripts/cov_changed.py --base HEAD~3 tests/unit -- -k pool
"""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

Git = Callable[[Sequence[str]], str]


def _git(args: Sequence[str]) -> str:
    p = subprocess.run(  # noqa: S603 · 参数全是本脚本字面量
        ["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    return p.stdout if p.returncode == 0 else ""


def changed_paths(base: str, git: Git = _git) -> list[str]:
    """相对 `base` 与 HEAD 的 merge-base 改过的路径(工作区现状 · 含未跟踪新文件 · 删掉的不算)."""
    mb = git(["merge-base", base, "HEAD"]).strip() or base
    out = git(["diff", "--name-only", "--diff-filter=ACMR", mb]).splitlines()
    out += git(["ls-files", "--others", "--exclude-standard"]).splitlines()
    seen: dict[str, None] = {}
    for p in out:
        p = p.strip().replace("\\", "/")
        if p:
            seen.setdefault(p, None)
    return list(seen)


def pick_modules(paths: Iterable[str]) -> list[str]:
    """`src/**.py` 里能量的模块(`__init__.py` 被 coverage 配置 omit,量不出 ⇒ 不列)."""
    return sorted(
        p
        for p in paths
        if p.startswith("src/") and p.endswith(".py") and not p.endswith("/__init__.py")
    )


def pick_tests(paths: Iterable[str]) -> list[str]:
    return sorted(
        p
        for p in paths
        if p.startswith("tests/") and Path(p).name.startswith("test_") and p.endswith(".py")
    )


def dotted(module_path: str) -> str:
    """`src/db/pool.py` → `src.db.pool`(coverage 的 source 认可导入名 · 单个模块也行)."""
    return module_path.removesuffix(".py").replace("\\", "/").strip("/").replace("/", ".")


def pytest_cmd(
    tests: Sequence[str], modules: Sequence[str], report: Path, extra: Sequence[str]
) -> list[str]:
    return [
        sys.executable,
        "-m",
        "pytest",
        *tests,
        "-q",
        "-p",
        "no:cacheprovider",
        *[f"--cov={dotted(m)}" for m in modules],
        "--cov-report=",
        f"--cov-report=json:{report}",
        *extra,
    ]


@dataclass(frozen=True)
class Row:
    module: str
    statements: int
    missing: int
    missing_lines: tuple[int, ...]
    imported: bool

    @property
    def pct(self) -> float:
        return (
            100.0 * (self.statements - self.missing) / self.statements if self.statements else 100.0
        )


def _ranges(lines: Sequence[int], limit: int = 8) -> str:
    if not lines:
        return ""
    spans: list[str] = []
    start = prev = lines[0]
    for n in [*lines[1:], None]:
        if n is not None and n == prev + 1:
            prev = n
            continue
        spans.append(str(start) if start == prev else f"{start}-{prev}")
        if n is not None:
            start = prev = n
    more = f" …(+{len(spans) - limit} 段)" if len(spans) > limit else ""
    return ", ".join(spans[:limit]) + more


def read_rows(report: dict, modules: Sequence[str]) -> list[Row]:
    files = {k.replace("\\", "/"): v for k, v in (report.get("files") or {}).items()}
    rows: list[Row] = []
    for m in modules:
        f = files.get(m) or next((v for k, v in files.items() if k.endswith("/" + m)), None)
        if f is None:
            rows.append(Row(m, 0, 0, (), imported=False))
            continue
        s = f.get("summary") or {}
        rows.append(
            Row(
                m,
                int(s.get("num_statements") or 0),
                int(s.get("missing_lines") or 0),
                tuple(int(x) for x in (f.get("missing_lines") or [])),
                imported=True,
            )
        )
    return rows


def render(rows: Sequence[Row]) -> list[str]:
    out = [
        "覆盖率读数(只印不设门 · 分母 = 被改模块)",
        f"{'模块':<56} {'语句':>5} {'未覆盖':>6} {'覆盖率':>7}  未覆盖行",
    ]
    for r in rows:
        if not r.imported:
            out.append(
                f"{r.module:<56} {'—':>5} {'—':>6} {'未导入':>7}  这批测试一次都没 import 它"
            )
            continue
        out.append(
            f"{r.module:<56} {r.statements:>5} {r.missing:>6} {r.pct:>6.1f}%  {_ranges(r.missing_lines)}"
        )
    st = sum(r.statements for r in rows if r.imported)
    mi = sum(r.missing for r in rows if r.imported)
    tot = 100.0 * (st - mi) / st if st else 0.0
    out.append(f"{'合计(已导入的模块)':<52} {st:>5} {mi:>6} {tot:>6.1f}%")
    return out


def _run_pytest(cmd: Sequence[str]) -> int:
    return subprocess.run(list(cmd), cwd=ROOT).returncode  # noqa: S603 · 命令由本脚本拼


def main(
    argv: Sequence[str] | None = None,
    *,
    git: Git = _git,
    run: Callable[[Sequence[str]], int] = _run_pytest,
) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    extra: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1 :]
    ap = argparse.ArgumentParser(description="按被改模块量覆盖率(只印读数不设门)")
    ap.add_argument("tests", nargs="*", help="要跑的测试路径(缺省 = 相对 base 改过的测试文件)")
    ap.add_argument(
        "--module",
        action="append",
        default=[],
        help="要量的 src 模块路径(可多次 · 缺省 = 相对 base 改过的)",
    )
    ap.add_argument(
        "--base", default="main", help="比较基准(取它与 HEAD 的 merge-base · 缺省 main)"
    )
    a = ap.parse_args(argv)

    changed = changed_paths(a.base, git) if not (a.module and a.tests) else []
    modules = sorted({m.replace("\\", "/") for m in a.module}) or pick_modules(changed)
    tests = list(a.tests) or pick_tests(changed)
    if not modules:
        if not tests:
            print(
                f"[cov_changed] 相对 {a.base} 没有改过的 src 模块与测试文件,也没给 --module / 测试路径 —— 没有要跑的东西"
            )
            return 0
        # 给了测试(或改过测试)却没有要量的模块:照跑测试(不带 --cov),退出码照实 —— 不许「一个不跑就退 0」
        cmd = [sys.executable, "-m", "pytest", *tests, "-q", "-p", "no:cacheprovider", *extra]
        print(
            f"[cov_changed] 相对 {a.base} 没有改过的 src 模块 —— 只跑测试不量覆盖率:pytest {' '.join(cmd[3:])}",
            flush=True,
        )
        rc = run(cmd)
        print(f"[cov_changed] pytest 退出码 {rc}(没有要量的模块 · 无覆盖率读数)")
        return rc
    if not tests:
        print(
            f"[cov_changed] 相对 {a.base} 没有改过的测试文件 —— 请显式给要跑的测试路径(模块:{', '.join(modules[:5])})",
            file=sys.stderr,
        )
        return 2
    missing = [m for m in modules if not (ROOT / m).is_file()]
    if missing:
        print(f"[cov_changed] 模块不存在:{', '.join(missing)}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="cov_changed_") as td:
        report_path = Path(td) / "cov.json"
        cmd = pytest_cmd(tests, modules, report_path, extra)
        print(
            f"[cov_changed] {len(modules)} 个模块 · {len(tests)} 个测试路径 · pytest {' '.join(cmd[3:])}",
            flush=True,
        )
        rc = run(cmd)
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"[cov_changed] 没拿到覆盖率报告(pytest rc={rc})—— 读数缺位,不是 0%")
            return rc or 1
    print("\n".join(render(read_rows(report, modules))))
    print(f"[cov_changed] pytest 退出码 {rc}(覆盖率不影响退出码)")
    return rc


if __name__ == "__main__":
    sys.exit(main())
