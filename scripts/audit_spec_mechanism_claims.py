"""spec / skill 正文里的**机制承诺**与代码事实对账(只读 · 零副作用)

## 它治什么(审计 M9 根因的机器面)

审计 §M9 的根因原句:「**spec 是散文,没有任何检查器核 spec 承诺的机制在不在代码里**」。
两条实证(都是人读了才发现的):

| 编号 | spec 写着 | 代码事实 |
|---|---|---|
| **P-01** | `daily_council/SKILL.md`「编不成的留 kill_materialize **23:45 班**复跑物化」 | 09-02 时 `JOBS.md` 里 `kill_materialize` **只有 19:20 一班**,23:45 那班不存在(1.19 才补上) |
| **P-02 / P-12** | `evidence_pack_render.py`「你填的 T 必须 ≤ `T_max`,否则 RR 不达线、**闸门 15 当场拒收**」 | 闸门 15 从来不按 `T_max` 拒,它只按 `T > 10` 拒;`T_max` 超线**从头到尾是 advisory** |

两条的共同形状:**spec 用陈述句描述了一个机制,而那个机制在代码里不存在或不是那样**。
LLM 读到这种句子**不会报错,它会照着执行** —— P-02 那句直接教裁决庭「T>T_max 会被拒」,
于是庭会自己把 T 改小去凑,而系统从来没打算拒它。

🔴 **为什么必须有机器面**(铁律 43.2):这类句子的唯一发现方式一直是「有人恰好去读代码核了一遍」。
`audit_spec_dead_refs` 治的是**名字**(引用的对象还在不在),本工具治的是**动词**
(承诺的动作发不发生)—— 名字对而动作假,前者一条都报不出来。

## 判据(两类 · 每类都锚在机器清单上)

| 类 | 承诺形态 | 锚 | 真相源 |
|---|---|---|---|
| `job_slot` | 「**23:45 班**」「已挪到 19:20」 | 同窗口内出现的**在册 job 名** | `docs/generated/JOBS.md` cron 表的时刻列 |
| `hard_reject` | 「当场拒收」「直接拒收」「缺则拒」「硬拒」 | 同子句里的**反引号代码符号** | `src/**/*.py` 里所有 `raise` 语句体内出现过的符号 |

`hard_reject` 的判据一句话:**这个承诺提到的符号,有没有任何一个真的出现在某条 `raise` 里**。
- 有 ⇒ 放行(它至少在某处真的拒了);
- 一个都没有 ⇒ 报「spec 说会拒,而代码里没有任何一条 raise 提到它」。

⚠️ **为什么锚必须是「子句里的符号」而不是「闸门 N 有没有 raise」**:
后者是**另一层满足了正面断言**的经典形状(D 轮交接件 §2.2 失败模式 #7)——
闸门 15 当然会 raise(它按 T>10 拒),于是「闸门 15 按 `T_max` 拒收」这句**假话也照样绿**。
P-02 恰恰就是这一句。⇒ 判据必须落到**被拒的那个东西**上:`T_max` 有没有出现在任何 raise 里。

## 🔴 四条刻意的取舍(写出来是为了别被当成缺陷)

1. **「自动 Y」这一类首版不做**。`cowork-projects-source` 里「自动」有一百多处
   (「`conditional_exit` 自动进 ledger」这种),而它们**大多没有可解析的锚** ——
   硬做的结果是判据靠猜,猜错就是假红,假红几次之后没人看它(铁律 38④)。
   ⇒ 首版只做**班次 + 拒收**两类,「自动」类**结尾如实报数**并登记 `pending_work` 待锚定方案,
   不写成「它们没问题」。
2. **无锚的承诺不报,只计数**。「**`T ≤ 10` 是硬闸**(闸门 15 · 当场拒收)」这种句子里
   没有 snake_case 符号 ⇒ 机器核不了。报它 = 制造一片「你自己去读」的噪声。
   ⇒ 计入 `unanchored`,**在结尾如实报数** —— 那个数就是「这份 spec 有多少机制承诺
   结构上不可机器核」,它本身是个值得看的读数。
3. 🔴 **带否定限定词的子句不是承诺**。`HARD_RULES` 的 buy 闸那一行里既有「当场拒收」又有
   「**只记账不拒收**」「**不是拒收**」—— 判据落到**子句**(按 `。;;` 切)而不是整行,
   否则要么漏掉真承诺、要么把订正文字判成假话。
4. 🔴 **带退役/订正标记的 ±2 行一律跳过**(与 `audit_spec_dead_refs._RE_RETIRED_MARK` 同族)。
   D 轮交接件 §2.1 的教训:**判据只禁「把它当现状写」,不禁订正注里引用它** ——
   连订正注一起禁,等于逼下一个人删掉墓碑。

## 快照注入口(`--rev` / `--spec-root` / `--jobs-from` / `--code-root`)

验收要求「首跑对 09-02 spec 快照能抓到 P-01」,而 **P-01 在当前树上已经被 1.19 修好了**
(23:45 那班真的存在了)⇒ 不给快照口,验收结构上不可达,只能改成一句空话。
⇒ `--rev 8e1a1f96` 用 `git archive` 把那一版的 spec / 代码 / JOBS.md 摊到临时目录再扫。

自检:`--selftest` 双半 —— 正向喂合成假承诺(不是真句子,真句子已成真话 ⇒ 会恒绿),
反向把**四处真承诺 + 一处带否定词的句子 + 一处订正注**当负样本,一条都不许报。
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

# GBK 控制台下 `⇒` 会让 print 当场抛 UnicodeEncodeError,而前半截看着像跑完了。
# ⚠️ 必须用 `sys.stdout.reconfigure` 这一种写法 —— `tests/unit/test_stdout_utf8_class_guard.py`
#    认的就是它(照 `audit_spec_dead_refs` 的 `io.TextIOWrapper` 抄会被守卫判红,本轮实测)。
#    🔑 这正是守卫存在的意义:**同一件事的其他合法写法它认不出来**,而与其放宽守卫,
#    不如让全仓收敛到一种写法(铁律 38⑤ 第 2 问的另一面)。
with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

ROOT = Path(__file__).resolve().parents[1]

#: 扫描面 —— 与 audit_spec_dead_refs 同口径(skill 打包源 + Cowork spec 层 = LLM 真读的正文)
_SPEC_SUBDIRS = ("cowork-projects-source", "backups/skills_global")

#: 归档区不扫:那里放的**就是**已退役对象的原文,它们提到自己的机制是归档不是活指令
_SKIP_PARTS = ("_retired", "_archive")

#: 🔴 **额外扫这一份 .py** —— 证据包 legend 是**渲染给 LLM 读的 spec 正文**,只是恰好住在代码里。
#  P-02 的活载体正在这里(`evidence_pack_render.py`「你填的 T 必须 ≤ `T_max`,否则…闸门 15 当场拒收」)。
#  只扫 `cowork-projects-source/**.md` 会把它整份漏掉 —— 那正是「一个只认得一种写法的守卫,
#  和没有守卫长得一模一样」(铁律 38⑤)。判据词表全是中文承诺句,扫 .py 只会命中散文不会命中代码。
_EXTRA_SPEC_FILES = ("src/fetch/evidence_pack_render.py",)

# ── 承诺词表 ───────────────────────────────────────────────────────────────────
#: 拒收类承诺(动词 · 「会/被/直接/当场 + 拒」族)
_RE_REJECT = re.compile(r"(当场拒收|当场被拒|直接拒收|直接被拒|缺则拒|硬拒|会被拒收|一律拒收|拒收)")
#: 否定限定词 —— 同子句里出现即**不是**承诺(「只记账不拒收」「不硬拦」「不是拒收」)
#  ⚠️ 「不会 / 不再 / 不予 / 永不 … 拒」要单列一条 —— 但**不能写成宽泛的 `不.{0,8}拒`**:
#     那会把「不填直接拒收」(真承诺)也否定掉,判据当场退化成永远绿。
_RE_REJECT_NEG = re.compile(
    r"(不拒收|不硬拦|不是拒收|不拦|非拒收|不再拒|已改成 advisory|是 advisory"
    r"|(?:不会|不再|不予|永不)[^。;;]{0,8}拒)"
)
#: 班次类承诺 · `HH:MM 班` / `挪到 HH:MM`
_RE_SLOT = re.compile(r"(\d{1,2}):(\d{2})\s*\*{0,2}\s*班|挪到\s*\*{0,2}(\d{1,2}):(\d{2})")

#: 反引号里的代码符号(字段名 / 函数名 / 常量名都长这样)
_RE_SYMBOL = re.compile(r"`([A-Za-z_][A-Za-z0-9_]{2,})`")
#: 🔴 **裸下划线符号也是锚**(首跑对 09-02 快照实测补进来的)——
#  P-12 的活载体 `evidence_pack_render.py:1682` 写的是「**你填的 T 必须 ≤ T_max**,否则…当场拒收」,
#  `T_max` **没有反引号** ⇒ 只认反引号的话它落进「无锚」桶,而它恰恰是本工具要抓的那一条。
#  判据收窄到「**带下划线**的裸 token」:散文里带下划线的词几乎必然是代码名,不会误吞普通中英文。
#  🔑 与 `audit_spec_dead_refs` 那次「只认 FQN 一种写法 ⇒ 漏 97%」同型(铁律 38⑤ 第 2 问)。
_RE_BARE_SYMBOL = re.compile(r"\b([A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+)\b")

#: 退役 / 订正标记 —— 与 `audit_spec_dead_refs._RE_RETIRED_MARK` 同族,另补本轮实测用词
#  🔴 交接件 §2.1:判据只禁「把它当现状写」,不禁订正注里引用它。
#  ⚠️ 词表按**真实修复文案**扩,不凭想象列(同 `audit_spec_dead_refs` 那次「第四次发作」的教训)。
#     本轮首跑实测补进来的两个:「已于 … **移出**机械落选」「两者**曾被**写进同一类」——
#     那一段在**追述一个已经改掉的口径**,它引用旧机制是病历不是指令。
_RE_RETIRED_MARK = re.compile(
    r"(⛔|已退役|退役|~~|已删|删除|已封存|封存|订正|原写|原列|原文|原 docstring|快照|偏离"
    r"|不再|已停|停用|已改|改引用式|历史留档|旧口径|先例出处|教学示例|刻意不改"
    r"|移出|移到|挪出|曾被|曾经|曾是)"
)
_RETIRED_CTX_WINDOW = 2

#: 子句切分符 —— 判据落在子句上(取舍 #3)
_RE_CLAUSE_SPLIT = re.compile(r"[。;;\n]")

#: 「自动 Y」类 —— 首版不做,只计数(取舍 #1)
_RE_AUTO_CLAIM = re.compile(r"自动[一-鿿A-Za-z_`]{2,}")

#: 明显不是本仓代码符号的常见词(纯降噪)
_SYMBOL_STOPWORDS = {
    "true",
    "false",
    "none",
    "null",
    "int",
    "str",
    "float",
    "bool",
    "dict",
    "list",
    "json",
    "sql",
    "utc",
    "llm",
    "mcp",
    "api",
}


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return ""


# ── 真相源 ① · job 注册表 ──────────────────────────────────────────────────────
def live_job_slots(jobs_md: Path) -> tuple[dict[str, set[str]], set[str]]:
    """解析 `docs/generated/JOBS.md` → (job 名 → {"HH:MM"}, 所有在册 job 名).

    ⚠️ 时刻列有 `0-23:*/5` / `1,3,5:40` 这类**复合表达式**,解析不出确切时刻 ⇒
    给该 job 一个通配标记 `"*"`,判据遇到通配一律放行。
    **把「解析不了」当成「没有那一班」会造出一片假红** —— 与本项目反复踩的
    「把看不见当成不存在」同型。interval 表与已停用表同样按通配收(它们没有时刻列)。
    """
    txt = _read(jobs_md)
    slots: dict[str, set[str]] = {}
    names: set[str] = set()
    for line in txt.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        name = None
        slot = "*"
        if len(cells) >= 5:
            m_name = re.match(r"^`([a-z][a-z0-9_]+)`$", cells[3])
            if m_name:
                name = m_name.group(1)
                m_t = re.match(r"^(\d{1,2}):(\d{2})$", cells[0])
                slot = f"{int(m_t.group(1)):02d}:{m_t.group(2)}" if m_t else "*"
        if name is None:
            m_name = re.match(r"^`([a-z][a-z0-9_]+)`$", cells[0])
            if not m_name:
                continue
            name = m_name.group(1)
        names.add(name)
        slots.setdefault(name, set()).add(slot)
    return slots, names


# ── 真相源 ② · raise 语句体内的符号全集 ────────────────────────────────────────
def reject_symbols(code_root: Path) -> set[str]:
    """`src/**/*.py` 里**所有 `raise` 语句体内**出现过的标识符.

    实现:从 `raise` 关键字起按括号配平取到语句末(f-string 跨行照样吃得下),
    再抽出其中的标识符与反引号符号。

    🔴 为什么是「语句体内」而不是「函数内」:承诺句说的是**这个东西会被拒**,
    唯一忠实的代码事实就是**某条 raise 的消息里点了它的名**。放宽到函数级 ⇒
    `record_decision.py` 里任何符号都算过关 = 判据自我满足(失败模式 #7)。
    """
    syms: set[str] = set()
    if not code_root.is_dir():
        return syms
    for p in sorted(code_root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        txt = _read(p)
        for m in re.finditer(r"\braise\b", txt):
            i = m.end()
            depth = 0
            started = False
            end = i
            while end < len(txt):
                ch = txt[end]
                if ch in "([{":
                    depth += 1
                    started = True
                elif ch in ")]}":
                    depth -= 1
                    if started and depth <= 0:
                        end += 1
                        break
                elif ch == "\n" and not started:
                    break
                end += 1
            body = txt[i:end]
            syms.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", body))
    return syms


# ── 扫描 ───────────────────────────────────────────────────────────────────────
def _near_retired_mark(lines: list[str], idx: int) -> bool:
    lo = max(0, idx - _RETIRED_CTX_WINDOW)
    hi = min(len(lines), idx + _RETIRED_CTX_WINDOW + 1)
    return any(_RE_RETIRED_MARK.search(lines[i]) for i in range(lo, hi))


def _clause_at(line: str, pos: int) -> str:
    """含位置 `pos` 的那个子句(按 `。;;` 切 · 取舍 #3)"""
    bounds = [0]
    for m in _RE_CLAUSE_SPLIT.finditer(line):
        bounds.append(m.start())
        bounds.append(m.end())
    bounds.append(len(line))
    for i in range(0, len(bounds) - 1, 2):
        s, e = bounds[i], bounds[i + 1]
        if s <= pos <= e:
            return line[s:e]
    return line


def _paragraph_at(lines: list[str], idx: int, cap: int = 8) -> str:
    """含第 `idx` 行的那个**自然段**(上下都以空行为界 · 最多 ±`cap` 行).

    🔴 为什么锚要退到「段」而不是「前 N 行」:首跑实测的假红就出在这 ——
    `eod_log/SKILL.md`「**编一个 UUID 会当场被拒**」这一句里没有任何符号,
    而它的主语 `parent_decision_id` 在**同一段的第 3 行前**,固定 ±3 行的窗口
    差一行就够不着 ⇒ 报出「代码里没有任何 raise 提到它」,而闸门 9 明明就在拒它。
    **段是作者写作时的真实单位,行不是。**
    """
    lo = idx
    while lo > 0 and lines[lo - 1].strip() and idx - lo < cap:
        lo -= 1
    hi = idx
    while hi + 1 < len(lines) and lines[hi + 1].strip() and hi - idx < cap:
        hi += 1
    return chr(10).join(lines[lo : hi + 1])


def _symbols_in(text: str) -> set[str]:
    """长得像代码符号的名字:反引号里的(含下划线或长度 > 5)+ 裸的**带下划线** token"""
    out: set[str] = set()
    for s in _RE_SYMBOL.findall(text):
        if s.lower() in _SYMBOL_STOPWORDS:
            continue
        if "_" in s or len(s) > 5:
            out.add(s)
    for s in _RE_BARE_SYMBOL.findall(text):
        if s.lower() not in _SYMBOL_STOPWORDS:
            out.add(s)
    return out


def scan_file(
    p: Path,
    job_slots: dict[str, set[str]],
    job_names: set[str],
    rej_syms: set[str],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """单文件扫描 → (命中列表, 计数器)"""
    lines = _read(p).split(chr(10))
    hits: list[dict[str, Any]] = []
    ctr = {"unanchored": 0, "retired_skipped": 0, "negated_skipped": 0, "auto_claim": 0}
    # 🔴 扫 `.py` 时**跳过纯注释行**:本工具治的是「**发给 LLM 读的 spec 正文**说了假话」,
    #    而 `# …` 注释是写给开发者的,它不构成对 LLM 的机制承诺。不切开这一刀,
    #    render.py 里那句「(疫苗:卡面显红旗✓的票闸不会随后硬拒)」这类**开发者笔记**
    #    会被当成承诺报出来 —— 判据面越界一次,就换来一条常态红(DEC-196 的死法)。
    is_py = p.suffix == ".py"
    for ln, line in enumerate(lines, 1):
        if is_py and line.lstrip().startswith("#"):
            continue
        ctr["auto_claim"] += len(_RE_AUTO_CLAIM.findall(line))
        retired = _near_retired_mark(lines, ln - 1)

        # ── 类 ① 班次承诺 ──
        for m in _RE_SLOT.finditer(line):
            hh = m.group(1) or m.group(3)
            mm = m.group(2) or m.group(4)
            slot = f"{int(hh):02d}:{mm}"
            window = chr(10).join(lines[max(0, ln - 2) : ln + 1])
            anchors = sorted({n for n in job_names if n in window}, key=lambda s: -len(s))
            if not anchors:
                ctr["unanchored"] += 1
                continue
            if retired:
                ctr["retired_skipped"] += 1
                continue
            # 家族匹配:`kill_materialize` 的承诺由 `kill_materialize*` 任一班满足
            fam_slots: set[str] = set()
            for n, ts in job_slots.items():
                if any(n.startswith(a) or a.startswith(n) for a in anchors):
                    fam_slots |= ts
            if "*" in fam_slots or slot in fam_slots:
                continue
            hits.append(
                {
                    "line": ln,
                    "kind": "job_slot",
                    "claim": f"{slot} 班",
                    "anchor": anchors[0],
                    "why": f"job 注册表里 `{anchors[0]}` 族的时刻是 {sorted(fam_slots) or '无'}",
                    "ctx": line.strip()[:160],
                }
            )

        # ── 类 ② 拒收承诺 ──
        for m in _RE_REJECT.finditer(line):
            clause = _clause_at(line, m.start())
            if _RE_REJECT_NEG.search(clause):
                ctr["negated_skipped"] += 1
                continue
            syms = (
                _symbols_in(clause)
                or _symbols_in(line)
                or _symbols_in(_paragraph_at(lines, ln - 1))
            )
            if not syms:
                ctr["unanchored"] += 1
                continue
            if retired:
                ctr["retired_skipped"] += 1
                continue
            if syms & rej_syms:
                continue
            hits.append(
                {
                    "line": ln,
                    "kind": "hard_reject",
                    "claim": m.group(1),
                    "anchor": " / ".join(sorted(syms)[:4]),
                    "why": "这些符号一个都没出现在 src/ 的任何一条 raise 里",
                    "ctx": (clause.strip() or line.strip())[:160],
                }
            )
    return hits, ctr


def run(
    spec_roots: list[Path],
    jobs_md: Path,
    code_root: Path,
    root_for_rel: Path,
) -> dict[str, Any]:
    job_slots, job_names = live_job_slots(jobs_md)
    rej = reject_symbols(code_root)
    by_file: dict[str, list[dict[str, Any]]] = {}
    total_ctr = {"unanchored": 0, "retired_skipped": 0, "negated_skipped": 0, "auto_claim": 0}
    n_files = 0
    targets: list[Path] = []
    for d in spec_roots:
        if not d.exists():
            continue
        targets += [
            p for p in sorted(d.rglob("*.md")) if not any(x in _SKIP_PARTS for x in p.parts)
        ]
    targets += [q for q in (root_for_rel / f for f in _EXTRA_SPEC_FILES) if q.is_file()]
    for p in targets:
        n_files += 1
        try:
            rel = str(p.relative_to(root_for_rel)).replace(chr(92), "/")
        except ValueError:
            rel = str(p).replace(chr(92), "/")
        h, ctr = scan_file(p, job_slots, job_names, rej)
        for k, v in ctr.items():
            total_ctr[k] += v
        if h:
            by_file[rel] = h
    return {
        "scanned_files": n_files,
        "claim_violation_n": sum(len(v) for v in by_file.values()),
        "by_file": by_file,
        "jobs_known": len(job_names),
        "raise_symbols": len(rej),
        **total_ctr,
    }


# ── 快照注入口 ─────────────────────────────────────────────────────────────────
def materialize_rev(rev: str, dest: Path) -> None:
    """`git archive <rev> <paths>` → tar(内存)→ 解到 dest.

    用 Python 的 `tarfile` 而不是外部 `tar`,免得在 Windows 上挑环境。
    """
    out = subprocess.run(  # noqa: S603
        [
            "git",
            "-C",
            str(ROOT),
            "archive",
            "--format=tar",
            rev,
            "cowork-projects-source",
            "src",
            "docs/generated/JOBS.md",
        ],
        capture_output=True,
        check=True,
    )
    with tarfile.open(fileobj=io.BytesIO(out.stdout)) as tf:
        tf.extractall(dest)  # noqa: S202 · 本仓自己的 git 对象,非外部输入


# ── 自检 ───────────────────────────────────────────────────────────────────────
def selftest() -> bool:
    """双半自检:正向合成假承诺必命中,反向真承诺 + 否定句 + 订正注一条都不许报.

    🔴 **正向为什么必须用合成句而不是真句子**:P-01 那句(`kill_materialize` 23:45 班)
    已经被 1.19 修成**真话**了 —— 拿它当正向探针 = 探针恒不命中 = 自检恒 FAIL;
    倒过来若把「命中 0」当 PASS,自检就恒绿。两种写法都在说谎,只能用合成句。
    """
    d = Path(tempfile.mkdtemp(prefix="spec_mech_selftest_"))
    spec = d / "cowork-projects-source"
    spec.mkdir(parents=True)
    (spec / "_pos.md").write_text(
        "# 正向探针:两类承诺各一条假话\n\n"
        "编不成的留 `position_guard` **02:07 班**复跑物化(注册表里它没有这一班)。\n"
        "\n"
        "缺 `zzz_never_raised_symbol` 一律拒收(代码里没有任何 raise 提到它)。\n",
        encoding="utf-8",
    )
    (spec / "_neg.md").write_text(
        "# 反向探针:真承诺 / 否定句 / 订正注一条都不许报\n\n"
        "编不成的留 `kill_materialize` **23:45 班**复跑物化。\n"
        "\n"
        "买入类必传 `realize_window_td`,缺任一 `record_decision` 直接拒收。\n"
        "\n"
        # ⚠️ 2026-09-05:原探针引 `line_override_reason`,它已随 DEC-218 D7 从代码删除 ⇒ 探针自己成了死引用、
        #    自测恒 FAIL(阶段 3 第 0 批现查)。换成仍在 raise 里的活符号(闸门 20 · DEC-218 D0)。
        "买入类传 `cycle_phase` 非 early_markup 一律拒收(闸门 20 · 主力周期段与动作不一致)。\n"
        "\n"
        "追高 ⇒ 闸门 20 要 `disconfirming_evidence`,**只记账不拒收**。\n"
        "\n"
        "原写「`T_max` 超线当场拒收」已订正:它是 advisory,不硬拦。\n",
        encoding="utf-8",
    )
    try:
        r = run([spec], ROOT / "docs" / "generated" / "JOBS.md", ROOT / "src", d)
        kinds_pos = {h["kind"] for f, hs in r["by_file"].items() if "_pos" in f for h in hs}
        neg_hits = [h for f, hs in r["by_file"].items() if "_neg" in f for h in hs]
        ok_pos = {"job_slot", "hard_reject"} <= kinds_pos
        ok_neg = not neg_hits
        print(
            f"[selftest] 正向 kinds={sorted(kinds_pos)}(要 job_slot+hard_reject)· "
            f"反向误报 {len(neg_hits)} 条 ⇒ {'PASS' if (ok_pos and ok_neg) else 'FAIL'}"
        )
        for h in neg_hits:
            print(f"           反向误报 L{h['line']} [{h['kind']}] {h['claim']} · {h['ctx'][:90]}")
        return ok_pos and ok_neg
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="spec 机制承诺 × 代码事实对账(只读)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--rev", help="对某个 git 快照跑(如 8e1a1f96)· 与 --spec-root 互斥")
    ap.add_argument("--spec-root", action="append", default=None)
    ap.add_argument("--jobs-from", default=None)
    ap.add_argument("--code-root", default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return 0 if selftest() else 3
    if not selftest():
        print("🔴 探测器自检未通过 ⇒ 本次结论作废(别把空集当「没有假承诺」)")
        return 3

    tmp: Path | None = None
    try:
        if args.rev:
            tmp = Path(tempfile.mkdtemp(prefix="spec_mech_rev_"))
            materialize_rev(args.rev, tmp)
            base = tmp
            spec_roots = [base / s for s in _SPEC_SUBDIRS]
            jobs_md = base / "docs" / "generated" / "JOBS.md"
            code_root = base / "src"
        else:
            base = ROOT
            spec_roots = (
                [Path(s) for s in args.spec_root]
                if args.spec_root
                else [ROOT / s for s in _SPEC_SUBDIRS]
            )
            jobs_md = (
                Path(args.jobs_from) if args.jobs_from else ROOT / "docs" / "generated" / "JOBS.md"
            )
            code_root = Path(args.code_root) if args.code_root else ROOT / "src"

        r = run(spec_roots, jobs_md, code_root, base)
        tag = f"(快照 {args.rev})" if args.rev else "(当前树)"
        print(
            f"\n扫描 {r['scanned_files']} 份 {tag} · 在册 job {r['jobs_known']} 个 · "
            f"raise 符号全集 {r['raise_symbols']} 个"
        )
        print(
            f"🔴 **机制承诺与代码事实不符 {r['claim_violation_n']} 条** / {len(r['by_file'])} 份文件\n"
        )
        for f, hits in sorted(r["by_file"].items(), key=lambda kv: -len(kv[1])):
            print(f"── {f}  ({len(hits)} 条)")
            for h in hits[: (99 if args.verbose else 6)]:
                print(f"   L{h['line']:<5} [{h['kind']:11s}] 「{h['claim']}」锚={h['anchor']}")
                print(f"          {h['why']}")
                if args.verbose:
                    print(f"          {h['ctx']}")
            if not args.verbose and len(hits) > 6:
                print(f"   … 另 {len(hits) - 6} 条(-v 看全)")
        print(
            f"\n如实报跳过数(**不等于「它们没问题」**):"
            f"无锚承诺 {r['unanchored']} 条(机器核不了 · 取舍 #2)· "
            f"带否定限定词 {r['negated_skipped']} 条 · "
            f"带退役/订正标记 {r['retired_skipped']} 条 · "
            f"「自动 X」类 {r['auto_claim']} 处(**首版整类不做** · 取舍 #1 · pending_work 待锚定)"
        )
        return 0
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
