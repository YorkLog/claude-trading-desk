"""audit_scope_matrix —— 审计范围矩阵:骨架生成 + 判据(2026-10-14 · W2-2 · RETRO-2026-10-14 F10 · 铁律 47.2 ①)

## 它治什么(F10「审计只审部件、不审关系,也不审自己的产出」· 两个月 8 次)

08-27~30 几轮全在问「部件对不对」,接缝病一条没抓(铁律 47 起源)· 09-06 KB 体检只问覆盖没问活不活 ·
10-13 第一轮只顺着六题走、没按部件全表再扫,用户(略)。
铁律 47.2 ① 早写着「**开查之前先出方案,并声明哪几维不查、为什么 —— 未声明的不查 = 假装查过了**」,
档 4 散文 ⇒ 每一轮都要有人记得。这里给它一个机器面(铁律 48 第 3 档 + 收尾 hook ⑩b 第 1 档):

- **生成**(只读 · 印到 stdout):两张表 ——
  A · 七维 + D8 × 查 / 不查 / 为什么:各维**解析自** `.claude/rules/audit.md` 47.1 表(单一真相 · 不在这里抄一份;
      2026-10-29 47.1 加 D8 规则时效,骨架自动多了一行 · 再加一维同理);
  B · 部件全貌 × 查 / 不查 / 为什么:全集**读自** `docs/generated/*` 的抬头(现查 · 不抄数 —— 抄了当天就漂,
      铁律 40.3 #1)+ 规则文本一行(spec / 技能簇 · glob 现数)。**分母摆在方案里**,别只顺着题走。
- **判据** `matrix_problems(text)`:本节在 · 七维 + D8 每一维都填了 `查` / `不查` / `部分` ·
  部件全貌每一类都填了 · `不查` / `部分` 必写为什么。
- **出口**:收尾 hook `.claude/hooks/ship_closeout_check.py` ⑩b —— 本会话**新建**的
  `docs/audits/PLAN-*` / `AUDIT-*` 过不了判据 ⇒ 拦一次(同一轮多份件:矩阵放一份里,
  其余件写一行「审计范围矩阵 → 见 `docs/audits/PLAN-<…>.md`」即可,`matrix_status` 跟一层指针)。

## 不核什么(如实写 · 铁律 39 分辨率自陈)

「不查」的理由真不真 · 写了「查」的那一维是不是真查了 · 47.1 各维之外有没有没想到的那一类问题(47.4:
「我没想到什么」没有任何检查器能回答)。本判据只保证**声明在**,不保证**声明对**。

用法:
  uv run python scripts/audit_scope_matrix.py                 # 印骨架(贴进你的 PLAN / AUDIT 件后逐格填)
  uv run python scripts/audit_scope_matrix.py --check <md>…   # 判一份或多份件 · exit 1 = 有不合格
  uv run python scripts/audit_scope_matrix.py --selftest      # 反向自测(缺节 / 未决 / 不查无理由 / 少一维 / 少一类 ⇒ 必红)
"""

from __future__ import annotations

import argparse
import contextlib
import re
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

# 本脚本往 stdout 打中文;Windows 控制台默认 GBK ⇒ 不重设会乱码(同 dec_index_check 抬头那段)
with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

ROOT = Path(__file__).resolve().parent.parent
AUDIT_RULES_PATH = ROOT / ".claude" / "rules" / "audit.md"
GENERATED_DIR = ROOT / "docs" / "generated"

MATRIX_TITLE = "审计范围矩阵"
DECISIONS = ("查", "不查", "部分")

#: 部件全貌的类 → 读哪几份生成件的抬头(判据要求每一类都出现在 B 表里 · 这一份是唯一名单)
COMPONENT_CLASSES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("本地 job", ("JOBS.md",)),
    ("LLM 定时任务", ("TASKS.md",)),
    ("MCP 工具", ("MCP_TOOLS.md", "MCP_RETURNS.md")),
    ("PG 表", ("TABLES.md",)),
    ("数据源", ("DATA_SOURCES.md",)),
    ("飞书卡", ("CARDS.md",)),
    ("告警族", ("ALERTS.md",)),
    ("自检器", ("CHECKERS.md",)),
    ("DEC 管辖面", ("DEC_XREF.md",)),
)
#: 生成件之外的那一类:PLAYBOOK §1.1「规则层」(人机两套口径分裂是本项目真实故障形态)
RULE_TEXT_CLASS = "规则文本"
REQUIRED_COMPONENTS: tuple[str, ...] = (*(c for c, _ in COMPONENT_CLASSES), RULE_TEXT_CLASS)

_RE_HEADING = re.compile(r"^(#{1,6})\s")
_RE_MATRIX_HEADING = re.compile(r"^(#{1,6})\s+.*" + MATRIX_TITLE)
_RE_DIM_CODE = re.compile(r"^(D\d+)\s*(.*)$")
_RE_PAREN = re.compile(r"[((][^))]*[))]")
_RE_GEN_TIME = re.compile(r"生成(?:时刻)?[^\d\n]{0,6}(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})")
_RE_POINTER = re.compile(MATRIX_TITLE + r"[^\n]*?(docs/audits/[\w./\-]+\.md)")
_PLACEHOLDER_WHY = {"", "—", "-", "–", "…", "...", "无", "略", "☐"}


# ══════════════════════════════════════════════════════════════════════════════
# 解析
# ══════════════════════════════════════════════════════════════════════════════


def _cells(row: str) -> list[str]:
    s = row.strip()
    if not s.startswith("|"):
        return []
    return [re.sub(r"[*`]", "", c).strip() for c in s.strip("|").split("|")]


def _is_sep(cells: list[str]) -> bool:
    return bool(cells) and all(c and set(c) <= set("-: ") for c in cells)


def seven_dims(rules_text: str | None = None) -> list[tuple[str, str, str]]:
    """七维 = audit.md 47.1 表 → [(代号, 名, 问什么)];读不到 / 形态变了返空(调用方当判据面塌了处理)"""
    if rules_text is None:
        try:
            rules_text = AUDIT_RULES_PATH.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
    out: list[tuple[str, str, str]] = []
    in_sec = False
    for ln in rules_text.splitlines():
        if ln.startswith("#### 47.1"):
            in_sec = True
            continue
        if in_sec and ln.startswith("####"):
            break
        if not in_sec:
            continue
        cells = _cells(ln)
        if len(cells) < 2:
            continue
        m = _RE_DIM_CODE.match(cells[0])
        if m:
            name = _RE_PAREN.sub("", m.group(2)).strip()
            out.append((m.group(1), name, cells[1].replace("🔴", "").strip()))
    codes = [c for c, _, _ in out]
    if len(out) < 7 or codes != [f"D{i}" for i in range(1, len(out) + 1)]:
        return []
    return out


def _decision(cell: str) -> str | None:
    c = re.sub(r"[\s✅❌☑️✔️]", "", cell)
    if "不查" in c:
        return "不查"
    if c.startswith("部分"):
        return "部分"
    if c.startswith("查"):
        return "查"
    return None


def _section(text: str) -> list[str] | None:
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = _RE_MATRIX_HEADING.match(ln)
        if not m:
            continue
        level = len(m.group(1))
        body: list[str] = []
        for ln2 in lines[i + 1 :]:
            h = _RE_HEADING.match(ln2)
            if h and len(h.group(1)) <= level:
                break
            body.append(ln2)
        return body
    return None


def _rows(section: list[str]) -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]]]:
    """→ (七维行 {D1: (决定格, 为什么格)}, 部件行 {类名: (决定格, 为什么格)})"""
    dims: dict[str, tuple[str, str]] = {}
    comps: dict[str, tuple[str, str]] = {}
    header: list[str] | None = None
    for ln in section:
        cells = _cells(ln)
        if not cells:
            header = None  # 表与表之间断开
            continue
        if _is_sep(cells):
            continue
        if header is None:
            header = cells
            continue
        flat = [h.replace(" ", "") for h in header]
        i_dec = next((i for i, h in enumerate(flat) if "查/不查" in h), None)
        i_why = next((i for i, h in enumerate(flat) if "为什么" in h), None)
        if i_dec is None or i_why is None:
            continue
        dec = cells[i_dec] if i_dec < len(cells) else ""
        why = cells[i_why] if i_why < len(cells) else ""
        m = _RE_DIM_CODE.match(cells[0])
        if m:
            dims.setdefault(m.group(1), (dec, why))
        elif "部件" in flat[0]:
            comps.setdefault(cells[0], (dec, why))
    return dims, comps


def _judge(label: str, dec_cell: str, why_cell: str) -> str | None:
    d = _decision(dec_cell)
    if d is None:
        return f"{label} 没填「查 / 不查」(现写「{dec_cell or '空'}」)"
    if d in ("不查", "部分") and (
        why_cell.strip() in _PLACEHOLDER_WHY or ("<" in why_cell and ">" in why_cell)
    ):
        return f"{label} 写了「{d}」却没写为什么(未声明的不查 = 假装查过了)"
    return None


def matrix_problems(text: str, dims: list[tuple[str, str, str]] | None = None) -> list[str]:
    """一份件里的审计范围矩阵合不合格 → 问题清单(空 = 合格)· 生成 / 检查 / hook / 自测共用这一份"""
    dims = seven_dims() if dims is None else dims
    if not dims:
        return [
            "七维 + D8 定义读不到(`.claude/rules/audit.md` 47.1 表形态变了)—— 判据面塌了,不是「合格」"
        ]
    sec = _section(text)
    if sec is None:
        return [f"缺「{MATRIX_TITLE}」节"]
    got_dims, got_comps = _rows(sec)
    problems: list[str] = []
    for code, name, _q in dims:
        if code not in got_dims:
            problems.append(f"七维 + D8 少了 {code} {name} 一行")
            continue
        p = _judge(f"{code} {name}", *got_dims[code])
        if p:
            problems.append(p)
    for comp in REQUIRED_COMPONENTS:
        key = next((k for k in got_comps if k.startswith(comp)), None)
        if key is None:
            problems.append(f"部件全貌少了「{comp}」一行(分母少一项)")
            continue
        p = _judge(f"部件「{comp}」", *got_comps[key])
        if p:
            problems.append(p)
    for k, (dec, why) in got_comps.items():  # 生成件新冒出来的类(未归类行)同样要有决定
        if not any(k.startswith(c) for c in REQUIRED_COMPONENTS):
            p = _judge(f"部件「{k}」", dec, why)
            if p:
                problems.append(p)
    return problems


def matrix_status(text: str, read_other: Callable[[str], str | None] | None = None) -> list[str]:
    """带一层指针的判据:本件没有矩阵节、但写了「审计范围矩阵 → 见 docs/audits/X.md」⇒ 判 X(只跟一层)"""
    if _section(text) is not None or read_other is None:
        return matrix_problems(text)
    m = _RE_POINTER.search(text)
    if not m:
        return matrix_problems(text)
    target = m.group(1)
    other = read_other(target)
    if other is None:
        return [f"矩阵指针指向 `{target}`,读不到"]
    probs = matrix_problems(other)
    return [f"指向的 `{target}` 矩阵不合格:{p}" for p in probs]


# ══════════════════════════════════════════════════════════════════════════════
# 生成
# ══════════════════════════════════════════════════════════════════════════════


def _gen_head(name: str, gen_dir: Path) -> tuple[str, str] | None:
    """生成件抬头 → (H1 读数, 生成时刻);文件不在返 None"""
    p = gen_dir / name
    try:
        head = p.read_text(encoding="utf-8", errors="replace")[:800]
    except OSError:
        return None
    h1 = next((ln[2:].strip() for ln in head.splitlines() if ln.startswith("# ")), name)
    m = _RE_GEN_TIME.search(head)
    return h1.replace("|", "/"), (f"{m.group(1)} {m.group(2)}" if m else "?")


def _rule_text_reading(root: Path) -> str:
    specs = [
        p
        for p in (root / "cowork-projects-source" / "scheduled-tasks").glob("*/SKILL.md")
        if not p.parent.name.startswith("_")
    ]
    clusters = list((root / "backups" / "skills_global" / "clusters").glob("*/SKILL.md"))
    return (
        f"任务 spec {len(specs)} 份 · 技能簇目录 {len(clusters)} 份(在用入口以 "
        "`scripts/build_skill_zips.py::CLUSTER_SLUGS` 为准)· 通用件 `_shared/` · MCP description 见 MCP 工具行"
    )


def render_skeleton(
    root: Path = ROOT, gen_dir: Path | None = None, dims: list | None = None, now: str | None = None
) -> str:
    gen_dir = gen_dir or (root / "docs" / "generated")
    dims = seven_dims() if dims is None else dims
    now = now or datetime.now().strftime("%Y-%m-%d %H:%M")
    out = [
        f"## {MATRIX_TITLE}(七维 + D8 × 查 / 不查 / 为什么 · 骨架 `scripts/audit_scope_matrix.py` @{now})",
        "",
        "> 填法:「查 / 不查」格只写 `查` / `不查` / `部分`;**`不查` 与 `部分` 的「为什么」必填**"
        "(铁律 47.2 ①:未声明的不查 = 假装查过了)。",
        "> 收尾 hook `ship_closeout_check` ⑩b 核本节(本会话新建的 `docs/audits/PLAN-*` / `AUDIT-*`):"
        "七维 + D8 每行 + 部件全貌每行都要有决定。",
        "> 一轮多份件:矩阵放 PLAN 里,其余件写一行「审计范围矩阵 → 见 `docs/audits/PLAN-<…>.md`」即可。",
        "> 判据只核「声明了没有」,核不了「不查的理由真不真」—— 那一半是 `AUDIT_PLAYBOOK` §1.3 第 2 问与读的人。",
        "",
        "### A · 七维 + D8(定义 = `.claude/rules/audit.md` 47.1 · 每维的仪器与已知盲点 = `docs/AUDIT_PLAYBOOK.md` §2)",
        "",
        "| 维 | 问什么 | 查 / 不查 | 为什么(不查 / 部分必填) |",
        "|---|---|:-:|---|",
    ]
    if not dims:
        out.append("| ⚠️ | 七维 + D8 定义读不到(audit.md 47.1 表形态变了)—— 先修它再开审 | ☐ |  |")
    out += [f"| {c} {n} | {q} | ☐ |  |" for c, n, q in dims]
    out += [
        "",
        f"### B · 部件全貌(分母 · 全集读自 `docs/generated/*` 抬头 · 现查 @{now} · 别只顺着题走)",
        "",
        "| 部件类 | 全集读数(生成件抬头) | 来源 | 查 / 不查 | 为什么(不查 / 部分必填) | 涉及哪几维 |",
        "|---|---|---|:-:|---|---|",
    ]
    mapped: set[str] = set()
    for label, files in COMPONENT_CLASSES:
        mapped.update(files)
        reads = []
        for f in files:
            h = _gen_head(f, gen_dir)
            reads.append(
                f"⚠️ `{f}` 缺 —— 先跑 gen_system_map" if h is None else f"{h[0]}(生成 {h[1]})"
            )
        src = " · ".join(f"`docs/generated/{f}`" for f in files)
        out.append(f"| {label} | {' ;'.join(reads)} | {src} | ☐ |  |  |")
    out.append(
        f"| {RULE_TEXT_CLASS} | {_rule_text_reading(root)} | "
        "`cowork-projects-source/scheduled-tasks/*/SKILL.md` · `backups/skills_global/clusters/*/SKILL.md` | ☐ |  |  |"
    )
    # 生成件新冒出来、还没归类的 —— 照样摆进分母(不归类不等于不存在)
    for p in sorted(gen_dir.glob("*.md")) if gen_dir.exists() else []:
        if p.name not in mapped:
            h = _gen_head(p.name, gen_dir)
            read = f"{h[0]}(生成 {h[1]})" if h else p.name
            out.append(f"| {p.stem}(未归类生成件) | {read} | `docs/generated/{p.name}` | ☐ |  | |")
    return "\n".join(out) + "\n"


# ══════════════════════════════════════════════════════════════════════════════
# 自测
# ══════════════════════════════════════════════════════════════════════════════


def _fill(skeleton: str, decision: str = "查") -> str:
    return skeleton.replace("| ☐ |", f"| {decision} |")


def _selftest() -> int:
    failures: list[str] = []
    dims = seven_dims()
    if len(dims) < 7:
        failures.append(f"七维从 audit.md 47.1 解析出 {len(dims)} 维(应 ≥7)⇒ 判据面塌了")
        dims = [(f"D{i}", f"维{i}", "问") for i in range(1, 8)]  # 让下面的变异照跑
    sk = render_skeleton(dims=dims, now="2026-10-14 00:00")
    filled = _fill(sk)

    def red(text: str) -> bool:
        return bool(matrix_problems(text, dims))

    # ① 反向:骨架原样(全是 ☐)⇒ 必红 —— 贴了骨架不填 = 没声明
    if not red(sk):
        failures.append("骨架原样被判合格 ⇒ 贴了不填也能过")
    # ② 正向:全填「查」⇒ 必不红(只测能变红抓不到永远变红)
    if red(filled):
        failures.append(f"全填「查」仍红 ⇒ 判据恒红:{matrix_problems(filled, dims)[:2]}")
    # ③ 缺节 ⇒ 必红
    if not red("# PLAN-x\n\n## 1 · 方案\n正文\n"):
        failures.append("没有矩阵节的件被判合格")
    # ④ 不查无理由 ⇒ 必红;不查有理由 ⇒ 不红
    d4 = dims[3][0]
    no_why = filled.replace(
        f"| {d4} {dims[3][1]} | {dims[3][2]} | 查 |", f"| {d4} {dims[3][1]} | {dims[3][2]} | 不查 |"
    )
    if no_why == filled:
        failures.append("自测造不出「不查无理由」(骨架行形态变了)")
    elif not red(no_why):
        failures.append(f"{d4} 写「不查」没写为什么被判合格")
    with_why = no_why.replace(
        f"| {d4} {dims[3][1]} | {dims[3][2]} | 不查 |  |",
        f"| {d4} {dims[3][1]} | {dims[3][2]} | 不查 | 本轮只审文本,无新数可量 |",
    )
    if red(with_why):
        failures.append(f"{d4} 写「不查 + 理由」仍红 ⇒ 理由格认不出")
    # ⑤ 少一维(删 D7 行)⇒ 必红
    last = dims[-1]
    drop_dim = "\n".join(ln for ln in filled.splitlines() if not ln.startswith(f"| {last[0]} "))
    if not red(drop_dim):
        failures.append(f"删掉 {last[0]} 一行仍合格 ⇒ 少一维看不见")
    # ⑥ 少一类(删「PG 表」行)⇒ 必红 —— 分母少一项(D6 招牌病)
    drop_comp = "\n".join(ln for ln in filled.splitlines() if not ln.startswith("| PG 表 |"))
    if not red(drop_comp):
        failures.append("删掉部件「PG 表」一行仍合格 ⇒ 分母少一项看不见")
    # ⑦ 写「未查」/ 空 ⇒ 必红(只认 查 / 不查 / 部分)
    if not red(filled.replace("| 查 |", "| 未查 |", 1)):
        failures.append("写「未查」被判合格")
    # ⑧ 指针:无矩阵件指向合格件 ⇒ 不红;指向不合格件 / 读不到 ⇒ 红
    ptr = "# AUDIT-x\n\n审计范围矩阵 → 见 `docs/audits/PLAN-2026-10-14-x.md` §1\n"
    files = {"docs/audits/PLAN-2026-10-14-x.md": filled}
    if matrix_status(ptr, files.get):
        failures.append("指向合格矩阵的件仍红 ⇒ 一轮多份件得每份重抄一遍")
    if not matrix_status(ptr, {"docs/audits/PLAN-2026-10-14-x.md": sk}.get):
        failures.append("指向未填矩阵的件被判合格 ⇒ 指针成了绕过口")
    if not matrix_status(ptr, lambda _rel: None):
        failures.append("指针指向读不到的件被判合格")
    # ⑨ 七维定义读不到 ⇒ 必红(fail-closed,不许把「判据面塌了」读成「合格」)
    if not matrix_problems(filled, []):
        failures.append("七维定义为空时判合格 ⇒ fail-open 假绿")
    # ⑩ 真生成件:每份 docs/generated/*.md 都进了 B 表(归类行或未归类行)
    real = render_skeleton(now="2026-10-14 00:00")
    for p in sorted(GENERATED_DIR.glob("*.md")):
        if f"docs/generated/{p.name}" not in real:
            failures.append(f"生成件 {p.name} 没进部件全貌 ⇒ 分母少一项")

    if failures:
        print("[selftest FAIL] 审计范围矩阵判据失效:")
        for f in failures:
            print("  -", f)
        return 1
    print(
        f"[selftest OK] 七维 + D8 共 {len(dims)} 维(解析自 audit.md 47.1)· 骨架原样 / 缺节 / 不查无理由 / 少一维 / "
        "少一类 / 写未查 / 指针指向坏件 / 维定义读不到 ⇒ 全红;全填 · 不查带理由 · 指针指向好件 ⇒ 不红"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="审计范围矩阵:骨架生成 + 判据(F10 · 铁律 47.2 ①)")
    ap.add_argument(
        "--check", nargs="+", metavar="MD", help="判一份或多份审计件(exit 1 = 有不合格)"
    )
    ap.add_argument("--selftest", action="store_true", help="反向自测(铁律 38⑤)")
    args = ap.parse_args()
    if args.selftest:
        return _selftest()
    if args.check:

        def _read(rel: str) -> str | None:
            try:
                return (ROOT / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                return None

        bad = 0
        for f in args.check:
            try:
                text = Path(f).read_text(encoding="utf-8", errors="replace")
            except OSError as e:
                print(f"[ERROR] 读不到 {f}:{e}")
                bad += 1
                continue
            probs = matrix_status(text, _read)
            print(f"{'✅' if not probs else '🔴'} {f}")
            for p in probs:
                print("   ·", p)
            bad += bool(probs)
        return 1 if bad else 0
    sys.stdout.write(render_skeleton())
    return 0


if __name__ == "__main__":
    sys.exit(main())
