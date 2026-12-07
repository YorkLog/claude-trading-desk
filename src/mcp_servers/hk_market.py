"""hk-market-mcp · 港股 MCP Server(A-7 阶段 3 · DEC-013 · DEC-230 起 iFinD)

3 业务工具(+ health_ping):

- get_hk_stock_daily(code, start, end) · iFinD `ths_hq`(DEC-230 · 取代东财 stock_hk_hist + 新浪应急)
- get_ah_premium(a_code) · iFinD 问财「a股溢价率」(与 17:00 `ah_premium_daily` 写方同一问法同一解析)
  + `ths_rq` H 股港币现价;问财当日未出(盘前)⇒ 读 PG `ah_premium_daily` 最近一日(同为 iFinD 口径)
- get_southbound_flow(direction, days) · AKShare 东财 hsgt(事实类不换源 · DEC-230 §9 补记 · 用户 2026-09-23 拍板;
  iFinD 南向口 p04275 属基础数据池,不为它花池)

错误处理(DEC-008):
- 全部工具 @wrap_data_source_error 装饰
- DataSourceError → MCPServerError → FastMCP ToolError
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from src.core.exceptions import AKShareError
from src.core.logging import get_logger
from src.fetch.code_normalize import extract_raw_code
from src.mcp_servers._helpers import (
    ak_call,
    df_to_records,
    parse_iso_date,
    safe_float,
    to_iso,
)
from src.mcp_shared import make_mcp_server, wrap_data_source_error

logger = get_logger("mcp")


#: 港股指数(2026-09-17 真调 `HSI.HK` / `HSTECH.HK` 有数 · `HSCEI.HK` 报 -4210 不收)
_HK_INDEX_THS = {"HSI": "HSI.HK", "HSTECH": "HSTECH.HK"}
#: 行情池烧穿时港股指数走 tushare `index_global`(恒生科技在那边叫 `HKTECH` · 2026-10-16 真调两只均有 10-15 收盘)
_HK_INDEX_EMERGENCY = {"HSI": "HSI", "HSTECH": "HKTECH"}


def hk_ths(code: str) -> str:
    """港股码 → iFinD 代码(纯函数)· `00700` / `700` / `0700.HK` → `0700.HK`;五位非零开头(`80737`)原样.

    2026-09-17 真调:`9988.HK` 有数 · `09988.HK` 报 -4210 ⇒ 四位补零,不是五位。指数 `HSI` / `HSTECH` 照收。
    """
    raw = str(code or "").strip().upper().removesuffix(".HK")
    if raw in _HK_INDEX_THS:
        return _HK_INDEX_THS[raw]
    if not raw.isdigit():
        raise AKShareError(
            component="mcp/hk-market",
            operation="hk_ths",
            root_cause=f"港股代码非数字:{code!r}",
        )
    return f"{int(raw):04d}.HK"


_HK_HQ_FIELDS = "open,high,low,close,volume,amount,changeRatio,turnoverRatio"


def hk_daily_emergency(code: str, start: str, end: str) -> list[dict[str, Any]]:
    """iFinD 行情池烧穿时的港股日线 · 指数 HSI / HSTECH 走 `index_global`(其它指数如实抛).

    先试 tushare `hk_daily`(5 位码);10-15 夜实测它两次调用后报「1 次/小时」⇒ 失败 / 空时退 `rt_hk_k`
    **只给今天这一根**(`rt_hk_k` 无日期字段 ⇒ 只在请求区间含今天且今天是工作日时出,行带 `date_basis` 说明)。
    """
    raw = str(code or "").strip().upper().removesuffix(".HK")
    from src.core.time_utils import today_cn
    from src.fetch.tushare_backup import _pro

    if not raw.isdigit():
        # 🔴 2026-10-16 夜:恒指 / 恒生科技在 tushare `index_global` 里有(真调 HSI / HKTECH 10-15 收盘有行)·
        #    原来一律抛「港股指数无应急源」⇒ 研判场席位记了假 data_gap
        ig = _HK_INDEX_EMERGENCY.get(raw)
        if ig is None:
            raise AKShareError(
                component="mcp/hk-market",
                operation="hk_daily_emergency",
                root_cause=f"iFinD 行情池本周烧穿(-4302)· 港股指数 {code!r} 无应急源(只收 HSI / HSTECH)· 周一 00:00 重置后恢复",
            )
        df = _pro().index_global(
            ts_code=ig, start_date=start.replace("-", ""), end_date=end.replace("-", "")
        )
        recs = (
            sorted(df.to_dict("records"), key=lambda r: str(r.get("trade_date")))
            if df is not None and "trade_date" in df
            else []
        )
        return [
            {
                "date": f"{str(r['trade_date'])[:4]}-{str(r['trade_date'])[4:6]}-{str(r['trade_date'])[6:8]}",
                "code": code.strip(),
                "open": r.get("open"),
                "high": r.get("high"),
                "low": r.get("low"),
                "close": r.get("close"),
                "volume": r.get("vol"),
                "amount": None,
                "pct_change": r.get("pct_chg"),
                "turnover": None,
                "data_source": "tushare_index_global_emergency",
            }
            for r in recs
            if r.get("close") is not None
        ]

    ts_code = f"{int(raw):05d}.HK"
    rows: list[dict[str, Any]] = []
    try:
        df = _pro().hk_daily(
            ts_code=ts_code, start_date=start.replace("-", ""), end_date=end.replace("-", "")
        )
        rows = (
            sorted(df.to_dict("records"), key=lambda r: str(r.get("trade_date")))
            if df is not None and "trade_date" in df
            else []
        )
    except Exception as e:  # noqa: BLE001 · 限频 ⇒ 退当日实时
        logger.warning(f"hk_daily_emergency · hk_daily 不可用 ⇒ 退 rt_hk_k 当日 · {e!s:.80}")
    if rows:
        return [
            {
                "date": f"{str(r['trade_date'])[:4]}-{str(r['trade_date'])[4:6]}-{str(r['trade_date'])[6:8]}",
                "code": code.strip(),
                "open": r.get("open"),
                "high": r.get("high"),
                "low": r.get("low"),
                "close": r.get("close"),
                "volume": r.get("vol"),
                "amount": r.get("amount"),
                "pct_change": r.get("pct_chg"),
                "turnover": None,
                "data_source": "tushare_hk_daily_emergency",
            }
            for r in rows
            if r.get("close") is not None
        ]
    today = today_cn()
    if not (start <= today.isoformat() <= end) or today.weekday() >= 5:
        raise AKShareError(
            component="mcp/hk-market",
            operation="hk_daily_emergency",
            root_cause=f"iFinD 行情池本周烧穿 · tushare hk_daily 限 1 次/小时 · 当日实时只给今天({today})· 请求 {start}~{end} 取不到",
        )
    df = _pro().rt_hk_k(ts_code=ts_code)
    recs = df.to_dict("records") if df is not None and len(df) else []
    if not recs or recs[0].get("close") is None:
        return []
    r = recs[0]
    pre = r.get("pre_close")
    return [
        {
            "date": today.isoformat(),
            "code": code.strip(),
            "open": r.get("open"),
            "high": r.get("high"),
            "low": r.get("low"),
            "close": r.get("close"),
            "volume": r.get("vol"),
            "amount": r.get("amount"),
            "pct_change": (float(r["close"]) / float(pre) - 1.0) * 100.0 if pre else None,
            "turnover": None,
            "data_source": "tushare_rt_hk_k_emergency",
            "date_basis": "rt_hk_k 无日期字段 · 按北京今天标 · 港股假日当天可能是上一交易日的数",
        }
    ]


def ifind_hk_daily(code: str, start: str, end: str) -> list[dict[str, Any]]:
    """港股日线(iFinD `ths_hq` · 成交量为股 · 成交额港币 · 2026-09-17 腾讯 09-15 核:额 ÷ 收盘 ≈ 量)· 行情池烧穿 ⇒ tushare `hk_daily`."""
    from src.fetch.ifind_http import ths_hq
    from src.fetch.quote_emergency import or_emergency

    rows, emergency = or_emergency(
        lambda: ths_hq([hk_ths(code)], _HK_HQ_FIELDS, start, end), lambda: None
    )
    if emergency:
        return hk_daily_emergency(code, start, end)
    out: list[dict[str, Any]] = []
    for r in rows:
        if r.get("close") is None:
            continue
        out.append(
            {
                "date": str(r.get("time") or "")[:10],
                "code": code.strip(),
                "open": r.get("open"),
                "high": r.get("high"),
                "low": r.get("low"),
                "close": r.get("close"),
                "volume": r.get("volume"),
                "amount": r.get("amount"),
                "pct_change": r.get("changeRatio"),
                "turnover": r.get("turnoverRatio"),
                "data_source": "ifind",
            }
        )
    return out


def _ah_rows_live(target_raw: str) -> list[dict[str, Any]] | None:
    """问财当日 AH 溢价(与 `ifind_ah_premium` 同问法同解析)· 当日未出 ⇒ None."""
    from src.core.time_utils import today_cn
    from src.fetch.ifind_ah_premium import QUERY, pairs_from_wencai
    from src.fetch.ifind_http import IfindAPIError, ths_wc
    from src.fetch.ifind_realtime import quotes

    day = today_cn()
    try:
        raw, td = ths_wc(
            QUERY.format(d=f"{day.year}年{day.month}月{day.day}日"), caller="mcp_hk_ah_premium"
        )
    except IfindAPIError as e:
        if e.errorcode == -4001:
            return None
        raise
    if td and str(td) != day.strftime("%Y%m%d"):
        return None
    # 2026-09-17 06:04 北京真调:盘前问财照样回当日 5,573 行(全 A),而溢价率列全空 ⇒ 当日没出,不是「没有 AH 对」
    all_pairs = pairs_from_wencai(raw)
    if not all_pairs:
        return None
    pairs = [p for p in all_pairs if not target_raw or p["code_a"] == target_raw]
    if not pairs:
        return []
    hk = quotes([f"{int(p['code_h']):04d}.HK" for p in pairs], "latest,changeRatio")
    out: list[dict[str, Any]] = []
    for p in pairs:
        q = hk.get(f"{int(p['code_h']):04d}") or {}
        out.append(
            {
                "a_code": p["code_a"],
                "name": p["name"],
                "h_code": p["code_h"],
                "a_price": p["a_close"],
                "h_price": q.get("price"),
                "h_price_cny": p["h_cny"],
                "premium_pct": p["premium_pct"],
                "h_pct_change": q.get("change_pct"),
                "data_date": day.isoformat(),  # 上面已核 td == 今天
                "data_source": "ifind_wencai",
            }
        )
    return sorted(out, key=lambda x: -(x["premium_pct"] or 0))


def _ah_rows_pg(target_raw: str) -> list[dict[str, Any]]:
    """PG `ah_premium_daily` 最近一日(17:00 iFinD 写方)."""
    from src.db.pool import db_session

    sql = (
        "SELECT snapshot_date, code_a, code_h, name, a_close, h_close, hkd_cny_rate, premium_pct "
        "FROM ah_premium_daily WHERE snapshot_date = (SELECT max(snapshot_date) FROM ah_premium_daily)"
    )
    params: dict[str, Any] = {}
    if target_raw:
        sql += " AND code_a = %(code)s"
        params["code"] = target_raw
    with db_session() as conn:
        rows = [
            dict(r) for r in conn.execute(sql + " ORDER BY premium_pct DESC", params).fetchall()
        ]
    return [
        {
            "a_code": r["code_a"],
            "name": r["name"],
            "h_code": r["code_h"],
            "a_price": float(r["a_close"]) if r["a_close"] is not None else None,
            "h_price": float(r["h_close"]) if r["h_close"] is not None else None,
            "h_price_cny": (
                float(r["h_close"]) * float(r["hkd_cny_rate"])
                if r["h_close"] is not None and r["hkd_cny_rate"] is not None
                else None
            ),
            "premium_pct": float(r["premium_pct"]) if r["premium_pct"] is not None else None,
            "h_pct_change": None,
            "data_date": r["snapshot_date"].isoformat(),
            "data_source": "pg_ah_premium_daily",
        }
        for r in rows
    ]


_SOUTHBOUND_DIRECTIONS = {"sh-hk": "港股通沪", "sz-hk": "港股通深", "all": "南向资金"}


def register_hk_market_tools(server: FastMCP) -> None:
    """构建 hk-market-mcp · 注册 3 业务工具 + health_ping"""

    @server.tool(
        name="get_hk_stock_daily",
        description=(
            "港股日线行情(iFinD · DEC-230 单源)。"
            " code 港股代码(`00700` / `700` / `0700.HK` 皆可)或指数 `HSI` 恒生指数 / `HSTECH` 恒生科技 ·"
            " start/end ISO YYYY-MM-DD 闭区间 · 不复权(与实际成交价一致)。"
            " 返回 list[dict] · 字段 date / code / open / high / low / close / volume(股)/ amount(港币)/"
            " pct_change(%)/ turnover(换手率 %)/ data_source='ifind'。"
            " 🔴 iFinD 行情池周配额烧穿(-4302)期间:个股先试 tushare `hk_daily`(限 1 次/小时)⇒ 失败退 `rt_hk_k`"
            " 只给今天一根(data_source='tushare_rt_hk_k_emergency');指数 `HSI` / `HSTECH` 走 tushare `index_global`"
            "(data_source='tushare_index_global_emergency' · amount / turnover 为空)。"
        ),
    )
    @wrap_data_source_error(component="mcp/hk-market", operation="get_hk_stock_daily")
    def get_hk_stock_daily(code: str, start: str, end: str) -> list[dict[str, Any]]:
        s = parse_iso_date(start, field="start", component="mcp/hk-market")
        e = parse_iso_date(end, field="end", component="mcp/hk-market")
        if s > e:
            raise AKShareError(
                component="mcp/hk-market",
                operation="get_hk_stock_daily",
                root_cause=f"start={start} > end={end} 区间非法",
            )
        if not code or not code.strip():
            raise AKShareError(
                component="mcp/hk-market",
                operation="get_hk_stock_daily",
                root_cause="code 不能为空",
            )
        return ifind_hk_daily(code, s.isoformat(), e.isoformat())

    @server.tool(
        name="get_southbound_flow",
        description=(
            "港股通(南向)资金流向历史(东财 hsgt · 事实类不换源 · DEC-230 §9 补记 · 用户 2026-09-23 拍板)。"
            " direction ∈ {'sh-hk' 港股通沪 / 'sz-hk' 港股通深 / 'all' 南向资金}。"
            " days 默认 30 · 上限 365 · 返回 list[dict] 含 date / net_buy / hold_market_cap。"
        ),
    )
    @wrap_data_source_error(component="mcp/hk-market", operation="get_southbound_flow")
    def get_southbound_flow(
        direction: str = "all", days: int = 30, intraday: bool = False
    ) -> list[dict[str, Any]]:
        if intraday:
            # 2026-10-31 · 数据彻查 T4:盘中南向现取一次(不轮询不落库 · 问到才取)· 东财分钟累计净额 · 单位万元
            df = ak_call("stock_hsgt_fund_min_em", symbol="南向资金")
            recs = df_to_records(df)
            return [
                {
                    "date": to_iso(r.get("日期")),
                    "time": r.get("时间"),
                    "hk_sh_cum_wan": safe_float(r, "港股通(沪)"),
                    "hk_sz_cum_wan": safe_float(r, "港股通(深)"),
                    "south_cum_wan": safe_float(r, "南向资金"),
                }
                for r in recs[-max(1, min(int(days), 400)) :]
                if safe_float(r, "南向资金") is not None
            ]
        if direction not in _SOUTHBOUND_DIRECTIONS:
            raise AKShareError(
                component="mcp/hk-market",
                operation="get_southbound_flow",
                root_cause=f"direction 非法 '{direction}' · 期望 {list(_SOUTHBOUND_DIRECTIONS)}",
            )
        days = max(1, min(int(days), 365))
        symbol = _SOUTHBOUND_DIRECTIONS[direction]
        df = ak_call("stock_hsgt_hist_em", symbol=symbol)
        recs = df_to_records(df)
        recs = recs[-days:] if len(recs) > days else recs
        out: list[dict[str, Any]] = []
        for rec in recs:
            d = rec.get("日期") or rec.get("date")
            out.append(
                {
                    "date": to_iso(d),
                    "direction": direction,
                    "net_buy": safe_float(rec, "当日成交净买额") or safe_float(rec, "当日资金流入"),
                    "buy_amount": safe_float(rec, "买入成交额"),
                    "sell_amount": safe_float(rec, "卖出成交额"),
                    "hold_market_cap": safe_float(rec, "持股市值"),
                    "pct_change": safe_float(rec, "领涨股-涨跌幅"),
                }
            )
        return out

    @server.tool(
        name="get_ah_premium",
        description=(
            "`intraday=True`:盘中南向分钟累计净额(东财 · 现取一次 · 单位万元 · 字段 time / hk_sh_cum_wan / hk_sz_cum_wan / south_cum_wan · days = 取最近几根);"
            " 只说港资今天相对偏向,不是买卖依据。"
            "A+H 双重上市股 AH 溢价(iFinD · DEC-230 · 与 17:00 `ah_premium_daily` 同口径)。"
            " a_code 任意格式 A 股代码 · 空字符串 = 全部两地上市对(2026-09-16 共 204 对)。"
            " 问财当日溢价率已出 ⇒ 用当日 + H 股港币现价;当日还没出(盘前)⇒ PG 最近一日(看 data_date · h_pct_change 为空)。"
            " 返回空列表 = 该 A 股不是两地上市。"
            " 返回 list[dict] · 字段 a_code / name / h_code(五位)/ a_price / h_price(港币)/ h_price_cny /"
            " premium_pct(A 相对 H 溢价 %)/ h_pct_change / data_date / data_source。"
        ),
    )
    @wrap_data_source_error(component="mcp/hk-market", operation="get_ah_premium")
    def get_ah_premium(a_code: str = "") -> list[dict[str, Any]]:
        target_raw = extract_raw_code(a_code)[0] if a_code else ""
        live = _ah_rows_live(target_raw)
        if live is not None:
            return live
        logger.info("get_ah_premium · 问财当日未出 · 读 PG ah_premium_daily 最近一日")
        return _ah_rows_pg(target_raw)

    logger.info(f"hk-market-mcp built · 3 业务工具 + health_ping(server={server.name})")


def build_hk_market_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_hk_market_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="hk-market-mcp",
        instructions=(
            "港股数据接口 · 港股日线 / 南向资金 / AH 溢价。"
            " 港股日线与 AH 溢价 = iFinD(DEC-230);南向资金 = 东财 hsgt(事实类不换源 · DEC-230 §9 补记 · 用户 2026-09-23 拍板)。"
            " 错误返回 ToolError 含三字段 [component] operation → root_cause(DEC-008)。"
        ),
    )
    register_hk_market_tools(server)
    return server


__all__ = ["register_hk_market_tools", "build_hk_market_server", "hk_ths", "ifind_hk_daily"]
