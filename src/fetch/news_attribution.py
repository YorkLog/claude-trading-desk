"""快讯利空归因(DEC-223 · 2026-09-09)· **纯函数 · 无 IO · 可脱库单测**.

## 它治的是什么

`cls_telegraph` 的一行有 `matched_codes`(这条快讯提到了哪些票)和一段正文。
旧判据是这么写的(`trigger_scan_job._compute_exclude_frozen` 原文):

    hit = next((w for w in exclude_words if w in text), None)   # 整条全文找利空词
    for c in r["matched_codes"]:                                # 命中就把这条的票全冻上
        frozen[c] = hit

**盘面综述类快讯(午评 / 收评 / 涨跌停一览)天生是「多股 + 涨的跌的都提」**,
于是「正文某处出现了利空词」被当成了「这一整批票都有利空」。

真实案例(2026-09-09 · 本模块的起因)——
内蒙一机 600967 当日 **+4.76%**、盘中最高 15.22(涨停价 15.26),
被 11:31 财联社午评冻结,那条快讯挂了 **20 只**票,而原文是:

> 军工装备板块亦低开高走,亚星锚链涨停,国科军工、中科海讯、**内蒙一机涨幅居前**。
> 文化传媒板块大幅回调,三人行、出版传媒**跌停**,中信出版、中国科传、读者传媒跌幅居前。

**它在文中是「涨幅居前」的正面主角,「跌停」说的是另一段里的另一批票。**

## 判据(三档 · 从粗到细)

| 档 | 条件 | 判法 | 为什么 |
|---|---|---|---|
| ① 综述护栏 | `len(matched_codes) >= 8` | **一律不归因** | 多股综述不是个股利空载体;真利空公告从不挂 8 只票 |
| ② 单股快讯 | `len(matched_codes) == 1` | 整条归因(仍过豁免) | 整条都在讲它,句级切分反而会漏掉标题/正文分置的情况 |
| ③ 多股快讯 | `2 <= len < 8` | **句级归因** | 利空词必须与该股名/代码**同句**才算它的 |

🔴 **② 档为什么不能也改句级(2026-09-09 实测 · 差点改错)**:近 14 天 8,153 条单股快讯里,
**88 条是「整条命中而句级会漏」**。施工时我按标题把它们判成误配(「拟回购股份」「营收同比增
31.98%」怎么看都不像利空),**真读正文后全部是真利空**:
· `600337 ST美克` 标题「获债务豁免」,正文「公司处于**预重整**阶段…将被叠加实施**退市风险警示**…
  面临**终止上市风险**」
· `002514 *ST宝馨` 标题「营收同比降 4.73%」,正文「控股股东…通过司法拍卖**被动减持** 860 万股」
· 同票另一条正文「案件已**立案**受理」
⇒ **公告的行文习惯是:第一句点名,后续句用「公司」代指** ——
句级归因看不见那些后续句,改了就会把这 88 条真利空全放过去。
(那两条真·回购公告没有落进这 88 条里:豁免表的「增持」已经把它们拦下了。)

**豁免**(语义反转)在三档都先生效,且按**整条**判(不是同句 —— 理由见 `attribute_negative`
里那段实测):命中词与豁免搭配同时出现在这条快讯里 ⇒ 该词本次不算数。
治「提前终止减持计划」「减持计划届满」(利好 / 压力释放)被判成「减持」利空那一类。

## 边界(铁律 42.2 · 本判据无法区分的情况)

- **代词与跨句指代**:「公司拟减持…… 该股今日跌停」——「该股」指前句主语,句级判据看不见,
  会漏归因。取舍:漏归因 = 不冻结 = 可能带着利空下注,但方向与 DEC-162 P3-6
  「读失败降级不冻结(漏机会 > 骚扰)」一致,且单股快讯走 ② 整条归因已覆盖绝大多数真公告。
- **简称不一致**:PG `stocks.name` 与快讯用词不同(「中国石油」vs「中石油」)时,
  多股快讯里会归因失败。已做 `*ST` / 空格归一,更远的别名表不在本模块(那是 code 抽取侧的事)。
- **它不判利空真假**:只判「这条利空说的是不是这只票」。真假仍归人(哲学 1)。
"""

from __future__ import annotations

import re

#: 综述护栏:一条快讯挂到这么多票,它就是盘面综述,不再是个股利空载体。
#:
#: **8 的来处(2026-09-09 真跑 · 近 14 天 `cls_telegraph` 全量)**:
#:   · 真利空公告(标题含强利空词 · n=522):中位 **1** · p95 **1** · p99 10
#:   · 盘面综述(标题含午评/收评/一览 · n=135):中位 3 · p75 **18** · p90 **20**
#: 阈值敏感性(误杀真利空 / 拦住综述):5→1.5%/37.0% · **8→1.1%/29.6%** · 12→0.6%/27.4%。
#:
#: 🔴 **它与句级归因是串联的两道,而不是「护栏兜底、句级主判」** —— 护栏先跑、直接否决。
#: 实测(同一批数据):`codes>=8` 的 **231 条**综述,**去掉护栏、只跑句级也是 0 命中** ⇒
#: 两道在当前样本上**行为等价**。那为什么还留着它?
#: 因为句级的 0 命中是「利空词碰巧和股票名不同句」的结果,而护栏是把
#: **「盘面综述不是个股利空的载体」这条设计意图写死在代码里** ——
#: 前者依赖财联社的行文习惯,后者不依赖。留下的代价已量化:1.1%(6/522)。
#: ⚠️ 这是**动态数字**(铁律 38 半衰期):行情结构变了要重算,
#: 重算 = `uv run python scripts/check_catalyst_keyword_health.py --threshold-sweep`。
ROUNDUP_MIN_CODES = 8

#: 句末标点(切句用 · 不切逗号:逗号粒度会把「因涉嫌违规,被证监会立案」切断)
_SENTENCE_SPLIT = re.compile(r"[。！？；!?;\n\r]+")


def split_sentences(text: str) -> list[str]:
    """按句末标点切句(**不切逗号**)· 空句丢弃."""
    if not text:
        return []
    return [s for s in (p.strip() for p in _SENTENCE_SPLIT.split(text)) if s]


def normalize_name(name: str | None) -> str:
    """股票名归一:去 `*ST` / `ST` 前缀与内部空格(快讯常写不带 ST 的本名)."""
    if not name:
        return ""
    return re.sub(r"^\*?ST\s*", "", name.strip()).replace(" ", "")


def _mentions(sentence: str, code: str, name: str) -> bool:
    """这一句里有没有点到这只票(名字或代码)."""
    if code and code in sentence:
        return True
    return bool(name and name in sentence)


def _exempted(sentence: str, word: str, exemptions: dict[str, list[str]]) -> bool:
    """命中词在本句里是不是被豁免搭配抵消了(语义反转)."""
    return any(x in sentence for x in (exemptions.get(word) or []))


def attribute_negative(
    text: str,
    code: str,
    name: str | None,
    matched_codes_n: int,
    words: list[str],
    exemptions: dict[str, list[str]] | None = None,
) -> str | None:
    """这条快讯里的利空,是不是**这只票**的?是则返回命中词,否则 None.

    Args:
        text: `title + " " + content`(调用方拼好)
        code: 目标股票代码(6 位)
        name: 目标股票名(PG `stocks.name` · 允许 None,那时只按代码匹配)
        matched_codes_n: 这条快讯的 `matched_codes` 长度(**决定走哪一档**)
        words: 强利空词表(`hard_negative` · 不是 feed 噪声档 `exclude`)
        exemptions: 语义反转豁免表(`hard_negative_exemptions`)

    Returns:
        命中的利空词;不归因到本票时返回 None。
    """
    if not text or not words or matched_codes_n <= 0:
        return None
    # ① 综述护栏 —— 多股盘面综述不作个股利空归因(本模块 docstring 的那个案例)
    if matched_codes_n >= ROUNDUP_MIN_CODES:
        return None
    ex = exemptions or {}
    nm = normalize_name(name)
    sentences = split_sentences(text)
    if not sentences:
        return None
    # 🔴 豁免按**整条**判,不按句判(2026-09-09 实测定的口径 · 差点写反):
    #   语义反转是**整篇公告的主旨**,而公告的写法是「减持计划届满,累计减持 2.80%」——
    #   豁免搭配在前半句、归因词在后半句。按句判会让豁免表被架空:
    #   实测近 14 天单股快讯 8,153 条,按句判比按整条判**多抓 74 条**,
    #   而那 74 条全是「减持计划届满 / 实施完毕 / 期限届满」= **减持已完成、压力释放**,
    #   冻结它们纯属漏机会(乾照光电 300102 / 宗申动力 001696 / 华钰矿业 601020 …)。
    # ⚠️ 边界(铁律 42.2):一条快讯里「股东 A 终止减持、股东 B 新增减持」会被整条豁免。
    #   多股快讯(③ 档)尤其如此。取舍 = 少冻一次 > 误冻一次(哲学 7 · 红线 9)。
    active = [w for w in words if not _exempted(text, w, ex)]
    if not active:
        return None
    # ② 单股快讯:整条都在讲它 ⇒ 全句面参与(公告第一句点名、后续句用「公司」代指)
    # ③ 多股快讯:只认点到它名字/代码的句子
    single = matched_codes_n == 1
    for sent in sentences:
        if not single and not _mentions(sent, code, nm):
            continue
        for w in active:
            if w in sent:
                return w
    return None


def is_roundup(matched_codes_n: int) -> bool:
    """这条快讯是不是盘面综述(多股 · 不作个股利空归因)."""
    return matched_codes_n >= ROUNDUP_MIN_CODES
