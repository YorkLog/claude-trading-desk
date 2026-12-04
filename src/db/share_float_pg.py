"""DEC-117 Tier3 治理 · 限售解禁读取(tushare share_float)

限售股解禁明细(解禁日 + 解禁股数 + 占总股本比 + 解禁股东 + 类型)。
**大解禁(float_ratio 高)+ 近期 float_date = 抛压暗雷**· 暗雷防御 / 持仓体检 / 卖出时机。

单位:float_share = 股 · float_ratio = 占总股本 %(真测确认)。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

from src.core.time_utils import today_cn
from src.db.pool import db_session

_COLS = (
    "code, float_date, holder_name, ann_date, float_share, float_ratio, share_type, source_vendor"
)


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def _upcoming_by_code(
    upcoming_days: int, min_ratio: float | None, limit: int
) -> list[dict[str, Any]]:
    """全市场前瞻:按 (票, 解禁日) 汇总成一行(最近在前 · 同日占比大的在前).

    🔴 2026-10-30:原来按账户逐行加全局 LIMIT ⇒ 10-30 单 301599 一只新股的网下配售账户就 9,461 行,默认 200 行全是这一天、
    11-02 起的解禁看不见(证据包路径本来就按 (code, float_date) SUM)。`holder_name` 汇总成「首户 等 N 户」· 比例门按汇总后判。
    """
    today = today_cn()
    # 🔴 2026-10-31 · `NULLIF(x, 'NaN')`:PG 里 NaN 大于任何数、且 sum 里有一个 NaN 整组就是 NaN ——
    #    库里 `float_ratio` 存量 24,138 行 NaN(回补脚本把 pandas 的缺失原样写成 NaN · 写方已改 NULL · 存量待回写),
    #    不滤的话 `HAVING sum >= 门` 恒放行(NaN >= 任何数)、`ORDER BY ... DESC` 把它们置顶、NaN 还会吐给 LLM。
    #    NaN 当 NULL 处理 = 该账户占比未知,不参与汇总(与 NULL 一致)。
    sql = """
        SELECT code, float_date, min(holder_name) || CASE WHEN count(*) > 1 THEN ' 等 ' || count(*) || ' 户' ELSE '' END AS holder_name,
               max(ann_date) AS ann_date, sum(NULLIF(float_share, 'NaN')) AS float_share,
               sum(NULLIF(float_ratio, 'NaN')) AS float_ratio,
               min(share_type) AS share_type, min(source_vendor) AS source_vendor
        FROM share_float_unlock
        WHERE float_date >= %(today)s AND float_date <= %(end)s
        GROUP BY code, float_date
        HAVING %(mr)s::numeric IS NULL OR sum(NULLIF(float_ratio, 'NaN')) >= %(mr)s::numeric
        ORDER BY float_date ASC, sum(NULLIF(float_ratio, 'NaN')) DESC NULLS LAST
        LIMIT %(limit)s
    """
    params = {
        "today": today,
        "end": today + timedelta(days=upcoming_days),
        "mr": min_ratio,
        "limit": limit,
    }
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


def query_share_float_unlock(
    stock_code: str | None = None,
    upcoming_days: int = 90,
    min_ratio: float | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """限售解禁(暗雷防御前瞻 · 单位股/%)

    Args:
        stock_code: 6 位代码(传则返该股全部解禁 float_date DESC · 不限前瞻窗口)
        upcoming_days: 前瞻窗口天数(stock_code=None 时生效 · 全市场未来 N 天解禁 · 默认 90 · 上限 730)
        min_ratio: 解禁占比 ≥ N%(只看大解禁 · None=不限)
        limit: 返回上限(默认 200 · 上限 1000)
    Returns:
        list[dict]· 单股=float_date DESC(逐账户)· 全市场前瞻=float_date ASC(按票按日汇总 · 最近解禁在前)。
        每条含 code/float_date/holder_name/ann_date/float_share(股)/float_ratio(%)/share_type。
        空 list = 无解禁(非故障)。
    """
    limit = max(1, min(limit, 1000))
    if not stock_code:
        return _upcoming_by_code(max(1, min(upcoming_days, 730)), min_ratio, limit)
    where: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if min_ratio is not None:
        where.append(
            "NULLIF(float_ratio, 'NaN') >= %(mr)s"
        )  # NaN 当 NULL:不放行(PG 里 NaN >= 任何数)
        params["mr"] = min_ratio
    where.append("code = %(code)s")
    params["code"] = stock_code
    order = "float_date DESC"
    where_sql = f"WHERE {' AND '.join(where)} " if where else ""
    # 选列里 float_share / float_ratio 读出时 NULLIF(NaN)(位置与 `_COLS` 一一对应)· 排序同(NaN 不置顶)
    # (行是 dict_row,键取自列名 ⇒ 必须 AS 回原名,否则键变成 `nullif`)
    sel = _COLS.replace("float_share", "NULLIF(float_share, 'NaN') AS float_share").replace(
        "float_ratio", "NULLIF(float_ratio, 'NaN') AS float_ratio"
    )
    sql = (
        f"SELECT {sel} FROM share_float_unlock "  # noqa: S608 · 列名常量
        f"{where_sql}ORDER BY {order}, NULLIF(float_ratio, 'NaN') DESC NULLS LAST LIMIT %(limit)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    return [{k: _ser(v) for k, v in dict(r).items()} for r in rows]


__all__ = ["query_share_float_unlock"]
