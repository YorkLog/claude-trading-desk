"""DEC-289 W1 · 主驱动板块历史回补(`stock_main_driver_daily` · W7 前瞻校准表要历史「主驱动有无 / 对线 β」)

口径与夜里 job 一字不差(`src/analytics/main_driver.compute_main_drivers` · 同一份判据常量);只换宇宙与日期。

## 覆盖期(先读这段再定 --from)

- 同花顺**概念**日线(`ths_concept_daily` · `ths_concept_index.type='N'`)2026-06-01 起才有(约 388 只 / 日);
  同花顺**行业**日线 2026-06-01 起 347 只 / 日,此前(2025-01-02 ~ 2026-05-29)只有 90 只二级行业。
- ⇒ **口径完整的第一天** = 窗口首日也落在 2026-06-01 之后的那个交易日(`MAIN_DRIVER_WINDOW_TD` = 20 ⇒ 约 2026-06-29)。
  更早的日子照样能算,但候选只有二级行业(没有概念、没有三级行业),「主驱动有无」口径不同 ⇒ 脚本按天在
  `inputs_presence.backfill_coverage` 标 `full` / `partial_board_daily`(窗内某天概念日线缺)/ `l2_industry_only`,
  W7 分组时按它分段,别混算。
- 🔴 成员表 `ths_concept_member` 是当前快照、没有历史 ⇒ 回补用的是今天的成员关系(回看偏差 · 写在每行
  `inputs_presence.membership = 'snapshot'`)。

## 用法

    # 只算不写(默认全 A · 每天打印分布)
    uv run python scripts/backfill_main_driver.py --from 2026-06-29 --to 2026-10-15 --dry-run
    # 生产回补(总控部署后跑 · 一天一个事务 · 幂等按主键覆盖)
    uv run python scripts/backfill_main_driver.py --from 2026-06-29 --to 2026-10-15
    # 只回补当日涨停池(U ∪ Z)
    uv run python scripts/backfill_main_driver.py --from 2026-06-29 --to 2026-10-15 --universe limit

`--universe all` = 当天 `daily_quotes` 有行的全部票(全 A · 约 5,500 只 / 天);`limit` = 当天涨停池 U ∪ 炸板 Z。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from psycopg.rows import dict_row  # noqa: E402

from src.analytics.main_driver import MAIN_DRIVER_WINDOW_TD, compute_main_drivers  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.main_driver_job import upsert_main_drivers  # noqa: E402

#: 概念日线「这一天齐了」的下限(2026-06 起每日约 388 只概念 · 取不到一半 ⇒ 这天概念日线缺)
CONCEPT_DAY_MIN = 200
#: 判 coverage 时往 --from 之前多取几个自然日的概念日线(够盖住 20 个交易日窗 · 长假也够)
#: 🔴 原写 `d0.replace(year=d0.year - 1)`:--from 落在 2 月 29 日时抛 ValueError(独立评审 10-16)
CONCEPT_LOOKBACK_DAYS = 60

_SQL_DAYS = """
SELECT trade_date FROM trade_calendar
WHERE is_trading_day AND trade_date BETWEEN %(a)s AND %(b)s ORDER BY trade_date
"""
_SQL_ALL = "SELECT code FROM daily_quotes WHERE trade_date = %(d)s ORDER BY code"
_SQL_LIMIT = "SELECT code FROM limit_list_daily WHERE trade_date = %(d)s AND limit_status IN ('U', 'Z') ORDER BY code"
_SQL_CONCEPT_DAYS = """
SELECT d.trade_date, count(*) AS n
FROM ths_concept_daily d JOIN ths_concept_index i ON i.ts_code = d.ts_code
WHERE i.type = 'N' AND d.trade_date BETWEEN %(a)s AND %(b)s
GROUP BY d.trade_date
"""
_SQL_WINDOW = """
SELECT trade_date FROM trade_calendar
WHERE is_trading_day AND trade_date <= %(d)s ORDER BY trade_date DESC LIMIT %(n)s
"""


def _codes(conn: Any, sql: str, d: date) -> list[str]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"d": d})
        return [str(r["code"]) for r in cur.fetchall()]


def coverage_of(conn: Any, d: date, concept_days: dict[date, int]) -> str:
    """这一天的窗口候选口径:full / partial_board_daily / l2_industry_only(见模块头)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_WINDOW, {"d": d, "n": MAIN_DRIVER_WINDOW_TD})
        win = [r["trade_date"] for r in cur.fetchall()]
    have = [concept_days.get(x, 0) >= CONCEPT_DAY_MIN for x in win]
    if win and all(have):
        return "full"
    if any(have):
        return "partial_board_daily"
    return "l2_industry_only"


def main() -> int:
    ap = argparse.ArgumentParser(description="主驱动板块历史回补(--dry-run 只算不写)")
    ap.add_argument("--from", dest="d0", required=True, help="起 YYYY-MM-DD")
    ap.add_argument("--to", dest="d1", required=True, help="止 YYYY-MM-DD(含)")
    ap.add_argument("--universe", choices=("all", "limit"), default="all")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    d0, d1 = date.fromisoformat(a.d0), date.fromisoformat(a.d1)
    total: Counter[str] = Counter()
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            if a.dry_run:
                # dry-run 在库层面就只读(哪一步误写都会被 PG 拒),不靠代码自觉
                cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(_SQL_DAYS, {"a": d0, "b": d1})
            days = [r["trade_date"] for r in cur.fetchall()]
            cur.execute(
                _SQL_CONCEPT_DAYS, {"a": d0 - timedelta(days=CONCEPT_LOOKBACK_DAYS), "b": d1}
            )
            concept_days = {r["trade_date"]: int(r["n"]) for r in cur.fetchall()}
        if not days:
            print(json.dumps({"error": f"trade_calendar {d0}~{d1} 无交易日"}, ensure_ascii=False))
            return 1
        for d in days:
            t0 = time.monotonic()
            codes = _codes(conn, _SQL_ALL if a.universe == "all" else _SQL_LIMIT, d)
            cov = coverage_of(conn, d, concept_days)
            res = compute_main_drivers(conn, d, codes)
            for r in res:
                r.inputs_presence["backfill_coverage"] = cov
                r.inputs_presence["membership"] = "snapshot"
            src = Counter(r.source for r in res)
            rec: dict[str, Any] = {
                "trade_date": d.isoformat(),
                "coverage": cov,
                "codes": len(codes),
                "has_driver": sum(1 for r in res if r.has_driver),
                "by_source": dict(src),
            }
            if not a.dry_run:
                w = upsert_main_drivers(conn, res)
                conn.commit()  # 一天一个事务(断了从断点续 · 幂等按主键覆盖)
                rec.update({"written": w["written"], "bad_rows": len(w["bad"])})
            rec["took_s"] = round(time.monotonic() - t0, 2)
            total.update({"days": 1, "rows": len(res), "has_driver": rec["has_driver"]})
            total.update({f"cov_{cov}": 1})
            print(json.dumps(rec, ensure_ascii=False))
        if a.dry_run:
            conn.rollback()
    print(json.dumps({"total": dict(total), "dry_run": a.dry_run}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
