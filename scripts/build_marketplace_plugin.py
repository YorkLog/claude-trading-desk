"""DEC-170 Step 5b · 从 backups/skills_global 生成本地市场正式插件(2026-07-25 ship)

DEC-169 #4 技能分发市场化(本地 git 市场 china-invest-local · 替代 29 zip 手动重传):
- 入口名单 = build_skill_zips.CLUSTER_SLUGS(DEC-218 第 6 批起 21 cluster · standalone 已并入 ·
  与 scripts/build_skill_zips.py 同名单 · 全目录复制含 reference/)
- 产出:cowork-marketplace/plugins/china-invest-skills/(skills/<slug>/... + plugin.json)
- version = 日期戳 semver(YYYY.MDD.HHMM · 单调递增 · plugin update 按版本判断有无更新)
- 前置门:verify_kb_references.py(DEC-122 批7-1 · 与 zip 打包同门 · 死路径非 0 不许产出)
- 分发链路(README 实证):本脚本 → git commit → `claude plugin update
  china-invest-skills@china-invest-local` → 新会话生效(scheduled task 下次跑自动用新版)
- ⚠️ 平行运行期:旧 29 zip 通道(anthropic-skills: 前缀)原样 · 本插件前缀
  china-invest-skills: · invoke 前缀切换批随 zip 删除时机走(用户拍板)

用法:
  uv run python scripts/build_marketplace_plugin.py          # 真核生成插件目录
  uv run python scripts/build_marketplace_plugin.py --check  # 只列计划(不写)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# ⚠️ DEC-170 Step 5b 钦定 · 入口名单与 build_skill_zips.py 保持同源同步(唯一名单在那边)
# (SKILL_NAMING_AUTHORITY §0.5.1/0.5.2 · 改名单必须两脚本同改 + 铁律 13)
from build_skill_zips import CLUSTER_SLUGS, STANDALONE_SLUGS  # type: ignore[import-not-found]

ROOT = Path(__file__).resolve().parent.parent
BACKUPS = ROOT / "backups/skills_global"
PLUGIN_DIR = ROOT / "cowork-marketplace/plugins/china-invest-skills"
PLUGIN_NAME = "china-invest-skills"


def _date_version() -> str:
    """日期戳 semver:2026.725.1830(月日/时分转 int 去前导零 · 单调递增)"""
    now = datetime.now()
    return f"{now.year}.{now.month}{now.day:02d}.{now.hour * 100 + now.minute}"


def build(check_only: bool = False) -> int:
    # 前置门:KB 路径校验(DEC-122 批7-1 · 与 build_skill_zips 同门)
    kb = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "verify_kb_references.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if kb.returncode != 0:
        print("BLOCKED · KB 路径校验 FAIL · 先修死路径再产出插件")
        print(kb.stdout[-2000:])
        return 1
    print("KB 路径校验 PASS(前置门 · DEC-122 批7-1)")

    slugs = [("clusters/" + s, s) for s in CLUSTER_SLUGS] + [(s, s) for s in STANDALONE_SLUGS]
    missing = [rel for rel, _ in slugs if not (BACKUPS / rel).is_dir()]
    if missing:
        print(f"BLOCKED · 权威源缺目录:{missing}")
        return 1

    version = _date_version()
    if check_only:
        for rel, slug in slugs:
            n = sum(1 for f in (BACKUPS / rel).rglob("*") if f.is_file())
            print(f"  {slug} · {n} files")
        print(f"计划:{len(slugs)} skills → {PLUGIN_DIR} · version={version}")
        return 0

    # 重建 skills/ 全量(幂等 · 删旧再生 · 防孤儿文件残留)
    skills_out = PLUGIN_DIR / "skills"
    if skills_out.exists():
        shutil.rmtree(skills_out)
    total = 0
    for rel, slug in slugs:
        dst = skills_out / slug
        shutil.copytree(BACKUPS / rel, dst)
        total += sum(1 for f in dst.rglob("*") if f.is_file())

    meta_dir = PLUGIN_DIR / ".claude-plugin"
    meta_dir.mkdir(parents=True, exist_ok=True)
    plugin_json = {
        "name": PLUGIN_NAME,
        "description": (
            "China-invest 投资技能正式插件(21 cluster 入口 · standalone 已并入 cluster reference · DEC-218 第 6 批 · "
            "权威源 backups/skills_global 生成 · DEC-169 #4 / DEC-170 Step 5b)"
        ),
        "version": version,
        "author": {"name": "用户"},
    }
    (meta_dir / "plugin.json").write_text(
        json.dumps(plugin_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"OK · {len(slugs)} skills · {total} files · version={version} → {PLUGIN_DIR}")
    print(
        "下一步:git commit → claude plugin install/update "
        f'"{PLUGIN_NAME}@china-invest-local" → 新会话生效'
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只列计划(不写)")
    args = ap.parse_args()
    return build(check_only=args.check)


if __name__ == "__main__":
    sys.exit(main())
