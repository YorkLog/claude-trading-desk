"""audit_26_mcp_tools.py · 月度 MCP 工具真调回归审计(2026-07-19 修复批3 重立)

历史:原 26 工具全量 akshare 直调审计脚本 2026-06-03 归档
(scripts/archive/2026-06-03-northstar-c3/audit_26_mcp_tools.py · 保留可参)。
本版为月度回归断言精简版 · 走 build_china_market_server().call_tool 真链路
(经 _announce_ak_call/wrap_data_source_error 全栈 · 非裸 akshare 直调):

断言 1 · search_announcement days 回溯(P2-12 验证门):
    XXXXXX days=60 必须 ≥1 行,且最老 publish_date 早于 7 天前——
    防「只查当天」语义回归(2026-05-03~07-19 旧版 days 形同虚设 · verify_v8 P2-12)。

断言 2 · 熔断连坐回归(MCP-01 验证门):
    3 连调 search_announcement 后 _AKSHARE_BREAKER 必须保持 closed,且紧随的
    get_consensus_eps 必须成功——防「可预期空计入共享熔断器 → 假开路连坐同 server
    其他 akshare 工具」回归(verify_g5 MCP-01 实测击落 get_consensus_eps)。

用法:uv run python scripts/audit_26_mcp_tools.py(真调外网 · 月度手跑/审计会话跑)
退出码:0 = 全 PASS · 1 = 有 FAIL(逐条打印)
"""

from __future__ import annotations

import asyncio
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _call(server: Any, name: str, args: dict[str, Any]) -> Any:
    """同步 wrapper · FastMCP call_tool 返回 (content, structured)。

    list 返回值被包成 {'result': [...]} · dict 返回值原样 → 两种形态都接。
    """
    _, structured = asyncio.run(server.call_tool(name, args))
    if isinstance(structured, dict) and "result" in structured:
        return structured["result"]
    return structured


def main() -> int:
    from src.core.time_utils import today_cn
    from src.mcp_servers._helpers import _AKSHARE_BREAKER
    from src.mcp_servers.china_market import build_china_market_server

    server = build_china_market_server(register_traders=False)
    failures: list[str] = []
    today = today_cn()

    # ---------- 断言 1 · search_announcement days 回溯 ----------
    print("[1/2] search_announcement days 回溯断言(601857 · days=60)...")
    try:
        rows = _call(server, "search_announcement", {"code": "601857", "keyword": "", "days": 60})
        print(f"      返回 {len(rows)} 行")
        if not rows:
            failures.append("断言1 FAIL:601857 days=60 返 0 行(60 天窗中石油必有公告)")
        else:
            oldest = min(r["publish_date"] for r in rows)
            week_ago = (today - timedelta(days=7)).isoformat()
            print(f"      最老 publish_date={oldest}(阈值 < {week_ago})")
            if oldest >= week_ago:
                failures.append(
                    f"断言1 FAIL:最老公告 {oldest} 不早于 7 天前 · 疑「只查当天」语义回归(P2-12)"
                )
    except Exception as e:  # noqa: BLE001 · 审计脚本 · 失败登记不崩
        failures.append(f"断言1 FAIL:search_announcement 抛错 {type(e).__name__}: {e}")

    # ---------- 断言 2 · 熔断连坐回归 ----------
    print("[2/2] 熔断连坐回归断言(3 连调 search_announcement → get_consensus_eps)...")
    for code in ("601857", "600519", "688008"):
        try:
            r = _call(server, "search_announcement", {"code": code, "keyword": "", "days": 30})
            print(f"      search_announcement({code}) → {len(r)} 行")
        except Exception as e:  # noqa: BLE001 · 单调失败不判死(关注熔断状态)
            print(f"      search_announcement({code}) 失败(登记不判死): {type(e).__name__}: {e}")
    state = _AKSHARE_BREAKER.state
    print(f"      _AKSHARE_BREAKER state={state} failures={_AKSHARE_BREAKER.failure_count}")
    if state != "closed":
        failures.append(f"断言2 FAIL:akshare_http breaker state={state}(≠closed · MCP-01 连坐回归)")
    try:
        eps = _call(server, "get_consensus_eps", {"code": "600519"})
        years = eps.get("years") if isinstance(eps, dict) else None
        print(f"      get_consensus_eps(600519) → years={len(years) if years else 0}")
        if not years:
            failures.append("断言2 FAIL:get_consensus_eps 返回空 years(数据面待查)")
    except Exception as e:  # noqa: BLE001
        failures.append(f"断言2 FAIL:get_consensus_eps 失败(熔断连坐?) {type(e).__name__}: {e}")

    print()
    if failures:
        for f in failures:
            print(f"[FAIL] {f}")  # ASCII 前缀 · Windows GBK 控制台不吃 emoji
        return 1
    print("[PASS] 全部断言通过(days 回溯 + 熔断不连坐)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
