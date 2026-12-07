"""`intraday_readings_job` · 盘中 5 分钟读数写方(0-LLM · DEC-218 追加拍板 ⑧-3 · 阶段 2 步 10b · 2026-09-05).

09:35~11:30 + 13:00~14:55 每 5 分钟(cron `*/5` 9-14 + 入口窗口守卫)+ 09:31 / 09:33 开盘两轮(DEC-303 S2 ·
`job_intraday_readings_open` · 这两轮跳过影子做T):对**四类票**(持仓 ∪ 卖出腿还 armed 的预案票 ∪ 方向内当日点火票 ∪
这一拍的盯盘面〔W2a 组 5 · 当下最强线成员 ∪ 持仓线成员 ∪ 执行官点名 · 原「已确认授权线扩容成员」随梯队退〕)各落一行 `intraday_readings_5min`。
🔴 W2a(DEC-338):每拍拿到全 A 快照即整批落 `market_snapshot_5min`,随后建这一拍的 `line_tick_5min` 与 `line_member_tick`
(`build_tick_facts` · 截至这一刻的纯函数 · 各自保存点)· 弹性入场带(只服务 armed 桶里的 executable 买腿)随买单机器退,本作业不再调。

接替已退役的 `fetch_holdings_5min`(它只存 pct_change,读方只有 `fetch_anomaly_5min`);
`fetch_anomaly_5min` 改读本表(`intraday_readings.snapshot_for_anomaly`)。
D5 步② 的 `intraday_t_zone_job` 与步③ 的十档记录 job **不再单建**,并入本 job。
## 🔴 2026-09-08 两处治本(PLAN B1 / B4-1)

**① 大单组换源** —— 旧主源 mootdx **结构上给不出当日盘中逐笔**(真调 `fetch_large_orders(code, trade_date)`:当日 0 行 / T-1 800 行 · 结构性边界),
返 `[]` 而不抛异常 ⇒ 备源永不被调 ⇒ 实测 **217/217 次 rows=0、零告警**,持续一个多月。
现改走 iFinD 问财**聚合快照**(每轮一次调用返全市场 5,549 行);
`big_net_5m` = 相邻两次快照差分(**已验证问财盘中滚动更新**:3 分钟内 45.4% 的行变化)。
⚠️ `sources` 值从此不许写 `ok:0` —— 「我没取到」与「我知道是零」必须分得开。

**② 十档已接**(同日 · PLAN B4-2)—— 此前 `sources["book"]` 是一句**无条件写死的占位符**,
没有取数代码也没有配额判断;原措辞「L2 配额闸后」里那个闸**不存在**,而它被
`MAP-DATA` / 就绪包 / 两槽终稿当成「已知设计态」引用了一个多月(真实配额:行情池 14.8%、
**实时行情仅调用 122 次** —— 从来不是配额问题)。
现走 `fetch_order_book`(`ths_rq` 十档 · 每轮一次调用多码),派生 0224 就建好、
**从没写过**的 `ask_pressure` / `bid_support` 两列(单位:分钟 = 吃掉一侧挂单要多久)。
⚠️ 收盘后 `bid1 == ask1` 的伪快照会被判掉(见 `compute_book_readings`)。

## 每次 fire 做什么(每步失败只标 `sources`,不拖垮整轮)

1. 取当日涨停池最新槽(`fetch_limit_up_15min` · 部分覆盖)+ 方向成员(`direction_ignition.load_direction_members`)
2. 收三类票 → 桶
3. 每票:5 分钟 bar(fallback 路由 `fetch_intraday`)→ 买盘旺衰组;
   **资金流聚合快照**(`fetch_capital_flow_snapshot` · 每轮**一次**调用覆盖全部票)→ 大单组;
   涨停结构 / 方向 / 市场 / 位置(台账事实)
4. 幂等写入 + 一行 `intraday_analysis` 摘要(18:30 健康计数 + `fetch_anomaly_5min` 上游留痕 · 数据本体在读数表)

5. (DEC-218 ⑩ · 阶段 3 第 0 批)炸板次数与结构位(前高 / 昨高 / 日内高 / VWAP / 开盘 / 昨收 / 前低)从 bar 与日线现算;
   写入后对**持仓票**跑 `shadow_t.run_shadow`:三类影子信号落 `shadow_t_signals`(影子期 · 只记分 · 信息卡随 DEC-288 ② 停推 `CARDS_ENABLED` · 做T 交执行官盘中定)

## DEC-283 第二档 S0(2026-10-12)

- **G14**:点火桶的涨停池并上全池源(`intraday_limit_watch` 快照 st='U' ∪ 本轮全 A 快照封板态)—— 原 15 分钟槽池
  只有首封最早 10 只 ∪ 2 板以上,10 点后才封的首板没有读数行(`intraday_readings.late_seal_pool`)。
- **③e S0 其余读数**:板块强度排序 / 相对板块与指数强度 / 资金与主动大单 5 分钟序列落
  `intraday_analysis(task_id='s0_readings_5min')`(`intraday_s0` · 全 A 快照与问财资金快照用本轮同一份)。

⚠️ 本 job **永不产生判断、永不下单**(红线 8 · DEC-171):读数是事实,读数腿由夜庭挂、扳机核;影子信号是机械条件 + 信息卡,下不下指令归执行官(DEC-332 · 系统不下真实委托)。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from psycopg.rows import dict_row

from src.core.board_rules import limit_pct
from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.db.pool import db_session
from src.fetch import intraday_readings as ir
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 落读数的时间窗(⑧-3 · 原 09:35 起 = 开盘 5 分钟后第一根完整 bar;DEC-303 S2 起 09:31 · 头两轮的 5 分钟 bar 是半根,
#: 读数照落(执行官开盘头 5 分钟不盲)· 14:55 止 = 尾盘扳机前最后一行)
WINDOWS: tuple[tuple[_dt.time, _dt.time], ...] = (
    (_dt.time(9, 31), _dt.time(11, 30)),
    (_dt.time(13, 0), _dt.time(14, 55)),
)
#: DEC-303 S2(2026-10-23):开盘头 5 分钟不盲 —— 09:35 前加两轮(09:31 · 09:33)· `job_intraday_readings_open` 跑
OPEN_EXTRA_MINUTES: tuple[int, ...] = (31, 33)

_SQL_HOLDINGS = (
    "SELECT code, name, quantity_shares, last_buy_date FROM holdings WHERE closed_at IS NULL"
)
_SQL_ARMED = """
SELECT code, trigger_type, value, arm_side, armed_at, stop_price, playbook_id
FROM trigger_ledger
WHERE status = 'armed'
"""
_SQL_LIMIT_LAYER = """
SELECT analysis_layer FROM intraday_analysis
WHERE date = %(d)s AND task_id = 'fetch_limit_up_15min'
ORDER BY created_at DESC LIMIT 1
"""
_SQL_IGNITION_TODAY = """
SELECT DISTINCT code FROM intraday_readings_5min
WHERE trade_date = %(d)s AND 'ignition' = ANY(buckets)
"""
_DOWN_TYPES = ("below",)
_UP_TYPES = ("above", "strength_exit")
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
#: 结构位日线面(⑩-5):前 LEVEL_LOOKBACK_TD 交易日 高 / 低 + 昨高(rn=1)
_SQL_LEVELS = """
SELECT code, high, low, rn FROM (
  SELECT code, high, low,
         row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
  FROM daily_quotes
  WHERE code = ANY(%(codes)s) AND trade_date < %(d)s
) t WHERE rn <= %(n)s
"""


def in_window(t: _dt.time) -> bool:
    """按**分钟**判窗(右端含):调度器实际在 14:55:00.03 触发,带秒比 ⇒ `≤ 14:55:00` 判窗外。

    🔴 2026-10-14 实证:11:30 / 14:55 两轮自上线(`2a1ad1a9` 写明「09:35~14:55 */5」· 18:30 期望 48 轮)起天天被跳过 ⇒
    读数表每天少两轮;影子做T 的 14:55 对照价(`close_1455`)只有 09-08 一天落过、14:50 后的接回信号假设成交价补不上
    ⇒ 「20 个交易日后判升格」的机器账判不了。测试拿整点时刻测,结构上测不出这一类。
    """
    m = t.replace(second=0, microsecond=0)
    return any(a <= m <= b for a, b in WINDOWS)


def limit_price(code: str, name: str | None, prev_close: float | None) -> float | None:
    """涨停价 = 昨收 × (1 + 板别涨跌幅)(`board_rules.limit_pct` 单一真相 · 主板 ST 按生效日期:2026-07-06 起 10% · 未股改 5% · 认不出 ⇒ None 不猜)."""
    if not prev_close or prev_close <= 0:
        return None
    pct = limit_pct(code, name)
    if pct is None or pct <= 0 or pct > 0.5:  # NO_LIMIT / 认不出板 ⇒ 无涨停价
        return None
    return round(prev_close * (1.0 + pct), 2)


def daily_levels(conn: Any, codes: list[str], d: _dt.date) -> dict[str, dict[str, float | None]]:
    """{code: {prev_high, prev_low, yday_high}} · 前 20 交易日高低 + 昨高 · 缺则 None."""
    out: dict[str, dict[str, float | None]] = {}
    if not codes:
        return out
    rows = _rows(conn, _SQL_LEVELS, {"codes": codes, "d": d, "n": ir.LEVEL_LOOKBACK_TD})
    for r in rows:
        c = str(r["code"])
        cell = out.setdefault(c, {"prev_high": None, "prev_low": None, "yday_high": None})
        h, lo = ir._f(r.get("high")), ir._f(r.get("low"))
        if h is not None:
            cell["prev_high"] = h if cell["prev_high"] is None else max(cell["prev_high"], h)
            if int(r.get("rn") or 0) == 1:
                cell["yday_high"] = h
        if lo is not None:
            cell["prev_low"] = lo if cell["prev_low"] is None else min(cell["prev_low"], lo)
    return out


def _rows(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params or {})
        return [dict(r) for r in cur.fetchall()]


#: 快照落库的整拍来源缺省(行都没带 `source` 时用 · 正常档 iFinD 实时口)
SNAPSHOT_DEFAULT_SOURCE = "ifind"


def persist_tick_snapshot(
    conn: Any, snap: dict[str, dict[str, Any]], d: _dt.date, ts: _dt.datetime
) -> dict[str, Any]:
    """这一拍全 A 快照整批落 `market_snapshot_5min`(W2a 组 1 · W0-SPEC §1.3 · 不另调行情口)· 返落库统计.

    自带一层保存点:写库失败只回滚这一步、只记 `degraded`,读数作业照常往下(造异常钉 · `tests/unit/test_w2a_market_snapshot.py`)。
    快照取不到(空)⇒ 不写、`degraded=True`。应急口那一拍 `source` = 应急口来源名(逐行取 · `market_snapshot.persist_snapshot`)。"""
    from src.db.market_snapshot import dominant_source, is_emergency_source, persist_snapshot

    src = dominant_source(snap) or SNAPSHOT_DEFAULT_SOURCE
    out: dict[str, Any] = {
        "rows": 0,
        "source": src,
        "emergency": is_emergency_source(src),
        "degraded": False,
    }
    if not snap:
        out.update(degraded=True, error="empty_snapshot")
        return out
    try:
        with conn.transaction():
            out["rows"] = persist_snapshot(
                conn, snap, trade_date=d, tick_ts=ts, tick_kind="regular", source=src
            )
    except Exception as e:  # noqa: BLE001 · 写库失败不拖垮读数(保存点已回滚这一步)
        out.update(rows=0, degraded=True, error=f"{type(e).__name__}: {e!s:.100}")
        logger.error(f"intraday_readings · 全 A 快照落库失败(读数照落)· {out['error']}")
    return out


# rule:desk.pass_must_record
def build_tick_facts(conn: Any, d: _dt.date, now: _dt.datetime) -> dict[str, Any]:
    """W2a 组 3 / 4(W0-SPEC §1.4):快照落库之后,这一拍的「线 × 时刻」`line_tick_5min` 与线内成员表 `line_member_tick`
    (截至 `now` 的纯函数 + 写自己的表 · 两张同用一份 `load_context`)。

    各自一层保存点:构建 / 写库失败只回滚那一步并记 `error`,读数照落。返 {line_ticks, member_ticks, surface, ctx, error?}
    (`surface` = 这一拍的盯盘面码 · 读数表 `line` 桶由它定)。"""
    out: dict[str, Any] = {
        "line_ticks": 0,
        "member_ticks": 0,
        "surface": set(),
        "line_bucket": set(),
        "named": set(),
        "ctx": None,
    }
    try:
        from src.fetch.line_facts import build_line_ticks, load_context

        with conn.transaction():
            ctx = load_context(conn, d, now)
            res = build_line_ticks(conn, d, now, ctx=ctx)
        out.update(line_ticks=int(res["written"]), ctx=ctx, named=set(ctx.get("named") or {}))
        if (
            res["inputs"].get("night_state_ok") is False
        ):  # 回修 1 · 线状态这一拍全 unknown ⇒ 回执 degraded
            out["night_state_error"] = res["inputs"].get("night_state_error") or "unreadable"
    except Exception as e:  # noqa: BLE001 · 事实层失败不拖垮读数(保存点已回滚)
        out["error"] = f"{type(e).__name__}: {e!s:.100}"
        logger.error(f"intraday_readings · 线 × 时刻构建失败(读数照落)· {out['error']}")
        return out
    try:
        from src.fetch.member_facts import build_member_ticks

        with conn.transaction():
            mres = build_member_ticks(conn, d, now, ctx=ctx, line_rows=res["rows"])
        out["member_ticks"] = int(mres["written"])
        out["surface"] = {str(r["code"]) for r in mres["rows"]}
    except Exception as e:  # noqa: BLE001 · 成员表失败不拖垮读数与线表(保存点已回滚)
        out["error"] = f"member: {type(e).__name__}: {e!s:.100}"
        logger.error(f"intraday_readings · 成员表构建失败(读数照落)· {out['error']}")
        return out
    # 🔴 12-03 B-2:成员表这一拍刚写完 ⇒ 同一个作业事务里补两列(`sealed_recent` 近 3 日封过板 · `entry_fit` 当下能走的入场类别)·
    #   作业出口才提交 ⇒ 战术事件 / 分钟盯盘(② 买点范围读 `entry_fit`)读到这一拍时两列已经在;另一层保存点,失败只记 `entry_fit_error`
    if int(mres.get("written") or 0) > 0:
        try:
            from src.fetch.member_entry_fit import fill_member_entry_fit

            with conn.transaction():
                ef = fill_member_entry_fit(conn, d, mres["tick_ts"])
            out["entry_fit"] = {k: v for k, v in ef.items() if k != "notes"}
            if ef.get("notes"):
                out["entry_fit"]["notes"] = list(ef["notes"])[:3]
        except Exception as e:  # noqa: BLE001 · 两列补不上 ⇒ 读方当「不限」(B-10 现行)· 回执 degraded 看得见
            out["entry_fit_error"] = f"{type(e).__name__}: {e!s:.100}"
            logger.error(
                f"intraday_readings · 成员表两列(sealed_recent / entry_fit)补不上 · {out['entry_fit_error']}"
            )
    try:
        from src.fetch.watch_surface import minute_universe_parts

        # 回修 4 / 追加 ①:`line` 桶 = 最强 10 条线每条线按角色序前 8 只 —— 唯一取法 `watch_surface.minute_universe`
        # (W2b 战术事件引擎同一个函数 · 读刚落的线表与成员表 · 其余成员的读数只走成员表)
        parts = minute_universe_parts(conn, d, now)
        out["line_bucket"] = set(parts["line"])
        out["named"] = set(parts["named"])
    except Exception as e:  # noqa: BLE001 · 名单读不到 ⇒ 线桶空(持仓 / 点名桶照旧由各自来源给)
        out["error"] = f"universe: {type(e).__name__}: {e!s:.100}"
        logger.error(f"intraday_readings · 分钟级名单读不到(读数照落)· {out['error']}")
    return out


def snapshot_receipt_fields(
    stat: dict[str, Any] | None, snap_err: str | None, d: _dt.date
) -> dict[str, Any]:
    """快照落库这一段进作业回执的字段(纯函数 · `note_receipt` 的 degraded / covers_date / 明细键)."""
    st = dict(stat or {})
    if snap_err is not None:
        st = {"rows": 0, "degraded": True, "error": f"fetch:{snap_err}"}
    rows = int(st.get("rows") or 0)
    return {
        "degraded": bool(st.get("degraded")) or rows == 0,
        "covers_date": d if rows > 0 else None,
        "snapshot_rows": rows,
        "snapshot_source": st.get("source"),
        "snapshot_emergency": bool(st.get("emergency")),
        "snapshot_error": st.get("error"),
    }


def _note_receipt(
    stat: dict[str, Any] | None,
    snap_err: str | None,
    d: _dt.date,
    readings_rows: int,
    facts: dict[str, Any] | None = None,
) -> None:
    """作业回执自报(W1a 助手 · 不在装饰器里跑 ⇒ 静默不写):读数行数 · 数据日 · 快照落库行数 / 来源 / 是否应急口 · 事实层行数."""
    from src.db.job_receipts import note_receipt

    f = snapshot_receipt_fields(stat, snap_err, d)
    fx = facts or {}
    note_receipt(
        rows_written=int(readings_rows),
        covers_date=f.pop("covers_date"),
        degraded=f.pop("degraded")
        or bool(fx.get("error"))
        or bool(fx.get("night_state_error"))
        or bool(fx.get("entry_fit_error")),
        source="ifind_realtime.market_snapshot → market_snapshot_5min · line_tick_5min · line_member_tick",
        line_ticks=int(fx.get("line_ticks") or 0),
        member_ticks=int(fx.get("member_ticks") or 0),
        line_bucket_n=len(fx.get("line_bucket") or ()),
        facts_error=fx.get("error"),
        night_state_error=fx.get("night_state_error"),
        entry_fit_rows=int((fx.get("entry_fit") or {}).get("updated") or 0),
        entry_fit_error=fx.get("entry_fit_error"),
        **f,
    )


def collect_codes(
    holdings: list[dict[str, Any]],
    armed: list[dict[str, Any]],
    pool_codes: set[str],
    members_by_direction: dict[str, set[str]],
    *,
    sticky_ignition: set[str] | None = None,
    line_codes: set[str] | None = None,
    named_codes: set[str] | None = None,
) -> dict[str, set[str]]:
    """四类票 → {code: 桶集合}(纯函数 · 一票可属多桶).

    🔴 W2a 组 5:`armed` 桶只收**卖出腿**(`arm_side='sell'` 且有预案血缘)—— 买单来源(活预案票 · 梯队 · fired 买腿)已删;
    `line_codes` = 这一拍当下最强 10 条线**每条线按角色序前 8 只**(回修 4 · 唯一取法 `watch_surface.minute_universe` 的线那一段)进 `BUCKET_LINE`
    (原先是线脉搏确认事件的扩容名单,门槛读梯队转正条件 —— 随梯队 DEC-338 退役;整个盯盘面会把逐票分钟线取数放大到几百只一拍);
    `named_codes` = 执行官当天点名的票进 `BUCKET_NAMED`(持仓照旧在 `BUCKET_HOLDING`)。
    `#689`:`sticky_ignition`(当日已有点火桶行的票)照样进 `BUCKET_IGNITION` —— 炸板掉出池不许停更。
    """
    buckets: dict[str, set[str]] = {}
    for h in holdings:
        buckets.setdefault(str(h["code"]), set()).add(ir.BUCKET_HOLDING)
    for a in armed:
        if a.get("playbook_id") is None:
            continue  # 当日 armed **预案**腿 · 无 plan 血缘的直挂腿不算(DEC-211 载体唯一)
        if a.get("arm_side") != "sell":
            continue  # W2a 组 5:买入腿随买单机器退场 · 卖出腿那一半留
        buckets.setdefault(str(a["code"]), set()).add(ir.BUCKET_ARMED)
    all_members: set[str] = set()
    for m in members_by_direction.values():
        all_members |= m
    for c in (pool_codes & all_members) | (sticky_ignition or set()):
        buckets.setdefault(c, set()).add(ir.BUCKET_IGNITION)
    for c in line_codes or set():
        buckets.setdefault(str(c), set()).add(ir.BUCKET_LINE)
    for c in named_codes or set():
        buckets.setdefault(str(c), set()).add(ir.BUCKET_NAMED)
    return buckets


def position_facts(
    code: str,
    d: _dt.date,
    *,
    holdings_by_code: dict[str, dict[str, Any]],
    armed_by_code: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """位置组(台账事实 · 动作跟窗口走):距 armed 天数 / 止损 / 目标 / 今日可卖(T+1)."""
    out: dict[str, Any] = {}
    legs = armed_by_code.get(code) or []
    days = [
        (d - a["armed_at"].date()).days
        for a in legs
        if a.get("armed_at") is not None and hasattr(a["armed_at"], "date")
    ]
    if days:
        out["days_since_arm"] = max(days)
    stops: list[float] = []
    targets: list[float] = []
    for a in legs:
        if a.get("arm_side") != "sell":
            continue
        v = ir._f(a.get("value"))
        if v is None:
            continue
        tt = str(a.get("trigger_type") or "")
        if tt in _DOWN_TYPES:
            stops.append(v)
        elif tt in _UP_TYPES:
            targets.append(v)
    if stops:
        out["stop"] = min(stops)
    if targets:
        out["target"] = min(targets)
    h = holdings_by_code.get(code)
    if h is not None:
        qty = ir._f(h.get("quantity_shares"))
        locked = h.get("last_buy_date") == d
        out["t1_locked"] = bool(locked)
        out["sellable_shares"] = None if locked else qty
    return out


#: 15 分钟整点那一班先等涨停池当槽落库的上限(秒)· 2026-10-16 同分钟依赖全表扫描:涨停池 `*/15` 与本表 `*/5`
#: 在 :00 / :15 / :30 / :45 同一秒触发,涨停池最慢 3.4 s(98 次)⇒ 那一班的涨停数 / 连板读数落后一槽(15 分钟)
LIMIT_SLOT_WAIT_S = 15.0
_CN_TZ = _dt.timezone(_dt.timedelta(hours=8))
_LIMIT_SLOT_POLL_S = 1.0
_SQL_LIMIT_LATEST_AT = """
SELECT max(created_at) AS t FROM intraday_analysis
WHERE date = %(d)s AND task_id = 'fetch_limit_up_15min'
"""


def wait_limit_slot(
    conn: Any,
    now: _dt.datetime,
    *,
    wait_s: float = LIMIT_SLOT_WAIT_S,
    poll_s: float = _LIMIT_SLOT_POLL_S,
) -> bool:
    """15 分钟整点那一班:等涨停池当槽(created_at ≥ 整点)落库 · 不是整点 / 已落 ⇒ True;等满仍没有 ⇒ False(照用最近一槽)."""
    if now.minute % 15:
        return True
    import time as _time

    nominal = now.replace(second=0, microsecond=0)
    if nominal.tzinfo is None:
        nominal = nominal.replace(tzinfo=_CN_TZ)
    deadline = _time.monotonic() + wait_s
    while True:
        rows = _rows(conn, _SQL_LIMIT_LATEST_AT, {"d": now.date()})
        t = rows[0]["t"] if rows else None
        if t is not None and t.tzinfo is None:
            t = t.replace(tzinfo=_CN_TZ)
        if t is not None and t >= nominal:
            return True
        if _time.monotonic() >= deadline:
            return False
        _time.sleep(poll_s)


# rule:env.signals_5_6
def _env_live_layer(live: dict[str, Any]) -> dict[str, Any] | None:
    """快闸实时版这一拍的摘要(纯函数 · #991 ⓐ):信号数 · 逐条命中 · 锁存态 · 亏钱信号读数 + 涨跌家数 · 快照取不到 ⇒ None."""
    if not live:
        return None
    from src.analytics import env_gear as eg

    rd = live.get("readings") or {}
    # DEC-312 · 「高位亏钱」是派生读数 ⇒ 连同它的两路来源一起留(否则每拍留痕看不出它为什么亮)· 昨停横截面 sd 白天线状态 M 类用
    keep = [s.reading for s in eg.LOSS_SIGNALS] + [
        eg.K_BIG_LOSS,
        eg.K_HIGH_TODAY,
        eg.K_PREMIUM_SD,
        "涨停家数",
        "up_cnt",
        "down_cnt",
    ]
    return {
        "loss_n": live.get("loss_n"),
        "hits": live.get("hits"),
        "gate": live.get("quick_gate_hit"),
        "readings": {k: rd.get(k) for k in keep if k in rd},
        # 🔴 2026-11-16 R1 · 市场亏钱闸本拍怎么走(locked_before · open_lock · step = lock / release / None · notes · released)·
        #   不动的那一拍也落(否决留痕 · 事后查得到「为什么那一拍没放」)· 旧键 ice_release / quick_gate_release 不再写
        **({"loss_gate": live["loss_gate"]} if live.get("loss_gate") else {}),
        # DEC-320 F · 本拍停手线状态(下一拍据此判翻转:拦 → 放 · 放开过之后的放 → 拦)
        **({"floors": live["floors"]} if live.get("floors") else {}),
    }


# rule:env.loss_gate
def _market_release_ticks(
    conn: Any, now: _dt.datetime, live: dict[str, Any], limit_down: Any
) -> None:
    """市场亏钱闸(2026-11-16 R1 · `desk_act.loss_gate_tick`)+ 停手线翻转(DEC-320 F)两个 tick · 判断落 `live`(本拍读数行 env_live 留痕).

    🔴 收尾审阅 C1(10-23 夜):放行写库后**先提交、再推卡** —— 本作业整拍跑在一个 `db_session` 里、出口才提交
    (10-23 每拍汇总行落在开拍后 18 ~ 58 秒),而唤醒卡一推出去执行官就会下单;卡先到、状态没提交 ⇒ 快核与
    `query_battle_plan` 读到的仍是「锁着」⇒ 买入被拒。⇒ tick 只把卡收进 outbox,有卡就当场 commit 后 `flush_outbox`。
    每个 tick 自己的失败不拖垮读数(锁照旧生效 = 安全侧)。`limit_down` 只为调用签名兼容(闸不再看跌停相对昨收的比例)。
    """
    from src.db.desk_act import flush_outbox, loss_gate_tick

    outbox: list[tuple[Any, str]] = []

    def _collect(payload: Any, key: str) -> str:
        outbox.append((payload, key))
        return "queued"

    # ②b 2026-11-16 R1:锁着 ∧ 相邻两拍五个亏钱信号都是 0 个且读数无缺 ⇒ 放(开盘锁与盘中锁一起);没锁 ∧ 本拍 ≥3 ⇒ 锁上推卡
    try:
        with conn.transaction():
            lg = loss_gate_tick(conn, now=now, live=live, send=_collect)
        if lg is not None:
            live["loss_gate"] = lg
            if lg.get("released"):
                live["quick_gate_hit"] = False
    except Exception as e:  # noqa: BLE001
        logger.warning(f"intraday_readings · 市场亏钱闸判断失败 · {type(e).__name__}: {e!s:.80}")
    # ②d DEC-320 F:停手线(当日 / 周)从拦翻回放 ⇒ 唤醒执行官(上一拍状态读本日上一条读数行 env_live.floors)
    try:
        from src.db.desk_act import floor_release_tick

        prev_rows = _rows(
            conn,
            "SELECT analysis_layer->'env_live'->'floors' AS f FROM intraday_analysis "
            "WHERE task_id = 'intraday_readings_job' AND category = 'summary' AND date = %(d)s "
            "AND analysis_layer -> 'env_live' ? 'floors' ORDER BY id DESC LIMIT 1",
            {"d": now.date()},
        )
        prev = prev_rows[0]["f"] if prev_rows and isinstance(prev_rows[0].get("f"), dict) else None
        with conn.transaction():
            fl = floor_release_tick(conn, now=now, prev=prev, send=_collect)
        if fl is not None:
            live["floors"] = fl
    except Exception as e:  # noqa: BLE001
        logger.warning(f"intraday_readings · 停手线翻转判断失败 · {type(e).__name__}: {e!s:.80}")
    if outbox:
        conn.commit()  # 先让快核 / 作战计划读口看得见放行,再叫醒执行官
        flush_outbox(outbox)


# rule:face.research_surface
def run_intraday_readings(conn: Any, now: _dt.datetime) -> dict[str, Any]:
    """一次 fire:收码 → 逐票取数 → 幂等写入 → 摘要行 · 返统计(每步失败只标 sources)."""
    d = now.date()
    ts = now.replace(second=0, microsecond=0)
    # ① 池与方向成员(方向成员读链图 + 概念表;失败 ⇒ 方向桶为空并留痕)
    limit_slot_fresh = wait_limit_slot(conn, now)
    layer_rows = _rows(conn, _SQL_LIMIT_LAYER, {"d": d})
    limit_layer = layer_rows[0]["analysis_layer"] if layer_rows else None
    pool = ir.limit_pool_codes(limit_layer if isinstance(limit_layer, dict) else None)
    members_by_direction: dict[str, set[str]] = {}
    members_err: str | None = None
    # `#705` · 研究面(key_stocks ∪ 链图 = D6 单一真相)—— 点火桶每行要标「方向内 / 概念映射方向外」
    research_face: set[str] = set()
    _dms: list[Any] = []  # 方向资金温度(③d)复用同一份成员,不另读
    try:
        from src.fetch.direction_ignition import RESEARCH_FACE_SRCS, load_direction_members

        _dms = load_direction_members(conn)
        members_by_direction = {m.key: set(m.members) for m in _dms}
        research_face = {
            c for m in _dms for c, srcs in m.members.items() if set(srcs) & RESEARCH_FACE_SRCS
        }
    except Exception as e:  # noqa: BLE001
        members_err = f"{type(e).__name__}: {e!s:.80}"
        logger.warning(f"intraday_readings · 方向成员读取失败 · {members_err}")
    _all_members: set[str] = (
        set().union(*members_by_direction.values()) if members_by_direction else set()
    )
    holdings = _rows(conn, _SQL_HOLDINGS)
    armed = _rows(conn, _SQL_ARMED)
    # `#689` · 当日进过点火桶的票(读失败只少这一类 · 留痕)
    sticky_ignition: set[str] = set()
    try:
        with conn.transaction():
            sticky_ignition = {
                str(r["code"]) for r in _rows(conn, _SQL_IGNITION_TODAY, {"d": d}) if r.get("code")
            }
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"intraday_readings · 当日进过点火桶的票名单读取失败(少一类)· {type(e).__name__}: {e!s:.80}"
        )
    # ①c 全 A 快照(一次)· DEC-283 S0:提前到收码之前 —— G14 晚封首板要它的封板态;市场组 / 快闸 / S0 读数同用这一份
    _snap: dict[str, dict[str, Any]] = {}
    snap_err: str | None = None
    try:
        from src.fetch.ifind_realtime import market_snapshot

        _snap = market_snapshot()
    except Exception as e:  # noqa: BLE001
        snap_err = f"{type(e).__name__}: {e!s:.80}"
        logger.warning(f"intraday_readings · 全 A 快照 / 快闸实时版失败 · {snap_err}")
    # ①c' W2a 组 1(W0-SPEC §1.3):拿到快照那一刻整批落库(不另调行情口 · 自带保存点 · 失败只记 degraded)
    snap_stat: dict[str, Any] | None = None
    if snap_err is None:
        snap_stat = persist_tick_snapshot(conn, _snap, d, ts)
    # ①c'' W2a 组 3:快照落库之后这一拍的「线 × 时刻」(读库构建 · 不另调行情口 · 失败只记 error)
    facts = build_tick_facts(conn, d, now)
    # ①d G14(2026-10-12)· 点火桶并上全池源:盘中事实卡涨停池快照 st='U' ∪ 本轮快照封板态(原 15 分钟槽池只有
    #    首封最早 10 只 ∪ 2 板以上 ⇒ 10 点后才封的首板永远进不了桶)· 原池格优先 · `dir_limit_cnt` 同批改按合并池口径(用户 2026-10-12 拍板)
    watch_codes: dict[str, dict[str, Any]] = {}
    try:
        with conn.transaction():
            watch_codes = ir.limit_watch_codes(conn, d)
    except Exception as e:  # noqa: BLE001 · 只少「事实卡池」这一源,快照封板态照并
        logger.warning(f"intraday_readings · 涨停池快照读取失败 · {type(e).__name__}: {e!s:.80}")
    late_pool = ir.late_seal_pool(watch_codes, ir.sealed_codes(_snap))
    pool_all = ir.merge_pools(pool, late_pool)
    # rule:readings.line_confirm_expand
    # W2a 组 5:`line` 桶 = 这一拍的盯盘面(成员表 · `build_tick_facts` 刚建的)· 成员表没建成 ⇒ 这一类空(留痕在 facts.error)
    line_codes: set[str] = set(facts.get("line_bucket") or ())
    buckets = collect_codes(
        holdings,
        armed,
        set(pool_all),
        members_by_direction,
        sticky_ignition=sticky_ignition,
        line_codes=line_codes,
        named_codes=set(facts.get("named") or ()),
    )
    if not buckets:
        logger.info("intraday_readings · 三类票为空 · 不写")
        _note_receipt(snap_stat, snap_err, d, 0, facts)
        return {"rows": 0, "skipped_reason": "no-codes", "snapshot": snap_stat}
    codes = sorted(buckets)
    holdings_by_code = {str(h["code"]): h for h in holdings}
    armed_by_code: dict[str, list[dict[str, Any]]] = {}
    for a in armed:
        armed_by_code.setdefault(str(a["code"]), []).append(a)
    # ①b 名称(ST 板幅 / 卡面)· 结构位日线面 · 持仓票上一行(影子信号要「创新高」「炸板增量」的对照)
    names: dict[str, str] = {}
    try:
        names = {
            str(r["code"]): str(r["name"] or "") for r in _rows(conn, _SQL_NAMES, {"codes": codes})
        }
    except Exception as e:  # noqa: BLE001
        logger.warning(f"intraday_readings · 名称读取失败 · {type(e).__name__}: {e!s:.80}")
    for h in holdings:  # holdings.name 兜底(stocks 缺行时)
        names.setdefault(str(h["code"]), str(h.get("name") or ""))
    levels: dict[str, dict[str, float | None]] = {}
    try:
        levels = daily_levels(conn, codes, d)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"intraday_readings · 结构位日线读取失败 · {type(e).__name__}: {e!s:.80}")
    holding_codes = [c for c in codes if ir.BUCKET_HOLDING in buckets[c]]
    prev_rows_by_code: dict[str, dict[str, Any]] = {}
    try:
        prev_rows_by_code = {str(r["code"]): r for r in ir.latest_rows(conn, d, holding_codes)}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"intraday_readings · 上一行读取失败 · {type(e).__name__}: {e!s:.80}")
    # ② 市场组(一次)· 🔴 DEC-283 S0:全 A 快照此前只留一个跌停家数、其余当场丢掉(涨跌家数 / 炸板率写死 NULL)。
    #    现在同一次取数现算环境档亏钱信号的实时版(`env_gear_live` · 与 20:01 收盘口径同一定义)并锁存当日快闸,
    #    涨跌家数 / 炸板率落读数表。快照取不到 ⇒ 这一轮全部 None(快核按未知态拒新开仓 · 不猜)。
    #    (快照在 ①c 取 · 取数抛错 ⇒ 不喂快闸,与原先同一 try 里抛错的行为一致)
    limit_down: int | None = None
    live: dict[str, Any] = {}
    if snap_err is None:
        try:
            from src.fetch.env_gear_live import update_quick_gate

            # DEC-303 S2 开盘轮(09:31 / 09:33)只求值不锁存(收尾审阅 C11)· 快闸照旧从 09:35 拍起可能锁
            _open_round = now.hour == 9 and now.minute in OPEN_EXTRA_MINUTES
            with conn.transaction():
                live = update_quick_gate(conn, now, _snap, latch=not _open_round)
            limit_down = live["readings"].get("跌停家数")
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"intraday_readings · 全 A 快照 / 快闸实时版失败 · {type(e).__name__}: {e!s:.80}"
            )
    # ②b 2026-11-16 R1 · 市场亏钱闸锁上 / 放开(0-LLM)+ 停手线翻转 · 见 `_market_release_ticks`
    if live and live.get("latched", True):  # 开盘轮不锁存也不放行(两件事都从 09:35 拍起)
        _market_release_ticks(conn, now, live, limit_down)
    _rd = live.get("readings") or {}
    mkt = ir.market_readings(
        limit_layer if isinstance(limit_layer, dict) else None,
        limit_down,
        up_cnt=_rd.get("up_cnt"),
        down_cnt=_rd.get("down_cnt"),
        blowup_rate=_rd.get("炸板率"),
        limit_up_cnt=_rd.get("涨停家数"),  # 与跌停家数同一快照同一时刻(15 分钟池槽只作退路)
    )
    # ③ 逐票
    from src.fetch.ifind_adapter import get_ifind
    from src.fetch.intraday_jobs import _prev_closes

    try:
        prev_closes = _prev_closes(codes)
    except Exception as e:  # noqa: BLE001
        prev_closes = {}
        logger.warning(f"intraday_readings · 昨收读取失败 · {type(e).__name__}: {e!s:.80}")
    router = get_ifind()
    # ⭐ **资金流聚合快照:一次调用覆盖全部票**(2026-09-08 换源 · PLAN B4-1 · 治 `#477`)
    #
    # 旧做法是**逐票**调 `fetch_large_orders`(逐笔),而它的主源 mootdx 结构上
    # 给不出当日盘中逐笔 ⇒ 217/217 次 rows=0、零告警、持续一个多月。
    # 新做法走 iFinD 问财聚合口:**一次** `ths_wc` 返全市场 5,549 行,按票过滤。
    # ⚠️ 拿不到就整组标 missing,**不退回逐笔** —— 逐笔在盘中本来就是空的,
    #    退回去只会把「没有数据」换成「有一个看起来正常的零」。
    flow_by_code: dict[str, dict[str, Any]] = {}
    flow_err: str | None = None
    flow_src_date: str | None = None
    # DEC-270 3.1-C ①(2026-10-04):全市场那一份不再取到即丢 —— 同一次调用(`codes=[]` ⇒ 不过滤)
    #    既给三类票按票过滤,也喂「方向资金温度」(③d)· 不加配额
    snaps: list[Any] = []
    try:
        snaps = list(router.fetch_capital_flow_snapshot([]))
        _want = set(codes)
        flow_by_code = {str(f.get("code")): dict(f) for f in snaps if str(f.get("code")) in _want}
        if snaps:
            flow_src_date = str(snaps[0].get("trade_date") or "")
        # 🔴 源自报的数据日 ≠ 今天 ⇒ 读数是**昨天的**,必须被看见而不是静默采纳。
        #    (日频报表在盘中给 T-1 的事真发生过 —— `p02026` 当日返 -4001、T-1 有数。)
        if flow_src_date and flow_src_date != d.strftime("%Y%m%d"):
            logger.error(
                f"🔴 intraday_readings · 资金流快照源自报 trade_date={flow_src_date} "
                f"≠ 今日 {d:%Y%m%d} ⇒ 本轮大单组按**缺位**处理(不采纳隔日数据)"
            )
            flow_err = f"stale:{flow_src_date}"
            flow_by_code = {}
            snaps = []
    except Exception as e:  # noqa: BLE001 · 单组失败只标 sources · 不拖垮整轮
        flow_err = f"{type(e).__name__}"
        logger.warning(f"intraday_readings · 资金流快照取数失败 · {type(e).__name__}: {e!s:.120}")
    # ⭐ **买卖十档:一次调用覆盖全部票**(2026-09-08 接线 · PLAN B4-2)
    #
    # 0224 迁移就建好了 `ask_pressure` / `bid_support` 两列(2026-02),**到今天一行都没写过** ——
    # 下方 `sources["book"]` 是一句无条件写死的占位符,措辞还写着「L2 配额闸」而那个闸不存在。
    book_by_code: dict[str, dict[str, Any]] = {}
    book_err: str | None = None
    try:
        book_by_code = {str(b.get("code")): dict(b) for b in router.fetch_order_book(codes)}
    except Exception as e:  # noqa: BLE001 · 单组失败只标 sources
        book_err = f"{type(e).__name__}"
        logger.warning(f"intraday_readings · 十档取数失败 · {type(e).__name__}: {e!s:.120}")
    try:
        avg_min_vol = ir.avg_min_volume_lots(conn, d, codes)
    except Exception as e:  # noqa: BLE001
        avg_min_vol = {}
        logger.warning(f"intraday_readings · 日均分钟量读取失败 · {type(e).__name__}: {e!s:.80}")

    # 上一轮的 `big_net_day`(亿)—— `big_net_5m` = 本次 − 上次(精确差分,不是代理)
    # ⚠️ 走 `prev_big_net_day`(`ts < 本轮 ts` + 排除 NULL),不是 `latest_rows` ——
    #    幂等重跑会让 `latest_rows` 读到自己刚写的行 ⇒ 差分恒 0(把缺位渲染成零)。
    try:
        prev_day_by_code = ir.prev_big_net_day(conn, d, codes, ts)
    except Exception as e:  # noqa: BLE001
        prev_day_by_code = {}
        logger.warning(f"intraday_readings · 上一轮读数读取失败 · {type(e).__name__}: {e!s:.80}")

    rows: list[dict[str, Any]] = []
    bars_by_code: dict[str, list[dict[str, Any]]] = {}
    n_bars_ok = n_orders_ok = 0
    fetch_bars = getattr(router, "fetch_intraday_incremental", None) or router.fetch_intraday
    for code in codes:
        sources: dict[str, str] = {}
        try:
            bars = fetch_bars(code, d, "5min")
            # 取到 0 根 = 「没取到」,不是「知道是零」(停牌票也会走到这里)
            sources["bars"] = f"ok:{len(bars)}" if bars else "missing:empty"
            n_bars_ok += 1 if bars else 0
        except Exception as e:  # noqa: BLE001
            bars = []
            sources["bars"] = f"missing:{type(e).__name__}"
        bar_r = ir.compute_bar_readings([dict(b) for b in bars], prev_close=prev_closes.get(code))
        # 🔴 `sources` 值不许再写 `ok:0` —— **那正是这台机器的核心症状**:
        #    把「我没取到」渲染成「我知道是零」。取不到就写 `missing:<原因>`。
        flow = flow_by_code.get(code)
        if flow:
            sources["flow"] = "ok:ifind_wc"
            n_orders_ok += 1
        else:
            sources["flow"] = f"missing:{flow_err or 'not_in_snapshot'}"
        prev_bn = prev_day_by_code.get(code)
        ord_r = ir.compute_flow_readings(
            flow, prev_big_net_day=float(prev_bn) if prev_bn is not None else None
        )
        bars5 = [dict(b) for b in bars]
        bars_by_code[code] = bars5
        lv = levels.get(code) or {}
        lim_r = ir.compute_limit_readings(
            bars5, limit_px=limit_price(code, names.get(code), prev_closes.get(code))
        )
        struct_r = ir.compute_structure_readings(
            bars5,
            prev_close=prev_closes.get(code),
            prev_high=lv.get("prev_high"),
            prev_low=lv.get("prev_low"),
            yday_high=lv.get("yday_high"),
            up_min_share_slope=bar_r.get("up_min_share_slope"),
        )
        sources["levels"] = "ok" if lv else "missing:no_daily_quotes"
        # ⭐ 十档(B4-2 接线 · 2026-09-08)· 此前是一句无条件写死的 `missing:l2_quota_gate`,
        #    让全系统把「没写代码」读成了「配额不够」,于是一个多月没有人去接它。
        bk = book_by_code.get(code)
        book_r = ir.compute_book_readings(bk, avg_min_volume_lots=avg_min_vol.get(code))
        if book_r.get("ask_pressure") is None and book_r.get("bid_support") is None:
            # 分清三种缺位 —— 「没取到」「取到了但是收盘伪快照」「没有分母」
            if bk is None:
                sources["book"] = f"missing:{book_err or 'not_in_snapshot'}"
            elif not avg_min_vol.get(code):
                sources["book"] = "missing:no_avg_min_volume"
            else:
                sources["book"] = "missing:stale_snapshot"
        else:
            # 行情池烧穿(-4302)期间是新浪五档 ⇒ 累计只到 5 档,压力 / 承接分钟数比十档口径偏小
            sources["book"] = (
                "ok:ifind_rq10"
                if str((bk or {}).get("source") or "ifind") == "ifind"
                else f"ok:{(bk or {}).get('source')}:5levels"
            )
        sources["board"] = (
            "ok:pool"
            if code in pool
            else (f"ok:late_seal:{late_pool[code]['src']}" if code in late_pool else "not_in_pool")
        )
        sources["direction"] = (
            "ok" if members_by_direction else f"missing:{members_err or 'no_members'}"
        )
        # `#705` · 方向归属(与 `query_redflags.in_direction` 同一口径:key_stocks ∪ 链图 = 方向内;概念映射 = 方向外)
        sources["direction_face"] = (
            ir.DIRECTION_FACE_IN
            if code in research_face
            else (ir.DIRECTION_FACE_CONCEPT if code in _all_members else ir.DIRECTION_FACE_OUTSIDE)
        )
        row: dict[str, Any] = {
            "code": code,
            "ts": ts,
            "trade_date": d,
            "buckets": sorted(buckets[code]),
            **bar_r,
            **ord_r,
            **book_r,
            **ir.board_readings(code, pool_all, blowup_cnt=lim_r["blowup_cnt"]),
            **struct_r,
            **{
                k: v
                for k, v in ir.direction_readings(code, members_by_direction, set(pool_all)).items()
                if k != "directions"
            },
            **mkt,
            "position": position_facts(
                code, d, holdings_by_code=holdings_by_code, armed_by_code=armed_by_code
            ),
            "sources": sources,
        }
        rows.append(row)
    n = ir.upsert_rows(conn, rows)
    shadow_stats: dict[str, Any] = {}
    # DEC-303 S2:09:31 / 09:33 开盘轮只给执行官读数 —— 影子做T 的记分按 09:35 起每 5 分钟一拍积累(机器规则影子账),
    #   多两拍会改它的信号时点与回合口径 ⇒ 这两拍跳过,09:35 起照旧
    if now.hour == 9 and now.minute in OPEN_EXTRA_MINUTES:
        shadow_stats = {"skipped": "open_extra_round"}
    else:
        try:
            from src.fetch import shadow_t

            # run_shadow 内部逐段自带 savepoint(逐票 / 市场势日卡 / 回填)· 这里不整段包:整段回滚会把
            # 已推卡的信号行一起撤掉 ⇒ 下一轮重插重推(重复卡)
            shadow_stats = shadow_t.run_shadow(
                conn,
                d,
                now,
                rows_by_code={str(r["code"]): r for r in rows if ir.BUCKET_HOLDING in r["buckets"]},
                prev_rows_by_code=prev_rows_by_code,
                bars_by_code=bars_by_code,
                names=names,
                router=router,
            )
        except Exception as e:  # noqa: BLE001
            shadow_stats = {"error": f"{type(e).__name__}: {e!s:.100}"}
            logger.error(f"intraday_readings · 影子做T 评估失败 · {shadow_stats['error']}")
    # ③d 方向资金温度(DEC-270 3.1-C ① · 全市场快照按方向研究面 / 映射板块 / 昨日主线簇聚合 · 两槽就绪包读 · 失败不拖垮读数)
    flow_temp_stats: dict[str, Any] = {}
    if snaps:
        try:
            from src.fetch import direction_flow_temp

            flow_temp_stats = direction_flow_temp.record_round(
                conn, d, ts.isoformat(), [dict(f) for f in snaps], _dms
            )
        except Exception as e:  # noqa: BLE001
            flow_temp_stats = {"error": f"{type(e).__name__}: {e!s:.100}"}
            logger.error(f"intraday_readings · 方向资金温度落账失败 · {flow_temp_stats['error']}")
    else:
        flow_temp_stats = {"skipped": flow_err or "快照无行"}
    # ③e S0 其余读数(DEC-283 第二档 · G1 板块强度 / G6 相对强度 / G7 资金序列 / G10 盘中主动大单)· 一轮一行
    #    `intraday_analysis(task_id='s0_readings_5min')` · 快照与资金快照用本轮同一份(不重取)· 失败不拖垮读数
    s0_stats: dict[str, Any] = {}
    try:
        from src.fetch import intraday_s0

        _s0_face = (
            set(codes)
            | set(pool_all)
            | {c for c, v in watch_codes.items() if isinstance(v, dict) and v.get("st") == "Z"}
        )
        s0_stats = intraday_s0.record_round(
            conn,
            d,
            now,
            ts,
            snap=_snap,
            flow_snaps=[dict(f) for f in snaps],
            universe=_s0_face,
            dms=_dms,
        )
    except Exception as e:  # noqa: BLE001
        s0_stats = {"error": f"{type(e).__name__}: {e!s:.100}"}
        logger.error(f"intraday_readings · S0 读数落账失败 · {s0_stats['error']}")
    # ④ 摘要行(18:30 健康计数 + fetch_anomaly 上游留痕 · 本体在读数表)
    try:
        from src.fetch.intel_jobs import _build_meta_layer, insert_local_fetch

        insert_local_fetch(
            date=d,
            task_id="intraday_readings_job",
            category="summary",
            scope="global",
            stock_codes=codes,
            data_layer={
                "source": "mcp_real",
                "fetched_at": now_cn().isoformat(),
                "table": "intraday_readings_5min",
                "ts": ts.isoformat(),
            },
            analysis_layer={
                "n_codes": len(codes),
                "buckets": {b: sum(1 for c in codes if b in buckets[c]) for b in ir.BUCKETS},
                "bars_ok": n_bars_ok,
                "orders_ok": n_orders_ok,
                "shadow_t": shadow_stats,
                "flow_temp": flow_temp_stats,
                "s0": s0_stats,
                # 🔴 #991 ⓐ(2026-10-22):快闸六信号这一拍的命中与读数逐槽留历史(env_intraday_state 只存首次触发与最后一笔 ⇒
                #   「上午中 2 个算不算早期信号」结构上答不了)· 只记不闸 · 读法见 scripts/research/gate_stop_replay_2026_10_22/
                "env_live": _env_live_layer(live),
                # W2a · 这一拍事实层落了多少行(逐票快照 · 线 × 时刻)· 失败原因(读数照落)
                "facts": {
                    "snapshot_rows": (snap_stat or {}).get("rows"),
                    "snapshot_source": (snap_stat or {}).get("source"),
                    "line_ticks": facts.get("line_ticks"),
                    "member_ticks": facts.get("member_ticks"),
                    "line_bucket_n": len(facts.get("line_bucket") or ()),
                    "error": facts.get("error"),
                },
                # G14 · 本轮靠全池源补进来的涨停票(原 15 分钟槽池看不见的)
                "g14_late_seal": sorted(c for c in late_pool if c not in pool),
            },
            meta_layer=_build_meta_layer(
                reasoning=f"三类票 {len(codes)} 只 · 读数落 intraday_readings_5min @{ts:%H:%M}",
                falsification=(
                    "每票每组取数失败只在 sources 标 missing 不猜值 · 涨停池 = fetch_limit_up_15min 部分覆盖 · "
                    "十档未接(占位符非配额闸 · R2 待补)· 本 job 永不产生判断(读数腿由夜庭挂 · 扳机核 · 红线 8)"
                ),
                citations={
                    "intraday_readings_5min": n,
                    "bars_ok": n_bars_ok,
                    "orders_ok": n_orders_ok,
                },
            ),
            data_freshness="L1",
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"intraday_readings · 摘要行写入失败 · {type(e).__name__}: {e!s:.100}")
    logger.info(
        f"intraday_readings · @{ts:%H:%M} codes={len(codes)} rows={n} bars_ok={n_bars_ok} orders_ok={n_orders_ok}"
    )
    _note_receipt(snap_stat, snap_err, d, n, facts)
    return {
        "rows": n,
        "snapshot": snap_stat,
        "line_ticks": facts.get("line_ticks"),
        "codes": len(codes),
        "bars_ok": n_bars_ok,
        "orders_ok": n_orders_ok,
        "shadow_t": shadow_stats,
        "flow_temp": flow_temp_stats,
        "s0": s0_stats,
        **(
            {}
            if limit_slot_fresh
            else {
                "limit_slot_note": f"涨停池 {ts:%H:%M} 槽 {LIMIT_SLOT_WAIT_S:.0f}s 内未落库 · 本班用的是上一槽"
            }
        ),
    }


@scheduled_job(
    trigger="cron",
    operation="intraday_readings_job",
    trading_day_only=True,
    minute="*/5",
    hour="9-14",
    day_of_week="mon-fri",
)
def job_intraday_readings(now: Any | None = None) -> dict[str, Any]:
    """09:35~11:30 + 13:00~14:55 每 5 分钟 · 四类票读数落表(接替 fetch_holdings_5min · ⑧-3)· 09:31 / 09:33 见下一个 job."""
    _now = now or now_cn()
    if not in_window(_now.time()):
        logger.info(f"intraday_readings skip · {_now:%H:%M} 不在读数窗")
        return {"rows": 0, "skipped_reason": "outside-window"}
    with db_session() as conn:
        return run_intraday_readings(conn, _now)


@scheduled_job(
    trigger="cron",
    operation="intraday_readings_open",
    trading_day_only=True,
    minute=",".join(str(m) for m in OPEN_EXTRA_MINUTES),
    hour="9",
    day_of_week="mon-fri",
)
def job_intraday_readings_open(now: Any | None = None) -> dict[str, Any]:
    """DEC-303 S2 · 09:31 / 09:33 开盘两轮(同一个 `run_intraday_readings` · 只是时点)· 09:35 起回到每 5 分钟那个 job."""
    _now = now or now_cn()
    if not in_window(_now.time()):
        logger.info(f"intraday_readings_open skip · {_now:%H:%M} 不在读数窗")
        return {"rows": 0, "skipped_reason": "outside-window"}
    with db_session() as conn:
        return run_intraday_readings(conn, _now)


__all__ = [
    "OPEN_EXTRA_MINUTES",
    "WINDOWS",
    "collect_codes",
    "daily_levels",
    "in_window",
    "job_intraday_readings",
    "job_intraday_readings_open",
    "limit_price",
    "position_facts",
    "run_intraday_readings",
]
