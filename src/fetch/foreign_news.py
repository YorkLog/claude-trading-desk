"""外媒原文源(彭博 RSS + 路透 news-sitemap)· DEC-173 批3 A4 补做 · 0 LLM

⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md §12.6

## 为什么补做(⚠️ 我第一轮判错了,如实登记)

批3 首轮我只试了两家的**首页**(reuters.com 401 / bloomberg.com 403),就下了「硬墙 · 接不了」
的结论。用户反问(略)——复核后确认**我错了**:

| 端点形态 | 首轮(错) | 复核(真) |
|---|---|---|
| 彭博首页 | 403 | 403(确实拦) |
| **彭博 RSS** `feeds.bloomberg.com/{markets,technology,politics}/news.rss` | 没试 | **200 · 20 条/feed · 带 title + pubDate + link** |
| 路透首页 / cn.reuters.com | 401 | 401(确实拦) |
| 路透 RSS `arc/outboundfeeds/rss` | 没试 | 404(这条真没有) |
| **路透 news-sitemap** `arc/outboundfeeds/news-sitemap/?outputType=xml` | 没试 | **200 · 50 条/页 × 100 页 · Google News 格式带 `news:title` + `news:publication_date`** |

教训与本 DEC 全批同型:**「查不到」和「没查对地方」是两件事**,而我把后者当成了前者 ——
正是 ISSUE-14 里「把空集当 negative evidence」的同一个错误,只不过这次发生在选型环节。

## 这不是绕反爬

RSS 与 sitemap 都是**站点主动发布、给机器读**的端点(sitemap 的存在目的就是被爬虫抓)。
与格隆汇那条路(需要执行 JS 才能取到 SSR 页面内容)性质完全不同 —— 后者仍**登记不接**。
零新依赖:`requests` 已有 + `xml.etree.ElementTree` 是 stdlib(红线 1 不触)。

## 时区(P0-3 教训的第三类)

两家都返 **UTC aware** 时间(RSS `pubDate` 带 GMT / sitemap 带 `Z`),
不是 naive ⇒ 解析层直接产 aware datetime 再 `astimezone` 北京,**不进 naive 归一层**。
`NEWS_SOURCE_TS_SEMANTICS` 仍显式登记为 `utc_aware`,防「新源漏登记」哨兵漏报。

## 已知局限(必须随数一起说)

- **标题是英文**。中文关键词表匹配不上 ⇒ 调用侧需做中英桥接
  (见 `src/mcp_servers/china_market_dec056.py` 的 `_CN_EN_KEYWORD_BRIDGE`);
  不做桥接 = 接了等于没接,而且是静默的(同 sina 无标题列那个坑)。
- 只拿到**标题**,没有正文(RSS 的 description 常为空 / sitemap 无正文)。
  ⇒ 定位是「**外媒有没有在说这件事**」的哨兵,不是替代阅读原文。
- 路透 sitemap 首页 = 最近 50 条(约覆盖 1-3 小时),要更长窗口得下钻 `&from=100...`;
  本模块只取首页(哨兵够用 · 不做 100 页全量爬取 —— 那才叫滥用)。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Any

import requests

from src.core.logging import get_logger

logger = get_logger("fetch")

_CN_TZ = timezone(timedelta(hours=8))
_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}
_TIMEOUT_S = 8.0

# 彭博公开 RSS(只取与投资最相关的两个板块 · politics 噪声大且与 A 股相关性低,不拉)
BLOOMBERG_FEEDS: tuple[str, ...] = (
    "https://feeds.bloomberg.com/markets/news.rss",
    "https://feeds.bloomberg.com/technology/news.rss",
)
# 路透 Google-News 格式 sitemap 首页(最近 50 条 · 不下钻 from=100.. · 见模块 docstring 局限)
REUTERS_NEWS_SITEMAP = "https://www.reuters.com/arc/outboundfeeds/news-sitemap/?outputType=xml"

_SM_NS = {
    "sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
    "news": "http://www.google.com/schemas/sitemap-news/0.9",
}


# ── 纯函数层(可单测 · 无网络)────────────────────────────────────────────


_TAG_RE = re.compile(r"<[^>]+>")


def _clean_body(raw: str | None) -> str | None:
    """RSS description 去标签 + 压空白 · 空串返 None(不要空字符串冒充"有正文")."""
    if not raw:
        return None
    txt = _TAG_RE.sub(" ", raw)
    txt = unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt or None


def parse_bloomberg_rss(xml_bytes: bytes) -> list[dict[str, Any]]:
    """彭博 RSS → [{title, body, url, ts(北京 aware)}] · 解析不出时间的条目丢弃(不猜).

    🔴 2026-08-15(阶段 0 E)· **`body` 是本轮新增,它推翻了本模块自己的「已知局限」**。
    原文写「只拿到标题,没有正文(RSS 的 description 常为空)」—— 真拉一次:
    **两个 feed 合计 40/40 条 description 全非空**,长度 min 24 / median 231 / max 581,
    内容是真导语(样本:「Nvidia Corp. on Friday disclosed a nearly $21 billion stake in
    Elon Musk's SpaceX and a $30 billion one in Intel Corp.」)。
    ⇒ 「description 常为空」是**当初没试**,不是试了没有。**同一个模块历史上第三次同型错误**
    (前两次:批3 只试首页就下"硬墙"结论 · sina 无标题列)。
    为什么它要紧:下游统一按 `title + ' ' + content` 匹配关键词,而外媒 `content` 位放的是
    URL ⇒ **中文行匹配「标题+正文」、外媒行匹配「标题+一串链接」**,匹配面结构性不对称。

    ⚠️ 路透侧**没有**对应物,已真测三条路全断:`news:keywords` 是内部 GUID
    (`VGUID:tag:reuters.com,...`)不是主题词 · `news:stock_tickers` 仅 5/50 有值且多为非 A 股 ·
    文章页 **401 × 3/3**(774 字节拦截页)。⇒ 外媒正文只能是**非对称**的,详见
    docs/audits/RESULT-2026-08-15-E-cls-telegraph-loss-channels.md §4。
    """
    out: list[dict[str, Any]] = []
    root = ET.fromstring(xml_bytes)
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        if not title or not pub:
            continue
        try:
            ts = parsedate_to_datetime(pub)  # RFC822 · 带 GMT ⇒ aware
        except (TypeError, ValueError):
            continue
        if ts.tzinfo is None:  # 极少数缺 tz 的按 UTC 读(彭博实测都带 GMT)
            ts = ts.replace(tzinfo=UTC)
        out.append(
            {
                "title": title,
                "body": _clean_body(item.findtext("description")),
                "url": (item.findtext("link") or "").strip() or None,
                "ts": ts.astimezone(_CN_TZ),
            }
        )
    return out


def parse_reuters_news_sitemap(xml_bytes: bytes) -> list[dict[str, Any]]:
    """路透 news-sitemap → [{title, body=None, url, ts(北京 aware)}] · 同样丢弃缺时间的条目.

    🔴 `body` 恒 None 且**刻意不填**(2026-08-15 逐条真测,别再试一遍):
    - `news:keywords`(49/50 非空)内容是 **内部 GUID** `VGUID:tag:reuters.com,2026:newsml_...`,
      **不是主题词** —— 填进 content 等于给关键词匹配灌噪声,还会让下游以为"外媒有正文了"
    - `news:stock_tickers` 仅 5/50 有值,且多为非 A 股(`ADNOC.UL`/`SPCX.O`/`DPZ.O`)
    - 文章页正文:**401 × 3/3**(774 字节拦截页)· 阻塞物 = reuters.com 对未登录请求的鉴权墙,
      解除条件 = 付费订阅或官方 API,**不由本项目任何工作自动产生** ⇒ 真阻塞(铁律 41.1)
    """
    out: list[dict[str, Any]] = []
    root = ET.fromstring(xml_bytes)
    for u in root.findall("sm:url", _SM_NS):
        title = (u.findtext("news:news/news:title", namespaces=_SM_NS) or "").strip()
        pub = (u.findtext("news:news/news:publication_date", namespaces=_SM_NS) or "").strip()
        if not title or not pub:
            continue
        try:
            ts = datetime.fromisoformat(pub.replace("Z", "+00:00"))
        except ValueError:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        out.append(
            {
                "title": title,
                "body": None,  # 见 docstring:三条路真测全断 · 不拿 GUID 冒充正文
                "url": (u.findtext("sm:loc", namespaces=_SM_NS) or "").strip() or None,
                "ts": ts.astimezone(_CN_TZ),
            }
        )
    return out


# ── IO 层(单源失败隔离 · 调用方决定怎么记 unavailable)──────────────────


def _get(url: str) -> bytes:
    r = requests.get(url, headers=_UA, timeout=_TIMEOUT_S)
    r.raise_for_status()
    return r.content


def fetch_bloomberg() -> list[dict[str, Any]]:
    """彭博两个 RSS 的并集(单 feed 失败不拖垮另一个 · 全失败抛给调用方记 unavailable)."""
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for feed in BLOOMBERG_FEEDS:
        try:
            rows.extend(parse_bloomberg_rss(_get(feed)))
        except Exception as e:  # noqa: BLE001 · 单 feed 隔离
            errors.append(f"{feed.rsplit('/', 2)[-2]}:{type(e).__name__}")
    if not rows and errors:
        raise RuntimeError(f"bloomberg 全 feed 失败 · {' / '.join(errors)}")
    if errors:
        logger.warning(f"foreign_news · bloomberg 部分 feed 失败 · {errors}")
    return rows


def fetch_reuters() -> list[dict[str, Any]]:
    """路透 news-sitemap 首页(最近 50 条)."""
    return parse_reuters_news_sitemap(_get(REUTERS_NEWS_SITEMAP))


FOREIGN_SOURCES: dict[str, Any] = {
    "bloomberg": fetch_bloomberg,
    "reuters": fetch_reuters,
}

__all__ = [
    "BLOOMBERG_FEEDS",
    "FOREIGN_SOURCES",
    "REUTERS_NEWS_SITEMAP",
    "fetch_bloomberg",
    "fetch_reuters",
    "parse_bloomberg_rss",
    "parse_reuters_news_sitemap",
]
