#!/usr/bin/env python
"""数据完整性仪表回放(只读 · 不落账)· AUDIT-2026-10-30 T9 · 铁律 38⑤ 反向自测的「真实回放」那一半.

用法(只读 PG · `SET TRANSACTION READ ONLY` · 语句超时):

    uv run python scripts/replay_data_vitals.py \\
        --burn 2026-10-16,2026-10-20,2026-10-23,2026-10-29 \\
        --control-from 2026-10-09 --control-to 2026-10-28

做什么:对「烧穿日 + 控制日」每一天,拿**表自己的历史数据日**当「那一晚 21:50 的快照」逐表逐列走一遍 `data_vitals.judge_table`
(种子口径 · 基线 = 此前 20 个数据日),再按「只报新增」折算(今天越线而上一交易日没越线)。输出:

* 每个烧穿日:全部越线项 / 新增项 / 其中是否抓到 `sw_industry_daily.close`(与具体缺口无关的通用判据一次性验)
* 控制日:新增项的逐日条数与逐条清单(人工逐条核真假 ⇒ 误报率)

⚠️ 偏差声明(与 `docs/audits/AUDIT-2026-10-30-data-integrity.md` T9 同):用的是**现在**的库(事后终值),不是当晚的库 ——
当时已被补回的列测不到;T+1 回填列在最新两天会假红 ⇒ 种子口径下 `LAG_COLUMN_PATTERNS` 不判(与线上同一规则)。
线上主路径用「同钟点快照」基线,不受这条偏差影响;这里只能回放种子口径。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.fetch import data_vitals as dv  # noqa: E402


def _d(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def trading_days(a: date, b: date) -> list[date]:
    from src.calendar import trade_calendar as tc

    tc.load_calendar_into_memory([a.year, b.year])
    out, d = [], a
    while d <= b:
        if tc.is_trading_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="数据完整性仪表回放(只读)")
    ap.add_argument("--burn", default="2026-10-16,2026-10-20,2026-10-23,2026-10-29")
    ap.add_argument("--control-from", default="2026-10-09")
    ap.add_argument("--control-to", default="2026-10-28")
    ap.add_argument("--table", action="append", help="只回放指定表(可重复)")
    ap.add_argument("--json", help="结果写到这个 JSON 文件")
    a = ap.parse_args(argv)

    from src.db.pool import db_session

    burn = [_d(x) for x in a.burn.split(",") if x.strip()]
    ctrl_from, ctrl_to = _d(a.control_from), _d(a.control_to)
    days = trading_days(min([ctrl_from, *burn]) - timedelta(days=4), max([ctrl_to, *burn]))
    td_lag = dv.make_td_lag(_is_td)
    with db_session() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        res = dv.replay_days(conn, days, tables=a.table, td_lag=td_lag)
        conn.rollback()

    keys: dict[date, dict[str, dv.Finding]] = {d: {f.key: f for f in fs} for d, fs in res.items()}
    out: dict[str, object] = {"days": {}}
    prev: date | None = None
    ctrl_new_counts: list[int] = []
    for d in days:
        cur = keys[d]
        new = {k: f for k, f in cur.items() if prev is None or k not in keys.get(prev, {})}
        is_burn = d in burn
        is_ctrl = ctrl_from <= d <= ctrl_to and not is_burn
        tag = "BURN" if is_burn else ("ctrl" if is_ctrl else "warm")
        hit_sw = [
            k
            for k in new
            if k.startswith("L1:sw_industry_daily.close")
            or k.startswith("L2:sw_industry_daily.close")
        ]
        print(
            f"\n{d} [{tag}] 全部越线 {len(cur)} · 新增 {len(new)} · 红 {sum(1 for f in new.values() if f.severity == 'red')}"
        )
        if is_burn:
            print(f"   sw_industry_daily.close 抓到:{'是 ' + str(hit_sw) if hit_sw else '否'}")
        for k, f in sorted(new.items()):
            print(f"   [{f.severity}] {k} · {dv._detail_text(f)}")
        if is_ctrl:
            ctrl_new_counts.append(len(new))
        out["days"][d.isoformat()] = {  # type: ignore[index]
            "tag": tag,
            "all": len(cur),
            "new": sorted(new),
            "sw_close_hit": bool(hit_sw),
        }
        prev = d
    if ctrl_new_counts:
        mean = sum(ctrl_new_counts) / len(ctrl_new_counts)
        print(
            f"\n控制日新增项:逐日 {ctrl_new_counts} · 均 {mean:.2f} 条 / 天 · 最多 {max(ctrl_new_counts)}"
        )
        out["control_mean_new"] = mean
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def _is_td(d: date) -> bool:
    from src.calendar import trade_calendar as tc

    try:
        if not tc._CALENDAR_IN_MEMORY:
            tc.load_calendar_into_memory([d.year, d.year - 1])
        return bool(tc.is_trading_day(d))
    except Exception:  # noqa: BLE001
        return d.weekday() < 5


if __name__ == "__main__":
    sys.exit(main())
