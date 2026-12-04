"""一致看多形态日表历史回补(DEC-289 W6 · W7 才有历史可校准)· 幂等 upsert · 带 --dry-run.

计算路径与夜里 job 同一条(`src.fetch.consensus_job.compute_range`),只是宇宙换成**历史可复原**的口径
(`historical_universe` = 当日涨跌停池 ∪ 近 20 个交易日收盘封过涨停的票 ∪ 当日画像行 ∪ 当日博弈行)。

⚠️ 口径边界(如实):
- 机构 / 外资身份只在 `lhb_inst` 覆盖期(2026-06-05 起)有数,之前的行机构 / 外资净额 = None(不是 0);游资身份
  2023 起有(`hot_money_detail_ts`);融资 2024-08-13 起 ⇒ 承接型(要求 20 日与 5 日净买方是机构或游资)早期只能靠游资认出。
- ⓔ(主线龙头断板次日分流失败)只在 `market_mainline_daily` 覆盖期(2026-09-15 起)可判,之前 = None。
- 散户接盘度的人气件 2026-06-16 起、热搜件 2026-09-30 起才有;5 日跳升按签名分池(同签名才比)。
- 回补要**按日期升序**跑(分位池用前 60 个交易日的行;同一轮内存优先、表里已有的也认)。

用法(生产回补命令交总控 · 迁移 0308 之后):
    uv run python scripts/backfill_consensus.py --from 2024-02-01 --to 2026-10-16 --dry-run   # 先干跑看分布
    uv run python scripts/backfill_consensus.py --from 2024-02-01 --to 2026-10-16             # 真写(约 35~40 分钟)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402
from src.fetch.consensus_job import (  # noqa: E402
    BACKFILL_CHUNK_TD,
    compute_range,
    historical_universe,
    market_days,
    table_exists,
)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(description="stock_consensus_daily 历史回补")
    ap.add_argument("--from", dest="d_from", type=date.fromisoformat, required=True)
    ap.add_argument("--to", dest="d_to", type=date.fromisoformat, required=True)
    ap.add_argument("--dry-run", action="store_true", help="只算不写(打印形态 / 失效条数分布)")
    ap.add_argument("--chunk", type=int, default=BACKFILL_CHUNK_TD, help="每块交易日数")
    a = ap.parse_args(argv)
    t0 = time.time()
    with db_session() as conn:
        if not a.dry_run and not table_exists(conn, "stock_consensus_daily"):
            print("❌ stock_consensus_daily 未建(迁移 0308 未跑)· 不写")
            return 2
        days = market_days(conn, a.d_from, a.d_to)
        print(
            f"{len(days)} 个交易日 {days[0] if days else '-'} ~ {days[-1] if days else '-'} · dry_run={a.dry_run}"
        )
        res = compute_range(
            conn,
            days,
            historical_universe,
            dry_run=a.dry_run,
            chunk_td=a.chunk,
            log=lambda s: print(s, flush=True),
            commit_each_chunk=True,  # 长回填按块提交(中途失败不丢已写的块 · 不攒一个巨型事务)
        )
        if a.dry_run:
            conn.rollback()
        else:
            conn.commit()
    res["elapsed_s"] = round(time.time() - t0, 1)
    print(json.dumps(res, ensure_ascii=False, default=str, indent=1))
    return 1 if res.get("error") else 0


if __name__ == "__main__":
    raise SystemExit(main())
