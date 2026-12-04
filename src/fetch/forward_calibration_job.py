"""前瞻校准表 job(DEC-289 W7 · 0-LLM · 每交易日 18:50 · 只印读数不进闸)

口径与分组维的单一真相 = `src/analytics/forward_calibration.py`(本模块只取数 · 聚合 · 写 `forward_calibration_daily` · 渲染徽章)。

## 时刻(现查 `docs/generated/JOBS.md` @2026-10-15 23:11 生成件)

收盘行情 15:30 · 18:45 `auto_backfill_eod` 之后 ⇒ **18:50 本 job** ⇒ 20:05 `stock_consensus_daily`(W6)渲染行带徽章 ·
20:08 证据包读 `render_calibration_badge`。读的是 **D−1 及以前**的信号行(D 的形态 20:05 才写、D 的结局还没到期)⇒ 不依赖当晚上游。
每天全量重算(先删同 calc_date 再写 · 幂等):样本只增不改,重算比增量对账便宜且不会漂。

## 两种取数模式

- 夜里(读写连接):前瞻收益先物化成临时表 `_fcal_fwd` / `_fcal_bench`(ON COMMIT DROP),六个维各 JOIN 一次
- 只读连接(生产回放 `--dry-run`):临时表建不了 ⇒ 每个维把同一段 CTE 内联(慢 · 结果相同)
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.analytics import forward_calibration as fc
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 前瞻收益的最早信号日(daily_quotes 2024-01-02 起 · 早于它没有行情)
SAMPLE_FLOOR = date(2024, 1, 2)

_CTE = """
cal AS (
  SELECT trade_date, row_number() OVER (ORDER BY trade_date) AS rn
  FROM (SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date BETWEEN %(d_from)s AND %(calc)s) t
),
q AS (
  SELECT q.code, c.trade_date, c.rn,
         q.open * COALESCE(q.adj_factor, 1) AS oa, q.close * COALESCE(q.adj_factor, 1) AS ca,
         q.open, q.high, q.low
  FROM daily_quotes q JOIN cal c ON c.trade_date = q.trade_date
  WHERE q.volume > 0 AND q.amount > 0 AND q.open > 0 AND q.close > 0
),
w AS (
  SELECT code, trade_date, rn,
         lead(rn, 1) OVER p AS rn1, lead(oa, 1) OVER p AS o1, lead(ca, 1) OVER p AS c1,
         lead(open, 1) OVER p AS op1, lead(high, 1) OVER p AS h1, lead(low, 1) OVER p AS l1,
         lead(rn, 5) OVER p AS rn5, lead(ca, 5) OVER p AS c5
  FROM q WINDOW p AS (PARTITION BY code ORDER BY rn)
),
fwd AS (
  SELECT code, trade_date,
         c1 / o1 - 1 AS r1,
         CASE WHEN rn5 = rn + 5 THEN c5 / o1 - 1 END AS r5,
         NOT (op1 = h1 AND h1 = l1) AS buyable
  FROM w WHERE rn1 = rn + 1
),
bench AS (SELECT trade_date, avg(r1) AS m1, avg(r5) AS m5 FROM fwd GROUP BY trade_date)
"""

#: 各维信号源:(code, trade_date, k1 文本键, v1 / v2 数值键)
DIM_SOURCES: dict[str, str] = {
    "persona_label": (
        "SELECT s.code::text AS code, s.trade_date, s.label AS k1, NULL::numeric AS v1, NULL::numeric AS v2 "
        "FROM chip_persona_daily s WHERE s.label IS NOT NULL AND s.trade_date >= %(d_from)s"
    ),
    "consensus_form": (
        "SELECT s.code, s.trade_date, s.form AS k1, NULL::numeric AS v1, NULL::numeric AS v2 "
        "FROM stock_consensus_daily s WHERE s.trade_date >= %(d_from)s"
    ),
    "fail_hits": (
        "SELECT s.code, s.trade_date, NULL::text AS k1, s.fail_hits::numeric AS v1, NULL::numeric AS v2 "
        "FROM stock_consensus_daily s WHERE s.trade_date >= %(d_from)s"
    ),
    "main_driver": (
        "SELECT s.code, s.trade_date, CASE WHEN s.has_driver THEN 'has' ELSE 'none' END AS k1, "
        "NULL::numeric AS v1, NULL::numeric AS v2 FROM stock_main_driver_daily s WHERE s.trade_date >= %(d_from)s"
    ),
    "board_mv": (
        "SELECT s.code, s.trade_date, NULL::text AS k1, b.circ_mv_yi AS v1, NULL::numeric AS v2 "
        "FROM stock_consensus_daily s JOIN daily_basic_daily b ON b.code = s.code AND b.trade_date = s.trade_date "
        "WHERE s.trade_date >= %(d_from)s"
    ),
    "elasticity": (
        "SELECT s.code, s.trade_date, NULL::text AS k1, b.circ_mv_yi AS v1, s.beta AS v2 "
        "FROM stock_main_driver_daily s JOIN daily_basic_daily b ON b.code = s.code AND b.trade_date = s.trade_date "
        "WHERE s.beta IS NOT NULL AND s.trade_date >= %(d_from)s"
    ),
}
#: 维 → 它的源表(表不存在 / 空 ⇒ 该维跳过并留痕)
DIM_TABLE: dict[str, str] = {
    "persona_label": "chip_persona_daily",
    "consensus_form": "stock_consensus_daily",
    "fail_hits": "stock_consensus_daily",
    "main_driver": "stock_main_driver_daily",
    "board_mv": "stock_consensus_daily",
    "elasticity": "stock_main_driver_daily",
}


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def dim_key(dim: str, row: dict[str, Any]) -> str | None:
    """一行信号源 ⇒ 分组键(纯 · 键规则在 analytics.forward_calibration)."""
    if dim in ("persona_label", "consensus_form", "main_driver"):
        k = row.get("k1")
        return str(k) if k else None
    if dim == "fail_hits":
        v = _f(row.get("v1"))
        return fc.fail_hits_key(int(v)) if v is not None else None
    if dim == "board_mv":
        return fc.board_mv_key(str(row["code"]), _f(row.get("v1")))
    if dim == "elasticity":
        return fc.elasticity_key(str(row["code"]), _f(row.get("v1")), _f(row.get("v2")))
    return None


def _table_rows(conn: Any, table: str) -> int | None:
    """表行数是否 > 0(None = 表不存在)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT to_regclass(%s) AS t", (f"public.{table}",))
        r = cur.fetchone()
        if not r or not r["t"]:
            return None
        cur.execute(f"SELECT EXISTS (SELECT 1 FROM {table}) AS e")  # noqa: S608 · 表名来自本模块常量
        e = cur.fetchone()
    return 1 if (e and e["e"]) else 0


#: 市况档(M2 三栏「与当前环境同档」):信号日前 N 个交易日的全市场等权日收益累加 · 单日 |收益| ≥ 35 个百分点的行当脏数据剔掉
#: ⚠️ 本 SQL 带参数 ⇒ 不许出现百分号字面量(铁律 38③)
_SQL_REGIME = """
WITH q AS (
  SELECT code, trade_date, close * COALESCE(adj_factor, 1) AS ca FROM daily_quotes
   WHERE trade_date BETWEEN %(lo)s AND %(calc)s AND close > 0 AND volume > 0
), r AS (
  SELECT trade_date, ca / lag(ca) OVER (PARTITION BY code ORDER BY trade_date) - 1 AS r FROM q
), m AS (
  SELECT trade_date, avg(r) AS mr FROM r WHERE r IS NOT NULL AND abs(r) < 0.35 GROUP BY trade_date
)
SELECT trade_date AS d, sum(mr) OVER w AS m20, count(*) OVER w AS k FROM m
WINDOW w AS (ORDER BY trade_date ROWS BETWEEN {pre} PRECEDING AND CURRENT ROW) ORDER BY 1
"""


def regimes_by_day(conn: Any, d_from: date, calc: date) -> dict[date, str]:
    """{信号日: 强 / 震荡 / 弱}(样本期三分位 · 回看不满 N 日的日子不分档)· 读失败照抛(调用方降级)."""
    n = fc.REGIME_LOOKBACK_TD
    lo = d_from - timedelta(days=2 * n + 10)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_REGIME.format(pre=int(n) - 1), {"lo": lo, "calc": calc})
        m20 = {
            r["d"]: _f(r["m20"])
            for r in cur.fetchall()
            if int(r["k"] or 0) >= n and r["d"] >= d_from
        }
    return fc.regime_buckets({d: v for d, v in m20.items() if v is not None})


def _market_days(conn: Any, d_from: date, calc: date) -> list[date]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT trade_date AS d FROM daily_quotes WHERE trade_date BETWEEN %s AND %s ORDER BY 1",
            (d_from, calc),
        )
        return [r["d"] for r in cur.fetchall()]


def _materialize(conn: Any, params: dict[str, Any]) -> bool:
    """读写连接:物化前瞻收益两张临时表 · 只读连接 ⇒ False(调用方改内联 CTE)."""
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS _fcal_fwd")
            cur.execute("DROP TABLE IF EXISTS _fcal_bench")
            cur.execute(
                "CREATE TEMP TABLE _fcal_fwd ON COMMIT DROP AS WITH "
                + _CTE
                + " SELECT code, trade_date, r1, r5, buyable FROM fwd",
                params,
            )
            cur.execute("CREATE INDEX ON _fcal_fwd (code, trade_date)")
            cur.execute(
                "CREATE TEMP TABLE _fcal_bench ON COMMIT DROP AS "
                "SELECT trade_date, avg(r1) AS m1, avg(r5) AS m5 FROM _fcal_fwd GROUP BY trade_date"
            )
        return True
    except Exception as e:  # noqa: BLE001 · 只读事务里 CREATE 被拒 ⇒ 走内联
        logger.info(
            f"forward_calibration · 临时表不可建,改内联 CTE · {type(e).__name__}: {e!s:.80}"
        )
        return False


def collect_samples(
    conn: Any, dim: str, params: dict[str, Any], materialized: bool
) -> dict[str, dict[str, list[tuple[date, float]]]]:
    """一个维 ⇒ {group_key: {'t1': [(d, 超额)], 't5': [...]}}(组内剔 D+1 一字)."""
    src = DIM_SOURCES[dim]
    if materialized:
        sql = (
            f"SELECT x.code, x.trade_date, x.k1, x.v1, x.v2, f.r1 - b.m1 AS ex1, f.r5 - b.m5 AS ex5 "  # noqa: S608
            f"FROM ({src}) x JOIN _fcal_fwd f ON f.code = x.code AND f.trade_date = x.trade_date "
            f"JOIN _fcal_bench b ON b.trade_date = x.trade_date WHERE f.buyable AND f.r1 IS NOT NULL"
        )
    else:
        sql = (
            "WITH "
            + _CTE
            + f" SELECT x.code, x.trade_date, x.k1, x.v1, x.v2, f.r1 - b.m1 AS ex1, f.r5 - b.m5 AS ex5 "  # noqa: S608
            f"FROM ({src}) x JOIN fwd f ON f.code = x.code AND f.trade_date = x.trade_date "
            f"JOIN bench b ON b.trade_date = x.trade_date WHERE f.buyable AND f.r1 IS NOT NULL"
        )
    out: dict[str, dict[str, list[tuple[date, float]]]] = defaultdict(lambda: {"t1": [], "t5": []})
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        for r in cur:
            k = dim_key(dim, r)
            if k is None:
                continue
            e1, e5 = _f(r["ex1"]), _f(r["ex5"])
            if e1 is not None:
                out[k]["t1"].append((r["trade_date"], e1))
            if e5 is not None:
                out[k]["t5"].append((r["trade_date"], e5))
    return dict(out)


def build_rows(
    calc: date,
    dim: str,
    samples: dict[str, dict[str, list[tuple[date, float]]]],
    days: list[date],
    regimes: dict[date, str] | None = None,
) -> list[dict[str, Any]]:
    """样本 ⇒ 表行(三栏 × 两尺度 · 空组不写).

    近窗 = 该尺度已到期信号日里最近 20 / 60 个;同市况 = 信号日市况档与 calc 日相同的样本(calc 日没有档 ⇒ 不写这一栏)。
    """
    regimes = regimes or {}
    cur_regime = regimes.get(calc)
    # DEC-309:交易日序号 ⇒ T+5 的 t 按持有期重叠校正(相隔 <5 个交易日的信号日共享收益)
    day_index = {d: i for i, d in enumerate(days)}
    rows: list[dict[str, Any]] = []
    for horizon, h in fc.HORIZONS.items():
        matured = days[:-h] if len(days) > h else []
        recent = fc.recent_days(matured)
        recent60 = fc.recent_days(matured, fc.RECENT60_WINDOW_TD)
        matured_set = set(matured)
        for key, by_h in samples.items():
            xs = [s for s in by_h[horizon] if s[0] in matured_set]
            windows: list[tuple[str, list[tuple[date, float]]]] = [
                ("full", xs),
                ("recent20", [s for s in xs if s[0] in recent]),
                ("recent60", [s for s in xs if s[0] in recent60]),
            ]
            if cur_regime:
                windows.append(
                    (
                        fc.REGIME_WINDOW[cur_regime],
                        [s for s in xs if regimes.get(s[0]) == cur_regime],
                    )
                )
            for window, sel in windows:
                summ = fc.summarize(sel, horizon_td=h, day_index=day_index)
                if not summ:
                    continue
                rows.append(
                    {
                        "calc_date": calc,
                        "group_dim": dim,
                        "group_key": key,
                        "window_kind": window,
                        "horizon": horizon,
                        **summ,
                    }
                )
    return rows


_INSERT = """
INSERT INTO forward_calibration_daily
  (calc_date, group_dim, group_key, window_kind, horizon, n, n_days, mean_excess_pct, median_excess_pct,
   win_rate_pct, tail_pct, t_cluster, sample_from, sample_to, computed_at)
VALUES (%(calc_date)s, %(group_dim)s, %(group_key)s, %(window_kind)s, %(horizon)s, %(n)s, %(n_days)s,
        %(mean_excess_pct)s, %(median_excess_pct)s, %(win_rate_pct)s, %(tail_pct)s, %(t_cluster)s, %(sample_from)s,
        %(sample_to)s, now())
ON CONFLICT (calc_date, group_dim, group_key, window_kind, horizon) DO UPDATE SET
  n = EXCLUDED.n, n_days = EXCLUDED.n_days, mean_excess_pct = EXCLUDED.mean_excess_pct,
  median_excess_pct = EXCLUDED.median_excess_pct, win_rate_pct = EXCLUDED.win_rate_pct,
  tail_pct = EXCLUDED.tail_pct,
  t_cluster = EXCLUDED.t_cluster, sample_from = EXCLUDED.sample_from, sample_to = EXCLUDED.sample_to,
  computed_at = now()
"""


def compute_calibration(
    conn: Any,
    calc: date,
    *,
    dims: tuple[str, ...] = fc.GROUP_DIMS,
    dry_run: bool = False,
    d_from: date | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """calc 日全量重算(各维一个 savepoint · 一维坏不毁整批)· 返回回执 + rows(干跑也给)."""
    res: dict[str, Any] = {"calc_date": calc.isoformat(), "dims": {}, "skipped": {}, "written": 0}
    start = d_from or SAMPLE_FLOOR
    days = _market_days(conn, start, calc)
    if not days:
        res["error"] = f"forward_calibration · {start}~{calc} 无行情"
        return res
    params = {"d_from": start, "calc": calc}
    regimes: dict[date, str] = {}
    try:
        with conn.transaction():
            regimes = regimes_by_day(conn, start, calc)
    except Exception as e:  # noqa: BLE001 · 市况档读挂 ⇒ 只缺「同市况」一栏,其余照写(留痕)
        res["regime_error"] = f"{type(e).__name__}: {e!s:.120}"
        logger.warning(f"forward_calibration · 市况档读取失败 · {res['regime_error']}")
    res["regime_today"] = regimes.get(calc)
    materialized = False if dry_run else _materialize(conn, params)
    res["mode"] = "temp_table" if materialized else "inline_cte"
    all_rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for dim in dims:
        have = _table_rows(conn, DIM_TABLE[dim])
        if not have:
            res["skipped"][dim] = "表未建" if have is None else "表空"
            continue
        try:
            with conn.transaction():
                samples = collect_samples(conn, dim, params, materialized)
                rows = build_rows(calc, dim, samples, days, regimes)
                if not dry_run:
                    with conn.cursor() as cur:
                        cur.execute(
                            "DELETE FROM forward_calibration_daily WHERE calc_date = %s AND group_dim = %s",
                            (calc, dim),
                        )
                        if rows:
                            cur.executemany(_INSERT, rows)
                    res["written"] += len(rows)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{dim} {type(e).__name__}: {e!s:.160}")
            logger.exception(f"forward_calibration · {dim} 失败")
            continue
        all_rows += rows
        res["dims"][dim] = {"groups": len(samples), "rows": len(rows)}
        if log:
            log(f"{dim}: groups={len(samples)} rows={len(rows)}")
    res["rows"] = all_rows
    if errors:
        res["errors"] = errors
        res["error"] = f"forward_calibration · {len(errors)} 维失败 · 首条 {errors[0]}"
    return res


def run_forward_calibration(d: date | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT MAX(trade_date) AS d FROM daily_quotes WHERE trade_date <= %s",
                (d or today_cn(),),
            )
            row = cur.fetchone()
        calc = row["d"] if row and row["d"] else (d or today_cn())
        if not dry_run and _table_rows(conn, "forward_calibration_daily") is None:
            out0 = {
                "calc_date": calc.isoformat(),
                "error": "forward_calibration · 表未建(迁移 0308 未跑)· 本班不写",
            }
            logger.error(f"forward_calibration · {out0}")
            return out0
        res = compute_calibration(conn, calc, dry_run=dry_run)
        if dry_run:
            conn.rollback()
        else:
            conn.commit()
    res.pop("rows", None)
    logger.info(f"forward_calibration · {res}")
    return res


@scheduled_job(
    trigger="cron", operation="forward_calibration", hour=18, minute=50, trading_day_only=True
)
def job_forward_calibration() -> dict[str, Any]:
    """北京 18:50 · 前瞻校准表全量重算(画像 / 一致看多形态 / 失效条数 / 主驱动 / 弹性 × T+1 / T+5 · 只印读数不进闸)."""
    return run_forward_calibration()


# ════════════════════════════════════════════════════════════════
# 读方
# ════════════════════════════════════════════════════════════════


def read_group(
    conn: Any, calc_date: date, group_dim: str, group_key: str, horizon: str = "t5"
) -> dict[str, dict[str, Any]]:
    """≤ calc_date 最近一次重算的该组各窗行 ⇒ {'full': row, 'recent20': row, 'recent60': row, 'regime_<档>': row}."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM forward_calibration_daily WHERE group_dim = %s AND group_key = %s AND horizon = %s "
            "AND calc_date = (SELECT MAX(calc_date) FROM forward_calibration_daily WHERE calc_date <= %s "
            "AND group_dim = %s) ",
            (group_dim, group_key, horizon, calc_date, group_dim),
        )
        return {str(r["window_kind"]): dict(r) for r in cur.fetchall()}


def render_calibration_badge(
    conn: Any,
    calc_date: date,
    group_dim: str,
    group_key: str,
    *,
    horizon: str = "t5",
    empty_text: str = "",
) -> str:
    """「同类历史 T+5 超额 −1.30% · n 1,234 · t −2.76(近 20 日 +0.40% · n 56)」· 无读数 ⇒ `empty_text`.

    只印读数,不进任何闸(B 类先验 · DEC-289);表未建 / 读失败 ⇒ `empty_text`(不抛 · 读方渲染不因此塌)。
    """
    try:
        rows = read_group(conn, calc_date, group_dim, group_key, horizon)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"forward_calibration · 徽章读取失败 · {type(e).__name__}: {e!s:.100}")
        return empty_text
    reg_key = next((k for k in rows if k in fc.REGIME_LABEL), None)
    out = fc.render_badge(
        rows.get("full"),
        rows.get("recent20"),
        horizon=horizon,
        recent60=rows.get("recent60"),
        regime=rows.get(reg_key) if reg_key else None,
        regime_label=fc.REGIME_LABEL.get(reg_key or ""),
    )
    return out or empty_text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="前瞻校准表 · 手跑")
    ap.add_argument("--date", type=date.fromisoformat, default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    res = run_forward_calibration(a.date, dry_run=a.dry_run)
    print(json.dumps(res, ensure_ascii=False, default=str, indent=1))
    return 1 if res.get("error") else 0


__all__ = [
    "DIM_SOURCES",
    "build_rows",
    "collect_samples",
    "compute_calibration",
    "dim_key",
    "read_group",
    "render_calibration_badge",
    "run_forward_calibration",
]


if __name__ == "__main__":
    raise SystemExit(main())
