"""作战台终稿网页数据层的共用读法(只读 · 0-LLM · 读方 = `src/feishu/dash_endgame_data.py`).

原是裁决庭终稿看板的数据层(2026-09-28 · 报告改造试点);庭页改走 `final_pages*` 之后庭那份取数没有读方 ⇒ 删了,
留下的是作战台那份(`build_endgame_dashboard`)还在调的零件:

| 零件 | 做什么 |
|---|---|
| `_q` · `_in_error` · `_guarded` | 只发 SELECT · 一段取数包一层 SAVEPOINT,读挂只让那一段缺位(`notes` 记一句中文原因 · 读挂 ≠ 读到空) |
| `_context` | 显示标签:`sentiment_phase_daily.phase`(≤ 数据日最新 · 五相槽 verified 优先 · 中文走 `sentiment_phase.PHASE_CN`)· `regime_context.composite_stance / offensive_defensive` |
| `_SQL_NAMES` · `_SQL_CLOSES`(`CLOSES_N` 个交易日 · 回看 `_CLOSES_LOOKBACK_DAYS` 自然日)| `stocks.name` · `daily_quotes.close`(不复权原价 · 与触发价同一价基)|
| `_SQL_SELL_LEVELS` · `_pick_protect_and_stop` | 截点仍活的卖出侧腿:保护位 = `armed_by='position_guard' ∧ below` 最新一条(DEC-213 §1.3)· 执行止损 = 其余 `below ∧ arm_side='sell' ∧ tier='executable'` 取最高价 |
| `_SQL_REALIZE_KEY` | `decisions.target_prices.realize_target` 单键(DEC-213 §1.2 · 截点前)|
| `VERDICT_LABELS` · `verdict_label` · `row_verdict` | 裁决 → 中文;`update_log.dec122_raw_action` 的原始动作优先(PG 把 `trim` 存成 `reduce_50`)|
| `LEG_LABELS` · `leg_label` · `price_bounds` · `resolve_leg` · `resolve_legs` | 腿名中文 · 台账腿(`trigger_id` → `trigger_ledger`)/ 预案内联腿(竞价 / 尾盘 · 状态随预案)两种形态的价位与状态 |
| `_origins` | `holdings.origin_map` 来源标签 |

🔴 不读也不输出 `confidence`(CLAUDE.md v7.1 违规 #4 · `regime_context.composite_confidence` 同样不出)· 不写库 · 不推卡 · 不判断(红线 8)。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime
from typing import Any

from psycopg import pq
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ
from src.db.sentiment_phase import _PHASE_SLOT_FILTER, PHASE_CN

logger = get_logger("feishu")

#: 系统建议仓账户(`src.db.accounts.MAIN_ACCOUNT` 同值 · 快照与来源标签都按它取)
_ACCOUNT = "main"
#: 走势序列长度(交易日)与取数回看的自然日上限(30 个交易日 ≈ 45 自然日 · 留足长假)
CLOSES_N = 30
_CLOSES_LOOKBACK_DAYS = 90

#: 裁决 → 中文(PG `action_type` 全枚举 + 庭写口原始动作 · 查不到原样印)
#: ⚠️ `reduce_30` / `reduce_50` 是 PG 按减幅归桶的名字;庭写 `trim`(减到目标)时原始动作在
#:    `update_log.dec122_raw_action` 里,本模块优先用它 ⇒ 卡面印「减仓至目标」而不是误导的「减半」。
VERDICT_LABELS: dict[str, str] = {
    "hold": "持有",
    "trim": "减仓至目标",
    "reduce_30": "减三成",
    "reduce_50": "减半",
    "sell": "清仓",
    "clear": "清仓",
    "residual": "减至残仓",
    "buy": "买入",
    "add": "加仓",
    "conditional_buy": "条件单",
    "switch": "换仓",
    "observe": "观察",
    "reject": "否决",
    "wait_catalyst": "等催化",
    "forecast": "猜测",
    "short_sell": "融券卖出",
    "cover_short": "平空",
    "phantom_purge": "清理幻影记录",
}

#: 腿名 → 中文(名字取自生产 `trade_plans.legs` / `trigger_ledger.leg` 现值 + `ck_trigger_ledger_leg` 约束 ·
#: 查不到原样印;`kill_<n>` 是 `kill_materialize` 的论点证伪腿,按原名印)
LEG_LABELS: dict[str, str] = {
    "breakout_entry": "突破腿",  # 历史行标签(DEC-338 起夜里不再武装买入腿 · 旧台账行照印)
    "pullback_entry": "回踩腿(已退役)",  # 同上(DEC-338)
    "retest_entry": "回测腿",  # DEC-262 C5 ②:突破后 1~3 日回踩突破位 ±1% 且缩量
    "sweet": "甜点腿",
    "tail_entry": "尾盘腿",  # 同上(DEC-338)
    "auction": "竞价腿",
    "auction_entry": "竞价腿",
    "open_range": "开盘区间腿",
    "auction_exit": "竞价卖腿",
    "close": "尾盘兜底腿",
    "tail_exit": "尾盘卖腿",
    "conditional_exit": "条件离场腿",
    "strength_exit": "冲高兑现腿",
    "relay_exit": "中继兑现腿",  # DEC-255 P2 后半 · 0285 · #784
    "profit_guard": "浮盈保护腿",  # DEC-278 ④ R1 · 0290 · 跌破保护位卖一半
    "intraday_stop": "盘中止损腿",
    "overnight_stop": "隔夜止损腿",
}
#: 无腿名的 advisory 台账腿 = `record_decision` 只产的「观察腿」(DEC-211 §1.1 · 点火触发器 · 不预授权买卖)
OBSERVATION_LEG_LABEL = "观察腿"

#: 预案腿里可当「价」读的条款量(另见 `plan_triggers.METRIC_ALIASES` 归一 · `auction_price` 是竞价模板量)
_AUCTION_PRICE_METRIC = "auction_price"
#: 合取条款键(`any` 是析取,不能拼成区间 —— 故意不收)
_CONJ_KEYS = ("all", "checks")

# ════════════════════════════════════ SQL(全部只读 · 不选 confidence 类列) ════════════════════════════════════

_SQL_SENTIMENT = f"""
SELECT date, slot, phase FROM sentiment_phase_daily
 WHERE date <= %(d)s AND {_PHASE_SLOT_FILTER} AND phase IS NOT NULL
 ORDER BY date DESC, (slot = 'verified') DESC, computed_at DESC
 LIMIT 1
"""
_SQL_REGIME = """
SELECT date, composite_stance, offensive_defensive FROM regime_context
 WHERE date <= %(d)s ORDER BY date DESC LIMIT 1
"""
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
_SQL_CLOSES = """
SELECT t.code, t.trade_date, t.close FROM (
    SELECT q.code, q.trade_date, q.close,
           row_number() OVER (PARTITION BY q.code ORDER BY q.trade_date DESC) AS rn
      FROM daily_quotes q
     WHERE q.code = ANY(%(codes)s) AND q.trade_date <= %(d)s AND q.trade_date > %(lo)s
       AND q.close IS NOT NULL
) t
WHERE t.rn <= %(n)s
ORDER BY t.code, t.trade_date
"""
#: 持仓下行价位(截点仍活):position_guard 保护位 ∪ 庭挂的 executable 卖出 below 腿。
#: 「截点仍活」= 截点前武装 ∧ 现状非撤防 / 取代 / 过期 / 否决 ∧ 不是「截点前已触发且截点前已处置」∧ 未到期。
#: ⚠️ 撤防 / 取代没有时间戳 ⇒ 回看旧庭日时截点后才撤的那条会被当成不在(宁缺不错:即时渲染时恰好精确)。
_SQL_SELL_LEVELS = """
SELECT t.trigger_id, t.code, t.value, t.status, t.tier, t.armed_by, t.armed_at
  FROM trigger_ledger t
 WHERE t.code = ANY(%(codes)s)
   AND t.trigger_type = 'below' AND t.value IS NOT NULL
   AND t.armed_at < %(cut)s
   AND t.status IN ('armed', 'pending_arm', 'fired')
   AND NOT (t.fired_at IS NOT NULL AND t.fired_at < %(cut)s
            AND t.disposed_at IS NOT NULL AND t.disposed_at < %(cut)s)
   AND (t.expiry IS NULL OR t.expiry >= %(cut_day)s)
   AND (t.armed_by = 'position_guard' OR (t.arm_side = 'sell' AND t.tier = 'executable'))
 ORDER BY t.code, t.armed_at DESC, t.trigger_id DESC
"""
#: 兑现单键(DEC-213 §1.2):与 `kill_materialize._REALIZE_KEY_SQL` 同取法(最新一条数字形态的键),加截点
_SQL_REALIZE_KEY = """
SELECT DISTINCT ON (d.stock_code) d.stock_code AS code, d.decision_id::text AS decision_id,
       d.target_prices->>'realize_target' AS tgt
  FROM decisions d
 WHERE d.stock_code = ANY(%(codes)s) AND d.domain = 'stocks' AND d.voided_at IS NULL
   AND d.target_prices ? 'realize_target'
   AND (d.target_prices->>'realize_target') ~ '^[0-9.]+$'
   AND d.decision_date < %(cut)s
 ORDER BY d.stock_code, d.decision_date DESC, d.created_at DESC
"""

# ════════════════════════════════════ 纯函数(单测直接调) ════════════════════════════════════


def _num(v: Any) -> float | None:
    """数 → float · None / 非数 / 布尔 ⇒ None(不把 True 当 1)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None  # NaN ⇒ None


def _int(v: Any) -> int | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _px(v: Any) -> float | None:
    """价 → 4 位小数(保护位 10.1178 这类要 4 位)."""
    x = _num(v)
    return round(x, 4) if x is not None else None


def _iso(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.astimezone(_CN_TZ).isoformat(timespec="seconds") if v.tzinfo else v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = str(v)
    return s or None


def verdict_label(verdict: str | None) -> str | None:
    """裁决 → 中文 · 查不到原样印 · None ⇒ None."""
    if not verdict:
        return None
    return VERDICT_LABELS.get(str(verdict), str(verdict))


def row_verdict(row: Mapping[str, Any]) -> str | None:
    """一条庭行的裁决:猜测行 ⇒ `forecast`(它的 `observe` 只是占位 · 不进扳机不进下注单);
    其余优先庭写口原始动作(`dec122_raw_action` · 如 `trim`),没有才用 PG `action_type`."""
    if row.get("decision_class") == "forecast":
        return "forecast"
    raw = row.get("raw_action")
    if raw:
        return str(raw)
    act = row.get("action_type")
    return str(act) if act else None


def leg_label(leg: str | None, tier: str | None = None) -> str | None:
    """腿名 → 中文;无腿名的 advisory 台账腿 = 观察腿;其余无名 ⇒ None(不编名字)."""
    if leg:
        return LEG_LABELS.get(str(leg), str(leg))
    if tier == "advisory":
        return OBSERVATION_LEG_LABEL
    return None


def _is_price_metric(metric: Any) -> bool:
    """条款量是不是「价」(归一走 `plan_triggers.METRIC_ALIASES` —— 求值器用的同一张表,不另起价格名单)."""
    from src.fetch.plan_triggers import METRIC_ALIASES  # 延迟导入:推送器 import 本模块不拉 fetch 链

    m = str(metric or "")
    if not m:
        return False  # 没写量的条款不猜它是价
    return m == _AUCTION_PRICE_METRIC or METRIC_ALIASES.get(m, m) == "price"


def price_bounds(mechanical_checks: Any) -> tuple[list[float], list[float]]:
    """机械条款里的价格(下界们, 上界们)· 只读合取条款(`all` / `checks`)+ 旧写法 `close_below`.

    `≥ / >` ⇒ 下界 · `≤ / <` ⇒ 上界 · 非价量(`position_size` / 涨跌幅 / 量比 …)一律不收。
    """
    lows: list[float] = []
    highs: list[float] = []
    if not isinstance(mechanical_checks, Mapping):
        return lows, highs
    for key in _CONJ_KEYS:
        clauses = mechanical_checks.get(key)
        if not isinstance(clauses, list):
            continue
        for c in clauses:
            if not isinstance(c, Mapping) or not _is_price_metric(c.get("metric")):
                continue
            v = _num(c.get("value"))
            op = str(c.get("op") or "").strip()
            if v is None:
                continue
            if op in (">=", ">"):
                lows.append(v)
            elif op in ("<=", "<"):
                highs.append(v)
    cb = _num(mechanical_checks.get("close_below"))
    if cb is not None:
        highs.append(cb)
    return lows, highs


def _band(price_band: Any) -> tuple[float, float] | None:
    """`price_band: [低, 高]` ⇒ (低, 高)· 形态不对 / 非数 ⇒ None."""
    if not isinstance(price_band, list | tuple) or len(price_band) != 2:
        return None
    a, b = _num(price_band[0]), _num(price_band[1])
    if a is None or b is None:
        return None
    return (min(a, b), max(a, b))


def resolve_leg(
    plan_leg: Mapping[str, Any] | None,
    trigger: Mapping[str, Any] | None,
    *,
    plan_side: str | None = None,
    plan_status: str | None = None,
    plan_expiry: Any = None,
    target: float | None = None,
) -> dict[str, Any]:
    """一条腿 → 卡面形态 `{leg, label, tier, entry, entry_low, entry_high, stop, court_stop, target, window, status,
    trigger_id, split_pct, expiry}`(纯函数 · 缺的格 = None · `court_stop` 只在 DEC-291 放宽过时有).

    两种宿主:
    - **台账腿**(`trigger` 给了):价 / 止损 / 窗口 / 档位 / 状态全取台账行;`entry` = 台账触发价 `value`,
      机械条款两侧都有价界时另给入场带(如回踩腿 ≤18.60 ∧ ≥18.30 ⇒ 触发 18.60 · 带 18.30~18.60)。
    - **预案内联腿**(竞价 / 尾盘 / 开盘区间 · 无 `trigger_id`):价取 `trigger_price` → 单侧条款;
      `price_band` 或两侧条款 ⇒ 入场带;档位 = executable(预案是 executable 的唯一载体 · DEC-211,
      `close_trigger` 对预案腿同一缺省);状态 = 所属预案状态;到期 = 预案 `expiry`。
    - 引了 `trigger_id` 却查不到台账行 ⇒ 价 / 档位 / 状态全缺(不拿腿名猜)。

    `target`:裁决的兑现单键 —— 只挂在**买入侧**腿上(台账 `arm_side='buy'` / 预案 side ∈ buy·add);
    卖出腿的「目标」没有意义,印 None。
    """
    pl: Mapping[str, Any] = plan_leg if isinstance(plan_leg, Mapping) else {}
    tr: Mapping[str, Any] | None = trigger if isinstance(trigger, Mapping) else None
    name_raw = pl.get("leg") or (tr.get("leg") if tr else None)
    name = str(name_raw) if name_raw else None
    # 号跟着「实际读的那一行」走:截点回溯到 `rearmed_from` 旧行时,印旧行的号(价 / 状态都来自它)
    tid = _int(tr.get("trigger_id")) if tr is not None else _int(pl.get("trigger_id"))

    entry: float | None = None
    band: tuple[float, float] | None = None
    lows: list[float] = []
    highs: list[float] = []
    tier: str | None = None
    status: str | None = None
    stop: float | None = None
    window: str | None = None
    expiry: str | None = None
    is_buy = False
    court_stop: float | None = None
    if tr is not None:
        tier = str(tr["tier"]) if tr.get("tier") else None
        status = str(tr["status"]) if tr.get("status") else None
        stop = _px(tr.get("stop_price"))
        # DEC-308 ①(2026-10-30 补到网页):腿上止损被 DEC-291 按 ATR 下限放宽过 ⇒ 带上庭结构位,卡面两个数并印
        #   (面板 / 作战面卡早就这样印;网页只印下限 ⇒ 同一页「今日作战计划」区写 103.9、卡上写 95.73,读的人对不上)
        _mc = tr.get("mechanical_checks")
        _svf = _mc.get("stop_vol_floor") if isinstance(_mc, Mapping) else None
        if (
            isinstance(_svf, Mapping)
            and _svf.get("reason") == "widened_to_floor"
            and _svf.get("applied")
        ):
            court_stop = _px(_svf.get("court_stop") or _svf.get("original_stop"))
        window = str(tr["valid_window"]) if tr.get("valid_window") else None
        expiry = _iso(tr.get("expiry"))
        entry = _px(tr.get("value"))
        lows, highs = price_bounds(tr.get("mechanical_checks"))
        is_buy = str(tr.get("arm_side") or "") == "buy"
    elif pl.get("trigger_id") is None and pl:
        tier = "executable"
        status = str(plan_status) if plan_status else None
        stop = _px(pl.get("stop_price"))
        window = str(pl["valid_window"]) if pl.get("valid_window") else None
        expiry = _iso(plan_expiry)
        entry = _px(pl.get("trigger_price"))
        band = _band(pl.get("price_band"))
        lows, highs = price_bounds(pl.get("mechanical_checks"))
        is_buy = str(plan_side or "") in ("buy", "add")

    if band is None and lows and highs and max(lows) <= min(highs):
        band = (max(lows), min(highs))
    if entry is None and band is None:
        if lows and not highs:
            entry = _px(max(lows))
        elif highs and not lows:
            entry = _px(min(highs))
    return {
        "leg": name,
        "label": leg_label(name, tier),
        "tier": tier,
        "entry": entry,
        "entry_low": _px(band[0]) if band else None,
        "entry_high": _px(band[1]) if band else None,
        "stop": stop,
        "court_stop": court_stop,
        "target": _px(target) if is_buy else None,
        "window": window,
        "status": status,
        "trigger_id": tid,
        "split_pct": _num(pl.get("position_split_pct")),
        "expiry": expiry,
    }


def _plan_leg_trigger(
    plan_leg: Mapping[str, Any], triggers_by_id: Mapping[int, Mapping[str, Any]], cutoff: datetime
) -> Mapping[str, Any] | None:
    """预案腿引用的台账行 · 若它是截点**之后**才重挂的新行(`rearmed_from` 链),回到截点时活着的那一条."""
    tid = _int(plan_leg.get("trigger_id"))
    tr = triggers_by_id.get(tid) if tid is not None else None
    prev = _int(plan_leg.get("rearmed_from"))
    armed = tr.get("armed_at") if tr else None
    if (
        tr is not None
        and prev is not None
        and prev in triggers_by_id
        and isinstance(armed, datetime)
        and armed >= cutoff
    ):
        return triggers_by_id[prev]
    return tr


def resolve_legs(
    plan: Mapping[str, Any] | None,
    triggers_by_id: Mapping[int, Mapping[str, Any]],
    decision_triggers: Iterable[Mapping[str, Any]],
    *,
    cutoff: datetime,
    target: float | None = None,
) -> list[dict[str, Any]]:
    """一个裁决的全部腿:预案腿(按预案顺序)+ 本裁决名下、预案没引用的台账腿(advisory 观察腿等).

    - 预案引用过的 `trigger_id` 与 `rearmed_from` 都算「已引用」;同名腿(重挂链的旧环)也不重复列;
    - 截点之后才武装的非预案腿不列(回看旧庭日时不让后来的腿冒充庭当晚挂的)。
    """
    legs: list[dict[str, Any]] = []
    referenced: set[int] = set()
    plan_leg_names: set[str] = set()
    if plan:
        for pl in plan.get("legs") or []:
            if not isinstance(pl, Mapping):
                continue
            for k in ("trigger_id", "rearmed_from"):
                v = _int(pl.get(k))
                if v is not None:
                    referenced.add(v)
            if pl.get("leg"):
                plan_leg_names.add(str(pl["leg"]))
            legs.append(
                resolve_leg(
                    pl,
                    _plan_leg_trigger(pl, triggers_by_id, cutoff),
                    plan_side=plan.get("side"),
                    plan_status=plan.get("status"),
                    plan_expiry=plan.get("expiry"),
                    target=target,
                )
            )
    extra = sorted(decision_triggers, key=lambda t: _int(t.get("trigger_id")) or 0)
    for t in extra:
        tid = _int(t.get("trigger_id"))
        if tid is not None and tid in referenced:
            continue
        if t.get("leg") and str(t["leg"]) in plan_leg_names:
            continue
        armed = t.get("armed_at")
        if isinstance(armed, datetime) and armed >= cutoff:
            continue
        legs.append(resolve_leg(None, t, target=target))
    return legs


def _pick_protect_and_stop(
    rows: Iterable[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """{code: {protect, protect_trigger_id, protect_status, stop, stop_trigger_id}}(入参已按武装时刻倒序)."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        code = str(r.get("code") or "")
        slot = out.setdefault(
            code,
            {
                "protect": None,
                "protect_trigger_id": None,
                "protect_status": None,
                "stop": None,
                "stop_trigger_id": None,
            },
        )
        v = _px(r.get("value"))
        if v is None:
            continue
        if r.get("armed_by") == "position_guard":
            if slot["protect"] is None:  # 最新一条活的保护位(棘轮每晚新挂 · 旧的已触发处置)
                slot["protect"] = v
                slot["protect_trigger_id"] = _int(r.get("trigger_id"))
                slot["protect_status"] = str(r.get("status") or "") or None
        elif slot["stop"] is None or v > slot["stop"]:  # 多条执行保护腿 ⇒ 取最先会被碰到的(最高价)
            slot["stop"] = v
            slot["stop_trigger_id"] = _int(r.get("trigger_id"))
    return out


# ════════════════════════════════════ 取数(只读 · 每段一层 SAVEPOINT) ════════════════════════════════════


def _q(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    """一条 SELECT · cursor 级 dict_row(注入的 conn 是 tuple 行工厂也照样出 dict · 铁律 26 对偶)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _in_error(conn: Any) -> bool:
    info = getattr(conn, "info", None)
    return getattr(info, "transaction_status", None) == pq.TransactionStatus.INERROR


def _guarded[T](
    conn: Any, notes: list[str], what: str, fn: Callable[[], T]
) -> tuple[bool, T | None]:
    """一段取数包一层 SAVEPOINT:挂了回滚到保存点 + 记一句 note,返回 (False, None) —— 读挂 ≠ 读到空.

    被调函数若吞了异常(如 `holdings.origin_rows` 按红线 9 返 [])而事务已中止,这里补查事务态并主动抛,
    让保存点回滚把事务救回来(否则后面每一段都会被「current transaction is aborted」连坐)。
    """
    try:
        with conn.transaction():
            out = fn()
            if _in_error(conn):
                raise RuntimeError("被调函数吞了异常,事务已中止")
        return True, out
    except Exception as e:  # noqa: BLE001 · 看板是旁路:一段缺位只让那一段印「—」
        logger.warning(f"final_dashboard_data · {what} 读取失败 · {type(e).__name__}: {e!s:.160}")
        notes.append(f"{what}:读取失败({type(e).__name__})· 本段按缺位处理")
        return False, None


def _context(conn: Any, data_day: date | None, notes: list[str]) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "sentiment_phase": None,
        "sentiment_phase_code": None,
        "sentiment_date": None,
        "regime": None,
        "regime_date": None,
    }
    if data_day is None:
        return ctx
    ok, srows = _guarded(conn, notes, "情绪相位", lambda: _q(conn, _SQL_SENTIMENT, {"d": data_day}))
    if ok and srows:
        s = srows[0]
        code = str(s.get("phase") or "") or None
        ctx["sentiment_phase"] = PHASE_CN.get(code, code) if code else None
        ctx["sentiment_phase_code"] = code
        ctx["sentiment_date"] = _iso(s.get("date"))
    ok, rrows = _guarded(conn, notes, "大盘 regime", lambda: _q(conn, _SQL_REGIME, {"d": data_day}))
    if ok and rrows:
        r = rrows[0]
        stance, od = r.get("composite_stance"), r.get("offensive_defensive")
        if stance or od:
            ctx["regime"] = f"{stance or '—'}/{od or '—'}"
        ctx["regime_date"] = _iso(r.get("date"))
    return ctx


def _origins(conn: Any, notes: list[str]) -> dict[str, dict[str, Any]] | None:
    from src.db.holdings import origin_map

    ok, m = _guarded(conn, notes, "持仓来源标签", lambda: origin_map(_ACCOUNT, conn=conn))
    if not ok or m is None:
        return None
    return {code: dict(v) for (_acct, code), v in m.items()}


__all__ = [
    "CLOSES_N",
    "LEG_LABELS",
    "OBSERVATION_LEG_LABEL",
    "VERDICT_LABELS",
    "leg_label",
    "price_bounds",
    "resolve_leg",
    "resolve_legs",
    "row_verdict",
    "verdict_label",
]
