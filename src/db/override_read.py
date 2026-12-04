"""读母决策的推翻标记(DEC-289 P6 · W12)· 建单 / 武装两条路共用 · 读失败 = 没推翻(照默认先验降级 · 不放宽)."""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")


def decision_override_of(conn: Any, decision_id: Any) -> list[str]:
    """`decisions.override_of`(text[])· 查不到 / 读失败 ⇒ [](保守:不推翻)."""
    if not decision_id:
        return []
    try:
        with conn.transaction():
            row = conn.execute(
                "SELECT override_of FROM decisions WHERE decision_id = %s", (str(decision_id),)
            ).fetchone()
    except Exception as e:  # noqa: BLE001 · 读不到 = 没推翻(默认先验照施)
        logger.warning(
            f"override_read · {decision_id} 推翻标记读取失败(按没推翻)· {type(e).__name__}: {e!s:.100}"
        )
        return []
    if row is None:
        return []
    v = row.get("override_of") if isinstance(row, dict) else row[0]
    return [str(x) for x in (v or [])]
