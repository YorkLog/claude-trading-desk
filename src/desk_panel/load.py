"""本地作战面板 · 取数(DEC-283 D6-1 · S3 · 0-LLM · **只 SELECT**).

主体 = `src/db/battle_plan.py::battle_plan_snapshot`(MCP `query_battle_plan` 同一个函数 · 不传 `quick_check_codes`
⇒ 不拉实时行情、不试算快核);补充只读几处快照里没有、而面板要印的东西:

| 补充 | 来源 | 印在哪 |
|---|---|---|
| 真名 | `stocks.name` ∪ `holdings.name`(铁律 12:不凭印象写名) | 每张表的「名称」列 |
| 机器锚那一行服务哪天 · 算于何时 | `env_gear_daily`(按快照里的 `env_as_of` 取同一行) | 机器锚卡「非今日」标 · 冰点锁未知态 · 新鲜度 |
| 计划版本 / 落库时刻 / 冰点放行记录 | `battle_plan_daily` | 新鲜度 · 冰点锁卡 |
| 盘中快闸读数时刻 | `env_intraday_state` | 快闸卡(过期 ⇒ 未知)· 新鲜度 |
| 竞价全景落库时刻 | `intraday_analysis`(`task_id='auction_panorama'` · `category='summary'` 那一行 · 逐线竞价行另有类别) | 新鲜度 |
| 停手线基准日 · 本周盈亏 | `desk_floors.equity_baselines` + `pnl_vs`(快核同一对函数) | 当日盈亏 / 周停手卡 |
| 现价实仓 | `holdings`(long · 未平)× `COALESCE(current_price, cost_price)` ÷ 快照权益 | 持仓表「实仓(现价)」· 顺势账预算卡 |
| 回应时刻 / 首笔成交时刻 | 视图 `v_desk_directive_ledger` | 指令账 |
| 机器代卖 / 暂不卖再交留痕 | `desk_arrival_pending.facts`(`auto_sell` · `rehanded_to` · `rehand_stop` · `rehand_of`) | 到价表「状态」列 |
| 指令补充(下单时刻 · 区间 · 股数 · 回报成交 · 意图) | `desk_directives` ⋈ `decisions`(作战台 HTML 看板指令账同一组列) | 指令账 · 机器代卖 · 在途卖单 |
| 现价 · 今日涨跌 · 昨收 | `intraday_readings_5min`(当日 · 此刻之前每票最新一行)· 昨收缺 ⇒ `daily_quotes` 前一交易日收盘 | 持仓 |
| 市场卡一行 | `src/fetch/object_cards.py::read_object_card(kind='market', when='now')`(MCP `query_object_card` 同一个函数) | 顶条下面 |
| 夜里底图 | 判断栏(`load_surface` 带回)· `desk_floors.holding_scripts_asof`(每仓剧本日期 · 快核同一个回退)· `object_card_night` 服务这天的张数 | 明细「夜里底图」 |
| 当下最强的线 → 线内成员表 | `src/desk_panel/lines.py::load_surface`(`line_facts.strongest_lines` ∪ 持仓所在线 · `line_tick_5min` / `line_member_tick` 最新一拍 · 判断栏 · 执行官的指令 / 放过 / 点名 / 拒单 · 作战台终稿网页 B 块同一个取数) | 线 → 票 |
| 持仓卖出腿 | `trigger_ledger`(卖出侧活腿 · 带生效日 `effective_from` 与 `mechanical_checks` ⇒ 类别只经 `arrival_router.arrival_category`:结构止损 / 灾难止损 / 复核点 · 包 C) | 持仓「两种止损 · 复核点 · 生效日」 |
| 🔴 派工单 F2-2(DEC-341 · 2026-11-27)新系统几样 | 此刻版账户卡 `read_object_card(kind='account', when='now')`(组合热度 `account.portfolio_heat` · 恐慌半仓 `account.panic_half`)· 持仓只数上限(`position_sizing.max_holdings_actual` · 与快核同一个纯函数 · 实际平均仓位)· 次日预期表(`expect_settlement.expects_for` · 剧本优先 · 没有 ⇒ 成交钩子第一版)· 三支此刻判到哪(`holding_expect_settlement` 当天)· 持有期读数(`holding_readings_tick` 每仓最新一拍)· 指令账新几格(`desk_directives.book / book_effective / stop_basis` · 五行 `line` / `risk` · `price_trace.stop_anchor / next_day_plan` · 快核回执 `facts.sizing`)· 到点没答的主动出手时点(`desk_initiative.unanswered`)· 今天的叫醒(`intraday_analysis` 事件行 · B2 新三种 + 登记条件成立 + 主动出手 + 恐慌格) | 顶条 · 现在要看的 · 持仓 · 指令账 · 今天的打法表一栏 |

🔴 只读的两道保证(都在入口 `scripts/desk/panel.py` 进程里):① 进程环境 `PGOPTIONS=-c default_transaction_read_only=on`
⇒ 本进程连接池里**每一条**连接(含 `account_equity` 自己开的会话)在服务端就是只读事务,写语句 PG 直接拒;
② 本模块每次取数先核 `default_transaction_read_only = on`,不是 on ⇒ 抛 `PanelNotReadOnlyError`,面板整页报错不读。
本模块不 commit、不推飞书、不调任何写口。

⚠️ DEC-283 钦定(2026-10-11)· 详见 docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md D6-1 / §4 S3
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.desk_panel.view import BJ, pick_plan_date

logger = get_logger("db")

#: 面板进程的连接选项(入口脚本在建池前写进环境变量 · libpq 读 PGOPTIONS)
READ_ONLY_PGOPTIONS = "-c default_transaction_read_only=on"
#: 回看某一天(`?day=YYYY-MM-DD`)时的截点 = 那天 14:57(收盘集合竞价前最后一刻连续竞价 · 线表 / 成员表 14:55 那一拍还在 ·
#: 截到 15:00 则读到的是尾盘集合竞价那几分钟没有新拍的样子)
REVIEW_CUTOFF = time(14, 57)

# ── 2026-11-12 面板版式重做 · 补充读数的 SQL(全部只读 · 不选任何 confidence 类列)──

#: 指令补充(作战台 HTML 看板指令账同一组列 · 快照的指令行不带下单时刻 / 区间 / 股数 / 回报成交)
_SQL_DIRECTIVE_EXTRA = """
SELECT dd.decision_id::text AS decision_id, dd.created_at, dd.fill_status_at,
       dd.price_trace->'range' AS rng, dd.price_trace->>'used' AS px_used,
       dd.quick_check->'facts'->>'shares' AS qc_shares, dd.basis_readings->>'intent' AS intent,
       d.source_chain->>'quantity_shares' AS sc_shares, d.source_chain->>'price' AS sc_price,
       COALESCE(d.t_isolated, false) AS t_isolated,
       (SELECT jsonb_agg(e ORDER BY e->>'recorded_at')
          FROM jsonb_array_elements(CASE WHEN jsonb_typeof(d.update_log) = 'array'
                                         THEN d.update_log ELSE '[]'::jsonb END) e
         WHERE e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL) AS reported_fills
  FROM desk_directives dd LEFT JOIN decisions d ON d.decision_id = dd.decision_id
 WHERE dd.trade_date = %s
"""
#: 读数表每票此刻之前最新一行(`intraday_readings.latest_rows` 同口径)
_SQL_READINGS = """
SELECT DISTINCT ON (r.code) r.code, r.ts, r.price::float8 AS price, r.pct_change::float8 AS pct,
       r.lvl_prev_close::float8 AS prev_close
  FROM intraday_readings_5min r
 WHERE r.trade_date = %s AND r.ts <= %s AND r.code = ANY(%s)
 ORDER BY r.code, r.ts DESC
"""
_SQL_READINGS_BATCH = (
    "SELECT max(ts) AS at FROM intraday_readings_5min WHERE trade_date = %s AND ts <= %s"
)
#: 昨收兜底(读数表那只还没有行)· 前一交易日收盘(不复权 · 与持仓价同一价基)
_SQL_PREV_CLOSE = """
SELECT DISTINCT ON (code) code, close::float8 AS close, trade_date FROM daily_quotes
 WHERE code = ANY(%s) AND trade_date < %s AND trade_date >= %s
 ORDER BY code, trade_date DESC
"""
#: 持仓的活腿(跌破 = 止损 / 保护位 · 突破 = 兑现位)· 买卖方向不在 SQL 里判 ⇒ `sell_leg_rows` 经 `judge_leg_side`
#: (回修第一轮 H3 · 评审 R6:原来按 `arm_side='sell' OR armed_by='position_guard'` 筛 ⇒ 误标成 buy 的 `profit_guard` 腿
#: 面板持仓块没有、同花顺与台账页有)
_SQL_SELL_LEGS = """
SELECT trigger_id, code, trigger_type, value::float8 AS value, status, tier, leg, armed_by, arm_side,
       action_on_fire, effective_from, mechanical_checks
  FROM trigger_ledger
 WHERE code = ANY(%s) AND status IN ('armed', 'pending_arm') AND value IS NOT NULL
   AND (expiry IS NULL OR expiry >= %s)
 ORDER BY code, armed_at DESC, trigger_id DESC
"""


def sell_leg_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """持仓的活腿 → 只留卖出侧(纯函数 · 方向只经 `trigger_ledger.judge_leg_side` · 同花顺价位线 / 台账页同一判法)."""
    from src.db.trigger_ledger import judge_leg_side

    return [dict(r) for r in rows if judge_leg_side(dict(r)).eval_side == "sell"]


#: 实仓派生要的列(`holdings.list_active` 同一组 · main 账户 · 未平)· 现金同一条连接读(不嵌套开会话)
_SQL_EXPOSURE_ROWS = (
    "SELECT account_id, direction, quantity_shares, current_price, intent_pct AS position_size "
    "FROM holdings WHERE account_id = %s AND closed_at IS NULL"
)
_SQL_ACCOUNT_CASH = "SELECT cash FROM accounts WHERE account_id = %s"

# ── 派工单 F2-2(DEC-341)新系统几样 · 全部只读 ──
#: 指令账新几格(迁移 0345 的四列 + 五行谁在推 / 风险段 + 机器核过的止损锚倍数与哪本账 + 次日预期表 + 快核回执的四个上限数)·
#:   表没迁 ⇒ 这一项读挂、只少这几格
_SQL_DIRECTIVE_NEW = """
SELECT decision_id::text AS decision_id, book, book_effective, book_basis, stop_basis,
       basis_readings->'line'->>'line_key' AS line_key, basis_readings->'risk' AS risk,
       price_trace->'stop_anchor' AS stop_anchor_check, price_trace->'book' AS book_check,
       price_trace->'rejudged_within_30m' AS rejudged_within_30m, price_trace->'next_day_plan' AS next_day_plan,
       quick_check->'facts'->'sizing' AS sizing, quick_check->'facts'->'holdings_cap' AS holdings_cap
  FROM desk_directives WHERE trade_date = %s
"""
#: 持有期读数:每仓截至此刻最新一拍(包 C `holding_readings_tick`)
#: 持仓只数上限现算兜底要的在场持仓(持仓表现价 × 股数 · 与 `night_base_map.cap_positions` 同一取法 · 只读)
_SQL_CAP_POSITIONS = (
    "SELECT code, quantity_shares::float8 AS shares, current_price::float8 AS price, cost_price::float8 AS cost "
    "FROM holdings WHERE account_id = 'main' AND closed_at IS NULL AND COALESCE(direction, 'long') = 'long' "
    "AND quantity_shares > 0 AND code = ANY(%s)"
)
_SQL_HOLD_READINGS = """
SELECT DISTINCT ON (code) * FROM holding_readings_tick
 WHERE trade_date = %s AND tick_ts <= %s AND code = ANY(%s)
 ORDER BY code, tick_ts DESC
"""
#: 次日预期表三支今天在各时点判到哪(包 C `holding_expect_settlement` · for_date = 今天)
_SQL_EXPECT_SETTLE = """
SELECT code, check_point, branch, verdict, source, if_text, settled_at FROM holding_expect_settlement
 WHERE for_date = %s AND settled_at <= %s ORDER BY code, settled_at
"""
#: 今天的叫醒事件行(B2 新三种 · 登记条件成立 · 主动出手时点 · 恐慌格两条 · 持仓的事 · 结构位被破)· 截至此刻
WAKE_EVENT_TYPES: tuple[str, ...] = (
    "catalyst_hit",
    "no_new_low",
    "research_ignition",
    "condition_met",
    "initiative_point",
    "panic_grid",
    "panic_topup",
    "holding_structure_broken",
    "holding_underperform",
    "holding_positive",
    "holding_expect_miss",
    "state_rejudge",
    "line_state_initial",
    "review_point",
    "seesaw_flip",
)
_SQL_WAKES = """
SELECT id, task_id, stock_codes, created_at, analysis_layer->>'event_type' AS event_type,
       analysis_layer->>'summary' AS summary, analysis_layer->>'name' AS name, analysis_layer->>'line_key' AS line_key,
       analysis_layer->'wake' AS wake
  FROM intraday_analysis
 WHERE date = %s AND category = 'anomaly' AND created_at <= %s
   AND analysis_layer->>'event_type' = ANY(%s)
 ORDER BY id DESC
"""


def position_room(
    rows: list[dict[str, Any]], cash: Any, cap_pct: float | None, account_id: str = "main"
) -> dict[str, Any]:
    """实仓占比与今日可装下(纯函数):实仓 = Σ `apply_derived_position_size` 后的 position_size(`holdings.active_exposure`
    的 `total_pct` 同一算法)· 可装下 = `position_sizing.headroom_pct(实仓, 档位上限)`(快核 / 庭 / 今日作战面同一把尺)·
    现金缺(账户未 capital-aware)⇒ 实仓与可装下都 None(不编数)."""
    from src.analytics.position_sizing import headroom_pct
    from src.db.accounts import apply_derived_position_size, compute_account_equity

    out: dict[str, Any] = {"equity": None, "pos_pct": None, "room_pct": None, "basis": None}
    if cash is None:
        return out
    derived = apply_derived_position_size([dict(r) for r in rows], {account_id: cash})
    equity = compute_account_equity(cash, [dict(r) for r in rows])
    if not equity:
        return out
    used = round(sum(float(r.get("position_size") or 0.0) for r in derived), 6)
    out.update(equity=float(equity), pos_pct=used, basis="total")
    if cap_pct is not None:
        out["room_pct"] = headroom_pct(used, float(cap_pct))
    return out


class PanelNotReadOnlyError(RuntimeError):
    """连接不是只读 ⇒ 面板拒绝取数(宁可整页报错,也不在可写连接上跑)."""


@dataclass
class PanelData:
    plan_date: date
    is_trading_today: bool | None
    snap: dict[str, Any]
    extras: dict[str, Any] = field(default_factory=dict)
    #: 读数截到哪一刻(此刻 · 回看 = 那天 14:57)
    asof: datetime | None = None
    #: 回看某一天(URL `?day=`)
    review: bool = False


def _stock_targets(items: Any) -> list[str]:
    """登记条件 / 提示的对象键里是票的那几个 6 位码(`target.key` 或 `target`)."""
    out: list[str] = []
    for c in items or []:
        if not isinstance(c, dict):
            continue
        t = c.get("target") or c.get("object_key") or {}
        k = str(t.get("key") if isinstance(t, dict) else t or "").strip()
        k = k.split(":", 1)[1] if k.startswith("stock:") else k
        if len(k) == 6 and k.isdigit():
            out.append(k)
    return out


def _rows(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _one(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    r = _rows(conn, sql, params)
    return r[0] if r else None


def assert_read_only(conn: Any) -> str:
    """核本连接的会话默认是只读事务(PGOPTIONS 生效)· 不是 ⇒ 抛."""
    v = str(
        (_one(conn, "SHOW default_transaction_read_only") or {}).get(
            "default_transaction_read_only"
        )
    )
    if v != "on":
        raise PanelNotReadOnlyError(
            f"default_transaction_read_only={v} · 面板只许在只读连接上取数(入口须设 PGOPTIONS='{READ_ONLY_PGOPTIONS}')"
        )
    return v


def trading_day_flags(conn: Any, today: date) -> tuple[bool | None, date]:
    """(今天是不是交易日 · 今天之后的下一交易日)· 日历读不到 ⇒ (None, 周历近似)."""
    from src.db.env_gear_store import next_trading_day_db

    try:
        r = _one(conn, "SELECT is_trading_day FROM trade_calendar WHERE trade_date = %s", (today,))
        flag = None if r is None else bool(r.get("is_trading_day"))
    except Exception as e:  # noqa: BLE001 · 日历读不到不阻断面板
        logger.warning(f"desk_panel · trade_calendar 读取失败 · {type(e).__name__}: {e!s:.120}")
        flag = None
    return flag, next_trading_day_db(conn, today)


def load_extras(
    conn: Any,
    plan_date: date,
    snap: dict[str, Any],
    *,
    readonly: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """快照之外的只读补充(见模块头表格)· 每一项失败只丢那一项(印「—」),不拖垮整页.

    `now` = 读数截到哪一刻(面板此刻 · 回看某天 = 那天 14:57);不给 ⇒ 只读不依赖时刻的几项(单测桩用)。"""
    from src.db.desk_floors import equity_baselines, pnl_vs

    ex: dict[str, Any] = {"readonly": readonly}
    floors = snap.get("floors") or {}

    def _try(key: str, fn: Any) -> None:
        # 每项一个保存点:一条 SELECT 失败(如视图缺)只回滚这一项,不让整个事务进 aborted 态拖垮后面几项
        try:
            with conn.transaction():
                ex[key] = fn()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"desk_panel · 补充读数 {key} 失败 · {type(e).__name__}: {e!s:.120}")
            ex.setdefault("errors", []).append(f"{key}: {type(e).__name__}")

    env_as_of = (snap.get("gear") or {}).get("env_as_of")
    _try(
        "env_meta",
        lambda: (
            _one(
                conn,
                "SELECT as_of_date, for_trade_date, computed_at FROM env_gear_daily WHERE as_of_date = %s",
                (env_as_of,),
            )
            if env_as_of
            else None
        ),
    )
    _try(
        "plan_meta",
        lambda: _one(
            conn,
            "SELECT version, court_day, updated_at, recorded_by, ice_lock FROM battle_plan_daily WHERE plan_date = %s",
            (plan_date,),
        ),
    )
    _try(
        "intraday",
        lambda: _one(
            conn,
            "SELECT quick_gate_hit, quick_gate_at, last_loss_n, last_at, auction_at FROM env_intraday_state "
            "WHERE trade_date = %s",
            (plan_date,),
        ),
    )
    _try(
        "auction_meta",
        lambda: (lambda r: {"at": r.get("created_at")} if r else None)(
            _one(
                conn,
                "SELECT created_at FROM intraday_analysis WHERE date = %s AND task_id = 'auction_panorama' "
                "AND category = 'summary' ORDER BY id DESC LIMIT 1",
                (plan_date,),
            )
        ),
    )

    def _equity() -> dict[str, Any]:
        b = equity_baselines(conn, "main", plan_date)
        eq = floors.get("equity_now")
        return {
            "prev_date": b.get("prev_date"),
            "week_base_date": b.get("week_base_date"),
            "week_pnl_pct": pnl_vs(b.get("week_base_equity"), eq, b.get("flow_week") or 0.0),
        }

    _try("equity_meta", _equity)

    def _holdings() -> list[dict[str, Any]]:
        rows = _rows(
            conn,
            "SELECT code, name, quantity_shares::float8 AS qty, "
            "COALESCE(current_price, cost_price)::float8 AS price, cost_price::float8 AS cost, "
            "current_price::float8 AS cur_price, last_buy_date, last_updated_at FROM holdings "
            "WHERE account_id = 'main' AND closed_at IS NULL AND COALESCE(direction, 'long') = 'long' "
            "AND COALESCE(quantity_shares, 0) > 0 ORDER BY code",
        )
        # 2026-10-23(评审 HIGH-2 同源):floors.equity_now 当日改实时价后,分母不能再拿它 ——
        #   分子是持仓表价市值,分母同口径 = 现金 + 同一价的市值(权重是「仓位占比」读数,不随两种价源错位)
        cash_rows = _rows(
            conn, "SELECT cash::float8 AS cash FROM accounts WHERE account_id = 'main'"
        )
        cash = (cash_rows[0].get("cash") if cash_rows else None) if cash_rows else None
        mvs = [(r.get("qty") or 0.0) * (r.get("price") or 0.0) for r in rows]
        eqf = (float(cash) + sum(mvs)) if cash is not None else None
        for r, mv in zip(rows, mvs, strict=True):
            r["weight"] = (mv / eqf) if eqf else None
        return rows

    _try("holdings", _holdings)
    hs = ex.get("holdings") or []
    stamps = [h.get("last_updated_at") for h in hs if h.get("last_updated_at")]
    ws = [h.get("weight") for h in hs]
    ex["holdings_meta"] = {
        "n": len(hs),
        "total_weight": (
            sum(w for w in ws if w is not None) if hs and all(w is not None for w in ws) else None
        ),
        "price_as_of": max(stamps) if stamps else None,
    }

    # 今日可装下 —— 与快核 / 庭 / 哨兵 / 今日作战面同一把尺(实仓 = `holdings.active_exposure` 同一派生 `apply_derived_position_size` ·
    #    可装下 = `position_sizing.headroom_pct`)· 🔴 DEC-332 §5.3(2026-11-11):全部持仓都算(DEC-287 H-2 系统口径退役)
    # 🔴 2026-11-12 评审:原经 `desk_face_cards.position_readings → active_exposure → get_account_cash / list_active` 各自再开
    #    一条会话 ⇒ 外层已持一条时三个浏览器同时刷新就把小池耗尽 —— 改在外层这条连接上读同一组列、调同一组纯函数(不嵌套开会话)
    def _h2() -> dict[str, Any]:
        h2_rows = _rows(conn, _SQL_EXPOSURE_ROWS, ("main",))
        h2_cash = _rows(conn, _SQL_ACCOUNT_CASH, ("main",))
        cap = (snap.get("gear") or {}).get("cap_pct")
        return position_room(
            h2_rows,
            h2_cash[0].get("cash") if h2_cash else None,
            float(cap) if cap is not None else None,
        )

    _try("h2", _h2)

    codes = sorted(
        {
            *(str(h.get("code")) for h in snap.get("holdings_scripts") or []),
            *(str(a.get("code")) for a in snap.get("arrivals") or []),
            *(str(d.get("code")) for d in snap.get("directives") or []),
            *(str(h.get("code")) for h in hs),
            *_stock_targets(snap.get("conditions")),
            *_stock_targets(snap.get("user_hints")),
        }
        - {"", "None"}
    )

    def _names() -> dict[str, str]:
        out = {str(h["code"]): str(h["name"]) for h in hs if h.get("name")}
        for r in _rows(conn, "SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,)):
            if r.get("name"):
                out[str(r["code"])] = str(r["name"])
        return out

    _try("names", _names)

    def _ledger() -> dict[str, dict[str, Any]]:
        return {
            str(r["decision_id"]): r
            for r in _rows(
                conn,
                "SELECT decision_id::text AS decision_id, responded_at, response_note, first_fill_at, decided_at "
                "FROM v_desk_directive_ledger WHERE trade_date = %s",
                (plan_date,),
            )
        }

    _try("ledger", _ledger)

    # 2026-11-12(钱的路径 cc19113d7 配合):到价行 `facts` 里机器代卖 / 暂不卖再交的留痕 —— 快照的到价行不带 facts 全文
    #   (`battle_plan_snapshot` 只取 first_verdict)⇒ 面板自己补一次只读查询
    def _arrival_facts() -> dict[int, dict[str, Any]]:
        return {
            int(r["arrival_id"]): r
            for r in _rows(
                conn,
                "SELECT arrival_id, facts->'auto_sell' AS auto_sell, facts->>'rehanded_to' AS rehanded_to, "
                "facts->>'rehand_stop' AS rehand_stop, facts->>'rehand_of' AS rehand_of, verdict_reason, "
                # 派工单 F2-2:到价行的类别(结构止损 / 灾难止损 / 复核点 · 包 C `arrival_router.arrival_category` 写的)
                "facts->>'category' AS category, facts->>'stop_basis' AS stop_basis "
                "FROM desk_arrival_pending WHERE trade_date = %s",
                (plan_date,),
            )
        }

    _try("arrival_facts", _arrival_facts)

    # 🔴 DEC-287 G-1 第 ② 档(2026-10-14):盘中事实卡 / 裁定卡 / 研究锚位到价 / 行动面刷新 / 影子做T 不再推手机,
    #    面板「盘中事件」区读它们的台账行(`routed_panel` · 0301 未迁时回落行 = digest_only + error_detail 带 routed_panel)
    _try(
        "panel_cards",
        lambda: _rows(
            conn,
            "SELECT id, alert_key, title, created_at FROM alert_history "
            "WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = %s "
            "AND (delivery_status = 'routed_panel' OR (delivery_status = 'digest_only' "
            "AND error_detail LIKE 'routed_panel%%')) ORDER BY id DESC LIMIT 40",
            (plan_date,),
        ),
    )
    # ── 现在要看的 · 持仓 · 线 → 票要的补充(全部只读 · 每项一个保存点)──
    _try(
        "directive_extra",
        lambda: {str(r["decision_id"]): r for r in _rows(conn, _SQL_DIRECTIVE_EXTRA, (plan_date,))},
    )
    if now is None:
        return ex
    _try("readings_at", lambda: (_one(conn, _SQL_READINGS_BATCH, (plan_date, now)) or {}).get("at"))
    _try(
        "readings",
        lambda: {str(r["code"]): r for r in _rows(conn, _SQL_READINGS, (plan_date, now, codes))},
    )
    _try(
        "prev_close",
        lambda: {
            str(r["code"]): r
            for r in _rows(
                conn, _SQL_PREV_CLOSE, (codes, plan_date, plan_date - timedelta(days=20))
            )
        },
    )
    held = [str(h.get("code")) for h in hs if h.get("code")]
    if held:
        _try("sell_legs", lambda: sell_leg_rows(_rows(conn, _SQL_SELL_LEGS, (held, plan_date))))
    # 线 → 票(DEC-338 · 当下最强的线 ∪ 持仓所在线 → 成员表 · 作战台终稿网页 B 块同一个取数)
    from src.desk_panel.lines import load_surface

    _try("surface", lambda: load_surface(conn, plan_date, now, held_codes=held))
    # 顶条下面的市场卡一行(对象卡读口本体 · 此刻版 · MCP `query_object_card(kind='market')` 同一个函数)
    from src.fetch.object_cards import read_object_card

    _try("market_card", lambda: read_object_card(conn, "market", None, "now", plan_date, now))
    # 夜里底图:每只持仓的剧本是哪一天的(当日 · 或往回至多 5 个交易日的最近一份 · 快核卖出侧回退同一个函数)·
    #   机器底图(夜版四张卡)服务这一天的有几张
    if held:
        from src.db.desk_floors import holding_scripts_asof

        _try("script_dates", lambda: holding_scripts_asof(conn, held, plan_date)[0])
    _newsys_extras(conn, plan_date, snap, ex, held, now, _try)
    _try(
        "night_cards",
        lambda: {
            str(r["kind"]): int(r["n"])
            for r in _rows(
                conn,
                "SELECT kind, count(*) AS n FROM object_card_night WHERE service_date = %s GROUP BY kind",
                (plan_date,),
            )
        },
    )
    return ex


def _newsys_extras(
    conn: Any,
    plan_date: date,
    snap: dict[str, Any],
    ex: dict[str, Any],
    held: list[str],
    now: datetime,
    _try: Any,
) -> None:
    """派工单 F2-2(DEC-341)新系统几样(见模块头表格最后一行)· 每项一个保存点 · 读挂只少那几格(印「—」/「读不到」)."""
    from src.fetch.object_cards import read_object_card

    _try(
        "account_now",
        lambda: dict(
            (read_object_card(conn, "account", None, "now", plan_date, now) or {}).get("cells")
            or {}
        ),
    )
    _try(
        "directive_new",
        lambda: {str(r["decision_id"]): r for r in _rows(conn, _SQL_DIRECTIVE_NEW, (plan_date,))},
    )
    if held:
        from src.db.expect_settlement import expects_for

        _try("expects", lambda: expects_for(conn, plan_date, held))
        _try(
            "hold_readings",
            lambda: {
                str(r["code"]): r for r in _rows(conn, _SQL_HOLD_READINGS, (plan_date, now, held))
            },
        )
        _try("expect_settle", lambda: _rows(conn, _SQL_EXPECT_SETTLE, (plan_date, now)))

        # 🔴 全盘复盘 12-03 路 D(D-4 · #1417 ④):明天那一张次日预期表(今天买入的仓 · 成交钩子已存 for_date = 下一交易日)
        def _expects_next() -> dict[str, Any]:
            from src.db.env_gear_store import next_trading_day_db

            return expects_for(conn, next_trading_day_db(conn, plan_date), held)

        _try("expects_next", _expects_next)

        # D-4:持仓「我的篮子」一行读每拍持有期读数里的篮子那一格(`holding_readings_tick.basket_readings` · 上面 hold_readings 已取 ·
        #   路 B 写方逐拍对冻结篮子算 · 面板不另算);「这一笔 vs 篮子 vs 中证1000」读第一把尺在持那一行(截至昨晚)
        def _ruler_open() -> dict[str, Any]:
            from src.fetch.trade_ruler import latest_rows

            return {
                str(r["code"]): r
                for r in latest_rows(conn, as_of=plan_date)
                if r.get("row_kind") == "open" and str(r.get("code")) in set(held)
            }

        _try("ruler_open", _ruler_open)

    # D-4:市场卡三行(主线度 · 赚亏效应 · 多周市道〔背景〕· 与晨间底图同一组读口 · 取数在 `lines.load_market3`)
    from src.desk_panel import lines as _dl

    _try("market3", lambda: _dl.load_market3(conn, plan_date, now))

    def _cap() -> dict[str, Any]:
        """持仓只数上限:当天最后一张带快核回执 `facts.holdings_cap` 的指令(快核自己算的 · 权威)⇒ 照印;
        没有 ⇒ 同一个纯函数 `position_sizing.max_holdings_actual`(档位 = 作战计划有效档 ·
        没有计划 ⇒ 机器锚 · 平均仓位按持仓表现价)现算一次并标「现算」
        (周停手降档不在这里重判 —— 周停手触发时快核按降一档核,以快核回执为准)."""
        from src.analytics import env_gear as eg
        from src.analytics.position_sizing import max_holdings_actual, single_cap_pct

        qc = [
            r.get("holdings_cap")
            for r in (ex.get("directive_new") or {}).values()
            if isinstance(r.get("holdings_cap"), dict)
        ]
        if qc:
            return {**qc[-1], "source": "quick_check"}
        g = snap.get("gear") or {}
        cap = g.get("cap_pct")
        if cap is None and not snap.get("has_plan") and g.get("machine"):
            cap = eg.gear_cap(g.get("machine"))
        eq = (ex.get("h2") or {}).get("equity") or (snap.get("floors") or {}).get("equity_now")
        e = float(eq) if eq else None
        pos = [
            {
                "code": str(r["code"]),
                "market_value": (r["shares"] * r["price"])
                if (r.get("shares") and r.get("price"))
                else None,
                "cost_value": (r["shares"] * r["cost"])
                if (r.get("shares") and r.get("cost"))
                else None,
                "price_basis": "holding_table" if r.get("price") else "cost",
            }
            for r in (_rows(conn, _SQL_CAP_POSITIONS, (held,)) if held else [])
        ]
        from src.desk_panel.lines import cap_missing, unreadable_positions

        missing = unreadable_positions(pos)
        if (
            missing
        ):  # 市值与成本都读不到 ⇒ 「读不到 · 记缺」(不拿 0 充数 · 不标「按成本算」· 评审 12-04 S-6)
            return {
                **cap_missing(missing, cap),
                "source": "computed",
                "week_stop": bool((snap.get("floors") or {}).get("week_stop_active")),
            }
        return {
            **max_holdings_actual(
                float(cap) if cap is not None else None,
                equity=e,
                positions=pos,
                empty_single_pct=float(single_cap_pct(e, None)["pct"]),
            ),
            "source": "computed",
            "week_stop": bool((snap.get("floors") or {}).get("week_stop_active")),
        }

    _try("holdings_cap", _cap)

    def _unanswered() -> dict[str, list[str]]:
        from src.db.desk_initiative import unanswered

        return {s: unanswered(conn, plan_date, s, now) for s in ("am", "pm")}

    _try("initiative_unanswered", _unanswered)

    def _fact_hints() -> dict[str, Any]:
        # 哨兵落对象「正负面」两栏的机器那一栏:隔夜事实清单的 `polarity_hint`(包 D · 快照的落对象块不带这一列)
        from src.db.catalyst_disposals import fact_list

        return {str(f.get("fact_ref")): f.get("polarity_hint") for f in fact_list(conn, plan_date)}

    _try("fact_hints", _fact_hints)
    _try("wakes", lambda: _rows(conn, _SQL_WAKES, (plan_date, now, list(WAKE_EVENT_TYPES))))
    _pb = snap.get("playbook")
    if isinstance(_pb, Mapping) and _pb.get("has_playbook"):
        _try("path_hits", lambda: path_hits(conn, plan_date, _pb, now))


def path_hits(
    conn: Any, day: date, body: Mapping[str, Any] | None, cutoff: datetime
) -> list[dict[str, Any]]:
    """路径预案每一支此刻成没成立(截点前任一拍成立 = 确认 · 判法只经包 D `playbook.compile_cond` / `eval_cond`)⇒
    [{idx, name, result ∈ met / not_met / unknown, tick, value, why}] · 编不成 / 判挂 ⇒ 那一支 unknown + 原因(面板与作战台网页同一个函数)."""
    from src.db.playbook import compile_cond, eval_cond

    out: list[dict[str, Any]] = []
    for i, pth in enumerate((body or {}).get("paths") or []):
        if not isinstance(pth, Mapping):
            continue
        rec: dict[str, Any] = {"idx": i, "name": pth.get("name")}
        ci = pth.get("confirm_if")
        try:
            comp, err = compile_cond(
                dict(ci) if isinstance(ci, Mapping) else {}, f"paths[{i}].confirm_if"
            )
            if comp is None:
                rec.update(result="unknown", why=err or "条件编不成")
            else:
                with conn.transaction():
                    e = eval_cond(conn, day, comp, cutoff)
                rec.update(
                    result=str(e.get("result") or "unknown"),
                    tick=e.get("tick"),
                    value=e.get("value"),
                    why=e.get("why"),
                )
        except Exception as ex:  # noqa: BLE001 · 一支判挂只这一支判不出
            rec.update(result="unknown", why=f"判不出({type(ex).__name__})")
        out.append(rec)
    return out


def review_asof(day: date, now: datetime) -> datetime:
    """回看某一天的截点:那天 14:57(今天回看 ⇒ 此刻与 14:57 取早)."""
    cut = datetime.combine(day, REVIEW_CUTOFF, tzinfo=BJ)
    return min(cut, now.astimezone(BJ))


def load_panel(conn: Any, now: datetime, *, review_day: date | None = None) -> PanelData:
    """一次刷新的全部读数:选计划日 → 同一份快照 → 只读补充.

    `review_day` 给了(面板 URL `?day=YYYY-MM-DD`)⇒ 回看那一天:计划日 = 那天,读数截到那天 14:57(持仓与现价仍是此刻的 ·
    页头写明);不给 ⇒ 交易日看当天、非交易日看下一交易日,读数截到此刻。"""
    from src.db.battle_plan import battle_plan_snapshot

    ro = assert_read_only(conn)
    today = now.astimezone(BJ).date()
    is_trading, nxt = trading_day_flags(conn, today)
    if review_day is not None:
        plan_date, asof = review_day, review_asof(review_day, now)
    else:
        plan_date, asof = pick_plan_date(today, is_trading, nxt), now
    snap = battle_plan_snapshot(conn, plan_date)
    extras = load_extras(conn, plan_date, snap, readonly=ro, now=asof)
    # 回看:持仓与持仓表现价是此刻的,那天的读数表价 / 昨收不能跟它乘 ⇒ 面板持仓块据此不算当日盈亏
    extras["review"] = review_day is not None
    return PanelData(
        plan_date=plan_date,
        is_trading_today=is_trading,
        snap=snap,
        extras=extras,
        asof=asof,
        review=review_day is not None,
    )


__all__ = [
    "READ_ONLY_PGOPTIONS",
    "PanelData",
    "PanelNotReadOnlyError",
    "REVIEW_CUTOFF",
    "assert_read_only",
    "position_room",
    "load_extras",
    "load_panel",
    "review_asof",
    "trading_day_flags",
]
