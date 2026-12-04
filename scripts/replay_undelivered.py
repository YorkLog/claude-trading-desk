"""undelivered dead-letter 重放脚本(DEC-158 D6⑥ · 人工触发 · 红线8 不进 cron)

⚠️ DEC-158 钦定(2026-07-04)· 治(略)

用法(用户/Claude 手动):
    uv run python scripts/replay_undelivered.py                # 预览近 7 天 failed(只读)
    uv run python scripts/replay_undelivered.py --replay       # failed → pending(重试 daemon 10s 内接手)
    uv run python scripts/replay_undelivered.py --replay --days 30

语义:
- 只把 status='failed' 复位为 'pending' + 清零 retry_count(feishu_retry daemon 自动重投)
- 不直接发送(复用既有投递链 · 熔断/节流照走)· 幂等(重复跑无害)
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_CN_TZ = timezone(timedelta(hours=8))


def main() -> int:
    parser = argparse.ArgumentParser(description="undelivered dead-letter 重放(D6⑥)")
    parser.add_argument("--replay", action="store_true", help="真复位 failed→pending(默认只预览)")
    parser.add_argument("--days", type=int, default=7, help="回看天数(默认 7)")
    args = parser.parse_args()

    from src.feishu.client import load_feishu_config  # 生产配置(undelivered_db_path)

    try:
        config = load_feishu_config()
        db_path = Path(config.undelivered_db_path)
    except Exception as e:  # noqa: BLE001
        print(f"[replay] 读配置失败 · {type(e).__name__}: {e}")
        return 1
    if not db_path.exists():
        print(f"[replay] 队列库不存在 · {db_path}(无 dead-letter · 正常)")
        return 0

    since = (datetime.now(_CN_TZ) - timedelta(days=args.days)).isoformat()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, template, urgency, failed_at, last_error "
            "FROM undelivered_messages WHERE status = 'failed' AND failed_at >= ? "
            "ORDER BY failed_at",
            (since,),
        ).fetchall()
        if not rows:
            print(f"[replay] 近 {args.days} 天无 failed dead-letter · 无需重放")
            return 0
        for r in rows:
            print(
                f"  id={r['id']} template={r['template']} urgency={r['urgency']} "
                f"failed_at={r['failed_at']} err={(r['last_error'] or '')[:60]}"
            )
        if not args.replay:
            print(f"[replay] 预览 {len(rows)} 条(--replay 真复位)")
            return 0
        cur = conn.execute(
            "UPDATE undelivered_messages "
            "SET status = 'pending', retry_count = 0, failed_at = NULL, "
            "last_error = last_error || ' [replayed]' "
            "WHERE status = 'failed' AND failed_at >= ?",
            (since,),
        )
        conn.commit()
        print(f"[replay] 已复位 {cur.rowcount} 条 → pending(feishu_retry daemon 10s 内接手)")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
