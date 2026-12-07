"""spec / skill 正文里指向**已经不存在的对象**的引用(只读 · 零副作用)

## 它治什么(`pending_work#94` / `#221` 的机械那一半)

`#94` 原文:「L3 打包 skill 内容质量从没被审计过(48 plugin · 约 414 万字符)……**内容层**
未审:方法论是否过时、**是否指向已退役任务**、cluster 之间是否重复。」
`#221` 提的形态是「分包分周(29 包 ÷ 4 周),每包过『**引用的任务/表/工具还活着吗** +
数字漂移 + 与 spec 层口径』三问」。

那三问里,**第一问是机器题**:一个 skill 正文写着 `query_northbound_flow_total`、
`r4_final`、`northbound_flow_total_daily`,而这三个对象都已经被删了 —— 这件事
不需要人读 414 万字符才能发现,它是一次 set 差集。

🔴 **而它必须有机器面,理由是铁律 43.2**:「答案是『人记得』,就换载体,不是加纪律。」
一份分四周人读的清单,漏掉一包不会有任何东西报错;而 LLM 读到一个已死的工具名时,
它**不会报错**,它会**据此推理**(北向那批死引用曾在 91 处 spec 里活了很久)。

## 判据(全部锚在机器生成的清单上,不锚在我的记忆上)

| 类 | 引用形态 | 存活集合来自 |
|---|---|---|
| MCP 工具 | `mcp__<server>__<tool>` / `` `query_xxx` `` | `docs/generated/MCP_TOOLS.md`(gen_system_map 真扫源码) |
| PG 表 | `` `xxx_daily` `` 等表名形态 | PG `information_schema.tables` 现查 |
| Cowork 任务 | `` `task_name` `` | `docs/generated/TASKS.md`(Layer2 真扫) |
| 本地 job | `job_xxx` | `docs/generated/JOBS.md` |

## ⚠️ 三条刻意的取舍(写出来是为了别被当成缺陷)

1. **只报「像标识符且我们认得出它属于哪一类」的引用**,不做自然语言理解。
   一个 skill 写「北向资金」四个中文字,本工具**测不出来** —— 那属于 `#94` 的
   人读那一半,本工具不假装覆盖它。
2. 🔴 **MCP 只判 `china-invest-*` 本仓 server** —— 外部 server(`akshare-one-mcp` 等)
   注册在 Cowork 沙箱侧,本仓 `MCP_TOOLS.md` 结构上看不见它们。
   **把「看不见」当成「不存在」,会把 20 个活工具报成死引用**(首版实测正是如此)。
   ⇒ 外部 server 一律跳过,并在结尾**如实报出跳过了多少**(不是「它们没问题」)。
4. 🔴 **裸反引号工具名也要判**(2026-08-29 首跑当场暴露的覆盖漏洞):
   首版只认 `mcp__server__tool` 全限定形态,于是 `get_etf_subscription_flow`
   报出 **6 处**,而全仓真值是 **200 处 / 194 份文件** —— **漏了 97%**。
   漏掉的那 194 处全长这样:`` | … | `get_etf_subscription_flow` MCP | … | ``(表格的「兜底源」列)。
   🔑 **一个只认得一种写法的守卫,和没有守卫在 CI 上长得一模一样**(铁律 38⑤ 第 2 问:
   「同一件事的**其他合法写法**会不会被它漏掉?」)。
   ⇒ 现在两种形态都判:FQN + 反引号裸名(裸名限定在**已知本仓工具名的命名族**内,
   即 `get_*` / `query_*` / `record_*`,否则会把普通英文词当工具名)。
   ⚠️ 同一行若已带**退役标记**(`⛔` / `已退役` / `~~…~~`)则不算死引用 —— 那一行**就是修复**。
   不加这条,守卫会把自己产出的修复文本判成新缺陷(本轮实测:修完 6 处后报数**不降反升**)。

3. 🔴 **表名必须有 SQL/PG 上下文才报** —— skill 正文里大量 `` `xxx_history` ``
   是**输出 JSON 的字段名**不是表名(`calibrated_by_history`「P1-3 stub 占位 null」/
   `holdings_snapshot`「当前持仓快照」都是,首版把它们全报了)。
   ⇒ 同一行须出现 `FROM`/`JOIN`/`PG`/`表`/`query_`/`SELECT` 之一才算表引用。
   **宁可漏报也不制造假红** —— 报假红的守卫,几次之后就没人看它了(铁律 38④)。

自检:`--selftest` 注入一个必然命中的临时件 → 扫 → 删。不命中即整份结论作废
(铁律 38⑤ #3 · 上一轮 `subprocess(['rg'])` + `except: return []` 的教训)。
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path
from typing import Any

# 🔴 GBK 控制台下 `⇒` 一类字符会让 print 当场抛 UnicodeEncodeError,而**前半截看着像跑完了**
#    (`pending_work#211` 实测过这个形态)。收口在入口,不靠每个 print 自己小心。
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "docs" / "generated"

#: 扫描面 —— skill 打包源 + Cowork spec 层(两处都是 LLM 真读的正文)
SCAN_DIRS = (
    ROOT / "backups" / "skills_global",
    ROOT / "cowork-projects-source",
)

#: MCP 全限定名 · `mcp__server__tool`
_RE_MCP_FQN = re.compile(r"mcp__([a-z0-9_-]+)__([a-z0-9_]+)")
#: 反引号里的裸标识符(工具名 / 表名 / job 名 / 任务名都长这样)
_RE_BACKTICK = re.compile(r"`([a-z][a-z0-9_]{4,})`")
#: 本地 job 名
_RE_JOB = re.compile(r"\b(job_[a-z0-9_]{3,})\b")

#: 本仓工具的命名族 —— 裸反引号名只在这几个前缀内判(否则普通英文词会被当工具名)
_TOOL_NAME_PREFIXES = ("get_", "query_", "record_", "manage_", "list_", "upsert_")

#: 🔴 **已标退役的引用不是死引用,它就是修复本身**(铁律 38⑥:写不变量,别写豁免名单)
#
# 加这一条不是为了给谁开后门 —— 是因为不加,守卫会把**自己产出的修复文本**判成新缺陷
# (`⛔ ~~get_etf_subscription_flow~~ 2026-08-18 退役 —— 改走 …`),而那正是它要的结果。
# 本轮实测:修完 6 处之后守卫报数不降反升,原因就是它在打自己的补丁。
# ⇒ 不变量表述:**「一行是不是死引用」看的是它在教人用还是教人别用**,不是名字出没出现。
_RE_RETIRED_MARK = re.compile(
    r"(⛔|已退役|退役|~~|已删|删除|disable|已封存|封存|订正|原写|原列|接替|不再|已停|停用"
    r"|_retired|刻意不改|教学示例|先例出处|历史示例"
    # 🔴 **第五次同型(2026-09-07 · DEC-218 关账当轮)**:漏的是**功能迁移清单**那一族措辞。
    #    实测 5 条 `retired_task` 命中全部是「§4.1 承接 `premarket_briefing` 三项」
    #    「`eod_log` 三项迁入」—— 那正是**铁律 31 v4 硬条款要求写的东西**
    #    (「停用一个 task 必出功能迁移清单,每条标 迁移/废止/孤儿」)。
    #    ⇒ 守卫在把**另一条铁律要求的产出**判成缺陷;删掉它们等于丢掉迁移记录。
    #    🔑 与前四次同因:不变量(「看它在教人用还是教人别用」)是对的,
    #       而「退役标记」这四个字本身是张**必然漏的名单** —— 这次漏在「迁走了」这个说法上。
    r"|迁入|迁移|承接|并入|合并进|归入)"
)
#: 🔴 2026-08-31(DEC-209)· 词表扩容 + 上下文窗口 —— **同一个病第四次发作**。
#  上面那句不变量(「看它在教人用还是教人别用」)是对的,错的是**判据没有跟上修复的实际写法**:
#  首跑 13 条 `retired_task` 命中**全部是修复文案本身**,一条真缺陷都没有,而它们逃掉的原因是
#  实际用词根本不在旧词表里 ——
#    · `HARD_RULES:211` 写「`r4_final` 任务**已删**」        → 旧词表无「已删」
#    · `intraday_catalyst:20` 写「已于 08-02 全部 **disable**」→ 旧词表无「disable」
#    · `LINEAGE:70` 写「⚠️ 2026-08-18 **订正**指针 · **原写** `r4_final`」→ 两个词都没有
#    · `EPS:7` / `premarket_intel:13` 的退役说明**在下一行** → 行级判据结构上看不见
#  ⇒ 两条一起改:① 词表按**真实修复文案**扩(不是凭想象列)② 判据看 **±2 行窗口**。
#  🔑 教训:「带退役标记的行是修复」这条不变量写对了,但**「退役标记」这四个字自己是个豁免名单**
#     —— 名单必然漏,而漏的形态就是**常态红**,而常态红 = 没有检查器(DEC-196 的死法)。
_RETIRED_CTX_WINDOW = 2


def _near_retired_mark(lines: list[str], idx: int) -> bool:
    """本行或前后 `_RETIRED_CTX_WINDOW` 行内有退役/订正标记 ⇒ 这一段在谈死活,不是活指令。"""
    lo = max(0, idx - _RETIRED_CTX_WINDOW)
    hi = min(len(lines), idx + _RETIRED_CTX_WINDOW + 1)
    return any(_RE_RETIRED_MARK.search(lines[i]) for i in range(lo, hi))


#: 🔴 第六类(2026-09-05 · DEC-218 D11 ① / S5):**退役词表** —— 三轨 / t1 / 档案门 / 时间盒 这些机制已随
#  DEC-218 退净,spec / INSTRUCTIONS / skill 里再出现就是在教 LLM 一条不存在的规则。词表 = DEC-218 §6.1 S5 原文 18 词,
#  别在这里扩(扩了就成了第二份 S5);判据沿用 `_near_retired_mark` ±2 行不变量:**带退役标记的段落是修复,不是缺陷**。
RETIRED_VOCAB: tuple[str, ...] = (
    "三轨",
    "core 轨",
    "swing 轨",
    "t1 轨",
    "轨级信封",
    "T+3",
    "相位调制",
    "资金回流确认",
    "R4",
    "档案门",
    "bet_ready",
    "provisional ≤3%",
    "拍板 #11",
    "时间盒",
    "收工线",
    "降级窄通道",
    "做T 授权令",
    "t_grant",
)


def _vocab_pattern(term: str) -> str:
    """词 → 正则:空格容忍;纯 ASCII 标识符加词界(`R4` 不许打中 `R40`,`t_grant` 不许打中 `t_granted`)."""
    esc = re.escape(term).replace(r"\ ", r"\s*")
    if re.fullmatch(r"[A-Za-z0-9_+]+", term):
        return rf"(?<![A-Za-z0-9_]){esc}(?![A-Za-z0-9_])"
    return esc


_RE_RETIRED_VOCAB = re.compile("|".join(f"({_vocab_pattern(t)})" for t in RETIRED_VOCAB))

#: 🔴 两个短编号与现役写法同形(AUDIT-2026-10-29 A24 · 修前现跑 3 条全误报):
#:   `R4` ⇄ DEC-303 条款号(「DEC-303 R4 · 战法 ⑤」「DEC-303 S4 / R4」);`T+3` ⇄ 基率持有期读数(「T+3 / T+5 是扣持有期重叠的校正」)。
#:   退役的那个 R4 是 v4 第 4 轮(「R4 终裁」「R4 Round」)、那个 T+3 是 t1 轨「T+3(强制)处置」⇒ **按紧邻前后文收紧,
#:   不删词**(词表 = DEC-218 S5 原文)。反向自测见 `selftest` 的两条同形探针。
_VOCAB_CLAUSE_BEFORE = re.compile(r"(?:DEC-\d+|\b[A-Z]\d+)\s*[/\u00b7\u3001,\uff0c]?\s*$")
#: T+3 的退役形态:「T+3 处置」「T+3(强制)处置」「T+3 强制处置」「T+3 强制卖出」(全 / 半角括号都收 · 全角写转义)
#: 独立评审 2026-10-29 #5:首版只认「(强制)?处置」⇒ 带括号与「强制卖出」两种退役写法被当现役放过
_VOCAB_T3_AFTER = re.compile(
    "^\\s*[(\uff08]?\\s*强制\\s*[)\uff09]?\\s*(?:处置|卖出|卖)|^\\s*(?:处置|卖出)"
)


def _vocab_false_friend(line: str, m: re.Match[str]) -> bool:
    """这一处命中是不是同形的现役写法(R4 = 条款编号 · T+3 = 持有期读数)"""
    term = re.sub(r"\s+", "", m.group(0))
    if term == "R4":
        return bool(_VOCAB_CLAUSE_BEFORE.search(line[max(0, m.start() - 24) : m.start()]))
    if term == "T+3":
        return not _VOCAB_T3_AFTER.search(line[m.end() : m.end() + 8])
    return False


#: 只判本仓 server —— 外部 server 注册在 Cowork 沙箱侧,本仓清单结构上看不见
_OWN_SERVER_PREFIX = "china-invest-"

#: 表引用的上下文标记(缺它 ⇒ JSON 字段名会被当成表名)
# ⚠️ 刻意**不含**裸「表」字 —— 它会被「表现 / 报表 / 表格」命中:
#    首版正是这样把「历史相似事件 t5/t20 **表现**」里的 `similar_events_history`
#    (一个输出 JSON 字段名)报成了死表引用。
_RE_TABLE_CTX = re.compile(r"(FROM|JOIN|SELECT|\bPG\b|query_|读表|写表|表名)")

#: 一眼可判「不是我们的对象」的常见词(纯降噪 · 不影响判据方向)
_STOPWORDS = {
    "python",
    "pytest",
    "select",
    "insert",
    "update",
    "delete",
    "where",
    "group",
    "order",
    "limit",
    "false",
    "true",
    "none",
    "null",
    "return",
    "import",
    "assert",
    "string",
    "float",
    "value",
    "values",
    "index",
    "count",
    "total",
    "close",
    "price",
    "trade_date",
    "stock_code",
    "start_date",
    "end_date",
    "source",
    "status",
    "detail",
    "reason",
    "result",
    "target",
    "config",
    "default",
    "example",
    "output",
    "input",
}


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return ""


def live_mcp_tools() -> set[str]:
    """MCP_TOOLS.md 里的工具名(机器生成 · 真扫源码)"""
    txt = _read(GEN / "MCP_TOOLS.md")
    return set(re.findall(r"`([a-z][a-z0-9_]+)`", txt)) | set(
        re.findall(r"\|\s*`?([a-z][a-z0-9_]+)`?\s*\|", txt)
    )


def live_tasks() -> set[str]:
    txt = _read(GEN / "TASKS.md")
    return set(re.findall(r"`?([a-z][a-z0-9_]{4,})`?", txt))


def live_jobs() -> set[str]:
    """JOBS.md 里的在册 job · **operation 名与 `job_` 代码符号形态都收**.

    🔴 **2026-09-03 补前缀归一 —— 这是个假红 bug,而同族的 `audit_meta_files` 早就修了**:
    `JOBS.md` 记的是 **operation 名**(`outcome_review`),而 spec 与代码里引用它时写的是
    **代码符号形态**(`job_outcome_review`)。不做归一 ⇒ `scan_file` 的 `_RE_JOB` 那一类
    把**活 job 报成死引用**。实测:`weekly_review/SKILL.md:72` 的 `job_outcome_review` 被报了,
    而 `outcome_review` 就在 `JOBS.md:32`(6:45 mon-fri · `fetch.intel_jobs`)好好跑着。

    🔑 值得记的是**它为什么只修了一半**:`audit_meta_files._live_sets()` 里白纸黑字写着
    「⚠️ `JOBS.md` 记的是 operation 名,而代码符号是 `job_wiring_audit` —— 不做前缀归一,
    9 个**活 job** 会被报成死引用(首跑实测)」,并且它**复用本文件的 `live_jobs()`** 之后
    在自己那一侧加了归一。⇒ **修在了消费方,没修在生产方**,于是本文件自己仍然是坏的。
    与「同一个名字在两个工具里得到相反判定」是同一条:**归一属于取数口,不属于某个消费方**。
    """
    txt = _read(GEN / "JOBS.md")
    names = set(re.findall(r"(job_[a-z0-9_]+)", txt)) | set(
        re.findall(r"`([a-z][a-z0-9_]{4,})`", txt)
    )
    return names | {f"job_{n}" for n in names if not n.startswith("job_")}


def live_tables() -> set[str]:
    """PG 现查 —— **不读 TABLES.md**(那是快照,现查才是真相)· 表名 ∪ public 列名.

    🔴 2026-10-03 并入列名:表名判据只看后缀(`_history` / `_daily` …),而 `market_mainline_daily.cluster_history`
    是**活的列** —— 首版把它当成已删的表报了两处(研判场 spec / 盘中作战台说明)。列名同样是「库里真有的对象」。
    """
    try:
        sys.path.insert(0, str(ROOT))
        from src.db.pool import db_session

        with db_session() as conn:
            rows = conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
            ).fetchall()
            cols = conn.execute(
                "SELECT DISTINCT column_name FROM information_schema.columns WHERE table_schema='public'"
            ).fetchall()
        return {str(r["table_name"]) for r in rows} | {str(r["column_name"]) for r in cols}
    except Exception as e:  # noqa: BLE001
        print(f"[warn] PG 读不到,表名一类整体跳过(不是「没有死引用」):{e!s:.120}")
        return set()


def external_tool_names() -> set[str]:
    """从语料**自身**收集外部 server 的工具名(`mcp__<非本仓>__<tool>` 里的 tool).

    🔴 为什么必须有这一步:裸反引号形态(`` `get_hist_data` ``)**没有 server 前缀** ⇒
    单看名字分不出「本仓已退役的工具」和「外部 server 的活工具」。
    首版加上裸名判据后当场报 **406** 条,其中绝大多数是 `akshare-one-mcp` 的活工具 ——
    **又一次把「看不见」当成「不存在」**(与外部 server FQN 那次同型,同一天犯两遍)。

    ⇒ 名单**从语料里自己长出来**,不由我维护:同一批文件里既然写着
    `mcp__akshare-one-mcp__get_hist_data`,那 `get_hist_data` 就是个外部活工具名。
    """
    names: set[str] = set()
    for d in SCAN_DIRS:
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            for m in _RE_MCP_FQN.finditer(_read(p)):
                if not m.group(1).startswith(_OWN_SERVER_PREFIX):
                    names.add(m.group(2))
    return names


def retired_tasks() -> set[str]:
    """已退役 Cowork 任务名 —— **权威 = `cowork-projects-source/_retired/` 的目录名**.

    🔴 **2026-08-31(DEC-209 同批)建 · 它补的是本脚本一个存在已久的假声明**:
    本文件抬头的判据表第一行白纸黑字写着「Cowork 任务 | `` `task_name` `` |
    `docs/generated/TASKS.md`」,而 `scan_file` 里**从来没有这一类判据** ——
    `live_tasks()` 只被并进白名单当「这名字是活的吗」用,**没有任何一条规则会去匹配任务名**。
    ⇒ `r4_final` / `r4_consensus` / `evening_recommendation` / `narrative_radar` 这些已删任务,
    在 spec 里出现多少次,本脚本**一次都不会报**。

    这就是用户 2026-08-31 那句(略)的机器面根因:
    唯一能自动抓这类残留的东西对它**结构上免疫**,于是每次只能靠人 grep ——
    而人 grep 必漏,尤其漏那种「看起来已经改过」的行(实证:2026-08-18 那轮把
    `HARD_RULES` 两处引用方都改对了,唯独漏了**被引用的权威源** `EPS_DUAL_COLUMN_SPEC.md`
    自己,结果权威源说 4 个使用方、引用方说 2 个,而错的是权威那一处)。

    ⚠️ **必须减去仍然活着的同名对象**:`anchor_daily_recalib` / `intraday_t_plan` 等
    「任务退役了但同名 job / 载体还在跑」⇒ 只按目录名判会把活对象报成死引用。
    ⚠️ 目录名带 `-spec` 后缀的剥掉(`dossier_pipeline-spec` → `dossier_pipeline`)。
    """
    d = ROOT / "cowork-projects-source" / "_retired"
    if not d.is_dir():
        return set()
    return {re.sub(r"-spec$", "", p.name) for p in d.iterdir() if p.is_dir()}


def _known_universe() -> tuple[set[str], set[str]]:
    """(活对象全集, 长得像我们对象的名字全集) —— 后者用于判「这是个我们的标识符吗」"""
    tools, tasks, jobs, tables = live_mcp_tools(), live_tasks(), live_jobs(), live_tables()
    live = tools | tasks | jobs | tables
    return live, tools | tasks | jobs | tables


def scan_file(
    p: Path,
    live: set[str],
    tables: set[str],
    external: set[str] | None = None,
    retired: set[str] | None = None,
) -> list[dict[str, Any]]:
    """单文件扫描 —— 返回 [{line, kind, name, ctx}] · `_skipped` 是外部 server 计数不是命中"""
    txt = _read(p)
    external = external or set()
    retired = retired or set()
    hits: list[dict[str, Any]] = []
    skipped_external = 0
    all_lines = txt.split(chr(10))
    for ln, line in enumerate(all_lines, 1):
        fqn_retired_line = bool(_RE_RETIRED_MARK.search(line))
        for m in _RE_MCP_FQN.finditer(line):
            server, tool = m.group(1), m.group(2)
            if not server.startswith(_OWN_SERVER_PREFIX):
                skipped_external += 1  # 外部 server · 本仓判不了(如实计数,不当成没有)
                continue
            # ⚠️ `mcp__x__query_*` 是**通配写法**(spec 里指「这一族工具」),不是某个具体工具:
            #    正则在 `*` 前停下,首版把 4 处通配全报成了死引用。
            if line[m.end() : m.end() + 1] == "*":
                continue
            if tool not in live and not fqn_retired_line:
                hits.append(
                    {"line": ln, "kind": "mcp_tool", "name": m.group(0), "ctx": line.strip()[:150]}
                )
        for m in _RE_JOB.finditer(line):
            if m.group(1) not in live:
                hits.append(
                    {"line": ln, "kind": "job", "name": m.group(1), "ctx": line.strip()[:150]}
                )
        # 裸反引号工具名(表格「兜底源」列的写法)—— 首版漏掉了 97% 的真命中。
        # 判据 = 命名族前缀 ∧ 不在活对象集 ∧ **同行有 MCP 上下文**
        #   最后那一条是精度来源:它把「一个恰好叫 get_xxx 的普通短语」挡在外面,
        #   而不需要我去维护一张「死工具名单」(维护名单本身就会漂)。
        if ("MCP" in line or "mcp__" in line) and not _RE_RETIRED_MARK.search(line):
            for m in _RE_BACKTICK.finditer(line):
                name = m.group(1)
                if name in live or name in _STOPWORDS or name in external:
                    continue
                if name.startswith(_TOOL_NAME_PREFIXES):
                    hits.append(
                        {"line": ln, "kind": "tool_name", "name": name, "ctx": line.strip()[:150]}
                    )
        if tables and _RE_TABLE_CTX.search(line):
            for m in _RE_BACKTICK.finditer(line):
                name = m.group(1)
                if name in _STOPWORDS or name in live or name in tables:
                    continue
                if re.search(r"_(daily|history|snapshot|monthly|yearly|records?)$", name):
                    hits.append(
                        {"line": ln, "kind": "table", "name": name, "ctx": line.strip()[:150]}
                    )
        # 第五类(2026-08-31 · DEC-209):**已退役 Cowork 任务名**。
        # 详见 `retired_tasks()` docstring —— 抬头的判据表早声称扫它,而判据面一直是空的。
        # 判据三条 ∧:反引号包裹 ∧ ∈ `_retired/` 目录名 ∧ ∉ 活对象集(治「任务退役但同名 job 还在」)
        # ⚠️ **同行带退役标记的一律跳过** —— 那些行**就是修复本身**,不是缺陷
        #    (与上面 tool_name 那类同一条不变量:「带退役标记的行是修复」· 铁律 38⑥)。
        if retired and not _near_retired_mark(all_lines, ln - 1):
            for m in _RE_BACKTICK.finditer(line):
                name = m.group(1)
                if name in retired and name not in live:
                    hits.append(
                        {
                            "line": ln,
                            "kind": "retired_task",
                            "name": name,
                            "ctx": line.strip()[:150],
                        }
                    )
        # 第六类(2026-09-05 · DEC-218 D11 ① · S5):退役词表。判据 = 命中词 ∧ ±2 行无退役标记。
        # ⚠️ 与第五类同一条不变量:「已随 DEC-218 D5 退役」这种说明句是修复本身,`_near_retired_mark` 跳过它。
        if not _near_retired_mark(all_lines, ln - 1):
            for m in _RE_RETIRED_VOCAB.finditer(line):
                if _vocab_false_friend(line, m):
                    continue
                hits.append(
                    {
                        "line": ln,
                        "kind": "retired_vocab",
                        "name": m.group(0),
                        "ctx": line.strip()[:150],
                    }
                )
    if skipped_external:
        hits.append({"line": 0, "kind": "_skipped", "name": str(skipped_external), "ctx": ""})
    return hits


def run(verbose: bool = False) -> dict[str, Any]:
    live, _ = _known_universe()
    tables = live_tables()
    external = external_tool_names()
    retired = retired_tasks() - live  # 任务退役但同名 job/载体还在跑的,不算死引用
    by_file: dict[str, list[dict[str, Any]]] = {}
    n_files = 0
    skipped = 0
    for d in SCAN_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*.md")):
            if any(part in ("_retired", "_archive", "_v1_singles") for part in p.parts):
                continue
            n_files += 1
            h = scan_file(p, live, tables, external, retired)
            skipped += sum(int(x["name"]) for x in h if x["kind"] == "_skipped")
            h = [x for x in h if x["kind"] != "_skipped"]
            if h:
                rel = str(p.relative_to(ROOT)).replace(chr(92), "/")
                by_file[rel] = h
    total = sum(len(v) for v in by_file.values())
    return {
        "scanned_files": n_files,
        "dead_ref_n": total,
        "by_file": by_file,
        "skipped_external_mcp": skipped,
        "verbose": verbose,
    }


def selftest() -> bool:
    """🔴 探测器自检:丢一份必然命中的临时件 → 扫 → 删.

    「查不到就当没有」的探测器,和「真的没有」的结论长得一模一样。
    """
    probe = ROOT / "cowork-projects-source" / "_SELFTEST-dead-ref.md"
    probe.unlink(missing_ok=True)
    probe.write_text(
        "# 探测器自检临时件\n\n"
        # ⚠️ 全限定名这一行**不许带任何退役字样**(2026-10-03 起该类同行带标记即跳过 · 原写「(已删工具)」会让自检恒失败)
        "- 调用 mcp__china-invest-query-intraday__query_northbound_flow_total 拉北向总额\n"
        "- SELECT * FROM `northbound_flow_total_daily`(已 drop 的表)\n"
        "| 27 | ETF | `query_etf_fund_daily` | `get_etf_subscription_flow` MCP | V3 |\n"
        # 第四类(2026-08-31 · DEC-209):已退役 Cowork 任务名当**活指令**用。
        # ⚠️ 这一行刻意写成「教人去用」的语气,且**上下三行内不许出现任何退役/订正字样** ——
        #    否则会被 `_near_retired_mark` 正确地跳过,自检就变成恒绿。
        "- 第一步:把结论交给 `r4_final` 产出当日下注单\n"
        # 第六类(2026-09-05 · DEC-218 S5):退役词表当活规则用 —— 同样不许挨着任何退役字样。
        "- 名额:按三轨各 0-2 出名额,t1 轨按 T+3 强制处置\n"
        "- 定稿交 R4 终裁出单\n"
        # 独立评审 2026-10-29 #5:带括号 / 强制卖出 两种退役写法也必须命中(全角括号写转义)
        "- t1 轨 T+3\uff08强制\uff09处置\n"
        "- 到期按 T+3 强制卖出\n",
        encoding="utf-8",
    )
    # 反向探针:同一个名字,但**这一段在说明它已经死了** ⇒ 必须**不**命中。
    # 没有这一半,词表写宽到极致(全部跳过)也能让上面那一半照常 PASS —— 那就是恒绿。
    probe_neg = ROOT / "cowork-projects-source" / "_SELFTEST-dead-ref-neg.md"
    probe_neg.unlink(missing_ok=True)
    probe_neg.write_text(
        "# 反向探针:修复文案不许被判成缺陷\n\n"
        "⚠️ 2026-08-18 订正指针 · 原写 `r4_final`,该任务已随 DEC-171 v4 退役。\n"
        "仿 `r4_early_scan` §checkpoint 写法(⚠️ 该任务**已删**,原文在 _retired/)。\n"
        "三轨与 t1 轨的 T+3 处置已随 DEC-218 D5 退役,本段只是说明它去哪了。\n"
        # 🔴 **功能迁移清单那一族(2026-09-07 补 · 第五次同型换来的)** ——
        #    铁律 31 v4 硬条款要求「停用一个 task 必出功能迁移清单」,而清单的写法就是
        #    「§4.1 承接 X 三项」「X 三项迁入」。守卫曾把这**另一条铁律要求的产出**判成缺陷
        #    (实测 5 条 `retired_task` 命中全是它)⇒ 删掉它们等于丢掉迁移记录。
        "## 4 · 收尾 = 盘前作战面(原 `premarket_briefing` 三项迁入 · DEC-218 §4.1)\n"
        "> **依据**:DEC-218(§4.1 `eod_log` 三项迁入 · §4.1 承接 `deep_memo_batch` 叙事真伪判读)\n"
        # 全限定名的修复行(2026-10-03 · DEC-265 退役 server 的删除线写法)—— 同名正向探针在上面那份里必须命中
        "- ~~mcp__china-invest-query-intraday__query_northbound_flow_total~~(已退役 · 联网现查)\n"
        # A24(2026-10-29)· 退役短编号的同形现役写法(上下三行内刻意不放任何退役字样 ⇒ 只能靠收紧后的判据放过)
        "\n普通说明行一\n普通说明行二\n普通说明行三\n"
        "| **回封排队**(🔴 DEC-303 R4 · 战法 ⑤) | 清单 / 梯队 |\n"
        "- 回封事件(DEC-303 S4 / R4 · 2026-10-23)\n"
        "- 基率一律走读口(独立单位 = 信号日 · T+3 / T+5 是扣持有期重叠的校正)\n",
        encoding="utf-8",
    )
    try:
        live, _ = _known_universe()
        tables = live_tables()
        retired = retired_tasks() - live
        hits = scan_file(probe, live, tables, external_tool_names(), retired)
        kinds = {h["kind"] for h in hits}
        # 五种形态都必须命中(第六类退役词表 2026-09-05 加)—— 少一种就是首版那个「漏 97% 而报绿」的状态
        ok = {"mcp_tool", "table", "tool_name", "retired_task", "retired_vocab"} <= kinds
        # A24:收紧后退役的 R4 / T+3 本体仍须命中(正向半 · 防「收紧到什么都不报」)
        vocab_names = {re.sub(r"\s+", "", h["name"]) for h in hits if h["kind"] == "retired_vocab"}
        ok = ok and {"R4", "T+3", "三轨"} <= vocab_names
        # 三种 T+3 退役写法(强制处置 / (强制)处置 / 强制卖出)逐条都要命中
        t3_lines = {h["line"] for h in hits if h["kind"] == "retired_vocab" and "T" in h["name"]}
        ok = ok and len(t3_lines) >= 3
        # 反向:修复文案一条都不许报(否则常态红 ⇒ 等于没有检查器 · DEC-196 的死法)
        neg = scan_file(probe_neg, live, tables, external_tool_names(), retired)
        neg_ok = not [h for h in neg if h["kind"] in ("retired_task", "retired_vocab", "mcp_tool")]
        print(
            f"[selftest] 正向命中 {len(hits)} 条 · kinds={sorted(kinds)} · "
            f"反向误报 {len(neg)} 条 ⇒ {'PASS' if (ok and neg_ok) else 'FAIL'}"
        )
        return ok and neg_ok
    finally:
        probe.unlink(missing_ok=True)
        probe_neg.unlink(missing_ok=True)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(0 if selftest() else 3)
    if not selftest():
        print("🔴 探测器自检未通过 ⇒ 本次结论作废(别把空集当「没有死引用」)")
        sys.exit(3)
    r = run(verbose="-v" in sys.argv)
    print(
        f"\n扫描 {r['scanned_files']} 份 · 疑似死引用 **{r['dead_ref_n']}** 条 "
        f"/ {len(r['by_file'])} 份文件"
    )
    print(
        f"(另有 {r['skipped_external_mcp']} 处**外部 server** MCP 引用本仓判不了,如实跳过"
        f" —— 这不等于「它们没问题」)\n"
    )
    for f, hits in sorted(r["by_file"].items(), key=lambda kv: -len(kv[1])):
        print(f"── {f}  ({len(hits)} 条)")
        for h in hits[: (99 if r["verbose"] else 6)]:
            print(f"   L{h['line']:<5} [{h['kind']:9s}] {h['name']}")
            if r["verbose"]:
                print(f"          {h['ctx']}")
        if not r["verbose"] and len(hits) > 6:
            print(f"   … 另 {len(hits) - 6} 条(-v 看全)")
