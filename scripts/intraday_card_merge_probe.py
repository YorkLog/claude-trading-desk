"""盘中 5 分钟事实卡合并回放探针(DEC-245 D8.1 · 2026-09-26)

问题:PLAN §2.B D8 验收「每日盘中事实卡 ≤50 张」—— 合并前先量「合并后每日几张」,
     线是不是能为假、超线时是四段都在变还是某一段独大,决定要不要重议线(交接件 ③)。

做法:读 `alert_history`(`delivery_status='sent'`),把四族 5 分钟卡按**北京时刻 5 分钟槽**
     (floor 到 5 分)归并 —— 同一槽里不论几族有新事件,合并后只有一张卡;
     再把「其余卡」(执行链 / 终稿 / 运维)按日计数,给出合并前后每日总数。

四族识别(与写方 alert_key 同源 · 事件哨兵此前走裸 `send_card` 落 `card:A:📡 盘中事件哨兵` 通用键):
  limit_watch:<d>:<HHMM>  ·  volume_surge:<d>:<HHMM>  ·  anomaly_intraday:<d>[:<fp>]  ·  card:A:📡 盘中事件哨兵 …

只读 · 不推卡 · 不写库。n 只有几天时只读方向(铁律 40.3)。

用法:
    uv run python scripts/intraday_card_merge_probe.py --from 2026-09-21 --to 2026-09-24
    uv run python scripts/intraday_card_merge_probe.py --from 2026-09-21 --to 2026-09-24 --line 50
"""

from __future__ import annotations

import argparse
import datetime as _dt
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FAMILIES: tuple[str, ...] = ("limit_watch", "volume_surge", "anomaly_intraday", "event_sentinel")

_SQL = """
SELECT (created_at AT TIME ZONE 'Asia/Shanghai') AS ts, alert_key, title
FROM alert_history
WHERE delivery_status = 'sent'
  AND (created_at AT TIME ZONE 'Asia/Shanghai')::date BETWEEN %(d0)s AND %(d1)s
ORDER BY created_at
"""


def family_of(alert_key: str, title: str) -> str | None:
    """alert_key / title → 四族之一;不是四族返 None(其余卡)."""
    if alert_key.startswith("limit_watch:"):
        return "limit_watch"
    if alert_key.startswith("volume_surge:"):
        return "volume_surge"
    if alert_key.startswith("anomaly_intraday:"):
        return "anomaly_intraday"
    if alert_key.startswith("intraday_fact:"):  # 合并后的键(上线后回放同一把尺)
        return "merged"
    if "盘中事件哨兵" in (title or "") or "盘中事件哨兵" in alert_key:
        return "event_sentinel"
    return None


def slot_of(ts: _dt.datetime) -> str:
    """北京时刻 → 5 分钟槽标签 HH:MM(floor)."""
    m = (ts.minute // 5) * 5
    return f"{ts.hour:02d}:{m:02d}"


def replay(rows: list[dict[str, Any]]) -> dict[_dt.date, dict[str, Any]]:
    """按日归并:返 {date: {raw: Counter(family), slots: {slot: set(families)}, others: int}}."""
    out: dict[_dt.date, dict[str, Any]] = defaultdict(
        lambda: {"raw": Counter(), "slots": defaultdict(set), "others": 0}
    )
    for r in rows:
        ts: _dt.datetime = r["ts"]
        fam = family_of(str(r["alert_key"]), str(r.get("title") or ""))
        day = out[ts.date()]
        if fam is None:
            day["others"] += 1
            continue
        day["raw"][fam] += 1
        day["slots"][slot_of(ts)].add(fam)
    return out


def summarize(day: dict[str, Any]) -> dict[str, Any]:
    slots = day["slots"]
    merged = len(slots)
    multiplicity = Counter(len(v) for v in slots.values())
    raw_total = sum(day["raw"].values())
    return {
        "raw_by_family": dict(day["raw"]),
        "raw_total": raw_total,
        "merged": merged,
        "saved": raw_total - merged,
        "slots_by_multiplicity": dict(sorted(multiplicity.items())),
        "others": day["others"],
        "day_total_before": raw_total + day["others"],
        "day_total_after": merged + day["others"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="d0", required=True)
    ap.add_argument("--to", dest="d1", required=True)
    ap.add_argument("--line", type=int, default=50, help="验收线(PLAN D8 · 每日盘中事实卡 ≤N)")
    args = ap.parse_args()
    d0, d1 = _dt.date.fromisoformat(args.d0), _dt.date.fromisoformat(args.d1)

    from src.db.pool import db_session

    with db_session() as conn:
        rows = [dict(r) for r in conn.execute(_SQL, {"d0": d0, "d1": d1}).fetchall()]
    by_day = replay(rows)
    print(f"# 盘中事实卡合并回放 · {d0} ~ {d1} · 线 ≤{args.line} · n_days={len(by_day)}")
    print(
        "| 日 | 四族原始(涨停池/放量/异动/哨兵) | 原始合计 | 合并后 | 省 | 槽内族数分布 | 其余卡 | 日总(前→后) | 过线 |"
    )
    print("|---|---|---|---|---|---|---|---|---|")
    worst = 0
    for d in sorted(by_day):
        s = summarize(by_day[d])
        f = s["raw_by_family"]
        fams = "/".join(
            str(f.get(k, 0))
            for k in ("limit_watch", "volume_surge", "anomaly_intraday", "event_sentinel")
        )
        ok = "✅" if s["merged"] <= args.line else "❌"
        worst = max(worst, s["merged"])
        print(
            f"| {d} | {fams} | {s['raw_total']} | **{s['merged']}** | {s['saved']} | "
            f"{s['slots_by_multiplicity']} | {s['others']} | {s['day_total_before']}→{s['day_total_after']} | {ok} |"
        )
    print()
    print(
        f"最坏日合并后 {worst} 张 · 线 {args.line} · {'过' if worst <= args.line else '不过(交接件 ③:四段都在变则线要重议,不砍段)'}"
    )
    # 槽的理论上限:09:00~14:55 每 5 分钟 = 72 槽;四族各自窗口不同,合并卡上限由「任一族有新事件的槽数」决定
    print(
        "理论上限 = 72 槽/日(09:00~14:55 · 含午休 · 事件哨兵午休照跑)· 合并卡由新事件驱动,无新事件的槽不产卡"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
