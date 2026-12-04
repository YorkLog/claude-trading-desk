#!/usr/bin/env python
"""清 `mcp_tool_probe_log` 里已退役 server 的冻结行(DEC-287 L11 · 2026-10-13 清查:99 行 / 14 个旧 server · checked_at 停在 10-02).

破坏性操作(铁律 46.2 ②)· **默认 dry-run**:先列出要删的是什么(server · 行数 · 最后被探时刻),`--apply` 才删。
判据(两条同时满足才删 · 删除面 = 真看过的那批行):
  ① `server` 不在**现役 server 名单**里(`src.mcp_servers.CANONICAL_BUILDERS` · 探针同一张表 · 读不到就整体拒跑);
  ② `checked_at` 早于 `--older-than-days`(默认 3)天 —— 现役 server 的行哪怕暂时没被探,也不删。
删前整表这批行导出到 `var/backups/mcp_tool_probe_log-pruned-<时刻>.json`(可补回)。

用法:
    uv run python scripts/prune_stale_mcp_probe_rows.py              # dry-run(只看)
    uv run python scripts/prune_stale_mcp_probe_rows.py --apply      # 真删(总控跑 · 生产)
    uv run python scripts/prune_stale_mcp_probe_rows.py --selftest   # 反向自测(判据抓得住冻结行 · 放得过现役行)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def live_servers(builders: Any = None) -> set[str]:
    """现役 server 名(`src.mcp_servers.CANONICAL_BUILDERS` · 探针 `_server_of` 同一张表 · DEC-265)·
    读不到 / 空 ⇒ 抛,脚本拒跑(宁可不删也不按空名单全删)· `builders` 只供自测注入."""
    if builders is None:
        from src.mcp_servers import CANONICAL_BUILDERS

        builders = CANONICAL_BUILDERS

    names = {str(key) for key, _mod, _b in builders}
    if not names:
        raise RuntimeError("CANONICAL_BUILDERS 为空 ⇒ 拒跑")
    return names


def select_stale(
    rows: list[dict[str, Any]], live: set[str], *, now: datetime, older_than_days: int
) -> list[dict[str, Any]]:
    """纯判据:不在现役名单 ∧ 最后被探早于阈值."""
    cut = now - timedelta(days=older_than_days)
    out = []
    for r in rows:
        ts = r.get("checked_at")
        if str(r.get("server")) in live:
            continue
        if ts is None or ts < cut:
            out.append(r)
    return out


def _selftest() -> int:
    now = datetime(2026, 10, 14, 18, 0, tzinfo=UTC)
    rows: list[dict[str, Any]] = [
        {"server": "eia", "tool": "get_eia_natural_gas", "checked_at": now - timedelta(days=12)},
        {
            "server": "china_market",
            "tool": "x",
            "checked_at": now - timedelta(days=12),
        },  # 现役 · 暂没探也不删
        {
            "server": "futures_market",
            "tool": "y",
            "checked_at": now - timedelta(hours=1),
        },  # 旧名但刚被探 · 不删
        {"server": "level2_book", "tool": "z", "checked_at": None},
    ]
    got = select_stale(rows, {"china_market"}, now=now, older_than_days=3)
    ok = [(r["server"], r["tool"]) for r in got] == [
        ("eia", "get_eia_natural_gas"),
        ("level2_book", "z"),
    ]
    # D.12 L2:空名单拒跑走**真函数**(原来是 `if not set(): raise` 自己对自己 · 同义反复)
    empty_live_refused = False
    try:
        live_servers(builders=[])
    except RuntimeError:
        empty_live_refused = True
    # 真名单反核:现役名单非空、且自测里的旧名(eia / level2_book)确实不在里面(否则判据在生产上抓不到它们)
    real = live_servers()
    real_ok = bool(real) and not ({"eia", "level2_book"} & real)
    print(
        f"selftest · 判据抓冻结行 / 放过现役与刚探行:{'PASS' if ok else 'FAIL'} · "
        f"空名单拒跑:{'PASS' if empty_live_refused else 'FAIL'} · "
        f"真名单 {len(real)} 个且不含旧名:{'PASS' if real_ok else 'FAIL'}"
    )
    return 0 if ok and empty_live_refused and real_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--older-than-days", type=int, default=3)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return _selftest()
    from psycopg.rows import dict_row

    from src.db.pool import db_session

    live = live_servers()
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM mcp_tool_probe_log")
        rows = [dict(r) for r in cur.fetchall()]
        stale = select_stale(rows, live, now=datetime.now(UTC), older_than_days=a.older_than_days)
        by: dict[str, list[dict[str, Any]]] = {}
        for r in stale:
            by.setdefault(str(r["server"]), []).append(r)
        print(
            f"现役 server {len(live)} 个 · 表 {len(rows)} 行 · 判为冻结 {len(stale)} 行 / {len(by)} 个 server"
        )
        for srv, rs in sorted(by.items()):
            last = max((str(r.get("checked_at")) for r in rs), default="—")
            print(f"  · {srv}: {len(rs)} 行 · 最后被探 {last[:19]}")
        if not a.apply or not stale:
            print("dry-run(加 --apply 才删)" if stale else "无可删行")
            return 0
        bk = (
            _ROOT
            / "var"
            / "backups"
            / f"mcp_tool_probe_log-pruned-{datetime.now():%Y%m%d%H%M%S}.json"
        )
        bk.parent.mkdir(parents=True, exist_ok=True)
        bk.write_text(
            json.dumps(stale, ensure_ascii=False, default=str, indent=1), encoding="utf-8"
        )
        keys = [(str(r["server"]), str(r["tool"])) for r in stale]
        n = 0
        for srv, tool in keys:
            cur.execute(
                "DELETE FROM mcp_tool_probe_log WHERE server = %s AND tool = %s AND server <> ALL(%s)",
                (srv, tool, sorted(live)),
            )
            n += cur.rowcount or 0
        conn.commit()
        print(f"已删 {n} 行 · 备份 {bk.relative_to(_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
