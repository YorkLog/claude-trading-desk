"""快核上下文装载(DEC-283 · 0-LLM)· 把 PG 与实时行情装成 `quick_check.FloorContext`.

判据全在 `src/core/quick_check.py`(纯函数);本模块只回答「现在的事实是什么」,并把每一处降级写进 `ctx.notes`
(回执 / 卡面会印)—— **读不到的一律给 None(未知态),由快核按「买入侧拒」处理,不在这里猜一个数**。

| 事实 | 来源 |
|---|---|
| 现金 | `accounts.cash`(成交事务已扣 · A 股当日卖出所得当日可用) |
| 在途占用 | `desk_directives` 今日已发、未回应、未成交的买入指令金额(快核 facts.amount) |
| 持仓 / 成本 | `holdings`(long · closed_at IS NULL)|
| ~~持仓来源(自主 / 系统)~~ | 🪦 DEC-332 §5.3(2026-11-11):全部持仓都是系统管的仓 ⇒ 快核不再读 `v_holding_origin`(只留作历史标签) |
| 实时价 / 涨跌停价 | `ifind_realtime.quotes`(目标票 + 全部持仓 · 一次取)· 失败 ⇒ 持仓退 `holdings.current_price`、目标票 = 未知 |
| 档位 | `effective_gear_of`:当日计划行 `gear_effective`(夜里定档 + 盘中改档 · 来历 `court`)· 计划行不在 / 没定档 ⇒ `env_gear_daily` 服务当日的 `machine_gear`(来历 `machine_anchor` · 行为表二)· 都读不到 ⇒ None |
| 在途指令的哪本账 | `desk_directives.book_effective`(写口核过引用之后的那一本 · 挂单成交前重核按它过闸 · DEC-341)|
| 持仓剧本 | `holding_scripts_asof`:当日计划行没有某只持仓的剧本 ⇒ 回退到最近一份带它的计划行(至多 `HOLDING_SCRIPT_LOOKBACK_TD` 个交易日 · 带剧本日期) |
| 市场亏钱闸 · 盘中锁(键 `quick_gate`) | `env_intraday_state.quick_gate_hit`(锁存 · 相邻两拍亏钱信号 0 个机器放 · 2026-11-16 R1 `env.loss_gate`)· 09:45 后仍无行 ⇒ None |
| 市场亏钱闸 · 开盘锁(键 `ice_lock`) | `env_gear_daily.quick_gate_close`(for_trade_date = 今日)∧ 没放(计划行 `ice_lock` ∨ `env_intraday_state` 放行记录 · `open_lock_released`) |
| 停手线 | `account_equity_daily` 昨收 / 上周收盘 vs 当下权益 · 剔本金流(`capital_flows`) |
| 所认对象的状态(DEC-341) | `object_state(conn, line_key, as_of)`:对象 = 五行第 ① 行(没有五行 ⇒ 在途指令那张 ⇒ 归属线 `homes_asof`)· `reason:` 读 `line_tick_5min` 最新一拍(≤ 此刻 · 过期 = 读不到)/ 开盘前读夜里那一半 · `board:` / `cluster:` 同一套行(包 B1)· `event:` 不适用 ⇒ 快核取第 ① 行 ∪ 归属线 ∪ 所在簇最严的那个(`object_state_strict`):题材簇 / 原因词线派发确认拦(可改判)· 板块派发确认必答读数不拦(12-03 B-14)· 待分流 / 读不到必答 |
| 同一对象计数 | `same_line_codes`:持仓 ∪ 今日已发未作废未否决的买入指令(在途 + 已买)里,买入对象与本单第 ① 行同一个对象的票(12-03 B-14 · 各自最近一张五行买入的第 ① 行 · 没有 ⇒ 归属线 `homes_asof` · 簇内成员线并成一个) |
| 开关 | `config/desk_guards.yaml`(读不到 ⇒ 全开)|

⚠️ DEC-283 钦定(2026-10-11)· 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, overload

import yaml
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.quick_check import (
    WEEK_STOP_PCT,
    FloorContext,
    HoldingRow,
)
from src.core.time_utils import _CN_TZ as CN_TZ
from src.core.time_utils import now_cn
from src.db.cited_readings import BOARD_STRENGTH_KEY as _BOARD_STRENGTH_KEY
from src.db.desk_fill import FS_FILLED, FS_RESTING

logger = get_logger("db")

ROOT = Path(__file__).resolve().parents[2]
GUARDS_PATH = ROOT / "config" / "desk_guards.yaml"
#: 盘中读数 job 首轮 09:35 · 过了这个时刻还没有当日行 ⇒ 快闸状态按未知(本条与下一条判据五件登 `constant_registry` · M032)
QUICK_GATE_EXPECT_HHMM = "09:45"
#: 交易时段内盘中读数(快闸)超过这么多分钟没更新 ⇒ 按未知态(午休 11:30~13:10 不核 · 读数 job 午休不跑)
QUICK_GATE_STALE_MIN = 15

QuoteFn = Callable[[list[str]], dict[str, dict[str, Any]]]


def load_switches(path: Path | None = None) -> dict[str, Any]:
    """`config/desk_guards.yaml` · 读不到 ⇒ {}(= 全开 · 应急开关缺失不等于关底线)."""
    p = path or GUARDS_PATH
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_floors · 开关表读不到 ⇒ 全开 · {e!s:.120}")
        return {}
    return data if isinstance(data, dict) else {}


def floor_switches(path: Path | None = None) -> dict[str, bool]:
    raw = load_switches(path).get("floors") or {}
    return {str(k): bool(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def route_switch(name: str, path: Path | None = None) -> bool:
    raw = load_switches(path).get("routes") or {}
    if not isinstance(raw, dict):
        return True
    return bool(raw.get(name, True))


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _default_quotes(codes: list[str]) -> dict[str, dict[str, Any]]:
    from src.fetch.ifind_realtime import quotes

    return quotes(codes)


def _one(conn: Any, sql: str, params: tuple | dict) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row else None


def _all(conn: Any, sql: str, params: tuple | dict) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def battle_plan_row(conn: Any, plan_date: date) -> dict[str, Any] | None:
    return _one(conn, "SELECT * FROM battle_plan_daily WHERE plan_date = %s", (plan_date,))


#: 行为表二「缺持仓剧本」:当日计划行里没有某只持仓的剧本 ⇒ 往回找最近一份带它的计划行,至多这么多个交易日(含当日)
HOLDING_SCRIPT_LOOKBACK_TD = 5


def machine_anchor_row(conn: Any, d: date) -> dict[str, Any] | None:
    """`env_gear_daily` 服务 `d` 的机器锚(最新一份 as_of_date)· 读不到 ⇒ None."""
    return _one(
        conn,
        "SELECT for_trade_date, as_of_date, machine_gear, machine_cap_pct, quick_gate_close "
        "FROM env_gear_daily WHERE for_trade_date = %s ORDER BY as_of_date DESC LIMIT 1",
        (d,),
    )


# rule:night.missing_forms
def effective_gear_of(
    plan: dict[str, Any] | None, anchor: dict[str, Any] | None
) -> tuple[str | None, str | None]:
    """有效档与来历(纯函数 · 行为表二 · 快核上下文与账户卡同一个函数)⇒ (档, 来历).

    当日计划行在且定了档 ⇒ (`gear_effective`, `court`);否则机器锚(`env_gear_daily.machine_gear`)在 ⇒ (它, `machine_anchor`);
    两头都读不到 ⇒ (None, None)(快核按未知态拒买)。盘中改档只改计划行,机器锚是夜里那份。
    """
    if plan and plan.get("gear_effective"):
        return str(plan["gear_effective"]), "court"
    if anchor and anchor.get("machine_gear"):
        return str(anchor["machine_gear"]), "machine_anchor"
    return None, None


# rule:night.missing_forms
def holding_scripts_asof(
    conn: Any,
    codes: list[str] | set[str] | frozenset[str],
    d: date,
    *,
    lookback_td: int = HOLDING_SCRIPT_LOOKBACK_TD,
) -> tuple[dict[str, dict[str, Any]], bool]:
    """每只持仓的持仓剧本(行为表二「缺持仓剧本」)⇒ ({码: {script, plan_date, fallback}}, 有没有读到任何计划行).

    先取当日计划行;当日没有这只的剧本 ⇒ 往回找最近一份带它的计划行(含当日至多 `lookback_td` 个交易日 · 走交易日历 ·
    日历取不到 ⇒ 只看当日,不按周末推)。`fallback=True` = 用的是之前那一份(调用方把剧本日期印出来)。
    """
    from src.mcp_shared.trading_session import prev_trading_day

    want = sorted({str(c) for c in codes if c})
    if not want:
        return {}, False
    lo = d
    for _ in range(max(0, int(lookback_td) - 1)):
        p = prev_trading_day(lo)
        if p is None:
            break
        lo = p
    rows = _all(
        conn,
        "SELECT plan_date, holdings_scripts FROM battle_plan_daily WHERE plan_date <= %s AND plan_date >= %s "
        "ORDER BY plan_date DESC",
        (d, lo),
    )
    opened = _cycle_open_dates(conn, want)
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        for h in r.get("holdings_scripts") or []:
            c = str((h or {}).get("code") or "")
            # 🔴 W4d 回修 F9(评审 P13):只读这段持仓开仓之后的剧本 —— 剧本日期(服务的交易日)须晚于开仓日;
            #    清掉又买回的票不读上一段的旧剧本(当天那份写于前一晚 · 同日清掉再买回时也属于上一段)
            o = opened.get(c)
            # 开仓日晚于评估日 = 数据对不上(不可能的形态 · 造数据 / 时钟错)⇒ 不筛,照旧按票码取
            if o is not None and o <= d and r["plan_date"] <= o:
                continue
            if c in want and c not in out:
                out[c] = {
                    "script": h,
                    "plan_date": r["plan_date"],
                    "fallback": r["plan_date"] != d,
                }
    return out, bool(rows)


def _cycle_open_dates(conn: Any, codes: list[str]) -> dict[str, date]:
    """每只在场持仓**这一段**的开仓日(北京 · `cycle_opened_at` · 旧行退 `first_added_at`)· 读不到 ⇒ 空(不筛)."""
    try:
        with conn.transaction():  # 保存点:读失败不弄脏调用方的事务
            rows = _all(
                conn,
                "SELECT code, max(COALESCE(cycle_opened_at, first_added_at)) AS opened FROM holdings "
                "WHERE code = ANY(%s) AND closed_at IS NULL AND quantity_shares > 0 GROUP BY code",
                (list(codes),),
            )
    except Exception as e:  # noqa: BLE001 · 读不到开仓日 ⇒ 照旧按票码取(只少这一层筛)
        logger.warning(f"desk_floors · 持仓开仓日读不到 · {type(e).__name__}: {e!s:.80}")
        return {}
    out: dict[str, date] = {}
    for r in rows:
        v = r.get("opened")
        if isinstance(v, datetime):
            out[str(r["code"])] = (
                (v if v.tzinfo else v.replace(tzinfo=CN_TZ)).astimezone(CN_TZ).date()
            )
        elif isinstance(v, date):
            out[str(r["code"])] = v
    return out


def exit_holding_codes(scripts: dict[str, dict[str, Any]], any_plan: bool) -> frozenset[str] | None:
    """DEC-288 ②:持仓剧本里 `thesis_holds` 明确为 false 的仓(庭判要清)· 一份计划行都读不到 ⇒ None(判不出 · 不拦).

    剧本按 `holding_scripts_asof` 的回退取(当日没有这只 ⇒ 最近一份带它的)。"""
    if not any_plan:
        return None
    return frozenset(
        c for c, x in scripts.items() if (x.get("script") or {}).get("thesis_holds") is False
    )


def equity_baselines(conn: Any, account_id: str, d: date) -> dict[str, Any]:
    """停手线基准:昨收权益(d 之前最近一行)· 上周最后交易日收盘权益 · 两段之间的本金流."""
    prev = _one(
        conn,
        "SELECT trade_date, equity FROM account_equity_daily WHERE account_id = %s AND trade_date < %s "
        "ORDER BY trade_date DESC LIMIT 1",
        (account_id, d),
    )
    monday = d - timedelta(days=d.weekday())
    wk = _one(
        conn,
        "SELECT trade_date, equity FROM account_equity_daily WHERE account_id = %s AND trade_date < %s "
        "ORDER BY trade_date DESC LIMIT 1",
        (account_id, monday),
    )
    if not wk:
        # 🔴 全盘复盘 12-03 B-8 ⑥(M031):账户本周才有权益行(上周末之前没有任何一行)≠ 数缺 ⇒ 周基准取本周最早那一行
        #    (本周累计从账户第一次有权益量起);真缺 = 一行都没有 ⇒ 基准空 ⇒ 快核判未知拒(与当日停手线同一处置)
        wk = _one(
            conn,
            "SELECT trade_date, equity FROM account_equity_daily WHERE account_id = %s AND trade_date >= %s "
            "AND trade_date < %s ORDER BY trade_date ASC LIMIT 1",
            (account_id, monday, d),
        )
    prev_d = prev.get("trade_date") if prev else None
    wk_d = wk.get("trade_date") if wk else None
    flow_today = _one(
        conn,
        "SELECT COALESCE(sum(amount), 0) AS s FROM capital_flows WHERE account_id = %s "
        "AND flow_date > %s AND flow_date <= %s",
        (account_id, prev_d or d - timedelta(days=1), d),
    )
    flow_week = _one(
        conn,
        "SELECT COALESCE(sum(amount), 0) AS s FROM capital_flows WHERE account_id = %s "
        "AND flow_date > %s AND flow_date <= %s",
        (account_id, wk_d or monday - timedelta(days=1), d),
    )
    week_flows = _all(
        conn,
        "SELECT flow_date, COALESCE(sum(amount), 0) AS s FROM capital_flows WHERE account_id = %s "
        "AND flow_date > %s AND flow_date <= %s GROUP BY flow_date ORDER BY flow_date",
        (account_id, wk_d or monday - timedelta(days=1), d),
    )
    week_rows = _all(
        conn,
        "SELECT trade_date, equity, capital_flow FROM account_equity_daily WHERE account_id = %s "
        "AND trade_date >= %s AND trade_date < %s ORDER BY trade_date",
        (account_id, monday, d),
    )
    return {
        "prev_date": prev.get("trade_date") if prev else None,
        "prev_equity": _f(prev.get("equity")) if prev else None,
        "week_base_date": wk.get("trade_date") if wk else None,
        "week_base_equity": _f(wk.get("equity")) if wk else None,
        "flow_today": _f((flow_today or {}).get("s")) or 0.0,
        "flow_week": _f((flow_week or {}).get("s")) or 0.0,
        "week_rows": week_rows,
        "week_flows": week_flows,
    }


def pnl_vs(base: float | None, now_eq: float | None, flow: float) -> float | None:
    """(当下权益 − 基准 − 期间本金流)÷(基准 + 期间入金)(纯函数 · 停手线口径 · capital-aware).

    🔴 DEC-332 §N(2026-11-11 · 现金改 N 万的入金):分子剔本金流(入金不算收益 · 原样);分母原为「基准」⇒ 小账户大入金
    (昨收权益几百元 + 当天入金 N 万)时一笔几千元的亏损被除成 −500%、停手线当天必锁。入金也是当天在场的本金 ⇒ 分母加上
    期间**入金**(出金不减分母:基准里那部分钱确实在场过 · 与净值 `flow_aware_day_return` 分母 + max(inflow, 0) 同口径)。
    """
    if base is None or base <= 0 or now_eq is None:
        return None
    return (now_eq - base - flow) / (base + max(float(flow or 0.0), 0.0))


@overload
def week_stop_active(
    b: dict[str, Any], now_eq: float | None, *, strict: Literal[False] = False
) -> bool: ...
@overload
def week_stop_active(
    b: dict[str, Any], now_eq: float | None, *, strict: Literal[True]
) -> bool | None: ...


# rule:floors.stop_lines
def week_stop_active(
    b: dict[str, Any], now_eq: float | None, *, strict: bool = False
) -> bool | None:
    """本周累计 ≤ −12% ⇒ 下调一档到周末:当下 ∨ 本周任一日终曾触及(锁存到周末).

    周基准权益缺:读数面(缺省)⇒ False 照旧印「未触发」;`strict=True`(快核装上下文 · `week_stop_state`)⇒ None 判未知
    (🔴 全盘复盘 12-03 B-8 ⑥ · M031:与当日停手线「昨收权益缺 ⇒ 判不出 ⇒ 买入侧拒」同一个处置;修前快核也按 False 放行 ·
    两条停手线对缺数处置相反)。"""
    base = b.get("week_base_equity")
    if base is None or base <= 0:
        return None if strict else False
    flows = b.get("week_flows")
    flow_cum = 0.0
    for r in b.get("week_rows") or []:
        if flows is None:  # 旧调用方没给逐日本金流 ⇒ 退回行内 capital_flow
            flow_cum += _f(r.get("capital_flow")) or 0.0
        else:
            flow_cum = sum(
                _f(f.get("s")) or 0.0 for f in flows if f.get("flow_date") <= r.get("trade_date")
            )
        p = pnl_vs(base, _f(r.get("equity")), flow_cum)
        if p is not None and p <= WEEK_STOP_PCT:
            return True
    p_now = pnl_vs(base, now_eq, b.get("flow_week") or 0.0)
    return p_now is not None and p_now <= WEEK_STOP_PCT


def week_stop_state(b: dict[str, Any], now_eq: float | None) -> bool | None:
    """本周停手线三态(快核用 · B-8 ⑥):True 触发 · False 未触发 · None 周基准缺 = 未知."""
    return week_stop_active(b, now_eq, strict=True)


#: 线表最新一拍多久算过期(连续竞价分钟 · 读数字典 `line.line_state` 的保鲜分钟数取不到时用它 · 5 分钟一拍 × 2 + 余量)
LINE_SNAPSHOT_STALE_MIN = 12

_SQL_LINE_TICK_LATEST = (
    "SELECT line_key, tick_ts, tick_kind, line_name, line_state, state_classes, n_sealed, cell_missing "
    "FROM line_tick_5min WHERE trade_date = %s AND line_key = %s AND tick_ts <= %s "
    "ORDER BY tick_ts DESC LIMIT 1"
)


# rule:phase.line_state
# rule:etf.wide_line_leg
def etf_home_key(code: str, hot: set[str] | None = None) -> str | None:
    """ETF → 映射表里的归属线键(`config/etf_line_map.yaml` · P2 读口 `src.core.etf_line_map.etf_lines`)· 纯读 · 不是 ETF / 模块或映射缺 ⇒ None.

    映射到多条线 ⇒ 先取 `hot`(昨夜派发 / 待分流的线键)里的那条,否则取第一条。"""
    from src.core.board_rules import is_etf_code

    if not is_etf_code(code):
        return None
    try:
        from src.core import etf_line_map as _m  # type: ignore[attr-defined,unused-ignore]

        keys = [str(k) for k in (_m.etf_lines(str(code)) or []) if k]
    except Exception as e:  # noqa: BLE001 · 映射读口未合入 / 文件缺 ⇒ 不归线(不猜)
        logger.warning(
            f"desk_floors · ETF 映射表读不到 {code} ⇒ 不归线(线状态底线按无归属线 · 不拦)· {type(e).__name__}: {e!s:.80}"
        )
        return None
    if not keys:
        return None
    return next((k for k in keys if k in (hot or set())), keys[0])


# rule:desk.home_line_override
def home_line_of(conn: Any, code: str, n: datetime) -> tuple[str | None, str | None, list[str]]:
    """一只票此刻归哪条线(唯一取法 `home_line.homes_asof` · 执行官当天的裁定当下生效)⇒ (线键, 线名, notes).

    没有归属线 ∧ 是 ETF ⇒ 按映射表归映射线(`etf_home_key`);都没有 ⇒ (None, None)。"""
    from src.fetch.home_line import homes_asof

    notes: list[str] = []
    home = homes_asof(conn, [code], n).get(str(code))
    ck = getattr(home, "cluster_key", None) if home is not None else None
    if ck:
        return str(ck), getattr(home, "cluster_name", None), notes
    ck_etf = etf_home_key(code)
    if ck_etf:
        notes.append(f"ETF {code} 按映射表归属线 {ck_etf}")
        return ck_etf, None, notes
    return None, None, notes


_SQL_REGULAR_TICK_LANDED = "SELECT 1 AS x FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' AND tick_ts <= %s LIMIT 1"


def _line_state_fresh_min() -> float:
    """线状态这条读数的保鲜分钟数(读数字典 `line.line_state.fresh_minutes` · 与 `_tick_stale` 同一个数)."""
    from src.core.reading_dictionary import fresh_minutes

    return float(fresh_minutes("line.line_state") or LINE_SNAPSHOT_STALE_MIN)


def night_half_cutoff(d: date) -> datetime:
    """取夜里那一半的回退截止时刻(北京):开盘 09:30 + 线状态保鲜分钟数 · 过了还没有常规拍 ⇒ 今天线表没出."""
    from datetime import time as _time

    return datetime.combine(d, _time(9, 30), tzinfo=CN_TZ) + timedelta(
        minutes=_line_state_fresh_min()
    )


def regular_tick_landed(conn: Any, d: date, n: datetime) -> bool:
    """当天截至此刻有没有落过一拍常规线表(竞价那一拍不判线状态 · W2a)."""
    return _one(conn, _SQL_REGULAR_TICK_LANDED, (d, n)) is not None


def line_tick_latest(conn: Any, d: date, line_key: str, n: datetime) -> dict[str, Any] | None:
    """`line_tick_5min` 里这条线截至此刻的最新一拍 · 没有 ⇒ None."""
    return _one(conn, _SQL_LINE_TICK_LATEST, (d, line_key, n))


def _tick_stale(tick_ts: Any, n: datetime) -> bool:
    """最新一拍过没过期(只数连续竞价分钟 · 午休不算 · 收盘后当晚不算)."""
    from src.mcp_shared.trading_session import session_minutes_between

    if tick_ts is None:
        return True
    t = tick_ts.replace(tzinfo=CN_TZ) if tick_ts.tzinfo is None else tick_ts
    return session_minutes_between(t, n) > _line_state_fresh_min()


#: 🔴 DEC-341 · 对象状态的闭集(`object_state` · 快核 `leader_break` 读 · 规则 `gates.default_block_overridable`)
OBJECT_STATES: tuple[str, ...] = (
    "normal",
    "pending_split",
    "distribution",
    "reaccumulate",
    "unknown",
    "not_tracked",
    "not_applicable",
)
#: 线表 `line_state` / 夜里那一半的态 ⇒ 对象状态
_LINE_TO_OBJECT_STATE: dict[str, str] = {
    "ok": "normal",
    "pending_split": "pending_split",
    "distribute_confirmed": "distribution",
    "unknown": "unknown",
    "pending": "pending_split",
    "distribute": "distribution",
    "reclaim": "reaccumulate",
}
OBJECT_STATE_CN: dict[str, str] = {
    "normal": "正常",
    "pending_split": "待分流",
    "distribution": "派发确认",
    "reaccumulate": "再吸筹",
    "unknown": "状态读不到",
    "not_tracked": "本轮没有状态表",
    "not_applicable": "单票事件没有对象状态",
}


def _obj(
    state: str,
    source: str,
    detail: str | None,
    notes: list[str],
    *,
    machine_state: str | None = None,
    ruling: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """`object_state` 的返回形状(包 A 定的四键不变 · 包 B1 加并排的机器初判与裁定信息):
    `{state, source, detail, notes, machine_state, ruled_by, ruled_at, ruling_id, valid_until, rejudge_due}`."""
    r = ruling or {}
    return {
        "state": state,
        "source": source,
        "detail": detail,
        "notes": notes,
        "machine_state": machine_state
        if machine_state is not None
        else (None if ruling else state),
        "ruled_by": r.get("ruled_by"),
        "ruled_at": r.get("ruled_at"),
        "ruling_id": r.get("id"),
        "valid_until": r.get("valid_until"),
        "rejudge_due": bool(r.get("rejudge_due")) if ruling else False,
    }


_SQL_OBJ_TICK_LATEST = (
    "SELECT line_key, tick_ts, tick_kind, line_name, line_state, machine_state, state_classes, n_sealed, "
    "cell_missing FROM line_tick_5min WHERE trade_date = %s AND line_key = %s AND tick_kind = 'regular' "
    "AND tick_ts <= %s ORDER BY tick_ts DESC LIMIT 1"
)
_SQL_OBJ_PREV_DAY_LAST = (
    "SELECT machine_state, tick_ts FROM line_tick_5min WHERE trade_date = %s AND line_key = %s "
    "AND tick_kind = 'regular' AND machine_state IS NOT NULL ORDER BY tick_ts DESC LIMIT 1"
)


def _machine_of(
    conn: Any, lk: str, as_of: datetime, notes: list[str]
) -> tuple[str, str, str | None]:
    """机器初判(一把尺的落库值)⇒ (状态, 出处, 一句)· 读不到 = unknown.

    当天有常规拍 ⇒ 线表 ≤ 此刻最近一拍(过期 = 读不到)的 `machine_state`(旧行没有 ⇒ 旧列 `line_state` 翻译);
    当天第一拍常规线表之前(开盘 09:30 + 保鲜分钟以内 · 含竞价窗)⇒ 夜里那一半(原因词线 = `night_line_states` 收盘那一拍的结论 ·
    簇 / 板块 = 上一交易日最后一拍);过了这个时刻还没有常规拍 = 读不到。"""
    d = as_of.date()
    name = lk.split(":", 1)[1] if ":" in lk else lk
    try:
        with conn.transaction():  # savepoint:读失败不毒化外层事务
            landed = regular_tick_landed(conn, d, as_of)
            row = _one(conn, _SQL_OBJ_TICK_LATEST, (d, lk, as_of)) if landed else None
    except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 读不到(必答 · 不拒)
        notes.append(f"线状态读失败({type(e).__name__}: {e!s:.80})")
        return "unknown", "line_tick_5min", f"{name} · 线状态读失败"
    if not landed:
        if as_of >= night_half_cutoff(d):
            notes.append(
                f"今天线表没出:过了 {night_half_cutoff(d):%H:%M}(开盘 09:30 + 线状态保鲜 "
                f"{_line_state_fresh_min():g} 分钟)仍没有一拍常规线表"
            )
            return "unknown", "line_tick_5min", f"{name} · 今天线表没出"
        if lk.startswith("reason:"):
            from src.fetch.line_facts import night_line_states

            try:
                ls = night_line_states(conn, {"trade_date": d, "as_of": as_of})
            except Exception as e:  # noqa: BLE001 · 读不到 ⇒ unknown
                ls = {"ok": False, "error": f"{type(e).__name__}: {e!s:.80}"}
            if not ls.get("ok"):
                notes.append(f"今天第一拍常规线表还没落 · 夜里那一半读不到({ls.get('error')})")
                return "unknown", "night_half", f"{name} · 夜里那一半线状态读不到"
            m = (ls.get("memos") or {}).get(lk)
            st = str(getattr(m, "state", None) or "")
            if st not in ("normal", "pending_split", "distribution", "reaccumulate"):
                st = _LINE_TO_OBJECT_STATE.get(
                    str((ls.get("night") or {}).get(lk) or "ok"), "normal"
                )
        else:
            from src.fetch.line_facts import prev_trading_day

            try:
                with conn.transaction():
                    pd_ = prev_trading_day(conn, d)
                    r = _one(conn, _SQL_OBJ_PREV_DAY_LAST, (pd_, lk)) if pd_ else None
            except Exception as e:  # noqa: BLE001 · 昨夜那一拍读不到 ⇒ unknown(必答 · 不抛)
                notes.append(
                    f"今天第一拍常规线表还没落 · 昨夜最后一拍读不到({type(e).__name__}: {e!s:.60})"
                )
                return "unknown", "night_half", f"{name} · 昨夜最后一拍线状态读不到"
            st = str((r or {}).get("machine_state") or "normal")
            if st == "unknown":
                st = "normal"
        return (
            st,
            "night_half",
            None
            if st == "normal"
            else f"{name} · {OBJECT_STATE_CN[st]}(机器初判 · 昨夜收盘判出 · 今天第一拍常规线表还没落)",
        )
    if row is None:
        notes.append(f"线表 line_tick_5min 今天没有 {lk} 截至 {as_of:%H:%M} 的行")
        return "unknown", "line_tick_5min", f"{name} · 线表这一拍缺"
    nm = row.get("line_name") or name
    if _tick_stale(row.get("tick_ts"), as_of):
        notes.append(f"线表 {lk} 最新一拍 {row.get('tick_ts')} 已过期")
        return "unknown", "line_tick_5min", f"{nm} · 线表最新一拍过期"
    st = str(row.get("machine_state") or "") or _LINE_TO_OBJECT_STATE.get(
        str(row.get("line_state") or "unknown"), "unknown"
    )
    if st not in OBJECT_STATE_CN:
        st = "unknown"
    if st == "normal":
        return st, "line_tick_5min", None
    cls = " · ".join(
        f"{c.get('class')} {c.get('reading')}"
        for c in (row.get("state_classes") or [])
        if isinstance(c, dict)
    )
    at = row.get("tick_ts")
    at_s = at.astimezone(CN_TZ).strftime("%H:%M") if isinstance(at, datetime) else str(at)
    return (
        st,
        "line_tick_5min",
        f"{nm} · {OBJECT_STATE_CN[st]}(机器初判 · 线表 {at_s} 那一拍"
        + (f" · {cls}" if cls else "")
        + ")",
    )


# rule:phase.line_state
# rule:gates.default_block_overridable
# rule:judge.machine_initial_model_final
# rule:desk.line_count_two_snaps(线状态读线表那一拍 · 过期 ⇒ 读不到)
def object_state(conn: Any, line_key: str | None, as_of: datetime) -> dict[str, Any]:
    """五行第 ① 行所认对象此刻的状态 ⇒ `{state, source, detail, notes, machine_state, ruled_by, ruled_at, ruling_id,
    valid_until, rejudge_due}`(读失败不抛 · 读不到 = `unknown`)。

    🔴 DEC-341 · 包 B1 组 B4:**读状态只有一个入口** —— 有效的模型裁定(`line_state_ruling` · 裁定人再改 / 当晚复盘 /
    重判触发之前)⇒ 用它(`source='model'` · 机器初判另列 `machine_state`);没有 ⇒ 机器初判(`source` = 机器出处
    `line_tick_5min` / `night_half`)。模型裁定有效期内机器初判怎么变都不动 `state`(机器不悄悄改回)。
    三类对象(`reason:` · `cluster:` · `board:`)同一个取法;`event:` / 空 ⇒ `not_applicable`。"""
    lk = str(line_key or "").strip()
    kind = lk.split(":", 1)[0] if ":" in lk else ""
    notes: list[str] = []
    if kind == "event" or not lk:
        return _obj("not_applicable", "event" if lk else "none", None, notes)
    if kind not in ("reason", "cluster", "board"):
        return _obj("unknown", "none", f"{lk} · 认不出的对象键", notes)
    mstate, msrc, mdetail = _machine_of(conn, lk, as_of, notes)
    ruling = None
    try:
        from src.db.line_state_ruling import effective_ruling

        with conn.transaction():
            ruling = effective_ruling(conn, lk, as_of)
    except Exception as e:  # noqa: BLE001 · 裁定读不到 ⇒ 按机器初判(如实记)
        notes.append(f"状态裁定读不到({type(e).__name__}: {e!s:.60})⇒ 按机器初判")
    if ruling:
        st = str(ruling["state"])
        name = lk.split(":", 1)[1]
        at = ruling.get("ruled_at")
        at_s = at.astimezone(CN_TZ).strftime("%H:%M") if isinstance(at, datetime) else str(at)
        detail = (
            f"{name} · {OBJECT_STATE_CN.get(st, st)}(模型裁定 · {ruling.get('ruled_by')} {at_s} · "
            f"机器初判 {OBJECT_STATE_CN.get(mstate, mstate)})"
        )
        return _obj(st, "model", detail, notes, machine_state=mstate, ruling=ruling)
    return _obj(mstate, msrc, mdetail, notes, machine_state=mstate)


#: 对象状态的严重度(快核取最严的那个 · 派发确认 > 待分流 > 读不到 > 其余)·
#:   🔴 12-03 B-14:同是派发确认,默认拦的那几类(题材簇 · 原因词线 · `quick_check.DISTRIBUTION_DEFAULT_BLOCK_KINDS`)压过板块
#:   (板块派发确认只是必答读数)—— 第 ① 行认板块、归属线却是派发确认的原因词线 ⇒ 照拦并点名归属线(`_severity_of`)
_STATE_SEVERITY: dict[str, int] = {"distribution": 3, "pending_split": 2, "unknown": 1}
#: 默认拦的派发确认(题材簇 · 原因词线)的严重度
_SEVERITY_DISTRIBUTION_BLOCK = 4


def _severity_of(key: str, state: str) -> int:
    """一个对象此刻状态的严重度(纯函数)· 派发确认按对象类别分两档:默认拦的类 4 · 板块(必答读数)3。"""
    from src.core.quick_check import DISTRIBUTION_DEFAULT_BLOCK_KINDS

    if state == "distribution" and str(key).split(":", 1)[0] in DISTRIBUTION_DEFAULT_BLOCK_KINDS:
        return _SEVERITY_DISTRIBUTION_BLOCK
    return _STATE_SEVERITY.get(state, 0)


_ROLE_CN = {"line1": "第 ① 行认的", "home": "归属线", "cluster": "所在题材簇"}


# rule:gates.default_block_overridable
def _object_candidates(
    conn: Any, code: str, object_key: str | None, as_of: datetime, notes: list[str]
) -> list[tuple[str, str]]:
    """这只票的一笔买入牵涉到的对象 ⇒ [(对象键, 角色 line1 / home / cluster)]:第 ① 行认的 ∪ 此刻的归属线 ∪ 所在的有效题材簇
    (去重 · 读不到的那一路如实记进 `notes`)· `object_state_strict` 与「改判后 30 分钟内买入」的标记同一份名单."""
    cands: list[tuple[str, str]] = []
    if object_key:
        cands.append((object_key, "line1"))
    home: str | None = None
    try:
        with conn.transaction():
            home, _hn, _hnotes = home_line_of(conn, code, as_of)
    except Exception as e:  # noqa: BLE001 · 归属读不到 ⇒ 只看第 ① 行(如实记)
        notes.append(f"归属读失败({type(e).__name__}: {e!s:.60})")
    if home and home not in {k for k, _r in cands}:
        cands.append((home, "home"))
    ck = _cluster_key_of(conn, code, as_of, home, notes)
    if ck and ck not in {k for k, _r in cands}:
        cands.append((ck, "cluster"))
    return cands


# rule:gates.default_block_overridable
def rejudged_objects(conn: Any, code: str, object_key: str | None, as_of: datetime) -> list[str]:
    """这笔买入牵涉到的对象里,哪几个的状态在此前 30 分钟内被模型改判过(`line_state_ruling.rejudged_recently`)⇒ 对象键清单.

    规则 `gates.default_block_overridable`:「改判之后 30 分钟内在同一对象上买入」在指令账记 `price_trace.rejudged_within_30m`,
    每日对账单列一类 —— 只是读数,不拦(读失败 ⇒ 当没有)。名单与快核取最严对象状态用的是同一份(第 ① 行 ∪ 归属线 ∪ 题材簇):
    换个对象认绕不开这一格。"""
    from src.db.line_state_ruling import rejudged_recently

    k1 = str(object_key or "").strip() or None
    return [
        k
        for k, _r in _object_candidates(conn, code, k1, as_of, [])
        if rejudged_recently(conn, k, as_of)
    ]


# rule:phase.line_state
# rule:gates.default_block_overridable
# rule:desk.home_line_override
def object_state_strict(
    conn: Any, code: str, object_key: str | None, as_of: datetime
) -> dict[str, Any] | None:
    """快核用的对象状态 = **最严的那个**(DEC-341 · 主会话补 · 三天重放第 1 条漏洞):「第 ① 行认的对象」∪「这只票此刻的归属线」∪
    「它所在的有效题材簇」各取 `object_state`,派发确认 > 待分流 > 其余(🔴 12-03 B-14:同是派发确认,题材簇 / 原因词线 > 板块 ·
    `_severity_of`);归属线 / 簇只在它们是派发确认或待分流时才压过第 ① 行
    (读不到的归属线不加码)。返回形状 = `object_state` + `trigger_key`(哪个对象触发)· `trigger_role`(line1 / home / cluster)·
    `candidates`([{key, role, state, source}])· `detail` 点名触发对象(如「归属线 reason:算力 派发确认 · 第 ① 行认的是 board:人工智能」)。
    换个对象认(`board:` / `event:`)不改归属、不改判就从被拦的线里出来 —— 堵住;要买,要么改判那个对象的状态(≥2 条本对象读数 ·
    留痕),要么正式改归属(record_line_ruling 归属项)。都认不出 ⇒ None。"""
    k1 = str(object_key or "").strip() or None
    notes: list[str] = []
    cands = _object_candidates(conn, code, k1, as_of, notes)
    if not cands:
        return None
    got: list[tuple[str, str, dict[str, Any]]] = [
        (k, r, object_state(conn, k, as_of)) for k, r in cands
    ]
    base = got[0]
    best = base
    for k, r, o in got[1:]:
        sev = _severity_of(k, str(o["state"]))
        if sev >= 2 and sev > _severity_of(best[0], str(best[2]["state"])):
            best = (k, r, o)
    k, r, o = best
    out = dict(o)
    out["notes"] = [*notes, *(n for _k, _r, oo in got for n in (oo.get("notes") or []))]
    out["trigger_key"] = k
    out["trigger_role"] = r
    out["candidates"] = [
        {"key": kk, "role": rr, "state": oo["state"], "source": oo.get("source")}
        for kk, rr, oo in got
    ]
    if r != "line1" and k1:
        out["detail"] = (
            f"{_ROLE_CN[r]} {k} {OBJECT_STATE_CN.get(str(o['state']), o['state'])} · 第 ① 行认的是 {k1}"
            + (f" · {o.get('detail')}" if o.get("detail") else "")
        )
    elif r != "line1":
        out["detail"] = f"{_ROLE_CN[r]} {k} {OBJECT_STATE_CN.get(str(o['state']), o['state'])}" + (
            f" · {o.get('detail')}" if o.get("detail") else ""
        )
    return out


# rule:phase.line_state
# rule:phase.distribute_primary_cluster
# rule:desk.home_line_override
def line_state_live(
    conn: Any, code: str, n: datetime, quote_fn: QuoteFn | None = None
) -> tuple[bool | None, str | None, list[str]]:
    """本票归属线此刻是不是待分流 / 派发确认 ⇒ (是 / False 否或无线 / None 判不出, 文案, notes) · `quote_fn` 只为旧签名留着.

    🔴 DEC-341:快核不再读它(快核按五行所认对象读 `object_state` · 待分流不拦、派发确认拦);这里只剩改归属写口
    (`line_ruling` · 把票从待分流 / 派发线改出去要硬事实)一个读方 —— 判法就是 `object_state` 对归属线那一次,不另算。
    """
    ck, _cname, notes = home_line_of(conn, code, n)
    if ck is None:
        return False, None, notes
    o = object_state(conn, ck, n)
    notes += list(o.get("notes") or [])
    st = o["state"]
    if st in ("pending_split", "distribution"):
        return True, o.get("detail"), notes
    if st == "unknown":
        return None, o.get("detail"), notes
    return False, None, notes


# ══ 🔴 DEC-341 · 谁在推(五行第 ① 行可认的对象 · 规则 `desk.who_is_pushing`)══════════════════════════

#: S0 板块强度榜(`intraday_analysis` · `task_id='s0_readings_5min'`)的任务名 · 板块对象的此刻强弱从这里读
S0_TASK_ID = "s0_readings_5min"
#: 板块强度榜的读数键(读数字典 `market.board_strength_top` · 五行第 ① 行认板块 / 单票事件时引它 · 按「在榜」核 ·
#:   唯一一份在 `cited_readings` · 这里只是引用)
BOARD_STRENGTH_KEY = _BOARD_STRENGTH_KEY
_SQL_S0_AT = (
    "SELECT data_layer->>'ts' AS ts, analysis_layer->'sectors' AS sectors FROM intraday_analysis "
    "WHERE date = %s AND task_id = %s AND (data_layer->>'ts')::timestamptz <= %s "
    "ORDER BY (data_layer->>'ts')::timestamptz DESC, id DESC LIMIT 1"
)
_SQL_BOARDS_OF = (
    "SELECT DISTINCT m.concept_code AS board FROM ths_concept_member m "
    "WHERE m.code = %s AND right(m.concept_code, 3) = '.TI' AND left(m.concept_code, 3) IN ('881', '885', '886')"
)


def s0_tops(sectors: Any) -> dict[str, dict[str, Any]]:
    """S0 一拍的 `sectors` ⇒ {板块名: {code, rank, kind, up_share, med_pct}}(纯函数 · 概念榜与行业榜各自排 · 两榜都在取靠前的名次 ·
    与 `line_pulse.board_tops` 同一个读法)."""
    sec = sectors if isinstance(sectors, dict) else {}
    cols = list(sec.get("columns") or [])
    idx = {c: i for i, c in enumerate(cols)}
    out: dict[str, dict[str, Any]] = {}
    for kind in ("industry_top", "concept_top"):
        for rank, row in enumerate(sec.get(kind) or [], start=1):
            if not isinstance(row, list | tuple):
                continue
            get = lambda c, row=row: row[idx[c]] if c in idx and idx[c] < len(row) else None  # noqa: E731
            name = str(get("name") or "").strip()
            if not name:
                continue
            if name not in out or rank < out[name]["rank"]:
                out[name] = {
                    "code": get("code"),
                    "rank": rank,
                    "kind": kind,
                    "up_share": get("up_share"),
                    "med_pct": get("med_pct"),
                }
    return out


def s0_round_at(
    conn: Any, d: date, n: datetime
) -> tuple[datetime | None, dict[str, dict[str, Any]]]:
    """S0 板块强度榜截至此刻最近一拍 ⇒ (那一拍的时刻, 榜 `s0_tops`)· 今天还没有一拍 ⇒ (None, {})."""
    r = _one(conn, _SQL_S0_AT, (d, S0_TASK_ID, n))
    if not r:
        return None, {}
    try:
        ts = datetime.fromisoformat(str(r.get("ts")))
    except (TypeError, ValueError):
        return None, {}
    return ts, s0_tops(r.get("sectors"))


def _s0_fresh_min() -> float:
    """板块强度榜这条读数的保鲜分钟数(读数字典 `market.board_strength_top.fresh_minutes` · 缺 ⇒ 线表同一个数)."""
    from src.core.reading_dictionary import fresh_minutes

    return float(fresh_minutes(BOARD_STRENGTH_KEY) or LINE_SNAPSHOT_STALE_MIN)


# rule:desk.who_is_pushing
def object_keys_of(conn: Any, code: str, as_of: datetime) -> dict[str, Any]:
    """这只票此刻可认的「谁在推」对象 ⇒ `{reason, cluster, boards, boards_at, etf_lines, notes}`.

    - `reason`:原因词线(唯一取法 `home_line_of` → `home_line.homes_asof` · ETF 无归属线 ⇒ 映射表那条线)· 没有 ⇒ None
    - `cluster`:题材簇(包 B1 填实):核心池里没删掉的 ∪ 归属线是某个有效簇的成员线 ⇒ `'cluster:<簇码>'`;都不是 ⇒ None
    - `boards`:这只票所属的同花顺行业 / 概念板块(`ths_concept_member` · 段 881 / 885 / 886 · ETF 按映射表 `ths_boards`)里,
      此刻在板块强度榜(S0 最近一拍 · 超过保鲜分钟按读不到)上的那些 ⇒ `['board:<板块名>', …]`;
      三只恐慌宽基(`BETA_REBOUND_ETFS`)= 它跟踪的宽基指数 `board:<指数名>`(`config/etf_index_map.yaml` · 不看强度榜)
    - `etf_lines`:行业 ETF 映射表里它映射的每一条原因词线(`reason` 只取第一条 · 映射表的线都算它的线)· 非 ETF ⇒ []
    读不到的格给 None / [] 并在 `notes` 写原因(不拦 · 归属核对按「认不上」处理)。"""
    from src.core.board_rules import BETA_REBOUND_ETFS, is_etf_code

    notes: list[str] = []
    ck, _cname, n1 = home_line_of(conn, code, as_of)
    notes += n1
    if code in BETA_REBOUND_ETFS:
        from src.core.etf_index_map import index_code_of

        idx = index_code_of(code)
        if not idx.index_name:
            notes.append(f"{code} 在宽基映射表里读不到跟踪的指数名")
        return {
            "reason": ck,
            "cluster": None,
            "boards": [f"board:{idx.index_name}"] if idx.index_name else [],
            "boards_at": None,
            "etf_lines": [],
            "notes": notes,
        }
    etf_lines: list[str] = []
    if is_etf_code(code):
        try:
            from src.core.etf_line_map import etf_lines as _etf_lines

            etf_lines = [str(k) for k in _etf_lines(code) if k]
        except Exception as e:  # noqa: BLE001 · 映射表读不到 ⇒ 只剩归属线
            notes.append(f"ETF 映射表读不到({type(e).__name__})")
    ts, tops = s0_round_at(conn, as_of.date(), as_of)
    boards: list[str] = []
    if ts is None:
        notes.append("S0 板块强度榜今天截至此刻没有一拍 ⇒ 板块对象认不出")
    elif session_minutes(ts, as_of) > _s0_fresh_min():
        notes.append(f"S0 板块强度榜最近一拍 {ts:%H:%M} 已超龄 ⇒ 板块对象认不出")
    else:
        mine: set[str] = set()
        try:
            with conn.transaction():
                mine = {str(r["board"]) for r in _all(conn, _SQL_BOARDS_OF, (code,))}
        except Exception as e:  # noqa: BLE001 · 板块成分读不到 ⇒ 板块对象认不出(如实记)
            notes.append(f"板块成分读不到({type(e).__name__})")
        if is_etf_code(code):
            try:
                from src.core.etf_line_map import etf_map

                mine |= {str(b) for b in (etf_map().get(str(code)) or {}).get("ths_boards") or []}
            except Exception as e:  # noqa: BLE001 · 映射表读不到 ⇒ ETF 只剩原因词线
                notes.append(f"ETF 映射表读不到({type(e).__name__})")
        boards = sorted(
            f"board:{name}" for name, t in tops.items() if str(t.get("code") or "") in mine
        )
    return {
        "reason": ck,
        "cluster": _cluster_key_of(conn, code, as_of, ck, notes),
        "boards": boards,
        "boards_at": ts.isoformat() if ts else None,
        "etf_lines": etf_lines,
        "notes": notes,
    }


def _cluster_key_of(
    conn: Any, code: str, as_of: datetime, home_key: str | None, notes: list[str]
) -> str | None:
    """这只票此刻所在的有效题材簇(核心池没删掉的 ∪ 归属线是簇的成员线)⇒ `'cluster:<簇码>'` | None(读不到如实记)."""
    try:
        from src.db.theme_cluster import cluster_of_code

        with conn.transaction():
            return cluster_of_code(conn, code, as_of, home_line_key=home_key or "")
    except Exception as e:  # noqa: BLE001 · 簇读不到 ⇒ 认不上簇(归属核对按认不上)
        notes.append(f"题材簇读不到({type(e).__name__})")
        return None


def session_minutes(a: datetime, b: datetime) -> float:
    from src.mcp_shared.trading_session import session_minutes_between

    t = a.replace(tzinfo=CN_TZ) if a.tzinfo is None else a
    return float(session_minutes_between(t, b))


#: 同线计数里「今日已买」认哪些成交状态:在途(没核过 / 挂着)∪ 已成交 —— 取成交状态常量集(与 CHECK 同一份),不写字面量。
#: 🔴 W4d 回修 F3:修前写成排除 `('expired', 'voided')`,而合法值是 `expired_unfilled`(`'expired'` 不在 CHECK 集)⇒
#:    当日失效的单(首封封死那种)仍占同线名额;撤回(`withdrawn`)的单靠决策作废才被排除。
_TODAY_BUY_LIVE_STATUSES: tuple[str, ...] = (FS_RESTING, FS_FILLED)
_SQL_TODAY_BUY_CODES = (
    "SELECT DISTINCT dd.code FROM desk_directives dd "
    "JOIN decisions dv ON dv.decision_id = dd.decision_id AND dv.voided_at IS NULL "
    "WHERE dd.trade_date = %s AND dd.action IN ('buy','add','add_50','add_100','conditional_buy') "
    f"AND (COALESCE(dd.user_response, '') <> 'vetoed' OR dd.fill_status = '{FS_FILLED}') "
    "AND (dd.fill_status IS NULL OR dd.fill_status IN ("
    + ", ".join(f"'{x}'" for x in _TODAY_BUY_LIVE_STATUSES)
    + "))"
)


#: 🔴 12-03 B-14 · 同一对象计数认得的第 ① 行对象类别(`event:` 单票事件不是「对象」⇒ 退到归属线)
SAME_OBJECT_KINDS: tuple[str, ...] = ("reason", "cluster", "board")
#: 同一对象计数:持仓 / 今日买单各自的买入对象 = 它最近一张五行买入指令的第 ① 行(持仓只认本持仓周期里的 · 今日买单认今天的)
_SQL_BUY_OBJECTS = (
    "SELECT DISTINCT ON (dd.code) dd.code, dd.basis_readings->'line'->>'line_key' AS line_key "
    "FROM desk_directives dd "
    "JOIN decisions dv ON dv.decision_id = dd.decision_id AND dv.voided_at IS NULL "
    "LEFT JOIN LATERAL (SELECT max(COALESCE(x.cycle_opened_at, x.first_added_at)) AS opened FROM holdings x "
    "  WHERE x.code = dd.code AND x.closed_at IS NULL) h ON true "
    "WHERE dd.code = ANY(%(codes)s) AND dd.action IN ('buy','add','add_50','add_100','conditional_buy') "
    "AND COALESCE(dd.basis_readings->'line'->>'line_key', '') <> '' "
    f"AND (COALESCE(dd.user_response, '') <> 'vetoed' OR dd.fill_status = '{FS_FILLED}') "
    "AND (dd.fill_status IS NULL OR dd.fill_status IN ("
    + ", ".join(f"'{x}'" for x in _TODAY_BUY_LIVE_STATUSES)
    + ")) AND dd.trade_date <= %(d)s "
    "AND dd.trade_date >= COALESCE((h.opened AT TIME ZONE 'Asia/Shanghai')::date, %(d)s) "
    "ORDER BY dd.code, dd.created_at DESC"
)


def _same_object_key(k: str | None) -> str | None:
    """第 ① 行键能不能当同一对象计数的对象(纯函数)· `reason:` / `cluster:` / `board:` ⇒ 原样;`event:` / 空 / 认不出 ⇒ None."""
    s = str(k or "").strip()
    if ":" not in s or not s.split(":", 1)[1].strip():
        return None
    return s if s.split(":", 1)[0] in SAME_OBJECT_KINDS else None


# rule:line.same_line_max
# rule:desk.home_line_override
def same_line_codes(
    conn: Any,
    code: str,
    n: datetime,
    held: list[str] | set[str],
    object_key: str | None = None,
) -> tuple[str | None, frozenset[str], int, list[str]]:
    """同一对象计数(`line.same_line_max` · 对每一笔新开)⇒ (本票所在的对象键, 同对象的其它票, 上限, notes).

    🔴 12-03 B-14:**按指令第 ① 行认的对象计**(簇 / 板块 / 原因词线)—— 本单的对象 = `object_key`(五行第 ① 行 · 挂单成交前重核 =
    在途那张的第 ① 行);没给 / 是单票事件 ⇒ 退到这只票此刻的归属线(`homes_asof` · 修前口径)。其它票(持仓 ∪ 今日已发、未作废、
    未被否决的买入指令 · 已成交的否决单照算 · 当日失效的不算)的对象 = 它最近一张五行买入的第 ① 行(持仓只认本持仓周期里的);
    没有五行买入(用户坚持 · 老仓)/ 是单票事件 ⇒ 它此刻的归属线(ETF 按映射表)。
    🔴 DEC-341:原因词线在一个有效的题材簇里 ⇒ **簇内各成员线并成一个对象计**(返回的键是簇键 `cluster:…` · 两边同一个并法);
    簇读不到 ⇒ 按线各算各的并记一句(不拦)。本单认不出对象(没有第 ① 行对象、也没有归属线)⇒ (None, ∅)。"""
    from src.db.battle_plan import SAME_LINE_MAX
    from src.fetch.home_line import homes_asof

    mx = int(SAME_LINE_MAX)
    notes: list[str] = []
    base = _same_object_key(object_key)
    self_home, _nm0, home_notes = home_line_of(conn, code, n)
    if base is None:
        notes = home_notes
        if self_home is None:
            return None, frozenset(), mx, notes
        base = self_home
        if str(object_key or "").strip():
            notes.append(
                f"同一对象计数:第 ① 行 {object_key} 不是簇 / 板块 / 线 ⇒ 按归属线 {self_home} 计"
            )
    by_line: dict[str, str] = {}
    try:
        from src.db.theme_cluster import clusters_by_line

        with conn.transaction():
            by_line = dict(clusters_by_line(conn, n))
    except Exception as e:  # noqa: BLE001 · 簇读不到 ⇒ 按线各算各的(如实记)
        notes.append(f"题材簇读不到({type(e).__name__}: {e!s:.60})⇒ 同线计数按线各算各的")
    obj = by_line.get(base) or base
    if obj != base:
        notes.append(f"同线计数按题材簇合并:{base} 属 {obj}")
    today = {str(r["code"]) for r in _all(conn, _SQL_TODAY_BUY_CODES, (n.date(),))}
    pool = sorted(({str(c) for c in held} | today) - {str(code)})
    if not pool:
        return obj, frozenset(), mx, notes
    bought: dict[str, str] = {}
    try:
        with conn.transaction():
            for r in _all(conn, _SQL_BUY_OBJECTS, {"codes": pool, "d": n.date()}):
                bk = _same_object_key(r.get("line_key"))
                if bk:
                    bought[str(r["code"])] = bk
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 其它票按归属线认(修前口径 · 如实记)
        notes.append(f"其它票的买入对象读不到({type(e).__name__}: {e!s:.60})⇒ 按归属线认")
    # 🔴 评审 money S3(12-04 主会话裁定):同一对象按**并集**认 —— 两只票的「第 ① 行认的对象 ∪ 此刻归属线 ∪ 所在簇」任一相同
    #   即算同一对象(与快核 `object_state_strict` 同一取法:第 ① 行 ∪ 归属线 ∪ 所在簇)· 修前只按第 ① 行比 ⇒ 同一题材两只票
    #   一只写 `board:机器人`、一只写 `reason:人形机器人` 就各算各的(执行官自选对象可绕开上限)
    homes = homes_asof(conn, pool, n) if pool else {}

    def _canon(k: str | None) -> str | None:
        return (by_line.get(k) or k) if k else None

    self_keys = {x for x in (_canon(base), _canon(self_home)) if x}
    peers: set[str] = set()
    for c in pool:
        h = homes.get(c)
        home_k = getattr(h, "cluster_key", None) if h is not None else None
        peer_keys = {
            x for x in (_canon(bought.get(c)), _canon(home_k), _canon(etf_home_key(c))) if x
        }
        if self_keys & peer_keys:
            peers.add(c)
    return obj, frozenset(peers), mx, notes


def reserved_buy_cash(conn: Any, d: date) -> tuple[float, int]:
    """今日已发出、未回应、未成交的买入指令占用 · 返 (金额, 其中新开仓条数)."""
    amt, n_new, _codes, _by_code = _pending_buys(conn, d)
    return amt, n_new


def pending_new_open_codes(conn: Any, d: date) -> frozenset[str]:
    """今日已发出、未被否决、未成交的**新开仓**指令的代码(快核计入持仓只数 · 合入前复核 P1-1)."""
    return _pending_buys(conn, d)[2]


def _pending_rows(conn: Any, d: date) -> list[dict[str, Any]]:
    """今日在途买入指令行 `{code, quick_check, book_effective, line_key}`(在途口径只此一份 · 金额 / 新开 / 按账 / 按对象四个读方共用)."""
    return _all(
        conn,
        "SELECT dd.code, dd.quick_check, dd.book_effective, dd.basis_readings->'line'->>'line_key' AS line_key "
        "FROM desk_directives dd "
        # 2026-10-23:被改挂取代(作废)的旧指令不算在途(评审 HIGH-1 · 否则改价买单被旧单的占用拦住)·
        # 🔴 #1017(2026-10-26):执行官撤回的指令同一个作废口径(`desk_act.withdraw_directive` 写 voided_at)⇒ 一并不算
        #    (10-26 929050cb 撤回后三张买单回执各多印 128,000 现金缺口就是这里没有撤回口)
        "JOIN decisions dv ON dv.decision_id = dd.decision_id AND dv.voided_at IS NULL "
        # 🔴 2026-10-18(审计 C-12):在途 = 发出 ∧ 未成交 ∧ **未被否决**(followed / no_reply / 未回都占)——
        #    原 `user_response IS NULL` 让「照做了、成交回报还没到」那段时间的单子不算在途,恰是最可能真成交的那笔
        #    ⇒ 下一条买入的现金 / 档位 / 持仓数核多算可用额度(DEC-283「现金含在途」)
        "WHERE dd.trade_date = %s AND COALESCE(dd.user_response, '') <> 'vetoed' "
        "AND dd.action IN ('buy','add','add_50','add_100','conditional_buy') "
        # 🔴 DEC-332 §5.1(2026-11-11):指令自身成交(指令那条决策 actually_executed · 直接成交期机器记 / 人工回报同口径)
        #    与已过期 / 撤回的不再算在途 —— 原写法只认另起的成交行,指令自身成交后持仓里已有这一笔、在途又算一遍(#1158 同病)
        "AND dv.actually_executed IS NOT TRUE "
        "AND (dd.fill_status IS NULL OR dd.fill_status = 'resting') "
        "AND NOT EXISTS (SELECT 1 FROM decisions f WHERE f.stock_code = dd.code "
        "  AND f.decision_class = 'execution' AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at)",
        (d,),
    )


def pending_book_by_code(rows: list[dict[str, Any]]) -> dict[str, str]:
    """在途买入按代码的 `book_effective`(纯函数 · 同一只票不止一张而账不同 ⇒ `trend` · 按严的算 · 旧行没有账 = `trend`)."""
    from src.core.book_basis import BOOK_TREND, BOOKS

    out: dict[str, str] = {}
    for r in rows:
        c = str(r.get("code"))
        b = str(r.get("book_effective") or "").strip()
        b = b if b in BOOKS else BOOK_TREND
        out[c] = b if out.get(c) in (None, b) else BOOK_TREND
    return out


_SQL_ETF_ADV = """
SELECT avg(amount_yuan)::float8 AS adv, count(*) AS n FROM (
  SELECT amount_yuan FROM etf_daily_quotes
  WHERE code = %(code)s AND trade_date < %(before)s AND amount_yuan > 0
  ORDER BY trade_date DESC LIMIT %(lim)s
) t
"""


# rule:sizing.single_cap
def adv20_of(conn: Any, code: str, before: date) -> float | None:
    """这只票今天之前 20 个已收盘交易日的日均成交额(元)· 个股 = `liquidity_share.read_adv`(`daily_quotes.amount`)·
    ETF = `etf_daily_quotes.amount_yuan`(同窗 · 同最少根数)· 不足 ⇒ None."""
    from src.core.board_rules import is_etf_code
    from src.core.liquidity_share import ADV_MIN_DAYS, ADV_WINDOW_DAYS, read_adv

    if not is_etf_code(code):
        return read_adv(conn, code, before)[0]
    r = _one(conn, _SQL_ETF_ADV, {"code": code, "before": before, "lim": ADV_WINDOW_DAYS})
    if not r or r.get("adv") is None or int(r.get("n") or 0) < ADV_MIN_DAYS:
        return None
    return float(r["adv"])


def pending_object_by_code(rows: list[dict[str, Any]]) -> dict[str, str]:
    """在途买入按代码的第 ① 行对象(纯函数 · 五行买入才有 · 同一只票不止一张取最后一张 · 挂单成交前重核按它读对象状态)."""
    out: dict[str, str] = {}
    for r in rows:
        k = str(r.get("line_key") or "").strip()
        if k:
            out[str(r.get("code"))] = k
    return out


def _pending_buys(conn: Any, d: date) -> tuple[float, int, frozenset[str], dict[str, float]]:
    """今日在途买入 ⇒ (金额合计, 新开条数, 新开代码, {代码: 在途金额})· 🔴 集成评审 M1:单只上限要按同码在途算."""
    return _pending_sums(_pending_rows(conn, d))


def _pending_sums(
    rows: list[dict[str, Any]],
) -> tuple[float, int, frozenset[str], dict[str, float]]:
    amt = 0.0
    n_new = 0
    codes: set[str] = set()
    by_code: dict[str, float] = {}
    for r in rows:
        qc = r.get("quick_check") or {}
        a = _f((qc.get("facts") or {}).get("amount"))
        if a:
            amt += a
            by_code[str(r.get("code"))] = by_code.get(str(r.get("code")), 0.0) + float(a)
        if qc.get("purpose") == "new":
            n_new += 1
            codes.add(str(r.get("code")))
    return amt, n_new, frozenset(codes), by_code


def _holding_px(q: dict[str, Any] | None, r: dict[str, Any]) -> float | None:
    """持仓估价:实时价 → 持仓表现价(15 分钟一刷)→ 成本价(快核与底线读数面同一顺序)."""
    return _f((q or {}).get("price")) or _f(r.get("current_price")) or _f(r.get("cost_price"))


def _holding_px_basis(q: dict[str, Any] | None, r: dict[str, Any]) -> str | None:
    """`_holding_px` 取到的是哪一级(12-03 B-6 · 只数上限按市值算 · 退到成本价时印「按成本算」)⇒ quote / holding_table / cost / None."""
    if _f((q or {}).get("price")):
        return "quote"
    if _f(r.get("current_price")):
        return "holding_table"
    if _f(r.get("cost_price")):
        return "cost"
    return None


#: 实时权益的进程内缓存秒数(2026-10-23 评审 HIGH-2:作战面板 5 秒一刷 ⇒ 不缓存就每刷一次打一次实时行情)
LIVE_EQUITY_TTL_SEC = 30
_LIVE_EQUITY_CACHE: dict[str, tuple[float, float, str]] = {}


def live_equity(
    conn: Any,
    account_id: str = "main",
    *,
    quote_fn: QuoteFn | None = None,
    ttl_sec: float = LIVE_EQUITY_TTL_SEC,
) -> tuple[float | None, str]:
    """当下权益(现金 + Σ 股数 × 实时价)· 与快核 `load_context` 同一算法 → (权益, 口径一句) · 读失败 ⇒ (None, 原因).

    🔴 2026-10-23:`query_battle_plan.floors` 原取持仓表价(15 分钟一刷 · 开盘前 = 昨收)⇒ 09:25 竞价把周累计压到 −12.32%,
    快核已降一档拒买,读数面仍印 `week_stop_active=false` · 当日盈亏 0 —— 同一条停手线两个口径。
    进程内缓存 `ttl_sec` 秒(读口 / 面板反复读不重复打行情;快核不走这里,照旧每单现取)。
    """
    import time as _time

    hit = _LIVE_EQUITY_CACHE.get(account_id)
    if quote_fn is None and hit and _time.monotonic() - hit[0] < ttl_sec:
        return hit[1], f"{hit[2]} · 缓存 ≤{int(ttl_sec)} 秒"
    try:
        cash = _f(
            (
                _one(conn, "SELECT cash FROM accounts WHERE account_id = %s", (account_id,)) or {}
            ).get("cash")
        )
        hrows = _all(
            conn,
            "SELECT code, quantity_shares, cost_price, current_price FROM holdings "
            "WHERE account_id = %s AND closed_at IS NULL AND COALESCE(direction, 'long') = 'long'",
            (account_id,),
        )
    except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 调用方退回旧口径(不让整份快照失败)
        logger.warning(
            f"desk_floors · 当下权益读不到(账户现金 / 持仓)⇒ 调用方退回持仓表口径 · {type(e).__name__}: {e!s:.80}"
        )
        return None, f"读失败({type(e).__name__})"
    if cash is None:
        return None, "账户现金缺"
    qmap: dict[str, dict[str, Any]] = {}
    basis = "实时价"
    if hrows:
        try:
            qmap = (quote_fn or _default_quotes)(sorted(str(r["code"]) for r in hrows)) or {}
        except Exception as e:  # noqa: BLE001 · 实时口失败 ⇒ 退持仓表现价(标口径)
            logger.warning(
                f"desk_floors · 当下权益实时价取不到 ⇒ 按持仓表现价算(口径已标)· {type(e).__name__}: {e!s:.80}"
            )
            basis = f"持仓表现价(实时口失败 {type(e).__name__})"
        if basis == "实时价":
            n_live = sum(1 for r in hrows if _f((qmap.get(str(r["code"])) or {}).get("price")))
            if n_live == 0:
                basis = "持仓表现价(实时价全缺)"
            elif n_live < len(hrows):
                basis = "实时价(部分退持仓表现价)"
    mv = sum(
        int(_f(r.get("quantity_shares")) or 0) * (_holding_px(qmap.get(str(r["code"])), r) or 0.0)
        for r in hrows
    )
    eq = cash + mv
    if quote_fn is None:
        _LIVE_EQUITY_CACHE[account_id] = (_time.monotonic(), eq, basis)
    return eq, basis


# rule:env.loss_gate
# 新键 night.missing_forms(行为表二:有效档 · 持仓剧本回退 · 恐慌腿专列)挂这里 · 文本包登记后补 rule 标记
# rule:night.missing_forms
def load_context(
    conn: Any,
    *,
    code: str,
    account_id: str = "main",
    now: datetime | None = None,
    quote_fn: QuoteFn | None = None,
    guards_path: Path | None = None,
    object_key: str | None = None,
) -> FloorContext:
    """装快核上下文(读失败 ⇒ 该项 None + notes · 不抛).

    `object_key` = 五行第 ① 行所认对象(写口给);没给(用户坚持 · 挂单成交前重核)⇒ 这只票在途指令那张的对象 ⇒ 都没有 = 归属线。"""
    n = now or now_cn()
    d = n.date()
    hhmm = n.strftime("%H:%M")
    notes: list[str] = []

    cash_row = _one(conn, "SELECT cash FROM accounts WHERE account_id = %s", (account_id,))
    cash = _f((cash_row or {}).get("cash"))
    if cash is None:
        notes.append("账户现金缺(accounts.cash 为空)")

    hrows = _all(
        conn,
        # 🔴 2026-11-16(B 路追加):「本周期哪天开的」= COALESCE(cycle_opened_at, first_added_at)(`holdings.py` 同一写法)——
        #   first_added_at 跨周期不变(清仓后再买回同一只票不更新)⇒ 今天重开一只以前持有过的票原先不算当日新开
        "SELECT code, quantity_shares, cost_price, current_price, first_added_at, "
        "COALESCE(cycle_opened_at, first_added_at) AS opened_at FROM holdings "
        "WHERE account_id = %s AND closed_at IS NULL AND COALESCE(direction, 'long') = 'long'",
        (account_id,),
    )
    codes = sorted({code, *(str(r["code"]) for r in hrows)})
    qmap: dict[str, dict[str, Any]] = {}
    try:
        qmap = (quote_fn or _default_quotes)(codes) or {}
    except Exception as e:  # noqa: BLE001 · 实时口失败 ⇒ 持仓退持仓表现价 · 目标票未知
        notes.append(f"实时行情取不到({type(e).__name__})⇒ 持仓按持仓表现价估 · 目标票价未知")
    holdings: dict[str, HoldingRow] = {}
    shares_unknown: set[str] = set()
    for r in hrows:
        c = str(r["code"])
        if _f(r.get("quantity_shares")) is None:
            shares_unknown.add(c)  # B-8 ⑥(M031):股数缺不当 0 · 快核点名拒
        holdings[c] = HoldingRow(
            code=c,
            shares=int(_f(r.get("quantity_shares")) or 0),
            cost_price=_f(r.get("cost_price")),
            price=_holding_px(qmap.get(c), r),
            price_basis=_holding_px_basis(qmap.get(c), r),
        )
    equity = (
        None if cash is None else cash + sum((h.market_value or 0.0) for h in holdings.values())
    )

    _prow = _pending_rows(conn, d)
    reserved, _pending_new, pending_codes, pending_by_code = _pending_sums(_prow)

    plan = battle_plan_row(conn, d)
    envd = machine_anchor_row(conn, d)
    gear, gear_source = effective_gear_of(plan, envd)
    if gear_source == "machine_anchor":
        notes.append(
            f"{d} 作战计划行没有 / 没定档 ⇒ 环境档取机器锚 {gear}(env_gear_daily · 行为表二)"
        )
    elif gear is None:
        notes.append(f"{d} 作战计划行与机器锚都读不到 ⇒ 环境档未知(买入侧拒)")

    st = _one(conn, "SELECT * FROM env_intraday_state WHERE trade_date = %s", (d,))
    if st is None:
        quick_gate: bool | None = None if hhmm >= QUICK_GATE_EXPECT_HHMM else False
        if quick_gate is None:
            notes.append("盘中快闸读数缺(env_intraday_state 无当日行)")
    else:
        quick_gate = bool(st.get("quick_gate_hit"))
        # 🔴 合入前复核 P1-4:09:25:40 竞价全景先建当日行(quick_gate_hit 默认 false)· 盘中读数 job 死了也判「未触发」
        #   = fail-open ⇒ 交易时段内 last_at 超过 QUICK_GATE_STALE_MIN 分钟没更新 ⇒ 未知态(买入侧拒)
        in_session = QUICK_GATE_EXPECT_HHMM <= hhmm <= "15:00" and not ("11:30" <= hhmm < "13:10")
        if not quick_gate and in_session:
            last = st.get("last_at")
            if (
                last is None
                or (n - last.astimezone(n.tzinfo)).total_seconds() > QUICK_GATE_STALE_MIN * 60
            ):
                quick_gate = None
                notes.append(
                    f"盘中快闸读数过期(last_at={last} · 超 {QUICK_GATE_STALE_MIN} 分钟没更新 · 读数 job 可能没跑)"
                )

    if envd is None:
        ice: bool | None = None
        notes.append(f"环境档机器锚缺(env_gear_daily 无服务 {d} 的行)⇒ 冰点锁未知")
    else:
        # 🔴 2026-11-16 R1(`env.loss_gate`):开盘锁的放行记录在计划行 `ice_lock`,或(没有作战计划的交易日)只在
        #   `env_intraday_state.quick_gate_readings.releases`(`open_lock=true`)—— 两处都认,同一个读口
        from src.db.env_gear_store import open_lock_released

        released = open_lock_released((plan or {}).get("ice_lock"), st)
        ice = bool(envd.get("quick_gate_close")) and not released

    b = equity_baselines(conn, account_id, d)
    day_pnl = pnl_vs(b.get("prev_equity"), equity, b.get("flow_today") or 0.0)
    if day_pnl is None:
        notes.append("昨收权益缺(account_equity_daily)⇒ 当日停手线判不出")
    wk_state = week_stop_state(b, equity)
    if wk_state is None:
        notes.append("周基准权益缺(account_equity_daily 上周末行)⇒ 本周停手线判不出")
    wk = bool(wk_state)

    listed = _one(conn, "SELECT count(*) AS n FROM daily_quotes WHERE code = %s", (code,))
    _n_listed = int((listed or {}).get("n") or 0)
    # 合入前复核 P2:日线表无该码 ≠ 新股(可能是数据缺)⇒ None(按非新股核涨跌停 · 实时口没给涨跌停价时只提示)
    listed_days: int | None = _n_listed + 1 if _n_listed > 0 else None
    if listed_days is None:
        notes.append(f"{code} 日线表无行 ⇒ 上市天数未知(按非新股核涨跌停)")

    # 🔴 DEC-341 · 所认对象此刻的状态(`object_state` · 读不到 = unknown · 必答不拒 · 派发确认才拦)
    ok_key = str(object_key or "").strip() or pending_object_by_code(_prow).get(str(code))
    if not ok_key:
        try:
            with conn.transaction():
                ok_key, _hn, _hnotes = home_line_of(conn, code, n)
        except Exception as e:  # noqa: BLE001 · 归属读失败 ⇒ 对象认不出(状态读不到 · 必答)
            ok_key = None
            notes.append(f"归属读失败({type(e).__name__}: {e!s:.80})")
    # 🔴 DEC-341 · 包 B1(主会话补):快核取最严的那个对象状态 —— 第 ① 行认的 ∪ 归属线 ∪ 所在题材簇(换个对象认不再绕过派发确认)
    ost: dict[str, Any] | None
    try:
        with conn.transaction():  # savepoint:里面任何一路读失败都不毒化外层事务(整体评审甲第 7 条)
            ost = object_state_strict(conn, code, ok_key, n)
    except Exception as e:  # noqa: BLE001 · 规则写的是「读不到 ⇒ unknown 必答」,不是把整张单弄成库错
        notes.append(f"对象状态读失败({type(e).__name__}: {e!s:.80})⇒ 读不到")
        ost = _obj("unknown", "none", f"{ok_key or code} · 对象状态读失败", []) if ok_key else None
        if ost is not None:
            ost["trigger_key"], ost["trigger_role"], ost["candidates"] = ok_key, "line1", []
    if ost is not None:
        notes += list(ost.get("notes") or [])

    # 同线计数(持仓 + 在途 + 今日已买 · 同一对象按并集认 · `line.same_line_max`)· 读失败 ⇒ None(未知态 · 新开拒)
    sl_key: str | None = None
    sl_peers: frozenset[str] | None = frozenset()
    sl_max: int | None = None
    try:
        with conn.transaction():
            # 🔴 12-03 B-14:同一对象按指令第 ① 行认的对象计(没有五行 ⇒ 在途那张 ⇒ 归属线 · 与对象状态同一个 ok_key)
            sl_key, sl_peers, sl_max, _sl_notes = same_line_codes(
                conn, code, n, list(holdings), object_key=ok_key
            )
        notes += _sl_notes
    except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 未知态
        sl_peers = None
        notes.append(f"同线计数读失败({type(e).__name__}: {e!s:.80})⇒ 未知态")

    # 持仓剧本(当日没有 ⇒ 回退最近一份 · 行为表二)
    scripts, any_plan = holding_scripts_asof(conn, list(holdings), d)
    for c, x in scripts.items():
        if x.get("fallback"):
            notes.append(f"{c} 持仓剧本取 {x['plan_date']} 那一份(当日计划行没有这只 · 行为表二)")

    # B8 流动性读数分母(只印不拦)+ 🔴 DEC-341 单只上限的成交额那一半 / 持仓只数上限的分母:本票与每只持仓 · 在途新开的
    #   20 日日均成交额(个股 `daily_quotes` · ETF `etf_daily_quotes`)· 读失败 ⇒ None(单只上限只用 25% 那一半 · 不拦)
    adv_by: dict[str, float | None] = {}
    adv_unread: set[str] = set()
    for c in sorted({code, *holdings, *pending_codes}):
        try:
            with conn.transaction():  # savepoint:读失败不毒化外层事务
                adv_by[c] = adv20_of(conn, c, d)
        except Exception as e:  # noqa: BLE001 · 读失败 ≠ 历史不足:记进 `adv20_unread`(本票的 ⇒ 快核按未知态拒)
            adv_by[c] = None
            adv_unread.add(str(c))
            notes.append(f"{c} 20 日日均成交额读失败({type(e).__name__})")
    adv20 = adv_by.get(code)

    ctx = FloorContext(
        trade_date=d.isoformat(),
        hhmm=hhmm,
        equity=equity,
        cash=cash,
        reserved_cash=reserved,
        holdings=holdings,
        quote=qmap.get(code),
        listed_days=listed_days,
        gear_effective=gear,
        gear_source=gear_source,
        pending_new_codes=pending_codes,
        pending_amount_by_code=pending_by_code,
        quick_gate_hit=quick_gate,
        ice_lock_active=ice,
        day_pnl_pct=day_pnl,
        week_stop_active=wk,
        week_stop_unknown=wk_state is None,
        holdings_shares_unknown=frozenset(shares_unknown),
        pending_book_by_code=pending_book_by_code(_prow),
        exit_holding_codes=exit_holding_codes(scripts, any_plan),
        object_key=ok_key or None,
        object_state=None if ost is None else ost["state"],
        object_state_detail=None if ost is None else ost.get("detail"),
        same_line_key=sl_key,
        same_line_peers=sl_peers,
        same_line_max=sl_max,
        switches=floor_switches(guards_path),
        notes=notes,
    )
    # 🔴 新旧混跑(铁律 40.1 · `#934` 同型):MCP 进程启动时已载入的 `quick_check` 可能是没有 `adv20_amount` 字段的旧版,
    #    本模块首次快核才惰性 import 新版 ⇒ 按旧签名构造、事后挂属性(dataclass 非 slots · 旧类也挂得上),新旧任意组合都能跑
    ctx.adv20_amount = adv20
    ctx.adv20_by_code = adv_by
    ctx.adv20_unread = frozenset(adv_unread)
    # 🔴 12-03 B-14:最严状态是哪个对象给的(板块派发确认只是必答读数 · 簇 / 原因词线照拦)· 同一个新旧混跑写法
    ctx.object_trigger_key = None if ost is None else ost.get("trigger_key")
    return ctx


__all__ = [
    "HOLDING_SCRIPT_LOOKBACK_TD",
    "LINE_SNAPSHOT_STALE_MIN",
    "effective_gear_of",
    "holding_scripts_asof",
    "home_line_of",
    "line_state_live",
    "line_tick_latest",
    "machine_anchor_row",
    "same_line_codes",
    "battle_plan_row",
    "equity_baselines",
    "floor_switches",
    "load_context",
    "load_switches",
    "pnl_vs",
    "reserved_buy_cash",
    "route_switch",
    "week_stop_active",
]
