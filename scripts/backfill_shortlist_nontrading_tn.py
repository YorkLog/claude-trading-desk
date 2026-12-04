"""台账 #1115 · `shortlist_daily` 非交易日行(周日 / 节假日夜链建的 F0 候选面)tN 一次性补数(2026-11-11)

## 它补什么

16:05 `payoff_ledger` 回填 tN 时原先以**行日**为基价 —— 周日行(周日夜链为周一建的候选面)行日无收盘 ⇒
永远 `suspended`、45 天回看窗内每晚空转重扫,出窗后永久空着(现查 @2026-11-08:09-01 以来 8 个周日 1,407 行 0 填)。
代码已改成「基价日 = ≤ 行日的最近交易日」(`payoff_ledger.price_base_day` · 与周五行同基价),
回看窗内的行下一次 16:05 自愈;**本脚本补回看窗外的那些**(08-16 起)—— 逐个非交易行日调同一个
`_backfill_table_tn`(只改基价、不改算法),每个行日提交一次。

⚠️ 同票周五 / 周日两行基价相同 ⇒ 收益相同(重合率约九成)。数样本按 (基价日, 票) 去重 —— 下面的「修前后并排」
三列就是:只数交易日行 / 全部行 / 按 (基价日, 票) 去重。

## 纪律

- **默认 dry-run**:只读事务(`SET TRANSACTION READ ONLY`),真算收益与基准、不发 UPDATE,报会填几格。
- `--apply` 才写;每个行日提交一次 ⇒ 中途停下 = 已处理的行日已落,重跑只补剩下的(幂等:只挑空格)。
- 目标库 = 环境变量 `CHINA_INVEST_DB_NAME`(缺省生产 `china_invest`)—— 开跑先印出来。

## 用法

    uv run python scripts/backfill_shortlist_nontrading_tn.py                    # dry-run(只读)
    uv run python scripts/backfill_shortlist_nontrading_tn.py --apply            # 写
    uv run python scripts/backfill_shortlist_nontrading_tn.py --since 2026-09-01
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import datetime as _dt
import json
from typing import Any

from src.db.db_safety import db_name_from_env, missing_columns
from src.db.pool import db_session
from src.fetch import size_matched_alpha as sma
from src.fetch.payoff_ledger import LEDGER_TN_DAYS, _backfill_table_tn, price_base_day

TABLE = "shortlist_daily"
TNS = LEDGER_TN_DAYS[TABLE]

#: 修前后并排:t{N}_alpha 的 n 与中位 · 三种数法(只交易日行 / 全部行 / 按 (基价日, 票) 去重)
_SIDE_BY_SIDE_SQL = """
WITH b AS (
    SELECT s.trade_date, s.code, s.t1_alpha, s.t5_alpha, s.t20_alpha,
           (s.trade_date = ANY(%(nontrading)s::date[])) AS nontrading,
           COALESCE(m.base_d, s.trade_date) AS base_d
    FROM shortlist_daily s
    LEFT JOIN unnest(%(nontrading)s::date[], %(bases)s::date[]) AS m(row_d, base_d)
           ON m.row_d = s.trade_date
    WHERE s.trade_date >= %(since)s
), dedup AS (
    SELECT DISTINCT ON (base_d, code) base_d, code, t1_alpha, t5_alpha, t20_alpha
    FROM b ORDER BY base_d, code, nontrading
)
SELECT 'trading_rows_only' AS cohort,
       count(t1_alpha) FILTER (WHERE NOT nontrading) AS n_t1,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY t1_alpha) FILTER (WHERE NOT nontrading) AS med_t1,
       count(t5_alpha) FILTER (WHERE NOT nontrading) AS n_t5,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY t5_alpha) FILTER (WHERE NOT nontrading) AS med_t5,
       count(t20_alpha) FILTER (WHERE NOT nontrading) AS n_t20,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY t20_alpha) FILTER (WHERE NOT nontrading) AS med_t20
FROM b
UNION ALL
SELECT 'all_rows', count(t1_alpha), percentile_cont(0.5) WITHIN GROUP (ORDER BY t1_alpha),
       count(t5_alpha), percentile_cont(0.5) WITHIN GROUP (ORDER BY t5_alpha),
       count(t20_alpha), percentile_cont(0.5) WITHIN GROUP (ORDER BY t20_alpha)
FROM b
UNION ALL
SELECT 'dedup_base_code', count(t1_alpha), percentile_cont(0.5) WITHIN GROUP (ORDER BY t1_alpha),
       count(t5_alpha), percentile_cont(0.5) WITHIN GROUP (ORDER BY t5_alpha),
       count(t20_alpha), percentile_cont(0.5) WITHIN GROUP (ORDER BY t20_alpha)
FROM dedup
"""


def _nontrading_days(conn: Any, since: _dt.date) -> list[tuple[_dt.date, _dt.date]]:
    """(行日, 基价日) · 只列行日不是交易日、且还有空格的行日."""
    null_any = " OR ".join(f"{f}_ret IS NULL OR {f}_alpha IS NULL" for f in TNS)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT DISTINCT trade_date FROM {TABLE} WHERE trade_date >= %s AND ({null_any}) "  # noqa: S608 · 列名是模块常量
            "ORDER BY 1",
            (since,),
        )
        days = [r[0] if not isinstance(r, dict) else r["trade_date"] for r in cur.fetchall()]
    cache: dict[_dt.date, _dt.date] = {}
    out: list[tuple[_dt.date, _dt.date]] = []
    for d in days:
        b = price_base_day(d, cache)
        if b != d:
            out.append((d, b))
    return out


def _side_by_side(conn: Any, pairs: list[tuple[_dt.date, _dt.date]], since: _dt.date) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            _SIDE_BY_SIDE_SQL,
            {"nontrading": [p[0] for p in pairs], "bases": [p[1] for p in pairs], "since": since},
        )
        cols = [c.name for c in cur.description or []]
        rows = cur.fetchall()
    out = []
    for r in rows:
        d = dict(r) if isinstance(r, dict) else dict(zip(cols, r, strict=True))
        out.append({k: (round(float(v), 4) if isinstance(v, float) else v) for k, v in d.items()})
    return out


def run(*, apply: bool, since: _dt.date) -> dict[str, Any]:
    """补数主体 · 返回计数(脚本与集成测试共用)."""
    dry = not apply
    out: dict[str, Any] = {"db": db_name_from_env(), "mode": "dry-run" if dry else "apply"}
    with db_session() as conn:
        if dry:
            conn.execute("SET TRANSACTION READ ONLY")
        sm_ready = not missing_columns(
            conn, TABLE, [f"{f}_alpha{sma.SM_SUFFIX}" for f in TNS] + [f"bench_code{sma.SM_SUFFIX}"]
        )
        pairs = _nontrading_days(conn, since)
        out["nontrading_days"] = [f"{d.isoformat()}→{b.isoformat()}" for d, b in pairs]
        out["before"] = _side_by_side(conn, pairs, since)
        per_day: dict[str, Any] = {}
        tot = {"rows_touched": 0, "filled_cells": 0, "sm_cells": 0}
        for d, _b in pairs:
            st = _backfill_table_tn(
                conn,
                TABLE,
                d,
                # 行日固定(date 对象 isoformat · 非用户输入)· 回看窗起点 = 行日本身 ⇒ 只扫这一天
                extra_where=f"AND trade_date = DATE '{d.isoformat()}'",
                tn_days=TNS,
                sm=sm_ready,
                dry_run=dry,
            )
            per_day[d.isoformat()] = st
            for k in tot:
                tot[k] += int(st.get(k, 0))
            if not dry:
                conn.commit()
        out["per_day"] = per_day
        out["total"] = tot
        if not dry:
            out["after"] = _side_by_side(conn, pairs, since)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="台账 #1115 · shortlist_daily 非交易日行 tN 一次性补数"
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只读 · 报会填几格(默认)")
    mode.add_argument("--apply", action="store_true", help="真写(幂等 · 只补空格)")
    ap.add_argument(
        "--since",
        type=_dt.date.fromisoformat,
        default=_dt.date(2026, 8, 14),
        help="只补这天(含)之后的行(缺省 = shortlist_daily 首日 2026-08-14)",
    )
    args = ap.parse_args(argv)
    print(
        f"目标库 = {db_name_from_env()} · {'APPLY(写)' if args.apply else 'DRY-RUN(只读事务)'}",
        flush=True,
    )
    out = run(apply=bool(args.apply), since=args.since)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
