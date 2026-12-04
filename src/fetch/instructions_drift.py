"""定时任务 stub 漂移对账(第 9 层载体 · 每日 16:40)—— Code Layer1 stub ↔ git 镜像 `backups/layer1_stubs/`.

## 现在核什么

LLM 定时任务的 prompt 文件 = `~/.claude/scheduled-tasks/<task>/SKILL.md`(Claude Code Desktop 本地定时任务 · DEC-258),
它是 LLM 真读的第一份文本;git 镜像 `backups/layer1_stubs/<task>/SKILL.md` 是它的版本记录(铁律 40.1:改 prompt 文件 ⇒
`scripts/sync_layer1_stubs.py --snapshot` 同步 commit)。两边不一致 ⇒ 飞书 `instructions_drift` 卡(1 天节流 · 走日报)。
唯一判据 = `scripts/sync_layer1_stubs.check`(单一读口,本模块不另写一份比较逻辑)。

## 撤了什么(2026-10-29 · AUDIT-2026-10-29 A12)

原 Cowork 分支(2026-07-05 DEC-159 方案 B 起):每日对账 Cowork `spaces.json` 各 space 的 `instructions` 与
`cowork-projects-source/<project>/INSTRUCTIONS.md`,外加 folder-pin 本地执行锚检查(DEC-163 批 0)与连续 fail-open 告警
(DEC-161 A2)。**Cowork 已于 2026-10-06 从本机移除、无回滚窗**,而 `spaces.json` 停在 10-03 —— 这个分支每天对一份死文件
报绿(恒绿 = 对象已死的形状 · 铁律 43.3),`folder_pin_missing` / `cowork_failopen` 两类告警 30 天 0 次。整支删除,连带
`alert_folder_pin_missing` / `alert_cowork_watchdog_failopen` / `funnel_jobs._record_cowork_failopen` 与 `rule_budget` 的
UI 副本两列(`instructions_ui_chars` / `instructions_drift` · 只对停用任务有值)。原文在 git 历史。

只读 · 零副作用。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


def _check_code_stubs() -> tuple[bool, list[str]]:
    """Code Layer1 stub ↔ git 镜像(`scripts/sync_layer1_stubs.check` · 只读)· 脚本不可导入 ⇒ (True, [warn])(不冤枉)."""
    try:
        from scripts.sync_layer1_stubs import check
    except Exception as e:  # noqa: BLE001 · 脚本不可导入 = 本轮核不了,不冤枉成漂移
        return True, [f"[warn] sync_layer1_stubs 不可用 · {type(e).__name__}: {e!s:.100}"]
    return check()


@scheduled_job(
    trigger="cron",
    operation="instructions_drift_check",
    trading_day_only=False,  # 漂移与交易日无关 · 每日对账
    hour=16,
    minute=40,
)
def job_instructions_drift_check() -> dict[str, Any]:
    """每日 16:40 · Code Layer1 stub ↔ git 镜像对账 · 漂移推卡."""
    stub_ok, stub_msgs = _check_code_stubs()
    if stub_ok:
        logger.info("instructions_drift · Code Layer1 stub 与 git 镜像一致")
        return {"status": "stub_ok", "stub": stub_msgs[:10]}
    logger.warning(
        "instructions_drift · Code Layer1 stub 与 git 镜像漂移:" + " | ".join(stub_msgs[:6])
    )
    try:
        from src.feishu.alerts import alert_instructions_drift

        rows: list[dict[str, object]] = []
        for m in stub_msgs:
            if m.startswith("[FAIL]") and len(rows) < 10:
                rows.append({"space": f"Code stub {m[7:60]}", "project": "backups/layer1_stubs"})
        alert_instructions_drift(rows)
    except Exception as e:  # noqa: BLE001 · 告警失败不阻塞(log 已留痕)
        logger.error(f"instructions_drift · stub 漂移告警失败:{type(e).__name__}: {e!s:.120}")
    return {"status": "stub_drift", "stub": stub_msgs[:10]}


__all__ = ["job_instructions_drift_check"]
