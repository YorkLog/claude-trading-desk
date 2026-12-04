"""证据包里派工单 E1 的两页(十维市场读数 · 路径基率)装配点(DEC-341 · 研判场全景席读)

每页各自开连接、各自兜底:一页读失败只印一行说明,不毁证据包主体,也不拖另一页。
"""

from __future__ import annotations

from datetime import date

from src.core.logging import get_logger

logger = get_logger("fetch")


def render_rd_pages(d: date) -> list[str]:
    out: list[str] = []
    try:
        from src.fetch.market_dims import render_page_standalone as dims_page

        out.extend(dims_page(d))
    except Exception as e:  # noqa: BLE001 · 新页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 十维读数页失败 · {type(e).__name__}: {e!s:.120}")
        out += [f"## 📐 十维市场读数:渲染失败({type(e).__name__})· 现查 market_dims_daily", ""]
    try:
        from src.fetch.path_base_rate import render_page_standalone as path_page

        out.extend(path_page(d))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 路径基率页失败 · {type(e).__name__}: {e!s:.120}")
        out += [f"## 🛤 路径基率:渲染失败({type(e).__name__})· 现查 path_base_rate_daily", ""]
    return out


__all__ = ["render_rd_pages"]
