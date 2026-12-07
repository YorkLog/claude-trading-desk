"""情绪五相历史标签按 DEC-330 A5 新判据重算(显示标签 · 2026-11-06 用户同意写这一张表)· 默认 dry-run.

做什么:从 `--start`(默认 2026-08-01)之前 `--warmup` 个交易日起,逐日用 20:00 复核槽同一套取数(`gather_verified_metrics`
        · 前一日 ≥3 板家数 · 当日环境档亏钱信号)+ 新判据 `judge_phase` 按状态机顺序重判(前相 = 本脚本前一天的新判定)。
读什么:`limit_list_daily` · `daily_quotes_qfq` · `market_mainline_daily` · `env_gear_daily`(都只读)· 旧标签读 `get_sentiment_phase`。
写什么:默认不写,只印「日期 · 旧相 · 新相 · 新理由」变化表与统计;`--apply` 才经本表自己的写方 `insert_sentiment_phase`
        落 `slot='verified'`(`--start` 起每个交易日 · 15:12 实时槽行不动、留痕)。⚠️ 新代码合入并重启调度器之后再 `--apply`。
用法:uv run python scripts/backfill_sentiment_phase_dec330.py [--start 2026-08-01] [--end YYYY-MM-DD] [--warmup 20] [--apply]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402
from src.db.sentiment_phase import (  # noqa: E402
    PHASE_CN,
    get_sentiment_phase,
    insert_sentiment_phase,
)
from src.fetch import sentiment_phase as sp  # noqa: E402 · 判据单一真相


def trading_days(end: date) -> list[date]:
    """有涨停池的交易日(升序 · ≤ end)."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT trade_date FROM limit_list_daily WHERE limit_status = 'U' AND trade_date <= %s "
            "ORDER BY trade_date",
            (end,),
        ).fetchall()
    return [r["trade_date"] for r in rows]


def recompute(start: date, end: date, warmup: int) -> list[dict[str, Any]]:
    days = trading_days(end)
    first = next((i for i, d in enumerate(days) if d >= start), None)
    if first is None:
        return []
    days = days[max(0, first - warmup) :]
    hist: list[dict[str, Any]] = []  # DESC · 新判定(状态机的前相 = 自己的前一天)
    out: list[dict[str, Any]] = []
    for d in days:
        g = sp.gather_verified_metrics(d)
        if g is None:
            out.append({"date": d, "skipped": "limit_list_daily 当日无行"})
            continue
        inputs, presence = g
        phase, reasons = sp.judge_phase(
            inputs,
            hist[: sp._HISTORY_WINDOW],
            prev_high_ladder_n=sp._prev_ladder_n(d),
            loss_today=sp._loss_today(d),
        )
        pres: dict[str, Any] = {
            **presence,
            "history": bool(hist),
            "aux": sp._aux(inputs),
            "backfill": "DEC-330 A5",
        }
        hist.insert(
            0,
            {
                "date": d,
                "phase": phase,
                "limit_up_count": inputs.limit_up_count,
                "max_board_height": inputs.max_board_height,
                "blowup_rate": inputs.blowup_rate,
            },
        )
        if d < start:
            continue
        old = get_sentiment_phase(d) or {}
        out.append(
            {
                "date": d,
                "old": old.get("phase"),
                "old_slot": old.get("slot"),
                "new": phase,
                "reasons": reasons,
                "inputs": inputs,
                "presence": pres,
            }
        )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", default="2026-08-01")
    ap.add_argument("--end", default=None, help="默认 = 最近一个有涨停池的交易日")
    ap.add_argument(
        "--warmup", type=int, default=20, help="start 之前热身几个交易日(状态机惯性用 · 不写)"
    )
    ap.add_argument(
        "--apply", action="store_true", help="真写 sentiment_phase_daily(slot=verified)· 默认只印"
    )
    a = ap.parse_args()
    start = date.fromisoformat(a.start)
    end = date.fromisoformat(a.end) if a.end else date.today()
    rows = recompute(start, end, a.warmup)
    done = [r for r in rows if "new" in r]
    print(
        f"# 情绪五相回补({'APPLY' if a.apply else 'dry-run'})· {start} ~ {end} · {len(done)} 个交易日"
    )
    print("| 日期 | 旧相(槽) | 新相 | 新判定理由(前 70 字) |")
    print("|---|---|---|---|")
    for r in rows:
        if "skipped" in r:
            print(f"| {r['date']} | — | — | 跳过:{r['skipped']} |")
            continue
        mark = "" if r["old"] == r["new"] else " ✱"
        old_s = f"{PHASE_CN.get(r['old'] or '', r['old'] or '无行')}({r['old_slot'] or '—'})"
        print(
            f"| {r['date']} | {old_s} | {PHASE_CN[r['new']]}{mark} | {str(r['reasons'][0])[:70]} |"
        )
    changed = [r for r in done if r["old"] != r["new"]]
    print(f"\n变化 {len(changed)} / {len(done)} 天(✱)")
    print(
        "旧 → 新:", dict(Counter(f"{r['old'] or '无行'}→{r['new']}" for r in changed).most_common())
    )
    print("新相分布:", dict(Counter(r["new"] for r in done).most_common()))
    print("旧相分布:", dict(Counter(r["old"] or "无行" for r in done).most_common()))
    if not a.apply:
        print(
            "\n(dry-run · 没写库;合入新代码后跑 `uv run python scripts/backfill_sentiment_phase_dec330.py --apply`)"
        )
        return
    n = 0
    for r in done:
        i = r["inputs"]
        insert_sentiment_phase(
            date=r["date"],
            phase=r["new"],
            slot="verified",
            limit_up_count=i.limit_up_count,
            max_board_height=i.max_board_height,
            blowup_rate=i.blowup_rate,
            yesterday_limit_premium=i.yesterday_limit_premium,
            theme_top1_share=i.theme_top1_share,
            inputs_presence=r["presence"],
            reasons=r["reasons"],
        )
        n += 1
    print(f"已写 {n} 行(slot=verified)")


if __name__ == "__main__":
    main()
