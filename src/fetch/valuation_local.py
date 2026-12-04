"""估值本地复算(W1 拍板 1 · DEC-241 · 2026-09-25)—— `pe_ttm / pb / ps_ttm / dv_ttm` 不再向 iFinD 要历史

⚠️ DEC-241 钦定(2026-09-25 · 修订 DEC-230 原则 4:事实类与可复算量走本地 / tushare,iFinD 只负责日更与模型类)
重大变更需用户当场拍板 · 详见 docs/decisions/DEC-241-valuation-local-recompute-2026-09-25.md

## 为什么

估值历史回补每晚 21:10 用 iFinD 基础池逐码取 7 个时点指标(`ifind_history_drip` 估值段),现查还剩 605 个交易日
≈ 2,700 万点,基础池 500 万点 / 周 ⇒ 未来 7~8 周每周贴顶;09-17 与 09-23 两次烧穿都发生在这条链上。
而这四个数全是**可复算量**:分子 = 收盘 × 总股本(`daily_basic_daily` 每行都有 · tushare 认证列),
分母 = 财报(`financial_statements` · tushare 四表 · 2023Q1 起 · 零 iFinD 配额)与分红(`dividend_events` 2024-01 起全史)。

## 口径(逐项与 iFinD 对齐 · 2026-09-25 用 XXXXXX 的 09-22 iFinD 行反推验证四个数全部吻合)

| 列 | 算式 | 备注 |
|---|---|---|
| `pe_ttm` | 总市值 ÷ TTM 归母净利 | TTM = 上年 FY + 本年 YTD − 上年同期 YTD(最新期是年报时 = FY);**亏损为负**(tushare 存空 · iFinD 存负);上年 FY 或上年同期缺 ⇒ **NULL 不猜**(新股 / 北交所不足四季) |
| `pb` | 总市值 ÷ 最新一期**普通股股东权益**(MRQ · 归母权益 − 其他权益工具[永续债 / 优先股]) | 0264 对账后改:首轮 89.5% 的差全在有永续债的公司(601066 / 600755 / 600008 反推逐个吻合);权益 ≤ 0 ⇒ NULL |
| `ps_ttm` | 总市值 ÷ TTM 营业总收入 | 收入 ≤ 0 ⇒ NULL |
| `dv_ttm` | 以最新可用报告期末为锚往前滚 12 个月的**报告期**分红方案(每期取已公告的最高阶段 · **宣告即计入**)每股**税前**现金分红合计 ÷ 收盘 × 100 | 0264 对账后改:首轮 73.3% 的差 = 按除权日滚 12 个月与 iFinD 按报告期滚四期的差(600742 / 600819 / 002961 三例反推吻合);窗内无方案 ⇒ NULL(iFinD 同:09-22 5,567 行里 3,737 非空)|

**时点**:某个交易日只用 **公告日 ≤ 该日** 的报表(`announcement_date`);公告日缺时退**法定披露截止日**
(Q1 4-30 / Q2 8-31 / Q3 10-31 / 年报 次年 4-30)—— 只可能更晚,即更保守,`ann_basis='deadline'` 记在行上。
同 (code, 期) 重述以 yaml `dedup_latest` 取的最新 `f_ann_date` 版为准;用了哪一期记在 `fs_period` / `fs_avail_date`。

## 写到哪(三层 · 各自能单独重跑)

1. `valuation_pit_fundamentals`:每(code, 期)一行 · **全量重建**(9 万行 · 秒级)· 纯函数 `build_pit_rows` 可单测
2. `valuation_local_daily`:每(code, 交易日)一行 = 四个估值 + 依据 + 分子分母原值 · **所有交易日都算,含 iFinD 日更日**
   ⇒ 与 iFinD 行逐列对账的面就是这张表 JOIN `daily_basic_daily`(`parity_report`)
3. `daily_basic_daily` 估值四列 + `daily_quotes.pe_ttm / pb`:**只写 `source_vendor <> 'ifind'` 的行并标 `'local'`**
   (iFinD 15:30 日更行一字不动);`APPLY_ENABLED` 只在对账 ≥98.8% 之后为真(DEC-241 记读数)

## 与周一 06:30 覆盖重跑(`morning_backfill` vendor heal)的接缝

heal 的判据是「该日有 tushare 行 ∧ 无 iFinD 行」;本地写回后那天的行标 `local` ⇒ heal 判据同批扩成
`source_vendor IN ('tushare','local')`,断供日仍会在周一被 iFinD 日更行覆盖(定义相同 · 每日期 ≈ 7 万点 · 一周最多 3 天),
**历史段**(2024-01 起)不在 heal 的 10 天回看窗内 ⇒ 永远是 local,这正是拍板 1 要的:历史不再向 iFinD 要。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from collections import defaultdict
from decimal import Decimal
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

VENDOR = "local"
#: 对账闸(PLAN W1 1.3):与 iFinD 行逐列一致 ≥ 这个比例才允许写回 daily_basic_daily
PARITY_GATE_PCT = 98.8
#: 🔴 写回开关 —— 对账没过之前为 False(只算不写);过了在 DEC-241 记读数后翻 True。
#: 2026-09-25 第三轮对账(DEC-241 §2):真日更 09-17 ~ 09-22 四日 22,262 行 pe 99.82 / pb 99.91 / ps 99.55 / dv 99.81;
#: 含 drip 回补段的 07-07 ~ 09-22 五十六日 310,573 行 pe 99.00 / pb 99.66 / ps 98.89(dv 84.7 = iFinD 回补行的分红非时点)⇒ 开。
APPLY_ENABLED = True
#: 对账「一致」的判据:相对差 ≤ 0.1%(四位小数四舍五入的量级)或绝对差 ≤ 0.005
PARITY_REL_TOL = 0.001
PARITY_ABS_TOL = 0.005
#: 本地估值历史起点 = `daily_basic_daily` 最早日
LOCAL_HISTORY_START = _dt.date(2024, 1, 2)
#: iFinD **真日更**行的起点(DEC-230 切换日 15:30 写方)。此前的 iFinD 行是 21:10 drip 事后回补的:
#: pe / pb / ps 是时点指标(可当对账面),但 `dv_ttm` 用的是回补当时已知的分红方案(07-15 的行含 08-29 才公告的中报分红)
#: ⇒ 不是时点值 ⇒ **dv 的对账闸只认这一天起的行**;pe / pb / ps 两段都算。
IFIND_DAILY_SINCE = _dt.date(2026, 9, 17)
#: 每晚 job 回看几天(补漏 · 断供日 17:20 / 19:20 回落行要写)
JOB_LOOKBACK_DAYS = 10

_VALUATION_COLS = ("pe_ttm", "pb", "ps_ttm", "dv_ttm")


# ── 1 · 时点财报底座(纯函数 + 全量重建)────────────────────────


def disclosure_deadline(report_period: str) -> _dt.date:
    """法定披露截止日(公告日缺时的保守退路 · 只可能比真公告日晚)."""
    year = int(report_period[:4])
    q = report_period[-1]
    if q == "1":
        return _dt.date(year, 4, 30)
    if q == "2":
        return _dt.date(year, 8, 31)
    if q == "3":
        return _dt.date(year, 10, 31)
    return _dt.date(year + 1, 4, 30)


def period_end(report_period: str) -> _dt.date:
    """报告期末日(YYYYQn → 3-31 / 6-30 / 9-30 / 12-31)· 分红 TTM 窗口的锚."""
    year = int(report_period[:4])
    q = report_period[-1]
    if q == "1":
        return _dt.date(year, 3, 31)
    if q == "2":
        return _dt.date(year, 6, 30)
    if q == "3":
        return _dt.date(year, 9, 30)
    return _dt.date(year, 12, 31)


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def ttm_value(
    ytd_cur: float | None, fy_prev: float | None, ytd_prev: float | None, *, annual: bool
) -> float | None:
    """TTM = 上年 FY + 本年 YTD − 上年同期 YTD;最新期是年报时 = FY;缺任一 ⇒ None(不猜)."""
    if ytd_cur is None:
        return None
    if annual:
        return ytd_cur
    if fy_prev is None or ytd_prev is None:
        return None
    return fy_prev + ytd_cur - ytd_prev


def restated_prev(
    ytd_cur: float | None, yoy_pct: float | None, stored_prev: float | None
) -> float | None:
    """上年同期数 = **最新报告里的比较期数**(重述后),用报告自带的同比反推;反推不了退库里的原报数.

    为什么(0264 对账 · 2026-09-25):iFinD 的 TTM 用最新报告的「上年同期」列,而 tushare 期度行只有本期数 ——
    企业合并 / 重组 / 追溯调整后两者会差很多(XXXXXX 上年同期原报 N 万 vs 重述 N 万 ⇒ TTM N 万 vs N 万)。
    `fina_indicator.netprofit_yoy` 正是按报告自带比较数算的:yoy = (cur − prev) ÷ |prev| ⇒
    prev > 0 时 prev = cur ÷ (1 + y);prev < 0 时 prev = cur ÷ (1 − y)。两支都可能自洽,用库里原报数的符号定支
    (重述极少翻符号);11 个抽样 9 个逐位吻合 iFinD,翻符号的那种(600100)如实留差。
    """
    if ytd_cur is None or stored_prev is None:
        return stored_prev
    if yoy_pct is None:
        return stored_prev
    y = yoy_pct / 100.0
    if stored_prev > 0:
        denom = 1.0 + y
    elif stored_prev < 0:
        denom = 1.0 - y
    else:
        return stored_prev
    if abs(denom) < 1e-9:
        return stored_prev
    implied = ytd_cur / denom
    # 符号与原报不一致 = 这一支不自洽(或真翻了符号)⇒ 退原报数,不猜
    if (implied > 0) != (stored_prev > 0):
        return stored_prev
    return implied


def build_pit_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`financial_statements` 行 → 每(code, 期)一行时点底座(纯函数).

    输入行至少含 code / report_period / announcement_date / net_profit / revenue / shareholders_equity;
    有 net_profit_yoy_pct / revenue_yoy_pct 时上年同期按重述数反推(`restated_prev`)。
    """
    by_code: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        by_code[str(r["code"])][str(r["report_period"])] = r
    out: list[dict[str, Any]] = []
    for code, periods in by_code.items():
        for period, r in periods.items():
            year, q = int(period[:4]), period[-1]
            annual = q == "4"
            fy_prev_row = periods.get(f"{year - 1}Q4")
            ytd_prev_row = periods.get(f"{year - 1}Q{q}")
            ytd_np = _f(r.get("net_profit"))
            fy_prev_np = _f(fy_prev_row.get("net_profit")) if fy_prev_row else None
            ytd_prev_np = restated_prev(
                ytd_np,
                _f(r.get("net_profit_yoy_pct")),
                _f(ytd_prev_row.get("net_profit")) if ytd_prev_row else None,
            )
            ytd_rev = _f(r.get("revenue"))
            fy_prev_rev = _f(fy_prev_row.get("revenue")) if fy_prev_row else None
            ytd_prev_rev = restated_prev(
                ytd_rev,
                _f(r.get("revenue_yoy_pct")),
                _f(ytd_prev_row.get("revenue")) if ytd_prev_row else None,
            )
            ann = r.get("announcement_date")
            equity_raw = _f(r.get("shareholders_equity"))
            oth = _f(r.get("other_equity_instruments"))
            # 0264:PB 分母 = 普通股股东权益 = 归母权益 − 其他权益工具(永续债 / 优先股 · iFinD 口径 ·
            #   601066 12.57e10 − 3.82e10 = 8.76e10 = iFinD 反推值);列缺(旧行未重取)按 0 处理并如实留 NULL 痕
            equity = (equity_raw - (oth or 0.0)) if equity_raw is not None else None
            out.append(
                {
                    "code": code,
                    "report_period": period,
                    "period_end": period_end(period),
                    "avail_date": ann or disclosure_deadline(period),
                    "ann_basis": "announced" if ann else "deadline",
                    "ttm_net_profit_wan": ttm_value(ytd_np, fy_prev_np, ytd_prev_np, annual=annual),
                    "ttm_revenue_wan": ttm_value(ytd_rev, fy_prev_rev, ytd_prev_rev, annual=annual),
                    "equity_wan": equity,
                    "other_equity_instruments_wan": oth,
                    "ytd_net_profit_wan": ytd_np,
                    "fy_prev_net_profit_wan": fy_prev_np,
                    "ytd_prev_net_profit_wan": ytd_prev_np,
                }
            )
    return out


_SQL_FS_ROWS = """
SELECT f.code, f.report_period, f.announcement_date, f.net_profit, f.revenue, f.shareholders_equity,
       f.other_equity_instruments, f.net_profit_yoy_pct, f.revenue_yoy_pct
FROM financial_statements f
JOIN stocks s ON s.code = f.code
WHERE f.report_period >= '2022Q1'
"""


def rebuild_pit_fundamentals(conn: Any) -> dict[str, int]:
    """全量重建 `valuation_pit_fundamentals`(宇宙 = `stocks` · 8 开头新三板段码自然被过滤)."""
    with conn.execute(_SQL_FS_ROWS) as cur:
        rows = [dict(r) for r in cur.fetchall()]
    pit = build_pit_rows(rows)
    cols = (
        "code",
        "report_period",
        "period_end",
        "avail_date",
        "ann_basis",
        "ttm_net_profit_wan",
        "ttm_revenue_wan",
        "equity_wan",
        "other_equity_instruments_wan",
        "ytd_net_profit_wan",
        "fy_prev_net_profit_wan",
        "ytd_prev_net_profit_wan",
    )
    with conn.transaction():
        conn.execute("DELETE FROM valuation_pit_fundamentals")
        with conn.cursor().copy(
            f"COPY valuation_pit_fundamentals ({', '.join(cols)}) FROM STDIN"
        ) as cp:
            for p in pit:
                cp.write_row(tuple(p[c] for c in cols))
    n_ttm = sum(1 for p in pit if p["ttm_net_profit_wan"] is not None)
    n_deadline = sum(1 for p in pit if p["ann_basis"] == "deadline")
    logger.info(
        f"valuation_local · pit 重建 {len(pit)} 行 · ttm 可算 {n_ttm} · 公告日缺退截止日 {n_deadline}"
    )
    return {"pit_rows": len(pit), "ttm_rows": n_ttm, "deadline_rows": n_deadline}


# ── 2 · 某日本地估值(SQL 集合运算)───────────────────────────


_SQL_COMPUTE_DAY = """
WITH b AS (
    SELECT code, trade_date, close,
           COALESCE(total_share * close, total_mv_yi * 1e8) AS mv
    FROM daily_basic_daily
    WHERE trade_date = %(d)s
),
x AS (
    SELECT b.code, b.trade_date, b.close, b.mv,
           f.report_period, f.avail_date, f.ann_basis,
           f.ttm_net_profit_wan, f.ttm_revenue_wan, f.equity_wan,
           dv.div12
    FROM b
    LEFT JOIN LATERAL (
        SELECT p.report_period, p.period_end, p.avail_date, p.ann_basis,
               p.ttm_net_profit_wan, p.ttm_revenue_wan, p.equity_wan
        FROM valuation_pit_fundamentals p
        WHERE p.code = b.code AND p.avail_date <= b.trade_date
        ORDER BY p.report_period DESC, p.avail_date DESC
        LIMIT 1
    ) f ON TRUE
    -- 分红 TTM = iFinD 口径(0264 对账后改):以最新可用报告期末为锚,往前滚 12 个月的**报告期**分红方案
    --   (end_date ∈ (period_end − 1y, period_end]),每个报告期取截至当日已公告的最高阶段(实施 > 股东大会通过 > 预案 > 预披露),
    --   **宣告即计入**(不等除权)。09-22 对账实证:600742 = FY2025 0.10 + 2025Q3 0.14 + 2026H1 0.15(实施公告 08-29 · 除权 09-30)。
    --   每个报告期取**截至当日最新公告**的那一版(同日多版按 实施 > 股东大会通过 > 预案 > 预披露);
    --   同一笔分红在 tushare 里可能以「特别分红 end_date=公告日」再记一行(601918 / 601952)⇒ 按 除权日(缺则 公告日+金额)去重;
    --   CDR(689 段 · 九号公司)每股分红按 1:10 换成每份 CDR。
    LEFT JOIN LATERAL (
        SELECT sum(u.cash_div_tax) AS div12
        FROM (
            SELECT DISTINCT ON (COALESCE(t.ex_date, t.ann_date::text || '|' || t.cash_div_tax::text))
                   t.cash_div_tax
            FROM (
                SELECT DISTINCT ON (e.end_date) e.end_date, e.cash_div_tax, e.ex_date, e.ann_date
                FROM dividend_events e
                WHERE e.code = b.code
                  AND e.cash_div_tax IS NOT NULL
                  AND e.ann_date IS NOT NULL AND e.ann_date <= b.trade_date
                  AND e.end_date ~ '^[0-9]{8}$'
                  AND to_date(e.end_date, 'YYYYMMDD') >  f.period_end - INTERVAL '1 year'
                  AND to_date(e.end_date, 'YYYYMMDD') <= f.period_end
                ORDER BY e.end_date,
                         e.ann_date DESC,
                         CASE btrim(e.div_proc) WHEN '实施' THEN 0 WHEN '股东大会通过' THEN 1
                                                WHEN '预案' THEN 2 WHEN '预披露' THEN 3 ELSE 4 END
            ) t
            ORDER BY COALESCE(t.ex_date, t.ann_date::text || '|' || t.cash_div_tax::text), t.end_date DESC
        ) u
    ) dv ON TRUE
)
INSERT INTO valuation_local_daily (
    code, trade_date, close, mv_yi, pe_ttm, pb, ps_ttm, dv_ttm,
    ttm_net_profit_wan, ttm_revenue_wan, equity_wan, div12m_per_share,
    fs_period, fs_avail_date, ann_basis, computed_at
)
SELECT code, trade_date, close,
       round(mv / 1e8, 4),
       CASE WHEN ttm_net_profit_wan IS NOT NULL AND ttm_net_profit_wan <> 0 AND mv > 0
            THEN round(mv / (ttm_net_profit_wan * 1e4), 4) END,
       CASE WHEN equity_wan IS NOT NULL AND equity_wan > 0 AND mv > 0
            THEN round(mv / (equity_wan * 1e4), 4) END,
       CASE WHEN ttm_revenue_wan IS NOT NULL AND ttm_revenue_wan > 0 AND mv > 0
            THEN round(mv / (ttm_revenue_wan * 1e4), 4) END,
       CASE WHEN div12 IS NOT NULL AND div12 > 0 AND close > 0
            THEN round((CASE WHEN code LIKE '689%%' THEN div12 / 10 ELSE div12 END) / close * 100, 4) END,
       ttm_net_profit_wan, ttm_revenue_wan, equity_wan,
       CASE WHEN code LIKE '689%%' THEN div12 / 10 ELSE div12 END,
       report_period, avail_date, ann_basis, now()
FROM x
ON CONFLICT (code, trade_date) DO UPDATE SET
    close = EXCLUDED.close, mv_yi = EXCLUDED.mv_yi,
    pe_ttm = EXCLUDED.pe_ttm, pb = EXCLUDED.pb, ps_ttm = EXCLUDED.ps_ttm, dv_ttm = EXCLUDED.dv_ttm,
    ttm_net_profit_wan = EXCLUDED.ttm_net_profit_wan, ttm_revenue_wan = EXCLUDED.ttm_revenue_wan,
    equity_wan = EXCLUDED.equity_wan, div12m_per_share = EXCLUDED.div12m_per_share,
    fs_period = EXCLUDED.fs_period, fs_avail_date = EXCLUDED.fs_avail_date, ann_basis = EXCLUDED.ann_basis,
    computed_at = now()
"""


def compute_day(conn: Any, d: _dt.date) -> int:
    """算并落 `valuation_local_daily` 一天(幂等 · 重跑覆盖)· 返回写入行数."""
    with conn.transaction():
        n = conn.execute(_SQL_COMPUTE_DAY, {"d": d}).rowcount
    return max(int(n or 0), 0)


# ── 3 · 写回 daily_basic_daily(只碰非 iFinD 行)+ 同步 daily_quotes ──


_SQL_APPLY_BASIC = """
UPDATE daily_basic_daily b SET
    pe_ttm = v.pe_ttm, pb = v.pb, ps_ttm = v.ps_ttm, dv_ttm = v.dv_ttm,
    source_vendor = %(vendor)s
FROM valuation_local_daily v
WHERE v.code = b.code AND v.trade_date = b.trade_date AND b.trade_date = %(d)s
  AND b.source_vendor IS DISTINCT FROM 'ifind'
"""

_SQL_SYNC_QUOTES = """
UPDATE daily_quotes q SET pe_ttm = b.pe_ttm, pb = b.pb
FROM daily_basic_daily b
WHERE b.trade_date = %(d)s AND q.trade_date = %(d)s AND q.code = b.code
  AND b.source_vendor = %(vendor)s
"""


def apply_day(conn: Any, d: _dt.date) -> dict[str, int]:
    """把本地值写回 `daily_basic_daily` 非 iFinD 行(标 local)并同步 `daily_quotes.pe_ttm / pb`."""
    with conn.transaction():
        basic = conn.execute(_SQL_APPLY_BASIC, {"d": d, "vendor": VENDOR}).rowcount
        quotes = conn.execute(_SQL_SYNC_QUOTES, {"d": d, "vendor": VENDOR}).rowcount
    return {"basic": max(int(basic or 0), 0), "quotes": max(int(quotes or 0), 0)}


# ── 4 · 与 iFinD 行逐列对账 ────────────────────────────────────


_SQL_PARITY = """
SELECT
    count(*)                                                        AS n_rows,
    count(DISTINCT b.trade_date)                                    AS n_days,
    {cols}
FROM daily_basic_daily b
JOIN valuation_local_daily v ON v.code = b.code AND v.trade_date = b.trade_date
WHERE b.source_vendor = 'ifind' AND b.trade_date BETWEEN %(s)s AND %(e)s
"""

_COL_TMPL = """
    count(*) FILTER (WHERE b.{c} IS NOT NULL)                                              AS {c}_ifind_n,
    count(*) FILTER (WHERE v.{c} IS NOT NULL)                                              AS {c}_local_n,
    count(*) FILTER (WHERE b.{c} IS NOT NULL AND v.{c} IS NOT NULL)                        AS {c}_both_n,
    count(*) FILTER (WHERE b.{c} IS NOT NULL AND v.{c} IS NOT NULL
                       AND (abs(v.{c} - b.{c}) <= %(abs_tol)s
                            OR abs(v.{c} - b.{c}) <= %(rel_tol)s * abs(b.{c})))             AS {c}_match_n,
    count(*) FILTER (WHERE b.{c} IS NOT NULL AND v.{c} IS NOT NULL
                       AND sign(v.{c}) = sign(b.{c}))                                     AS {c}_sign_n,
    count(*) FILTER (WHERE b.{c} IS NOT NULL AND v.{c} IS NULL)                            AS {c}_local_missing_n,
    count(*) FILTER (WHERE b.{c} IS NULL AND v.{c} IS NOT NULL)                            AS {c}_ifind_missing_n"""


def parity_report(conn: Any, start: _dt.date, end: _dt.date) -> dict[str, Any]:
    """本地 vs iFinD 行(`source_vendor='ifind'`)逐列一致率 · 分母 = 两边都非空的行."""
    cols_sql = ",".join(_COL_TMPL.format(c=c) for c in _VALUATION_COLS)
    with conn.execute(
        _SQL_PARITY.format(cols=cols_sql),
        {"s": start, "e": end, "abs_tol": PARITY_ABS_TOL, "rel_tol": PARITY_REL_TOL},
    ) as cur:
        row = dict(cur.fetchone() or {})
    out: dict[str, Any] = {
        "window": {"from": start.isoformat(), "to": end.isoformat()},
        "n_rows": int(row.get("n_rows") or 0),
        "n_days": int(row.get("n_days") or 0),
        "tolerance": {"rel": PARITY_REL_TOL, "abs": PARITY_ABS_TOL},
        "gate_pct": PARITY_GATE_PCT,
        "columns": {},
    }
    for c in _VALUATION_COLS:
        both = int(row.get(f"{c}_both_n") or 0)
        match = int(row.get(f"{c}_match_n") or 0)
        out["columns"][c] = {
            "ifind_n": int(row.get(f"{c}_ifind_n") or 0),
            "local_n": int(row.get(f"{c}_local_n") or 0),
            "both_n": both,
            "match_n": match,
            "match_pct": round(100.0 * match / both, 2) if both else None,
            "sign_agree_pct": round(100.0 * int(row.get(f"{c}_sign_n") or 0) / both, 2)
            if both
            else None,
            "local_missing_n": int(row.get(f"{c}_local_missing_n") or 0),
            "ifind_missing_n": int(row.get(f"{c}_ifind_missing_n") or 0),
            "gate_ok": (both > 0 and 100.0 * match / both >= PARITY_GATE_PCT),
        }
    return out


# ── 5 · 编排 ────────────────────────────────────────────────


def _basic_days(conn: Any, start: _dt.date, end: _dt.date) -> list[_dt.date]:
    with conn.execute(
        "SELECT DISTINCT trade_date FROM daily_basic_daily "
        "WHERE trade_date BETWEEN %(s)s AND %(e)s ORDER BY trade_date",
        {"s": start, "e": end},
    ) as cur:
        return [r["trade_date"] for r in cur.fetchall()]


def _days_missing_local(conn: Any, start: _dt.date, end: _dt.date) -> list[_dt.date]:
    """`daily_basic_daily` 有行而 `valuation_local_daily` 行数不足(< 基础表 95%)的日子."""
    with conn.execute(
        """
        SELECT b.trade_date
        FROM (SELECT trade_date, count(*) n FROM daily_basic_daily
              WHERE trade_date BETWEEN %(s)s AND %(e)s GROUP BY 1) b
        LEFT JOIN (SELECT trade_date, count(*) n FROM valuation_local_daily
                   WHERE trade_date BETWEEN %(s)s AND %(e)s GROUP BY 1) v USING (trade_date)
        WHERE COALESCE(v.n, 0) < b.n * 0.95
        ORDER BY b.trade_date
        """,
        {"s": start, "e": end},
    ) as cur:
        return [r["trade_date"] for r in cur.fetchall()]


def run_backfill(
    start: _dt.date,
    end: _dt.date,
    *,
    apply: bool = False,
    rebuild: bool = True,
    only_missing: bool = False,
) -> dict[str, Any]:
    """[start, end] 内每个有 `daily_basic_daily` 行的日子:算本地估值(可选写回)."""
    out: dict[str, Any] = {"from": start.isoformat(), "to": end.isoformat(), "apply": apply}
    with db_session() as conn:
        if rebuild:
            out["pit"] = rebuild_pit_fundamentals(conn)
        days = (
            _days_missing_local(conn, start, end) if only_missing else _basic_days(conn, start, end)
        )
        out["days"] = len(days)
        computed = applied_basic = applied_quotes = 0
        for i, d in enumerate(days, start=1):
            computed += compute_day(conn, d)
            if apply and APPLY_ENABLED:
                a = apply_day(conn, d)
                applied_basic += a["basic"]
                applied_quotes += a["quotes"]
            if i % 20 == 0 or i == len(days):
                logger.info(
                    f"valuation_local · backfill {i}/{len(days)} · 到 {d} · 本地行 {computed} · "
                    f"写回 basic {applied_basic} / quotes {applied_quotes}"
                )
        out.update(
            {
                "local_rows": computed,
                "applied_basic": applied_basic,
                "applied_quotes": applied_quotes,
            }
        )
    return out


def run_daily(today: _dt.date | None = None) -> dict[str, Any]:
    """每晚 19:25:重建底座 → 近 N 天缺本地行的日子补算 → 今日重算 → 写回非 iFinD 行 → 当日对账读数."""
    td = today or today_cn()
    since = td - _dt.timedelta(days=JOB_LOOKBACK_DAYS)
    out: dict[str, Any] = {"date": td.isoformat()}
    with db_session() as conn:
        out["pit"] = rebuild_pit_fundamentals(conn)
        days = _days_missing_local(conn, since, td)
        if td not in days and td in _basic_days(conn, td, td):
            days.append(td)
        applied: dict[str, int] = {"basic": 0, "quotes": 0}
        computed = 0
        for d in days:
            computed += compute_day(conn, d)
            if APPLY_ENABLED:
                a = apply_day(conn, d)
                applied["basic"] += a["basic"]
                applied["quotes"] += a["quotes"]
        out.update(
            {"days": [d.isoformat() for d in days], "local_rows": computed, "applied": applied}
        )
        # 当日对账(iFinD 日更行在 ⇒ 有读数;断供日两边没交集 ⇒ n_rows=0 如实)
        par = parity_report(conn, td, td)
        out["parity_today"] = {
            "n_rows": par["n_rows"],
            **{c: par["columns"][c]["match_pct"] for c in _VALUATION_COLS},
        }
        weak = [
            c
            for c in _VALUATION_COLS
            if par["columns"][c]["both_n"] >= 1000 and not par["columns"][c]["gate_ok"]
        ]
        if weak:
            # 软失败进日报(不硬崩):当日本地口径与 iFinD 日更口径分叉 = 底座或分红表有洞,要人看
            out["error"] = (
                f"本地估值与 iFinD 当日对账低于 {PARITY_GATE_PCT}%:{weak} · {out['parity_today']}"
            )
    # 🔴 2026-11-01:原写 `applied["basic"]` 才重算 ⇒ 只有烧穿日(有非 iFinD 行可写回)刷成新口径,正常日 17:25 落的旧口径就此定稿:
    #    09-28 ~ 10-29 共 19 个交易日里 16 天 `pe_sum`、3 天 `local_ttm_sum`,读方算分位读的是两套口径混排的序列(28 / 414 个行业差 >20%)。
    if APPLY_ENABLED and days:
        _recompute_aggregates(days, out)
    return out


def _recompute_aggregates(days: list[_dt.date], out: dict[str, Any]) -> None:
    """写回过的日子按本地口径重算申万 / 宽基聚合(1.5 · `ifind_sw_index` 读 `valuation_local_daily`)."""
    from src.calendar.trade_calendar import load_calendar_into_memory
    from src.fetch import ifind_sw_index as sw

    try:
        # `recompute_valuations` 按交易日历逐日走;scheduler 进程启动时已加载,CLI / ad-hoc 进程要先装(首跑当场撞见)
        load_calendar_into_memory(sorted({d.year for d in days}))
        res = sw.recompute_valuations(min(days), max(days))
        out["aggregates"] = {"days": res.get("days"), "sw_rows": res.get("sw_rows")}
    except Exception as exc:  # noqa: BLE001 · 聚合重算失败不能盖掉估值本体已落的事实
        logger.warning(f"valuation_local · 聚合重算失败 · {type(exc).__name__}: {exc}")
        out["aggregates_error"] = f"{type(exc).__name__}: {exc}"[:200]


@scheduled_job(
    trigger="cron",
    operation="valuation_local",
    trading_day_only=True,
    hour=19,
    minute=25,
    day_of_week="mon-fri",
)
def job_valuation_local() -> dict[str, Any]:
    """每交易日 19:25 · 估值本地复算(在 17:00 财报槽与 19:20 断供回落之后 · 21:10 历史重取之前)."""
    return run_daily()


# ── 6 · CLI ─────────────────────────────────────────────────


def _json_default(o: Any) -> Any:
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, (_dt.date, _dt.datetime)):
        return o.isoformat()
    return str(o)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="估值本地复算 · W1 拍板 1")
    p.add_argument("--rebuild-pit", action="store_true", help="只重建时点财报底座")
    p.add_argument("--backfill", action="store_true", help="按日算本地估值(不写回除非 --apply)")
    p.add_argument(
        "--apply", action="store_true", help="写回 daily_basic_daily 非 iFinD 行(需 APPLY_ENABLED)"
    )
    p.add_argument("--only-missing", action="store_true", help="只算缺本地行的日子")
    p.add_argument("--parity", action="store_true", help="与 iFinD 行逐列对账")
    p.add_argument("--from", dest="start", default=LOCAL_HISTORY_START.isoformat())
    p.add_argument("--to", dest="end", default=None)
    a = p.parse_args(argv)
    start = _dt.date.fromisoformat(a.start)
    end = _dt.date.fromisoformat(a.end) if a.end else today_cn()
    res: dict[str, Any] = {}
    if a.rebuild_pit:
        with db_session() as conn:
            res["pit"] = rebuild_pit_fundamentals(conn)
    if a.backfill:
        res["backfill"] = run_backfill(
            start, end, apply=a.apply, rebuild=not a.rebuild_pit, only_missing=a.only_missing
        )
    if a.parity:
        with db_session() as conn:
            res["parity"] = parity_report(conn, start, end)
            # dv 的闸只认真日更行(见 IFIND_DAILY_SINCE 注);两段并排印,读的人自己看差在哪一段
            if start < IFIND_DAILY_SINCE <= end:
                res["parity_daily_only"] = parity_report(conn, IFIND_DAILY_SINCE, end)
    print(json.dumps(res, ensure_ascii=False, default=_json_default, indent=1))
    return 0


__all__ = [
    "APPLY_ENABLED",
    "PARITY_GATE_PCT",
    "apply_day",
    "build_pit_rows",
    "compute_day",
    "disclosure_deadline",
    "parity_report",
    "period_end",
    "rebuild_pit_fundamentals",
    "run_backfill",
    "run_daily",
    "ttm_value",
]

if __name__ == "__main__":
    raise SystemExit(main())
