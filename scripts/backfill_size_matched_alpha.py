"""DEC-272 量尺体检 #2 · 两把新尺的历史回填(2026-10-07 用户拍板 · 迁移 0288 之后跑)

## 它填什么

| 新尺 | 表 | 怎么算 |
|---|---|---|
| 市值匹配超额 `t{N}_alpha_sm` + `bench_code_sm` | `mainline_member_ledger` / `shortlist_daily` / `ignition_evidence_ledger` | 行里**已存的** `t{N}_ret` − 按行日总市值分档的指数同窗收益(SQL 内算 · 旧列一格不动) |
| 开盘入场 `*_x`(`entry_date_x` / `entry_open_x` / `bench_code_x` / `t1·t5·t10·t20_return_x` / `…_alpha_x` / `realize_*_x`) | `decisions`(股票域) | 决策时刻之后第一个可成交开盘入场 → 第 N 个交易日收盘,减市值匹配指数同一开盘 → 收盘窗(`src.core.open_entry`) |

分层胜率的 `*_x` 列不在这里补 —— 16:15 `winrate_strata` 每天按回看窗整批重算当天快照,`decisions.*_x` 回填完后的下一次
就会带上(要当场看:`uv run python -c "from src.fetch.winrate_strata import run_winrate_strata as r; print(r(dry_run=True))"`)。

## 纪律

- **默认 dry-run**:整段跑在只读事务里(`SET TRANSACTION READ ONLY` · 万一哪条路径想写,库会拒),真算分档与收益,只报「会填几格」。
- `--apply` 才写;读数账每个起点日提交一次、decisions 每批提交一次 ⇒ 中途停下时已落的就是真处理过的,**重跑只补剩下的**(幂等:只挑空格)。
- 目标库 = 环境变量 `CHINA_INVEST_DB_NAME`(缺省生产 `china_invest`)—— 开跑先印出来。

## 用法

    uv run python scripts/backfill_size_matched_alpha.py                          # dry-run(只读)
    uv run python scripts/backfill_size_matched_alpha.py --apply                  # 写
    uv run python scripts/backfill_size_matched_alpha.py --only decisions --since 2026-09-01
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import datetime as _dt
import json
from typing import Any

from src.core.open_entry import CN_TZ
from src.db.db_safety import db_name_from_env
from src.db.pool import db_session
from src.fetch.payoff_ledger import LEDGER_TN_DAYS
from src.fetch.size_matched_alpha import backfill_ledger_sm, run_open_entry

#: 不给 --since 时 decisions 从哪天起扫(早于全部决策 · decisions 最早 2026-05)
_ALL_HISTORY = _dt.date(2000, 1, 1)


def run(
    *, apply: bool, only: str = "all", since: _dt.date | None = None, batch: int = 400
) -> dict[str, Any]:
    """回填主体 · 返回各表计数(脚本与集成测试共用)."""
    dry = not apply
    out: dict[str, Any] = {
        "db": db_name_from_env(),
        "mode": "dry-run" if dry else "apply",
    }
    with db_session() as conn:
        if dry:
            conn.execute("SET TRANSACTION READ ONLY")
        if only in ("all", "ledgers"):
            for table, tn_days in LEDGER_TN_DAYS.items():
                out[table] = backfill_ledger_sm(conn, table, tn_days, since=since, dry_run=dry)
        if only in ("all", "decisions"):
            since_dt = _dt.datetime.combine(since or _ALL_HISTORY, _dt.time(0, 0), tzinfo=CN_TZ)
            out["decisions"] = run_open_entry(
                conn, since_dt, dry_run=dry, batch_size=batch, commit_each_batch=not dry
            )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="DEC-272 市值匹配超额 / 开盘入场决策收益 历史回填")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只读 · 报会填几格(默认)")
    mode.add_argument("--apply", action="store_true", help="真写(幂等 · 只补空格)")
    ap.add_argument("--only", choices=("all", "ledgers", "decisions"), default="all")
    ap.add_argument(
        "--since", type=_dt.date.fromisoformat, default=None, help="只补这天(含)之后的行"
    )
    ap.add_argument("--batch", type=int, default=400, help="decisions 每批行数")
    args = ap.parse_args(argv)
    db = db_name_from_env()
    print(f"目标库 = {db} · {'APPLY(写)' if args.apply else 'DRY-RUN(只读事务)'}", flush=True)
    out = run(apply=bool(args.apply), only=args.only, since=args.since, batch=args.batch)
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
