"""外盘映射底图(派工单 E1 · DEC-341 · 规则 `sentinel.catalyst_disposal` 的原料 · 只出联动读数与名单)

## 它回答什么(市场逻辑一句话)

「隔夜动得大的那几项外盘,在 A 股对应哪几个板块、板块里成交额靠前的是谁」—— 外盘序列(美股指数 · 美股行业与商品 ETF ·
国内商品期货主连 · 港股)与 A 股行业板块日收益近 20 日 / 120 日的联动强弱,**相关与弹性并排**;外盘先落在开盘价上,
所以另并排一组「外盘收益 对 板块**超额**开盘缺口」的相关与弹性(超额 = 减去当天全部行业板块开盘缺口的中位数 ·
去掉「全市场一起高开低开」那一块,否则全球避险那几天每个板块都显得和金价联动)。

## 时区怎么对(写死的计算方法)

- **隔夜**(`overnight`):美国交易日 s 的收益 ↔ s 之后第一个 A 股交易日 t;同一个 t 只配一次(美国休市那几天不配)。
  美股序列:`benchmark_quotes`(^GSPC · ^IXIC · 长历史)· `us_daily_archive`(行业与商品 ETF · tushare 翻页补数 · 覆盖不全 ⇒ n 照印)。
- **同日**(`same_day`):国内商品期货主连 `futures_daily_archive` 与港股 `benchmark_quotes(HSI)` 跟 A 股同一个交易日配对
  (国内期货日线含前一晚夜盘 · 06:57 哨兵预核时那一根还没收 ⇒ 只进 `rows` 的底图,**不进「隔夜动得大」的名单**)。
- 汇率:库里没有 USD/CNY 日线(回执 §4)⇒ 用美元指数 ETF `UUP` 做隔夜代理,写明是代理。

## 不能判什么

联动是近 20 / 120 日的统计读数,不说明天一定跟;「外盘只影响开盘价、不改日内方向」这类话是读法,不是本模块的产出。
本模块只出联动读数与名单,不进任何闸、不进任何叫醒条件(`overnight_lines` 进哨兵预核包「外盘映射」段 · `readiness_sentinel_job.external_map_section` · 收尾 A ⑪ 接上)。
"""

from __future__ import annotations

import datetime as _dt
import math
import statistics
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 外盘序列(键 → (人话名, 类别, 对齐, 取数源))
SERIES: dict[str, tuple[str, str, str]] = {
    "bq:^GSPC": ("标普500", "us_index", "overnight"),
    "bq:^IXIC": ("纳斯达克", "us_index", "overnight"),
    "us:SOXX": ("费城半导体 ETF", "us_etf", "overnight"),
    "us:SMH": ("半导体 ETF(SMH)", "us_etf", "overnight"),
    "us:QQQ": ("纳指100 ETF", "us_etf", "overnight"),
    "us:IGV": ("美股软件 ETF", "us_etf", "overnight"),
    "us:BOTZ": ("机器人 ETF", "us_etf", "overnight"),
    "us:KWEB": ("中概互联 ETF", "us_etf", "overnight"),
    "us:XBI": ("生物科技 ETF", "us_etf", "overnight"),
    "us:TAN": ("光伏 ETF", "us_etf", "overnight"),
    "us:LIT": ("锂电 ETF", "us_etf", "overnight"),
    "us:URA": ("铀 ETF", "us_etf", "overnight"),
    "us:REMX": ("稀土 ETF", "us_etf", "overnight"),
    "us:ITA": ("美股军工 ETF", "us_etf", "overnight"),
    "us:XLE": ("美股能源 ETF", "us_etf", "overnight"),
    "us:GLD": ("黄金 ETF(隔夜金价代理)", "us_etf", "overnight"),
    "us:SLV": ("白银 ETF(隔夜银价代理)", "us_etf", "overnight"),
    "us:CPER": ("铜 ETF(隔夜铜价代理)", "us_etf", "overnight"),
    "us:COPX": ("铜矿 ETF", "us_etf", "overnight"),
    "us:USO": ("原油 ETF(隔夜油价代理)", "us_etf", "overnight"),
    "us:UUP": ("美元指数 ETF(汇率代理 · 库里没有 USD/CNY)", "us_etf", "overnight"),
    "fut:au0": ("沪金主连", "cn_future", "same_day"),
    "fut:ag0": ("沪银主连", "cn_future", "same_day"),
    "fut:cu0": ("沪铜主连", "cn_future", "same_day"),
    "fut:al0": ("沪铝主连", "cn_future", "same_day"),
    "fut:zn0": ("沪锌主连", "cn_future", "same_day"),
    "fut:ni0": ("沪镍主连", "cn_future", "same_day"),
    "fut:sn0": ("沪锡主连", "cn_future", "same_day"),
    "fut:SC0": ("原油主连", "cn_future", "same_day"),
    "fut:i0": ("铁矿主连", "cn_future", "same_day"),
    "fut:j0": ("焦炭主连", "cn_future", "same_day"),
    "fut:rb0": ("螺纹主连", "cn_future", "same_day"),
    "fut:LH0": ("生猪主连", "cn_future", "same_day"),
    "fut:m0": ("豆粕主连", "cn_future", "same_day"),
    "bq:HSI": ("恒生指数", "hk_index", "same_day"),
}
#: A 股板块:同花顺二级行业(881xxx · ths_concept_daily)
BOARD_PREFIX = "881"
#: 短窗 / 长窗(配对日数)
SHORT_PAIRS = 20
LONG_PAIRS = 120
#: 算相关至少要几个配对日(少于它不算 · 写判不出)
MIN_PAIRS = 10
#: 「联动强」:短窗相关(日收益或开盘缺口取大者)≥ 它(见回执判据五件 · B 类可滚动的读数门槛)
LINK_STRONG_CORR = 0.5
#: 「隔夜动得大」:这一项的 |涨跌| 在它自己近 LONG_PAIRS 个交易日 |涨跌| 分布里的分位 ≥ 它
MOVE_PCTILE = 0.9
#: 每个大动项列几个板块 · 每个板块列几只成分
TOP_BOARDS = 3
TOP_MEMBERS = 3
#: 取数回看(自然日 · 长窗 120 个配对日 + 余量)
FETCH_DAYS = 260


# ── 纯函数 ──────────────────────────────────────────────────────────


def corr_beta(xs: Sequence[float], ys: Sequence[float]) -> tuple[float | None, float | None]:
    """皮尔逊相关 · 弹性(y 对 x 的回归斜率)· 纯函数 · 少于 MIN_PAIRS 对或 x 没有波动 ⇒ (None, None)."""
    pairs = [
        (float(x), float(y))
        for x, y in zip(xs, ys, strict=False)
        if isinstance(x, (int, float))
        and isinstance(y, (int, float))
        and x == x
        and y == y
        and math.isfinite(x)
        and math.isfinite(y)
    ]
    if len(pairs) < MIN_PAIRS:
        return None, None
    n = len(pairs)
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    syy = sum((p[1] - my) ** 2 for p in pairs)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    if sxx <= 0:
        return None, None
    beta = sxy / sxx
    corr = sxy / math.sqrt(sxx * syy) if syy > 0 else None
    return (round(corr, 4) if corr is not None else None), round(beta, 4)


def align_overnight(ext: Mapping[date, float], a_days: Sequence[date]) -> dict[date, float]:
    """美国交易日 s 的收益 → s 之后第一个 A 股交易日(纯函数 · 同一个 A 股日只配最近的那一个美国日 · 中间没有美国日的 A 股日不配)."""
    out: dict[date, float] = {}
    days = sorted(a_days)
    us = sorted(ext)
    j = 0
    for i, t in enumerate(days):
        prev = days[i - 1] if i else None
        cands = []
        while j < len(us) and us[j] < t:
            if prev is None or us[j] >= prev:
                cands.append(us[j])
            j += 1
        if cands:
            out[t] = ext[cands[-1]]
    return out


def returns_from_closes(closes: Mapping[date, float]) -> dict[date, float]:
    ks = sorted(k for k, v in closes.items() if v)
    return {b: (closes[b] / closes[a] - 1) * 100 for a, b in zip(ks, ks[1:], strict=False)}


def link_rows(
    ext_ret: Mapping[date, float],
    boards: Mapping[str, Mapping[date, tuple[float | None, float | None]]],
    a_days: Sequence[date],
    align: str,
    d: date,
) -> list[dict[str, Any]]:
    """一项外盘 × 全部板块的联动(纯函数 · 截到 d 为止)· boards = {板块: {A 股日: (日收益, 开盘缺口)}}."""
    days = [x for x in sorted(a_days) if x <= d]
    paired = (
        align_overnight(ext_ret, days)
        if align == "overnight"
        else {x: ext_ret[x] for x in days if x in ext_ret}
    )
    pdays = [x for x in days if x in paired]
    out: list[dict[str, Any]] = []
    for code, ser in boards.items():
        common = [x for x in pdays if x in ser and ser[x][0] is not None]
        res: dict[str, Any] = {"board_code": code}
        for w, tag in ((SHORT_PAIRS, "20"), (LONG_PAIRS, "120")):
            win = common[-w:]
            xs = [paired[x] for x in win]
            c, b = corr_beta(xs, [ser[x][0] for x in win])  # type: ignore[misc]
            gc, gb = corr_beta(xs, [ser[x][1] for x in win])  # type: ignore[misc]
            res.update(
                {
                    f"corr{tag}": c,
                    f"beta{tag}": b,
                    f"n{tag}": len(win),
                    f"gap_corr{tag}": gc,
                    f"gap_beta{tag}": gb,
                }
            )
        out.append(res)
    return out


def excess_gaps(
    ser: Mapping[date, tuple[float | None, float | None]], median_gap: Mapping[date, float]
) -> dict[date, tuple[float | None, float | None]]:
    """板块开盘缺口 → 超额开盘缺口(减去当天全部行业板块开盘缺口的中位数 · 去掉「全市场一起高开低开」那一块 · 纯函数)."""
    out: dict[date, tuple[float | None, float | None]] = {}
    for x, (ret, gap) in ser.items():
        m = median_gap.get(x)
        out[x] = (ret, gap - m if gap is not None and m is not None else None)
    return out


def is_strong(r: Mapping[str, Any]) -> bool:
    vals = [r.get("corr20"), r.get("gap_corr20")]
    return any(v is not None and float(v) >= LINK_STRONG_CORR for v in vals)


def move_quantile(ret: Mapping[date, float], s: date) -> float | None:
    """s 那天 |涨跌| 在截到 s 的近 LONG_PAIRS 天 |涨跌| 里的分位(纯函数 · 少于 MIN_PAIRS 天 ⇒ None)."""
    ks = sorted(k for k in ret if k <= s)[-LONG_PAIRS:]
    if len(ks) < MIN_PAIRS or s not in ret:
        return None
    v = abs(ret[s])
    vals = [abs(ret[k]) for k in ks]
    return round(
        (sum(1 for x in vals if x < v) + 0.5 * sum(1 for x in vals if x == v)) / len(vals), 4
    )


# ── 读库 ────────────────────────────────────────────────────────────


def _f(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def load_series(conn: Any, lo: date, hi: date) -> dict[str, dict[date, float]]:
    """全部外盘序列的日收益 %(截到 hi 为止)."""
    out: dict[str, dict[date, float]] = {}
    bq = [k.split(":", 1)[1] for k in SERIES if k.startswith("bq:")]
    rows = conn.execute(
        "SELECT code, trade_date AS d, close FROM benchmark_quotes WHERE code = ANY(%s) "
        "AND trade_date BETWEEN %s AND %s AND close IS NOT NULL",
        (bq, lo, hi),
    ).fetchall()
    closes: dict[str, dict[date, float]] = {}
    for r in rows:
        closes.setdefault(f"bq:{r['code']}", {})[r["d"]] = float(r["close"])
    us = [k.split(":", 1)[1] for k in SERIES if k.startswith("us:")]
    rows = conn.execute(
        "SELECT ts_code AS code, trade_date AS d, close FROM us_daily_archive WHERE ts_code = ANY(%s) "
        "AND trade_date BETWEEN %s AND %s AND close IS NOT NULL",
        (us, lo, hi),
    ).fetchall()
    for r in rows:
        closes.setdefault(f"us:{r['code']}", {})[r["d"]] = float(r["close"])
    fut = [k.split(":", 1)[1] for k in SERIES if k.startswith("fut:")]
    rows = conn.execute(
        "SELECT symbol AS code, trade_date AS d, close FROM futures_daily_archive WHERE symbol = ANY(%s) "
        "AND trade_date BETWEEN %s AND %s AND close IS NOT NULL",
        (fut, lo, hi),
    ).fetchall()
    for r in rows:
        closes.setdefault(f"fut:{r['code']}", {})[r["d"]] = float(r["close"])
    for k, cs in closes.items():
        out[k] = returns_from_closes(cs)
    return out


def load_boards(
    conn: Any, lo: date, hi: date
) -> tuple[dict[str, dict[date, tuple[float | None, float | None]]], dict[str, str]]:
    rows = conn.execute(
        "SELECT ts_code AS code, trade_date AS d, pct_change, open, pre_close FROM ths_concept_daily "
        "WHERE starts_with(ts_code, %s) AND trade_date BETWEEN %s AND %s",
        (BOARD_PREFIX, lo, hi),
    ).fetchall()
    raw: dict[str, dict[date, tuple[float | None, float | None]]] = {}
    by_day: dict[date, list[float]] = {}
    for r in rows:
        o, pc = _f(r["open"]), _f(r["pre_close"])
        gap = (o / pc - 1) * 100 if o and pc else None
        raw.setdefault(str(r["code"]), {})[r["d"]] = (_f(r["pct_change"]), gap)
        if gap is not None:
            by_day.setdefault(r["d"], []).append(gap)
    med = {x: statistics.median(v) for x, v in by_day.items() if v}
    out = {code: excess_gaps(ser, med) for code, ser in raw.items()}
    names = {
        str(r["ts_code"]): str(r["name"])
        for r in conn.execute(
            "SELECT ts_code, name FROM ths_concept_index WHERE starts_with(ts_code, %s)",
            (BOARD_PREFIX,),
        ).fetchall()
    }
    return out, names


def a_trading_days(conn: Any, lo: date, hi: date) -> list[date]:
    return [
        r["trade_date"]
        for r in conn.execute(
            "SELECT trade_date FROM trade_calendar WHERE trade_date BETWEEN %s AND %s AND is_trading_day ORDER BY trade_date",
            (lo, hi),
        ).fetchall()
    ]


def compute(conn: Any, d: date) -> list[dict[str, Any]]:
    lo = d - timedelta(days=FETCH_DAYS)
    series = load_series(conn, lo - timedelta(days=10), d)
    boards, names = load_boards(conn, lo, d)
    days = a_trading_days(conn, lo, d)
    out: list[dict[str, Any]] = []
    for key, (name, kind, align) in SERIES.items():
        ret = series.get(key)
        if not ret:
            continue
        for r in link_rows(ret, boards, days, align, d):
            out.append(
                {
                    **r,
                    "calc_date": d,
                    "ext_key": key,
                    "ext_name": name,
                    "ext_kind": kind,
                    "align": align,
                    "board_name": names.get(r["board_code"]),
                }
            )
    return out


_SQL_INSERT = """
INSERT INTO external_link_daily (calc_date, ext_key, board_code, ext_name, ext_kind, align, board_name,
    corr20, beta20, n20, corr120, beta120, n120, gap_corr20, gap_beta20, gap_corr120, gap_beta120, built_at)
VALUES (%(calc_date)s, %(ext_key)s, %(board_code)s, %(ext_name)s, %(ext_kind)s, %(align)s, %(board_name)s,
    %(corr20)s, %(beta20)s, %(n20)s, %(corr120)s, %(beta120)s, %(n120)s,
    %(gap_corr20)s, %(gap_beta20)s, %(gap_corr120)s, %(gap_beta120)s, now())
"""


def write(conn: Any, d: date, rows: Sequence[Mapping[str, Any]]) -> int:
    conn.execute("DELETE FROM external_link_daily WHERE calc_date = %s", (d,))
    for r in rows:
        conn.execute(_SQL_INSERT, dict(r))
    return len(rows)


def run_external_map(d: date | None = None) -> dict[str, Any]:
    from src.db.pool import db_session

    d = d or today_cn()
    with db_session() as conn:
        rows = compute(conn, d)
        n = write(conn, d, rows)
        conn.commit()
    present = sorted({r["ext_key"] for r in rows})
    return {
        "date": str(d),
        "rows": n,
        "series": present,
        "series_missing": sorted(set(SERIES) - set(present)),
    }


@scheduled_job(
    trigger="cron",
    operation="external_map",
    trading_day_only=True,
    hour=21,
    minute=30,
    day_of_week="mon-fri",
)
def job_external_map() -> dict[str, Any]:
    """交易日 21:30 · 外盘映射底图(外盘序列 × 同花顺行业板块 · 近 20 / 120 个配对日相关与弹性 · 0-LLM)."""
    from src.db.job_receipts import note_receipt

    out = run_external_map()
    note_receipt(
        rows_written=out["rows"],
        covers_date=_dt.date.fromisoformat(out["date"]),
        degraded=bool(out["series_missing"]),
        source="external_link_daily ← benchmark_quotes · us_daily_archive · futures_daily_archive · ths_concept_daily",
    )
    return out


# ── 读函数(主会话接进哨兵预核包)───────────────────────────────────


def _latest_calc(conn: Any, d: date) -> date | None:
    r = conn.execute(
        "SELECT max(calc_date) AS c FROM external_link_daily WHERE calc_date < %s", (d,)
    ).fetchone()
    return r["c"] if r else None


def _members(conn: Any, board: str, day: date) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT q.code, s.name, q.amount FROM ths_concept_member m "
        "JOIN daily_quotes q ON q.code = m.code AND q.trade_date = %s "
        "LEFT JOIN stocks s ON s.code = q.code WHERE m.concept_code = %s AND q.amount IS NOT NULL "
        "ORDER BY q.amount DESC LIMIT %s",
        (day, board, TOP_MEMBERS),
    ).fetchall()
    return [
        {"code": str(r["code"]), "name": r["name"], "amount_yi": round(float(r["amount"]) / 1e8, 2)}
        for r in rows
    ]


# rule:sentinel.catalyst_disposal
def rows(conn: Any, d: date) -> list[dict[str, Any]]:
    """A 股交易日 d 开盘前:隔夜动过的外盘项 × 联动最强的板块与成分(结构化 · 读函数).

    每项 {ext_key, ext_name, us_date, ret_pct, move_q, big, calc_date, boards:[{board_code, board_name, corr20, beta20,
    gap_corr20, gap_beta20, n20, corr120, n120, strong, members:[{code, name, amount_yi}]}]};联动表用 d 之前最近一次算的那份
    (截到 d 的前一个 A 股交易日 · 不偷看 d 当天)。只有 `overnight` 对齐的项进这里(国内期货 · 港股只在底图表里)。
    """
    cd = _latest_calc(conn, d)
    if cd is None:
        return []
    lo = cd - timedelta(days=FETCH_DAYS)
    series = load_series(conn, lo, d - timedelta(days=1))
    out: list[dict[str, Any]] = []
    for key, (name, _kind, align) in SERIES.items():
        if align != "overnight":
            continue
        ret = series.get(key) or {}
        fresh = [s for s in ret if cd <= s < d]
        if not fresh:
            continue
        s = max(fresh)
        q = move_quantile(ret, s)
        links = [
            dict(r)
            for r in conn.execute(
                "SELECT board_code, board_name, corr20, beta20, gap_corr20, gap_beta20, n20, corr120, gap_corr120, n120 "
                "FROM external_link_daily WHERE calc_date = %s AND ext_key = %s",
                (cd, key),
            ).fetchall()
        ]
        for lk in links:
            for k in ("corr20", "beta20", "gap_corr20", "gap_beta20", "corr120", "gap_corr120"):
                lk[k] = _f(lk[k])
            lk["strong"] = is_strong(lk)
        strong = sorted(
            (lk for lk in links if lk["strong"]),
            key=lambda lk: -max(v for v in (lk["corr20"], lk["gap_corr20"]) if v is not None),
        )[:TOP_BOARDS]
        for lk in strong:
            lk["members"] = _members(conn, lk["board_code"], cd)
        out.append(
            {
                "ext_key": key,
                "ext_name": name,
                "us_date": s,
                "ret_pct": round(ret[s], 4),
                "move_q": q,
                "big": q is not None and q >= MOVE_PCTILE,
                "calc_date": cd,
                "boards": strong,
                "n_links": len(links),
            }
        )
    return out


# rule:sentinel.catalyst_disposal
def overnight_lines(conn: Any, d: date) -> list[str]:
    """隔夜动得大的那几项 → 联动最强的 A 股板块与成交额靠前的成分(一行一项 · 联动弱的不列板块 · 读函数)."""
    out: list[str] = []
    for r in rows(conn, d):
        if not r["big"]:
            continue
        head = f"{r['ext_name']}({r['ext_key']})隔夜 {r['ret_pct']:+.2f}%({r['us_date']} · |涨跌| 自身分位 {r['move_q']:.2f})"
        if not r["boards"]:
            out.append(
                f"{head} → 联动强的板块:无(近 20 个配对日相关都 < {LINK_STRONG_CORR} · 联动表 {r['calc_date']})"
            )
            continue
        parts = []
        for b in r["boards"]:
            mem = (
                "、".join(f"{m['name'] or ''}{m['code']}" for m in b.get("members") or [])
                or "成分缺"
            )
            parts.append(
                f"{b['board_name'] or b['board_code']}(日收益相关 {b['corr20'] if b['corr20'] is not None else '—'} · "
                f"开盘缺口相关 {b['gap_corr20'] if b['gap_corr20'] is not None else '—'} · 缺口弹性 {b['gap_beta20'] if b['gap_beta20'] is not None else '—'} · n{b['n20']}):{mem}"
            )
        out.append(f"{head} → " + " ‖ ".join(parts))
    return out


__all__ = [
    "LINK_STRONG_CORR",
    "MOVE_PCTILE",
    "SERIES",
    "align_overnight",
    "compute",
    "corr_beta",
    "is_strong",
    "job_external_map",
    "link_rows",
    "move_quantile",
    "overnight_lines",
    "returns_from_closes",
    "rows",
    "run_external_map",
]
