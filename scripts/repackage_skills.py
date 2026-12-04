"""通用纯重打包 · backups/skills_global → dist/skills_cowork/<name>.zip(无任何内容转换).

⚠️ 与 scripts/archive/2026-06-03-northstar-c3/dec085_repackage_plugin_skills.py 区别:
  dec085 那个是**一次性 v8 迁移**(剥 frontmatter / 加 v8 header / 删 DEC-070 表 / Ariston anchor
  / wording sync)——**绝不重跑**(会重复施加迁移)。本脚本**只做纯 zip 重建**(改 SKILL.md 后重打包),
  zip 结构与 verify_sandbox_skills.py 期望一致(<plugin>/SKILL.md · 剥 .pyc · LF/CRLF 由 verify 归一)。

用法:
  uv run python scripts/repackage_skills.py <name1> <name2> ...   # 只重打指定 plugin
  uv run python scripts/repackage_skills.py --all                 # 全部 cluster 入口(名单 = clusters/ 目录)
  cluster 名(如 theme-comprehensive)在 clusters/ 下找;standalone 入口已随 DEC-218 第 6 批并入 cluster,不再单打。

退出码:0 全成功 · 1 有失败。
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLUSTERS_DIR = ROOT / "backups" / "skills_global" / "clusters"
SINGLE_DIR = ROOT / "backups" / "skills_global"
DIST_DIR = ROOT / "dist" / "skills_cowork"


def _base_dir_for(name: str) -> Path | None:
    """plugin 源目录所在 base(cluster 在 clusters/ · single 在根)· 返 base_dir 或 None."""
    if (CLUSTERS_DIR / name).is_dir():
        return CLUSTERS_DIR
    if (SINGLE_DIR / name).is_dir():
        return SINGLE_DIR
    return None


def repackage(name: str) -> tuple[bool, str]:
    """纯 zip 重建 · arcname = <plugin>/相对路径(对齐既有 zip + verify_sandbox)."""
    base_dir = _base_dir_for(name)
    if base_dir is None:
        return False, f"{name}: 源目录缺失(clusters/ 和根都没有)"
    plugin_dir = base_dir / name
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = DIST_DIR / f"{name}.zip"
    n_files = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(plugin_dir.rglob("*")):
            if file.is_file() and not file.name.endswith(".pyc"):
                zf.write(file, file.relative_to(base_dir))
                n_files += 1
    return True, f"{name}: {n_files} 文件 → {zip_path.name} ({zip_path.stat().st_size} bytes)"


_ALL_CLUSTERS = (
    tuple(sorted(p.name for p in CLUSTERS_DIR.iterdir() if p.is_dir()))
    if CLUSTERS_DIR.is_dir()
    else ()
)
_ALL_SINGLE: tuple[str, ...] = ()  # DEC-218 第 6 批:standalone 入口已并入 cluster


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    names = list(_ALL_CLUSTERS) + list(_ALL_SINGLE) if args == ["--all"] else args
    print(f"=== 纯重打包 {len(names)} plugin → dist/skills_cowork/ ===")
    n_ok = 0
    fails: list[str] = []
    for name in names:
        ok, msg = repackage(name)
        print(f"  {'OK' if ok else 'XX'} · {msg}")
        if ok:
            n_ok += 1
        else:
            fails.append(name)
    print(f"\nRESULT: {n_ok}/{len(names)} 重打包成功")
    if fails:
        print(f"FAIL: {', '.join(fails)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
