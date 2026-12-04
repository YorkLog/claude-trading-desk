"""tushare 日更备源核对 + 补缺 —— 四项事实类(DEC-245 W4 · 拍板 6 · 2026-09-26 · 0-LLM · iFinD 主源不动)

## 它做什么、不做什么

| 项 | iFinD 主源(不动) | tushare 备源(本模块) | 补缺条件 |
|---|---|---|---|
| 收盘行情 `daily_quotes` | `ifind_eod` 15:30 `ths_hq` | `pro.daily(trade_date)` 全市场 · vol 手 ×100 = 股 · amount 千元 ×1000 = 元(09-23 交集 5,555 码 OHLCV 100% 一致) | tushare 有而 iFinD 缺的码(含 iFinD 整日 0 行)⇒ 只写认证列 OHLCV · `source_vendor='tushare'` · **不覆盖** iFinD 行 |
| 大宗 `block_trade_history` | `ifind_block_trade` 16:30 首写 + 20:00 复核(整日替换) | `pro.block_trade(trade_date)` 逐笔 · vol / amount 万 ×1e4(09-24 43 码笔数与总额 100%) | **只在 iFinD 整日 0 行时**整日补(逐笔 seq 两家对不上 · 部分补会双记);iFinD 20:00 复核成功会整日替换 ⇒ 备源行自然退;汇总表 `block_trade_daily_summary`(p02317 同池)缺行时由逐笔算出补一行 |
| 同花顺板块日 K `ths_concept_daily` | `ifind_boards` 17:10 `ths_hq` `.TI` | `pro.ths_daily(trade_date)` · **只认目录 `ths_concept_index` 里的码**(tushare 1,877 板块七类混装 · 目录 1,147 · DEC-230 D3 口径) | 目录码 tushare 有而 iFinD 缺 ⇒ 补 · `source_vendor='tushare'` · 不覆盖 |
| 全 A 宇宙(函数 · 无表) | `ifind_eod.a_share_universe` `p03291`(基础池) | `pro.stock_basic(list_status='L')`(09-24 5,569 vs 5,567 差两只当日新上市) | 不写表:`ifind_eod.fetch_market` 取宇宙失败时先退 tushare 宇宙、再退本地最近交易日(`_universe_backup`);本模块只记对账 |

**验收尺(能为假)**:每项每日一行 `tushare_backup_daily`(`ifind_rows` / `tushare_rows` / `compared_rows` / `mismatch_rows` /
`missing_in_ifind` / `filled_rows` / `note`)进 18:20 日报「W4 备源核对」段;**首版 0 行也印**;`tushare_rows` NULL = 备源没到,
与「0 行缺」分开印(假绿防线)。

## 边界(交接件 ① 已拍的取舍)

- 不换主源(DEC-230 单写方原则一字不改);不改 yaml `emergency_only` 语义(那是 W8 列字典 / 写方分层的接缝)—— 本模块自带列映射。
- 不写未认证列(估值 / 换手等);不动 `daily_basic_daily` / `stk_limit_daily`(DEC-231 已有自动回落)。
- 🔴 **复权因子例外(2026-10-16用户拍板(略))**:不取 tushare 自己的因子(基数不同 · 600018 iFinD 20.85 vs tushare 1.737),
  而是按定义**延续 iFinD 口径**:因子_t = 前一交易日 iFinD 因子 × 前一交易日收盘 ÷ 交易所公布的除权昨收_t(`pro.daily.pre_close`)。
  10-15 全市场回放 5,563 只:5,540 只不变逐位一致 · 当日除权 23 只中 16 只逐位一致、7 只差 0.01%~0.07%(昨收只到分)。
  只填空值、不覆盖;iFinD 恢复后整日重写(06:30 晨班覆盖重跑)自然换回真值。实证:10-16 行情池烧穿,应急日线 N 行而
  复权因子 0 行 ⇒ 复权视图整列空、窗口涨幅算不出(17:35 机会审计 CRITICAL),周日夜链定周一计划时这一天读数是空的。
- 补缺一律 `ON CONFLICT DO NOTHING`:主源行永不被备源覆盖;主源回来(06:30 `morning_backfill` / iFinD 整日替换)备源行自然退。
- 历史日 K 回补走本模块 `--fill-history --from --to`(收盘行情 · 零 iFinD 配额),只补缺行。
- 补进当日收盘行之后的顺手重算(各自失败只进 `note`):主线成员快照(D-3)· 日终权益(C-13)· T+N / 赔率账 / 出场质量 / 分层胜率四张派生账
  (`REDERIVE_AFTER_QUOTES_FILL` · `#1009` ②)。

## 时刻

17:20(tushare 日线 / 大宗到 · iFinD 收盘 15:30 · 板块 17:10 · 大宗首写 16:30 已落)· **19:40(板块日 K 专班)**· 20:20(大宗 iFinD 20:00 复核后再核一次)。

🔴 **板块日 K 的 tushare 发布时刻 = 实测 ~19:00,不是 15:00 ~ 17:00**(DEC-321 · 数据完整性审计 T7 · 2026-10-30 现查):`pro.ths_daily` 17:20 班 0 行、
20:20 班才 735 行 ⇒ 烧穿夜(iFinD 17:10 板块没写)`main_driver_daily` 20:05 读到 0 行、`evening_backfill` 必报仍缺。⇒ 板块补缺从「17:20 + 20:20」改成
「17:20(多半 0 行 · 只为 iFinD 有数时的对账)+ **19:40 板块专班**(早于 20:05 `main_driver_daily` · 补完当场 `_refresh_boards_after_ths_fill`)+ 20:20」;
时序与 `main_driver_daily` 对齐的依据 = 19:40 > 实测发布 ~19:00 且 < 20:05。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
from collections.abc import Iterable
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

VENDOR = "tushare"
ITEMS: tuple[str, ...] = (
    "daily_quotes",
    "block_trade_history",
    "ths_concept_daily",
    "a_share_universe",
)
ITEM_CN: dict[str, str] = {
    "daily_quotes": "收盘行情",
    "block_trade_history": "大宗逐笔",
    "ths_concept_daily": "板块日 K",
    "a_share_universe": "全 A 宇宙",
}
#: 🔴 2026-11-06 · 龙虎榜同源复核行(写方 `tushare_lhb.recheck` · 21:05 · 不在 `ITEMS` 里 —— 本模块 `run()` 不跑它)。
#:   龙虎榜换 tushare 单写后没有 iFinD 对照,复核的是「19:00 首写 vs 21:05 同源复取」:本行**借列**存 ——
#:   `ifind_rows` = 19:00 首写上榜只数 · `tushare_rows` = 21:05 复取上榜只数(复取失败 = NULL)· `compared_rows` = 两次都有的票 ·
#:   `mismatch_rows` = 其中净额对不上的 · `missing_in_ifind` = 19:00 时还没有、复取才有的票(= 19:00 没发全)· `sample` = 席位行数 / 净额合计 / 名单。
#:   日报按本行自己的口径印(`_render_lhb_recheck`),不套「iFinD / tushare」那句。
LHB_RECHECK_ITEM = "lhb_recheck"
#: 开高低收逐位一致的容差(元 · 两家都是两位小数 · 0.005 = 四舍五入边界)
PRICE_TOL = 0.005
#: 量 / 额 的相对容差(单位换算后应逐位一致 · 0.5% 只挡浮点尾数)
REL_TOL = 0.005
#: 板块指数价三位小数 · 容差 0.0005 会被浮点尾数打中 ⇒ 用 0.001
INDEX_TOL = 0.001
#: 样本上限(进 sample jsonb 与日报)
SAMPLE_N = 10
#: 6 位 A 股码(与 `ifind_capflow.A_SHARE_RE` 同型:00 / 30 / 60 / 68 / 4 / 8 / 92 开头)
_A_CODE = re.compile(r"^(00|30|60|68|4|8|92)\d")
_SQL_UPSERT = """
INSERT INTO tushare_backup_daily
    (trade_date, item, ifind_rows, tushare_rows, compared_rows, mismatch_rows, missing_in_ifind, filled_rows, note, sample, run_at)
VALUES (%(trade_date)s, %(item)s, %(ifind_rows)s, %(tushare_rows)s, %(compared_rows)s, %(mismatch_rows)s,
        %(missing_in_ifind)s, %(filled_rows)s, %(note)s, %(sample)s, now())
ON CONFLICT (trade_date, item) DO UPDATE SET
    ifind_rows = EXCLUDED.ifind_rows, tushare_rows = EXCLUDED.tushare_rows, compared_rows = EXCLUDED.compared_rows,
    mismatch_rows = EXCLUDED.mismatch_rows, missing_in_ifind = EXCLUDED.missing_in_ifind, filled_rows = EXCLUDED.filled_rows,
    note = EXCLUDED.note, sample = EXCLUDED.sample, run_at = now()
"""


# ── tushare 取数(单位换算在这里做完 · 写库侧不再算)──────────────────────


def _pro() -> Any:
    from src.fetch.tushare_supplement import _ensure_pro

    return _ensure_pro()


def code6(ts_code: Any) -> str | None:
    """`XXXXXX` → `XXXXXX`;非 A 股码返 None."""
    c = str(ts_code or "").split(".")[0].strip()
    return c if len(c) == 6 and c.isdigit() and _A_CODE.match(c) else None


def _f(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN


def fetch_daily(d: _dt.date) -> dict[str, dict[str, Any]]:
    """`pro.daily` 全市场 → `{code6: {open, high, low, close, volume(股), amount(元)}}`."""
    df = _pro().daily(trade_date=d.strftime("%Y%m%d"))
    out: dict[str, dict[str, Any]] = {}
    for r in df.to_dict("records"):
        c = code6(r.get("ts_code"))
        if not c:
            continue
        vol, amt = _f(r.get("vol")), _f(r.get("amount"))
        out[c] = {
            "open": _f(r.get("open")),
            "high": _f(r.get("high")),
            "low": _f(r.get("low")),
            "close": _f(r.get("close")),
            "pre_close": _f(r.get("pre_close")),  # 交易所除权昨收(复权因子延续用 · 不写库)
            "volume": int(round(vol * 100)) if vol is not None else None,
            "amount": round(amt * 1000, 2) if amt is not None else None,
        }
    return out


def fetch_block(d: _dt.date) -> list[dict[str, Any]]:
    """`pro.block_trade` 逐笔 → `block_trade_history` 形状(万股 / 万元 → 股 / 元 · seq 按回报顺序)."""
    df = _pro().block_trade(trade_date=d.strftime("%Y%m%d"))
    out: list[dict[str, Any]] = []
    seq: dict[str, int] = {}
    for r in df.to_dict("records"):
        c = code6(r.get("ts_code"))
        if not c:
            continue
        seq[c] = seq.get(c, 0) + 1
        vol, amt = _f(r.get("vol")), _f(r.get("amount"))
        out.append(
            {
                "trade_date": d,
                "code": c,
                "deal_price": _f(r.get("price")),
                "deal_volume": int(round(vol * 1e4)) if vol is not None else None,
                "deal_amount": round(amt * 1e4, 2) if amt is not None else None,
                "buyer_dept": str(r.get("buyer") or "").strip() or None,
                "seller_dept": str(r.get("seller") or "").strip() or None,
                "seq": seq[c],
            }
        )
    return out


def ths_amount(vol: float | None, avg_price: float | None) -> float | None:
    """板块成交额(元 · 纯函数)· tushare 不给,`vol`(手)× 100 × `avg_price` 与 iFinD 行逐位一致(10-22 ~ 10-28 比值恒 1)."""
    return None if vol is None or avg_price is None else vol * 100 * avg_price


def fetch_ths_daily(d: _dt.date) -> dict[str, dict[str, Any]]:
    """`pro.ths_daily` → `{ts_code: 行}`(全部 · 目录过滤在比对时做)."""
    df = _pro().ths_daily(trade_date=d.strftime("%Y%m%d"))
    out: dict[str, dict[str, Any]] = {}
    for r in df.to_dict("records"):
        ts = str(r.get("ts_code") or "").strip()
        if not ts:
            continue
        out[ts] = {
            "open": _f(r.get("open")),
            "high": _f(r.get("high")),
            "low": _f(r.get("low")),
            "close": _f(r.get("close")),
            "pre_close": _f(r.get("pre_close")),
            "avg_price": _f(r.get("avg_price")),
            "change": _f(r.get("change")),
            "pct_change": _f(r.get("pct_change")),
            "vol": _f(r.get("vol")),
            "turnover_rate": _f(r.get("turnover_rate")),
            "amount": ths_amount(_f(r.get("vol")), _f(r.get("avg_price"))),
        }
    return out


def tushare_universe() -> dict[str, str]:
    """`pro.stock_basic(list_status='L')` → `{code6: 简称}`(在市 A 股 · 含北交所)."""
    df = _pro().stock_basic(list_status="L", fields="ts_code,name")
    out: dict[str, str] = {}
    for r in df.to_dict("records"):
        c = code6(r.get("ts_code"))
        if c:
            out[c] = str(r.get("name") or "").strip()
    return out


# ── 比对(纯函数)────────────────────────────────────────────────────────


def _close_enough(a: Any, b: Any, *, abs_tol: float, rel_tol: float | None = None) -> bool:
    fa, fb = _f(a), _f(b)
    if fa is None or fb is None:
        return fa is None and fb is None
    if abs(fa - fb) <= abs_tol:
        return True
    return rel_tol is not None and fb != 0 and abs(fa - fb) / abs(fb) <= rel_tol


def diff_quotes(ifind: dict[str, dict[str, Any]], ts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """收盘行情:交集逐列比(OHLC 绝对容差 · 量额相对容差)· 缺 = tushare 有 iFinD 没有."""
    both = sorted(set(ifind) & set(ts))
    mism: list[dict[str, Any]] = []
    for c in both:
        a, b = ifind[c], ts[c]
        bad = [
            k
            for k in ("open", "high", "low", "close")
            if not _close_enough(a.get(k), b.get(k), abs_tol=PRICE_TOL)
        ] + [
            k
            for k in ("volume", "amount")
            if not _close_enough(a.get(k), b.get(k), abs_tol=1.0, rel_tol=REL_TOL)
        ]
        if bad:
            mism.append(
                {
                    "code": c,
                    "cols": bad,
                    "ifind": {k: a.get(k) for k in bad},
                    "tushare": {k: b.get(k) for k in bad},
                }
            )
    missing = sorted(set(ts) - set(ifind))
    return {
        "compared_rows": len(both),
        "mismatch_rows": len(mism),
        "missing_in_ifind": len(missing),
        "missing_codes": missing,
        "extra_in_ifind": len(set(ifind) - set(ts)),
        "sample": {"mismatch": mism[:SAMPLE_N], "missing": missing[:SAMPLE_N]},
    }


def diff_block(ifind_rows: list[dict[str, Any]], ts_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """大宗:按码比笔数与总额(逐笔 seq 两家对不上 · 只比码级汇总)."""

    def _agg(rows: Iterable[dict[str, Any]]) -> dict[str, tuple[int, float]]:
        out: dict[str, tuple[int, float]] = {}
        for r in rows:
            c = str(r.get("code") or "")
            n, amt = out.get(c, (0, 0.0))
            out[c] = (n + 1, amt + (_f(r.get("deal_amount")) or 0.0))
        return out

    a, b = _agg(ifind_rows), _agg(ts_rows)
    both = sorted(set(a) & set(b))
    mism = [
        {"code": c, "ifind": a[c], "tushare": b[c]}
        for c in both
        if a[c][0] != b[c][0] or not _close_enough(a[c][1], b[c][1], abs_tol=1.0, rel_tol=REL_TOL)
    ]
    missing = sorted(set(b) - set(a))
    return {
        "compared_rows": len(both),
        "mismatch_rows": len(mism),
        "missing_in_ifind": len(missing),
        "missing_codes": missing,
        "extra_in_ifind": len(set(a) - set(b)),
        "sample": {"mismatch": mism[:SAMPLE_N], "missing": missing[:SAMPLE_N]},
    }


def should_fill_block(ifind_n: int, tushare_n: int) -> bool:
    """大宗只在 iFinD 整日无行 ∧ tushare 有行时整日补(部分补会双记)."""
    return ifind_n == 0 and tushare_n > 0


def diff_ths(
    ifind: dict[str, dict[str, Any]], ts: dict[str, dict[str, Any]], catalog: set[str]
) -> dict[str, Any]:
    """板块日 K:只认目录里的码;交集比 OHLC(指数三位小数 · 绝对容差)与量(相对)."""
    ts_c = {k: v for k, v in ts.items() if k in catalog}
    both = sorted(set(ifind) & set(ts_c))
    mism: list[dict[str, Any]] = []
    for c in both:
        a, b = ifind[c], ts_c[c]
        bad = [
            k
            for k in ("open", "high", "low", "close")
            if not _close_enough(a.get(k), b.get(k), abs_tol=INDEX_TOL)
        ] + [
            k
            for k in ("vol",)
            if not _close_enough(a.get(k), b.get(k), abs_tol=1.0, rel_tol=REL_TOL)
        ]
        if bad:
            mism.append(
                {
                    "ts_code": c,
                    "cols": bad,
                    "ifind": {k: a.get(k) for k in bad},
                    "tushare": {k: b.get(k) for k in bad},
                }
            )
    missing = sorted(set(ts_c) - set(ifind))
    return {
        "compared_rows": len(both),
        "mismatch_rows": len(mism),
        "missing_in_ifind": len(missing),
        "missing_codes": missing,
        "tushare_in_catalog": len(ts_c),
        "extra_in_ifind": len(set(ifind) - set(ts_c)),
        "sample": {"mismatch": mism[:SAMPLE_N], "missing": missing[:SAMPLE_N]},
    }


def diff_universe(ifind: set[str] | None, ts: set[str]) -> dict[str, Any]:
    """宇宙:两边集合差(iFinD 取不到 ⇒ compared None · 不比)."""
    if ifind is None:
        return {
            "compared_rows": None,
            "mismatch_rows": None,
            "missing_in_ifind": None,
            "sample": {},
        }
    only_ts, only_if = sorted(ts - ifind), sorted(ifind - ts)
    return {
        "compared_rows": len(ifind & ts),
        "mismatch_rows": len(only_if),
        "missing_in_ifind": len(only_ts),
        "sample": {"only_tushare": only_ts[:SAMPLE_N], "only_ifind": only_if[:SAMPLE_N]},
    }


# ── 补缺(写库 · 全部 ON CONFLICT DO NOTHING · 行标 tushare)─────────────────

_SQL_FILL_QUOTES = """
INSERT INTO daily_quotes (code, trade_date, open, high, low, close, volume, amount, source_vendor)
VALUES (%(code)s, %(trade_date)s, %(open)s, %(high)s, %(low)s, %(close)s, %(volume)s, %(amount)s, 'tushare')
ON CONFLICT (code, trade_date) DO NOTHING
"""
_SQL_FILL_BLOCK = """
INSERT INTO block_trade_history
    (trade_date, code, name, close_price, change_pct, deal_price, premium_rate, deal_volume, deal_amount,
     buyer_dept, seller_dept, seq, source_vendor)
VALUES (%(trade_date)s, %(code)s, %(name)s, %(close_price)s, %(change_pct)s, %(deal_price)s, %(premium_rate)s,
        %(deal_volume)s, %(deal_amount)s, %(buyer_dept)s, %(seller_dept)s, %(seq)s, 'tushare')
ON CONFLICT (trade_date, code, seq) DO NOTHING
"""
_SQL_FILL_THS = """
INSERT INTO ths_concept_daily
    (trade_date, ts_code, open, high, low, close, pre_close, avg_price, change, pct_change, vol, amount, turnover_rate, source_vendor)
VALUES (%(trade_date)s, %(ts_code)s, %(open)s, %(high)s, %(low)s, %(close)s, %(pre_close)s, %(avg_price)s,
        %(change)s, %(pct_change)s, %(vol)s, %(amount)s, %(turnover_rate)s, 'tushare')
ON CONFLICT (trade_date, ts_code) DO NOTHING
"""


def fill_quotes(
    conn: Any,
    d: _dt.date,
    ts: dict[str, dict[str, Any]],
    codes: list[str],
    names: dict[str, str] | None = None,
) -> int:
    """缺码按认证列补进 `daily_quotes`(先补 `stocks` 占位行防 FK)· 返真插入行数."""
    if not codes:
        return 0
    from src.fetch.ifind_eod import ensure_stocks

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code FROM stocks WHERE code = ANY(%s)", (codes,))
        have = {str(r["code"]) for r in cur.fetchall()}
    new = [c for c in codes if c not in have]
    if new:
        nm = names or {}
        ensure_stocks(conn, [(c, nm.get(c, c)) for c in new], list_date=d)
    n = 0
    with conn.transaction(), conn.cursor() as cur:
        for c in codes:
            r = ts.get(c)
            if not r or r.get("close") is None:
                continue
            cur.execute(_SQL_FILL_QUOTES, {"code": c, "trade_date": d, **r})
            n += cur.rowcount
    return n


def _closes(
    conn: Any, d: _dt.date, codes: list[str]
) -> dict[str, tuple[float | None, float | None]]:
    """当日收盘与前收(算折溢价 / 涨跌幅用)· 缺则 (None, None)."""
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT q.code, q.close,
                   (SELECT p.close FROM daily_quotes p WHERE p.code = q.code AND p.trade_date < q.trade_date
                     ORDER BY p.trade_date DESC LIMIT 1) AS prev_close
            FROM daily_quotes q WHERE q.trade_date = %(d)s AND q.code = ANY(%(codes)s)
            """,
            {"d": d, "codes": codes},
        )
        return {str(r["code"]): (_f(r["close"]), _f(r["prev_close"])) for r in cur.fetchall()}


def fill_block(
    conn: Any, d: _dt.date, ts_rows: list[dict[str, Any]], names: dict[str, str] | None = None
) -> int:
    """iFinD 整日无行时整日补(调用方按 `should_fill_block` 判)· 折溢价 / 涨跌幅按当日收盘算 · 返插入行数."""
    if not ts_rows:
        return 0
    codes = sorted({str(r["code"]) for r in ts_rows})
    closes = _closes(conn, d, codes)
    nm = dict(names or {})
    if not nm:  # tushare 逐笔无简称 ⇒ 从 `stocks` 名录取(与 iFinD 行同一列语义)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,))
            nm = {str(r["code"]): str(r["name"] or "") for r in cur.fetchall()}
    n = 0
    with conn.transaction(), conn.cursor() as cur:
        for r in ts_rows:
            close, prev = closes.get(str(r["code"]), (None, None))
            px = _f(r.get("deal_price"))
            cur.execute(
                _SQL_FILL_BLOCK,
                {
                    **r,
                    "name": nm.get(str(r["code"])),
                    "close_price": close,
                    "change_pct": round((close / prev - 1) * 100, 4) if close and prev else None,
                    "premium_rate": round(px / close - 1, 6) if px and close else None,
                },
            )
            n += cur.rowcount
    return n


_SQL_FILL_SUMMARY = """
INSERT INTO block_trade_daily_summary
    (trade_date, sse_close, sse_change_pct, total_amount_yuan, premium_amount_yuan, premium_amount_pct,
     discount_amount_yuan, discount_amount_pct)
VALUES (%(trade_date)s, %(sse_close)s, %(sse_change_pct)s, %(total_amount_yuan)s, %(premium_amount_yuan)s,
        %(premium_amount_pct)s, %(discount_amount_yuan)s, %(discount_amount_pct)s)
ON CONFLICT (trade_date) DO NOTHING
"""


def summary_from_detail(
    rows: list[dict[str, Any]], sse_close: float | None, sse_prev_close: float | None
) -> dict[str, Any] | None:
    """逐笔 → 市场汇总行(纯函数 · 与 `ifind_block_trade.build_summary_rows` 同列语义:溢价桶 = premium_rate > 0 ·
    折价桶 = < 0 · 占比 = 桶额 ÷ 总额 × 100 · 上证收盘 / 涨跌幅来自 `benchmark_quotes` 000001)· 无逐笔返 None."""
    if not rows:
        return None
    total = sum(_f(r.get("deal_amount")) or 0.0 for r in rows)
    prem = sum(
        _f(r.get("deal_amount")) or 0.0 for r in rows if (_f(r.get("premium_rate")) or 0.0) > 0
    )
    disc = sum(
        _f(r.get("deal_amount")) or 0.0 for r in rows if (_f(r.get("premium_rate")) or 0.0) < 0
    )
    chg = round((sse_close / sse_prev_close - 1) * 100, 4) if sse_close and sse_prev_close else None
    return {
        "sse_close": sse_close,
        "sse_change_pct": chg,
        "total_amount_yuan": round(total, 4),
        "premium_amount_yuan": round(prem, 4),
        "premium_amount_pct": round(prem / total * 100, 4) if total else None,
        "discount_amount_yuan": round(disc, 4),
        "discount_amount_pct": round(disc / total * 100, 4) if total else None,
    }


def fill_block_summary(conn: Any, d: _dt.date) -> int:
    """`block_trade_daily_summary` 当日无行 ∧ 逐笔有行(任一来源)⇒ 由逐笔算出汇总补一行(DO NOTHING)· 返插入行数."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT 1 FROM block_trade_daily_summary WHERE trade_date = %(d)s", {"d": d})
        if cur.fetchone():
            return 0
        cur.execute(
            "SELECT deal_amount, premium_rate FROM block_trade_history WHERE trade_date = %(d)s",
            {"d": d},
        )
        rows = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT trade_date, close FROM benchmark_quotes WHERE code = '000001' AND trade_date <= %(d)s "
            "ORDER BY trade_date DESC LIMIT 2",
            {"d": d},
        )
        bq = [dict(r) for r in cur.fetchall()]
    sse_close = _f(bq[0]["close"]) if bq and bq[0]["trade_date"] == d else None
    sse_prev = _f(bq[1]["close"]) if len(bq) > 1 and sse_close is not None else None
    row = summary_from_detail(rows, sse_close, sse_prev)
    if row is None:
        return 0
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(_SQL_FILL_SUMMARY, {"trade_date": d, **row})
        return int(cur.rowcount or 0)


def fill_ths(conn: Any, d: _dt.date, ts: dict[str, dict[str, Any]], codes: list[str]) -> int:
    if not codes:
        return 0
    n = 0
    with conn.transaction(), conn.cursor() as cur:
        for c in codes:
            r = ts.get(c)
            if not r or r.get("close") is None:
                continue
            cur.execute(_SQL_FILL_THS, {"trade_date": d, "ts_code": c, **r})
            n += cur.rowcount
    return n


def fill_ths_amount(conn: Any, d: _dt.date) -> int:
    """当日 tushare 行缺成交额 ⇒ `vol × 100 × avg_price` 补上(口径见 `ths_amount` · 只动 amount 为空的行)."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "UPDATE ths_concept_daily SET amount = vol * 100 * avg_price "
            "WHERE trade_date = %s AND amount IS NULL AND vol IS NOT NULL AND avg_price IS NOT NULL",
            (d,),
        )
        return int(cur.rowcount)


def _equity_after_quotes_fill(conn: Any, d: _dt.date) -> str | None:
    """应急补进收盘行后,15:45 日终权益若是按表现价估的(priced_n < positions_n)⇒ 按真收盘价重算一次(审计 C-13).

    停手线基准(当日 −5% / 本周 −12%)读 `account_equity_daily`;10-14 / 10-16 两日 15:45 收盘价不在 ⇒ priced_n=0、
    按持仓表现价估,收盘行补齐后**不重算**。17:20 仍在「收盘后 · 次日开盘前」窗内 ⇒ `run_account_equity` 有效。
    """
    try:
        conn.commit()
        row = conn.execute(
            "SELECT positions_n, priced_n FROM account_equity_daily WHERE trade_date = %s AND account_id = 'main'",
            (d,),
        ).fetchone()
        if not row:
            return None
        r = dict(row) if not isinstance(row, tuple) else {"positions_n": row[0], "priced_n": row[1]}
        if int(r.get("priced_n") or 0) >= int(r.get("positions_n") or 0):
            return None
        from src.fetch.desk_jobs import run_account_equity

        res = run_account_equity(d)
        return f"日终权益按补进的收盘价重算(priced {r.get('priced_n')} → {res.get('priced_n')} / {res.get('positions_n')} · C-13)"
    except Exception as e:  # noqa: BLE001 · 重算失败不拖备源核对(15:45 那行仍在 · 如实留痕)
        logger.warning(f"tushare_backup · 日终权益重算失败 · {type(e).__name__}: {e!s:.120}")
        return f"日终权益重算失败({type(e).__name__})"


def _snapshot_members_after_quotes_fill(conn: Any, d: _dt.date) -> str | None:
    """应急补进当日收盘行后,主线成员快照当日缺行 ⇒ 补拍一次(幂等 · 失败只留痕).

    🔴 2026-10-18(旧设计残留审计 D-3 · 与 `_refresh_boards_after_ths_fill` 同形):`payoff_ledger` 16:05 快照
    押「15:30 iFinD 收盘班一定先到」;行情池烧穿日收盘行由本 17:20 班补进 ⇒ 16:05 判「当日无行」跳过快照,
    而快照是当日 `active_directions` 的 point-in-time 照片、事后补不回来(10-16 `mainline_member_ledger` 0 行)。
    17:20 时方向表仍是当日交易时那一版(研判场 / ICR 夜里才写)⇒ 与 16:05 等价。
    """
    try:
        conn.commit()  # 先落补进的收盘行,快照读得到当日收盘价
        row = conn.execute(
            "SELECT count(*) AS n FROM mainline_member_ledger WHERE trade_date = %s", (d,)
        ).fetchone()
        n = int((row.get("n") if isinstance(row, dict) else row[0]) or 0) if row else 0
        if n:
            return None
        from src.fetch.payoff_ledger import snapshot_mainline_members

        res = snapshot_mainline_members(conn, d)
        conn.commit()
        return f"主线成员快照补拍 {res.get('snapshot_rows', res)} 行(16:05 当日无收盘行跳过 · D-3)"
    except Exception as e:  # noqa: BLE001 · 快照补拍失败不拖备源核对
        logger.warning(f"tushare_backup · 主线成员快照补拍失败 · {type(e).__name__}: {e!s:.120}")
        return f"主线成员快照补拍失败({type(e).__name__})"


def _refresh_boards_after_ths_fill(conn: Any, d: _dt.date) -> str | None:
    """板块日线由备源补进来之后:资金流板块行若已写而涨幅列为空 ⇒ 重算板块行 + 板块吸筹页(返回账行 note).

    19:30 资金流写方读 `ths_concept_daily.pct_change` 当涨幅列;17:10 主源没写成、本班 20:20 才补到的那天,
    板块行涨幅整列为空且不会再有人回头算(10-16 实证)。重算失败只记 note,不影响补板块日线本身。
    """
    try:
        from src.fetch.ifind_capflow import refresh_board_pct_if_missing

        done = refresh_board_pct_if_missing(conn, d)
        if not done:
            return None
        # 板块吸筹页走自己的连接 ⇒ 先把补进来的板块日线与重算的板块行提交,否则它读不到(本连接非自动提交)
        conn.commit()
        from src.fetch.sector_accumulation import run_sector_accumulation

        acc = run_sector_accumulation(d)
        msg = f"板块日线晚到 ⇒ 资金流板块行涨幅重算 {done} · 板块吸筹页重算 {acc.get('status')} {acc.get('rows')}"
        logger.info(f"tushare_backup · {d} · {msg}")
        return msg
    except Exception as e:  # noqa: BLE001 · 重算是顺手补,失败不拖垮备源核对
        logger.warning(
            f"tushare_backup · {d} · 板块行涨幅重算失败 · {type(e).__name__}: {e!s:.150}"
        )
        return f"板块行涨幅重算失败 · {type(e).__name__}"


REDERIVE_AFTER_QUOTES_FILL: tuple[str, ...] = (
    "refresh_tn_returns",
    "payoff_ledger",
    "exit_quality",
    "winrate_strata",
)


def _rederive_after_quotes_fill(conn: Any, d: _dt.date) -> str | None:
    """应急补进当日收盘行后按 `REDERIVE_AFTER_QUOTES_FILL` 顺序重算(各自幂等 · 一个失败不挡后面 · 结果进账行 note).

    只在 `d` = 今天时跑:出场质量的持仓行取持仓表现价、分层胜率按计算日落批,都按「今天」取数 —— 手动补历史日不重算。
    赔率账只跑 tN 回填(`snapshot=False` · 快照归 D-3 钩子 · 时点照片不重拍)。每一步的 import 也在它自己的 try 里
    (导入失败只记那一步 · 不把已补好的收盘行账行写成失败行)。
    """
    if d != today_cn():
        return None

    def _tn() -> Any:
        from src.fetch.tn_returns_backfill import refresh_tn_returns

        return refresh_tn_returns()

    def _payoff() -> Any:
        from src.fetch.payoff_ledger import run_payoff_ledger

        return run_payoff_ledger(d, snapshot=False)

    def _exit_quality() -> Any:
        from src.fetch.exit_quality import run_exit_quality

        with db_session() as c:
            return run_exit_quality(c, as_of=d)

    def _strata() -> Any:
        from src.fetch.winrate_strata import run_winrate_strata

        return run_winrate_strata(score_date=d)

    steps: dict[str, Any] = {
        "refresh_tn_returns": _tn,
        "payoff_ledger": _payoff,
        "exit_quality": _exit_quality,
        "winrate_strata": _strata,
    }
    try:
        conn.commit()  # 各步走自己的连接 ⇒ 先把补进来的收盘行提交
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"tushare_backup · {d} · 派生账重算前提交失败 · {type(e).__name__}: {e!s:.120}"
        )
        return f"派生账重算未跑(提交失败 · {type(e).__name__})"
    bad: list[str] = []
    for name in REDERIVE_AFTER_QUOTES_FILL:
        try:
            steps[name]()
        except Exception as e:  # noqa: BLE001 · 重算是顺手补,失败不拖垮备源核对(次一交易日照常算)
            logger.warning(
                f"tushare_backup · {d} · 派生账重算 {name} 失败 · {type(e).__name__}: {e!s:.150}"
            )
            bad.append(f"{name}({type(e).__name__})")
    n = len(REDERIVE_AFTER_QUOTES_FILL)
    msg = f"派生账按补进的收盘行重算 {n - len(bad)}/{n}" + (
        f" · 失败 {'、'.join(bad)}" if bad else ""
    )
    logger.info(f"tushare_backup · {d} · {msg}")
    return msg


#: 「烧穿日」形态:主源当日整日 0 行,或本班补进的行数 ≥ 备源全量的这个比例 ⇒ 才同晚重算派生账
#: (09-23 / 09-24 只补 1~2 行的普通日不重算 · 评审 2026-10-26 ③)
REDERIVE_MIN_FILL_SHARE = 0.5


def is_burn_day_fill(ifind_rows: int, tushare_rows: int, filled: int) -> bool:
    """本班补行是不是烧穿日形态(纯函数):主源 0 行 ∧ 补进 >0,或补进 ≥ 备源全量 × `REDERIVE_MIN_FILL_SHARE`."""
    if filled <= 0:
        return False
    return ifind_rows == 0 or (
        tushare_rows > 0 and filled >= tushare_rows * REDERIVE_MIN_FILL_SHARE
    )


def _prior_note(conn: Any, d: _dt.date, item: str) -> str | None:
    """同一日同一项上一班账行的 note(20:20 复核班保留 17:20 的痕迹用)· 读失败 ⇒ None."""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT note FROM tushare_backup_daily WHERE trade_date = %(d)s AND item = %(i)s",
                {"d": d, "i": item},
            )
            r = cur.fetchone()
            return str(r["note"]) if r and r.get("note") else None
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"tushare_backup · {d} · 读上一班 note 失败 · {type(e).__name__}: {e!s:.120}"
        )
        return None


# ── 读主源当日行 ─────────────────────────────────────────────────────────


def _ifind_quotes(conn: Any, d: _dt.date) -> dict[str, dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, open, high, low, close, volume, amount, source_vendor FROM daily_quotes WHERE trade_date = %(d)s",
            {"d": d},
        )
        return {str(r["code"]): dict(r) for r in cur.fetchall() if r.get("source_vendor") != VENDOR}


def _vendor_rows(conn: Any, d: _dt.date, codes: list[str]) -> int:
    """这些码当日在主表里已有几行备源行(先前班补的)· 读失败返 0(只影响 note)."""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT count(*) AS n FROM daily_quotes "
                "WHERE trade_date = %(d)s AND source_vendor = %(v)s AND code = ANY(%(c)s)",
                {"d": d, "v": VENDOR, "c": list(codes)},
            )
            r = cur.fetchone()
            return int((r or {}).get("n") or 0)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"tushare_backup · {d} · 备源行计数失败 · {type(e).__name__}: {e!s:.120}")
        return 0


def _ifind_block(conn: Any, d: _dt.date) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, deal_amount, source_vendor FROM block_trade_history WHERE trade_date = %(d)s",
            {"d": d},
        )
        return [dict(r) for r in cur.fetchall() if r.get("source_vendor") != VENDOR]


def _ifind_ths(conn: Any, d: _dt.date) -> dict[str, dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT ts_code, open, high, low, close, vol, source_vendor FROM ths_concept_daily WHERE trade_date = %(d)s",
            {"d": d},
        )
        return {
            str(r["ts_code"]): dict(r) for r in cur.fetchall() if r.get("source_vendor") != VENDOR
        }


def _catalog(conn: Any) -> set[str]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT ts_code FROM ths_concept_index")
        return {str(r["ts_code"]) for r in cur.fetchall()}


# ── 一项一轮 ─────────────────────────────────────────────────────────────


def _row(d: _dt.date, item: str, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "trade_date": d,
        "item": item,
        "ifind_rows": None,
        "tushare_rows": None,
        "compared_rows": None,
        "mismatch_rows": None,
        "missing_in_ifind": None,
        "filled_rows": None,
        "note": None,
        "sample": None,
    }
    base.update(kw)
    return base


def derived_factor(prev_af: Any, prev_close: Any, pre_close: Any) -> float | None:
    """iFinD 口径复权因子延续(纯函数):前一日因子 × 前一日收盘 ÷ 交易所除权昨收 · 任一缺 / 非正 ⇒ None."""
    try:
        a, c0, pc = float(prev_af), float(prev_close), float(pre_close)
    except (TypeError, ValueError):
        return None
    if a <= 0 or c0 <= 0 or pc <= 0:
        return None
    return a if abs(c0 - pc) < 1e-9 else a * c0 / pc


_SQL_AF_TODO = """
SELECT q.code, p.adj_factor AS prev_af, p.close AS prev_close
FROM daily_quotes q
JOIN daily_quotes p ON p.code = q.code AND p.trade_date = %(prev)s
WHERE q.trade_date = %(d)s AND q.adj_factor IS NULL AND p.adj_factor IS NOT NULL
"""


def derive_adj_factor(
    conn: Any, d: _dt.date, ts: dict[str, dict[str, Any]], *, dry_run: bool = False
) -> dict[str, int]:
    """当日复权因子为空的码按 iFinD 口径延续(见模块头「复权因子例外」)· 只填空 · 返 {filled, exright, no_pre}."""
    from src.calendar.trade_calendar import load_calendar_into_memory, prev_trading_day

    try:
        prev = prev_trading_day(d)
    except Exception:  # noqa: BLE001 · 本进程没加载该年日历(CLI / 测试)⇒ 按需加载一次再判
        load_calendar_into_memory([d.year - 1, d.year])
        prev = prev_trading_day(d)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_AF_TODO, {"d": d, "prev": prev})
        todo = cur.fetchall()
    updates: list[tuple[float, str, _dt.date]] = []
    exright = no_pre = 0
    for r in todo:
        pre = (ts.get(str(r["code"])) or {}).get("pre_close")
        af = derived_factor(r["prev_af"], r["prev_close"], pre)
        if af is None:
            no_pre += 1
            continue
        if abs(af - float(r["prev_af"])) > 1e-12:
            exright += 1
        updates.append((af, str(r["code"]), d))
    if updates and not dry_run:
        with conn.cursor() as cur:
            cur.executemany(
                "UPDATE daily_quotes SET adj_factor = %s WHERE code = %s AND trade_date = %s AND adj_factor IS NULL",
                updates,
            )
    return {"filled": len(updates), "exright": exright, "no_pre": no_pre}


def _fill_valuation_and_factor(
    conn: Any, d: _dt.date, *, dry_run: bool = False, now: Any | None = None
) -> str | None:
    """DEC-321 · `daily_quotes` 估值 NULL 格 + 非 iFinD 行自由流通两列 + 复权因子官方值 · 返一句 note(没动静返 None · 失败不抛)."""
    from src.fetch import tushare_eod_fill as ef

    parts: list[str] = []
    try:
        q = ef.fill_quotes_valuation(conn, d, dry_run=dry_run)
        if q.get("rows"):
            parts.append(f"估值格按 tushare / 本地动态 PE 补 {q['rows']} 行 {q.get('cols')}")
        elif q.get("status") == "no_tushare":
            parts.append(f"估值格待补但 {q.get('reason')}")
    except Exception as e:  # noqa: BLE001
        parts.append(f"估值格补失败 {type(e).__name__}: {e!s:.100}")
    try:
        b = ef.fill_basic_free_share(conn, d, dry_run=dry_run)
        if b.get("rows"):
            parts.append(f"自由流通两列补 {b['rows']} 行")
    except Exception as e:  # noqa: BLE001
        parts.append(f"自由流通补失败 {type(e).__name__}: {e!s:.100}")
    try:
        a = ef.sync_adj_factor_official(conn, d, dry_run=dry_run)
        if a.get("status") == "not_published":
            # 17:20 班官方值常未到属正常(留延续值 · 17:00 / 19:40 补拉槽与 20:20 班会换);只有晚班还没有才写进账行
            from src.core.time_utils import now_cn

            n = now or now_cn()  # 钟可注入(测试按得住时钟 · 铁律 · test_clock_census_279)
            if n.hour >= 20:
                parts.append(
                    f"复权因子官方值 20 点后仍未发布(tushare {a.get('official_rows')} 行 · 留延续值)"
                )
        elif a.get("updated"):
            parts.append(
                f"复权因子换官方值 {a['updated']} 行(原为空 {a.get('null_filled')} · 与延续值差>1e-4 {a.get('derived_mismatch')})"
            )
    except Exception as e:  # noqa: BLE001
        parts.append(f"复权因子官方值同步失败 {type(e).__name__}: {e!s:.100}")
    return " · ".join(parts) or None


def run_item(conn: Any, d: _dt.date, item: str, *, dry_run: bool = False) -> dict[str, Any]:
    """一项:取备源 → 读主源 → 比 → 补缺 → 返账行(异常只进 note · 不抛)."""
    try:
        if item == "daily_quotes":
            ifind = _ifind_quotes(conn, d)
            ts = fetch_daily(d)
            diff = diff_quotes(ifind, ts)
            filled = 0
            if diff["missing_codes"] and not dry_run:
                # 缺码多是当日新股(iFinD 宇宙退本地时漏掉)⇒ 简称从 tushare 名录取(一次调用 · 占位行不用码当名)
                filled = fill_quotes(conn, d, ts, diff["missing_codes"], tushare_universe())
            af = derive_adj_factor(conn, d, ts, dry_run=dry_run)
            af_note = (
                f"复权因子按交易所除权昨收延续 {af['filled']} 只(当日除权 {af['exright']} · 缺昨收 {af['no_pre']})"
                if af["filled"] or af["no_pre"]
                else None
            )
            fill_note = _fill_valuation_and_factor(conn, d, dry_run=dry_run)
            if fill_note:
                af_note = f"{af_note} · {fill_note}" if af_note else fill_note
            if filled:
                snap_note = _snapshot_members_after_quotes_fill(conn, d)
                if snap_note:
                    af_note = f"{af_note} · {snap_note}" if af_note else snap_note
                eq_note = _equity_after_quotes_fill(conn, d)
                if eq_note:
                    af_note = f"{af_note} · {eq_note}" if af_note else eq_note
                if is_burn_day_fill(len(ifind), len(ts), filled):
                    re_note = _rederive_after_quotes_fill(conn, d)
                    if re_note:
                        af_note = f"{af_note} · {re_note}" if af_note else re_note
            elif diff["missing_codes"] and not dry_run:
                already = _vendor_rows(conn, d, diff["missing_codes"])
                if already:
                    prior = _prior_note(conn, d, item)
                    # 本类复核段不重复拼(同日手动重跑 20:20 班)
                    keep = [
                        x
                        for x in (prior or "").split(" · ")
                        if x and not x.startswith(("主表已有备源行", "复核班重跑"))
                    ]
                    prior = " · ".join(keep) or None
                    parts = [prior] if prior else []
                    if prior and "派生账" in prior and "失败" in prior:
                        re_note = _rederive_after_quotes_fill(conn, d)
                        if re_note:
                            parts.append(f"复核班重跑:{re_note}")
                    parts.append(f"主表已有备源行 {already}(先前班已补 · 本班 0)")
                    tail = " · ".join(parts)
                    af_note = f"{af_note} · {tail}" if af_note else tail
            return _row(
                d,
                item,
                ifind_rows=len(ifind),
                tushare_rows=len(ts),
                filled_rows=filled,
                note=af_note,
                **_pick(diff),
            )
        if item == "block_trade_history":
            ifind_b = _ifind_block(conn, d)
            ts_rows = fetch_block(d)
            diff = diff_block(ifind_b, ts_rows)
            filled = 0
            summary_filled = 0
            if should_fill_block(len(ifind_b), len(ts_rows)) and not dry_run:
                filled = fill_block(conn, d, ts_rows)
            if not dry_run:
                # 汇总表(p02317)与逐笔同一基础池,一起断 ⇒ 逐笔在了就由逐笔算出汇总补一行(有行不动)
                summary_filled = fill_block_summary(conn, d)
            note = (
                None
                if diff["missing_in_ifind"] == 0 or should_fill_block(len(ifind_b), len(ts_rows))
                else (
                    f"iFinD 有行而 tushare 多 {diff['missing_in_ifind']} 码 · 逐笔不部分补(seq 两家对不上)"
                )
            )
            picked = _pick(diff)
            picked["sample"] = {**picked["sample"], "summary_filled": summary_filled}
            return _row(
                d,
                item,
                ifind_rows=len(ifind_b),
                tushare_rows=len(ts_rows),
                filled_rows=filled,
                note=note,
                **picked,
            )
        if item == "ths_concept_daily":
            ifind = _ifind_ths(conn, d)
            ts = fetch_ths_daily(d)
            diff = diff_ths(ifind, ts, _catalog(conn))
            filled = 0
            note = None
            if diff["missing_codes"] and not dry_run:
                filled = fill_ths(conn, d, ts, diff["missing_codes"])
            amount_fixed = fill_ths_amount(conn, d) if not dry_run else 0
            if filled or amount_fixed:
                note = _refresh_boards_after_ths_fill(conn, d)
            return _row(
                d,
                item,
                ifind_rows=len(ifind),
                tushare_rows=diff["tushare_in_catalog"],
                filled_rows=filled,
                note=note,
                **_pick(diff),
            )
        if item == "a_share_universe":
            ts_u = tushare_universe()
            ifind_u: set[str] | None
            note = None
            try:
                from src.fetch.ifind_eod import a_share_universe

                ifind_u = {c.split(".")[0] for c in a_share_universe(d)}
            except Exception as e:  # noqa: BLE001 · 基础池烧穿等 ⇒ 记原因,不比
                ifind_u = None
                note = f"iFinD 宇宙取不到 · {type(e).__name__}: {e!s:.120}"
            diff = diff_universe(ifind_u, set(ts_u))
            return _row(
                d,
                item,
                ifind_rows=len(ifind_u) if ifind_u is not None else None,
                tushare_rows=len(ts_u),
                filled_rows=0,
                note=note,
                **_pick(diff),
            )
        raise ValueError(f"unknown item {item}")
    except Exception as e:  # noqa: BLE001 · 一项失败不拖垮其余项;失败留痕(note)而不是静默 0
        logger.error(f"tushare_backup · {item} {d} 失败 · {type(e).__name__}: {e!s:.200}")
        return _row(d, item, note=f"{type(e).__name__}: {e!s:.200}")


def _pick(diff: dict[str, Any]) -> dict[str, Any]:
    return {
        "compared_rows": diff.get("compared_rows"),
        "mismatch_rows": diff.get("mismatch_rows"),
        "missing_in_ifind": diff.get("missing_in_ifind"),
        "sample": diff.get("sample") or {},
    }


def _sample_json(sample: dict[str, Any] | None) -> Jsonb:
    """账行 `sample` 列:iFinD 侧值从 PG 读出是 Decimal / date ⇒ 默认 dumps 抛 TypeError,整轮账行连同之后的重算一起丢
    (2026-11-05 20:20 班首次有不一致行即撞上 · 无不一致的日子 sample 里没有库值,所以之前没响)."""
    return Jsonb(sample or {}, dumps=lambda x: json.dumps(x, ensure_ascii=False, default=str))


def write_rows(conn: Any, rows: list[dict[str, Any]]) -> int:
    with conn.transaction(), conn.cursor() as cur:
        for r in rows:
            cur.execute(_SQL_UPSERT, {**r, "sample": _sample_json(r.get("sample"))})
    return len(rows)


def run(
    d: _dt.date | None = None, *, items: Iterable[str] | None = None, dry_run: bool = False
) -> dict[str, Any]:
    """一轮四项(各自隔离)· 写账 · 返摘要."""
    day = d or today_cn()
    todo = [i for i in (items or ITEMS) if i in ITEMS]
    rows: list[dict[str, Any]] = []
    with db_session() as conn:
        for item in todo:
            rows.append(run_item(conn, day, item, dry_run=dry_run))
        if not dry_run:
            write_rows(conn, rows)
    summary = {
        r["item"]: {
            k: r.get(k)
            for k in (
                "ifind_rows",
                "tushare_rows",
                "compared_rows",
                "mismatch_rows",
                "missing_in_ifind",
                "filled_rows",
                "note",
            )
        }
        for r in rows
    }
    logger.info(f"tushare_backup · {day} · {json.dumps(summary, ensure_ascii=False)[:600]}")
    failed = [r["item"] for r in rows if r.get("tushare_rows") is None and r.get("note")]
    return {
        "trade_date": day.isoformat(),
        "items": summary,
        "failed_items": failed,
        "dry_run": dry_run,
    }


def read_latest(conn: Any) -> dict[str, Any]:
    """18:20 日报读口:最近一个有账的交易日的四行 + 最近一行龙虎榜同源复核(纯读).

    龙虎榜复核行 21:05 才写 ⇒ 18:20 时「最近一个有账的交易日」(当天 17:20 已写四项)还没有它 —— 单独取最近一行,
    否则它永远轮不到上日报。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS d FROM tushare_backup_daily WHERE item <> %(lhb)s",
            {"lhb": LHB_RECHECK_ITEM},
        )
        r = cur.fetchone()
        d = r["d"] if r else None
        cur.execute(
            "SELECT * FROM tushare_backup_daily WHERE item = %(lhb)s ORDER BY trade_date DESC LIMIT 1",
            {"lhb": LHB_RECHECK_ITEM},
        )
        lhb = cur.fetchone()
        if d is None:
            return {"trade_date": None, "rows": [], "lhb_recheck": dict(lhb) if lhb else None}
        cur.execute(
            "SELECT * FROM tushare_backup_daily WHERE trade_date = %(d)s AND item <> %(lhb)s ORDER BY item",
            {"d": d, "lhb": LHB_RECHECK_ITEM},
        )
        return {
            "trade_date": d,
            "rows": [dict(x) for x in cur.fetchall()],
            "lhb_recheck": dict(lhb) if lhb else None,
        }


def _render_lhb_recheck(r: dict[str, Any] | None) -> tuple[str, str]:
    """龙虎榜同源复核一行(纯函数)· 返 (行, 严重度) · 借列含义见 `LHB_RECHECK_ITEM`."""
    if not r:
        return ("　· ⚪ 龙虎榜同源复核:无账(21:05 复取没跑 / 首日)", "warn")
    smp = r.get("sample") or {}
    if isinstance(smp, str):
        try:
            smp = json.loads(smp)
        except ValueError:
            smp = {}
    seats = smp.get("inst_rows") or [None, None]
    d = r.get("trade_date")
    head = f"龙虎榜同源复核 {d}(19:00 首写 vs 21:05 复取)"
    if r.get("tushare_rows") is None:
        return (f"　· 🔴 {head}:复取失败({r.get('note') or '无原因'})", "bad")
    body = (
        f"上榜 {r.get('ifind_rows')}→{r['tushare_rows']} 只 · 席位 {seats[0]}→{seats[1]} 行 · "
        f"净额对不上 {r.get('mismatch_rows') or 0} 只 · 19:00 后才有 {r.get('missing_in_ifind') or 0} 只"
    )
    ok = (
        not (r.get("mismatch_rows") or 0)
        and not (r.get("missing_in_ifind") or 0)
        and r.get("ifind_rows") == r.get("tushare_rows")
        and seats[0] == seats[1]
    )
    note = f" · {r['note']}" if r.get("note") else ""
    return (f"　· {'✅' if ok else '⚠️'} {head}:{body}{note}", "ok" if ok else "warn")


def render_lines(
    data: dict[str, Any] | None, *, today: _dt.date | None = None
) -> tuple[list[str], str]:
    """日报段(纯函数)· 返 (行, 严重度 ok / warn / bad)· 备源没到与 0 分开印."""
    if not data or not data.get("rows"):
        return (["──────────\n【W4 备源核对】⚪ 无账(job 未跑 / 表空)· 不是「全一致」"], "warn")
    d = data["trade_date"]
    sev = "ok"
    lines: list[str] = []
    for r in data["rows"]:
        cn = ITEM_CN.get(str(r["item"]), str(r["item"]))
        if r.get("tushare_rows") is None:
            lines.append(f"　· 🔴 {cn}:备源未到 / 段失败({r.get('note') or '无原因'})")
            sev = "bad"
            continue
        parts = [
            f"iFinD {r.get('ifind_rows') if r.get('ifind_rows') is not None else '—'} / tushare {r['tushare_rows']}"
        ]
        if r.get("compared_rows") is not None:
            parts.append(f"比 {r['compared_rows']} 不一致 {r.get('mismatch_rows') or 0}")
        if r.get("missing_in_ifind") is not None:
            parts.append(f"iFinD 缺 {r['missing_in_ifind']} 补 {r.get('filled_rows') or 0}")
        flag = "✅"
        if (
            (r.get("mismatch_rows") or 0) > 0
            or (r.get("missing_in_ifind") or 0) > 0
            or r.get("note")
        ):
            flag = "⚠️"
            sev = "warn" if sev == "ok" else sev
        note = f" · {r['note']}" if r.get("note") else ""
        lines.append(f"　· {flag} {cn}:{' · '.join(parts)}{note}")
    if "lhb_recheck" in data:
        _lhb_line, _lhb_sev = _render_lhb_recheck(data.get("lhb_recheck"))
        lines.append(_lhb_line)
        if _lhb_sev == "bad":
            sev = "bad"
        elif _lhb_sev == "warn" and sev == "ok":
            sev = "warn"
    stale = ""
    if today and d and (today - d).days > 4:
        stale = f" ⚠️ 最近账在 {d}(超 4 天 · job 没跑?)"
        sev = "warn" if sev == "ok" else sev
    head = {"ok": "✅", "warn": "⚠️", "bad": "🔴"}[sev]
    return (
        [
            f"──────────\n【W4 备源核对】{head} tushare 日更备源 · 数据日 {d}(iFinD 主源不动 · 补缺只写认证列 · DEC-245 §6){stale}",
            *lines,
        ],
        sev,
    )


# ── 排班 ─────────────────────────────────────────────────────────────────


@scheduled_job(
    trigger="cron",
    operation="tushare_backup_reconcile",
    trading_day_only=True,
    hour=17,
    minute=20,
    day_of_week="mon-fri",
)
def job_tushare_backup_reconcile() -> dict[str, Any]:
    """17:20 · 四项事实类 tushare 备源核对 + 补缺(DEC-245 W4 · iFinD 收盘 15:30 / 大宗 16:30 / 板块 17:10 之后)."""
    return run()


@scheduled_job(
    trigger="cron",
    operation="tushare_backup_reconcile_boards",
    trading_day_only=True,
    hour=19,
    minute=40,
    day_of_week="mon-fri",
)
def job_tushare_backup_reconcile_boards() -> dict[str, Any]:
    """19:40 · 板块日 K 专班(DEC-321):tushare `ths_daily` 实测 ~19:00 才发布,17:20 班 0 行、20:20 班晚于 20:05 `main_driver_daily`;
    iFinD 17:10 板块没写的烧穿夜,本班补进 `ths_concept_daily`(只补缺 · 不覆盖)并重算板块派生(`_refresh_boards_after_ths_fill`)."""
    return run(items=["ths_concept_daily"])


@scheduled_job(
    trigger="cron",
    operation="tushare_backup_reconcile_late",
    trading_day_only=True,
    hour=20,
    minute=20,
    day_of_week="mon-fri",
)
def job_tushare_backup_reconcile_late() -> dict[str, Any]:
    """20:20 · 同一轮再核一次(大宗 iFinD 20:00 复核之后 · 幂等 upsert 同一日账行).

    🔴 2026-11-06:原本班末尾的「龙虎榜三日榜占比修正」(`ifind_lhb.fix_window_rates`)退役 —— 龙虎榜改由 tushare 单写
    (`tushare_lhb` 19:00 / 21:05),窗口累计榜的占比主写方直接取 tushare,不再需要事后修补。
    """
    out = run()
    # DEC-321:20:20 班补了行(大宗逐笔 / 收盘行 / 板块)⇒ 市场级博弈状态按补齐后的输入重算一次(20:00 复核整日 0 行那类烧穿日只有本班能补大宗)
    try:
        filled = sum(
            int((v or {}).get("filled_rows") or 0) for v in (out.get("items") or {}).values()
        )
        if filled and not out.get("dry_run"):
            from src.fetch.ifind_block_trade import rederive_market_state_after_recheck

            out["market_state_rederive"] = rederive_market_state_after_recheck(today_cn())
    except Exception as e:  # noqa: BLE001 · 只少这一步
        logger.warning(
            f"tushare_backup · 补行后重算市场级博弈失败 · {type(e).__name__}: {e!s:.120}"
        )
        out["market_state_rederive"] = {"error": f"{type(e).__name__}: {e!s:.120}"}
    return out


# ── CLI ──────────────────────────────────────────────────────────────────


def fill_history_quotes(start: _dt.date, end: _dt.date, *, dry_run: bool = False) -> dict[str, Any]:
    """历史日 K 回补一律走 tushare(零 iFinD 配额 · 只补 daily_quotes 缺行 · 不覆盖)."""
    from src.fetch.ifind_eod import trading_days_between

    out: dict[str, Any] = {}
    names: dict[str, str] | None = None
    with db_session() as conn:
        for day in trading_days_between(start, end):
            ifind = _ifind_quotes(conn, day)
            ts = fetch_daily(day)
            diff = diff_quotes(ifind, ts)
            filled = 0
            if diff["missing_codes"] and not dry_run:
                if names is None:
                    names = tushare_universe()
                filled = fill_quotes(conn, day, ts, diff["missing_codes"], names)
            out[day.isoformat()] = {
                "ifind": len(ifind),
                "tushare": len(ts),
                "missing": diff["missing_in_ifind"],
                "filled": filled,
                "mismatch": diff["mismatch_rows"],
            }
            logger.info(f"tushare_backup · fill-history {day} · {out[day.isoformat()]}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="DEC-245 W4 · tushare 日更备源核对 + 补缺(iFinD 主源不动)"
    )
    ap.add_argument("--date", help="交易日 YYYY-MM-DD(默认今日北京)")
    ap.add_argument("--items", nargs="*", choices=ITEMS, help="只跑这些项")
    ap.add_argument("--dry-run", action="store_true", help="只比不补不写账")
    ap.add_argument(
        "--fill-history", action="store_true", help="收盘行情历史缺行按 tushare 补(需 --from/--to)"
    )
    ap.add_argument("--from", dest="d0")
    ap.add_argument("--to", dest="d1")
    a = ap.parse_args(argv)
    if a.fill_history:
        if not (a.d0 and a.d1):
            ap.error("--fill-history 需要 --from 与 --to")
        res = fill_history_quotes(
            _dt.date.fromisoformat(a.d0), _dt.date.fromisoformat(a.d1), dry_run=a.dry_run
        )
    else:
        res = run(
            _dt.date.fromisoformat(a.date) if a.date else None, items=a.items, dry_run=a.dry_run
        )
    sys.stdout.write(json.dumps(res, ensure_ascii=False, indent=1, default=str) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "ITEMS",
    "ITEM_CN",
    "PRICE_TOL",
    "REL_TOL",
    "code6",
    "diff_block",
    "diff_quotes",
    "diff_ths",
    "diff_universe",
    "fetch_block",
    "fetch_daily",
    "fetch_ths_daily",
    "fill_block",
    "fill_block_summary",
    "fill_history_quotes",
    "fill_quotes",
    "fill_ths",
    "job_tushare_backup_reconcile",
    "job_tushare_backup_reconcile_boards",
    "job_tushare_backup_reconcile_late",
    "read_latest",
    "render_lines",
    "run",
    "run_item",
    "should_fill_block",
    "summary_from_detail",
    "tushare_universe",
]
