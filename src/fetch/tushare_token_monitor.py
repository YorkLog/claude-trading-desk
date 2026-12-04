"""tushare token 探针 monitor(DEC-122 批2-3 · 2026-06-10)

仿 ifind_token_monitor(DEC-105 live 探测范式)· tushare 版:
- tushare 已是 20+ 表唯一来源(B4 审计:无任何 token/配额监控 = 单点盲区)
- 每日 08:05 cron · 1 次最轻量真调用(trade_cal 单日 · 不计积分不限频)
- token 死 / 权限不足 → urgent 飞书(1h throttle)· 网络瞬时错不误报

与 iFinD 的差异:tushare token 无过期日概念(长期有效 · 但可被封禁/降级/积分扣光)·
故无"写死过期日早期预警"层 · 只有 live 探测一层。

红线 7/8 安全:纯 Python cron · 0 LLM。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger
from src.feishu.alerts import _safe_send, _should_send
from src.feishu.client import CardPayload
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# tushare 错误消息里的 token/权限类指纹(命中 = token 问题 · 非网络瞬时错)
_TOKEN_ERROR_MARKERS = ("token", "权限", "积分", "用户", "认证", "登录")


def _probe_tushare_live() -> tuple[str, str]:
    """live 探测 tushare token 真有效性 · 返 (status, detail)

    status:'ok' / 'token_dead'(token/权限/积分类错误)/ 'transient'(网络等瞬时错)。
    探测调用 = trade_cal 单日(tushare 最轻接口 · 免积分免限频)。
    monkeypatch 本函数做单测(不打真 HTTP · 对齐 ifind_token_monitor 测试约定)。
    """
    try:
        from src.fetch.tushare_supplement import _ensure_pro

        pro = _ensure_pro()
        df = pro.trade_cal(exchange="SSE", start_date="20260601", end_date="20260601")
        if df is None or not len(df):
            # trade_cal 单日必有 1 行 · 空返回视为异常(保守 transient · 不误报 token 死)
            return "transient", "trade_cal 返回空(非 token 错误指纹 · 视为瞬时)"
        return "ok", ""
    except Exception as e:  # noqa: BLE001 · 按错误指纹分类
        detail = f"{type(e).__name__}: {e!s:.200}"
        if any(m in str(e) for m in _TOKEN_ERROR_MARKERS):
            logger.warning(f"tushare token monitor · live 探测 token 失效:{detail}")
            return "token_dead", detail
        logger.warning(f"tushare token monitor · live 探测瞬时错(不报失效):{detail}")
        return "transient", detail


def _alert_tushare_token_dead(detail: str) -> None:
    """tushare token/权限失效 urgent 告警(1h throttle)"""
    alert_key = "tushare_token_dead_live"
    if not _should_send(alert_key):
        logger.info(f"tushare token monitor · throttled alert_key={alert_key}")
        return
    payload = CardPayload(
        template="D",
        urgency="urgent",
        title="tushare token 失效 · 20+ 表唯一来源断供风险",
        info_lines=[
            f"live 探测失败:{detail[:160]}",
            "影响面:daily_basic / 资金流 / 财务 / 涨停 / 龙虎榜 / 筹码 / 估值分位 等 20+ 表",
            "17:00 + 19:40 两轮 EOD 将全部 fail · 次日凌晨漏斗用 stale 数据",
        ],
        guidance=[
            "1. **查 tushare 账号状态**:https://tushare.pro 登录看积分/权限",
            "2. **若 token 变更**:keyring 更新 `tushare_token`",
            '3. **真测**:`uv run python -c "import tushare as ts; ...trade_cal..."`',
            "4. 修复后 1h throttle 自动消 · 明日 08:05 不再 alert",
        ],
        project_action_block=(
            "⚡ **tushare token 探针**(每日 08:05 · DEC-122 批2-3)\n\n"
            "```powershell\n"
            'uv run python -c "from src.fetch.tushare_token_monitor import _probe_tushare_live; '
            'print(_probe_tushare_live())"\n'
            "```"
        ),
        freshness_grade="realtime",
    )
    _safe_send(payload, alert_key)


def check_tushare_token() -> dict[str, Any]:
    """tushare token 健康检查 · live 探测 1 次 · token_dead → urgent alert

    Returns: {"status": "ok|token_dead|transient", "detail": str}
    """
    status, detail = _probe_tushare_live()
    if status == "token_dead":
        _alert_tushare_token_dead(detail)
    elif status == "ok":
        logger.info("tushare token monitor · live 探测 OK")
    return {"status": status, "detail": detail}


@scheduled_job(
    trigger="cron",
    operation="tushare_token_monitor",
    hour=8,
    minute=5,
)
def job_tushare_token_monitor() -> dict[str, Any]:
    """每日 08:05 cron(ifind 08:00 后错峰)· tushare token live 探针 · 死了 urgent"""
    return check_tushare_token()


__all__ = ["check_tushare_token", "job_tushare_token_monitor"]
