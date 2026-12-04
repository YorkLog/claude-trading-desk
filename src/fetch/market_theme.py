"""题材 = 线(🔴 DEC-307 · 2026-10-26 夜 ·用户拍板设计七点 A~G(略)· 0-LLM 纯函数为主).

⚠️ DEC-307 钦定(2026-10-26)· 重大变更需用户当场拍板 · 设计稿 `docs/audits/DESIGN-2026-10-26-theme-is-the-line.md`

## 为什么

用户10-26:(略)「还有市场交易给他按照什么题材」。
现查(设计稿 §3):主线页的行是**当日切出来的簇**,线的身份(簇码 / 簇号)取当天哪个概念当宿主 ——
10-26「燃料电池」概念当天 3 家涨停、原因都是机器人 ⇒ 改名「机器人」⇒ 把 27 家的机器人词簇同名并进来 ⇒ 这条线的键成了燃料电池的码、
家数印 3;机器人线的簇号 12 天换了 4 次;过去 6 周连板票 24% 的票日簇号与昨天对不上。题材是跨日连续的,当日簇不是。

## 定义(本模块是唯一出处)

- **题材** = 市场交易一只票的理由 = 一条线。**题材键** = `reason:<题材词>`(与词簇键同一形态 · 跨日不变)· 簇号跟题材键走
  (`market_mainline_daily.assign_cluster_ids_db`:同日 → **最近一次同题材键**的号 → 跨日缝合 → 新号)。
- **题材词** = 市场自己的话:原因词按词族归一(`REASON_TOKEN_FAMILIES` · 2026-10-28 起 43 族 · 全史体检定 · 一个词命中几族按最靠右的触发词归)· 概念簇用它的**真名**
  (概念名本身是多数成员的原因 ⇒ 概念名;否则多数成员共享的原因词 · `apply_true_name`)去掉「概念」尾缀再归一。
  成员原因各异的概念簇(`heterogeneous`)、宽概念、非题材词(业绩 / 资本运作)**不是题材** —— 只是包装。
- **概念板块** = 包装与别名:概念簇按题材键并进题材,概念名进题材行的「并入:」别名(认线第 1 档 · `home_line.merged_names`),
  概念成员只进强候选的候选面;**不再给线身份,也不算进线的家数**。
- **题材行(主线页一行)** = 一个题材当天的样子:家数 / 炸板 / 最高板 / 龙头 / 昨停溢价 / 第几天 / 峰值 / 相位 **全按归属这个题材的票算**
  (归属 = `home_line.load_homes` · 一票一源 DEC-306 不变,只是可归的线换成题材行)。
- **历史日的题材票**(第几天 / 峰值 / 昨停溢价 / 簇档案):那天的涨停票按那天的原因逐词对题材行(`home_line._match` 同一把尺 ·
  第一个对得上的题材定)—— 不依赖那天落库的页长什么样(旧页的行是概念簇也一样算)。
- **旧页行 → 题材**(`theme_key_of_row` / `as_theme_rows`):10-26 之前落库的行是概念簇;读方跨日读旧行时先按同一规则换成题材键、
  同题材的几行并成一行(10-23 工业机器人 #612 / 人形机器人 #619 / 机器人 #631 ⇒ 一条「机器人」)。新页行原样通过。

## 判据无法区分的情况(如实)

- 同一条线市场用了两个互不包含、也不在同一词族的词(「数据要素」/「数据安全」)⇒ 机器认作两个题材;研判场第 7 格可逐只裁并。
- 词族是手定的表(43 族 · 审过不并的泛词见 `REASON_FAMILY_NOT_MERGED`);表外的近义词(「AI眼镜」/「智能眼镜」)靠「新词包含题材词」与概念别名对,对不上就分成两个题材 —— 18:20 运维日报【切簇词族 · 候选】每天列出「合起来够成线、单个写法都不够」/「两种写法各自成行」的词,交拍板加族。
- 炸板行全库没有原因 ⇒ 炸板票靠近 10 日的原因 / 快讯 / 主驱动认题材,都没有 ⇒ 不进任何题材的炸板数。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 题材键前缀(= 词簇键前缀 · `market_mainline_daily.anchor_of` 认它)
THEME_KEY_PREFIX = "reason:"
#: 🔴 DEC-307 判据五件(`constant_registry` `market_theme.THEME_DORMANT_TD`)
#:   ① 定义:近这么多个落库数据日出现过的题材,建页时仍是**候选**(当天的票能认到它 · 认到了才上页 · 设计 C);
#:      上一数据日够线状态判一类(封板 ≥3 家或最高 ≥2 板)的题材当天没票也留行(DEC-312 线状态要在今天这一行上判 · 2026-10-30)。读方只认落库的行(评审 M5 · 2026-10-26 夜:
#:      没上页的休眠题材不是读方可归的线 —— 与 DEC-306「最新说法的来源今天不是线 ⇒ 无线」一致);同词复出用回原号
#:   ② 口径:主线页落库的数据日(`market_mainline_daily.trade_date`)· 含当天
#:   ③ 初值来源:下注窗 ≤10 个交易日(闸门 15 · DEC-289 P6)—— 与 `home_line.HOME_EVIDENCE_LOOKBACK_TD` 同长:
#:      说法往回看 10 日,题材也在场 10 日,两边对得上;非回测
#:   ④ 修正触发:周会念「题材休眠后 10 日内同词复出」占新题材比例连续 2 周 > 30% ⇒ 复审
#:   ⑤ 变更日志 `constant_registry`
THEME_DORMANT_TD = 10
#: 包装标签(落库 `labels`):题材行上印「这一题材当天还被哪些概念包着」(不进认线词表 · 认线读「并入:」)
PACKAGE_LABEL_PREFIX = "包装:"
#: 包装标签最多印几个概念
PACKAGE_PRINT_MAX = 4
#: 新页行的标记标签(读方据此知道这一行已是题材行 · 旧行没有 · `home_line._READING_LABELS` 认它是读数标签)
THEME_ROW_LABEL = "题材线"
#: 题材行上「归属票 ≥2 只共同写的词」(读数 · 带「:」不进认线词表)
SHARED_WORDS_LABEL = "共写词:"


def strip_concept(name: Any) -> str:
    """概念名去掉「概念」尾缀(纯函数):「机器人概念」⇒「机器人」;「概念」两字本身 / 太短 ⇒ 原样."""
    n = str(name or "").strip()
    if n.endswith("概念") and len(n) > 3:
        n = n[: -len("概念")].strip()
    return n


def theme_word(name: Any) -> str | None:
    """名字 → 题材词(纯函数):去「概念」尾缀 → 词族归一 → 非题材词 / 太短 ⇒ None."""
    from src.fetch.market_mainline_daily import normalize_reason_token, token_kind

    w = normalize_reason_token(strip_concept(name))
    if len(w) < 2 or token_kind(w) == "non_theme":
        return None
    return w


def theme_key(word: str | None) -> str | None:
    return f"{THEME_KEY_PREFIX}{word}" if word else None


def major_word(codes: Iterable[str], by_code: Mapping[str, Mapping[str, Any]]) -> str | None:
    """一组涨停票**多数**写的题材词(纯函数 · 词族归一后数 · ≥2 票且 ≥ 一半 · 与真名规则同一把尺)· 凑不出 ⇒ None."""
    from collections import Counter

    from src.fetch.market_mainline_daily import (
        REASON_NAME_MIN_VOTES,
        normalize_reason_token,
        reason_tokens,
        token_kind,
    )

    cs = [str(c) for c in codes]
    if not cs:
        return None
    cnt: Counter[str] = Counter()
    for c in cs:
        seen: set[str] = set()
        for t in reason_tokens((by_code.get(c) or {}).get("reason")):
            if token_kind(t) == "non_theme":
                continue
            w = normalize_reason_token(t)
            if w not in seen:
                seen.add(w)
                cnt[w] += 1
    if not cnt:
        return None
    w, n = cnt.most_common(1)[0]
    return w if n >= REASON_NAME_MIN_VOTES and n * 2 >= len(cs) else None


def theme_key_of_cluster(
    cl: Any, by_code: Mapping[str, Mapping[str, Any]] | None = None
) -> str | None:
    """当日切簇结果(`market_mainline_daily.Cluster`)→ 题材键(纯函数):词簇 = 自己的键;概念簇 = **多数成员实际写的题材词**
    (`major_word` · 给了 `by_code` 才数 · 例:概念「共封装光学(CPO)」的票原因写「CPO」⇒ `reason:CPO`)→ 凑不出多数词再看真名;
    成员原因各异 / 宽概念背景 ⇒ None(包装,不是题材)."""
    key = str(getattr(cl, "key", "") or "")
    if key.startswith(THEME_KEY_PREFIX):
        return key.split("@", 1)[0]
    if "宽概念背景" in (getattr(cl, "labels", None) or []):
        return None
    if by_code is not None:
        w = major_word(getattr(cl, "hit", None) or [], by_code)
        if w:
            return theme_key(theme_word(w))
    if getattr(cl, "heterogeneous", False):
        return None
    return theme_key(theme_word(getattr(cl, "name", None)))


def _merged_parts(labels: Iterable[Any]) -> list[str]:
    out: list[str] = []
    for lab in labels or []:
        t = str(lab)
        if not t.startswith("并入:"):
            continue
        for part in t[len("并入:") :].split("/"):
            part = part.split("…", 1)[0].strip()
            if part and part not in out:
                out.append(part)
    return out


# rule:line.theme_is_the_line
def theme_key_of_row(row: Mapping[str, Any]) -> str | None:
    """一条主线页行(落库行 / 内存行 · 新旧都收)→ 题材键(纯函数):`reason:` 键 ⇒ 自己;概念行并入了词簇 `reason:<词>` ⇒ 那个词;
    其余概念行按簇名(落库时已是真名)的题材词;成员原因各异 / 宽概念背景 ⇒ None."""
    ck = str(row.get("cluster_key") or "")
    if ck.startswith(THEME_KEY_PREFIX):
        return ck.split("@", 1)[0]
    labels = [str(x) for x in (row.get("labels") or [])]
    for part in _merged_parts(labels):
        if part.startswith(THEME_KEY_PREFIX):
            return part.split("@", 1)[0]
    if "成员原因各异" in labels or "宽概念背景" in labels:
        return None
    return theme_key(theme_word(row.get("cluster_name")))


#: 题材行标签里记「这条题材包着的概念码」(与 `home_line.CONCEPT_CODES_LABEL` 同一个前缀 · 主驱动按板块码认线用)
CONCEPT_CODES_LABEL = "概念码:"


def _label_codes(labels: Iterable[Any]) -> list[str]:
    out: list[str] = []
    for lab in labels or []:
        t = str(lab)
        if t.startswith(CONCEPT_CODES_LABEL):
            for p in t[len(CONCEPT_CODES_LABEL) :].split("/"):
                p = p.strip()
                if p and p not in out:
                    out.append(p)
    return out


def _codes(v: Any) -> list[str]:
    out: list[str] = []
    for e in v or []:
        c = e.get("code") if isinstance(e, dict) else e
        if c and str(c) not in out:
            out.append(str(c))
    return out


def as_theme_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """一天的主线页行 → 题材行(纯函数 · 读方跨日读旧页用 · 新页行原样通过):按 `theme_key_of_row` 归并,包装行(None)丢掉。

    并成一行时:键 = 题材键 · 簇号 / 簇名取名次最好的那行 · 龙头取板数最高的那行 · 名单字段并集 · 原概念名**本身就是这个题材的词**
    的才进「并入:」别名与「概念码:」(评审 H2 · 改名并进来的概念只是包装)·
    `n_up` 取各行最大(只作认线平手键)。输入行若已是题材行(键唯一)⇒ 逐字段原样(不改名次 / 标签)。"""
    by_key: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    order: list[str] = []
    for r in sorted(rows, key=lambda x: int(x.get("rank") or 10**6)):
        k = theme_key_of_row(r)
        if k is None:
            continue
        if k not in by_key:
            order.append(k)
        by_key[k].append(r)
    out: list[dict[str, Any]] = []
    for k in order:
        grp = by_key[k]
        head = dict(grp[0])
        if len(grp) == 1 and str(head.get("cluster_key") or "") == k:
            out.append(head)
            continue
        word = k[len(THEME_KEY_PREFIX) :]
        aliases: list[str] = []
        codes: list[str] = []
        for r in grp:
            # 原概念名:改过名的行在〔概念:…〕里,否则就是簇名(评审 H2:只有它本身就是这个题材的词才算别名 / 收码)
            orig = next(
                (
                    str(x)[len("概念:") :].strip()
                    for x in (r.get("labels") or [])
                    if str(x).startswith("概念:")
                ),
                str(r.get("cluster_name") or "").strip(),
            )
            ck = str(r.get("cluster_key") or "")
            if orig and is_alias_of(orig, word):
                if orig != word and orig not in aliases:
                    aliases.append(orig)
                if ck and not ck.startswith(THEME_KEY_PREFIX) and ck not in codes:
                    codes.append(ck)
            for p in _merged_parts(r.get("labels") or []):
                if not p.startswith(THEME_KEY_PREFIX) and p not in aliases and is_alias_of(p, word):
                    aliases.append(p)
            for c in _label_codes(r.get("labels") or []):
                if c not in codes:
                    codes.append(c)
        labels = [
            x
            for x in (head.get("labels") or [])
            if not str(x).startswith(("并入:", CONCEPT_CODES_LABEL))
        ]
        als = [a for a in aliases if a != word]
        if als:
            labels.append("并入:" + "/".join(als))
        if codes:
            labels.append(CONCEPT_CODES_LABEL + "/".join(codes))
        # 龙头取并进来的几行里板数最高的(评审 L:名次最好那行的龙头不一定是这条题材的龙头 · 10-23 机器人 002535 vs 603278)
        top = max(
            grp, key=lambda r: (int(r.get("leader_boards") or 0), -int(r.get("rank") or 10**6))
        )
        merged: dict[str, Any] = {
            **head,
            "cluster_key": k,
            "labels": labels,
            "n_up": max(int(r.get("n_up") or 0) for r in grp),
            "leader_code": top.get("leader_code"),
            "leader_boards": top.get("leader_boards"),
        }
        for col in ("hit_codes",):
            seen: dict[str, Any] = {}
            for r in grp:
                for e in r.get(col) or []:
                    c = str(e.get("code") if isinstance(e, dict) else e)
                    seen.setdefault(c, e)
            merged[col] = list(seen.values())
        for col in ("first_boards", "second_boards", "high_boards", "blowup_codes", "surge_codes"):
            acc: list[Any] = []
            for r in grp:
                for c in _codes(r.get(col)):
                    if c not in acc:
                        acc.append(c)
            merged[col] = acc
        out.append(merged)
    return out


def reason_theme_key(
    reason: Any, rows: Sequence[Mapping[str, Any]], day: date_type | None = None
) -> str | None:
    """一句涨停原因 → 对上的题材键(纯函数 · `home_line._match` 同一把尺:逐词从前往后,第一个对得上的题材定)· 对不上 ⇒ None."""
    from src.fetch.home_line import TIER_REASON, Evidence, _match
    from src.fetch.market_mainline_daily import _split_reason

    words = tuple(_split_reason(reason))
    if not words:
        return None
    m = _match(Evidence(day or date_type.min, TIER_REASON, words), rows)
    return str(m[0].get("cluster_key") or "") or None if m is not None else None


def day_theme_sets(
    day_reasons: Mapping[date_type, Mapping[str, Any]], rows: Sequence[Mapping[str, Any]]
) -> dict[date_type, dict[str, set[str]]]:
    """逐日题材票(纯函数):{日: {题材键: 当天涨停且原因对上该题材的票}} · 同一句原因只认一次(按原因串记忆)."""
    memo: dict[str, str | None] = {}
    out: dict[date_type, dict[str, set[str]]] = {}
    for d, m in day_reasons.items():
        per: dict[str, set[str]] = defaultdict(set)
        for c, reason in m.items():
            rs = str(reason or "")
            if not rs:
                continue
            if rs not in memo:
                memo[rs] = reason_theme_key(rs, rows, d)
            k = memo[rs]
            if k:
                per[k].add(str(c))
        out[d] = dict(per)
    return out


def is_alias_of(name: Any, word: str) -> bool:
    """一个概念名是不是题材 `word` 的别名(纯函数):它自己的题材词(去「概念」· 词族归一)就是 `word`."""
    return theme_word(name) == word


FAMILY_LABEL_PREFIX = "词族:"


def add_family_label(fam_labels: list[str], lab: Any) -> None:
    """同一词族的标签并成一格(就地 · 纯函数 · 2026-10-30):当天切簇与近期在场行各带一格「词族:<族名>(原词/…)」,
    原词名单逐日不同 ⇒ 按整串去重会把同一族印成四五格(10-29 机器人簇实测 4 格)。按族名并:原词取并集,先到先排
    (当天的在前)· 标签只给人看归一了哪些词,认线读族表不读它(`market_mainline_daily._family_name_and_labels` docstring)."""
    s = str(lab or "")
    if not s.startswith(FAMILY_LABEL_PREFIX):
        return
    body = s[len(FAMILY_LABEL_PREFIX) :]
    i = body.find("(")
    if i <= 0 or not body.endswith(")"):
        if s not in fam_labels:
            fam_labels.append(s)
        return
    fam, words = body[:i], [w for w in body[i + 1 : -1].split("/") if w]
    head = f"{FAMILY_LABEL_PREFIX}{fam}("
    for k, old in enumerate(fam_labels):
        if old.startswith(head) and old.endswith(")"):
            have = [w for w in old[len(head) : -1].split("/") if w]
            fam_labels[k] = head + "/".join(have + [w for w in words if w not in have]) + ")"
            return
    fam_labels.append(head + "/".join(dict.fromkeys(words)) + ")")


def _add_package(pk: list[tuple[str, int]], name: str, n: int) -> None:
    """包装概念去重(同名留家数大的)."""
    for i, (p, m) in enumerate(pk):
        if p == name:
            if n > m:
                pk[i] = (p, n)
            return
    pk.append((name, n))


def theme_candidates(
    clusters: Sequence[Any],
    tokens: Sequence[Any],
    recent_rows: Sequence[Mapping[str, Any]] = (),
    by_code: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """当天可归的题材(纯函数 · DEC-307 B / C):当日切簇(概念簇 + 并入后剩下的词簇)与全部词簇按题材键归并 + 近期在场题材.

    返认线用的行(`home_line.home_of` 读的形态):`cluster_key` / `cluster_name` / `labels`(词族 · 「并入:」别名)/ `n_up`(候选票数 ·
    只作认线平手键)/ `hit_codes`(候选票),另带私有键 `_members`(概念成员 ∪ 词簇成员 · 强候选的候选面)/ `_hits` / `_blowups` /
    `_packages`([(概念名, 当日家数)])/ `_recent`(只因近期在场才在 · 当天切簇没切出它)。"""
    cand: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    def _get(key: str) -> dict[str, Any]:
        c = cand.get(key)
        if c is None:
            word = key[len(THEME_KEY_PREFIX) :]
            c = cand[key] = {
                "cluster_key": key,
                "cluster_name": word,
                "cluster_id": None,
                "labels": [],
                "n_up": 0,
                "hit_codes": [],
                "_aliases": [],
                "_family": [],
                "_members": set(),
                "_hits": [],
                "_blowups": [],
                "_packages": [],
                "_codes": [],
                "_recent": False,
                "_named": False,
            }
            order.append(key)
        return c

    for cl in list(tokens) + list(clusters):
        key = theme_key_of_cluster(cl, by_code)
        if key is None:
            continue
        c = _get(key)
        word = key[len(THEME_KEY_PREFIX) :]
        ck = str(getattr(cl, "key", "") or "")
        is_token = ck.startswith(THEME_KEY_PREFIX)
        if is_token and not c["_named"]:
            c["cluster_name"] = str(getattr(cl, "name", "") or word)
            c["_named"] = True
        for lab in getattr(cl, "labels", None) or []:
            add_family_label(c["_family"], lab)
        if not is_token:
            # 🔴 评审 H1 / H2(2026-10-26 夜):只有**概念名本身就是这个题材的词**的概念才算别名、才收它的码(人形机器人 / 工业机器人 /
            #    减速器 ⇒ 机器人);当天碰巧被这个题材的票占了多数、被改名并进来的概念(燃料电池 / 家用电器 / 在线教育)只是包装 ——
            #    记成别名会让「文化传媒」快讯、「小米汽车」主驱动的票被吸进机器人线(实测 11 只 · 10-26)
            orig = str(getattr(cl, "alias", None) or getattr(cl, "name", "") or "").strip()
            if orig and is_alias_of(orig, word):
                if orig != word and orig not in c["_aliases"]:
                    c["_aliases"].append(orig)
                if ck and ck not in c["_codes"]:
                    c["_codes"].append(ck)
            elif orig:
                _add_package(c["_packages"], orig, len(getattr(cl, "hit", []) or []))
            for n in getattr(cl, "merged", None) or []:
                n = str(n or "").strip()
                if (
                    n
                    and not n.startswith(THEME_KEY_PREFIX)
                    and n != word
                    and is_alias_of(n, word)
                    and n not in c["_aliases"]
                ):
                    c["_aliases"].append(n)
        c["_members"] |= set(getattr(cl, "members", None) or ())
        for x in getattr(cl, "hit", None) or []:
            if x not in c["_hits"]:
                c["_hits"].append(x)
        for x in getattr(cl, "blowup", None) or []:
            if x not in c["_blowups"]:
                c["_blowups"].append(x)
    for r in as_theme_rows(recent_rows):
        key = str(r["cluster_key"])
        if key in cand:
            c = cand[key]
        else:
            c = _get(key)
            c["_recent"] = True
            c["cluster_name"] = str(r.get("cluster_name") or c["cluster_name"])
        for lab in r.get("labels") or []:
            add_family_label(c["_family"], lab)
        for p in _merged_parts(r.get("labels") or []):
            if (
                not p.startswith(THEME_KEY_PREFIX)
                and p not in c["_aliases"]
                and p != key[len(THEME_KEY_PREFIX) :]
            ):
                c["_aliases"].append(p)
        for cc in _label_codes(r.get("labels") or []):
            if cc not in c["_codes"]:
                c["_codes"].append(cc)
    out: list[dict[str, Any]] = []
    for key in order:
        c = cand[key]
        labels = list(c["_family"])
        if c["_aliases"]:
            labels.append("并入:" + "/".join(c["_aliases"]))
        if c["_codes"]:
            labels.append(CONCEPT_CODES_LABEL + "/".join(c["_codes"]))
        c["labels"] = labels
        c["n_up"] = len(c["_hits"])
        c["hit_codes"] = [{"code": x} for x in c["_hits"]]
        out.append(c)
    return out


def recent_theme_rows_sql() -> str:
    """近 `THEME_DORMANT_TD` 个落库数据日(< d)的主线页行(认线 / 候选题材 · 旧页行由 `as_theme_rows` 换成题材)."""
    return (
        "SELECT trade_date, rank, cluster_id, cluster_key, cluster_name, labels, n_up, leader_code, leader_boards, "
        "hit_codes, first_boards, second_boards, high_boards, blowup_codes, surge_codes "
        "FROM market_mainline_daily WHERE trade_date IN ("
        "  SELECT DISTINCT trade_date FROM market_mainline_daily WHERE trade_date < %(d)s "
        f"  ORDER BY trade_date DESC LIMIT {int(THEME_DORMANT_TD)}"
        ") ORDER BY trade_date DESC, rank"
    )


def recent_themes(cur: Any, d: date_type) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """读库:近 `THEME_DORMANT_TD` 个数据日的题材(每个题材取最近那天的一行)+ 上一数据日各题材的龙头板数与封板家数(够线状态判一类的留行用 · 2026-10-30)."""
    from src.fetch.home_line import _fetch

    raw = _fetch(cur, recent_theme_rows_sql(), {"d": d})
    days = sorted({r["trade_date"] for r in raw}, reverse=True)
    latest: dict[str, dict[str, Any]] = {}
    prev_leaders: dict[str, dict[str, Any]] = {}
    for i, day in enumerate(days):
        for r in as_theme_rows([x for x in raw if x["trade_date"] == day]):
            k = str(r["cluster_key"])
            latest.setdefault(k, r)
            if i == 0 and (r.get("leader_code") or int(r.get("n_up") or 0) > 0):
                prev_leaders[k] = {
                    "code": str(r.get("leader_code") or ""),
                    "boards": int(r.get("leader_boards") or 0),
                    "n_up": int(r.get("n_up") or 0),
                }
    return list(latest.values()), prev_leaders


def theme_clusters(cands: Sequence[Mapping[str, Any]]) -> list[Any]:
    """候选题材行 → `market_mainline_daily.Cluster`(盘中涨停快照用 · 纯函数):键 / 名 / 认线标签照候选行,
    `hit` / `blowup` / `members` = 切簇时落进这个题材的票(只作挂名读数 · 归属以认线为准)."""
    from src.fetch.market_mainline_daily import Cluster

    out: list[Any] = []
    for c in cands:
        out.append(
            Cluster(
                key=str(c["cluster_key"]),
                name=str(c.get("cluster_name") or c["cluster_key"]),
                labels=list(c.get("labels") or []),
                hit=list(c.get("_hits") or []),
                blowup=list(c.get("_blowups") or []),
                members=set(c.get("_members") or ()),
                n_members=len(set(c.get("_members") or ())),
            )
        )
    return out


def theme_clusters_for(
    conn: Any,
    d: date_type,
    rows: Sequence[Mapping[str, Any]],
    concept_rows: Sequence[Mapping[str, Any]],
    clusters: Sequence[Any],
) -> list[Any]:
    """盘中涨停快照的「簇」= 题材(🔴 DEC-307 · 与夜里主线页同一把尺):此刻的涨停池切簇(概念簇 · 合并前概念簇真名 · 词簇)按题材键归并
    ∪ 上一数据日起近 `THEME_DORMANT_TD` 日在场的题材(昨夜主线页)⇒ Cluster 列表(读近期题材失败 ⇒ 只用此刻切出来的)."""
    from src.fetch.market_mainline_daily import concept_theme_clusters, token_clusters_of

    by_code = {str(r["code"]): dict(r) for r in rows}
    ups = {c for c, r in by_code.items() if r.get("limit_status") == "U"}
    zs = {c for c, r in by_code.items() if r.get("limit_status") == "Z"}
    tokens = token_clusters_of(by_code, ups, zs)
    raw = concept_theme_clusters(by_code, ups, zs, [dict(x) for x in concept_rows])
    try:
        recent, _prev = recent_themes(conn, d)
    except Exception as e:  # noqa: BLE001 · 近期题材只是补充
        logger.warning(
            f"market_theme · 盘中读近期题材失败(只按此刻切簇认)· {type(e).__name__}: {e!s:.120}"
        )
        recent = []
    return theme_clusters(theme_candidates(list(clusters) + raw, tokens, recent, by_code))


__all__ = [
    "CONCEPT_CODES_LABEL",
    "FAMILY_LABEL_PREFIX",
    "add_family_label",
    "is_alias_of",
    "PACKAGE_LABEL_PREFIX",
    "PACKAGE_PRINT_MAX",
    "THEME_DORMANT_TD",
    "THEME_KEY_PREFIX",
    "SHARED_WORDS_LABEL",
    "THEME_ROW_LABEL",
    "major_word",
    "as_theme_rows",
    "day_theme_sets",
    "reason_theme_key",
    "recent_theme_rows_sql",
    "recent_themes",
    "strip_concept",
    "theme_candidates",
    "theme_clusters",
    "theme_clusters_for",
    "theme_key",
    "theme_key_of_cluster",
    "theme_key_of_row",
    "theme_word",
]
