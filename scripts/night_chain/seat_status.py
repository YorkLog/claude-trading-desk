#!/usr/bin/env python
"""研判场每席闭环判定(0-LLM · 只读)—— 主编排「每轮收口刷心跳」时调它,不再每晚现写判据(⑤-2 · 2026-10-13 用户拍板).

为什么要它(10-13 夜实证 · 报告 `docs/audits/INTRADAY-REPORT-2026-10-13.md` ① 场 E1):主编排 00:12 现写的 `hb.sh`
用 `grep -q "SEAT_DONE"` 判完成 —— 任意位置出现即算,把分链文件第 4 行引用昨夜的「(SEAT_DONE 04:08 + STRESS_DONE 04:21 · 已读)」
当成今晚完成,有机硅席开工 1 分钟就被标闭环;心跳计数同病虚高。脚本不进仓库、没测试、每晚可能不同。

判据(单一 · 带反向测试 `tests/unit/test_seat_status.py`):
- 完成标记必须**在行首**:`^SEAT_DONE <ISO 时刻>` / `^STRESS_DONE <ISO 时刻>`(行中引用一律不算)
- 时刻必须 **≥ 庭窗起点**(庭日 18:00 北京)—— 抄来的昨夜行首行也不算
- 每席一行:键 · 文件大小 · `## ` 节数 · SEAT_DONE 时刻 · STRESS_DONE 时刻(没有 = `—`)

用法:
    uv run python scripts/night_chain/seat_status.py --court-day 2026-10-12          # 人读表
    uv run python scripts/night_chain/seat_status.py --court-day 2026-10-12 --json   # 机读
    uv run python scripts/night_chain/seat_status.py --court-day 2026-10-12 --dir <目录>  # 干跑目录
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

BJ = timezone(timedelta(hours=8))
_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = _ROOT / "var" / "cowork_outputs" / "_work"
_MARK = re.compile(
    r"^(SEAT_DONE|STRESS_DONE) (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2})?)"
)
_SKIP_SUFFIX = ("-ckpt.md", "-final.md", "-final.draft.md")


def court_window_start(court_day: date) -> datetime:
    """庭窗起点 = 庭日 18:00 北京(与 `battle_plan.court_window_start` 同口径)."""
    return datetime.combine(court_day, time(18, 0), tzinfo=BJ)


def _ts(raw: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=BJ)


def seat_marks(text: str, since: datetime) -> dict[str, datetime | None]:
    """一份分链文件里**行首**且**不早于庭窗**的完成标记(纯函数 · 取每类最早的一条)."""
    out: dict[str, datetime | None] = {"SEAT_DONE": None, "STRESS_DONE": None}
    for line in text.splitlines():
        m = _MARK.match(line)
        if not m:
            continue
        t = _ts(m.group(2))
        if t is None or t < since:
            continue
        k = m.group(1)
        cur = out[k]
        if cur is None or t < cur:
            out[k] = t
    return out


def seat_rows(court_day: date, work_dir: Path = WORK_DIR) -> list[dict[str, Any]]:
    prefix = f"mainline_review-{court_day:%Y%m%d}-"
    since = court_window_start(court_day)
    rows: list[dict[str, Any]] = []
    for p in sorted(work_dir.glob(f"{prefix}*.md")):
        if p.name.endswith(_SKIP_SUFFIX):
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        marks = seat_marks(text, since)
        rows.append(
            {
                "seat": p.name[len(prefix) : -len(".md")],
                "bytes": p.stat().st_size,
                "sections": sum(1 for ln in text.splitlines() if ln.startswith("## ")),
                "seat_done": marks["SEAT_DONE"].isoformat() if marks["SEAT_DONE"] else None,
                "stress_done": marks["STRESS_DONE"].isoformat() if marks["STRESS_DONE"] else None,
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--court-day", required=True, help="庭日 YYYY-MM-DD")
    ap.add_argument("--dir", default=str(WORK_DIR))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = seat_rows(date.fromisoformat(a.court_day), Path(a.dir))
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    n_seat = sum(1 for r in rows if r["seat_done"])
    n_stress = sum(1 for r in rows if r["stress_done"])
    print(
        f"庭日 {a.court_day} · 席 {len(rows)} · SEAT_DONE {n_seat}/{len(rows)} · STRESS_DONE {n_stress}"
    )
    for r in rows:
        print(
            f"- {r['seat']} · {r['bytes']}B · {r['sections']} 节 · "
            f"SEAT {(r['seat_done'] or '—')[11:19] or '—'} · STRESS {(r['stress_done'] or '—')[11:19] or '—'}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
