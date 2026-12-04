"""三个白天高频读口的块级元信息(重大修复 W1b 第 5 组 · 2026-11-23 · W0-SPEC §1.1 · 回修 M3 / M4 / 12).

`query_battle_plan`(`gear` · `floors` · `market_state`)· `query_quick_review`(每只的 `money` 三块 · `driver` ·
`price.night` · `price.live` · `elastic` · `line_state`)· `query_event_calendar`(`events`)—— 每块挂一份 `block_meta`
(`src/mcp_shared/block_meta.py`:数据日 · 截点 · 来源 · 是否陈旧 · 缺失语义)。读口只**加**顶层键 `block_meta`,
已有键一个不动(口径变更纪律:只加键不改已有键的含义)。

分两半:`*_inputs(conn, …)` 拿判陈旧要的那几样(上一交易日 · 盘中状态行的最后一拍 · 日历最后一次写入);
`*_block_meta(…)` 是纯函数(单测直接喂)。

- 夜版块的期望数据日 = 请求日的上一交易日(`trading_session.prev_trading_day` · 走交易日历 yaml · 30 天窗)·
  数据日早于它 ⇒ 陈旧;🔴 回修 M3:上一交易日取不到 ⇒ 那一块 `stale=None` + `stale_missing='unknown'`(判不出),
  不再按周末回退(国庆后首日会取到 10-07 ⇒ 七块全判陈旧)。
- 盘中块按保鲜分钟数判 · 🔴 回修 M4:午休 · 收盘后不计(时段判法只在 `trading_session` 一处 · `cells.is_stale` 同用)。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.mcp_shared import trading_session as ts
from src.mcp_shared.block_meta import block_meta

__all__ = [
    "EQUITY_FRESH_MIN",
    "HOLDINGS_PRICE_AGE_MIN",
    "INTRADAY_FRESH_MIN",
    "LIVE_PRICE_FRESH_MIN",
    "battle_plan_block_meta",
    "battle_plan_meta_inputs",
    "equity_as_of",
    "event_calendar_block_meta",
    "event_calendar_meta_inputs",
    "prev_trading_day",
    "quick_review_block_meta",
]

_CN_TZ = timezone(timedelta(hours=8))

#: 盘中块的保鲜分钟数(读数作业 5 分钟一拍 × 2 + 余量 · 与 `src/db/desk_floors.py:228` LINE_SNAPSHOT_STALE_MIN 同值)
INTRADAY_FRESH_MIN = 12
#: 当下权益的保鲜分钟数(读数字典 `account.equity.fresh_minutes`)
EQUITY_FRESH_MIN = 1
#: 持仓表现价最多旧多久(「持仓表现价(15 分钟一刷)」· `src/db/battle_plan.py:3950`)
HOLDINGS_PRICE_AGE_MIN = 15
#: 现价结构表的保鲜分钟数(读数字典 `stock.sweet_price_live.fresh_minutes`)
LIVE_PRICE_FRESH_MIN = 15

_CAL_UNKNOWN = "上一交易日取不到(交易日历 yaml 没有这一段)⇒ 陈旧与否判不出"


def _d(x: Any) -> date | None:
    if x is None:
        return None
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    try:
        return date.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def prev_trading_day(d: date) -> tuple[date | None, str]:
    """d 之前最近一个交易日 + 口径一句 · 取不到 ⇒ (None, 原因)(不按周末回退 · 回修 M3)."""
    got = ts.prev_trading_day(d)
    if got is None:
        return None, _CAL_UNKNOWN
    return got, "trade_calendar"


def _nightly(
    src: str, *, now: datetime, data_date: Any, prev_td: date | None, note: str | None = None
) -> dict[str, Any]:
    """夜版块:期望数据日 = 上一交易日;取不到 ⇒ 判不出."""
    if prev_td is None:
        return block_meta(
            source=src, now=now, data_date=data_date, stale_unknown=_CAL_UNKNOWN, note=note
        )
    return block_meta(source=src, now=now, data_date=data_date, expect_data_date=prev_td, note=note)


# ══════════════════════════ query_battle_plan ══════════════════════════


def battle_plan_meta_inputs(conn: Any, plan_date: date) -> dict[str, Any]:
    """判陈旧要的两样:上一交易日 · 当日 `env_intraday_state` 的最后一拍(没有行 ⇒ None)."""
    prev, basis = prev_trading_day(plan_date)
    intraday: dict[str, Any] | None = None
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trade_date, last_at, updated_at FROM env_intraday_state WHERE trade_date = %s",
                (plan_date,),
            )
            r = cur.fetchone()
        intraday = dict(r) if r else None
    except Exception:  # noqa: BLE001 · 读不到 ⇒ 当缺(meta 标 not_collected)
        intraday = None
    return {"prev_td": prev, "prev_td_basis": basis, "intraday": intraday}


def equity_as_of(basis: str, now: datetime) -> tuple[datetime | None, str | None]:
    """当下权益的**实际**截点(按口径取最坏情形)+ 一句口径注(回修 12).

    - 「实时价」⇒ now(注 None)
    - 「… · 缓存 ≤N 秒」⇒ now − N 秒(缓存里的值最旧 N 秒)
    - 「实时价(部分退持仓表现价)」· 「持仓表现价 …」⇒ now − 15 分钟(部分或全部持仓用 15 分钟一刷的表现价)
    - 认不出 ⇒ (None, 原因)
    """
    import re

    b = basis or ""
    if "持仓表现价" in b:
        return now - timedelta(minutes=HOLDINGS_PRICE_AGE_MIN), (
            f"权益口径「{b}」:有持仓用的是持仓表现价(最多 {HOLDINGS_PRICE_AGE_MIN} 分钟旧)⇒ 截点按最旧算,不是此刻的实时价"
        )
    m = re.search(r"缓存\s*≤\s*(\d+)\s*秒", b)
    if b.startswith("实时价") and m:
        return now - timedelta(seconds=int(m.group(1))), (
            f"权益口径「{b}」:进程内缓存的值(最旧 {m.group(1)} 秒)⇒ 截点按最旧算"
        )
    if b == "实时价":
        return now, None
    return None, f"权益口径「{b or '未知'}」认不出截点"


def battle_plan_block_meta(
    snap: Mapping[str, Any],
    *,
    plan_date: date,
    now: datetime,
    prev_td: date | None,
    prev_td_basis: str = "trade_calendar",
    intraday: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """`gear` · `gear.plan` · `floors` · `floors.loss_gate` · `market_state` 五块的元信息(纯函数)."""
    out: dict[str, dict[str, Any]] = {}
    gear = snap.get("gear") or {}
    env_as_of = _d(gear.get("env_as_of"))
    if env_as_of is None and gear.get("machine") is None:
        out["gear"] = block_meta(
            source="env_gear_daily",
            now=now,
            missing="not_collected",
            note="机器锚没有任何一行可读(20:01 market_panorama 没写)",
        )
    else:
        for_today = bool(gear.get("machine_for_today"))
        out["gear"] = block_meta(
            source="env_gear_daily(机器锚 · 读口宽松读)",
            now=now,
            data_date=env_as_of,
            stale=not for_today,
            note=None if for_today else "服务今天的那一行缺 ⇒ machine 是更早一行(别当今天的读)",
        )
    if snap.get("has_plan"):
        out["gear.plan"] = block_meta(
            source="battle_plan_daily(夜庭档 · 盘中有效档)",
            now=now,
            data_date=plan_date,
            stale=False,
        )
    else:
        out["gear.plan"] = block_meta(
            source="battle_plan_daily",
            now=now,
            missing="not_collected",
            note="当日没有作战计划行 ⇒ night / effective / cap_pct 为空(不是「没定档」)",
        )
    floors = snap.get("floors") or {}
    basis = str(floors.get("equity_basis") or "")
    today = _cnow(now).date()
    if plan_date == today:
        ao, why = equity_as_of(basis, _cnow(now))
        if ao is None:
            out["floors"] = block_meta(
                source=f"desk_floors.live_equity · {basis or '口径未知'}",
                now=now,
                data_date=plan_date,
                stale=True,
                note=why,
            )
        else:
            out["floors"] = block_meta(
                source=f"desk_floors.live_equity · {basis}",
                now=now,
                data_date=plan_date,
                as_of=ao,
                fresh_minutes=EQUITY_FRESH_MIN,
                note=why,
            )
    else:
        no_row = "无收盘权益行" in basis
        out["floors"] = block_meta(
            source=basis or "account_equity_daily",
            now=now,
            data_date=plan_date,
            stale=no_row,
            note="那天没有收盘权益行 ⇒ 当日盈亏 / 停手线读数与那天对不上" if no_row else None,
        )
    if intraday is None:
        out["floors.loss_gate"] = block_meta(
            source="env_intraday_state",
            now=now,
            missing="not_collected",
            note="当日没有盘中状态行(读数作业没跑 / 还没开盘)⇒ 盘中锁读数缺,不是「没锁」",
        )
    else:
        last = intraday.get("last_at") or intraday.get("updated_at")
        out["floors.loss_gate"] = block_meta(
            source="env_intraday_state(读数作业 5 分钟一拍)",
            now=now,
            data_date=intraday.get("trade_date") or plan_date,
            as_of=last,
            # 当日:按保鲜分钟判(午休 / 收盘后不计 · trading_session);历史日:那天最后一拍就是终值
            **({"fresh_minutes": INTRADAY_FRESH_MIN} if plan_date == today else {"stale": False}),
        )
    ms = snap.get("market_state")
    if not ms:
        out["market_state"] = block_meta(
            source="market_state_daily",
            now=now,
            missing="not_collected",
            note=f"{plan_date} 之前没有市场状态行(20:04 market_state 没写)",
        )
    else:
        out["market_state"] = _nightly(
            "market_state_daily(plan_date 之前最近一个数据日)",
            now=now,
            data_date=_d(ms.get("trade_date")),
            prev_td=prev_td,
        )
    return out


def _cnow(now: datetime) -> datetime:
    return now.replace(tzinfo=_CN_TZ) if now.tzinfo is None else now.astimezone(_CN_TZ)


# ══════════════════════════ query_quick_review ══════════════════════════

#: (块名, 取块的路径, 来源一句)
_QR_BLOCKS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("money.game", ("money", "game"), "stock_game_state_daily(≤ 请求日最近一行)"),
    ("money.persona", ("money", "persona"), "chip_persona_daily(≤ 请求日最近一行)"),
    ("money.consensus", ("money", "consensus"), "stock_consensus_daily(≤ 请求日最近一行)"),
    ("driver", ("driver",), "stock_main_driver_daily(≤ 请求日最近一行)"),
    ("price.night", ("price", "night"), "stock_structure_price(asof_kind=night 最近一行)"),
)


def _dig(row: Mapping[str, Any], path: tuple[str, ...]) -> Any:
    cur: Any = row
    for p in path:
        if not isinstance(cur, Mapping):
            return None
        cur = cur.get(p)
    return cur


def quick_review_block_meta(
    one: Mapping[str, Any],
    *,
    as_of_date: date,
    now: datetime,
    prev_td: date | None,
    prev_td_basis: str = "trade_calendar",
) -> dict[str, dict[str, Any]]:
    """快审包一只票的块级元信息(纯函数)· 夜版块数据日早于「请求日的上一交易日」⇒ 陈旧(W0-SPEC §1.1 夜版判法)."""
    out: dict[str, dict[str, Any]] = {}
    for name, path, src in _QR_BLOCKS:
        blk = _dig(one, path)
        if not blk:
            out[name] = block_meta(
                source=src,
                now=now,
                missing="not_collected",
                note="这一块没读到(没有行或读失败 · 见 missing[])",
            )
            continue
        out[name] = _nightly(src, now=now, data_date=_d(blk.get("trade_date")), prev_td=prev_td)
    # 🔴 回修 12:现价结构表(盘中 · 当日 live 行)按保鲜分钟判(午休 / 收盘后不计)
    live = _dig(one, ("price", "live"))
    live_src = "stock_structure_price(asof_kind=live · 当日最近一行)"
    if not live or live.get("asof") is None:
        out["price.live"] = block_meta(
            source=live_src,
            now=now,
            missing="not_collected",
            note="当日没有现价结构行(盘中还没算 / 不在面上)",
        )
    else:
        out["price.live"] = block_meta(
            source=live_src,
            now=now,
            data_date=as_of_date,
            as_of=live.get("asof"),
            **(
                {"fresh_minutes": LIVE_PRICE_FRESH_MIN}
                if as_of_date == _cnow(now).date()
                else {"stale": False}
            ),
        )
    el = one.get("elastic") or {}
    el_dd = _d(el.get("data_date"))
    el_src = "daily_basic_daily(≤ 请求日最近一行)"
    if el_dd is None:
        out["elastic"] = block_meta(
            source=el_src,
            now=now,
            missing="not_collected",
            note="流通市值 / 换手没有 daily_basic 行(板幅 · ATR · β 另有来源)",
        )
    else:
        out["elastic"] = _nightly(el_src, now=now, data_date=el_dd, prev_td=prev_td)
    ls = one.get("line_state") or {}
    ls_dd = _d(ls.get("as_of")) if ls else None
    ls_src = (
        "board_lifecycle.line_state_reading(主线页 · 主驱动板块态 · as_of = 两者里较旧的数据日)"
    )
    if not ls or ls_dd is None:
        out["line_state"] = block_meta(
            source=ls_src,
            now=now,
            missing="not_collected" if not ls else "unknown",
            note="缝合主线与主驱动板块态都没读到(line_state.as_of 为 null)⇒ 读不到 ≠ 不在退潮",
        )
    else:
        out["line_state"] = _nightly(ls_src, now=now, data_date=ls_dd, prev_td=prev_td)
    return out


# ══════════════════════════ query_event_calendar ══════════════════════════


def event_calendar_meta_inputs(conn: Any, today: date) -> dict[str, Any]:
    """日历最后一次写入的时刻(全表 · 研判场每晚写)+ 上一交易日."""
    prev, basis = prev_trading_day(today)
    last = None
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT max(GREATEST(created_at, COALESCE(updated_at, created_at))) AS t FROM event_calendar"
            )
            last = (cur.fetchone() or {}).get("t")
    except Exception:  # noqa: BLE001 · 读不到 ⇒ 当没写过
        last = None
    return {"prev_td": prev, "prev_td_basis": basis, "last_written_at": last}


def event_calendar_block_meta(
    events: list[Any],
    *,
    now: datetime,
    prev_td: date | None,
    last_written_at: Any,
    prev_td_basis: str = "trade_calendar",
) -> dict[str, dict[str, Any]]:
    """`events` 块的元信息(纯函数):数据日 = 日历最后一次写入的北京日 · 早于上一交易日 ⇒ 陈旧(研判场那晚没写)。

    窗口内一条都没有 ⇒ `missing='not_collected'`:窗口内没有机器日程行也没有研判场写的事件 ≠ 没事(读口说明原句)。
    """
    if isinstance(last_written_at, datetime):
        t = last_written_at
        last_day: date | None = (t.astimezone(_CN_TZ) if t.tzinfo else t).date()  # 北京日
    else:
        last_day = _d(last_written_at)
    src = "event_calendar(研判场 record_event_calendar 写 · 数据日 = 最后一次写入)"
    if not events:
        return {
            "events": block_meta(
                source=src,
                now=now,
                data_date=last_day,
                missing="not_collected",
                note="窗口内没有事件 —— 机器日程与研判场都没写这几天的事 ≠ 没事",
            )
        }
    if last_day is None:
        return {
            "events": block_meta(source=src, now=now, stale=True, note="日历最后一次写入时刻读不到")
        }
    return {"events": _nightly(src, now=now, data_date=last_day, prev_td=prev_td)}
