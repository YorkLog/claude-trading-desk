"""买腿成交那一刻的兑现价护栏(2026-10-14用户拍板(略)· DEC-271 G1 延到成交).

DEC-271 G1 只在夜里写单时核「兑现价 > 入场价」;开盘跳空会让成交价越过兑现价 —— 买入即买在卖点之上。
10-14 实证:301010 突破腿 #3124 触发 N · 开盘跳空 N 而兑现价 N;执行官在场放弃了,
若缺席,90 秒后机器会直推「买 301010 @N」执行卡(快核不拦)。

读方:`scheduler.trigger_scan_job`(盘中 / 09:27 竞价扫描的台账腿)· `fetch.auction_trigger`(09:26 竞价腿)。
只施于买入侧;卖腿 / 止损照响。任一数缺 ⇒ 不拦(fail-open · 与 open_gate / band_hold 同规 · 交派发核对)。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def above_target_violation(price: Any, realize_target: Any) -> str | None:
    """现价 ≥ 兑现价 ⇒ 返一句原因;否则 / 缺数 ⇒ None(纯函数)."""
    p, t = _num(price), _num(realize_target)
    if p is None or t is None or t <= 0:
        return None
    if p >= t:
        return f"现价 {p:g} ≥ 兑现价 {t:g}(买在卖点之上 · DEC-271 G1 延到成交)"
    return None


def realize_target_of(decision_id: Any) -> float | None:
    """该腿所属庭单的兑现价单键 `decisions.target_prices.realize_target` · 失败 / 缺 ⇒ None(不拦)."""
    if not decision_id:
        return None
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            row = conn.execute(
                "SELECT target_prices->>'realize_target' AS tgt FROM decisions WHERE decision_id = %s::uuid",
                (str(decision_id),),
            ).fetchone()
        if not row:
            return None
        return _num(row["tgt"] if isinstance(row, dict) else row[0])
    except Exception as e:  # noqa: BLE001 · 读不到不拦(交派发核对 · 不静默)
        logger.warning(
            f"realize_guard · 兑现价读取失败(本腿不核越兑现价)· {type(e).__name__}: {e!s:.100}"
        )
        return None


__all__ = ["above_target_violation", "realize_target_of"]
