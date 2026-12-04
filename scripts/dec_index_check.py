"""dec_index_check —— DEC **七格**一致性机器对账(v6 组E · 2026-08-27 · 2026-09-03 加格⑤ · 2026-10-14 加格⑥ · 2026-10-29 加格⑦)

⚠️ v6 切换 DEC · AUDIT-2026-08-27 §5:上线必须在 v6 契约 DEC 批**之前**
(契约 DEC 会 supersede 一批旧 DEC,落地时的三格登记由本检查器机器核对)。

三格(铁律 40.1「新 DEC / DEC 状态变化」行 · 2026-08-19 审计 R1-2:26 份 DEC 里
主动方登记全对、**被动方回写系统性缺失 ×6** —— 本检查器就是那一行的机器面):

  格① 完备性:`docs/decisions/DEC-*.md` 每个编号必须出现在 `docs/DEC_INDEX.md`
       (跳号 6 个白名单;反向「INDEX 提及而档案不存在」降 warning——叙述引用合法)。
  格② 被动横幅:INDEX 行内标注「已被 DEC-Y …」的被改方 X,其档案头部
       (前 HEAD_LINES 行)必须提到 DEC-Y(先例 = DEC-128 头部的 DEC-132 横幅)。
       🔴 **逐个 (X, Y) 配对核**(2026-09-18 · pending_work #692):一行多个「已被 DEC-Y」时,
       旧判据「任一 Y 在头部就放行」让没横幅的那个 Y 躲在有横幅的那个后面;
       现按行内 `⚠️NNN` 分段,每段里的每个 Y 配本段的被改方,**每一对都要在档案头部找得到**。
  格③ INDEX 行标注:档案头部主动声明「supersede DEC-X」的,INDEX 里含 X 的行
       至少一行要有改判痕迹(含 Y 号,或「已被/取代/废止/撤回/退役/换线/改道/移除」)。
  格④ **代码撤销回写**(2026-08-29 收口轮补 · 前三格全是 doc↔doc,这一格是 code↔doc):
       代码注释里写着「DEC-X 的某某**已删/已撤回/已退役/不再…**」时,
       `DEC-X` 的档案头部必须有对应横幅。
       🔴 **它补的是 40.2 镜像对表里缺的那一对** —— 上一轮收尾核对按 40.1 反查,
       查出 7 处漏同步,其中 `DEC-161`/`DEC-162` 的一部分被撤销**而它们自己的档案没有横幅**。
       铁律 40.1 点名过这个病(「主动方登记全对、**被动方回写系统性缺失**」,26 份 DEC 里犯过 6 次),
       **而那次又犯了一次 = 第 7 次**。规律很清楚:**靠人记必然复发**,
       而铁律 43.2 的处方是「答案是『人记得』,就换载体,不是加纪律」。
       ⚠️ 判据刻意窄:同一行里既要有 `DEC-XXX` 又要有撤销类动词,才算一条撤销声明 ——
       代码里绝大多数 `DEC-XXX` 是「钦定/详见/依据」,把它们算进来会得到一张没人看的红名单。

  格⑤ **哲学层镜像**(2026-09-03 · PLAN 9.6 ② · doc↔doc · 40.2 镜像对的第二对机器面):
       ⑤a `CLAUDE.md` 哲学 7 的**粗体标题**必须都能在 `SYSTEM_SOUL.md` 同名节里找到
          (比名字不比正文:正文随每次 DEC 改写是正常演进,**名字**只改一边才是漂移)。
       ⑤c `SYSTEM_SOUL.md` **自称版本号唯一** —— 首跑抓到**三个**(`:1` v3.1 / `:11` v3.5 /
          `:370` v3.0),一份文件自报三个版本,读者按哪个都可能是错的而没有任何东西会报错。
       依据:2026-08-31 消灭镜像对那次的记录白纸黑字写着「**它当天就在漂**」——
       SOUL 那一版第 4 条还写着已退役的两个闸名、第 7 条缺 DEC-206 扩解、第 3 条落后于 DEC-171。

  格⑥ **自由度账**(2026-10-14 · W2-2 · RETRO-2026-10-14 F4「修症状不修机制」· 两个月 12 次):
       DEC 号 ≥ `FREEDOM_LEDGER_FROM`(= 287)的档案必须带一节「自由度账」——
       本 DEC 给 **庭 / 执行官 / 机器** 各加(+n)或减(−n)了几条硬条款、每格点名是哪几条拍板、
       一句人话说「把谁的裁量往哪推」(格式与计数规则 = `docs/decisions/_TEMPLATE.md` 同名节)。
       病:每次失误治成「再加一条条款 / 字段 / 拒收 / 特判」,**每条单看都合法**,
       合力把系统改成了另一个东西(DEC-212→218→227 把候选面变全点火 · DEC-283→286 把执行官变填表员)——
       没有任何机器面看得见「合力方向」(47.1 D7)。本格不判方向对不对(那是用户看累计读数定),
       只保证**每个新 DEC 落档时都答了这一句**,累计读数才有分子:`--freedom-tally` 印三格累计。
       🔴 **起点 = 档案号 ≥ 287,不追溯**:起点按**文件名里的号**判(机器可判 · 号必在文件名里,
       日期不一定在);DEC-287 是本格建成当天还在施工的那份拍板包,DEC-287 / 288 当场补节作样板。
       老档案(280 余份)不追溯 —— 追溯 = 常态红 = 检查器死(DEC-196 第二种死法 · 铁律 38④)。
       ⚠️ 判据无法区分:三格的**数是不是数对了**(哪条算硬条款、归哪一格)—— 那是计数规则的散文 +
       人读;机器只核「节在 · 三格都在 · 计数是 `+n / −n` · 有加减就点了名 · 有一句人话」。

  格⑦ **① 基石逐号复审**(2026-10-29 · DEC-315 M1 · 审计 AUDIT-2026-10-29-early-design-burden §0 原因 1):
       ① 段原写「永久基石 · 不变」、以号段书写(`001-012`)⇒ 从不复审,被载体换代顺带带走的前提永远不触发格④。
       现在 ① 段逐号一行 `| NNN | 前提 | 对象 | 复审日 |`,对象写法 `路径` · `dep:<包>` · `nodep:<包>` · `has:<文件>::<一句>`;
       本格核:对象不在 ⇒ 红(前提死了 ⇒ 该号移出 ① 并加横幅)· 号段写法 / 没对象 / 复审日写错 ⇒ 红 · 到复审日 ⇒ warning 列出。

  格⑧ **对象账两节**(2026-11-23 · 重大修复 W9 · DEC-338 · W0-SPEC §8.4):号 ≥ `OBJECT_LEDGER_FROM`(= 338)的档案必须带
       「动了哪些对象 · 逐载体结论」与「删了什么 · 净减账」两节且**非空**(模板占位 `<…>` · 引用块说明 · 加粗标签行不算内容);
       逐载体结论对不对归合入门 `scripts/audit_object_registry.py --touched`,本格只核节在且答了。老档案不追溯(同格⑥)。
       另核「首用点」节**在**(内容可以是「无」· `scripts/register_first_use_points.py` 按「标题含首用点」登台账)。

exit code:0 = 八格全绿;1 = 有红(清单打印);2 = 自身故障(输入读不到)。
纯读零副作用 · nightly 挂载走 gen_system_map 同管道(job_system_map_nightly)。

能变红演示(上线验收 · 铁律 38⑤):
  uv run python scripts/dec_index_check.py --selftest
  自测在内存里做三个反向注入(抹掉一个档案号/删一条横幅/删一处行标注),
  三个都必须变红,否则检查器自身失效 —— 恒绿守卫与没有守卫长得一样。
  格② 另有一对(2026-09-18):合成「一行两个已被 DEC-Y、只一个有横幅」必须红;两个都有横幅必须不增红。
  格⑥(2026-10-14):新号缺节 ⇒ 必红 · 新号带节 ⇒ 不红 · 老号缺节 ⇒ 不核 · 节在但一格是模板占位 /
  缺一个角色 / 有加减没点名拍板 ⇒ 必红 · 模板原样 ⇒ 必红 · 模板照填 ⇒ 不红(模板与判据是一对镜像,
  漂了自测当场红)。全部走 `check()` 同一出口注入,不喂中间态。

三格累计读数(周会按月念 · 47.1 D7):
  uv run python scripts/dec_index_check.py --freedom-tally [--since 2026-10-01] [--json]
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
import tempfile
from datetime import date, datetime
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

# 🔴 本脚本往 stdout 打中文与 emoji,而它不 import src ⇒ 拿不到包根那道 UTF-8 兜底。
#    Windows 控制台默认 GBK ⇒ 结论会**乱码到读不出来**(2026-09-03 加格⑤时当场撞到:
#    首跑抓到了真缺陷,而终端上打出来的是一片问号)。同 `audit_meta_files` 抬头那段。
with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DECISIONS_DIR = _PROJECT_ROOT / "docs" / "decisions"
INDEX_PATH = _PROJECT_ROOT / "docs" / "DEC_INDEX.md"

# 跳号(INDEX §1 明文:已删/占位)—— 完备性检查不要求档案存在
SKIP_NUMBERS = {17, 18, 24, 29, 47, 51}

# 档案头部横幅扫描行数(横幅按先例都在文件最前部)
HEAD_LINES = 80

# 被动改判痕迹词(格③:INDEX 行含其一即算已标注)
PASSIVE_MARKS = (
    "已被",
    "取代",
    "废止",
    "撤回",
    "退役",
    "换线",
    "改道",
    "移除",
    "证伪",
    "supersede",
    "已废",
)

_RE_DEC_NUM = re.compile(r"DEC-?(\d{3})")
_RE_RANGE = re.compile(r"(?<![\d-])(\d{3})-(\d{3})(?![\d-])")
# 格②:行内被动标注「已被 DEC-Y」
_RE_SUPERSEDED_BY = re.compile(r"已被\s*DEC-?(\d{3})")
# 行内 ⚠️NNN: / ⚠️DEC-NNN 形态指明范围行里的具体被改方
_RE_WARN_TARGET = re.compile(r"⚠️\s*(?:DEC-?)?(\d{3})\b")
# 格③:档案头部主动声明(否定前缀守卫:「不推翻 DEC-109」不是声明 —— 首跑真实误报)
#: 格④ · 代码里的**撤销声明**形态 —— 🔴 关键是**分清 DEC 是施动者还是受动者**
#
# 首版只要求「同一行有 DEC 号 + 撤销类动词」,3 条命中里 **2 条是误报**,而且是同一个形状:
#   · `r4_aggregate · DEC-085 v8 废弃`      —— 废弃的是 `r4_aggregate`,DEC-085 是**下令的那个**
#   · `DEC-172 · 读方订正(旧名 X 已退役)`   —— 退役的是任务名 X,DEC-172 同样是施动者
# 而真正要抓的那一类长这样(2026-08-29 的真实犯案):
#   · `原 DEC-161 E2 的本地配额计数已删`     —— DEC-161 的一部分**被**撤销了
#
# ⇒ 判据改成「DEC 处在**受动位**」的四种句式(缺一不可地窄):
#   ① `原 DEC-XXX`(「原」= 它已经不是现在这样了)
#   ② `DEC-XXX 的 …<撤销动词>`(所有格:被撤的是它的一部分)
#   ③ `<撤销动词> DEC-XXX`(动词在前,DEC 作宾语)
#   ④ `DEC-XXX 已被`
# 🔑 **窄不是保守,是让这张红名单可读** —— 一张两条里有一条是误报的名单,
#    两周之后就没人看了(铁律 38④/⑤)。
_REVOKE_VERBS = (
    "已删|已整条删|已物理删|已撤回|已撤销|已退役|已废止|已作废|已停用|"
    "不再是闸|已被取代|已移除|已摘除|整条撤销"
)
_RE_CODE_REVOKE = re.compile(
    "(?:"
    "(?<!保留)(?<!沿用)(?<!照)原 ?DEC-?(?P<n1>[0-9]{3})"  # ① 原 DEC-XXX(排除「保留原/沿用原」)
    "|DEC-?(?P<n2>[0-9]{3}).{0,40}?的.{0,40}?(?:" + _REVOKE_VERBS + ")"  # ② 所有格
    "|(?:撤销|废止|退役|supersede|撤回) ?DEC-?(?P<n3>[0-9]{3})"  # ③ 动词在前
    "|DEC-?(?P<n4>[0-9]{3}) ?已被"  # ④ 已被
    ")"
)

#: 档案头部的「有横幅」标记 —— 与格②同族(任一命中即算已回写)
_RE_DOSSIER_BANNER = re.compile(
    # ⚠️ 2026-08-29 补 `降级` / `改判` —— 首跑给 DEC-016 写的横幅说的是
    #    「§86-89 的完整真演练**已降级为轻量验证**」,那是一次货真价实的改判,
    #    却因为用词不在名单里而仍被判红。**判据认词,而现实里同一件事有很多说法**
    #    (形态 C:同一件事有多个叫法)—— 名单要跟着真实用词长,不是让人去迁就名单。
    r"已被|取代|废止|撤回|撤销|退役|换线|改道|移除|摘除|supersede|不再|部分作废|已删|降级|改判"
)
#: 格④ 扫描面(代码层 · 不扫 docs —— 那是前三格的地盘)
_CODE_DIRS = ("src", "scripts")
#: 冻结面 —— 这些目录里的脚本是**当时那一刻的历史记录**,内容本就描述过去的状态,
#  改它们没有意义(改了反而抹掉历史)。⇒ 不扫。
_FROZEN_PREFIXES = ("scripts/archive/",)

_RE_ACTIVE_SUPERSEDE = re.compile(
    r"(?<![不未没非])(?:supersedes?|取代|推翻|废除|作废)\s*(?:DEC-?)?(\d{3})", re.IGNORECASE
)


def _dossier_numbers() -> dict[int, list[Path]]:
    """decisions 目录 → {DEC号: [档案文件...]}(一号多文件合法:058 3档/076 7档)。"""
    out: dict[int, list[Path]] = {}
    for p in sorted(DECISIONS_DIR.glob("DEC-*.md")):
        m = re.match(r"DEC-(\d{3})", p.name)
        if m:
            out.setdefault(int(m.group(1)), []).append(p)
    return out


def _index_mentioned_numbers(index_text: str) -> set[int]:
    """INDEX 里出现的全部 DEC 号:字面 DEC-NNN + 裸 NNN 范围(085-086/133-148)+ 裸单号表格行。"""
    nums: set[int] = set()
    for m in _RE_DEC_NUM.finditer(index_text):
        nums.add(int(m.group(1)))
    for m in _RE_RANGE.finditer(index_text):
        # 🔴 2026-09-10:`#224-226` 这类 **pending_work / ISSUE 编号区间**不是 DEC 号 —— DEC 号涨到 225 时,
        #    DEC-197 行里的「`#224-226` 登记」把「抹掉 DEC-225」这次注入遮成了绿(selftest 当场抓到)。
        #    判据:紧跟在 `#` 后面的三位数区间一律不算 DEC 号(DEC 引用永远写 `DEC-NNN` 或裸 `NNN`,从不写 `#NNN`)。
        if m.start() > 0 and index_text[m.start() - 1] == "#":
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a < b and b - a < 100:  # 排除年份等误配;DEC 范围段不会跨 100
            nums.update(range(a, b + 1))
    # 裸单号:表格行主「| **180** |」
    for m in re.finditer(r"[`|]\s*\*{0,2}(\d{3})\*{0,2}\s*[`|]", index_text):
        nums.add(int(m.group(1)))
    # 反引号内是 DEC 引用惯例区:斜杠列表「`020/022/023/026/040/043-046/050`」逐段抽
    for m in re.finditer(r"`([^`]{1,200})`", index_text):
        inner = m.group(1)
        if inner.lstrip().startswith("#"):
            continue  # `#NNN` / `#NNN-MMM` = pending_work / ISSUE 编号,不是 DEC 引用(同上)
        for mm in re.finditer(r"(?<![\d])(\d{3})(?![\d])", inner):
            nums.add(int(mm.group(1)))
        for mm in _RE_RANGE.finditer(inner):
            a, b = int(mm.group(1)), int(mm.group(2))
            if a < b and b - a < 100:
                nums.update(range(a, b + 1))
    return nums


def _row_owners(row: str) -> set[int]:
    """一条 INDEX 表格行的行主号集合(单号或范围)。"""
    m = re.match(r"\|\s*\*{0,2}(\d{3})(?:-(\d{3}))?\*{0,2}\s*\|", row)
    if not m:
        return set()
    a = int(m.group(1))
    if m.group(2):
        return set(range(a, int(m.group(2)) + 1))
    return {a}


def _banner_targets(row: str) -> set[int]:
    """格② 的被改方号集合 —— **检查与自测注入共用这一份**(不各写各的).

    优先级:行主集合内的 ⚠️NNN > 行主 > (没有行主的摘要行)⚠️NNN。
    · ⚠️NNN 只用于在范围行里挑具体号,与行主不交则回落行主(首跑第二轮:193 行内 ⚠️ 引用了别的 DEC 号,
      跳出行主把 198 误判成被改方);
    · 🔴 2026-09-17 补第三档:「③ 生效·被演进」这类**非表格摘要行**没有行主,此前整行被跳过 ⇒
      `⚠️ 073 … 已被 DEC-230` 的横幅无人核;而自测注入②按 ⚠️NNN 选中了 073 —— 两边判据分叉,注入当场不变红。
    """
    owners = _row_owners(row)
    warn = {int(m) for m in _RE_WARN_TARGET.findall(row)}
    return (warn & owners) or owners or warn


def _banner_pairs(row: str) -> list[tuple[int, int]]:
    """格② 的 (被改方 X, 修订方 Y) 配对清单 —— **检查与自测注入共用这一份**。

    🔴 2026-09-18(pending_work #692)为什么要配对:旧判据对一行里的全部 Y 做「任一在头部就过」,
    ⇒ 「⚠️ 134 … 已被 DEC-198 …(横幅在)· 已被 DEC-218 …(横幅缺)」整行判绿 —— 缺的那个
    躲在有的那个后面。而范围行(`133-148`)里每个 `⚠️NNN` 各配各的 Y,朴素地「每个 Y × 每个被改方」
    又会把 `⚠️ 106 … DEC-230` 与 `⚠️ 103 … DEC-107` 交叉成两条假红。
    ⇒ 按 `⚠️NNN` 把行切段:段首 `⚠️NNN` ∈ `_banner_targets(row)` ⇒ 本段被改方 = {NNN};
       否则(首段 / 段首号不在被改方集合里)回落整行的 `_banner_targets(row)`。
    写 INDEX 的约定随之是:**多被改方的行里,每条「已被 DEC-Y」前都带它自己的 `⚠️NNN`**。
    """
    if not _RE_SUPERSEDED_BY.search(row):
        return []
    targets = _banner_targets(row)
    cuts = [0] + [m.start() for m in _RE_WARN_TARGET.finditer(row)] + [len(row)]
    pairs: list[tuple[int, int]] = []
    for a, b in pairwise(cuts):
        seg = row[a:b]
        ys = list(dict.fromkeys(int(y) for y in _RE_SUPERSEDED_BY.findall(seg)))
        if not ys:
            continue
        head = _RE_WARN_TARGET.match(seg)
        seg_targets = ({int(head.group(1))} & targets) if head else set()
        for x in sorted(seg_targets or targets):
            pairs.extend((x, y) for y in ys if (x, y) not in pairs)
    return pairs


def _read_dossier_head(paths: list[Path]) -> str:
    """档案头部 HEAD_LINES 行(一号多文件拼接)—— 检查与自测共用"""
    chunks = []
    for p in paths:
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[:HEAD_LINES]
            chunks.append("\n".join(lines))
        except OSError:
            pass
    return "\n".join(chunks)


def _read_dossier_full(paths: list[Path]) -> str:
    """档案全文(一号多文件拼接)—— 格⑥ 的节可能在档案尾部,不能只读头 HEAD_LINES 行"""
    chunks = []
    for p in paths:
        with contextlib.suppress(OSError):
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(chunks)


def check(
    index_text: str,
    dossiers: dict[int, list[Path]],
    head_reader=None,
    code_revocations: dict[int, list[str]] | None = None,
    full_reader=None,
) -> tuple[list[str], list[str]]:
    """跑六格。返回 (reds, warnings)。head_reader / code_revocations / full_reader 可注入(自测用)。"""

    read_head = head_reader or _read_dossier_head
    reds: list[str] = []
    warnings: list[str] = []

    mentioned = _index_mentioned_numbers(index_text)

    # ---- 格① 完备性 ----
    for num in sorted(dossiers):
        if num not in mentioned:
            reds.append(
                f"格①: DEC-{num:03d} 有档案({dossiers[num][0].name})但 INDEX 全文未出现该号"
            )
    for num in sorted(mentioned - set(dossiers) - SKIP_NUMBERS):
        if 1 <= num <= max(dossiers, default=0):
            warnings.append(
                f"格①w: INDEX 提及 DEC-{num:03d} 但 docs/decisions/ 无档案(叙述引用或缺档)"
            )

    # ---- 格② 被动横幅(逐个 (X, Y) 配对核 · 规则见 `_banner_pairs` · 与自测注入②共用一份)----
    _heads: dict[int, str] = {}
    for row in index_text.splitlines():
        missing: dict[int, list[int]] = {}
        for x, y in _banner_pairs(row):
            if x not in dossiers:
                continue
            if x not in _heads:
                _heads[x] = read_head(dossiers[x])
            if not re.search(rf"DEC-?{y:03d}(?!\d)", _heads[x]):
                missing.setdefault(x, []).append(y)
        for x, ys in sorted(missing.items()):
            reds.append(
                f"格②: INDEX 标注 DEC-{x:03d} 已被 {[f'DEC-{y:03d}' for y in ys]} 改判,"
                f"但其档案头部 {HEAD_LINES} 行找不到这几个号的被动横幅(一行多个「已被」逐个核 · "
                f"先例=DEC-128 头部的 DEC-132 横幅)"
            )

    # ---- 格③ INDEX 行标注 ----
    index_lines = index_text.splitlines()
    for y, paths in sorted(dossiers.items()):
        head = read_head(paths)
        declared = {int(m) for m in _RE_ACTIVE_SUPERSEDE.findall(head)} - {y}
        for x in sorted(declared):
            if x in SKIP_NUMBERS or x not in dossiers:
                continue
            rows_with_x = [
                ln for ln in index_lines if re.search(rf"(?<![\d])(?:DEC-?)?{x:03d}(?![\d])", ln)
            ]
            if not rows_with_x:
                continue  # 格① 已管「号不在 INDEX」
            ok = any(
                re.search(rf"DEC-?{y:03d}", ln) or any(mark in ln for mark in PASSIVE_MARKS)
                for ln in rows_with_x
            )
            if not ok:
                reds.append(
                    f"格③: DEC-{y:03d} 档案头部声明 supersede DEC-{x:03d},"
                    f"但 INDEX 含 {x:03d} 的行无任何改判痕迹(需含 DEC-{y:03d} 或被动标记词)"
                )

    # ── 格④ · 代码撤销回写(code↔doc)──
    for num, hits in (code_revocations or _scan_code_revocations()).items():
        if num in SKIP_NUMBERS:
            continue
        dec_paths = dossiers.get(num) or []
        if not dec_paths:
            warnings.append(
                f"格④: 代码声称撤销 DEC-{num:03d} 但档案不存在({hits[0]})—— 可能是笔误或早已删档"
            )
            continue
        if not _RE_DOSSIER_BANNER.search(read_head(dec_paths)):
            reds.append(
                f"格④: 代码里写着 DEC-{num:03d} 的一部分已撤销,而**该档案头部没有任何横幅** · "
                f"证据 {hits[0]}(共 {len(hits)} 处)· "
                f"治法:在 docs/decisions/DEC-{num:03d}-*.md 头部加被动横幅(先例 = DEC-128 头部的 DEC-132 横幅)"
            )

    # ── 格⑤ · 哲学层镜像(doc↔doc · 40.2 镜像对第二对)──
    try:
        reds += check_philosophy_mirror(
            _CLAUDE_MD_PATH.read_text(encoding="utf-8", errors="replace"),
            _SOUL_PATH.read_text(encoding="utf-8", errors="replace"),
        )
    except OSError as e:
        warnings.append(f"格⑤: 读不到 CLAUDE.md / SYSTEM_SOUL.md ⇒ 本格跳过(不等于没有漂移):{e}")

    # ── 格⑥ · 自由度账(F4 · 2026-10-14 · 只核号 ≥ FREEDOM_LEDGER_FROM 的档案)──
    reds += check_freedom_ledger(dossiers, full_reader or _read_dossier_full)

    # ── 格⑦ · ① 基石逐号复审(DEC-315 M1 · 2026-10-29)──
    r7, w7 = check_foundation(index_text)
    reds += r7
    warnings += w7

    # ── 格⑧ · 对象账两节(W9 · DEC-338 · 2026-11-23 · 只核号 ≥ OBJECT_LEDGER_FROM 的档案)──
    reds += check_object_sections(dossiers, full_reader or _read_dossier_full)
    return reds, warnings


# ══════════════════════════════════════════════════════════════════════════════
# 格⑦ · ① 基石逐号复审(2026-10-29 · DEC-315 M1 · 审计 AUDIT-2026-10-29-early-design-burden §0 原因 1)
# ══════════════════════════════════════════════════════════════════════════════
# 病:「① 永久基石 · 不变」约 40 个号以号段书写(`001-012`),按单号 grep 查不到;格④ 只在「代码里写了撤销声明」时
# 才要横幅 ⇒ 被载体换代(Cowork → Claude Code)或被别的 DEC 顺带带走的前提**永远不触发**。2026-10-29 逐号复核:
# 约一半的号前提已死或半死(DuckDB 06-17 退役 · 质量门脚本从没建成 · 推送前钩子仓库没远程 …),而 ① 段写着「不变」。
# 治:① 段逐号一行「前提 + 前提点名的对象 + 复审日」,本格机器核对象还在不在 —— 不在 ⇒ 红(该号该移出 ①、给档案加横幅);
# 到复审日 ⇒ 列出(周锚日系统维护会复核);号段写法 ⇒ 红。
# ⚠️ 判据无法区分:对象在 ≠ 前提成立(文件还在而用法变了 —— 那一半靠复审日逼人回头看);
#    对象选得太宽(写个永远在的目录)本格永远绿 —— 选对象是判断(档 4),本格只核「选了的那个还在」。
FOUNDATION_ROW_RE = re.compile(r"^\|\s*(\d{3})\s*\|")
_FOUNDATION_RANGE_RE = re.compile(r"`\d{3}\s*-\s*\d{3}`")
_FOUNDATION_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_OBJ_TOKEN_RE = re.compile(r"`([^`]+)`")


def foundation_section(index_text: str) -> list[str] | None:
    """INDEX 里 ① 段的行(从 `**①` 开头那行到 `**②` 开头那行之前)· 找不到 ⇒ None."""
    lines = index_text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.startswith("**①")), None)
    if start is None:
        return None
    out: list[str] = []
    for ln in lines[start:]:
        if ln.startswith("**②"):
            break
        out.append(ln)
    return out


def _dep_present(pyproject_text: str, name: str) -> bool:
    """`pyproject.toml` 文本里有没有这个依赖(`"name>=…"` / `"name[extra]…"` · `-` 与 `_` 同视 · 大小写不敏感)."""
    pat = "[-_]".join(re.escape(part) for part in re.split(r"[-_]", name))
    return bool(
        re.search(r"[\"']" + pat + r"(?:\[[^\]]*\])?\s*(?:[<>=!~;@]|[\"'])", pyproject_text, re.I)
    )


def eval_foundation_object(obj: str, root: Path) -> str | None:
    """一个对象还在吗 · 在 ⇒ None;不在 ⇒ 一句为什么(纯读)."""
    if obj.startswith(("dep:", "nodep:")):
        kind, _, name = obj.partition(":")
        try:
            py = (root / "pyproject.toml").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "读不到 pyproject.toml"
        have = _dep_present(py, name.strip())
        if kind == "dep" and not have:
            return f"依赖 {name} 不在 pyproject.toml"
        if kind == "nodep" and have:
            return f"依赖 {name} 出现在 pyproject.toml(本该没有)"
        return None
    if obj.startswith("has:"):
        file, sep, phrase = obj[4:].partition("::")
        if not sep or not phrase:
            return "has: 写法要 `has:<文件>::<一句>`"
        try:
            text = (root / file).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return f"文件 {file} 不在"
        return None if phrase in text else f"{file} 里没有「{phrase}」"
    return None if (root / obj).exists() else f"路径 {obj} 不在"


def check_foundation(
    index_text: str, root: Path | None = None, today: date | None = None
) -> tuple[list[str], list[str]]:
    """格⑦:① 段逐号核对象 · 返回 (reds, warnings)(纯函数 · 自测注入 root / today)."""
    root = root or _PROJECT_ROOT
    today = (
        today or datetime.now(ZoneInfo("Asia/Shanghai")).date()
    )  # 本机是本地钟 ⇒ 复审日按北京日期算
    reds: list[str] = []
    warns: list[str] = []
    sec = foundation_section(index_text)
    if sec is None:
        return ["格⑦: INDEX 里找不到「**①」段 —— 判据面塌了,不是「没有漂移」"], []
    body = "\n".join(sec)
    for m in _FOUNDATION_RANGE_RE.finditer(body):
        reds.append(
            f"格⑦: ① 段用了号段写法 {m.group(0)} —— 逐号一行(按单号 grep 查得到 · DEC-315 M1)"
        )
    rows = [ln for ln in sec if FOUNDATION_ROW_RE.match(ln)]
    if not rows:
        reds.append("格⑦: ① 段没有逐号行(`| NNN | 前提 | 对象 | 复审日 |`)—— 判据面塌了")
    for ln in rows:
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        num = cells[0]
        if len(cells) < 4:
            reds.append(f"格⑦: DEC-{num} ① 行不是四列(前提 · 对象 · 复审日):{ln[:80]}")
            continue
        objs = _OBJ_TOKEN_RE.findall(cells[2])
        if not objs:
            reds.append(
                f"格⑦: DEC-{num} ① 行没写对象 —— 前提点名的东西写不出来 = 还没想清楚它靠什么成立"
            )
        for o in objs:
            why = eval_foundation_object(o, root)
            if why:
                reds.append(
                    f"格⑦: DEC-{num} ① 前提的对象不在({why})⇒ 前提死了:移出 ① 段(③ / ④)并给档案加被动横幅,别换个对象糊过去"
                )
        due = cells[3]
        if not _FOUNDATION_DATE_RE.match(due):
            reds.append(f"格⑦: DEC-{num} ① 行复审日不是 YYYY-MM-DD:{due!r}")
            continue
        try:
            due_d = date.fromisoformat(due)
        except ValueError:
            reds.append(f"格⑦: DEC-{num} ① 行复审日不是有效日期:{due!r}")
            continue
        if due_d <= today:
            warns.append(
                f"格⑦w: DEC-{num} 到复审日 {due}(逐个对象与前提再核一遍 · 复核完把复审日往后挪 · 周锚日系统维护会)"
            )
    return reds, warns


# ══════════════════════════════════════════════════════════════════════════════
# 格⑥ · 自由度账(2026-10-14 · W2-2 · RETRO-2026-10-14 F4 · 铁律 48 第 3 档)
# ══════════════════════════════════════════════════════════════════════════════
# 病(两个月 12 次 · RETRO §1 F4):每次失误治成「再加一条条款 / 字段 / 拒收 / 特判」,每条单看都合法,
# **合力**把系统改成另一个东西 —— DEC-212→218→227 把候选面变成全点火(DEC-233)、
# DEC-283→284→285→286 把执行官变成填表员(DEC-287 §0)。47.1 D7 写了两个月「修复轨迹」这一维,
# 而它**没有分子**:没有任何东西记下「这个 DEC 把谁的裁量往哪推了几条」,D7 只能靠人回忆。
# ⇒ 每个新 DEC 落档时答三格(庭 / 执行官 / 机器 各 +n / −n),周会按月念累计(`--freedom-tally`)。
#
# 🔴 起点按**档案号**判,不按日期:号必在文件名里(`DEC-NNN-…`),日期不一定在
#    (`DEC-050-skill-standard-template.md` 就没有)。287 = 本格建成当天(2026-10-14)正在施工的拍板包,
#    287 / 288 当场补节作样板;老档案不追溯(280 余份追溯 = 常态红 = 没有检查器 · DEC-196)。
#    ⚠️ 本值是**范围起点**不是可调判据 —— 往小改 = 追溯老档案(必常态红),往大改 = 放过新档案;
#    两个方向都是把本格改坏,所以它不该随读数调,只在「本格整体退役」时动。
FREEDOM_LEDGER_FROM = 287
#: 三格(顺序即印出顺序 · 与 `_TEMPLATE.md` 同名节的表行一一对应 · 自测「模板照填 ⇒ 不红」钉住两边)
FREEDOM_ROLES: tuple[str, ...] = ("庭", "执行官", "机器")
_RE_MD_HEADING = re.compile(r"^(#{1,6})\s")
_RE_FREEDOM_HEADING = re.compile(r"^(#{2,6})\s+.*自由度账")
#: 计数格:`+12 / −13`(加号 / 减号的全角与几种破折号都认 —— 中文输入法会打出哪一个不由人定)
_RE_FREEDOM_COUNT = re.compile(r"^[+＋]\s*(\d+)\s*/\s*[-−–—－]\s*(\d+)$")
_RE_FILE_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})\.md$")
TEMPLATE_PATH = DECISIONS_DIR / "_TEMPLATE.md"


def _md_cells(row: str) -> list[str]:
    """一行 markdown 表格 → 单元格(去 `*` / 反引号 · 首尾空白);不是表格行返空"""
    s = row.strip()
    if not s.startswith("|"):
        return []
    return [re.sub(r"[*`]", "", c).strip() for c in s.strip("|").split("|")]


def _is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(c and set(c) <= set("-: ") for c in cells)


def freedom_ledger_section(text: str) -> list[str] | None:
    """「自由度账」那一节的正文行(到下一个同级或更高级标题为止);没有这一节返 None"""
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = _RE_FREEDOM_HEADING.match(ln)
        if not m:
            continue
        level = len(m.group(1))
        body: list[str] = []
        for ln2 in lines[i + 1 :]:
            h = _RE_MD_HEADING.match(ln2)
            if h and len(h.group(1)) <= level:
                break
            body.append(ln2)
        return body
    return None


def parse_freedom_ledger(text: str) -> tuple[dict[str, tuple[int, int]], list[str]]:
    """解析自由度账 → ({角色: (加, 减)}, 问题清单)· 检查 / 累计 / 自测共用这一份(不各写各的)。

    表头必须有一列含「拍板」(点名是哪条拍板);计数列 = 表头含(略)或「加」的那一列;说明 = 最后一列。
    """
    sec = freedom_ledger_section(text)
    if sec is None:
        return {}, ["缺「自由度账」节"]
    header: list[str] | None = None
    counts: dict[str, tuple[int, int]] = {}
    problems: list[str] = []
    seen: set[str] = set()
    for ln in sec:
        cells = _md_cells(ln)
        if not cells or _is_separator(cells):
            continue
        if header is None:
            header = cells
            continue
        role = next((r for r in FREEDOM_ROLES if cells[0].startswith(r)), None)
        if role is None or role in seen:
            continue
        seen.add(role)
        i_cnt = next((i for i, h in enumerate(header) if "+" in h or "加" in h), None)
        i_ref = next((i for i, h in enumerate(header) if "拍板" in h), None)
        if i_cnt is None or i_ref is None:
            problems.append("表头缺「+加 / −减」列或「拍板」列(格式见 _TEMPLATE.md)")
            break
        cnt = cells[i_cnt] if i_cnt < len(cells) else ""
        m = _RE_FREEDOM_COUNT.match(cnt)
        if not m:
            problems.append(f"「{role}」格计数不是 +n / −n(现写「{cnt or '空'}」)")
            continue
        add, sub = int(m.group(1)), int(m.group(2))
        counts[role] = (add, sub)
        ref = cells[i_ref] if i_ref < len(cells) else ""
        if (add or sub) and not ref:
            problems.append(f"「{role}」格 +{add} / −{sub} 没点名是哪几条拍板")
        note = cells[-1] if len(cells) > max(i_cnt, i_ref) + 1 else ""
        if len(note) < 6 or ("<" in note and ">" in note):
            problems.append(f"「{role}」格缺一句人话说明(把谁的裁量往哪推)")
    if header is None:
        problems.append("「自由度账」节里没有表格")
    for r in FREEDOM_ROLES:
        if r not in seen and header is not None:
            problems.append(f"缺「{r}」行")
    return counts, problems


def check_freedom_ledger(dossiers: dict[int, list[Path]], read_full) -> list[str]:
    """格⑥:号 ≥ FREEDOM_LEDGER_FROM 的档案必须带合格的自由度账(老档案不追溯)"""
    reds: list[str] = []
    for num in sorted(n for n in dossiers if n >= FREEDOM_LEDGER_FROM):
        _counts, problems = parse_freedom_ledger(read_full(dossiers[num]))
        if problems:
            reds.append(
                f"格⑥: DEC-{num:03d} 自由度账不合格 —— {' · '.join(problems[:4])} ⇒ "
                f"照 docs/decisions/_TEMPLATE.md「自由度账」节补(号 ≥ {FREEDOM_LEDGER_FROM} 必带 · "
                f"老档案不追溯 · F4)"
            )
    return reds


# ══════════════════════════════════════════════════════════════════════════════
# 格⑧ · 对象账两节(2026-11-23 · 重大修复 W9 · DEC-338 · 设计稿 W0-SPEC §8.4)
# ══════════════════════════════════════════════════════════════════════════════
# 病:同一个对象住在十几类载体里,规则有唯一的家而对象没有 ⇒ 每次退役 / 改造靠人搜全副本,必漏;每次修复都在加东西,
# 删得少 ⇒ 载体只增不减。⇒ 号 ≥ `OBJECT_LEDGER_FROM` 的档案必须带两节:「动了哪些对象 · 逐载体结论」
# (合入门 `scripts/audit_object_registry.py --touched` 按它对账)与「删了什么 · 净减账」(贴 `scripts/net_delta_ledger.py` 的表)。
# 本格只核**节在且非空**(模板占位 `<…>` · 引用块说明 · 加粗标签行不算内容);逐载体结论对不对归 `--touched`,
# 净增有没有理由是人读(净减账不设红线 · §8.5)。起点同格⑥:按档案号判 · 老档案不追溯。
# 🆕 2026-11-23 主会话定:另核「首用点」节**在**(内容可以是「无」· 一条一行 `- [ ] <键>:<怎么核>` ·
#   `scripts/register_first_use_points.py` 登台账 · 它照旧按「标题含首用点」认)。
OBJECT_LEDGER_FROM = 338
_RE_OBJECTS_HEADING = re.compile(r"^(#{2,6})\s+.*动了哪些对象")
_RE_NET_DELTA_HEADING = re.compile(r"^(#{2,6})\s+.*删了什么.*净减账")
_RE_FIRST_USE_HEADING = re.compile(r"^(#{2,6})\s+.*首用点")
_RE_PLACEHOLDER = re.compile(r"<[^<>\n]*>")
_RE_BOLD_LABEL = re.compile(r"^\*\*[^*]+\*\*.*[::]$")


def _named_section(text: str, heading_re: re.Pattern[str]) -> list[str] | None:
    """标题匹配 `heading_re` 的那一节正文(到下一个同级或更高级标题为止);没有返 None."""
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = heading_re.match(ln)
        if not m:
            continue
        level = len(m.group(1))
        body: list[str] = []
        for ln2 in lines[i + 1 :]:
            h = _RE_MD_HEADING.match(ln2)
            if h and len(h.group(1)) <= level:
                break
            body.append(ln2)
        return body
    return None


def objects_section(text: str) -> list[str] | None:
    """「动了哪些对象 · 逐载体结论」节正文(`audit_object_registry --touched` 与写入门共用这一份)."""
    return _named_section(text, _RE_OBJECTS_HEADING)


def net_delta_section(text: str) -> list[str] | None:
    """「删了什么 · 净减账」节正文."""
    return _named_section(text, _RE_NET_DELTA_HEADING)


def first_use_section(text: str) -> list[str] | None:
    """「首用点」节正文(格⑧ 与写入门只核在不在 · 内容可以是「无」)."""
    return _named_section(text, _RE_FIRST_USE_HEADING)


def section_has_content(lines: list[str] | None) -> bool:
    """节里有没有真内容:去掉空行 · 引用块说明 · 标题 · 加粗标签行(`**删了什么**:`)· 带模板占位 `<…>` 的行之后还剩一行."""
    for ln in lines or []:
        s = ln.strip()
        if (
            not s
            or s.startswith((">", "#"))
            or _RE_PLACEHOLDER.search(s)
            or _RE_BOLD_LABEL.match(s)
        ):
            continue
        return True
    return False


def check_object_sections(dossiers: dict[int, list[Path]], read_full) -> list[str]:
    """格⑧:号 ≥ OBJECT_LEDGER_FROM 的档案必须带「动了哪些对象」「删了什么 · 净减账」两节且非空 + 「首用点」节在(老档案不追溯)"""
    reds: list[str] = []
    for num in sorted(n for n in dossiers if n >= OBJECT_LEDGER_FROM):
        text = read_full(dossiers[num])
        problems = []
        for name, finder in (
            ("动了哪些对象 · 逐载体结论", objects_section),
            ("删了什么 · 净减账", net_delta_section),
        ):
            sec = finder(text)
            if sec is None:
                problems.append(f"缺「{name}」节")
            elif not section_has_content(sec):
                problems.append(f"「{name}」节是空的(只有模板占位 / 说明)")
        if first_use_section(text) is None:
            problems.append("缺「首用点」节(没有首用点写「无」)")
        if problems:
            reds.append(
                f"格⑧: DEC-{num:03d} {' · '.join(problems)} ⇒ 照 docs/decisions/_TEMPLATE.md 同名节补"
                f"(号 ≥ {OBJECT_LEDGER_FROM} 必带 · 老档案不追溯 · W9)"
            )
    return reds


def freedom_tally(
    dossiers: dict[int, list[Path]], read_full=None, since: str | None = None
) -> dict:
    """三格累计读数(周会按月念 · 47.1 D7 的分子)· 只读 · 不合格的档案照列并标问题"""
    read_full = read_full or _read_dossier_full
    rows: list[dict] = []
    total = {r: [0, 0] for r in FREEDOM_ROLES}
    for num in sorted(n for n in dossiers if n >= FREEDOM_LEDGER_FROM):
        m = _RE_FILE_DATE.search(dossiers[num][0].name)
        day = m.group(1) if m else None
        if since and day and day < since:
            continue
        counts, problems = parse_freedom_ledger(read_full(dossiers[num]))
        for r, (a, s) in counts.items():
            total[r][0] += a
            total[r][1] += s
        rows.append({"dec": num, "date": day, "counts": counts, "problems": problems})
    return {
        "from_dec": FREEDOM_LEDGER_FROM,
        "since": since,
        "rows": rows,
        "total": {r: {"add": a, "sub": s, "net": a - s} for r, (a, s) in total.items()},
    }


def _print_tally(t: dict) -> None:
    def fmt(c: tuple[int, int] | None) -> str:
        return "—" if c is None else f"+{c[0]} / −{c[1]}"

    since = f" · 起 {t['since']}" if t["since"] else ""
    print(f"自由度账三格累计(DEC ≥ {t['from_dec']}{since})· 计数规则 = _TEMPLATE.md 同名节")
    print("| DEC | 日期 | " + " | ".join(FREEDOM_ROLES) + " | 问题 |")
    print("|---|---|" + "---|" * len(FREEDOM_ROLES) + "---|")
    for r in t["rows"]:
        cells = " | ".join(fmt(r["counts"].get(role)) for role in FREEDOM_ROLES)
        print(
            f"| DEC-{r['dec']:03d} | {r['date'] or '?'} | {cells} | {' · '.join(r['problems']) or ''} |"
        )
    tot = " | ".join(
        f"+{v['add']} / −{v['sub']}(净 {v['net']:+d})".replace("-", "−")
        for v in t["total"].values()
    )
    print(f"| **合计** | | {tot} | |")
    print(
        "读法:净值为负 = 这一格的裁量变宽(条款撤得比加得多);机器格净正 = 判断从人 / LLM 移进程序。"
    )
    print("方向对不对不由本表判 —— 本表只给分子,读的人对照这段时间的结果读数下结论。")


# ══════════════════════════════════════════════════════════════════════════════
# 格⑤ · 哲学层镜像(2026-09-03 · PLAN 9.6 ② · 铁律 40.2 镜像对的第二对机器面)
# ══════════════════════════════════════════════════════════════════════════════
# 前四格全是 DEC ↔ DEC / code ↔ DEC。**40.2 镜像对表里最贵的那一对一直没有机器面**:
# 哲学层的**原则句**同时住在 `CLAUDE.md`(每条一句)与 `SYSTEM_SOUL.md`(唯一全文),
# 而 2026-08-31 消灭镜像对那次的记录写得很清楚 —— **它当天就在漂**:
# SOUL 那一版第 4 条还写着已退役的两个闸名、第 7 条缺 DEC-206 扩解、第 3 条落后于 DEC-171。
#
# 🔴 判据锚在**粗体标题**上,不锚在整句上:整句会随每次 DEC 改写(那是正常演进),
#    而**一条原则的名字**改了却只改一边,才是漂移。⇒ 比对名字,不比对正文。
#    (子串匹配:`CLAUDE.md` 的「期望值机器」在 SOUL 里写作
#     「把研究优势转化为可度量的超额收益是主要职责(**期望值机器**)」——那是同一条,不是漂。)
#
# 🔴 第三小格 = **SOUL 自称版本号唯一**。首跑实测抓到**三个**:
#    `:1` 标题 `**v3.1**` / `:11` 一句话段 `v3.5 update` / `:370` 「本文档版本」`**v3.0**`
#    —— 一份文件同时自称三个版本,**读者按哪个都可能是错的**,而没有任何东西会报错。
#    ⚠️ 只收「**自称本文档版本**」的三种位置,不收正文里的历史流水
#    (`## 系统总览(… 2026-08-10 v3.0 改述式 …)` 是在讲一次改版史,不是自报版本)。
_SOUL_PATH = _PROJECT_ROOT / "docs" / "SYSTEM_SOUL.md"
_CLAUDE_MD_PATH = _PROJECT_ROOT / "CLAUDE.md"
_RE_PHIL_HEADING = re.compile(r"^##+\s*哲学层\s*7\s*条")
_RE_PHIL_ITEM = re.compile(r"^\s*([1-7])\.\s*\*\*(.+?)\*\*")
_RE_SOUL_TITLE_VER = re.compile(r"^#\s.*?\*\*v(\d+\.\d+)\*\*")
#: ⚠️ **必须限定「紧挨」** —— `.*?` 会让一句长订正注(「原写…页脚『本文档版本』v3.0…」)
#    也被判成一次自报版本。2026-09-03 收敛 SOUL 版本号时当场撞到:**守卫打中了修复文本本身**
#    (铁律 38④ 第 N 次)。⇒ 版本号必须在「本文档版本」之后 12 个字符内。
_RE_SOUL_DOC_VER = re.compile(r"本文档版本[^\n]{0,12}?v(\d+\.\d+)")
_RE_SOUL_SECTION_VER = re.compile(r"^##\s.*?\bv(\d+\.\d+)\s*update")
_RE_SOUL_LATEST_VER = re.compile(r"^>\s*\*\*最新更新\*\*.*?\bv(\d+\.\d+)")


def _philosophy_section(text: str) -> str:
    """`哲学层 7 条` 那一节的正文(到下一个同级标题为止)"""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if _RE_PHIL_HEADING.match(ln)), None)
    if start is None:
        return ""
    level = len(lines[start]) - len(lines[start].lstrip("#"))
    for j in range(start + 1, len(lines)):
        ln = lines[j]
        if ln.startswith("#") and (len(ln) - len(ln.lstrip("#"))) <= level:
            return chr(10).join(lines[start:j])
    return chr(10).join(lines[start:])


def check_philosophy_mirror(claude_text: str, soul_text: str) -> list[str]:
    """格⑤ 三小格 —— 返回红条清单(可注入文本,自测走同一出口)"""
    reds: list[str] = []
    c_sec, s_sec = _philosophy_section(claude_text), _philosophy_section(soul_text)
    if not c_sec:
        reds.append("格⑤: `CLAUDE.md` 里找不到「哲学层 7 条」节 —— 判据面塌了,不是「没有漂移」")
        return reds
    if not s_sec:
        reds.append("格⑤: `SYSTEM_SOUL.md` 里找不到「哲学层 7 条」节(唯一全文应在那里)")
        return reds

    c_items = {int(m.group(1)): m.group(2) for m in _RE_PHIL_ITEM.finditer(c_sec) if m}
    c_items = {}
    for line in c_sec.splitlines():
        m = _RE_PHIL_ITEM.match(line)
        if m:
            c_items[int(m.group(1))] = m.group(2)
    if len(c_items) != 7:
        reds.append(
            f"格⑤a: `CLAUDE.md` 哲学层解析出 {len(c_items)} 条(应为 7)—— 编号或粗体形状变了"
        )
    s_titles: list[str] = []
    for line in s_sec.splitlines():
        m = _RE_PHIL_ITEM.match(line)
        if m:
            s_titles.append(m.group(2))
    if len(s_titles) != 7:
        reds.append(f"格⑤a: `SYSTEM_SOUL.md` 哲学层解析出 {len(s_titles)} 条(应为 7)")
    for n, title in sorted(c_items.items()):
        # 粗体标题里的 markdown 强调符去掉再比(两边加粗粒度不同是排版差异,不是漂移)
        key = re.sub(r"[*`]", "", title).strip()
        if key not in re.sub(r"[*`]", "", s_sec):
            reds.append(
                f"格⑤a: `CLAUDE.md` 哲学第 {n} 条「{key}」在 `SYSTEM_SOUL.md` 同名节里找不到 —— "
                f"哲学层唯一全文在 SOUL,改了 CLAUDE 没改 SOUL(或反过来)= 40.2 镜像对漂移"
            )

    # ── ⑤c · SOUL 自称版本号唯一 ──
    vers: dict[str, list[str]] = {}
    for i, line in enumerate(soul_text.splitlines(), 1):
        for label, pat in (
            ("标题", _RE_SOUL_TITLE_VER),
            ("本文档版本", _RE_SOUL_DOC_VER),
            ("节标题 update", _RE_SOUL_SECTION_VER),
            ("最新更新行", _RE_SOUL_LATEST_VER),
        ):
            m = pat.search(line)
            if m:
                vers.setdefault(m.group(1), []).append(f"{label}@:{i}")
    if len(vers) > 1:
        detail = " · ".join(f"v{v}({','.join(w)})" for v, w in sorted(vers.items()))
        reds.append(
            f"格⑤c: `SYSTEM_SOUL.md` **同时自称 {len(vers)} 个版本号** —— {detail}。"
            f"一份文件自报三个版本,读者按哪个都可能是错的,而没有任何东西会报错。"
            f"治法:版本号只留头部一处,其余改成指针或删掉(铁律 40.3 #1 同族)"
        )
    return reds


def _scan_code_revocations() -> dict[int, list[str]]:
    """扫代码层的撤销声明 → {DEC 号: ["file:line", ...]}(纯读)"""
    out: dict[int, list[str]] = {}
    for d in _CODE_DIRS:
        base = _PROJECT_ROOT / d
        if not base.exists():
            continue
        for f in base.rglob("*.py"):
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "DEC-" not in text:
                continue
            for ln, line in enumerate(text.splitlines(), 1):
                m = _RE_CODE_REVOKE.search(line)
                if not m:
                    continue
                num = next((m.group(g) for g in ("n1", "n2", "n3", "n4") if m.group(g)), None)
                if num is None:
                    continue
                rel = str(f.relative_to(_PROJECT_ROOT)).replace(chr(92), "/")
                if rel.startswith(_FROZEN_PREFIXES):
                    continue
                out.setdefault(int(num), []).append(f"{rel}:{ln}")
    return out


def _selftest() -> int:
    """四个反向注入,四个都必须变红(铁律 38⑤ 反向自测)· 格②另加「一行两个 Y 只一个有横幅」必红与其反向。"""
    index_text = INDEX_PATH.read_text(encoding="utf-8", errors="replace")
    dossiers = _dossier_numbers()
    base_reds, _ = check(index_text, dossiers)
    failures: list[str] = []

    # 注入① 完备性:选一个真实号,从 INDEX 文本里抹掉它的所有出现
    victim = max(dossiers)
    mutated = re.sub(rf"DEC-?{victim:03d}", "DEC-XXX", index_text)
    mutated = re.sub(rf"(?<![\d]){victim:03d}(?![\d])", "XXX", mutated)
    reds1, _ = check(mutated, dossiers)
    if not any(f"格①: DEC-{victim:03d}" in r for r in reds1):
        failures.append(f"注入①(抹掉 DEC-{victim:03d})未变红")

    # 注入② 被动横幅:对 INDEX 里第一条「已被 DEC-Y」配对,让被改方档案头读出来为空
    #   (选号与检查共用 `_banner_pairs` —— 两边判据一分叉,注入选中的号检查器根本不核,注入当场不变红)
    target_x = None
    for row in index_text.splitlines():
        cands = sorted({x for x, _y in _banner_pairs(row)} & set(dossiers))
        if cands:
            target_x = cands[0]
            break
    if target_x is None:
        failures.append("注入② 找不到任何「已被 DEC-Y」标注行——INDEX 形态变了,检查器需跟进")
    else:

        def _blank_head(paths: list[Path], _x=target_x) -> str:
            nums = {int(re.match(r"DEC-(\d{3})", p.name).group(1)) for p in paths}  # type: ignore[union-attr]
            return (
                ""
                if _x in nums
                else "\n".join(
                    p.read_text(encoding="utf-8", errors="replace")[:4000] for p in paths
                )
            )

        reds2, _ = check(index_text, dossiers, head_reader=_blank_head)
        if not any(f"格②: INDEX 标注 DEC-{target_x:03d}" in r for r in reds2):
            failures.append(f"注入②(清空 DEC-{target_x:03d} 档案头)未变红")

    # 🔴 注入②b(2026-09-18 · pending_work #692)· 一行两个「已被 DEC-Y」、只有一个有横幅 ⇒ 必须红。
    #   旧判据「任一 Y 在被改方头部就放行」下这条是**绿**的 —— 没横幅的那个 Y 躲在有横幅的那个后面。
    #   造条件不动生产文件(铁律 38⑤-a):INDEX 文本尾部追加一条合成行,档案头读真实头部。
    pair_ok = None
    for row in index_text.splitlines():
        for x, y in _banner_pairs(row):
            if x in dossiers and re.search(rf"DEC-?{y:03d}(?!\d)", _read_dossier_head(dossiers[x])):
                pair_ok = (x, y)
                break
        if pair_ok:
            break
    if pair_ok is None:
        failures.append(
            "注入②b 找不到任何「已被 DEC-Y」且横幅在的配对——INDEX 形态变了,检查器需跟进"
        )
    else:
        bx, by_ok = pair_ok
        head_bx = _read_dossier_head(dossiers[bx])

        def _in_head(n: int, _h: str = head_bx) -> bool:
            return bool(re.search(rf"DEC-?{n:03d}(?!\d)", _h))

        by_missing = next(
            (n for n in sorted(dossiers, reverse=True) if n != bx and not _in_head(n)), None
        )
        by_ok2 = next((n for n in sorted(dossiers) if n not in (bx, by_ok) and _in_head(n)), by_ok)
        if by_missing is None:
            failures.append(f"注入②b 找不到 DEC-{bx:03d} 头部没提到的号——自测造不出条件")
        else:
            _bad_row = (
                f"\n| **{bx:03d}** | 自测合成行 · 已被 DEC-{by_ok:03d} 改(档案已加横幅)"
                f" · 已被 DEC-{by_missing:03d} 改(档案已加横幅) |\n"
            )
            reds2b, _ = check(index_text + _bad_row, dossiers)
            if not any(
                f"格②: INDEX 标注 DEC-{bx:03d}" in r and f"DEC-{by_missing:03d}" in r
                for r in reds2b
            ):
                failures.append(
                    f"注入②b(一行两个 Y:DEC-{by_ok:03d} 有横幅 / DEC-{by_missing:03d} 没有)未变红"
                    " ⇒ 没横幅的 Y 又能躲在有横幅的 Y 后面了"
                )
            # 反向的反向:同形合成行、两个 Y 都有横幅 ⇒ 这个被改方的格② 红条数必须**不增加**
            #   (只测「能变红」抓不到「永远变红」—— 那同样是坏掉的守卫)
            _ok_row = (
                f"\n| **{bx:03d}** | 自测合成行 · 已被 DEC-{by_ok:03d} 改(档案已加横幅)"
                f" · 已被 DEC-{by_ok2:03d} 改(档案已加横幅) |\n"
            )
            _tag = f"格②: INDEX 标注 DEC-{bx:03d}"
            reds2c, _ = check(index_text + _ok_row, dossiers)
            if sum(_tag in r for r in reds2c) > sum(_tag in r for r in base_reds):
                failures.append(
                    f"格② 恒红:DEC-{bx:03d} 合成行两个 Y(DEC-{by_ok:03d} / DEC-{by_ok2:03d})"
                    "头部都有仍报红 ⇒ 逐个核把有横幅的也判成缺"
                )

    # 注入③ 行标注:伪造一份档案头声明 supersede 一个「INDEX 干净行」的号
    clean_x = None
    for num in sorted(dossiers):
        rows = [
            ln
            for ln in index_text.splitlines()
            if re.search(rf"(?<![\d])(?:DEC-?)?{num:03d}(?![\d])", ln)
        ]
        if rows and not any(any(mark in ln for mark in PASSIVE_MARKS) for ln in rows):
            clean_x = num
            break
    if clean_x is None:
        failures.append("注入③ 找不到干净行号——形态变了需跟进")
    else:
        fake_y = max(dossiers)
        fake = dict(dossiers)

        def _fake_head(paths: list[Path], _y=fake_y, _x=clean_x) -> str:
            nums = {int(re.match(r"DEC-(\d{3})", p.name).group(1)) for p in paths}  # type: ignore[union-attr]
            base = "\n".join(
                "\n".join(p.read_text(encoding="utf-8", errors="replace").splitlines()[:HEAD_LINES])
                for p in paths
            )
            if _y in nums:
                return base + f"\nsupersede DEC-{_x:03d}"
            return base

        reds3, _ = check(index_text, fake, head_reader=_fake_head)
        if not any(f"supersede DEC-{clean_x:03d}" in r for r in reds3):
            failures.append(f"注入③(伪造 DEC-{fake_y:03d} 头部 supersede DEC-{clean_x:03d})未变红")

    print(f"[selftest] 基线红 {len(base_reds)} 条(自测不评判基线,只验注入必红)")
    if failures:
        print("[selftest FAIL] 检查器自身失效:")
        for f in failures:
            print("  -", f)
        return 1
    # 注入④ 代码撤销回写:伪造一条「代码说 DEC-X 的一部分已撤销」而档案头为空
    v4 = min(dossiers)

    def _blank_v4(paths: list[Path], _x=v4) -> str:
        nums = {int(re.match(r"DEC-(\d{3})", p.name).group(1)) for p in paths}  # type: ignore[union-attr]
        return "" if _x in nums else "已被 supersede"

    reds4, _ = check(
        index_text,
        dossiers,
        head_reader=_blank_v4,
        code_revocations={v4: ["fake/injected.py:1"]},
    )
    if not any(f"格④: 代码里写着 DEC-{v4:03d}" in r for r in reds4):
        failures.append(f"注入④(伪造 DEC-{v4:03d} 代码撤销 + 空档案头)未变红")

    # 反向的反向:同样的代码撤销,但档案头**有**横幅 ⇒ 必须**不**红
    #   (只测「能变红」的自测抓不到「永远变红」——那同样是坏掉的守卫)
    reds4b, _ = check(index_text, dossiers, code_revocations={v4: ["fake/injected.py:1"]})
    if any(f"格④: 代码里写着 DEC-{v4:03d}" in r for r in reds4b):
        failures.append(f"格④ 恒红:DEC-{v4:03d} 档案头有横幅仍报红 ⇒ 判据永远为真")

    # ── 格⑤ 双半自测(2026-09-03)· 全部走 `check_philosophy_mirror` 同一出口,不喂中间态 ──
    _c_ok = (
        "## 哲学层 7 条(不可变)\n"
        + "".join(f"{i}. **原则{i}**:某某。\n" for i in range(1, 8))
        + "\n## 别的节\n"
    )
    _s_ok = (
        "# 系统灵魂 · **v9.9**\n\n"
        "## 哲学层 7 条(红色不可变)\n"
        + "".join(f"{i}. **原则{i}**:某某的完整全文。\n" for i in range(1, 8))
        + "\n## 别的节\n"
    )
    if check_philosophy_mirror(_c_ok, _s_ok):
        print("[dbg]", check_philosophy_mirror(_c_ok, _s_ok))
        failures.append("格⑤ 恒红:两边完全一致的合成样本仍报红 ⇒ 判据永远为真")
    # ⑤a 正向:改掉 SOUL 里第 3 条的名字 ⇒ 必须红
    if not any(
        "格⑤a" in r
        for r in check_philosophy_mirror(_c_ok, _s_ok.replace("**原则3**", "**改了名**"))
    ):
        failures.append("注入⑤a(SOUL 单边改一条原则的名字)未变红 ⇒ 镜像对那一格是摆设")
    # ⑤c 正向:让 SOUL 同时自称两个版本 ⇒ 必须红
    if not any(
        "格⑤c" in r
        for r in check_philosophy_mirror(_c_ok, _s_ok + "\n**本文档版本**:**v8.8**(旧)\n")
    ):
        failures.append("注入⑤c(SOUL 自称两个版本号)未变红")
    # ⑤c 反向:正文里出现历史版本流水(不是自报版本)⇒ 必须**不**红
    if any(
        "格⑤c" in r
        for r in check_philosophy_mirror(_c_ok, _s_ok + "\n## 系统总览(2026-08-10 v3.0 改述式)\n")
    ):
        failures.append("格⑤c 误伤:正文里的历史版本流水被当成自报版本 ⇒ 常态红")
    # 🔴 ⑤c 第四格正向(2026-09-07 补):标题与「最新更新」行各说一个版本 ⇒ 必须红。
    #    这一格是**同型复发一次**换来的:病一模一样,只是从「本文档版本」换到了「最新更新」,
    #    而判据当时只收三种位置 ⇒ 报绿。没有这条自测,补的那个正则明天可能被改回去也没人知道。
    if not any(
        "格⑤c" in r
        for r in check_philosophy_mirror(
            _c_ok, _s_ok + "> **最新更新**:**2026-09-04(v3.7 · 改了什么)**\n"
        )
    ):
        failures.append("注入⑤c-第四格(标题 v9.9 而「最新更新」行写 v3.7)未变红 ⇒ 分母又少一项")
    # 🔴 ⑤c 第四格反向:「最新更新」行只写日期与内容、版本号只在标题 ⇒ 必须**不**红
    if any(
        "格⑤c" in r
        for r in check_philosophy_mirror(
            _c_ok, _s_ok + "> **最新更新**:**2026-09-04(改了什么 · 本行不写版本号)**\n"
        )
    ):
        failures.append("格⑤c 误伤:「最新更新」行不写版本号的正确写法被判红 ⇒ 逼人把版本号写回去")

    failures += _selftest_freedom_ledger(index_text, dossiers)
    failures += _selftest_foundation(index_text, dossiers)
    failures += _selftest_object_sections(index_text, dossiers)

    if failures:
        print("[selftest FAIL] 检查器自身失效:")
        for f in failures:
            print("   ·", f)
        return 3
    print(
        "[selftest OK] 四格反向注入全部变红 + 格②b 一行两个 Y 只一个有横幅必红"
        " + 格②c/④/⑤ 反向的反向不红 + 格⑥ 新号缺节必红 / 带节不红 / 老号不核 / 模板原样必红"
        " + 格⑦ 对象不在必红 / 在不红 / 号段必红 / 到复审日只列不红"
        " + 格⑧ 新号缺节 / 空节必红 · 填了不红 · 老号不核 · 模板原样必红 —— 检查器活着"
    )
    return 0


def inject_foundation_row(index_text: str, row: str) -> str:
    """把一行插进真实 INDEX 的 ① 逐号表(表头分隔行之后)· 自测与 pytest 共用 · 找不到表 ⇒ 原样返回."""
    lines = index_text.splitlines()
    sec = foundation_section(index_text) or []
    start = next((i for i, ln in enumerate(lines) if ln.startswith("**①")), None)
    if start is None:
        return index_text
    for k, ln in enumerate(lines[start : start + len(sec)], start):
        if ln.startswith("|---"):
            lines.insert(k + 1, row)
            return "\n".join(lines)
    return index_text


def _selftest_foundation(index_text: str, dossiers: dict[int, list[Path]]) -> list[str]:
    """格⑦ 正反各几条 —— `check_foundation` 出口(合成 INDEX + 临时目录当仓库根)+ **`check()` 真实接线**一条."""
    failures: list[str] = []
    # 🔴 接线(DEC-315 独立评审 9):真实 INDEX 插一行对象不在的 ① 行,经 `check()` 必须出格⑦ 红 ——
    #    只测纯函数的话,`check()` 里那行 `reds += r7` 被删掉,自测照样全绿。
    bad = inject_foundation_row(
        index_text, "| 999 | 自测 | `src/__selftest_missing__.py` | 2099-01-01 |"
    )
    reds_w, _ = check(bad, dossiers, code_revocations=_scan_code_revocations())
    if not any(r.startswith("格⑦: DEC-999") for r in reds_w):
        failures.append(
            "注入⑦-接线(真实 INDEX ① 表插一行对象不在的号)经 check() 未变红 ⇒ 格⑦ 没接进 check()"
        )
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "pyproject.toml").write_text(
            'dependencies = [\n    "loguru>=0.7",\n    "psycopg[binary]>=3.2",\n    "psycopg-pool>=3.2",\n]\n',
            encoding="utf-8",
        )
        (root / "src").mkdir()
        (root / "src" / "keep.py").write_text("x = 1\n", encoding="utf-8")
        (root / "C.md").write_text("禁止接入 Claude API\n", encoding="utf-8")
        today = date(2026, 10, 29)

        def _idx(rows: str) -> str:
            return (
                "**① 基石**\n\n| DEC | 前提 | 对象 | 复审日 |\n|---|---|---|---|\n"
                + rows
                + "\n**② 下一段**\n"
            )

        good = (
            "| 001 | 文件在 | `src/keep.py` | 2027-01-29 |\n"
            "| 002 | 依赖在 | `dep:loguru` · `dep:psycopg` · `dep:psycopg_pool` · `nodep:anthropic` | 2027-01-29 |\n"
            "| 003 | 一句在 | `has:C.md::禁止接入 Claude API` | 2027-01-29 |"
        )
        r, w = check_foundation(_idx(good), root, today)
        if r or w:
            failures.append(f"格⑦ 恒红:全部对象都在的合成样本仍报 {r + w} ⇒ 判据永远为真")
        for label, row in (
            ("路径不在", "| 004 | x | `src/gone.py` | 2027-01-29 |"),
            ("依赖不在", "| 004 | x | `dep:duckdb` | 2027-01-29 |"),
            ("本该没有的依赖出现", "| 004 | x | `nodep:loguru` | 2027-01-29 |"),
            ("文件里没有那一句", "| 004 | x | `has:C.md::禁止系统层时段静默` | 2027-01-29 |"),
            ("没写对象", "| 004 | x | — | 2027-01-29 |"),
            ("复审日写错", "| 004 | x | `src/keep.py` | 下季度 |"),
        ):
            r, _ = check_foundation(_idx(good + "\n" + row), root, today)
            if not any("DEC-004" in x for x in r):
                failures.append(f"注入⑦({label})未变红")
        rng = "**① 基石**\n`001-012` 技术栈基线\n" + _idx(good)[len("**① 基石**\n") :]
        r, _ = check_foundation(rng, root, today)
        if not any("号段" in x for x in r):
            failures.append("注入⑦(① 段写号段 `001-012`)未变红 ⇒ 号段又能回来")
        r, _ = check_foundation(_idx(good) + "\n`001-012` 是 ② 段之后的叙述\n", root, today)
        if any("号段" in x for x in r):
            failures.append("格⑦ 误伤:① 段之外的号段写法被判红 ⇒ ③ ④ ⑤ 段的范围行会常态红")
        r, w = check_foundation(_idx("| 005 | x | `src/keep.py` | 2026-10-01 |"), root, today)
        if r or not any("DEC-005" in x for x in w):
            failures.append(f"格⑦ 到复审日应只列不红:reds={r} warns={w}")
        r, _ = check_foundation("**① 基石**\n没有表\n**② 下一段**\n", root, today)
        if not r:
            failures.append("注入⑦(① 段没有逐号行)未变红 ⇒ 判据面塌了也是绿")
        r, _ = check_foundation("没有 ① 段\n", root, today)
        if not r:
            failures.append("注入⑦(INDEX 里找不到 ① 段)未变红")
    return failures


#: 格⑥ 自测样本 —— 一份**照计数规则填好**的自由度账(不是生产档案 · 生产档案的数由 pytest 另钉)
_FREEDOM_SAMPLE_OK = (
    "# DEC-XXX · 自测样本\n\n## 拍了什么\n\n正文。\n\n"
    "## 9 · 自由度账\n\n"
    "| 谁 | 硬条款 +加 / −减 | 拍板编号 | 一句人话:把谁的裁量往哪推 |\n"
    "|---|:-:|---|---|\n"
    "| 庭 | +1 / −2 | A-1 · A-2 · A-3 | 撤了两条数量格、换一条内容门 —— 庭从凑条数推回答清楚 |\n"
    "| 执行官 | +0 / −0 | | 本 DEC 不涉及执行官的条款 |\n"
    "| 机器 | +1 / −0 | B-1 | 程序多替人做一类决定(自动改腿)|\n"
    "\n## 10 · 回滚\n\n正文。\n"
)


def _selftest_freedom_ledger(index_text: str, dossiers: dict[int, list[Path]]) -> list[str]:
    """格⑥ 正反各几条 —— 全部走 `check()` 同一出口(注入 full_reader),不直接喂解析函数。"""
    failures: list[str] = []
    new_n = max(max(dossiers), FREEDOM_LEDGER_FROM) + 1  # 一个**还不存在**的新号
    old_n = FREEDOM_LEDGER_FROM - 1  # 起点之前的老号(真实存在也没关系:文本由注入决定)
    fake = dict(dossiers)
    fake[new_n] = [DECISIONS_DIR / f"DEC-{new_n:03d}-selftest-2026-10-14.md"]
    fake.setdefault(old_n, [DECISIONS_DIR / f"DEC-{old_n:03d}-selftest.md"])
    revocations = (
        _scan_code_revocations()
    )  # 格④ 输入只扫一次(空 dict 是假值,会被 check 当成「没注入」重扫)

    def _reds6(texts: dict[int, str]) -> list[str]:
        def _full(paths: list[Path]) -> str:
            for n, t in texts.items():
                if any(p.name.startswith(f"DEC-{n:03d}") for p in paths):
                    return t
            return _read_dossier_full(paths)

        reds, _ = check(index_text, fake, full_reader=_full, code_revocations=revocations)
        return [r for r in reds if r.startswith("格⑥")]

    def _hit(reds: list[str], n: int) -> bool:
        return any(f"DEC-{n:03d}" in r for r in reds)

    if not _hit(_reds6({new_n: "# DEC-新 · 无自由度账\n\n## 拍了什么\n正文\n"}), new_n):
        failures.append(f"注入⑥a(新号 DEC-{new_n} 缺「自由度账」节)未变红 ⇒ 格⑥ 是摆设")
    if _hit(_reds6({new_n: _FREEDOM_SAMPLE_OK}), new_n):
        failures.append(f"格⑥ 恒红:新号 DEC-{new_n} 带合格的节仍报红 ⇒ 判据永远为真")
    if _hit(_reds6({old_n: "# DEC-老 · 无自由度账\n"}), old_n):
        failures.append(f"格⑥ 追溯了老号 DEC-{old_n}(起点 {FREEDOM_LEDGER_FROM})⇒ 会常态红")
    for label, mutated in (
        ("执行官格写成模板占位", _FREEDOM_SAMPLE_OK.replace("| +0 / −0 |", "| +? / −? |")),
        ("缺「机器」行", re.sub(r"\| 机器 \|[^\n]*\n", "", _FREEDOM_SAMPLE_OK)),
        ("庭格有加减却没点名拍板", _FREEDOM_SAMPLE_OK.replace("| A-1 · A-2 · A-3 |", "| |")),
        ("说明是模板占位", _FREEDOM_SAMPLE_OK.replace("本 DEC 不涉及执行官的条款", "<一句人话>")),
    ):
        if not _hit(_reds6({new_n: mutated}), new_n):
            failures.append(f"注入⑥({label})未变红")
    # 🔴 模板 ⇄ 判据是一对镜像:模板原样必红(不填就过不了)· 模板照填必不红(表头列判据认得)
    try:
        tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    except OSError:
        failures.append(f"读不到模板 {TEMPLATE_PATH.name} ⇒ 格⑥ 的治法指针指向空处")
    else:
        if not _hit(_reds6({new_n: tpl}), new_n):
            failures.append("模板原样被判合格 ⇒ 没填三格的新 DEC 也能过格⑥")
        filled = re.sub(r"\+\? / −\?", "+1 / −0", tpl)
        filled = re.sub(r"<[^<>\n]*拍板[^<>\n]*>", "X-1", filled)
        filled = re.sub(r"<[^<>\n]*>", "自测照填的一句人话说明", filled)
        if _hit(_reds6({new_n: filled}), new_n):
            failures.append("模板照填仍被判红 ⇒ 模板的表头 / 行名与格⑥ 判据漂了")
    return failures


#: 格⑧ 自测样本 —— 两节都照模板填了(接在格⑥ 样本后面 · 不是生产档案)
_OBJECTS_SAMPLE_OK = (
    _FREEDOM_SAMPLE_OK
    + "\n## 1.7 · 动了哪些对象 · 逐载体结论\n\n- `desk.quick_check`(in_force)\n"
    + "  - `src/core/quick_check.py::quick_check` —— 改了:自测\n"
    + "\n## 1.8 · 删了什么 · 净减账\n\n**删了什么**:\n- 删了一个自测函数\n"
    + "\n## 6 · 首用点\n\n无\n"
)


def _selftest_object_sections(index_text: str, dossiers: dict[int, list[Path]]) -> list[str]:
    """格⑧ 正反各几条 —— 走 `check()` 同一出口(注入 full_reader)· 模板原样必红 · 模板照填必不红."""
    failures: list[str] = []
    new_n = max(max(dossiers), OBJECT_LEDGER_FROM) + 1
    old_n = OBJECT_LEDGER_FROM - 1
    fake = dict(dossiers)
    fake[new_n] = [DECISIONS_DIR / f"DEC-{new_n:03d}-selftest-2026-11-23.md"]
    fake.setdefault(old_n, [DECISIONS_DIR / f"DEC-{old_n:03d}-selftest.md"])
    revocations = _scan_code_revocations()

    def _reds8(texts: dict[int, str]) -> list[str]:
        def _full(paths: list[Path]) -> str:
            for n, t in texts.items():
                if any(p.name.startswith(f"DEC-{n:03d}") for p in paths):
                    return t
            return _read_dossier_full(paths)

        reds, _ = check(index_text, fake, full_reader=_full, code_revocations=revocations)
        return [r for r in reds if r.startswith("格⑧")]

    def _hit(reds: list[str], n: int) -> bool:
        return any(f"DEC-{n:03d}" in r for r in reds)

    ok = _OBJECTS_SAMPLE_OK
    if _hit(_reds8({new_n: ok}), new_n):
        failures.append(f"格⑧ 恒红:新号 DEC-{new_n} 两节都填了仍报红 ⇒ 判据永远为真")
    only_note = ok.replace("- `desk.quick_check`(in_force)\n", "> 只有说明\n").replace(
        "  - `src/core/quick_check.py::quick_check` —— 改了:自测\n", ""
    )
    for label, text in (
        ("缺两节", _FREEDOM_SAMPLE_OK),
        ("缺净减账节", ok.split("## 1.8")[0]),
        ("对象节只有说明", only_note),
        ("净减账只有标签与占位", ok.replace("- 删了一个自测函数", "- <…>")),
        ("缺首用点节", ok.replace("\n## 6 · 首用点\n\n无\n", "")),
    ):
        if not _hit(_reds8({new_n: text}), new_n):
            failures.append(f"注入⑧({label})未变红 ⇒ 格⑧ 是摆设")
    if _hit(_reds8({old_n: "# DEC-老 · 无两节\n"}), old_n):
        failures.append(f"格⑧ 追溯了老号 DEC-{old_n}(起点 {OBJECT_LEDGER_FROM})⇒ 会常态红")
    try:
        tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    except OSError:
        failures.append(f"读不到模板 {TEMPLATE_PATH.name} ⇒ 格⑧ 的治法指针指向空处")
    else:
        if not _hit(_reds8({new_n: tpl}), new_n):
            failures.append("格⑧ 模板原样被判合格 ⇒ 没填两节的新 DEC 也能过")
        filled = re.sub(r"<[^<>\n]*>", "自测照填", tpl)
        if _hit(_reds8({new_n: filled}), new_n):
            failures.append("格⑧ 模板照填仍被判红 ⇒ 模板的节名与格⑧ 判据漂了")
    return failures


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    ap.add_argument("--selftest", action="store_true", help="反向注入自测(铁律 38⑤)")
    ap.add_argument(
        "--freedom-tally",
        action="store_true",
        help="格⑥ 三格累计读数(庭 / 执行官 / 机器 各 +加 / −减 · 周会按月念 · 47.1 D7)",
    )
    ap.add_argument("--since", default=None, help="与 --freedom-tally 合用:只数档案日期 ≥ 此日")
    args = ap.parse_args()

    if not INDEX_PATH.exists() or not DECISIONS_DIR.exists():
        print("[ERROR] docs/DEC_INDEX.md 或 docs/decisions/ 不存在")
        return 2
    if args.selftest:
        return _selftest()
    if args.freedom_tally:
        t = freedom_tally(_dossier_numbers(), since=args.since)
        if args.json:
            print(json.dumps(t, ensure_ascii=False, indent=1))
        else:
            _print_tally(t)
        return 0

    index_text = INDEX_PATH.read_text(encoding="utf-8", errors="replace")
    dossiers = _dossier_numbers()
    reds, warnings = check(index_text, dossiers)

    if args.json:
        print(json.dumps({"reds": reds, "warnings": warnings}, ensure_ascii=False, indent=1))
    else:
        print(
            f"dec_index_check @ {len(dossiers)} 个 DEC 号 / {sum(len(v) for v in dossiers.values())} 份档案"
        )
        for r in reds:
            print("  [RED]", r)
        for w in warnings:
            print("  [warn]", w)
        print(f"结果:红 {len(reds)} · warning {len(warnings)}")
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main())
