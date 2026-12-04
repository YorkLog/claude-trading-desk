"""影子做T 两本账 · 周度 0-LLM 产物(`pending_work #864` · 2026-10-12)

## 病

`scripts/review_shadow_t.py`(DEC-218 追加拍板 ⑩-3 / ⑩-4 · 机器账 vs 人账 · 以回合为单位)是**手跑脚本**,scheduler 无注册
⇒ 周会 spec §3「影子做T 两本账 + 执行差(⑩)」读「最新产物」时只能引 10-07 手跑那一份(10-11 周会实证:本周无新产物,
持仓日 51/60 延期结论停在上周)。判据写在脚本文件头(事前写死),本 job 只负责**按周把它跑出来**,不改判据、不下结论。

## 做什么

每周日 18:40(北京 · 周会 19:30 前 · 排在 18:00 `council_vs_research` / 18:50 `mainline_entry_score` 之间)跑一次
`review_shadow_t.run(days=20, end=今天)`,产物落周会 spec 读的那个位置 `var/outputs/shadow_t_review-latest.md`
(与手跑默认同址 · 与 entry_band / skill_scorecard / night_chain_week 同一范式;`var/cowork_outputs/` 根一层会被飞书推送器扫走推卡)。🔴 2026-11-02 改址:原落 `docs/audits/`,而那是 `.claude/rules/development.md` / `audit.md` 的 paths ⇒
周会每读一次就把两份开发规则整份注入投资会话(`#1085` / `#1086` · 11-01 子代理实证)。

🔴 红线 8:纯 0-LLM 本地 job · 只读 PG + 写一份 markdown · 不推卡、不写表、不产判断。
失败 ⇒ 返回带 `error` 的 dict(registry 软失败约定 · 进 18:20 运维日报),不抛(不让周日这班把别的 job 拖下水)。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("audit")

ROOT = Path(__file__).resolve().parents[2]

#: 回看交易日数(与脚本手跑默认同值 · ⑩-3 「20 个交易日回看」)
WINDOW_TD = 20


def shadow_t_review_out_path(root: Path, day: Any) -> Path:
    """产物路径 = 周会 spec §3 读的「最新产物」位置(与手跑同址 · 纯函数 · 不在任何开发规则的 paths 里)."""
    del day  # 每周覆盖一份 latest(日期印在正文 `end`)
    return root / "var" / "outputs" / "shadow_t_review-latest.md"


def run_shadow_t_review(*, root: Path = ROOT, days: int = WINDOW_TD) -> dict[str, Any]:
    """跑一次两本账 · 返回小回执(信号数 / 持仓日 / 产物路径)."""
    from scripts.review_shadow_t import run as _run  # type: ignore[import-not-found]

    day = today_cn()
    out = shadow_t_review_out_path(root, day)
    data = _run(days, day, out)
    return {
        "date": day.isoformat(),
        "out": str(out.relative_to(root)) if out.is_relative_to(root) else str(out),
        "signals": len(data.get("sigs") or []),
        "holding_days": int(data.get("holding_days") or 0),
    }


@scheduled_job(
    trigger="cron",
    operation="shadow_t_review",
    trading_day_only=False,
    day_of_week="sun",
    hour=18,
    minute=40,
    misfire_grace_time=3600,
)
def job_shadow_t_review() -> dict[str, Any]:
    """周日 18:40 · 影子做T 两本账周度产物(#864 · 周会 19:30 前 · 0-LLM)."""
    try:
        res = run_shadow_t_review()
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警(不抛)
        logger.error(f"shadow_t_review · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}
    logger.info(f"shadow_t_review · {res}")
    return res


__all__ = [
    "WINDOW_TD",
    "job_shadow_t_review",
    "run_shadow_t_review",
    "shadow_t_review_out_path",
]
