"""存量相似日重算(设计稿 2026-11-01 A14)· 默认只看不写

uv run python scripts/recompute_regime_analogies.py --since 2026-05-18          # 看会变多少
uv run python scripts/recompute_regime_analogies.py --since 2026-05-18 --apply  # 写
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.fetch.intel_jobs import recompute_analogies  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--since", required=True, type=dt.date.fromisoformat)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    print(recompute_analogies(a.since, dry_run=not a.apply))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
