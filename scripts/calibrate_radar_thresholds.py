"""v6 组A · 实验② 雷达四态阈值定标(2026-08-27 · 铁律 42 预注册配套)

对历史全样本(industry/concept_flow_history · DEC-230 D2 起 period='day' iFinD 成分求和;2026-08-27 定标用的是旧 period='realtime' 73 交易日)计算:
- 20 日资金窗和相对自身分布的 z 序列 → 取 P80/P20/P95 做 inflow/outflow/ignite 候选阈值
- limit_list_daily 板块涨停密度(行业口径)分布 → P95 做 ignite 密度候选

产出打印给预注册文档;阈值最终写进 src/fetch/sector_state.py 常量 + constant_registry。
可复跑(定标数据漂移时重算)。

用法:uv run python scripts/calibrate_radar_thresholds.py
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

import numpy as np  # noqa: E402

from src.db.pool import db_session  # noqa: E402

WIN = 20  # 资金窗(与红旗 swing_fund_leg 同口径)


def _z_series(table: str, name_col: str, value_col: str) -> np.ndarray:
    sql = f"""
    WITH daily AS (
        SELECT {name_col} AS sector, snapshot_date, {value_col} AS v
        FROM {table} WHERE period = 'day'
    ), win AS (
        SELECT sector, snapshot_date,
               sum(v) OVER (PARTITION BY sector ORDER BY snapshot_date
                            ROWS BETWEEN {WIN - 1} PRECEDING AND CURRENT ROW) w,
               row_number() OVER (PARTITION BY sector ORDER BY snapshot_date) rn
        FROM daily
    ), stats AS (
        SELECT sector, avg(w) mu, stddev_samp(w) sd
        FROM win WHERE rn >= {WIN} GROUP BY sector
    )
    SELECT (w.w - s.mu) / s.sd AS z
    FROM win w JOIN stats s ON s.sector = w.sector
    WHERE w.rn >= {WIN} AND s.sd > 0
    """  # noqa: S608 · 内部常量表名列名
    with db_session() as conn:
        rows = conn.execute(sql).fetchall()
    return np.array([float(r["z"]) for r in rows if r["z"] is not None])


def _limit_count_dist() -> np.ndarray:
    """行业当日涨停数(U)——自我相对化口径(密度分母已判死:limit_list_daily.industry
    与 stocks.industry 命名口径 4/123 重合,tushare vs em 两套行业名)。
    分布含零日(交易日 × 行业全展开,无涨停 = 0),P95 才是真尾部。"""
    sql = """
    WITH days AS (
        SELECT DISTINCT trade_date FROM limit_list_daily WHERE trade_date >= '2026-01-01'
    ), inds AS (
        SELECT DISTINCT industry FROM limit_list_daily
        WHERE industry IS NOT NULL AND trade_date >= '2026-01-01'
    ), grid AS (
        SELECT d.trade_date, i.industry FROM days d CROSS JOIN inds i
    ), k AS (
        SELECT industry, trade_date, count(*) c FROM limit_list_daily
        WHERE limit_status = 'U' AND industry IS NOT NULL AND trade_date >= '2026-01-01'
        GROUP BY industry, trade_date
    )
    SELECT COALESCE(k.c, 0) AS c FROM grid g
    LEFT JOIN k ON k.industry = g.industry AND k.trade_date = g.trade_date
    """
    with db_session() as conn:
        rows = conn.execute(sql).fetchall()
    return np.array([float(r["c"]) for r in rows])


def main() -> None:
    for label, table, name_col, val in (
        ("industry", "industry_flow_history", "sector_name", "main_net_inflow_yi"),
        ("concept", "concept_flow_history", "concept_name", "main_net_inflow_yi"),
    ):
        z = _z_series(table, name_col, val)
        if len(z) == 0:
            print(f"{label}: NO DATA")
            continue
        q = np.percentile(z, [5, 20, 50, 80, 90, 95])
        print(
            f"{label}: n={len(z)} | P5={q[0]:.3f} P20={q[1]:.3f} P50={q[2]:.3f}"
            f" P80={q[3]:.3f} P90={q[4]:.3f} P95={q[5]:.3f}"
        )
    d = _limit_count_dist()
    if len(d):
        q = np.percentile(d, [50, 80, 90, 95, 99])
        print(
            f"limit_count(industry-day incl zeros): n={len(d)}"
            f" | P50={q[0]:.1f} P80={q[1]:.1f} P90={q[2]:.1f} P95={q[3]:.1f} P99={q[4]:.1f}"
        )
    # 检查 limit_list_daily.industry 与 stocks.industry 口径重合度(密度分母有效性)
    with db_session() as conn:
        ov = conn.execute(
            """
            SELECT count(DISTINCT l.industry) matched
            FROM (SELECT DISTINCT industry FROM limit_list_daily
                  WHERE trade_date >= '2026-06-01' AND industry IS NOT NULL) l
            JOIN (SELECT DISTINCT industry FROM stocks WHERE industry IS NOT NULL) s
              ON s.industry = l.industry
            """
        ).fetchone()
        tot = conn.execute(
            "SELECT count(DISTINCT industry) n FROM limit_list_daily"
            " WHERE trade_date >= '2026-06-01' AND industry IS NOT NULL"
        ).fetchone()
    print(f"industry naming overlap: {ov['matched'] if ov else '?'}/{tot['n'] if tot else '?'}")


if __name__ == "__main__":
    main()
