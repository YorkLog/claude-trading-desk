"""DEC-272 量尺体检 #2 的两把新尺 · 写方与历史回填共用的 DB 编排层(2026-10-07 用户拍板).

纯计算在 `src.core.open_entry`(开盘入场窗)与 `src.core.size_benchmark`(按总市值分档选指数),本模块只取数、拼更新。

| 新尺 | 落在哪 | 口径 |
|---|---|---|
| 市值匹配超额 `t{N}_alpha_sm` + `bench_code_sm` | 三本读数账 `mainline_member_ledger` / `shortlist_daily` / `ignition_evidence_ledger` | 收益不动(行日收盘 → 其后第 N 个交易日收盘 · 已存的 `t{N}_ret`),只把减数从沪深300 换成**按行日总市值分档**的指数(同一 `get_benchmark_tn_return` 算法)|
| 开盘入场 + 市值匹配 `*_x` | `decisions` | 决策时刻之后第一个可成交开盘入场 → 第 N 个交易日收盘;基准按入场前最后一个收盘日的总市值分档、同一开盘 → 收盘窗 · 见 `src.core.open_entry` |

🔴 **旧列一格不动**(沪深300 / 决策日收盘的 `t{N}_alpha` · `t{N}_return`):读数账的市值匹配列由 SQL 用**已存的** `t{N}_ret`
减指数收益算出(`round(t{N}_ret − 指数, 4)`),不重算、不改写旧收益;`decisions` 的 `*_x` 用单独的 UPDATE,只碰 `*_x` 列。

写方:`payoff_ledger._backfill_table_tn`(16:05 · 读数账)· `tn_returns_backfill.refresh_tn_returns`(16:00 · decisions)。
历史回填:`scripts/backfill_size_matched_alpha.py`(默认 dry-run · `--apply` 才写)。
"""

from __future__ import annotations

import datetime as _dt
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from src.core import open_entry as oe
from src.core.logging import get_logger
from src.core.size_benchmark import BENCH_SMALL, size_benchmark_map
from src.db import benchmark_quotes
from src.db.db_safety import missing_columns
from src.db.pool import db_session

logger = get_logger("fetch")

#: 读数账市值匹配列后缀(`t5_alpha` 旁边的 `t5_alpha_sm`)
SM_SUFFIX = "_sm"
#: decisions 开盘入场列后缀(`t5_return` 旁边的 `t5_return_x`)
X_SUFFIX = "_x"

#: 出场取数要往入场日后看多少自然日:20 个交易日 ≈ 28 自然日 + 最长法定假期 ~9 天,留余量
_BAR_LOOKAHEAD_DAYS = 60


# ══ 一 · 读数账:市值匹配超额(`*_alpha_sm`)══════════════════════════════════════


def bench_codes_for_pairs(
    conn: Any, pairs: Iterable[tuple[_dt.date, str]]
) -> dict[tuple[_dt.date, str], str]:
    """(基准起点日, 票) → 基准指数代码 · 每个起点日一趟 `size_benchmark_map`(取 ≤ 该日最近一行总市值 · 不前视)."""
    by_day: dict[_dt.date, set[str]] = defaultdict(set)
    for d, c in pairs:
        if d is not None and c:
            by_day[d].add(str(c))
    out: dict[tuple[_dt.date, str], str] = {}
    for d, codes in by_day.items():
        m = size_benchmark_map(conn, sorted(codes), d)
        for c in codes:
            out[(d, c)] = m.get(c, BENCH_SMALL)
    return out


def bench_close_tn_return(
    bench_code: str,
    base: _dt.date,
    n: int,
    cache: dict[tuple[str, _dt.date, int], float | None],
) -> float | None:
    """指数「起点日收盘 → 其后第 N 个交易日收盘」收益 · 与旧 alpha 同一个算法(`get_benchmark_tn_return`)· 按键缓存."""
    key = (bench_code, base, n)
    if key not in cache:
        cache[key] = benchmark_quotes.get_benchmark_tn_return(bench_code, base, n)
    return cache[key]


def sm_set_clause(fields: Iterable[str]) -> str:
    """`t5_alpha_sm = CASE WHEN t5_ret IS NULL THEN t5_alpha_sm ELSE round(t5_ret - %s::numeric, 4) END, …`

    🔑 用**行里已存的** `t{N}_ret` 做被减数(SQL 内算)—— 不重算个股收益、不碰旧列;收益还没到日的行原样不动。
    每个字段消费一个参数(指数收益)。
    """
    return ", ".join(
        f"{f}_alpha{SM_SUFFIX} = CASE WHEN {f}_ret IS NULL THEN {f}_alpha{SM_SUFFIX} "
        f"ELSE round({f}_ret - %s::numeric, 4) END"
        for f in fields
    )


def write_ledger_sm_row(
    conn: Any,
    table: str,
    base: _dt.date,
    code: str,
    bench_code: str,
    tn_days: Mapping[str, int],
    cache: dict[tuple[str, _dt.date, int], float | None],
    *,
    date_col: str = "trade_date",
    price_base: _dt.date | None = None,
) -> int:
    """单个 (起点日, 票) 写市值匹配列 · 返回写了几个窗(指数缺数据的窗不写 · 下次自愈).

    `base` = 行日(UPDATE 定位键);`price_base` = 指数收益的起点日(缺省 = `base`)——
    行日不是交易日时由 `payoff_ledger.price_base_day` 给 ≤ 行日最近交易日(台账 #1115 · 与个股 `t{N}_ret` 同基价)。
    """
    fields: list[str] = []
    vals: list[Any] = []
    pbase = price_base or base
    for f, n in tn_days.items():
        b = bench_close_tn_return(bench_code, pbase, n, cache)
        if b is None:
            continue
        fields.append(f)
        vals.append(b)
    if not fields:
        return 0  # 一个窗都没到日(或指数缺)⇒ 不写;`bench_code_sm` 与第一格超额同批落,不单独空写
    sets = [f"bench_code{SM_SUFFIX} = %s", sm_set_clause(fields)]
    params: list[Any] = [bench_code, *vals]
    params.extend([base, code])
    conn.execute(
        f"UPDATE {table} SET {', '.join(sets)} WHERE {date_col} = %s AND code = %s",  # noqa: S608 · 表名 / 列名是模块常量
        params,
    )
    return len(fields)


def _sm_col(f: str, preview: bool) -> str:
    """市值匹配列名;`preview`(库还没迁 0288 · 只许 dry-run)⇒ 当它全空(`NULL::numeric`)."""
    return "NULL::numeric" if preview else f"{f}_alpha{SM_SUFFIX}"


def _sm_null_any(tn_days: Mapping[str, int], preview: bool = False) -> str:
    """「收益已到、市值匹配超额还空」—— 回填要补的格."""
    return " OR ".join(f"({f}_ret IS NOT NULL AND {_sm_col(f, preview)} IS NULL)" for f in tn_days)


def _preview_or_raise(conn: Any, table: str, cols: Iterable[str], dry_run: bool) -> bool:
    """库里缺新列(0288 未迁)⇒ dry-run 走「预览」(新列按全空计 · 只读),apply 直接拒(先迁再写)."""
    miss = missing_columns(conn, table, cols)
    if miss and not dry_run:
        raise RuntimeError(
            f"{table} 缺 0288 新列 {miss} —— 先迁移再 --apply(dry-run 可在迁移前预览)"
        )
    return bool(miss)


def backfill_ledger_sm(
    conn: Any,
    table: str,
    tn_days: Mapping[str, int],
    *,
    since: _dt.date | None = None,
    dry_run: bool = True,
    date_col: str = "trade_date",
) -> dict[str, Any]:
    """一本读数账的历史回填 · 幂等(只补「收益已到 ∧ 市值匹配超额为空」的格)· 每个起点日一个批次.

    dry-run 也真算分档与指数收益(只读),报「会填几格」;`--apply` 才 UPDATE,且**每个起点日提交一次**
    (中途停下 = 已处理的日子已落、没处理的原样为空,重跑只补剩下的 —— 写面永远等于真处理过的面)。
    计数两种口径并列:`row_cells_pending` = 表行 × 窗(同一 (日, 票) 在多个方向下各一行);
    `cells_to_fill` = (日, 票) × 窗(指数有数据、这次真能补上的格)。
    """
    preview = _preview_or_raise(
        conn,
        table,
        [f"{f}_alpha{SM_SUFFIX}" for f in tn_days] + [f"bench_code{SM_SUFFIX}"],
        dry_run,
    )
    stats: dict[str, Any] = {
        "table": table,
        "dates": 0,
        "pairs_pending": 0,
        "dry_run": dry_run,
        "preview_pre_0288": preview,
    }
    cells: Counter[str] = Counter()
    bench_hit: Counter[str] = Counter()
    bench_missing = 0
    where = f"({_sm_null_any(tn_days, preview)})"
    params: dict[str, Any] = {}
    if since is not None:
        where += f" AND {date_col} >= %(since)s"
        params["since"] = since
    with conn.cursor() as cur:
        cur.execute(
            "SELECT "  # noqa: S608
            + ", ".join(
                f"count(*) FILTER (WHERE {f}_ret IS NOT NULL AND {_sm_col(f, preview)} IS NULL) AS {f}"
                for f in tn_days
            )
            + f" FROM {table} WHERE {where}",
            params,
        )
        r0 = cur.fetchone()
        stats["row_cells_pending"] = (
            {f: int(_row_val(r0, f, i)) for i, f in enumerate(tn_days)} if r0 is not None else {}
        )
        cur.execute(
            f"SELECT DISTINCT {date_col} AS d FROM {table} WHERE {where} ORDER BY 1",  # noqa: S608
            params,
        )
        days = [_row_val(r, "d", 0) for r in cur.fetchall()]
    cache: dict[tuple[str, _dt.date, int], float | None] = {}
    # 台账 #1115:指数收益起点 = ≤ 行日最近交易日(与 16:05 回填同一把 · 惰性导入避开 payoff_ledger → 本模块的环)
    from src.fetch.payoff_ledger import price_base_day

    pb_cache: dict[_dt.date, _dt.date] = {}
    for d in days:
        pb = price_base_day(d, pb_cache)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT code, "  # noqa: S608
                + ", ".join(
                    f"bool_or({f}_ret IS NOT NULL AND {_sm_col(f, preview)} IS NULL) AS {f}_need"
                    for f in tn_days
                )
                + f" FROM {table} WHERE {date_col} = %(d)s GROUP BY code",
                {"d": d},
            )
            need = [
                dict(r) if isinstance(r, Mapping) else _tuple_need(r, tn_days)
                for r in cur.fetchall()
            ]
        need = [r for r in need if any(r.get(f"{f}_need") for f in tn_days)]
        if not need:
            continue
        stats["dates"] += 1
        stats["pairs_pending"] += len(need)
        bmap = bench_codes_for_pairs(conn, [(d, str(r["code"])) for r in need])
        for r in need:
            code = str(r["code"])
            bc = bmap[(d, code)]
            bench_hit[bc] += 1
            for f, n in tn_days.items():
                if not r.get(f"{f}_need"):
                    continue
                if bench_close_tn_return(bc, pb, n, cache) is None:
                    bench_missing += 1
                    continue
                cells[f] += 1
            if not dry_run:
                write_ledger_sm_row(
                    conn, table, d, code, bc, tn_days, cache, date_col=date_col, price_base=pb
                )
        if not dry_run:
            conn.commit()
    stats["cells_to_fill"] = dict(cells)
    stats["bench_codes"] = dict(bench_hit)
    stats["bench_missing_cells"] = bench_missing
    return stats


def _row_val(r: Any, key: str, idx: int) -> Any:
    return r[key] if isinstance(r, Mapping) else r[idx]


def _tuple_need(r: Any, tn_days: Mapping[str, int]) -> dict[str, Any]:
    out: dict[str, Any] = {"code": r[0]}
    for i, f in enumerate(tn_days, start=1):
        out[f"{f}_need"] = r[i]
    return out


# ══ 二 · decisions:开盘入场 + 市值匹配(`*_x`)══════════════════════════════════════


def x_return_col(tn: str) -> str:
    return f"{tn}_return{X_SUFFIX}"


def x_alpha_col(tn: str) -> str:
    return f"{tn}_alpha{X_SUFFIX}"


#: 本组写的全部 decisions 列(迁移 0288 · 测试钉它 ⊆ 表列)
X_COLUMNS: tuple[str, ...] = (
    "entry_date_x",
    "entry_open_x",
    "bench_code_x",
    *(c for tn in oe.OPEN_ENTRY_TN_DAYS for c in (x_return_col(tn), x_alpha_col(tn))),
    "realize_return_x",
    "realize_alpha_x",
)


#: 待算行要带回的格(判「这次是不是新填」用)
_X_CELL_COLS: tuple[str, ...] = tuple(
    c for c in X_COLUMNS if c not in ("entry_date_x", "entry_open_x", "bench_code_x")
)


def _x_pending_sql(preview: bool = False) -> str:
    """待算的 decisions 行 · 股票域 · 任一开盘入场格为空(成对判空:收益先到、指数后到的格下次自愈补 alpha).

    `preview`(库还没迁 0288 · 只许 dry-run)⇒ 新列按全空计(`NULL::numeric AS 列`)。
    """

    def col(c: str) -> str:
        return "NULL::numeric" if preview else c

    fixed = " OR ".join(
        f"{col(x_return_col(tn))} IS NULL OR {col(x_alpha_col(tn))} IS NULL"
        for tn in oe.OPEN_ENTRY_TN_DAYS
    )
    null_any = (
        f"{fixed} OR (COALESCE(realize_window_td, 0) > 0 "
        f"AND ({col('realize_return_x')} IS NULL OR {col('realize_alpha_x')} IS NULL))"
    )
    return (
        "SELECT decision_id, decision_date, stock_code, realize_window_td, "
        + ", ".join(f"{col(c)} AS {c}" for c in _X_CELL_COLS)
        + " FROM decisions "
        "WHERE domain = 'stocks' AND stock_code IS NOT NULL AND stock_code <> '' "
        "AND decision_date >= %(since)s "
        f"AND ({null_any}) "
        "ORDER BY decision_date, decision_id"
    )


_SQL_X_PENDING = _x_pending_sql()


def fetch_open_entry_pending(
    conn: Any, since: _dt.datetime, *, preview: bool = False
) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(_x_pending_sql(preview), {"since": since})
        cols = [c.name for c in cur.description]
        return [
            dict(r) if isinstance(r, Mapping) else dict(zip(cols, r, strict=True))
            for r in cur.fetchall()
        ]


def _trading_days(conn: Any, lo: _dt.date, hi: _dt.date) -> list[_dt.date]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT trade_date FROM trade_calendar WHERE is_trading_day "
            "AND trade_date BETWEEN %(lo)s AND %(hi)s ORDER BY trade_date",
            {"lo": lo, "hi": hi},
        )
        return [_row_val(r, "trade_date", 0) for r in cur.fetchall()]


def _num(v: Any) -> float | None:
    return float(v) if v is not None else None


def _stock_bars(conn: Any, codes: list[str], lo: _dt.date, hi: _dt.date) -> dict[str, list[oe.Bar]]:
    """前复权日线(`daily_quotes_qfq` · 与旧尺同一张视图)· 每票升序."""
    out: dict[str, list[oe.Bar]] = defaultdict(list)
    if not codes:
        return out
    with conn.cursor() as cur:
        cur.execute(
            "SELECT code, trade_date, open, close, open_raw, volume FROM daily_quotes_qfq "
            "WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(lo)s AND %(hi)s "
            "ORDER BY code, trade_date",
            {"codes": codes, "lo": lo, "hi": hi},
        )
        for r in cur.fetchall():
            row = (
                r
                if isinstance(r, Mapping)
                else dict(
                    zip(
                        ("code", "trade_date", "open", "close", "open_raw", "volume"),
                        r,
                        strict=True,
                    )
                )
            )
            out[str(row["code"])].append(
                oe.Bar(
                    trade_date=row["trade_date"],
                    open=_num(row["open"]),
                    close=_num(row["close"]),
                    open_raw=_num(row["open_raw"]),
                    volume=_num(row["volume"]),
                )
            )
    return out


def _bench_bars(
    conn: Any, codes: list[str], lo: _dt.date, hi: _dt.date
) -> dict[str, dict[_dt.date, tuple[float | None, float | None]]]:
    out: dict[str, dict[_dt.date, tuple[float | None, float | None]]] = defaultdict(dict)
    if not codes:
        return out
    with conn.cursor() as cur:
        cur.execute(
            "SELECT code, trade_date, open, close FROM benchmark_quotes "
            "WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(lo)s AND %(hi)s",
            {"codes": codes, "lo": lo, "hi": hi},
        )
        for r in cur.fetchall():
            row = (
                r
                if isinstance(r, Mapping)
                else dict(zip(("code", "trade_date", "open", "close"), r, strict=True))
            )
            out[str(row["code"])][row["trade_date"]] = (_num(row["open"]), _num(row["close"]))
    return out


def compute_open_entry_updates(
    conn: Any, rows: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """一批 decisions 行 → 每行要写的 `*_x` 格(只含算得出的格)+ 计数.

    计数口径:`cells_new[窗]` = 这次由空变有的格(dry-run 报的就是它)· `no_entry_bar` = 入场日该票无可成交行
    (停牌 / 未到日 / 因子未回填)· `no_calendar` = 交易日历给不出入场日 · `bench_missing` = 收益有、指数缺(alpha 待补)。
    """
    st: Counter[str] = Counter()
    cells_new: Counter[str] = Counter()
    if not rows:
        return [], {"rows": 0}
    cn_days = [
        d.date() for d in (oe.to_cn_datetime(r.get("decision_date")) for r in rows) if d is not None
    ]
    if not cn_days:
        return [], {"rows": len(rows), "bad_decision_date": len(rows)}
    cal = _trading_days(conn, min(cn_days), max(cn_days) + _dt.timedelta(days=_BAR_LOOKAHEAD_DAYS))
    entries: dict[str, _dt.date] = {}
    for r in rows:
        e = oe.market_entry_date(r.get("decision_date"), cal)
        if e is None:
            st["no_calendar"] += 1
            continue
        entries[str(r["decision_id"])] = e
    if not entries:
        return [], {"rows": len(rows), **st}
    e_lo, e_hi = min(entries.values()), max(entries.values())
    hi = e_hi + _dt.timedelta(days=_BAR_LOOKAHEAD_DAYS)
    codes = sorted({str(r["stock_code"]) for r in rows if str(r["decision_id"]) in entries})
    bars = _stock_bars(conn, codes, e_lo, hi)
    pairs = [
        (oe.size_reference_date(entries[str(r["decision_id"])]), str(r["stock_code"]))
        for r in rows
        if str(r["decision_id"]) in entries
    ]
    bmap = bench_codes_for_pairs(conn, pairs)
    bbars = _bench_bars(conn, sorted(set(bmap.values())), e_lo, hi)

    updates: list[dict[str, Any]] = []
    for r in rows:
        did = str(r["decision_id"])
        entry = entries.get(did)
        if entry is None:
            continue
        code = str(r["stock_code"])
        bc = bmap[(oe.size_reference_date(entry), code)]
        code_bars = bars.get(code, [])
        upd: dict[str, Any] = {}
        windows: list[tuple[str, str, int]] = [
            (x_return_col(tn), x_alpha_col(tn), n) for tn, n in oe.OPEN_ENTRY_TN_DAYS.items()
        ]
        rw = int(r.get("realize_window_td") or 0)
        if rw > 0:
            windows.append(("realize_return_x", "realize_alpha_x", rw))
        for rcol, acol, n in windows:
            w = oe.open_entry_window(code_bars, entry, n)
            if w is None:
                continue
            ret = oe.pct_return(w.entry_open, w.exit_close)
            if ret is None:
                continue
            if not upd:
                upd.update(
                    entry_date_x=w.entry_date, entry_open_x=w.entry_open_raw, bench_code_x=bc
                )
            upd[rcol] = ret
            if r.get(rcol) is None:
                cells_new[rcol] += 1
            a = oe.alpha(
                ret, oe.bench_open_close_return(bbars.get(bc, {}), w.entry_date, w.exit_date)
            )
            if a is None:
                st["bench_missing"] += 1
                continue
            upd[acol] = a
            if r.get(acol) is None:
                cells_new[acol] += 1
        if not upd:
            st["no_entry_bar"] += 1
            continue
        upd["decision_id"] = r["decision_id"]
        updates.append(upd)
    out: dict[str, Any] = {
        "rows": len(rows),
        "rows_with_update": len(updates),
        "cells_new": dict(cells_new),
        **st,
    }
    return updates, out


def write_open_entry_updates(conn: Any, updates: list[dict[str, Any]]) -> int:
    """逐行 UPDATE decisions 的 `*_x` 列(只写本组列 · 旧列一格不碰)."""
    n = 0
    for u in updates:
        cols = [c for c in u if c != "decision_id"]
        bad = [c for c in cols if c not in X_COLUMNS]
        if bad:
            raise ValueError(f"write_open_entry_updates 只许写 *_x 列 · 收到 {bad}")
        if not cols:
            continue
        conn.execute(
            f"UPDATE decisions SET {', '.join(f'{c} = %s' for c in cols)} WHERE decision_id = %s",  # noqa: S608 · 列名白名单
            [u[c] for c in cols] + [u["decision_id"]],
        )
        n += 1
    return n


def run_open_entry(
    conn: Any,
    since: _dt.datetime,
    *,
    dry_run: bool,
    batch_size: int = 400,
    commit_each_batch: bool = False,
) -> dict[str, Any]:
    """取待算行 → 分批算 → (非 dry-run)写 · 返回合计计数.

    `commit_each_batch`(回填脚本用):每批写完即提交 ⇒ 中途停下时已落的就是真处理过的那几批,重跑只补剩下的。
    库还没迁 0288 ⇒ dry-run 走预览(新列按全空计),apply 拒。
    """
    preview = _preview_or_raise(conn, "decisions", X_COLUMNS, dry_run)
    rows = fetch_open_entry_pending(conn, since, preview=preview)
    total: Counter[str] = Counter()
    cells: Counter[str] = Counter()
    written = 0
    step = max(1, int(batch_size))
    for i in range(0, len(rows), step):
        chunk = rows[i : i + step]
        updates, st = compute_open_entry_updates(conn, chunk)
        for k, v in st.items():
            if k == "cells_new":
                cells.update(v)
            elif isinstance(v, int):
                total[k] += v
        if not dry_run:
            written += write_open_entry_updates(conn, updates)
            if commit_each_batch:
                conn.commit()
    return {
        "pending": len(rows),
        **dict(total),
        "cells_new": dict(cells),
        "rows_written": written,
        "dry_run": dry_run,
        "preview_pre_0288": preview,
    }


def refresh_decisions_open_entry(
    *, lookback_days: int = 60, dry_run: bool = False
) -> dict[str, Any]:
    """16:00 `refresh_tn_returns` 的第三把尺 · 回看窗内 decisions 的 `*_x` 滚动回填(幂等)."""
    since = _dt.datetime.now(_dt.UTC) - _dt.timedelta(days=max(1, int(lookback_days)))
    with db_session() as conn:
        stats = run_open_entry(conn, since, dry_run=dry_run)
    if stats.get("bench_missing"):
        logger.warning(
            f"open_entry · {stats['bench_missing']} 格收益有值但市值匹配指数缺 bar → alpha_x 留空(指数补齐后下次自愈)"
        )
    return stats


__all__ = [
    "SM_SUFFIX",
    "X_COLUMNS",
    "X_SUFFIX",
    "backfill_ledger_sm",
    "bench_close_tn_return",
    "bench_codes_for_pairs",
    "compute_open_entry_updates",
    "fetch_open_entry_pending",
    "refresh_decisions_open_entry",
    "run_open_entry",
    "sm_set_clause",
    "write_ledger_sm_row",
    "write_open_entry_updates",
    "x_alpha_col",
    "x_return_col",
]
