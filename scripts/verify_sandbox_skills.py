"""沙箱技能物化核验器(2026-06-11 · DEC-127 收尾衍生 · 跨 session 可复用).

⚠️ 背景:Cowork skill zip 上传走「UI → claude.ai 云端 → app SkillsPlugin sync 拉回沙箱」·
中间任一环卡住(Cloudflare 403 / 同名不覆盖 / sync 未触发)都会导致「UI 显示已上传但
沙箱仍旧版」· 2026-06-10 DEC-125 7 zip 真踩此坑。本脚本做**端到端三方 SHA256 核验**:
  git 源(backups/skills_global · 权威)  ↔  dist zip(实际上传物)  ↔  沙箱(运行时真加载)
三方逐 .md 文件 SHA256 一致(CRLF 归一化)才算「沙箱技能 = 最新版」。

用法:uv run python scripts/verify_sandbox_skills.py
  --skill <name>   只验单个(默认全部入口 · 名单 = build_skill_zips)
  --verbose        打印每个匹配文件(默认只打印 FAIL 明细)
退出码:0 全 PASS · 2 有 FAIL(沙箱非最新 / 缺失 / 三方分歧)。

验收口径(DEC-127 §7 / SYSTEM_NOW 第 7 节):非看 UI 列表 · 看本脚本三方一致。
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GIT_CLUSTERS = ROOT / "backups" / "skills_global" / "clusters"
GIT_STANDALONE = ROOT / "backups" / "skills_global"
DIST = ROOT / "dist" / "skills_cowork"


def _sandbox_skills_roots() -> list[Path]:
    """自动发现沙箱 skills-plugin 下所有 <ws>/<session>/skills 目录."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return []
    base = Path(appdata) / "Claude" / "local-agent-mode-sessions" / "skills-plugin"
    if not base.is_dir():
        return []
    return [p for p in base.glob("*/*/skills") if p.is_dir()]


def _norm_hash(data: bytes) -> str:
    """CRLF 归一化(zip=LF / git 工作树可能 CRLF / 沙箱=LF)后 SHA256."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest()


def _md_hashes_from_dir(d: Path) -> dict[str, str]:
    """目录下所有 *.md 的 {相对posix路径: norm_sha}."""
    out: dict[str, str] = {}
    if not d.is_dir():
        return out
    for f in d.rglob("*.md"):
        out[f.relative_to(d).as_posix()] = _norm_hash(f.read_bytes())
    return out


def _md_hashes_from_zip(zip_path: Path, skill: str) -> dict[str, str]:
    """zip 内所有 *.md 的 {相对路径(剥 skill/ 前缀): norm_sha}."""
    out: dict[str, str] = {}
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir() or not info.filename.endswith(".md"):
                continue
            parts = info.filename.split("/")
            rel = "/".join(parts[1:]) if parts and parts[0] == skill else info.filename
            out[rel] = _norm_hash(z.read(info))
    return out


def _git_source_dir(skill: str) -> Path | None:
    for cand in (GIT_CLUSTERS / skill, GIT_STANDALONE / skill):
        if cand.is_dir():
            return cand
    return None


def _find_sandbox_dir(skill: str, roots: list[Path]) -> Path | None:
    for r in roots:
        d = r / skill
        if d.is_dir():
            return d
    return None


def verify_skill(skill: str, sandbox_roots: list[Path], verbose: bool) -> tuple[bool, list[str]]:
    """三方核验单技能 · 返 (passed, 明细行)."""
    notes: list[str] = []
    zip_path = DIST / f"{skill}.zip"
    git_dir = _git_source_dir(skill)
    sand_dir = _find_sandbox_dir(skill, sandbox_roots)

    if not zip_path.exists():
        return False, [f"  ❌ dist zip 缺失:{zip_path.name}"]
    if git_dir is None:
        return False, [f"  ❌ git 源缺失:backups/skills_global[/clusters]/{skill}"]
    if sand_dir is None:
        return False, [f"  ❌ 沙箱缺失:skills-plugin/.../skills/{skill}(未上传或 sync 未到)"]

    zip_h = _md_hashes_from_zip(zip_path, skill)
    git_h = _md_hashes_from_dir(git_dir)
    sand_h = _md_hashes_from_dir(sand_dir)

    all_files = sorted(set(zip_h) | set(git_h) | set(sand_h))
    bad = 0
    for rel in all_files:
        g, z, s = git_h.get(rel), zip_h.get(rel), sand_h.get(rel)
        if g == z == s and g is not None:
            if verbose:
                notes.append(f"  ✓ {rel}")
            continue
        bad += 1
        miss = []
        if g is None:
            miss.append("git无")
        if z is None:
            miss.append("zip无")
        if s is None:
            miss.append("沙箱无")
        if miss:
            notes.append(f"  ❌ {rel} · 文件缺失:{'/'.join(miss)}")
        else:
            # 三方都有但 hash 不一致 · 标出谁跟 git 分歧
            div = []
            if z != g:
                div.append("zip≠git(build 未重打包)")
            if s != g:
                div.append("沙箱≠git(sync 未拉最新)")
            if s != z:
                div.append("沙箱≠zip(上传未生效)")
            notes.append(f"  ❌ {rel} · {' · '.join(div)}")

    passed = bad == 0 and len(all_files) > 0
    head = (
        f"{'✅' if passed else '❌'} {skill:<38} "
        f"md文件 {len(all_files):>2} · 三方一致 {len(all_files) - bad}/{len(all_files)}"
    )
    return passed, [head, *(notes if (verbose or not passed) else [])]


def all_skill_names() -> list[str]:
    """在验范围 = 入口名单 `build_skill_zips.CLUSTER_SLUGS + STANDALONE_SLUGS` · **单一真相**(DEC-258 起).

    🔴 2026-09-03 抽出来:原来这行 glob 内联在 `main()` 里,而日跑守卫要用同一个范围 ——
    各写一份 = **同一个问题两个分母**(铁律 40.3 #1 的代码形态)。
    DEC-258:zip 通道退役后分母不再是 `dist/*.zip`(那是 Cowork 回滚窗的残件),改读名单本身;
    名单读不到才退回 zip stem(并 warning)。
    """
    try:
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        from build_skill_zips import (  # type: ignore[import-not-found]
            CLUSTER_SLUGS,
            STANDALONE_SLUGS,
        )

        return sorted({*CLUSTER_SLUGS, *STANDALONE_SLUGS})
    except Exception:  # noqa: BLE001 · 名单读不到退回 zip stem(旧分母 · 如实降级)
        return sorted(x.stem for x in DIST.glob("*.zip"))


# ────────────────────────────── DEC-258 · Claude Code 插件三方核验 ──────────────────────────────

MARKETPLACE_SKILLS = ROOT / "cowork-marketplace" / "plugins" / "china-invest-skills" / "skills"
INSTALLED_PLUGINS_JSON = Path.home() / ".claude" / "plugins" / "installed_plugins.json"
PLUGIN_KEY = "china-invest-skills@china-invest-local"


def installed_plugin_root() -> Path | None:
    """`~/.claude/plugins/installed_plugins.json` 里本插件的 installPath(= Claude Code 会话真读的技能目录)· 读不到返 None."""
    try:
        data = json.loads(INSTALLED_PLUGINS_JSON.read_text(encoding="utf-8"))
        entries = (data.get("plugins") or {}).get(PLUGIN_KEY) or []
        for e in entries:
            ip = e.get("installPath")
            if ip and Path(ip).is_dir():
                return Path(ip)
    except (OSError, ValueError):
        return None
    return None


def verify_skill_plugin(skill: str, verbose: bool = False) -> tuple[bool, list[str]]:
    """三方核验(DEC-258 · Claude Code 载体):git 源 ↔ 市场插件目录 ↔ 已装插件缓存 · 返 (passed, 明细行).

    两半处置不同,必须分开报:`市场≠git` = 没重建插件(归 Claude · `build_marketplace_plugin.py`);
    `已装≠市场` = 没更新插件(归 Claude · `claude plugin update china-invest-skills@china-invest-local`;
    新开的定时会话才用新版)。
    """
    notes: list[str] = []
    git_dir = _git_source_dir(skill)
    mk_dir = MARKETPLACE_SKILLS / skill
    inst_root = installed_plugin_root()
    inst_dir = (inst_root / "skills" / skill) if inst_root else None
    if git_dir is None:
        return False, [f"  ❌ git 源缺失:backups/skills_global[/clusters]/{skill}"]
    if not mk_dir.is_dir():
        return False, [
            f"  ❌ 市场插件目录缺失:cowork-marketplace/plugins/china-invest-skills/skills/{skill}(跑 build_marketplace_plugin)"
        ]
    if inst_dir is None or not inst_dir.is_dir():
        return False, [
            f"  ❌ 已装插件缺失:{PLUGIN_KEY} 下无 skills/{skill}(跑 claude plugin update)"
        ]
    g, m, i = (
        _md_hashes_from_dir(git_dir),
        _md_hashes_from_dir(mk_dir),
        _md_hashes_from_dir(inst_dir),
    )
    all_files = sorted(set(g) | set(m) | set(i))
    bad = 0
    for rel in all_files:
        a, b, c = g.get(rel), m.get(rel), i.get(rel)
        if a == b == c and a is not None:
            if verbose:
                notes.append(f"  ✓ {rel}")
            continue
        bad += 1
        miss = []
        if a is None:
            miss.append("git无")
        if b is None:
            miss.append("市场无")
        if c is None:
            miss.append("已装无")
        if miss:
            notes.append(f"  ❌ {rel} · 文件缺失:{'/'.join(miss)}")
        else:
            div = []
            if b != a:
                div.append("市场≠git(插件未重建)")
            if c != b:
                div.append("已装≠市场(插件未更新)")
            notes.append(f"  ❌ {rel} · {' · '.join(div)}")
    passed = bad == 0 and len(all_files) > 0
    head = (
        f"{'✅' if passed else '❌'} {skill:<38} "
        f"md文件 {len(all_files):>2} · 三方一致 {len(all_files) - bad}/{len(all_files)}(git↔市场↔已装)"
    )
    return passed, [head, *(notes if (verbose or not passed) else [])]


def main() -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(
        description="技能三方 SHA256 核验(默认 DEC-258 Claude Code 插件;--cowork 验沙箱 zip 通道)"
    )
    ap.add_argument("--skill", default=None, help="只验单个技能(默认全部入口名单)")
    ap.add_argument("--verbose", action="store_true", help="打印每个匹配文件")
    ap.add_argument(
        "--cowork", action="store_true", help="验 Cowork 沙箱 zip 通道(DEC-258 后只在回滚窗用)"
    )
    args = ap.parse_args()

    if not args.cowork:
        skills = [args.skill] if args.skill else all_skill_names()
        print(
            f"核验 {len(skills)} 个技能(三方:git 源 ↔ 市场插件目录 ↔ 已装插件缓存 {installed_plugin_root()})\n"
        )
        n_ok = 0
        for skill in skills:
            ok, lines = verify_skill_plugin(skill, args.verbose)
            for ln in lines:
                print(ln)
            n_ok += int(ok)
        print(f"\n{'✅' if n_ok == len(skills) else '❌'} {n_ok}/{len(skills)} 一致")
        return 0 if n_ok == len(skills) else 1

    roots = _sandbox_skills_roots()
    if not roots:
        print("[ERR] 未发现沙箱 skills-plugin 目录(APPDATA 缺失或 Cowork 未装)")
        return 1
    print(f"沙箱 skills root 候选 {len(roots)} 个 · git 源 {GIT_CLUSTERS.parent}")

    skills = [args.skill] if args.skill else all_skill_names()
    if not skills:
        print(f"[ERR] dist/skills_cowork 无 zip:{DIST}")
        return 1

    print(f"核验 {len(skills)} 个技能(三方:git 源 ↔ dist zip ↔ 沙箱)\n")
    n_pass = 0
    fails: list[str] = []
    for skill in skills:
        passed, lines = verify_skill(skill, roots, args.verbose)
        for ln in lines:
            print(ln)
        if passed:
            n_pass += 1
        else:
            fails.append(skill)

    print(f"\n{'=' * 60}")
    print(f"RESULT: {n_pass}/{len(skills)} PASS")
    if fails:
        print(f"FAIL({len(fails)}): {', '.join(fails)}")
        print("→ 沙箱≠git → sync 未拉最新(查 main.log SkillsPlugin 403?)· 先删后传 + 等 sync")
        return 2
    print("全部技能沙箱 = git 源 = 上传 zip(逐 .md SHA256 一致)· 沙箱技能确为最新版")
    return 0


if __name__ == "__main__":
    sys.exit(main())
