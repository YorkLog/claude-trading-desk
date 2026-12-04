"""英文报道 → A 股代码 · 外媒行 `matched_codes` 的唯一来源(DEC-230 §6.23 · 0 LLM).

## 它治什么(2026-09-17 现查)

外媒(路透 / 彭博)入库 30 天 2.6 万条,`matched_codes` **0 条非空**:入库时的认票函数按
**中文简称**在正文里找,英文报道里永远找不到。而快讯的机器读方几乎全按 `matched_codes` 落票
(隔夜机会扫描 / 盘中催化 feed / 强利空闸 / 哨兵放行档〔DEC-338 已退役〕/ 事件哨兵 / 杀条件公告面 / 夜链增量段),
⇒ 外媒在触发链上**完全不可见**。同期彭博真写过我们观察面里的票
(某股 AI 备货致库存膨胀 · 阳光电源利润大跌近三分之一 · 宁德时代两日跌 10%),一条都没进卡。

## 两类别名 + 一张屏蔽表

1. **自动**:iFinD「公司英文名称」(`company_profile.english_name` · 本模块周日 18:40 问财刷新 ·
   该列唯一写方)去掉公司后缀后的**多词全名**,且至少一个词不是地名 / 通用商业词
   ⇒ `Sungrow Power Supply` / `Zijin Mining` 收;`Financial Street` / `Industrial Bank` 不收(一撞就是别的东西);
   只由常用英文词组成的(`Perfect World` / `Great Wall Motor`)也不收 —— 判「常用词」看近期彭博导语里
   **小写出现**过的词(专名几乎从不小写出现)。**不分大小写**(iFinD 把 BYD 规整成 Byd)。
2. **审核简称**:`config/news_entity_aliases.yaml` —— 外媒真这么叫、自动规则做不到的短名
   (CATL / Moutai / Luxshare …)。单词名**大小写敏感**,变体逐个列。
3. **屏蔽**:同表 `block` —— 与 A 股公司同前缀却不是它的实体(BYD Electronic / Haier Biomedical …),
   命中即占位不出码,防把港股子公司的利空安到 A 股母公司头上。

🔴 **为什么不做「首个特征词」自动别名**(2026-09-17 回放实测):按首词取别名在 30 天外媒里
命中 3,106 次,头部全是 East / Street / Apple / David / Management —— 不可用。多词全名命中 444 次,
观察面命中里真阳性是宁德时代 / 阳光电源 / 某股这几条。**宁漏勿错**:认错一只票会冻结它的触发器、
封它的竞价腿(强利空闸与放行档都按 `matched_codes` 落票)。

## 边界

- 一条报道最多出 `MATCH_CAP` 个码(与利空归因的综述护栏同量级)。
- 只认 A 股;港股 / 美股同名公司(A+H 同一公司除外)不在名录里,自然认不出。
- 名录健康线:英文名 < `MIN_ENGLISH_NAMES` 家 ⇒ 外媒入库任务返回 `error` 键(registry 软失败告警),
  不让「只剩审核简称在认票」静默发生。
"""

from __future__ import annotations

import argparse
import re
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
CURATED_PATH = _ROOT / "config" / "news_entity_aliases.yaml"

#: 一条报道最多出几个码(与 `news_attribution.ROUNDUP_MIN_CODES` 同量级 · 综述不作个股载体)
MATCH_CAP = 8
#: 英文名录健康线(2026-09-17 问财全 A 返 5,569 家)
MIN_ENGLISH_NAMES = 4000
#: 名录缓存(英文名周更 · 进程内 6 小时重读一次足够)
_INDEX_TTL_S = 6 * 3600.0

#: 公司后缀(可叠加 · 从尾部反复剥)
_SUFFIX_RE = re.compile(
    r"(?:[,\s]*(?:co\.?\s*,?\s*ltd\.?|company\s+limited|co\.?,?\s*limited|corporation(?:\s+limited)?|"
    r"corp\.?|incorporated|inc\.?|limited|ltd\.?|joint[\s-]+stock|stock|holdings?|group|\(group\)|"
    r"company|co\.?|plc|s\.a\.)\s*)+$",
    re.IGNORECASE,
)
#: 分词不含撇号:「Luxshare's」「Eoptolink’s」要切出 Luxshare / Eoptolink 才进得了首词预筛
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z&\-]*")

#: 地名 / 通用商业词 / 虚词 —— 多词名里**只剩这些词**的不当自动别名
GENERIC_TOKENS: frozenset[str] = frozenset(
    w.lower()
    for w in [
        "of",
        "and",
        "the",
        "for",
        "in",
        "on",
        "at",
        "to",
        "a",
        "an",
        "&",
        "co",
        "ltd",
        "inc",
        "corp",
        "group",
        "holding",
        "holdings",
        "company",
        "limited",
        "china",
        "chinese",
        "sino",
        "asia",
        "asian",
        "pacific",
        "international",
        "global",
        "national",
        "united",
        "general",
        "street",
        "avenue",
        "road",
        "square",
        "plaza",
        "tower",
        "center",
        "centre",
        "first",
        "new",
        "great",
        "grand",
        "north",
        "south",
        "east",
        "west",
        "northern",
        "southern",
        "eastern",
        "western",
        "central",
        "orient",
        "oriental",
        "beijing",
        "shanghai",
        "shenzhen",
        "guangzhou",
        "tianjin",
        "chongqing",
        "jiangsu",
        "zhejiang",
        "guangdong",
        "fujian",
        "shandong",
        "henan",
        "hebei",
        "hubei",
        "hunan",
        "anhui",
        "jiangxi",
        "sichuan",
        "yunnan",
        "guizhou",
        "kweichow",
        "shaanxi",
        "shanxi",
        "gansu",
        "qinghai",
        "hainan",
        "liaoning",
        "jilin",
        "heilongjiang",
        "guangxi",
        "ningxia",
        "xinjiang",
        "tibet",
        "inner",
        "mongolia",
        "hangzhou",
        "nanjing",
        "suzhou",
        "wuxi",
        "ningbo",
        "xiamen",
        "qingdao",
        "dalian",
        "wuhan",
        "changsha",
        "chengdu",
        "xian",
        "hefei",
        "fuzhou",
        "jinan",
        "zhengzhou",
        "shijiazhuang",
        "taiyuan",
        "kunming",
        "nanchang",
        "harbin",
        "changchun",
        "shenyang",
        "lanzhou",
        "urumqi",
        "hohhot",
        "yinchuan",
        "xining",
        "haikou",
        "guiyang",
        "nanning",
        "foshan",
        "dongguan",
        "zhuhai",
        "shantou",
        "wenzhou",
        "jiaxing",
        "shaoxing",
        "taizhou",
        "jinhua",
        "yantai",
        "weifang",
        "zibo",
        "tangshan",
        "baotou",
        "luoyang",
        "xuzhou",
        "changzhou",
        "nantong",
        "yangzhou",
        "zhenjiang",
        "huzhou",
        "hong",
        "kong",
        "macau",
        "taiwan",
        "golden",
        "gold",
        "silver",
        "royal",
        "star",
        "sun",
        "sunny",
        "bright",
        "hope",
        "wisdom",
        "focus",
        "top",
        "best",
        "power",
        "energy",
        "electric",
        "electrical",
        "electronics",
        "electronic",
        "technology",
        "technologies",
        "tech",
        "science",
        "sciences",
        "scientific",
        "industry",
        "industries",
        "industrial",
        "development",
        "developments",
        "investment",
        "investments",
        "bank",
        "banking",
        "securities",
        "insurance",
        "trust",
        "capital",
        "financial",
        "finance",
        "trade",
        "trading",
        "material",
        "materials",
        "chemical",
        "chemicals",
        "pharmaceutical",
        "pharmaceuticals",
        "pharma",
        "medical",
        "medicine",
        "medicines",
        "health",
        "healthcare",
        "bio",
        "biological",
        "biotech",
        "engineering",
        "construction",
        "real",
        "estate",
        "property",
        "properties",
        "environmental",
        "environment",
        "water",
        "gas",
        "oil",
        "petroleum",
        "coal",
        "steel",
        "iron",
        "metal",
        "metals",
        "mining",
        "minerals",
        "resources",
        "resource",
        "paper",
        "printing",
        "media",
        "culture",
        "cultural",
        "education",
        "tourism",
        "travel",
        "food",
        "foods",
        "beverage",
        "dairy",
        "agriculture",
        "agricultural",
        "machinery",
        "machine",
        "motor",
        "motors",
        "auto",
        "automobile",
        "automotive",
        "transport",
        "transportation",
        "logistics",
        "shipping",
        "port",
        "ports",
        "airport",
        "airlines",
        "railway",
        "railways",
        "highway",
        "expressway",
        "telecom",
        "telecommunication",
        "communication",
        "communications",
        "network",
        "networks",
        "information",
        "software",
        "data",
        "digital",
        "smart",
        "intelligent",
        "precision",
        "optical",
        "optoelectronic",
        "optoelectronics",
        "semiconductor",
        "semiconductors",
        "microelectronics",
        "solar",
        "wind",
        "nuclear",
        "hydro",
        "hydropower",
        "equipment",
        "instrument",
        "instruments",
        "device",
        "devices",
        "system",
        "systems",
        "service",
        "services",
        "supply",
        "chain",
        "home",
        "household",
        "appliance",
        "appliances",
        "textile",
        "garment",
        "fashion",
        "sports",
        "special",
        "rural",
        "commercial",
        "urban",
        "city",
        "county",
        "provincial",
        "municipal",
        "state",
        "public",
        "people",
        "peoples",
        "people's",
        "green",
        "blue",
        "red",
        "yellow",
        "white",
        "black",
        "ocean",
        "sea",
        "river",
        "lake",
        "mountain",
        "forest",
        "dragon",
        "phoenix",
        "lion",
        "tiger",
        "eagle",
        "universal",
        "century",
        "fortune",
        "creative",
        "innovation",
        "innovative",
        "advanced",
        "modern",
        "future",
        "life",
        "living",
        "light",
        "lighting",
        "new-energy",
        "hi-tech",
        "high-tech",
        "high",
        "research",
        "institute",
    ]
)


def core_english_name(name: str) -> str:
    """去公司后缀 · `Sungrow Power Supply Co.,Ltd.` → `Sungrow Power Supply`."""
    s = re.sub(r"\s+", " ", (name or "").replace("\u00a0", " ")).strip()
    prev = None
    while prev != s:
        prev = s
        s = _SUFFIX_RE.sub("", s).strip().rstrip(",.").strip()
    return s


def lowercase_vocabulary(texts: Iterable[str], *, min_count: int = 3) -> frozenset[str]:
    """英文正文里**以小写出现** ≥ min_count 次的词 = 常用词(专名几乎从不小写出现).

    🔴 为什么要它(2026-09-17 回放):外媒标题每个词首字母大写,自动别名又不分大小写 ⇒
    完美世界的 `Perfect World` 撞上「Race to Perfect World Models」。拿近期彭博导语的小写词频
    判「常用词」,不需要维护英文词典,也会随语料自己更新。
    """
    counts: dict[str, int] = defaultdict(int)
    for t in texts:
        for w in _WORD_RE.findall(t or ""):
            if w.islower():
                counts[w] += 1
    return frozenset(w for w, n in counts.items() if n >= min_count)


def auto_alias(name: str, common_words: frozenset[str] = frozenset()) -> str | None:
    """自动别名:多词全名,且至少一个词**既不是通用词、也不是常用小写词** · 否则 None."""
    core = core_english_name(name)
    words = _WORD_RE.findall(core)
    if len(words) < 2:
        return None
    if not any(
        len(w) >= 3 and w.lower() not in GENERIC_TOKENS and w.lower() not in common_words
        for w in words
    ):
        return None
    return core


def _compile(alias: str, *, ignore_case: bool) -> re.Pattern[str]:
    body = r"\s+".join(re.escape(p) for p in alias.split())
    return re.compile(
        r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])", re.IGNORECASE if ignore_case else 0
    )


@dataclass(frozen=True)
class EnAliasIndex:
    """(别名, 正则, 代码 | None=屏蔽)按别名长度降序 · `by_first_word` 做候选预筛."""

    entries: tuple[tuple[str, re.Pattern[str], str | None], ...]
    by_first_word: Mapping[str, tuple[int, ...]]
    english_names: int
    curated: int

    @property
    def size(self) -> int:
        return len(self.entries)


def build_en_alias_index(
    names: Iterable[tuple[str, str | None]],
    curated: Mapping[str, str],
    blocks: Iterable[str] = (),
    common_words: frozenset[str] = frozenset(),
) -> EnAliasIndex:
    """纯函数 · 自动别名(撞名丢弃 · 不分大小写)∪ 审核简称(覆盖自动 · 大小写敏感)∪ 屏蔽词."""
    auto: dict[str, tuple[str, set[str]]] = {}
    n_names = 0
    for code, en in names:
        if not en or not str(en).strip():
            continue
        n_names += 1
        alias = auto_alias(str(en), common_words)
        if not alias:
            continue
        key = alias.lower()
        shown, codes = auto.get(key, (alias, set()))
        codes.add(str(code))
        auto[key] = (shown, codes)
    # (显示名, 代码 | None, 不分大小写?)· 键:自动 = 小写;审核 / 屏蔽 = 原样(审核简称一律大小写敏感)
    table: dict[str, tuple[str, str | None, bool]] = {
        key: (shown, next(iter(codes)), True)
        for key, (shown, codes) in auto.items()
        if len(codes) == 1
    }
    for alias, code in curated.items():
        table.pop(alias.lower(), None)
        table[alias] = (alias, str(code), False)
    for b in blocks:
        if b and b.strip():
            table.pop(b.strip().lower(), None)
            table[b.strip()] = (b.strip(), None, False)
    ordered = sorted(table.values(), key=lambda x: -len(x[0]))
    entries = tuple((alias, _compile(alias, ignore_case=ic), code) for alias, code, ic in ordered)
    first: dict[str, list[int]] = defaultdict(list)
    for i, (alias, _pat, _code) in enumerate(entries):
        words = _WORD_RE.findall(alias)
        if words:
            first[words[0].lower()].append(i)
    return EnAliasIndex(
        entries=entries,
        by_first_word={k: tuple(v) for k, v in first.items()},
        english_names=n_names,
        curated=len(curated),
    )


def extract_codes_by_en_name(text: str, index: EnAliasIndex, *, cap: int = MATCH_CAP) -> list[str]:
    """纯函数 · 英文文本 → A 股代码(长名优先 + 占位 · 屏蔽词占位不出码 · 按首次出现排序 · 截 cap)."""
    if not text or not index.entries:
        return []
    cand: set[int] = set()
    for w in {w.lower() for w in _WORD_RE.findall(text)}:
        cand.update(index.by_first_word.get(w, ()))
    if not cand:
        return []
    consumed: list[tuple[int, int]] = []
    hits: list[tuple[int, str]] = []
    seen: set[str] = set()
    for i in sorted(cand):  # entries 已按长度降序 ⇒ 下标序 = 长名优先
        _alias, pat, code = index.entries[i]
        for m in pat.finditer(text):
            s, e = m.span()
            if any(s < ce and cs < e for cs, ce in consumed):
                continue
            consumed.append((s, e))
            if code is not None and code not in seen:
                seen.add(code)
                hits.append((s, code))
    hits.sort()
    return [c for _pos, c in hits][:cap]


def title_subject_codes(title: str | None, index: EnAliasIndex) -> set[str]:
    """外媒**标题**里点名的票 = 报道主体;只在正文出现的票是被提及(引用来源 / 顺带一提).

    强利空归因只认主体(2026-09-17 回放:「according to Caitong Securities」这种引用若参与归因,
    正文里任何利空词都会被安到被引用的券商头上)。
    """
    return set(extract_codes_by_en_name(title or "", index))


def foreign_title_codes(source: str | None, title: str | None) -> set[str] | None:
    """外媒行 → 标题英文名点到的票(报道主体);中文源 → None(调用方走中文主体判定)."""
    from src.core.news_bilingual import is_foreign

    if not is_foreign(source):
        return None
    return title_subject_codes(title, get_en_alias_index())


def attribution_n(
    source: str | None, title: str | None, code: str, matched_codes: Iterable[str]
) -> int:
    """`news_attribution.attribute_negative` 的 `matched_codes_n` 入参.

    中文源 = 原样 `len(matched_codes)`;外媒:标题主体 → 1(整条归因 · 英文里没有中文名可做句级),
    正文里被提及 → `ROUNDUP_MIN_CODES`(综述护栏档 = 不归因)。
    """
    from src.fetch.news_attribution import ROUNDUP_MIN_CODES

    mc = [str(c) for c in matched_codes]
    subjects = foreign_title_codes(source, title)
    if subjects is None:
        return len(mc)
    if str(code) in subjects and len(subjects) < ROUNDUP_MIN_CODES:
        return 1
    return ROUNDUP_MIN_CODES


def load_curated(path: Path = CURATED_PATH) -> tuple[dict[str, str], list[str]]:
    """审核简称表 → ({别名: 代码}, [屏蔽词]) · 读失败返空(调用方仍有自动别名)."""
    import yaml

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        logger.warning(f"news_entities · 审核简称表读失败 · {type(e).__name__}: {e}")
        return {}, []
    aliases: dict[str, str] = {}
    for item in raw.get("aliases") or []:
        code = str(item.get("code") or "").strip()
        for a in item.get("aliases") or []:
            if code and str(a).strip():
                aliases[str(a).strip()] = code
    return aliases, [str(b) for b in (raw.get("block") or []) if str(b).strip()]


def aliases_by_code(path: Path = CURATED_PATH) -> dict[str, list[str]]:
    """审核简称按代码分组(快讯动态关键词表用)."""
    aliases, _blocks = load_curated(path)
    out: dict[str, list[str]] = defaultdict(list)
    for alias, code in aliases.items():
        out[code].append(alias)
    return dict(out)


_INDEX_CACHE: dict[str, Any] = {"at": 0.0, "index": None}


def get_en_alias_index(*, force: bool = False) -> EnAliasIndex:
    """进程内缓存的名录索引 · 读 PG `company_profile.english_name` + 审核简称表."""
    now = time.time()
    cached = _INDEX_CACHE.get("index")
    if not force and cached is not None and now - float(_INDEX_CACHE["at"]) < _INDEX_TTL_S:
        return cached  # type: ignore[no-any-return]
    curated, blocks = load_curated()
    names: list[tuple[str, str | None]] = []
    common: frozenset[str] = frozenset()
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            rows = conn.execute(
                "SELECT code, english_name FROM company_profile "
                "WHERE english_name IS NOT NULL AND english_name <> ''"
            ).fetchall()
            names = [(str(r["code"]), str(r["english_name"])) for r in rows]
            bodies = conn.execute(
                "SELECT content FROM cls_telegraph WHERE source = 'bloomberg' "
                "AND content IS NOT NULL AND publish_ts >= now() - interval '60 day' LIMIT 20000"
            ).fetchall()
            common = lowercase_vocabulary(str(r["content"]) for r in bodies)
    except Exception as e:  # noqa: BLE001 · 读失败:有旧缓存用旧的,没有就只用审核简称(english_names=0 会被入库任务报出)
        logger.warning(f"news_entities · 英文名录读取失败 · {type(e).__name__}: {e!s:.160}")
        if cached is not None:
            return cached  # type: ignore[no-any-return]
    index = build_en_alias_index(names, curated, blocks, common)
    _INDEX_CACHE.update({"at": now, "index": index})
    return index


# ── 名录刷新(问财 · `company_profile.english_name` 唯一写方)──────────────────

_WENCAI_QUERY = "A股 公司英文名称"


def parse_english_names(rows: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """问财行 → {6 位代码: 英文名} · 缺代码或缺英文名的行丢弃."""
    out: dict[str, str] = {}
    for r in rows:
        code = str(r.get("股票代码") or "").split(".")[0].strip()
        en = str(r.get("公司英文名称") or "").strip()
        if len(code) == 6 and code.isdigit() and en:
            out[code] = en
    return out


def refresh_company_english_names(*, dry_run: bool = False) -> dict[str, Any]:
    """问财全 A 英文名 → `company_profile.english_name`(只更新有变化的已有行)."""
    from src.db.pool import db_session
    from src.fetch.ifind_http import ths_wc

    rows, _td = ths_wc(_WENCAI_QUERY, caller="news_entities_english_names")
    names = parse_english_names(rows)
    if len(names) < MIN_ENGLISH_NAMES:
        return {
            "fetched": len(names),
            "error": f"问财英文名只返 {len(names)} 家(健康线 {MIN_ENGLISH_NAMES})· 本轮不写",
        }
    with db_session() as conn:
        existing = {
            str(r["code"]): r["english_name"]
            for r in conn.execute("SELECT code, english_name FROM company_profile").fetchall()
        }
        changes = [
            (en, code) for code, en in names.items() if code in existing and existing[code] != en
        ]
        missing = sorted(code for code in names if code not in existing)
        if changes and not dry_run:
            with conn.cursor() as cur:
                cur.executemany(
                    "UPDATE company_profile SET english_name = %s WHERE code = %s", changes
                )
    if not dry_run:
        _INDEX_CACHE.update({"at": 0.0, "index": None})
    logger.info(
        f"news_entities · 英文名录刷新 · 问财 {len(names)} 家 · 变化 {len(changes)} · "
        f"资料表缺行 {len(missing)}{' · dry-run 未写' if dry_run else ''}"
    )
    return {
        "fetched": len(names),
        "changed": len(changes),
        "missing_profile_rows": len(missing),
        "missing_sample": missing[:10],
        "dry_run": dry_run,
    }


@scheduled_job(
    trigger="cron",
    operation="refresh_company_english_names",
    trading_day_only=False,
    day_of_week="sun",
    hour=18,
    minute=40,
)
def job_refresh_company_english_names() -> dict[str, Any]:
    """周日 18:40 · 全 A 公司英文名(外媒认票名录 · 问财一次调用)."""
    try:
        return refresh_company_english_names()
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


def retag_foreign_telegraph(*, days: int = 60, dry_run: bool = True) -> dict[str, Any]:
    """按新规则重算库里外媒行的 `matched_codes` / `matched_keywords`(一次性 · 切换时跑 · 默认 dry-run).

    旧入库逻辑认票按中文简称(外媒恒空)、打标签用子串桥接(「ban」命中 bank)⇒ 存量外媒行两列都不可用;
    不重算的话,夜链增量段 / 快讯检索存档腿对切换前的外媒一条都认不出。只改这两列,不动标题正文时戳。
    """
    from src.core.news_bilingual import ALL_TERMS, match_keywords
    from src.db.pool import db_session
    from src.fetch.intel_jobs import _CLS_TG_KEYWORDS

    index = get_en_alias_index(force=True)
    if index.english_names < MIN_ENGLISH_NAMES:
        return {
            "error": f"英文名录只有 {index.english_names} 家(健康线 {MIN_ENGLISH_NAMES})· 先跑 --refresh",
        }
    vocab = list(dict.fromkeys([*_CLS_TG_KEYWORDS, *ALL_TERMS]))
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, title, content, matched_codes, matched_keywords FROM cls_telegraph "
            "WHERE source IN ('reuters', 'bloomberg') AND publish_ts >= now() - make_interval(days => %s)",
            (days,),
        ).fetchall()
        changes: list[tuple[list[str], list[str], Any]] = []
        with_codes = 0
        for r in rows:
            title, body = str(r["title"] or ""), str(r["content"] or "")
            codes = extract_codes_by_en_name(f"{title} {body}", index)
            kws = match_keywords(vocab, title, body)
            with_codes += 1 if codes else 0
            if list(r["matched_codes"] or []) != codes or list(r["matched_keywords"] or []) != kws:
                changes.append((codes, kws, r["id"]))
        if changes and not dry_run:
            with conn.cursor() as cur:
                cur.executemany(
                    "UPDATE cls_telegraph SET matched_codes = %s, matched_keywords = %s WHERE id = %s",
                    changes,
                )
    logger.info(
        f"news_entities · 外媒存量重打标签 · {days} 天 {len(rows)} 行 · 认出票 {with_codes} · "
        f"变化 {len(changes)}{' · dry-run 未写' if dry_run else ''}"
    )
    return {
        "rows": len(rows),
        "with_codes": with_codes,
        "changed": len(changes),
        "dry_run": dry_run,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="外媒认票名录(DEC-230 §6.23)")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--refresh", action="store_true", help="问财刷新 company_profile.english_name")
    g.add_argument("--probe", metavar="TEXT", help="对一段英文试认票(读当前名录)")
    g.add_argument(
        "--retag-days", type=int, metavar="N", help="按新规则重算近 N 天外媒行的票与标签"
    )
    p.add_argument("--dry-run", action="store_true", help="--refresh / --retag-days 只算不写")
    a = p.parse_args(argv)
    if a.refresh:
        print(refresh_company_english_names(dry_run=a.dry_run))
        return 0
    if a.retag_days:
        print(retag_foreign_telegraph(days=a.retag_days, dry_run=a.dry_run))
        return 0
    index = get_en_alias_index(force=True)
    print(
        {
            "codes": extract_codes_by_en_name(a.probe, index),
            "english_names": index.english_names,
            "curated": index.curated,
            "entries": index.size,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "CURATED_PATH",
    "MATCH_CAP",
    "MIN_ENGLISH_NAMES",
    "EnAliasIndex",
    "aliases_by_code",
    "auto_alias",
    "build_en_alias_index",
    "core_english_name",
    "attribution_n",
    "extract_codes_by_en_name",
    "foreign_title_codes",
    "get_en_alias_index",
    "job_refresh_company_english_names",
    "load_curated",
    "lowercase_vocabulary",
    "parse_english_names",
    "refresh_company_english_names",
    "retag_foreign_telegraph",
    "title_subject_codes",
]
