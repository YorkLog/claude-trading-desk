"""停写档表的「写方已停」标注(台账 #1224 · 2026-11-16 周一修复批 D1)

## 为什么有这个模块

五张档表(期货 5 分钟行情 / 期货快讯 / 三所持仓榜 / 生猪现货 / 生猪产能)的写方作业 2026-10-13 ~ 14 随封存链停用(DEC-287 G-2 / L-7),
读口(`get_futures_quotes_archive` · `get_futures_news_archive` · `get_position_rank_history` · `get_swine_spot_archive` ·
`query_hog_inventory`)照旧按「当前时间往前开窗」读 ⇒ 默认调用返回空、或返回停写前的旧数,**而返回里没有一个字说它停写了**:
读到空会当成「这段时间没变化」、读到 08-25 的存栏会当成现值(43.1 最毒的失效形态:读到旧的不会报错)。

## 判法

- 「写方是否停了」= **这里登记的拍板事实**(`STOPPED_ARCHIVES`)∧ **表里最新一行确实旧**(距今 > `FRESH_DAYS` 个自然日)。
  只看登记会在哪天有人重启写方后继续说谎;只看表龄会在长假后把活写方说成已停 —— 两个都要。
- 停写日期**取表里最新日,不取作业注册行**:E 路会把这几个停用作业的注册行整条删掉,读口不能再依赖它们。
- 写方哪天重启:从 `STOPPED_ARCHIVES` 里删掉该表那一行(一处),读口自动不再标。

## 返回形状

`writer_status(cur, table)` ⇒ `None`(写方活着 / 没登记)或
`{"writer_stopped": True, "latest_in_table": "2026-10-13" | None, "message": "写方已停于 2026-10-13 · 只有历史 …", "suggest_days": int | None}`。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

FRESH_DAYS = 10

#: 表 → (取最新日的 SQL 表达式, 拍板出处, 分序列最新日)· 表名 / 表达式是字面量(不接外部输入)
#:   分序列最新日 = {序列名: SQL 表达式}:一张表里装了几条节奏不同的序列时(生猪产能表)各自的最新日分开说,别让一个日期代表全表
STOPPED_ARCHIVES: dict[str, tuple[str, str, dict[str, str]]] = {
    "futures_quotes_archive": (
        "max(timestamp)::date",
        "DEC-287 G-2(2026-10-13 用户拍板(略)· 期货 5 分钟存档停)",
        {},
    ),
    "futures_news_archive": (
        "max(publish_ts)::date",
        "DEC-287 G-2(2026-10-13 · 期货快讯 30 分钟存档停)",
        {},
    ),
    "futures_position_rank_archive": (
        "max(date)",
        "DEC-287 G-2(2026-10-13 · 三大商品所会员持仓榜日存档停)",
        {},
    ),
    "swine_spot_archive": (
        "max(date)",
        "DEC-287 §6 L-7(2026-10-13 · 生猪现货日存档停)",
        {},
    ),
    "hog_inventory_monthly": (
        "max(month_date)",
        "DEC-287 §6 L-7(2026-10-13 · 生猪产能月更存档停 · 表最新行 = 期末日)",
        {
            "pork_price_yuan_kg": "max(month_date) FILTER (WHERE pork_price_yuan_kg IS NOT NULL)",
            "sow_inventory_10k": "max(month_date) FILTER (WHERE sow_inventory_10k IS NOT NULL)",
            "total_inventory_10k": "max(month_date) FILTER (WHERE total_inventory_10k IS NOT NULL)",
        },
    ),
}


def _today() -> _dt.date:
    from src.core.time_utils import today_cn

    return today_cn()


def _cell(row: Any, key: str, idx: int) -> Any:
    return row.get(key) if hasattr(row, "get") else row[idx]


def writer_status(cur: Any, table: str, *, today: _dt.date | None = None) -> dict[str, Any] | None:
    """某张档表「写方已停」标注 · 写方活着 / 表没登记 ⇒ None.

    `cur` = 已开的游标(与主查询同一连接 · 不另开)。读失败异常原样冒泡给调用方的统一错误口(不吞成「没停」)。
    """
    reg = STOPPED_ARCHIVES.get(table)
    if reg is None:
        return None
    expr, decree, series = reg
    names = list(series)
    sel = ", ".join(
        [f"{expr} AS latest", "max(created_at) AS written_at"]
        + [f"{series[n]} AS s{i}" for i, n in enumerate(names)]
    )
    cur.execute(f"SELECT {sel} FROM {table}")  # noqa: S608 · 表名 / 表达式都是本模块字面量
    rows = cur.fetchall()
    row = rows[0] if rows else None
    raw = _cell(row, "latest", 0) if row is not None else None
    latest: _dt.date | None = raw if isinstance(raw, _dt.date) else None
    day = today or _today()
    if latest is not None and (day - latest).days <= FRESH_DAYS:
        return None  # 表是新的 ⇒ 写方显然又活了(登记过期了)· 不说谎
    written = _cell(row, "written_at", 1) if row is not None else None
    out: dict[str, Any] = {
        "writer_stopped": True,
        "latest_in_table": latest.isoformat() if latest else None,
        "last_written_at": written.isoformat() if isinstance(written, _dt.date) else None,
    }
    if names and row is not None:
        by: dict[str, str | None] = {}
        for i, n in enumerate(names):
            v = _cell(row, f"s{i}", 2 + i)
            by[n] = v.isoformat() if isinstance(v, _dt.date) else None
        out["latest_by_series"] = by
    if latest is None:
        out["message"] = f"写方已停 · 表 {table} 里一行都没有 · 拍板出处 {decree}"
        out["suggest_days"] = None
        return out
    by_txt = (
        "(分序列最新:"
        + " · ".join(f"{n} {v or '无'}" for n, v in out["latest_by_series"].items())
        + ")"
        if "latest_by_series" in out
        else ""
    )
    out["message"] = (
        f"写方已停于 {latest.isoformat()} · 只有历史(表里最新一行就是这天,之后没有新数据){by_txt}"
        f"· 默认窗口(近 N 天)读不到它是因为停写,不是这段时间没有变化 · 拍板出处 {decree}"
    )
    # 想看历史最后一段:窗口至少要够到最新一行(再多留一周余量)
    out["suggest_days"] = (day - latest).days + 7
    return out


def stopped_empty_hint(status: dict[str, Any] | None, days: int) -> str | None:
    """窗口内没有行时给的那句人话(写方已停 ⇒ 说停写 + 要放大到多少天才够到最新一行 · 否则 None)."""
    if not status or not status.get("writer_stopped"):
        return None
    sd = status.get("suggest_days")
    tail = (
        f" · 把 days 放大到 ≥ {sd} 才够得到最后一段历史(当前 days={days})"
        if sd and sd > days
        else ""
    )
    return f"{status['message']}{tail}"


def archive_result(
    rows: list[dict[str, Any]], status: dict[str, Any] | None, days: int
) -> dict[str, Any]:
    """档表读口统一返回形状(台账 #1224):`rows` / `row_count` / `writer_status`(写方活着 ⇒ None)· 窗口内没有行且写方已停 ⇒ 另给 `empty_reason`."""
    out: dict[str, Any] = {"rows": rows, "row_count": len(rows), "writer_status": status}
    if not rows:
        hint = stopped_empty_hint(status, days)
        if hint:
            out["empty_reason"] = hint
    return out


__all__ = [
    "FRESH_DAYS",
    "STOPPED_ARCHIVES",
    "archive_result",
    "stopped_empty_hint",
    "writer_status",
]
