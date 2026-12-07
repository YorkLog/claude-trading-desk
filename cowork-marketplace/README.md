# china-invest-local 本地插件市场(DEC-169 #4 · DEC-170 Step 5b 正式态)

> 本地 git 仓库市场源(方法论不出机)。**正式态(2026-07-25)**:含 `china-invest-skills` 正式插件(29 入口 = 21 cluster + 8 standalone · 生成脚本从权威源产出);step2-probe 探针已随迁移移除。现行 29 zip 通道**平行运行未动**(删除时机等用户拍板;删 zip 时需同步(略):`anthropic-skills:` → `china-invest-skills:` · 2026-07-25 评估 43 文件 48 处)。

## 分发链路(实证于 2026-07-25 · Step 2 试点 + Step 5b 正式迁移)

1. 改技能内容(**只改权威源 `backups/skills_global` · P1**,本目录是生成产物不手改)
2. `uv run python scripts/build_marketplace_plugin.py`(自动:KB 校验前置门 → 29 入口全量重生成 → plugin.json 写日期戳 version)
3. `git commit`(市场按 git 仓识别,未 commit 的改动不会分发 → 天然强制 P1 commit 义务)
4. `claude plugin update "china-invest-skills@china-invest-local"`(⚠️ 必须带 `@china-invest-local` 全名,裸名报 not found)
5. 生效:**新会话生效**(官方 "Restart to apply")。scheduled task 每次跑都是新会话 → 下一次任务自动用新版,无需 app 重启。

`claude plugin marketplace update china-invest-local` 只刷新市场元数据,**不**升级已装插件——升级必须走第 4 步。

## 回滚

- 单插件:`claude plugin uninstall "china-invest-skills@china-invest-local"`
- 整市场:`claude plugin marketplace remove china-invest-local`(zip 通道原样在,零损伤)

## 环境事实(2026-07-25 实测)

- 安装落盘:`~/.claude/plugins/cache/china-invest-local/<plugin>/<version>/`,注册 `~/.claude/plugins/installed_plugins.json`(user scope · 记录 gitCommitSha)
- 市场声明:`~/.claude/settings.json` → `extraKnownMarketplaces`
- ✅ 死缓存已清理:`~/.claude/plugins/cache/local-desktop-app-uploads/`(2026-05-10 上传遗留 106 旧技能 · 零注册零引用核实后删除 · 用户 2026-07-25 拍板)
- ⚠️ `~/.claude/skills/` 有 `_DEPRECATED_china-invest-skills_DO-NOT-EDIT.md` 标记 · 权威源永远是 `backups/skills_global`(P1)

## 待办

- [x] 会话层 resolution 落锤 ✅ 2026-07-25(用户新对话亲验:探针可见+口令返回 → **Step 2 完整通过**)
- [x] 正式技能迁移 ✅ 2026-07-25 Step 5b(`china-invest-skills` v2026.725.1834 · 29 skills 130 files 装成 user scope · 抽 3[skill-58/limit-move/skill-82] 与权威源逐字一致 + 全量 diff 130 文件一致)
- [x] 探针插件移除 ✅ 2026-07-25(uninstall + 市场条目删 + 目录删)
- [ ] 29 zip 通道删除(✅ 用户拍板 2026-07-25:**下周生产真用一周后删** · ⏰ 2026-07-31 周五复核市场通道被 scheduled task 真用无异常 → 执行 invoke 前缀切换批 `anthropic-skills:` → `china-invest-skills:` 43 文件 48 处 + spec/skill 内引用重验 + 删 29 zip)
