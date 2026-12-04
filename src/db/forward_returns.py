"""前向收益 —— 「之后表现」的唯一口径(重大修复 W1a · W0-SPEC §1.11 · 表 `forward_returns_daily` · 迁移 0340 · 2026-11-23).

## 它治什么

「之后涨了多少」此前 16 处各算各的:基价 7 种、复权 4 种(未复权原价 · × adj_factor 现乘 · 前复权视图 · 原价入场 × 前复权比)、
停牌按「这只票自己的行序」顺延的与按市场日序丢弃的并存(`inventory/B2` §6)。同一个「T+5」在两张表里可以是两个数,而且都自洽。

## 口径(只有一个 · 写死在下面的函数里)

1. **复权只用 `daily_quotes.adj_factor` 的比值**(后复权因子 · `config/data_dictionary.yaml` daily_quotes.adj_factor 写明只许用比值):
   `ret = (P_n × adj_n) / (P_0 × adj_0) − 1`,小数(0.05 = 涨 5 个百分点)。
2. **「第 N 日」按交易日历数**(`trade_calendar`),**不按这只票自己的行序**:第 N 个交易日这只票停牌(无行 · 或成交量 0 的占位行)
   ⇒ 那一格空并记进 `gaps`,**不顺延**到下一个有行的日子。
3. **截至 `as_of` 的纯函数**(W0-SPEC §0.2):只读库、不读墙钟、不调行情口。`daily_quotes` 没有时间戳列 ⇒ 「≤ as_of 的行」按
   **数据日**认:数据日 < as_of 的北京日期全收;数据日 = as_of 那天只在 as_of ≥ 收盘 `CLOSE_READY` 时收(盘中那一刻当天收盘还没有)。
   日子已到而那天**没到齐**(行数低于相邻已到齐交易日的 `COMPLETE_RATIO` · 回修 3:原「全市场有任意一行就算到齐」太松)
   = 收盘数据还没落全 ⇒ 记 `not_yet`(可补),不当停牌(`suspended` 是终值)。
4. 当日收盘封死涨停(`c0_sealed`:收盘 ≥ 涨停价 − `LIMIT_TOL`)⇒ 收盘价买不到;次日一字涨停(开 = 高 = 低 ∧ ≥ 涨停价 − `LIMIT_TOL`)
   或停牌 ⇒ `o1_buyable=false`(原因进 `o1_unbuyable_why`)。收益照算数,买不买得到由这两列说 —— 读方自己决定剔不剔。
5. 当日停牌(成交量 0 / 无行)的票不出行:没有可成交的收盘价当基价。
6. 有成交但 `adj_factor` 为空 ≠ 停牌(回修 3):那一格空、原因 `no_adj_factor`(可补 · 因子回填后重算),`o1_buyable` 照判;
   D 日因子为空的票照出一行(以 D 收盘为基的格带这个原因)。
7. 涨停价(`stk_limit_daily.up_limit`)的三种边界(主会话对生产只读核 @2026-11-23):新股上市首日等无涨跌幅日,源给的是哨兵值
   99999.99 / 999999.999 —— 收盘永远够不着 ⇒ `c0_sealed=false`、次日可买,这是对的;北交所 30% 涨跌幅有行,照常比;
   个别日子缺行 ⇒ 那一格走 `no_limit_price`(可补)。
8. **ETF(`board_rules.is_etf_code`)读场内日线 `etf_daily_quotes`**(W8 回修 H2 · 2026-11-23):ETF 不进 `daily_quotes`
   (迁移 0325 头注)· 场内成交价(开 / 收),不用 `etf_fund_daily` 单位净值(净值不是买卖价)· 这张表没有复权因子 ⇒
   **按未复权场内价算**,`gaps` 里如实带一条 `adj: etf_unadjusted`(不静默)· 「第 N 日」照旧按交易日历数、那一天没有行那一格空不顺延 ·
   成交量列是 `vol_shou` · 次日一字判法同个股,涨停价读这张表自己的 `up_limit`(只算股票型 ETF;跨境 / 商品等留空 ⇒ 判不出 `no_limit_price`)·
   「到齐」按 `etf_daily_quotes` 自己的行数比。只扩了盘中某价起算这条路(`forward_from_price`);表 `forward_returns_daily`(`build`)照旧只建个股。
9. 基准日这只码**一行都没有**(`no_base_row`)而次日也没有行 ⇒ 分不清「停牌」与「这张表不收这只码」⇒ `o1_buyable` 判不出(None ·
   原因进 `gaps['o1_buyable']`),不印成「次日买不到」(W8 回修 H2 · 评审 R2:原样会把不认的码念成停牌)。

## 谁用

- 表:`build(conn, trade_date, as_of)` 出行 → `upsert(conn, rows, refill_only=…)` 落表(作业 `src/fetch/forward_returns_job.py`);
- 盘中某一刻的价:`forward_from_price(conn, code, trade_date, price)` —— 机会账、夜里结算、执行官读数复核**只许经它**算「之后表现」。
- 未复权的五处旧算法(周会读口 · 执行官自评 · 三段账 · 放量哨 · 对照基线)由 W8 换到这里,换尺那天记进各自列说明,历史行不重算。
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row

from src.core.board_rules import is_etf_code
from src.core.time_utils import _CN_TZ

#: 列名 ↔ (基价点, 终点):点 = (第几个交易日, 'o' 开盘 / 'c' 收盘);第 0 日 = trade_date
CELLS: dict[str, tuple[tuple[int, str], tuple[int, str]]] = {
    "ret_c0_o1": ((0, "c"), (1, "o")),
    "ret_c0_c1": ((0, "c"), (1, "c")),
    "ret_c0_c3": ((0, "c"), (3, "c")),
    "ret_c0_c5": ((0, "c"), (5, "c")),
    "ret_o1_c1": ((1, "o"), (1, "c")),
    "ret_o1_c3": ((1, "o"), (3, "c")),
    "ret_o1_c5": ((1, "o"), (5, "c")),
}
#: 要读的交易日序号(第 0 / 1 / 3 / 5 个交易日)
HORIZONS: tuple[int, ...] = (1, 3, 5)
#: 与涨停价比较的容差(元)· 与 `src/fetch/research_call_ledger.OPEN_LIMIT_TOL` 同值同义(开盘 ≥ 涨停价 − 0.001 ⇒ 买不进)
LIMIT_TOL = Decimal("0.001")
#: 当天收盘数据可读的北京时刻(收盘 15:00 · 盘中那一刻当日收盘还没有)
CLOSE_READY = time(15, 0)
#: `gaps` 的原因值
GAP_SUSPENDED = "suspended"
GAP_NOT_YET = "not_yet"
GAP_NO_LIMIT = "no_limit_price"
GAP_NO_ADJ = "no_adj_factor"
GAP_NO_BASE = "no_base_row"
#: ETF 那一行的口径说明(`gaps` 的键 · 值):场内日线没有复权因子 ⇒ 未复权(W8 回修 H2 · 不是缺格,是口径)
GAP_KEY_ADJ = "adj"
GAP_ETF_UNADJ = "etf_unadjusted"
#: 日线表 → 数「到齐」用的行数 SQL(白名单 · 表名不拼外来串)
_COUNT_SQL: dict[str, str] = {
    "daily_quotes": "SELECT trade_date, count(*) AS n FROM daily_quotes WHERE trade_date = ANY(%s) GROUP BY trade_date",
    "etf_daily_quotes": (
        "SELECT trade_date, count(*) AS n FROM etf_daily_quotes WHERE trade_date = ANY(%s) GROUP BY trade_date"
    ),
}
#: 某交易日行数 ≥ 相邻已到齐交易日行数 × 本值 ⇒ 那天收盘行算到齐(回修 3 · 主会话定「九成」)
COMPLETE_RATIO = 0.9
#: 收益小数保留位
ROUND = 6


def _as_cn(as_of: datetime) -> datetime:
    """as_of → 北京时刻;naive 一律当北京时刻(本系统所有 as_of 入参都是北京口径)."""
    return as_of.replace(tzinfo=_CN_TZ) if as_of.tzinfo is None else as_of.astimezone(_CN_TZ)


def _readable(d: date, as_of_cn: datetime) -> bool:
    """数据日 d 的收盘行截至 as_of 可读?"""
    day = as_of_cn.date()
    return d < day or (d == day and as_of_cn.time() >= CLOSE_READY)


def _next_trading_days(cur: Any, d: date, n: int) -> list[date]:
    cur.execute(
        "SELECT trade_date FROM trade_calendar WHERE trade_date > %s AND is_trading_day "
        "ORDER BY trade_date LIMIT %s",
        (d, n),
    )
    return [r["trade_date"] for r in cur.fetchall()]


def _is_trading_day(cur: Any, d: date) -> bool:
    cur.execute("SELECT is_trading_day FROM trade_calendar WHERE trade_date = %s", (d,))
    r = cur.fetchone()
    return bool(r and r["is_trading_day"])


def _ret(p0: Decimal, a0: Decimal, p1: Decimal, a1: Decimal) -> float | None:
    if not p0 or not a0 or p1 is None or a1 is None:
        return None
    return round(float((p1 * a1) / (p0 * a0)) - 1.0, ROUND)


def _traded(row: dict[str, Any] | None) -> bool:
    """这一天这只票真有成交(停牌占位行 = 成交量 0 · O=H=L=C = 前收)· 复权因子缺不算停牌(回修 3 · 另记 no_adj_factor)."""
    return bool(
        row and row.get("volume") and row.get("open") is not None and row.get("close") is not None
    )


def _load(
    cur: Any, days: Sequence[date], codes: Iterable[str] | None
) -> dict[tuple[str, date], dict[str, Any]]:
    sql = (
        "SELECT code, trade_date, open, high, low, close, volume, adj_factor FROM daily_quotes "
        "WHERE trade_date = ANY(%(d)s)"
    )
    params: dict[str, Any] = {"d": list(days)}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        params["c"] = list(codes)
    cur.execute(sql, params)
    return {(r["code"], r["trade_date"]): dict(r) for r in cur.fetchall()}


def _dec(v: Any) -> Decimal | None:
    """场内日线是 double ⇒ 转 Decimal(与个股 numeric 列同一种算术 · 经 str 不带二进制尾数)."""
    return None if v is None else Decimal(str(v))


def _load_etf(cur: Any, days: Sequence[date], code: str) -> dict[tuple[str, date], dict[str, Any]]:
    """ETF 场内日线(W8 回修 H2)· 形状同 `_load`:成交量 = `vol_shou` · 复权因子恒 1(这张表没有因子 ⇒ 未复权 · 调用方在 gaps 写明)·
    多带一列 `up_limit`(涨停价在这张表自己身上 · 只算股票型 ETF)."""
    cur.execute(
        "SELECT code, trade_date, open, high, low, close, vol_shou, up_limit FROM etf_daily_quotes "
        "WHERE trade_date = ANY(%(d)s) AND code = %(c)s",
        {"d": list(days), "c": code},
    )
    out: dict[tuple[str, date], dict[str, Any]] = {}
    for r in cur.fetchall():
        out[(r["code"], r["trade_date"])] = {
            "code": r["code"],
            "trade_date": r["trade_date"],
            **{k: _dec(r[k]) for k in ("open", "high", "low", "close", "up_limit")},
            "volume": r["vol_shou"],
            "adj_factor": Decimal(1),
        }
    return out


def _loaded_days(cur: Any, days: Sequence[date], *, table: str = "daily_quotes") -> set[date]:
    """这些交易日里收盘行**到齐**的(回修 3):从第一天之前的那个交易日起逐个交易日数行数,
    行数 ≥ 相邻已到齐那天 × COMPLETE_RATIO 才算到齐(到齐才更新参照);参照为 0(更早的数据也没有)时有行即算.
    `table`:个股 `daily_quotes` / ETF `etf_daily_quotes`(各按自己那张表的行数比 · W8 回修 H2)."""
    if not days:
        return set()
    first, last = min(days), max(days)
    cur.execute(
        "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %s AND trade_date >= "
        "COALESCE((SELECT max(trade_date) FROM trade_calendar WHERE is_trading_day AND trade_date < %s), %s) "
        "ORDER BY trade_date",
        (last, first, first),
    )
    span = [r["trade_date"] for r in cur.fetchall()]
    cur.execute(_COUNT_SQL[table], (span,))
    counts = {r["trade_date"]: int(r["n"]) for r in cur.fetchall()}
    ref = counts.get(span[0], 0) if span and span[0] < first else 0
    out: set[date] = set()
    for d in span:
        if d < first:
            continue
        n = counts.get(d, 0)
        if n > 0 and (ref == 0 or n >= COMPLETE_RATIO * ref):
            ref = n
            out.add(d)
    return out & set(days)


def _limits(
    cur: Any, days: Sequence[date], codes: Iterable[str] | None
) -> dict[tuple[str, date], Decimal]:
    sql = "SELECT code, trade_date, up_limit FROM stk_limit_daily WHERE trade_date = ANY(%(d)s)"
    params: dict[str, Any] = {"d": list(days)}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        params["c"] = list(codes)
    cur.execute(sql, params)
    return {
        (r["code"], r["trade_date"]): r["up_limit"]
        for r in cur.fetchall()
        if r["up_limit"] is not None
    }


def _point(
    code: str,
    k: int,
    side: str,
    days: dict[int, date | None],
    quotes: dict[tuple[str, date], dict[str, Any]],
    loaded: set[date],
    as_of_cn: datetime,
) -> tuple[tuple[Decimal, Decimal] | None, str | None]:
    """第 k 个交易日的 (价, 复权因子) 或 (None, 原因)."""
    d = days.get(k)
    if d is None or not _readable(d, as_of_cn) or d not in loaded:
        return None, GAP_NOT_YET
    row = quotes.get((code, d))
    if not _traded(row):
        return None, GAP_SUSPENDED
    assert row is not None
    if row.get("adj_factor") is None:
        return None, GAP_NO_ADJ
    return (row["open"] if side == "o" else row["close"], row["adj_factor"]), None


def _o1(
    code: str,
    days: dict[int, date | None],
    quotes: dict[tuple[str, date], dict[str, Any]],
    loaded: set[date],
    limits: dict[tuple[str, date], Decimal],
    as_of_cn: datetime,
) -> tuple[bool | None, str | None, str | None]:
    """D+1 开盘买不买得到 · 返 (o1_buyable, o1_unbuyable_why, gaps 原因)· 只看 D+1 那一行与涨停价,不要复权因子."""
    d1 = days.get(1)
    if d1 is None or not _readable(d1, as_of_cn) or d1 not in loaded:
        return None, None, GAP_NOT_YET
    row = quotes.get((code, d1))
    if not _traded(row):
        return False, "suspended", None
    assert row is not None
    up1 = limits.get((code, d1))
    if up1 is None:
        return None, None, GAP_NO_LIMIT
    if _one_word_up(row, up1):
        return False, "one_word_limit_up", None
    return True, None, None


def _one_word_up(row: dict[str, Any], up: Decimal) -> bool:
    o, h, lo = row["open"], row["high"], row["low"]
    return o == h == lo and o >= up - LIMIT_TOL


def build(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    *,
    codes: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """截至 `as_of` 的 `trade_date` 那一天全部票的前向收益行(纯读 · 不落库)· trade_date 不是交易日 / 当天收盘不可读 ⇒ []."""
    as_of_cn = _as_cn(as_of)
    code_list = list(codes) if codes is not None else None
    with conn.cursor(row_factory=dict_row) as cur:
        if not _is_trading_day(cur, trade_date) or not _readable(trade_date, as_of_cn):
            return []
        nxt = _next_trading_days(cur, trade_date, max(HORIZONS))
        days: dict[int, date | None] = {0: trade_date}
        for k in HORIZONS:
            days[k] = nxt[k - 1] if len(nxt) >= k else None
        wanted = [d for d in days.values() if d is not None and _readable(d, as_of_cn)]
        quotes = _load(cur, wanted, code_list)
        loaded = _loaded_days(cur, wanted)
        lim_days = [d for d in (days[0], days[1]) if d is not None and d in wanted]
        limits = _limits(cur, lim_days, code_list)
    base_codes = sorted(
        c
        for (c, d), r in quotes.items()
        if d == trade_date and _traded(r) and (code_list is None or c in code_list)
    )
    out: list[dict[str, Any]] = []
    for code in base_codes:
        row0 = quotes[(code, trade_date)]
        rec: dict[str, Any] = {
            "trade_date": trade_date,
            "code": code,
            "next_trade_date": days[1],
        }
        gaps: dict[str, str] = {}
        for col, ((k0, s0), (k1, s1)) in CELLS.items():
            a, why_a = _point(code, k0, s0, days, quotes, loaded, as_of_cn)
            b, why_b = _point(code, k1, s1, days, quotes, loaded, as_of_cn)
            if a is None or b is None:
                rec[col] = None
                gaps[col] = str(why_a or why_b)
            else:
                rec[col] = _ret(a[0], a[1], b[0], b[1])
        up0 = limits.get((code, trade_date))
        if up0 is None:
            rec["c0_sealed"] = None
            gaps["c0_sealed"] = GAP_NO_LIMIT
        else:
            rec["c0_sealed"] = bool(row0["close"] >= up0 - LIMIT_TOL)
        rec["o1_buyable"], rec["o1_unbuyable_why"], why1 = _o1(
            code, days, quotes, loaded, limits, as_of_cn
        )
        if why1:
            gaps["o1_buyable"] = why1
        rec["gaps"] = gaps
        out.append(rec)
    return out


_COLS = (
    "trade_date",
    "code",
    *CELLS.keys(),
    "c0_sealed",
    "o1_buyable",
    "o1_unbuyable_why",
    "next_trade_date",
    "gaps",
)
#: 「还会变」的空格原因 —— 补算只动带这些原因的旧行(停牌那一格是终值)· 回修 3 加 no_adj_factor(因子回填后重算)
REFILLABLE_GAPS: tuple[str, ...] = (GAP_NOT_YET, GAP_NO_LIMIT, GAP_NO_ADJ)


def upsert(conn: Any, rows: list[dict[str, Any]], *, refill_only: bool = False) -> int:
    """落表 · 返实际写入 / 更新的行数 · 调用方提交.

    `refill_only=True`:已有的行只在它还带「未到日子 / 涨停价缺」的空格时才更新(补算近 N 日时用 · 已算全的行不动)。
    """
    if not rows:
        return 0
    cols = ", ".join(_COLS)
    vals = ", ".join(f"%({c})s" for c in _COLS)
    upd = ", ".join(f"{c} = EXCLUDED.{c}" for c in _COLS if c not in ("trade_date", "code"))
    where = ""
    if refill_only:
        conds = " || ".join(f'@ == "{g}"' for g in REFILLABLE_GAPS)
        where = f" WHERE jsonb_path_exists(forward_returns_daily.gaps, '$.* ? ({conds})')"
    sql = (
        f"INSERT INTO forward_returns_daily ({cols}, built_at) VALUES ({vals}, now()) "
        f"ON CONFLICT (trade_date, code) DO UPDATE SET {upd}, built_at = now(){where}"
    )
    n = 0
    with conn.cursor() as cur:
        for r in rows:
            cur.execute(sql, {**r, "gaps": json.dumps(r.get("gaps") or {}, ensure_ascii=False)})
            n += cur.rowcount or 0
    return n


def forward_from_price(
    conn: Any,
    code: str,
    trade_date: date,
    price: float | Decimal,
    *,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """盘中某一刻的价 → 到当日收盘与之后各点的收益 + `o1_buyable`(同一口径 · 复权比值 · 交易日历数日).

    返回 {code, trade_date, price, ret_px_c0, ret_px_o1, ret_px_c1, ret_px_c3, ret_px_c5, o1_buyable, o1_unbuyable_why, gaps}。
    `as_of` 给了 ⇒ 截至那一刻(回放用);不给 ⇒ 库里有什么算什么(不读墙钟)。
    基准日(回修 3):收盘已到齐而这只票没有行 ⇒ 各格原因 `no_base_row`;是停牌占位行 ⇒ `suspended`;因子缺 ⇒ `no_adj_factor`;
    收盘还没到 / 没到齐 ⇒ `not_yet`。`price` 为 None / NaN / ≤0、`trade_date` 不是交易日 ⇒ ValueError。
    ETF(`is_etf_code`)读 `etf_daily_quotes` · 未复权 · `gaps['adj'] = 'etf_unadjusted'`(模块头第 8 条);基准日与次日都没有行 ⇒
    `o1_buyable` 判不出(None · `gaps['o1_buyable'] = 'no_base_row'` · 第 9 条)。
    """
    if price is None:
        raise ValueError("price 必填(None)")
    try:
        px = Decimal(str(price))
    except ArithmeticError as e:
        raise ValueError(f"price 不是数:{price!r}") from e
    if px.is_nan() or not px.is_finite() or px <= 0:
        raise ValueError(f"price 必须是 > 0 的有限数 · 收到 {price!r}")
    as_of_cn = _as_cn(as_of) if as_of is not None else datetime(9999, 12, 31, 23, 59, tzinfo=_CN_TZ)
    out: dict[str, Any] = {"code": code, "trade_date": trade_date, "price": float(px)}
    gaps: dict[str, str] = {}
    etf = is_etf_code(code)
    with conn.cursor(row_factory=dict_row) as cur:
        if not _is_trading_day(cur, trade_date):
            raise ValueError(f"trade_date {trade_date} 不是交易日")
        nxt = _next_trading_days(cur, trade_date, max(HORIZONS))
        days: dict[int, date | None] = {0: trade_date}
        for k in HORIZONS:
            days[k] = nxt[k - 1] if len(nxt) >= k else None
        wanted = [d for d in days.values() if d is not None and _readable(d, as_of_cn)]
        lim_days = [d for d in (days[1],) if d is not None and d in wanted]
        if etf:  # W8 回修 H2:ETF 读场内日线(未复权 · 涨停价在同一张表上)
            quotes = _load_etf(cur, wanted, code)
            loaded = _loaded_days(cur, wanted, table="etf_daily_quotes")
            limits = {
                (c, d): r["up_limit"]
                for (c, d), r in quotes.items()
                if d in lim_days and r.get("up_limit") is not None
            }
        else:
            quotes = _load(cur, wanted, [code])
            loaded = _loaded_days(cur, wanted)
            limits = _limits(cur, lim_days, [code])
    row0 = quotes.get((code, trade_date))
    # 基准日这只票的状态(回修 3):没到 / 没到齐 ⇒ not_yet · 到齐而无行 ⇒ no_base_row · 占位行 ⇒ suspended · 因子缺 ⇒ no_adj_factor
    base_why: str | None = None
    if not _readable(trade_date, as_of_cn) or trade_date not in loaded:
        base_why = GAP_NOT_YET
    elif row0 is None:
        base_why = GAP_NO_BASE
    elif not _traded(row0):
        base_why = GAP_SUSPENDED
    elif row0.get("adj_factor") is None:
        base_why = GAP_NO_ADJ
    a0 = None if base_why else row0["adj_factor"]  # type: ignore[index]
    for col, (k, side) in (
        ("ret_px_c0", (0, "c")),
        ("ret_px_o1", (1, "o")),
        ("ret_px_c1", (1, "c")),
        ("ret_px_c3", (3, "c")),
        ("ret_px_c5", (5, "c")),
    ):
        if base_why is not None:
            out[col] = None
            gaps[col] = base_why
            continue
        p, why = _point(code, k, side, days, quotes, loaded, as_of_cn)
        if p is None:
            out[col] = None
            gaps[col] = str(why)
        else:
            out[col] = _ret(px, a0, p[0], p[1])  # type: ignore[arg-type]
    buyable, why_unbuy, why1 = _o1(code, days, quotes, loaded, limits, as_of_cn)
    if buyable is False and why_unbuy == "suspended" and base_why == GAP_NO_BASE:
        # 基准日到齐而这只码没有行、次日也没有行 ⇒ 判不出买不买得到(可能是这张表根本不收它)· 不印成「次日停牌买不到」(H2 · R2)
        buyable, why_unbuy, why1 = None, None, GAP_NO_BASE
    out["o1_buyable"], out["o1_unbuyable_why"] = buyable, why_unbuy
    if why1:
        gaps["o1_buyable"] = why1
    if etf:
        gaps[GAP_KEY_ADJ] = GAP_ETF_UNADJ  # 口径说明(不是缺格):场内日线没有复权因子 ⇒ 未复权
    out["gaps"] = gaps
    return out


__all__ = [
    "CELLS",
    "CLOSE_READY",
    "COMPLETE_RATIO",
    "HORIZONS",
    "LIMIT_TOL",
    "REFILLABLE_GAPS",
    "build",
    "forward_from_price",
    "upsert",
]
