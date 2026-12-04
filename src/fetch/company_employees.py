"""公司员工人数(设计稿 2026-11-01 A13 · 0-LLM · 研究层)

`company_profile.employees` 5,573 行全空(现查 @2026-11-01):问财写方的列映射一直没给值,读口 `query_company_profile` 却印这一列。
tushare `stock_company` 一次拿全 ⇒ 按月刷新(员工数一年变一次,月度足够)。只更这一列,不碰问财写方其它列。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


def parse_rows(raw: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """(员工数, 六位码)(纯函数)· 空值与 0 不写."""
    out: list[tuple[int, str]] = []
    for r in raw:
        code, v = str(r.get("ts_code") or "")[:6], r.get("employees") or 0
        try:
            n = int(float(v))
        except (TypeError, ValueError):
            continue
        if code and n > 0:
            out.append((n, code))
    return out


def run_refresh() -> dict[str, Any]:
    from src.fetch.tushare_supplement import _ensure_pro

    pro = _ensure_pro()
    rows: list[tuple[int, str]] = []
    for ex in ("SSE", "SZSE", "BSE"):
        df = pro.stock_company(exchange=ex, fields="ts_code,employees")
        if df is not None and not df.empty:
            rows += parse_rows(df.to_dict("records"))
    with db_session() as conn:
        with conn.cursor() as cur:
            cur.executemany("UPDATE company_profile SET employees = %s WHERE code = %s", rows)
        conn.commit()
    return {"rows": len(rows)}


@scheduled_job(trigger="cron", operation="company_employees_monthly", day=2, hour=20, minute=40)
def job_company_employees_monthly() -> dict[str, Any]:
    """每月 2 日 20:40 · 公司员工人数."""
    return run_refresh()


if __name__ == "__main__":  # pragma: no cover
    print(run_refresh())


__all__ = ["job_company_employees_monthly", "parse_rows", "run_refresh"]
