"""作战台执行官「座位」读数 —— 读指令账 / 裁定账,不读产物(DEC-287 G-3 · 2026-10-13 用户拍板).

⚠️ DEC-287 G-3 钦定 · 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-287-*.md §1 G-3
病(M2 族 ≥11 例):两槽 / 窄口时代写的卡用「产物在不在」判「会话在不在」—— 14:48 卡三头行「尾盘预案(14:00)未产」
在执行官在场时误报(10-13 F9)· 补丁「ckpt 心跳 20 分钟内」仍是产物代理,而 C′-4 要删 ckpt / 心跳那套规则。
治:执行官在不在场,只看它**留下的账**:

- `desk_directives`(指令账 · 本人下的指令 · `task_id` = 场次);
- `desk_arrival_pending`(到价裁定账 · `verdict_by` = 场次 · `status='timeout_pushed'` ∧ 不是看窗到期 = 90 秒内没裁 · 2026-11-16 起看窗到期不算缺席)。

🔑 **没有账 ≠ 缺席**:执行官今天可能就是没遇到价、没话说 —— 那一行如实印「无指令 · 无到价」,**不拉警报**;
唯一的缺席**事实**是「到价了、90 秒没裁」(timeout_pushed),那一条才标 ⚠。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from src.core.arrival_router import WATCH_EXPIRED_SQL as _WATCH_EXPIRED
from src.core.logging import get_logger

logger = get_logger("fetch")

#: 场次 → 定时任务名(`desk_directives.task_id` / `desk_arrival_pending.verdict_by` 的写法)
SESSIONS: dict[str, str] = {"am": "endgame_plan_am", "pm": "endgame_plan"}

#: 🔴 2026-11-16 R3②(#1216):「看窗到期」不是缺席(执行官窗内裁过「看」· 11-13 #62 被算成「90 秒内未裁」)⇒ 不计进 timeouts
_SQL = f"""
SELECT
  (SELECT count(*) FROM desk_directives WHERE trade_date = %(d)s AND task_id = %(t)s) AS directives,
  (SELECT count(*) FROM desk_directives WHERE trade_date = %(d)s AND task_id = %(t)s
      AND user_response = 'vetoed') AS vetoed,
  (SELECT count(*) FROM desk_arrival_pending WHERE trade_date = %(d)s AND verdict_by = %(t)s) AS verdicts,
  (SELECT count(*) FROM desk_arrival_pending WHERE trade_date = %(d)s AND status = 'timeout_pushed'
      AND NOT {_WATCH_EXPIRED}
      AND (fired_at AT TIME ZONE 'Asia/Shanghai')::time >= %(t0)s::time
      AND (fired_at AT TIME ZONE 'Asia/Shanghai')::time < %(t1)s::time) AS timeouts,
  (SELECT count(*) FROM desk_arrival_pending WHERE trade_date = %(d)s AND status = 'awaiting_ai'
      AND (fired_at AT TIME ZONE 'Asia/Shanghai')::time >= %(t0)s::time
      AND (fired_at AT TIME ZONE 'Asia/Shanghai')::time < %(t1)s::time) AS awaiting
"""

#: 场次的到价时段(北京 · 超时直推 / 待裁按到价时刻归场 —— 没裁的那一行 verdict_by 是空的 · D.12 L6 待裁同按场次)
_WINDOWS: dict[str, tuple[str, str]] = {"am": ("09:15", "11:31"), "pm": ("11:31", "15:10")}


def seat_readings(conn: Any, d: date, session: str) -> dict[str, Any] | None:
    """一场执行官的账面读数 · 读失败 ⇒ None(调用方如实印「没读成」,不当缺席)."""
    task = SESSIONS[session]
    t0, t1 = _WINDOWS[session]
    try:
        row = conn.execute(_SQL, {"d": d, "t": task, "t0": t0, "t1": t1}).fetchone()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_seat · {session} 账读取失败 · {type(e).__name__}: {e!s:.120}")
        return None
    if row is None:
        return None
    keys = ("directives", "vetoed", "verdicts", "timeouts", "awaiting")
    vals = [row[k] for k in keys] if isinstance(row, dict) else list(row)
    return {k: int(v or 0) for k, v in zip(keys, vals, strict=True)} | {"session": session}


def seat_line(r: dict[str, Any] | None, label: str) -> tuple[str, bool]:
    """卡面一行 + 是否带缺席事实(纯函数).

    返 (行, warn):warn = 有「到价 90 秒未裁」事实。没有账 ≠ 缺席(不 warn)。
    """
    if r is None:
        return f"· {label}执行官账本轮没读成(不等于缺席 · 以面板为准)", False
    parts = [f"指令 {r['directives']}" + (f"(你否 {r['vetoed']})" if r.get("vetoed") else "")]
    parts.append(f"到价裁定 {r['verdicts']}")
    if r.get("awaiting"):
        parts.append(f"待裁 {r['awaiting']}")
    if r.get("timeouts"):
        return (
            f"⚠ {label}执行官:{' · '.join(parts)} · **到价 {r['timeouts']} 次 90 秒内未裁(买入腿未成交 · 卖出腿机器照腿代卖 · 看指令账)**",
            True,
        )
    if not r["directives"] and not r["verdicts"]:
        return f"· {label}执行官今日无指令 · 无到价裁定(没有缺席证据 · 也没有动作)", False
    return f"· {label}执行官:{' · '.join(parts)}", False


__all__ = ["SESSIONS", "seat_line", "seat_readings"]
