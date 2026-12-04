"""MCP 数据级探针 job · 数据级回归哨兵(DEC-129 §11.4 方案 A)

⚠️ DEC-129 钦定(2026-06-13)· 数据级探针补 1min mcp_health_check 盲区
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-129-mcp-datasource-proxy-resilience-2026-06-13.md §11.4

背景:`mcp_health_check`(1min)只验 server.py 文件存在 + Claude Desktop cfg 注册 ·
**不验数据工具真能拉到数**。2026-06-13「health_ping 全绿但 5 工具拉不动」(搬家换网 ·
MCP server 进程继承代理 env)正是这个盲区。本 job 每日 03:00(R1 漏斗链已退役 · 03:30 现为夜链主干重试槽,本探针不 gate 它)真调
5 个代表性数据工具 · 任一失败经 registry soft-fail(返回 dict 带 `error` 键)→
`alert_job_soft_fail` 飞书告警。alert-only · **不 gate** funnel 链(§11.4 A)。

设计:
- 0 LLM(纯数据探针 · 哲学 3 极简闭环 · 红线 7/8 · task_type=ops 语义)
- 全程 `no_proxy_env()`(国内源摘代理 · DEC-129 治本 · scheduler 进程不保证有 NO_PROXY)
- us/hk 调工具同一取数函数 `ifind_us_daily` / `ifind_hk_daily`(iFinD · DEC-230);cls/quote 经 `_ToolCapture`
  取 `register_dec056_tools` 内嵌真函数(含三源 fallback + 列归一 · 零逻辑复制);option chain
  复用模块函数 `_opt_code_of` + `_tushare_opt_basic`(2026-09-26 起 tushare · DEC-251)
- 每探针 `call_with_timeout` 有界(防单源 hang 拖累 scheduler worker 线程 · 同 DEC-101)
- 单探针失败不抛(各自 try/except)· 汇总后整体经 soft-fail 告警

调度:@scheduled_job cron 每日 03:00 · 由 scripts/scheduler/main.py import 触发注册
CLI:`uv run python -m src.scheduler.mcp_data_probe`(手动真调 · 打印各探针结果)
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.mcp_servers._helpers import call_with_timeout, no_proxy_env
from src.scheduler.registry import scheduled_job

logger = get_logger("mcp")

_PROBE_TIMEOUT_S = 35.0  # > cls 内层 3 源 ×8s=24s 上限 + 缓冲(防外层先于内层 fallback 触顶)
_COMPONENT = "scheduler/mcp_data_probe"


class _ToolCapture:
    """假 FastMCP server · 只捕获 @server.tool 注册的真函数。

    china_market_dec056 的数据工具(get_cls_telegraph / get_realtime_quote_extended)定义在
    `register_dec056_tools(server)` 内部(server-scoped · 非模块级)· 直接 import 不到。传本假
    server 进 register_dec056_tools → 捕获真函数引用 → 探针调真路径(含 DEC-129 三源 fallback
    + 列归一)· 零逻辑复制。register_dec056_tools 仅用 `@server.tool(...)` · 假 server 安全。
    """

    def __init__(self) -> None:
        self.tools: dict[str, Callable[..., Any]] = {}

    def tool(self, *args: Any, **kwargs: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.tools[kwargs.get("name", getattr(fn, "__name__", "?"))] = fn
            return fn

        return deco


def _capture_china_tools() -> dict[str, Callable[..., Any]]:
    """取 china-market 内嵌数据工具真函数(经假 server 捕获)"""
    from src.mcp_servers.china_market_dec056 import register_dec056_tools

    cap = _ToolCapture()
    register_dec056_tools(cap)  # type: ignore[arg-type]
    return cap.tools


def _ok(rows: Any) -> bool:
    """探针成功判据:返回非空 list"""
    return isinstance(rows, list) and len(rows) > 0


def _detail(rows: Any) -> str:
    return f"{len(rows)} rows" if isinstance(rows, list) else f"non-list:{type(rows).__name__}"


def run_probes() -> dict[str, dict[str, Any]]:
    """真调 4 个代表性数据工具(全程摘代理 · 各探针有界 + 独立 try/except · DEC-265 起期权链探针随 server 退役)。

    返回 {probe_name: {"ok": bool, "detail": str}}。
    单探针异常(超时 / 数据源失败)→ ok=False + detail 记异常 · 不拖累其他探针。
    """
    from src.mcp_servers.hk_market import ifind_hk_daily
    from src.mcp_servers.us_market import ifind_us_daily

    today = today_cn()
    hk_start = (today - timedelta(days=20)).isoformat()
    hk_end = today.isoformat()

    china = _capture_china_tools()
    get_cls = china["get_cls_telegraph"]
    get_quote = china["get_realtime_quote_extended"]

    # (name, 0 参 callable) · 顺序固定 · 美股/港股 = 工具同一取数函数(iFinD · DEC-230);cls/quote=真嵌套工具
    # 🔴 DEC-265 批 9(2026-10-03):期权链探针随 options_market server 退役一起删(原 DEC-251 段四 tushare opt_basic 探针);
    #    四个探针各代表一个合并 server 的真取数路径(external-markets 美股 / 港股 · china-market 快讯 / 实时)
    probes: list[tuple[str, Callable[[], Any]]] = [
        ("us_daily", lambda: ifind_us_daily("AAPL", "1mo")),
        ("hk_daily", lambda: ifind_hk_daily("00700", hk_start, hk_end)),
        ("cls", lambda: get_cls(hours=24)),
        ("quote", lambda: get_quote(["000001"])),
    ]

    out: dict[str, dict[str, Any]] = {}
    # 外层统一摘代理(cls/quote 嵌套工具无 per-call no_proxy)
    with no_proxy_env():
        for name, fn in probes:
            try:
                rows = call_with_timeout(
                    fn,
                    timeout_s=_PROBE_TIMEOUT_S,
                    component=_COMPONENT,
                    operation=f"probe_{name}",
                )
                out[name] = {"ok": _ok(rows), "detail": _detail(rows)}
            except Exception as e:  # noqa: BLE001 · 单探针失败不拖累其他 · 汇总后整体告警
                out[name] = {"ok": False, "detail": f"{type(e).__name__}: {str(e)[:100]}"}
    return out


@scheduled_job(
    trigger="cron",
    operation="mcp_data_probe",
    trading_day_only=False,
    hour=3,
    minute=0,
)
def job_mcp_data_probe() -> dict[str, Any]:
    """每日 03:00 · MCP 数据级探针(DEC-129 §11.4 A · 原 funnel 链前置哨兵 · 现只摆读数进日报)

    任一探针失败 → 返回 dict 带 `error` 键 → registry `_detect_soft_fail` 命中 →
    `alert_job_soft_fail` 飞书告警(节流 1h · 每日 1 次无重复淹没风险)。
    """
    results = run_probes()
    failed = {k: v["detail"] for k, v in results.items() if not v["ok"]}
    summary: dict[str, Any] = {
        "total": len(results),
        "failed_count": len(failed),
        "results": results,
    }
    if failed:
        detail = " · ".join(f"{k}[{d}]" for k, d in failed.items())
        logger.error(f"mcp_data_probe · {len(failed)}/{len(results)} 数据工具拉取失败:{detail}")
        # `error` 非空 str → registry._detect_soft_fail 命中 → alert_job_soft_fail 飞书告警
        summary["error"] = f"{len(failed)}/{len(results)} 数据工具拉取失败:{detail}"
    else:
        ok_detail = " · ".join(f"{k}[{v['detail']}]" for k, v in results.items())
        logger.info(f"mcp_data_probe · 全 {len(results)} 数据工具 OK:{ok_detail}")
    return summary


__all__ = ["job_mcp_data_probe", "run_probes"]


if __name__ == "__main__":
    import os
    import sys

    print("MCP_DATA_PROBE_CLI")
    for _name, _r in run_probes().items():
        print(f"  [{'PASS' if _r['ok'] else 'FAIL'}] {_name}: {_r['detail']}")
    sys.stdout.flush()
    # 硬退出:call_with_timeout 探针超时(如 cls 主源)会按 DEC-101 设计遗留非守护 zombie
    # thread · 正常进程退出会 join 卡住。CLI 手动跑场景直接 _exit · daemon 路径不受影响(job
    # 返回即可 · daemon 不退出不 join · zombie 后台自然回收)。
    os._exit(0)
