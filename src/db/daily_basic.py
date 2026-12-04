"""DEC-117 · daily_basic 每日指标读取(DEC-230 D1 起 iFinD 15:30 全市场单写 · 历史段按 iFinD 回补)

tushare `daily_basic`(全市场 pe/pe_ttm/pb/ps_ttm/总市值/流通市值/换手/量比/股息率)·
替腾讯反爬当**铁律12 mcap/PE_TTM verify** + **估值分位(维度10)** 真数据底座。

单位(写入时已归一 · 见 alembic 0047):
- total_mv_yi / circ_mv_yi = 亿 · total/float/free_share = 股
- pe/pe_ttm/pb/ps/ps_ttm = 倍 · dv_ttm/turnover_rate(_f) = % · close = 元
- 静态股息率 `dv_ratio` 不输出:iFinD 无对应口径,用户2026-09-17 拍板不另接源(DEC-230 §8.2 `#683`)· 用 `dv_ttm`

L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。

---

## ⭐ 阶段 1 项2(2026-08-16)· `valuation_percentile()` —— 治 ISSUE-0815D

**病**:「个股 PB/PS 历史分位**连续四单全部取不到**」(603903 / XXXXXX / XXXXXX / 600353 · **4/4**)。

**开工前量化(纪律:答不出「那个数会从多少变到多少」就是没找到真因)** —— 三个候选病因逐个测:

| 候选 | 实测 | 判定 |
|---|---|---|
| ① 返回体真的超上限 | `days_back=365` → **241 行 · ~100,000 字符 ≈ 33,000 token**;120d → 81 行 · 33,000 字符 ≈ 11,000 token | ✅ 成立(**这就是 120d 降级能跑通的原因**) |
| ② 字段太多 | 单行 **403~421 字符 / ~19 字段**;只留 date+pe+pb+ps 约 60 字符 ⇒ 365 行约 7,300 token | ✅ 也成立,但**只治标** |
| ③ **消费方要的根本不是序列** | 它要的是**一个数**(「现在的 PE 在自身历史第几分位」) | 🔴 **真因** |

🔴 **压死骆驼的是工具自己的 description**:它此前明写
「**估值分位需自取时间序列(days_back=365)算当前 pe_ttm/pb 历史百分位**」——
**契约主动指示消费方去做那件必然失败的事**。机器①(生产方与消费方之间只有约定没有契约)
在这里的形态不是「约定缺失」,是**约定本身是错的**。

**为什么服务端算而不是给全量让 LLM 自己算**(这条比省 token 重要):
`PERCENT_RANK()` 算出来的分位是 **L1 机器真值**(可复现);LLM 手算出来的是 **L3 判断**。
同一个概念用两条路产出、落在两个质量层 —— 那正是机器③ 的定义。
而系统里**已经有一份 L1 实现**(`evidence_pack.py` 的 `PERCENT_RANK() OVER (PARTITION BY code ...)`,
落 `pack.seg5_valuation.pe_pctile_365`),只是它只覆盖证据包那 200 只宇宙、
且 17:00 覆盖流水线跑的时候当天的包还没 build(20:08)。⇒ 本函数把同一口径开放给任意 code。

### 三条如实回报(不许静默平均掉)

1. **窗口拿不满就说拿不满**:窗口以表内实际最早日为准。`daily_basic_daily` 起点 **2024-01-02**(真核 @2026-08-16 ·
   3,421,952 行 / N 只)是**回补到哪儿为止,源端并非没有更早的**(2026-10-30 真调 `daily_basic(ts_code='XXXXXX',
   start_date='20190101', end_date='20231229')` 返 1,214 行 · 2019-01-02 起 ⇒ 补深度另批做,补后表最早日自然前移);回补前最多约 2.5 年,ISSUE 标题的「**五年**分位」按实际窗口说,
   返回体里 `window_requested_days` vs `window_actual_days` 必须都在。
2. **覆盖率必须显式**:`XXXXXX` 近 631 个交易日里 **`pe_ttm` 只有 75 天为正(N)**
   —— 亏损期 PE 无估值意义。拿那 75 天算「PE 分位」= **只在盈利期里比**,系统性偏乐观。
   (DEC-230 D1 起 iFinD 对亏损股给**负** PE,tushare 时代存空;比率类指标一律只拿 **>0** 的日子算分位。)
   ⇒ 返 `coverage_pct`,低于阈值标 `reliable=false` **并写明理由**,不是悄悄给个数。
3. **样本不足不编数**:`n < _PCTILE_MIN_N` 一律 `reliable=false`。
   (与 `query_sw_industry_valuation` 的 `percentile_reliable=false` 同族语义。)
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from src.core.const_probe import probe_gate, probe_limit
from src.db.pool import db_session

_SELECT_COLS = (
    "code, trade_date, close, turnover_rate, turnover_rate_f, volume_ratio, "
    "pe, pe_ttm, pb, ps, ps_ttm, dv_ttm, "
    "total_share, float_share, free_share, total_mv_yi, circ_mv_yi, source_vendor"
)


def _ser(v: Any) -> Any:
    """Decimal → float · date → ISO(LLM 友好 + JSON 安全)"""
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


#: series 模式单次最多返回的行数 · **按实测定,不拍脑袋**:单行 403~421 字符 ⇒
#: 180 行 ≈ 75,000 字符 ≈ 25,000 token,贴着常见 MCP 返回上限但不越过。
#: 🔴 超出**不静默截断** —— 追加一行 `_meta` 如实说「截了多少、还有多少、该改用哪个模式」
#: (机器①:静默返空/静默截断是主要危害形态)。已登记 constant_registry(阶段 0 D 项)。
_SERIES_MAX_ROWS = 180

#: 分位可信的最小样本 · 低于它 `reliable=false` 并写明理由(不编数)
_PCTILE_MIN_N = 60
_PCTILE_MIN_COVERAGE = 0.60

#: 比率类估值指标 ≤0 = 亏损 / 净资产为负(iFinD 给负值)⇒ 分位只在 >0 的日子里比,当期 ≤0 分位不适用
_POSITIVE_ONLY: frozenset[str] = frozenset({"pe_ttm", "pb", "ps_ttm"})

#: 参与分位计算的指标 → (列名, 中文名)· 只放**估值/规模**类,不放换手量比(那是交易面不是估值面)
_PCTILE_METRICS: tuple[tuple[str, str], ...] = (
    ("pe_ttm", "市盈率TTM"),
    ("pb", "市净率"),
    ("ps_ttm", "市销率TTM"),
    ("dv_ttm", "股息率TTM"),
    ("total_mv_yi", "总市值"),
)


def query_daily_basic(code: str, days_back: int = 30) -> list[dict[str, Any]]:
    """单股 daily_basic 每日指标时间序列(trade_date DESC)

    Args:
        code: 6 位股票代码
        days_back: 回溯天数(默认 30 · 上限 365)
    Returns:
        list[dict](trade_date DESC)· 每条含 _SELECT_COLS 字段。空 list = 窗口内无数据。
        🔴 行数超 `_SERIES_MAX_ROWS` 时**截断并追加一行 `_meta`**(不静默截断 · ISSUE-0815D)。
    """
    days_back = max(1, min(days_back, 365))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()
    sql = (
        f"SELECT {_SELECT_COLS} FROM daily_basic_daily "  # noqa: S608 · 列名常量非用户输入
        "WHERE code = %s AND trade_date >= %s ORDER BY trade_date DESC"
    )
    with db_session() as conn, conn.execute(sql, (code, cutoff)) as cur:
        rows = cur.fetchall()
    out = [{k: _ser(v) for k, v in dict(r).items()} for r in rows]
    probe_limit(
        "daily_basic.SERIES_MAX_ROWS", got=len(out), limit=_SERIES_MAX_ROWS
    )  # ISSUE-0817C 轨2
    if len(out) > _SERIES_MAX_ROWS:
        total = len(out)
        out = out[:_SERIES_MAX_ROWS]
        out.append(
            {
                "_meta": "truncated",
                "returned": _SERIES_MAX_ROWS,
                "available": total,
                "reason": (
                    f"{total} 行约 {total * 410:,} 字符会超返回上限"
                    f"(ISSUE-0815D 实证:365 天 241 行 ≈ N token,四单 4/4 全失败)"
                ),
                "hint": "算估值分位改用 valuation_percentile / mode='percentile' —— 服务端算好只返一个数",
            }
        )
    return out


def valuation_percentile(code: str, days_back: int = 365) -> dict[str, Any]:
    """单股**估值分位**(服务端 `PERCENT_RANK()` 算 · L1 机器真值 · 治 ISSUE-0815D)

    与 `evidence_pack` 的 `pe_pctile_365` **同口径**(`PERCENT_RANK() OVER (PARTITION BY code)`),
    区别只在:那份只覆盖证据包 200 只宇宙且 20:08 才有,本函数对任意 code 随时可算。

    Args:
        code: 6 位股票代码
        days_back: 回溯**日历**天(默认 365 · 上限 1825)。⚠️ 表最早 2024-01-02,
                   要更长的窗只会拿到实际有的那段 —— 返回体里 requested / actual 都给。
    Returns:
        dict · 每个指标带 `pctile / current / n / coverage_pct / reliable / unreliable_reason`
        + min/p25/median/p75/max。**不返任何原始序列**。
    """
    days_back = max(30, min(days_back, 1825))
    cutoff = (datetime.now(UTC) - timedelta(days=days_back)).date()

    # 🔴 仅信任常量拼接(列名来自 `_PCTILE_METRICS` 模块常量,无用户输入)· 铁律 38③:内无裸 `%`
    # ⚠️ 两侧都必须带表别名:`w` 与 `cur` 列名完全相同,不加前缀 PG 直接抛 AmbiguousColumn
    def _v(alias: str, c: str) -> str:
        # 比率类只取 >0(亏损 / 负净资产不进分位样本,也不当「当期值」去比)
        if c in _POSITIVE_ONLY:
            return f"(CASE WHEN {alias}.{c} > 0 THEN {alias}.{c} END)"
        return f"{alias}.{c}"

    metric_sql = ", ".join(
        f"count({_v('w', c)}) AS n_{c}, "
        f"min({_v('w', c)}) AS min_{c}, max({_v('w', c)}) AS max_{c}, "
        f"percentile_cont(0.25) WITHIN GROUP (ORDER BY {_v('w', c)}) AS p25_{c}, "
        f"percentile_cont(0.50) WITHIN GROUP (ORDER BY {_v('w', c)}) AS med_{c}, "
        f"percentile_cont(0.75) WITHIN GROUP (ORDER BY {_v('w', c)}) AS p75_{c}, "
        # 分位 = 窗口内**严格小于当前值**的天数占比(与 PERCENT_RANK 同义,且当前值取自最新行)
        f"avg(CASE WHEN {_v('w', c)} < {_v('cur', c)} THEN 1.0 ELSE 0.0 END) "
        f"  FILTER (WHERE {_v('w', c)} IS NOT NULL) AS pct_{c}"
        for c, _ in _PCTILE_METRICS
    )
    cur_cols = ", ".join(f"cur.{c} AS {c}" for c, _ in _PCTILE_METRICS)
    group_cols = ", ".join(f"cur.{c}" for c, _ in _PCTILE_METRICS)
    sql = f"""
        WITH w AS (
            SELECT * FROM daily_basic_daily WHERE code = %(code)s AND trade_date >= %(cutoff)s
        ), cur AS (
            SELECT * FROM w ORDER BY trade_date DESC LIMIT 1
        )
        SELECT (SELECT count(*) FROM w) AS rows_n,
               (SELECT min(trade_date) FROM w) AS lo,
               (SELECT max(trade_date) FROM w) AS hi,
               cur.trade_date AS as_of, {cur_cols},
               {metric_sql}
        FROM w, cur GROUP BY cur.trade_date, {group_cols}
    """  # noqa: S608 · 列名全部来自模块常量
    with db_session() as conn, conn.execute(sql, {"code": code, "cutoff": cutoff}) as c:
        row = c.fetchone()
    if row is None:
        return {
            "code": code,
            "as_of": None,
            "rows_n": 0,
            "metrics": {},
            "notes": ["窗口内该 code 无 daily_basic 数据(新股 / 长期停牌 / 代码错)——**不是故障**"],
        }
    r = {k: _ser(v) for k, v in dict(row).items()}
    rows_n = int(r.get("rows_n") or 0)
    lo, hi = r.get("lo"), r.get("hi")

    metrics: dict[str, Any] = {}
    for col, cn in _PCTILE_METRICS:
        n = int(r.get(f"n_{col}") or 0)
        cov = (n / rows_n) if rows_n else 0.0
        current = r.get(col)
        reasons: list[str] = []
        # 🔴 **当前值缺失时分位必须是 None,不是 0** —— 首跑当场撞见:603903 当期无 `pe_ttm`
        # (亏损),`CASE WHEN w.pe_ttm < cur.pe_ttm` 全为 NULL,`avg(...)` 返回 0.0,
        # 卡面就会读成「PE 分位 0.0 = 一年最便宜」。**那是把缺数据读成了极端结论**,
        # 恰是本函数存在的理由(机器①)的反面教材,所以在此显式拦掉。
        nonpositive = col in _POSITIVE_ONLY and current is not None and float(current) <= 0
        pctile = (
            round(float(r[f"pct_{col}"]), 4)
            if (current is not None and not nonpositive and r.get(f"pct_{col}") is not None)
            else None
        )
        if current is None:
            reasons.append("当期无该指标值(无数据 / 未分红 ⇒ 无股息率)· 分位不适用")
        elif nonpositive:
            reasons.append("当期 ≤0(TTM 亏损 / 净资产为负)· 估值分位不适用")
        probe_gate(
            "daily_basic.PCTILE_MIN_N",
            value=float(n),
            threshold=float(_PCTILE_MIN_N),
            hit=n < _PCTILE_MIN_N,
        )
        probe_gate(
            "daily_basic.PCTILE_MIN_COVERAGE",
            value=float(cov),
            threshold=_PCTILE_MIN_COVERAGE,
            hit=cov < _PCTILE_MIN_COVERAGE,
        )
        if n < _PCTILE_MIN_N:
            reasons.append(f"样本 n={n} < {_PCTILE_MIN_N}")
        if cov < _PCTILE_MIN_COVERAGE:
            reasons.append(
                f"窗口内仅 {cov:.1%} 的交易日有值(n={n}/{rows_n})"
                f"—— 该分位**只在有值的那些日子里比**,方向性偏差"
            )
        metrics[col] = {
            "name_cn": cn,
            "current": current,
            "pctile": pctile,
            "n": n,
            "coverage_pct": round(cov * 100, 1),
            "reliable": not reasons,
            "unreliable_reason": ("；".join(reasons) or None),
            "min": r.get(f"min_{col}"),
            "p25": r.get(f"p25_{col}"),
            "median": r.get(f"med_{col}"),
            "p75": r.get(f"p75_{col}"),
            "max": r.get(f"max_{col}"),
        }

    actual_days = None
    if lo and hi:
        actual_days = (datetime.fromisoformat(str(hi)) - datetime.fromisoformat(str(lo))).days
    notes = [
        "分位 = 窗口内严格低于当前值的交易日占比(服务端 SQL 算 · **L1 机器真值,可复现**)",
    ]
    if actual_days is not None and actual_days < days_back * 0.9:
        notes.append(
            f"🔴 **窗口没拿满**:请求 {days_back} 天,实得 {actual_days} 天({lo} ~ {hi})。"
            f"窗口以表内这只票实际最早日为准(`daily_basic_daily` 当前最早 2024-01-02 只是**回补到哪儿为止**,源端并非没有更早的 ——"
            f"2026-10-30 真调 `daily_basic(ts_code='XXXXXX', start_date='20190101', end_date='20231229')` 返 N 行)"
            f"⇒ **按实际 {actual_days} 天读,不要当请求的 {days_back} 天分位用**。"
        )
    bad = [m["name_cn"] for m in metrics.values() if not m["reliable"]]
    if bad:
        notes.append(f"⚠️ 不可信指标:{'、'.join(bad)}(逐条理由见 `unreliable_reason`)")
    return {
        "code": code,
        "as_of": r.get("as_of"),
        "window_requested_days": days_back,
        "window_actual_days": actual_days,
        "window_from": lo,
        "window_to": hi,
        "rows_n": rows_n,
        "metrics": metrics,
        "notes": notes,
    }


__all__ = ["query_daily_basic", "valuation_percentile"]
