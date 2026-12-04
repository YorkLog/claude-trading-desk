"""庭前机械预裁 · 回放探针(DEC-243 D1 验收 ④ · 2026-09-25)—— 排序键与同日人群 t1 / t3 / t5 有没有关系.

交接件段三 ③:「验证把某条链否掉了(例:预裁排序键与同日人群 t5 完全无关 —— 那 D1 只剩「裁完」一层价值,要回来定排序键要不要换)」。
本探针对历史数据日按 `court_prerank.run_court_prerank(dry_run=True)` 重算名次(候选面按当日主线表 + 当日证据包文件;
`fast_track` 按 candidate_pool 现值近似 · 红旗按 as_of ≤ 数据日),再按 `daily_quotes` 收盘算 D+1 / D+3 / D+5 相对收益
(**未复权原价 · 只作名次桶之间的相对比较**),按名次桶 / 机械段位 / D2 资格 / 板数分桶印中位与均值。

只读 · 0-LLM · 不写库(dry_run)· 数字带日期 · n 小只读方向(与 b9 月度复算同一纪律)。

用法:
    uv run python scripts/court_prerank_backtest.py --from 2026-09-15 --to 2026-09-23
"""

from __future__ import annotations

import argparse
import statistics
from collections import defaultdict
from datetime import date
from typing import Any

from src.db.pool import db_session
from src.fetch.court_prerank import COURT_RULE_TOP_N, run_court_prerank

_SQL_DAYS = """
SELECT DISTINCT trade_date FROM market_mainline_daily
 WHERE trade_date BETWEEN %(a)s AND %(b)s ORDER BY trade_date
"""
_SQL_FWD = """
WITH d AS (
  SELECT code, trade_date, close,
         LEAD(close, 1) OVER (PARTITION BY code ORDER BY trade_date) AS c1,
         LEAD(close, 3) OVER (PARTITION BY code ORDER BY trade_date) AS c3,
         LEAD(close, 5) OVER (PARTITION BY code ORDER BY trade_date) AS c5
    FROM daily_quotes
   WHERE code = ANY(%(codes)s) AND trade_date >= %(d)s AND trade_date <= %(d)s::date + 20
)
SELECT code, close, c1, c3, c5 FROM d WHERE trade_date = %(d)s
"""


def _pct(a: Any, b: Any) -> float | None:
    try:
        return (float(b) / float(a) - 1.0) * 100.0 if a and b and float(a) > 0 else None
    except (TypeError, ValueError):
        return None


def _stat(xs: list[float]) -> str:
    if not xs:
        return "n=0"
    return (
        f"n={len(xs):>3} 中位 {statistics.median(xs):+6.2f} 均 {statistics.fmean(xs):+6.2f} "
        f"胜 {sum(1 for x in xs if x > 0) / len(xs):4.0%}"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="a", required=True)
    ap.add_argument("--to", dest="b", required=True)
    args = ap.parse_args()
    a, b = date.fromisoformat(args.a), date.fromisoformat(args.b)
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL_DAYS, {"a": a, "b": b})
        days = [r["trade_date"] for r in cur.fetchall()]
    print(
        f"数据日 {len(days)} 个:{[d.isoformat() for d in days]} · top-N={COURT_RULE_TOP_N} · 收益 = 未复权收盘相对(只作桶间比较)"
    )
    buckets: dict[str, dict[str, list[float]]] = {
        "rank": defaultdict(list),
        "phase": defaultdict(list),
        "d2": defaultdict(list),
        "boards": defaultdict(list),
        "source": defaultdict(list),
        "veto": defaultdict(list),
    }
    horizons = ("t1", "t3", "t5")
    per_h: dict[str, dict[str, dict[str, list[float]]]] = {
        h: {k: defaultdict(list) for k in buckets} for h in horizons
    }
    total = 0
    for d in days:
        rec = run_court_prerank(d, dry_run=True)
        if rec.get("status") != "ok":
            print(f"  {d} · {rec.get('status')} · {rec.get('why')}")
            continue
        # 取全量 ranked:run_court_prerank 只回 top 20 · 这里重算一遍(dry-run 纯函数链 · 同一份读数)
        from src.fetch.court_prerank import assign_ranks, build_readings, load_face

        with db_session() as conn:
            f = load_face(conn, d)
            ranked = assign_ranks(build_readings(conn, f["data_day"], f["rows"], f["face"]))
            codes = [r["code"] for r in ranked]
            with conn.cursor() as cur:
                cur.execute(_SQL_FWD, {"codes": codes, "d": f["data_day"]})
                fwd = {r["code"]: r for r in cur.fetchall()}
        n_day = 0
        for r in ranked:
            q = fwd.get(r["code"])
            if not q:
                continue
            rets = {
                "t1": _pct(q["close"], q["c1"]),
                "t3": _pct(q["close"], q["c3"]),
                "t5": _pct(q["close"], q["c5"]),
            }
            keys = {
                "rank": r["rank_bucket"],
                "phase": str(r["machine_phase"]),
                "d2": str(r["d2"]),
                "boards": str((r["cluster"] or {}).get("boards") if r["cluster"] else "无簇"),
                "source": "+".join(r["face_sources"]),
                "veto": "否决" if r["veto"] else "干净",
            }
            for h in horizons:
                v = rets[h]
                if v is None:
                    continue
                for k, kv in keys.items():
                    per_h[h][k][kv].append(v)
            n_day += 1
        total += n_day
        print(f"  {d} · 候选面 {rec['face_n']} · 有前向行情 {n_day} · 来源 {rec['sources']}")
    print(f"\n合计样本(码日){total}\n")
    for h in horizons:
        print(f"══ {h} ══")
        for k in ("rank", "phase", "d2", "boards", "veto", "source"):
            print(f"  [{k}]")
            items = per_h[h][k].items()
            for kv, xs in sorted(
                items, key=lambda x: (-len(x[1]) if k == "source" else 0, str(x[0]))
            ):
                if k == "source" and len(xs) < 10:
                    continue
                print(f"    {kv:<28} {_stat(xs)}")
    print(
        "\n读法:1~N 桶若与 >30 桶在 t3 / t5 上无差(中位差 <1pp 且胜率无差)⇒ 排序键与人群收益无关 ⇒ 回来定要不要换键(不自动改);"
        "n<20 的桶只读方向;否决桶是红旗 hard 行 · 它们本就不得下注。"
    )


if __name__ == "__main__":
    main()
