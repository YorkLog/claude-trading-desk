#!/usr/bin/env python
"""T+N 回报回填 CLI(P1 学习闭环总闸 · DEC-087 · 2026-05-30)

薄 wrapper · 核心逻辑在 src/fetch/{benchmark_jobs,tn_returns_backfill}.py(计入 cov · 可被 cron job 复用)。

用法:
    # 历史 seed 宽基指数日线(alpha 基准源)· 首次跑必须先 seed 覆盖最早未回填决策的 decision_date
    uv run python scripts/refresh_tn_returns.py --seed-benchmark 2024-01-01 2026-05-30 --no-refresh

    # 回填 T+N(decisions + actions · dry-run 看待回填条数)
    uv run python scripts/refresh_tn_returns.py --dry-run
    uv run python scripts/refresh_tn_returns.py                       # 真回填

    # 一条龙:先 seed 再回填
    uv run python scripts/refresh_tn_returns.py --seed-benchmark 2024-01-01 2026-05-30

    # 只回填 decisions 的 t20
    uv run python scripts/refresh_tn_returns.py --tn t20 --target decisions

纯数据无 LLM · 红线 7/8/9 安全 · 24/7 可跑(migration 0005 注释钦定)。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402
from src.fetch.benchmark_jobs import fetch_benchmark_quotes  # noqa: E402
from src.fetch.tn_returns_backfill import refresh_tn_returns  # noqa: E402

logger = get_logger("fetch")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="T+N 回报回填(学习闭环总闸 · DEC-087)")
    parser.add_argument(
        "--seed-benchmark",
        nargs=2,
        metavar=("START", "END"),
        default=None,
        help="先 seed 宽基指数日线(YYYY-MM-DD YYYY-MM-DD · alpha 基准源)",
    )
    parser.add_argument("--no-refresh", action="store_true", help="只 seed 指数 · 不跑 T+N 回填")
    parser.add_argument("--lookback", type=int, default=60, help="回填回看天数(默认 60)")
    parser.add_argument("--tn", default="t1,t5,t20", help="逗号分隔 tn_field(默认 t1,t5,t20)")
    parser.add_argument(
        "--target", default="decisions,actions", help="逗号分隔回填目标(默认 decisions,actions)"
    )
    parser.add_argument("--dry-run", action="store_true", help="只统计不写库")
    args = parser.parse_args(argv)

    # 1) 可选:seed 宽基指数日线
    if args.seed_benchmark:
        try:
            start = _dt.date.fromisoformat(args.seed_benchmark[0])
            end = _dt.date.fromisoformat(args.seed_benchmark[1])
        except ValueError as e:
            print(f"[error] --seed-benchmark 日期格式应为 YYYY-MM-DD · {e}", file=sys.stderr)
            return 1
        seed_res = fetch_benchmark_quotes(start_date=start, end_date=end)
        total = sum(seed_res.values())
        logger.info(f"seed benchmark · {start}~{end} total={total} detail={seed_res}")
        print(f"[seed] benchmark {start}~{end} · total={total} · {seed_res}")

    # 2) T+N 回填
    if args.no_refresh:
        return 0
    tn_fields = [x.strip() for x in args.tn.split(",") if x.strip()]
    targets = [x.strip() for x in args.target.split(",") if x.strip()]
    try:
        stats = refresh_tn_returns(
            lookback_days=args.lookback,
            tn_fields=tn_fields,
            targets=targets,
            dry_run=args.dry_run,
        )
    except ValueError as e:
        print(f"[error] {e}", file=sys.stderr)
        return 1
    logger.info(f"refresh_tn_returns done · {stats}")
    print(f"[refresh] {'(dry-run) ' if args.dry_run else ''}{stats}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
