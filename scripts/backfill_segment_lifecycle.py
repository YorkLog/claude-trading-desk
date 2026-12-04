"""环节双轴生命周期 · 历史回补(DEC-289 W5 · 2026-10-16)

## 它补什么

`direction_segment_lifecycle_daily`(迁移 0308)上线首夜只有当天一行;周会念「显示态分布 + 下一 5 日分层」、
渲染块看「连续第 N 日同一迁移句」都要前几周的行。本脚本按交易日逐日调 job 同一个纯函数
(`segment_lifecycle_job.compute_segment_lifecycle` → `persist`),幂等 UPSERT。

🔑 **首夜两日确认不靠它**:纯函数每次回看 `STATE_LOOKBACK_TD` 个交易日重算原始态再走状态机,不读昨天的行 ⇒
没有回补也能当夜给出确认态。回补只为**历史读数**。

## 口径(如实)

- 成员名单 = **今天**的方向图(`active_directions` 不存时点版本)· 同花顺概念成分也是现在的 ⇒ 回补行有幸存者偏差,
  `inputs_presence` 不另标(全部回补行同一口径),周会读回补段时以本句为准。
- 行情 / 涨停池 / 资金流按当日真值(point-in-time)。

## 用法(🔴 生产回补命令交总控部署后跑 · 子代理只在生产跑 `--dry-run`)

    uv run python scripts/backfill_segment_lifecycle.py --days 20 --dry-run              # 只读 · 印每日显示态分布
    uv run python scripts/backfill_segment_lifecycle.py --days 20                        # 落库(幂等)
    uv run python scripts/backfill_segment_lifecycle.py --days 5 --end 2026-10-15 --dry-run --show ai_compute_chain
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse  # noqa: E402
from collections import Counter  # noqa: E402
from datetime import date  # noqa: E402
from typing import Any  # noqa: E402

from src.analytics.segment_lifecycle import migration_sentence, segment_line  # noqa: E402
from src.core.time_utils import today_cn  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.segment_lifecycle_job import (  # noqa: E402
    TABLE,
    _rows,
    _table_exists,
    compute_segment_lifecycle,
    persist,
)

_SQL_DAYS = (
    "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s "
    "ORDER BY trade_date DESC LIMIT %(n)s"
)


def trading_days(end: date, n: int) -> list[date]:
    with db_session() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        out = sorted(r["trade_date"] for r in _rows(conn, _SQL_DAYS, {"d": end, "n": n}))
        conn.rollback()
    return out


def run_day(d: date, *, dry_run: bool, show: set[str]) -> dict[str, Any]:
    """一天:算 → (非 dry-run)落库 · 返摘要."""
    with db_session() as conn:
        if dry_run:
            conn.execute("SET TRANSACTION READ ONLY")
        elif not _table_exists(conn):
            return {"as_of": str(d), "error": f"{TABLE} 未建(迁移 0308 未跑)"}
        res = compute_segment_lifecycle(conn, d)
        if res.get("status") != "ok":
            conn.rollback()
            return {"as_of": str(d), **{k: v for k, v in res.items() if k != "rows"}}
        rows = res["rows"]
        if dry_run:
            conn.rollback()
            w: dict[str, Any] = {"written": 0, "dry_run": True}
        else:
            w = persist(conn, d, rows)
            conn.commit()
    if show:
        by: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            if r["direction_key"] in show:
                by.setdefault(r["direction_key"], []).append(r)
        for k, rs in by.items():
            print(f"  ▸ {k}:{migration_sentence(rs)}")
            for r in sorted(rs, key=lambda x: x.get("rank_5d") or 99):
                print("    " + segment_line(r))
    return {
        "as_of": str(d),
        "rows": len(rows),
        "display": dict(Counter(r["display_state"] for r in rows).most_common()),
        "pending": sum(1 for r in rows if r.get("state_pending")),
        "limit_day": res.get("limit_day"),
        "flow_codes_d0": res.get("flow_codes_d0"),
        **w,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"{TABLE} 历史回补(逐交易日 · 幂等)")
    ap.add_argument("--days", type=int, required=True, help="回补最近 N 个交易日(含 --end)")
    ap.add_argument("--end", default=None, help="末日 YYYY-MM-DD(缺省今天)")
    ap.add_argument("--dry-run", action="store_true", help="只读事务算一遍不写")
    ap.add_argument("--show", default="", help="逗号分隔的方向键 · 逐环节印行")
    a = ap.parse_args(argv)
    if a.days <= 0:
        ap.error("--days 必须 > 0")
    end = date.fromisoformat(a.end) if a.end else today_cn()
    show = {s for s in a.show.split(",") if s}
    days = trading_days(end, a.days)
    print(
        f"{TABLE} 回补 {days[0] if days else '—'} ~ {days[-1] if days else '—'} · {len(days)} 个交易日 · dry_run={a.dry_run}"
    )
    bad = 0
    for i, d in enumerate(days, start=1):
        s = run_day(d, dry_run=a.dry_run, show=show)
        bad += int(bool(s.get("error")) or bool(s.get("row_errors")))
        print(f"[{i}/{len(days)}] {s}")
    print(f"完成 · 失败 / 有坏行的天数 {bad}")
    return 1 if bad else 0


if __name__ == "__main__":  # pragma: no cover
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    raise SystemExit(main())
