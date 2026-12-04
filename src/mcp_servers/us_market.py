"""us-market-mcp · 美股 MCP Server(A-7 阶段 4 · DEC-013 · D 任务 C 宽口 · DEC-230 日线改 iFinD)

3 业务工具(+ health_ping):

- get_us_stock_daily(ticker, period) · iFinD `ths_hq` 前复权(DEC-230 · 取代 yfinance + 新浪应急)
- get_sec_filings(ticker, filing_type) · SEC EDGAR submissions API 直连(requests + UA · 官方一手源,iFinD 无替代)
- search_us_peers(a_code) · ⭐ D 任务 C 宽口真实装(cross-mapping/INDEX.md 9 大行业映射)

数据源:
- iFinD 行情池(DEC-230 单源)· 个股交易所后缀逐个试(纳斯达克 .O / 纽交所 .N / NYSE Arca .P / 美交所 .A · 进程内缓存)
  · 指数别名 `^GSPC`/`SPX` → `SPX.GI` 等(2026-09-17 真调六个指数全有数)
- SEC EDGAR submissions API(data.sec.gov · requests 直调 + UA)
  ⚠️ DEC-129(2026-06-13)· 原 sec-edgar-api 1.1.0 与 pyrate-limiter 4.x 不兼容
  (Limiter.__init__ raise_when_fail 参数已移除 · TypeError)· 绕开该包直调官方 API(同一 endpoint)
- 跨市场映射 · D 任务 C 宽口真实装 · parse knowledge-base/cross-mapping/INDEX.md
"""

from __future__ import annotations

import datetime as _dt
import os
import re
import time
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from src.core.exceptions import DataSourceError
from src.core.logging import get_logger
from src.mcp_servers._code_param import Code
from src.mcp_shared import make_mcp_server, wrap_data_source_error

logger = get_logger("mcp")

# 项目根 · 用于定位 knowledge-base/cross-mapping/INDEX.md
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_CROSS_MAPPING_FILE = _PROJECT_ROOT / "knowledge-base" / "cross-mapping" / "INDEX.md"

# 缓存 parsed 映射(模块级 · 每次 server start 加载一次)
_MAPPING_CACHE: dict[str, list[dict[str, str]]] | None = None
_INDUSTRY_CACHE: dict[str, str] | None = None  # code → 行业名


_VALID_PERIODS = ("1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max")
_VALID_FILING_TYPES = ("10-K", "10-Q", "8-K", "4", "S-1", "DEF 14A")

# period → 截尾 bar 数(交易日近似 · ytd/max 特判)
_PERIOD_BARS = {
    "1d": 1,
    "5d": 5,
    "1mo": 22,
    "3mo": 66,
    "6mo": 132,
    "1y": 252,
    "2y": 504,
    "5y": 1260,
    "10y": 2520,
}

#: 指数别名 → iFinD(yfinance 写法与裸名都认 · skill 里两种写法都有)
_US_INDEX_THS = {
    "^GSPC": "SPX.GI",
    "SPX": "SPX.GI",
    "^IXIC": "IXIC.GI",
    "IXIC": "IXIC.GI",
    "^NDX": "NDX.GI",
    "NDX": "NDX.GI",
    "^DJI": "DJI.GI",
    "DJI": "DJI.GI",
    "^SOX": "SOX.GI",
    "SOX": "SOX.GI",
    "^VIX": "VIX.GI",
    "VIX": "VIX.GI",
}
_US_SUFFIXES = (".O", ".N", ".P", ".A")
_US_THS_CACHE: dict[str, str] = {}
_US_HQ_FIELDS = "open,high,low,close,volume,changeRatio"
#: 前复权(与旧 yfinance `auto_adjust=True` 同义 · 最新一根 = 实际成交价 · 拆股不出断崖)
_US_HQ_ADJUST = {"CPS": "2"}


def us_ths_candidates(ticker: str) -> list[str]:
    """ticker → 依次尝试的 iFinD 代码(纯函数)· 已带后缀先按原样试(`BRK.A` 也会先试一次原样)."""
    t = ticker.strip().upper()
    if t in _US_INDEX_THS:
        return [_US_INDEX_THS[t]]
    if t in _US_THS_CACHE:
        return [_US_THS_CACHE[t]]
    head = [t] if t.endswith((*_US_SUFFIXES, ".GI")) else []
    return head + [f"{t}{sfx}" for sfx in _US_SUFFIXES]


def us_period_start(period: str, today: _dt.date) -> _dt.date:
    """period → 取数起点(纯函数 · 按交易日折日历日多留 10 天,取回后再按 bar 数截尾)."""
    if period == "max":
        return _dt.date(1970, 1, 1)
    if period == "ytd":
        return _dt.date(today.year, 1, 1)
    return today - _dt.timedelta(days=_PERIOD_BARS[period] * 7 // 5 + 10)


#: 行情池烧穿时美股指数的 tushare `index_global` 映射 · `proxy` 非空 = 拿另一个指数代(如实标)
#: 10-15 夜真调:`index_global` 只有 21 个国际指数(SPX / IXIC / DJI / RUT …)· 无纳指100 / 费城半导体;
#: `us_daily` 两次调用后报「1 次/小时」⇒ 个股与 ETF 代理都接不了
#: 🔴 2026-10-16 夜:裸名别名(`SPX` / `IXIC` / `NDX` / `DJI` · 与上面 `_US_INDEX_THS` 同一套认法)原来漏了 ⇒
#: 研判场席位按 description 写 `SPX` 调,拿到假的「无应急源」并据此记 data_gap(innovative_drug_chain 10-15 夜)。
US_INDEX_EMERGENCY: dict[str, tuple[str, str | None]] = {
    "^GSPC": ("SPX", None),
    "^SPX": ("SPX", None),
    "SPX": ("SPX", None),
    "^IXIC": ("IXIC", None),
    "IXIC": ("IXIC", None),
    "^DJI": ("DJI", None),
    "DJI": ("DJI", None),
    "^RUT": ("RUT", None),
    "RUT": ("RUT", None),
    "^NDX": ("IXIC", "纳指综合 IXIC 代纳指100(tushare 无 NDX)"),
    "NDX": ("IXIC", "纳指综合 IXIC 代纳指100(tushare 无 NDX)"),
}
US_EMERGENCY_SOURCE = "tushare_index_global_emergency"
US_ARCHIVE_SOURCE = "tushare_us_daily_archive"
US_ARCHIVE_PROXY: dict[str, tuple[tuple[str, ...], str]] = {
    "^SOX": (
        ("SOXX", "SMH"),
        "费城半导体指数无落档 · 用半导体 ETF(SOXX · 缺则 SMH)代 · 看涨跌方向与幅度,不是指数点位",
    ),
    "SOX": (
        ("SOXX", "SMH"),
        "费城半导体指数无落档 · 用半导体 ETF(SOXX · 缺则 SMH)代 · 看涨跌方向与幅度,不是指数点位",
    ),
    "^VIX": (
        ("VIXY",),
        "VIX 无落档 · 用短期 VIX 期货 ETF(VIXY)代 · 只看方向,点位与 VIX 不可比(期货展期有损耗)",
    ),
    "VIX": (
        ("VIXY",),
        "VIX 无落档 · 用短期 VIX 期货 ETF(VIXY)代 · 只看方向,点位与 VIX 不可比(期货展期有损耗)",
    ),
}


def us_daily_emergency(ticker: str, start: str, end: str, period: str) -> list[dict[str, Any]]:
    """iFinD 行情池烧穿时的美股日线:指数走 `index_global`(`us_index_daily_emergency`),个股 / ETF 读落档.

    落档里没有 ⇒ 如实抛(说清落档覆盖到哪天 · 不猜)。
    """
    t = ticker.strip().upper()
    if t in US_INDEX_EMERGENCY:
        return us_index_daily_emergency(ticker, start, end, period)
    from src.db.pool import db_session
    from src.db.us_daily_archive import coverage, read_bars

    proxy_codes, proxy_note = US_ARCHIVE_PROXY.get(t, ((), None))
    cands = list(proxy_codes) or list(dict.fromkeys([t, t.replace("-", "."), t.replace(".", "-")]))
    with db_session() as conn:
        hit, rows = read_bars(
            conn, cands, _dt.date.fromisoformat(start), _dt.date.fromisoformat(end)
        )
        cov = coverage(conn) if not rows else {}
    if not rows:
        etf_note = (
            " · 🔴 供应商 tushare `us_daily` 自 2026-11-04 起整类不再提供 ETF(按日 / 按代码都 0 行 · 台账 #1223 · 2026-11-16 真调),"
            "SOXX / SMH / VIXY 代用读数在 iFinD 恢复前取不到,别当「还没落到」等"
            if proxy_codes
            else ""
        )
        raise DataSourceError(
            component="mcp/us-market",
            operation="get_us_stock_daily",
            root_cause=(
                f"iFinD 行情池本周烧穿(-4302)· {ticker!r} 落档里没有(试过 {cands} · 落档覆盖 "
                f"{cov.get('d0')} ~ {cov.get('d1')} · 拉全 {cov.get('days_complete')} 天 · 每 61 分钟翻一页)"
                f" · 周一 00:00 重置后恢复 iFinD{etf_note}"
            ),
        )
    # 🔴 2026-11-16(台账 #1223):ETF 代用的最新一行早于请求窗末端 > 5 天 ⇒ 供应商不再给 ETF 之后的「旧档」,必须说清,别让旧档冒充昨夜读数
    if proxy_note:
        last_d = rows[-1]["trade_date"]
        end_d = _dt.date.fromisoformat(end)
        if (end_d - last_d).days > 5:
            proxy_note = (
                f"{proxy_note} · ⚠️ 落档里 {hit} 最新只到 {last_d.isoformat()}(距 {end_d.isoformat()} 已 {(end_d - last_d).days} 天)"
                "· 供应商 tushare us_daily 自 2026-11-04 起不再提供 ETF ⇒ 这是旧档,不是昨夜读数"
            )
    bars = [
        {
            "date": r["trade_date"].isoformat(),
            "ticker": t,
            "ths_code": hit,
            "open": r.get("open"),
            "high": r.get("high"),
            "low": r.get("low"),
            "close": r.get("close"),
            "volume": r.get("vol"),
            "pct_change": r.get("pct_change"),
            "adjust": "不复权",
            "data_source": US_ARCHIVE_SOURCE,
            **({"proxy": proxy_note} if proxy_note else {}),
        }
        for r in rows
    ]
    if period not in ("ytd", "max"):
        bars = bars[-_PERIOD_BARS[period] :]
    return bars


def us_index_daily_emergency(
    ticker: str, start: str, end: str, period: str
) -> list[dict[str, Any]]:
    """iFinD 行情池烧穿时的美股**指数**日线(tushare `index_global` · 不复权 = 指数本无复权)· 个股 / 未映射指数如实抛."""
    t = ticker.strip().upper()
    hit = US_INDEX_EMERGENCY.get(t)
    if hit is None:
        raise DataSourceError(
            component="mcp/us-market",
            operation="get_us_stock_daily",
            root_cause=(
                f"iFinD 行情池本周烧穿(-4302)· {ticker!r} 无应急源(tushare us_daily 限 1 次/小时 · "
                f"index_global 只收 {sorted({v[0] for v in US_INDEX_EMERGENCY.values()})})· 周一 00:00 重置后恢复"
            ),
        )
    ts_code, proxy = hit
    from src.fetch.tushare_backup import _pro

    df = _pro().index_global(
        ts_code=ts_code, start_date=start.replace("-", ""), end_date=end.replace("-", "")
    )
    rows = (
        sorted(df.to_dict("records"), key=lambda r: str(r.get("trade_date")))
        if df is not None
        else []
    )
    bars = [
        {
            "date": f"{str(r['trade_date'])[:4]}-{str(r['trade_date'])[4:6]}-{str(r['trade_date'])[6:8]}",
            "ticker": t,
            "ths_code": ts_code,
            "open": r.get("open"),
            "high": r.get("high"),
            "low": r.get("low"),
            "close": r.get("close"),
            "volume": r.get("vol"),
            "pct_change": r.get("pct_chg"),
            "adjust": "指数不复权",
            "data_source": US_EMERGENCY_SOURCE,
            **({"proxy": proxy} if proxy else {}),
        }
        for r in rows
        if r.get("close") is not None
    ]
    if period not in ("ytd", "max"):
        bars = bars[-_PERIOD_BARS[period] :]
    return bars


def ifind_us_daily(ticker: str, period: str) -> list[dict[str, Any]]:
    """美股 / 美股指数日线(iFinD 前复权)· iFinD 不认该 ticker ⇒ DataSourceError.

    iFinD 行情池烧穿(-4302)⇒ `us_daily_emergency`:指数走 tushare `index_global`,个股 / ETF 读落档 `us_daily_archive`
    (行带 `data_source` / `proxy` · 不复权);落档里没有如实抛。
    """
    from src.core.time_utils import today_cn
    from src.fetch.ifind_http import IfindAPIError, ths_hq
    from src.fetch.quote_emergency import is_burned, is_quota_burned_error, mark_burned

    today = today_cn()
    start = us_period_start(period, today).isoformat()
    if is_burned():
        return us_daily_emergency(ticker, start, today.isoformat(), period)
    tried: list[str] = []
    for ths in us_ths_candidates(ticker):
        try:
            rows = ths_hq(
                [ths], _US_HQ_FIELDS, start, today.isoformat(), functionpara=_US_HQ_ADJUST
            )
        except IfindAPIError as e:
            if is_quota_burned_error(e):
                mark_burned()
                return us_daily_emergency(ticker, start, today.isoformat(), period)
            if e.errorcode in (-4210, -4001):
                tried.append(f"{ths}({e.errorcode})")
                continue
            raise
        bars = [r for r in rows if r.get("close") is not None]
        if not ths.endswith(".GI"):
            _US_THS_CACHE[ticker.strip().upper()] = ths
        if period not in ("ytd", "max"):
            bars = bars[-_PERIOD_BARS[period] :]
        return [
            {
                "date": str(r.get("time") or "")[:10],
                "ticker": ticker.strip().upper(),
                "ths_code": ths,
                "open": r.get("open"),
                "high": r.get("high"),
                "low": r.get("low"),
                "close": r.get("close"),
                "volume": r.get("volume"),
                "pct_change": r.get("changeRatio"),
                "adjust": "前复权",
                "data_source": "ifind",
            }
            for r in bars
        ]
    raise DataSourceError(
        component="mcp/us-market",
        operation="get_us_stock_daily",
        root_cause=f"iFinD 不认 ticker {ticker!r} · 试过 {tried}",
    )


# SEC EDGAR User-Agent · SEC fair-access 要求含真实联系邮箱(占位易被 SEC 限频/封)。
# ⚠️ P2-5 治本(历史负面自检 2026-06-25):生产真实邮箱经 env SEC_EDGAR_USER_AGENT 注入 ·
#    由 MCP 配置生成器 sync_mcp_config_msix.py 从 keyring(sec_edgar_user_agent)取 · 注入 us-market
#    server env(不硬编码进 git · PII 留 Windows 凭据)· env 缺则回落下方占位(防 PII 入库)。
_SEC_USER_AGENT = os.environ.get("SEC_EDGAR_USER_AGENT", "china-invest contact@example.com")

# ⚠️ C6 治本(DEC-117 · 2026-06-05)· SEC ticker→CIK 映射缓存(治"限频器自伤")
# 真因:原 _ticker_to_cik 每次 get_sec_filings 重下 ~10MB www.sec.gov/files/company_tickers.json ·
#   无缓存无限频 → 反复 hammer SEC 静态文件 → 被 SEC 限/封 → 连累 data.sec.gov 正常调用(自伤)。
# 治本:全量映射进程级缓存 · 1 天 TTL(近静态)· fetch 失败回落 stale 旧缓存(红线 9 不静默)。
_SEC_CIK_MAP: dict[str, str] = {}
_SEC_CIK_MAP_FETCHED_AT = 0.0
_SEC_CIK_MAP_TTL_S = 86400.0


def _load_sec_cik_map() -> dict[str, str]:
    """加载 + 缓存 SEC ticker→CIK 全量映射(C6 治本)· 1 天 TTL · fetch 失败回落 stale 缓存。"""
    global _SEC_CIK_MAP_FETCHED_AT
    now = time.time()
    if _SEC_CIK_MAP and (now - _SEC_CIK_MAP_FETCHED_AT) < _SEC_CIK_MAP_TTL_S:
        return _SEC_CIK_MAP
    import requests

    try:
        resp = requests.get(
            "https://www.sec.gov/files/company_tickers.json",
            headers={"User-Agent": _SEC_USER_AGENT},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        if _SEC_CIK_MAP:  # 刷新失败但有旧缓存 → 用 stale(红线 9 不静默 · 仅 warn)
            logger.warning(
                f"us-market · SEC CIK 映射刷新失败 · 用 stale 缓存 · {type(e).__name__}: {e}"
            )
            return _SEC_CIK_MAP
        raise DataSourceError(
            component="mcp/us-market",
            operation="load_sec_cik_map",
            root_cause=f"SEC ticker.json fetch failed: {type(e).__name__}: {e}",
        ) from e
    new_map = {
        str(row.get("ticker", "")).upper(): str(row["cik_str"]).zfill(10)
        for row in data.values()
        if row.get("ticker")
    }
    _SEC_CIK_MAP.clear()
    _SEC_CIK_MAP.update(new_map)
    _SEC_CIK_MAP_FETCHED_AT = now
    logger.info(f"us-market · SEC CIK 映射已缓存 · {len(_SEC_CIK_MAP)} tickers(1 天 TTL)")
    return _SEC_CIK_MAP


def register_us_market_tools(server: FastMCP) -> None:

    @server.tool(
        name="get_us_stock_daily",
        description=(
            "美股 / 美股指数日线(iFinD · DEC-230 单源 · 前复权)。"
            " ticker 美股代码(`AAPL` / `TSM` / `BRK.B` / `SPY` · 交易所后缀自动试)或指数"
            "(`^GSPC`/`SPX` 标普500 · `^IXIC` 纳指综指 · `^NDX` 纳指100 · `^DJI` 道指 · `^SOX` 费城半导体 · `^VIX`)。"
            " period ∈ {'1d','5d','1mo','3mo','6mo','1y','2y','5y','10y','ytd','max'}(按交易日截尾)。"
            " 返回 list[dict] · 字段 date / ticker / ths_code / open / high / low / close / volume / pct_change(%)/"
            " adjust='前复权' / data_source='ifind'(无分红拆股明细列)。iFinD 不认的 ticker 报错。"
            " 🔴 iFinD 行情池周配额烧穿(-4302)期间:只有指数走 tushare `index_global`(`SPX` / `IXIC` / `DJI` / `RUT`"
            " · `NDX` 用纳指综合 IXIC 代、行带 `proxy` · data_source='tushare_index_global_emergency' · 不复权)·"
            " 个股 / ETF 读美股日线落档(tushare `us_daily` 每 61 分钟翻一页落 PG · data_source='tushare_us_daily_archive' · 不复权 ·"
            " 只到最近一个已落档的美国交易日)· `SOX` / `VIX` 用 ETF 代(SOXX 或 SMH / VIXY · 行带 `proxy` 说明怎么读)·"
            " 落档里没有的 ticker 如实报错并印落档覆盖(读数记 data_gap · 周一 00:00 重置后恢复 iFinD)。"
        ),
    )
    @wrap_data_source_error(component="mcp/us-market", operation="get_us_stock_daily")
    def get_us_stock_daily(ticker: str, period: str = "3mo") -> list[dict[str, Any]]:
        if not ticker or not ticker.strip():
            raise DataSourceError(
                component="mcp/us-market",
                operation="get_us_stock_daily",
                root_cause="ticker 不能为空",
            )
        if period not in _VALID_PERIODS:
            raise DataSourceError(
                component="mcp/us-market",
                operation="get_us_stock_daily",
                root_cause=f"period '{period}' 非法 · 期望 {list(_VALID_PERIODS)}",
            )
        return ifind_us_daily(ticker, period)

    @server.tool(
        name="get_sec_filings",
        description=(
            "SEC EDGAR 公告查询 · sec-edgar-api。"
            " ticker 美股代码 · filing_type ∈ {'10-K','10-Q','8-K','4','S-1','DEF 14A'}。"
            " 返回最近 limit(默认 20 · 上限 100)条 · 字段 form / filing_date / accession / primary_doc。"
            " 注:SEC 强制 User-Agent 含真实联系邮箱 · 经 env SEC_EDGAR_USER_AGENT 注入(生成器从 keyring 取 · P2-5)· 缺则占位。"
        ),
    )
    @wrap_data_source_error(component="mcp/us-market", operation="get_sec_filings")
    def get_sec_filings(
        ticker: str, filing_type: str = "10-K", limit: int = 20
    ) -> list[dict[str, Any]]:
        if not ticker or not ticker.strip():
            raise DataSourceError(
                component="mcp/us-market",
                operation="get_sec_filings",
                root_cause="ticker 不能为空",
            )
        if filing_type not in _VALID_FILING_TYPES:
            raise DataSourceError(
                component="mcp/us-market",
                operation="get_sec_filings",
                root_cause=f"filing_type '{filing_type}' 非法 · 期望 {list(_VALID_FILING_TYPES)}",
            )
        limit = max(1, min(int(limit), 100))
        try:
            import requests

            cik = _ticker_to_cik(ticker.strip().upper())
            resp = requests.get(
                f"https://data.sec.gov/submissions/CIK{cik}.json",
                headers={"User-Agent": _SEC_USER_AGENT},
                timeout=15,
            )
            resp.raise_for_status()
            tickers_data = resp.json()
        except DataSourceError:
            raise
        except Exception as e:
            raise DataSourceError(
                component="mcp/us-market",
                operation="get_sec_filings",
                root_cause=f"SEC EDGAR {type(e).__name__}: {e}",
            ) from e

        recent = tickers_data.get("filings", {}).get("recent", {}) if tickers_data else {}
        forms = recent.get("form", []) if recent else []
        dates = recent.get("filingDate", [])
        acc_nums = recent.get("accessionNumber", [])
        prim_docs = recent.get("primaryDocument", [])

        out: list[dict[str, Any]] = []
        for i, form in enumerate(forms):
            if form != filing_type:
                continue
            out.append(
                {
                    "ticker": ticker.strip().upper(),
                    "form": form,
                    "filing_date": dates[i] if i < len(dates) else "",
                    "accession": acc_nums[i] if i < len(acc_nums) else "",
                    "primary_doc": prim_docs[i] if i < len(prim_docs) else "",
                }
            )
            if len(out) >= limit:
                break
        return out

    @server.tool(
        name="search_us_peers",
        description=(
            "A 股 → 全球同业映射(美股 ADR / 港股 / 全球同业)。"
            " D 任务 C 宽口真实装 · parse knowledge-base/cross-mapping/INDEX.md 9 大行业表。"
            " 输入 A 股 6 位 code · 返 list[dict] 含 industry / hk / us / global 同业清单 + 对照维度。"
            " 0 命中返 [] + log info(可能 A 股不在 9 大行业 · 或映射表待 Phase D 补)。"
        ),
    )
    @wrap_data_source_error(component="mcp/us-market", operation="search_us_peers")
    def search_us_peers(a_code: Code) -> list[dict[str, Any]]:
        # ⚠️ D 任务 C 宽口真实装 · 跟 push_rules.yaml 13 处 D8.2 引用对齐
        # 数据源:knowledge-base/cross-mapping/INDEX.md(R32 v7.1 钦定)
        # 9 大行业:白酒 / 消费电子 / 新能源车 / 半导体 / 生物科技 / 平台科技 / 银行保险 / 地产 / 钢铁有色
        if not a_code or not a_code.strip():
            raise DataSourceError(
                component="mcp/us-market",
                operation="search_us_peers",
                root_cause="a_code 不能为空",
            )

        # extract 6-digit raw code
        raw = re.sub(r"\D", "", a_code.strip())
        if len(raw) != 6:
            m = re.search(r"(\d{6})", a_code)
            if not m:
                raise DataSourceError(
                    component="mcp/us-market",
                    operation="search_us_peers",
                    root_cause=f"a_code '{a_code}' 无法提取 6 位股票代码",
                )
            raw = m.group(1)

        mapping = _load_cross_mapping()
        rows = mapping.get(raw, [])
        if not rows:
            logger.info(
                f"search_us_peers · a_code={a_code}(raw={raw}) · "
                f"未在 cross-mapping/INDEX.md 9 大行业映射表中 · 返 []"
            )
            return []

        # 加 industry 字段方便 LLM 用
        industry = (_INDUSTRY_CACHE or {}).get(raw, "")
        out = []
        for r in rows:
            out.append(
                {
                    "a_code": raw,
                    "industry": industry,
                    "hk": r.get("hk", ""),
                    "us": r.get("us", ""),
                    "global": r.get("global", ""),
                    "compare_dims": r.get("compare_dims", "P/E / ROE / Operating Margin / 增长率"),
                }
            )
        return out

    logger.info(f"us-market-mcp built · 3 业务工具 + health_ping(server={server.name})")


def build_us_market_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_us_market_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="us-market-mcp",
        instructions=(
            "美股辅助 MCP · 美股日线 / SEC 公告 / 跨市场对照。"
            " 美股日线 = iFinD 前复权(DEC-230)· SEC 公告 = SEC EDGAR 官方 · 跨市场映射阶段 C 完成。"
            " 错误返回 ToolError 含三字段 [component] operation → root_cause(DEC-008)。"
        ),
    )
    register_us_market_tools(server)
    return server


def _load_cross_mapping() -> dict[str, list[dict[str, str]]]:
    """parse knowledge-base/cross-mapping/INDEX.md 9 大行业表 · 模块级缓存

    返回 {a_code (6 digit): [{hk, us, global, compare_dims}]}
    每个 a_code 通常 1 个映射(按行业分)
    """
    global _MAPPING_CACHE, _INDUSTRY_CACHE
    if _MAPPING_CACHE is not None and _INDUSTRY_CACHE is not None:
        return _MAPPING_CACHE

    mapping: dict[str, list[dict[str, str]]] = {}
    industry_map: dict[str, str] = {}

    if not _CROSS_MAPPING_FILE.exists():
        logger.warning(
            f"_load_cross_mapping · cross-mapping/INDEX.md 文件不存在 · "
            f"path={_CROSS_MAPPING_FILE} · 返空 mapping"
        )
        _MAPPING_CACHE = mapping
        _INDUSTRY_CACHE = industry_map
        return mapping

    text = _CROSS_MAPPING_FILE.read_text(encoding="utf-8")

    # parse 行业 sections (### N. 行业名)
    # 每段:### 数字. 行业名 \n ... \n | 表头 | ... | \n |---|...|---| \n | 行 | ... | 行 | ...
    section_pattern = re.compile(r"^###\s+\d+\.\s+(.+?)\s*$", re.MULTILINE)
    sections = list(section_pattern.finditer(text))
    for i, m in enumerate(sections):
        industry_raw = m.group(1).strip()
        # 去掉 "(...)" 备注
        industry = re.sub(r"\s*[\(（].*?[\)）]\s*", "", industry_raw).strip()
        sec_start = m.end()
        sec_end = sections[i + 1].start() if i + 1 < len(sections) else len(text)
        sec_text = text[sec_start:sec_end]

        # parse 表格行 · 跳 header + 分隔线
        table_rows: list[list[str]] = []
        for line in sec_text.split("\n"):
            line = line.strip()
            if not line.startswith("|") or "---" in line:
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            # header 是 A 股 | HK | US 等 · 第一格是 'A 股' 跳过
            if cells and cells[0] in ("A 股", "A股"):
                continue
            table_rows.append(cells)

        for row in table_rows:
            if len(row) < 2:
                continue
            a_cell = row[0]
            mc = re.match(r"^(\d{6})\s+(.+)$", a_cell)
            if not mc:
                continue  # 跳 "/" 行(港股或美股独有 · 没 A 股对应)
            a_code = mc.group(1)
            hk = row[1] if len(row) > 1 else ""
            us = row[2] if len(row) > 2 else ""
            global_peer = row[3] if len(row) > 3 else ""

            # 跳全 / 行
            if hk == "/" and us == "/" and global_peer == "/":
                continue

            mapping.setdefault(a_code, []).append(
                {
                    "hk": hk if hk != "/" else "",
                    "us": us if us != "/" else "",
                    "global": global_peer if global_peer != "/" else "",
                    "compare_dims": "P/E / ROE / Operating Margin / 增长率 / 品牌力(D13 Moat)",
                }
            )
            industry_map[a_code] = industry

    _MAPPING_CACHE = mapping
    _INDUSTRY_CACHE = industry_map
    logger.info(
        f"_load_cross_mapping · loaded {len(mapping)} A 股映射 · "
        f"{len(set(industry_map.values()))} 个行业 · path={_CROSS_MAPPING_FILE.name}"
    )
    return mapping


def _ticker_to_cik(ticker: str) -> str:
    """ticker → CIK · 走缓存映射(C6 治本 · 不再每次重下 ~10MB ticker.json)。"""
    cik = _load_sec_cik_map().get(ticker.upper())
    if cik:
        return cik
    raise DataSourceError(
        component="mcp/us-market",
        operation="ticker_to_cik",
        root_cause=f"ticker '{ticker}' 在 SEC ticker.json 中未找到",
    )


__all__ = ["register_us_market_tools", "build_us_market_server"]
