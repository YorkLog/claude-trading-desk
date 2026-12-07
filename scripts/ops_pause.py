#!/usr/bin/env python
"""人为停机登记 CLI(DEC-204 · 2026-08-30 用户拍板)

关机 / 手动关庭之前跑一句,`cowork_stuck` watchdog 就不会把它当卡死报。

    uv run python scripts/ops_pause.py --hours 14 --reason "用户关机 · 明早开机再跑"
    uv run python scripts/ops_pause.py --task deep_memo_batch --hours 6 --reason "今晚不出深备忘"
    uv run python scripts/ops_pause.py --list

🔴 **不填 `--hours` 不行**:无期暂停 = 永久静默(红线 9)。到期自动失效,不用谁记得取消。
🔴 **暂停本身照常上 18:20 日报** —— 它是该被看见的事实,不是被藏起来的事实。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.ops_pause import ALL_TASKS, active_pauses, declare_pause  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="人为停机登记(watchdog 读它闭嘴 · 不降灵敏度)")
    ap.add_argument("--task", default=ALL_TASKS, help=f"任务名 · 默认 {ALL_TASKS} = 全部")
    ap.add_argument("--hours", type=float, help="暂停多少小时(必填 · 不许无期)")
    ap.add_argument("--reason", help="为什么(≥4 字 · 事后要查得出当时发生了什么)")
    ap.add_argument("--by", default="owner")
    ap.add_argument("--list", action="store_true", help="只看当前生效的暂停")
    a = ap.parse_args()

    if a.list:
        rows = active_pauses()
        if not rows:
            print("当前无生效的人为暂停 ⇒ watchdog 全量在看")
            return 0
        print(f"当前生效 {len(rows)} 条:")
        for r in rows:
            print(
                f"  {r['task_name']:<24} 到 {r['paused_until']:%Y-%m-%d %H:%M} "
                f"· {r['declared_by']} · {r['reason']}"
            )
        return 0

    if a.hours is None or not a.reason:
        ap.error("--hours 与 --reason 必填(无期暂停 = 永久静默 · 无理由 = 事后查不出)")
    row = declare_pause(task_name=a.task, hours=a.hours, reason=a.reason, declared_by=a.by)
    print(
        f"✅ 已登记:{row['task_name']} 暂停到 {row['paused_until']:%Y-%m-%d %H:%M}"
        f" · 理由「{row['reason']}」\n"
        f"   watchdog 期间不报它;到期自动失效,**不需要记得取消**。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
