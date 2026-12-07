"""打 skill ZIP for Cowork UI 上传(2026-05-16 ship · DEC-218 第 6 批 2026-09-05 入口 29 → 21)

> 🪦 **2026-10-02 DEC-258 退役**:技能到 Claude Code 走本地市场插件(`scripts/build_marketplace_plugin.py` →
> `claude plugin update china-invest-skills@china-invest-local`),zip 上传沙箱的通道随 Cowork 载体退役。
> 本文件的 `CLUSTER_SLUGS` / `STANDALONE_SLUGS` 仍是**入口名单的唯一真相**(插件脚本 import 它),不删;
> `main()` 只在显式 `--legacy-cowork` 时才真打 zip(Cowork 90 天回滚窗用)。

本文件的 CLUSTER_SLUGS = 投资类 skill 入口的**唯一名单**(`docs/SKILL_NAMING_AUTHORITY.md` 引用式指向这里):
- 每个 cluster 1 ZIP(含 SKILL.md + reference/*.md + evals/ + scripts/ if 有)· 个数以 `--list` 与 `CLUSTER_SLUGS` 为准(铁律 40.3 #4 · 数字不写进文案)
- standalone 入口已全部并入 cluster reference(skill-58 / skill-70 退役至 `backups/skills_global/_retired/`)
- (Cowork 时代 · 历史)用户 Cowork UI 上传全部 ZIP 后,沙箱里旧的 8 个 standalone 需在 Customize → Skills 手动删除(红线 8)

ZIP 内顶层 dir = <cluster-slug> 或 <standalone-slug>(跟 plugin/skills/ 解压后一致)

输出路径:dist/skills_cowork/<slug>.zip

用法:
  uv run python scripts/build_skill_zips.py            # 真核 build 全部 ZIP
  uv run python scripts/build_skill_zips.py --list     # 列 ZIP 真核内容
  uv run python scripts/build_skill_zips.py --clean    # 清 dist/skills_cowork/
"""

from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

# 🔴 stdout 强制 UTF-8(DEC-204)· 本脚本不 import src ⇒ 拿不到包根那道 ——
# Windows 控制台默认 GBK,下面任何一句带 emoji 的 print 都会崩在**第一句**,
# 一个字结果都看不到。**它只在有输出的时候炸** ⇒ 越是在报真问题时越会哑掉。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]


ROOT = Path(__file__).resolve().parent.parent
BACKUPS = ROOT / "backups/skills_global"
DIST = ROOT / "dist/skills_cowork"

# cluster slug · 唯一入口名单(SKILL_NAMING_AUTHORITY §1 指向这里 · 个数 = len(CLUSTER_SLUGS))
CLUSTER_SLUGS = [
    "limit-move-comprehensive",
    "hot-money-comprehensive",
    "devil-bias-comprehensive",
    "valuation-comprehensive",
    "position-health-comprehensive",
    "sell-strategy-comprehensive",
    "theme-comprehensive",
    "earnings-comprehensive",
    "cross-market-comprehensive",
    "microstructure-comprehensive",
    # "regulatory-specialty-comprehensive",  # 🪦 DEC-287 L-6(2026-10-14 用户拍板减 4)· 内容已拆进 governance-risk / microstructure / limit-move · 目录留档
    "commodity-futures-comprehensive",
    "review-attribution-comprehensive",
    # "sentiment-style-comprehensive",  # 🪦 DEC-287 L-6 · 拆进 devil-bias / quant-regime / macro-info
    # "derivatives-hedging-comprehensive",  # 🪦 DEC-287 L-6 · 拆进 devil-bias / commodity-futures / cross-market
    "macro-info-comprehensive",
    "quant-regime-comprehensive",
    "company-fundamentals-comprehensive",
    "governance-risk-comprehensive",
    # "daily-workflow-comprehensive",  # 🪦 DEC-287 L-6 · 并入 research-dialogue
    "small-cap-tenbagger",
    "shortterm-playbook-comprehensive",  # DEC-287 K-1(2026-10-14)· 四种短线买法 · 执行官开场加载
    # 🔴 DEC-266(2026-10-03):两份**对话面角色卡**(不是方法库)—— 原 Cowork Project 盘中作战台 / 投研对话的说明迁成 skill,
    #    只在 `C:\trading-desk` 的 Code 会话里用,可读 `_shared/AGENT_IDENTITY.md` 与 SYSTEM_NOW §2(cowork-topology 的自包含禁令对它们例外)
    "intraday-ops-desk",
    "research-dialogue",
]

# standalone 入口:DEC-218 第 6 批(2026-09-05)全部并入 cluster reference · 名单留空(build_marketplace_plugin 同源 import)
STANDALONE_SLUGS: list[str] = []


def _zip_dir(src_dir: Path, zip_path: Path, arc_root: str) -> int:
    """zip src_dir 全部文件 · ZIP 内 arcname 以 arc_root/ 开头 · 返文件数"""
    n = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(src_dir.rglob("*")):
            if f.is_file():
                arc = arc_root + "/" + str(f.relative_to(src_dir)).replace("\\", "/")
                zf.write(f, arcname=arc)
                n += 1
    return n


def build_cluster_zip(slug: str) -> tuple[Path, int]:
    src = BACKUPS / "clusters" / slug
    if not src.is_dir():
        raise FileNotFoundError(f"cluster src missing: {src}")
    zip_path = DIST / f"{slug}.zip"
    n = _zip_dir(src, zip_path, slug)
    return zip_path, n


def build_standalone_zip(slug: str) -> tuple[Path, int]:
    src = BACKUPS / slug
    if not src.is_dir():
        raise FileNotFoundError(f"standalone src missing: {src}")
    zip_path = DIST / f"{slug}.zip"
    n = _zip_dir(src, zip_path, slug)
    return zip_path, n


def list_zips() -> int:
    """真核列全部 ZIP 真核计划内容(不真打)"""
    print(f"{len(CLUSTER_SLUGS)} cluster ZIP(数以 CLUSTER_SLUGS 为准)· 输出到 {DIST}/")
    for slug in CLUSTER_SLUGS:
        src = BACKUPS / "clusters" / slug
        if not src.is_dir():
            print(f"  [MISSING] {slug}")
            continue
        n_files = sum(1 for f in src.rglob("*") if f.is_file())
        print(f"  {slug}.zip · {n_files} files")
    print()
    print(f"{len(STANDALONE_SLUGS)} standalone ZIP · 输出到 {DIST}/")
    for slug in STANDALONE_SLUGS:
        src = BACKUPS / slug
        if not src.is_dir():
            print(f"  [MISSING] {slug}")
            continue
        n_files = sum(1 for f in src.rglob("*") if f.is_file())
        print(f"  {slug}.zip · {n_files} files")
    print()
    print(f"Total: {len(CLUSTER_SLUGS) + len(STANDALONE_SLUGS)} ZIP")
    missing = _missing_sources()
    if missing:
        print()
        print(
            f"🔴 **{len(missing)} 个打包源不存在 ⇒ 打出来的 zip 会少这几个,而 Cowork 侧不会报错**:"
        )
        for slug in missing:
            print(f"   [MISSING] {slug}")
        print("   ⚠️ standalone 源在 `backups/skills_global/<slug>/`(**不是** clusters/ 下)")
        return 2
    return 0


def clean() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
        print(f"Cleaned {DIST}/")
    return 0


def _missing_sources() -> list[str]:
    """全部 zip 的源目录里,哪些不存在.

    🔴 **2026-08-18 加,因为我自己刚踩了一次**(`pending_work#215`):
    归档 106 个 v3 单体时按 `skill-*` 通配 `git mv`,把 **8 个现役 standalone 的打包源**
    一起移走了 —— `skill-04/13/38/58/70/81/82/competence-circle` 就住在
    `backups/skills_global/<slug>/`,与 v3 镜像**同一层、同一命名规律**。

    🔑 **为什么动手前的检查没拦住**:我 grep 了「有没有人在读这些目录」,
    扫的是 `src/` + `cowork-projects-source/` + `.claude/` —— **漏了 `scripts/`**,
    而打包器正是**构建期读方**。⇒ 那次验证的分母选窄了,而窄掉的正好是唯一的真读方。
    (同铁律 38⑤:守卫的**覆盖面**也要审计 —— 有检查 ≠ 检查得到。)

    ⚠️ 而当时 `--list` **印了 8 行 MISSING 然后返 0** ⇒ 在 CI/脚本里看就是「通过」。
    现在缺源一律非零退出:**打出一个少几个 skill 的 zip 集,Cowork 侧不会报任何错**,
    只会在某次 LLM 调不到某个 skill 时才暴露 —— 那正是本轮反复抓的那一族。
    """
    out: list[str] = []
    for slug in CLUSTER_SLUGS:
        if not (BACKUPS / "clusters" / slug).is_dir():
            out.append(f"clusters/{slug}")
    for slug in STANDALONE_SLUGS:
        if not (BACKUPS / slug).is_dir():
            out.append(slug)
    return out


def build_all() -> int:
    # 🔴 前置门 0(2026-08-18)· 源缺失就别打包 —— 见 `_missing_sources` docstring
    missing = _missing_sources()
    if missing:
        print(f"BLOCKED · {len(missing)} 个打包源不存在,拒绝打包(否则会静默打出残缺的 zip 集):")
        for slug in missing:
            print(f"   [MISSING] {slug}")
        return 1

    # ⚠️ DEC-122 批7-1(2026-06-10)· repackage 前置门:KB 路径存在性校验
    # 死路径非 0 → 不许打包(治 F1:~186 死引用让 D8.3 被架空 · LLM 编 Citation)
    import subprocess

    kb_check = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "verify_kb_references.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if kb_check.returncode != 0:
        print(
            "BLOCKED · KB 路径校验 FAIL · 先修死路径再打包(scripts/verify_kb_references.py --list)"
        )
        print(kb_check.stdout[-2000:])
        return 1
    print("KB 路径校验 PASS(repackage 前置门 · DEC-122 批7-1)")

    DIST.mkdir(parents=True, exist_ok=True)
    total_files = 0
    total_size = 0
    print(f"Building {len(CLUSTER_SLUGS) + len(STANDALONE_SLUGS)} ZIP to {DIST}/ ...")
    print()
    for slug in CLUSTER_SLUGS:
        try:
            zp, n = build_cluster_zip(slug)
            sz = zp.stat().st_size
            total_files += n
            total_size += sz
            print(f"  [CLUSTER] {slug}.zip · {n} files · {sz / 1024:.1f} KB")
        except Exception as e:  # noqa: BLE001
            print(f"  [FAIL] {slug}: {type(e).__name__}: {e}")
            return 1
    print()
    for slug in STANDALONE_SLUGS:
        try:
            zp, n = build_standalone_zip(slug)
            sz = zp.stat().st_size
            total_files += n
            total_size += sz
            print(f"  [STANDALONE] {slug}.zip · {n} files · {sz / 1024:.1f} KB")
        except Exception as e:  # noqa: BLE001
            print(f"  [FAIL] {slug}: {type(e).__name__}: {e}")
            return 1
    print()
    print(
        f"Total: {len(CLUSTER_SLUGS) + len(STANDALONE_SLUGS)} ZIP · {total_files} files · {total_size / 1024:.1f} KB"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="列 ZIP 计划内容(不真打)")
    ap.add_argument("--clean", action="store_true", help="清 dist/skills_cowork/")
    ap.add_argument(
        "--legacy-cowork",
        action="store_true",
        help="DEC-258 退役后仍要打 zip(Cowork 回滚窗)时显式传;不传 = 只印退役说明,exit 3",
    )
    args = ap.parse_args()

    if args.list:
        return list_zips()
    if args.clean:
        return clean()
    if not args.legacy_cowork:
        print(
            "🪦 build_skill_zips 已随 DEC-258(2026-10-02)退役:技能走 `scripts/build_marketplace_plugin.py` → "
            "`claude plugin update china-invest-skills@china-invest-local`;Cowork 回滚窗要打 zip 请加 --legacy-cowork"
        )
        return 3
    return build_all()


if __name__ == "__main__":
    sys.exit(main())
