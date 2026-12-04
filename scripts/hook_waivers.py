#!/usr/bin/env python
"""钩子豁免台账 `docs/hook_waivers.yaml` 的读写口 + 钩子异常日志读口(DEC-314 · 设计稿 §5.5 · 2026-10-29).

## 它管什么

规则守门钩子(G1 写入门 `rule_write_guard` · G2 落盘门 `rule_post_guard` · G3 收尾门 `ship_closeout_check`)
与部署 / 合入脚本(G5 `deploy_prod_migration` · `land_worktree`)拦下来的东西,**唯一出口 = 在台账里写一条豁免**
(哪道门 · 哪个文件 · 理由 ≥20 字 · 日期 · 会话)。台账放 `docs/`(不放 `config/` —— 那是生产面;不放 `var/` ——
判断性内容不进 var · 铁律 39.3)。18:20 运维日报逐条念当日豁免 + 钩子异常次数(`digest()` · 主会话接线)。

- **永远读写主检出那一份**(`main_root()` 从任何 worktree 反推主检出):锁开关是全局的,worktree 里的副本不算数。
- 豁免**当日有效**(北京日期 = `date` 字段);`session` 写了就只放过那个会话(前 8 位比)· 空或 `*` = 不限会话。
- 理由 <20 字 / 缺字段 ⇒ 这条无效(不放行 · `digest()` 报出来)。
- 钩子自身出错一律放行并记一笔 `var/hook_errors.jsonl`(`log_hook_error` · 坏钩子绝不卡住投资任务 · §5.5 第 2 条)。

## 门名(gate)

`G1`(退役说法 / 方法库判定句 / 生成块 / 登记表 / 新 DEC 节)· `G1-hooks`(钩子接线与脚本)· `G1′`(主检出锁 · 也写 `G1p` / `G1'`)·
`G2` · `G2-hooks` · `G3` 或 `G3-<编号>`(收尾门某一条 · 如 `G3-②`)· `G5`(部署门)· `land`(禁重启窗内合入)·
`SKIP_CLOSEOUT`(急救环境变量 · 自动记)· `G3-auto`(收尾门连拦封顶后自动放行 · 自动记)。
`gate` 写门族(`G3`)放过该族全部编号;`file` 支持 `*` 通配(fnmatch · 相对检出根 · 正斜杠)。

用法:
    python scripts/hook_waivers.py --digest [YYYY-MM-DD]   # 日报读数(当日豁免 · 无效条目 · 锁状态 · 钩子异常)
    python scripts/hook_waivers.py --selftest

只依赖标准库 + PyYAML(钩子用系统 python 调它 · 不 import 项目包)。
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import fnmatch
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

WAIVERS_REL = "docs/hook_waivers.yaml"
ERRORS_REL = "var/hook_errors.jsonl"
STATE_REL = "var/hook_state"
REASON_MIN = 20
BJ = _dt.timezone(_dt.timedelta(hours=8))
_FIELDS = ("gate", "file", "reason", "date")


def today_bj(now: _dt.datetime | None = None) -> str:
    return (now or _dt.datetime.now(BJ)).astimezone(BJ).date().isoformat()


def main_root(start: Path) -> Path:
    """任一检出(主检出 / linked worktree)里的路径 → 主检出根;不在 git 检出里 ⇒ 原样返回 start.

    纯文件系统:`.git` 是目录 ⇒ 这里就是主检出;是文件(`gitdir: …/.git/worktrees/<名>`)⇒ 读 `commondir` 回到主仓 `.git` 的上一级。
    与 `git rev-parse --git-common-dir` 同义(钩子不起子进程 · `rule_write_guard --selftest` 交叉核过)。
    """
    p = start if start.is_dir() else start.parent
    for d in (p, *p.parents):
        g = d / ".git"
        if g.is_dir():
            return d
        if g.is_file():
            try:
                line = g.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                return d
            if not line.startswith("gitdir:"):
                return d
            gitdir = Path(line.split(":", 1)[1].strip())
            if not gitdir.is_absolute():
                gitdir = (d / gitdir).resolve()
            common = gitdir
            cd = gitdir / "commondir"
            if cd.is_file():
                with contextlib.suppress(OSError):
                    rel = cd.read_text(encoding="utf-8").strip()
                    common = (gitdir / rel).resolve()
            return common.parent if common.name == ".git" else d
    return start


def waivers_path(root: Path) -> Path:
    return main_root(root) / WAIVERS_REL


def _as_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("on", "true", "yes", "1")


def load(path: Path) -> dict[str, Any]:
    """台账 → {main_checkout_lock: bool, waivers: [dict], problems: [str]};文件不在 / 解析失败 ⇒ 锁 off · 无豁免 · problems 记原因."""
    if not path.exists():
        return {
            "main_checkout_lock": False,
            "closeout_hard": False,
            "waivers": [],
            "problems": [f"台账不存在:{path}"],
        }
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        return {
            "main_checkout_lock": False,
            "closeout_hard": False,
            "waivers": [],
            "problems": [f"台账读不到:{e}"],
        }
    return loads(text)


def loads(text: str) -> dict[str, Any]:
    """纯函数:台账文本 → 同 `load()`(G1 用它判「这次编辑之后」的锁与豁免)."""
    out: dict[str, Any] = {
        "main_checkout_lock": False,
        "closeout_hard": False,
        "waivers": [],
        "problems": [],
    }
    try:
        import yaml  # 系统 python 也装着(钩子同款)

        data = yaml.safe_load(text) or {}
    except Exception as e:  # noqa: BLE001 · 坏台账不许拦人 —— 锁按 off、豁免按无
        out["problems"].append(f"台账解析失败:{type(e).__name__}: {str(e)[:120]}")
        return out
    if not isinstance(data, dict):
        out["problems"].append("台账顶层不是映射")
        return out
    out["main_checkout_lock"] = _as_bool(data.get("main_checkout_lock", False))
    #: G3 收尾门硬档开关(off ⇒ 硬档照旧「只拦一次」· 主会话合入后改 on)
    out["closeout_hard"] = _as_bool(data.get("closeout_hard", False))
    ws = data.get("waivers") or []
    if not isinstance(ws, list):
        out["problems"].append("waivers 不是列表")
        ws = []
    for w in ws:
        if isinstance(w, dict):
            out["waivers"].append({k: ("" if v is None else str(v)) for k, v in w.items()})
        else:
            out["problems"].append(f"waivers 条目不是映射:{str(w)[:60]}")
    return out


def lock_on(root: Path) -> bool:
    return bool(load(waivers_path(root))["main_checkout_lock"])


def waiver_problem(w: dict[str, str]) -> str | None:
    """一条豁免是否有效 —— 无效的原因;有效 ⇒ None."""
    miss = [f for f in _FIELDS if not str(w.get(f) or "").strip()]
    if miss:
        return f"缺字段 {'/'.join(miss)}"
    if len(str(w.get("reason") or "").strip()) < REASON_MIN:
        return f"理由不足 {REASON_MIN} 字"
    try:
        _dt.date.fromisoformat(str(w.get("date")).strip())
    except ValueError:
        return "date 不是 YYYY-MM-DD"
    return None


def norm_gate(g: str) -> str:
    return str(g or "").strip().replace("′", "p").replace("'", "p").upper()


def norm_file(f: str) -> str:
    return str(f or "").strip().replace("\\", "/").lstrip("./")


def gate_matches(waiver_gate: str, gate: str) -> bool:
    wg, g = norm_gate(waiver_gate), norm_gate(gate)
    return bool(wg) and (wg == g or g.startswith(wg + "-"))


def file_matches(waiver_file: str, rel: str) -> bool:
    wf, r = norm_file(waiver_file), norm_file(rel)
    return wf in ("*", "") or wf == r or fnmatch.fnmatch(r, wf)


def session_matches(waiver_session: str, session: str) -> bool:
    ws = str(waiver_session or "").strip()
    if ws in ("", "*"):
        return True
    s = str(session or "").strip()
    return bool(s) and (s.startswith(ws[:8]) or ws.startswith(s[:8]))


def find_waiver(
    waivers: list[dict[str, str]],
    gate: str,
    rel: str,
    session: str = "",
    today: str | None = None,
) -> dict[str, str] | None:
    """纯函数:当日有效、门 / 文件 / 会话都对得上的第一条豁免;没有 ⇒ None."""
    day = today or today_bj()
    for w in waivers:
        if waiver_problem(w):
            continue
        if str(w.get("date")).strip() != day:
            continue
        if (
            gate_matches(w.get("gate", ""), gate)
            and file_matches(w.get("file", ""), rel)
            and session_matches(w.get("session", ""), session)
        ):
            return w
    return None


def waived(root: Path, gate: str, rel: str, session: str = "", today: str | None = None) -> bool:
    return find_waiver(load(waivers_path(root))["waivers"], gate, rel, session, today) is not None


def snippet(gate: str, rel: str, session: str, today: str | None = None) -> str:
    """拦截消息里给的一行豁免样板(照抄改理由即可)."""
    return (
        "  - {gate: "
        + json.dumps(gate, ensure_ascii=False)
        + ", file: "
        + json.dumps(norm_file(rel) or "*", ensure_ascii=False)
        + ', reason: "<为什么这次不按门走 · ≥20 字>", date: '
        + json.dumps(today or today_bj())
        + ", session: "
        + json.dumps(str(session or "")[:8])
        + "}"
    )


class _FileLock:
    """台账追加用的粗锁(O_EXCL 锁文件 · 拿不到 1 秒后照写 —— 锁只防交错,不许拦人)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.fd: int | None = None

    def __enter__(self) -> _FileLock:
        with contextlib.suppress(OSError):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(20):
            try:
                self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                with contextlib.suppress(OSError):
                    if time.time() - self.path.stat().st_mtime > 30:  # 残锁
                        self.path.unlink()
                time.sleep(0.05)
            except OSError:
                return self
        return self

    def __exit__(self, *exc: object) -> None:
        if self.fd is not None:
            with contextlib.suppress(OSError):
                os.close(self.fd)
            with contextlib.suppress(OSError):
                self.path.unlink()


def append_waiver(
    root: Path,
    *,
    gate: str,
    file: str,
    reason: str,
    session: str = "",
    by: str = "",
    date: str | None = None,
) -> dict[str, str]:
    """往主检出台账末尾追加一条(保留注释 · 每条一行流式映射)· 返回写入的条目.

    台账约定 `waivers:` 是最后一个键 ⇒ 追加的 `  - {…}` 行归它;遇到 `waivers: []` 先改成 `waivers:`。
    """
    path = waivers_path(root)
    entry = {
        "gate": gate,
        "file": norm_file(file) or "*",
        "reason": reason.strip(),
        "date": date or today_bj(),
        "session": str(session or "")[:8],
    }
    if by:
        entry["by"] = by
    line = (
        "  - {"
        + ", ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in entry.items())
        + "}\n"
    )
    with _FileLock(main_root(root) / STATE_REL / "hook_waivers.lock"):
        text = path.read_text(encoding="utf-8") if path.exists() else _SKELETON
        lines = text.splitlines(keepends=True)
        for i, ln in enumerate(lines):
            if ln.rstrip() == "waivers: []":
                lines[i] = "waivers:\n"
        text = "".join(lines)
        if "\nwaivers:" not in "\n" + text:
            text += ("" if text.endswith("\n") else "\n") + "waivers:\n"
        if not text.endswith("\n"):
            text += "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + line, encoding="utf-8")
    return entry


def log_hook_error(root: Path, hook: str, exc: BaseException | str, where: str = "") -> None:
    """钩子自身出错 ⇒ 记一笔(时间 · 钩子 · 异常类 · 前 200 字)· 写不进也不抛."""
    rec = {
        "ts": _dt.datetime.now(BJ).isoformat(timespec="seconds"),
        "hook": hook,
        "exc": exc if isinstance(exc, str) else type(exc).__name__,
        "msg": ("" if isinstance(exc, str) else str(exc))[:200],
        "where": where[:80],
    }
    with contextlib.suppress(OSError):
        p = main_root(root) / ERRORS_REL
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def hook_errors(root: Path, day: str | None = None) -> list[dict[str, str]]:
    p = main_root(root) / ERRORS_REL
    if not p.exists():
        return []
    d = day or today_bj()
    out: list[dict[str, str]] = []
    with contextlib.suppress(OSError):
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if str(rec.get("ts", "")).startswith(d):
                out.append(rec)
    return out


LEDGER_REL = f"{STATE_REL}/ledger.jsonl"


def ledger_append(root: Path, rec: dict[str, Any]) -> None:
    """G2 归属账(谁在什么时刻碰了哪个生产面文件 · 别的会话的改动不算给本次调用)· 写不进不抛.

    记录形状:`{t, kind: edit|bash_open|bash_close|land, session, …}`(edit: path · bash_*: id[, paths] · land: t0 / t1 / paths)。
    G1 写入放行时记 edit;G2 拍快照时记 bash_open、比完记 bash_close;`land_worktree --apply` 记 land。只留最近一天。
    """
    with contextlib.suppress(Exception):
        p = main_root(root) / LEDGER_REL
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() and p.stat().st_size > 2_000_000:
            cut = time.time() - 86400
            keep = []
            for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                with contextlib.suppress(ValueError):
                    if float(json.loads(ln).get("t") or 0) >= cut:
                        keep.append(ln)
            p.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": time.time(), **rec}, ensure_ascii=False) + "\n")


def ledger_read(root: Path, since: float) -> list[dict[str, Any]]:
    """归属账里 t ≥ since 的记录(只读尾部 400KB)."""
    p = main_root(root) / LEDGER_REL
    out: list[dict[str, Any]] = []
    with contextlib.suppress(OSError), p.open("rb") as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - 400_000))
        for ln in fh.read().decode("utf-8", errors="replace").splitlines():
            with contextlib.suppress(ValueError, TypeError):
                rec = json.loads(ln)
                if float(rec.get("t") or 0) >= since:
                    out.append(rec)
    return out


def digest(day: str | None = None, root: Path | None = None) -> dict[str, Any]:
    """18:20 日报读口:{day, lock, waivers(当日有效), invalid(当日 / 无日期的无效条目), errors{钩子: 次数}, lines[人话]}."""
    r = main_root(root or Path(__file__).resolve().parents[1])
    d = day or today_bj()
    data = load(waivers_path(r))
    valid = [w for w in data["waivers"] if not waiver_problem(w) and w.get("date") == d]
    invalid = [
        (w, waiver_problem(w))
        for w in data["waivers"]
        if waiver_problem(w) and str(w.get("date") or d) == d
    ]
    errs: dict[str, int] = {}
    for e in hook_errors(r, d):
        errs[str(e.get("hook"))] = errs.get(str(e.get("hook")), 0) + 1
    lines = [
        f"钩子守门 · 主检出锁 {'开' if data['main_checkout_lock'] else '关'} · 收尾门硬档 {'开' if data['closeout_hard'] else '关'}"
        + f" · 当日豁免 {len(valid)} 条"
        + (f" · 无效 {len(invalid)} 条" if invalid else "")
        + (
            f" · 钩子异常 {sum(errs.values())} 次({' · '.join(f'{k}×{v}' for k, v in sorted(errs.items()))})"
            if errs
            else ""
        )
    ]
    lines += [
        f"  豁免 {w.get('gate')} · {w.get('file')} · {str(w.get('reason'))[:60]} · 会话 {str(w.get('session') or '-')[:8]}"
        for w in valid
    ]
    lines += [f"  ⚠️ 无效豁免({why}):{str(w)[:80]}" for w, why in invalid]
    lines += [f"  ⚠️ {p}" for p in data["problems"]]
    return {
        "day": d,
        "lock": data["main_checkout_lock"],
        "closeout_hard": data["closeout_hard"],
        "waivers": valid,
        "invalid": [w for w, _ in invalid],
        "errors": errs,
        "problems": data["problems"],
        "lines": lines,
    }


_SKELETON = "main_checkout_lock: off\nwaivers:\n"


def _selftest() -> int:
    import tempfile

    bad = 0
    td = Path(tempfile.mkdtemp())
    (td / ".git").mkdir()
    (td / "docs").mkdir()
    (td / WAIVERS_REL).write_text(
        "# 说明\nmain_checkout_lock: off\nwaivers: []\n", encoding="utf-8"
    )
    today = today_bj()

    def ok(cond: bool, name: str) -> None:
        nonlocal bad
        print(("  ✅ " if cond else "  ❌ ") + name)
        bad += 0 if cond else 1

    ok(lock_on(td) is False, "空台账 ⇒ 锁 off")
    ok(not waived(td, "G1", "src/x.py"), "空台账 ⇒ 不放行")
    append_waiver(td, gate="G1", file="src/x.py", reason="短", session="abc")
    ok(not waived(td, "G1", "src/x.py", "abcdef12"), "理由 <20 字 ⇒ 无效不放行")
    append_waiver(
        td,
        gate="G1",
        file="src/*.py",
        reason="这是一条足够长的理由,说明为什么这次不按门走",
        session="abcdef12",
    )
    ok(waived(td, "G1", "src/x.py", "abcdef1234"), "有效豁免 + 通配 + 会话前缀 ⇒ 放行")
    ok(not waived(td, "G1", "src/x.py", "zzzzzzzz"), "别的会话 ⇒ 不放行")
    ok(not waived(td, "G1", "config/x.yaml", "abcdef12"), "文件不匹配 ⇒ 不放行")
    ok(not waived(td, "G1", "src/x.py", "abcdef12", today="2000-01-01"), "非当日 ⇒ 不放行")
    append_waiver(td, gate="G3", file="*", reason="收尾门整族豁免:这一轮由主会话统一补齐清单")
    ok(waived(td, "G3-②", "scripts/audit_x.py"), "门族 G3 ⇒ 放过 G3-②")
    ok(not waived(td, "G1", "docs/x.md", "abcdef12"), "门族不串门(G3 · file * 不放 G1)")
    ok(not gate_matches("G3", "G1"), "G3 不匹配 G1")
    ok(gate_matches("G1'", "G1′") and gate_matches("G1p", "G1′"), "G1′ 三种写法等价")
    (td / WAIVERS_REL).write_text(
        (td / WAIVERS_REL)
        .read_text(encoding="utf-8")
        .replace("main_checkout_lock: off", "main_checkout_lock: on"),
        encoding="utf-8",
    )
    ok(lock_on(td) is True, "锁 on 读得出")
    data = load(td / WAIVERS_REL)
    ok(
        len(data["waivers"]) == 3 and not data["problems"],
        f"追加三条后 yaml 仍可解析(得 {len(data['waivers'])} 条)",
    )
    dg = digest(today, td)
    ok(
        len(dg["waivers"]) == 2 and len(dg["invalid"]) == 1 and dg["lock"],
        "日报读数:有效 2 · 无效 1 · 锁开",
    )
    log_hook_error(td, "rule_write_guard", ValueError("boom"))
    ok(digest(today, td)["errors"].get("rule_write_guard") == 1, "钩子异常计数")
    (td / WAIVERS_REL).write_text("main_checkout_lock: [unclosed\n", encoding="utf-8")
    ok(
        lock_on(td) is False and load(td / WAIVERS_REL)["problems"],
        "坏台账 ⇒ 锁按 off(不拦人)+ 报问题",
    )
    print(f"hook_waivers selftest · {'全过' if not bad else f'{bad} 条失败'}")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest()
    if "--digest" in argv:
        i = argv.index("--digest")
        day = argv[i + 1] if len(argv) > i + 1 and not argv[i + 1].startswith("-") else None
        for ln in digest(day)["lines"]:
            print(ln)
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
