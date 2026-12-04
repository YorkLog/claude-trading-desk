"""新闻源时间戳语义映射(P0-3 治本 · 2026-07-19 修复批)。

⚠️ 根因(verify_v3 四路互证):akshare stock_info_global_ths / _futu 用 naive
`datetime.fromtimestamp`(机器本地墙钟 · 迁本地后 UTC+10=北京+2h),而归一层此前
按「naive=北京」一刀切贴 +08:00 → 06-28 迁移日起 9892 行 publish_ts 超前 +2h
(07-17 r3 哨兵据 15:02 假时戳险跳轮)。cls(akshare 内部 utc=True→Asia/Shanghai)
与 em(北京墙钟字符串)构造性干净,不得误改。

本模块 = fetch 链(intel_jobs · cls→ths→em→futu)与 MCP 链(china_market_dec056 ·
cls→ths→em)共享的「源→tz 语义」单一真相(NEW-3:两链源清单不同,分写两份映射
是漂移温床)。

DST-safe:machine_local 源用 `naive.astimezone(cn_tz)`(取进程本地 zoneinfo ·
UTC+10 +10/UTC+11 +11 自动跟随 · 禁硬编码 Local——再迁机即复发 · verify_v3 item D
三档实验全过)。残余边界:每年 4 月 fall-back 本地 02:00-03:00 重复墙钟(=北京
00:00-01:00)fold 歧义最多错 1h,A 股无行情窗,可忽略。
"""

from __future__ import annotations

from datetime import datetime, tzinfo

# 源 → publish_ts naive 字符串的真实语义
#   beijing       = naive 即北京墙钟(直接 replace(tzinfo=北京))
#   machine_local = naive 是机器本地墙钟(akshare fromtimestamp)→ astimezone(北京)
NEWS_SOURCE_TS_SEMANTICS: dict[str, str] = {
    "cls": "beijing",
    "em": "beijing",
    "ths": "machine_local",
    "futu": "machine_local",
    # ⚠️ DEC-173 批3 A4(2026-08-08)· 新浪 7x24 全球财经(外媒转发面)接入。
    #   语义真核(读 akshare 源码,不猜):`stock_info_global_sina` 直接取
    #   zhibo.sina.com.cn/api/zhibo/feed 返回体的 `create_time` **字符串原样**,
    #   不走 `datetime.fromtimestamp` ⇒ 是服务端北京墙钟,不是机器本地墙钟。
    #   (ths/futu 那两个才是 fromtimestamp,所以才 machine_local —— 别照抄。)
    "sina": "beijing",
    # ⚠️ DEC-173 批3 A4 补做(2026-08-08)· 外媒**原文源**是第三类:返回体自带 UTC 时区
    #   (彭博 RSS `pubDate` 带 GMT / 路透 sitemap `publication_date` 带 Z)⇒ **aware,不是 naive**。
    #   解析层(`src/fetch/foreign_news.py`)直接 astimezone 北京,**根本不进本模块的 naive 归一**。
    #   这里仍显式登记,是为了让「新源漏登记」这条哨兵不漏报 —— 登记本身就是声明「我想清楚了」。
    "bloomberg": "utc_aware",
    "reuters": "utc_aware",
}


def normalize_news_naive_ts(source: str, naive_dt: datetime, cn_tz: tzinfo) -> datetime:
    """按源语义把 naive publish_ts 归一为北京 aware datetime。

    未知源按 beijing 兜底(与修复前行为一致 · 新源接入必须先登记本映射,
    sanity 哨兵[publish_ts>now+5min 告警不改数]会暴露漏登记)。
    """
    if NEWS_SOURCE_TS_SEMANTICS.get(source, "beijing") == "machine_local":
        # naive.astimezone():naive 视为进程本地时区 → 转北京(DST-safe)
        return naive_dt.astimezone(cn_tz)
    return naive_dt.replace(tzinfo=cn_tz)
