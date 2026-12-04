#!/usr/bin/env python
"""作战面板存活探针(DEC-283 D6-1 · S3 · 0-LLM)· exit 0 = 面板进程活 · 1 = 死.

用法:
    uv run python scripts/desk/panel_health.py              # 探默认端点 http://127.0.0.1:8765/_stcore/health
    uv run python scripts/desk/panel_health.py --port 8766  # 换端口(自测用)

判据在 `src/desk_panel/health.py::probe`(反向自测 `tests/unit/test_desk_panel.py`)。死了怎么处置见
`docs/SYSTEM_SELF_CHECKS.md`「作战面板存活」行(`pm2 restart china-invest-desk-panel`)。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.desk_panel.health import (  # noqa: E402
    PANEL_HOST,
    PANEL_PM2_NAME,
    PANEL_PORT,
    health_url,
    probe,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="作战面板存活探针")
    ap.add_argument("--host", default=PANEL_HOST)
    ap.add_argument("--port", type=int, default=PANEL_PORT)
    ap.add_argument("--timeout", type=float, default=3.0)
    a = ap.parse_args(argv)
    alive, msg = probe(health_url(a.host, a.port), timeout=a.timeout)
    print(("PANEL_ALIVE " if alive else "PANEL_DOWN ") + msg)
    if not alive:
        print(f"处置:pm2 restart {PANEL_PM2_NAME}(或前台 scripts/desk/start_panel.ps1)")
    return 0 if alive else 1


if __name__ == "__main__":
    sys.exit(main())
