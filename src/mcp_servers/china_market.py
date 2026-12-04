"""china-market-mcp · A 股主力 MCP Server(A-7 阶段 2 · DEC-013 · Round 2 D3 · D 任务 C 宽口 · DEC-230 iFinD 单源)

业务工具见下表(**数量以 `list_tools` 为准** · `tests/unit/test_china_market_mcp.py` 钉;
DEC-113 批6 U2.1 删 get_north_bound_flow 北向死 · 2026-09-10 `#528` 加 get_announcement_body):

| 类别 | 工具 | 数据源(DEC-230 起) |
|---|---|---|
| 行情 | get_stock_daily | iFinD `ths_hq`(不复权)|
|     | get_stock_intraday | iFinD `ths_ds`(1 分钟原生 · 其余粒度本地聚合)|
|     | get_board_trade | iFinD 问财涨停 / 跌停 / 曾涨停三池(与 16:05 `limit_list_daily` 写方同问法同解析)|
| 资金面 | get_lhb_detail | PG `lhb_list`(2026-11-06 起读库 · 写方 tushare `top_list` 19:00 / 21:05 · 不再现场问财)|
|        | get_main_capital_flow | PG `ifind_individual_capital_flow_daily`(iFinD p02026 · 19:30)|
| 基本面 | get_financial_statement | 新浪财报单票直查(事实类不换源 · DEC-230 §9 补记 ·用户2026-09-23 拍板;PG `financial_statements*` 由 tushare 期度分页灌)|
|        | get_company_profile | PG(`stocks` / 申万 / `daily_basic_daily` / `main_business_segment`)|
|        | search_announcement | iFinD `report_query` 单票直查 + PG `company_announcement` |
|        | get_announcement_body | iFinD `report_query` pdfURL · pypdf 抽文本 |
|        | get_industry_members | PG 同花顺行业成员(iFinD)/ 申万成员 |
| 板块/主题 | get_theme_sentiment | iFinD `ths_rq` 同花顺概念指数 + 成分股实时(领涨股)|
|           | get_sector_rotation | iFinD `ths_rq` 同花顺二级行业指数 + 成分股实时 |
| 小盘股 | get_small_cap_ranking | iFinD `ths_rq` 全 A 实时(总市值 · 成交额)|
| 集合竞价 | get_auction_snapshot | iFinD `snap_shot` 09:15-09:25 快照序列(历史日可查)|
| 主动买卖差(内外盘 · 工具名沿用)| get_large_orders | iFinD `snap_shot` 累计量差分(主动买卖分类只有最近一个交易日 · 烧穿日腾讯 3 秒窗兜底)|
| 游资库 6(Round 2 D3 · 阶段 2-2 单独 commit) | trader_profile / recent_actions / cohort / scenario / top_tier / classify_stage | PG `traders` / `actions` / `seats` |

错误处理(DEC-008):
- 所有工具 `@wrap_data_source_error` 包装
- DataSourceError → MCPServerError → FastMCP ToolError → 客户端
- 非 DataSourceError 透传(反偷懒 · bug 不静默)
- DEC-230 原则 2:iFinD 取不到就照实报错,不降级到任何免费源
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from mcp.server.fastmcp import FastMCP

from src.core.board_rules import limit_pct as _board_limit_pct
from src.core.capital_flow import (  # PLAN 1.13 · DEC-254 断供日补位
    DC_FILL_CALIBER_NOTE,
    FLOW_READ_VENDORS_SQL,
    MAIN_NET_INFLOW_SQL,
    MAIN_NET_UNIFIED_COL,
)
from src.core.exceptions import AKShareError
from src.core.logging import get_logger
from src.core.small_cap import SWEET_SPOT_MAX_YI, SWEET_SPOT_MIN_YI, sweet_spot_rows
from src.core.time_utils import today_cn
from src.fetch.code_normalize import (
    Market,
    extract_raw_code,
    normalize_to_akshare,
)
from src.mcp_servers._code_param import Code
from src.mcp_servers._helpers import (
    ak_call as _ak_call,
)
from src.mcp_servers._helpers import (
    df_to_records as _empty_or_records,
)
from src.mcp_servers._helpers import (
    parse_iso_date,
)
from src.mcp_servers._helpers import (
    to_iso as _to_iso,
)
from src.mcp_shared import make_mcp_server, wrap_data_source_error

logger = get_logger("mcp")

_COMPONENT = "mcp/china-market"


# 本模块薄包装 · 注入 component='mcp/china-market'
def _parse_iso_date(s: str, *, field: str) -> date:
    return parse_iso_date(s, field=field, component="mcp/china-market")


def _theme_name_diag(theme: str) -> list[dict[str, Any]]:
    """主题名查空 → 跨体系解析诊断行(DEC-173 批4 B1 · 与 query_concept_flow 同一解析器)

    诊断行 `is_diagnostic=True` 机器可辨,**禁止调用方把它当主题数据行**。
    解析器自己失败也不许把主查询带崩 —— 这时如实返一条「诊断不可用」而不是假装没事。
    """
    try:
        from src.db.pool import db_session
        from src.db.sector_names import resolve_sector_name, suggestion_text

        with db_session() as conn:
            res = resolve_sector_name(conn, theme)
        tip = suggestion_text(res, self_taxonomy="concept")
        matches = res["matches"][:8]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"theme_name_diag 失败 · {type(e).__name__}: {e}")
        return [
            {
                "is_diagnostic": True,
                "result_kind": "source_unavailable",
                "query_name": theme,
                "note": f"【查询诊断 · 非数据行】跨体系名称解析本次不可用({type(e).__name__})· 未确认该主题是否存在",
            }
        ]
    return [
        {
            "is_diagnostic": True,
            "result_kind": "no_match_in_covered_sources" if matches else "name_not_found_anywhere",
            "query_name": theme,
            "queried_taxonomy": "concept",
            "did_you_mean": matches,
            "note": (
                "【查询诊断 · 非数据行】本工具只覆盖**同花顺概念**板块(iFinD · DEC-230)· "
                f"读到空 ≠ 该板块不存在。{tip}"
            ),
        }
    ]


def _try_float(v: Any) -> float | None:
    """单值 → float · None / NaN / 转换失败返 None(给 get_company_profile 等用)"""
    if v is None or v == "":
        return None
    try:
        f = float(v)
        # NaN check (float('nan') != float('nan'))
        if f != f:
            return None
        return f
    except (TypeError, ValueError):
        return None


# ---------- 行情类(3 工具)----------


def _query_capital_flow_pg(raw_code: str, days: int) -> list[dict[str, Any]]:
    """个股资金流(iFinD p02026 · PG `ifind_individual_capital_flow_daily` · DEC-230 D2 单一序列)· trade_date DESC。

    此前是「东财 live → PG 镜像兜底」两段,镜像里 tushare / iFinD / 5 日滚动遗留三种口径并存还要择家;
    DEC-230 D2 起只剩 iFinD 一家,工具直读 PG(EOD 日频 · 19:30 写当日)。
    """
    from src.db.pool import db_session

    # 🔴 PLAN 1.13(DEC-210)· 权威口径 = 超大+大(`src.core.capital_flow`)· 与源值列并排出现。
    # DEC-230 D2(2026-09-17):只有 iFinD 一家(`ifind_capflow` 单写)⇒ 不再择家 / 不再并池表。
    sql = (
        "SELECT code, trade_date, close_price, change_pct, "
        f"({MAIN_NET_INFLOW_SQL}) AS {MAIN_NET_UNIFIED_COL}, "
        "main_net_inflow, main_net_inflow_pct, super_large_net_inflow, "
        "large_net_inflow, medium_net_inflow, small_net_inflow, "
        "CASE source_vendor WHEN 'dc_fill' THEN 'pg_dc_fill' WHEN 'dc_bj' THEN 'pg_dc_bj' "
        "ELSE 'pg_ifind_p02026' END AS src "
        "FROM ifind_individual_capital_flow_daily "
        f"WHERE code = %(code)s AND {FLOW_READ_VENDORS_SQL} "
        "ORDER BY trade_date DESC LIMIT %(limit)s"
    )
    out: list[dict[str, Any]] = []
    with db_session() as conn:
        cur = conn.cursor()
        cur.execute(sql, {"code": raw_code, "limit": days})
        # ⚠️ 2026-06-11 连带修:db_session 池连接默认 dict_row · 旧码 zip(col_names, row)
        # 把列名 zip 到 dict 的 key 上 → rec 全是 {列名:列名} · fallback 自 ship 起返回坏行
        # (date='trade_date' 字符串 · 数值全 None)· 真测暴露 · 直接消费 dict 行。
        for rec in cur.fetchall():
            if not isinstance(rec, dict):  # 防御:非 dict_row 环境退回 zip
                col_names = [d[0] for d in (cur.description or [])]
                rec = dict(zip(col_names, rec, strict=False))
            out.append(
                {
                    "date": _to_iso(rec.get("trade_date")),
                    "code": raw_code,
                    "close": _try_float(rec.get("close_price")),
                    "pct_change": _try_float(rec.get("change_pct")),
                    # 权威口径列在前(PLAN 1.13)· 源值原样保留为并排附列(键名不动,
                    # 免得 live_em 与 fallback 两条路返回体形状不同 —— 那是另一个坑)
                    MAIN_NET_UNIFIED_COL: _try_float(rec.get(MAIN_NET_UNIFIED_COL)),
                    "main_net_inflow": _try_float(rec.get("main_net_inflow")),
                    "main_net_pct": _try_float(rec.get("main_net_inflow_pct")),
                    "huge_net": _try_float(rec.get("super_large_net_inflow")),
                    "big_net": _try_float(rec.get("large_net_inflow")),
                    "mid_net": _try_float(rec.get("medium_net_inflow")),
                    "small_net": _try_float(rec.get("small_net_inflow")),
                    "data_source": str(rec.get("src") or "pg_ifind_p02026"),
                }
            )
    # DEC-254:iFinD 断供日的东财补位行逐行附口径说明
    for o in out:
        if o["data_source"] in ("pg_dc_fill", "pg_dc_bj"):
            o["caliber_note"] = DC_FILL_CALIBER_NOTE
    return out


def _not_ready(operation: str, detail: str) -> AKShareError:
    """「源还没出 / 非交易日」与「源故障」分得开:前者 root_cause 以 `not_ready:` 开头."""
    return AKShareError(
        component=_COMPONENT, operation=operation, root_cause=f"not_ready: {detail}"
    )


def _build_quotes_tools(server: FastMCP) -> None:
    @server.tool(
        name="get_stock_daily",
        description=(
            "A 股日线行情(iFinD `ths_hq` · DEC-230 单源 · 不复权)。 参数:code(任意格式 · 6 位 / sz.NNNNNN / NNNNNN.SZ),"
            " start/end ISO YYYY-MM-DD 闭区间。 返回 list[dict] · 字段 date / code / open / high / low / close /"
            " volume(股)/ amount(元)/ turnover(换手率 %)/ pct_change(%)/ prev_close · 停牌日不出行。"
            " 要复权序列走 query-intraday `query_daily_quotes`(PG 前复权视图)。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_stock_daily")
    def get_stock_daily(code: Code, start: str, end: str) -> list[dict[str, Any]]:
        from src.fetch.ifind_adapter import get_ifind

        s = _parse_iso_date(start, field="start")
        e = _parse_iso_date(end, field="end")
        if s > e:
            raise AKShareError(
                component=_COMPONENT,
                operation="get_stock_daily",
                root_cause=f"start={start} > end={end} 区间非法",
            )
        raw_code = extract_raw_code(code)[0]
        return [dict(r) for r in get_ifind().fetch_daily_quotes(raw_code, s, e)]

    @server.tool(
        name="get_stock_intraday",
        description=(
            "A 股分钟 K 线(单日 · iFinD `ths_ds` · DEC-230 单源)。 code 任意格式(6 位 / sz.NNNNNN / NNNNNN.SZ)·"
            " trade_date ISO YYYY-MM-DD 单日 · granularity ∈ {'1min','5min','15min','30min','60min'}(默认 '5min' ·"
            " 1 分钟原生,其余按分钟桶本地聚合)。 返回 list[dict] · 字段 datetime('YYYY-MM-DD HH:MM:SS')/ code /"
            " open / high / low / close / volume(股)/ amount(元)。 非交易日 / 超出源覆盖返 [];源故障抛 ToolError(不返伪空)。"
            " ⚠️ 集合竞价段走 get_auction_snapshot;盘中最新价走 get_realtime_quote_extended。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_stock_intraday")
    def get_stock_intraday(
        code: Code, trade_date: str, granularity: str = "5min"
    ) -> list[dict[str, Any]]:
        from src.fetch.ifind_adapter import get_ifind

        if granularity not in ("1min", "5min", "15min", "30min", "60min"):
            raise AKShareError(
                component=_COMPONENT,
                operation="get_stock_intraday",
                root_cause=f"granularity 非法 {granularity!r} · 期望 1min/5min/15min/30min/60min",
            )
        d = _parse_iso_date(trade_date, field="trade_date")
        raw_code = extract_raw_code(code)[0]
        return [dict(r) for r in get_ifind().fetch_intraday(raw_code, d, granularity)]

    @server.tool(
        name="get_board_trade",
        description=(
            "涨跌停板与炸板(单日 · iFinD 问财 · DEC-230 · 与 16:05 `limit_list_daily` 写方同一问法同一解析)。"
            " trade_date ISO YYYY-MM-DD(今天 = 问财今日池,盘中可查)。"
            " 返回 dict {date, limit_up: [...], limit_down: [...], blow_up: [...](曾涨停但收盘没封住), data_source}。"
            " 每行 code / name / close / pct_change / amount(元)/ turnover_rate / lock_amount(封单额 · 炸板空)/"
            " first_seal_time / last_seal_time(HHMMSS)/ open_times(开板次数)/ limit_times(连板天数 · 炸板空 · ⚠️ 午后新封的票 iFinD 可能先回 0〔10-13 600851 limit_times 0 而 up_stat 1/2〕⇒ 连板数以 up_stat 为准 · #920②)/"
            " up_stat(几天几板 · 涨停)/ reason(涨停原因类别)/ industry(同花顺二级行业)。"
            " 同一只票按收盘状态只归一个池(天地板记跌停)。"
            " 涨停池取不到(非交易日 / 盘前 / 未就绪)⇒ ToolError 以 `not_ready:` 开头;跌停 / 炸板池可以真的为空。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_board_trade")
    def get_board_trade(trade_date: str) -> dict[str, Any]:
        from src.fetch.ifind_limit_pool import LimitPoolNotReadyError, build_rows, fetch_pools

        d = _parse_iso_date(trade_date, field="trade_date")
        try:
            pools = fetch_pools(d, live=(d == today_cn()))
        except LimitPoolNotReadyError as e:
            raise _not_ready("get_board_trade", str(e)) from e
        result: dict[str, Any] = {
            "date": d.isoformat(),
            "limit_up": [],
            "limit_down": [],
            "blow_up": [],
            "data_source": "ifind_wencai",
        }
        bucket = {"U": "limit_up", "D": "limit_down", "Z": "blow_up"}
        for r in build_rows(d, pools):
            result[bucket[r["limit_status"]]].append(
                {
                    "code": r["code"],
                    "name": r["stock_name"],
                    "close": r["close"],
                    "pct_change": r["pct_chg"],
                    "amount": r["amount"],
                    "turnover_rate": r["turnover_ratio"],
                    "lock_amount": r["fd_amount"],
                    "first_seal_time": r["first_time"],
                    "last_seal_time": r["last_time"],
                    "open_times": r["open_times"],
                    "limit_times": r["limit_times"],
                    "up_stat": r["up_stat"],
                    "reason": r["reason"],
                    "industry": r["industry"],
                }
            )
        return result


# ---------- 资金面(2 工具)----------


def _build_capital_tools(server: FastMCP) -> None:
    @server.tool(
        name="get_lhb_detail",
        description=(
            "龙虎榜**上榜汇总**(单日 · 全市场或按 code 过滤 · **读 PG `lhb_list`** · 2026-11-06 起写方 = tushare `top_list` "
            "每交易日 19:00 首写 + 21:05 同源复取重写;2026-06-05 ~ 11-06 的历史行是问财写的,`source_vendor` 区分 · 本工具不再现场取数)。"
            " trade_date ISO YYYY-MM-DD · code 可选(空字符串 = 当日全市场)。"
            " 一只票同日可因多个原因上榜 ⇒ 单日榜几个原因并成一行(原因用「;」拼接 · 同一组席位)、窗口累计榜(原因含「累计」· 三日 / 严重异常期间)各自一行;"
            "窗口榜金额是窗口累计、`net_rate` / `amount_rate` 分母是区间成交(取自 tushare),`market_total` 恒为当日成交。"
            " 🔴 **同票同日可有单日榜与三日累计榜两组行,求和前先按榜别去重**:系统读方一律经 `lhb_pg.counted_lhb_keys`"
            "(单日榜照算 · 三日榜只在覆盖期里没有单日榜时算 · 连续几天的三日榜只算最新一张 · 台账 #1250)。"
            " 原因文本两段写法不同:tushare「日涨幅偏离值达到7%的前5只证券」· 问财「日涨幅偏离值达7%的证券」。"
            " 返回 list[dict] · 字段 date / code / name / reason / close_price / pct_change / net_buy(龙虎榜净买入 · 元)/"
            " buy_amount / sell_amount / lhb_total(买 + 卖)/ market_total(当日成交额)/ turnover_rate / net_rate(净买 ÷ 成交额 %)/"
            " amount_rate(龙虎榜成交 ÷ 成交额 %)/ float_mcap / source_vendor / data_source。"
            " ⚠️ 本工具不返席位:买卖五席(每席带 `identity` 席位身份)走 query-intraday `query_lhb_inst_detail`。"
            " 那一天库里一行都没有(19:00 前 / 非交易日 / 写方失败)⇒ ToolError 以 `not_ready:` 开头(不回空列表冒充当日无人上榜);"
            "当日榜在库而这只票不在 ⇒ 空 list(= 没上榜)。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_lhb_detail")
    def get_lhb_detail(trade_date: str, code: Code = "") -> list[dict[str, Any]]:
        # 2026-11-06(审计 A8 / B7):原现场问财 —— 18:05 `mcp_tool_probe` 每天真调一次,每天实扣行情池 28 ~ 82 万点;
        #   龙虎榜换 tushare 单写后改读库(与 19:00 写方同一张表 · 同一套口径)
        from src.db.lhb_pg import has_lhb_day, query_lhb_day

        d = _parse_iso_date(trade_date, field="trade_date")
        raw_code = extract_raw_code(code)[0] if code else None
        rows = query_lhb_day(d, raw_code)
        if not rows and (not raw_code or not has_lhb_day(d)):
            raise _not_ready(
                "get_lhb_detail",
                f"{d} 龙虎榜库里无行(19:00 写方未跑完 / 当日未发布 / 非交易日)",
            )
        return [
            {
                "date": d.isoformat(),
                "code": r["code"],
                "name": r["stock_name"],
                "reason": r["reason"],
                "close_price": r["close"],
                "pct_change": r["pct_change"],
                "net_buy": r["net_amount"],
                "buy_amount": r["l_buy"],
                "sell_amount": r["l_sell"],
                "lhb_total": r["l_amount"],
                "market_total": r["amount"],
                "turnover_rate": r["turnover_rate"],
                "net_rate": r["net_rate"],
                "amount_rate": r["amount_rate"],
                "float_mcap": r["float_values"],
                "source_vendor": r.get("source_vendor"),
                "data_source": "pg_lhb_list",
            }
            for r in rows
        ]

    # ⚠️ DEC-113 批6 U2.1(2026-06-04)· get_north_bound_flow 已彻底删除(非标记 · 铁律18 不打补丁)
    # 北向个股 daily 2024-08-19 监管政策永久中断 · 死透(几乎全 null)· Python 层 0 调用。
    #用户钦定北向全删干净(干扰判断)· 不留壳子标记 · 改用 get_southbound_flow(南向 daily 活)。
    # northbound_flow_history 表 DEC-110 C1(0040)已 drop · 详见 DEC-113 §U2.1
    @server.tool(
        name="get_main_capital_flow",
        description=(
            "个股主力资金流向(超大 / 大 / 中 / 小单净流入 · 单位元)· iFinD p02026 全市场日频(DEC-230 D2 · 每交易日 19:30 写当日)。"
            " days 默认 30 · 上限 100。"
            " 🔴 **口径:主力 = 超大 + 大 = `main_net_unified`**(PLAN 1.13 / DEC-210 · 全系统唯一定义);"
            "iFinD 的 `main_net_inflow`(大单净额)与两档和逐行相等。"
            " ⚠️ 北交所 / 老三板 iFinD 不提供分档 ⇒ 返空(不是故障)· 盘中要资金读数走 query-intraday `query_intraday_readings`(大单组)。"
            " 返回行 data_source='pg_ifind_p02026';iFinD 断供日(基础池烧穿 · 如 2026-09-23 / 09-24)该日为"
            "东财补位行 data_source='pg_dc_fill' + caliber_note(同一批票 · 对账相关 0.973 / 符号一致 91% · "
            "iFinD 回补后自动换回 · DEC-254)。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_main_capital_flow")
    def get_main_capital_flow(code: Code, days: int = 30) -> list[dict[str, Any]]:
        days = max(1, min(int(days), 100))
        raw_code, _market = extract_raw_code(code)
        return _query_capital_flow_pg(raw_code, days)


# ---------- 公告搜索 helpers(DEC-230:iFinD 直查 + PG · 巨潮 / 东财腿下线)----------
# 数据行上限与截断回执在编排层(`announcement_search.MAX_ROWS` / `finalize_window`)· 本层不另截一次。


def _announcement_pg_coverage(raw_code: str, window_start: date) -> Any:
    """PG `company_announcement` 覆盖面(读失败 ⇒ 按「无 PG 覆盖」处理并 warning · 不猜)."""
    from src.core.time_utils import now_cn
    from src.db.pool import db_session
    from src.fetch.announcement_search import PgCoverage, load_pg_coverage

    try:
        with db_session() as conn:
            return load_pg_coverage(conn, raw_code, window_start=window_start, now=now_cn())
    except Exception as e:  # noqa: BLE001 · PG 读不到只少一个底,不拖垮外部腿
        logger.warning(
            f"search_announcement · PG 覆盖面读取失败(按无 PG 覆盖处理)· {type(e).__name__}: {e!s:.150}"
        )
        return PgCoverage(window_start=window_start)


def _announcement_window_end(today: date) -> tuple[date, str | None]:
    """窗口上界 = 严格晚于 today 的下一交易日(`#869`)· 返回 `(上界, 缺口原因 | None)`.

    盘后 / 周末 / 节前发布的公告,公告日记在下一交易日(002733 10-11 周日 15:31 发布 · reportDate 10-12)
    ⇒ 上界只到 today 会把它们挡在窗外而回执照样 clean。日历:yaml 内存日历(主路径)→ PG `trade_calendar`;
    都读不到 ⇒ 周历近似 + 缺口原因(回执不许判 clean)。
    """
    from src.fetch.announcement_search import next_trading_day_pg, resolve_window_end

    def _next(d: date) -> date | None:
        try:
            from src.calendar.trade_calendar import load_calendar_into_memory, next_trading_day

            try:
                return next_trading_day(d)
            except Exception:  # noqa: BLE001 · 本进程没加载日历 ⇒ 现加载一次全部 yaml 再试
                load_calendar_into_memory()
                return next_trading_day(d)
        except Exception as e:  # noqa: BLE001 · yaml 不可用 ⇒ PG trade_calendar
            logger.warning(
                f"search_announcement · yaml 交易日历不可用,改读 PG · {type(e).__name__}: {e!s:.120}"
            )
            from src.db.pool import db_session

            with db_session() as conn:
                return next_trading_day_pg(conn, d)

    return resolve_window_end(today, calendar_next=_next)


def _announcement_full_window_legs(raw_code: str, pg: Any) -> list[Any]:
    """全窗腿 = iFinD `report_query` 单票直查(DEC-230 唯一外部源 · 巨潮直取 / akshare 巨潮 / 东财当日列表已下线)."""
    from src.fetch.announcement_search import ifind_live_leg

    return [ifind_live_leg(raw_code, pg=pg)]


# ---------- 基本面(3 工具)----------


def _build_fundamental_tools(server: FastMCP) -> None:
    @server.tool(
        name="get_financial_statement",
        description=(
            "三大财报(资产负债 / 利润 / 现金流)· 新浪财经源。"
            " statement_type ∈ {'balance', 'income', 'cashflow'}。"
            " periods 默认 8(最近 8 个报告期 · 上限 60)· fields 可选(传科目中文名 list 只返这些 · 默认全科目)。"
            " 返回最近 periods 期 list(按报告期降序)· 每行 dict 含 report_date + 科目。"
            " ⚠️ DEC-086:默认只回近 8 期防超 token(全史 85 期×83 科目≈14 万字符撑爆 LLM)· 要全史传 periods=99。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_financial_statement")
    def get_financial_statement(
        code: Code,
        statement_type: str,
        periods: int = 8,
        fields: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        periods = max(1, min(int(periods), 60))
        st_map = {
            "balance": "资产负债表",
            "income": "利润表",
            "cashflow": "现金流量表",
        }
        if statement_type not in st_map:
            raise AKShareError(
                component="mcp/china-market",
                operation="get_financial_statement",
                root_cause=f"statement_type 非法 '{statement_type}' · 期望 {list(st_map)}",
            )
        raw_code, market = extract_raw_code(code)
        symbol = (
            f"{'sh' if market == Market.SH else 'sz' if market == Market.SZ else 'bj'}{raw_code}"
        )
        df = _ak_call(
            "stock_financial_report_sina",
            stock=symbol,
            symbol=st_map[statement_type],
        )
        field_set = set(fields) if fields else None
        out: list[dict[str, Any]] = []
        for rec in _empty_or_records(df):
            row: dict[str, Any] = {"report_date": str(rec.get("报告日") or rec.get("报告期") or "")}
            # 数值字段 · 转 float 后保留(键名保留中文 · 上层 Skill 用中文 key 直观)
            for k, v in rec.items():
                if k in ("报告日", "报告期"):
                    continue
                if field_set is not None and k not in field_set:
                    continue
                if v is None or v == "":
                    row[k] = None
                else:
                    try:
                        row[k] = float(v)
                    except (TypeError, ValueError):
                        row[k] = str(v)
            out.append(row)
        # ⚠️ DEC-086 2026-05-30 审计:默认只回最近 periods 期 · 防全史 85 期×83 科目撑爆 token
        out.sort(key=lambda r: str(r.get("report_date") or ""), reverse=True)
        return out[:periods]

    @server.tool(
        name="search_announcement",
        description=(
            "个股公告搜索(`#626` / `#629` / `#643` 治本 · DEC-230 iFinD 单源)· days 真回溯(默认 30 · 上限 365)· keyword 标题关键词(空 = 不过滤)。"
            " **取法**:iFinD `report_query` 单票直查(-4001 只在灌库金丝雀新鲜时读成「无」)· 结果与 PG `company_announcement` 行合并去重;"
            "iFinD 挂了:PG(持仓 ∪ 候选池 · 每交易日 17:15 灌库)能答整窗就由它答,答不了整窗只答得了的部分(新入池票入池之后)。"
            "\n🔴 **返回体第一行永远是窗口回执(带 `_meta` 键 · 不是公告),先读它再读公告**(ISSUE-0819C2):"
            "`clean_judgment_allowed`(true = iFinD 直查答了整窗且没截断且上界覆盖到下一交易日)· `_meta`(`complete` 整窗 / `truncated` 命中超过 100 条只返最新 100 条 / "
            "`coverage` 外部源挂了、本次只由 PG 库存档作答或只答了部分窗口)· `answered_by` · `requested_days` · `window_start` · "
            "`window_end`(检索上界 = **下一交易日** · 盘后 / 周末 / 节前发布的公告日记在下一交易日 · 交易日历读不到时按周历近似且回执不许判 clean · #869)· "
            "`total_matched`(截断前命中条数)· `returned_rows` · `truncated` · `earliest_date_covered`(本次真正检索到的最早日期)· "
            "coverage 另带 `covered_from` / `covered_through` / `partial` / `external_legs_failed`;不许判 clean 时带 `warning`。"
            " 🔴 **`clean_judgment_allowed=false` ⇒ 不得下「无违规 / 无减持 / 治理 clean / 窗口内无公告」结论**"
            "(truncated:缩小 days 分段重查;coverage:只能写「截至 covered_through 未见」并注明来源降级)。"
            " 🔴 **判 clean 前必须回贴回执里的 `total_matched` 与 `earliest_date_covered` 两个数**,回贴不出来 = 不许判 clean;"
            "回执只答窗口完整性 —— 标题关键词没命中 ≠ 事件不存在,关键词要多词补偿扫描。"
            " 窗口内无公告 = 只有这一行回执且 `total_matched=0`。 公告行(第二行起 · 按日期倒序 · 上限 100)含 code / name / title / publish_date / data_source / seq / published_at"
            "(原件正文走 `get_announcement_body(code, ann_date, title_contains)`)。"
            " 错误(ToolError)root_cause 以 `source_failure:` 开头(哪条腿都没答 · 列 iFinD 错误原文与 PG 覆盖面)"
            " —— **只能写「不可核」,不能写「无公告」**(DEC-008)。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="search_announcement")
    def search_announcement(code: Code, keyword: str = "", days: int = 30) -> list[dict[str, Any]]:
        # 编排、截断与窗口回执的唯一真相 = `src/fetch/announcement_search.py`(回执首行 · ISSUE-0819C2);
        # 本工具只负责装腿、调编排与错误映射。DEC-230(2026-09-17):外部腿只剩 iFinD。
        from src.fetch.announcement_search import AnnouncementLookupError, search_announcements

        days = max(1, min(int(days), 365))
        raw_code = normalize_to_akshare(code)
        today = today_cn()
        window_start = today - timedelta(days=days)
        # `#869`:上界 = 下一交易日(盘后 / 周末公告的公告日记在那天)· 日历读不到 ⇒ 回执不许判 clean
        window_end, window_end_gap = _announcement_window_end(today)
        pg = _announcement_pg_coverage(raw_code, window_start)
        try:
            return search_announcements(
                raw_code,
                keyword,
                days,
                today=today,
                pg=pg,
                full_window_legs=_announcement_full_window_legs(raw_code, pg),
                window_end=window_end,
                window_end_gap=window_end_gap,
            )
        except AnnouncementLookupError as e:
            raise AKShareError(
                component="mcp/china-market",
                operation="search_announcement",
                root_cause=f"{e.kind}: {e.root_cause}",
            ) from e

    @server.tool(
        name="get_announcement_body",
        description=(
            "公告**正文**(PDF 原件抽文本 · `pending_work #528` · 2026-09-10 新建)。 何时用:标题看得出类别、**结论取决于数字**的公告 "
            "—— 减持实施情况(实际减了多少股)/ 批复有无限定条款 / 自查报告有无异常 / 业绩预告区间;先 `search_announcement` 拿标题 + 日期 + "
            "url,再调本工具。 入参:`code` · `ann_date`(YYYY-MM-DD · 公告日)· `title_contains`(标题关键词 · "
            "当日多条公告时用来定位)· "
            "`max_chars`(默认 12000 · 夹在 1000~60000)。 取法:iFinD `report_query` 按 `code × 公告日` 定位,下载其 pdfURL(DEC-230 单源 · 交易所披露原件)。 返回 `{code, "
            "ann_date, title, seq, published_at, source, pages, chars_total, truncated, text}`; 🔴 "
            "`truncated=true` = 正文比 max_chars 长,**没读到的部分不许当成没有**;`chars_total=0` + `note` = "
            "扫描件抽不出字,**不是公告无内容**;`garbled=true` + `note` = 抽出的文字层疑似乱码(可读字符 < 60% · "
            "`readable_ratio` 印比例 · 2026-11-11 #1138)⇒ **text 不是公告原文,不许据此下结论**。 定位不到 / 当日多条标题都命中 / iFinD 故障 ⇒ ToolError,root_cause 列出当日全部标题(DEC-008 "
            "空与错分得开)。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_announcement_body")
    def get_announcement_body(
        code: Code,
        ann_date: str,
        title_contains: str = "",
        max_chars: int = 12000,
    ) -> dict[str, Any]:
        from src.fetch.announcement_body import fetch_announcement_body

        return fetch_announcement_body(
            normalize_to_akshare(code),
            ann_date,
            title_contains=title_contains,
            max_chars=max_chars,
        )

    @server.tool(
        name="get_company_profile",
        description=(
            "公司档案 · 基础信息 + 主营构成(PG 单源 · DEC-230)。"
            " **主路 = PG**:简称 / 上市日(`stocks` + `company_profile`)· 行业 = **申万 L3**(系统行业轴唯一出口 · `industry_basis` 标来源)"
            " · 最新收盘 / 总股本 / 流通股 / 总市值 / 流通市值(`daily_basic_daily` 最近交易日 · **收盘口径**)"
            " · 主营前 5(`main_business_segment` 最近报告期 · 剔结构性小计 · 收入占比按剔后合计算)。"
            " 返回 dict 含 code / name / latest_price / total_shares / circulating_shares / total_mcap(元)/ circulating_mcap(元)"
            " / industry / industry_basis / listing_date / main_business[top 5] / report_date / **field_sources**(每组字段实际来源与数据日)"
            " / **missing_groups**(PG 缺哪组:`shares_mcap` 新股未满一个收盘 / `main_business` 未披露分部 —— 缺的那组字段为 null / 空列表,不是 0)。"
            " 🔴 PG 连名录都没有(`identity` 缺)⇒ ToolError(`source_failure:`)—— 不返空串(DEC-008)。"
            " ⚠️ 单位=元:跟 get_realtime_quote_extended 的 mcap_yi(亿)差 1e8 · 跨工具比对先换算;要盘中实时价走 get_realtime_quote_extended。"
        ),
    )
    @wrap_data_source_error(component="mcp/china-market", operation="get_company_profile")
    def get_company_profile(code: Code) -> dict[str, Any]:
        # PG 单源(DEC-230):`stocks` / 申万 / `daily_basic_daily` / `main_business_segment` 全 A 都在;
        # 缺哪组就如实列在 `missing_groups`,不再去东财补(那会让同一份档案里混两家口径)。
        from src.db.stocks import profile_facts

        raw_code, _market = extract_raw_code(code)
        try:
            out = profile_facts(raw_code) or {}
        except Exception as e:  # noqa: BLE001 · PG 读不到 ⇒ source_failure(不猜)
            raise AKShareError(
                component=_COMPONENT,
                operation="get_company_profile",
                root_cause=f"source_failure: PG 读取失败 · {type(e).__name__}: {e!s:.150}",
            ) from e
        sources: dict[str, str] = dict(out.get("field_sources") or {})
        if "identity" not in sources:
            raise AKShareError(
                component=_COMPONENT,
                operation="get_company_profile",
                root_cause=f"source_failure: PG `stocks` 无 {raw_code}(名录 17:30 由 iFinD 刷新 · 当日新股可能未入)",
            )
        out["code"] = raw_code
        out.setdefault("main_business", [])
        out.setdefault("report_date", "")
        for k in (
            "latest_price",
            "total_shares",
            "circulating_shares",
            "total_mcap",
            "circulating_mcap",
        ):
            out.setdefault(k, None)
        out["field_sources"] = sources
        out["missing_groups"] = [g for g in ("shares_mcap", "main_business") if g not in sources]
        return out

    @server.tool(
        name="get_industry_members",
        description=(
            "行业板块成分股 · 两套分类(`#613` / `#603` · DEC-230 起同花顺行业替代东财分类)。 industry_name = 行业名或代码;"
            " `taxonomy`:'auto'(默认 · 申万代码如 `850173.SI` 走申万 · 同花顺代码如 `881121.TI` 走同花顺 · 名字先按同花顺行业**精确**匹配,"
            "对不上再按申万 L1/L2/L3 精确匹配)/ 'ths'(只走同花顺行业 · 二级 881 / 三级 884 · 同名取三级)"
            " / 'sw'(只走申万)。 两套都读 PG 当前成员(iFinD 写方)+ 最近交易日收盘 / 市值 / 换手。"
            " 返回 list[dict] · 字段 code / name / close / pct_change / market_cap(总市值 · 元)/ circulating_market_cap(流通市值 · 元)"
            "/ turnover(换手率 %)/ as_of(数据日)/ **data_source**('pg_ths_industry_member' | 'pg_sw_industry_member')"
            " · 同花顺行另带 ths_level / ths_code / ths_name · 申万行另带 sw_level / sw_code / sw_name。"
            " ⚠️ 收盘口径(不是盘中实时 · 盘中价走 get_realtime_quote_extended)。空字符串 / 非法 taxonomy 抛 ToolError;"
            " 名字对不上时 root_cause 以 `no_match:` 开头并给出它在概念 / 行业 / 申万哪套分类里叫什么。"
            " ⚠️ 市值单位是元,与 get_realtime_quote_extended 的 mcap_yi(亿)差 1e8,跨工具比对先换算。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_industry_members")
    def get_industry_members(industry_name: str, taxonomy: str = "auto") -> list[dict[str, Any]]:
        from src.core.industry import (
            SW_CODE_RE,
            THS_INDUSTRY_CODE_RE,
            sw_industry_members,
            ths_industry_members,
        )

        name = (industry_name or "").strip()
        if not name:
            raise AKShareError(
                component=_COMPONENT,
                operation="get_industry_members",
                root_cause="industry_name 不能为空",
            )
        if taxonomy not in ("auto", "ths", "sw"):
            raise AKShareError(
                component=_COMPONENT,
                operation="get_industry_members",
                root_cause=f"taxonomy 必须 ∈ auto / ths / sw · 收到 {taxonomy!r}(东财行业分类已随 DEC-230 下线)",
            )

        def _no_match(tried: str) -> AKShareError:
            return AKShareError(
                component=_COMPONENT,
                operation="get_industry_members",
                root_cause=f"no_match: {tried}里没有代码或精确名「{name}」 · "
                + _sector_name_hint(name),
            )

        def _rows(res: dict[str, Any], label: str) -> list[dict[str, Any]]:
            if res["excluded_delisted"]:
                logger.info(
                    f"get_industry_members · {label} 剔已退市 {res['excluded_delisted']} 只"
                )
            return list(res["rows"])

        use_sw = taxonomy == "sw" or (taxonomy == "auto" and bool(SW_CODE_RE.match(name)))
        if not use_sw:
            ths = ths_industry_members(name)
            if ths["match"] is not None:
                return _rows(ths, ths["match"]["ths_code"])
            if taxonomy == "ths" or THS_INDUSTRY_CODE_RE.match(name):
                raise _no_match("同花顺行业分类")
        sw = sw_industry_members(name)
        if sw["match"] is None:
            raise _no_match(
                "申万分类" if taxonomy == "sw" or use_sw else "同花顺行业与申万两套分类"
            )
        return _rows(sw, sw["match"]["sw_code"])


def _sector_name_hint(name: str) -> str:
    """名字对不上时的跨体系诊断(读失败不抛 · 诊断不许把主错误盖掉)."""
    try:
        from src.db.pool import db_session
        from src.db.sector_names import resolve_sector_name, suggestion_text

        with db_session() as conn:
            res = resolve_sector_name(conn, name)
        return suggestion_text(res, self_taxonomy="industry")
    except Exception as e:  # noqa: BLE001
        return f"(跨体系诊断读取失败 {type(e).__name__})"


# ---------- 板块/主题 + 小盘股 + 竞价 + 大单(5 工具)----------

#: 板块指数实时指标(`riseCount` / `fallCount` 2026-09-17 真调 885908.TI 173 / 8 · `upNum` 等别名报 -4001)
_BOARD_RQ_FIELDS = "latest,changeRatio,amount,riseCount,fallCount"
_SQL_BOARDS = """
SELECT ts_code, name FROM ths_concept_index
WHERE type = %(type)s AND source_vendor = 'ifind' AND ts_code LIKE %(prefix)s
"""
_SQL_BOARD_MEMBERS = """
SELECT concept_code, code, con_name FROM ths_concept_member
WHERE source_vendor = 'ifind' AND concept_code = ANY(%(codes)s)
"""


#: #921 · 「超板幅」的容差(百分点 · 板幅 10% 的票 +10.6% 以内仍算涨停板内 · iFinD 四舍五入)
LEADER_LIMIT_TOL_PCT = 0.6


def board_heat_rows(
    boards: list[dict[str, Any]],
    board_quotes: dict[str, dict[str, Any]],
    members: list[dict[str, Any]],
    stock_quotes: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """板块目录 + 板块实时 + 成分 + 成分实时 → 热度行(纯函数)· 领涨股 = 成分里涨幅最大的一只.

    🔴 `pending_work #921`(2026-10-14):涨幅**超过本板板幅**的成分(上市前 5 日无涨跌幅限制的新股 · 复牌 · 10-13 粤芯半导体
    301660 +256.87% 把 CPO 的领涨顶掉)不当领涨 —— 另列 `leader_unlimited`「名称(代码) +x%」给读方自己看;认不出板的不排。
    """
    leaders: dict[str, tuple[float, str, str]] = {}
    unlimited: dict[str, list[str]] = {}
    for m in members:
        q = stock_quotes.get(str(m["code"]))
        pct = q.get("change_pct") if q else None
        if pct is None:
            continue
        code = str(m["code"])
        lim = _board_limit_pct(code)
        if (
            lim is not None
            and lim != float("inf")
            and float(pct) > lim * 100.0 + LEADER_LIMIT_TOL_PCT
        ):
            unlimited.setdefault(str(m["concept_code"]), []).append(
                f"{m.get('con_name') or ''}({code}) {float(pct):+.2f}%"
            )
            continue
        cur = leaders.get(m["concept_code"])
        if cur is None or pct > cur[0]:
            leaders[m["concept_code"]] = (float(pct), code, str(m.get("con_name") or ""))
    out: list[dict[str, Any]] = []
    for b in boards:
        q = board_quotes.get(b["ts_code"]) or {}
        lead = leaders.get(b["ts_code"])
        out.append(
            {
                "name": b["name"],
                "code": b["ts_code"],
                "pct_change": q.get("changeRatio"),
                "amount": q.get("amount"),
                "rising_count": q.get("riseCount"),
                "falling_count": q.get("fallCount"),
                "leader": f"{lead[2]}({lead[1]})" if lead else "",
                "leader_pct": lead[0] if lead else None,
                # #921 · 涨幅超板幅的成分(无涨跌幅限制)单列 · 不当领涨
                "leader_unlimited": unlimited.get(b["ts_code"], []),
                "quote_time": q.get("time")
                or (f"{q.get('tradeDate') or ''} {q.get('tradeTime') or ''}".strip() or None),
                "source": str(q.get("_source") or "ifind") if q else None,
            }
        )
    return out


def _board_heat(board_type: str, prefix: str, name_filter: str = "") -> list[dict[str, Any]]:
    """同花顺板块实时热度(iFinD `ths_rq` · 目录 / 成分 = PG iFinD 行 · DEC-230 D3 `ifind_boards` 单写方)."""
    from src.db.pool import db_session
    from src.fetch.ifind_eod import call_batched
    from src.fetch.ifind_http import ths_rq
    from src.fetch.ifind_realtime import RQ_BATCH, quotes

    with db_session() as conn:
        boards = [
            dict(r)
            for r in conn.execute(
                _SQL_BOARDS, {"type": board_type, "prefix": f"{prefix}%"}
            ).fetchall()
        ]
        if name_filter:
            boards = [b for b in boards if name_filter in str(b["name"])]
        if not boards:
            return []
        members = [
            dict(r)
            for r in conn.execute(
                _SQL_BOARD_MEMBERS, {"codes": [b["ts_code"] for b in boards]}
            ).fetchall()
        ]
    from src.fetch.quote_emergency import or_emergency, synth_board_rows

    stock_quotes = quotes(sorted({str(m["code"]) for m in members}), "latest,changeRatio")
    bad: list[str] = []

    def _ifind() -> list[dict[str, Any]]:
        rows_, bad_ = call_batched(
            lambda chunk: ths_rq(chunk, _BOARD_RQ_FIELDS), [b["ts_code"] for b in boards], RQ_BATCH
        )
        bad.extend(bad_)
        return rows_

    def _synth() -> list[dict[str, Any]]:
        by_board: dict[str, list[str]] = {}
        for m in members:
            by_board.setdefault(str(m["concept_code"]), []).append(str(m["code"]))
        return synth_board_rows(by_board, stock_quotes)

    # 2026-10-15 夜:行情池烧穿(-4302)⇒ 板块 = 成分合成(tushare 无任何板块实时口 · 行带 `source`)
    raw, _emergency = or_emergency(_ifind, _synth)
    if bad:
        logger.warning(f"board_heat · iFinD 不认的板块码 {len(bad)} 个 · {bad[:10]}")
    board_quotes = {str(r.get("thscode") or ""): r for r in raw}
    return board_heat_rows(boards, board_quotes, members, stock_quotes)


def _sort_top(
    rows: list[dict[str, Any]], sort_by: str, allowed: tuple[str, ...], top_n: int
) -> list[dict[str, Any]]:
    key = sort_by if sort_by in allowed else allowed[0]

    def _k(x: dict[str, Any]) -> float:
        v = x.get(key)
        return float(v) if v is not None else float("-inf")

    rows.sort(key=_k, reverse=True)
    return rows[:top_n] if top_n > 0 else rows


#: 小盘榜实时指标(`totalCapital` = 总市值 元 · iFinD 实时口无流通市值)
_SMALL_CAP_FIELDS = "latest,changeRatio,amount,turnoverRatio,totalCapital,tradeDate,tradeTime"
_AUCTION_FIELDS = "latest,volume,amount,bid1,ask1,bidSize1,askSize1,totalBuyVolume,totalSellVolume"


def _build_screening_tools(server: FastMCP) -> None:
    # ⚠️ 2026-05-04用户真测:大 list 撑爆 LLM Read 25k token ⇒ top_n + sort_by(默认 top 30 按涨幅)
    @server.tool(
        name="get_theme_sentiment",
        description=(
            "同花顺概念板块热度(iFinD `ths_rq` 实时 · DEC-230 · 概念目录 / 成分 = PG iFinD 行)· 全部概念(theme 空)或名字含 theme 的概念。"
            " top_n 默认 30 · 要全量传 top_n=999 · sort_by ∈ {pct_change, amount, rising_count} 默认 pct_change。"
            " 返回 list[dict] · 字段 theme / code(`.TI` 概念码 · 与 query_concept_flow 同一体系)/ pct_change(%)/ amount(元)/"
            " rising_count / falling_count(成分上涨 / 下跌家数)/ leader(领涨成分「名称(代码)」· 🔴 涨幅超本板板幅的成分〔无涨跌幅限制的新股 / 复牌〕不当领涨,另列 leader_unlimited · #921 2026-10-14)/ leader_pct / quote_time。"
            " 盘前 / 收盘后返回上一笔(看 quote_time)。 ⚠️ 主力净流入走 query-intraday.query_concept_flow。"
            " 🔴 iFinD 行情池烧穿(-4302)期间 source=members_synth_emergency:板块涨幅 = 成分涨幅等权合成(= 同花顺板块口径 · 10-15 全量核差值中位 0.00pp · tushare 无板块实时口)。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_theme_sentiment")
    def get_theme_sentiment(
        theme: str = "",
        top_n: int = 30,
        sort_by: str = "pct_change",
    ) -> list[dict[str, Any]]:
        rows = _board_heat("N", "88", theme)
        out = [{"theme": r.pop("name"), **r} for r in rows]
        out = _sort_top(out, sort_by, ("pct_change", "amount", "rising_count"), top_n)
        # ⚠️ DEC-173 批4 B1:传了主题名却返空 → 追加**显式诊断**(本工具只查概念;「半导体」在行业体系)
        if theme and not out:
            out = _theme_name_diag(theme)
        return out

    @server.tool(
        name="get_sector_rotation",
        description=(
            "同花顺二级行业(881 · 90 个)轮动(iFinD `ths_rq` 实时 · DEC-230 · 目录 / 成分 = PG iFinD 行)。"
            " top_n 默认 30 · 要全量传 top_n=999 · sort_by ∈ {pct_change, amount, rising_count} 默认 pct_change。"
            " 返回 list[dict] · 字段 sector / code(`881xxx.TI`)/ pct_change(%)/ amount(元)/ rising_count / falling_count /"
            " leader / leader_pct / quote_time / source。 ⚠️ 主力净流入走 query-intraday.query_industry_flow(同一行业体系)。"
            " 🔴 iFinD 行情池烧穿(-4302)期间 source=members_synth_emergency:板块涨幅 = 成分涨幅等权合成(= 同花顺板块口径 · 10-15 全量核差值中位 0.00pp · tushare 无板块实时口)。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_sector_rotation")
    def get_sector_rotation(
        top_n: int = 30,
        sort_by: str = "pct_change",
    ) -> list[dict[str, Any]]:
        rows = _board_heat("I", "881")
        out = [{"sector": r.pop("name"), **r} for r in rows]
        return _sort_top(out, sort_by, ("pct_change", "amount", "rising_count"), top_n)

    @server.tool(
        name="get_small_cap_ranking",
        description=(
            "小盘股筛选(iFinD `ths_rq` 全 A 实时 · DEC-230)· 口径与技能 small-cap-tenbagger 同一个:"
            "**总市值 50 ~ 200 亿(两端含)· 总市值升序**(`src/core/small_cap.py` · 与 query-intraday.query_small_cap_ranking 同一个函数 · 台账 M075)。"
            " min_mcap_bn / max_mcap_bn 区间亿元(默认 50 / 200 · 放宽收窄照传)· min_daily_amount 当日成交额下限 元(默认 0 不过滤)·"
            " top_n 默认 50(全量传 999)。"
            " 返回 list[dict] · 字段 code / name / close / pct_change(%)/ market_cap(总市值 · 元)/ amount(元)/ turnover(%)/ quote_time。"
            " 盘前 / 收盘后是上一笔(看 quote_time)。 ⚠️ iFinD 实时口无流通市值 —— 要流通市值走 query-intraday.query_daily_basic(收盘口径)。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_small_cap_ranking")
    def get_small_cap_ranking(
        min_mcap_bn: float = SWEET_SPOT_MIN_YI,
        max_mcap_bn: float = SWEET_SPOT_MAX_YI,
        min_daily_amount: float = 0.0,
        top_n: int = 50,
    ) -> list[dict[str, Any]]:
        from src.fetch.ifind_realtime import a_share_codes, quotes

        names = a_share_codes()
        snap = quotes(sorted(names), _SMALL_CAP_FIELDS)
        rows: list[dict[str, Any]] = []
        for code, q in snap.items():
            amount = q.get("amount")
            if (amount or 0.0) < min_daily_amount:
                continue
            rows.append({"code": code, "mcap_yi": q.get("mcap_yi"), "_q": q, "amount": amount})
        picked = sweet_spot_rows(
            rows, mcap_key="mcap_yi", lo=min_mcap_bn, hi=max_mcap_bn, limit=top_n
        )
        return [
            {
                "code": r["code"],
                "name": names.get(r["code"], ""),
                "close": r["_q"].get("price"),
                "pct_change": r["_q"].get("change_pct"),
                "market_cap": float(r["mcap_yi"]) * 1e8,
                "amount": r["amount"],
                "turnover": r["_q"].get("turnover"),
                "quote_time": f"{r['_q'].get('trade_date')} {r['_q'].get('trade_time')}".strip(),
            }
            for r in picked
        ]

    @server.tool(
        name="get_auction_snapshot",
        description=(
            "集合竞价快照序列(09:15-09:25 · iFinD `snap_shot` · DEC-230 · **历史日可查**)。 code 任意格式 · trade_date ISO。"
            " 返回 list[dict] · 约 3 秒一档 · 字段 datetime / code / price(虚拟撮合价)/ volume / amount(09:25 撮合前恒 0 是正常的)/"
            " bid1 / ask1 / bid1_size / ask1_size(股 · 撮合前 bid1 = ask1 时 bid1_size 就是虚拟匹配量)/"
            " total_buy_volume / total_sell_volume(委买 / 委卖总量)。 未来日报错;非交易日 / 停牌返 []。"
            " 撤单率读数走 level2-book.get_auction_cancel_rate(同一序列)。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_auction_snapshot")
    def get_auction_snapshot(code: Code, trade_date: str) -> list[dict[str, Any]]:
        from src.fetch.ifind_adapter import _to_ths_code
        from src.fetch.ifind_http import IfindAPIError, ths_snap_shot

        d = _parse_iso_date(trade_date, field="trade_date")
        if d > today_cn():
            raise AKShareError(
                component=_COMPONENT,
                operation="get_auction_snapshot",
                root_cause=f"{d} 晚于今日 · 未来日没有竞价",
            )
        raw_code = extract_raw_code(code)[0]
        try:
            rows = ths_snap_shot(
                _to_ths_code(raw_code), _AUCTION_FIELDS, f"{d} 09:15:00", f"{d} 09:25:05"
            )
        except IfindAPIError as e:
            if e.errorcode == -4001:
                return []
            if e.errorcode == -4302:
                # 行情池烧穿:3 秒序列没有替代源,退到 09:25 存档一行,`source` 写明不是序列
                from src.db.pool import db_session

                with db_session() as conn:
                    row = conn.execute(
                        "SELECT trade_date, code, prev_close * (1 + gap_pct / 100) AS price, auction_amount AS amount, gap_pct "
                        "FROM auction_snapshot_daily WHERE code = %s AND trade_date = %s",
                        (raw_code, d),
                    ).fetchone()
                if not row:
                    raise
                return [{**dict(row), "source": "archive_no_series · 行情池烧穿 · 只有 09:25 一档"}]
            raise
        return [
            {
                "datetime": str(r.get("time") or ""),
                "code": raw_code,
                "price": r.get("latest"),
                "volume": r.get("volume"),
                "amount": r.get("amount"),
                "bid1": r.get("bid1"),
                "ask1": r.get("ask1"),
                "bid1_size": r.get("bidSize1"),
                "ask1_size": r.get("askSize1"),
                "total_buy_volume": r.get("totalBuyVolume"),
                "total_sell_volume": r.get("totalSellVolume"),
            }
            for r in rows
            if str(r.get("time") or "")[:10] == d.isoformat()
        ]

    # rule:reading.active_diff_not_big_order
    @server.tool(
        name="get_large_orders",
        description=(
            "**主动买卖差(内外盘)档**(工具名沿用 · DEC-026 档线 min_amount 元 / min_shares 股 任一满足即入选 · 3 秒档对活跃票几乎档档过线 ⇒ "
            "量的是全盘主动买卖差,不是大单 · 主力方向读 `query_individual_capital_flow`)。"
            " 一行 = 一个 L1 3 秒快照档,不是交易所逐笔(A 股 L1 行情就是 3 秒快照,"
            "通达信/东财的「分笔」是同一档 · 2026-09-10 逐分钟对账一致)。"
            " 源 iFinD snap_shot 累计量差分(含北交所 · 全天合计与日线成交量逐股吻合);iFinD 行情池烧穿 ⇒ 腾讯 3 秒窗"
            "(整窗按 B / S 归一侧 · **无北交所** · 每行 `source` = `ifind` / `tx_tick_emergency` 标来源);"
            " side = 该档主动买量 vs 主动卖量取大者,buy_shares / sell_shares 给精确拆分"
            "(集合竞价撮合无主动方 ⇒ neutral)。"
            " ⚠️ 两家都只给**最近一个交易日**的主动方向 ⇒ 当日可取、下一交易日**开盘前**还能取上一交易日,再早的日子报错"
            "(不返无方向的行,那会被读成净买 0)。"
            " 🔑 每日 16:30 + 次日开盘前 08:30 / 09:05 把**取数面**(持仓 ∪ 活的卖出腿 ∪ 持仓剧本 ∪ 盯盘面 `watch_surface`〔当下最强的若干条线的成员 ∪ 点名的票〕· DEC-338)"
            "的这些档按 5 分钟槽落表 `large_order_flow_5m` ⇒ 历史日(限这批票)读 `query_individual_capital_flow(large_order_5m_days=N)`;"
            "就绪包「昨主动买卖差(内外盘)」的**全天**那一半改读 tushare 内外盘 `tdx_stock_daily`(全市场),本工具只管尾盘那一半的档。"
            " trade_date ISO · code 任意格式。"
        ),
    )
    @wrap_data_source_error(component=_COMPONENT, operation="get_large_orders")
    def get_large_orders(
        code: Code,
        trade_date: str,
        min_amount: int = 500000,
        min_shares: int = 5000,
    ) -> list[dict[str, Any]]:
        from src.fetch.ifind_adapter import get_ifind

        d = _parse_iso_date(trade_date, field="trade_date")
        raw_code = extract_raw_code(code)[0]
        rows = get_ifind().fetch_large_orders(raw_code, d, int(min_amount), int(min_shares))
        return [dict(r) for r in rows]


# ---------- 组装 ----------


def build_china_market_server(*, register_traders: bool = True) -> FastMCP:
    """构建 china-market-mcp · 注册全部业务工具 + health_ping

    参数:
        register_traders  是否注册游资 6 工具(默认 True)· 测试可关掉避免 PG 依赖
    """
    server = make_mcp_server(
        name="china-market-mcp",
        instructions=(
            "A 股主力数据接口 · 行情 / 资金 / 基本面 / 板块 / 主题 / 小盘股 / 竞价 / 大单 / 游资库 / 一致预期 / 研报 / 财联社快讯。"
            " 数据口径以 iFinD 为准(DEC-230 · 实时 / 日 K / 分钟 / 快照 / 问财)+ PG(iFinD 写方落库)+ PG 游资库;"
            " 财联社等快讯为新闻类唯一源;研报列表 / 原件与财报三表为东财 / 新浪(事实类不换源 · DEC-230 §9 补记 ·用户2026-09-23 拍板)。"
            " DEC-265(2026-10-03)起并入 L2 十档 / 撤单率 / 大单流(原 level2-book)· 实控人 / 股东转让 / 增减持 / 质押 现抓(原 shareholder · PG 落库读口在 query-intraday)· 大宗当日与回溯(原 block-trade)。"
            " 错误返回 ToolError 含三字段 [component] operation → root_cause(DEC-008)。"
        ),
    )
    _build_quotes_tools(server)
    _build_capital_tools(server)
    _build_fundamental_tools(server)
    _build_screening_tools(server)
    # DEC-056 · 5 新工具(第三方数据源整合 · 独立文件 china_market_dec056.py)
    from src.mcp_servers.china_market_dec056 import register_dec056_tools

    register_dec056_tools(server)
    if register_traders:
        from src.mcp_servers.china_market_traders import register_trader_tools

        register_trader_tools(server)
    # 🔴 DEC-265 批 9(2026-10-03 · 拍板 M1):level2 十档 / 股东现抓 / 大宗 三个独立进程并入本 server
    #    (同是 iFinD 实时与披露事实 · 工具名不改只换前缀;股东四件与 query_intraday 的 PG 读口是「现抓补源 vs 落库」两口,
    #    留 PG 读为主、现抓进本 server 作补源 · 计划 §11.1 重复对处置)
    from src.mcp_servers.block_trade import register_block_trade_tools
    from src.mcp_servers.level2_book import register_level2_book_tools
    from src.mcp_servers.shareholder import register_shareholder_tools

    register_level2_book_tools(server)
    register_shareholder_tools(server)
    register_block_trade_tools(server)
    logger.info(
        f"china-market-mcp built · 行情 / 资金 / 基本面 / 板块工具 + DEC-056 工具 + "
        f"{6 if register_traders else 0} 游资工具 + L2 十档 + 股东现抓 + 大宗(DEC-265)+ health_ping"
    )
    return server


__all__ = ["board_heat_rows", "build_china_market_server"]
