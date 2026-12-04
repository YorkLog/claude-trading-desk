"""公募行业配置表 `fund_sector_allocation_quarterly`(DEC-263 E3 · 2026-10-03 · 0-LLM · 周日 09:30)

## 它回答什么

「机构行为预测的第一张表」(round3 §3):每个报告期,公募披露持仓按**申万一级**汇总 ÷ 全 A 总市值按申万一级汇总 ⇒ **超配倍数**。
2026-06-30 全持仓截面:电子 1.65 / 通信 1.74 / 银行 0.25 / 石油石化 0.28 / 公用事业 0.34。
2025-05 公募行动方案把三年以上考核权重提到 ≥80%、降规模排名权重 ⇒ 偏离基准的代价上升:
**超配 ≥1.5× 的行业 = 公募没有增量只有减量;低配 ≤0.4× = 公募若向基准靠拢就是增量。** 不是预测涨跌,是预测一类大资金的被迫方向。

## 口径(写进每行 `scope`)

- `fund_portfolio_quarterly` 季报只披露前十大(Q1 / Q3)、半年报 / 年报全持仓(Q2 / Q4)⇒ 每期按 `fund_portfolio.list_report_periods` 的
  `avg_holdings_per_fund` 判 `full` / `top10`,**两种 scope 不互比**;读方(画像格 / MCP)优先取最新 `full`。
- 行业归属用 `sw_industry_member` **现行**成分(`out_date IS NULL`),不是报告期时点成分 —— 申万成分年内调整有限,偏差记在这里不藏。
- 市值用 `daily_quotes.mcap_yi` 在 ≤ 报告期最近交易日的截面;公募市值 `mkv` 含被动与非权益基金的股票仓位,**只用比例**。

## 读方

20:03 `research_layer_fill`(方向级画像格第一行)· MCP `query_fund_crowding(sector_allocation=True)` · 周会(念超配 / 低配两条线上的行业)。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.analytics.research_layer import overweight_table
from src.core.logging import get_logger
from src.db.fund_portfolio import _TOPN_SCOPE_CEILING, list_report_periods
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_SQL_FUND_BY_L1 = """
SELECT m.l1_code, m.l1_name, SUM(f.mkv) AS mkv,
       COUNT(DISTINCT f.fund_code) AS n_funds, COUNT(DISTINCT f.code) AS n_stocks
FROM fund_portfolio_quarterly f
JOIN sw_industry_member m ON m.code = f.code AND m.out_date IS NULL
WHERE f.end_date = %(ed)s AND f.mkv IS NOT NULL
GROUP BY 1, 2
"""
_SQL_MCAP_BY_L1 = """
SELECT m.l1_code, m.l1_name, SUM(q.mcap_yi) AS mcap_yi
FROM daily_quotes q
JOIN sw_industry_member m ON m.code = q.code AND m.out_date IS NULL
WHERE q.trade_date = %(td)s AND q.mcap_yi IS NOT NULL
GROUP BY 1, 2
"""
_SQL_UPSERT = """
INSERT INTO fund_sector_allocation_quarterly
    (end_date, l1_code, l1_name, fund_mkv_yi, fund_ratio, mcap_yi, mcap_ratio, overweight_x, n_funds, n_stocks, scope, computed_at)
VALUES (%(end_date)s, %(l1_code)s, %(l1_name)s, %(fund_mkv_yi)s, %(fund_ratio)s, %(mcap_yi)s, %(mcap_ratio)s,
        %(overweight_x)s, %(n_funds)s, %(n_stocks)s, %(scope)s, NOW())
ON CONFLICT (end_date, l1_code) DO UPDATE SET
    l1_name = EXCLUDED.l1_name, fund_mkv_yi = EXCLUDED.fund_mkv_yi, fund_ratio = EXCLUDED.fund_ratio,
    mcap_yi = EXCLUDED.mcap_yi, mcap_ratio = EXCLUDED.mcap_ratio, overweight_x = EXCLUDED.overweight_x,
    n_funds = EXCLUDED.n_funds, n_stocks = EXCLUDED.n_stocks, scope = EXCLUDED.scope, computed_at = NOW()
"""
_SQL_LATEST = """
SELECT end_date, l1_code, l1_name, fund_ratio, mcap_ratio, overweight_x, n_funds, n_stocks, scope, computed_at
FROM fund_sector_allocation_quarterly
WHERE end_date = (
    SELECT MAX(end_date) FROM fund_sector_allocation_quarterly
    WHERE (%(scope)s::text IS NULL OR scope = %(scope)s)
)
ORDER BY overweight_x DESC NULLS LAST
"""


def _scope_of(avg_holdings_per_fund: float) -> str:
    return "top10" if avg_holdings_per_fund <= _TOPN_SCOPE_CEILING else "full"


def _as_date(end_date: str) -> date:
    return datetime.strptime(str(end_date)[:8], "%Y%m%d").date()


def compute_period(conn: Any, end_date: str, *, scope: str) -> list[dict[str, Any]]:
    """一个报告期的全部申万一级行 · 纯取数 + `overweight_table` · 不写库."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_FUND_BY_L1, {"ed": str(end_date)})
        fund_rows = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT MAX(trade_date) AS td FROM daily_quotes WHERE trade_date <= %s",
            (_as_date(end_date),),
        )
        row = cur.fetchone()
        td = row["td"] if row else None
        mcap_rows: list[dict[str, Any]] = []
        if td is not None:
            cur.execute(_SQL_MCAP_BY_L1, {"td": td})
            mcap_rows = [dict(r) for r in cur.fetchall()]
    names = {str(r["l1_code"]): str(r["l1_name"]) for r in (*fund_rows, *mcap_rows)}
    fund_by = {str(r["l1_code"]): float(r["mkv"] or 0) / 1e8 for r in fund_rows}
    mcap_by = {str(r["l1_code"]): float(r["mcap_yi"] or 0) for r in mcap_rows}
    meta = {str(r["l1_code"]): (int(r["n_funds"] or 0), int(r["n_stocks"] or 0)) for r in fund_rows}
    out = overweight_table(fund_by, mcap_by, names=names)
    for r in out:
        nf, ns = meta.get(str(r["l1_code"]), (0, 0))
        r.update(
            {
                "end_date": str(end_date),
                "n_funds": nf,
                "n_stocks": ns,
                "scope": scope,
                "mcap_trade_date": td,
            }
        )
    return out


def run_fund_sector_allocation(*, periods_limit: int = 4) -> dict[str, Any]:
    """最近 N 个报告期逐期重算 + 幂等 upsert(全持仓期与前十大期各自成行 · scope 标清)."""
    periods = list_report_periods(limit=periods_limit)
    if not periods:
        logger.info("[fund_sector_allocation] fund_portfolio_quarterly 无数据 · 零行(非故障)")
        return {"status": "no_periods", "periods": [], "rows": 0}
    written: dict[str, int] = {}
    hot: list[str] = []
    with db_session() as conn:
        for p in periods:
            ed = str(p["end_date"])
            scope = _scope_of(float(p["avg_holdings_per_fund"] or 0))
            rows = compute_period(conn, ed, scope=scope)
            with conn.cursor() as cur:
                for r in rows:
                    cur.execute(_SQL_UPSERT, r)
            written[ed] = len(rows)
            if scope == "full" and not hot:
                hot = [
                    f"{r['l1_name']} {r['overweight_x']:.2f}×"
                    for r in sorted(rows, key=lambda x: -(x["overweight_x"] or 0))[:3]
                    if r.get("overweight_x") is not None
                ]
    logger.info(
        f"[fund_sector_allocation] 写 {sum(written.values())} 行 · 期 {written} · 最新全持仓期超配前三 {hot}"
    )
    return {
        "status": "ok",
        "periods": written,
        "rows": sum(written.values()),
        "top_overweight": hot,
    }


def latest_allocation(
    conn: Any | None = None, *, prefer_scope: str | None = "full"
) -> dict[str, dict[str, Any]]:
    """{l1_name: {overweight_x, end_date, scope, l1_code}} · 最新一期(默认优先全持仓期)· 表空 ⇒ {}."""

    def _q(c: Any) -> list[dict[str, Any]]:
        with c.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_LATEST, {"scope": prefer_scope})
            rows = [dict(r) for r in cur.fetchall()]
            if not rows and prefer_scope is not None:
                cur.execute(_SQL_LATEST, {"scope": None})
                rows = [dict(r) for r in cur.fetchall()]
            return rows

    rows = _q(conn) if conn is not None else None
    if rows is None:
        with db_session() as c:
            rows = _q(c)
    return {
        str(r["l1_name"]): {
            "l1_code": str(r["l1_code"]),
            "overweight_x": float(r["overweight_x"]) if r.get("overweight_x") is not None else None,
            "fund_ratio": float(r["fund_ratio"]) if r.get("fund_ratio") is not None else None,
            "mcap_ratio": float(r["mcap_ratio"]) if r.get("mcap_ratio") is not None else None,
            "end_date": str(r["end_date"]),
            "scope": str(r["scope"]),
        }
        for r in rows
    }


def query_sector_allocation(end_date: str | None = None) -> dict[str, Any]:
    """MCP 读口(`query_fund_crowding(sector_allocation=True)` 挂的那一格)· 返 {end_date, scope, rows[], notes[]}."""
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        if end_date:
            cur.execute(
                "SELECT end_date, l1_code, l1_name, fund_ratio, mcap_ratio, overweight_x, n_funds, n_stocks, scope "
                "FROM fund_sector_allocation_quarterly WHERE end_date = %s ORDER BY overweight_x DESC NULLS LAST",
                (str(end_date),),
            )
        else:
            cur.execute(_SQL_LATEST, {"scope": "full"})
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return {
            "end_date": end_date,
            "scope": None,
            "rows": [],
            "notes": [
                "fund_sector_allocation_quarterly 无行 · 周日 09:30 job 未跑或 fund_portfolio_quarterly 为空"
            ],
        }
    for r in rows:
        for k in ("fund_ratio", "mcap_ratio", "overweight_x"):
            if r.get(k) is not None:
                r[k] = float(r[k])
        r.pop("computed_at", None)
    from src.core.capital_sponsor import FUND_OVERWEIGHT_CROWD_X, FUND_UNDERWEIGHT_ROOM_X

    return {
        "end_date": str(rows[0]["end_date"]),
        "scope": str(rows[0]["scope"]),
        "rows": rows,
        "notes": [
            f"超配倍数 = 公募持仓占比 ÷ 市值占比 · ≥{FUND_OVERWEIGHT_CROWD_X}× 进拥挤读数(只印 · 不减档 · DEC-287 E-3)· ≤{FUND_UNDERWEIGHT_ROOM_X}× 进方向图补配空间",
            "scope=full 为半年报 / 年报全持仓;top10 为季报前十大,只作方向参考,两种 scope 不互比",
            "行业归属用申万现行成分(非报告期时点成分)· 市值取 ≤ 报告期最近交易日截面",
        ],
    }


@scheduled_job(
    trigger="cron",
    operation="fund_sector_allocation",
    day_of_week="sun",
    hour=9,
    minute=30,
)
def job_fund_sector_allocation() -> dict[str, Any]:
    """周日 09:30(周锚轻会 ICR〔下午 · 接在 system_maintenance 之后〕与当晚证据包之前 · 读方 = 方向页「画像」行)· 最近 4 个报告期重算 · Q2 / Q4 全持仓季后新期自动进表."""
    return run_fund_sector_allocation()


__all__ = [
    "compute_period",
    "job_fund_sector_allocation",
    "latest_allocation",
    "query_sector_allocation",
    "run_fund_sector_allocation",
]
