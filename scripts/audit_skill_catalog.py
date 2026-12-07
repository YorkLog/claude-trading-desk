"""skill 目录三面审计(只读 · 0 副作用 · 2026-09-05 会话 #8 从三个 scratchpad 现算脚本合成)

## 它答三个问题(DEC-218 第 6 批开工件 §7 的证据面 · 别再各写一遍)

A. **真实调用率**:近 N 天定时会话里,哪个任务真调过哪个 skill(主转录 + sub-agent 转录按
   `tool_use id` 去重;`Skill` tool_use 与 Read 技能 `SKILL.md` 各计一次)。🔴 2026-10-14 起两源分列:
   **Claude Code 定时会话**(DEC-258 现役载体 · `skills_transcript_audit.discover_sessions_code` · Read 认已装插件路径)
   ∪ Cowork 会话(DEC-258 前的历史场次)—— 此前只扫 Cowork,现役场次一场都不在(元文件审计 #850 组 A 实证)。
   ⚠️ ad-hoc 对话在会话库里零转录 ⇒ 本面只覆盖定时任务,是已知盲区,别读成「ad-hoc 也没调」。
B. **列表预算算术**:🔴 2026-10-14 起先算**已装插件**(`~/.claude/plugins/installed_plugins.json` 的 installPath =
   Claude Code 会话真读的技能目录 · DEC-258)的 description 合计;Cowork 沙箱 `skills-plugin/<ws>/<space>/skills/*/SKILL.md`
   (DEC-266 后两空间只剩通用件)照旧附算一行。合计
   vs Claude Code 默认预算(上下文 1% ≈ 200K × 4 × 0.01 = 8,000 字符;超了先砍最少被调用 skill 的描述,
   只剩名字 —— 官方 skills 页「Skill descriptions are cut short」段 · issue #64606)。
C. **权威源入口体检**:`backups/skills_global` 的 cluster + standalone 入口 description 长度(官方硬上限 1,024 ·
   本仓建议 ≤250,截断到 250 仍保留路由信息)与正文行数(官方建议 ≤500 行)。

只读:不写 PG、不写文件;`--selftest` 反向自测两条(description 块标量解析 · tool_use id 去重)。
用法:`uv run python scripts/audit_skill_catalog.py [--days 30] [--selftest]`
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.scheduler.skills_manifest import canon_skill  # noqa: E402
from src.scheduler.skills_transcript_audit import (  # noqa: E402
    _RE_CODE_PLUGIN_SKILL_READ,
    _RE_SANDBOX_SKILL_READ,
    _iter_transcript_files,
    _session_base,
    discover_sessions_code,
    transcript_path_for,
)

_BJ = timezone(timedelta(hours=8))
_TASK_TAG_RE = re.compile(r'<scheduled-task name="([^"]+)"')
#: Claude Code 默认 skill 列表预算(上下文 1% · 桌面日志「8000 budget」⇒ 基数 800,000 字符)
DEFAULT_LISTING_BUDGET = 8_000
_CONTEXT_CHARS = 800_000
#: 仓库项目设置 —— 🔴 只对 **Code 标签**(cwd = 仓库)生效。Cowork 会话 cwd = 会话 outputs 目录,
#: 仓库只是 --add-dir;官方 permissions 文档:附加目录的 settings 只加载 enabledPlugins /
#: extraKnownMarketplaces 两键(2026-09-05 现查)⇒ 2026-06-03 宿主日志里读这条路径的正是那两键。
SETTINGS_JSON = ROOT / ".claude" / "settings.json"
#: 机器级托管设置 —— Cowork 会话读得到(宿主日志逐场核该路径 · desktop 文档「reads policy deployed to the machine」)
MANAGED_SETTINGS_JSON = (
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    / "ClaudeCode"
    / "managed-settings.json"
)
#: 本仓建议单条 description 上限(官方:description + when_to_use 合并单条硬顶 1,536;
#: 按官方 docx / xlsx 写法建议 300–600 · 2026-09-05 晚从 250 改)
DESC_SOFT_CAP = 600


#: C 面合计目标 = 入口数 × 单条建议线(2026-09-05 用户拍板 A:官方写法每条 500–600,
#: 旧「≤7,000」是 6a 前短 description[avg 280]时定的;21 入口 ⇒ ≤12,600 · 单条 ≤600 仍守)
def desc_total_target(n_entries: int) -> int:
    return n_entries * DESC_SOFT_CAP


def effective_budget(
    env: Mapping[str, str] | None = None, settings: Path = SETTINGS_JSON
) -> tuple[int, str]:
    """生效预算与来源:env `SLASH_COMMAND_TOOL_CHAR_BUDGET` > settings `skillListingBudgetFraction` > 默认。"""
    env = os.environ if env is None else env
    raw = env.get("SLASH_COMMAND_TOOL_CHAR_BUDGET", "")
    if raw.strip().isdigit():
        return int(raw), "env SLASH_COMMAND_TOOL_CHAR_BUDGET"
    frac: object = None
    try:
        frac = json.loads(settings.read_text(encoding="utf-8")).get("skillListingBudgetFraction")
    except (OSError, json.JSONDecodeError, AttributeError):
        frac = None
    if isinstance(frac, (int, float)) and frac > 0:
        return int(frac * _CONTEXT_CHARS), f"settings.json fraction {frac}"
    return DEFAULT_LISTING_BUDGET, "默认 1%"


SKILLS_ROOT = ROOT / "backups" / "skills_global"
#: standalone 入口:DEC-218 第 6 批(2026-09-05)已全部并入 cluster reference,名单留空;沙箱里若仍有旧 standalone 目录 = 待用户在 Customize → Skills 删除
STANDALONE_ENTRIES: tuple[str, ...] = ()
#: 旧 standalone 目录名(只用来把沙箱残留识别成「我们的 · 已退役」,不算通用件)
_LEGACY_STANDALONE = (
    "skill-04-decision-confirm",
    "skill-13-initiate-coverage",
    "skill-38-opportunity",
    "skill-58-session-opener",
    "skill-70-watchlist-adjust",
    "skill-81-bayesian-decision-update",
    "skill-82-unified-arbiter",
    "skill-competence-circle",
)
_FM_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.S)


def parse_description(text: str) -> str:
    """frontmatter 里的 description(块标量 `|` / `>` 多行 与 单行 都认)· 找不到返空串."""
    m = _FM_RE.match(text)
    fm = m.group(1) if m else ""
    block = re.search(r"^description:\s*[|>]-?\s*\r?\n((?:[ \t]+.*(?:\r?\n|$))+)", fm, re.M)
    if block:
        return " ".join(ln.strip() for ln in block.group(1).splitlines()).strip()
    single = re.search(r"^description:\s*(.+)$", fm, re.M)
    return single.group(1).strip() if single else ""


def transcript_skill_facts(audit_path: Path) -> tuple[set[str], set[str], int]:
    """(Skill tool_use 集合, Read 沙箱 SKILL.md 集合, tool_use 总数)· 主 + sub 转录按 id 去重."""
    seen: set[str] = set()
    skills: set[str] = set()
    reads: set[str] = set()
    n_tool = 0
    for f in _iter_transcript_files(audit_path):
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict) or ev.get("type") != "assistant":
                continue
            for b in (ev.get("message") or {}).get("content") or []:
                if not (isinstance(b, dict) and b.get("type") == "tool_use"):
                    continue
                tid = b.get("id")
                if isinstance(tid, str):
                    if tid in seen:
                        continue
                    seen.add(tid)
                n_tool += 1
                name = str(b.get("name") or "")
                inp = b.get("input") or {}
                if name == "Skill" and isinstance(inp.get("skill"), str) and inp["skill"]:
                    skills.add(canon_skill(inp["skill"]))
                elif name == "Read":
                    fp = str(inp.get("file_path") or "")
                    mm = _RE_SANDBOX_SKILL_READ.search(fp) or _RE_CODE_PLUGIN_SKILL_READ.search(fp)
                    if mm:
                        reads.add(mm.group(1))
    return skills, reads, n_tool


def usage_stats(days: int) -> list[str]:
    base = _session_base()
    start = datetime.now(_BJ) - timedelta(days=days)
    by: dict[str, dict] = defaultdict(
        lambda: {"sessions": 0, "with_skill": 0, "tool": 0, "hits": Counter()}
    )
    total_hits: Counter[str] = Counter()
    n_sessions = 0
    for meta_path in sorted(base.glob("*/*/local_*.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        cm = meta.get("createdAt") if isinstance(meta, dict) else None
        if not isinstance(cm, (int, float)):
            continue
        if datetime.fromtimestamp(cm / 1000, tz=UTC).astimezone(_BJ) < start:
            continue
        # `#771` c(2026-09-28)· 会话目录两种布局(桌面版更新后 `<uuid 前 8 位>/`)· 与日跑记分卡同一个定位函数
        audit, _found = transcript_path_for(meta_path, meta)
        if not _found:
            continue
        m = _TASK_TAG_RE.search(meta.get("initialMessage") or "")
        task = m.group(1) if m else str(meta.get("scheduledTaskId") or "adhoc")
        skills, reads, n_tool = transcript_skill_facts(audit)
        n_sessions += 1
        d = by[task]
        d["sessions"] += 1
        d["tool"] += n_tool
        if skills or reads:
            d["with_skill"] += 1
        for s in skills | reads:
            d["hits"][s] += 1
            total_hits[s] += 1
    n_cowork = n_sessions
    # 🔴 2026-10-14 · Claude Code 定时会话(DEC-258 现役载体)—— 此前本面只扫 Cowork 会话目录
    n_code = 0
    for sess in discover_sessions_code(start, datetime.now(_BJ)):
        if not sess.get("transcript_found"):
            continue
        skills, reads, n_tool = transcript_skill_facts(Path(sess["audit_path"]))
        n_code += 1
        n_sessions += 1
        d = by[f"[code] {sess['task']}"]
        d["sessions"] += 1
        d["tool"] += n_tool
        if skills or reads:
            d["with_skill"] += 1
        for sk in skills | reads:
            d["hits"][canon_skill(sk)] += 1
            total_hits[canon_skill(sk)] += 1
    out = [
        f"A · 近 {days} 天定时会话 {n_sessions} 场 = Claude Code {n_code}(现役 · 任务名前缀 [code])"
        f" + Cowork {n_cowork}(DEC-258 前)· ad-hoc 零转录 = 盲区 · Cowork base={base}"
    ]
    out.append(f"  {'task':32} {'sess':>4} {'w/skill':>7} {'tool_use':>8}  命中(会话数)")
    for task, d in sorted(by.items(), key=lambda kv: -kv[1]["sessions"]):
        hits = ", ".join(f"{k}×{v}" for k, v in d["hits"].most_common(5))
        out.append(
            f"  {task[:32]:32} {d['sessions']:4d} {d['with_skill']:7d} {d['tool']:8d}  {hits}"
        )
    out.append(
        "  按 skill 计(会话数):" + ", ".join(f"{k}×{v}" for k, v in total_hits.most_common(30))
    )
    return out


def _authority_entries() -> set[str]:
    """权威源入口名(cluster 目录名 ∪ standalone 名 · 现为 21 cluster)· 判「我们的」不靠子串猜(small-cap-tenbagger 不含 comprehensive)."""
    clusters = SKILLS_ROOT / "clusters"
    names = (
        {d.name for d in clusters.iterdir() if (d / "SKILL.md").exists()}
        if clusters.exists()
        else set()
    )
    return names | set(STANDALONE_ENTRIES)


def plugin_budget() -> list[str]:
    """B · 已装插件(Claude Code 会话真读的技能目录 · DEC-258)的 description 合计 vs Code 面生效预算."""
    from scripts.verify_sandbox_skills import installed_plugin_root

    root = installed_plugin_root()
    if root is None:
        return ["B · 已装插件 · installed_plugins.json 里没有 china-invest-skills(没装?)· skip"]
    sk_root = root / "skills"
    rows: list[tuple[int, str]] = []
    for d in sorted(sk_root.iterdir()) if sk_root.is_dir() else []:
        sk = d / "SKILL.md"
        if sk.exists():
            rows.append(
                (len(parse_description(sk.read_text(encoding="utf-8", errors="replace"))), d.name)
            )
    total = sum(n for n, _ in rows)
    budget, src = effective_budget(settings=SETTINGS_JSON)
    flag = "🔴 超预算" if total > budget else "🟢 预算内"
    return [
        f"B · 已装插件 {root.name} · skill {len(rows)} 个 · desc 合计 {total} chars vs Code 面生效预算 {budget}[{src}]"
        f"({total / budget:.0%}){flag}(不含同会话里其它插件 / 通用件的描述)",
        "  最长 6 条:" + ", ".join(f"{name} {ln}" for ln, name in sorted(rows, reverse=True)[:6]),
    ]


def sandbox_budget() -> list[str]:
    base = _session_base()
    roots = sorted((base / "skills-plugin").glob("*/*/skills"))
    out: list[str] = []
    if not roots:
        return [f"B · 沙箱 skills-plugin 目录不在({base / 'skills-plugin'})· skip"]
    for root in roots:
        ours = theirs = n_o = n_t = 0
        rows: list[tuple[int, str]] = []
        stale: list[str] = []
        for d in sorted(root.iterdir()):
            sk = d / "SKILL.md"
            if not sk.exists():
                continue
            desc = parse_description(sk.read_text(encoding="utf-8", errors="replace"))
            is_ours = d.name in _authority_entries()
            if d.name in _LEGACY_STANDALONE and not is_ours:
                stale.append(d.name)
                ours += len(desc)  # 仍占我们这一侧的预算,直到用户删掉
                n_o += 1
                rows.append((len(desc), d.name))
                continue
            if is_ours:
                ours += len(desc)
                n_o += 1
            else:
                theirs += len(desc)
                n_t += 1
            rows.append((len(desc), d.name))
        total = ours + theirs
        budget, src = effective_budget(
            settings=MANAGED_SETTINGS_JSON
        )  # Cowork 面:env → 机器级托管 → 默认
        flag = "🔴 超预算" if total > budget else "🟢 预算内"
        out.append(
            f"B · {root.parent.parent.name[:8]}/{root.parent.name[:8]} · skill {n_o + n_t} 个 · "
            f"我们 {n_o} 个 desc {ours} + 通用 {n_t} 个 desc {theirs} = {total} chars vs 生效预算 "
            f"{budget}[{src}]({total / budget:.0%}){flag}"
        )
        out.append(
            "  最长 6 条:"
            + ", ".join(f"{name} {ln}" for ln, name in sorted(rows, reverse=True)[:6])
        )
        if stale:
            out.append(
                f"  🔴 沙箱残留 {len(stale)} 个已退役 standalone 入口(仍占预算 · Customize → Skills 手动删除 · 红线 8 归用户):"
                + ", ".join(stale)
            )
    code_budget, code_src = effective_budget(settings=SETTINGS_JSON)
    out.append(
        f"  ↳ Code 标签(cwd=仓库)生效预算 {code_budget}[{code_src}];仓库 .claude/settings.json 只管这一面 —— "
        "Cowork 面要用户做 env 或机器级 managed-settings,验证 = Cowork 聊天里 /context 的 Skills 行"
    )
    return out


def entry_lengths() -> list[str]:
    paths = sorted((SKILLS_ROOT / "clusters").glob("*/SKILL.md")) + [
        SKILLS_ROOT / e / "SKILL.md" for e in STANDALONE_ENTRIES
    ]
    out: list[str] = []
    total = 0
    over_soft: list[str] = []
    over_hard: list[str] = []
    over_lines: list[str] = []
    n = 0
    for p in paths:
        if not p.exists():
            continue
        n += 1
        text = p.read_text(encoding="utf-8", errors="replace")
        desc = parse_description(text)
        m = _FM_RE.match(text)
        body_lines = text[m.end() :].count("\n") if m else text.count("\n")
        total += len(desc)
        name = p.parent.name
        if len(desc) > 1024:
            over_hard.append(f"{name}({len(desc)})")
        elif len(desc) > DESC_SOFT_CAP:
            over_soft.append(f"{name}({len(desc)})")
        if body_lines > 500:
            over_lines.append(f"{name}({body_lines} 行)")
    target = desc_total_target(n)
    flag = "🔴 超目标" if total > target else "✅"
    out.append(
        f"C · 权威源入口 {n} 个 · description 合计 {total} chars"
        f"(目标 ≤{target:,} = {n} × {DESC_SOFT_CAP} · 单条建议 ≤{DESC_SOFT_CAP}){flag}"
    )
    out.append(f"  >1024 硬上限:{over_hard or '无'}")
    out.append(f"  >{DESC_SOFT_CAP} 建议线:{len(over_soft)} 个 · {', '.join(over_soft) or '无'}")
    out.append(f"  正文 >500 行(官方建议线):{', '.join(over_lines) or '无'}")
    return out


def selftest() -> bool:
    ok = True
    block = '---\nname: x\ndescription: |\n  第一行 说明\n  触发关键词:"a" / "b"\n---\nbody'
    single = "---\nname: y\ndescription: 单行说明。Use when 用户问 z。\n---\nbody"
    d1, d2 = parse_description(block), parse_description(single)
    if "第一行 说明" not in d1 or "触发关键词" not in d1:
        print(f"[selftest] 块标量 description 解析失败:{d1!r}")
        ok = False
    if d2 != "单行说明。Use when 用户问 z。":
        print(f"[selftest] 单行 description 解析失败:{d2!r}")
        ok = False
    if parse_description("no frontmatter at all") != "":
        print("[selftest] 无 frontmatter 应返空串")
        ok = False
    with tempfile.TemporaryDirectory() as td:
        audit = Path(td) / "audit.jsonl"
        ev = {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "Skill",
                        "input": {"skill": "theme-comprehensive"},
                    },
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "Skill",
                        "input": {"skill": "theme-comprehensive"},
                    },
                    {
                        "type": "tool_use",
                        "id": "t2",
                        "name": "Read",
                        "input": {
                            "file_path": "C:/x/skills-plugin/ws/sp/skills/valuation-comprehensive/SKILL.md"
                        },
                    },
                ]
            },
        }
        audit.write_text(json.dumps(ev, ensure_ascii=False) + "\n", encoding="utf-8")
        skills, reads, n_tool = transcript_skill_facts(audit)
        if (
            n_tool != 2
            or "theme-comprehensive" not in skills
            or "valuation-comprehensive" not in reads
        ):
            print(f"[selftest] 转录去重/识别失败:n_tool={n_tool} skills={skills} reads={reads}")
            ok = False
    with tempfile.TemporaryDirectory() as td:
        sp = Path(td) / "settings.json"
        sp.write_text(json.dumps({"skillListingBudgetFraction": 0.03}), encoding="utf-8")
        b1, _ = effective_budget(env={}, settings=sp)
        b2, _ = effective_budget(env={"SLASH_COMMAND_TOOL_CHAR_BUDGET": "12345"}, settings=sp)
        b3, _ = effective_budget(env={}, settings=Path(td) / "missing.json")
        if (b1, b2, b3) != (24_000, 12_345, DEFAULT_LISTING_BUDGET):
            print(f"[selftest] 生效预算求解失败:{(b1, b2, b3)}")
            ok = False
    print("[selftest] PASS" if ok else "[selftest] FAIL")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description="skill 目录三面审计(只读)")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return 0 if selftest() else 1
    for line in (
        usage_stats(args.days) + [""] + plugin_budget() + sandbox_budget() + [""] + entry_lengths()
    ):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
