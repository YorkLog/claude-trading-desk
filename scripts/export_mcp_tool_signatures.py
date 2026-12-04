"""导出全部 MCP server 工具真实签名清单(spec 审计 ground truth · DEC-127 2026-06-11).

起因:industry_chain_research SKILL.md 写了不存在的 `query_industry_flow(days_back=20)`
(真实签名 period 枚举)· LLM 真跑时静默替换 · spec 漂移无人发现。
本脚本把 149+ 工具的 `名字(参数签名)` 导出成一个对照文件 · 供:
- Claude 审计 cowork-projects-source/ spec 里的工具调用写法(grep 对照)
- 任何 spec 改动前核真实签名(铁律 12 同源精神 · 不凭印象写参数)

用法:uv run python scripts/export_mcp_tool_signatures.py
输出:var/mcp_tool_signatures_ground_truth.txt(生成物 · 不进 git · 随用随刷)
"""

from __future__ import annotations

import contextlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "mcp_servers"
OUT = ROOT / "var" / "mcp_tool_signatures_ground_truth.txt"

# @server.tool(name="x" ...) 后跟 def handler(params) -> 的真实函数签名
_TOOL_RE = re.compile(
    r'@server\.tool\(\s*name="(?P<name>[^"]+)".*?def\s+\w+\(\s*(?P<params>.*?)\)\s*->',
    re.DOTALL,
)


def main() -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    lines: list[str] = []
    total = 0
    for f in sorted(SRC.glob("*.py")):
        text = f.read_text(encoding="utf-8", errors="replace")
        hits = list(_TOOL_RE.finditer(text))
        if not hits:
            continue
        lines.append(f"## {f.name}")
        for m in hits:
            params = " ".join(m.group("params").split())
            lines.append(f"- {m.group('name')}({params})")
            total += 1
        lines.append("")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} · {total} tools")
    return 0


if __name__ == "__main__":
    sys.exit(main())
