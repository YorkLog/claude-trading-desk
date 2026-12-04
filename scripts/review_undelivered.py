"""未送达队列「复核」口(2026-11-16 · 台账新发现:P0「手机档卡没送到」连推 6 天)

## 它守的对象

`data/undelivered.db` 的 `undelivered_messages`:飞书卡重试耗尽(`failed`)后留在队列里的行。18:20 日报【未送达队列】与 P0 卡
`p0_now:undelivered` 按 `reviewed_at IS NULL` 数「未复核」—— **复核 = 有人读过原文,确认内容没丢、事实面已被别处覆盖,
再把这一行标上 `reviewed_at` + `review_note`**(08-15 / 09-23 两次逐条核实就是这么标的)。

此前这一步没有任何入口:P0 卡正文只写「看飞书 / 网络 / 凭据」,标记靠手写 SQLite UPDATE ⇒ 11-09 那张「关键窗内重启」
提示卡(#46 · 重试 15 次耗尽 · 当时本机 DNS 断了约 9 分钟)没人复核,P0 每个交易日照推。

## 用法(人工 / Code 会话手动 · 不进 cron)

    uv run python scripts/review_undelivered.py --list                       # 列出非 delivered 的行(只读 · 标出哪些未复核)
    uv run python scripts/review_undelivered.py --mark 46 --note "核实结论…"   # 预演(默认不写)
    uv run python scripts/review_undelivered.py --mark 46 --note "核实结论…" --apply

写入口的闸:行存在 · 状态是 failed(重试耗尽;pending 还在重试 ⇒ 拒 · 标早了 P0 会在最后几次重试前就停)· 还没复核过 · 结论 ≥ 20 字(`len()`)—— 「逐条读过」不能是一个空字。
结论不以日期开头时自动补北京今天(与旧复核口径一致)。`--db` 只给测试 / 特殊环境换库路径。
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
#: 与 `src/fetch/ops_digest.py::UNDELIVERED_DB`(日报 / P0 读的那份)同一路径 · 单测钉一致
DB = ROOT / "data" / "undelivered.db"
NOTE_MIN = 20
_BJ = timezone(timedelta(hours=8))
_DATE_HEAD = re.compile(r"^\s*20\d{2}-\d{2}-\d{2}")


def _title(payload_json: str | None) -> str:
    try:
        return str((json.loads(payload_json or "{}") or {}).get("title") or "")
    except (TypeError, ValueError):
        return ""


def list_rows(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT id, status, template, urgency, alert_key, first_enqueued_at, retry_count, "
        "reviewed_at, review_note, substr(last_error, 1, 90), payload_json "
        "FROM undelivered_messages WHERE status <> 'delivered' ORDER BY id"
    ).fetchall()
    return [
        {
            "id": r[0],
            "status": r[1],
            "template": r[2],
            "urgency": r[3],
            "alert_key": r[4],
            "first_enqueued_at": r[5],
            "retry_count": r[6],
            "reviewed_at": r[7],
            "review_note": r[8],
            "last_error": r[9],
            "title": _title(r[10]),
        }
        for r in rows
    ]


def build_note(note: str, today_bj: str) -> str:
    """结论补日期头(已带日期则原样)."""
    note = note.strip()
    return note if _DATE_HEAD.match(note) else f"{today_bj} {note}"


def mark_reviewed(
    conn: sqlite3.Connection,
    msg_id: int,
    note: str,
    *,
    apply: bool,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """标一行已复核 → (是否真写了, 说明)· 不合规 ⇒ (False, 原因)· 预演 ⇒ (False, 「预演 …」)."""
    n = now or datetime.now(UTC)
    if len(note.strip()) < NOTE_MIN:
        return (
            False,
            f"拒绝:复核结论 {len(note.strip())} 字 < {NOTE_MIN} 字 —— 先读原文,写清核了什么、内容丢没丢",
        )
    row = conn.execute(
        "SELECT status, reviewed_at FROM undelivered_messages WHERE id = ?", (msg_id,)
    ).fetchone()
    if row is None:
        return False, f"拒绝:队列里没有 id={msg_id}"
    if row[0] == "delivered":
        return False, f"拒绝:#{msg_id} 已送达(delivered),不需要复核"
    if row[0] != "failed":
        return (
            False,
            f"拒绝:#{msg_id} 状态是 {row[0]}(还在重试 · 没耗尽),只有重试耗尽的 failed 行才能复核 —— "
            "现在标会让 P0 提醒在最后几次重试之前就停了;等它送达或转 failed 再来",
        )
    if row[1] is not None:
        return False, f"拒绝:#{msg_id} 已在 {row[1]} 复核过"
    full = build_note(note, n.astimezone(_BJ).date().isoformat())
    if not apply:
        return False, f"预演:将把 #{msg_id} 标已复核 · 结论「{full[:60]}…」(加 --apply 才写)"
    cur = conn.execute(
        "UPDATE undelivered_messages SET reviewed_at = ?, review_note = ? "
        "WHERE id = ? AND status = 'failed' AND reviewed_at IS NULL",
        (n.isoformat(), full, msg_id),
    )
    conn.commit()
    return cur.rowcount == 1, f"已标 #{msg_id} 已复核({n.isoformat()})"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="未送达队列复核口(只读列出 / 标已复核)")
    ap.add_argument("--list", action="store_true", help="列出非 delivered 的行(只读)")
    ap.add_argument("--mark", type=int, metavar="ID", help="把这一行标已复核")
    ap.add_argument("--note", default="", help=f"核实结论(≥{NOTE_MIN} 字)")
    ap.add_argument("--apply", action="store_true", help="真写(默认预演)")
    ap.add_argument("--db", type=Path, default=DB, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if not args.list and args.mark is None:
        ap.print_help()
        return 2
    if not args.db.exists():
        print(f"队列库不存在 · {args.db}(无未送达行 · 正常)")
        return 0
    conn = sqlite3.connect(args.db, timeout=10)
    try:
        if args.list:
            rows = list_rows(conn)
            for r in rows:
                flag = "已复核" if r["reviewed_at"] else "🔴未复核"
                print(
                    f"#{r['id']} [{flag}] {r['status']} · {r['template']}/{r['urgency']} · "
                    f"入队 {r['first_enqueued_at']} · 重试 {r['retry_count']} · {r['alert_key'] or '-'}\n"
                    f"    标题:{str(r['title'])[:80]}\n    末次错因:{r['last_error']}"
                )
            print(
                f"共 {len(rows)} 行非 delivered · 未复核 {sum(1 for r in rows if not r['reviewed_at'])} 行"
            )
        if args.mark is not None:
            ok, msg = mark_reviewed(conn, args.mark, args.note, apply=args.apply)
            print(msg)
            if not ok and not msg.startswith("预演"):
                return 2
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
