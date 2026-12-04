"""外媒英文 → 中文规范词(0 LLM · 纯函数 · 无 IO)—— 让外媒走快讯同一条触发链(DEC-230 §6.23).

## 它治什么(2026-09-17 现查)

外媒(路透 / 彭博)入库 30 天 2.6 万条,**机器触发面一条都没用上**:
快讯的全部机器读方(隔夜机会扫描 / 盘中催化 feed / 强利空闸 / 哨兵放行档〔已随 DEC-338 退役〕/ 事件哨兵)
都拿**中文词表**对 `title + content` 做子串匹配,再按 `matched_codes` 落到票上 ——
英文标题两样都命中不了。原先的「中英桥接表」只给 `matched_keywords` 打标签,
而**没有任何机器读方读这一列**;它还是子串匹配:「ban」命中 bank / urban,
「us 」命中 focus —— 30 天「禁令」标签 1,375 条几乎全是误报。

## 怎么治

读方仍按原来的方式匹配中文词,只是外媒行的匹配文本 = 原文 + **中文规范词**(本模块给出):
`match_text(title, content, source)`。中文源一个字不变(零回归)。

## 词表口径

- 键 = 读方词表里的**中文原词**(`config/intraday_catalyst_keywords.yaml` 的 high / mid / exclude /
  hard_negative · `event_sentinel` 加急词与政策词 · 快讯静态标签词),值 = 英文正则。
- 🔴 **一律词边界 + 结构化短语**,不收会在无关语境高频出现的单词:
  「probe」只收 `probe into` / `opens a probe`(太空探测器也叫 probe)、「order」只收
  `new / large orders`(executive order)、「chip」只收 `chipmaker / AI chips`(blue chip)。
- 🔴 **降息 / 加息不收**:事件哨兵的「有歧义词 ∧ 中国限定词同标题」规则在英文里必误报
  (「Fed hikes rates as China stocks fall」)—— 外媒的利率类读数走 `FOMC` / `美联储` 标签即可。
- 大小写:默认不敏感;缩写(US / Fed / CPI …)用 `(?-i:…)` 局部大小写敏感,防「us」「fed up」。

## 边界(如实写)

- 只给**词**,不给**票**:外媒认票走 `src/fetch/news_entities.py`(英文公司名)。
- 多股外媒(2 ≤ 票数 < 8)的利空**句级归因**仍看中文名是否同句 ⇒ 英文里恒不归因(精确优先);
  单股外媒走整条归因,正常生效。
- 词表是**经验表**:改词先用 `scripts/research/replay_foreign_news_triggers.py` 回放近 30 天再落。
"""

from __future__ import annotations

import re
from collections.abc import Collection

#: 外媒原文源(与 `src/fetch/foreign_news.FOREIGN_SOURCES` 同名单)
FOREIGN_NEWS_SOURCES: frozenset[str] = frozenset({"reuters", "bloomberg"})

_NUM = r"(?:\$|€|£)?[\d.,]+\s?(?:%|billion|million|bn|mn|m|b)?"

#: 半导体 / 芯片 共用(「blue chip stocks」是蓝筹股 · 不是芯片股)
_CHIP_PATTERNS: tuple[str, ...] = (
    r"\bsemiconductors?\b",
    r"\bchipmak(?:er|ers|ing)\b",
    r"\b(?:AI|memory|advanced|analog|legacy)\s+chips?\b",
    r"(?<!blue )(?<!blue-)\bchips?\s+"
    r"(?:equipment|exports?|tools?|curbs?|stocks?|designers?|industry|production|shortage|packaging)\b",
)

#: **触发词**:中文规范词 → 英文正则(不敏感 · 词边界)· 键必须是机器读方词表里的原词(测试钉住)。
EN_TERMS: dict[str, tuple[str, ...]] = {
    # ── 催化 · high ────────────────────────────────────────────────
    "涨停": (r"\blimit[- ]up\b",),
    "中标": (
        r"\b(?:wins?|won|secures?|secured|lands?|landed|clinch(?:es|ed)?|awarded)\s+"
        r"(?:(?:a|an|the)\s+)?(?:[\w$€£.,%-]+\s+){0,4}(?:contracts?|tenders?|bids? to supply)\b",
    ),
    "订单": (
        r"\b(?:new|large|big|major|record|bulk|fresh)\s+orders?\b",
        r"\border\s+(?:backlog|intake|book)\b",
        r"\b(?:wins?|won|secures?|secured|receives?|received|lands?|landed)\s+"
        r"(?:(?:a|an)\s+)?(?:[\w$€£.,%-]+\s+){0,3}orders?\b",
    ),
    "大额订单": (r"\b(?:large|big|major|record)\s+orders?\b",),
    "框架协议": (r"\bframework\s+agreements?\b",),
    "预增": (
        r"\b(?:profits?|earnings|net income)\s+(?:jump(?:s|ed)?|surg(?:e|es|ed)|soar(?:s|ed)?|doubl(?:e|es|ed))\b",
        r"\bbeats?\s+(?:analysts'?\s+)?(?:estimates|expectations|forecasts)\b",
        r"\brecord\s+(?:quarterly\s+)?(?:profit|earnings)\b",
    ),
    "扭亏": (
        r"\b(?:swings?|swung|returns?|returned|turns?|turned)\s+to\s+(?:a\s+)?profit\b",
        r"\bturns?\s+profitable\b",
    ),
    "重组": (r"\brestructur(?:e|es|ed|ing)\b",),
    "重大资产重组": (r"\bmajor\s+(?:asset\s+)?restructuring\b",),
    "并购": (r"\bmergers?\b", r"(?-i:\bM&A\b)"),
    "收购": (
        r"\bacquir(?:e|es|ed|ing)\b",
        r"\bacquisitions?\b",
        r"\btakeover\b",
        r"\bbuyout\b",
    ),
    "要约收购": (r"\btender\s+offer\b",),
    "借壳": (r"\bbackdoor\s+listing\b", r"\breverse\s+(?:merger|takeover)\b"),
    "资产注入": (r"\basset\s+injection\b",),
    "控制权": (r"\bchange\s+(?:of|in)\s+control\b", r"\bcontrolling\s+stake\b"),
    "获批": (
        r"\b(?:wins?|won|gets?|got|receives?|received|secures?|secured|obtains?|obtained|granted)\s+"
        r"(?:[\w-]+\s+){0,3}approvals?\b",
        r"\bapproved\s+by\s+(?:the\s+)?(?:regulators?|FDA|NMPA|authorities)\b",
        r"(?-i:\b(?:FDA|NMPA|EMA)\b)\s+(?:approval|clearance|approves)\b",
    ),
    "涨价": (
        r"\b(?:rais(?:e|es|ed|ing)|hik(?:e|es|ed|ing)|lift(?:s|ed)?)\s+(?:its\s+|their\s+)?"
        r"(?:product\s+|selling\s+|list\s+)?prices?\b",
        r"\bprice\s+(?:hikes?|increases?)\b",
    ),
    "量产": (r"\bmass[- ]produc(?:e|es|ed|ing|tion)\b", r"\bvolume\s+production\b"),
    "投产": (
        r"\b(?:starts?|started|begins?|began|commences?|commenced)\s+(?:commercial\s+)?production\b",
    ),
    "突破": (r"\bbreakthroughs?\b",),
    # ── 催化 · mid ─────────────────────────────────────────────────
    "战略合作": (r"\bstrategic\s+(?:cooperation|partnership|alliance)\b",),
    "合作": (
        r"\bpartnerships?\b",
        r"\bpartners?\s+with\b",
        r"\bteams?\s+up\b",
        r"\btie-?ups?\b",
        r"\bcollaborat(?:e|es|ed|ion)\b",
    ),
    "签约": (
        r"\bsigns?\s+(?:(?:a|an)\s+)?(?:[\w$€£.,%-]+\s+){0,3}(?:deals?|agreements?|contracts?|pacts?)\b",
    ),
    "发布": (r"\blaunch(?:es|ed)?\b", r"\bunveil(?:s|ed)?\b", r"\brolls?\s+out\b"),
    "专利": (r"\bpatents?\b",),
    "增持": (
        r"\b(?:rais(?:e|es|ed)|boost(?:s|ed)?|increas(?:e|es|ed)|ups?|upped)\s+"
        r"(?:its\s+|their\s+|his\s+|her\s+)?stake\b",
    ),
    "回购": (r"\b(?:share\s+|stock\s+)?buybacks?\b", r"\bshare\s+repurchases?\b"),
    # ── 利空 · exclude / hard_negative / 加急 ──────────────────────
    "跌停": (r"\blimit[- ]down\b",),
    "减持": (
        r"\b(?:cuts?|cutting|reduc(?:e|es|ed)|trims?|trimmed|sells?|sold|offloads?|offloaded|dumps?|dumped)\s+"
        r"(?:(?:its|their|his|her|a|part\s+of\s+its|some\s+of\s+its)\s+)?(?:[\w-]+\s+){0,2}stakes?\b",
        r"\bstake\s+sales?\b",
    ),
    "预亏": (
        r"\b(?:expects?|forecasts?|warns?\s+of|flags?|sees?)\s+(?:a\s+)?(?:first-half\s+|full-year\s+|quarterly\s+)?"
        r"(?:net\s+)?loss(?:es)?\b",
        r"\bprofit\s+warnings?\b",
    ),
    "亏损": (
        r"\bnet\s+loss\b",
        r"\blosses?\s+widen(?:s|ed)?\b",
        r"\b(?:posts?|posted|reports?|reported)\s+(?:a\s+)?(?:[\w-]+\s+){0,2}loss\b",
        r"\bswings?\s+to\s+(?:a\s+)?loss\b",
    ),
    "终止上市": (r"\bdelisting\b",),
    "退市": (r"\bdelist(?:s|ed|ing)?\b",),
    "退市风险": (r"\bdelisting\s+(?:risk|warning|threat)s?\b",),
    "问询": (r"\b(?:inquiry|query)\s+letters?\b",),
    "处罚": (
        r"\bfined\b",
        r"\bfines?\s+(?:of\s+)?" + _NUM,
        r"\bpenalt(?:y|ies)\b",
        r"\bpenali[sz]ed\b",
    ),
    "立案": (
        r"\bunder\s+investigation\b",
        r"\b(?:opens?|opened|launch(?:es|ed)?|fac(?:e|es|ing))\s+(?:an?\s+)?(?:[\w-]+\s+){0,2}"
        r"(?:probe|investigation)\b",
        r"\bprobes?\s+(?:into|over)\b",
    ),
    "调查": (
        r"\bunder\s+investigation\b",
        r"\b(?:opens?|opened|launch(?:es|ed)?|fac(?:e|es|ing))\s+(?:an?\s+)?(?:[\w-]+\s+){0,2}"
        r"(?:probe|investigation|inquiry)\b",
        r"\bprobes?\s+(?:into|over)\b",
        r"\binvestigat(?:es|ed|ing)\s+(?:over|for|into)\b",
    ),
    "逮捕": (r"\b(?:arrested|detained|taken\s+into\s+custody)\b",),
    "停牌": (
        r"\btrading\s+(?:halt|suspension)\b",
        r"\bhalts?\s+trading\b",
        r"\bsuspends?\s+trading\b",
        r"\bshares?\s+(?:were\s+|are\s+)?suspended\b",
    ),
    "商誉减值": (r"\bgoodwill\s+impairment\b", r"\bimpairment\s+charges?\b"),
    "爆仓": (r"\bmargin\s+calls?\b", r"\bforced\s+(?:liquidation|selling)\b"),
    "违约": (
        r"\bdefault(?:s|ed)?\s+on\b",
        r"\bmissed\s+(?:an?\s+)?(?:bond\s+|coupon\s+|interest\s+|debt\s+)?payments?\b",
        r"\b(?:bond|debt)\s+defaults?\b",
    ),
    "债务逾期": (r"\boverdue\s+(?:debts?|payments?|loans?)\b",),
    "解禁": (r"\block-?ups?\s+(?:expir(?:y|ation|es|ed|ing)|periods?\s+ends?)\b",),
    # ── 政策 / 管制(event_sentinel 政策主题 · 快讯静态标签)────────────
    "出口管制": (r"\bexport\s+(?:controls?|curbs?|restrictions?|bans?|licen[cs]es?)\b",),
    "实体清单": (r"\bentity\s+list\b", r"(?-i:\b1260H\b)"),
    "制裁": (r"\bsanction(?:s|ed|ing)?\b",),
    "关税": (r"\btariffs?\b",),
    "降准": (r"(?-i:\bRRR\b)", r"\breserve\s+requirement\s+ratio\b"),
    "存款准备金": (r"\breserve\s+requirements?\b",),
    "LPR": (r"(?-i:\bLPR\b)", r"\bloan\s+prime\s+rates?\b"),
    "MLF": (r"(?-i:\bMLF\b)", r"\bmedium-term\s+lending\s+facility\b"),
    "国常会": (r"\bState\s+Council\s+executive\s+meeting\b",),
    "国务院": (r"(?-i:\bState\s+Council\b)",),
    "人民银行": (r"\bPeople'?s\s+Bank\s+of\s+China\b", r"(?-i:\bPBO[Cc]\b)"),
    "发改委": (r"(?-i:\bNDRC\b)", r"\bNational\s+Development\s+and\s+Reform\s+Commission\b"),
    "证监会": (r"(?-i:\bCSRC\b)", r"\bChina\s+Securities\s+Regulatory\s+Commission\b"),
    "中国": (r"(?-i:\bChina\b)", r"(?-i:\bChinese\b)", r"(?-i:\bBeijing\b)"),
    "美联储": (r"\bFederal\s+Reserve\b", r"(?-i:\bFed\b)"),
    "鲍威尔": (r"(?-i:\bPowell\b)",),
    "FOMC": (r"(?-i:\bFOMC\b)",),
    "通胀": (r"\binflation\b",),
    "CPI": (r"(?-i:\bCPI\b)",),
    "PPI": (r"(?-i:\bPPI\b)",),
    "PMI": (r"(?-i:\bPMI\b)",),
}

#: **检索词**(外媒入库标签 `matched_keywords` + MCP 快讯检索 + 读方匹配文本附带)· **不进任何机器触发词表**。
#: 用途:研判场 / 深研 / 周会拿中文词查海外产业链锚(「英伟达」「美光」「光伏」)时,英文报道也查得到。
#: 公司名一律大小写敏感(Apple / Oracle 小写是普通词)。
SEARCH_TERMS: dict[str, tuple[str, ...]] = {
    # DEC-173 08-04 光模块禁令那一批(MCP 调用方词)
    "光模块": (r"\boptical\s+(?:modules?|transceivers?|networking)\b", r"\btransceivers?\b"),
    "禁令": (r"\bbans?\b", r"\bbanned\b", r"\bbanning\b", r"\bprohibit(?:s|ed|ion)?\b"),
    "反倾销": (r"\banti-?dumping\b",),
    "国家安全": (r"\bnational\s+security\b",),
    "涉军": (r"\bmilitary\b", r"(?-i:\b1260H\b)"),
    "审查": (
        r"\b(?:security|national\s+security|antitrust|regulatory)\s+reviews?\b",
        r"(?-i:\bCFIUS\b)",
    ),
    "美国": (
        r"(?-i:\bU\.S\.)",
        r"(?-i:\bUS\b)",
        r"(?-i:\bUnited\s+States\b)",
        r"(?-i:\bWashington\b)",
    ),
    "数据中心": (r"\bdata\s+cent(?:er|re)s?\b", r"\bdatacent(?:er|re)s?\b"),
    "半导体": _CHIP_PATTERNS,
    "芯片": _CHIP_PATTERNS,
    "存储芯片": (r"(?-i:\b(?:DRAM|NAND|HBM)\b)", r"\bmemory\s+chips?\b"),
    "稀土": (r"\brare[- ]earths?\b",),
    # 海外龙头(A 股产业链的外部锚)
    "英伟达": (r"(?-i:\bNvidia\b)", r"(?-i:\bNVIDIA\b)"),
    "台积电": (r"(?-i:\bTSMC\b)", r"(?-i:\bTaiwan\s+Semiconductor\b)"),
    "美光": (r"(?-i:\bMicron\b)",),
    "三星": (r"(?-i:\bSamsung\b)",),
    "海力士": (r"(?-i:\bSK\s+[Hh]ynix\b)", r"(?-i:\bHynix\b)"),
    "阿斯麦": (r"(?-i:\bASML\b)",),
    "英特尔": (r"(?-i:\bIntel\b)",),
    "超威半导体": (r"(?-i:\bAMD\b)", r"(?-i:\bAdvanced\s+Micro\s+Devices\b)"),
    "博通": (r"(?-i:\bBroadcom\b)",),
    "高通": (r"(?-i:\bQualcomm\b)",),
    "苹果": (r"(?-i:\bApple\b)",),
    "特斯拉": (r"(?-i:\bTesla\b)",),
    "微软": (r"(?-i:\bMicrosoft\b)",),
    "谷歌": (r"(?-i:\bGoogle\b)", r"(?-i:\bAlphabet\b)"),
    "亚马逊": (r"(?-i:\bAmazon\b)",),
    "甲骨文": (r"(?-i:\bOracle\b)",),
    "OpenAI": (r"(?-i:\bOpenAI\b)",),
    "华为": (r"(?-i:\bHuawei\b)",),
    "小米": (r"(?-i:\bXiaomi\b)",),
    "字节跳动": (r"(?-i:\bByteDance\b)",),
    "阿里巴巴": (r"(?-i:\bAlibaba\b)",),
    "腾讯": (r"(?-i:\bTencent\b)",),
    # 大宗与行业
    "原油": (r"\bcrude\s+oil\b", r"\boil\s+prices?\b", r"(?-i:\bBrent\b)", r"(?-i:\bWTI\b)"),
    "欧佩克": (r"(?-i:\bOPEC\b)",),
    "黄金": (r"\bgold\s+prices?\b", r"\bbullion\b", r"\bspot\s+gold\b"),
    "铜": (r"\bcopper\b",),
    "铝": (r"\balumin(?:um|ium)\b",),
    "锂": (r"\blithium\b",),
    "光伏": (
        r"\bsolar\s+(?:panels?|modules?|cells?|wafers?|power|energy|industry|makers?|glut)\b",
        r"\bphotovoltaic\b",
        r"\bpolysilicon\b",
    ),
    "储能": (r"\b(?:energy|battery)\s+storage\b",),
    "电动车": (r"\belectric\s+vehicles?\b", r"(?-i:\bEVs?\b)"),
    "机器人": (r"\bhumanoids?\b", r"\brobotics\b", r"\brobots?\b"),
    "服务器": (r"\bAI\s+servers?\b", r"\bservers?\b"),
    "算力": (r"\bcomputing\s+power\b", r"\bcompute\s+capacity\b", r"\bAI\s+compute\b"),
    "无人机": (r"\bdrones?\b",),
    "卫星": (r"\bsatellites?\b",),
    "核电": (r"\bnuclear\s+(?:power|reactors?|plants?)\b",),
    "生猪": (r"\bhogs?\b", r"\bpork\s+prices?\b"),
    "创新药": (r"\bdrugmakers?\b", r"\blicen[cs]ing\s+deals?\b"),
    "军工": (r"\bdefen[cs]e\s+(?:stocks?|contractors?|spending|industry)\b",),
}

#: 触发词 ∪ 检索词(键不重叠 · 测试钉住)
ALL_TERMS: dict[str, tuple[str, ...]] = {**EN_TERMS, **SEARCH_TERMS}

_COMPILED: dict[str, re.Pattern[str]] = {
    cn: re.compile("|".join(f"(?:{p})" for p in pats), re.IGNORECASE)
    for cn, pats in ALL_TERMS.items()
}


def is_foreign(source: str | None) -> bool:
    """这一行是不是外媒原文源."""
    return (source or "").strip().lower() in FOREIGN_NEWS_SOURCES


def cn_gloss(text: str, *, only: Collection[str] | None = None) -> list[str]:
    """英文文本 → 命中的中文规范词(触发词在前、检索词在后 · 定义序 · 去重)."""
    if not text:
        return []
    keys = ALL_TERMS.keys() if only is None else [k for k in ALL_TERMS if k in only]
    return [k for k in keys if _COMPILED[k].search(text)]


def match_text(title: str | None, content: str | None, source: str | None) -> str:
    """读方统一的匹配文本 · 中文源 = `title content`(原样)· 外媒 = 原文 + 中文规范词."""
    base = f"{title or ''} {content or ''}"
    if not is_foreign(source):
        return base
    gloss = cn_gloss(base)
    return f"{base} {' '.join(gloss)}" if gloss else base


def foreign_codeless_ok(title: str | None, content: str | None, source: str | None) -> bool:
    """无码线索的外媒门:只收**涉华**的(文本里有 China / Chinese / Beijing)· 中文源恒 True.

    无码线索是「整条判 tier=high」,外媒 30 天 2.6 万条里「acquire / approval」这类全球新闻极多,
    不设门会把中文快讯的题材线索位(每批上限 10)整批挤掉。
    """
    if not is_foreign(source):
        return True
    return bool(cn_gloss(f"{title or ''} {content or ''}", only=("中国",)))


def gloss_title(title: str | None, source: str | None) -> str:
    """只看**标题**的读方(事件哨兵政策主题)用 · 外媒标题追加中文规范词."""
    t = title or ""
    if not is_foreign(source):
        return t
    gloss = cn_gloss(t)
    return f"{t} {' '.join(gloss)}" if gloss else t


def match_keywords(keywords: Collection[str] | None, title: str, content: str) -> list[str]:
    """关键词命中 · 返命中的**原词**列表(纯函数).

    中文词:原样子串匹配(与此前行为一致);有英文正则的中文词:再用 `EN_TERMS` 词边界匹配;
    调用方直接传英文关键词:大小写不敏感子串匹配。
    """
    if not keywords:
        return []
    hay = f"{title}\n{content}"
    hay_low = hay.lower()
    out: list[str] = []
    for kw in keywords:
        if not kw:
            continue
        pat = _COMPILED.get(kw)
        if kw in hay:
            out.append(kw)
        elif pat is not None:
            # 有英文正则的词只走词边界匹配(「LPR」「CPI」这类缩写不做小写子串,防嵌在别的词里)
            if pat.search(hay):
                out.append(kw)
        elif kw.isascii() and kw.lower() in hay_low:
            out.append(kw)
    return list(dict.fromkeys(out))


__all__ = [
    "ALL_TERMS",
    "EN_TERMS",
    "FOREIGN_NEWS_SOURCES",
    "cn_gloss",
    "foreign_codeless_ok",
    "gloss_title",
    "is_foreign",
    "match_keywords",
    "match_text",
    "SEARCH_TERMS",
]
