#!/usr/bin/env python
"""MCP 健康检查 CLI(A-7 阶段 6)· 直接调 src/scheduler/mcp_health_check.run_health_check

用法:
    uv run python scripts/mcp_health_check.py        # 跑一次 + 输出 JSON 报告
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.scheduler.mcp_health_check import run_health_check  # noqa: E402


def main() -> int:
    report = run_health_check()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    has_error = any(
        v["file_ok"] is False or v["claude_cfg_present"] is False for v in report.values()
    )
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
