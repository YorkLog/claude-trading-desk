"""证据包里派工单 E2 的两页(「在视野里没人答」· 「昨天的记分」)装配点(DEC-341 · 研判场与裁决庭开场读).

每页各自开连接、各自兜底:一页读失败只印一行说明,不毁证据包主体,也不拖另一页。
页面里的数全部是读数(不当开关 · 样本数照印 · 没建的印「还没出」不印 0)。
"""

from __future__ import annotations

from datetime import date

from src.core.logging import get_logger

logger = get_logger("fetch")


def render_score_pages(d: date) -> list[str]:
    from src.db.pool import db_session

    out: list[str] = []
    try:
        from src.fetch.unanswered_in_view import render_page as unanswered_page

        with db_session() as conn:
            out.extend(unanswered_page(conn, d))
    except Exception as e:  # noqa: BLE001 · 新页失败不阻断证据包主体
        logger.warning(
            f"evidence_pack_render · 在视野里没人答页失败 · {type(e).__name__}: {e!s:.120}"
        )
        out += [
            f"## 👀 在视野里没人答:渲染失败({type(e).__name__})· 现查 unanswered_in_view_daily",
            "",
        ]
    try:
        from src.fetch.scorecards_job import render_score_page

        with db_session() as conn:
            out.extend(render_score_page(conn, d))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 昨天的记分页失败 · {type(e).__name__}: {e!s:.120}")
        out += [
            f"## 🧮 昨天的记分:渲染失败({type(e).__name__})· 现查 ruler_scorecard_daily / book_ledger_daily",
            "",
        ]
    return out


__all__ = ["render_score_pages"]
