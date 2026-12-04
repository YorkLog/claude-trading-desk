#!/usr/bin/env python
"""盘中读数两源对照 · 一次性对账(DEC-287 F-5 · M1 族治本)—— 跑现役盘中读数在两个源上的交集,看有没有反号 / 单位差.

判据单一真相 = `src/fetch/two_source_parity.py`(18:20 日报段同一套 `parity_stats` / `parity_verdict`)。
本脚本只做两件日报不做的事:① 一次扫多个交易日(看判据是不是恒绿 / 恒红);② `--selftest` 反向自测 ——
用 10-13 清查里 M1 族的真实形态造数,断言判据**抓得住**:
  · 委比反号(`#900`:同一事实两源符号相反)⇒ `reversed`
  · 单位差(元 vs 万 · 大单两套口径 `#917` 的量级面)⇒ `unit_gap`
  · 两套口径只比方向(S0 主动大单 vs 主力净额)⇒ `direction_only` 下不误报单位差
  · 交集太薄 ⇒ `thin`(不硬判)
  · 正常同源 ⇒ `ok`(反向:判据不许恒红)

用法:
    uv run python scripts/audit_intraday_readings_two_source.py --selftest
    uv run python scripts/audit_intraday_readings_two_source.py --days 10        # 近 10 个日历日(只读 PG)
    uv run python scripts/audit_intraday_readings_two_source.py --date 2026-10-13
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _selftest() -> int:
    from src.fetch.two_source_parity import parity_stats, parity_verdict

    rng = random.Random(287)
    base = [rng.uniform(-1, 1) * 1e6 for _ in range(40)]
    cases = {
        "委比反号(#900 形态)": ([(x, -x * rng.uniform(0.8, 1.2)) for x in base], False, "reversed"),
        "单位差 元 vs 万": ([(x, x / 1e4) for x in base], False, "unit_gap"),
        "两套口径只比方向(不误报单位差)": ([(x, x / 1e4) for x in base], True, "ok"),
        "交集太薄": ([(x, x) for x in base[:5]], False, "thin"),
        "同源同口径(反向:不许恒红)": ([(x, x * rng.uniform(0.7, 1.3)) for x in base], False, "ok"),
    }
    bad = 0
    for name, (pairs, d_only, want) in cases.items():
        got = parity_verdict(parity_stats(pairs), direction_only=d_only)
        ok = got == want
        bad += not ok
        print(f"  {'PASS' if ok else 'FAIL'} · {name}:want {want} · got {got}")
    print(f"selftest · {'PASS' if not bad else f'FAIL × {bad}'}")
    return 0 if not bad else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--date", type=date.fromisoformat)
    ap.add_argument("--days", type=int, default=1)
    a = ap.parse_args()
    if a.selftest:
        return _selftest()
    from src.db.pool import db_session
    from src.fetch.two_source_parity import collect, render

    end = a.date or date.today()
    with db_session() as conn:
        for i in range(a.days):
            d = end - timedelta(days=i)
            if d.weekday() >= 5:
                continue
            print("\n".join(render(collect(conn, d), d)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
