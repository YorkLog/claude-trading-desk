"""公募基金季报持仓 · 机构拥挤度读取(DEC-173 收尾批 · 2026-08-08)

## 为什么现在才有读方

`fund_portfolio_quarterly` 从 0071(DEC-125)建表起就在写,到 2026-08-08 已 **345,376 行 /
16,318 只基金 × 4,516 只股票 / 全零只有 7 行**,却**全仓零读方** —— 而
`company-fundamentals-comprehensive` 技能里白纸黑字写着「基金持仓:PG
`fund_portfolio_quarterly`」。方法论叫 LLM 去读一张**没有任何工具能读**的表:
这不是「数据没人用」,是「叫人做一件做不到的事」。本模块补上那把读的工具。

## 这张表能回答什么(别的信号回答不了的)

`chip_persona`(当日筹码)看的是**短周期博弈**,游资席位看的是**当日谁在打**。
两者都看不见**机构底仓有多厚** —— 而抱团越挤,风向一变踩踏越狠。

## ⚠️ 三条口径陷阱(不写清楚就会读出反向结论)

1. **只数会骗人**:真核 XXXXXX 某股 Q1→Q2 基金数 542→1229(**翻倍**),
   而持股量 **−27.2%**、占流通比 26.99%→19.20%(**−7.8pp**)——
   大基金在减、小基金在接。只看「持有基金数增加」会得出完全相反的结论。
   ⇒ 方向判读**一律以持股量/占流通比为准**,只数只用来看分散度。

2. **前十大口径**:季报只披露每只基金的**前十大重仓股**(真核两期 median=10)。
   某基金持有但没进它的前十大 ⇒ 本表看不见 ⇒ **占流通比是下界不是真值**。

3. **半年报/年报会换口径**:同一 `end_date=20260630`,7 月出的是二季报(前十大),
   8 月底出的半年报是**全部持仓**。口径一换,基金数会凭空暴涨 ——
   若不设防就会把「披露范围变了」误读成「机构大举加仓」。
   ⇒ 本模块每期算 `avg_holdings_per_fund` 并在两期口径不可比时**明说**,不静默。

4. **新一期是陆续入库的**(2026-10-28 实证):三季报 10-16 起逐只公告入库,10-27 夜 `20260930` 只有 N 只基金
   (上一前十大期 `20260331` 15,294 只)—— 「取最新一期」拿到的是一成样本,方向页「票级公募占流通中位」
   一夜从 15.4% / 21.8% 掉到 0.2% / 1.3%(研判场 10-27 夜 #1021 ⑤)。
   ⇒ 默认只认**入齐**的期(`period_complete`:基金数 ≥ 上一个同口径期的 `PERIOD_COMPLETE_MIN_RATIO`);
   没入齐的期照样能显式指定,但返回里明说。
"""

from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row

from src.db.pool import db_session

# 前十大口径下每只基金的持仓条数应 ≈10;明显高于此 ⇒ 该期已是全量披露(半年报/年报)
_TOPN_SCOPE_CEILING = 13.0

#: 报告期「入齐」= 基金数 ≥ 上一个同口径期基金数 × 本比例(口径陷阱 4)· 初值 0.9:同口径期之间基金总数季变在个位数百分比
#: (前十大期 20260331 15,294 只 · 全持仓期 20260630 16,077 只),一成以上的缺口只会是还在入库;没有上一同口径期 ⇒ 视为入齐
PERIOD_COMPLETE_MIN_RATIO = 0.9


def period_scope(avg_holdings_per_fund: Any) -> str:
    """`full`(半年报 / 年报全持仓)/ `top10`(季报前十大)· 与 `fund_sector_allocation._scope_of` 同一把尺."""
    return "top10" if float(avg_holdings_per_fund or 0) <= _TOPN_SCOPE_CEILING else "full"


def period_complete(periods: list[dict[str, Any]]) -> dict[str, tuple[bool, int | None]]:
    """{end_date: (入齐?, 上一同口径期基金数)}(纯函数 · `periods` = `list_report_periods` 新 → 旧)."""
    out: dict[str, tuple[bool, int | None]] = {}
    for i, p in enumerate(periods):
        sc = period_scope(p.get("avg_holdings_per_fund"))
        ref = next(
            (q for q in periods[i + 1 :] if period_scope(q.get("avg_holdings_per_fund")) == sc),
            None,
        )
        ref_n = int(ref["funds"]) if ref and ref.get("funds") is not None else None
        ok = ref_n is None or int(p.get("funds") or 0) >= PERIOD_COMPLETE_MIN_RATIO * ref_n
        out[str(p["end_date"])] = (ok, ref_n)
    return out


def latest_complete_period(periods: list[dict[str, Any]], scope: str | None = None) -> str | None:
    """最新一个入齐的报告期(纯函数 · `scope` = full / top10 / None 不限)· 没有 ⇒ None."""
    done = period_complete(periods)
    for p in periods:
        ed = str(p["end_date"])
        if done[ed][0] and (scope is None or period_scope(p.get("avg_holdings_per_fund")) == scope):
            return ed
    return None


# 占流通比分档(Σ stk_float_ratio · 公募合计持有占流通股本 %)
_CROWDING_TIERS: tuple[tuple[float, str], ...] = (
    (30.0, "极度拥挤"),
    (15.0, "拥挤"),
    (5.0, "中等"),
    (1.0, "轻"),
)


def _tier(float_pct: float | None) -> str:
    if float_pct is None:
        return "未知(占流通比缺)"
    for threshold, label in _CROWDING_TIERS:
        if float_pct >= threshold:
            return label
    return "机构冷落"


def _direction(d_funds: int | None, d_shares_pct: float | None) -> str:
    """只数 × 持股量的 2×2 —— 方向以**持股量**为准,只数只读分散度.

    只数↑ + 持股↓ = 筹码分散(大基金撤、小基金接)· 最容易被「基金数创新高」骗到的一格。
    """
    if d_shares_pct is None:
        return "无环比(上期无持仓或无上期)"
    up_n = (d_funds or 0) > 0
    if d_shares_pct >= 5:
        return "机构增配(只数同增)" if up_n else "集中持有(少数基金加大)"
    if d_shares_pct <= -5:
        return "筹码分散(大基金减 · 小基金接)" if up_n else "机构撤退"
    return "基本持平"


def list_report_periods(limit: int = 8) -> list[dict[str, Any]]:
    """可用报告期 + 每期口径指纹(avg_holdings_per_fund)· 供口径可比性判定."""
    sql = """
    WITH pf AS (
        SELECT end_date, fund_code, count(*) AS k
        FROM fund_portfolio_quarterly GROUP BY 1, 2
    )
    SELECT end_date,
           count(*) AS funds,
           sum(k) AS rows_total,
           round(avg(k), 2) AS avg_holdings_per_fund
    FROM pf GROUP BY end_date ORDER BY end_date DESC LIMIT %(limit)s
    """
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"limit": max(1, min(int(limit), 40))})
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        avg = float(r["avg_holdings_per_fund"] or 0)
        r["scope"] = "前十大重仓" if avg <= _TOPN_SCOPE_CEILING else "疑全量披露(半年报/年报)"
        r["avg_holdings_per_fund"] = avg
    return rows


_CROWDING_SQL = """
WITH cur AS (
    SELECT code, count(*) AS n, count(stk_float_ratio) AS fr_n,
           sum(amount) AS shares, sum(stk_float_ratio) AS float_pct,
           sum(mkv) AS mkv, sum(stk_mkv_ratio) AS nav_pct
    FROM fund_portfolio_quarterly WHERE end_date = %(cur)s
      AND (%(codes)s::text[] IS NULL OR code = ANY(%(codes)s))
    GROUP BY code
),
prev AS (
    SELECT code, count(*) AS n, sum(amount) AS shares, sum(stk_float_ratio) AS float_pct
    FROM fund_portfolio_quarterly WHERE end_date = %(prev)s
      AND (%(codes)s::text[] IS NULL OR code = ANY(%(codes)s))
    GROUP BY code
)
SELECT cur.code, s.name,
       cur.n AS fund_count, cur.fr_n AS float_pct_rows,
       round(cur.shares) AS shares_held,
       round(cur.float_pct, 2) AS float_pct,
       round(cur.mkv / 100000000.0, 3) AS mkv_yi,
       round(cur.nav_pct, 2) AS sum_nav_pct,
       prev.n AS fund_count_prev,
       round(prev.shares) AS shares_held_prev,
       round(prev.float_pct, 2) AS float_pct_prev
FROM cur LEFT JOIN prev ON prev.code = cur.code
LEFT JOIN stocks s ON s.code = cur.code
ORDER BY cur.n DESC
LIMIT %(limit)s
"""

_TOP_HOLDERS_SQL = """
SELECT fund_code, round(amount) AS shares, round(mkv / 100000000.0, 3) AS mkv_yi,
       stk_mkv_ratio AS pct_of_fund_nav, stk_float_ratio AS pct_of_float
FROM fund_portfolio_quarterly
WHERE code = %(code)s AND end_date = %(cur)s
ORDER BY mkv DESC NULLS LAST LIMIT %(top_n)s
"""


def query_fund_crowding(
    *,
    codes: list[str] | None = None,
    end_date: str | None = None,
    top_holders: int = 0,
    limit: int = 50,
) -> dict[str, Any]:
    """公募基金持仓拥挤度 + 环比方向(每股一行)· 报告期口径可比性一并返回.

    codes=None → 全市场按持有基金数降序(拥挤度榜)· end_date=None → 最新报告期。
    top_holders>0 → 每股附前 N 大持有基金(按持仓市值)。
    """
    # ⚠️ 返回 shape 三条分支必须一致(空表 / 报告期不存在 / 正常):消费侧只认一套键。
    # 首版把空分支写成 `note` 单数、正常分支写成 `notes` 列表 —— 被单测当场抓出:
    # 同一个工具返两种形状 = 消费方要写两套判断,迟早漏一种。
    periods = list_report_periods(limit=8)
    if not periods:
        return {
            "end_date": None,
            "prev_end_date": None,
            "rows": [],
            "notes": ["fund_portfolio_quarterly 无数据(表空 · 非故障:tushare 季报按季更新)"],
        }
    avail = [str(p["end_date"]) for p in periods]
    done = period_complete(periods)
    # 口径陷阱 4:不指定期 ⇒ 默认最新**入齐**的期(没入齐的期跳过并在 notes 里明说)
    cur_ed = str(end_date) if end_date else (latest_complete_period(periods) or avail[0])
    if cur_ed not in avail:
        return {
            "end_date": cur_ed,
            "prev_end_date": None,
            "rows": [],
            "notes": [f"报告期 {cur_ed} 无数据 · 可用报告期 {avail}"],
        }
    idx = avail.index(cur_ed)
    prev_ed = avail[idx + 1] if idx + 1 < len(avail) else None

    norm = [str(c).strip()[:6] for c in codes if str(c).strip()] if codes else None
    params = {
        "cur": cur_ed,
        "prev": prev_ed or "__none__",
        "codes": norm,
        "limit": max(1, min(int(limit), 500)),
    }
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_CROWDING_SQL, params)
        rows = [dict(r) for r in cur.fetchall()]
        if top_holders > 0:
            for r in rows:
                cur.execute(
                    _TOP_HOLDERS_SQL,
                    {"code": r["code"], "cur": cur_ed, "top_n": min(int(top_holders), 30)},
                )
                r["top_holders"] = [dict(x) for x in cur.fetchall()]

    cur_meta = periods[idx]
    prev_meta = periods[idx + 1] if prev_ed else None
    # ⚠️ 口径守卫:两期 avg_holdings_per_fund 分档不同 ⇒ 环比不可比(半年报全量 vs 季报前十大)
    comparable = bool(
        prev_meta
        and (float(cur_meta["avg_holdings_per_fund"]) <= _TOPN_SCOPE_CEILING)
        == (float(prev_meta["avg_holdings_per_fund"]) <= _TOPN_SCOPE_CEILING)
    )
    for r in rows:
        n, n_prev = int(r["fund_count"]), r.get("fund_count_prev")
        sh, sh_prev = r.get("shares_held"), r.get("shares_held_prev")
        d_funds = (n - int(n_prev)) if n_prev is not None else None
        d_shares_pct = (
            round(100.0 * (float(sh) - float(sh_prev)) / float(sh_prev), 1)
            if sh is not None and sh_prev is not None and float(sh_prev) != 0
            else None
        )
        fp = float(r["float_pct"]) if r.get("float_pct") is not None else None
        fp_prev = float(r["float_pct_prev"]) if r.get("float_pct_prev") is not None else None
        r["fund_count_delta"] = d_funds
        r["shares_delta_pct"] = d_shares_pct
        r["float_pct_delta"] = (
            round(fp - fp_prev, 2) if fp is not None and fp_prev is not None else None
        )
        r["crowding_tier"] = _tier(fp)
        r["direction"] = _direction(d_funds, d_shares_pct) if comparable else "环比不可比(口径变化)"
        # 诚实缺位:占流通比来自源字段,溢出行已置 NULL(见模块 docstring 陷阱 2)
        r["float_pct_coverage"] = round(100.0 * int(r["float_pct_rows"]) / n, 1) if n else None
    notes = [
        f"报告期 {cur_ed}(口径:{cur_meta['scope']} · avg {cur_meta['avg_holdings_per_fund']} 持仓/基金)",
        "占流通比 = Σ 各基金 stk_float_ratio · **前十大重仓口径 ⇒ 下界非真值**",
        "方向判读以持股量为准 —— 只数与持股量可反向(某股 Q2:只数+127% / 持股−27%)",
    ]
    if prev_ed:
        notes.append(
            f"环比基准 {prev_ed}(口径:{prev_meta['scope'] if prev_meta else '?'})"
            + ("" if comparable else " · ⚠️ 两期口径不同 → 环比已置「不可比」,不给方向")
        )
    else:
        notes.append("无上一报告期 → 无环比")
    skipped = [ed for ed in avail[:idx] if not done[ed][0]]
    if skipped:
        notes.append(
            "⚠️ 跳过未入齐的报告期 "
            + " · ".join(
                f"{ed}(基金 {periods[avail.index(ed)]['funds']} / 上一同口径期 {done[ed][1]})"
                for ed in skipped
            )
            + " —— 还在陆续入库,取它会把占流通比 / 基金数读小(口径陷阱 4)· 要看就显式传 end_date"
        )
    if not done[cur_ed][0]:
        notes.append(
            f"⚠️ 报告期 {cur_ed} 未入齐(基金 {cur_meta['funds']} / 上一同口径期 {done[cur_ed][1]})—— 占流通比 / 基金数是残缺样本,不当拥挤档读"
        )
    return {"end_date": cur_ed, "prev_end_date": prev_ed, "rows": rows, "notes": notes}
