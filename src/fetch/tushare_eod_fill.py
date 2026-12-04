"""烧穿日收盘表 tushare 填满 + 复权因子 tushare 官方值同步(DEC-321 · 2026-10-31用户拍板)

⚠️ DEC-321 钦定(2026-10-31用户:「IFIND 可能真的是我朋友也用了 … 因为额度卡住的尽量以 tushare 为主吧,
这个是我们的独有账号」「不同意等周一修复,今天全部修复」)· 修订 DEC-230 原则 2 / DEC-231「应急只写与 iFinD 口径一致的列」。
重大变更需用户当场拍板 · 详见 docs/decisions/DEC-231-tushare-certified-columns-auto-fallback-2026-09-18.md

## 它治的病

iFinD 行情池 / 基础池烧穿的交易日(10-16 · 10-23 · 10-30),`daily_quotes` 由 `tushare_backup` 补收盘行,
但只补 OHLCV:`mcap_yi` / `total_shares` / `pe_static` 全空;`daily_basic_daily` 由 DEC-231 回落写认证列,
`free_share` / `turnover_rate_f` 按「自由流通股定义不同」不写 ⇒ `market_game_state` 有效换手 / 分位 / 两融 5 日 Δ 整行全空。
10-28 全市场对账(5,570 码 · iFinD 行 vs tushare `daily_basic`)改变了前提:

| 列 | 与 iFinD 一致率(10-22 / 10-27 / 10-28 / 10-29 四日同形) | 差在哪 |
|---|---|---|
| `free_share` / `turnover_rate_f` | ±0.5% 74% · ±2% 81% · ±5% 86% · ±10% 92% | **同一个定义**(流通股剔除 >5% 股东 / 高管),差在股东名单的取数批次:中位比 0.99、高低各半(52.6% tushare 偏小),不是系统性偏移 ⇒ 市场级求和噪声小 |
| `mcap_yi` / `total_shares` / `total_mv_yi` | 99.9% | 无 |
| `pe`(静态 LYR)| 99.9%(亏损股 tushare 空 · iFinD 存负 ⇒ 如实缺)| 无 |
| `pe_ttm` / `pb` / `ps` / `ps_ttm` | 99.5% / 99.6% / 99.3% / 99.0% | 无 |
| `volume_ratio` | ±0.5% 85% · ±2% 100% | 分母口径末位 |
| `dv_ttm` | ±0.5% 62% · ±5% 81% | 定义含分红方案取数时点 ⇒ **仍不写**(`valuation_local` 本地复算 99.8%) |
| `pe_static`(`daily_quotes` · 市盈率-动态)| tushare **没有**这个量;本地用 `financial_statements` 复算 ±0.5% 97.6% · ±2% 97.7% · ±10% 98.2% | 见下 |

## 口径

- `daily_quotes.mcap_yi` = tushare `total_mv` ÷ 1e4(万元 → 亿)· `total_shares` = `total_share` × 1e4(万股 → 股)· `pb` / `pe_ttm` 同表 NULL 才补。
- `daily_quotes.pe_static`(市盈率-动态)= 总市值 ÷ (最新已披露报告期归母净利 × 年化系数)· 系数 Q1×4 / Q2×2 / Q3×4/3 / 年报×1 ·
  **「已披露」= `announcement_date` ≤ 该日(含当日)**:五粮液 10-28 盘后披露三季报,iFinD 10-28 收盘行已用 Q3(≤ d−1 的写法只对上 86%,≤ d 对上 97.6%)·
  亏损为负(与 iFinD 同)· 净利 0 / 缺 ⇒ NULL 不猜。
- 只填 **NULL 的格**(`COALESCE`)· 不覆盖任何已有值;行的 `source_vendor` 不动(烧穿日整行本来就标 tushare;
  iFinD 行只缺基础池几列时,OHLCV 仍是 iFinD,缺的格由本模块补,周一 iFinD 覆盖重跑整行换回)。
- `daily_basic_daily.free_share` / `turnover_rate_f` 只补 `source_vendor <> 'ifind'` 行的 NULL(DEC-231 认证列清单随本 DEC 加入这两列后,
  回落行直接带上;本函数补的是清单加入之前已落的断供日行)。

## 复权因子(DEC-321 ·用户:(略))

`daily_quotes.adj_factor` 官方值 = tushare `adj_factor`(全市场每日 2 次调用 · 单次上限 5000)· 17:00 / 19:40 两槽由 `tushare_supplement`
yaml `daily_quotes_adj_factor`(update_only)写;15:30 `ifind_eod` 先写**延续值**(前一日因子 × 前一日收盘 ÷ iFinD `preClose`,
与 `tushare_backup.derived_factor` 同一条式子)占位,官方值到后由本模块 `sync_adj_factor_official` 把差异行换成官方值,
并把「延续值与官方值相对差 > 1e-4 的行数」记进回执(= 昨收只到分的舍入 + 真错的并排读数)。
**历史必须整段同基数回写**(tushare 基数与 iFinD 不同 · 600018 tushare 1.737 vs iFinD 20.85)⇒ `scripts/backfill_adj_factor_tushare.py`。

## 用法

    uv run python -m src.fetch.tushare_eod_fill --date 2026-10-30 --dry-run
    uv run python -m src.fetch.tushare_eod_fill --start 2026-10-16 --end 2026-10-30 [--no-rederive]

纯读 tushare + 写 `daily_quotes` / `daily_basic_daily` 的 NULL 格与因子差异行;`--no-rederive` 不重算市场级博弈状态。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("fetch")

#: 北京一日里 `daily_quotes` 估值类 NULL 行数 ≥ 这个值才去调 tushare(10-28 实测正常日 0 行 · 烧穿日 5,500+ · 尾部零星 NULL 不触发 API)
NULL_ROWS_TRIGGER = 20
#: 官方复权因子行数低于该值 ⇒ 视为当日未发布(全市场 ~5,570)
ADJ_OFFICIAL_MIN_ROWS = 4500
#: 复权因子分页大小(tushare 单次上限 5000)
ADJ_PAGE = 5000
#: 延续值 vs 官方值「相对差 > 此」记 `derived_mismatch`(昨收只到分 ⇒ 0.01%~0.07% 属舍入 · 阈值取 1e-4 只读不告警)
ADJ_MISMATCH_REL = 1e-4
#: 动态 PE 年化系数(报告期 → 年化倍数)· 单一出处
PE_ANNUALIZE: dict[str, float] = {"Q1": 4.0, "Q2": 2.0, "Q3": 4.0 / 3.0, "Q4": 1.0}

_BASIC_FIELDS = "ts_code,total_share,float_share,free_share,total_mv,pb,pe_ttm,turnover_rate_f"


def _pro() -> Any:
    from src.fetch.tushare_supplement import _ensure_pro

    return _ensure_pro()


def _f(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if (f != f or math.isinf(f)) else f


def _code6(ts_code: Any) -> str | None:
    c = str(ts_code or "").split(".")[0].strip()
    return c if len(c) == 6 and c.isdigit() else None


def _ymd(d: _dt.date) -> str:
    return d.strftime("%Y%m%d")


# ── tushare 取数 ─────────────────────────────────────────────────────────


def fetch_daily_basic(d: _dt.date) -> dict[str, dict[str, float | None]]:
    """`pro.daily_basic(trade_date)` 全市场(显式 fields · 10-28 换域名后默认列也可能被拒)→ `{code6: 已换算的格}`.

    万股 → 股 · 万元 → 亿 在这里做完;自由流通换手 `turnover_rate_f` 原样(%)。
    """
    df = _pro().daily_basic(trade_date=_ymd(d), fields=_BASIC_FIELDS)
    out: dict[str, dict[str, float | None]] = {}
    for r in df.to_dict("records") if df is not None and len(df) else []:
        c = _code6(r.get("ts_code"))
        if not c:
            continue
        ts, fs, ls = _f(r.get("total_share")), _f(r.get("free_share")), _f(r.get("float_share"))
        mv = _f(r.get("total_mv"))
        out[c] = {
            "total_shares": ts * 1e4 if ts is not None else None,
            "free_share": fs * 1e4 if fs is not None else None,
            "float_share": ls * 1e4 if ls is not None else None,
            "mcap_yi": mv / 1e4 if mv is not None else None,
            "pb": _f(r.get("pb")),
            "pe_ttm": _f(r.get("pe_ttm")),
            "turnover_rate_f": _f(r.get("turnover_rate_f")),
        }
    return out


#: 基数闸:官方因子相对库里上一日偏离超过 `ADJ_BASE_GUARD_REL` 的码数占比 > 此 ⇒ 判「基数不同」,这一天不写(判据五件见 seed)
#: 真除权日这个占比最高 2.17%(683 日 · 2024-06-07 · 117 / 5,384)· 基数不同时 32%(10-30 探针 1,796 / 5,571)
ADJ_BASE_GUARD_RATIO = 0.10
ADJ_BASE_GUARD_REL = 0.01
#: 比较样本太少不判(只回写几只码的小窗修复走这里)
ADJ_BASE_GUARD_MIN_N = 1000

_SQL_PREV_FACTORS = """
SELECT DISTINCT ON (code) code, adj_factor FROM daily_quotes
WHERE trade_date < %(d)s AND trade_date >= %(d)s::date - 30 AND adj_factor IS NOT NULL
ORDER BY code, trade_date DESC
"""


def factor_base_mismatch(prev: dict[str, float], official: dict[str, float]) -> tuple[int, int]:
    """(偏离超线的码数, 比较的码数)(纯函数)."""
    n = off = 0
    for code, v in official.items():
        p = prev.get(code)
        if not p or p <= 0 or not v:
            continue
        n += 1
        if abs(v / p - 1.0) > ADJ_BASE_GUARD_REL:
            off += 1
    return off, n


def adj_base_guard_trips(conn: Any, d: _dt.date, official: dict[str, float]) -> str | None:
    """官方因子能不能写进 `d` 这一天:基数和库里不一样 ⇒ 返原因(写方拒写 · 留延续值),一样 ⇒ None.

    🔴 为什么要闸(评审 2026-10-31):换基数靠「全史回写 + 重启」两步一起做,只写在注释里;
    回写没跑而新写方先上(或反过来)⇒ `daily_quotes_qfq` 以最新因子做分母,全段错至多 13 倍,而且不报错。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PREV_FACTORS, {"d": d})
        prev = {str(r["code"]): float(r["adj_factor"]) for r in cur.fetchall()}
    off, n = factor_base_mismatch(prev, official)
    if n >= ADJ_BASE_GUARD_MIN_N and off / n > ADJ_BASE_GUARD_RATIO:
        return (
            f"{d} 官方因子与库里上一日偏离 >{ADJ_BASE_GUARD_REL:.0%} 的 {off}/{n} 只"
            f"(真除权日最高 2.17%)⇒ 判基数不同,不写"
        )
    return None


def fetch_adj_factor(d: _dt.date) -> dict[str, float]:
    """`pro.adj_factor(trade_date)` 全市场官方复权因子(分页 · 单次上限 5000)→ `{code6: 因子}`."""
    pro = _pro()
    out: dict[str, float] = {}
    off = 0
    while True:
        df = pro.adj_factor(trade_date=_ymd(d), limit=ADJ_PAGE, offset=off)
        recs = df.to_dict("records") if df is not None and len(df) else []
        for r in recs:
            c, v = _code6(r.get("ts_code")), _f(r.get("adj_factor"))
            if c and v is not None and v > 0:
                out[c] = v
        if len(recs) < ADJ_PAGE:
            break
        off += ADJ_PAGE
    return out


def fetch_adj_factor_history(
    codes: list[str], start: _dt.date, end: _dt.date
) -> dict[str, dict[_dt.date, float]]:
    """`pro.adj_factor(ts_code, start, end)` 逐码取区间官方因子 → `{code6: {日期: 因子}}`(接缝自修只对个别码用 · 单码一次调用)."""
    pro = _pro()
    out: dict[str, dict[_dt.date, float]] = {}
    for c in codes:
        suffix = (
            "SH"
            if c.startswith(("60", "68", "90"))
            else ("BJ" if c.startswith(("43", "83", "87", "92")) else "SZ")
        )
        df = pro.adj_factor(ts_code=f"{c}.{suffix}", start_date=_ymd(start), end_date=_ymd(end))
        series: dict[_dt.date, float] = {}
        for r in df.to_dict("records") if df is not None and len(df) else []:
            v = _f(r.get("adj_factor"))
            td = str(r.get("trade_date") or "")
            if v is not None and v > 0 and len(td) == 8:
                series[_dt.date(int(td[:4]), int(td[4:6]), int(td[6:]))] = v
        out[c] = series
    return out


# ── 动态 PE(纯函数 + 取数)──────────────────────────────────────────────


def dynamic_pe(mcap_yi: Any, net_profit_wan: Any, report_period: Any) -> float | None:
    """市盈率-动态 = 总市值 ÷ (最新已披露报告期归母净利 × 年化系数)· 净利单位 `financial_statements.net_profit` = 万元.

    亏损为负(与 iFinD 同);净利为 0 / 缺 / 期别不认 / 市值缺 ⇒ None。
    """
    mc, np_ = _f(mcap_yi), _f(net_profit_wan)
    fac = PE_ANNUALIZE.get(str(report_period or "")[-2:])
    if mc is None or np_ is None or np_ == 0 or fac is None:
        return None
    return mc * 1e8 / (np_ * 1e4 * fac)


_SQL_LATEST_PROFIT = """
SELECT DISTINCT ON (f.code) f.code, f.report_period, f.net_profit
FROM financial_statements f
WHERE f.announcement_date <= %(d)s AND f.net_profit IS NOT NULL AND f.code = ANY(%(codes)s)
ORDER BY f.code, f.report_period DESC
"""


def latest_profit(conn: Any, d: _dt.date, codes: list[str]) -> dict[str, tuple[str, float]]:
    """每码截至 d(含当日)已披露的最新报告期归母净利 `{code: (period, 万元)}`."""
    out: dict[str, tuple[str, float]] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LATEST_PROFIT, {"d": d, "codes": codes})
        for r in cur.fetchall():
            v = _f(r["net_profit"])
            if v is not None:
                out[str(r["code"])] = (str(r["report_period"]), v)
    return out


def build_quote_fill(
    row: dict[str, Any],
    basic: dict[str, Any] | None,
    profit: tuple[str, float] | None,
) -> dict[str, float]:
    """一行 `daily_quotes` 的待补格(纯函数 · 只给 NULL 的格 · 不覆盖已有值)."""
    out: dict[str, float] = {}
    b = basic or {}
    if row.get("mcap_yi") is None and b.get("mcap_yi") is not None:
        out["mcap_yi"] = float(b["mcap_yi"])
    if row.get("total_shares") is None and b.get("total_shares") is not None:
        out["total_shares"] = float(b["total_shares"])
    if row.get("pb") is None and b.get("pb") is not None:
        out["pb"] = float(b["pb"])
    if row.get("pe_ttm") is None and b.get("pe_ttm") is not None:
        out["pe_ttm"] = float(b["pe_ttm"])
    if row.get("pe_static") is None and profit is not None:
        mcap = row.get("mcap_yi") if row.get("mcap_yi") is not None else out.get("mcap_yi")
        pe = dynamic_pe(mcap, profit[1], profit[0])
        if pe is not None:
            out["pe_static"] = pe
    return out


# ── 写库(只补 NULL 格)────────────────────────────────────────────────

_SQL_QUOTE_NULLS = """
SELECT code, mcap_yi, total_shares, pe_static, pb, pe_ttm
FROM daily_quotes WHERE trade_date = %(d)s
"""

_SQL_QUOTE_UPDATE = """
UPDATE daily_quotes SET
  mcap_yi = COALESCE(mcap_yi, %(mcap_yi)s),
  total_shares = COALESCE(total_shares, %(total_shares)s),
  pe_static = COALESCE(pe_static, %(pe_static)s),
  pb = COALESCE(pb, %(pb)s),
  pe_ttm = COALESCE(pe_ttm, %(pe_ttm)s)
WHERE trade_date = %(d)s AND code = %(code)s
"""


def fill_quotes_valuation(
    conn: Any,
    d: _dt.date,
    *,
    basic: dict[str, dict[str, Any]] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """`daily_quotes` 当日行的估值类 NULL 格按 tushare 补(见模块头口径)· 返 {status, rows, cols}.

    正常日(iFinD 行齐)NULL 行 < `NULL_ROWS_TRIGGER` ⇒ 不调 tushare、什么都不做。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_QUOTE_NULLS, {"d": d})
        rows = [dict(r) for r in cur.fetchall()]
    needy = [
        r
        for r in rows
        if r["mcap_yi"] is None or r["total_shares"] is None or r["pe_static"] is None
    ]
    if len(needy) < NULL_ROWS_TRIGGER:
        return {
            "status": "skip",
            "reason": f"估值格 NULL 行 {len(needy)} < {NULL_ROWS_TRIGGER}",
            "rows": 0,
        }
    if basic is None:
        basic = fetch_daily_basic(d)
    if not basic:
        return {
            "status": "no_tushare",
            "reason": "tushare daily_basic 当日 0 行(未发布)",
            "rows": 0,
        }
    profit = latest_profit(conn, d, [str(r["code"]) for r in needy])
    updates: list[dict[str, Any]] = []
    cols: dict[str, int] = {}
    for r in needy:
        code = str(r["code"])
        fill = build_quote_fill(r, basic.get(code), profit.get(code))
        if not fill:
            continue
        for k in fill:
            cols[k] = cols.get(k, 0) + 1
        updates.append(
            {
                "d": d,
                "code": code,
                **{
                    k: fill.get(k) for k in ("mcap_yi", "total_shares", "pe_static", "pb", "pe_ttm")
                },
            }
        )
    if updates and not dry_run:
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(_SQL_QUOTE_UPDATE, updates)
    return {
        "status": "ok" if updates else "nothing",
        "rows": len(updates),
        "needy_rows": len(needy),
        "cols": cols,
        "dry_run": dry_run,
    }


_SQL_BASIC_NULLS = """
SELECT code FROM daily_basic_daily
WHERE trade_date = %(d)s AND source_vendor <> 'ifind' AND (free_share IS NULL OR turnover_rate_f IS NULL)
"""

_SQL_BASIC_UPDATE = """
UPDATE daily_basic_daily SET
  free_share = COALESCE(free_share, %(free_share)s),
  turnover_rate_f = COALESCE(turnover_rate_f, %(turnover_rate_f)s)
WHERE trade_date = %(d)s AND code = %(code)s AND source_vendor <> 'ifind'
"""


def fill_basic_free_share(
    conn: Any,
    d: _dt.date,
    *,
    basic: dict[str, dict[str, Any]] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """`daily_basic_daily` 非 iFinD 行的 `free_share` / `turnover_rate_f` NULL 按 tushare 补 · 返 {status, rows}."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_BASIC_NULLS, {"d": d})
        codes = [str(r["code"]) for r in cur.fetchall()]
    if not codes:
        return {"status": "skip", "reason": "无待补行", "rows": 0}
    if basic is None:
        basic = fetch_daily_basic(d)
    if not basic:
        return {
            "status": "no_tushare",
            "reason": "tushare daily_basic 当日 0 行(未发布)",
            "rows": 0,
        }
    updates = [
        {
            "d": d,
            "code": c,
            "free_share": (basic.get(c) or {}).get("free_share"),
            "turnover_rate_f": (basic.get(c) or {}).get("turnover_rate_f"),
        }
        for c in codes
        if basic.get(c)
    ]
    if updates and not dry_run:
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(_SQL_BASIC_UPDATE, updates)
    return {"status": "ok" if updates else "nothing", "rows": len(updates), "dry_run": dry_run}


def sync_adj_factor_official(
    conn: Any,
    d: _dt.date,
    *,
    official: dict[str, float] | None = None,
    min_rows: int = ADJ_OFFICIAL_MIN_ROWS,
    dry_run: bool = False,
) -> dict[str, Any]:
    """当日 `daily_quotes.adj_factor` 与 tushare 官方因子不同的行换成官方值 · 只更新已有行 · 返回执.

    官方行数 < `min_rows`(默认 `ADJ_OFFICIAL_MIN_ROWS`;只回写给定几只码时调用方传 1)⇒ `not_published`(留延续值 · 不写)· 回执带
    `derived_mismatch`(原值非空且与官方相对差 > `ADJ_MISMATCH_REL` 的行数)与样本。
    """
    if official is None:
        official = fetch_adj_factor(d)
    if len(official) < min_rows:
        return {"status": "not_published", "official_rows": len(official), "updated": 0}
    tripped = adj_base_guard_trips(conn, d, official)
    if tripped:
        logger.error(f"tushare_eod_fill · 基数闸拦下 · {tripped}")
        return {"status": "base_guard", "reason": tripped, "updated": 0}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code, adj_factor FROM daily_quotes WHERE trade_date = %(d)s", {"d": d})
        have = {str(r["code"]): _f(r["adj_factor"]) for r in cur.fetchall()}
    updates: list[tuple[float, str, _dt.date]] = []
    null_filled = mismatch = 0
    sample: list[str] = []
    for code, cur_af in have.items():
        off = official.get(code)
        if off is None:
            continue
        if cur_af is None:
            null_filled += 1
        elif abs(cur_af - off) <= 1e-9 * max(1.0, abs(off)):
            continue
        elif abs(cur_af - off) / off > ADJ_MISMATCH_REL:
            mismatch += 1
            if len(sample) < 8:
                sample.append(f"{code}:{cur_af:.6g}→{off:.6g}")
        updates.append((off, code, d))
    if updates and not dry_run:
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                "UPDATE daily_quotes SET adj_factor = %s WHERE code = %s AND trade_date = %s",
                updates,
            )
    return {
        "status": "ok",
        "official_rows": len(official),
        "updated": len(updates),
        "null_filled": null_filled,
        "derived_mismatch": mismatch,
        "mismatch_sample": sample,
        "dry_run": dry_run,
    }


def rederive_market_state(d: _dt.date) -> dict[str, Any]:
    """补齐输入后重算当日市场级博弈状态(`market_game_state_daily` · 幂等 upsert)."""
    from src.fetch.game_state import run_market_game_state

    res = run_market_game_state(d)
    return {
        k: res.get(k) for k in ("trade_date", "regime_label", "eff_turnover_pctile_60d", "error")
    }


def fill_burn_day(d: _dt.date, *, dry_run: bool = False, rederive: bool = True) -> dict[str, Any]:
    """一个交易日的断供日补洞全套:估值 NULL 格 · 非 iFinD 行自由流通两列 · 复权因子官方值 · 市场级博弈重算."""
    out: dict[str, Any] = {"trade_date": d.isoformat(), "dry_run": dry_run}
    with db_session() as conn:
        basic: dict[str, dict[str, Any]] | None = None
        try:
            basic = fetch_daily_basic(d)
        except Exception as e:  # noqa: BLE001 · 取数失败如实记 · 其余步骤照跑
            out["daily_basic"] = {"status": "fail", "reason": f"{type(e).__name__}: {e!s:.150}"}
        if basic:
            out["daily_basic"] = {"status": "ok", "rows": len(basic)}
            out["quotes"] = fill_quotes_valuation(conn, d, basic=basic, dry_run=dry_run)
            out["basic_free_share"] = fill_basic_free_share(conn, d, basic=basic, dry_run=dry_run)
        try:
            out["adj_factor"] = sync_adj_factor_official(conn, d, dry_run=dry_run)
        except Exception as e:  # noqa: BLE001
            out["adj_factor"] = {"status": "fail", "reason": f"{type(e).__name__}: {e!s:.150}"}
    if rederive and not dry_run:
        try:
            out["market_state"] = rederive_market_state(d)
        except Exception as e:  # noqa: BLE001
            out["market_state"] = {"status": "fail", "reason": f"{type(e).__name__}: {e!s:.150}"}
    return out


def main(argv: list[str] | None = None) -> int:
    from src.calendar import load_calendar_into_memory

    ap = argparse.ArgumentParser(description="烧穿日收盘表 tushare 填满(DEC-321)")
    ap.add_argument("--date", type=_dt.date.fromisoformat)
    ap.add_argument("--start", type=_dt.date.fromisoformat)
    ap.add_argument("--end", type=_dt.date.fromisoformat)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-rederive", action="store_true", help="不重算 market_game_state")
    a = ap.parse_args(argv)
    if not (a.date or a.start):
        ap.error("--date 或 --start/--end 必给")
    load_calendar_into_memory()
    from src.fetch.ifind_eod import trading_days_between

    days = [a.date] if a.date else trading_days_between(a.start, a.end or a.start)
    rc = 0
    for day in days:
        res = fill_burn_day(day, dry_run=a.dry_run, rederive=not a.no_rederive)
        print(json.dumps(res, ensure_ascii=False, default=str))
        if any(isinstance(v, dict) and v.get("status") == "fail" for v in res.values()):
            rc = 1
    return rc


__all__ = [
    "build_quote_fill",
    "dynamic_pe",
    "fetch_adj_factor",
    "fetch_daily_basic",
    "fill_basic_free_share",
    "fill_burn_day",
    "fill_quotes_valuation",
    "latest_profit",
    "main",
    "sync_adj_factor_official",
]


if __name__ == "__main__":
    raise SystemExit(main())
