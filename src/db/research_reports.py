"""research_reports 表 PG 只读访问层(DEC-109 Phase 2 · 2026-06-02)

模块定位:
- 命门#3 真接通(F-07):writer `job_fetch_research_reports_eod`@22:00 全市场拉东财研报入库,
  此前 **0 reader**(PG 表无任何 query 接口)→ 本模块补 reader(L8 每写配读)。
- 漏斗1(weekly_review · Phase 2)digestion 原料源:行业研报动能 + 评级跳变(上调)+ 共识 EPS
  → 喂"活跃主线判断"(哪条链有机构覆盖 + 上修)。
- 跟 src/db/early_footprint_scores.py(独立表 · 无 view · reader-only 视角)范式一致。

设计取舍(防"凭感觉" · 防"提前抽象"):
- 纯 reader(writer 已在 intel_jobs.py · 本期不碰写入端)· 红线 2 不重复造写路径。
- days 走 PG CURRENT_DATE 算窗口(PG tz=UTC+8 · SYSTEM_NOW task#5 H2 已核 CURRENT_DATE 安全)。
- industry / rating_change / code 精确匹配可选(LLM 先无 industry 扫近端 → 拿真 industry 标签再精筛)。

红线落实:
- 读 helper:空表 → [](自然)· **DB 错传播让 MCP 工具 wrap ToolError**(L6 不裸返 [] 伪造"无研报")
  ⚠️ 镜像 active_directions/early_footprint:唯一读消费者 = MCP query_research_reports
     (query_intraday L6 黄金范式抛 ToolError)· 故读不吞 DB 错。
- 红线 7 · 无 anthropic / openai · 纯 SQL。

⚠️ DEC-109 Phase 2 钦定(2026-06-02 · 用户拍板"本期加 PG reader 真接通命门#3")· 重大变更需用户当场拍板
详见 docs/decisions/DEC-109-v9-comprehensive-upgrade-blueprint-2026-06-02.md
"""

from __future__ import annotations

import datetime as _dt
import decimal as _decimal
from typing import Any, cast

from src.db.pool import db_session

# 镜像 migration 0008 research_reports 列(双层 parity 由 test 守护防漂移)
# 故意不选:info_code(PK 内部键)/ pdf_path / pdf_downloaded_at / created_at
# (digestion 原料只需 code/日期/机构/标题/评级/行业/EPS · 不暴露存储元数据)
_SELECT_COLS = (
    "code, publish_date, org, title, rating, rating_change, industry, "
    "eps_predict_this_year, eps_predict_next_year, eps_predict_two_year, "
    "report_type"  # DEC-117 §22 · stock 个股/industry 行业/strategy 策略
)


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    """date → ISO · Decimal(eps NUMERIC)→ float(防御序列化)."""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, (_dt.datetime, _dt.date)) or hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif isinstance(v, _decimal.Decimal):
            out[k] = _to_float(v)
        else:
            out[k] = v
    return out


# ---------- 评级变动派生(DEC-261 F3 D-3 · 2026-10-02)----------

#: 评级词 → 档位(高 = 看多)· 东财 `emRatingName` 实测取值:买入 / 增持 / 持有 / 中性(+ 空串 5,223 行)
#: 其余券商口径按同义收编;不认识的词 ⇒ None(不派生 · 不猜)
RATING_RANK: dict[str, int] = {
    "买入": 4,
    "强烈推荐": 4,
    "强推": 4,
    "推荐": 4,
    "增持": 3,
    "谨慎推荐": 3,
    "优于大市": 3,
    "跑赢行业": 3,
    "持有": 2,
    "中性": 2,
    "观望": 2,
    "与大市同步": 2,
    "减持": 1,
    "弱于大市": 1,
    "卖出": 0,
}


def rating_rank(rating: str | None) -> int | None:
    return RATING_RANK.get(str(rating or "").strip())


def derive_rating_change(prev_rating: str | None, rating: str | None) -> str | None:
    """同券商同票:上一份评级 → 本份评级 ⇒ 首次 / 维持 / 上调 / 下调 · 任一方不认识 ⇒ None.

    `prev_rating=None` 表示**该券商此前没覆盖过这只票**(真「首次」);本份评级为空 ⇒ None(没有可派生的东西)。
    东财接口的 `emRatingChange` 字段 12,175 行全空(DEC-261 盘点),所以这列从 2026-10-02 起由本函数派生并回填。
    """
    cur = rating_rank(rating)
    if cur is None:
        return None
    if prev_rating is None or str(prev_rating).strip() == "":
        return "首次"
    prev = rating_rank(prev_rating)
    if prev is None:
        return None
    if cur > prev:
        return "上调"
    if cur < prev:
        return "下调"
    return "维持"


def previous_rating(conn: Any, code: str, org: str, before: Any) -> str | None:
    """同券商同票、发布日早于 before 的最近一份评级(空串当没有)· 读不到返 None."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT rating FROM research_reports WHERE code = %s AND org = %s AND publish_date < %s "
            "AND rating IS NOT NULL AND rating <> '' ORDER BY publish_date DESC, info_code DESC LIMIT 1",
            (code, org, before),
        )
        row = cur.fetchone()
    if not row:
        return None
    return str(row[0] if not isinstance(row, dict) else row["rating"])


# ---------- 只读查询(空表 → [] · DB 错传播 · MCP 工具 wrap ToolError L6)----------


def query_research_reports(
    industry: str | None = None,
    days: int = 30,
    rating_change: str | None = None,
    code: str | None = None,
    limit: int = 100,
    report_type: str | None = None,
    group_by: str | None = None,
) -> list[dict[str, Any]]:
    """近 N 天研报查询 · publish_date 倒序(最新优先)· 漏斗1 digestion 原料源.

    - group_by='industry':**服务端聚合的研报覆盖密度**(ISSUE-0816R 治本 · 2026-08-17)
      每行 industry/n_reports/n_orgs/n_codes/n_days/first_publish_date/last_publish_date
      + aggregate_mode='industry' · 按 n_reports DESC。
      🔴 **为什么必须服务端算**:ICR spec 把「行业研报覆盖密度」当判新主线的三根支柱之一,
      而明细档的 `limit` 上限只有 500、抓取侧分页上限 2000(真核 90 天 industry/strategy
      **都正好停在 2000**)⇒ 按返回条数算密度,分母是被截断的,窗口拉宽也不变。
      与阶段 1 项2「估值分位服务端算」同型:密度在 PG 里算完再返,既不触顶也不搬数据。
    - days:publish_date ≥ CURRENT_DATE - days(PG tz=UTC+8 · clamp 1-365)
    - industry:精确匹配券商研报行业标签(None=全行业 · 先无过滤扫近端拿真标签再精筛)
    - rating_change:精确匹配评级变化(首次/维持/上调/下调 · 上调=共识上修信号 · None=全部)
    - code:精确匹配单股 6 位(None=全市场 · 行业/策略研报 code='XXXXXX')
    - report_type:'stock' 个股 / 'industry' 行业(产业链 lead-lag)/ 'strategy' 策略(宏观)· None=全部(DEC-117 §22)
    - limit:返回行数上限(clamp 1-500)
    空表自然返 [] · DB 错**传播**(MCP 工具 wrap MCPServerError · L6 不裸返 [] 伪造"无研报")。
    """
    days = max(1, min(int(days), 365))
    limit = max(1, min(int(limit), 500))
    if group_by is not None and group_by != "industry":
        raise ValueError(
            f"group_by 目前只支持 None(明细)或 'industry'(密度聚合)· 收到 {group_by!r}"
        )
    where = ["publish_date >= CURRENT_DATE - %(days)s"]
    params: dict[str, Any] = {"days": days, "limit": limit}
    if industry:
        where.append("industry = %(industry)s")
        params["industry"] = industry
    if rating_change:
        where.append("rating_change = %(rating_change)s")
        params["rating_change"] = rating_change
    if code:
        where.append("code = %(code)s")
        params["code"] = code
    if report_type:
        where.append("report_type = %(report_type)s")
        params["report_type"] = report_type
    if group_by == "industry":
        # 空串 industry 归 NULL 再排除:0816F 修好前存量里有一批空串行,当成一个「空行业」聚合会误导
        where.append("industry IS NOT NULL AND industry <> ''")
        sql = (
            "SELECT industry, count(*) AS n_reports, count(DISTINCT org) AS n_orgs, "  # noqa: S608
            "count(DISTINCT code) AS n_codes, count(DISTINCT publish_date) AS n_days, "
            "min(publish_date) AS first_publish_date, max(publish_date) AS last_publish_date "
            f"FROM research_reports WHERE {' AND '.join(where)} GROUP BY industry "
            "ORDER BY n_reports DESC, industry LIMIT %(limit)s"
        )
        with db_session() as conn, conn.execute(sql, params) as cur:
            rows = [_serialize_row(cast(dict, r)) for r in cur.fetchall()]
        for r in rows:
            r["aggregate_mode"] = "industry"
            r["window_days_requested"] = days
        return rows
    sql = (
        f"SELECT {_SELECT_COLS} FROM research_reports "
        f"WHERE {' AND '.join(where)} "
        "ORDER BY publish_date DESC, org "
        "LIMIT %(limit)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        return [_serialize_row(cast(dict, r)) for r in cur.fetchall()]


def count_total() -> int:
    """research_reports 总行数(真测 verify 用)· DB 错传播."""
    with (
        db_session() as conn,
        conn.execute("SELECT COUNT(*) AS n FROM research_reports") as cur,
    ):
        row = cur.fetchone()
        return int(cast(dict, row).get("n") or 0) if row else 0


__all__ = [
    "count_total",
    "query_research_reports",
]
