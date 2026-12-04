"""DEC-117 阶段B 域③ · 主营构成分段读取(tushare fina_mainbz_vip · DEC-116 皇冠明珠)

分产品主营收入/利润/成本多期历史 → 算分段毛利率找皇冠明珠环(定价权最强分段)。
喂 industry_chain_research 卡点定价权(Phase 3.5.5 皇冠明珠 + Phase 5 伪定价权多期序列)。

单位:bz_sales/bz_profit/bz_cost = 元(真测 XXXXXX 2025H1 合计 N亿)。
reader 计算 gross_margin_pct = (bz_sales - bz_cost)/bz_sales × 100(分段毛利率 · DEC-116 核心)。
L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from src.db.pool import db_session

_COLS = (
    "code, report_period, bz_item, bz_code, bz_sales, bz_profit, bz_cost, curr_type, source_vendor"
)


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


#: 字面合计行(`pending_work #412`)· 这一层旧口径已能剔,保留是为了让 `is_subtotal` 一个字段说全
_LITERAL_TOTAL_RE = re.compile(r"^产品$|^行业$|^地区$|^主营业务$|合计|抵销")

#: 子集和容差 —— 🔴 **必须极小,`#523` 建议的「容差 1%」是错的**(2026-09-10 真跑当场证伪)
#:
#: 真小计是**逐分精确**相等(600737「食糖贸易」与「其他(农业…)」差额均为 **0.00**),
#: 而 1% 容差给了巧合凑数的空间 —— 同一组里当场造出两个假阳性:
#:   「加工糖」91.05 亿 ≈ 贸易糖+其他+其他业务(差 **+2,405 万** = 0.26%)
#:   「贸易糖」87.32 亿 ≈ 自产糖+番茄+其他(差 **−5,812 万** = 0.67%)
#: 两者都是**真分部**,被标成小计后会被消费方剔掉 ⇒ 比原来的漏判更坏
#: (漏判只是少剔一行,假阳性是把真数据剔掉 · 铁律 38④「宽判据的假红比没有判据更坏」)。
#: ⇒ 相对 1e-6 + 绝对 1 分兜底(浮点误差量级),不给巧合留空间。
_SUBTOTAL_REL_TOL = 1e-6
_SUBTOTAL_ABS_TOL = 0.01

#: 组内行数上限 —— 超过就不做子集和(2^n 爆炸)· 超限如实标 `unknown`,不静默放过
_SUBTOTAL_MAX_ROWS = 16


def _has_subset_sum(vals: list[float], target: float, *, min_k: int = 2) -> list[float] | None:
    """组内是否存在 **≥min_k 个** 元素之和 ≈ target · 命中返回那组元素.

    🔴 `min_k=2` 不是性能优化,是**语义要求**:单元素命中 = 同额别名
    (实测 600737「番茄制品(含小包装、林果)」与「番茄制品」同为 19.917 亿),
    那是 `#412` 的「同额去重」在治的病,不是小计。混在一起会把别名行误标成小计。
    """
    vals = sorted((v for v in vals if v > 0), reverse=True)
    n = len(vals)
    suffix = [0.0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix[i] = suffix[i + 1] + vals[i]
    tol = max(_SUBTOTAL_ABS_TOL, abs(target) * _SUBTOTAL_REL_TOL)

    def rec(i: int, remain: float, picked: list[float]) -> list[float] | None:
        if abs(remain) <= tol and len(picked) >= min_k:
            return picked
        if i >= n or remain < -tol or suffix[i] < remain - tol:
            return None
        return rec(i + 1, remain - vals[i], [*picked, vals[i]]) or rec(i + 1, remain, picked)

    return rec(0, float(target), [])


def _mark_subtotals(rows: list[dict[str, Any]], *, truncated: bool) -> None:
    """给每行加 `is_subtotal` / `subtotal_basis`(**原地改**)· `pending_work #523` 治本.

    ## 病:剔合计这件事一直住在 MCP description 里,靠 LLM 自己跑正则(载体档位 4)

    `#412` 给的口径是剔 `^产品$|^行业$|^地区$|^主营业务$|合计|抵销|其他`,而
    **第二层小计字面不含「合计」二字** ⇒ 正则结构上抓不到。实测 600737 中粮糖业 2025Q4:
    `食糖贸易` 243.05 亿 = 加工糖 91.05 + 贸易糖 87.32 + 自产糖 64.68(**逐分精确**),
    照旧口径算 top1 占比会把 **91.7% 的糖收入当成一个分部**,并掩盖
    「67.3% 是加工+贸易(糖价上涨时属成本端/零弹性通道)、仅 24.4% 自产糖是纯多头」——
    而那正是这家公司能不能当「糖价上涨受益标的」的关键结构。

    ## 治法:按**结构**判,不按字面词表

    小计的定义是「它等于另外几行之和」,那是个可验证的算术事实,与它叫什么无关。
    ⇒ 升档 2:reader 算完给字段,消费方读一个 bool,不必再跑正则(也就不会再漏第 N 层)。

    ⚠️ `limit` 截断时组不完整 ⇒ 子集和失去意义,如实标 `unknown` 而不是 `False`
    (标 False 会让消费方以为「已经核过了,不是小计」—— 那比不给字段更坏)。
    """
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault((str(r.get("code")), str(r.get("report_period"))), []).append(r)

    for grp in groups.values():
        vals = [float(r.get("bz_sales") or 0) for r in grp]
        for idx, row in enumerate(grp):
            item = str(row.get("bz_item") or "")
            if _LITERAL_TOTAL_RE.search(item):
                row["is_subtotal"] = True
                row["subtotal_basis"] = "literal_total"
                continue
            if truncated or len(grp) > _SUBTOTAL_MAX_ROWS:
                row["is_subtotal"] = None
                row["subtotal_basis"] = (
                    "unknown_truncated" if truncated else "unknown_too_many_rows"
                )
                continue
            target = vals[idx]
            others = [v for j, v in enumerate(vals) if j != idx and v < target]
            hit = _has_subset_sum(others, target) if target > 0 else None
            row["is_subtotal"] = bool(hit)
            row["subtotal_basis"] = (
                f"sum_of_{len(hit)}_rows" if hit else ("none" if target > 0 else "no_revenue")
            )


def _gross_margin_pct(bz_sales: Any, bz_cost: Any) -> float | None:
    """分段毛利率 % = (收入 - 成本)/收入 × 100(DEC-116 皇冠明珠)· 收入 ≤0/缺 → None"""
    try:
        sales = float(bz_sales)
        cost = float(bz_cost)
    except (TypeError, ValueError):
        return None
    if sales <= 0:
        return None
    return round((sales - cost) / sales * 100, 2)


def query_main_business_segment(
    stock_code: str | None = None,
    report_period: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """主营构成分段(report_period DESC · bz_sales 降序 · 单位元 · 含分段毛利率)

    Args:
        stock_code: 6 位代码(None=不按股过滤 · 强烈建议传 · 全市场分段巨量)
        report_period: 报告期 YYYYQn(如 2025Q4 · None=最近各期)
        limit: 返回上限(默认 200 · 上限 1000)
    Returns:
        list[dict](report_period DESC, bz_sales DESC)· 每条加 gross_margin_pct(分段毛利率%)。
        空 list = 无分段数据(非故障 · 该股未披露主营构成或非年报/半年报)。
    """
    limit = max(1, min(limit, 1000))
    where: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    if report_period:
        where.append("report_period = %(rp)s")
        params["rp"] = report_period
    where_sql = f"WHERE {' AND '.join(where)} " if where else ""
    sql = (
        f"SELECT {_COLS} FROM main_business_segment "  # noqa: S608 · 列名常量
        f"{where_sql}ORDER BY report_period DESC, bz_sales DESC NULLS LAST LIMIT %(limit)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = {k: _ser(v) for k, v in dict(r).items()}
        d["gross_margin_pct"] = _gross_margin_pct(d.get("bz_sales"), d.get("bz_cost"))
        if d["gross_margin_pct"] is not None:
            d["gross_margin_basis"] = "disclosed"
        elif d.get("bz_sales") in (None, 0):
            d["gross_margin_basis"] = "no_segment_revenue"
        else:
            d["gross_margin_basis"] = "issuer_not_disclosed"  # 有收入没成本 = 发行人未披露
        out.append(d)
    # `pending_work #523` · 结构性小计识别(见 `_mark_subtotals` 头注)
    # truncated 判据:取满 limit ⇒ 组可能被切断 ⇒ 子集和失去意义,如实标 unknown
    _mark_subtotals(out, truncated=len(out) >= limit)
    return out


def rank_latest_segments(rows: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """一只票的分部行(已过 `_mark_subtotals`)→ (最近报告期, 该期分部:剔小计 · 同额别名去重 · 收入降序).

    每行加 `revenue_pct` —— 分母 = 去重、剔小计**之后**的合计(否则别名行重复计入,前几项合计明显不足 100%)。
    `is_subtotal is None`(组太大 / 截断判不了)的行**保留**:判不了 ≠ 是小计。
    同期同额 = 同一分部的别名行(`#412`:「储能系统」与「储能电池系统」同为 532.6 亿)· 先到先留。
    **单一实现**:`get_company_profile` 主营前 5 与点火榜「主营核」前 2 都走这里(A4 · 2026-09-17)。
    """
    segs = [r for r in rows if r.get("is_subtotal") is not True]
    if not segs:
        return "", []
    latest = max(str(r.get("report_period") or "") for r in segs)
    cur = sorted(
        (r for r in segs if str(r.get("report_period") or "") == latest),
        key=lambda r: float(r.get("bz_sales") or 0.0),
        reverse=True,
    )
    seen: set[float] = set()
    out: list[dict[str, Any]] = []
    for r in cur:
        raw = r.get("bz_sales")
        amt = float(raw) if raw is not None else None
        if amt is not None and amt in seen:
            continue
        if amt is not None:
            seen.add(amt)
        out.append(r)
    total = sum(float(r.get("bz_sales") or 0.0) for r in out) or None
    for r in out:
        r["revenue_pct"] = (
            round(float(r.get("bz_sales") or 0.0) / total * 100.0, 2) if total else None
        )
    return latest, out


_SQL_LATEST_PERIOD_SEGMENTS = f"""
SELECT {_COLS} FROM main_business_segment m
WHERE m.code = ANY(%(codes)s)
  AND m.report_period = (
      SELECT max(x.report_period) FROM main_business_segment x WHERE x.code = m.code
  )
"""  # noqa: S608 · 列名常量


def load_latest_segments(conn: Any, codes: list[str]) -> dict[str, list[dict[str, Any]]]:
    """批量:每码最近报告期的分部(`rank_latest_segments` 口径)· 一次查询 · DB 错传播(调用方兜)."""
    if not codes:
        return {}
    rows = [
        {k: _ser(v) for k, v in dict(r).items()}
        for r in conn.execute(_SQL_LATEST_PERIOD_SEGMENTS, {"codes": sorted(set(codes))}).fetchall()
    ]
    _mark_subtotals(rows, truncated=False)
    by_code: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_code.setdefault(str(r.get("code")), []).append(r)
    return {c: rank_latest_segments(rs)[1] for c, rs in by_code.items()}


__all__ = ["load_latest_segments", "query_main_business_segment", "rank_latest_segments"]
