"""游资数据读取 · `hot_money_detail`(iFinD 问财同花顺游资派系 · DEC-152)+ 由它聚合的派系名录(DEC-230 D4)

游资每日明细(哪个游资当天买/卖了哪只 + 买卖净额 + 营业部)+ 派系名录(用过的席位 / 活跃度)。
名录此前是 tushare `hm_list` 静态花名册(另一家的派系命名 · 与明细对不上名)⇒ 改成从明细聚合,两者天然同名。
喂 lhb_eod_decode / narrative_radar / endgame_strategy / r4 Agent C(游资资金动向)。

单位:buy_amount/sell_amount/net_amount = 元(对齐现有 LHB actions · 真测守恒)。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from src.db.pool import db_session

_DETAIL_COLS = (
    "code, trade_date, hm_name, stock_name, buy_amount, sell_amount, "
    "net_amount, hm_orgs, source_vendor"
)
_SQL_LIST = """
WITH d AS (
    SELECT hm_name, trade_date, code, net_amount, hm_orgs FROM hot_money_detail
    WHERE source_vendor = 'ifind' {name_filter}
),
s AS (
    SELECT hm_name, min(trade_date) AS first_seen, max(trade_date) AS last_seen,
           count(DISTINCT trade_date) AS active_days, count(DISTINCT code) AS stocks,
           sum(net_amount) AS net_amount_total
    FROM d GROUP BY hm_name
),
o AS (
    SELECT hm_name, string_agg(DISTINCT org, ' / ' ORDER BY org) AS orgs
    FROM d, LATERAL unnest(string_to_array(COALESCE(hm_orgs, ''), ' / ')) AS org
    WHERE org <> '' GROUP BY hm_name
)
SELECT s.hm_name, o.orgs, s.first_seen, s.last_seen, s.active_days, s.stocks, s.net_amount_total,
       'ifind' AS source_vendor
FROM s LEFT JOIN o USING (hm_name)
ORDER BY s.last_seen DESC, s.active_days DESC, s.hm_name
LIMIT %(limit)s
"""


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query_hot_money_detail(
    stock_code: str | None = None,
    hm_name: str | None = None,
    days_back: int = 30,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """游资每日明细(trade_date DESC · 单位元)· 2026-10-08 起 iFinD ∪ tushare 两家叠加.

    🔴 2026-10-08(用户拍板(略)· DEC-273):原只读 iFinD 行(DEC-230 D4)⇒ 09-30 只认得 23 只票,
    tushare `hot_money_detail_ts` 认 66 只、且有 2023 起的历史。两家各自的派系名原样返回、`source_vendor` 标明出处;
    同一席位同日两家都有 ⇒ 只返 iFinD 那一行(席位名按 `lhb_pg.seat_key` 归一)。
    每行另带 `identity`(`lhb_pg.seat_identity`:hotmoney / foreign / quant / inst)—— 两家派系表都混着
    境外机构 / 量化 / 机构专用 / 沪深股通,读「游资」时只认 `identity='hotmoney'`。

    Args:
        stock_code: 6 位代码(None=不按股过滤)
        hm_name: 游资名(None=不按游资过滤 · 精确匹配)
        days_back: trade_date 回溯天数(默认 30 · 上限 365)
        limit: 返回上限(默认 200 · 上限 1000)
    Returns:
        list[dict](trade_date DESC · |净额| 大优先)。空 list = 窗口内无明细(非故障)。
    """
    from src.db.lhb_pg import seat_identity, seat_key

    days_back = max(1, min(days_back, 365))
    limit = max(1, min(limit, 1000))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    where = ["trade_date >= %(cutoff)s"]
    params: dict[str, Any] = {"cutoff": cutoff, "limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    if hm_name:
        where.append("hm_name = %(hm_name)s")
        params["hm_name"] = hm_name
    w = " AND ".join(where)
    sql = (
        f"SELECT * FROM (SELECT {_DETAIL_COLS}, 0 AS pri FROM hot_money_detail WHERE {w} "  # noqa: S608 · 列名常量
        f"UNION ALL SELECT {_DETAIL_COLS}, 1 AS pri FROM hot_money_detail_ts WHERE {w}) u "
        "ORDER BY trade_date DESC, ABS(net_amount) DESC NULLS LAST, pri"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        k = (d["code"], d["trade_date"], seat_key(d.get("hm_orgs") or d.get("hm_name")))
        if k in seen:
            continue
        seen.add(k)
        d.pop("pri", None)
        d["identity"] = seat_identity(
            None, d.get("hm_name")
        )  # rule:data.lhb_seat_identity_by_faction
        out.append({kk: _ser(v) for kk, v in d.items()})
        if len(out) >= limit:
            break
    return out


def query_hot_money_list(hm_name: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """游资派系名录(由 iFinD 游资派系明细聚合 · 最近出现在前)

    Args:
        hm_name: 派系名模糊匹配(None=全部出现过的派系)
        limit: 返回上限(默认 200 · 上限 500)
    Returns:
        list[dict] · hm_name / orgs(用过的营业部 · ` / ` 分隔)/ first_seen / last_seen / active_days /
        stocks / net_amount_total(元)/ source_vendor。空 list = 无匹配(非故障)。
    """
    limit = max(1, min(limit, 500))
    params: dict[str, Any] = {"limit": limit}
    name_filter = ""
    if hm_name:
        name_filter = "AND hm_name ILIKE %(hm_name)s"
        params["hm_name"] = f"%{hm_name}%"
    sql = _SQL_LIST.format(name_filter=name_filter)
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


__all__ = ["query_hot_money_detail", "query_hot_money_list"]
