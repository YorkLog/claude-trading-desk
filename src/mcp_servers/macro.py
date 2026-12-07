"""macro-mcp · 全球宏观 MCP Server(A-7 阶段 5 · DEC-013)

2 业务工具(+ health_ping):

- get_fred_series(series_id, start, end) · fredapi · 需 keyring 'fred_api_key'
- get_china_macro(indicator, limit) · PG `china_macro_monthly`(DEC-230:CPI / PPI / M2 / GDP 当季 = iFinD EDB · PMI = tushare 单源 · 社融增量 §8.2 停写下线)

数据源:
- FRED · St. Louis Fed · 免费 API · 需注册 key(setup_secrets.py --key fred_api_key)
- 中国宏观 = PG(iFinD EDB 写方 18:05 · DEC-230)· akshare 宏观接口已下线
- 经济日历 `get_global_events`(tushare eco_cal)已下线:DEC-230 §8.2 · 2026-09-17 用户拍板 · 45 天 0 次调用 · 日程联网查官方页
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from src.core.exceptions import (
    DataSourceError,
    SecretBackendError,
    SecretMissingError,
)
from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.mcp_servers._helpers import (
    parse_iso_date,
    to_iso,
)
from src.mcp_shared import make_mcp_server, wrap_data_source_error

logger = get_logger("mcp")


#: 工具入参名 → 表内指标名(DEC-230 · 只收有真源的;akshare 时代的 cpi_monthly / cpi_yearly / gdp_yearly /
#: fx_reserves 无 iFinD 对应代码 ⇒ 下线;social_financing 社融增量 §8.2 停写 ⇒ 下线)
_CHINA_INDICATORS: dict[str, str] = {
    "cpi": "CPI_yoy",
    "ppi": "PPI_yoy",
    "money_supply": "M2_yoy",
    "gdp": "GDP_q_yoy",
    "pmi": "PMI",
}

_SQL_CHINA_MACRO = """
SELECT period_date, value, unit, source
FROM china_macro_monthly
WHERE indicator = %(ind)s AND value IS NOT NULL
ORDER BY period_date DESC
LIMIT %(limit)s
"""


def _china_macro_rows_pg(table_indicator: str, limit: int) -> list[dict[str, Any]]:
    from src.db.pool import db_session

    with db_session() as conn:
        return [
            dict(r)
            for r in conn.execute(
                _SQL_CHINA_MACRO, {"ind": table_indicator, "limit": limit}
            ).fetchall()
        ]


def register_macro_tools(server: FastMCP) -> None:

    @server.tool(
        name="get_fred_series",
        description=(
            "获取 FRED(美联储经济数据)时间序列 · fredapi。"
            " series_id FRED 系列 ID(如 'GDP' / 'CPIAUCSL' / 'DFF' / 'UNRATE')· "
            "start/end ISO YYYY-MM-DD 闭区间。"
            " ⚠️ start 默认 = 最近 1 年(防 DFF/CPIAUCSL 等高频序列拉 70 年历史撑爆 LLM 上下文)·"
            " 显式传 start='1900-01-01' 才会拉全量。end 空字符串 = 至今。"
            " 返回 list[dict] · 字段 date / value(浮点 · 缺失为 None)。"
            " ⚠️ FRED 没有 DXY(ICE 美元指数)序列:美元指数用 'DTWEXBGS'(贸易加权广义美元指数 · 日频)"
            " 或 'DTWEXAFEGS'(对主要货币);按 DXY 查会返空(pending_work #419 · KB cross-mapping 实证)。"
            " 注:首次使用前用户跑 `uv run python scripts/setup_secrets.py --key fred_api_key`"
            " 输入 https://fred.stlouisfed.org/ 注册的 API Key。"
        ),
    )
    @wrap_data_source_error(component="mcp/macro", operation="get_fred_series")
    def get_fred_series(series_id: str, start: str = "", end: str = "") -> list[dict[str, Any]]:
        # ⚠️ BUG 11(2026-05-03 用户 Cowork 真测触发)· 防全量历史撑爆 LLM
        # DFF(联邦基金利率)1954+ 26000 行 / CPIAUCSL 1947+ 950 行 等高频序列
        # 默认拉最近 1 年 · 显式传 start='1900-01-01' 才拉全量
        if not start:
            from datetime import date as _date
            from datetime import timedelta as _td

            start = (_date.today() - _td(days=365)).strftime("%Y-%m-%d")
        if not series_id or not series_id.strip():
            raise DataSourceError(
                component="mcp/macro",
                operation="get_fred_series",
                root_cause="series_id 不能为空",
            )
        try:
            api_key = get_secret("fred_api_key")
        except (SecretMissingError, SecretBackendError) as e:
            raise DataSourceError(
                component="mcp/macro",
                operation="get_fred_series",
                root_cause=(
                    f"FRED API key 未配置 · 跑 'uv run python scripts/setup_secrets.py "
                    f"--key fred_api_key' 配置 · 免费注册 https://fred.stlouisfed.org/api · "
                    f"原异常 {type(e).__name__}: {e}"
                ),
            ) from e

        try:
            from fredapi import Fred

            fred = Fred(api_key=api_key)
            kwargs: dict[str, Any] = {"series_id": series_id.strip()}
            if start:
                kwargs["observation_start"] = parse_iso_date(
                    start, field="start", component="mcp/macro"
                ).strftime("%Y-%m-%d")
            if end:
                kwargs["observation_end"] = parse_iso_date(
                    end, field="end", component="mcp/macro"
                ).strftime("%Y-%m-%d")
            ser = fred.get_series(**kwargs)
        except DataSourceError:
            raise
        except Exception as e:
            raise DataSourceError(
                component="mcp/macro",
                operation="get_fred_series",
                root_cause=f"fredapi {type(e).__name__}: {e}",
            ) from e

        if ser is None or len(ser) == 0:
            return []

        out: list[dict[str, Any]] = []
        for ts, val in ser.items():
            v = float(val) if val == val else None  # NaN → None
            out.append(
                {
                    "date": to_iso(ts),
                    "series_id": series_id.strip(),
                    "value": v,
                }
            )
        return out

    @server.tool(
        name="get_china_macro",
        description=(
            "中国宏观月 / 季度序列(PG `china_macro_monthly` · DEC-230)。"
            " indicator ∈ {'cpi' CPI 当月同比 / 'ppi' PPI 当月同比 / 'money_supply' M2 同比 / 'gdp' GDP 不变价**当季**同比 /"
            " 'pmi' 制造业 PMI}。"
            " limit 默认 24(最近 N 期 · 1-400)。 返回 list[dict] · 按期**升序**(旧→新)· 字段 indicator / month(期首日 ISO ·"
            " 季度数据落在季末月)/ value / unit / source(`ifind_edb` = iFinD 经济数据库;PMI = `tushare` 单源)。"
            " ⚠️ gdp 是**当季**同比(Q2 = 4.3),不是上半年累计(4.7)。"
            " akshare 时代的 cpi_monthly / cpi_yearly / gdp_yearly / fx_reserves 已下线(无 iFinD 代码);"
            "social_financing 社融增量 2026-09-17 停写(无流程在用 · 要看联网查)。 库内全部指标名走 query-intraday `query_china_macro`。"
        ),
    )
    @wrap_data_source_error(component="mcp/macro", operation="get_china_macro")
    def get_china_macro(indicator: str, limit: int = 24) -> list[dict[str, Any]]:
        table_indicator = _CHINA_INDICATORS.get(indicator)
        if table_indicator is None:
            raise DataSourceError(
                component="mcp/macro",
                operation="get_china_macro",
                root_cause=(
                    f"indicator '{indicator}' 非法 · 期望 {list(_CHINA_INDICATORS)}"
                    "(cpi_monthly / cpi_yearly / gdp_yearly / fx_reserves 随 DEC-230 下线 · social_financing §8.2 停写)"
                ),
            )
        limit = max(1, min(int(limit), 400))
        rows = _china_macro_rows_pg(table_indicator, limit)
        return [
            {
                "indicator": indicator,
                "month": r["period_date"].isoformat(),
                "value": float(r["value"]),
                "unit": r["unit"],
                "source": r["source"],
            }
            for r in reversed(rows)
        ]

    logger.info(
        f"macro-mcp built · 2 业务工具 + health_ping(server={server.name}) · "
        "get_global_events 已随 DEC-230 §8.2 下线"
    )


def build_macro_server() -> FastMCP:
    """独立进程 builder(DEC-265 批 9 前的 17 进程拓扑 · 测试与回退用)· 工具注册在 `register_macro_tools`.

    🔴 DEC-265(2026-10-03):生产进程面已收成 5 个(`src.mcp_servers.CANONICAL_BUILDERS`),本模块的工具由
    合并后的 server 用 `register_*` 注册,**工具名一个不改、只换前缀**;本 builder 不再出现在 `claude_desktop_config.json`。
    """
    server = make_mcp_server(
        name="macro-mcp",
        instructions=(
            "全球宏观 MCP · 美联储 FRED 数据 / 中国宏观指标(经济日历已下线 · 议息与数据发布日程联网查官方页)。"
            " FRED 需 keyring 'fred_api_key' · 免费注册 https://fred.stlouisfed.org/ · "
            "未配置时调用会抛 ToolError。"
        ),
    )
    register_macro_tools(server)
    return server


__all__ = ["register_macro_tools", "build_macro_server"]
