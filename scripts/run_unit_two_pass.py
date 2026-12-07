#!/usr/bin/env python
"""单测两遍同时跑(2026-11-12 · 用户(略)):并行遍(xdist · 不连库)与串行遍(连库清单)同时起.

- 并行遍:`pytest tests/unit -n <N> --dist loadfile -m "not live and not serial"` —— 工作进程不取测试库互斥锁,
  也不许连库(`tests/conftest` 并行守卫:清单外的用例连库 ⇒ 红并提示加进 `tests/serial_db_tests.txt`)。
- 串行遍:`pytest tests/unit -m "serial and not live"` —— 单进程 · 照旧取本工作树测试库的互斥锁 · 跑连库清单。
  清单在收集时由 conftest 动态打 `serial`(不在测试文件里逐条加装饰器)。
- ⚠️ 命令行的 `-m` 会**整个替换** pyproject addopts 里的 `-m 'not live'` ⇒ 两遍都自己带 `not live`。

两遍各自报数(墙钟 · pytest 末行),任一红即红(rc=1)。

用法:
    uv run python scripts/run_unit_two_pass.py [--workers 8] [--keep-logs DIR]
"""

from __future__ import annotations

import argparse
import contextlib
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

#: 并行进程数缺省 8(2026-11-12 总控:别把机器吃满到别的批的测试超时)
DEFAULT_WORKERS = 8
_BASE = ["uv", "run", "pytest", "tests/unit", "-q", "-p", "no:cacheprovider"]


def two_pass_cmds(
    workers: int = DEFAULT_WORKERS, files: list[str] | None = None
) -> list[tuple[str, list[str]]]:
    """两遍的命令;`files` 给了 ⇒ 只对这几个用例文件跑两遍(⑥ · 施工代理与评审者跑相关用例用 · 并行守卫照样生效)."""
    base = [*_BASE[:3], *files, *_BASE[4:]] if files else _BASE
    return [
        (
            "单测·并行遍",
            [*base, "-n", str(workers), "--dist", "loadfile", "-m", "not live and not serial"],
        ),
        ("单测·串行遍(连库清单)", [*base, "-m", "serial and not live"]),
    ]


#: `--files` 模式下 rc=5(这几个文件在这一遍里一条都没选中 · 例:全不连库 ⇒ 串行遍为空)不算红
FILES_OK_RCS = (0, 5)


@dataclass
class PassResult:
    name: str
    cmd: list[str]
    rc: int
    wall: float
    output: str
    #: 这一遍完整输出落在哪个文件(含失败用例的断言与回溯 · 起不来的那一遍 ⇒ None)
    log: Path | None = None

    @property
    def summary(self) -> str:
        """pytest 末行(`N passed …`)· 没有就取最后一行非空输出."""
        lines = [ln for ln in self.output.strip().splitlines() if ln.strip()]
        for ln in reversed(lines):
            if " in " in ln and ("passed" in ln or "failed" in ln or "error" in ln):
                return ln.strip("= ").strip()
        return lines[-1] if lines else "(无输出)"

    @property
    def ok(self) -> bool:
        return self.rc == 0


def run_two_pass(
    cwd: Path,
    cmds: Sequence[tuple[str, list[str]]],
    *,
    log_dir: Path | None = None,
    env_extra: dict[str, str] | None = None,
) -> list[PassResult]:
    """两条命令同时起、都等完 ⇒ 各自的 rc / 墙钟 / 输出(输出先落盘再读回 · 两条管道不互相堵).

    起不来的那一遍(找不到 `uv` 之类的 `OSError`)不抛:按红算 —— rc=127 + 一句原因(与 `land_worktree._run` 同口径),
    另一遍照常跑完、照常报数(2026-11-12 独立评审)。
    """
    tmp = log_dir or Path(tempfile.mkdtemp(prefix="unit_two_pass_"))
    tmp.mkdir(parents=True, exist_ok=True)
    procs: list[tuple[str, list[str], subprocess.Popen[bytes], Any, Path, float]] = []
    out: list[PassResult] = []
    failed: list[PassResult] = []
    for i, (name, cmd) in enumerate(cmds):
        log = tmp / f"pass{i}.log"
        fh = log.open("wb")  # 子进程直接写这个句柄(字节原样 · 子进程的输出已是 UTF-8)
        t0 = time.monotonic()
        try:
            p = subprocess.Popen(  # noqa: S603 · 命令全是本脚本字面量
                list(cmd),
                cwd=cwd,
                stdout=fh,
                stderr=subprocess.STDOUT,
                env={**os.environ, **(env_extra or {})},
            )
        except OSError as e:
            fh.close()
            failed.append(PassResult(name, list(cmd), 127, 0.0, f"起不来:{type(e).__name__}: {e}"))
            continue
        procs.append((name, list(cmd), p, fh, log, t0))
    for name, cmd, p, fh, log, t0 in procs:
        rc = p.wait()
        wall = time.monotonic() - t0
        fh.close()
        out.append(
            PassResult(
                name, cmd, rc, wall, log.read_text(encoding="utf-8", errors="replace"), log=log
            )
        )
    order = {name: i for i, (name, _c) in enumerate(cmds)}
    return sorted(out + failed, key=lambda r: order.get(r.name, 0))


# ── ⑦ 换时段预演(2026-11-26 · 设计稿 §11):记录一遍 → 盘中 · 凌晨各拨一次钟跑时刻敏感清单 → 只报「拨了才红」──
#: 与 `tests/conftest.py` 的 `CLOCK_AT_ENV` / `CLOCK_RECORD_ENV` 同名(conftest 不被本脚本 import)
CLOCK_AT_ENV = "CHINA_INVEST_TEST_CLOCK_AT"
CLOCK_RECORD_ENV = "CHINA_INVEST_TEST_CLOCK_RECORD"
CLOCK_SWEEP_AT = ("10:30", "02:30")  # 盘中一拍 · 凌晨一拍


def red_ids(out: str) -> set[str]:
    """pytest 短摘要里红的 nodeid(与 `land_worktree.red_nodeids` 同口径)."""
    return {
        ln.split(" ", 1)[1].split(" - ", 1)[0].strip()
        for ln in out.splitlines()
        if ln.startswith(("FAILED ", "ERROR "))
    }


#: 集成用例的记录 / 拨钟命令(与合入门 `INTEG_CMD` 同口径 · 单进程)
INTEG_BASE = ["uv", "run", "pytest", "-q", "-p", "no:cacheprovider"]
#: 一遍「跑成了」的样子:rc 0(全过)/ 1(有红 —— 红本身是要看的)· 拨钟那几遍另认 5(这几条在这一遍一条没选中)
_RAN_RCS = (0, 1)


def run_problem(results: Sequence[PassResult], *, allow_empty: bool = False) -> str | None:
    """这几遍有没有「没跑成」(评审回修 3:原来没跑成也印 `[ok]`)⇒ 说明;都跑成了 ⇒ None.

    没跑成 = rc 不在 0 / 1(`allow_empty` 时另认 5)· 输出里有 `ERROR:` 开头的行(pytest 用法错 / 文件找不到)·
    没有 pytest 末行(`N passed` / `failed` / `deselected` / `no tests ran`)。
    """
    ok_rcs = (*_RAN_RCS, 5) if allow_empty else _RAN_RCS
    for r in results:
        if r.rc not in ok_rcs:
            return f"{r.name} rc={r.rc}(没跑成):{r.summary[:160]}"
        bad = [ln for ln in r.output.splitlines() if ln.startswith("ERROR:")]
        if bad:
            return f"{r.name}:{bad[0][:160]}"
        tail = r.output[-2000:]
        if not any(k in tail for k in ("passed", "failed", "deselected", "no tests ran", "error")):
            return f"{r.name} 没有 pytest 末行(没跑完?):{r.summary[:160]}"
    return None


def _read_seen(prefix: Path) -> tuple[set[str], int]:
    """记录模式落下的清单(每个进程一份 `seen.<进程>.<pid>`)⇒ (用例集合, 文件份数)."""
    seen: set[str] = set()
    files = sorted(prefix.parent.glob(prefix.name + ".*"))
    for f in files:
        seen |= {ln.strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()}
    return seen, len(files)


def clock_sweep(
    workers: int, base: Path, *, integration: bool = False
) -> tuple[int, dict[str, list[str]]]:
    """⇒ (rc, {时刻: 拨了才红的用例})· rc 0 = 跑成了且没有拨了才红的 · 1 = 有拨了才红的 · 2 = 没跑成.

    「真没有时刻敏感用例」(记录遍跑成、记录文件在、清单为空)⇒ 0;「没跑成」(记录遍崩了 / 没产出记录文件 /
    拨钟那几遍起不来)⇒ 2 —— 两种分得开(评审回修 3)。`integration` ⇒ 另扫 `tests/integration`(单进程)。
    """
    rec = base / "clock_record" / "seen"
    r0 = run_two_pass(
        ROOT,
        two_pass_cmds(workers),
        log_dir=base / "record",
        env_extra={CLOCK_RECORD_ENV: str(rec)},
    )
    if integration:
        r0 += run_two_pass(
            ROOT,
            [("集成·记录", [*INTEG_BASE, "tests/integration", "-m", "not slow"])],
            log_dir=base / "record_integ",
            env_extra={CLOCK_RECORD_ENV: str(rec)},
        )
    why = run_problem(r0)
    if why:
        print(f"[拨钟] 🔴 记录那一遍没跑成 ⇒ 不报「没有时刻敏感用例」:{why}")
        return 2, {}
    seen, n_files = _read_seen(rec)
    if n_files == 0:
        print(
            f"[拨钟] 🔴 记录那一遍没产出记录文件({rec}.*)⇒ 记录模式没生效(conftest 没装上?)—— 不是全绿"
        )
        return 2, {}
    base_red = set().union(*(red_ids(r.output) for r in r0)) if r0 else set()
    print(
        f"[拨钟] 记录一遍:{len(seen)} 条用例取过业务时钟(时刻敏感清单 · 记录文件 {n_files} 份)· 不拨时红 {len(base_red)} 条"
    )
    if not seen:
        print("[拨钟] 记录遍跑成了、记录文件在、清单为空 ⇒ 真没有取过业务时钟的用例")
        return 0, {}
    unit = sorted(n for n in seen if not n.startswith("tests/integration/"))
    integ = sorted(n for n in seen if n.startswith("tests/integration/"))
    only: dict[str, list[str]] = {}
    for at in CLOCK_SWEEP_AT:
        rs: list[PassResult] = []
        tag = at.replace(":", "")
        if unit:
            argfile = base / "clock_sensitive.txt"
            argfile.write_text("\n".join(unit) + "\n", encoding="utf-8")
            rs += run_two_pass(
                ROOT,
                two_pass_cmds(workers, [f"@{argfile}"]),
                log_dir=base / f"at_{tag}",
                env_extra={CLOCK_AT_ENV: at},
            )
        if integ:
            argi = base / "clock_sensitive_integ.txt"
            argi.write_text("\n".join(integ) + "\n", encoding="utf-8")
            rs += run_two_pass(
                ROOT,
                [("集成·拨钟", [*INTEG_BASE, f"@{argi}", "-m", "not live"])],
                log_dir=base / f"at_{tag}_integ",
                env_extra={CLOCK_AT_ENV: at},
            )
        why = run_problem(rs, allow_empty=True)
        if why:
            print(f"[拨钟] 🔴 北京 {at} 那几遍没跑成 ⇒ 不是全绿:{why}")
            return 2, only
        reds = set().union(*(red_ids(r.output) for r in rs)) if rs else set()
        only[at] = sorted(reds - base_red)
        print(f"[拨钟] 北京 {at}:红 {len(reds)} 条 · 其中拨了才红 {len(only[at])} 条")
        for n in only[at][:30]:
            print(f"      {n}")
    return (1 if any(only.values()) else 0), only


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="单测两遍同时跑(并行遍 + 串行连库遍)")
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并行遍进程数(缺省 8)")
    ap.add_argument("--keep-logs", type=Path, default=None, help="两遍的完整输出落到这个目录")
    ap.add_argument(
        "--files",
        nargs="+",
        default=None,
        metavar="用例文件",
        help="只对这几个用例文件跑两遍(相关子集 · 新加的连库用例没进清单会在并行遍当场红)",
    )
    ap.add_argument(
        "--clock-sweep",
        action="store_true",
        help="⑦ 换时段预演:记录一遍时刻敏感清单 → 拨到盘中 10:30 · 凌晨 02:30 各跑一遍 → 只报「拨了才红」",
    )
    ap.add_argument(
        "--integration",
        action="store_true",
        help="和 --clock-sweep 一起用:另扫 tests/integration(单进程 · 当初的实证用例是集成用例)",
    )
    a = ap.parse_args(argv)
    if a.clock_sweep:
        os.environ.setdefault("CHINA_INVEST_TEST_LOCK_WAIT_SEC", "1800")
        base = a.keep_logs or Path(tempfile.mkdtemp(prefix="clock_sweep_"))
        rc, _only = clock_sweep(a.workers, base, integration=a.integration)
        verdict = {0: "没有拨了才红的", 1: "有拨了才红的用例"}.get(rc, "没跑成(见上面 🔴 行)")
        print(f"[拨钟] 日志与清单在 {base} · {verdict}")
        return rc
    os.environ.setdefault("CHINA_INVEST_TEST_LOCK_WAIT_SEC", "1800")
    t0 = time.monotonic()
    res = run_two_pass(ROOT, two_pass_cmds(a.workers, a.files), log_dir=a.keep_logs)
    ok_rcs = FILES_OK_RCS if a.files else (0,)
    for r in res:
        ok = r.rc in ok_rcs
        print(f"[{'ok' if ok else 'RED'}] {r.name}({r.wall:.0f}s):{r.summary}")
        if not ok and r.log is not None:
            # 台账 #1201:红的那一遍完整输出(断言信息 · 回溯)在哪 —— 没给 --keep-logs 时落在临时目录,不印就找不到
            print(f"      完整输出(含断言与回溯):{r.log}")
    all_ok = all(r.rc in ok_rcs for r in res)
    print(f"[总] 墙钟 {time.monotonic() - t0:.0f}s · {'全绿' if all_ok else '有红'}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
