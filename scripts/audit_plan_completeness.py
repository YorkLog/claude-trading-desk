"""铁律 45 的机器面 —— 扫「已拍板/已承诺但没有归属」的多步方案步骤(孤儿承诺).

## 为什么要有这个脚本(2026-08-18)

铁律 45 立于 2026-08-18,起因是一条 **13 步方案漏了第 9 步(R8)**,而
`issue_verify` / `handoff_check` / `constant_registry` / `verify_data_contracts` /
`gen_system_map` **一个都拦不住** —— 它们审的全是「当前状态的健康度」,
**没有一个审「一份已经拍板的多步方案,是不是真的执行完了」**(45.1 原话)。

45.2 把做法写成了三步(列方案 → 逐步现查 → 每个缺口必须有归属),但**只写了做法,没给工具**
⇒ 它依赖每一轮审计的人**记得去做**。而这正是 45 自己在治的病。

**同一轮里第二次实证**(它就是这么被发现的):
`DEC-153` 正文写着「**53 条未深核**(审计超 80 上限):第二轮补跑」——
写于 **2026-06-25**,现查 `pending_work` **零条**、全仓无第二轮记录 ⇒ **孤儿 54 天**。
更糟的是那 53 条**从没被枚举过**(报告只给了计数),⇒ **它在物理上不可能被执行**。

## 判据设计(刻意保守 · 宁可漏报不可噪声)

一条「承诺」= 命中承诺词。**只有同时满足下面全部**才判孤儿:

1. 命中承诺词(`待办` / `未做` / `留第二轮` / `补跑` / `待补` / `下一批` / `待执行` …)
   —— 词表两轮实测收窄过,排除项与理由见 `_COMMIT_PAT` 下方注释
2. **同行 + 前后各 2 行**里都没有归属标记(`✅` / `已执行` / `已完成` / `已作废` /
   `won't-fix` / `pending_work#N` / `#NNN` / `DEC-NNN` / `已 drop` …)
3. 文件**没有** supersede / 退役 / 归档横幅(那些是历史留档,不欠账)

🔴 **为什么保守**:一个噪声大的检查器 = 训练人忽略告警最快的方式
(DESIGN-C 机器②:「只有 drift 没有 eval 影响 = 假警,只会烧掉 on-call」)。
本脚本宁可漏掉一些真孤儿,也不能每天报几百条。**漏报由每轮审计的人补,噪声会让所有人都不看。**

⚠️ **本脚本只读**,零写库、零副作用 —— 与 `run_candidate_pool_gc` 那个教训相反的一面。

🔴 **读到「孤儿承诺 0 条」时,先跑 `--selftest`**(2026-08-18 全量清零那天当场加的):
`0` 有两种成因 —— **真的清干净了**,和**探测器被改坏了**(比如为了降数放宽了 `_DISPOSED_PAT`、
或 `SCAN_GLOBS` 打不中文件了),而两者在终端上长得**一模一样**。
`--selftest` 往扫描面丢一份必然命中的临时件、跑一遍、再删掉:命中 = 探测器活着,0 是真 0;
没命中 = 这个 0 是假的,别信。⚠️ 这正是本轮反复抓到的形状(判据恒真 / 分母被抽走 / 整表失配)。

用法:
    uv run python scripts/audit_plan_completeness.py            # 全量
    uv run python scripts/audit_plan_completeness.py --days 60  # 只看近 60 天改过的文件
    uv run python scripts/audit_plan_completeness.py --json     # 机器读
    uv run python scripts/audit_plan_completeness.py --selftest # 探测器活着吗(读到 0 条时必跑)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

SCAN_GLOBS: tuple[str, ...] = ("docs/decisions/**/DEC-*.md", "docs/audits/**/*.md")

#: 承诺词 —— 「有人答应要做某件事」的措辞
#: ⭐ 2026-08-19 议题4 换载体②:补铁律 41.1 的折中伪装措辞(此前只有伪装 1「下一批」)。
#:    41.1 硬条款要求这五类措辞**同行必须附阻塞依据** —— 而「附没附」此前纯靠人记得
#:    (高频+低注意力+零机器面 = 43.2 必漏形)。进本词表后:写了伪装措辞又没在 2 行内
#:    给归属/阻塞标记 ⇒ 判孤儿进日报 —— 机器面替纪律站岗。
#:    ⚠️ 「先上最小版/先用代理」不进词表:它们在方案文档里大量作**合法分期**(41.2 三判据过)
#:    描述用,全量入表 = 假阳洪水(与「第 N 步」被排除同理);先收窄到欠账语气最强的三种。
_COMMIT_PAT = re.compile(
    r"待办|未做|尚未做|留第二轮|留待下(?:一)?轮|待补(?!充说明)|"
    r"下一批|归下一批|剩余步骤|待执行|待落地|待接线|"
    r"等.{1,8}成熟(?:了)?再|以后再说"
)
#: 🔴 **`补跑` 撤出词表**(2026-09-19 实测):53 条命中里它贡献 5 条,**0 条是欠账** ——
#:    「am 槽 13:31 补跑」是时间线、「补跑必须沿用被补那晚的日期」是规则、「机械补跑读数」是选项;
#:    它描述的是**一种动作**不是**一件欠着的事**。真欠账写成「待补跑」时 `待补` 已命中。
#: ⚠️ 「归阶段N」扩入即撤(2026-08-19 首跑实测):历史档案里它大量描述**已完成**阶段的
#:    归属(DEC-184「归阶段1 项2/3/4」= 事实陈述非欠账)—— 与「第 N 步」被排除同理。
#: 🔴 **刻意排除 `第 N 步` 与 `TODO`**(首跑实测):
#: 它们**描述流程**而不是**承诺欠账** —— 首跑 99 条里它们贡献了大部分假阳,
#: 例:`DEC-005:97「周度第 2 步代码偏离」`(表格里的流程名)· `DEC-032:68「搜 TODO/stub/mock(红旗)」`
#: (这是**审计动作**不是欠账)· `DEC-055「加第 0 步」`(方案内容本身)。
#: ⚠️ 排除它们**不会漏掉 R8 那种**:R8 的载体行是「**待办** = §6 第 7~13 步」,`待办` 已命中。
#: 🔴 **二轮再排除 `未执行` / `未落地` / `未接线`**(同样是实测):它们绝大多数在**描述一个现象**
#: 而不是**承诺一件事** —— 例:`DEC-081「用户实际未执行任何动作 → holdings 显示不真实持仓」`
#: (这是**病情描述**)· `DEC-083「actually_executed IS NULL / False · 未执行」`(**字段取值说明**)。
#: 🔑 判断规则(留给以后加词时用):**问这个词后面跟的是「一件要做的事」还是「一个已发生的状态」**。

#: 归属标记 —— 「这件事已经有下落了」的措辞(**任一命中即不算孤儿**)
_DISPOSED_PAT = re.compile(
    r"✅|✔|🟢|已执行|已完成|已上线|已落地|已作废|已废止|已撤|已 ?drop|已 ?dropped|"
    r"won'?t-?fix|不做|放弃|已销账|已归档|已 ?resolved|已登记|排批\s?\d|"
    r"pending_work\s*#?\s*\d+|#\d{2,3}\b|DEC-\d{3}|ISSUE-\w+|"
    # 2026-09-19 补两类(53 条实测里 11 条属此 · 0 条真欠账):
    # ① 铁律 41.1 要求的**阻塞依据本身**就是归属(「未做 · 阻塞依据:生产库被锁」)—— 首版 docstring
    #    写着「给归属/阻塞标记」,而正则里从没有过「阻塞」二字(D6:判据文字与判据代码分裂);
    # ② **否定句**(「无「未做」项」「当前无待办」「不是待办」)—— 字面命中承诺词,说的恰恰是没有欠账。
    r"阻塞依据|阻塞[::]|被.{0,12}阻塞|无「?(?:未做|待办)|不是待办"
)

#: 整份文件的免疫横幅 —— 历史留档不欠账
_ARCHIVED_PAT = re.compile(
    r"已被\s*supersede|请勿引用|本任务已停用|历史留档|仅供历史追溯|只存档不维护"
)

#: 🔴 **审计证据面豁免**(2026-09-03 · PLAN 9.8)· 分母订正,不是放水
#
# `docs/audits/evidence/**` 装的是**一次审计当场落的现查原料**(各 lane 的读数、SQL、
# 逐条判读)。它们**天生**长得像孤儿承诺:一份 lane 报告的正文就是在写
# 「这条归 X 批 / 这条留给下一轮 / 这条待用户裁」—— 那是**报告的体裁**,不是欠账。
# 真正的欠账出口在 `PLAN` / `pending_work` / `SYSTEM_ISSUES_BACKLOG`,而本工具照样扫它们。
#
# 实测:不豁免时 43 条孤儿里 **23 条来自 evidence/**(`lane-L6` 一份就贡献 18 条)——
# 那 23 条**没有一条是真欠账**,而它们把另外 20 条真的淹掉了。
# 🔑 判据面里混进一整类「体裁上必然命中」的语料,读数就不再是「有多少欠账」,
#    而是「我扫了多少份审计报告」——**分母错了,而每一条命中单看都很合理**(铁律 47.1 D6)。
#
# ⚠️ **为什么走目录不走 marker**(`<!-- audit-evidence -->`):marker 要求**每一份新证据件
#    的作者记得加那一行** = 高频 + 低注意力 + 零机器面 = 铁律 43.2 的必漏形态;
#    而目录本身就是那个语义,不需要任何人记得。
# ⚠️ **豁免面刻意只到 `evidence/`**:`docs/audits/*.md`(PLAN / HANDOFF / receipts)一律照扫 ——
#    把整个 `docs/audits/` 豁免掉会顺手把 `_selftest` 的探针件也盖住(它落在
#    `docs/audits/_SELFTEST-orphan-detector.md`)⇒ 自测当场变恒绿。
_EVIDENCE_EXEMPT_PREFIXES: tuple[str, ...] = ("docs/audits/evidence/",)


def _is_evidence(path: Path) -> bool:
    try:
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        rel = str(path).replace("\\", "/")
    return rel.startswith(_EVIDENCE_EXEMPT_PREFIXES)


#: 归属标记的搜索半径(行)· 方案文档常把状态写在下一行的表格/引用块里
_CONTEXT_RADIUS = 2


def _changed_within(path: Path, days: int) -> bool:
    """文件在 N 天内被 git 改过(用 git 而不是 mtime —— mtime 会被 checkout 重置)."""
    try:
        out = subprocess.run(
            ["git", "log", "-1", f"--since={days}.days", "--format=%H", "--", str(path)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        return bool(out.stdout.strip())
    except Exception:  # noqa: BLE001 · git 不可用就不过滤(宁可多扫)
        return True


def scan_file(path: Path) -> list[dict[str, Any]]:
    """单文件 → 孤儿承诺行列表(纯扫描 · 无副作用)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    if _ARCHIVED_PAT.search(text[:4000]):  # 横幅只在文件头找
        return []
    lines = text.split("\n")
    out: list[dict[str, Any]] = []
    for i, line in enumerate(lines):
        if not _COMMIT_PAT.search(line):
            continue
        # 归属窗口 = 本行 ± _CONTEXT_RADIUS 行。
        # 🔴 2026-08-18 记一次**我自己走错方向的修法**(比结论更值得留):
        #    修 `DEC-177` 那条真孤儿时,我写的处置说明**又被判成两条新孤儿**
        #    (说明文字必然复述承诺词,而 ✅ 标记在段首、离它 >2 行)⇒ 修一条冒两条、计数不动。
        #    我的第一反应是**把窗口放宽到整个段落** —— 实测确实降到 48 条,
        #    但同时吃掉了两条**真孤儿**:`DESIGN-money-actor` 的「R7 尚未做」
        #    (邻行表格带 DEC 号)、`HISTORICAL-NEGATIVE` 的「53 条未深核」
        #    (同一个引用块里第 3 行写着「DEC-150 收官 task 5」—— 那是**触发来源**不是处置)。
        #    🔑 铁律 45.5 原文就是「**归属必须写在缺口被写下的那一行**」——
        #    误报的正解是**去那一行补标记**,不是把探测器放宽到能容下我的行文习惯。
        #    **放宽判据永远比补标记省事,而这正是它危险的原因。**
        lo = max(0, i - _CONTEXT_RADIUS)
        hi = min(len(lines), i + _CONTEXT_RADIUS + 1)
        window = "\n".join(lines[lo:hi])
        if _DISPOSED_PAT.search(window):
            continue
        out.append(
            {
                "file": str(path.relative_to(ROOT)).replace("\\", "/"),
                "line": i + 1,
                "text": line.strip()[:160],
            }
        )
    return out


def run(days: int | None = None, *, exempt_evidence: bool = True) -> dict[str, Any]:
    """`exempt_evidence=False` 只给反向自测用 —— 证明关掉豁免时那些行**仍然抓得到**
    (只测「豁免开着是 0」的自测,和把判据删掉长得一模一样)。"""
    files: list[Path] = []
    for g in SCAN_GLOBS:
        files.extend(sorted(ROOT.glob(g)))
    evidence_files = [f for f in files if _is_evidence(f)]
    if exempt_evidence:
        files = [f for f in files if not _is_evidence(f)]
    if days:
        files = [f for f in files if _changed_within(f, days)]
    orphans: list[dict[str, Any]] = []
    for f in files:
        orphans.extend(scan_file(f))
    by_file: dict[str, int] = {}
    for o in orphans:
        by_file[o["file"]] = by_file.get(o["file"], 0) + 1
    return {
        "scanned_files": len(files),
        "orphan_n": len(orphans),
        "by_file": dict(sorted(by_file.items(), key=lambda kv: -kv[1])),
        "orphans": orphans,
        "evidence_exempted_files": len(evidence_files) if exempt_evidence else 0,
        "note": (
            "孤儿 = 命中承诺词 且 前后 2 行内无任何归属标记 且 文件无 supersede/退役横幅。"
            "刻意保守(宁可漏报不可噪声)· 铁律 45.2 第 3 步:每个缺口必须有归属 —— "
            "要么进 pending_work,要么写明「已废止 + 依据」。"
            + (
                f" ⚠️ **另有 {len(evidence_files)} 份 `docs/audits/evidence/**` 未计入**"
                "(审计证据面:「这条归 X 批 / 留下一轮」是报告的**体裁**不是欠账;"
                "真出口在 PLAN / pending_work / BACKLOG,那些照扫)—— "
                "**这不等于「它们没问题」**;要看关掉豁免的读数跑 `--no-evidence-exempt`。"
                if exempt_evidence and evidence_files
                else ""
            )
        ),
    }


def _selftest() -> int:
    """往扫描面丢一份必然命中的临时件 → 跑 → 删。命中=探测器活着;没命中=这个 0 是假的.

    🔴 为什么值一个函数:一个「统计欠账」的工具**自己坏掉时的输出,跟真清干净时一模一样**
    (都是 0)。2026-08-18 把 42 条清到 0 的那一刻,唯一能把「真清完」和「我把探测器改坏了」
    分开的就是这个动作 —— 而它如果只是一段口口相传的手工仪式,下一轮就没人做了
    (跟 45.5 治的是同一型:写下来的检查才存在)。
    """
    probe = ROOT / "docs" / "audits" / "_SELFTEST-orphan-detector.md"
    probe.unlink(missing_ok=True)  # 上次异常中断可能留下
    probe.write_text(
        "# 探测器自检临时件(本文件由 --selftest 生成并立即删除)\n\n"
        "- 这一条**留第二轮**处理,同行与上下 2 行都没有任何归属标记 ⇒ 必然是孤儿。\n"
        "\n\n\n"
        "- 六步全做完,无「未做」项。(否定句 · 不许当孤儿)\n"
        "\n\n\n"
        "- 回填 dry-run 未做 · 阻塞依据:生产库被孤儿查询锁住,总控处置中。(带阻塞依据 · 不许当孤儿)\n",
        encoding="utf-8",
    )
    # 🔴 **证据面豁免的双半自测**(2026-09-03 · PLAN 9.8)——
    #    只测「豁免开着时那 23 条不见了」等于把判据删掉也能 PASS;
    #    必须同时钉住「**关掉豁免它们还抓得到**」,否则这个豁免会悄悄变成一个删判据的开关。
    ev_probe = ROOT / "docs" / "audits" / "evidence" / "_SELFTEST-evidence-exempt.md"
    ev_probe.parent.mkdir(parents=True, exist_ok=True)
    ev_probe.unlink(missing_ok=True)
    ev_probe.write_text(
        "# 证据面豁免自检临时件(由 --selftest 生成并立即删除)\n\n"
        "- 这一条**留第二轮**处理,同行与上下 2 行都没有任何归属标记。\n",
        encoding="utf-8",
    )
    try:
        hits = scan_file(probe)
        on = run(exempt_evidence=True)
        off = run(exempt_evidence=False)
    finally:
        probe.unlink(missing_ok=True)
        ev_probe.unlink(missing_ok=True)

    def _in(res: dict[str, Any]) -> bool:
        return any("_SELFTEST-evidence-exempt" in o["file"] for o in res["orphans"])

    ev_ok = (not _in(on)) and _in(off)
    if not ev_ok:
        print(
            "🔴 证据面豁免自测失败 —— "
            f"豁免开时命中={_in(on)}(应 False)· 豁免关时命中={_in(off)}(应 True)。\n"
            "   前者失败 = 豁免没生效;**后者失败 = 这个豁免已经变成一个删判据的开关**。"
        )
        return 1
    if len(hits) != 1 and hits:
        print(
            f"🔴 探测器把否定句 / 带阻塞依据的行也判成了孤儿(命中 {len(hits)} 条,应 1)—— "
            "`_DISPOSED_PAT` 的「阻塞依据 / 无「未做」项」两类被改坏了"
        )
        return 1
    if hits:
        print(
            f"✅ 探测器活着(临时件命中 {len(hits)} 条 = 真孤儿那一条;否定句与阻塞依据行已放过)⇒ 主跑读到的 0 是真 0\n"
            f"✅ 证据面豁免双半:豁免开 ⇒ 不计入(未计 {on['evidence_exempted_files']} 份)· "
            f"豁免关 ⇒ 照样抓得到(全量 {off['orphan_n']} vs 豁免后 {on['orphan_n']})"
        )
        return 0
    print(
        "🔴 探测器没抓到必然命中的临时件 ⇒ **主跑的 0 是假的**。\n"
        "   查三处:① `_COMMIT_PAT` 是不是被改窄了 ② `_DISPOSED_PAT` 是不是被放宽了\n"
        "   ③ `SCAN_GLOBS` 还打不打得中 docs/audits/*.md"
    )
    return 1


def main() -> int:
    # 🔴 2026-08-18:本机控制台是 GBK,而扫出来的行里必然带 emoji(承诺词旁边常有 ⏳/🔴)
    #    ⇒ 原实现跑到某一条就 UnicodeEncodeError 崩掉,**前面已打印的部分看着像跑完了**。
    #    一个「列孤儿承诺」的工具自己把清单打印到一半就崩,正是它要治的那种病。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=None, help="只看近 N 天 git 改过的文件")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--top", type=int, default=25, help="文本模式最多列几条")
    ap.add_argument(
        "--selftest",
        action="store_true",
        help="丢一份必然命中的临时件验证探测器还活着(读到 0 条时必跑)",
    )
    ap.add_argument(
        "--no-evidence-exempt",
        action="store_true",
        help="关掉 docs/audits/evidence/ 豁免(看那一面的原始读数 · 反向自测同款口径)",
    )
    a = ap.parse_args()
    if a.selftest:
        return _selftest()
    r = run(days=a.days, exempt_evidence=not a.no_evidence_exempt)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    print(f"扫描 {r['scanned_files']} 份 · 孤儿承诺 {r['orphan_n']} 条")
    print("\n按文件:")
    for f, n in list(r["by_file"].items())[:15]:
        print(f"  {n:>3}  {f}")
    print(f"\n前 {a.top} 条:")
    for o in r["orphans"][: a.top]:
        print(f"  {o['file']}:{o['line']}\n      {o['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
