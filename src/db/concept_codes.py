"""`parallel_sectors[].concept_code` 的**按名解析**(DEC-218 D6 / D10 · 2026-09-04)—— 写口常驻 + 一次性补齐脚本共用.

## 为什么要有它

D6「方向内 = key_stocks ∪ 链图节点 ∪ 映射概念成员」的第三条边靠 `parallel_sectors[].concept_code` →
`ths_concept_member`。现查(2026-09-04)90 条并列环节只有 43 条有码:研判场写环节名时不查
`ths_concept_index`,机器又从不替它查 ⇒ 半数方向的「概念成员」这条边**结构上是断的**,
方向内点火榜对它们只剩 key_stocks 那一小圈。

## 规则(单一真相 · 脚本与写口都从这里调)

1. 精确同名 → 2. 归一化同名(去空白 / 去「概念(股)/板块/行业/指数/环/(行业)/(A股)」尾缀 / 全角括号转半角 /
   大小写)→ 3. 环节名按 `/ · + 、` 拆段后逐段归一化同名 → 4. 包含匹配(索引名 ⊆ 环节名或反之,
   索引名 **≥3 字**、反向时环节名也 ≥3 字,取最长)。同级多候选优先 `type='N'`(概念)再 `'I'`(行业)。
5. 全部落空 ⇒ **不猜**,返 None + 最接近的候选名单(写口据此拒收并把候选印回给研判场)。
6. **「THS 没有对应概念」也是一个合法答案**,但必须**显式**写:`concept_code: null` +
   `concept_code_basis: "no_ths_concept:<一句为什么>"`(写口 `assert_parallel_sectors_coded` 认这个声明;
   漏写 basis 的 null 仍拒收 —— 「没填」与「答了没有」必须分得开)。

⚠️ 「行业口径」环节(chain.md 里写「无概念码·行业口径」)按第 4 步会落到 `type='I'` 的行业指数码 ——
那正是要的:雷达 `sector_state_daily` 的行业维读的就是这套行业分类。
"""

from __future__ import annotations

import re
from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")

_SQL_INDEX = """
SELECT ts_code, name, type FROM ths_concept_index
WHERE type IN ('N', 'I') AND name IS NOT NULL
ORDER BY CASE type WHEN 'N' THEN 0 ELSE 1 END, ts_code
"""

_SUFFIXES: tuple[str, ...] = (
    "概念股",
    "概念",
    "板块",
    "(行业)",
    "(a股)",
    "a股",
    "行业",
    "指数",
    "产业链",
    "环",
)
_CONTAINS_MIN_LEN = 3
_SPLIT_RE = re.compile(r"[/·+、,\uff0c;\uff1b|]")
_NOISE_RE = re.compile(r"[\s()\uff08\uff09【】\[\]『』「」·]")
#: 环节名里括号内的 6 位代码(如「跨境电商精品化(XXXXXX)」)—— 这是个股不是概念,先剥掉再匹配
_CODE_IN_NAME_RE = re.compile(r"[(\uff08]\s*\d{6}\s*[)\uff09]")


def _strip_suffixes(s: str) -> str:
    changed = True
    while changed and s:
        changed = False
        for suf in _SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf):
                s = s[: -len(suf)]
                changed = True
    return s


def normalize(name: str | None) -> str:
    """名字归一化(纯函数 · 单测钉住)· 空 ⇒ ''.

    顺序有讲究:先去尾缀再去括号 —— `白银(A股)` 的尾缀带括号,括号先剥掉就剥不干净了;
    剥完括号再剥一轮尾缀,接住 `xx(行业)` 这类里层还有尾缀的写法。
    """
    s = str(name or "").strip().lower()
    s = _CODE_IN_NAME_RE.sub("", s)
    s = s.replace("(", "(").replace(")", ")").replace(" ", "")
    s = _strip_suffixes(s)
    s = _NOISE_RE.sub("", s)
    return _strip_suffixes(s)


def load_concept_index(conn: Any) -> list[tuple[str, str, str]]:
    """`[(ts_code, name, type), ...]` · 概念(N)排前、行业(I)排后(同级优先概念)."""
    real = getattr(conn, "connection", conn)
    out: list[tuple[str, str, str]] = []
    for r in real.execute(_SQL_INDEX).fetchall():
        row = dict(r) if not isinstance(r, dict) else r
        out.append((str(row["ts_code"]), str(row["name"]), str(row["type"])))
    return out


def resolve_concept_code(
    sector: str, index: list[tuple[str, str, str]]
) -> tuple[tuple[str, str, str] | None, list[str]]:
    """环节名 → `((code, ths_name, how) | None, candidates)`(纯函数 · 不连库).

    `how` ∈ exact / normalized / segment / contains;`candidates` = 落空时最接近的 ≤5 个索引名
    (写口拒收文案用 · 让研判场一眼看到该写哪个)。
    """
    raw = str(sector or "").strip()
    if not raw or not index:
        return None, []
    # 1 · 精确同名
    for code, name, _t in index:
        if name == raw:
            return (code, name, "exact"), []
    norm = normalize(raw)
    if not norm:
        return None, []
    normed = [(code, name, t, normalize(name)) for code, name, t in index]
    # 2 · 归一化同名
    for code, name, _t, n in normed:
        if n and n == norm:
            return (code, name, "normalized"), []
    # 3 · 拆段后逐段归一化同名(「光模块CPO」→ 光模块 / cpo;「电解液/六氟磷酸锂」→ 两段)
    segs = [normalize(x) for x in _SPLIT_RE.split(raw)]
    segs = [x for x in segs if x and x != norm]
    for seg in segs:
        for code, name, _t, n in normed:
            if n and n == seg:
                return (code, name, "segment"), []
    # 4 · 包含匹配(索引名 ≥3 字 · 环节名 ≥3 字才许反向包含 · 取最长 · 概念优先于行业)
    best: tuple[int, int, str, str] | None = None  # (len, -type_rank, code, name)
    for code, name, t, n in normed:
        if len(n) < _CONTAINS_MIN_LEN:
            continue
        fwd = n in norm or any(n in s for s in segs)
        rev = len(norm) >= _CONTAINS_MIN_LEN and norm in n
        rev = rev or any(len(s) >= _CONTAINS_MIN_LEN and s in n for s in segs)
        if not (fwd or rev):
            continue
        rank = 0 if t == "N" else 1
        key = (len(n), -rank, code, name)
        if best is None or key[:2] > best[:2]:
            best = key
    if best is not None:
        return (best[2], best[3], "contains"), []
    # 5 · 落空 ⇒ 候选(共享 ≥1 个汉字的索引名 · 按共享字数排)
    chars = set(norm)
    scored = sorted(
        ((len(chars & set(n)), name, code) for code, name, _t, n in normed if n),
        key=lambda x: (-x[0], x[1], x[2]),
    )
    # 候选带码(`#566` ① · A4):研判场照着回执就能填,不必再去找「取码工具」——
    # 原文案让人去 `query_concept_flow` 取码,而 iFinD 独有的 `XXXXXX_*` 环节板块在那里取不到。
    # ⚠️ 码跟着每一行走,不按名反查:同名可跨两个命名空间(「炭黑」= 884051.TI 行业 / XXXXXX_XXXXXX 概念)
    return None, [f"{name}({code})" for sc, name, code in scored[:5] if sc > 0]


def resolve_parallel_sectors(
    conn: Any, parallel_sectors: list[Any] | None
) -> tuple[list[Any], list[dict[str, Any]]]:
    """给缺 `concept_code` 的项按名补码(**不动已有码**)· 返 `(新列表, 未解析明细)`.

    未解析明细每条 `{sector, candidates}`;调用方决定拒收(写口)还是列给人核(脚本)。
    输入不是 list / 项不是 dict ⇒ 原样带过(结构校验归 `_validate_parallel_sectors`)。
    """
    if not parallel_sectors or not isinstance(parallel_sectors, list):
        return list(parallel_sectors or []), []
    # 2026-09-13 · 声明前缀先规范化(分隔符容错)· 留痕由写口另取(`canonicalize_concept_basis`)
    parallel_sectors, _ = canonicalize_concept_basis(parallel_sectors)
    need = [
        it
        for it in parallel_sectors
        if isinstance(it, dict)
        and not str(it.get("concept_code") or "").strip()
        and not declared_no_concept(it)
    ]
    if not need:
        return list(parallel_sectors), []
    index = load_concept_index(conn)
    out: list[Any] = []
    unresolved: list[dict[str, Any]] = []
    for it in parallel_sectors:
        if (
            not isinstance(it, dict)
            or str(it.get("concept_code") or "").strip()
            or declared_no_concept(it)
        ):
            out.append(it)
            continue
        hit, cands = resolve_concept_code(str(it.get("sector") or ""), index)
        if hit is None:
            unresolved.append({"sector": it.get("sector"), "candidates": cands})
            out.append(it)
            continue
        code, ths_name, how = hit
        new = dict(it)
        new["concept_code"] = code
        # 留痕:机器按名匹配出来的码要能回溯(人工核的时候看得见它是「exact」还是「contains」)
        new["concept_code_basis"] = f"{how}:{ths_name}"
        out.append(new)
    return out, unresolved


NO_CONCEPT_PREFIX = "no_ths_concept:"
#: 两个环节合法地映到**同一个** THS 概念时的显式声明前缀(`pending_work #438` · 2026-09-08)。
#: THS 概念的粒度比链图环节粗,「两环共用一个概念」确实会发生 —— 所以**不硬拒**,
#: 但必须像 `no_ths_concept:` 一样**显式答一句**,否则「这两环各有各的读数」与
#: 「这两环在雷达上根本分不开」在库里长得一模一样(D10「环节可分辨」被假满足)。
SHARED_CONCEPT_PREFIX = "shared_concept:"

#: 🔴 声明前缀**按词识别、分隔符容错**(2026-09-13 · ICR 写口实拒 `no_ths_concept · <理由>` 一次)
#:
#: 英文冒号是规范写法;全角冒号 / 中点 / 破折号 / 竖线 / 纯空白**都认**,落库前统一规范化成
#: `no_ths_concept:<理由>` / `shared_concept:<理由>`(`canonicalize_concept_basis`)。
#: 这道闸要分开的是「没填」与「答了没有」—— 分隔符不是答案的一部分,拿它拒收只会换来一次
#: 无意义的重试(spec 模板此前根本没写这一格,研判场是照错误文案猜的)。
#: ⚠️ 词后面**没有理由**(`no_ths_concept:` 光秃秃)仍然不算声明 —— 那条是 #438 的本体,不动。
_DECL_RE = re.compile(
    r"^\s*(?P<word>no_ths_concept|shared_concept)\s*(?:[:：·•\-–—|]\s*|\s+)(?P<reason>\S.*)$",
    re.DOTALL,
)


_SEP_CHARS = ":：·•-–—| 	"


def _clean_reason(raw: str) -> str:
    """理由去掉首尾空白与**孤立的分隔符**(`no_ths_concept ·  ` 里那个 `·` 不是理由)."""
    return raw.strip().lstrip(_SEP_CHARS).strip()


def _declared(item: dict[str, Any], word: str) -> str | None:
    """返规范化后的 `word:<reason>`;不是该词的声明(或没带理由)⇒ None."""
    basis = item.get("concept_code_basis")
    if not isinstance(basis, str):
        return None
    m = _DECL_RE.match(basis)
    if not m or m.group("word") != word:
        return None
    reason = _clean_reason(m.group("reason"))
    return f"{word}:{reason}" if reason else None


def declared_no_concept(item: dict[str, Any]) -> bool:
    """该项是否**显式**声明「THS 无对应概念」(`concept_code_basis` = `no_ths_concept` + 分隔符 + 理由)."""
    return _declared(item, "no_ths_concept") is not None


def declared_shared_concept(item: dict[str, Any]) -> bool:
    """该项是否**显式**声明「与别的环节共用同一个 THS 概念」(带理由)."""
    return _declared(item, "shared_concept") is not None


def canonicalize_concept_basis(
    parallel_sectors: list[Any] | None,
) -> tuple[list[Any], list[str]]:
    """把 `concept_code_basis` 的声明前缀规范化成英文冒号写法 · 返 `(新列表, 规范化留痕)`(纯函数 · 不改入参).

    只动「是声明但分隔符不规范」的项;机器补码留下的 `exact:<名>` / 自由文本 / 非 dict 项原样带过。
    留痕给写口回执(`normalizations`)—— 机器替人改了字,必须让人看见改了什么。
    """
    if not parallel_sectors or not isinstance(parallel_sectors, list):
        return list(parallel_sectors or []), []
    out: list[Any] = []
    notes: list[str] = []
    for it in parallel_sectors:
        if not isinstance(it, dict):
            out.append(it)
            continue
        basis = it.get("concept_code_basis")
        canon: str | None = None
        if isinstance(basis, str):
            m = _DECL_RE.match(basis)
            if m and _clean_reason(m.group("reason")):
                canon = f"{m.group('word')}:{_clean_reason(m.group('reason'))}"
        if canon is not None and canon != basis:
            new = dict(it)
            new["concept_code_basis"] = canon
            out.append(new)
            notes.append(
                f"parallel_sectors[{it.get('sector')!r}].concept_code_basis 规范化:{basis!r} → {canon!r}"
            )
        else:
            out.append(it)
    return out, notes


def _assert_codes_exist(known_codes: set[str] | None, parallel_sectors: list[Any]) -> None:
    """码必须真在 `ths_concept_index` 里(`pending_work #438` · 2026-09-08).

    🔴 **原守卫只问「有没有填」不问「填的对不对」** —— 任何非空字符串都放行,
    于是「伪码 / 错源」这一类从写口一路进库,而雷达对它们返 no_match、
    方向信号页的四态与 z 分位在这些环上**既不能证实也不能证否**。
    `known_codes=None`(取不到索引)⇒ 不拦(fail-open 是刻意的:索引表挂了不该挡住研判场落库),
    但**不许静默** —— 调用方会记一行 warning。
    """
    if not known_codes:
        return
    bad = [
        f"{it.get('sector')!r}→{str(it.get('concept_code')).strip()}"
        for it in parallel_sectors
        if isinstance(it, dict)
        and str(it.get("concept_code") or "").strip()
        and str(it.get("concept_code")).strip() not in known_codes
    ]
    if bad:
        raise ValueError(
            "parallel_sectors[].concept_code 不在 `ths_concept_index` 里(伪码 / 错源 · #438):"
            + " · ".join(bad)
            + " —— 请从 `query_concept_flow(period='realtime')` 取真码,"
            "或显式写 `concept_code: null` + `concept_code_basis: 'no_ths_concept:<为什么>'`"
        )


def _assert_codes_distinguishable(parallel_sectors: list[Any]) -> None:
    """同一方向内,一个概念码只能挂一个环节 —— 除非**每个**共用方都显式声明(#438).

    为什么不硬拒重复:THS 概念粒度比链图环节粗,两环合法共用确实会发生
    (实证 2026-09-08 `fluorspar_fluorochem_chain`:含氟制冷剂 与 含氟聚合物·电子氟材料
    同挂 `885551.TI 氟化工概念`)。硬拒会逼研判场去**编一个码**,那比共用坏得多。
    ⇒ 要的是**把共用说出来**,让下游知道这两环在雷达上拿到的是同一个读数。
    """
    from collections import Counter

    counts = Counter(
        str(it.get("concept_code")).strip()
        for it in parallel_sectors
        if isinstance(it, dict) and str(it.get("concept_code") or "").strip()
    )
    dups = {c for c, n in counts.items() if n > 1}
    if not dups:
        return
    undeclared: list[str] = []
    for it in parallel_sectors:
        if not isinstance(it, dict):
            continue
        cc = str(it.get("concept_code") or "").strip()
        if cc in dups and not declared_shared_concept(it):
            undeclared.append(f"{it.get('sector')!r}→{cc}")
    if undeclared:
        raise ValueError(
            "同一方向内 concept_code 重复但未声明(#438 · D10「环节可分辨」会被假满足):"
            + " · ".join(undeclared)
            + " —— 共用是合法的,但每个共用方都要写 "
            "`concept_code_basis: 'shared_concept:<为什么这两环只能用同一个概念>'`;"
            "否则「两环各有读数」与「两环在雷达上分不开」在库里长得一模一样"
        )


def assert_parallel_sectors_coded(
    parallel_sectors: list[Any] | None, known_codes: set[str] | None = None
) -> None:
    """写口守卫(DEC-218 D10「新增方向写入时概念代码必填」)· 纯函数.

    每一项要么有 `concept_code`(str),要么显式声明无对应概念(见 `declared_no_concept`);
    两者都没有 ⇒ ValueError(文案带 `candidates`,由 `resolve_parallel_sectors` 的未解析明细拼进来)。
    """
    if not parallel_sectors:
        return
    bad: list[str] = []
    for it in parallel_sectors:
        if not isinstance(it, dict):
            continue
        if str(it.get("concept_code") or "").strip() or declared_no_concept(it):
            continue
        cands = it.get("_candidates") or []
        hint = f"(最接近:{' / '.join(map(str, cands))})" if cands else ""
        bad.append(f"{it.get('sector')!r}{hint}")
    if bad:
        raise ValueError(
            "parallel_sectors[].concept_code 必填(DEC-218 D10):以下环节按名匹配不到 "
            "`ths_concept_index`,按「最接近」候选括号里的码填(候选取自同花顺概念全目录,含 iFinD 独有的 "
            "`001042_*` 环节板块;885 / 886 概念也可从 `query_concept_flow(period='realtime')` 的 concept_code 列取),"
            "或显式写 `concept_code: null` + `concept_code_basis: 'no_ths_concept:<为什么>'` —— "
            "「没填」与「答了没有」必须分得开 · " + " · ".join(bad)
        )
    # 🔴 #438(2026-09-08)· 上面那段只答了「填没填」,下面两条答「填的对不对」与「分不分得开」
    _assert_codes_exist(known_codes, parallel_sectors)
    _assert_codes_distinguishable(parallel_sectors)


__all__ = [
    "NO_CONCEPT_PREFIX",
    "SHARED_CONCEPT_PREFIX",
    "assert_parallel_sectors_coded",
    "canonicalize_concept_basis",
    "declared_no_concept",
    "declared_shared_concept",
    "load_concept_index",
    "normalize",
    "resolve_concept_code",
    "resolve_parallel_sectors",
]
