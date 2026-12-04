"""DEC-121 Tier3 · 机构调研明细读取(institution_survey · 东财 stock_jgdy_detail_em)

机构密集调研 = 产业景气/拐点先行信号(谁调研 + 频次突变)· 替 DEC-117 坏掉的 tushare stk_surv ·
喂 industry_chain_research Phase0 主线存续(调研热度跃迁)+ skill-19 管理层 + skill-13 initiate。

L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.db.pool import db_session

_COLS = (
    "code, survey_date, org_name, stock_name, org_type, surveyors, "
    "reception_way, reception_staff, reception_place, announce_date, source_vendor"
)


def _ser(v: Any) -> Any:
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


# 🔴 ISSUE-0816L 治本(2026-08-17)· `days_back` 被 `limit` 静默吃掉的真因是**密度**,不是参数错:
# 真核近 30 天 = **8,157 行 / 359 只 / 27 个交易日**,日密度 23~765 行极不均 ⇒
# `ORDER BY survey_date DESC LIMIT 200` 只够覆盖最新 1-2 天,而请求写的是 30 天。
# 治法与阶段 1 项2「估值分位服务端算」、ISSUE-0816R「研报密度服务端聚合」同型:
# **把「谁被密集调研」这个真问题在 PG 里聚合完再返**,而不是把 8,157 行搬进上下文再让 LLM 数。
# ⚠️ 明细档本身没坏 —— `stock_code=X` 单票 30 天远不到 200 行。坏的只有「全市场明细当热度用」。
#
# ⚠️ **`org_type` 的私募/QFII 取不到是数据源真限制,不是本层能修的**(如实登记,不伪造):
# 真核 40 个 org_type 取值里**没有「私募」也没有「QFII」** —— 私募混在 `投资公司`(877)与
# `资产管理公司`(615)里,外资只有 `外资银行`(20)/`外资法人银行`(2)两个**银行**标签。
# 下面的 `_ORG_BUCKETS` 只做一层**可审计的归并**,`asset_mgmt` 桶显式标注「私募可能在此」,
# 不假装能分出私募/外资(ICR spec 里「基金/外资席位扎堆」的外资那一半仍然不可得)。
_ORG_BUCKETS: dict[str, tuple[str, ...]] = {
    "fund": ("基金管理公司", "产业基金", "基金会"),
    "broker": ("证券公司", "证券研究所", "证券投资咨询公司"),
    "insurance": (
        "保险资产管理公司",
        "寿险公司",
        "财险公司",
        "保险集团控股公司",
        "再保险公司",
        "综合保险公司",
        "保险经纪公司",
        "保险代理公司",
    ),
    # ⚠️ 私募**很可能在这一桶里**,但源数据分不出来 —— 不许把本桶当「私募」用
    "asset_mgmt": ("投资公司", "资产管理公司", "金融资产管理公司", "创业投资公司", "信托公司"),
    "foreign_bank": ("外资银行", "外资法人银行"),
}


def query_institution_survey(
    stock_code: str | None = None,
    org_type: str | None = None,
    days_back: int = 90,
    limit: int = 200,
    group_by: str | None = None,
) -> list[dict[str, Any]]:
    """机构调研明细(survey_date DESC)· group_by='code' 时改出**服务端聚合的调研热度**

    Args:
        stock_code: 6 位代码(None=全市场 · 看调研热度)
        org_type: 机构类型模糊匹配(基金/券商/保险/私募 · None=全部)
        days_back: survey_date 回溯天数(默认 90 · 上限 365)
        limit: 返回上限(默认 200 · 上限 1000)
        group_by: None=明细档(原语义不变);'code'=按票聚合档
            ⇒ 每行 code/stock_name/n_surveys/n_orgs/n_days/first_survey_date/last_survey_date
            + 五个机构桶计数(fund/broker/insurance/asset_mgmt/foreign_bank)· 按 n_surveys DESC
            **聚合档的 days_back 是真的**(在 PG 里算完再截 top-N,窗口不被 limit 吃掉)
    Returns:
        list[dict]。空 list = 窗口内无调研(非故障)。
    """
    days_back = max(1, min(days_back, 365))
    limit = max(1, min(limit, 1000))
    if group_by is not None and group_by != "code":
        raise ValueError(f"group_by 目前只支持 None(明细)或 'code'(按票聚合)· 收到 {group_by!r}")
    # survey_date 列 = DATE · 存 CST 调研日期 → cutoff 用 CST date(DEC-121 review · 避跨日 UTC 偏移)
    cutoff = (datetime.now(ZoneInfo("Asia/Shanghai")) - timedelta(days=days_back)).date()
    where = ["survey_date >= %(cutoff)s"]
    params: dict[str, Any] = {"cutoff": cutoff, "limit": limit}
    if stock_code:
        where.append("code = %(code)s")
        params["code"] = stock_code
    if org_type:
        where.append("org_type ILIKE %(org_type)s")
        params["org_type"] = f"%{org_type}%"
    if group_by == "code":
        buckets = ", ".join(
            f"count(*) FILTER (WHERE org_type = ANY(%(bk_{name})s)) AS n_{name}"
            for name in _ORG_BUCKETS
        )
        params.update({f"bk_{name}": list(vals) for name, vals in _ORG_BUCKETS.items()})
        sql = (
            "SELECT code, max(stock_name) AS stock_name, count(*) AS n_surveys, "  # noqa: S608
            "count(DISTINCT org_name) AS n_orgs, count(DISTINCT survey_date) AS n_days, "
            "min(survey_date) AS first_survey_date, max(survey_date) AS last_survey_date, "
            f"{buckets} "
            f"FROM institution_survey WHERE {' AND '.join(where)} GROUP BY code "
            "ORDER BY n_surveys DESC, n_orgs DESC, code LIMIT %(limit)s"
        )
    else:
        sql = (
            f"SELECT {_COLS} FROM institution_survey "  # noqa: S608 · 列名常量
            f"WHERE {' AND '.join(where)} "
            f"ORDER BY survey_date DESC LIMIT %(limit)s"
        )
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = cur.fetchall()
    out = [{k: _ser(v) for k, v in dict(r).items()} for r in rows]
    if group_by == "code":
        # 聚合档窗口是真的 —— 显式标出来,免得下游沿用明细档「别按请求天数叙事」的警告
        for r in out:
            r["window_days_requested"] = days_back
            r["aggregate_mode"] = "code"
    return out


__all__ = ["query_institution_survey"]
