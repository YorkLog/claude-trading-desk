"""ETF / 股指期权逐合约日频落库(B4-6 · 2026-09-08 · 推翻 `pending_work #398` 的「优先级低」)

🪦 2026-11-16:作业 `fetch_option_chain_daily`(每交易日 19:40 · 零读方 · 2026-10-14 停用满回滚期)与回补脚本
`scripts/backfill_option_chain_daily.py` 已删(台账 #1210);尾巴 `build_option_rows` / `upsert_option_rows`(连同只给它们用的
`_d` / `_underlying_from_opt_code` / `EXCHANGES` / `_PG_COLS`)用户 2026-11-16 确认后也删了。本文件只留**取数 helper**:
`fetch_sse_option_risk`(退役期权 MCP `_retired/options_market.py` 与单测还在用)· `_sse_greeks`(现无生产调用方 · 单测钉着)·
表 `option_contract_daily` 与历史行留着。

## 为什么推翻 `#398`

`#398` 的判据是「账户边界(全现金 · 无期权通道)下优先级低」——
**那个判据把「交易期权」和「读期权」当成了同一件事**。我们不需要交易期权;
我们需要**读**它,因为期权链是**门槛极高 ∧ 披露完整**的知情人通道之一
(§5.5.4 通道排序:三条同时满足的只有大宗交易和它)。

而零落库的代价是结构性的:**IV 分位 / PCR 历史 / 偏度全都需要历史窗** ——
没有历史,两份 skill 只能写「无历史面 · 现值即口径」,
也就是**每一天都只能说「今天 IV 是 0.23」,永远说不出「这是近一年的第 92 百分位」**。

## 三源合成一行(缺的写 NULL,不写 0)

| 源 | 给什么 | 覆盖 |
|---|---|---|
| tushare `opt_basic` | `call_put` / 行权价 / 到期日 / `opt_code`(标的) | SSE + SZSE |
| tushare `opt_daily` | 价 / 量 / **持仓量 `oi`**(PCR 的分子分母) | SSE + SZSE |
| akshare `option_risk_indicator_sse` | Delta/Gamma/Theta/Vega/Rho/**IV** | **仅上交所** |

⚠️ **深交所合约(159919 / 159915 等)Greeks 与 IV 为 NULL 是已知覆盖边界,不是缺数据** ——
上交所官方那个口只发上交所自己的。读方按 NULL 处理,不要当成「这些合约没有波动率」。

## 篮子罩住哪些持仓(§5.5.2)

科创50 → XXXXXX · 创业板 → XXXXXX / XXXXXX · 沪深300 → XXXXXX。
⇒ 四个篮子覆盖全部现有持仓,这不是一个「与我们无关的市场」。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")


def _f(v: Any) -> float | None:
    if v is None or v == "" or (isinstance(v, float) and v != v):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


#: 上交所期权风险指标(Delta/Gamma/Theta/Vega/Rho/IV)官方查询口 · akshare `option_risk_indicator_sse` 同源
SSE_OPTION_RISK_URL = "http://query.sse.com.cn/commonQuery.do"
SSE_OPTION_RISK_SQLID = "SSE_ZQPZ_YSP_GGQQZSXT_YSHQ_QQFXZB_DATE_L"
SSE_OPTION_RISK_FIELDS: tuple[str, ...] = (
    "TRADE_DATE",
    "SECURITY_ID",
    "CONTRACT_ID",
    "CONTRACT_SYMBOL",
    "DELTA_VALUE",
    "THETA_VALUE",
    "GAMMA_VALUE",
    "VEGA_VALUE",
    "RHO_VALUE",
    "IMPLC_VOLATLTY",
)


def fetch_sse_option_risk(date_yyyymmdd: str, *, timeout_s: float = 20.0) -> list[dict[str, Any]]:
    """上交所期权风险指标(逐合约 · 官方口)· 返 list[dict](键 = `SSE_OPTION_RISK_FIELDS`)· 当日未发布 ⇒ [].

    2026-09-23 起不经 akshare:它的 `temp_df[[...十列...]]` 在**空结果**(当日未发布 · 19:40 前常见)上抛
    `KeyError: None of [Index([...])]`,把「还没出」说成「接口坏了」(09-22 20:07 MCP 探针 / 21:40 期权日表两处报错)。
    这里空就是空,列缺就缺(不猜);网络 / 非 JSON 照抛给调用方。
    """
    import requests

    params = {
        "isPagination": "false",
        "trade_date": str(date_yyyymmdd),
        "sqlId": SSE_OPTION_RISK_SQLID,
        "contractSymbol": "",
    }
    headers = {
        "Accept": "*/*",
        "Referer": "http://www.sse.com.cn/",
        "Host": "query.sse.com.cn",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/101.0.4951.67 Safari/537.36"
        ),
    }
    r = requests.get(SSE_OPTION_RISK_URL, params=params, headers=headers, timeout=timeout_s)
    r.raise_for_status()
    payload = r.json()
    rows = payload.get("result") if isinstance(payload, dict) else None
    if not rows:
        return []
    return [
        {k: rec.get(k) for k in SSE_OPTION_RISK_FIELDS} for rec in rows if isinstance(rec, dict)
    ]


def _sse_greeks(on_date: date_type) -> dict[str, dict[str, float | None]]:
    """上交所官方 Greeks + IV(按合约码索引)· 取不到返空 dict(不造 0)· 当日未发布记 INFO 不记 WARNING。"""
    try:
        rows = fetch_sse_option_risk(on_date.strftime("%Y%m%d"))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"option_chain · SSE greeks 取不到 · {type(e).__name__}: {e!s:.120}")
        return {}
    if not rows:
        logger.info(f"option_chain · SSE 风险指标 {on_date} 尚未发布(空结果)· 不是接口坏了")
        return {}
    out: dict[str, dict[str, float | None]] = {}
    for r in rows:
        # 🔴 join 键是 `SECURITY_ID`(`10011255`)**不是** `CONTRACT_ID`(`510050C2609M02650`)——
        #    能与 tushare `ts_code`(`10011255.SH`)对上的是前者。
        #    首版写成 CONTRACT_ID:落库 1,126 行、任务 ok、**IV 全 NULL 且不报错** ——
        #    而 NULL 的读法是「上交所不给 IV」,那是一句假话。
        cid = str(r.get("SECURITY_ID") or "").strip()
        if not cid:
            continue
        out[cid] = {
            "delta": _f(r.get("DELTA_VALUE")),
            "gamma": _f(r.get("GAMMA_VALUE")),
            "theta": _f(r.get("THETA_VALUE")),
            "vega": _f(r.get("VEGA_VALUE")),
            "rho": _f(r.get("RHO_VALUE")),
            "iv": _f(r.get("IMPLC_VOLATLTY")),
        }
    return out
