"""HTML 页的表 / 区块 / KPI / 筛选芯片零件 + 预案状态中文词表(2026-09-28 · DEC-255 报告改造 · 纯排版 · 0-LLM).

读方:运维日报网页 `src/fetch/ops_digest_html.py`(`kpi` / `kpi_row` / `section` / `Row` / `table` / `filter_chips`)·
作战台终稿网页数据层 `src/feishu/dash_endgame_data.py`(`status_zh`)。

🔴 纪律:
- 缺值印「—」,不补 0、不猜、不拿别的数顶替;卡面永不出现 confidence(CLAUDE.md v7.1 违规 #4);
- 表行带 ``data-kind``(筛选键 · 空格分隔可多值)与 ``data-q``(代码 + 名称 · 搜索用);
  区块带 ``data-group`` 并放一个 ``.nohit`` 占位 —— 设计层脚本(`final_design.DESIGN_JS`)据此做筛选与「无匹配」提示,
  用这些零件的页面不写任何脚本。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from src.feishu.final_design import esc, fnum

#: 预案 / 腿状态 → 中文(只换显示 · 查不到原样印)
STATUS_ZH: dict[str, str] = {
    "armed": "已武装",
    "pending_arm": "待武装",
    "born": "待放行",
    "fired": "已触发",
    "executed": "已成交",
    "expired": "已过期",
    "vetoed": "已否决",
    "disarmed": "已撤防",
    "cancelled": "已撤销",
    "draft": "草案",
    "superseded": "已被取代",
    "replaced": "已被替换",
    # 预案(`trade_plans`)状态机里另几个态(`src/db/trade_plans.py` 状态表 · 2026-09-28 推广时三个看板各补了一份 ⇒ 收到这里)
    "provisional": "轻档案待核",
    "triggered": "已响待成交",
    "partial": "部分成交",
    "unchecked": "扳机未核",
    "expired_recourt_pending": "到期待裁",
}


def zh(table: dict[str, str], v: object) -> str:
    """枚举 → 中文;查不到原样印;空 ⇒ ""(调用方决定印不印「—」)."""
    return table.get(str(v), str(v)) if v else ""


def status_zh(v: object) -> str:
    return zh(STATUS_ZH, v)


# ── 小零件 ──────────────────────────────────────────────────────────────────


def kpi(label: str, value: str, unit: str = "", kind: str = "", detail: str = "") -> str:
    """一格 KPI · ``kind`` ∈ gold / up / down / watch / warn / neutral(左侧色条)."""
    sub_html = f"<small>{esc(unit)}</small>" if unit else ""
    det = f'<div class="d">{esc(detail)}</div>' if detail else ""
    return (
        f'<div class="kpi {esc(kind)}"><div class="l">{esc(label)}</div>'
        f'<div class="v">{esc(value)}{sub_html}</div>{det}</div>'
    )


def kpi_row(tiles: Iterable[str]) -> str:
    return '<div class="kpis">' + "".join(tiles) + "</div>"


def num(v: Any, nd: int = 2) -> str:
    return f'<span class="num">{fnum(v, nd)}</span>'


# ── 区块 / 表 ─────────────────────────────────────────────────────────


def section(
    no: str,
    title: str,
    hint: str,
    inner: str,
    *,
    empty_text: str,
    nohit_text: str = "当前筛选下无匹配。",
) -> str:
    """一个看板区块:字母徽标 + 标题 + 读法提示;``inner`` 为空 ⇒ 印 ``empty_text``(如实说为什么空)."""
    body = inner if inner else f'<div class="empty">{esc(empty_text)}</div>'
    return (
        f'<section class="blk" data-group="1"><div class="bh"><span class="no">{esc(no)}</span>'
        f'<h2>{esc(title)}</h2><span class="hint">{esc(hint)}</span></div>{body}'
        f'<div class="empty nohit" hidden>{esc(nohit_text)}</div></section>'
    )


@dataclass(frozen=True)
class Row:
    """表的一行:``cells`` 为已排好的 HTML;``kinds`` 筛选键;``q`` 搜索文本;``cls`` 行样式(如 unruled 黄底)."""

    cells: list[str]
    kinds: str = ""
    q: str = ""
    cls: str = ""


def table(headers: Sequence[str], rows: Sequence[Row], *, opt_cols: Iterable[int] = ()) -> str:
    """紧凑表(`.rank` 样式 · 手机端 ``opt_cols`` 那几列隐藏)· 行带筛选键与搜索文本."""
    opt = set(opt_cols)

    def _cls(i: int) -> str:
        return ' class="opt"' if i in opt else ""

    head = "".join(f"<th{_cls(i)}>{esc(h)}</th>" for i, h in enumerate(headers))
    body: list[str] = []
    for r in rows:
        attrs = f' class="{esc(r.cls)}"' if r.cls else ""
        attrs += f' data-kind="{esc(r.kinds)}"' if r.kinds else ""
        attrs += f' data-q="{esc(r.q)}"' if r.q else ""
        tds = "".join(f"<td{_cls(i)}>{c}</td>" for i, c in enumerate(r.cells))
        body.append(f"<tr{attrs}>{tds}</tr>")
    return f'<div class="rank"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def filter_chips(
    items: Sequence[tuple[str, str, int]], *, exclude_from_total: Iterable[str] = ()
) -> str:
    """筛选芯片(渐进增强:无脚本时 ``hidden``)· 数量 0 的键不出芯片;「全部」数 = 各键之和(去掉交叉键)."""
    skip = set(exclude_from_total)
    shown = [(k, lab, n) for k, lab, n in items if n > 0]
    total = sum(n for k, _lab, n in shown if k not in skip)
    return (
        '<span class="fset" data-js hidden>'
        f'<button class="fchip on" type="button" data-f="all">全部 <span class="c">{total}</span></button>'
        + "".join(
            f'<button class="fchip" type="button" data-f="{esc(k)}">{esc(lab)} <span class="c">{n}</span></button>'
            for k, lab, n in shown
        )
        + "</span>"
    )


__all__ = [
    "STATUS_ZH",
    "Row",
    "filter_chips",
    "kpi",
    "kpi_row",
    "num",
    "section",
    "status_zh",
    "table",
    "zh",
]
