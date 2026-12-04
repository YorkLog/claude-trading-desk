"""退役前的活引用普查(RETRO §4 F11 · 2026-10-14 · 只读 · 带 `--selftest`).

病(族 F11 · 载体退役):一个对象(job id · 表名 · 卡 key · 函数名 · 任务名 · 技能簇 slug)退役时,
代码删了而 spec / 技能簇 / 配置 / SELF_CHECKS / 生成件里还在教 LLM 去调它(`audit_spec_dead_refs` 只扫 spec 面 ·
`audit_meta_files` 只扫元文件死引用)——「退役提交必附活引用普查输出,引用未归零的每条要么同批改、要么写明为什么留」。

用法:
    uv run python scripts/retire_check.py <对象名> [<对象名> ...]      # 每个名字一张表 · 有活引用 ⇒ exit 1
    uv run python scripts/retire_check.py --selftest                   # 真实犯案形态必须抓得住 · 噪声源必须排除

判据:在 `_SCAN_ROOTS` 里逐行找**原词**(大小写敏感 · 不做词形);每条命中按形态分三类 ——
    `live`  = 代码 / 配置 / spec 正文里的引用(退役时必须处理)
    `note`  = 注释 / 墓碑(行首 `#` 或含 🪦 · 行内「已退役 / 已删 / 退役」字样 · 钉不复活的断言 `assert not hasattr`)—— 留档,不算活
    `gen`   = `docs/generated/**`(生成件 · 重跑生成器会自己消失,不用手改)
排除:`docs/archive/**` · `_retired/**` · `__pycache__` · `.venv` · 本脚本自己。

不核什么:名字做了别名 / 字符串拼接(`f"{prefix}_x"`)的间接引用 —— 那是语义,靠人;退役后要再跑一次确认归零。
"""

from __future__ import annotations

import contextlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SCAN_ROOTS: tuple[str, ...] = (
    "src",
    "scripts",
    "tests",
    "cowork-projects-source",
    "backups/skills_global",
    "backups/layer1_stubs",
    "config",
    "docs/SYSTEM_SELF_CHECKS.md",
    "docs/generated",
    ".claude/hooks",
    ".claude/rules",
    "knowledge-base",
)
_EXCLUDE_PARTS = ("docs/archive", "_retired", "__pycache__", ".venv", "node_modules", ".git")
_TEXT_SUFFIX = {".py", ".md", ".yaml", ".yml", ".json", ".toml", ".sql", ".txt", ".html", ".ps1"}
_NOTE_RE = re.compile(
    r"🪦|已退役|已删|退役于|退役\b|已随 .{1,40}退役|dead code|墓碑|not hasattr\(|assert not |钉不复活"
)


def _iter_files(root: Path = ROOT) -> list[Path]:
    """扫描根下的文字文件(`root` 可注入 · `audit_object_registry` 复用同一张扫描根 · 2026-11-23 W9)."""
    out: list[Path] = []
    me = Path(__file__).resolve()
    for r in _SCAN_ROOTS:
        p = root / r
        if not p.exists():
            continue
        files = [p] if p.is_file() else sorted(p.rglob("*"))
        for f in files:
            if not f.is_file() or f.suffix.lower() not in _TEXT_SUFFIX or f.resolve() == me:
                continue
            rel = f.relative_to(root).as_posix()
            if any(x in rel for x in _EXCLUDE_PARTS):
                continue
            out.append(f)
    return out


def classify(rel: str, line: str) -> str:
    """一条命中的形态:`gen` / `note` / `live`(纯函数)."""
    if rel.startswith("docs/generated/"):
        return "gen"
    s = line.strip()
    if s.startswith("#") or s.startswith("//") or s.startswith("<!--") or _NOTE_RE.search(s):
        return "note"
    if rel.endswith(".md") and s.startswith(">") and _NOTE_RE.search(s):
        return "note"
    return "live"


def census(
    name: str, files: list[Path] | None = None, root: Path = ROOT
) -> dict[str, list[tuple[str, int, str]]]:
    """{kind: [(相对路径, 行号, 行文本)]}(纯函数 · 文件列表与仓根可注入)."""
    hits: dict[str, list[tuple[str, int, str]]] = {"live": [], "note": [], "gen": []}
    for f in files if files is not None else _iter_files(root):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if name not in text:
            continue
        rel = f.relative_to(root).as_posix() if f.is_absolute() and root in f.parents else str(f)
        for n, line in enumerate(text.splitlines(), 1):
            if name in line:
                hits[classify(rel, line)].append((rel, n, line.strip()[:140]))
    return hits


def render(name: str, hits: dict[str, list[tuple[str, int, str]]]) -> str:
    live, note, gen = hits["live"], hits["note"], hits["gen"]
    head = f"[retire_check] `{name}` · live {len(live)} · note {len(note)} · gen {len(gen)}"
    lines = [head]
    for _kind, rows, label in (
        ("live", live, "🔴 活引用(退役前必须处理:同批改,或写明为什么留)"),
        ("note", note, "⚪ 注释 / 墓碑(留档 · 不算活)"),
        ("gen", gen, "🧾 生成件(重跑 gen_system_map 自消)"),
    ):
        if not rows:
            continue
        lines.append(f"  — {label} —")
        lines.extend(f"    {rel}:{n}  {txt}" for rel, n, txt in rows[:60])
        if len(rows) > 60:
            lines.append(f"    … 另 {len(rows) - 60} 条")
    return "\n".join(lines)


def selftest() -> bool:
    """真实犯案形态必须抓得住(live 引用)· 注释 / 墓碑 / 生成件必须分开 · 排除面不许把真引用吃掉."""
    import tempfile

    ok = True
    d = Path(tempfile.mkdtemp(prefix="retire_check_selftest_"))
    try:
        (d / "src").mkdir()
        (d / "docs" / "generated").mkdir(parents=True)
        (d / "src" / "a.py").write_text(
            "from x import dead_fn\n# dead_fn 已退役(🪦)\nresult = dead_fn()\n", encoding="utf-8"
        )
        (d / "docs" / "generated" / "JOBS.md").write_text("| dead_fn | job |\n", encoding="utf-8")
        files = [d / "src" / "a.py", d / "docs" / "generated" / "JOBS.md"]
        # 注入文件列表时 rel 不在 ROOT 下 ⇒ 用绝对串;classify 按子串判生成件
        hits: dict[str, list[tuple[str, int, str]]] = {"live": [], "note": [], "gen": []}
        for f in files:
            rel = f.relative_to(d).as_posix()
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if "dead_fn" in line:
                    hits[classify(rel, line)].append((rel, n, line))
        checks = [
            ("live 抓到 import + 调用两条", len(hits["live"]) == 2),
            ("🪦 注释归 note 不算活", len(hits["note"]) == 1),
            ("生成件归 gen", len(hits["gen"]) == 1),
            ("classify:行首 # 是 note", classify("src/x.py", "# foo dead_fn") == "note"),
            (
                "classify:含「已退役」是 note",
                classify("spec.md", "dead_fn 已退役于 10-14") == "note",
            ),
            ("classify:普通代码是 live", classify("src/x.py", "y = dead_fn()") == "live"),
            ("classify:生成件是 gen", classify("docs/generated/X.md", "dead_fn") == "gen"),
        ]
        for label, passed in checks:
            print(f"  {'✅' if passed else '❌'} {label}")
            ok = ok and passed
        # 真仓反向:本仓一定还活着的符号要能数到 live ≥1;随机串必须 0
        real = census("quick_check")
        probe_ok = len(real["live"]) >= 1
        print(f"  {'✅' if probe_ok else '❌'} 真仓探针 `quick_check` live={len(real['live'])}(≥1)")
        ok = ok and probe_ok
        none = census("zz_no_such_symbol_9f3a")
        none_ok = not any(none.values())
        print(f"  {'✅' if none_ok else '❌'} 随机串 0 命中")
        ok = ok and none_ok
    finally:
        import shutil

        shutil.rmtree(d, ignore_errors=True)
    print(f"[selftest] {'PASS' if ok else 'FAIL'}")
    return ok


def main(argv: list[str]) -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    if "--selftest" in argv:
        return 0 if selftest() else 3
    names = [a for a in argv if not a.startswith("-")]
    if not names:
        print(__doc__)
        return 2
    files = _iter_files()
    rc = 0
    for name in names:
        hits = census(name, files)
        print(render(name, hits))
        if hits["live"]:
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
