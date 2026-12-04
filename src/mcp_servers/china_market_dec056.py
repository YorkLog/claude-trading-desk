"""china-market-mcp · DEC-056 第三方数据源 5 工具(2026-05-06 ship)

⚠️ DEC-056 钦定(2026-05-06)· 第三方数据源 12 整合面 · 5 路数据 + F/G 模板觉醒 + skill-83 启用
   重大变更需用户当场拍板 · 不允许凭感觉删除
   详见 docs/decisions/DEC-056-third-party-data-max-integration.md

5 工具真定位:
1. get_consensus_eps(iFinD 问财逐年一致预期 · DEC-230 · 取代 akshare 同花顺页面抓取)
2. get_research_reports(真新 · 东财 reportapi · 0 命中)
3. download_research_pdf(真新 · 东财 PDF + Referer)
4. get_realtime_quote_extended(iFinD ths_rq · PE_TTM/涨跌停/量比 · DEC-230 单一主源)
5. get_cls_telegraph(真新 · akshare 财联社快讯 · 分钟级电报)

历史背景:
- 一致预期 DEC-230 起走 iFinD 问财(get_consensus_eps 与 consensus_history 18:00 快照同源)
- 第三方 Simon 林《Claude 深度实战》第 11 期 SKILL.md 实测 4 数据源真可用
- 让飞书 G 模板觉醒(共识反转 / 评级反转 / 业绩雷)
- 让 skill-83 逆共识雷达真启用(核心数据源就位)
- 让 KB consensus-tracking 死目录复活(scheduler routine 写入)

错误处理:DataSourceError → MCPServerError → FastMCP ToolError(DEC-008)
限频:沿用 _AKSHARE_LIMITER(_helpers · 1.0s 间隔)
"""

from __future__ import annotations

import functools
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests
from mcp.server.fastmcp import FastMCP

from src.core import news_cooldown as _nc
from src.core.exceptions import AKShareError
from src.core.logging import get_logger
from src.core.news_bilingual import match_keywords as _match_keywords
from src.core.news_source_tz import normalize_news_naive_ts
from src.core.time_utils import _CN_TZ, now_cn, today_cn
from src.fetch.code_normalize import normalize_to_akshare
from src.mcp_servers._code_param import Code, MixedCodeList
from src.mcp_servers._helpers import (
    ak_call as _ak_call,
)
from src.mcp_servers._helpers import (
    df_to_records as _empty_or_records,
)
from src.mcp_shared import wrap_data_source_error

logger = get_logger("mcp")


# ---------- 共享 helpers ----------


def _try_float(v: Any) -> float | None:
    """单值 → float · None / NaN / 转换失败返 None"""
    if v is None or v == "":
        return None
    try:
        f = float(v)
        if f != f:  # NaN check
            return None
        return f
    except (TypeError, ValueError):
        return None


#: 实时报价指标(iFinD `ths_rq` · DEC-230 单一主源)· `mv` = 流通市值(元 · DEC-158 F2 与腾讯 v44 逐票对账一致)
_IFIND_RQ_INDICATORS = (
    "latest,preClose,open,high,low,changeRatio,amount,turnoverRatio,"
    "amplitude,upperLimit,downLimit,vol_ratio,pe_ttm,pb,totalCapital,mv,tradeDate,tradeTime"
)

_SQL_PE_STATIC_BASE = """
SELECT DISTINCT ON (code) code, trade_date, close, pe_static
FROM daily_quotes
WHERE code = ANY(%(codes)s) AND trade_date < %(today)s AND pe_static IS NOT NULL AND close > 0
ORDER BY code, trade_date DESC
"""


#: 常用指数 iFinD 代码 → 名称(#781 · 指数不在 `stocks` 表 · 与个股同码的那几只尤其要显式给名)
_INDEX_NAMES: dict[str, str] = {
    "000001.SH": "上证指数",
    "000016.SH": "上证50",
    "000300.SH": "沪深300",
    "000688.SH": "科创50",
    "000852.SH": "中证1000",
    "000905.SH": "中证500",
    "399001.SZ": "深证成指",
    "399006.SZ": "创业板指",
    "899050.BJ": "北证50",
}


_HK_CODE_RE = re.compile(r"(?:HK\.?)?0*(\d{1,5})\.HK|HK\.?0*(\d{1,5})")


def hk_thscode(code: str) -> str | None:
    """港股码 → iFinD 实时代码(`6127.HK` · 至少 4 位、去多余前导零)· 不是带港股标记的码 ⇒ None(纯函数).

    🔴 2026-10-14 实证:603127 剧本「H 股 06127 竞价 / 盘中跌 ≥5% ⇒ 放弃」—— 执行官调本工具传 `06127.HK` 返 [],
    原因不在 iFinD(`6127.HK` 实测返 28.46 −0.35%),是 A 股归一化把港股码丢了 ⇒ 剧本条款没有读口(pending_work #931)。
    只认**带港股标记**的写法(`06127.HK` / `6127.HK` / `hk06127` / `HK.06127`),裸数字一律按 A 股走,避免 6 位 A 股码被误吞。
    `06127.HK` 直传 iFinD 报 -4210(五位前导零不收)⇒ 统一成 `int → 至少 4 位`。
    """
    m = _HK_CODE_RE.fullmatch(str(code or "").strip().upper())
    if not m:
        return None
    n = int(m.group(1) or m.group(2))
    return f"{n:04d}.HK" if n > 0 else None


def _is_stock_thscode(thscode: str) -> bool:
    """iFinD 代码是不是个股:个股的交易所后缀由号段决定(`_market_prefix`)· 后缀与号段不符 = 指数.

    `000001.SH`(上证指数 · 号段推 sz ≠ SH)/ `399001.SZ`(深指 399 段)/ 93x 段(中证)⇒ False;
    `XXXXXX` / `000001.SZ` / `920xxx.BJ` ⇒ True;不带后缀的裸码按个股(调用方负责前缀 · 与旧行为一致)。
    """
    if "." not in thscode:
        return True
    code, suf = thscode.split(".", 1)
    if code.startswith(("399", "93")):
        return False
    return _market_prefix(code) == suf.lower()


def _ifind_quotes(ths_codes: list[str]) -> list[dict[str, Any]]:
    """iFinD 实时报价 → 本工具契约(DEC-230 · 原腾讯主链 + iFinD 兜底两段合一).

    - mcap_yi = totalCapital ÷ 1e8(总股本 × A 股现价 · 主口径)· circ_mcap_yi = mv ÷ 1e8(流通)
    - amount_wan = amount(元)÷ 1e4 · 其余同名同单位
    - **pe_static(市盈率-动态)**:iFinD 实时口没有该指标 ⇒ 用上一交易日收盘 `daily_quotes.pe_static`
      (iFinD `ths_hq pe`,与腾讯 vals[52] 8/8 逐位一致)按 `现价 ÷ 昨收` 等比换算 —— 盘中净利不变,
      动态市盈率与股价成正比;当日新披露财报后 iFinD 次日收盘才换分母,盘中值仍按上一期(如实带 `pe_static_as_of`)。
    - name 走 PG `stocks` 单一真相(闸门 12 name-verify 语义)· 查不到 None
    """
    from src.fetch.ifind_http import ths_rq
    from src.fetch.quote_emergency import rq_or_emergency

    # 🔴 2026-10-15 夜:行情池周配额烧穿(-4302)⇒ tushare 应急口(新浪实时 / rt_min · 行带 `_source`)· 其它错误照旧抛
    rows, _emergency = rq_or_emergency(lambda: ths_rq(ths_codes, _IFIND_RQ_INDICATORS), ths_codes)
    # 🔴 #781(2026-09-28):名称 / 动态 PE 基数只对**个股码**按 6 位码查 `stocks` / `daily_quotes` ——
    #    指数与个股同码(`000001.SH` 上证指数 vs `000001` 平安银行),原先一律按 6 位码查 ⇒ 上证指数被印成平安银行、
    #    PE 基数串成平安银行的;同一次调用里同码两所也会互相覆盖 ⇒ 键改 thscode。指数名走 `_INDEX_NAMES`。
    stock_by6 = {c.split(".", 1)[0]: c for c in ths_codes if _is_stock_thscode(c)}
    codes6 = list(stock_by6)
    names: dict[str, str] = {t: n for t, n in _INDEX_NAMES.items() if t in set(ths_codes)}
    pe_base: dict[str, dict[str, Any]] = {}
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            if codes6:
                cur = conn.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes6,))
                names.update({stock_by6[r["code"]]: r["name"] for r in cur.fetchall()})
                cur = conn.execute(_SQL_PE_STATIC_BASE, {"codes": codes6, "today": today_cn()})
                pe_base = {stock_by6[r["code"]]: dict(r) for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001 · name / 动态 PE 基数读失败不阻断报价
        logger.warning(
            f"_ifind_quotes · PG 名称 / 动态 PE 基数读取失败 · {type(e).__name__}: {e!s:.100}"
        )

    out: list[dict[str, Any]] = []
    for r in rows:
        thscode = str(r.get("thscode") or "")
        code = thscode.split(".", 1)[0] if "." in thscode else thscode
        price = _try_float(r.get("latest"))
        pe_ttm_v = _try_float(r.get("pe_ttm"))
        amount_v = _try_float(r.get("amount"))
        total_cap = _try_float(r.get("totalCapital"))
        circ_cap = _try_float(r.get("mv"))
        base = pe_base.get(thscode)
        pe_static_v: float | None = None
        if base and price and price > 0:
            base_close = _try_float(base.get("close"))
            base_pe = _try_float(base.get("pe_static"))
            if base_close and base_pe is not None:
                pe_static_v = round(base_pe * price / base_close, 4)
        out.append(
            {
                "code": code,
                "name": names.get(thscode),
                "price": price,
                "last_close": _try_float(r.get("preClose")),
                "open": _try_float(r.get("open")),
                "high": _try_float(r.get("high")),
                "low": _try_float(r.get("low")),
                "change_pct": _try_float(r.get("changeRatio")),
                "amount_wan": amount_v / 1e4 if amount_v is not None else None,
                "turnover_pct": _try_float(r.get("turnoverRatio")),
                "pe_ttm": pe_ttm_v,
                "pe_static": pe_static_v,
                "pe_static_as_of": (str(base["trade_date"]) if base else None),
                "pe_ttm_vs_static": _pe_relation(pe_ttm_v, pe_static_v),
                "amplitude_pct": _try_float(r.get("amplitude")),
                "mcap_yi": total_cap / 1e8 if total_cap else None,
                "circ_mcap_yi": circ_cap / 1e8 if circ_cap else None,
                "pb": _try_float(r.get("pb")),
                "limit_up": _try_float(r.get("upperLimit")),
                "limit_down": _try_float(r.get("downLimit")),
                "volume_ratio": _try_float(r.get("vol_ratio")),
                "quote_time": f"{r.get('tradeDate') or ''} {r.get('tradeTime') or ''}".strip(),
                "data_source": str(r.get("_source") or "ifind_ths_rq"),
            }
        )
    return out


def _pe_relation(pe_ttm: float | None, pe_static: float | None) -> str:
    """派生 PE 方向标签 · 防"低 PE = 便宜"误读(DEC-086 · 2026-05-30 审计治本)。

    002106 真实误读:evening 把"pe_ttm 42.7 < pe_static 62.71"读成盈利改善 · 实为盈利下行。

    ⚠️⚠️ **口径定案(DEC-173 批2 · 2026-08-08 实测 · 治「同一字段两处权威定义互相矛盾」)**:
    `pe_static`(腾讯/东财「市盈率-动态」)= **总市值 ÷ (最新报告期净利 × 年化系数)**
    —— **不是**「上年净利推算」(本 docstring 与 MCP description 此前都写错,而 LLM 真读的
    恰恰是这两处;spec `industry_chain_research` 写的「最近高景气季业绩年化」才是对的)。

    实测证据(2026-07-29 收盘 · 四票 · 隐含净利 = 总市值 ÷ pe_static,与三种口径逐一比):
      XXXXXX 隐含 N 万 → 最新季×4 = N 万(比值 **N**)· 上年 N(N)
      XXXXXX 隐含 N  → 最新季×4 = N (**N**)· 上年 N (N)
      XXXXXX 隐含 N    → 最新季×4 = N   (**N**)· 上年 N (N)
      XXXXXX 隐含 N    → 最新季×4 = N   (**N**)· 上年 N (N)
    4/4 命中最新季年化,零命中上年 ⇒ 口径无歧义。

    **方向标签在真口径下成立(标签本身一直是对的,错的只是写出来的原理)**:
    pe_ttm > pe_static ⇒ 最新季年化利润 > TTM ⇒ 近期在提速 = 改善;
    pe_ttm < pe_static ⇒ 最新季年化利润 < TTM ⇒ 近期在降温 = 恶化(002106 即此形态)。
    ⚠️ 而按错写的「上年净利」原理反推,`pe_ttm 42.7 < pe_static 62.71` 恰恰会被读成「改善」
    —— **旧 description 教给 LLM 的原理,支持的正是它自己要防的那个误读**。这是本次治本点。

    推论(某股 XXXXXX 事故的真正机理):周期/高增长股在**盈利峰值季**年化后 pe_static 被
    压到极低 = **假便宜**。故便宜/贵一律用 pe_ttm + forward consensus EPS,pe_static 只读方向。
    """
    if pe_ttm is not None and pe_ttm < 0:
        return "loss_making"  # 负 PE = 亏损
    if pe_ttm is None or pe_static is None or pe_ttm <= 0 or pe_static <= 0:
        return "insufficient"
    if pe_ttm < pe_static:
        return "earnings_deteriorating_ttm"
    if pe_ttm > pe_static:
        return "earnings_improving_ttm"
    return "flat"


def _market_prefix(code: str) -> str:
    """920 开头 → bj / 6/9 开头 → sh / 8 开头 → bj / 其他 → sz(前缀码 · `ifind_realtime` 按前缀转 iFinD 代码)

    ⚠️ 仅对个股 6 位裸码有效 · 指数代码(000001/000300/399001 等)会误判
    指数必须 caller 显式传 prefix(sh000001 / sh000300 / sz399001)· 走 _normalize_code_with_prefix
    ⚠️ P1-10('920' 窄修 · 2026-07-19 修复批3):北交所 2025-10-09 起存量已全部切换
    920 号段(920000-920999)· '920' 前缀 → bj;900xxx(沪B)/93x(中证指数)仍走 '9'→sh
    旧语义不变(窄修不误伤)。⛔ 不动 _normalize_code_with_prefix 的 DEC-056 显式 prefix
    分支(2026-05-18 指数 bug 治本 · 见 :185+)。
    """
    if code.startswith("920"):
        return "bj"
    if code.startswith(("6", "9", "5")):  # 5 开头 = 沪市 ETF
        return "sh"
    if code.startswith("8"):
        return "bj"
    return "sz"


def _normalize_code_with_prefix(c: str) -> str | None:
    """解析任意输入 code → 'sh000001' / 'sz399001' / 'bj430017' 格式(前缀码 · `ifind_realtime` 按前缀转 iFinD 代码)

    ⚠️ 2026-05-18 治本(用户钦定 · 修上证综指 sh000001 MCP 缺位 bug)
    优先识别 caller 显式 prefix · 防 6 位裸码"000001=平安"指数 vs 个股歧义
    历史 bug:caller 传 "sh000001" → normalize_to_akshare 丢 prefix → _market_prefix("000001")
            返 sz → 最终 sz000001(平安银行 · 非上证综指)→ 腾讯 API 真核 返平安银行数据

    支持输入(优先级 1→4):
    1. 'sh000001' / 'sz399001' / 'bj430017'(已带 prefix · 直接用)
    2. 'sh.000001' / 'sz.399001'(BaoStock 风格 · 转 sh000001)
    3. '000001.SH' / '399001.SZ'(Tushare 风格 · 转 sh000001)
    4. '000001' / 'XXXXXX'(6 位裸码 · 凭首位推 · ⚠️ 指数歧义会错)

    返 None · 真核 无法解析(caller 真核 跳过这个 code)
    """
    if not c:
        return None
    s = c.strip().lower()
    # 1 · 已带 prefix(sh000001 / sz399001 / bj430017)
    if len(s) == 8 and s[:2] in ("sh", "sz", "bj") and s[2:].isdigit():
        return s
    # 2 · BaoStock 风格(sh.000001 → sh000001)
    if len(s) == 9 and s[:3] in ("sh.", "sz.", "bj.") and s[3:].isdigit():
        return s[:2] + s[3:]
    # 3 · Tushare 风格(000001.SH → sh000001)
    if len(s) == 9 and s[6] == "." and s[7:] in ("sh", "sz", "bj") and s[:6].isdigit():
        return s[7:] + s[:6]
    # 4 · 6 位裸码 → 走 extract_raw_code 拿 Market enum(比 _market_prefix 准 · 4/8 → bj 真识)
    # ⚠️ 指数 000001/000300/000016/000688 等仍歧义会错 · 必须 caller 走分支 1/2/3 显式 prefix
    try:
        from src.fetch.code_normalize import extract_raw_code

        raw_code, market = extract_raw_code(c)
    except Exception:  # noqa: BLE001
        return None
    return f"{market.value.lower()}{raw_code}"


_EASTMONEY_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
_EASTMONEY_REFERER = "https://data.eastmoney.com/"
_EASTMONEY_REPORT_API = "https://reportapi.eastmoney.com/report/list"
_EASTMONEY_PDF_TPL = "https://pdf.dfcfw.com/pdf/H3_{info_code}_1.pdf"


# ⚠️ DEC-173 批3 A4 补做(2026-08-08)· **中英关键词桥接** —— 不做这一步,接外媒原文源等于没接。
# 🔴 DEC-230 §6.23(2026-09-17)起桥接表与匹配函数收口到 `src/core/news_bilingual.py`(机器读方与本工具共用一份):
#    原子串匹配「ban」命中 bank、「us 」命中 focus ⇒ 改词边界 + 结构化短语;调用方传中文词,回填中文原词,语义不变。
#    匹配函数 = 顶部导入的 `_match_keywords`(`news_bilingual.match_keywords`)。


# ---------- 一致预期(iFinD 问财 · DEC-230)----------

CONSENSUS_INDICATORS: dict[str, str] = {
    "预测年报每股收益": "预测每股收益",
    "预测年报净利润": "预测净利润",
}


def consensus_query(code: str, year: int, word: str) -> str:
    return (
        f"{code} {year}年{word}最大值 {year}年{word}最小值 {year}年{word}平均值 {year}年预测机构数"
    )


def consensus_year_row(rows: list[dict[str, Any]], year: int, word: str) -> dict[str, Any] | None:
    """问财一行 → 年度共识(纯函数)· 四列全空 = 该年无覆盖 ⇒ None."""
    if not rows:
        return None
    r = rows[0]

    def _col(label: str) -> float | None:
        for k, v in r.items():
            if str(k).startswith(label):
                return _try_float(v)
        return None

    mean, lo, hi = _col(f"{word}平均值"), _col(f"{word}最小值"), _col(f"{word}最大值")
    org = _col("预测家数")
    if mean is None and lo is None and hi is None:
        return None
    return {
        "year": year,
        "org_count": int(org) if org is not None else None,
        "min_eps": lo,
        "mean_eps": mean,
        "max_eps": hi,
        "industry_avg": None,
    }


# ---------- DEC-056 5 工具 ----------


_CODE_KW = re.compile(r"\d{6}")


def _telegraph_archive(keywords: list[str], hours: int, limit: int) -> list[dict[str, Any]]:
    """`cls_telegraph` 库存档腿(DEC-230 §6.23)· 返与现拉腿同形的行.

    🔴 **为什么要它**:现拉接口每源只回最近几十条(路透 sitemap 首页 ≈ 1-3 小时 · 彭博 RSS 每 feed 20 条),
    `hours=168` 实际只看到最近几小时;库里有 5 分钟中文快讯 + 每小时外媒的**完整存档**,且带入库时
    认出的 `matched_codes`(中文按简称 · 外媒按英文公司名)与中文标签 `matched_keywords`(外媒经双语词表)。
    关键词三种认法:6 位代码 / 中文股名 → 按 `matched_codes`;其余词 → 文本子串或 `matched_keywords`
    (外媒英文报道因此能被「光模块」「英伟达」这类中文词查到)。
    """
    from src.db.pool import db_session

    since = now_cn() - timedelta(hours=hours)
    codes = [k for k in keywords if _CODE_KW.fullmatch(k)]
    texts = [k for k in keywords if k and k not in codes]
    cap = max(100, min(int(limit) * 4, 1000))
    with db_session() as conn:
        name_codes: dict[str, str] = {}
        cjk = [k for k in texts if not k.isascii()]
        if cjk:
            for r in conn.execute(
                "SELECT code, name FROM stocks WHERE name = ANY(%s)", (cjk,)
            ).fetchall():
                name_codes[str(r["name"])] = str(r["code"])
        params: dict[str, Any] = {"since": since, "cap": cap}
        where_kw = ""
        if keywords:
            conds: list[str] = []
            all_codes = sorted(set(codes) | set(name_codes.values()))
            if all_codes:
                conds.append("matched_codes && %(codes)s::text[]")
                params["codes"] = all_codes
            if texts:
                likes = [
                    "%" + k.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                    for k in texts
                ]
                conds.append("matched_keywords && %(kws)s::text[]")
                conds.append("title ILIKE ANY(%(likes)s)")
                conds.append("content ILIKE ANY(%(likes)s)")
                params["kws"] = texts
                params["likes"] = likes
            where_kw = " AND (" + " OR ".join(conds) + ")"
        rows = conn.execute(
            "SELECT publish_ts, title, content, source, url, matched_codes, matched_keywords "
            "FROM cls_telegraph WHERE publish_ts >= %(since)s" + where_kw + " "
            "ORDER BY publish_ts DESC LIMIT %(cap)s",
            params,
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        title = str(r["title"] or "")
        content = str(r["content"] or "")
        mc = {str(c) for c in (r["matched_codes"] or [])}
        tags = set(r["matched_keywords"] or [])
        matched: list[str] = []
        for kw in keywords:
            if kw in codes:
                hit = kw in mc
            elif kw in name_codes:
                hit = name_codes[kw] in mc or kw in title or kw in content
            else:
                hit = kw in tags or bool(_match_keywords([kw], title, content))
            if hit:
                matched.append(kw)
        if keywords and not matched:
            continue
        out.append(
            {
                "timestamp": r["publish_ts"].isoformat(),
                "title": title[:200],
                # 外媒:彭博给导语 · 路透只有链接(正文 401 墙)
                "content": (content or str(r["url"] or ""))[:500],
                "matched_keywords": matched,
                "news_source": f"{r['source'] or 'unknown'}(库存档)",
            }
        )
    return out


def register_dec056_tools(server: FastMCP) -> None:
    """注册 DEC-056 第三方数据源 5 工具到 china-market-mcp"""

    @server.tool(
        name="get_consensus_eps",
        description=(
            "机构一致预期(iFinD 问财 · DEC-230 · 逐年:去年 ~ 后年四个年度)。 indicator ∈ {'预测年报每股收益'(默认)/"
            " '预测年报净利润'}。 返回 dict {code, indicator, years: [{year, org_count, min_eps, mean_eps, max_eps,"
            " industry_avg}], as_of, data_source='ifind_wencai'} —— 净利润口径时 min/mean/max 三个键装的是净利润(元),"
            "键名沿用;industry_avg iFinD 无对应恒 null。 某年无机构覆盖 ⇒ 该年不出行(years 可以为空列表 = 无覆盖,不是故障);"
            " 问财不认代码 ⇒ ToolError。 券商维 / 目标价 / 评级走 query-intraday `query_consensus_revision`。"
            " 用途:估值类 Skill D8.2 必查 + 共识反转监控 + devil-bias-comprehensive。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_consensus_eps")
    def get_consensus_eps(code: Code, indicator: str = "预测年报每股收益") -> dict[str, Any]:
        from src.fetch.ifind_http import IfindAPIError, ths_wc

        word = CONSENSUS_INDICATORS.get(indicator)
        if word is None:
            raise AKShareError(
                component="mcp/china-market",
                operation="get_consensus_eps",
                root_cause=(
                    f"indicator 非法 '{indicator}' · 期望 {sorted(CONSENSUS_INDICATORS)}"
                    "(同花顺页面的「预测详细指标 / 业绩预测详表-机构」随 DEC-230 下线)"
                ),
            )
        raw_code = normalize_to_akshare(code)
        this_year = today_cn().year
        years_out: list[dict[str, Any]] = []
        rejected = 0
        for year in range(this_year - 1, this_year + 3):
            try:
                rows, td = ths_wc(consensus_query(raw_code, year, word), caller="mcp_consensus_eps")
            except IfindAPIError as e:
                if e.errorcode != -4001:
                    raise
                rejected += 1
                continue
            if td and str(td) != f"{year}1231":
                continue
            row = consensus_year_row(rows, year, word)
            if row is not None:
                years_out.append(row)
        if rejected == 4:
            raise AKShareError(
                component="mcp/china-market",
                operation="get_consensus_eps",
                root_cause=f"问财不认 {raw_code}(四个年度全部 -4001)· 代码有误或非 A 股",
            )
        return {
            "code": raw_code,
            "indicator": indicator,
            "years": years_out,
            "as_of": today_cn().isoformat(),
            "data_source": "ifind_wencai",
        }

    @server.tool(
        name="get_research_reports",
        description=(
            "东方财富研报列表 · 个股近 N 天研报 + 评级 + 三年 EPS 预测 · DEC-056 钦定。 days 默认 90 · 上限 365。max_pages 默认 "
            "3(每页 100 条)。 返回 list[dict] {code, info_code, publish_date, org, title, rating, "
            "industry, eps_predict_this_year, eps_predict_next_year, eps_predict_two_year}。 数据源 "
            "reportapi.eastmoney.com 公开 JSON · 需 Referer · 不需 Key。 用途:覆盖度统计 + 评级跳变监控 + 共识 EPS 来源 + "
            "company-fundamentals-comprehensive / earnings-comprehensive D8.2 必查。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_research_reports")
    def get_research_reports(
        code: Code, days: int = 90, max_pages: int = 3
    ) -> list[dict[str, Any]]:
        days = max(1, min(int(days), 365))
        max_pages = max(1, min(int(max_pages), 10))
        cutoff = today_cn() - timedelta(days=days)
        raw_code = normalize_to_akshare(code)
        session = requests.Session()
        session.headers.update({"User-Agent": _EASTMONEY_UA, "Referer": _EASTMONEY_REFERER})
        all_records: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            params = {
                "industryCode": "*",
                "pageSize": "100",
                "industry": "*",
                "rating": "*",
                "ratingChange": "*",
                "beginTime": cutoff.isoformat(),
                "endTime": "2030-01-01",
                "pageNo": str(page),
                "fields": "",
                "qType": "0",
                "orgCode": "",
                "code": raw_code,
                "rcode": "",
                "p": str(page),
                "pageNum": str(page),
                "pageNumber": str(page),
            }
            try:
                r = session.get(_EASTMONEY_REPORT_API, params=params, timeout=30)
                data = r.json()
            except Exception as e:  # noqa: BLE001
                raise AKShareError(
                    component="mcp/china-market",
                    operation="get_research_reports",
                    root_cause=(
                        f"东财 reportapi 请求失败 · code={raw_code} page={page} "
                        f"· {type(e).__name__}: {str(e)[:200]}"
                    ),
                ) from e
            rows = data.get("data") or []
            if not rows:
                break
            all_records.extend(rows)
            total_pages = data.get("TotalPage", 1) or 1
            if page >= total_pages:
                break
        out: list[dict[str, Any]] = []
        for rec in all_records:
            pub_dt_str = (rec.get("publishDate") or "")[:10]
            try:
                pub_d = datetime.fromisoformat(pub_dt_str).date()
            except (ValueError, TypeError):
                continue
            if pub_d < cutoff:
                continue
            out.append(
                {
                    "code": raw_code,
                    "info_code": str(rec.get("infoCode") or ""),
                    "publish_date": pub_d.isoformat(),
                    "org": str(rec.get("orgSName") or ""),
                    "title": str(rec.get("title") or "")[:200],
                    "rating": str(rec.get("emRatingName") or ""),
                    "rating_change": str(rec.get("emRatingChange") or ""),
                    "industry": str(rec.get("indvInduName") or ""),
                    "eps_predict_this_year": _try_float(rec.get("predictThisYearEps")),
                    "eps_predict_next_year": _try_float(rec.get("predictNextYearEps")),
                    "eps_predict_two_year": _try_float(rec.get("predictNextTwoYearEps")),
                }
            )
        return out

    @server.tool(
        name="download_research_pdf",
        description=(
            "东方财富研报 PDF 下载 · 必带 Referer · 写入 target_dir · DEC-056 钦定。 info_code 来自 "
            "get_research_reports 返回字段。 返回 dict {info_code, pdf_path, size_bytes, status}。 用途:KB "
            "自动归档 knowledge-base/companies/<code>/research_pdf/ · 深度研究 · "
            "company-fundamentals-comprehensive 必备。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="download_research_pdf")
    def download_research_pdf(info_code: str, target_dir: str) -> dict[str, Any]:
        if not info_code or not info_code.strip():
            raise AKShareError(
                component="mcp/china-market",
                operation="download_research_pdf",
                root_cause="info_code 不能为空",
            )
        target = Path(target_dir)
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise AKShareError(
                component="mcp/china-market",
                operation="download_research_pdf",
                root_cause=f"target_dir 创建失败 · {target} · {e}",
            ) from e
        pdf_url = _EASTMONEY_PDF_TPL.format(info_code=info_code)
        try:
            r = requests.get(
                pdf_url,
                headers={
                    "User-Agent": _EASTMONEY_UA,
                    "Referer": _EASTMONEY_REFERER,
                },
                timeout=60,
            )
        except Exception as e:  # noqa: BLE001
            raise AKShareError(
                component="mcp/china-market",
                operation="download_research_pdf",
                root_cause=(
                    f"东财 PDF 下载失败 · info_code={info_code} · "
                    f"{type(e).__name__}: {str(e)[:200]}"
                ),
            ) from e
        if r.status_code != 200 or len(r.content) < 1024:
            raise AKShareError(
                component="mcp/china-market",
                operation="download_research_pdf",
                root_cause=(
                    f"东财 PDF 异常 · info_code={info_code} · "
                    f"HTTP {r.status_code} · size={len(r.content)} bytes"
                ),
            )
        pdf_path = target / f"{info_code}.pdf"
        pdf_path.write_bytes(r.content)
        return {
            "info_code": info_code,
            "pdf_path": str(pdf_path),
            "size_bytes": len(r.content),
            "status": "ok",
        }

    @server.tool(
        name="get_realtime_quote_extended",
        description=(
            "iFinD 实时报价(`ths_rq` · DEC-230 单一主源)。 codes 单股或多股 list(≤200)· 指数 / ETF 带市场前缀"
            "(`sh000300` / `sz159919` / `000300.SH`)· **港股带 `.HK` 或 `hk` 前缀**(`06127.HK` / `hk06127` · "
            "H 股联动剧本条款用 · 返回 code 为 `6127.HK`、market=HK、无涨跌停 ⇒ limit_up / limit_down 为 null)· "
            "🔴 **代码一律发字符串**:数字形式只收 6 位(`300006` 照转);不足 6 位的数字拒收(`700` 分不清是 A 股 000700 还是港股 00700 · "
            "A 股发 `'002771'`、港股发 `'00700.HK'`)。 返回 list[dict] {code, name, price, last_close, open, high, low, "
            "change_pct, amount_wan(万), turnover_pct, pe_ttm, pe_static, pe_static_as_of, pe_ttm_vs_static, amplitude_pct, "
            "mcap_yi(总市值亿 · 主口径), circ_mcap_yi(流通市值亿), pb, limit_up, limit_down, volume_ratio, quote_time, data_source}。"
            " ⚠️ 市值口径(DEC-117):mcap_yi=总股本 × A 股现价(主口径 · 配 PE/找十倍股/估值); circ_mcap_yi=流通市值"
            "(游资容量/流动性用)· 限售股两者差 20%+。 EOD 稳定底座走 daily_basic_daily(同为 iFinD · total_mv_yi 总 + "
            "circ_mv_yi 流通)· 本工具为盘中实时。 ⚠️ PE 判读铁律(DEC-086):pe_ttm = 过去 12 月真 trailing PE; "
            "⭐ **pe_static = 市盈率-动态 = 总市值 ÷ (最新报告期净利 × 年化系数)**(DEC-173 批2 实测定案 · **不是上年净利、"
            "不是 trailing**)· iFinD 实时口无此指标,本工具用上一交易日收盘值(`pe_static_as_of`)按现价等比换算。 "
            "pe_ttm < pe_static ⇒ 最新季年化利润 < TTM ⇒ 近期盈利【降温】(低 PE 不等于便宜); pe_ttm > pe_static ⇒ "
            "最新季在提速 ⇒ 盈利改善。 ⚠️ 周期/高增长股在盈利峰值季年化后 pe_static 会被压到极低 = **假便宜**"
            "(某股 XXXXXX 事故机理)· 便宜/贵一律用 pe_ttm + forward consensus EPS,pe_static **只作方向判读,"
            "绝不单独当估值锚**。 务必先看派生字段 pe_ttm_vs_static 判盈利方向再谈估值。 取数失败抛 ToolError"
            "(不降级到任何其他源 · DEC-230 原则 2)· 🔴 **唯一例外**:iFinD 行情池周配额烧穿(-4302)⇒ 改走 tushare 应急口,"
            "`data_source` = `tushare_sina_emergency`(新浪实时 · 当日 OHLC / 昨收 / 涨跌幅同值;涨跌停价 = tushare `stk_limit` "
            "交易所官方价〔取不到才按昨收 × 板规则推算〕;mcap_yi / pe_ttm / pb 为上一交易日值 × 现价 ÷ 昨收;turnover_pct = 当日量 ÷ "
            "上一交易日流通股本〔派生〕· volume_ratio = 当日累计量 ÷(前 5 日日均量 ÷ 240 × 已开市分钟)〔派生 · 数据日不是今天(盘前 · 跨午夜后)或 09:30 前为 null〕;circ_mcap_yi 为 null;集合竞价 09:15~09:25 price = 虚拟撮合价〔新浪买一 = 卖一 · 同 iFinD 竞价期口径〕)或 "
            "`tushare_rt_min_emergency`(只有当下这一分钟价 · tushare 每天只给 10 次,开盘不久即用完 ⇒ 新浪漏掉的码多半这一轮无价)· 港股 `.HK` = `tushare_rt_hk_k_emergency`(只有当日 OHLC / 昨收 / 量额 · "
            "无时点 / 估值)· 读数引用时写明口径;板块 `.TI` 不走本工具(用 get_sector_rotation / get_theme_sentiment · 成分合成)。 用途:涨跌停精确价(limit-move-comprehensive / "
            "devil-bias-comprehensive D8.2 必查)+ PE_TTM 国际标准对比。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_realtime_quote_extended")
    def get_realtime_quote_extended(codes: MixedCodeList) -> list[dict[str, Any]]:
        if not codes or not isinstance(codes, list):
            return []
        codes = codes[:200]
        prefixed: list[str] = []
        hk_codes: list[str] = []
        for c in codes:
            hk = hk_thscode(c)
            if hk is not None:  # 港股(H 股联动条款的读口 · #931)· 不进 A 股归一化
                hk_codes.append(hk)
                continue
            # ⚠️ 2026-05-18 治本 · 走 _normalize_code_with_prefix 保留 caller 显式 prefix
            # 防「sh000001=上证综指」被 _market_prefix("000001") 误识别为 sz000001(平安银行)
            normalized = _normalize_code_with_prefix(c)
            if normalized is None:
                logger.warning(f"get_realtime_quote_extended · 代码归一化失败 · {c}")
                continue
            prefixed.append(normalized)
        if not prefixed and not hk_codes:
            return []
        ths_codes = [f"{p[2:]}.{p[:2].upper()}" for p in prefixed] + hk_codes
        try:
            out = _ifind_quotes(ths_codes)
        except Exception as e:  # noqa: BLE001 · iFinD 失败如实抛(无备用源)
            raise AKShareError(
                component="mcp/china-market",
                operation="get_realtime_quote_extended",
                root_cause=(
                    f"source_failure: iFinD ths_rq 失败 · codes={ths_codes[:5]}... · "
                    f"{type(e).__name__}: {str(e)[:200]}"
                ),
            ) from e
        if hk_codes:
            # 港股无涨跌停(iFinD 给的 limit_up / limit_down 是昨收占位 · 照印会被读成「涨停价 = 昨收」)· 标市场
            hk4 = {h.split(".", 1)[0] for h in hk_codes}
            for r in out:
                if str(r.get("code") or "") in hk4:
                    r.update(limit_up=None, limit_down=None, market="HK", code=f"{r['code']}.HK")
        # 🔴 ISSUE-0813E 治本(2026-08-17)· **传了 N 个 code 却一行都没返 = 不许静默**。
        #   调用方拿到空列表无法区分「今天真没数据」与「代码格式写错」⇒ 返一行 `_meta` 自述。
        if codes and not out:
            logger.warning(
                f"get_realtime_quote_extended · 传入 {len(codes)} 个 code 返回 0 行 · "
                f"归一化后={ths_codes[:5]}"
            )
            return [
                {
                    "_meta": "empty_result",
                    "requested_codes": codes[:10],
                    "normalized": ths_codes[:10],
                    "returned_rows": 0,
                    "warning": (
                        "⚠️ 传入 code 非空但一行都没返回 —— **先怀疑代码形状,不要读成「今天没数据」**。"
                        "指数 / ETF 必须带市场前缀(`sh000300` / `sz159919` / `000300.SH`),"
                        "纯 6 位 `000001` 会被当成深市个股(平安银行)。"
                        "⚠️ 返回体里的 `code` 会被规范化回纯 6 位,**别拿它直接再去调另一个工具**。"
                    ),
                }
            ]
        return out

    @server.tool(
        name="get_cls_telegraph",
        description=(
            "财经快讯电报**多源并集**:中文聚合 ths 同花顺 + em 东财(cls 财联社 2026-10-12 判死下线 · 接口 404 · 回执 `retired_sources` 列明 · 不算未覆盖)· 外媒转发面 futu 富途 7x24 + sina 新浪 7x24 · "
            "外媒原文 bloomberg 彭博 RSS + reuters 路透 news-sitemap(DEC-173 · 并集非 fallback,在役各源都查)"
            " + **库存档**(DEC-230 · 5 分钟中文快讯 + 每小时外媒全量入库 · 现拉接口每源只回最近几十条,多日窗口靠它)。"
            " keywords 可传 **6 位代码或中文股名**(按入库认出的票匹配 · 外媒按英文公司名认票)、中文词"
            "(外媒英文报道经双语词表同样命中 · 含英伟达 / 台积电 / 美光 / 光伏 / 原油等海外锚)或英文词。 ⚠️ "
            "外媒两源无正文:彭博 content 位 = RSS 英文导语(约一两句 · 99% 有)· 路透只有英文标题、content 位放原文链接(正文站点 401 墙)· 定位 = 「外媒有没有在说这件事」的哨兵,不替代读原文 · 中文关键词已做中英桥接(命中回填中文原词)。 ⚠️ "
            "不含彭博终端 BFW 实时线、路透中文、格隆汇 7x24(需执行 JS 爬站 · 登记不接)。 keywords 关键词 list(空 list = 不过滤)· hours "
            "默认 24 · 可传小数(向上取整到整小时)· 上限 168(7 天)· limit 默认 50(按时间 DESC 取最新 · 上限 200 · DEC-154)· 跨源同标题去重。 返回 "
            "list[dict] {timestamp, title, content, matched_keywords, news_source}。 ⚠️ "
            "**空结果语义(DEC-173 ISSUE-14)**:结果为空或有信源失败时,列表末尾追加一条 `is_diagnostic=True` 的诊断记录(不是新闻,禁当新闻引用)"
            ",含 result_kind ∈ {no_match_in_covered_sources / source_unavailable / partial_coverage} "
            "+ covered_sources / unavailable_sources。 **禁止把空集当作「事件不存在」的证据** —— "
            "外媒独家常延迟或不转发(2026-08-04 路透光模块禁令实测:六关键词查 36 小时返 0 条,而彭博当时已转)。「传闻为假」类判定置信度上限 "
            "6/10,且必须显式列出未覆盖信源清单。 用途:突发事件秒级感知 · 哨兵四类白名单核对。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_cls_telegraph")
    def get_cls_telegraph(
        keywords: list[str] | None = None, hours: float = 24, limit: int = 50
    ) -> list[dict[str, Any]]:
        keywords = keywords or []
        # 2026-10-14:作战台午间扫 `hours=1.5` 被 schema 拒(须整数)⇒ 收小数、向上取整到整小时(下游按整小时开窗不变)
        hours = max(1, min(math.ceil(float(hours)), 168))
        # ⚠️ DEC-129 体检治本(2026-06-13)· DEC-117 A4 范式移植(fetch 层 06-05 已治 · MCP 层漏接):
        # akshare stock_info_global_cls 上游 hang(本机真测直连 80s 不返)· 裸调骑死 MCP 60s timeout。
        # 修:每源 8s 墙钟超时 + fallback cls→ths→em(fetch 层同款三源 · 列名归一 _NEWS_COLS)·
        # 全失败抛 AKShareError 含三源 trace。重大变更需用户当场拍板(铁律 11)。
        from src.mcp_servers._helpers import call_with_timeout

        # ⚠️ DEC-173 批3 A4(2026-08-08)· **外媒转发面接入**(ISSUE-14 的另一半)
        #
        # 批2 治好了「四源被写成 fallback 链」,但覆盖缺口本身还在:三源全是**中文财经聚合**,
        # 外媒独家进不来。08-04 路透 18:11 独家(美拟禁进口中国光模块 · 点名第一大仓赛道)
        # 六关键词查 36h 返 0 条,而彭博 18:11 已转、格隆汇 18:48 出中文电报。
        #
        # 08-08 逐个真跑评估结果(铁律 14 步6 · 不是查文档猜的):
        # | 候选 | 真测 | 结论 |
        # |---|---|---|
        # | 路透中文 cn.reuters.com | **HTTP 401**(重定向到 reuters.com 后仍 401) | 接不了 · 硬墙 |
        # | 彭博 bloomberg.com | **HTTP 403** | 接不了 · 硬墙(BFW 本就是终端产品) |
        # | 格隆汇 7x24 | /api/live* 全 404;/live/ 返 362KB Nuxt SSR,载荷是 JS 函数体不是 JSON | 需执行 JS 才能取 · 脆弱且属爬站 · **不接**(理由登记在 DEC-173 §12 A4) |
        # | **富途 7x24** `stock_info_global_futu` | ✅ 50 行 · 标题/内容/发布时间/链接 · 实测满屏外媒源(美参议院/五角大楼/乌克兰) | **接** |
        # | **新浪 7x24 全球** `stock_info_global_sina` | ✅ 20 行 · 时间/内容 · 同为外媒转发面 | **接** |
        # | 财新 `stock_news_main_cx` | 能跑,但只有 tag/summary/url **无时间列** | 不接:塞进按小时开窗的工具里会造出假时戳 |
        #
        # ⇒ 零新依赖(全在已装的 akshare 内 · 红线1 不触)· 从「三个中文聚合源」变成
        #   「三个中文聚合源 + 两个外媒转发面」。**缺口收窄了,但没有消失** —— 仍不含
        #   彭博/路透原文,诊断记录里逐字写明这一点(禁把空集当 negative evidence)。
        # 🔴 W1-5(2026-09-11 · N20 / `#559`):cls 移到链尾 + 超时 3s(09-02 起 0 行入库,此前每调
        #    先 hang 8 秒才轮到别家);并读 job 侧落的共享冷却文件 —— job 5 分钟前刚判它超时,
        #    本调用就不再等它(此前 MCP 与 job 各一份冷却字典,夜链每席都白等 8 秒)。
        _news_sources: tuple[tuple[str, str, dict[str, Any], float], ...] = (
            ("ths", "stock_info_global_ths", {}, _nc.DEFAULT_TIMEOUT_S),
            ("em", "stock_info_global_em", {}, _nc.DEFAULT_TIMEOUT_S),
            ("futu", "stock_info_global_futu", {}, _nc.DEFAULT_TIMEOUT_S),
            ("sina", "stock_info_global_sina", {}, _nc.DEFAULT_TIMEOUT_S),
            ("cls", "stock_info_global_cls", {"symbol": "全部"}, _nc.CLS_TIMEOUT_S),
        )
        _cooling = _nc.read_cooldown_file()
        # ⚠️ DEC-173 批2(2026-08-08)· ISSUE-14 修法① · **fallback 链 → 多源并集**:
        # 旧写法第一个成功的源就 `break` —— 财联社几乎总能返数,于是 ths/em **一次都不会被查**。
        # 对「财联社不转外媒独家」这类覆盖缺口完全无效(2026-08-04 路透光模块禁令实测漏报)。
        # 现在每源都拉,合并后按标题去重;哪个源挂了如实记进 unavailable(见下方 ③ 语义修正)。
        covered: list[str] = []
        src_errors: list[str] = []
        all_records: list[tuple[str, dict[str, Any]]] = []
        retired: dict[str, str] = {}
        for src_name, fn_name, fn_kwargs, _tmo in _news_sources:
            if (why := _nc.retired_reason(src_name)) is not None:
                retired[src_name] = why
                continue
            if src_name in _cooling:
                # 与 job 同一份冷却:它超时过、还在冷却 ⇒ 本调用不等它(如实进 unavailable)
                src_errors.append(f"{src_name}:cooldown(job 侧超时冷却中 · 本调用未等)")
                continue
            try:
                sdf = call_with_timeout(
                    functools.partial(_ak_call, fn_name, **fn_kwargs),
                    timeout_s=_tmo,
                    component="mcp/china-market",
                    operation=f"get_cls_telegraph[{src_name}]",
                )
            except Exception as e:  # noqa: BLE001 · 单源失败不拖垮并集 · 全失败才抛
                src_errors.append(f"{src_name}:{type(e).__name__}")
                continue
            covered.append(src_name)
            all_records.extend((src_name, r) for r in _empty_or_records(sdf))
        if not covered:
            raise AKShareError(
                component="mcp/china-market",
                operation="get_cls_telegraph",
                root_cause=f"三源全失败 · {' / '.join(src_errors)}",
            )
        if src_errors:
            logger.warning(
                f"get_cls_telegraph · 覆盖收窄:可用 {covered} · 失败 {src_errors} · "
                "「查不到」不等于「没发生」(DEC-173 ISSUE-14)"
            )
        cutoff_ts = now_cn() - timedelta(hours=hours)
        out: list[dict[str, Any]] = []
        _seen_titles: set[str] = set()

        from src.fetch.foreign_news import FOREIGN_SOURCES  # noqa: PLC0415

        for fsrc, ffn in FOREIGN_SOURCES.items():
            try:
                frows = call_with_timeout(
                    ffn,
                    timeout_s=10.0,
                    component="mcp/china-market",
                    operation=f"get_cls_telegraph[{fsrc}]",
                )
            except Exception as e:  # noqa: BLE001 · 单源失败不拖垮并集
                src_errors.append(f"{fsrc}:{type(e).__name__}")
                continue
            covered.append(fsrc)
            # 外媒源已是 (title, url, ts北京 aware) 结构 · 不进下面那套中文列名/naive 归一
            for fr in frows:
                if fr["ts"] < cutoff_ts:
                    continue
                title = str(fr["title"])
                # 彭博 RSS 有导语(40/40 非空 · 2026-08-15 实测)⇒ 标题 + 导语一起匹配;路透 body 恒 None
                matched = _match_keywords(keywords, title, str(fr.get("body") or ""))
                if keywords and not matched:
                    continue
                if title in _seen_titles:
                    continue
                _seen_titles.add(title)
                out.append(
                    {
                        "timestamp": fr["ts"].isoformat(),
                        "title": title[:200],
                        # 彭博给 RSS 导语 · 路透 body 恒 None ⇒ 放原文链接(与库存档腿同一口径 · `#814` 2026-10-04:
                        # 此前现拉腿只放链接、库存档腿放导语 ⇒ 同一条彭博新闻按去重谁留下决定 LLM 看不看得到导语)
                        "content": (str(fr.get("body") or "") or fr.get("url") or "")[:500],
                        "matched_keywords": matched,
                        "news_source": fsrc,
                    }
                )
        for used_source, rec in all_records:
            # ⚠️ DEC-056 钦定(2026-05-06 修复)· cls_telegraph 列名拼接真 bug
            # 真因:akshare stock_info_global_cls 真返回 "发布日期"=datetime.date(2026,5,6)
            #       + "发布时间"=datetime.time(15,0,54) 两个 Python 对象 · 不是字符串
            #       老 fmt_try 把 time 转 str("15:00:54" 8 字符)· 3 个 fmt_try 全失败 → ts=None → 全跳过返空
            # 修复:优先 datetime.combine(date,time) · fallback 兼容字符串(防 akshare 后续变 schema)
            # 重大变更需用户当场拍板(铁律 11 防回归)
            # 详见 docs/decisions/DEC-056-third-party-data-max-integration.md
            date_val = rec.get("发布日期")
            time_val = rec.get("发布时间")
            ts: datetime | None = None
            # 真路径:date + time 对象(akshare 真返回 dtype 'O' Python 对象)
            if isinstance(date_val, datetime):
                ts = date_val
            elif isinstance(date_val, date):  # 纯 date · 不是 datetime
                if hasattr(time_val, "hour") and not isinstance(time_val, datetime):
                    ts = datetime.combine(date_val, time_val)  # type: ignore[arg-type]
                else:
                    ts = datetime.combine(date_val, datetime.min.time())
            else:
                # fallback · 字符串路径(防 akshare 后续 schema 变化或回退)
                ts_str = str(rec.get("发布时间") or rec.get("发布日期") or rec.get("时间") or "")
                for fmt_try in (
                    lambda s: datetime.fromisoformat(s) if len(s) >= 19 else None,
                    lambda s: datetime.fromisoformat(s + " 09:30:00") if len(s) == 10 else None,
                    lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M:%S") if len(s) >= 19 else None,
                ):
                    try:
                        ts = fmt_try(ts_str)
                        if ts is not None:
                            break
                    except (ValueError, TypeError):
                        continue
            # ⚠️ P0-3 治本(2026-07-19 修复批3)· naive ts 按源分流 tz 语义
            # (src/core/news_source_tz 单一真相 · 与 fetch 链 intel_jobs 共享映射):
            # ths = akshare fromtimestamp 机器本地墙钟(迁本地后 UTC+10=北京+2h)→ astimezone 北京;
            # cls/em = 北京墙钟 → replace(旧行为)。MCP 链无 futu(NEW-3 · fetch 链才有)。
            # 旧版一刀切 replace(tzinfo=_CN_TZ) 致 ths 回退源时戳超前 +2h(07-17 r3 哨兵险跳轮)。
            if ts is not None and ts.tzinfo is None:
                ts = normalize_news_naive_ts(used_source, ts, _CN_TZ)
            if ts is None or ts < cutoff_ts:
                continue
            # DEC-129 · 列名归一:cls/ths/futu='内容' · em='摘要'
            # ⚠️ DEC-173 A4 · 新浪 7x24 **没有标题列**(只有 时间/内容)。标题为空会让它
            #   ① 卡在跨源去重之外(空串永不命中 seen)② 在卡面上显示成空行。
            #   取正文前 60 字当显示标题 —— 既可读,又让「同一条新闻多家转发」真能被去掉。
            title = str(rec.get("标题") or "")
            content = str(rec.get("内容") or rec.get("摘要") or "")
            if not title and content:
                title = content[:60].strip()
            matched = _match_keywords(keywords, title, content)
            if keywords and not matched:
                continue
            if title and title in _seen_titles:
                continue  # DEC-173 · 跨源同标题去重(同一条新闻四家转发 ≠ 四条)
            _seen_titles.add(title)
            out.append(
                {
                    "timestamp": ts.isoformat(),
                    "title": title[:200],
                    "content": content[:500],
                    "matched_keywords": matched,
                    "news_source": used_source,
                }
            )
        # 🔴 DEC-230 §6.23 · 库存档腿:补上现拉接口看不到的更早时段(见 `_telegraph_archive`)
        try:
            archived = _telegraph_archive(keywords, hours, limit)
        except Exception as e:  # noqa: BLE001 · 存档腿失败不拖垮现拉结果 · 如实进 unavailable
            src_errors.append(f"pg_archive:{type(e).__name__}")
            archived = []
        else:
            covered.append("pg_archive")
        for row in archived:
            if row["title"] and row["title"] in _seen_titles:
                continue
            _seen_titles.add(row["title"])
            out.append(row)
        # DEC-154:按时间 DESC 截断 top-N(财联社快讯无界流 · 防灌爆主上下文)
        out.sort(key=lambda x: x["timestamp"], reverse=True)
        out = out[: max(1, min(int(limit), 200))]
        # ⚠️⚠️ DEC-173 批2 · ISSUE-14 修法③ · **「读到空」≠「事实为空」**
        #
        # 2026-08-04 那次错误决策的**直接机制**:本工具返 `[]`,我把这个空读成
        # 「该事件不存在」,写进决策档案还标了 8/10 置信度 —— 而真相是路透 18:11 已发独家,
        # 只是财联社没转。空集在语义上从来就有两种,工具却只给了一种表示:
        #   `no_match_in_covered_sources`(覆盖内确实没有)vs `source_unavailable`(压根没查到)。
        # 治法:空结果 / 覆盖不全时**追加一条显式诊断记录**(而不是改返回类型让 8 处调用方
        # 一起断),`is_diagnostic=True` 机器可辨,标题一眼可读。**禁止调用方把它当新闻条**,
        # 也**禁止**把空集当 negative evidence。
        if not out or src_errors:
            kind = (
                "source_unavailable"
                if (not out and src_errors)
                else ("no_match_in_covered_sources" if not out else "partial_coverage")
            )
            out.append(
                {
                    "is_diagnostic": True,
                    "result_kind": kind,
                    "covered_sources": covered,
                    "unavailable_sources": src_errors,
                    "retired_sources": retired,
                    "timestamp": now_cn().isoformat(),
                    "title": "【查询诊断 · 非新闻】读到空 ≠ 事实为空",
                    "content": (
                        f"本次覆盖信源={covered};未覆盖/失败={src_errors or '无'}。"
                        "本工具覆盖 = 中文快讯聚合源(ths/em · cls 已判死下线)+ 两个外媒转发面(futu/sina)"
                        "+ **两个外媒原文源**(bloomberg 彭博 RSS / reuters 路透 news-sitemap · DEC-173 A4 补做);"
                        "**仍不含**彭博终端 BFW 实时线、路透正文(只有标题)、格隆汇 7x24"
                        "(需执行 JS 取 SSR 载荷 = 爬站 · 登记不接 —— 理由见 DEC-173 §12.6)。"
                        "外媒独家仍可能延迟转发或不转发(2026-08-04 路透光模块禁令实测:六关键词查 36 小时返 0 条,"
                        "而彭博 18:11 已转、格隆汇 18:48 出中文电报)。**缺口收窄了,没有消失。**"
                        "⚠️ **禁止把本次空/少结果当作「事件不存在」的证据**;"
                        "「传闻为假」类判定置信度上限 6/10,且必须显式列出未覆盖信源清单。"
                    ),
                    "matched_keywords": [],
                    "news_source": "diagnostic",
                }
            )
        return out

    logger.info(
        "DEC-056 · register_dec056_tools 注册完成 · 5 工具(consensus_eps / research_reports / pdf / realtime_quote_extended / cls_telegraph)"
    )


__all__ = ["register_dec056_tools"]
