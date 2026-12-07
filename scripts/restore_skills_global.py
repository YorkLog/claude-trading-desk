"""
⛔ **本脚本已失效,别跑**(2026-08-18 标废 · `pending_work#215`)

两条理由,任何一条都足够:

1. **它的目标路径不是真源了。** 它恢复到 `~/.claude/skills/`,而 DEC-086 之后
   Cowork 技能走的是**沙箱 plugin 的 model-invoke**,跟这个目录无关
   (`SKILL_NAMING_AUTHORITY` 顶部原话:(略))。
   现查本机该目录只剩 4 项,其中一项名字就叫 `_DEPRECATED_china-invest-skills_DO-NOT-EDIT.md`。
2. **它铺的是一整套 v3 内容。** 它拷的是 `backups/skills_global/skill-*/` —— 那 106 个单体
   (2026-08-18 试过归档,被当时 96 处 tests/scripts 引用证伪并回滚 · `pending_work#215` 的销账文写「已归档」与树不符)
   **已于 2026-09-06 真正 `git mv` 到 `backups/skills_global/_v1_singles/`**(DEC-218 阶段 3 关账 · 用户拍板 · 引用面现查为 0),
   本脚本的 `SRC` 顶层已没有 `skill-*` 目录;它们是 **v3**(含 89 处已从 Cowork 删除的任务名)。照跑 = 把一整套过期内容铺到一个没人读的路径上。

**真的要恢复技能怎么办**:`backups/skills_global/clusters/` 是权威源 →
`build_skill_zips` 打 29 zip → 用户在 Cowork 重传。git 版本史 + NAS 灾备已是权威备份
(`ops_jobs.py` 里那句「backup_skills_global 已删 · DEC-097」是同一个结论的另一面)。

────────────────────────────────────────────────────────────
以下为原文保留(考古用):

反向恢复 backups/skills_global/ → ~/.claude/skills/
单向只读快照真恢复(重装电脑 / 换机器后用)

═══════════════════════════════════════════════════════════════════════
▶ 用途
═══════════════════════════════════════════════════════════════════════
当 ~/.claude/skills/ 丢失(重装电脑 / 重装 Claude Code)· 从项目仓库的
backups/skills_global/ 恢复 106 个 skill-* 目录(105 投资类 + skill-stocktake)。

═══════════════════════════════════════════════════════════════════════
▶ 真核铁律
═══════════════════════════════════════════════════════════════════════
1. 只覆盖 skill-* 目录 · 不影响其他第三方 Skill(python-patterns 等)
2. 每个 skill 目录全量覆盖(若已存在 · 先删后覆盖)
3. 真核备份元数据 _BACKUP_META.txt 存在 + 真核 skill 数量 ≥ 100

═══════════════════════════════════════════════════════════════════════
▶ 用法
═══════════════════════════════════════════════════════════════════════
    python scripts/restore_skills_global.py
"""

import pathlib
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

SRC = pathlib.Path(r"C:\trading-desk\backups\skills_global")

# 🔴 运行时硬拦(2026-08-18)· 光在 docstring 里写「别跑」拦不住手滑,
#    而这个脚本的失败模式是**静默铺一整套 v3 内容到一个没人读的目录**(不报错)。
# 🔴 **无条件拦**(2026-08-18)· 原判据是「源目录没了就拦」,而 `#215` 的归档已完整回滚
#    ⇒ 源又回来了 ⇒ 那个判据**当场失效,而且不报错**(它只会安静地不拦)。
#    拦截理由从来不是「源在不在」,是上面 docstring 那两条:目标路径已废 + 源是 v3 内容。
if True:
    sys.stdout.write(
        "⛔ 本脚本已失效(pending_work#215):目标 ~/.claude/skills 早已不是 Cowork 技能真源,"
        "而源 backups/skills_global/skill-*/ 是 v3 内容(含已从 Cowork 删除的任务名)。\n"
        "   恢复技能走 clusters/ → build_skill_zips → Cowork 重传。详见本文件 docstring。\n"
    )
    sys.exit(3)
DST = pathlib.Path.home() / ".claude" / "skills"


def main() -> None:
    if not SRC.exists():
        print(f"[FAIL] 备份源不存在: {SRC}")
        print("   请先确认本项目 backups/skills_global/ 存在(若 git clone 后 untracked 文件丢失)")
        sys.exit(1)

    meta = SRC / "_BACKUP_META.txt"
    if not meta.exists():
        print(f"[FAIL] 备份元数据不存在: {meta}")
        print("   备份可能不完整 · 请先跑 backup_skills_global.py 重新备份")
        sys.exit(1)

    print("[LIST] 备份元数据:")
    print(meta.read_text(encoding="utf-8"))
    print()

    # 真核 skill-* 数量
    skill_dirs = sorted([d for d in SRC.iterdir() if d.is_dir() and d.name.startswith("skill-")])
    if len(skill_dirs) < 100:
        print(f"[FAIL] 备份 skill-* 数量异常: {len(skill_dirs)} < 100")
        print("   备份可能不完整 · 请检查")
        sys.exit(1)

    # 用户确认(防误操作)
    print(f"[WARN]  即将恢复 {len(skill_dirs)} 个 skill-* 目录到:")
    print(f"    {DST}")
    print("   每个 skill 目录会被全量覆盖(若已存在)")
    print("   其他第三方 Skill(python-patterns 等)不受影响")
    confirm = input("   继续?(yes/no): ").strip().lower()
    if confirm != "yes":
        print("已取消")
        sys.exit(0)

    # 创建 ~/.claude/skills/(若不存在)
    DST.mkdir(parents=True, exist_ok=True)

    # 逐个恢复
    count = 0
    for src_dir in skill_dirs:
        dst_dir = DST / src_dir.name
        if dst_dir.exists():
            shutil.rmtree(dst_dir)
        shutil.copytree(src_dir, dst_dir)
        count += 1

    print(f"[OK] 真恢复完成: {count} 个 skill-* 目录")
    print(f"   - 恢复位置: {DST}")
    print("   - 真生产立即生效(Cowork / Code / CLI 三 tab 都用)")


if __name__ == "__main__":
    main()
