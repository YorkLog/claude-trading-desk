"""元文件审计触发器(只读 · 零副作用)· **铁律 40.4 的机器面**

## 它治什么(触发类逐条见下 · 条数不写死 · 铁律 40.3 #4 · 病 1~7 的病根都是「分母少一项」)

**病 1 · 40.4 的适用面清单是散文,而散文会漏。**
40.4 原文把适用面写成「`CLAUDE.md` / 三份地图 / `SYSTEM_SELF_CHECKS` / `SYSTEM_ISSUES_BACKLOG` /
各 NAMING_AUTHORITY」—— **`.claude/rules/development.md` 不在里面**,而它是全系统**第二大的
自动加载文件**(2026-08-31 实测 60,187 字符 = `CLAUDE.md` 的 3.7 倍)。
⇒ 从 2026-08-17 立 40.4 到 2026-08-31,它**一次都没被审过**;期间 08-19 的审计提示词点名说
「两份都该开审计」,那句话也没有出口,12 天后该文件又涨了 6,150 字符。
🔴 **本文件的 `META_FILES` 就是那份清单的单一真相** —— 加一份元文件 = 往这里加一行。

**病 2 · 40.4 的触发线是「字符数」,而过期与字符数无关。**
`MAP-DECISION`(14,747)与 `MAP-CARRIER`(13,670)都在 16,000 线**以下** ⇒ 它们从没触发过审计;
而 2026-08-31用户实测报告这三份地图确有过期内容。
⇒ 本文件加**第二类触发**:正文里的**活指令行指向已经不存在的对象**(job / 表 / 任务 / MCP 工具)。

**病 3 · 地图会落后于钦定,而体积与死引用都看不见它。**
一份地图可以每个字都指向活对象,而它描述的**流程本身**已经在三个 DEC 之前被改掉了。
实证:`DEC-203/205/206` 曾在**四份地图里零覆盖**,而 206 改的正是「一天怎么跑」本身。
⇒ **第三类触发**:in-force DEC 在任何一份地图里都没出现过(只报不红,该不该进由人裁)。

**病 4 · 规则搬家之后,别处指向它的指针会静默失效。**
2026-08-31 把铁律按 paths 拆成三份 rules 文件,别处写着「铁律 44(`development.md`)」的指针
**当场全部失效** —— 那是一句散文,照它去开文件只会扑空,**没有任何东西会报错**。
⇒ **第四类触发**:铁律号 → 真实落点(现查三份 rules 文件)vs 文中声称的落点。

**病 5~7(2026-09-03 · PLAN 9.6 ①③⑤)**:见下方 `_closed_pending_ids` / `_rule_carrier_tier` /
`_handoff_blank_verdict` 三个函数上方的注释块 —— 分别治
① **元文件把一条已销的 `pending_work` 当活出口写着**(那句话变成一张兑不了的欠条,零报错)·
② **铁律 48 自己没有机器面**(`lane-L9` 现查 28 条里 20 条只活在散文,含 48 本身;
   48.3 第 3 条要求「守卫必须把自己算进判据面」而 48 对自己免疫)·
③ **`HANDOFF_SEMANTICS`「一致?」列留空** = 把「还没判」伪装成「已经有人看过」。
🔴 **同批刻意不做**:40.3「别复制数字」的数字对账 —— 中文散文里「N + 名词」无可解析锚,
实测 20 条命中 **0 条真缺陷**(「16:10 job」是时刻 · 「603903 job 203」是股票代码+作业号)
⇒ **不硬做**:假红几次之后就没人看这个检查器了(铁律 38④);`pending_work#354` 已结(2026-09-04):锚落在 DEC-218 D11「一条规则一个家 · 只引用不复制」,不另做「N + 名词」解析器。

**病 12 · 镜像对静默走样(2026-10-14 · W2-3 · RETRO F5 · 铁律 40.2 的机器面)**:同一事实(代码常量 ↔ 文档 / spec ↔ 文档)
写在 ≥2 处,改一边另一边不会报错 —— 「活着但说反」。⇒ 第 ⑫ 类读 `config/mirror_pairs.yaml`(单一真相),逐对取各载体的锚值比较:
**不等 ⇒ 红**(两边原文带行号)· **锚找不到 ⇒ 红**(锚失效,不许静默通过)· 只列不核的对载体文件没了 ⇒ 红;
`pending:` 段(现查不一致、未转正)照样求值但**永不红**。详见 `_mirror_pairs_check` 上方的注释块(含「判据无法区分」)。

**病 15 · 表格多出来的格渲染时整格消失(2026-10-30)**:GFM 按未转义的 `|` 切格(**反引号代码里的也算**),
数据行格数多于表头 ⇒ 多出的格不渲染 —— 原文对模型完整,渲染给人看的那一面丢了「现况」整格。首跑 55 行
(`SYSTEM_SELF_CHECKS` 53 · `MAP-DATA` 2)。⇒ 第 ⑮ 类只扫 `META_FILES` 里的 `.md`:按 GFM 数格(去行首行尾竖线后按
未转义 `|` 切 · 表 = 连续 `|` 开头行且第二行是分隔行 · 分隔行跳过 · 围栏内不看),每处一行(文件 · 行号 · 格数 / 表头格数)
**标红**。详见 `_table_overflow_in` 上方的注释块(含「判据无法区分」)。

## 输出各档

| 档 | 含义 | 拉红? |
|---|---|---|
| `over_budget` | **自上次审计涨 ≥20%**(基线 `config/meta_audit_baseline.json` · DEC-281)⇒ **开一次 40.4 审计**(逐段三问)| ❌ **只报不红** |
| `dead_ref` | **活指令行**引用了已删对象 ⇒ 照它做会做错事 | ✅ 红 |
| `lesson_ref` | 死对象出现在**教训 / 历史 / 已标退役**行 | ❌ 不报缺陷 |
| `dec_gap` | in-force DEC 四份地图一份都没提过 | ❌ **只报不红**(不是每个 DEC 都该进地图)|
| `rule_ptr.live` | 铁律指针指错了 rules 文件 | ✅ 红(`historical` = DEC 档案,单独报、不改、不静默)|
| `mirror_pairs` | 镜像对:各载体锚值不等 / 锚失效 / 登记格式错 / 只列对的载体文件没了 | ✅ 红(`--mirror` 逐对印读数 · `pending` 只印不红)|
| `table_overflow` | ⑮ 表格行格数多于表头 ⇒ 多出的格渲染时整格消失 | ✅ 红 |

🔴 **`over_budget` 刻意不拉红**:40.4 明写它是「审计触发线不是压缩目标线」,而 `SYSTEM_NOW` /
`SELF_CHECKS` / `BACKLOG` 长期在线上 ⇒ 拉红两周后这一格等于不存在(`DEC-196` 抓到的「常态红」死法)。
🔴 **2026-10-11 改按增量触发(DEC-281 ·用户拍板)**:固定 16,000 线下 17 份里 11 份常年超线 = 它已失去提醒作用
(与同日取消的规则文本预算线同一个病根:一条永远越过的线不再区分任何东西)。改为「自上次逐段审计后涨 ≥20%」——
审完 `--mark-audited <文件>` 刷新该份基线;初值 = 2026-09-18 `#692` 全量审计收尾时的字数。

🔴 **`lesson_ref` 不报,是有依据的取舍**:元文件里大量引用死载体,**教训本身就是关于那个死载体的**
(2026-08-29 元文件审计抽样结论)。删掉 = 删掉证据 = 把规则变成没有依据的禁令
(铁律 36.1 禁删清单第 2/4 类明令保护)。**要改的是「现状陈述」与「活指令」指向死东西的那些。**

## ⚠️ 它保证「零遗漏地列全」,不保证「自动判对错」

同 `audit_card_templates.py` 的定位:**语义机器判不了**。活指令 vs 教训的判别用的是
`ISSUE-0817L` 定下来的形状(含祈使/读取动作 ∧ 无退役标注),**粗扫必然一片红**(那次实测
236 处 → 收窄到活指令行 40 处)。⇒ 本工具的产出是**线索不是结论**(铁律 43.3),逐条过
铁律 39.1 三问再动手。**批量删会同时删掉正确的部分。**

⚠️ **一条判据无法区分的情况(如实写出来)**:本项目的元文件里有**很长的单行**(一行里既有
「读 X,不硬写」这样的活指令,又有一段历史流水),按行判会把整行判成 `dead_ref`。
⇒ **`dead_ref` 是「这一行里有东西要看」,不是「这一行是错的」。**

## 自检

`--selftest` 反向自测(条数以 `_selftest` 为准,这里不写死 · 铁律 40.3 #4),🔴 **全部经 `run()` / 同一判据函数出口、不喂中间态**:
① 活指令行 + 死 job ⇒ 必须被抓到
② 活指令行 + 死 MCP 工具(FQN 形态)⇒ 必须被抓到
③ 同样的死对象写在**教训行**里 ⇒ 必须**不**被抓到(否则它会把修复文本判成新缺陷)
④ **空注册表自身报错** —— 一个什么都不检的检查器 = 假绿(`audit_constant_object_sets` 先例)
⑤ **铁律错指针必须抓到 ∧ 同行带教训标记的必须放过**(两个方向都钉,否则那条豁免会让整格变假绿)
⑥ **已销出口:正向必命中 1 条 ∧ 叙述引用与「已办」行必被放过**(2026-09-03 · 双半)
⑦ **载体档位:三份 rules 现查一段不缺 ∧ 判据对「没有那一行」必须返假**(否则恒绿)
⑧ **HANDOFF 一致?列现查 0 留空**
⑨ **台账 ISSUE 撞号三半**:正向抓得住 / 合法续写要放过 / 存量清单过期也要红
⑩ **代码注释数据源能力断言四半**:裸断言抓得住 / 三要素齐全 · 运行时错误消息 · 无具名源降级都要放过
⑪ **`SYSTEM_NOW` 形状双半**:五条现状 + 轮次段必须判红 ∧ 两条现状 + 索引表行必须放过(头注 🔴 行不算条目)
⑫ **镜像对**(`_mirror_selftest`):合成正反例(一致不红 / 改坏一边必红 / 锚找不到报 broken / 同文件内前后矛盾 / 中文数字与千分位归一 /
   区段限定 / python 常量各形态 / invariant / glob 最大号 / 只列与 pending / 登记自身格式错)+ 🔴 **对真实登记逐载体造变异**
   (改**一处匹配的最后一个字符**使值变而锚仍在 ⇒ 所在的对必须变红;造不出变异、变异没改值、变异把锚弄断,各自都算 FAIL)
⑮ **表格多格**:反引号代码里的竖线 / 多写一列 / 行首行内代码后的表 必报 ∧ `\\|` 转义 / 分隔行 / 围栏内 / 换表重认表头 /
   没有分隔行的段 必放过(经 `run()` 出口)

🔴 **首版自测是假绿的,形状值得记住**:它**手工把死对象塞进命名空间之后**才去测 ——
**它修好了要测的那个东西,再测它**。而真实判据当时结构上恒假(见下方 `_RE_MCP_FQN` 上面那段注释)。
⇒ **自测必须走与主跑完全相同的代码路径。**

用法::

    uv run python scripts/audit_meta_files.py             # 全量
    uv run python scripts/audit_meta_files.py --json      # 机器读
    uv run python scripts/audit_meta_files.py --selftest  # 读到 0 时必跑
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import functools
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

# 🔴 本脚本往 stdout 打 emoji(🔴/⚠️/✅),而它**不 import src** ⇒ 拿不到包根那道 UTF-8 兜底。
#    Windows 控制台默认 GBK ⇒ `UnicodeEncodeError` 会让审计器**在打印结论那一刻挂掉**,
#    而它前面的检查全跑完了 —— 「跑通了但看不到结果」是最难归因的一种失败。
#    (守卫:`tests/unit/test_stdout_utf8_class_guard.py` · 2026-08-31 DEC-208 施工中撞红补上)
with contextlib.suppress(Exception):  # 非 tty / 已是 utf-8 时 reconfigure 可能不可用
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

#: 铁律 40.4 审计触发线(**不是压缩目标线**)· 口径 = `len()` 不是 `wc -c`(铁律 38①)
#: 🔴 2026-10-11 DEC-281:固定线退役为「无基线时的兜底」;主判据 = 自上次审计涨幅 ≥ AUDIT_GROWTH_TRIGGER
AUDIT_TRIGGER_CHARS = 16_000
AUDIT_GROWTH_TRIGGER = 0.20
BASELINE_PATH = ROOT / "config" / "meta_audit_baseline.json"


def _load_baseline() -> dict[str, dict[str, Any]]:
    try:
        return dict(json.loads(BASELINE_PATH.read_text(encoding="utf-8")).get("files") or {})
    except (OSError, ValueError):
        return {}


def mark_audited(rels: list[str], today: str) -> list[str]:
    """审完一份元文件 ⇒ 把它的基线刷成现在的字数与日期 · 返刷新了哪些."""
    data: dict[str, Any] = {}
    with contextlib.suppress(OSError, ValueError):
        data = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    files = data.setdefault("files", {})
    done = []
    for rel in rels:
        p = ROOT / rel
        if p.exists():
            files[rel] = {"chars": len(_read(p)), "audited_on": today}
            done.append(rel)
    BASELINE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return done


#: 🔴 **元文件清单 = 单一真相**(治病 1)· 加一份元文件 = 往这里加一行,别再写进散文
#:    第三列 = 是否**自动进模型上下文**(那几份的每一个字符都在吃注意力,优先级最高)
META_FILES: tuple[tuple[str, str, bool], ...] = (
    ("CLAUDE.md", "永久契约", True),
    (".claude/rules/development.md", "开发场景规则 · paths-scoped", True),
    (".claude/rules/cowork-topology.md", "Cowork 三层拓扑 · paths-scoped", True),
    (".claude/rules/audit.md", "审计与检验纪律 · paths-scoped", True),
    # 2026-11-12 规则文件瘦身:流程全文搬进六个开发技能(disable-model-invocation · 不常驻 · 开发规则路由表指路 Read)
    (".claude/skills/dev-closeout/SKILL.md", "开发技能 · 收尾清单", False),
    (".claude/skills/dev-land/SKILL.md", "开发技能 · 合入与部署", False),
    (".claude/skills/dev-dispatch/SKILL.md", "开发技能 · 多路派单与收敛", False),
    (".claude/skills/dev-criteria/SKILL.md", "开发技能 · 判据检验回测", False),
    (".claude/skills/dev-guard/SKILL.md", "开发技能 · 检查器与载体档位", False),
    (".claude/skills/dev-rules-meta/SKILL.md", "开发技能 · 改规则写 DEC 改元文件", False),
    ("docs/AUDIT_PLAYBOOK.md", "审计怎么开 · 唯一入口", False),
    ("docs/WATCH_PLAYBOOK.md", "监控会话怎么盯 · 唯一入口", False),
    ("docs/SYSTEM_SOUL.md", "系统精神", False),
    ("docs/SYSTEM_NOW.md", "系统现状快照", False),
    ("docs/MAP-DECISION.md", "地图 · 一天怎么跑", False),
    ("docs/MAP-DATA.md", "地图 · 数据怎么走到判断里", False),
    ("docs/MAP-CARRIER.md", "地图 · 改哪里生效", False),
    ("docs/MAP-INSTRUMENTS.md", "问题 → 仪器 路由表", False),
    ("docs/HANDOFF_SEMANTICS.md", "跨部件交接语义对照表", False),
    ("docs/SYSTEM_SELF_CHECKS.md", "系统在自己看什么", False),
    ("docs/DEC_INDEX.md", "DEC in-force 唯一权威源", False),
    ("docs/SYSTEM_ISSUES_BACKLOG.md", "欠账台账", False),
    ("docs/SKILL_NAMING_AUTHORITY.md", "Skill 命名权威", False),
    ("docs/PROJECT_NAMING_AUTHORITY.md", "Project 命名权威", False),
)
#: 🗄️ **2026-09-18 移出本表(`#692` 40.4 审计)**:`docs/rules_graveyard.md` —— 头部自标「整份是已删规则的存档 · 非现状」,
#:    按定义只增不减 ⇒ 体积线对它永远亮、没有信息量;读方全是「删掉的原文去哪了」这类查找,没有一处是做判断前必读。
#:    判据与下面 `master_plan_v2` 同一条:**有没有人按它做判断**,不是大不大。删规则照旧登记进它(铁律 40.1)。
#: 🗄️ **2026-09-07 移出本表**:`master_plan_v2.md` 已 `git mv` 到 `docs/archive/`(DEC-218 §4.5)。
#:    它自己写着「非现状 · 设计原理参考」、每章开头有状态横幅,**不是任何判断的输入**;
#:    留在本表里的唯一后果是它常年占体积榜第三,让每次 40.4 审计都要先判一次「这份要不要动」。
#:    ⚠️ 同批移档的还有 `SYSTEM_HISTORY.md`(它本来就不在本表里)。
#:    🔑 **判据不是「大」而是「有没有人按它做判断」** —— 归档件不该占审计触发面。

#: 退役 / 历史 / 教训标注 —— 命中即判 `lesson_ref`,不报缺陷
#: 🔴 不加这一条,守卫会把**自己产出的修复文本**判成新缺陷(`audit_spec_dead_refs` 实测:
#:    修完 6 处后报数不降反升)
_RETIRED_MARK = re.compile(
    r"⛔|~~|已退役|已废|已删|已停|已被?撤|已 ?supersede|退役|作废|"
    r"元原因|病根|教训|实证|先例|历史|曾经|曾在|当时|原写|原文|旧版|此前|"
    r"不再|别去找|不存在的|反面|踩过|犯过|判错|证伪|"
    # 🔴 2026-09-09 补「化石」—— 本项目用它专指**过期前提**(`adapter.py` 的「化石前提订正」、
    #    `gen_data_sources` 的「化石链序」)。⑩ 扩面首跑时,**订正说明自己被判成了裸断言**
    #    (「『免费层不支持』是化石:tushare 自 2026-06-05 已是付费档」)⇒ 守卫被自己的修复
    #    文字打中,铁律 38④ 与 48.3 ① 的同型。
    r"化石"
)

#: 🔴 **文件级降级横幅** —— 整份文件已自标「非现状 / 只存档」时,里面的死引用一律算 `lesson_ref`
#:    (`audit_spec_dead_refs` 同款条款:文件有 supersede 横幅 ⇒ 不算欠账)。
#:    不加这一条,`master_plan_v2`(顶部已有逐章状态表)会常年贡献假红。
_FILE_DOWNGRADE = re.compile(
    r"非现状|已降级|设计原理参考|只存档不维护|历史明细存档|已被.{0,12}supersede"
)

#: 活指令 / 读取动作 —— 「照这一行去做事」的形状(`ISSUE-0817L` 收窄判据)
_IMPERATIVE = re.compile(
    r"必须|强制|一律|优先|请?先(?:读|开|跑|查|搜)|走 ?`|读 ?`|查 ?`|跑 ?`|"
    r"调用|使用|见 ?`|→ ?`|默认走|改走|应走|取数走|判据 ?[=:]|命令[::]"
)


MAP_FILES = (
    "docs/MAP-DECISION.md",
    "docs/MAP-DATA.md",
    "docs/MAP-CARRIER.md",
    "docs/MAP-INSTRUMENTS.md",
    # 审计方法类 DEC(如 195「假绿清扫」/ 196「检查器两种死法」)的结论住这里,
    # 不住三份地图 —— 不纳入的话它们会永远显示为「一份都没提过」= 噪声。
    "docs/AUDIT_PLAYBOOK.md",
)
_RE_DEC = re.compile(r"DEC-(\d{3})")
#: markdown 标题(条目级降级用)
_RE_HEADING = re.compile(r"^#{1,4} ")


def _dec_gap() -> dict[str, Any]:
    """in-force DEC 里「四份地图一份都没提过」的那些(只报不红)"""
    idx = ROOT / "docs" / "DEC_INDEX.md"
    if not idx.exists():
        return {"latest": None, "uncovered": [], "per_map_max": {}}
    in_force = sorted({int(m.group(1)) for m in _RE_DEC.finditer(_read(idx))})
    if not in_force:
        return {"latest": None, "uncovered": [], "per_map_max": {}}
    latest = max(in_force)
    covered: set[int] = set()
    per_map_max: dict[str, int | None] = {}
    for rel in MAP_FILES:
        nums = {int(m.group(1)) for m in _RE_DEC.finditer(_read(ROOT / rel))}
        covered |= nums
        per_map_max[rel] = max(nums) if nums else None
    # 只看最近 12 个 DEC —— 更老的没进地图多半是**本来就不该进**,报了是噪声
    recent = [n for n in in_force if n > latest - 12]
    return {
        "latest": latest,
        "uncovered": [n for n in recent if n not in covered],
        "per_map_max": per_map_max,
    }


#: 🔴 **第四类触发:铁律指针指错落点**(2026-08-31 加 · **本轮自己造出来的病**)
#:    2026-08-31 把铁律按 paths 拆成三份 rules 文件之后,别处写着「铁律 44(`development.md`)」
#:    的指针**当场全部失效** —— 而没有任何东西会报错:那是一句散文,照它去开文件只会扑空。
#:    首跑抓到 3 处(`MAP-INSTRUMENTS` 活路由表 1 · v6 施工提示词 1 · DEC 历史档案 1)。
#: ⚠️ **`docs/decisions/**` 与 `docs/archive/**` 刻意排除**:DEC 档案是**当时的历史记录**,
#:    改它等于改历史(40.1 只要求给被 supersede 方加横幅,不要求重写正文);
#:    但它们**单独报出来**,不静默 —— 「看不见」和「有意不改」必须长得不一样。
#: 🔑 加新铁律 / 搬一条铁律的家 ⇒ 这一格会立刻红,不需要有人记得去 grep。
_RE_RULE_PTR = re.compile(r"铁律\s*\*{0,2}(\d{2})[^)）]{0,14}[(（]`?([a-z_-]+\.md)`?")
_RE_RULE_HOME = re.compile(r"^### 铁律 (\d+)(?:-(\d+))?", re.M)
_RULES_DIR_FILES = (
    ".claude/rules/development.md",
    ".claude/rules/cowork-topology.md",
    ".claude/rules/audit.md",
)


def _rule_homes() -> dict[int, str]:
    """铁律号 → 它真正住在哪份 rules 文件(现查,不写死名单)"""
    homes: dict[int, str] = {}
    for rel in _RULES_DIR_FILES:
        name = rel.split("/")[-1]
        for m in _RE_RULE_HOME.finditer(_read(ROOT / rel)):
            lo = int(m.group(1))
            hi = int(m.group(2)) if m.group(2) else lo
            for n in range(lo, hi + 1):
                homes[n] = name
    return homes


def _rule_pointer_drift() -> dict[str, list[dict[str, Any]]]:
    homes = _rule_homes()
    live: list[dict[str, Any]] = []
    historical: list[dict[str, Any]] = []
    scan = [ROOT / f for f in ("CLAUDE.md", *_RULES_DIR_FILES)]
    scan += list((ROOT / "docs").rglob("*.md"))
    for p in scan:
        rel = str(p.relative_to(ROOT)).replace("\\", "/")
        if "archive" in rel or "SYSTEM_HISTORY" in rel:
            continue
        for i, line in enumerate(_read(p).splitlines(), start=1):
            for m in _RE_RULE_PTR.finditer(line):
                n, claimed = int(m.group(1)), m.group(2)
                if _RETIRED_MARK.search(line):
                    continue
                if n in homes and claimed != homes[n]:
                    row = {
                        "file": rel,
                        "line": i,
                        "rule": n,
                        "claimed": claimed,
                        "actual": homes[n],
                    }
                    (historical if rel.startswith("docs/decisions/") else live).append(row)
    return {"live": live, "historical": historical}


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# ══════════════════════════════════════════════════════════════════════════════
# 🔴 第五~七类触发(2026-09-03 · PLAN 9.6 ①③⑤ · 铁律 48 七条机器面)
# ══════════════════════════════════════════════════════════════════════════════

_RE_PW_REF = re.compile(r"pending_work\s*#?\s*(\d{1,4})")
_RE_PW_OUTLET_BEFORE = re.compile(
    r"(归|待|挂|登记|出口|兜底|跟进|裁量|裁定|处置|落点|见)[^。;;\n]{0,10}$"
)
_RE_PW_OUTLET_AFTER = re.compile(r"^[^。;;\n]{0,8}(兜底|待办|跟进|出口|裁|处置)")
#: 同一行已经写着「它办完了」⇒ 那是订正记录,不是活出口(与 `_RETIRED_MARK` 同族的第二道)
_RE_PW_DONE = re.compile(r"(结清|已\s*`?resolved`?|已销|已办|已结|已完成)")
#: 教训 / 历史标记离编号多远以内才算这一处的豁免(整段写成一行时,远处的「教训」说的是别的事)
_PW_LESSON_WINDOW = 60


def _closed_pending_ids() -> tuple[set[int], str | None]:
    """PG 里 `resolved` / `dropped` 的 `pending_work` 编号.

    🔴 **读不到时返回 `(空集, 原因)`,而调用方必须把原因打出来** ——
    把「PG 连不上」显示成「没有过期引用」是本项目反复踩的「看不见 = 不存在」。
    """
    try:
        sys.path.insert(0, str(ROOT))
        from src.db.pool import db_session  # noqa: PLC0415

        with db_session() as conn:
            rows = conn.execute(
                "SELECT id FROM pending_work WHERE status IN ('resolved','dropped')"
            ).fetchall()
        return {int(r["id"] if isinstance(r, dict) else r[0]) for r in rows}, None
    except Exception as e:  # noqa: BLE001
        return set(), f"{type(e).__name__}: {e!s:.100}"


#: 第六类 · **三份 rules 里每个 `### 铁律 N` 段必须自报载体档位**(铁律 48.2 的自指条款)
#: 48.3 第 3 条写着「一个守卫必须把自己算进判据面」,而 48 自己**从来没有机器面** ——
#: `lane-L9` 现查 28 条铁律里 **20 条实际只活在散文**,含 48 本身:
#: 「落第 4 档必须写明为什么前三档做不到」这句话,**没有任何东西在查**。
#: ⇒ 判据:每个铁律段(到下一个 `### ` 为止)必须含一行带 `载体档位`,且给出 1/2/3/4 之一。
_RE_CARRIER_TIER = re.compile(r"载体档位")


def _carrier_tier_missing_in(rel: str, text: str) -> list[dict[str, Any]]:
    """一份 rules 文本里缺 `载体档位` 行的铁律段 · 纯函数(自测与主跑同一出口)."""
    missing: list[dict[str, Any]] = []
    lines = text.splitlines()
    starts = [(i, m) for i, ln in enumerate(lines) if (m := _RE_RULE_HOME.match(ln))]
    for k, (i, m) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        # 段边界取「到下一条铁律」为止;更高层级的 `## ` 标题也算段尾
        for j in range(i + 1, end):
            if lines[j].startswith("## "):
                end = j
                break
        # 🔴 **标题行不算正文**(2026-09-18 · `#692`):铁律 48 的标题里恰好有「载体档位」四个字 ⇒
        #    它从没写过那一行,却一直被判「有」—— 要求别人指认载体档位的那条铁律,自己靠标题混过了检查。
        body = chr(10).join(lines[i + 1 : end])
        if not _RE_CARRIER_TIER.search(body):
            missing.append(
                {
                    "file": rel,
                    "line": i + 1,
                    "rule": m.group(1) + (f"-{m.group(2)}" if m.group(2) else ""),
                    "title": lines[i].strip()[:60],
                }
            )
    return missing


def _rule_carrier_tier() -> list[dict[str, Any]]:
    """缺 `载体档位:` 行的铁律段(铁律 48.2 · 自指)"""
    missing: list[dict[str, Any]] = []
    for rel in _RULES_DIR_FILES:
        missing.extend(_carrier_tier_missing_in(rel, _read(ROOT / rel)))
    return missing


#: 第七类 · **`HANDOFF_SEMANTICS` 的「一致?」列不许空**
#: 该文件 §「怎么用」自己写着「没有那一行就先补一行再动手」,而**一行补了却不填结论**
#: 等于把「还没判」伪装成「已经有人看过」—— 那正是它要治的那一族(接缝上的静默)。
#: 零成本判据:表头含「一致」的那一列,数据行必须非空。
#: 🔴 **表头 = 紧挨分隔行(`|---|`)的上一行**,不是「任何含『一致』的行」(2026-09-18 修):
#:    旧判据把数据行里写着「✅ 一致」的那一行也当表头 ⇒ 该行**自己不被检查**;
#:    证据栏若写「不一致」,列号还会被**挪到证据栏** ⇒ 此后各行查错列(双向失真)。
def _is_table_sep(line: str) -> bool:
    return line.startswith("|") and set(line.strip()) <= set("|-: ")


def _handoff_blank_in(text: str) -> list[dict[str, Any]]:
    """纯函数(吃文本不吃路径)⇒ 自测能拿合成正文验两个方向."""
    out: list[dict[str, Any]] = []
    col: int | None = None
    lines = text.splitlines()
    for i, line in enumerate(lines, start=1):
        if not line.startswith("|"):
            col = None
            continue
        if _is_table_sep(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if i < len(lines) and _is_table_sep(lines[i]):  # 下一行是分隔行 ⇒ 本行是表头
            col = next((j for j, c in enumerate(cells) if "一致" in c), None)
            continue
        if col is not None and col < len(cells) and not cells[col]:
            out.append({"file": "docs/HANDOFF_SEMANTICS.md", "line": i, "row": cells[0][:60]})
    return out


def _handoff_blank_verdict() -> list[dict[str, Any]]:
    return _handoff_blank_in(_read(ROOT / "docs" / "HANDOFF_SEMANTICS.md"))


# ─────────────────────────────────────────────────────────────────────────────
# 第八类 · 台账 ISSUE 编号撞号(2026-09-03 · D 轮会话四收尾自查建)
#
# 🔴 **为什么值得一道守卫**:`ISSUE-MMDD<字母>` 这个形态**设计上就是每日唯一的编号**
#    —— 它是台账里唯一的**地址**。撞号之后 "去修 ISSUE-0819C" 不再指向一个东西,
#    而下游全是按这个地址工作的:铁律 40.1「修完一条 ISSUE ⇒ 当场把标题前缀改
#    `~~…~~ [已修 日期]`」(会划错那一条)· 铁律 43.3「按同一天/同一模块横向拉邻居」·
#    `issue_verify` 18:10 日报里的 `key` 列(两行同名,人分不出说的是哪条)。
#    ⚠️ **机器面本身不会错判** —— `parse_backlog` 逐标题各带各的 `verify`,
#    所以这不是「假绿」,是**可寻址性**缺陷。别把它说得比实际严重(铁律 39.1)。
#
# 🔴 **为什么判据只认带日期的那个命名空间**:台账里还有 `ISSUE-A`~`ISSUE-H` /
#    `ISSUE-35/46/47` 这些**早期按轮次编号**的形态,它们**当初就没打算全局唯一**
#    (不同批各自从 A 开始)。把它们一并报进来 = 13 条真缺陷被 12 条设计如此淹掉。
#
# 🔴 **为什么不是豁免名单,是工作清单**(铁律 38⑥「豁免让守卫变弱,不变量让守卫变具体」):
#    `_DUP_ISSUE_BASELINE` 只许**变短**。少了一条 ⇒ 有人修好了,把它从清单删掉;
#    多了一条 ⇒ 新撞号,红。而**清单里出现「已经不再撞号」的过期条目也报红** ——
#    否则它会慢慢退化成一张只增不减的免死名单,而那正是 `DEC-196` 的死法之一。
#
# 🔴 **消歧写法照台账已有先例**:`ISSUE-0814A2` / `ISSUE-0815AB2` / `ISSUE-0823B2` /
#    `ISSUE-0823D2` —— 已经有人给 4 对撞号补过尾号 2 然后停了。**沿用它,别发明新写法。**
#    ⚠️ 改号会打断**已写下的入向引用**(如 `docs/audits/receipts/*` 里的引用),
#    所以改一个号 = 同批 grep 全仓改引用,不是单点改标题。
#: 🔴 标题前缀可带状态符号与反引号(2026-09-18 修)—— 此前只认裸编号,存档里
#:    `## 🔒 ISSUE-0815Y` 与 11 条 `### `ISSUE-0824A`` 形态**不进撞号面**(现查 205 → 217 条标题)。
_RE_ISSUE_HEAD = re.compile(
    r"^(#{1,3})\s+(?:[🔴🟡🟢🔒✅❌⏳]\s*|⚠️?\s*)*~*\s*`?(ISSUE-\d{4}[A-Z]+\d*)`?~*\s*(.*)"
)

#: 标题里紧跟编号的这几个词 = 同一条 ISSUE 的**续写子条目**,不是新条目(合法,不报)
_RE_ISSUE_CONT = re.compile(r"^(补记|定案|补充|续|后续|扩充)")

#: 存量撞号 = **工作清单,只许变短** —— 2026-09-03 当天从 13 组清到 **0 组,清单已空**。
#: 🔴 **清空的过程正好演示了它为什么不是免死名单**:改完 13 组之后本检查器立刻报
#:    「清单过期 13」并 exit 1,逼着把这 13 行删掉 —— 一个只增不减的豁免名单不会有这一步,
#:    它会带着 13 条早已消失的条目一路绿到没人再看它(`DEC-196` 死法之二)。
#: ⚠️ **新撞号仍然报红**(`new` 那一格),这里空着不等于这道闸松了。
#: 📌 消歧写法(下次要用时照抄,别发明新的):后写的那条改 `<编号>2`;
#:    同批 grep 全仓改**活文件**里的入向引用(spec / 三份地图 / SELF_CHECKS / DEC_INDEX)。
#:    🔴 **历史件不改**:`docs/audits/*` / `docs/audits/evidence/*` / `var/cowork_outputs/*` /
#:    `knowledge-base/*` 是**当时的记录**,改它们是篡改历史 —— 本轮实测这类引用有约 100 处。
_DUP_ISSUE_BASELINE: frozenset[str] = frozenset()


def _dup_issue_ids_in(text: str) -> dict[str, list[dict[str, Any]]]:
    """→ {编号: [{line, title}, ...]} · 只收**同一编号出现 ≥2 个条目标题**的那些.

    纯函数(吃文本不吃路径)⇒ 反向自测能拿合成正文验两个方向,不必动生产台账
    (铁律 38⑤-a:禁止「临时改坏生产文件再还原」)。
    """
    seen: dict[str, list[dict[str, Any]]] = {}
    for i, line in enumerate(text.splitlines(), start=1):
        m = _RE_ISSUE_HEAD.match(line)
        if not m:
            continue
        rest = m.group(3).strip()
        if _RE_ISSUE_CONT.match(rest):  # 「补记 / 定案 / 扩充」= 续写,不是新条目
            continue
        seen.setdefault(m.group(2), []).append({"line": i, "title": rest[:70]})
    return {k: v for k, v in seen.items() if len(v) > 1}


def _dup_issue_ids() -> dict[str, Any]:
    # 🗄️ **两份都读(2026-09-07 切档)**:已结 220 条移到了 `docs/archive/SYSTEM_ISSUES_BACKLOG-closed-2026-09.md`。
    #    只读活台账会让撞号面**一夜之间缩到未结那一面** —— 而撞号恰恰最常发生在
    #    「新条目抢了一个已结条目占过的编号」上 ⇒ 那正是切档后最容易漏的一类。
    #    ⇒ 分母跟着条目走,不跟着文件走(与 `issue_verify` 同批改)。
    _txt = _read(ROOT / "docs" / "SYSTEM_ISSUES_BACKLOG.md")
    _closed = ROOT / "docs" / "archive" / "SYSTEM_ISSUES_BACKLOG-closed-2026-09.md"
    if _closed.exists():
        _txt += chr(10) + _read(_closed)
    dups = _dup_issue_ids_in(_txt)
    return {
        "dups": dups,
        "new": sorted(set(dups) - _DUP_ISSUE_BASELINE),  # 新撞号 ⇒ 红
        "stale": sorted(_DUP_ISSUE_BASELINE - set(dups)),  # 清单过期 ⇒ 也红(防退化成免死名单)
    }


#: 第十一类 · **`SYSTEM_NOW` 的形状**(2026-09-18 · `pending_work #692` · 顶部编年史第四次长回来)
#: 体积线只报不红,而 `SYSTEM_NOW` 三次都是长到触发线七八倍才有人审(09-03 163K · 09-07 ~80K · 09-18 126K)——
#: 每次的病都一样:**上一批做完没压**,顶部现状块一条条摞,再在正文里长出 `## 2026-…` 轮次段。
#: 体积是结果,**形状才是可判的原因** ⇒ 判两件:
#:   ① 顶部现状块(第一条 `---` 之前)以 ✅ / 🟢 / 🟡 / 📍 起头的条目 > `NOW_TOP_ENTRY_LIMIT`
#:   ② 任何位置出现 `## 20xx-xx` 轮次段(轮次只许进 §3.1 索引表一行 + 流水逐字进 `docs/archive/`)
#: ⚠️ 判据无法区分:一条条目里塞了三批的流水(条目数不超、字数暴涨)—— 那一半仍靠体积线与 40.4 审计。
#: ⚠️ 顶部头注里的 `> 🔴 **体量 = 审计触发线…` 不是现状条目,所以 🔴 不在起头集合里。
NOW_TOP_ENTRY_LIMIT = 4
_RE_NOW_TOP_ENTRY = re.compile(r"^> (?:✅|🟢|🟡|📍|🆕|🚀|🗳️|🗳) \*\*")
_RE_NOW_ROUND_SECTION = re.compile(r"^## 20\d\d-\d\d")


def _now_shape_in(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    top_end = next((i for i, x in enumerate(lines) if x.strip() == "---"), len(lines))
    entries = [
        {"line": i + 1, "text": x[:70]}
        for i, x in enumerate(lines[:top_end])
        if _RE_NOW_TOP_ENTRY.match(x)
    ]
    rounds = [
        {"line": i + 1, "text": x[:70]}
        for i, x in enumerate(lines)
        if _RE_NOW_ROUND_SECTION.match(x)
    ]
    problems: list[str] = []
    if len(entries) > NOW_TOP_ENTRY_LIMIT:
        problems.append(f"顶部现状条目 {len(entries)} 条 > 上限 {NOW_TOP_ENTRY_LIMIT}")
    if rounds:
        problems.append(f"正文出现 {len(rounds)} 个 `## 20xx-` 轮次段")
    return {"top_entries": entries, "round_sections": rounds, "problems": problems}


NOW_FOLD_DEC_SINCE = 287
_NOW_FOLD_FILES: tuple[str, ...] = (
    "CLAUDE.md",
    "docs/MAP-DECISION.md",
    "docs/MAP-DATA.md",
    "docs/MAP-CARRIER.md",
    "docs/MAP-INSTRUMENTS.md",
)


def _now_fold_problems_in(now_text: str, others: str, index_text: str) -> list[str]:
    """DEC_INDEX 里 ≥ `NOW_FOLD_DEC_SINCE` 的每个号:在 SYSTEM_NOW 顶部之外(正文)或 CLAUDE.md / 地图里至少出现一次(纯函数)."""
    lines = now_text.splitlines()
    top_end = next((i for i, x in enumerate(lines) if x.strip() == "---"), len(lines))
    body = "\n".join(lines[top_end:])
    nums = sorted({int(m) for m in re.findall(r"^\| \*\*(\d{3})\*\*", index_text, re.M)})
    miss = [
        n
        for n in nums
        if n >= NOW_FOLD_DEC_SINCE and f"DEC-{n}" not in body and f"DEC-{n}" not in others
    ]
    return [
        f"DEC-{n} 只在 SYSTEM_NOW 顶部新闻栏里 —— 正文 / CLAUDE.md / 地图都没有,顶部条目外迁时它就看不见了(先写进 §2 / §3 或对应地图)"
        for n in miss
    ]


def _now_shape() -> dict[str, Any]:
    p = ROOT / "docs" / "SYSTEM_NOW.md"
    if not p.exists():
        return {"top_entries": [], "round_sections": [], "problems": ["docs/SYSTEM_NOW.md 不存在"]}
    text = _read(p)
    out = _now_shape_in(text)
    idx = ROOT / "docs" / "DEC_INDEX.md"
    others = "".join(_read(ROOT / f) for f in _NOW_FOLD_FILES if (ROOT / f).exists())
    if idx.exists():
        out["problems"] = [*out["problems"], *_now_fold_problems_in(text, others, _read(idx))]
    return out


_RE_TABLE_PIPE = re.compile(r"(?<!\\)\|")
_RE_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def _table_cell_count(line: str) -> int:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return len(_RE_TABLE_PIPE.split(s))


def _is_sep_shape(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and "-" in s and set(s) <= set("|-: ")


def _table_overflow_in(text: str, rel: str) -> list[dict[str, Any]]:
    """纯函数(吃文本不吃路径)⇒ 自测拿合成正文验正反两向 · 每处一行(文件 · 行号 · 格数 / 表头格数)."""
    out: list[dict[str, Any]] = []
    lines = text.splitlines()
    fence: str | None = None  # 当前围栏的开栏串(``` / ~~~ · 长度算数)
    header: int | None = None  # 当前表的表头格数(None = 不在表里)
    in_block = False  # 在一段连续的 `|` 开头行里(不论是不是表)
    for i, line in enumerate(lines):
        if fence is not None:
            close = line.strip()
            if close and set(close) == {fence[0]} and len(close) >= len(fence):
                fence = None
            continue
        m = _RE_FENCE_OPEN.match(line)
        # 反引号围栏的 info 串里不许再有反引号(CommonMark)⇒ 行首「```` ``` ````」是行内代码,不是开栏
        if m is not None and not (m.group(1)[0] == "`" and "`" in line[m.end() :]):
            fence = m.group(1)
            header, in_block = None, False
            continue
        if not line.lstrip().startswith("|"):
            header, in_block = None, False
            continue
        if not in_block:  # 一段的第一行 = 表头候选;第二行是分隔行才算表
            in_block = True
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            header = _table_cell_count(line) if _is_sep_shape(nxt) else None
            continue
        if header is None or _is_sep_shape(line):
            continue
        n = _table_cell_count(line)
        if n > header:
            out.append(
                {
                    "file": rel,
                    "line": i + 1,
                    "cells": n,
                    "header": header,
                    "text": line.strip()[:70],
                }
            )
    return out


def _table_overflow() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rel, _role, _res in META_FILES:
        p = ROOT / rel
        if rel.endswith(".md") and p.exists():
            out.extend(_table_overflow_in(_read(p), rel))
    return out


#: 判「这是我们的对象引用吗」用的是**形状 + 同行上下文**,不是「在某个名字集合里」
#: 🔴 首版正是栽在这里:我拿 `audit_spec_dead_refs._known_universe()` 的第二个返回值当
#:    「命名空间」,而那个函数**两个返回值是同一个集合**(它的 docstring 说它们不同,是错的)
#:    ⇒ `name in namespace and name not in live` **结构上恒假** ⇒ 本工具生下来就恒绿。
#:    而首版自测**手工把死对象塞进 namespace 之后**才去测 —— **它修好了要测的那个东西再测它**。
#:    ⇒ 现在自测走与主跑**完全相同**的代码路径,一个参数都不喂。
_RE_MCP_FQN = re.compile(r"mcp__([a-z0-9_-]+)__([a-z0-9_]+)")
_RE_BACKTICK = re.compile(r"`([a-z][a-z0-9_]{4,})`")
_RE_JOB = re.compile(r"\b(job_[a-z0-9_]{3,})\b")
_OWN_SERVER_PREFIX = "china-invest"
_TOOL_PREFIXES = ("get_", "query_", "record_", "manage_", "list_", "upsert_")
_RE_TABLE_SUFFIX = re.compile(r"_(daily|history|snapshot|monthly|yearly|records?|queue|registry)$")

#: 2026-09-19 · 表后缀那条是**猜**(名字长得像表就当表),而 JSON 键 / 字段名也会长成 `*_snapshot`
#:    (`in_direction_snapshot` 是 `query_redflags` 的一个键,在 `src/fetch/redflag_daily.py` 活着,
#:    却被连报两轮 unclear)。救援只对这条猜测路径:名字在 `src/**/*.py` 里是活标识符 ⇒ 不当死表。
#:    ⚠️ 不救 `retired` 集(机械派生的退役集不是猜);不扫 migrations(旧表名在那里永远"活着")。
_SRC_TOKENS: set[str] | None = None


#: 🔴 2026-10-26 · `job_*` 名字三种「活着但不在作业 operation 名集里」的形态(首跑 7 条 unclear 里 5 条是它们):
#:    ① 调度器日志事件 / 告警键(`registry.py` 写 `job_start` / `job_end` / `job_fail`)② 作业函数名与 operation 名不同
#:    (`job_hot_keywords` 的 operation 是 `hot_keywords_daily`)③ 模块名(`src/scheduler/job_dependencies.py`)。
#:    救援只认**定义**(`def job_x(` / 文件名 `job_x.py`),不认注释里提到 —— 删掉的作业名常留在注释里,那不算活。
_JOB_LOG_EVENTS = frozenset({"job_start", "job_end", "job_fail"})
_SRC_JOB_SYMBOLS: set[str] | None = None


def _src_job_symbols() -> set[str]:
    global _SRC_JOB_SYMBOLS  # noqa: PLW0603
    if _SRC_JOB_SYMBOLS is None:
        syms: set[str] = set()
        rx = re.compile(r"^\s*def (job_[a-z0-9_]+)\(", re.M)
        for p in (ROOT / "src").rglob("*.py"):
            if "migrations" in p.parts:
                continue
            if p.stem.startswith("job_"):
                syms.add(p.stem)
            syms.update(rx.findall(_read(p)))
        _SRC_JOB_SYMBOLS = syms
    return _SRC_JOB_SYMBOLS


def _src_tokens() -> set[str]:
    global _SRC_TOKENS  # noqa: PLW0603
    if _SRC_TOKENS is None:
        toks: set[str] = set()
        rx = re.compile(r"[a-z][a-z0-9_]{4,}")
        for p in (ROOT / "src").rglob("*.py"):
            if "migrations" in p.parts:
                continue
            toks.update(rx.findall(_read(p)))
        _SRC_TOKENS = toks
    return _SRC_TOKENS


#: 🔴 与 `audit_spec_dead_refs._RE_TABLE_CTX` 逐字一致 —— 同一个名字不许在两个工具里得到相反判定
_RE_TABLE_CTX = re.compile(r"(FROM|JOIN|SELECT|\bPG\b|query_|读表|写表|表名)")
_STOPWORDS = {
    "python",
    "pytest",
    "select",
    "where",
    "insert",
    "update",
    "delete",
    "alembic",
    "claude",
    "anthropic",
    "markdown",
    "context",
    "session",
    "default",
    "example",
    "status",
    "result",
    "source",
    "target",
    "record",
    "report",
    "review",
    "detail",
    "job_ids",
    "job_soft_fail",  # 前者是参数名、后者是告警键前缀,都不是 job
}


def _live_sets() -> tuple[set[str], set[str], set[str]]:
    """(活对象全集, 已退役任务名集, 外部 server 工具名) —— 🔴 复用 `audit_spec_dead_refs`,不另造一套

    铁律 36.3:存活集合的口径必须与那份工具**完全一致**,否则同一个名字会在两个工具里
    得到相反的判定(「谁算主源」那一类病)。

    ⚠️ **`JOBS.md` 记的是 operation 名(`wiring_audit`),而代码符号是 `job_wiring_audit`** ——
    不做前缀归一,9 个**活 job** 会被报成死引用(首跑实测)。**假红几次之后就没人看它了。**

    ⚠️ **退役任务集刻意走 `_retired/` 目录名,不走「不在 enabled 里」** —— `ISSUE-0817L` 的教训:
    任务被从 Cowork **删掉**之后就不在 `disabled` 里了,**源集自己会缩水而判据一个字没动**
    (按原句 4 条 vs 按订正源集 26 条)。
    """
    import audit_spec_dead_refs as dr  # noqa: PLC0415

    jobs = dr.live_jobs()
    jobs |= {f"job_{n}" for n in jobs}  # operation 名 → 代码符号形态
    live = dr.live_mcp_tools() | dr.live_tasks() | jobs | dr.live_tables()
    retired = {
        p.name.removesuffix("-spec")
        for p in (ROOT / "cowork-projects-source" / "_retired").glob("*")
        if p.is_dir()
    }
    return live, retired, dr.external_tool_names()


#: 🔴 **第五种形状 · 代码常量**(2026-10-17 · `SYSTEM_NOW` §2 阈值表引 `quick_check.OFFLIST_CAP` 一天没人发现):
#:    元文件常用 `` `模块.常量` `` 指代「这个值的单一真相在代码里」(§2 阈值表 · 地图 · 自检表),
#:    常量随拍板被删 / 改名后那一行**照样指着它** —— 前四种形状只认 job / 表 / 任务 / MCP 工具,看不见它。
#:    判据 = 模块名在 src/ ∪ scripts/ 里**唯一**对上一个文件 ∧ 该文件里找不到这个常量名(整词)。
#:    模块名对不上或重名 ⇒ 不判(猜 = 假红)。首扫 87 处引用 2 处对不上,两处都是历史教训行。
_RE_MOD_CONST = re.compile(r"`([a-z_][a-z0-9_]*)\.([A-Z][A-Z0-9_]{2,})`")


@functools.lru_cache(maxsize=1)
def _code_modules() -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    for base in ("src", "scripts"):
        for f in (ROOT / base).rglob("*.py"):
            out.setdefault(f.stem, []).append(f)
    return out


def _dead_code_consts(line: str) -> set[str]:
    """一行里引用了、而代码里已经没有的 `模块.常量`(模块唯一可定位才判)"""
    out: set[str] = set()
    mods = _code_modules()
    for m in _RE_MOD_CONST.finditer(line):
        files = mods.get(m.group(1)) or []
        if len(files) != 1:
            continue
        if not re.search(rf"\b{m.group(2)}\b", _read(files[0])):
            out.add(f"{m.group(1)}.{m.group(2)}")
    return out


def _dead_names_in_line(
    line: str, live: set[str], retired: set[str], external: set[str]
) -> set[str]:
    """一行里「引用了但已经不存在」的对象名 —— 五种形状,每种都要同行上下文佐证(第五种 = 代码常量)"""
    out: set[str] = _dead_code_consts(line)
    for m in _RE_MCP_FQN.finditer(line):
        if not m.group(1).startswith(_OWN_SERVER_PREFIX):
            continue  # 外部 server 注册在沙箱侧,本仓结构上看不见 ⇒ 跳过不当成不存在
        if line[m.end() : m.end() + 1] == "*":
            continue  # `query_*` 是通配写法不是具体工具
        if m.group(2) not in live:
            out.add(m.group(0))
    for m in _RE_JOB.finditer(line):
        name = m.group(1)
        if name in _STOPWORDS or line[m.end() : m.end() + 1] == ":":
            continue  # `job_soft_fail:xxx` 是告警键不是 job 名
        if name in _JOB_LOG_EVENTS or name in _src_job_symbols():
            continue  # 日志事件 / 作业函数 / 模块名 —— 活的(见 `_src_job_symbols`)
        if name not in live and name.removeprefix("job_") not in live:
            out.add(name)
    has_mcp = "MCP" in line or "mcp__" in line
    has_tbl = bool(_RE_TABLE_CTX.search(line))
    for m in _RE_BACKTICK.finditer(line):
        name = m.group(1)
        if name in live or name in external or name in _STOPWORDS:
            continue
        if (
            name in retired
            or has_mcp
            and name.startswith(_TOOL_PREFIXES)
            or has_tbl
            and _RE_TABLE_SUFFIX.search(name)
            and name not in _src_tokens()  # 表后缀是猜;代码里活着的字段名不当死表
        ):  # ← 机械派生的退役任务集,不是我手写的名单
            out.add(name)
    return out


def scan_file(
    path: Path, live: set[str], retired: set[str], external: set[str]
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    txt = _read(path)
    # 文件级降级横幅只在**头部**找 —— 正文里出现「非现状」多半是在说别的东西
    downgraded = bool(_FILE_DOWNGRADE.search(chr(10).join(txt.splitlines()[:40])))
    # 🔴 **条目级降级**(2026-08-31 补):最近一个标题若带删除线(`~~ISSUE-x~~` = 已结),
    #    该段落就是**历史记录**,里面提到已退役载体是它记的病本身,不是缺陷。
    #    不加这一条,`SYSTEM_ISSUES_BACKLOG` 的 200+ 条已结条目会长期贡献假红,
    #    而**一个永远 exit 1 的检查器 = 常态红 = 两周后没人看**(`DEC-196` 的死法)——
    #    那正是本工具给 `over_budget` 刻意不拉红的同一个理由。
    in_closed_section = False
    # 🔴 2026-10-26 · **多行条目的续行继承首行的历史 / 退役标注**:`SYSTEM_NOW` 一条「已随 DEC-218 退役的三个任务」
    #    的续行「更早随 v6 删除的:`dossier_pipeline` …」按单行判认不出是历史 ⇒ 报 unclear(首跑 2 条)。
    #    续行 = 缩进开头、且不是新条目(`- ` / `* ` / `1. ` / 表格行 / 标题)。
    item_lesson = False
    for lineno, line in enumerate(txt.splitlines(), start=1):
        if _RE_HEADING.match(line):
            in_closed_section = "~~" in line
        _st = line.lstrip()
        is_cont = (
            line[:1] in (" ", "\t")
            and bool(_st)
            and not _st.startswith(("- ", "* ", "|", "#"))
            and not re.match(r"\d+\. ", _st)
        )
        if not is_cont:
            item_lesson = bool(_RETIRED_MARK.search(line))
        refs = _dead_names_in_line(line, live, retired, external)
        if not refs:
            continue
        lesson = (
            downgraded
            or in_closed_section
            or bool(_RETIRED_MARK.search(line))
            or (is_cont and item_lesson)
        )
        imperative = bool(_IMPERATIVE.search(line))
        # 教训行一律放过;活指令行才算缺陷;两者都不像的算「待人裁」
        # 代码常量引用本身就是「这个值的真相在那里」的现状断言 ⇒ 非教训行一律算活指令(不看措辞)
        const_ref = any("." in r and r.split(".")[-1].isupper() for r in refs)
        kind = (
            "lesson_ref" if lesson else ("dead_ref" if imperative or const_ref else "unclear_ref")
        )
        hits.append(
            {
                "file": str(path.relative_to(ROOT)).replace("\\", "/"),
                "line": lineno,
                "kind": kind,
                "refs": sorted(refs),
                "text": line.strip()[:160],
            }
        )
    return hits


def _scan_stale_pending(
    path: Path, rel: str, closed: set[int]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """第五类扫描 → (命中, 三种跳过的计数)· 计数必须打印出来(如实报跳过数)"""
    hits: list[dict[str, Any]] = []
    sk = {"lesson": 0, "done": 0, "not_outlet": 0}
    in_closed_section = False
    for lineno, line in enumerate(_read(path).splitlines(), start=1):
        if _RE_HEADING.match(line):
            in_closed_section = "~~" in line
        for m in _RE_PW_REF.finditer(line):
            n = int(m.group(1))
            if n not in closed:
                continue
            near = line[max(0, m.start() - _PW_LESSON_WINDOW) : m.end() + _PW_LESSON_WINDOW]
            if in_closed_section or _RETIRED_MARK.search(near):
                sk["lesson"] += 1
                continue
            if _RE_PW_DONE.search(line):
                sk["done"] += 1
                continue
            pre, post = line[max(0, m.start() - 24) : m.start()], line[m.end() : m.end() + 20]
            if not (_RE_PW_OUTLET_BEFORE.search(pre) or _RE_PW_OUTLET_AFTER.search(post)):
                sk["not_outlet"] += 1
                continue
            hits.append({"file": rel, "line": lineno, "pw": n, "text": line.strip()[:150]})
    return hits, sk


_RE_CANT = re.compile(r"拿不到|无此能力|能力边界|不支持该|没有该接口|接口不存在|无法获取")
#: 同一批词**被引号或反引号包着** ⇒ 是在谈论这个词,不是在做这个断言
_RE_CANT_QUOTED = re.compile(
    r"[「『\"'`]\s*(拿不到|无此能力|能力边界|不支持该|没有该接口|接口不存在|无法获取)"
    r"|(拿不到|无此能力|能力边界|不支持该|没有该接口|接口不存在|无法获取)\s*[」』\"'`]"
)
#: 三要素各自的机器痕迹(**宽松匹配** —— 宁可漏报也不要假红:一个天天红的检查器等于没有)
_RE_EV_DATE = re.compile(r"20\d\d[-/年]\d{1,2}[-/月]\d{1,2}")
_RE_EV_PARAM = re.compile(r"`[^`]*\([^`]*\)`|参数|param|endpoint|接口名")
#: ③ 的三种合法形态(2026-09-08 首跑当场补齐两种 —— 判据认不出真证据 = 假红):
#:   · 供应商错码(iFinD `-4204` 这类)· HTTP 状态码(路透 `401 × 3/3`)
#:   · **结构性边界**:没有任何来源公开它(私募整体持仓)⇒ 错码在这类上**没有意义**,
#:     要的是「为什么结构上拿不到」那句话。硬要它给错码 = 逼人编一个。
_RE_EV_ERRCODE = re.compile(
    r"-\d{4}\b|错码|返回码|error_code|errorcode|状态码|\b[45]\d{2}\b"
    r"|不公开|不披露|不对外|无公开来源|结构上不存在|监管不要求"
    # 🔴 2026-09-09 补三种形态 —— 首次扩面到 src/ 时,判据把**带官方原文的真证据**判成了缺证据:
    #    iFinD 逐笔那条引的是官方 FAQ 原文「接口不支持逐笔数据…用 datafeed 产品」,
    #    这是最强的结构性边界证据,却因为没有「错码」二字而算缺。判据认不出真证据 = 假红(铁律 38④)。
    r"|结构性边界|结构上不供|官方\s*(FAQ|文档|原文|手册)"
    # 🔴 2026-09-09 补第五种:**异常类名**。`ProxyError` / `ConnectionError` / `RemoteDisconnected`
    #    是本项目最常见的错误证据形态,与「错码」「状态码」同级,而判据原先一个都不认 ——
    #    ⑩ 建成当天就误报了一条**正确写着「不下这个断言、因为那是 ProxyError 不是能力边界」**
    #    的注释(守卫把治这个病的文字本身判红 · 铁律 38④)。
    r"|[A-Z]\w*(Error|Exception|Timeout)\b"
)
#: 三要素窗口:结论行的前后各 N 行(证据通常紧跟在结论后面,不会隔很远)
_EV_WINDOW = 6


def _capability_claims() -> list[dict[str, Any]]:
    """「拿不到」类结论缺真调三要素的行(B2-4 · 2026-09-08)."""
    out: list[dict[str, Any]] = []
    for rel, _role, _res in META_FILES:
        p = ROOT / rel
        if not p.exists():
            continue
        lines = _read(p).splitlines()
        for i, ln in enumerate(lines):
            if not _RE_CANT.search(ln):
                continue
            if _RETIRED_MARK.search(ln):
                continue  # 教训/历史叙述里复述旧结论,不是新断言(同本文件既有豁免)
            # 🔴 **被引号/反引号包起来的是「在谈论这个词」,不是「在做这个断言」**
            #    —— 首跑 36 条里绝大多数是这一类:导航表格行「…口径陷阱 / 能力边界」、
            #    铁律 40.3「改一个结论前先 grep 这个结论自己(「零读方」「拿不到」…)」、
            #    以及记录「三条『拿不到』已被真调推翻」的教训段。
            #    把它们报出来 = 常态红 = 没有检查器(`DEC-196` 死法),而且**红的全是
            #    治这个病的那些文字本身**(铁律 38④ 的同型:守卫被自己的修复说明打中)。
            if _RE_CANT_QUOTED.search(ln):
                continue
            # 台账里的**处置归类行**(「【manual 出口】…数据源能力边界类,归周会批量裁」)
            # 说的是「这条欠账归哪个会处置」,不是「系统拿不到某个数」⇒ 不是断言。
            # 首跑 10 条全是同一句样板文,报它们只会把真信号淹掉。
            if "manual 出口" in ln or "归周会批量裁" in ln:
                continue
            win = chr(10).join(lines[max(0, i - _EV_WINDOW) : i + _EV_WINDOW + 1])
            missing = [
                name
                for name, rx in (
                    ("真调日期", _RE_EV_DATE),
                    ("确切参数", _RE_EV_PARAM),
                    ("错码原文", _RE_EV_ERRCODE),
                )
                if not rx.search(win)
            ]
            if missing:
                out.append(
                    {"file": rel, "line": i + 1, "missing": missing, "text": ln.strip()[:110]}
                )
    return out


# ── ⑩ B2-4 扩面 · **代码注释里的数据源能力断言**(2026-09-09 建)────────────────
#
# 🔴 **为什么必须扩**:2026-09-08 那批修复在 `fallback._UNSWITCHED_REASON` 里新写了一条
#    「iFinD 给的是当日累计聚合值 ⇒ 顶不了逐笔链」的**供应商级能力断言**,三要素一个没有;
#    而 ⑨ 只遍历 `META_FILES`(元文件)⇒ **结构上扫不到代码注释** ⇒ 它漏网,
#    直到次日用户追问才被真调推翻(iFinD 有 3 秒档成交流 + `dealDirection`,
#    真正的障碍是**粒度**不是「只有聚合」)。
#    🔑 **检查器的覆盖面比它要治的病窄** —— 而 `development.md` 铁律 40.1 早就写着
#    「推翻一条『拿不到』⇒ 必须同步**产它的模块注释 + 它的 MCP description**」,
#    也就是项目自己一直知道这类结论住在代码里,只是没有人去那里看。
#
# ⚠️ **不能把 ⑨ 的词表原样套到 src/** —— 实测 raw 112 / 去豁免 73 / **缺证据 71 条**,
#    而抽样几乎全是**运行时降级**(「ATR 拿不到走兜底」「融券拿不到返 None」「波动率拿不到取中间档」)。
#    那一族说的是「某个值这次没取到怎么办」,**不是**「这个源结构上没有这个能力」——
#    两者形状完全不同,混在一起报 ⇒ 常态红 ⇒ 等于没有检查器(`DEC-196` 死法)。
# ⇒ 判据收窄成**两个条件同时成立**:① 行内出现**具名数据源** ② 行内出现**能力否定**。
#    收窄后 21 条,抽查全部是真的数据源能力断言(其中一条是活化石:`get_lhb_detail`
#    的 MCP description 写着「Tushare/BaoStock 免费层不支持」,而 tushare 自 2026-06-05
#    已是 5000 积分付费档并解锁 `top_list`,同批已改写)。
#
#: 具名数据源(不含泛指的「数据源 / 上游」—— 那些多半是运行时降级的措辞)
_RE_VENDOR = re.compile(
    r"iFinD|ifind|mootdx|通达信|akshare|AKShare|tushare|Tushare|baostock|BaoStock"
    r"|问财|ths_\w+|东方财富|东财"
)
#: 能力否定(比 ⑨ 宽 —— 因为代码里说「给不出 / 顶不了 / 看不见」比说「拿不到」更常见,
#: 而 2026-09-08 漏网那条用的正是「不能让 X 顶这条链」这种 ⑨ 词表里没有的说法)
_RE_VENDOR_CANT = re.compile(
    r"拿不到|无此能力|能力边界|不支持|没有该接口|接口不存在|无法获取"
    r"|给不出|给不了|顶不了|看不见|只供|不供|结构上.{0,6}(取不到|返空|不供|没有)"
)

#: 运行时错误消息构造行(报「这次失败了」,不是「这个源没这个能力」)
_RE_RUNTIME_MSG = re.compile(r"root_cause\s*=|logger\.\w+\(|raise \w+Error\(")

#: 🔴 **存量基线 · 只许变短**(同 `_DUP_ISSUE_BASELINE` 的范式与理由)
#:   格式 `"相对路径::断言行前 40 个非空白字符"` —— 用内容而不是行号,行号会随无关编辑漂。
#:   · 命中不在基线里 ⇒ **新写的裸断言,红**
#:   · 基线里的条目已不再命中 ⇒ 有人补了证据或删了它 ⇒ **把这一行从基线删掉**(也红,
#:     否则基线会退化成只增不减的免死名单 —— `DEC-196` 的另一种死法)
#: 📍 首跑 2026-09-09 = **16 条**(raw 112 → 收窄 + 三条豁免后)。每条都是真的数据源能力断言,
#:    多数「有一半证据」(有日期有数字,缺确切参数或错码原文)—— 补齐即从本清单删行。
_SRC_CLAIM_BASELINE: frozenset[str] = (
    frozenset()
)  # 2026-09-10 `#513` 16 条逐条补齐三要素后清零 · 只许变短


def _norm_claim(rel: str, line: str) -> str:
    return f"{rel}::{''.join(line.split())[:40]}"


def _src_capability_claims() -> list[dict[str, Any]]:
    """代码注释里「具名数据源 + 能力否定」且缺真调三要素的行(⑩ · 2026-09-09)."""
    out: list[dict[str, Any]] = []
    for p in sorted((ROOT / "src").rglob("*.py")):
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        rel = p.relative_to(ROOT).as_posix()
        for i, ln in enumerate(lines):
            if not (_RE_VENDOR.search(ln) and _RE_VENDOR_CANT.search(ln)):
                continue
            # 与 ⑨ 同款的两条豁免:教训/历史叙述 · 引号内「在谈论这个词」
            if _RETIRED_MARK.search(ln) or _RE_CANT_QUOTED.search(ln):
                continue
            # 🔴 第三条豁免(⑩ 专有):**运行时错误消息不是设计结论**。
            #    `root_cause=f"akshare {func} 接口不存在(可能版本变更)"` 说的是「这次调用失败了」,
            #    不是「我们判定这个源没有这个能力」—— 它**永远不该被「清掉」**,
            #    放进「只许变短」的基线会让那条语义失效(基线里躺着一条永不消失的行)。
            if _RE_RUNTIME_MSG.search(ln):
                continue
            win = chr(10).join(lines[max(0, i - _EV_WINDOW) : i + _EV_WINDOW + 1])
            missing = [
                name
                for name, rx in (
                    ("真调日期", _RE_EV_DATE),
                    ("确切参数", _RE_EV_PARAM),
                    ("错码原文", _RE_EV_ERRCODE),
                )
                if not rx.search(win)
            ]
            if missing:
                out.append(
                    {
                        "file": rel,
                        "line": i + 1,
                        "missing": missing,
                        "text": ln.strip()[:110],
                        "key": _norm_claim(rel, ln),
                    }
                )
    return out


# ══════════════════════════════════════════════════════════════════════════════
# 第十二类 · 镜像对不一致(2026-10-14 · W2-3 · RETRO F5 · 铁律 40.2 的机器面)
# ══════════════════════════════════════════════════════════════════════════════
#
# 🔴 **它治什么**:40.2「已知镜像对」原是一张散文表 ——「同一事实写在 ≥2 处 · 改一处必改另一处」,
#    而**表只告诉你有哪些对,不会在你改一边时响**。F5 族(`docs/audits/RETRO-2026-10-14-incident-families.md` §1)
#    12 次同型:机器面抓得住「死引用」,抓不住「活着但说反」—— 两处都指向活对象,说的却是两个值。
#    ⇒ 把镜像对从散文改成**登记**(`config/mirror_pairs.yaml`):每条事实 → 各载体文件 + 一个机器可定位、
#    可取值的**锚**(正则捕获组 / python 常量 / 目录里的最大号);同一事实各载体锚值不等 ⇒ 红。
#
# 🔴 **三种红(不要混)**:
#    · `mismatch` 各载体锚值不等 —— 真漂移,两边原文都打印出来(附行号);
#    · `broken`   **锚失效** —— 文件没了 / 正则不再匹配 / 常量改名。**不许静默通过**:锚找不到 ≠ 一致,
#      它是「这一对已经没人守了」(判据一个字没错、分母少一项 · 铁律 47 D6);
#    · `listed_red` 只列不核的对,其载体文件已不存在(那一对连「列出来」的意义都没了)。
#
# 🔴 **只登记现在确实一致、且锚能机器定位的对**(登记即现查一遍)。现查不一致的**不硬登**:放 yaml 的
#    `pending:` 段(`registered: false`)—— 照样求值但**永不红**,只印「仍不一致 ⇒ 交总控」或「现已一致 ⇒ 转正」。
#    纯语义的对(「指标是否有效」「自检的健康状态」)也在 yaml 里列,标 `machine_check: false` + 一句为什么,
#    **让它可见而不假装被守**;已有别处机器面的标 `covered_by`(不重造 · 铁律 36.3)。
#
# ⚠️ **一条判据无法区分的情况(铁律 42.2 如实写)**:
#    ① **锚值一致 ≠ 语义一致** —— 两处都写「≤4」,可一处说的是「持仓」另一处说的是「仓位」,机器只比数不比义;
#       锚正则要写得紧(带前缀短语),宽了会把无关数字也收进来。
#    ② **没登记的事实它不知道** —— 它守的是 yaml 里的那几对,不是「系统里所有镜像」。新发现的镜像对 = 往 yaml 加一条。
#    ③ **同向漂移看不见** —— 所有载体一起改成同一个错值,它是绿的(对 py_const 载体可由代码常量兜住,纯文档对不行)。
#
# 载体:`_Fs` 读文件面带**内存覆盖层** —— 自测造「改坏一边」一律走覆盖层,不碰生产文件(铁律 38⑤-a)。
MIRROR_PAIRS_PATH = ROOT / "config" / "mirror_pairs.yaml"
_MIRROR_MODES = ("equal", "invariant")
_MIRROR_TAKES = ("first", "each", "count", "max")
_CN_DIGIT = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


class _Fs:
    """镜像对读文件面 · 可叠加内存覆盖层(`overlay[rel]=None` 表示「该文件不存在」)与额外路径(给 glob 用)."""

    def __init__(
        self,
        root: Path,
        overlay: Mapping[str, str | None] | None = None,
        extra: tuple[str, ...] = (),
    ) -> None:
        self.root = root
        self.overlay = dict(overlay or {})
        self.extra = tuple(extra)
        self._cache: dict[str, str | None] = {}

    def read(self, rel: str) -> str | None:
        if rel in self.overlay:
            return self.overlay[rel]
        if rel not in self._cache:
            p = self.root / rel
            self._cache[rel] = _read(p) if p.is_file() else None
        return self._cache[rel]

    def glob(self, pattern: str) -> list[str]:
        import fnmatch

        found = {
            p.relative_to(self.root).as_posix() for p in self.root.glob(pattern) if p.is_file()
        }
        found |= {e for e in self.extra if fnmatch.fnmatch(e, pattern)}
        return sorted(found)


def _canon(v: Any) -> Any:
    """值规范化:列表→元组 · 整数浮点→int · 浮点保留 6 位 —— 让 0.25*100 与 '25' 可比."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (list, tuple)):
        return tuple(_canon(x) for x in v)
    if isinstance(v, float):
        try:
            r = round(v, 6)
            return int(r) if r == int(r) else r
        except (OverflowError, ValueError):
            return v
    return v


def _mirror_norm(raw: str, norm: str) -> Any:
    """捕获文本 → 可比值。解析不了就原样返回(⇒ 会与别处不等 = mismatch,而不是抛错成 broken)."""
    s = (raw or "").strip()
    if norm == "cn_num" and s in _CN_DIGIT:
        return _CN_DIGIT[s]
    if norm in ("num", "cn_num"):
        t = s.replace(",", "").replace("_", "").replace("−", "-").replace("%", "").replace(" ", "")
        try:
            return _canon(float(t))
        except ValueError:
            return s
    return s


def _mirror_scope(text: str, c: dict[str, Any]) -> tuple[str, int] | None:
    """`head: true` = 首个 `## ` 标题之前 · `section: <标题正则>` = 该标题到下一个同级或更高级标题.

    返回 (区段文本, 区段在全文里的字符偏移);区段起点找不到 / 起点不是标题行 ⇒ None(⇒ 锚失效)."""
    if c.get("head"):
        m = re.search(r"^## ", text, re.M)
        return (text[: m.start()] if m else text), 0
    sec = c.get("section")
    if not sec:
        return text, 0
    m = re.search(sec, text, re.M)
    if not m:
        return None
    start = text.rfind("\n", 0, m.start()) + 1
    nl = text.find("\n", m.start())
    head = text[start : nl if nl != -1 else len(text)]
    hm = re.match(r"(#{1,6}) ", head)
    if not hm:
        return None
    level = len(hm.group(1))
    body_start = nl + 1 if nl != -1 else len(text)
    end_m = re.search(rf"^#{{1,{level}}} ", text[body_start:], re.M)
    end = body_start + end_m.start() if end_m else len(text)
    return text[start:end], start


def _mirror_fail(c: dict[str, Any], why: str) -> dict[str, Any]:
    return {"file": c.get("file") or c.get("glob"), "ok": False, "why": why, "value": None}


def _mirror_match_value(m: re.Match[str], groups: Any, norm: str) -> Any:
    """一个匹配 → 可比值:`group: any` = 第一个参与匹配的捕获组 · 列表 = 取多个组成元组."""
    if groups == "any":  # 多个备选分支各带一个捕获组
        return _mirror_norm(next((x for x in m.groups() if x is not None), ""), norm)
    if isinstance(groups, list):
        return tuple(_mirror_norm(m.group(g) or "", norm) for g in groups)
    return _mirror_norm(m.group(groups) or "", norm)


def _mirror_eval_regex(c: dict[str, Any], fs: _Fs) -> dict[str, Any]:
    text = fs.read(c["file"])
    if text is None:
        return _mirror_fail(c, "文件不存在")
    sc = _mirror_scope(text, c)
    if sc is None:
        return _mirror_fail(c, "区段起点找不到(section 未命中或不是标题行)")
    seg, off = sc
    try:
        rx = re.compile(c["regex"], re.M)
    except re.error as e:
        return _mirror_fail(c, f"正则非法:{e}")
    ms = list(rx.finditer(seg))
    take = c.get("take", "first")
    groups = c.get("group", 1 if rx.groups else 0)
    norm = c.get("norm", "str")

    def line_of(m: re.Match[str]) -> int:
        return text.count("\n", 0, off + m.start()) + 1

    def gval(m: re.Match[str]) -> Any:
        return _mirror_match_value(m, groups, norm)

    def base_for(m: re.Match[str] | None) -> dict[str, Any]:
        ln = line_of(m) if m else None
        snip = ""
        if m:  # 取命中处前后各一小段(长行里命中点常在行中后部 · 取行首看不见那句话)
            a, b = off + m.start(), off + m.end()
            snip = "…" + text[max(0, a - 36) : b + 44].replace("\n", " ⏎ ").strip()
        return {"file": c["file"], "ok": True, "line": ln, "text": snip}

    if take == "count":
        return {**base_for(ms[0] if ms else None), "value": len(ms), "hits": []}
    if not ms:
        if c.get("allow_empty"):
            return {**base_for(None), "value": (), "hits": []}
        return _mirror_fail(c, "正则无匹配(锚失效 · 这一处已经没人守了)")
    vals = [gval(m) for m in ms]
    hits = [(line_of(m), v) for m, v in zip(ms, vals, strict=True)][:8]
    mixed = len({repr(v) for v in vals}) > 1
    pick = 0
    if take == "each":
        value: Any = vals[0] if not mixed else ("混合", *sorted({repr(v) for v in vals}))
    elif take == "max":
        try:
            value = max(vals)
        except TypeError:
            return _mirror_fail(c, "take: max 需要可比的数值")
        pick = vals.index(value)  # 行号 / 原文指向取到最大值的那一处
    else:
        value = vals[0]
    return {**base_for(ms[pick]), "value": value, "hits": hits, "mixed": mixed and take == "each"}


def _py_assign_node(tree: ast.Module, name: str) -> ast.expr | None:
    node: ast.expr | None = None
    for n in tree.body:  # 最后一次赋值生效(与 python 语义一致 · 自测追加赋值造变异也靠这条)
        if (
            isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)
            or (
                isinstance(n, ast.AnnAssign)
                and isinstance(n.target, ast.Name)
                and n.target.id == name
                and n.value is not None
            )
        ):
            node = n.value
    return node


def _mirror_eval_py(c: dict[str, Any], fs: _Fs) -> dict[str, Any]:
    text = fs.read(c["file"])
    if text is None:
        return _mirror_fail(c, "文件不存在")
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return _mirror_fail(c, f"源文件语法错:{e.msg}")
    op = c.get("op", "value")
    names = list(c.get("names") or [c["py_const"]])
    nodes: list[ast.expr] = []
    for nm in names:
        nd = _py_assign_node(tree, nm)
        if nd is None:
            return _mirror_fail(c, f"常量 {nm} 找不到(改名了?锚失效)")
        nodes.append(nd)
    try:
        if op in ("len", "len_sum"):
            total = 0
            for nd in nodes:
                if isinstance(nd, (ast.Tuple, ast.List, ast.Set)):
                    total += len(nd.elts)
                elif isinstance(nd, ast.Dict):
                    total += len(nd.keys)
                else:
                    total += len(ast.literal_eval(nd))
            val: Any = total
        else:
            val = ast.literal_eval(nodes[0])
            if c.get("keys"):
                val = [val[k] for k in c["keys"]]
            scale = c.get("scale")
            if scale is not None:
                val = [x * scale for x in val] if isinstance(val, list) else val * scale
            if c.get("abs"):
                val = [abs(x) for x in val] if isinstance(val, list) else abs(val)
    except (ValueError, TypeError, KeyError) as e:
        return _mirror_fail(c, f"常量不是可比的字面量:{type(e).__name__}: {e}")
    return {
        "file": c["file"],
        "ok": True,
        "value": _canon(val),
        "line": nodes[0].lineno,
        "text": text.split("\n")[nodes[0].lineno - 1].strip()[:90],
        "hits": [],
    }


def _mirror_eval_glob_max(c: dict[str, Any], fs: _Fs) -> dict[str, Any]:
    try:
        rx = re.compile(c["regex"])
    except re.error as e:
        return _mirror_fail(c, f"正则非法:{e}")
    nums = [int(m.group(1)) for f in fs.glob(c["glob"]) if (m := rx.search(f))]
    if not nums:
        return _mirror_fail(c, "glob 下没有匹配的文件(锚失效)")
    return {
        "file": c["glob"],
        "ok": True,
        "value": max(nums),
        "line": None,
        "text": f"{len(nums)} 个文件 · 最大号 {max(nums)}",
        "hits": [],
    }


def _mirror_kind(c: dict[str, Any]) -> str | None:
    """载体的锚种类 —— 恰好一种才算有效:py_const / glob(取目录里的最大号)/ regex(捕获组)."""
    ks = [
        k
        for k, present in (
            ("py_const", "py_const" in c),
            ("glob", "glob" in c),
            ("regex", "regex" in c and "glob" not in c),
        )
        if present
    ]
    return ks[0] if len(ks) == 1 else None


def _mirror_eval_carrier(c: dict[str, Any], fs: _Fs) -> dict[str, Any]:
    kind = _mirror_kind(c)
    if kind == "regex":
        return _mirror_eval_regex(c, fs)
    if kind == "py_const":
        return _mirror_eval_py(c, fs)
    if kind == "glob":
        return _mirror_eval_glob_max(c, fs)
    return _mirror_fail(c, "载体的锚须恰为 regex / py_const / glob 之一")


def _mirror_eval_pair(pair: dict[str, Any], fs: _Fs) -> dict[str, Any]:
    """求一个**机器核**对的判决 · status ∈ ok / mismatch / broken."""
    mode = pair.get("compare", "equal")
    carriers = list(pair.get("carriers") or [])
    res = [{**_mirror_eval_carrier(c, fs), "_c": c} for c in carriers]
    out: dict[str, Any] = {
        "id": pair["id"],
        "fact": pair.get("fact", ""),
        "compare": mode,
        "registered": pair.get("registered", True),
        "carriers": [{k: v for k, v in r.items() if k != "_c"} for r in res],
        "status": "ok",
        "detail": "",
    }
    broken = [r for r in res if not r["ok"]]
    if broken:
        out["status"] = "broken"
        out["detail"] = "锚失效:" + "; ".join(f"{r['file']} — {r['why']}" for r in broken)
        return out
    if mode == "equal":
        groups: dict[str, list[str]] = {}
        for r in res:
            groups.setdefault(repr(r["value"]), []).append(f"{r['file']}:{r['line'] or '-'}")
        if len(groups) > 1:
            out["status"] = "mismatch"
            out["detail"] = " ≠ ".join(
                f"{k} ← {', '.join(v)}"
                for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))
            )
    else:  # invariant:每个载体各自满足自己的 expect / expect_min / expect_max
        bad = []
        for r in res:
            c = r["_c"]
            v = r["value"]
            if "expect" in c and _canon(v) != _canon(c["expect"]):
                bad.append(f"{r['file']}={v!r} 应为 {c['expect']!r}")
            if "expect_min" in c and not (isinstance(v, (int, float)) and v >= c["expect_min"]):
                bad.append(f"{r['file']}={v!r} 应 ≥ {c['expect_min']}")
            if "expect_max" in c and not (isinstance(v, (int, float)) and v <= c["expect_max"]):
                bad.append(f"{r['file']}={v!r} 应 ≤ {c['expect_max']}")
        if bad:
            out["status"] = "mismatch"
            out["detail"] = "; ".join(bad)
    return out


def _mirror_validate(reg: Any) -> list[str]:
    """登记格式自检 —— 登记坏了(空 / 重号 / 缺字段)⇒ 红,而不是静默少查."""
    if not isinstance(reg, dict) or not isinstance(reg.get("pairs"), list) or not reg["pairs"]:
        return ["`pairs:` 为空或缺失 —— 一个什么都不检的检查器 = 假绿"]
    problems: list[str] = []
    seen: set[str] = set()
    for i, p in enumerate(reg["pairs"]):
        pid = p.get("id") if isinstance(p, dict) else None
        tag = f"pairs[{i}]({pid})"
        if not isinstance(p, dict) or not pid or not p.get("fact"):
            problems.append(f"{tag}: 缺 id / fact")
            continue
        if pid in seen:
            problems.append(f"{tag}: id 重复")
        seen.add(pid)
        carriers = p.get("carriers")
        if not isinstance(carriers, list) or not carriers:
            problems.append(f"{tag}: 缺 carriers")
            continue
        if p.get("machine_check") is False:
            if not p.get("why_not"):
                problems.append(f"{tag}: machine_check: false 必须写 why_not(为什么机器核不了)")
            for c in carriers:
                if not isinstance(c, dict) or not c.get("file"):
                    problems.append(f"{tag}: 只列不核的载体也要写 file")
            continue
        mode = p.get("compare", "equal")
        if mode not in _MIRROR_MODES:
            problems.append(f"{tag}: compare 只认 {_MIRROR_MODES}")
            continue
        if mode == "equal" and len(carriers) < 2:
            problems.append(f"{tag}: equal 至少 2 个载体(单载体没有「镜像」可比)")
        for c in carriers:
            if _mirror_kind(c) is None:
                problems.append(
                    f"{tag}: 载体 {c.get('file') or c.get('glob')} 的锚须恰为 regex / py_const / glob 之一"
                )
            if c.get("take", "first") not in _MIRROR_TAKES:
                problems.append(f"{tag}: take 只认 {_MIRROR_TAKES}")
            if mode == "invariant" and not any(
                k in c for k in ("expect", "expect_min", "expect_max")
            ):
                problems.append(f"{tag}: invariant 的每个载体须写 expect / expect_min / expect_max")
            if "glob" in c and not c.get("probe"):
                problems.append(f"{tag}: glob 载体须写 probe(自测造变异用的合成路径)")
            if c.get("take") == "count" and c.get("expect") == 0 and not c.get("probe"):
                problems.append(
                    f"{tag}: expect: 0 的 count 载体须写 probe(自测造变异要追加的合成行)"
                )
    for i, p in enumerate(reg.get("pending") or []):
        if not isinstance(p, dict) or not p.get("id") or p.get("registered") is not False:
            problems.append(f"pending[{i}]: 须有 id 且 registered: false")
    return problems


def _mirror_load(path: Path | None = None) -> dict[str, Any]:
    p = path or MIRROR_PAIRS_PATH
    try:
        import yaml
    except ImportError as e:  # pragma: no cover - 环境缺 PyYAML
        raise ValueError(f"PyYAML 不可用:{e}") from e
    if not p.is_file():
        raise ValueError(f"{p.name} 不存在 —— 镜像对登记没了 = 40.2 退回散文表")
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001 — yaml 解析错误种类多,统一报
        raise ValueError(f"{p.name} 解析失败:{type(e).__name__}: {e}") from e
    return dict(data) if isinstance(data, dict) else {}


def _mirror_pairs_check(
    registry: dict[str, Any] | None = None, fs: _Fs | None = None
) -> dict[str, Any]:
    """镜像对总判决 —— 主跑与自测走同一个出口(registry / fs 可注入)· 永不抛错(抛了就是 `error`)."""
    out: dict[str, Any] = {
        "error": None,
        "problems": [],
        "checked": [],
        "red": [],
        "listed": [],
        "listed_red": [],
        "pending": [],
    }
    try:
        reg = registry if registry is not None else _mirror_load()
        out["problems"] = _mirror_validate(reg)
        if out["problems"]:
            return out
        fs = fs or _Fs(ROOT)
        for p in reg["pairs"]:
            if p.get("machine_check") is False:
                miss = [
                    c["file"]
                    for c in p["carriers"]
                    if not str(c["file"]).endswith("/") and fs.read(c["file"]) is None
                ]
                row = {
                    "id": p["id"],
                    "fact": p["fact"],
                    "covered_by": p.get("covered_by"),
                    "why_not": p.get("why_not"),
                    "missing": miss,
                }
                out["listed"].append(row)
                if miss:
                    out["listed_red"].append(row)
                continue
            v = _mirror_eval_pair(p, fs)
            out["checked"].append(v)
            if v["status"] != "ok":
                out["red"].append(v)
        for p in reg.get("pending") or []:
            out["pending"].append(_mirror_eval_pair({**p, "registered": False}, fs))
    except Exception as e:  # noqa: BLE001 — 绝不让镜像对检查拖垮 run()(收尾 hook 也调它)
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def _tweak_char(ch: str) -> str:
    """变异用:换掉一个字符但保持字符类 —— 数字 +1(9→0)· 中文数字换下一个 · 其它换成 Z."""
    if ch.isdigit():
        return str((int(ch) + 1) % 10)
    cn = "一二三四五六七八九十"
    if ch in cn:
        return cn[(cn.index(ch) + 1) % len(cn)]
    if (
        ch == "两"
    ):  # `_CN_DIGIT` 认「两」= 2,变异也得认(否则换成 Z 把锚弄断 · 2026-11-26「硬拦两类」那一对)
        return "三"
    return "Z" if ch != "Z" else "Y"


def _mirror_mutation(
    c: dict[str, Any], fs: _Fs
) -> tuple[Mapping[str, str | None], tuple[str, ...]] | None:
    """给一个载体造「改坏这一边」的变异 → (覆盖层, 额外路径);造不出返 None(自测会把它判 FAIL)."""
    rel = str(c.get("file") or "")
    if _mirror_kind(c) == "glob":
        return {}, (c["probe"],)
    text = fs.read(rel) if rel else None
    if text is None:
        return None
    if _mirror_kind(c) == "py_const":
        ev = _mirror_eval_py(c, fs)
        if not ev["ok"]:
            return None
        name = (c.get("names") or [c["py_const"]])[0]
        if c.get("op") in ("len", "len_sum"):
            n = int(ev["value"]) + 1
            lit = repr(tuple(range(n)))
        else:
            tree = ast.parse(text)
            nd = _py_assign_node(tree, name)
            raw = ast.literal_eval(nd) if nd is not None else None
            if c.get("keys") and isinstance(raw, dict):
                raw = dict(raw)
                raw[c["keys"][0]] = raw[c["keys"][0]] + 9
                lit = repr(raw)
            elif isinstance(raw, (int, float)):
                lit = repr(raw + 9)
            else:
                return None
        return {rel: text + f"\n{name} = {lit}\n"}, ()
    sc = _mirror_scope(text, c)
    if sc is None:
        return None
    seg, off = sc
    rx = re.compile(c["regex"], re.M)
    ms = list(rx.finditer(seg))
    if c.get("take") == "count":
        if ms:  # 删掉全部匹配 ⇒ 计数归零(expect_min 类指针载体)
            new = text
            for m in reversed(ms):
                new = new[: off + m.start()] + new[off + m.end() :]
            return {rel: new}, ()
        end = off + len(seg)  # expect: 0 类 ⇒ 在区段末尾追加合成行(区段外追加不会被这个载体看见)
        return {rel: text[:end] + "\n" + str(c["probe"]) + "\n" + text[end:]}, ()
    if not ms:
        return None
    # 🔴 只改**一处匹配的捕获组的最后一个字符**(数字 +1 / 中文数字换下一个 / 其它换成 Z):
    #    保持长度与字符类 ⇒ 正则**仍然匹配**,只是值变了 —— 才测得到 mismatch 路径,而不是把锚弄断成 broken。
    #    (首版是「捕获组末尾追加 9」:定宽的 `\d{4}-\d{2}-\d{2}` 照样只捕获原值 ⇒ 变异无效、3 个载体漏扫 · 铁律 38⑤)
    g = c.get("group", 1 if rx.groups else 0)
    norm = c.get("norm", "str")
    vals = [_mirror_match_value(m, g, norm) for m in ms]
    pick = 0
    if c.get("take") == "max":
        with contextlib.suppress(TypeError):
            pick = vals.index(max(vals))  # max 取值的载体要改**取到最大值的那一处**
    m = ms[pick]
    if g == "any":
        gi = next((i + 1 for i, x in enumerate(m.groups()) if x is not None), 0)
    else:
        gi = g[0] if isinstance(g, list) else g
    end = off + m.end(gi)
    if m.end(gi) <= m.start(gi):
        return None
    if c.get("take") == "max":
        # 🔴 2026-10-20:取最大值的载体,末位 +1 遇到 9 会绕回 0(299 → 290)⇒ 值变小,别处同值的匹配仍是最大 ⇒ 变异空转
        #    (DEC-299 落档当天 ⑫k latest_dec_number 判 FAIL)⇒ 把**最左边不是 9 的那一位** +1(299 → 399)· 长度与字符类不变
        s0 = off + m.start(gi)
        cap = text[s0:end]
        i = next((k for k, ch in enumerate(cap) if ch.isdigit() and ch != "9"), None)
        if cap.isdigit() and i is not None:
            return {rel: text[:s0] + cap[:i] + str(int(cap[i]) + 1) + cap[i + 1 :] + text[end:]}, ()
    return {rel: text[: end - 1] + _tweak_char(text[end - 1]) + text[end:]}, ()


def _mirror_selftest() -> bool:
    """⑫ 镜像对:合成正反例 + **对真实登记逐载体造变异** —— 全部走 `_mirror_pairs_check` 同一出口."""
    ok = True

    def fail(msg: str) -> None:
        nonlocal ok
        print(f"[FAIL] {msg}")
        ok = False

    ghost = Path("/__selftest_no_such_root__")

    def chk(
        pairs: list[dict[str, Any]],
        ov: Mapping[str, str | None],
        extra: tuple[str, ...] = (),
        pending: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        reg: dict[str, Any] = {"pairs": pairs}
        if pending is not None:
            reg["pending"] = pending
        return _mirror_pairs_check(reg, _Fs(ghost, ov, extra))

    rx_a = {"file": "a.md", "regex": r"持仓 ≤(\d+)", "norm": "num"}
    rx_b = {"file": "b.md", "regex": r"持仓 ≤(\d+)", "norm": "num"}
    pair = {
        "id": "t",
        "fact": "t",
        "machine_check": True,
        "compare": "equal",
        "carriers": [rx_a, rx_b],
    }
    good = {"a.md": "同时持仓 ≤4 只\n", "b.md": "持仓 ≤4\n"}

    # ⑫a 一致 ⇒ 不红(且确实核了 1 对 —— 不是「什么都没核」)
    r = chk([pair], good)
    if r["red"] or len(r["checked"]) != 1 or r["error"] or r["problems"]:
        fail(f"⑫a 一致的对被判红 / 没被核 ⇒ 会把正常写法报成缺陷 —— {r}")
    # ⑫b 改坏一边 ⇒ 必红 mismatch,且两边值与行号都在 detail 里(附原文是交总控的前提)
    r = chk([pair], {**good, "b.md": "持仓 ≤5\n"})
    if (
        not r["red"]
        or r["red"][0]["status"] != "mismatch"
        or "4 ← a.md:1" not in r["red"][0]["detail"]
    ):
        fail(f"⑫b 一边被改坏没变红(或 detail 不带两边值)⇒ 这一类是摆设 —— {r['red']}")
    # ⑫c 锚找不到 ⇒ 必红 broken(锚失效),不得静默通过
    r = chk([pair], {**good, "b.md": "文案被改写,不再含锚\n"})
    if not r["red"] or r["red"][0]["status"] != "broken" or "锚失效" not in r["red"][0]["detail"]:
        fail(f"⑫c 锚找不到却没报「锚失效」⇒ 改写一句话就能让整对静默失守 —— {r['red']}")
    r = chk([pair], {**good, "b.md": None})
    if not r["red"] or r["red"][0]["status"] != "broken":
        fail("⑫c2 载体文件不存在却没报 broken")
    # ⑫d 同文件内 take:each 前后矛盾 ⇒ mismatch
    each = {"file": "a.md", "regex": r"持仓 ≤(\d+)", "norm": "num", "take": "each"}
    r = chk(
        [{**pair, "carriers": [each, rx_b]}],
        {"a.md": "持仓 ≤4\n又写持仓 ≤5\n", "b.md": "持仓 ≤4\n"},
    )
    if not r["red"] or r["red"][0]["status"] != "mismatch":
        fail(f"⑫d 同一文件内两处写了不同的值却没红(take: first 会只看第一处)—— {r['red']}")
    # ⑫e 归一:中文数字 / 千分位与数字写法等价(否则「五道」vs 5 永远红 = 常态红)
    norm_cn = {
        "id": "n1",
        "fact": "n1",
        "machine_check": True,
        "compare": "equal",
        "carriers": [
            {"file": "a.md", "regex": r"闸只有(.)道", "norm": "cn_num"},
            {"file": "b.md", "regex": r"闸门数 (\d+)", "norm": "cn_num"},
        ],
    }
    norm_num = {
        "id": "n2",
        "fact": "n2",
        "machine_check": True,
        "compare": "equal",
        "carriers": [
            {"file": "c.md", "regex": r"兜底 ([\d,]+) 字", "norm": "num"},
            {"file": "d.md", "regex": r"AUDIT = (\d+)", "norm": "num"},
        ],
    }
    r = chk(
        [norm_cn, norm_num],
        {"a.md": "闸只有五道", "b.md": "闸门数 5", "c.md": "兜底 5,000 字", "d.md": "AUDIT = 5000"},
    )
    if r["red"]:
        fail(f"⑫e 中文数字 / 千分位被判不等 ⇒ 判据会天天红 —— {r['red']}")
    r = chk([norm_cn], {"a.md": "闸只有六道", "b.md": "闸门数 5"})
    if not r["red"]:
        fail("⑫e2 「六道」vs 5 没红 ⇒ 中文数字归一把差异吞了")
    # ⑫f 区段:同一正则在区段内才算 · 区段起点找不到 ⇒ broken · head 只看首个 `## ` 之前
    sec_txt = "## 1 · 甲\n持仓 ≤9\n## 2 · 乙\n持仓 ≤4\n"
    sec = {"file": "a.md", "regex": r"持仓 ≤(\d+)", "norm": "num", "section": r"^## 2 · "}
    r = chk([{**pair, "carriers": [sec, rx_b]}], {"a.md": sec_txt, "b.md": "持仓 ≤4\n"})
    if r["red"]:
        fail(f"⑫f1 区段限定没生效(把区段外的 ≤9 也收进来了)—— {r['red']}")
    r = chk(
        [{**pair, "carriers": [{**sec, "section": r"^## 7 · "}, rx_b]}],
        {"a.md": sec_txt, "b.md": "持仓 ≤4\n"},
    )
    if not r["red"] or r["red"][0]["status"] != "broken":
        fail("⑫f2 区段起点找不到却没报 broken")
    head = {"file": "a.md", "regex": r"持仓 ≤(\d+)", "norm": "num", "head": True}
    r = chk(
        [{**pair, "carriers": [head, rx_b]}],
        {"a.md": "持仓 ≤4\n## 1 · 甲\n持仓 ≤9\n", "b.md": "持仓 ≤4\n"},
    )
    if r["red"]:
        fail(f"⑫f3 head 没把范围限在首个 `## ` 之前 —— {r['red']}")
    # ⑫g python 常量:Assign / AnnAssign / dict+keys+scale / len_sum;改坏源码一边 ⇒ mismatch
    src = (
        "MAX_N = 4\nWIN: int = 10\nCAP = {'a': 1.0, 'b': 0.7}\n"
        "L1 = (object(), object())\nL2 = (object(),)\nSTOP = -0.05\n"
    )
    doc = "持仓 ≤4 窗 10 档 100/70 信号 3 停 5%\n"

    def pyc(extra_c: dict[str, Any], rx: str) -> list[dict[str, Any]]:
        return [
            {
                "id": "p",
                "fact": "p",
                "machine_check": True,
                "compare": "equal",
                "carriers": [
                    {"file": "s.py", **extra_c},
                    {"file": "d.md", "regex": rx, "norm": "num"},
                ],
            }
        ]

    cases: list[tuple[str, dict[str, Any], str]] = [
        ("Assign", {"py_const": "MAX_N"}, r"持仓 ≤(\d+)"),
        ("AnnAssign", {"py_const": "WIN"}, r"窗 (\d+)"),
        ("len_sum", {"py_const": "L1", "names": ["L1", "L2"], "op": "len_sum"}, r"信号 (\d+)"),
        ("abs+scale", {"py_const": "STOP", "scale": 100, "abs": True}, r"停 (\d+)%"),
    ]
    for label, cc, rx in cases:
        if chk(pyc(cc, rx), {"s.py": src, "d.md": doc})["red"]:
            fail(f"⑫g {label} 一致却判红")
    r = chk(
        [
            {
                "id": "p",
                "fact": "p",
                "machine_check": True,
                "compare": "equal",
                "carriers": [
                    {"file": "s.py", "py_const": "CAP", "keys": ["a", "b"], "scale": 100},
                    {"file": "d.md", "regex": r"档 (\d+)/(\d+)", "group": [1, 2], "norm": "num"},
                ],
            }
        ],
        {"s.py": src, "d.md": doc},
    )
    if r["red"]:
        fail(f"⑫g dict+keys 一致却判红 —— {r['red']}")
    for label, cc, rx in cases:
        bad_src = src.replace("MAX_N = 4", "MAX_N = 5").replace("WIN: int = 10", "WIN: int = 11")
        bad_src = bad_src.replace("L2 = (object(),)", "L2 = (object(), object())").replace(
            "-0.05", "-0.06"
        )
        if not chk(pyc(cc, rx), {"s.py": bad_src, "d.md": doc})["red"]:
            fail(f"⑫g2 {label}:代码常量被改坏而文档没动,却没变红 ⇒ 代码↔文档那一边是摆设")
    r = chk(pyc({"py_const": "NO_SUCH"}, r"持仓 ≤(\d+)"), {"s.py": src, "d.md": doc})
    if not r["red"] or r["red"][0]["status"] != "broken":
        fail("⑫g3 常量改名(找不到)没报 broken(锚失效)")
    # ⑫h invariant:count == 0 / expect_min 指针;glob_max
    inv = {
        "id": "i",
        "fact": "i",
        "machine_check": True,
        "compare": "invariant",
        "carriers": [
            {
                "file": "live.md",
                "regex": r"^#+ .*~~ISSUE-",
                "take": "count",
                "expect": 0,
                "probe": "## ~~ISSUE-1~~ x",
            },
            {"file": "ptr.md", "regex": r"MAP-CARRIER", "take": "count", "expect_min": 1},
        ],
    }
    okov = {"live.md": "## ISSUE-2 活条目\n", "ptr.md": "见 MAP-CARRIER §3\n"}
    if chk([inv], okov)["red"]:
        fail("⑫h1 invariant 满足却判红")
    if not chk([inv], {**okov, "live.md": okov["live.md"] + "## ~~ISSUE-9~~ 已修\n"})["red"]:
        fail("⑫h2 活台账里出现划线条目却没红 ⇒ 「结了就外迁」那条不变量是摆设")
    if not chk([inv], {**okov, "ptr.md": "指针被删了\n"})["red"]:
        fail("⑫h3 指针被删却没红(expect_min)")
    gl = {
        "id": "g",
        "fact": "g",
        "machine_check": True,
        "compare": "equal",
        "carriers": [
            {"glob": "dec/DEC-*.md", "regex": r"DEC-(\d+)", "probe": "dec/DEC-999-x.md"},
            {"file": "top.md", "regex": r"DEC-(\d+)", "norm": "num", "take": "max"},
        ],
    }
    if chk([gl], {"top.md": "最新 DEC-7 与 DEC-3"}, extra=("dec/DEC-7-a.md", "dec/DEC-3-b.md"))[
        "red"
    ]:
        fail("⑫h4 glob_max 一致却判红")
    if not chk([gl], {"top.md": "最新 DEC-7 与 DEC-3"}, extra=("dec/DEC-7-a.md", "dec/DEC-8-b.md"))[
        "red"
    ]:
        fail("⑫h5 目录里多了更新的 DEC 而顶部没更新,却没变红")
    # ⑫i 只列不核:载体在 ⇒ 不红 · 载体没了 ⇒ listed_red;pending:不一致也**不红**但如实报状态
    lst = {
        "id": "l",
        "fact": "l",
        "machine_check": False,
        "why_not": "纯语义",
        "carriers": [{"file": "x.md"}],
    }
    r = chk([pair, lst], {**good, "x.md": "在"})
    if r["red"] or r["listed_red"] or len(r["listed"]) != 1 or len(r["checked"]) != 1:
        fail(f"⑫i1 只列不核的对被当成机器核 / 误红 —— {r}")
    r = chk([pair, lst], {**good, "x.md": None})
    if len(r["listed_red"]) != 1:
        fail("⑫i2 只列不核的对载体文件没了却没报")
    pend = {
        "id": "pd",
        "fact": "pd",
        "registered": False,
        "machine_check": True,
        "compare": "equal",
        "carriers": [rx_a, rx_b],
    }
    r = chk([pair], {**good, "b.md": "持仓 ≤5\n"}, pending=[pend])
    if len(r["pending"]) != 1 or r["pending"][0]["status"] != "mismatch" or len(r["red"]) != 1:
        fail(f"⑫i3 pending 的不一致应如实报 mismatch 但不并入 red(red 只许是 pairs 里的)—— {r}")
    # ⑫j 登记自身坏了 ⇒ 红,不是静默少查
    for label, reg in (
        ("空 pairs", {"pairs": []}),
        ("缺 pairs", {}),
        ("id 重复", {"pairs": [pair, pair]}),
        ("equal 单载体", {"pairs": [{**pair, "id": "s", "carriers": [rx_a]}]}),
        ("未知 compare", {"pairs": [{**pair, "id": "u", "compare": "zzz"}]}),
        (
            "false 无 why_not",
            {
                "pairs": [
                    {"id": "w", "fact": "w", "machine_check": False, "carriers": [{"file": "x"}]}
                ]
            },
        ),
        ("glob 无 probe", {"pairs": [{**gl, "carriers": [{"glob": "d/*", "regex": "x"}, rx_a]}]}),
    ):
        if not _mirror_pairs_check(reg, _Fs(ghost, good))["problems"]:
            fail(f"⑫j 登记格式错「{label}」没被报 ⇒ 登记坏了也能返绿")
    # ⑫k 🔴 对**真实登记**逐载体造变异:基线绿的对,改坏任何一个载体 ⇒ 这一对必须变红
    try:
        real_reg = _mirror_load()
    except ValueError as e:
        fail(f"⑫k 读不到真实登记 —— {e}")
        return ok
    real = _Fs(ROOT)
    base = _mirror_pairs_check(real_reg, real)
    if base["problems"] or base["error"]:
        fail(f"⑫k 真实登记本身有格式问题 / 报错 —— {base['problems'] or base['error']}")
        return ok
    base_red = {v["id"] for v in base["red"]}
    swept = 0
    for p in real_reg["pairs"]:
        if p.get("machine_check") is False or p["id"] in base_red:
            continue  # 基线就红的对,变异后「红」说明不了判据抓得住 ⇒ 不计入(主跑会如实报它红)
        for c in p["carriers"]:
            mut = _mirror_mutation(c, real)
            if mut is None:
                fail(f"⑫k {p['id']} / {c.get('file') or c.get('glob')}:造不出变异(锚本身已失效?)")
                continue
            ov, extra = mut
            mfs = _Fs(ROOT, ov, extra)
            tag = f"⑫k {p['id']} / {c.get('file') or c.get('glob')}"
            before = _mirror_eval_carrier(c, real)
            after = _mirror_eval_carrier(c, mfs)
            if not after["ok"]:
                fail(f"{tag}:变异把锚弄断了(应只改值 · 否则测的是 broken 路径,不是 mismatch)")
                continue
            if _canon(after["value"]) == _canon(before["value"]):
                fail(f"{tag}:变异没有改动这一载体的取值 ⇒ 这次扫描对它是空转")
                continue
            v = _mirror_eval_pair(p, mfs)
            swept += 1
            if v["status"] == "ok":
                fail(f"{tag}:改坏这一边,这一对仍判绿 ⇒ 锚没锁住它")
    if swept == 0:
        fail("⑫k 一个载体都没扫到 ⇒ 变异扫描是空转(假绿)")
    elif ok:
        print(f"[ok] ⑫k 对真实登记扫了 {swept} 个载体的变异,每一个都把所在的对变红")
    return ok


def _mirror_evidence(v: dict[str, Any]) -> list[str]:
    """一对不一致的**两边原文**(带行号)—— equal 只印与多数不同的载体 + 一条多数写法作参照;invariant 印命中行."""
    out: list[str] = []
    if v["status"] != "mismatch":
        return out
    if v["compare"] == "equal":
        tally = Counter(repr(c.get("value")) for c in v["carriers"])
        major = tally.most_common(1)[0][0]
        shown_major = False
        for c in v["carriers"]:
            is_major = repr(c.get("value")) == major
            if is_major and shown_major:
                continue
            shown_major = shown_major or is_major
            tag = "多数写法" if is_major else "与多数不同"
            out.append(f"      · [{tag}] {c['file']}:{c.get('line') or '-'}  {c.get('text', '')}")
    else:
        for c in v["carriers"]:
            if c.get("line"):
                out.append(f"      · {c['file']}:{c['line']}  {c.get('text', '')}")
    return out


def _mirror_report(m: dict[str, Any], *, verbose: bool = False) -> list[str]:
    """镜像对输出段 · 红的永远印 · 绿的只在 verbose 逐对印(每对一行 · 值与载体数)."""
    n_ok = len(m["checked"]) - len(m["red"])
    lines = [
        "\n— ⑫ 镜像对不一致(`config/mirror_pairs.yaml` · 铁律 40.2 机器面 · RETRO F5 · 红)—",
        f"   机器核 {len(m['checked'])} 对(🔴 {len(m['red'])} · 绿 {n_ok})· "
        f"只列不核 {len(m['listed'])} 对(其中别处已有机器面 {sum(1 for x in m['listed'] if x['covered_by'])})· "
        f"待登记 {len(m['pending'])} 条(现查不一致 / 待转正 · 不红)",
    ]
    if m["error"]:
        lines.append(f"   🔴 镜像对检查自身出错 ⇒ **不等于「没有漂移」**:{m['error']}")
    for pr in m["problems"]:
        lines.append(f"   🔴 登记格式错:{pr}")
    for v in m["red"]:
        tag = "锚失效" if v["status"] == "broken" else "不一致"
        lines.append(f"   🔴 {v['id']} {tag} —— {v['fact']}\n      {v['detail']}")
        lines.extend(_mirror_evidence(v))
    for x in m["listed_red"]:
        lines.append(f"   🔴 {x['id']} 只列不核的对,载体文件不存在:{x['missing']}")
    for v in m["pending"]:
        if v["status"] == "ok":
            lines.append(
                f"   🟢 待登记 {v['id']} **现已一致** ⇒ 把它从 `pending:` 挪进 `pairs:`(registered 去掉)"
            )
        else:
            what = "锚失效" if v["status"] == "broken" else "不一致"
            lines.append(f"   ⚪ 待登记 {v['id']} 现仍{what}(交总控 · 不红)—— {v['fact']}")
            lines.extend(_mirror_evidence(v))
    if verbose:
        for v in m["checked"]:
            if v["status"] == "ok":
                val = v["carriers"][0].get("value")
                lines.append(f"   ✓ {v['id']} = {val!r} ×{len(v['carriers'])} 载体 —— {v['fact']}")
        for x in m["listed"]:
            by = f"别处已有机器面:{x['covered_by']}" if x["covered_by"] else "无机器面"
            lines.append(f"   ○ {x['id']}({by})—— {x['why_not']}")
    return lines


def run(scan_refs: bool = True) -> dict[str, Any]:
    if not META_FILES:  # 反向自测 ③:空注册表 = 什么都不检 = 假绿
        raise SystemExit("[FATAL] META_FILES 为空 —— 一个什么都不检的检查器等于没有检查器")

    sizes: list[dict[str, Any]] = []
    missing: list[str] = []
    baseline = _load_baseline()
    for rel, role, resident in META_FILES:
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            continue
        n = len(_read(p))
        b = baseline.get(rel) or {}
        base_n = int(b.get("chars") or 0)
        growth = (n - base_n) / base_n if base_n else None
        sizes.append(
            {
                "file": rel,
                "role": role,
                "resident": resident,
                "chars": n,
                # DEC-281:有基线 ⇒ 涨幅判;没有基线(新加的元文件)⇒ 退回固定线兜底
                "over_budget": (growth >= AUDIT_GROWTH_TRIGGER)
                if growth is not None
                else n > AUDIT_TRIGGER_CHARS,
                "ratio": round(n / AUDIT_TRIGGER_CHARS, 2),
                "baseline_chars": base_n or None,
                "audited_on": b.get("audited_on"),
                "growth": None if growth is None else round(growth, 3),
            }
        )
    sizes.sort(key=lambda r: -r["chars"])

    refs: list[dict[str, Any]] = []
    stale_pw: list[dict[str, Any]] = []
    pw_skipped = {"lesson": 0, "done": 0, "not_outlet": 0}
    pw_err: str | None = None
    if scan_refs:
        live, retired, external = _live_sets()
        closed_pw, pw_err = _closed_pending_ids()
        for rel, _role, _res in META_FILES:
            p = ROOT / rel
            if p.exists():
                refs.extend(scan_file(p, live, retired, external))
                if closed_pw:
                    hits, sk = _scan_stale_pending(p, rel, closed_pw)
                    stale_pw.extend(hits)
                    for k, v in sk.items():
                        pw_skipped[k] += v

    # 🔴 **常驻份额不能求和** —— 四份 paths-scoped 规则不会同时加载,求和会得到一个
    #    比任何真实场景都大的数,而那正是本项目最贵的一类错(把摘要当全貌)。
    #    ⇒ 按**场景**报:每个场景 = CLAUDE.md + 该场景 paths 命中的那几份。
    by = {r["file"]: r["chars"] for r in sizes}
    base = by.get("CLAUDE.md", 0)
    scenarios = {
        "纯 src/ 编码": base + by.get(".claude/rules/development.md", 0),
        "改 LLM 定时任务 spec / skill 包": base + by.get(".claude/rules/cowork-topology.md", 0),
        "写审计 / 动地图": base + by.get(".claude/rules/audit.md", 0),
        "ship 收尾(dev + 审计)": base
        + by.get(".claude/rules/development.md", 0)
        + by.get(".claude/rules/audit.md", 0),
    }
    return {
        "sizes": sizes,
        "missing": missing,
        "scenarios": scenarios,
        "dec_gap": _dec_gap(),
        "rule_ptr": _rule_pointer_drift(),
        "stale_pending": stale_pw,
        "stale_pending_skipped": pw_skipped,
        "stale_pending_error": pw_err,
        "carrier_tier_missing": _rule_carrier_tier(),
        "handoff_blank": _handoff_blank_verdict(),
        "dup_issue": _dup_issue_ids(),
        "now_shape": _now_shape(),  # ⑪ · SYSTEM_NOW 顶部编年史复发
        "table_overflow": _table_overflow(),  # ⑮ · 表格行格数多于表头(GFM 渲染丢格)
        "mirror_pairs": _mirror_pairs_check(),  # ⑫ · 40.2 镜像对不一致(config/mirror_pairs.yaml)
        "capability_claims": _capability_claims(),  # B2-4 · 「拿不到」缺真调三要素
        "src_capability_claims": _src_capability_claims(),  # ⑩ · 代码注释里的数据源能力断言
        "over_budget": [r for r in sizes if r["over_budget"]],
        "dead_ref": [h for h in refs if h["kind"] == "dead_ref"],
        "unclear_ref": [h for h in refs if h["kind"] == "unclear_ref"],
        "lesson_ref": [h for h in refs if h["kind"] == "lesson_ref"],
    }


def _selftest() -> bool:
    """四条反向自测 —— 🔴 **必须走与主跑完全相同的代码路径,一个参数都不许喂**

    首版自测把死对象**手工塞进命名空间之后**才去测,于是它在一个结构上恒假的判据上返了绿
    —— **它修好了要测的那个东西,再测它**。这四条现在全部经 `run()` 出口验收。
    """
    tmp = ROOT / "docs" / "_selftest_meta_file.md"
    dead_job = "job_zzz_not_a_real_job"
    dead_tool = "mcp__china-invest-holdings-read__get_zzz_not_a_real_tool"
    global META_FILES  # noqa: PLW0603
    saved = META_FILES
    ok = True
    try:
        tmp.write_text(
            f"取数**必须**走 `{dead_job}`\n"
            f"⛔ `{dead_job}` 已退役 —— 这一行是教训,不该被报为缺陷\n"
            f"MCP 侧**强制**调用 {dead_tool}\n"
            "取数走 `zzz_not_a_real_snapshot` 表名\n"  # ⑨a 表后缀猜测仍要抓得住真死表
            "取数走 `in_direction_snapshot` 表名\n"  # ⑨b 代码里活着的字段名不许当死表
            "| 持仓上限 | `quick_check.ZZZ_NOT_A_REAL_CONST` | 现值 4 |\n"  # ⑬a 已删代码常量必须报
            "| 日停手线 | `quick_check.DAY_STOP_PCT` | 现值 −5% |\n"  # ⑬b 活常量不许报
            "日报读 `job_end` 行与 `job_hot_keywords` 的产出\n"  # ⑭a 日志事件 / 作业函数名不许报
            "- **已随 DEC-218 退役的三个任务**:`premarket_briefing`\n"
            "  更早随 v6 一起走的:`job_zzz_cont_lesson`\n"  # ⑭b 续行继承首行退役标注 ⇒ 教训
            "- 现行入口\n"
            "  取数走 `job_zzz_cont_live`\n",  # ⑭c 首行无标注的续行照报
            encoding="utf-8",
        )
        META_FILES = (("docs/_selftest_meta_file.md", "selftest", False),)
        r = run(scan_refs=True)  # ← 与主跑同一个出口,不喂任何参数
        kinds = [h["kind"] for h in r["dead_ref"] + r["unclear_ref"] + r["lesson_ref"]]
        dead_names = {n for h in r["dead_ref"] for n in h["refs"]}
        if dead_job not in dead_names:
            print(f"[FAIL] ① 活指令行的死 job `{dead_job}` 没被抓到 ⇒ 本工具的 0 是假的")
            ok = False
        if not any(dead_tool.endswith(n.split("__")[-1]) for n in dead_names):
            print("[FAIL] ② 活指令行的死 MCP 工具没被抓到 ⇒ FQN 那条通路是死的")
            ok = False
        if "lesson_ref" not in kinds:
            print("[FAIL] ③ 教训行没被识别 ⇒ 它会把修复文本判成新缺陷")
            ok = False
        if "zzz_not_a_real_snapshot" not in dead_names:
            print("[FAIL] ⑨a 表后缀猜测路径被 src 词典救援改成了恒绿(真死表也不报了)")
            ok = False
        if "in_direction_snapshot" in dead_names or any(
            "in_direction_snapshot" in h["refs"] for h in r["unclear_ref"]
        ):
            print("[FAIL] ⑨b 代码里活着的字段名仍被当死表报(src 词典救援没生效)")
            ok = False
        if "quick_check.ZZZ_NOT_A_REAL_CONST" not in dead_names:
            print("[FAIL] ⑬a 表格行里引的已删代码常量没被抓到 ⇒ 第五种形状是死的")
            ok = False
        flagged = {n for h in r["dead_ref"] + r["unclear_ref"] for n in h["refs"]}
        if {"job_end", "job_hot_keywords"} & flagged:
            print("[FAIL] ⑭a 调度器日志事件 / 活作业函数名被当死引用报")
            ok = False
        if "job_zzz_cont_lesson" in flagged:
            print("[FAIL] ⑭b 退役条目的续行没继承首行标注 ⇒ 历史句被报")
            ok = False
        if "job_zzz_cont_live" not in flagged:
            print("[FAIL] ⑭c 普通条目续行里的死 job 没被抓到 ⇒ 续行继承把真缺陷也放过了")
            ok = False
        if any("quick_check.DAY_STOP_PCT" in h["refs"] for h in r["dead_ref"] + r["unclear_ref"]):
            print("[FAIL] ⑬b 活着的代码常量被当死引用报(模块定位或整词匹配错了)")
            ok = False
        # ⑤ 铁律指针检查:错指针必须被抓到,而**同一行带教训标记的必须放过**
        #    (刚加的豁免可能把整格变成假绿 —— 反向钉住两个方向)
        homes = _rule_homes()
        if homes:
            n = next(iter(homes))
            wrong = "cowork-topology.md" if homes[n] != "cowork-topology.md" else "audit.md"
            bad_line = f"取数走 铁律 {n}(`{wrong}`)"
            lesson_line = f"实证:铁律 {n}(`{wrong}`)这种写法当场失效"
            hit_bad = bool(_RE_RULE_PTR.search(bad_line)) and not _RETIRED_MARK.search(bad_line)
            hit_lesson = bool(_RETIRED_MARK.search(lesson_line))
            if not hit_bad:
                print("[FAIL] ⑤a 错指针没被识别 ⇒ 铁律指针那一格是假绿")
                ok = False
            if not hit_lesson:
                print("[FAIL] ⑤b 教训行没被放过 ⇒ 它会把自己的教训判成缺陷")
                ok = False

        try:
            META_FILES = ()
            run(scan_refs=False)
            print("[FAIL] ④ 空注册表没有报错 ⇒ 什么都不检也能返绿")
            ok = False
        except SystemExit:
            pass

        # ─── 第五~七类的反向自测(2026-09-03 · PLAN 9.6 ①③⑤)───
        # 🔴 全部**双半**:正向必须命中,反向(合法写法)必须放过。
        #    只写正向 ⇒ 判据宽到全命中也能 PASS;只写反向 ⇒ 判据宽到全跳过也能 PASS。
        # ─── 第八类的反向自测(B2-4 · 2026-09-08)· 三半:该报 / 该放过 ×2 ───
        # 🔴 只写正向 ⇒ 判据宽到全命中也 PASS;只写反向 ⇒ 判据宽到全跳过也 PASS。
        #    这里三条一起钉:① 裸断言无证据 **必须报** ② 三要素齐全 **必须放过**
        #    ③ 被引号包着的「谈论这个词」**必须放过**(首跑 36 条里绝大多数是这一类,
        #    而且红的全是**治这个病的那些文字本身** —— 铁律 38④ 同型)。
        META_FILES = (("docs/_selftest_meta_file.md", "selftest", False),)
        bare = "私募整体持仓 **拿不到**"
        full = (
            "路透快讯正文 **真拿不到**:2026-08-30 真调 "
            "`fetch(article_url)` 对未登录请求返 **401 × 3/3**"
        )
        quoted = "改一个结论前先 grep 这个结论自己(「零读方」「拿不到」「仍在报」)"
        # ⚠️ 三条之间必须隔开 > `_EV_WINDOW` 行 —— 判据是「结论行**前后 N 行**内有没有证据」,
        #    挨太近会让裸断言**借用**隔壁那条的证据(首版就这么让 ⑧a 假绿了)。
        pad = [""] * (_EV_WINDOW + 2)
        tmp.write_text(chr(10).join([bare, *pad, quoted, *pad, full]), encoding="utf-8")
        line_quoted = 1 + len(pad) + 1
        line_full = line_quoted + len(pad) + 1
        cc = run(scan_refs=False)["capability_claims"]
        cc_lines = {h["line"] for h in cc}
        if 1 not in cc_lines:
            print("[FAIL] ⑧a 裸断言(无日期/参数/错码)没被抓到 ⇒ 本格的 0 是假的")
            ok = False
        if line_full in cc_lines:
            print("[FAIL] ⑧b 三要素齐全的断言被误报 ⇒ 判据认不出真证据 = 假红")
            ok = False
        if line_quoted in cc_lines:
            print("[FAIL] ⑧c 引号内『谈论这个词』被误报 ⇒ 守卫被治病的文字本身打中")
            ok = False

        # ─── ⑩ 代码注释里的数据源能力断言(2026-09-09)· 四半 ───
        # 🔴 这一格的判据是**两个条件的合取**(具名源 ∧ 能力否定),所以反向自测必须分别
        #    钉住「只有源名」与「只有否定词」两种**不该报**的形态 —— 否则合取写成析取
        #    也能 PASS,而那正好退回到扩面前实测的 71 条假红。
        vendor_bare = "iFinD 给的是当日累计聚合值 ⇒ 顶不了逐笔链"  # 2026-09-08 真实漏网那条的形状
        vendor_full = (
            "iFinD 逐笔:2026-09-09 真调 `snap_shot(code, inds, start, end)` → 3 秒档 · "
            "官方 FAQ 原文「接口不支持逐笔数据」"
        )
        runtime_only = '            root_cause=f"akshare {func_name} 接口不存在(可能版本变更)"'
        no_vendor = "ATR 拿不到时走偏宽的兜底下限"  # 运行时降级 · 无具名源 ⇒ 不该报
        for label, text, should_flag in (
            ("⑩a 裸断言(漏网那条的形状)", vendor_bare, True),
            ("⑩b 三要素齐全", vendor_full, False),
            ("⑩c 运行时错误消息", runtime_only, False),
            ("⑩d 无具名源的运行时降级", no_vendor, False),
        ):
            hit = bool(_RE_VENDOR.search(text) and _RE_VENDOR_CANT.search(text))
            if hit and (_RETIRED_MARK.search(text) or _RE_CANT_QUOTED.search(text)):
                hit = False
            if hit and _RE_RUNTIME_MSG.search(text):
                hit = False
            if hit:
                miss = [
                    n
                    for n, rx in (
                        ("d", _RE_EV_DATE),
                        ("p", _RE_EV_PARAM),
                        ("e", _RE_EV_ERRCODE),
                    )
                    if not rx.search(text)
                ]
                hit = bool(miss)
            if hit != should_flag:
                print(f"[FAIL] {label}:期望 flag={should_flag},实得 {hit}")
                ok = False

        closed_probe = {9999}
        pos = "97 个目录的处置**挂 `pending_work #9999`**(三选项已列在该条里)"
        neg_narr = "与 `pending_work#9999` 同族(叙述引用,不是出口)"
        neg_done = "`pending_work #9999` 已 resolved,本行是订正记录"
        tmp.write_text(chr(10).join([pos, neg_narr, neg_done]), encoding="utf-8")
        h5, sk5 = _scan_stale_pending(tmp, "probe.md", closed_probe)
        if len(h5) != 1:
            print(f"[FAIL] ⑥a 已销出口:正向应命中 1 条,实得 {len(h5)}(判据太宽或太窄)")
            ok = False
        if sk5["not_outlet"] != 1 or sk5["done"] != 1:
            print(f"[FAIL] ⑥b 已销出口:叙述引用/已办行没被正确放过 —— {sk5}")
            ok = False
        # ⑥c/d 教训标记的**距离**(2026-09-18):远处的「教训」不许豁免这一处活出口 ∧ 紧挨着的仍要放过
        far = pos + "。" + "甲" * (_PW_LESSON_WINDOW + 20) + "教训是另一件事"
        near_lesson = "教训:当时处置挂 `pending_work #9999`,后来证明挂错了地方"
        tmp.write_text(chr(10).join([far, near_lesson]), encoding="utf-8")
        h6, sk6 = _scan_stale_pending(tmp, "probe.md", closed_probe)
        if len(h6) != 1 or sk6["lesson"] != 1:
            print(f"[FAIL] ⑥c/d 教训标记距离判错 —— 命中 {len(h6)} · 跳过 {sk6}")
            ok = False

        # ⑦ 载体档位:现查三份 rules 必须一段不缺(它是本轮补齐的,回归立刻红)
        if _rule_carrier_tier():
            miss = [f"{x['file']}:铁律{x['rule']}" for x in _rule_carrier_tier()[:3]]
            print(f"[FAIL] ⑦ 有铁律段缺 `载体档位` 行 —— {miss}")
            ok = False
        # 反向:判据必须真的会因缺失而红(拿一段合成正文验,不动生产文件 · 铁律 38⑤-a)
        if _RE_CARRIER_TIER.search("### 铁律 99 · 某某\n\n正文没有那一行\n"):
            print("[FAIL] ⑦b 载体档位判据对「没有那一行」也返真 ⇒ 恒绿")
            ok = False
        # ⑦c 标题里有「载体档位」四个字 ≠ 正文有那一行(铁律 48 自己曾靠标题混过)
        if not _carrier_tier_missing_in(
            "probe.md", "### 铁律 99 · 必须指认载体档位\n\n正文没有那一行\n"
        ):
            print("[FAIL] ⑦c 标题含「载体档位」就被判有 ⇒ 标题行被算进了正文")
            ok = False

        # ⑧ HANDOFF「一致?」列:现查必须 0,且判据要认得出空格
        if _handoff_blank_verdict():
            print(f"[FAIL] ⑧ HANDOFF 一致?列有留空 —— {_handoff_blank_verdict()[:2]}")
            ok = False
        # ⑧d/e 数据行里写着「一致」不许被当表头(否则该行漏查 · 证据栏「不一致」会把列号挪走)
        nl0 = chr(10)
        _hd = "| 数 | 生产方 | 消费方 | 一致? | 实证 |" + nl0 + "|---|---|---|---|---|" + nl0
        _hits = _handoff_blank_in(
            _hd + "| a | x | y | ✅ 一致 | 不一致已治 |" + nl0 + "| b | x | y |  | 证据 |" + nl0
        )
        if [h["row"] for h in _hits] != ["b"]:
            print(f"[FAIL] ⑧d 含「一致」的数据行被当表头 ⇒ 列号漂移 / 空格漏报 —— {_hits}")
            ok = False
        if _handoff_blank_in(_hd + "| a | x | y | ✅ |  |" + nl0):
            print("[FAIL] ⑧e 一致?列非空而证据栏空的行被报留空 ⇒ 判据认错列")
            ok = False

        # ⑨ ISSUE 撞号:**三半** —— 正向抓得住 / 合法续写要放过 / 存量清单过期也要红
        #    (只写正向 ⇒ 判据宽到把「补记」也算成撞号照样 PASS;
        #     只写反向 ⇒ 判据窄到什么都不认也 PASS;
        #     不查 stale ⇒ 清单会慢慢烂成一张只增不减的免死名单 = DEC-196 死法)
        nl = chr(10)
        pos_txt = nl.join(
            [
                "## ISSUE-0101A · 甲问题",
                "正文",
                "## ~~ISSUE-0101A~~ [已修 2026-01-02] · 乙问题(与上条同号 = 撞号)",
            ]
        )
        d_pos = _dup_issue_ids_in(pos_txt)
        if "ISSUE-0101A" not in d_pos or len(d_pos.get("ISSUE-0101A", [])) != 2:
            print(f"[FAIL] ⑨a 撞号没被抓到 ⇒ 这一格是恒绿的 —— {d_pos}")
            ok = False
        neg_txt = nl.join(
            [
                "## ISSUE-0101B · 甲问题",
                "正文",
                "### ISSUE-0101B 补记(2026-01-02 · 同一条的续写,合法)",
                "### ~~ISSUE-0101B~~ 定案(2026-01-03)",
            ]
        )
        if _dup_issue_ids_in(neg_txt):
            print("[FAIL] ⑨b 合法续写(补记/定案)被判成撞号 ⇒ 会把台账正常写法报成缺陷")
            ok = False
        # ⑨e 带状态符号 / 反引号的标题也是条目(存档 `## 🔒 ISSUE-0815Y` · `### `ISSUE-0824A``)
        if "ISSUE-0101C" not in _dup_issue_ids_in(
            "## 🔴 ISSUE-0101C · 甲"
            + nl
            + "### `ISSUE-0101C` · 乙(同号)"
            + nl
            + "## ⚠️ ISSUE-0101C · 丙"
        ):
            print("[FAIL] ⑨e 带 🔴 / 反引号的标题没进撞号面 ⇒ 这类标题上的撞号恒绿")
            ok = False
        if _dup_issue_ids_in("## ISSUE-A · 早期按轮次编号(设计上不唯一)\n## ISSUE-A · 另一条"):
            print("[FAIL] ⑨c 早期非日期编号被收进判据 ⇒ 13 条真撞号会被设计如此的那批淹掉")
            ok = False
        di = _dup_issue_ids()
        if di["new"] or di["stale"]:
            print(
                f"[FAIL] ⑨d 台账现查与存量清单对不上 —— 新撞号 {di['new']} · 清单过期 {di['stale']}"
            )
            ok = False

        # ⑪ SYSTEM_NOW 形状:正反两例走同一判据函数(只写正例 ⇒ 判据宽到什么都报也 PASS;
        #    只写反例 ⇒ 判据窄到什么都不认也 PASS)· 头注里的 🔴 行不许被当成现状条目
        bad_now = nl.join(
            [
                "# t",
                "> 🔴 **体量 = 审计触发线",
                *[f"> {e} **批 {i}" for i, e in enumerate(["✅", "🆕", "🚀", "🗳️", "📍"])],
                "",
                "---",
                "## 2026-09-10(晚)· 轮次段",
            ]
        )
        sb = _now_shape_in(bad_now)
        if len(sb["problems"]) != 2:
            print(f"[FAIL] ⑪a 五条现状 + 一个轮次段没被判红 ⇒ 这一格恒绿 —— {sb['problems']}")
            ok = False
        good_now = nl.join(
            [
                "# t",
                "> 🔴 **体量 = 审计触发线",
                "> ✅ **最近一批",
                "> 🟢 **在建",
                "",
                "---",
                "## 3 · 当前 ship 状态",
                "| 2026-09-10 晚 | 一句话 | DEC-225 | 09-18 |",
            ]
        )
        if _now_shape_in(good_now)["problems"]:
            print("[FAIL] ⑪b 合法形状(两条现状 + 索引表行)被判红 ⇒ 会把正常写法报成缺陷")
            ok = False
        idx_t = nl.join(
            ["| **901** | 测试 DEC | in-force | x |", "| **200** | 老 DEC | in-force | x |"]
        )
        only_top = nl.join(["# t", "> 🆕 **DEC-901 新闻", "", "---", "## 3 · ship", "无"])
        if len(_now_fold_problems_in(only_top, "", idx_t)) != 1:
            print("[FAIL] ⑪c DEC-901 只在顶部新闻栏 ⇒ 没判红(外迁后就看不见了)")
            ok = False
        in_body = nl.join(
            ["# t", "> 🆕 **DEC-901 新闻", "", "---", "## 3 · ship", "| DEC-901 | 上线 |"]
        )
        if _now_fold_problems_in(in_body, "", idx_t) or _now_fold_problems_in(
            only_top, "MAP 里 DEC-901", idx_t
        ):
            print("[FAIL] ⑪c 正文 / 地图里有 DEC-901 仍判红 ⇒ 会把正常写法报成缺陷")
            ok = False

        # ⑮ 表格行格数多于表头:正例两类(代码里的竖线 / 多写一列)必报 · 反例(`\|` 转义 · 分隔行 ·
        #    围栏内 · 换表重认表头 · 没有分隔行的段 · 行首「```` ``` ````」不是开栏)必放过 —— 经 run() 出口
        fence = "`" * 3
        tbl = [
            "| 甲 | 乙 |",  # 1
            "|---|---|",  # 2
            "| a | b |",  # 3
            "| a | `x|y` |",  # 4 🔴 反引号代码里的竖线 GFM 照切
            "| a | `x\\|y` |",  # 5 转义 ⇒ 放过
            "| a \\| b | c |",  # 6 转义 ⇒ 放过
            "|---|---|---|",  # 7 分隔形行 ⇒ 跳过
            "",  # 8
            fence + "md",  # 9 开栏
            "| 甲 | 乙 |",  # 10
            "|---|---|",  # 11
            "| a | b | c |",  # 12 围栏内 ⇒ 不看
            fence,  # 13 关栏
            "",  # 14
            "| 甲 | 乙 | 丙 |",  # 15 新表 ⇒ 表头重认(不许沿用上一张的 2 格)
            "|---|---|---|",  # 16
            "| a | b | c |",  # 17
            "| a | b | c | d |",  # 18 🔴 多写一列(关栏之后的表照查)
            "",  # 19
            "| 没有分隔行 | 不是表 |",  # 20
            "| a | b | c |",  # 21 不是表 ⇒ 不丢格 ⇒ 放过
            "",  # 22
            "```` ``` ```` 行首这样写是行内代码,不开栏",  # 23
            "",  # 24
            "| 甲 | 乙 |",  # 25
            "|---|---|",  # 26
            "| a | b | c |",  # 27 🔴 上面那行若被当开栏,这里就漏了
        ]
        tmp.write_text(nl.join(tbl), encoding="utf-8")
        got = {x["line"] for x in run(scan_refs=False)["table_overflow"]}
        why = {
            4: "反引号代码里的竖线没算 ⇒ 正则 / 代码串撑出来的多格恒绿",
            18: "多写一列没抓到(或关栏之后的表没再查)⇒ 这一格恒绿",
            27: "行首行内代码「```` ``` ````」被当成开栏 ⇒ 之后整段漏查",
        }
        for ln, msg in why.items():
            if ln not in got:
                print(f"[FAIL] ⑮ 第 {ln} 行该报没报:{msg}")
                ok = False
        fp = got - set(why)
        if fp:
            print(
                f"[FAIL] ⑮ 不该报的行被报 {sorted(fp)}(5/6 转义 · 7 分隔行 · 12 围栏内 · "
                "17 换表没重认表头 · 21 没有分隔行的段)⇒ 会把正常写法报成缺陷"
            )
            ok = False
    finally:
        META_FILES = saved
        tmp.unlink(missing_ok=True)
    if not _mirror_selftest():  # ⑫ 镜像对(合成正反例 + 对真实登记逐载体造变异)
        ok = False
    if ok:
        # ⚠️ 不写死条数(铁律 40.3 #4:数字写进文案 = 加一类就在说谎;此前写「九条」,
        #    2026-09-09 加第十类时它就过期了)。
        print("[OK] 全部反向自测通过(每条都经 run() / 同一判据函数出口)⇒ 主跑读到的 0 是真 0")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description="元文件审计触发器(铁律 40.4 机器面)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--no-refs", action="store_true", help="只查体积线,跳过死引用扫描")
    ap.add_argument("--mirror", action="store_true", help="⑫ 镜像对逐对印读数(默认只印红的与汇总)")
    ap.add_argument(
        "--mark-audited",
        nargs="+",
        metavar="FILE",
        help="这几份元文件刚逐段审完 ⇒ 基线刷成现在的字数与今天(DEC-281)",
    )
    a = ap.parse_args()

    if a.mark_audited:
        from datetime import datetime as _dt
        from datetime import timedelta as _td
        from datetime import timezone as _tz

        # 北京日期(本机墙钟是本地 · 北京 21:00 后本机已是次日 · 本脚本不 import src)
        done = mark_audited(list(a.mark_audited), _dt.now(_tz(_td(hours=8))).date().isoformat())
        print(f"[ok] 基线已刷新:{done}")
        return 0

    if a.selftest:
        return 0 if _selftest() else 1

    r = run(scan_refs=not a.no_refs)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 1 if r["dead_ref"] else 0

    print(f"元文件 {len(r['sizes'])} 份")
    print("— 每个场景真正进上下文的量(**不是求和** · 各 paths 互不重叠地按需加载)—")
    for k, v in r["scenarios"].items():
        print(f"   {v:>8,}  {k}")
    if r["missing"]:
        print(f"⚠️ 注册了但文件不存在:{r['missing']}")
    print(
        f"\n— 体积增量(自上次逐段审计涨 ≥{AUDIT_GROWTH_TRIGGER:.0%} ⇒ 开一次 40.4 审计 · DEC-281 · "
        "**审计触发线不是压缩目标线** · 只报不红 · 审完 `--mark-audited <文件>`)—"
    )
    for s in r["sizes"]:
        mark = "🔴" if s["over_budget"] else "  "
        res = "常驻" if s["resident"] else "按需"
        if s.get("growth") is not None:
            since = f"自 {s['audited_on']} {s['growth']:+.0%}(基线 {s['baseline_chars']:,})"
        else:
            since = f"无基线 · 兜底固定线 {AUDIT_TRIGGER_CHARS:,}({s['ratio']:.2f}x)"
        print(f"{mark} {s['chars']:>9,} {since} [{res}] {s['file']}  · {s['role']}")

    g = r["dec_gap"]
    if g["latest"]:
        print(f"\n— 地图落后于钦定(in-force 最高 DEC-{g['latest']} · 只报不红,该不该进由人裁)—")
        for rel, mx in g["per_map_max"].items():
            lag = "?" if mx is None else f"落后 {g['latest'] - mx}"
            print(f"   {rel:<30} 最高提到 DEC-{mx}   {lag}")
        if g["uncovered"]:
            miss = " ".join(f"DEC-{n}" for n in g["uncovered"])
            print(f"   🔴 近 12 个 DEC 里**四份地图一份都没提过**的:{miss}")

    rp = r["rule_ptr"]
    print("\n— 铁律指针落点(2026-08-31 拆三份后新增 · 活指针错 = 红)—")
    print(
        f"   🔴 live {len(rp['live'])} · ⚪ 历史档案 {len(rp['historical'])}"
        "(DEC 档案是当时记录 · 不改,但不静默)"
    )
    for x in rp["live"] + rp["historical"]:
        mark = "🔴" if x in rp["live"] else "⚪"
        print(
            f"   {mark} {x['file']}:{x['line']}  铁律{x['rule']} 写「{x['claimed']}」→ 真在「{x['actual']}」"
        )

    # ── 第五类 · 指向已销 pending_work 的活出口 ──
    sp, spk = r["stale_pending"], r["stale_pending_skipped"]
    print("\n— 指向**已销** `pending_work` 的活出口(2026-09-03 · 铁律 40.3 同族 · 红)—")
    if r["stale_pending_error"]:
        print(
            f"   ⚠️ PG 读不到 ⇒ **本格整段跳过,不等于「没有过期引用」**:{r['stale_pending_error']}"
        )
    else:
        print(f"   🔴 {len(sp)} 条")
        for x in sp:
            print(f"   🔴 {x['file']}:{x['line']}  #{x['pw']}\n      {x['text']}")
        print(
            f"   如实报跳过数(**不等于「它们没问题」**):教训/已结章 {spk['lesson']} · "
            f"同行写着已办 {spk['done']} · 不是出口口吻(叙述引用,合法){spk['not_outlet']}"
        )

    # ── 第六类 · 铁律段缺「载体档位」──
    ct = r["carrier_tier_missing"]
    print("\n— `### 铁律 N` 段缺 `载体档位` 行(铁律 48.2 自指 · 红)—")
    print(f"   🔴 {len(ct)} 段")
    for x in ct[:40]:
        print(f"   🔴 {x['file']}:{x['line']}  铁律 {x['rule']} — {x['title']}")

    # ── 第七类 · HANDOFF「一致?」列留空 ──
    hb = r["handoff_blank"]
    print(f"\n— `HANDOFF_SEMANTICS` 「一致?」列留空(红)— 🔴 {len(hb)} 行")
    for x in hb[:20]:
        print(f"   🔴 :{x['line']}  {x['row']}")

    # ── 第八类 · 台账 ISSUE 编号撞号 ──
    di = r["dup_issue"]
    print(
        f"\n— 台账 ISSUE 编号撞号(`ISSUE-MMDD<字母>` 命名空间)— "
        f"现查 {len(di['dups'])} 组 · 🔴 新增 {len(di['new'])} · 🔴 清单过期 {len(di['stale'])}"
    )
    for k in di["new"]:
        for x in di["dups"][k]:
            print(f"   🔴 新撞号 {k}  :{x['line']}  {x['title']}")
    for k in di["stale"]:
        print(f"   🔴 清单过期 {k} —— 已不再撞号,从 `_DUP_ISSUE_BASELINE` 删掉这一行")
    if di["dups"] and not di["new"]:
        print(
            f"   ⚪ 存量 {len(di['dups'])} 组在工作清单里(只许变短)· "
            f"消歧写法 = 后写的那条改 `<编号>2` + 同批 grep 全仓改入向引用"
        )

    ns = r["now_shape"]
    print(
        "\n— ⑪ `SYSTEM_NOW` 形状(2026-09-18 · 顶部只留最近一批 · 轮次压成 §3.1 一行)— "
        f"顶部现状条目 {len(ns['top_entries'])} / 上限 {NOW_TOP_ENTRY_LIMIT} · 轮次段 {len(ns['round_sections'])}"
    )
    for p in ns["problems"]:
        print(
            f"   🔴 {p} ⇒ 上一批压成 §3.1 一行、流水逐字进 docs/archive/、教训先搬 §0(SYSTEM_NOW §9)"
        )
    for x in ns["round_sections"][:10]:
        print(f"   🔴 :{x['line']}  {x['text']}")

    for ln in _mirror_report(r["mirror_pairs"], verbose=a.mirror):
        print(ln)

    to = r["table_overflow"]
    print(
        "\n— ⑮ 表格行格数多于表头(2026-10-30 · GFM 渲染整格丢掉多出来的 · "
        "格内竖线写 `\\|`〔代码里也算〕· 多写的一列并回该并的格 · 红)— "
        f"🔴 {len(to)} 行"
    )
    for x in to[:40]:
        print(
            f"   🔴 {x['file']}:{x['line']}  {x['cells']} 格 / 表头 {x['header']} 格  {x['text']}"
        )

    scc = r["src_capability_claims"]
    scc_keys = {x["key"] for x in scc}
    scc_new = [x for x in scc if x["key"] not in _SRC_CLAIM_BASELINE]
    scc_stale = sorted(_SRC_CLAIM_BASELINE - scc_keys)
    print(
        "\n— ⑩ 代码注释里的**数据源能力断言**缺真调三要素"
        "(2026-09-09 建 · ⑨ 只扫元文件,漏了代码注释这一整面)—"
    )
    print(
        f"   🔴 新写的裸断言 {len(scc_new)} · ⚪ 存量 {len(scc) - len(scc_new)}(工作清单,只许变短)"
    )
    for x in scc_new[:25]:
        print(f"   🔴 {x['file']}:{x['line']}  缺 {x['missing']}\n      {x['text']}")
    for k in scc_stale:
        print(f"   🔴 基线过期 {k} —— 已不再命中,从 `_SRC_CLAIM_BASELINE` 删掉这一行")

    print("\n— 死引用(活指令行 = 缺陷 · 教训行 = 不报)—")
    print(
        f"🔴 dead_ref {len(r['dead_ref'])} · ⚠️ unclear {len(r['unclear_ref'])}"
        f" · ⚪ lesson {len(r['lesson_ref'])}(不报缺陷)"
    )
    for h in r["dead_ref"][:40]:
        print(f"  🔴 {h['file']}:{h['line']}  {h['refs']}\n     {h['text']}")
    for h in r["unclear_ref"][:20]:
        print(f"  ⚠️ {h['file']}:{h['line']}  {h['refs']}\n     {h['text']}")
    if len(r["dead_ref"]) + len(r["unclear_ref"]) == 0:
        print("  ⇒ 读到 0 时先跑 --selftest(0 有两种成因,终端上长得一模一样)")
    return 1 if _is_red(r) else 0


def _is_red(r: dict[str, Any]) -> bool:
    """退出码判据 —— 哪些触发类拉红(其余只报不红:体积 / 地图落后 / 能力断言缺三要素)· 抽出来让测试能钉."""
    mp = r["mirror_pairs"]
    return bool(
        r["dead_ref"]
        or r["dup_issue"]["new"]
        or r["dup_issue"]["stale"]
        or r["rule_ptr"]["live"]
        or r["stale_pending"]
        or r["carrier_tier_missing"]
        or r["handoff_blank"]
        or r["now_shape"]["problems"]
        or r["table_overflow"]
        or mp["red"]
        or mp["listed_red"]
        or mp["problems"]
        or mp["error"]
    )


if __name__ == "__main__":
    raise SystemExit(main())
