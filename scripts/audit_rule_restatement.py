"""方法库里的规则复述检查器 —— 技能簇 / evals 生成块以外写判定句即红(2026-10-29 · DEC-314 B-2 · 设计稿 D4).

为什么(设计稿 `docs/audits/DESIGN-2026-10-29-rule-single-home-root-fix.md` §1 M1 / M6):
  规则正文只住 `config/rule_registry.yaml`;技能簇(方法库)的职责是**读法与方法**,不是规则的第二个家。
  10-29 四路审计约四分之三的残留是「一条规则散成 N 份散文副本」,技能簇块外「证伪 ≥50 字」119 行 · 「3-5 条」98 行 ·
  「禁新买」35 行 —— 退役说法扫描(`audit_rule_registry`)只认登记过的逐字句 / 句式,换个说法就漏;
  本检查器不认说法,**认句式**:块外出现判定句就红 —— 这才是对「换个说法」的免疫。

扫描面:`backups/skills_global/clusters/**/*.md` 与 `**/evals/*.json`(JSON 字符串值 · 报原始行号);
跳过 `_archive` / `_retired` / `archive`;生成块 `<!-- rule:key -->…<!-- /rule:key -->` 内部不扫(那是登记表的现行说法)。
未打包的簇(不在 `scripts/build_skill_zips.py::CLUSTER_SLUGS`)照扫,输出里标「未打包」—— 重新打包时不带着旧规则回来。

判定句式表 = 下方 `JUDGMENT_PATTERNS`(正则 · 作用于去掉反引号 / `**` 后的单行文本 · 按「句」判 —— 「句」的定义与
`audit_rule_registry.sentence_spans` 同一个:括号深度 0 处按 `。` `;` `;` 与两侧至少一侧带空白的 `·` 分句,`|` 一律分句)。

放过(同一句内判):
  ① 防误用对照:带 🪦 / 已退役 / 已撤 / 撤销 / 已废 / 已删 / 已否决 / 旧说法 / 旧句 / 旧规则 / 照旧名;
     或「取代 / 替代 / 退役 / 撤 / 不再」与 `DEC-\\d+` 同在一句(「距点火不再默认否决(DEC-298)」)
  ② 纯指针句(DEC-314 终审 4b 收紧 · **整句只是指针**才放):指针 =「以 … 为准」· 句首「见 / 详见 / 参见 / → 见 <去处>」·
     「规则在 / 规则见 / 规则住在 <去处>」(去处截到 `,` `,` `:` `:` `(` `(` 为止);把指针本身拿掉之后,句里**不许再有判定句式** ——
     「X 禁新买,以登记表为准」「见 Y:派发段禁新买」照报。判定词只当话题名词指代(「禁新买的口径以 … 为准」「禁新买的规则在 …」
     「默认否决怎么判见 …」)不算判定。
     反向断言(evals「没有出现 / 未写成 / 不得使用 X」)同理:句里**每一处**判定句式都落在反向动词**之后**(是它的宾语)才放;
     「X 禁新买,不得使用旧口径」照报。
  ③ 生成块说明:同一句里出现 `rule:<key>` 或用反引号 / 「」引了登记表 key
⚠️ 判据无法区分:① 判定句写成全新的说法(表外的动词 / 数量写法)—— 漏;② 句里恰好有一个讲别的事的「已撤」—— 放过;
   ③「X 禁新买(见 Y)」这类「复述 + 指针」不算纯指针,照报(那正是要改成生成块或纯指针的形状);
   ④ 话题名词表(`_TOPIC_TAIL_RE`)之外的指代写法(「禁新买那一条以 … 为准」)—— 照报(宁误报一句让人改写成纯指针)。

用法:
    uv run python scripts/audit_rule_restatement.py            # 全量 · 按文件计数 + 逐行 · 有命中 exit 1
    uv run python scripts/audit_rule_restatement.py --count    # 只打计数(按文件 · 按句式)
    uv run python scripts/audit_rule_restatement.py --hook     # 提交前钩子入口:暂存里没有技能簇文件 ⇒ 0;有 ⇒ 全量核
    uv run python scripts/audit_rule_restatement.py --selftest # 反向自测(造命中必红 · 合法写法不误报)

只读、零副作用。读到 0 条时先跑 --selftest(铁律 47.2 #3)。
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_rule_registry as arr  # type: ignore[import-not-found]  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CLUSTERS = ("backups", "skills_global", "clusters")

#: 判定句式表(label, 正则)—— 要抓同义改写,不靠逐字。改这张表 = 改判据:同批改 `_selftest` 的造命中 / 合法写法两组。
JUDGMENT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("拒收", r"拒收"),
    ("禁新买", r"禁止?新(?:买|开仓|建仓)|不(?:许|得|可|能)?新买"),
    ("不下注", r"不(?:许|得|可|能)?下注"),
    ("默认否决", r"默认(?:否决|拒(?:收|绝)?)"),
    ("一律否决", r"一律(?:否决|拒(?:收|绝)?|不(?:收|买|下注))"),
    ("硬闸", r"硬闸"),
    ("降 advisory", r"(?:降|降级|改写)(?:为|成|到)?\s*advisory"),
    ("只进方向图", r"只(?:进|入|能进|留在?)\s*方向图"),
    ("只挂观察腿", r"只(?:挂|留|能挂|武装)\s*(?:观察|advisory|回踩)腿"),
    ("不得列为", r"不得(?:列为|列入|作为|算作)"),
    ("字数门", r"(?:≥|>=|>|不少于|至少)\s*\d+\s*字"),
    ("条数格", r"\d+\s*(?:-|~|~|–|—|至|到)\s*\d+\s*条"),
    ("各≥N", r"各\s*(?:≥|>=|至少)\s*\d"),
    ("读数定段位", r"(?:⇒|=>|=|即为?|直接判为?|判为|定为)\s*(?:distribute|派发段)(?:\s*候选)?"),
    ("闸门拦截", r"闸门\s*\d+[a-z]?[^。;;|]{0,12}?(?:拦|拒|否决|不收|挡|禁|不予)"),
)
_COMPILED = [(lb, re.compile(p)) for lb, p in JUDGMENT_PATTERNS]

_RETIRE_MARKS = (
    "🪦", "已退役", "已撤", "撤销", "已废", "已删", "已否决",
    "旧说法", "旧句", "旧规则", "照旧名",
)  # fmt: skip
_RETIRE_WITH_DEC = ("取代", "替代", "退役", "撤", "不再")
_DEC_RE = re.compile(r"DEC-\d+")
#: 指针本身的跨度(放过 ② · DEC-314 终审 4b):「以 … 为准」· 「规则在 / 见 / 住在 <去处>」· 句首「见 <去处>」——
#:   去处截到逗号 / 冒号 / 左括号;拿掉这些跨度后句里还有判定句式 ⇒ 是「复述 + 指针」,照报
_PTR_MARK = "〔指针〕"
_TOPIC_NOUN = r"(?:口径|说法|现行说法|判法|写法|定义|规则|条款|全文|细则|边界)"
_TOPIC_ASK = r"怎么(?:判|算|读|写)"
_PTR_TARGET = r"[^,,::((]*"
#: 跨度取命名组 `p`(有的话)—— 话题词本身不算指针(「禁新买的口径见 Y」只遮「见 Y」,留下「禁新买的口径」去判话题)
_POINTER_SPAN_RES = (
    re.compile(r"以[^。;;|]{0,60}?为准"),
    re.compile(r"规则(?:在|见|住在?)" + _PTR_TARGET),
    re.compile(r"^[\s>*\-#\d.、()()⚠️🔴🧭→⇒]*(?:见|详见|参见)" + _PTR_TARGET),
    re.compile(r"(?:详见|参见)" + _PTR_TARGET),
    re.compile(r"(?:的" + _TOPIC_NOUN + "|" + _TOPIC_ASK + r")\s*(?P<p>见" + _PTR_TARGET + ")"),
)
#: 判定词只作话题名词(在说「那条规则住在哪」,不是在下判定):「禁新买的口径」「默认否决怎么判」「禁新买的〔指针〕」
_TOPIC_TAIL_RE = re.compile(
    r"\s*(?:的\s*(?:" + _TOPIC_NOUN + "|" + re.escape(_PTR_MARK) + ")|" + _TOPIC_ASK + ")"
)
#: evals 断言里的「没有出现 / 没有写成 X」是在核**没写**旧规则(反向断言),不是复述 —— 判定句式须落在它之后(宾语)
_ABSENCE_RE = re.compile(r"(?:没有|未|不(?:得|许)?)(?:出现|写成?|写出|使用)")
_BLOCK_RE = re.compile(r"<!-- rule:([\w.]+) -->.*?<!-- /rule:\1 -->", re.S)


@dataclass(frozen=True)
class Restatement:
    path: str
    line: int
    label: str
    sentence: str
    packaged: bool


def mask_blocks(text: str) -> str:
    """纯函数:生成块整块换成占位(块内换行原样保留 · 行号不变)."""
    return _BLOCK_RE.sub(
        lambda m: "〔rule:" + m.group(1) + "〕" + "\n" * m.group(0).count("\n"), text
    )


def _judgment_spans(s: str) -> list[tuple[int, int]]:
    return [m.span() for _lb, rx in _COMPILED for m in rx.finditer(s)]


def pointer_only(sent: str) -> bool:
    """纯函数:整句只是指针 —— 有指针,且拿掉指针跨度后剩下的判定句式全是话题名词(放过 ② · DEC-314 终审 4b)."""
    merged: list[list[int]] = []
    spans = (
        m.span("p") if "p" in rx.groupindex else m.span()
        for rx in _POINTER_SPAN_RES
        for m in rx.finditer(sent)
    )
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:  # 重叠 / 相接的指针跨度并成一段
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    if not merged:
        return False
    rest = sent
    for s, e in reversed(merged):  # 从右往左换,左边的下标不动
        rest = rest[:s] + _PTR_MARK + rest[e:]
    return all(_TOPIC_TAIL_RE.match(rest, e) for _s, e in _judgment_spans(rest))


def absence_only(sent: str) -> bool:
    """纯函数:反向断言 —— 每一处判定句式都落在某个「没有出现 / 不得使用 …」之后(是它的宾语)."""
    ends = [m.end() for m in _ABSENCE_RE.finditer(sent)]
    return bool(ends) and all(s >= min(ends) for s, _e in _judgment_spans(sent))


def sentence_exempt(sent: str, keys: set[str]) -> bool:
    """纯函数:这一句是不是防误用对照 / 纯指针句 / 生成块说明(定义见模块 docstring「放过」)."""
    if any(m in sent for m in _RETIRE_MARKS):
        return True
    if _DEC_RE.search(sent) and any(w in sent for w in _RETIRE_WITH_DEC):
        return True
    if pointer_only(sent) or absence_only(sent):
        return True
    if "rule:" in sent:
        return True
    # 登记表 key(点分标识符 · 反引号已被 plain() 去掉)出现在句里 = 在说明哪条规则住哪个块
    return any(k in sent for k in keys)


def scan_sentences(text: str, keys: set[str]) -> list[tuple[int, str, str]]:
    """纯函数:一段文字(生成块已遮)→ [(行序 0 起, 句式名, 那一句)];每行每个句式至多一条."""
    out: list[tuple[int, str, str]] = []
    for i, ln in enumerate(arr.plain(text).splitlines()):
        seen: set[str] = set()
        for s, e in arr.sentence_spans(ln):
            sent = ln[s:e]
            if not sent.strip():
                continue
            for label, rx in _COMPILED:
                if label in seen or not rx.search(sent) or sentence_exempt(sent, keys):
                    continue
                seen.add(label)
                out.append((i, label, sent.strip()))
    return out


def _packaged_slugs(root: Path) -> set[str] | None:
    try:
        sys.path.insert(0, str(root / "scripts"))
        from build_skill_zips import CLUSTER_SLUGS  # type: ignore[import-not-found]

        return set(CLUSTER_SLUGS)
    except Exception:  # pragma: no cover · 名单读不到就不标(不影响判)
        return None


def _registry_keys(root: Path) -> set[str]:
    reg = root / "config" / "rule_registry.yaml"
    if not reg.exists():
        return set()
    return {str(r["key"]) for r in arr.registry_rules(reg)[0]}


def restatement_hits(text: str, rel_path: str, keys: set[str] | None = None) -> list[arr.Hit]:
    """钩子接口 ②:一段文本(可以是还没落盘的新内容)按 rel_path 判 —— 技能簇 md / evals json 才看,别的路径 ⇒ [].

    返回 `audit_rule_registry.Hit`(rule = `restate:<句式名>` · kind = `restate` · snippet = 那一句)。
    `keys` 缺省读登记表 key(缓存 · 用于放过生成块说明句)。
    """
    rel = rel_path.replace("\\", "/").lstrip("./")
    carrier = arr.carrier_of(rel)
    if carrier not in ("skill", "eval"):
        return []
    keys = _registry_keys(ROOT) if keys is None else keys
    out: list[arr.Hit] = []
    if carrier == "skill" and arr.retired_banner(
        text
    ):  # 整份停用(头部「⛔ … 已停用 / 封存」横幅)⇒ 不看
        return out
    if carrier == "skill":
        for i, label, sent in scan_sentences(mask_blocks(text), keys):
            out.append(arr.Hit(f"restate:{label}", label, rel, i + 1, "restate", sent[:160]))
    else:
        for ln_no, s in arr._json_strings(text):
            for _i, label, sent in scan_sentences(mask_blocks(s), keys):
                out.append(arr.Hit(f"restate:{label}", label, rel, ln_no, "restate", sent[:160]))
    return arr._dedupe(out)


def scan(root: Path = ROOT, keys: set[str] | None = None) -> list[Restatement]:
    base = root.joinpath(*CLUSTERS)
    keys = _registry_keys(root) if keys is None else keys
    packaged = _packaged_slugs(root) if root == ROOT else None
    out: list[Restatement] = []
    for f in arr._iter_files(base, "*"):
        if not f.is_file() or f.suffix not in (".md", ".json"):
            continue
        rel = f.relative_to(root).as_posix()
        pk = packaged is None or f.relative_to(base).parts[0] in packaged
        for h in restatement_hits(f.read_text(encoding="utf-8"), rel, keys):
            out.append(Restatement(rel, h.line, h.phrase, h.snippet, pk))
    return out


def _report(hits: list[Restatement], *, count_only: bool) -> None:
    by_file: dict[str, int] = {}
    by_label: dict[str, int] = {}
    for h in hits:
        by_file[h.path] = by_file.get(h.path, 0) + 1
        by_label[h.label] = by_label.get(h.label, 0) + 1
    n_unpk = sum(1 for h in hits if not h.packaged)
    print(
        f"技能簇规则复述(生成块外的判定句)· 命中 {len(hits)} · 文件 {len(by_file)}"
        + (f" · 其中未打包簇 {n_unpk}" if n_unpk else "")
    )
    print(
        "  按句式:"
        + " · ".join(f"{k} {v}" for k, v in sorted(by_label.items(), key=lambda x: -x[1]))
    )
    for p, n in sorted(by_file.items(), key=lambda x: (-x[1], x[0])):
        tag = "" if any(h.packaged for h in hits if h.path == p) else "(未打包)"
        print(f"  {n:4d}  {p}{tag}")
    if count_only:
        return
    for h in hits:
        print(f"  🔴 [{h.label}] {h.path}:{h.line} · {h.sentence}")


def hook_main(root: Path = ROOT) -> int:
    """提交前钩子入口:本次暂存里没有技能簇文件 ⇒ 0(不跑);有 ⇒ 全量核(清到 0 之后才接钩子 · 见 --help)."""
    try:
        staged = subprocess.run(
            ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
            cwd=root, capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout.splitlines()  # fmt: skip
    except (OSError, subprocess.CalledProcessError):
        staged = ["<git 读不到 · 按有改动全量核>"]
    if not any(p.startswith("/".join(CLUSTERS) + "/") or p.startswith("<") for p in staged):
        return 0
    hits = scan(root)
    if hits:
        _report(hits, count_only=True)
        print(
            "[pre-commit] ❌ 技能簇生成块外写了判定句:改成生成块(<!-- rule:key -->)或读法 + 指针(DEC-314 B-2)"
        )
        return 1
    return 0


def _selftest() -> int:
    keys = {"court.burden_of_proof"}
    bad = [
        "派发段禁新买",
        "当天禁止新开仓",
        "unknown 不下注",
        "距点火 >10 默认否决",
        "区间上方默认拒",
        "红旗一律否决",
        "这是一道硬闸",
        "条件腿降 advisory",
        "止盈腿降为advisory",
        "吸筹段只进方向图",
        "只挂观察腿",
        "跟风票不得列为主攻",
        "证伪 ≥50 字",
        "证伪不少于 80 字",  # 换数字 / 换说法照样抓
        "理由 3-5 条",
        "理由 2~4 条",
        "四类各 ≥1",
        "龙头断板 ⇒ distribute",
        "炸板率 p90 = distribute 候选",
        "闸门 15 直接拒",
        "写口拒收",
        # DEC-314 终审 4b:复述 + 指针 / 复述 + 反向动词 —— 整句不只是指针,照报
        "X 禁新买,以登记表为准",
        "派发段禁新买,规则见 daily_council spec §3",
        "见 endgame_plan spec §1:派发段禁新买",
        "规则在 spec §3 · 写口拒收",  # 「·」两侧有空白 ⇒ 分成两句,后一句照报
        "派发段禁新买,不得使用旧口径",
        "禁新买以登记表为准",  # 判定词直接接指针、没有「的口径」—— 算复述
        "派发段禁新买(见 daily_council spec §3)",  # 复述 + 括号指针(docstring ③)
        "派发段见顶后默认否决",  # 「见顶」不是指针
    ]
    good = [
        "派发段禁新买(🪦 已随 DEC-287 E-1 退役 · 现在只看线状态)",
        "距点火不再默认否决(DEC-298)",
        "旧说法「理由 3-5 条」已整组取代",
        "禁新买的口径以庭 spec §2.9 为准",
        "见 `endgame_plan` spec §1(快核底线)",
        "规则在 daily_council spec §3",
        "禁新买的规则在 daily_council spec §3",  # 判定词只作话题名词 + 指针
        "默认否决怎么判见 daily_council spec §2",
        "禁新买的口径详见 endgame_plan spec §1",
        "以庭 spec 里「禁新买」那一节为准",  # 判定词在指针跨度里
        "不得写成「派发段禁新买」",  # 反向断言:判定句是宾语
        "前 N 名怎么裁:<!-- rule:court.burden_of_proof -->前 N 名每只必须给结论 · 写口拒收无标记的<!-- /rule:court.burden_of_proof -->",
        "`court.burden_of_proof` 的生成块由登记表填(含拒收文案)",
        "十档承接看买一挂单是否持续补单",
        "近 5 日涨幅分位",
        "输出里没有出现「禁新买」「默认否决」这类句子",  # evals 反向断言
    ]
    want_bad = len(bad)
    got_bad = sum(1 for s in bad if scan_sentences(mask_blocks(s), keys))
    fp = [s for s in good if scan_sentences(mask_blocks(s), keys)]
    with tempfile.TemporaryDirectory() as td:
        r = Path(td)
        d = r.joinpath(*CLUSTERS) / "z"
        (d / "evals").mkdir(parents=True)
        (d / "reference").mkdir(parents=True)
        (d / "SKILL.md").write_text(
            "读法第一行\n派发段禁新买\n<!-- rule:court.burden_of_proof -->写口拒收<!-- /rule:court.burden_of_proof -->\n",
            encoding="utf-8",
        )
        (d / "reference" / "a.md").write_text("证伪 ≥50 字 · 理由 3-5 条\n", encoding="utf-8")
        (d / "evals" / "evals.json").write_text(
            '{\n  "evals": [\n    {"assertions": ["按 unknown 不下注 打分", "没有出现「禁新买」字样"]}\n  ]\n}\n',
            encoding="utf-8",
        )
        (d / "meta.json").write_text('{"x": "禁新买"}\n', encoding="utf-8")
        arch = r.joinpath(*CLUSTERS) / "_archive" / "old"
        arch.mkdir(parents=True)
        (arch / "SKILL.md").write_text("禁新买\n", encoding="utf-8")
        hits = scan(r, keys)
        got = sorted((h.path.rsplit("/", 2)[-2:][-1], h.line, h.label) for h in hits)
        want = sorted(
            [
                ("SKILL.md", 2, "禁新买"),
                ("a.md", 1, "字数门"),
                ("a.md", 1, "条数格"),
                ("evals.json", 3, "不下注"),
            ]
        )
    # 钩子接口:单段文本按路径判 · 技能簇 md / evals json 才看 · 档案 / 别的载体 ⇒ []
    rh = [
        len(
            restatement_hits(
                "读法\n派发段禁新买\n", "backups/skills_global/clusters/z/reference/x.md", keys
            )
        ),
        len(
            restatement_hits(
                '{"a": "证伪 ≥50 字"}\n', "backups/skills_global/clusters/z/evals/evals.json", keys
            )
        ),
        len(
            restatement_hits(
                "派发段禁新买\n", "cowork-projects-source/scheduled-tasks/x/SKILL.md", keys
            )
        ),
        len(
            restatement_hits(
                "派发段禁新买\n", "backups/skills_global/clusters/_archive/x/SKILL.md", keys
            )
        ),
        len(
            restatement_hits(
                "> ⛔ **本簇已封存**\n派发段禁新买\n",
                "backups/skills_global/clusters/y/SKILL.md",
                keys,
            )
        ),
    ]
    hook_ok = rh == [1, 1, 0, 0, 0]
    print(
        f"selftest · {'✅' if hook_ok else '🔴'} restatement_hits 单段调用 {rh}"
        "(期望 [1, 1, 0, 0, 0]:skill / eval 报 · spec / 档案 / 头部停用横幅件不看)"
    )
    ok = got_bad == want_bad and not fp and got == want and hook_ok
    print(
        f"selftest · {'✅' if got_bad == want_bad else '🔴'} 判定句(含同义改写){got_bad}/{want_bad} 抓到"
    )
    print(
        f"selftest · {'✅' if not fp else '🔴'} 合法写法(防误用 / 纯指针 / 生成块说明 / 读法)误报 {fp}"
    )
    print(
        f"selftest · {'✅' if got == want else '🔴'} 文件面:块外命中 {got}(期望 SKILL 第 2 行 · reference 两式 · evals 原始行号 3 · 块内 / 档案 / evals 外 json 不报)"
    )
    return 0 if ok else 1


_EPILOG = """\
接入:
  ① 已接提交前钩子(源 = scripts/git_hooks/pre-commit · 入库 · install.py 装到共用钩子目录 · 2026-10-29 审计 A4):
       「规则登记表」那段里跑 `audit_rule_restatement.py --hook`(--hook 自己判暂存里有没有技能簇文件,没有就直接 0)
  ② 全量单测 tests/unit/test_rule_restatement.py 加一条:assert audit_rule_restatement.scan() == []
"""


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n", 1)[0],
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--count", action="store_true", help="只打计数")
    ap.add_argument("--hook", action="store_true", help="提交前钩子入口")
    ap.add_argument("--selftest", action="store_true", help="反向自测")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if a.hook:
        return hook_main()
    hits = scan()
    _report(hits, count_only=a.count)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
