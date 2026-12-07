"""线竞价读数的算法(整链 1.1 · DEC-331 · 2026-11-09 起 · DEC-338 改 · 0-LLM · 只算读数 · 不出结论).

## 现在它是什么

09:25:40 竞价那一拍,线事实构建(`src/fetch/line_facts.py` · W2a)对**每一条线**调本模块的 `line_stats` 算三个数,
写进「线 × 时刻」表 `line_tick_5min` 的竞价行(`tick_kind='auction'`):竞价涨停家数 · 竞价涨幅 ≥ `GAP_GE5_PCT` 的家数 ·
成员竞价涨幅中位;有报价的成员 < `MIN_MEMBERS` 只 ⇒ 三列 `null` + `not_collected`。**不出「确认 / 未确认」结论、不当买入的门**
(规则 `auction.line_confirm_table`);执行官要用就在五行里引这三个读数(机器按线表核)。

- ① 定义:竞价涨停 = 竞价价 ≥ 涨停价 − 0.005(快照 `limit_up`;缺 ⇒ 按板幅:主板 9.5 · 创业 / 科创 19.5 · 北交 29.5 · ST 4.5 个点)·
  高开 = 竞价价 / 昨收 − 1(`gap_of` · 优先快照涨跌幅)。
- ② 读法依据(群体基率只作背景 · DEC-316):`tomorrow-strength-evidence.md` Q2(2026-11-09 · 代理线 2025-01 ~ 2026-11):昨天前三的线,
  近期涨停成员竞价涨停 ≥2 只 ⇒ 收盘仍前三 **71.2%**(n=330)vs 竞价弱 **29.5%**(n=474);高开 ≥5% 有 2 只以上 47.6%(n=145)。
  ⚠ 竞价涨停的票当天多收涨停 ⇒ 「竞价强 → 收盘强」有一部分是机械重叠。
- ③ 变更日志:`constant_registry`(`line_auction_confirm.*`)。

## 🪦 已退役的部分(DEC-338)

- W2b(2026-11-23):09:26 确认表停写、09:26:30 兜底作业已退役,写表与名单函数随后在最后一轮清扫删。
- 2026-11-24 旧名字清理:零生产调用方的读口、确认表 `refs` 键常量、名单成员读法(含两个只给它用的常量)与哨兵催化线文件读法已删
  (哨兵 DEC-338 起不再写那份文件 · 没有读方)。
- 🪦 判法 `judge` 与它的三个门槛常量(`MIN_LIMIT_UP` · `MIN_GAP_GE5_N` · `MIN_MEDIAN_GAP_PCT`)现查零生产调用方(只产已退役的「确认」结论),
  暂留:规则 `auction.line_confirm_table` 的 enforced_at 与 DEC-331 / 332 / 334 / 337 / 338 §1.6 已在 2026-11-24 清旧名字收口摘掉它,
  只剩技能簇 `shortterm-playbook-comprehensive` 指着 `line_auction_confirm.MIN_LIMIT_UP` 的常量登记看读法依据的样本量 ——
  技能簇那一处订正之后再删(交回主会话)。

⚠️ DEC-331 钦定(2026-11-09 · 用户 19:1x(略))· 重大变更需用户当场拍板
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping
from typing import Any

MIN_LIMIT_UP = 2
MIN_GAP_GE5_N = 3
GAP_GE5_PCT = 5.0
MIN_MEDIAN_GAP_PCT = 2.0
MIN_MEMBERS = 3
_LIMIT_EPS = 0.005
_MEMBERS_SHOW = 60


def board_lu_pct(code: str, name: str = "") -> float:
    """缺涨停价时的竞价涨停阈(个点)· 纯函数."""
    c = str(code)
    if "ST" in str(name).upper():
        return 4.5
    if c.startswith(("300", "301", "688", "689")):
        return 19.5
    if c.startswith(("4", "8", "92")):
        return 29.5
    return 9.5


def gap_of(q: Mapping[str, Any]) -> float | None:
    """竞价高开(个点 · 纯函数)· 优先快照涨跌幅,缺 ⇒ 竞价价 / 昨收."""
    v = q.get("change_pct")
    if v is not None:
        try:
            return float(v)
        except (TypeError, ValueError):
            pass
    p, pc = q.get("price"), q.get("pre_close")
    try:
        if p and pc and float(pc) > 0:
            return (float(p) / float(pc) - 1.0) * 100.0
    except (TypeError, ValueError):
        return None
    return None


def is_auction_limit_up(code: str, q: Mapping[str, Any]) -> bool:
    p, up = q.get("price"), q.get("limit_up")
    try:
        if p is not None and up is not None and float(up) > 0:
            return float(p) >= float(up) - _LIMIT_EPS
    except (TypeError, ValueError):
        pass
    g = gap_of(q)
    return g is not None and g >= board_lu_pct(code, str(q.get("name") or ""))


def judge(
    n_members: int,
    n_lu: int,
    n_ge5: int,
    median_gap: float | None,
    override: Mapping[str, Any] | None = None,
) -> str:
    """机器同一把尺(纯函数 · 覆写只换两个门槛)."""
    if n_members < MIN_MEMBERS:
        return "unknown"
    ov = override or {}
    min_lu = int(ov.get("min_limit_up") or MIN_LIMIT_UP)
    min_ge5 = int(ov.get("min_gap_ge5") or MIN_GAP_GE5_N)
    if n_lu >= min_lu:
        return "confirmed"
    if n_ge5 >= min_ge5 and median_gap is not None and median_gap >= MIN_MEDIAN_GAP_PCT:
        return "confirmed"
    return "not_confirmed"


def line_stats(members: Iterable[str], snap: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """一条线的竞价读数(纯函数 · 只数有报价的成员)."""
    rows: list[dict[str, Any]] = []
    for c in sorted(set(members)):
        q = snap.get(c)
        if not q or q.get("price") in (None, 0):
            continue
        g = gap_of(q)
        if g is None:
            continue
        rows.append({"code": c, "gap": round(g, 2), "lu": is_auction_limit_up(c, q)})
    gaps = [r["gap"] for r in rows]
    return {
        "n_members": len(rows),
        "n_auction_limit_up": sum(1 for r in rows if r["lu"]),
        "n_gap_ge5": sum(1 for r in rows if r["gap"] >= GAP_GE5_PCT),
        "median_gap_pct": round(statistics.median(gaps), 2) if gaps else None,
        "members": sorted(rows, key=lambda r: -r["gap"])[:_MEMBERS_SHOW],
    }


__all__ = [
    "GAP_GE5_PCT",
    "MIN_GAP_GE5_N",
    "MIN_LIMIT_UP",
    "MIN_MEDIAN_GAP_PCT",
    "MIN_MEMBERS",
    "gap_of",
    "is_auction_limit_up",
    "judge",
    "line_stats",
]
