"""净减账(重大修复 W9 · DEC-338 · W0-SPEC §8.5 · 只读 · 不设红线,只出表).

## 为什么有它

每次修复都在加东西、删得少 ⇒ 载体只增不减,下一次审计又从更大的面上翻残留。决策档案「删了什么 · 净减账」节
(号 ≥338 必带 · `dec_index_check` 格⑧)贴这张表,净增的大类各写一句理由 —— 机器只把数摆出来,判断净增值不值归人。

## 口径

`git diff -U0 --no-renames <base>`(工作树对 `<base>` · 已提交 + 未提交)∪ 未跟踪文件(整份算新增);二进制文件不计。
每一条 `+` / `-` 行按路径归大类(先中先得):

    身份件       cowork-projects-source/scheduled-tasks/_shared/**
    任务规格     cowork-projects-source/scheduled-tasks/** · backups/layer1_stubs/**
    技能簇       backups/skills_global/clusters/**
    工具说明     src/mcp_servers/**/*.py 里落在字符串常量(含 docstring · f-string)里的行(按改动前 / 后两版各自的 AST 判)
    规则登记表正文 config/rule_registry.yaml
    测试         tests/**
    src 其它     src/** 其余
    文档         CLAUDE.md · docs/**(生成件 docs/generated/** 除外)· knowledge-base/** · .claude/rules/** · .claude/skills/**
    其它         以上都不是(scripts · 其余 config · 生成件 · 钩子 …)

字符数 = 行内容的 `len()`(不含行首 `+` / `-` 与换行)。

用法:
    uv run python scripts/net_delta_ledger.py --base <ref>            # markdown 表(贴进档案)
    uv run python scripts/net_delta_ledger.py --base <ref> --json     # 机器读
    选项:--root <仓根> · --no-untracked(不算未跟踪文件)

⚠️ 判据无法区分(如实):① 挪动(一处删、一处加)记成一删一增(`--no-renames` · 净值不受影响)② 工具说明按「这一行落在字符串常量里」
算,SQL 串与报错文案也算进去 ③ 大类按路径前缀分,同一份文件里散文与代码混写(spec 里的代码块)不拆。
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: 印出的大类顺序(§8.5 的八类 + 兜底「其它」)
CATEGORIES = (
    "任务规格",
    "身份件",
    "技能簇",
    "工具说明",
    "规则登记表正文",
    "测试",
    "src 其它",
    "文档",
    "其它",
)
_TOOL_DIR = "src/mcp_servers/"
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass
class Tally:
    added_lines: int = 0
    deleted_lines: int = 0
    added_chars: int = 0
    deleted_chars: int = 0

    @property
    def net_lines(self) -> int:
        return self.added_lines - self.deleted_lines

    @property
    def net_chars(self) -> int:
        return self.added_chars - self.deleted_chars


def category_of(rel: str, *, in_string: bool = False) -> str:
    """路径(+ 这一行是否落在字符串常量里)→ 大类(纯函数 · 先中先得)."""
    p = rel.replace("\\", "/")
    if p.startswith("cowork-projects-source/scheduled-tasks/_shared/"):
        return "身份件"
    if p.startswith(("cowork-projects-source/scheduled-tasks/", "backups/layer1_stubs/")):
        return "任务规格"
    if p.startswith("backups/skills_global/clusters/"):
        return "技能簇"
    if p.startswith(_TOOL_DIR) and p.endswith(".py"):
        return "工具说明" if in_string else "src 其它"
    if p == "config/rule_registry.yaml":
        return "规则登记表正文"
    if p.startswith("tests/"):
        return "测试"
    if p.startswith("src/"):
        return "src 其它"
    if p.startswith("docs/generated/"):
        return "其它"
    if p == "CLAUDE.md" or p.startswith(
        ("docs/", "knowledge-base/", ".claude/rules/", ".claude/skills/")
    ):
        return "文档"
    return "其它"


def string_lines(src: str | None) -> set[int]:
    """源码里落在字符串常量(含 docstring / f-string)里的行号集合 · 解析不了 ⇒ 空集(这些行按代码算)."""
    if not src:
        return set()
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return set()
    out: set[int] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr) or (
            isinstance(n, ast.Constant) and isinstance(n.value, str)
        ):
            end = getattr(n, "end_lineno", None) or n.lineno
            out.update(range(n.lineno, end + 1))
    return out


LineSet = Callable[[str], set[int]]


def ledger_from_diff(
    diff_text: str, *, old_strings: LineSet, new_strings: LineSet
) -> dict[str, Tally]:
    """`git diff -U0` 文本 → {大类: 计数}(纯函数 · 字符串行集合由调用方按路径给 · 只对工具目录用)."""
    out = {c: Tally() for c in CATEGORIES}
    path = ""
    old_ln = new_ln = 0
    old_left = new_left = (
        0  # 本段 hunk 还剩几行 —— 段内以「--- 」开头的删除行(SQL 注释)不许当成文件头
    )
    old_set: set[int] = set()
    new_set: set[int] = set()
    for ln in diff_text.splitlines():
        if old_left > 0 or new_left > 0:
            if ln.startswith("+") and new_left > 0:
                t = out[category_of(path, in_string=new_ln in new_set)]
                t.added_lines += 1
                t.added_chars += len(ln[1:])
                new_ln += 1
                new_left -= 1
            elif ln.startswith("-") and old_left > 0:
                t = out[category_of(path, in_string=old_ln in old_set)]
                t.deleted_lines += 1
                t.deleted_chars += len(ln[1:])
                old_ln += 1
                old_left -= 1
            continue  # 「\ No newline at end of file」等段内注记
        if ln.startswith("diff --git "):
            path = ""
            continue
        if ln.startswith("--- "):
            a = ln[4:].strip()
            path = a[2:] if a.startswith("a/") else path
            continue
        if ln.startswith("+++ "):
            b = ln[4:].strip()
            if b.startswith("b/"):
                path = b[2:]
            is_tool = path.startswith(_TOOL_DIR) and path.endswith(".py")
            old_set = old_strings(path) if is_tool else set()
            new_set = new_strings(path) if is_tool else set()
            continue
        m = _HUNK_RE.match(ln)
        if m and path:
            old_ln, new_ln = int(m.group(1)), int(m.group(3))
            old_left = int(m.group(2)) if m.group(2) is not None else 1
            new_left = int(m.group(4)) if m.group(4) is not None else 1
    return out


def _git(root: Path, *args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(  # noqa: S603 · 参数全是字面量 + 调用方给的 ref
            ["git", "-c", "core.quotepath=false", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return 99, str(e)
    return p.returncode, p.stdout if p.returncode == 0 else (p.stderr or p.stdout)


def ledger(root: Path, base: str, *, untracked: bool = True) -> dict[str, Tally]:
    """工作树对 `base` 的净减账 · git 出错 ⇒ RuntimeError(不静默印一张 0 表)."""
    rc, out = _git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    if rc != 0:
        raise RuntimeError(f"取不到 --base {base!r}(git rc={rc})")
    rc, diff = _git(root, "diff", "-U0", "--no-color", "--no-renames", "--no-ext-diff", base)
    if rc != 0:
        raise RuntimeError(f"git diff 出错 rc={rc}:{diff[-200:]}")

    def old_src(path: str) -> set[int]:
        rc2, text = _git(root, "show", f"{base}:{path}")
        return string_lines(text if rc2 == 0 else None)

    def new_src(path: str) -> set[int]:
        try:
            return string_lines((root / path).read_text(encoding="utf-8"))
        except OSError:
            return set()

    tallies = ledger_from_diff(diff, old_strings=old_src, new_strings=new_src)
    if untracked:
        rc, names = _git(root, "ls-files", "--others", "--exclude-standard")
        if rc != 0:
            raise RuntimeError(f"git ls-files 出错 rc={rc}")
        for rel in (x.strip() for x in names.splitlines() if x.strip()):
            try:
                text = (root / rel).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue  # 二进制 / 读不了:不计(同 git diff 的二进制)
            strs = (
                string_lines(text) if rel.startswith(_TOOL_DIR) and rel.endswith(".py") else set()
            )
            for i, line in enumerate(text.splitlines(), 1):
                t = tallies[category_of(rel, in_string=i in strs)]
                t.added_lines += 1
                t.added_chars += len(line)
    return tallies


def render(tallies: dict[str, Tally], base: str) -> str:
    rows = [
        f"净减账(`scripts/net_delta_ledger.py --base {base}` · 字符数 = len())",
        "",
        "| 大类 | 新增行 | 删除行 | 净行 | 新增字符 | 删除字符 | 净字符 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    tot = Tally()
    for c in CATEGORIES:
        t = tallies[c]
        tot.added_lines += t.added_lines
        tot.deleted_lines += t.deleted_lines
        tot.added_chars += t.added_chars
        tot.deleted_chars += t.deleted_chars
        rows.append(
            f"| {c} | {t.added_lines} | {t.deleted_lines} | {t.net_lines:+d} | "
            f"{t.added_chars} | {t.deleted_chars} | {t.net_chars:+d} |"
        )
    rows.append(
        f"| **合计** | {tot.added_lines} | {tot.deleted_lines} | {tot.net_lines:+d} | "
        f"{tot.added_chars} | {tot.deleted_chars} | {tot.net_chars:+d} |"
    )
    grew = [c for c in CATEGORIES if tallies[c].net_lines > 0]
    rows.append("")
    rows.append(f"净增的大类(各写一句理由):{' · '.join(grew) if grew else '无'}")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(description="净减账(W9 · DEC-338 · 只读 · 只出表)")
    ap.add_argument("--base", required=True, help="对照的 git ref(合入前的主检出 HEAD)")
    ap.add_argument("--root", default=str(ROOT), help="仓根(缺省 = 本脚本所在的仓)")
    ap.add_argument("--json", action="store_true", help="机器读")
    ap.add_argument("--no-untracked", action="store_true", help="不算未跟踪文件")
    a = ap.parse_args(argv)
    try:
        tallies = ledger(Path(a.root), a.base, untracked=not a.no_untracked)
    except RuntimeError as e:
        print(f"[net_delta_ledger] 读不到:{e}")
        return 2
    if a.json:
        print(
            json.dumps(
                {
                    c: {**asdict(t), "net_lines": t.net_lines, "net_chars": t.net_chars}
                    for c, t in tallies.items()
                },
                ensure_ascii=False,
                indent=1,
            )
        )
    else:
        print(render(tallies, a.base))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
