"""证据包包内自洽核(A4 · `#632` `#576` · 2026-09-17)—— 同票同量,F0 行与方向内点火榜各印一个数时,两页都看得见.

## 为什么要它

口径收成一份(`core.reading_calibers`)之后,两页印出来的数仍可以不同 —— 不是算错,是**取数日不同**:

- **距点火**:F0 按**庭日**建 `entry_ctx`;点火榜在非交易日 / 当日点火未落库时重锚到**数据日**
  (`direction_ignition.latest_ignition_day`)⇒ `#632` 603267 F0「距点火 1td」vs 研判场按榜读 0td。
- **获利 / 筹宽**:F0(= D0 读数)取 ≤ 包日最近一行筹码;点火榜**钉死数据日**当天,取不到印「—」(`#474`)。
- **流通 / 封板成本**:F0 读 `t1_gene_daily` 全表最新日;点火榜按票取 ≤ 数据日最近一行。

同一份包里两个数并排而**不说为什么不同**,读的人只能挑一个信(`#576` 原话)。
⇒ 渲染前比一遍,不等 ⇒ 两页尾部各印 `⚠️包内不一致[量 F0=x/榜=y · 数据日 a→b]`;全等也印一行(0 是读数)。

🔴 **只比印出来的精度**(获利 `51%` 与 `50.6%` 在卡面上是同一个数)· **一边缺不算不一致**(`—` 已经说了缺)·
**不改任何一页的数**:哪边对是读的人的判断,机器只负责让分歧看得见。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date as date_type
from typing import Any

#: (量名, F0 行 `consistency` 里的键, 点火榜行的键, 卡面格式, F0 数据日键, 点火榜数据日键)
#: 数据日键 `None` = 该量的数据日由调用方按页给(距点火:F0 = 庭日 · 榜 = 榜的 ctx 日)
_QUANTITIES: tuple[tuple[str, str, str, Callable[[Any], str], str | None, str | None], ...] = (
    ("距点火", "dist_ignition_td", "dist_ignition_td", lambda v: f"{int(v)}td", None, None),
    ("获利", "winner_rate", "winner_rate", lambda v: f"{float(v):.0f}%", "chip_date", "chip_date"),
    (
        "筹宽",
        "chip_width_pct",
        "chip_width_pct",
        lambda v: f"{float(v):.0f}%",
        "chip_date",
        "chip_date",
    ),
    ("流通", "circ_mv_yi", "circ_mv_yi", lambda v: f"{float(v):.0f}亿", "gene_date", "gene_date"),
    (
        "封板成本",
        "seal_cost_yi",
        "seal_cost_yi",
        lambda v: f"{float(v):.2f}亿",
        "gene_date",
        "gene_date",
    ),
)


@dataclass(frozen=True)
class Mismatch:
    code: str
    qty: str
    f0: str
    board: str
    f0_date: date_type | None
    board_date: date_type | None

    def text(self) -> str:
        dd = ""
        if self.f0_date is not None or self.board_date is not None:
            a = f"{self.f0_date:%m-%d}" if isinstance(self.f0_date, date_type) else "?"
            b = f"{self.board_date:%m-%d}" if isinstance(self.board_date, date_type) else "?"
            dd = f" · 数据日 {a}→{b}"
        return f"⚠️包内不一致[{self.qty} F0={self.f0}/榜={self.board}{dd}]"


def _as_date(v: Any) -> date_type | None:
    if isinstance(v, date_type):
        return v
    try:
        return date_type.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def compare(
    f0_rows: Iterable[dict[str, Any]],
    board: dict[str, Any] | None,
) -> tuple[list[Mismatch], int]:
    """纯函数:F0 行 × 点火榜 → (不一致清单, 两页共有的票数).

    F0 行需带 `dist_ignition_td` 与 `consistency`(`build_shortlist` 产:获利 / 筹宽 / 筹码日 / 流通 / 封板成本 /
    基因日 / ctx 日);点火榜 = `direction_ignition_board` 的返回(行带同名原始数 + `chip_date` / `gene_date`)。
    同一只票在点火榜的多个方向下各有一行 ⇒ 取第一行(同票各方向行的这五个量同源同值)。
    """
    if not board:
        return [], 0
    board_ctx_date = (
        _as_date(board.get("data_day"))
        if board.get("ctx_rebased")
        else _as_date(board.get("court_day"))
    )
    by_code: dict[str, dict[str, Any]] = {}
    for dd in board.get("directions") or []:
        for r in dd.get("rows") or []:
            by_code.setdefault(str(r.get("code")), r)
    out: list[Mismatch] = []
    common = 0
    for fr in f0_rows:
        code = str(fr.get("code"))
        br = by_code.get(code)
        if br is None:
            continue
        common += 1
        cons = dict(fr.get("consistency") or {})
        cons["dist_ignition_td"] = fr.get("dist_ignition_td")
        for qty, fk, bk, fmt, fdk, bdk in _QUANTITIES:
            fv, bv = cons.get(fk), br.get(bk)
            if fv is None or bv is None:
                continue
            try:
                ft, bt = fmt(fv), fmt(bv)
            except (TypeError, ValueError):
                continue
            if ft == bt:
                continue
            out.append(
                Mismatch(
                    code=code,
                    qty=qty,
                    f0=ft,
                    board=bt,
                    f0_date=_as_date(cons.get(fdk)) if fdk else _as_date(cons.get("ctx_date")),
                    board_date=_as_date(br.get(bdk)) if bdk else board_ctx_date,
                )
            )
    return out, common


def render_lines(mismatches: list[Mismatch], common: int, *, page: str) -> list[str]:
    """一页尾部的自洽核块(空也印一行 · 0 是读数不是没跑)."""
    head = "F0 行 vs 方向内点火榜 · 获利 / 筹宽 / 距点火 / 流通 / 封板成本"
    if common == 0:
        return [f"- 🔎 **包内自洽核**({head}):两页无共有票 · 本页{page}无可比项"]
    if not mismatches:
        return [f"- ✅ **包内自洽核**({head}):两页共有 {common} 只 · 五个量卡面一致"]
    lines = [
        f"- 🔴 **包内自洽核**({head}):两页共有 {common} 只 · **不一致 {len(mismatches)} 处** —— "
        "多为取数日不同(榜钉数据日 / F0 取包日最近一行 · 庭日 vs 数据日),两个数都照印,**别挑一个信**,"
        "要用哪个先看数据日:"
    ]
    by_code: dict[str, list[Mismatch]] = {}
    for m in mismatches:
        by_code.setdefault(m.code, []).append(m)
    for code in sorted(by_code):
        lines.append(f"  - {code} " + " ".join(m.text() for m in by_code[code]))
    return lines


__all__ = ["Mismatch", "compare", "render_lines"]
