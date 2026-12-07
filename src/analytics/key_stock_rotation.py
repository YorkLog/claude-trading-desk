"""主线 `key_stocks` 轮换读数(AUDIT-2026-08-31 批 3 · A-10)· 0-LLM 纯计算

## 病:轮换有没有发生,谁也看不见

`active_directions.key_stocks` 是 v6 的**当日可下注面**(现查 68 只);
`mainline_review` 名义上每晚重写它,而**没有任何地方统计进了几只、出了几只**。

**实证(2026-08-31)**:`domestic_compute_chain` 08-30 前后都是
XXXXXX / XXXXXX / XXXXXX **同 3 只,只改了价没换人**。
⇒ 「每晚重研」在数据上与「每晚把同一份名单重抄一遍」**完全不可区分**。

⚠️ **别搞错对象**:候选池 `candidate_pool` 258 只是**机器盯盘的宇宙**
(28 个免费任务在扫,养一只成本≈0,清它 = 关眼睛)—— 那是用户 2026-08-18 `#206`
拆掉 TTL/容量驱逐的理由,**本轮不恢复**。真正每晚该轮换的是 `key_stocks`。

## 判据从哪来

`direction_stage_daily`(migration 0198 + `direction_snapshot` job)每日快照当日名单。
本模块只做**两份快照的差集**,不做任何判断:进了谁 / 出了谁 / 谁只改了价。

🔴 **前置依赖(已在批 0 修好)**:`ISSUE-0830A` 的部分更新洗空 ——
不修它,「移出」与「被洗空」在数据上**不可区分**,这份读数会把事故读成轮换。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as date_type
from datetime import timedelta
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")


@dataclass(frozen=True)
class ChainRotation:
    """单条链两次快照之间的名单变化(纯事实 · 无判断)."""

    direction_key: str
    prev_date: date_type | None
    entered: list[str] = field(default_factory=list)
    exited: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    prev_n: int = 0
    curr_n: int = 0

    @property
    def churn(self) -> int:
        return len(self.entered) + len(self.exited)


def _codes(key_stocks: Any) -> list[str]:
    """`key_stocks` jsonb → 代码列表 · 结构异常返空(**不猜**)."""
    if not isinstance(key_stocks, list):
        return []
    out: list[str] = []
    for it in key_stocks:
        if isinstance(it, dict) and it.get("code"):
            out.append(str(it["code"]))
    return out


_SQL_LAST_TWO = """
WITH d AS (
    SELECT DISTINCT trade_date FROM direction_stage_daily
    WHERE trade_date <= %(d)s AND key_stocks IS NOT NULL
    ORDER BY trade_date DESC LIMIT 2
)
SELECT s.trade_date, s.direction_key, s.key_stocks, s.status
FROM direction_stage_daily s JOIN d ON d.trade_date = s.trade_date
ORDER BY s.trade_date DESC, s.direction_key
"""


def read_rotation(conn: Any, trade_date: date_type) -> tuple[list[ChainRotation], str]:
    """最近两次名单快照的差集 · 返 (逐链变化, 一句话口径说明).

    🔴 **取「最近两个有 `key_stocks` 的快照日」而不是「今天与昨天」**:
    快照 job 是 16:10 跑的,而研判场 20:30 之后才改名单 ⇒ **今天的快照记的是昨晚的结论**;
    再加上周六不研判、周日照常研判,「今天与昨天」这种取法会在周一给出一个跨了两晚的差集
    而看起来像一晚的。⇒ 用「最近两次快照」并**把两个日期都印出来**,让读的人自己看跨度。
    """
    try:
        rows = [dict(r) for r in conn.execute(_SQL_LAST_TWO, {"d": trade_date}).fetchall()]
    except Exception as e:  # noqa: BLE001 · 读数失败只丢这一行,不拖垮任何产物
        logger.warning(f"key_stock_rotation · 快照读取失败 · {type(e).__name__}: {e!s:.150}")
        return [], "轮换读数不可用(`direction_stage_daily` 读取失败)"
    if not rows:
        return [], "轮换读数不可用(`direction_stage_daily` 无带名单的快照行)"
    dates = sorted({r["trade_date"] for r in rows}, reverse=True)
    curr_d = dates[0]
    prev_d = dates[1] if len(dates) > 1 else None
    curr = {
        str(r["direction_key"]): _codes(r["key_stocks"]) for r in rows if r["trade_date"] == curr_d
    }
    prev = (
        {
            str(r["direction_key"]): _codes(r["key_stocks"])
            for r in rows
            if r["trade_date"] == prev_d
        }
        if prev_d is not None
        else {}
    )
    out: list[ChainRotation] = []
    for k in sorted(set(curr) | set(prev)):
        c, p = set(curr.get(k, [])), set(prev.get(k, []))
        # 🔴 **无对照日时进出一律留空,不许拿「空集」当昨天的名单** ——
        #    否则首次快照当天会印出「进 51 / 出 0」,一个**看起来像大轮换的假读数**,
        #    而那正是本模块要治的病的镜像(把缺数据显示成一个结论)。
        out.append(
            ChainRotation(
                direction_key=k,
                prev_date=prev_d,
                entered=sorted(c - p) if prev_d is not None else [],
                exited=sorted(p - c) if prev_d is not None else [],
                kept=sorted(c & p) if prev_d is not None else [],
                prev_n=len(p),
                curr_n=len(c),
            )
        )
    if prev_d is None:
        note = f"仅有一次带名单的快照({curr_d})⇒ **本次无对照,进出数不可算**(缺数据,不是 0)"
    else:
        note = f"对照区间 **{prev_d} → {curr_d}**(快照 16:10 取,记的是**前一晚**研判场的结论)"
    return out, note


def court_night_between(prev_d: date_type | None, curr_d: date_type) -> bool:
    """两次快照之间研判场跑过没有 · 快照 16:10 取、记的是**前一晚**研判场 ⇒ 看庭日 `[prev_d, curr_d)` 有没有开庭夜.

    🔴 2026-10-11(全量复审 · 非交易日假警第二处):快照每天都取,而周五夜 / 节前夜 / 假日夜不开庭(DEC-239 D11),
    研判场根本没跑 ⇒ 周六必报「零进零出」,长假会累成「连续 N 日零进零出」的 🔴 紧急(10-10 周六日报实证)。
    无对照(`prev_d` 为空)不在这里判,返 True 交给原逻辑。
    """
    if prev_d is None:
        return True
    from src.core.time_utils import is_council_night

    return any(is_council_night(prev_d + timedelta(days=k)) for k in range((curr_d - prev_d).days))


def rotation_lines(conn: Any, trade_date: date_type) -> list[str]:
    """轮换读数渲染(证据包方向页 + 18:20 日报共用 · **只报事实不判好坏**)."""
    rots, note = read_rotation(conn, trade_date)
    if not rots:
        return [f"🔁 **主线名单轮换**:{note}"]
    tot_now = sum(r.curr_n for r in rots)
    if all(r.prev_date is None for r in rots):
        # 无对照 ⇒ 只报「现在有多少只」,**一个进出数都不印**(印 0 会被读成「没轮换」)
        return [f"🔁 **主线名单轮换**:{note} · 当前 {len(rots)} 条链共 {tot_now} 只 key_stock"]
    tot_in = sum(len(r.entered) for r in rots)
    tot_out = sum(len(r.exited) for r in rots)
    tot_prev = sum(r.prev_n for r in rots)
    frozen = [r for r in rots if r.churn == 0 and r.curr_n > 0]
    head = (
        f"🔁 **主线名单轮换:进 {tot_in} / 出 {tot_out}** · 全局 {tot_prev} → {tot_now} 只 · {note}"
    )
    prev_d = next((r.prev_date for r in rots if r.prev_date is not None), None)
    no_court = not court_night_between(prev_d, trade_date)
    if no_court:
        # 对照区间里没有开庭夜 ⇒ 研判场没跑,名单不动是必然,不是「轮换只停在嘴上」;
        # 周日 ICR 改的名单照印进出(那是周锚的轮换,不是研判场的)
        head += " · 期间无开庭夜(研判场没跑)⇒ 不判零进零出"
    elif tot_in == 0 and tot_out == 0:
        head += (
            " · 🔴 **零进零出 = 名单一个人没换**(只改了价也算没换)—— "
            "研判场 spec 要求每晚按判据核轮出,连续 3 晚全 0 视为「轮换只停在嘴上」"
        )
    lines = [head]
    for r in rots:
        if r.churn == 0:
            continue
        seg = []
        if r.entered:
            seg.append(f"进 {'/'.join(r.entered)}")
        if r.exited:
            seg.append(f"出 {'/'.join(r.exited)}")
        lines.append(f"　· **{r.direction_key}** {r.prev_n}→{r.curr_n} 只 · {' · '.join(seg)}")
    if frozen and not no_court:
        lines.append(
            f"　· ⚠️ **{len(frozen)} 条链名单原封未动**:{'/'.join(r.direction_key for r in frozen)}"
            " —— 不动**可以是对的**(逻辑没变、四价没破),但**必须是一次判断而不是一次省略**;"
            "研判场需在该链结论里写明「本晚核过轮出判据、无一命中」"
        )
    return lines


def zero_churn_streak(conn: Any, trade_date: date_type, *, lookback: int = 6) -> int:
    """连续多少个快照日「零进零出」· 验收判据(连续 3 晚全 0 = 轮换只停在嘴上).

    🔴 **只数有对照的日子** —— 首日无对照时进出数是**缺数据不是 0**,
    把它算成 0 会让判据在冷启动当天就误报(那是「有守卫 ≠ 被守住」的反面:守卫误报)。
    """
    sql = """
    SELECT DISTINCT trade_date FROM direction_stage_daily
    WHERE trade_date <= %(d)s AND key_stocks IS NOT NULL
    ORDER BY trade_date DESC LIMIT %(n)s
    """
    try:
        days = [
            r["trade_date"] for r in conn.execute(sql, {"d": trade_date, "n": lookback}).fetchall()
        ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"key_stock_rotation · streak 读取失败 · {type(e).__name__}: {e!s:.120}")
        return 0
    streak = 0
    for d in days:
        rots, _ = read_rotation(conn, d)
        if not rots or all(r.prev_date is None for r in rots):
            break  # 无对照 ⇒ 缺数据,不计入 streak
        _pd = next((r.prev_date for r in rots if r.prev_date is not None), None)
        if not court_night_between(_pd, d):
            continue  # 期间无开庭夜 ⇒ 研判场没跑,既不计入也不打断(长假不许累成「连续 N 日」)
        if sum(r.churn for r in rots) == 0:
            streak += 1
        else:
            break
    return streak


__all__ = [
    "ChainRotation",
    "court_night_between",
    "read_rotation",
    "rotation_lines",
    "zero_churn_streak",
]
