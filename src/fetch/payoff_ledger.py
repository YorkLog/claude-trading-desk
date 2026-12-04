"""全谱账本:主线成员逐日快照 + shortlist/主线 tN 回填(v6 组B · 2026-08-27)

⚠️ v6 切换批钦定(2026-08-27 · 00-PLAN §0)· 蓝图 §1-L5「全谱账本:shortlist_daily +
   主线成员逐日 tN 回填(含未下注票)」· 重大变更需用户当场拍板

## 它治什么(RM2 缺失无行的账本版)

学习闭环此前只回填 **decisions/actions** 的 tN(tn_returns_backfill)——**没下注的票
结构上不可见**:研判否了的、闸拦了的、根本没看见的,涨了跌了账上无行。
veto 反事实(周表③)只算被显式否决的;「视野内但没走到决策」的那批(同飞形态)零覆盖。

全谱账本给**两类視野集合**逐日建行、事后回填 tN:
1. `mainline_member_ledger`:每日快照 active_directions 全部 key_stocks(主线成员 =
   研究层已看见的票),标 is_bet/is_holding —— **未下注票的 t20 从此有账**;
2. `shortlist_daily` 加 6 列:F0 名单逐行 tN(名单本身已含 gate fail 的票 · 0139 快照制)。

下游:机会捕获对账周聚合 · weekly 驾驶舱「全谱 vs 下注」对照节 · 相位条件化胜率检验(L6)。

## 口径(与 tn_returns_backfill 完全同源 · 不自铸)

- ret/alpha 单位 = **百分数**(get_tn_return_and_status × 100 · 全链自洽)
- alpha = 个股 ret − 沪深300 ret(ALPHA_BENCHMARK_CODE)
- 🔴 DEC-272(2026-10-07 · 量尺体检 #2):并行一列 `t{N}_alpha_sm` = 同一个 `t{N}_ret` − **按行日总市值分档**的指数
  同窗收益(≥1000 亿 沪深300 / 200~1000 亿 中证500 / <200 亿 中证1000 · `src.core.size_benchmark`)+ `bench_code_sm`。
  系统研究面大多是中小盘,沪深300 超额里混着大小盘风格(7 月沪深300 −7.48% vs 中证1000 −20.29%)。
  旧 `t{N}_alpha` 一格不动;新列由 SQL 用**已存的** `t{N}_ret` 算(`size_matched_alpha.write_ledger_sm_row`)。
- base_date = 行的 trade_date(快照日收盘为基 · 无 look-ahead:快照行 16:05 落,当日收盘价已定)
- 🔴 台账 #1115(2026-11-11):**行日不是交易日**(周日夜链为周一建的 F0 候选面 · 节假日夜链)⇒ 基价日取
  ≤ 行日的最近交易日(与周五行同基价)。改前以行日为基 ⇒ 行日无收盘 ⇒ 永远 suspended、每晚空转重扫 ——
  09-01 以来 8 个周日 1,407 行 0 填。只改回填基价,**不动写方 `trade_date` 语义**(读方按它对齐作战计划日);
  UPDATE 仍按行日定位。同票周五 / 周日两行因此收益相同 —— 数样本按 (基价日, 票) 去重(`price_base_day`)。
- 未到日/停牌 → 该格 NULL 下次自愈(滚动回填 · IS NULL 过滤)
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.size_benchmark import BENCH_SMALL
from src.core.time_utils import today_cn
from src.db import benchmark_quotes, daily_quotes
from src.db.db_safety import missing_columns
from src.db.pool import db_session
from src.fetch import size_matched_alpha as sma
from src.fetch.benchmark_jobs import ALPHA_BENCHMARK_CODE
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TN_DAYS: dict[str, int] = {"t1": 1, "t5": 5, "t20": 20}
#: `ignition_evidence_ledger` 多一格 t10(周会 §4 ⑥b「上榜票 T+5 / T+10」· `#827`)
EVIDENCE_TN_DAYS: dict[str, int] = {"t1": 1, "t5": 5, "t10": 10, "t20": 20}
#: 本模块回填的三本读数账 → 各自的 tN 窗(16:05 job 与 `scripts/backfill_size_matched_alpha.py` 共用这一份)
LEDGER_TN_DAYS: dict[str, dict[str, int]] = {
    "mainline_member_ledger": TN_DAYS,
    "shortlist_daily": TN_DAYS,
    "ignition_evidence_ledger": EVIDENCE_TN_DAYS,
}
BACKFILL_LOOKBACK_DAYS = 45  # 覆盖 t20 成熟窗(20 交易日 ≈ 28 自然日)+ 余量
#: 找「≤ 行日的最近交易日」最多往前看几天(国庆 7 个非交易日 + 余量 · 与 `time_utils.data_day` 同值)
PRICE_BASE_MAX_BACK = 15


def price_base_day(d: _dt.date, cache: dict[_dt.date, _dt.date] | None = None) -> _dt.date:
    """回填基价日 = ≤ 行日的最近交易日(行日本身是交易日 ⇒ 原样返回 · 台账 #1115).

    日历判不出(yaml 缺 / 坏)⇒ **原样返回行日** = 改前行为(该行照旧 suspended、下次自愈),
    不猜一个基价日 —— 错基价写进去是永久错数,空着只是晚到。
    """
    if cache is not None and d in cache:
        return cache[d]
    from src.core.time_utils import trading_day_or_none

    out = d
    for k in range(PRICE_BASE_MAX_BACK):
        t = d - _dt.timedelta(days=k)
        v = trading_day_or_none(t)
        if v is None:
            logger.warning(
                f"payoff_ledger · 交易日历判不出 {t} ⇒ 行日 {d} 照旧以行日为基价(下次自愈)"
            )
            out = d
            break
        if v:
            out = t
            break
    if cache is not None:
        cache[d] = out
    return out


def snapshot_mainline_members(conn: Any, day: _dt.date) -> dict[str, int]:
    """当日主线成员快照(active_directions.key_stocks 全量)· 幂等(先删当日再插)"""
    with conn.execute(
        "SELECT direction_key, key_stocks FROM active_directions WHERE status = 'active'"
    ) as cur:
        directions = [dict(r) for r in cur.fetchall()]

    rows: list[dict[str, Any]] = []
    for d in directions:
        for ks in d.get("key_stocks") or []:
            if not isinstance(ks, dict) or not ks.get("code"):
                continue
            rows.append(
                {
                    "direction_key": str(d["direction_key"]),
                    "code": str(ks["code"]),
                    "name": ks.get("name"),
                    # 🔴 DEC-208 · **`campaign_role` 不许再冒充 `link_role`**
                    #
                    # 旧码 `ks.get("link_role") or ks.get("campaign_role")` 把**资金博弈角色**
                    # 当成**产业链位置**写进账本 —— 两者是正交的两件事(spec 原文:
                    # 「campaign_role 资金博弈角色,**与 link_role 产业位置并存**」)。
                    # 而 `campaign_role` 是自由文本(现查 43 个值里有整句话,如
                    # 「链主/共识逆风(180d up3 down6 · …)」)⇒ 它会流进 `winrate_strata`
                    # 的 `link_role` 分层维,把那个维度炸成一行一个组、且语义全错。
                    # ⇒ 两列分开落,各归各的分层。
                    # ⚠️ **刻意不另加 `campaign_role` 键/列**:`snapshot` 存的就是整个
                    #    `key_stocks` 项 ⇒ `snapshot->>'campaign_role'` 已经取得到。
                    #    建列 = 同一个值两处存(铁律 40.2 镜像对的成因),而本表已经有
                    #    `t1_ret/t5_ret/t20_ret`(含**未下注票**)⇒ 「`hot_money_vehicle`
                    #    的 **t1** 收益如何」这个问题现在就能查,且是无偏样本。
                    "link_role": ks.get("link_role"),
                    "snapshot": ks,
                }
            )
    if not rows:
        logger.warning(
            f"payoff_ledger · {day} active_directions 无 key_stocks —— 主线表空?如实零行"
        )
        return {"snapshot_rows": 0}

    codes = sorted({r["code"] for r in rows})
    # 当日收盘价
    closes: dict[str, float] = {}
    with conn.execute(
        "SELECT code, close FROM daily_quotes WHERE trade_date = %s AND code = ANY(%s)",
        (day, codes),
    ) as cur:
        for r in cur.fetchall():
            if r["close"] is not None:
                closes[str(r["code"])] = float(r["close"])
    # 当日下注(非 execution 的 buy/conditional_buy/add)
    bet_codes: set[str] = set()
    with conn.execute(
        "SELECT DISTINCT stock_code FROM decisions "
        "WHERE stock_code = ANY(%s) AND voided_at IS NULL "
        "AND decision_class IS DISTINCT FROM 'execution' "
        "AND action_type IN ('buy','conditional_buy') "
        "AND (decision_date AT TIME ZONE 'Asia/Shanghai')::date = %s",
        (codes, day),
    ) as cur:
        bet_codes = {str(r["stock_code"]) for r in cur.fetchall()}
    # 当时持仓
    hold_codes: set[str] = set()
    with conn.execute(
        "SELECT DISTINCT code FROM holdings WHERE code = ANY(%s) "
        "AND first_added_at::date <= %s AND (closed_at IS NULL OR closed_at::date >= %s)",
        (codes, day, day),
    ) as cur:
        hold_codes = {str(r["code"]) for r in cur.fetchall()}

    conn.execute("DELETE FROM mainline_member_ledger WHERE trade_date = %s", (day,))
    n = 0
    seen: set[tuple[str, str]] = set()
    for r in rows:
        key = (r["direction_key"], r["code"])
        if key in seen:  # 同方向同 code 重复(数据脏)→ 首行为准
            continue
        seen.add(key)
        conn.execute(
            """
            INSERT INTO mainline_member_ledger
                (trade_date, direction_key, code, name, link_role,
                 is_bet, is_holding, close, snapshot)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                day,
                r["direction_key"],
                r["code"],
                r["name"],
                r["link_role"],
                r["code"] in bet_codes,
                r["code"] in hold_codes,
                closes.get(r["code"]),
                Jsonb(r["snapshot"]),
            ),
        )
        n += 1
    return {"snapshot_rows": n, "directions": len(directions)}


def _backfill_table_tn(
    conn: Any,
    table: str,
    day: _dt.date,
    *,
    date_col: str = "trade_date",
    extra_where: str = "",
    tn_days: dict[str, int] | None = None,
    sm: bool = True,
    dry_run: bool = False,
) -> dict[str, int]:
    """单表 tN 滚动回填(mainline_member_ledger / shortlist_daily 同构:六列同名)

    `tn_days`(`#827` · 2026-10-07):默认 t1 / t5 / t20;`ignition_evidence_ledger` 另加 t10(周会 §4 ⑥b 要 T+10)。
    `dry_run`(台账 #1115 一次性补数脚本用):真算收益与基准,**不发 UPDATE**(可跑在只读事务里),
    `filled_cells` / `rows_touched` 报「会填几格 / 几行」;`sm_cells` 按 `write_ledger_sm_row` 同一口径数(指数那一窗有收益的窗)
    ⇒ dry-run 报的写入面 = `--apply` 写的面(第三轮评审 · 铁律 46.2 ②)。

    🔴 DEC-272(2026-10-07):待填判据多一条「`t{N}_alpha_sm` 为空」;旧两列都已填的窗**不重算不改写**
    (`{f}_done` 只在 (日, 票) 的全部行都填齐时为真),只走市值匹配那一步 —— 旧列的值一格不动。
    `filled_cells` 仍只数旧两列(口径不变),市值匹配写了几格另记 `sm_cells`。
    `sm=False`(库还没迁 0288 · 由 `run_payoff_ledger` 现查列定)⇒ 整段退回改前行为(旧两列照填,不碰新列)。
    """
    tns = tn_days or TN_DAYS
    _null_any = " OR ".join(
        f"{f}_ret IS NULL OR {f}_alpha IS NULL"
        + (f" OR {f}_alpha{sma.SM_SUFFIX} IS NULL" if sm else "")
        for f in tns
    )
    _done = ", ".join(
        f"bool_and({f}_ret IS NOT NULL AND {f}_alpha IS NOT NULL) AS {f}_done" for f in tns
    )
    stats = {"filled_cells": 0, "rows_touched": 0, "sm_cells": 0}
    with conn.execute(
        f"""
        SELECT {date_col} AS d, code, {_done} FROM {table}
        WHERE {date_col} >= %s::date - {BACKFILL_LOOKBACK_DAYS}
          AND ({_null_any})
          {extra_where}
        GROUP BY {date_col}, code
        """,  # noqa: S608 · table/date_col/tn 列名是本模块常量调用,非用户输入
        (day,),
    ) as cur:
        pending = [dict(r) for r in cur.fetchall()]
    bench_cache: dict[tuple[_dt.date, int], float | None] = {}
    # DEC-272 · 市值匹配:每个起点日一趟分档(≤ 行日最近一行总市值)+ 指数 tN 收益按 (指数, 日, N) 缓存
    sm_bench = (
        sma.bench_codes_for_pairs(conn, [(p["d"], str(p["code"])) for p in pending]) if sm else {}
    )
    sm_cache: dict[tuple[str, _dt.date, int], float | None] = {}
    pb_cache: dict[_dt.date, _dt.date] = {}
    for p in pending:
        row_day: _dt.date = p["d"]
        # 台账 #1115:基价日 = ≤ 行日最近交易日(周日 / 节假日行 ⇒ 前一交易日收盘);UPDATE 仍按行日定位
        base = price_base_day(row_day, pb_cache)
        if base != row_day:
            stats["nontrading_rows"] = stats.get("nontrading_rows", 0) + 1
        code = str(p["code"])
        sets: list[str] = []
        vals: list[Any] = []
        for field, n_days in tns.items():
            if p.get(f"{field}_done"):
                continue  # 旧两列已齐 ⇒ 不重算不改写(只差市值匹配那一格)
            ret, _status = daily_quotes.get_tn_return_and_status(code, base, n_days)
            if ret is None:
                continue  # 未到日/停牌 → 下次自愈
            bkey = (base, n_days)
            if bkey not in bench_cache:
                bench_cache[bkey] = benchmark_quotes.get_benchmark_tn_return(
                    ALPHA_BENCHMARK_CODE, base, n_days
                )
            bench = bench_cache[bkey]
            sets.append(f"{field}_ret = %s")
            vals.append(round(ret, 4))
            if bench is not None:
                sets.append(f"{field}_alpha = %s")
                vals.append(round(ret - bench, 4))
        if sets:
            vals.extend([row_day, code])
            if not dry_run:
                conn.execute(
                    f"UPDATE {table} SET {', '.join(sets)} WHERE {date_col} = %s AND code = %s",  # noqa: S608
                    vals,
                )
            stats["rows_touched"] += 1
            stats["filled_cells"] += len(sets)
        if not sm:
            continue
        if dry_run:
            # 第三轮评审(铁律 46.2 ②「写入面 = dry-run 报的面」):与 `write_ledger_sm_row` 同一口径数 ——
            #   指数那一窗有收益的窗都会写(收益还空的那格 SQL 里 CASE 原样留)⇒ 只读算指数收益、不发 UPDATE
            bc = sm_bench.get((row_day, code), BENCH_SMALL)
            stats["sm_cells"] += sum(
                1
                for _f, n in tns.items()
                if sma.bench_close_tn_return(bc, base, n, sm_cache) is not None
            )
            continue
        # DEC-272 · 市值匹配超额:用刚写下 / 早已存在的 t{N}_ret 在 SQL 里减指数(不碰旧列)
        stats["sm_cells"] += sma.write_ledger_sm_row(
            conn,
            table,
            row_day,
            code,
            # 空码行 `bench_codes_for_pairs` 不分档 ⇒ 兜底中证1000(与读不到市值同口径 · 不抛 KeyError 拖垮整张账)
            sm_bench.get((row_day, code), BENCH_SMALL),
            tns,
            sm_cache,
            date_col=date_col,
            price_base=base,
        )
    return stats




def _gap_sql_parts(tns: dict[str, int], sm: bool) -> tuple[str, str]:
    """(待补列选项, 待补判空条件)· 一个窗一对布尔:`{f}_gap_a` 沪深300 超额缺 · `{f}_gap_sm` 市值匹配超额缺."""
    sel: list[str] = []
    cond: list[str] = []
    for f in tns:
        sel.append(f"bool_or({f}_ret IS NOT NULL AND {f}_alpha IS NULL) AS {f}_gap_a")
        cond.append(f"({f}_ret IS NOT NULL AND {f}_alpha IS NULL)")
        if sm:
            sel.append(
                f"bool_or({f}_ret IS NOT NULL AND {f}_alpha{sma.SM_SUFFIX} IS NULL) AS {f}_gap_sm"
            )
            cond.append(f"({f}_ret IS NOT NULL AND {f}_alpha{sma.SM_SUFFIX} IS NULL)")
    return ", ".join(sel), " OR ".join(cond)


def repair_alpha_gaps(
    conn: Any,
    table: str,
    day: _dt.date,
    *,
    tn_days: dict[str, int] | None = None,
    sm: bool = True,
    dry_run: bool = False,
    date_col: str = "trade_date",
    lock_timeout: str | None = None,
) -> dict[str, int]:
    """一本读数账「收益已填 ∧ 超额空」的格补超额(指数晚到的那种)· 幂等 · 返回计数.

    返回:`pairs` 有缺口的 (日, 票) 数 · `alpha_filled` 补上的沪深300 超额格数 · `sm_filled` 补上的市值匹配超额格数 ·
    `bench_pending` 指数仍没到、这次补不上的格数(原样留空 · 下一班再来 · **不记成已办**)· `lock_skipped` 行被别的事务锁住跳过的 (日, 票) 数。
    `dry_run`:只算不写(与真写同一口径数 · 可跑在只读事务里)。
    `lock_timeout`(如 `'15s'`):逐 (日, 票) 用 `SET LOCAL lock_timeout` —— 本函数每对单独提交、同时只握一把行锁,
    撞上别的事务(`run_payoff_ledger` 整趟事务正在改同一行)就跳过这一对、下一班补,不陪它等 30 分钟。
    """
    import psycopg.errors as _pge

    tns = tn_days or TN_DAYS
    sel, cond = _gap_sql_parts(tns, sm)
    stats = {"pairs": 0, "alpha_filled": 0, "sm_filled": 0, "bench_pending": 0, "lock_skipped": 0}
    with conn.execute(
        f"SELECT {date_col} AS d, code, {sel} FROM {table} "  # noqa: S608 · 表 / 列名是本模块常量
        f"WHERE {date_col} >= %s::date - {BACKFILL_LOOKBACK_DAYS} AND ({cond}) "
        f"GROUP BY {date_col}, code ORDER BY {date_col}, code",
        (day,),
    ) as cur:
        pending = [dict(r) for r in cur.fetchall()]
    if not pending:
        return stats
    stats["pairs"] = len(pending)
    sm_bench = (
        sma.bench_codes_for_pairs(conn, [(p["d"], str(p["code"])) for p in pending]) if sm else {}
    )
    bench_cache: dict[tuple[_dt.date, int], float | None] = {}
    sm_cache: dict[tuple[str, _dt.date, int], float | None] = {}
    pb_cache: dict[_dt.date, _dt.date] = {}
    for p in pending:
        row_day: _dt.date = p["d"]
        code = str(p["code"])
        base = price_base_day(row_day, pb_cache)
        gap_a = [f for f in tns if p.get(f"{f}_gap_a")]
        gap_sm = [f for f in tns if sm and p.get(f"{f}_gap_sm")]
        a_vals: dict[str, float] = {}
        for f in gap_a:
            key = (base, tns[f])
            if key not in bench_cache:
                bench_cache[key] = benchmark_quotes.get_benchmark_tn_return(
                    ALPHA_BENCHMARK_CODE, base, tns[f]
                )
            b = bench_cache[key]
            if b is None:
                stats["bench_pending"] += 1
            else:
                a_vals[f] = b
        bc = sm_bench.get((row_day, code), BENCH_SMALL)
        sm_fields = {f: tns[f] for f in gap_sm}
        sm_ok = [
            f
            for f in sm_fields
            if sma.bench_close_tn_return(bc, base, tns[f], sm_cache) is not None
        ]
        stats["bench_pending"] += len(sm_fields) - len(sm_ok)
        if dry_run:
            stats["alpha_filled"] += len(a_vals)
            stats["sm_filled"] += len(sm_ok)
            continue
        if not a_vals and not sm_ok:
            continue
        n_sm = 0
        try:
            if lock_timeout:
                conn.execute(f"SET LOCAL lock_timeout = '{lock_timeout}'")  # noqa: S608 · 常量
            for f, b in a_vals.items():
                conn.execute(
                    f"UPDATE {table} SET {f}_alpha = round({f}_ret - %s::numeric, 4) "  # noqa: S608
                    f"WHERE {date_col} = %s AND code = %s AND {f}_ret IS NOT NULL AND {f}_alpha IS NULL",
                    (b, row_day, code),
                )
            if sm_ok:
                n_sm = sma.write_ledger_sm_row(
                    conn,
                    table,
                    row_day,
                    code,
                    bc,
                    {f: tns[f] for f in sm_ok},
                    sm_cache,
                    date_col=date_col,
                    price_base=base,
                )
            conn.commit()  # 每对单独提交:同时只握一把行锁(别的事务整趟持锁 ⇒ 这里不会形成环)
        except _pge.LockNotAvailable:
            conn.rollback()
            stats["lock_skipped"] += 1
            continue
        stats["alpha_filled"] += len(a_vals)
        stats["sm_filled"] += n_sm
    return stats


def run_alpha_gap_repair(
    day: _dt.date | None = None, *, dry_run: bool = False, lock_timeout: str | None = "15s"
) -> dict[str, Any]:
    """三本读数账的「收益已填 ∧ 超额空」格补超额(指数晚到)· 指数补跑档与补数脚本的入口 · 失败只记进返回体不抛.

    先看有没有缺口(一条廉价 SQL)—— 没有 ⇒ 立刻返回 `{"skipped": ...}`,指数补跑档每班调它不增负担。
    指数还没到的格 ⇒ 原样留空 · `bench_pending` 计数 · logger.warning(下一班再来)。
    """
    d = day or today_cn()
    out: dict[str, Any] = {"date": d.isoformat(), "dry_run": dry_run}
    try:
        with db_session() as conn:
            if dry_run:
                conn.execute("SET TRANSACTION READ ONLY")
            tables: dict[str, Any] = {}
            for table, tns in LEDGER_TN_DAYS.items():
                miss = missing_columns(
                    conn,
                    table,
                    [f"{f}_alpha{sma.SM_SUFFIX}" for f in tns] + [f"bench_code{sma.SM_SUFFIX}"],
                )
                tables[table] = repair_alpha_gaps(
                    conn,
                    table,
                    d,
                    tn_days=tns,
                    sm=not miss,
                    dry_run=dry_run,
                    lock_timeout=None if dry_run else lock_timeout,
                )
            out["tables"] = tables
    except Exception as e:  # noqa: BLE001 · 补缺口是顺手补,失败不拖垮调用它的指数补跑档
        logger.warning(f"payoff_ledger · 超额补缺口失败 · {type(e).__name__}: {e!s:.150}")
        out["error_soft"] = f"{type(e).__name__}: {e!s:.150}"
        return out
    tot = {
        k: sum(int(t[k]) for t in out["tables"].values())
        for k in ("pairs", "alpha_filled", "sm_filled", "bench_pending", "lock_skipped")
    }
    out["total"] = tot
    if tot["pairs"] == 0:
        out["skipped"] = "三本账都没有「收益已填 ∧ 超额空」的格"
    elif tot["bench_pending"] or tot["lock_skipped"]:
        logger.warning(
            f"payoff_ledger · 超额补缺口 {d} · 缺口 {tot['pairs']} 对 · 已补 沪深300 {tot['alpha_filled']} / 市值匹配 {tot['sm_filled']} 格 · "
            f"指数还没到 {tot['bench_pending']} 格 · 被锁跳过 {tot['lock_skipped']} 对(下一班指数补跑档再补 · 不记成已办)"
        )
    else:
        logger.info(f"payoff_ledger · 超额补缺口 {d} · {tot}")
    return out


def run_payoff_ledger(
    target_date: _dt.date | None = None, *, snapshot: bool = True
) -> dict[str, Any]:
    """快照当日主线成员 + 两表滚动 tN 回填(单入口 · 幂等可重跑).

    `snapshot=False` 只跑 tN 回填(应急对账补进收盘行后的同晚重算用 · 快照是当日方向表的时点照片、
    「先删当日再插」⇒ 晚上重拍会换成另一张 · 缺快照由 `tushare_backup._snapshot_members_after_quotes_fill` 补拍)。
    """
    day = target_date or today_cn()
    out: dict[str, Any] = {"date": day.isoformat()}
    with db_session() as conn:
        # daily_quotes 当日无行(非交易日/EOD 未灌)→ 快照跳过,回填照跑(补历史)
        with conn.execute(
            "SELECT 1 FROM daily_quotes WHERE trade_date = %s LIMIT 1", (day,)
        ) as cur:
            has_today = cur.fetchone() is not None
        if not snapshot:
            out["snapshot"] = {"skipped": "snapshot=False"}
        elif has_today:
            out["snapshot"] = snapshot_mainline_members(conn, day)
            # DEC-272(2026-10-07 · 独立评审 MEDIUM):快照先单独提交 —— 它是当日 active_directions 的
            #   point-in-time 照片,事后重跑只能拍到「那时之后」的方向表,补不回来;后面三段回填任何一段抛错
            #   都不该把它一起回滚掉(回填下次重跑自愈,快照不能)。
            conn.commit()
        else:
            out["snapshot"] = {"skipped": "no-daily-quotes-today"}
        # DEC-272 · 市值匹配列现查(库还没迁 0288 ⇒ 该表退回改前行为并留痕 · 不拖垮旧两列回填)
        sm_ready: dict[str, bool] = {}
        for table, tns in LEDGER_TN_DAYS.items():
            miss = missing_columns(
                conn,
                table,
                [f"{f}_alpha{sma.SM_SUFFIX}" for f in tns] + [f"bench_code{sma.SM_SUFFIX}"],
            )
            sm_ready[table] = not miss
            if miss:
                logger.warning(
                    f"payoff_ledger · {table} 缺 0288 新列 {miss} —— 市值匹配超额本轮不算(旧列照填);"
                    "迁移 0288 后自动接上"
                )
        out["sm_ready"] = sm_ready
        out["mainline_backfill"] = _backfill_table_tn(
            conn,
            "mainline_member_ledger",
            day,
            tn_days=LEDGER_TN_DAYS["mainline_member_ledger"],
            sm=sm_ready["mainline_member_ledger"],
        )
        out["shortlist_backfill"] = _backfill_table_tn(
            conn,
            "shortlist_daily",
            day,
            tn_days=LEDGER_TN_DAYS["shortlist_daily"],
            sm=sm_ready["shortlist_daily"],
        )
        # `#827`(2026-10-07):DEC-227 点火榜证据 kind 前向收益账(写方 20:17 `ignition_evidence_ledger`)
        out["evidence_backfill"] = _backfill_table_tn(
            conn,
            "ignition_evidence_ledger",
            day,
            tn_days=LEDGER_TN_DAYS["ignition_evidence_ledger"],
            sm=sm_ready["ignition_evidence_ledger"],
        )
    # 台账 #1237:整趟约 30 分钟,第一张表读指数时当日 bar 可能还没到、后两张表读到了 ⇒ 收尾(事务已提交)再扫一遍「收益已填 ∧ 超额空」补上;
    #   指数仍没到的格留空并计数(不记成已办),下一班由指数补跑档 / 16:05 接着补。
    out["alpha_gap_repair"] = run_alpha_gap_repair(day)
    logger.info(f"payoff_ledger · {out}")
    return out


@scheduled_job(
    trigger="cron",
    operation="payoff_ledger",
    trading_day_only=True,
    hour=16,
    minute=5,  # tn_returns_backfill 16:00 后 stagger(同源口径同窗数据)
    day_of_week="mon-fri",
)
def job_payoff_ledger() -> dict[str, Any]:
    """每交易日 16:05 · 全谱账本(主线成员快照 + shortlist/主线 tN 回填 · 含未下注票)"""
    return run_payoff_ledger()


__all__ = [
    "EVIDENCE_TN_DAYS",
    "LEDGER_TN_DAYS",
    "TN_DAYS",
    "job_payoff_ledger",
    "repair_alpha_gaps",
    "run_alpha_gap_repair",
    "run_payoff_ledger",
    "snapshot_mainline_members",
]
