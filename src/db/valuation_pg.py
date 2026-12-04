"""估值分位读取 · 宽基指数 `index_valuation_daily` / 申万行业 `sw_industry_daily`(DEC-230 D3-B/C · iFinD 单写)

宽基(11 个指数)+ 申万一 / 二 / 三级行业的 PE/PB · 算 current vs 历史百分位。
估值 = **iFinD 个股时点估值的成分求和**(`src/fetch/ifind_sw_index.py` 模块头有全部口径);
行业整体亏损 / 净资产为负 ⇒ PE / PB 为空;历史段用当前成分回算(iFinD 历史成份给不全)。只读 `source_vendor='ifind'` 行。
(估值分位 = 当前 PE_ttm/PB 处历史什么位置 · 低分位=低估=估值修复候选 · 找十倍股核心)。
喂 regime_context / 估值修复 / skill-17 DCF / skill-29 板块联动 / skill-12 题材轮动。

单位:PE/PB/换手/涨跌幅 = 比率无量纲(真测确认)。
⚠️ history_count = 窗口内样本数 · <60 时百分位不可靠(EOD 累积成熟 · 诚实标)。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from src.core.const_probe import probe_gate
from src.db.pool import db_session

#: 分位「可靠」所需的最少交易日数(ISSUE-0817C · 2026-09-18 从裸字面量提成常量 · 登记 `constant_registry`)
PERCENTILE_MIN_ROWS = 60


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def _percentile_of_latest(values: list[float], latest: float) -> float | None:
    """latest 在 values 里的百分位 %(≤ latest 的占比 · 低=低估)· 空/单点 → None"""
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return None
    le = sum(1 for v in vals if v <= latest)
    return round(le / len(vals) * 100, 1)


def _valuation_series(
    table: str, cols: str, ts_code: str | None, lookback_days: int, limit: int
) -> list[dict[str, Any]]:
    """通用估值序列 + 最新行附 PE_ttm/PB 百分位 + history_count(table/cols 为内部常量)"""
    lookback_days = max(30, min(lookback_days, 1825))  # 30d ~ 5y
    limit = max(1, min(limit, 2000))
    cutoff = (datetime.now(UTC) - timedelta(days=lookback_days)).date()
    # DEC-230:只读 iFinD 行 —— 切换前 tushare 段(申万官方 PE / index_dailybasic)是另一种估值口径,混进分位即失真
    where = ["trade_date >= %(cutoff)s", "source_vendor = 'ifind'"]
    params: dict[str, Any] = {"cutoff": cutoff, "limit": limit}
    if ts_code:
        where.append("ts_code = %(code)s")
        params["code"] = ts_code
    sql = (
        f"SELECT {cols} FROM {table} "  # noqa: S608 · table/cols 内部常量
        f"WHERE {' AND '.join(where)} ORDER BY trade_date DESC LIMIT %(limit)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = [{k: _ser(v) for k, v in dict(r).items()} for r in cur.fetchall()]
    # 最新行附估值分位(同 ts_code 才有意义 · 需传 ts_code)
    if rows and ts_code:
        pe_vals = [r.get("pe_ttm") if "pe_ttm" in r else r.get("pe") for r in rows]
        pb_vals = [r.get("pb") for r in rows]
        latest = rows[0]
        latest_pe = latest.get("pe_ttm") if "pe_ttm" in latest else latest.get("pe")
        latest["pe_percentile"] = (
            _percentile_of_latest([v for v in pe_vals if v is not None], latest_pe)
            if latest_pe is not None
            else None
        )
        latest["pb_percentile"] = (
            _percentile_of_latest([v for v in pb_vals if v is not None], latest["pb"])
            if latest.get("pb") is not None
            else None
        )
        latest["history_count"] = len(rows)
        _dates = [r.get("trade_date") for r in rows if r.get("trade_date")]
        latest["percentile_window"] = f"{_dates[-1]}..{_dates[0]}" if len(_dates) >= 2 else None
        # ISSUE-0817C(2026-09-18):原来是裸字面量 60,注册表登记着 `valuation_pg.PERCENTILE_MIN_ROWS` 却在代码里找不到它
        latest["percentile_reliable"] = len(rows) >= PERCENTILE_MIN_ROWS
        probe_gate(
            "valuation_pg.PERCENTILE_MIN_ROWS",
            value=float(len(rows)),
            threshold=float(PERCENTILE_MIN_ROWS),
            hit=len(rows) >= PERCENTILE_MIN_ROWS,
        )
        if not latest["percentile_reliable"]:
            latest["percentile_note"] = (
                f"⚠️ 本码历史仅 {len(rows)} 个交易日"
                f"({latest['percentile_window']})· 分位读数是**窗内**分位不是长期历史分位;"
                "100 的含义是「窗内最贵」而不是「历史最贵」。要长期分位请等 EOD 累积到 ≥60 日,"
                "或改用同业 comps。"
            )
    return rows


def query_index_valuation(
    ts_code: str | None = None,
    lookback_days: int = 1095,
    limit: int = 800,
) -> list[dict[str, Any]]:
    """指数估值序列(trade_date DESC · 最新行附 PE_ttm/PB 历史百分位)

    Args:
        ts_code: 指数码全串(如 000001.SH/399006.SZ · 建议传 · 算百分位必需)
        lookback_days: 历史窗口天数(默认 1095=3y · 30~1825)
        limit: 返回上限(默认 800 · 上限 2000)
    Returns:
        list[dict](trade_date DESC)· 最新行含 pe_percentile/pb_percentile/history_count
        (history_count<60 百分位不可靠 · EOD 累积成熟)。空 list = 无数据(非故障)。
    """
    cols = "ts_code, trade_date, pe, pe_ttm, pb, turnover_rate, turnover_rate_f, source_vendor"
    return _valuation_series("index_valuation_daily", cols, ts_code, lookback_days, limit)


def query_sw_industry_valuation(
    ts_code: str | None = None,
    lookback_days: int = 1095,
    limit: int = 800,
) -> list[dict[str, Any]]:
    """申万行业估值序列(trade_date DESC · 最新行附 PE/PB 历史百分位)

    Args:
        ts_code: 申万行业码全串(如 801010.SI · 建议传 · 算百分位必需)
        lookback_days: 历史窗口天数(默认 1095=3y · 30~1825)
        limit: 返回上限(默认 800 · 上限 2000)
    Returns:
        list[dict](trade_date DESC)· 最新行含 pe_percentile/pb_percentile/history_count。
        空 list = 无数据(非故障)。
    """
    cols = "ts_code, trade_date, name, close, pct_change, pe, pb, source_vendor"
    return _valuation_series("sw_industry_daily", cols, ts_code, lookback_days, limit)


__all__ = ["query_index_valuation", "query_sw_industry_valuation"]
