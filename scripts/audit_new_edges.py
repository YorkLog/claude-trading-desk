"""分支里的「新接缝」普查(RETRO §4 F1 · 2026-10-14 · 只读 · 带 `--selftest`).

病(族 F1 · 接缝):四条最贵的缺陷全在接缝上 —— 生产方新造了一个字段 / 枚举值 / 常量 / 表列 / 卡 key,
消费方读成了另一个意思,而 `HANDOFF_SEMANTICS.md` 里没有那一行(铁律 40.1「改一条跨部件交接边之前先补一行」只靠记性)。
本脚本从一段 diff 里抽**新增**的接缝对象,逐个对 `docs/HANDOFF_SEMANTICS.md` 与 `config/data_dictionary.yaml` 找名字;
没有的列出来 —— 合并核九行里「接缝声明」那一行从此有机器面(找得到 ≠ 写对了,写对不对仍靠人读)。

用法:
    uv run python scripts/audit_new_edges.py                      # git diff main...HEAD(当前分支)
    uv run python scripts/audit_new_edges.py --base main --head fix/x
    uv run python scripts/audit_new_edges.py --diff-file some.diff   # 注入 diff 文本(测试 / 离线)
    uv run python scripts/audit_new_edges.py --selftest

抽什么(只看 `+` 行 · 只看 `src/` `config/` 下的文件):
    field     pydantic `name: ... = Field(`(写口入参 · `src/mcp_servers/**`)
    column    迁移里 `ADD COLUMN [IF NOT EXISTS] name` / `sa.Column("name"` / `CREATE TABLE name` / `op.create_table("name"`
    card_key  `*KEY_PREFIX = "..."` / `alert_key = f"<prefix>:`
    constant  模块级大写常量 `NAME = …`(≥4 字符 · 排除 `_` 开头与 `__all__`)
    enum      `Literal[...]` 里新出现的字符串值

判:每个对象在 HANDOFF(主树工作区)/ 字典(**按 head ref 读** · 分支上加的行也算)里**按原名**找(反引号内外都认);column / table 两边都没有 ⇒ 🔴(exit 1);
    其它类只有 HANDOFF 没有 ⇒ ⚠️ 提示(不红 —— 常量 / 枚举值不一定是跨部件边,由人判)。
不核什么:名字在 HANDOFF 里出现 ≠ 那一行写的是这条边;改名(旧名删 + 新名加)只抓得到新名;字符串拼接的 key 抓不到。
"""

from __future__ import annotations

import contextlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HANDOFF = ROOT / "docs" / "HANDOFF_SEMANTICS.md"
DICT = ROOT / "config" / "data_dictionary.yaml"

_RE_FILE_HDR = re.compile(r"^\+\+\+ b/(.+)$")
_RE_FIELD = re.compile(r"^\+\s{4}([a-z][a-z0-9_]*)\s*:\s*[^=\n]+=\s*Field\(")
_RE_ADD_COLUMN = re.compile(r"^\+.*ADD COLUMN (?:IF NOT EXISTS )?([a-z][a-z0-9_]*)", re.I)
_RE_SA_COLUMN = re.compile(r'^\+\s*sa\.Column\(\s*"([a-z][a-z0-9_]*)"')
_RE_CREATE_TABLE = re.compile(r"^\+.*CREATE TABLE (?:IF NOT EXISTS )?([a-z][a-z0-9_]*)", re.I)
_RE_OP_CREATE_TABLE = re.compile(r'^\+\s*op\.create_table\(\s*"([a-z][a-z0-9_]*)"')
_RE_CARD_KEY = re.compile(r'^\+\s*([A-Z0-9_]*KEY_PREFIX)\s*=\s*["\']([a-z0-9_:]+)["\']')
_RE_ALERT_KEY = re.compile(r'^\+.*alert_key\s*=\s*f?["\']([a-z0-9_]+):')
_RE_CONSTANT = re.compile(r"^\+([A-Z][A-Z0-9_]{3,})\s*(?::\s*[^=]+)?=\s*")
_RE_LITERAL = re.compile(r'Literal\[((?:\s*"[^"]+"\s*,?)+)\]')
_RE_LITERAL_VAL = re.compile(r'"([^"]+)"')
_SKIP_CONST = {"__ALL__"}


@dataclass(frozen=True)
class Edge:
    kind: str  # field / column / table / card_key / constant / enum
    name: str
    file: str
    line: str


def extract_edges(diff: str) -> list[Edge]:
    """从 diff 文本里抽新增接缝对象(纯函数 · 只看 + 行 · 只看 src/ config/)."""
    out: list[Edge] = []
    seen: set[tuple[str, str]] = set()
    cur = ""
    for raw in diff.splitlines():
        m = _RE_FILE_HDR.match(raw)
        if m:
            cur = m.group(1)
            continue
        if not raw.startswith("+") or raw.startswith("+++"):
            continue
        if not (cur.startswith("src/") or cur.startswith("config/")):
            continue
        line = raw.rstrip()
        found: list[tuple[str, str]] = []
        is_migration = cur.startswith("src/db/migrations/")
        if cur.startswith("src/mcp_servers/") and (m := _RE_FIELD.match(line)):
            found.append(("field", m.group(1)))
        if is_migration:
            for rx, kind in (
                (_RE_ADD_COLUMN, "column"),
                (_RE_SA_COLUMN, "column"),
                (_RE_CREATE_TABLE, "table"),
                (_RE_OP_CREATE_TABLE, "table"),
            ):
                if (m := rx.match(line)) and not line.lstrip("+").lstrip().startswith(
                    ("#", '"', "'")
                ):
                    found.append((kind, m.group(1)))
        if m := _RE_CARD_KEY.match(line):
            found.append(("card_key", m.group(2).rstrip(":")))
        elif m := _RE_ALERT_KEY.match(line):
            found.append(("card_key", m.group(1)))
        if (m := _RE_CONSTANT.match(line)) and m.group(1) not in _SKIP_CONST and not is_migration:
            found.append(("constant", m.group(1)))
        for lm in _RE_LITERAL.finditer(line):
            for v in _RE_LITERAL_VAL.findall(lm.group(1)):
                found.append(("enum", v))
        for kind, name in found:
            if (kind, name) in seen:
                continue
            seen.add((kind, name))
            out.append(Edge(kind, name, cur, line.lstrip("+").strip()[:120]))
    return out


def _mentioned(text: str, name: str) -> bool:
    return bool(re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", text))


def judge(edges: list[Edge], handoff: str, dictionary: str) -> list[tuple[Edge, bool, bool, str]]:
    """每条边 → (边, HANDOFF 有?, 字典有?, 判级 '🔴' / '⚠️' / '✅')(纯函数)."""
    rows: list[tuple[Edge, bool, bool, str]] = []
    for e in edges:
        h = _mentioned(handoff, e.name)
        d = _mentioned(dictionary, e.name)
        if e.kind in ("column", "table"):
            level = "✅" if (h or d) else "🔴"
        elif e.kind in ("field", "card_key"):
            level = "✅" if h else "⚠️"
        else:  # constant / enum:弱蕴含 · 只提示
            level = "✅" if h else "⚠️"
        rows.append((e, h, d, level))
    return rows


def render(rows: list[tuple[Edge, bool, bool, str]]) -> str:
    if not rows:
        return "[audit_new_edges] diff 里没有新增接缝对象(field / column / table / card_key / constant / enum)"
    red = sum(1 for _, _, _, lv in rows if lv == "🔴")
    warn = sum(1 for _, _, _, lv in rows if lv == "⚠️")
    lines = [
        f"[audit_new_edges] 新接缝 {len(rows)} 条 · 🔴 {red}(表 / 列两边都没登记)· ⚠️ {warn}(HANDOFF 没点名 · 人判是不是跨部件边)"
    ]
    for e, h, d, lv in sorted(rows, key=lambda r: ("🔴⚠️✅".index(r[3]), r[0].kind, r[0].name)):
        lines.append(
            f"  {lv} {e.kind:<9} {e.name:<36} HANDOFF {'✓' if h else '✗'} · 字典 {'✓' if d else '✗'}   {e.file}  · {e.line[:70]}"
        )
    return "\n".join(lines)


def _git_diff(base: str, head: str) -> str:
    try:
        return subprocess.run(
            ["git", "diff", f"{base}...{head}", "--", "src", "config"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError) as e:  # noqa: PERF203
        print(f"[audit_new_edges] git diff 失败:{type(e).__name__}: {e}")
        return ""


def _git_show(ref: str, path: str) -> str:
    """`git show <ref>:<path>`(读不到返空串 · 调用方退回工作区文件)."""
    try:
        r = subprocess.run(
            ["git", "show", f"{ref}:{path}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def selftest() -> bool:
    diff = "\n".join(
        [
            "+++ b/src/mcp_servers/record_decision.py",
            '+    portfolio_line: str | None = Field(None, description="x")',
            '+    basis_kind: Literal["hard_clause", "discretion"] | None = Field(None)',
            "+++ b/src/db/migrations/versions/0304_x.py",
            '+    op.execute("ALTER TABLE battle_plan_daily ADD COLUMN IF NOT EXISTS portfolio_line text")',
            '+    op.execute("CREATE TABLE desk_quick_check_rejections (id bigserial)")',
            "+        # ADD COLUMN ghost_in_comment text",
            "+++ b/src/fetch/new_card.py",
            '+NEW_CARD_KEY_PREFIX = "new_card:"',
            "+SOME_LIMIT = 12",
            "+++ b/tests/unit/test_x.py",
            '+NOT_SCANNED = "tests 不扫"',
        ]
    )
    edges = extract_edges(diff)
    got = {(e.kind, e.name) for e in edges}
    want = {
        ("field", "portfolio_line"),
        ("field", "basis_kind"),
        ("enum", "hard_clause"),
        ("enum", "discretion"),
        ("column", "portfolio_line"),
        ("table", "desk_quick_check_rejections"),
        ("card_key", "new_card"),
        ("constant", "SOME_LIMIT"),
        ("constant", "NEW_CARD_KEY_PREFIX"),
    }
    ok = True
    checks = [
        ("抽到九类对象(field / enum / column / table / card_key / constant)", want <= got),
        ("注释里的 ADD COLUMN 不算", ("column", "ghost_in_comment") not in got),
        ("tests/ 下的不扫", ("constant", "NOT_SCANNED") not in got),
    ]
    handoff = "| `portfolio_line` | … | `desk_quick_check_rejections` 一行 |"
    rows = judge(edges, handoff, "tables:\n  battle_plan_daily:\n")
    lv = {(e.kind, e.name): level for e, _, _, level in rows}
    checks += [
        ("列在 HANDOFF 有 ⇒ ✅", lv[("column", "portfolio_line")] == "✅"),
        ("表在 HANDOFF 有 ⇒ ✅", lv[("table", "desk_quick_check_rejections")] == "✅"),
        ("卡 key 两边都没 ⇒ ⚠️", lv[("card_key", "new_card")] == "⚠️"),
    ]
    rows2 = judge(edges, "", "")
    lv2 = {(e.kind, e.name): level for e, _, _, level in rows2}
    checks += [
        ("表两边都没 ⇒ 🔴", lv2[("table", "desk_quick_check_rejections")] == "🔴"),
        ("列两边都没 ⇒ 🔴", lv2[("column", "portfolio_line")] == "🔴"),
        ("字段没点名 ⇒ ⚠️ 不红", lv2[("field", "basis_kind")] == "⚠️"),
        ("名字是别的名的子串不算命中", not _mentioned("`portfolio_line_v2`", "portfolio_line")),
    ]
    for label, passed in checks:
        print(f"  {'✅' if passed else '❌'} {label}")
        ok = ok and passed
    print(f"[selftest] {'PASS' if ok else 'FAIL'}")
    return ok


def main(argv: list[str]) -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    if "--selftest" in argv:
        return 0 if selftest() else 3
    base, head, diff_file = "main", "HEAD", None
    it = iter(argv)
    for a in it:
        if a == "--base":
            base = next(it, base)
        elif a == "--head":
            head = next(it, head)
        elif a == "--diff-file":
            diff_file = next(it, None)
    diff = (
        Path(diff_file).read_text(encoding="utf-8", errors="replace")
        if diff_file
        else _git_diff(base, head)
    )
    if not diff.strip():
        print(f"[audit_new_edges] diff 为空({base}...{head})")
        return 0
    # 🔴 分母(铁律 39.2 / 47 D6):字典行随分支走(施工代理在分支上加)⇒ 按 **head ref** 读;HANDOFF 是总控在主树落的,按工作区读。
    #    首跑 W1-F 时字典从主树读 ⇒ 两张新表假红(分支上明明有行)—— 读错一棵树,判据再对也是错的。
    dictionary = _git_show(head, "config/data_dictionary.yaml") if not diff_file else ""
    if not dictionary:
        dictionary = DICT.read_text(encoding="utf-8", errors="replace") if DICT.exists() else ""
    rows = judge(
        extract_edges(diff),
        HANDOFF.read_text(encoding="utf-8", errors="replace") if HANDOFF.exists() else "",
        dictionary,
    )
    print(render(rows))
    return 1 if any(lv == "🔴" for _, _, _, lv in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
