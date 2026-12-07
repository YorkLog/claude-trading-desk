"""持仓 EOD 快照 job(DEC-122 批5-8 · 2026-06-10 · 用户拍板③"建")

每交易日 22:50 · holdings(active)× daily_quotes 收盘价 → holdings_eod_snapshot:
- positions JSONB(每持仓 code/size/cost/close/浮盈%)
- gross_exposure(Σ position_size · **现金线口径**:满仓 = 1.0)
  🔴 DEC-214 C-3b:原文写「>1 = 杠杆侧写 · DEC-071 2.0× 的数据可见化」——
     杠杆已整体移除(账户全现金无融资)⇒ >1 现在只可能来自派生口径的数据问题,
     不是一个被授权的状态。
- weighted_unrealized_pnl_pct(敞口加权浮盈 · 6/30 期中 + 7/24 期末评估的时序底座)

边界(用户钦定 2026-06-10):
- 纯数据表 · 零告警零拦截 · 不做仓位闸 / 减仓对账 / auto-fallback 计算
- 阈值/风控层资金金额无关(哲学4①)· NAV 走相对净值指数(单位净值法 · 非绝对金额)·
  DEC-132 C2 后 holdings 已有 quantity_shares + accounts.cash(账本层②)· 但 NAV 仍用相对指数(flow-immune · 不算绝对 NAV)
- 红线 7/8:纯 SQL/Python cron · 0 LLM
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.accounts import MAIN_ACCOUNT, list_system_managed_account_ids
from src.db.holdings import _META_HISTORY_ACTIONS, _history_action, list_active
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


def compute_snapshot_rows(
    holdings: list[dict[str, Any]], closes: dict[str, float]
) -> dict[str, Any]:
    """纯函数:active holdings + 收盘价 → 快照聚合(可单测)

    close 缺(停牌/新股未入 daily_quotes)→ 该持仓 pnl=None · 不入加权(诚实跳过非编造)。
    """
    positions: list[dict[str, Any]] = []
    gross = 0.0
    weighted_num = 0.0
    weighted_den = 0.0
    for h in holdings:
        code = str(h["code"])
        size = float(h["position_size"]) if h.get("position_size") is not None else None
        cost = float(h["cost_price"]) if h.get("cost_price") is not None else None
        close = closes.get(code)
        pnl_pct: float | None = None
        if cost and close and cost > 0:
            pnl_pct = round((close / cost - 1) * 100, 4)
        positions.append(
            {
                "code": code,
                "position_size": size,
                "cost_price": cost,
                "close": close,
                "unrealized_pnl_pct": pnl_pct,
            }
        )
        if size is not None:
            gross += size
            if pnl_pct is not None:
                weighted_num += size * pnl_pct
                weighted_den += size
    weighted_pnl = round(weighted_num / weighted_den, 4) if weighted_den > 0 else None
    return {
        "position_count": len(positions),
        "gross_exposure": round(gross, 4),
        "weighted_unrealized_pnl_pct": weighted_pnl,
        "positions": positions,
    }


def snapshot_holdings_eod(target_date: Any = None) -> dict[str, Any]:
    """读 holdings(active · 按账户)+ daily_quotes 当日 close → 每 is_system_managed 账户 upsert 1 行

    DEC-132 Phase 2 C2d(2026-06-15)· per-account:循环 is_system_managed 账户(D3 · 仅系统建议仓 ·
    外部/自主仓不进净值/敞口快照)· position_size 走 holdings.list_active 派生真值(cash 设值后市值÷权益 ·
    cash NULL 沿 fallback 与旧单账户行为等价)· ON CONFLICT (account_id, snapshot_date)。
    返回 main 账户摘要(向后兼容旧 caller)+ accounts 列表。
    """
    if target_date is None:
        target_date = today_cn()
    account_ids = list_system_managed_account_ids() or [MAIN_ACCOUNT]
    summaries: list[dict[str, Any]] = []
    main_agg: dict[str, Any] | None = None
    for account_id in account_ids:
        holdings = list_active(account_id=account_id)  # 派生 position_size + cost_price
        with db_session() as conn:
            closes: dict[str, float] = {}
            if holdings:
                codes = [h["code"] for h in holdings]
                with conn.execute(
                    "SELECT code, close FROM daily_quotes WHERE trade_date = %s AND code = ANY(%s) "
                    "UNION ALL SELECT code, close FROM etf_daily_quotes WHERE trade_date = %s AND code = ANY(%s)",
                    (target_date, codes, target_date, codes),
                ) as cur:
                    closes = {
                        str(r["code"]): float(r["close"])
                        for r in cur.fetchall()
                        if r["close"] is not None
                    }
            agg = compute_snapshot_rows(holdings, closes)
            conn.execute(
                """
                INSERT INTO holdings_eod_snapshot
                (account_id, snapshot_date, position_count, gross_exposure,
                 weighted_unrealized_pnl_pct, positions)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (account_id, snapshot_date) DO UPDATE SET
                    position_count = EXCLUDED.position_count,
                    gross_exposure = EXCLUDED.gross_exposure,
                    weighted_unrealized_pnl_pct = EXCLUDED.weighted_unrealized_pnl_pct,
                    positions = EXCLUDED.positions
                """,
                (
                    account_id,
                    target_date,
                    agg["position_count"],
                    agg["gross_exposure"],
                    agg["weighted_unrealized_pnl_pct"],
                    Jsonb(agg["positions"]),
                ),
            )
        if account_id == MAIN_ACCOUNT:
            main_agg = agg
        summaries.append(
            {
                "account_id": account_id,
                "position_count": agg["position_count"],
                "gross_exposure": agg["gross_exposure"],
            }
        )
        logger.info(
            f"holdings_eod_snapshot · {account_id} · {target_date} · n={agg['position_count']} "
            f"gross={agg['gross_exposure']} weighted_pnl={agg['weighted_unrealized_pnl_pct']}"
        )
    base = main_agg or {"position_count": 0, "gross_exposure": 0.0}
    return {
        "date": str(target_date),
        "position_count": base["position_count"],
        "gross_exposure": base["gross_exposure"],
        "accounts": summaries,
    }


@scheduled_job(
    trigger="cron",
    operation="holdings_eod_snapshot",
    trading_day_only=True,
    hour=22,
    minute=50,  # daily_quotes close 早已齐(position_risk_watch 现 19:30 · 与本班无依赖)
    day_of_week="mon-fri",
)
def job_holdings_eod_snapshot() -> dict[str, Any]:
    """每交易日 22:50 · 持仓 EOD 快照(纯数据 · 零告警 · DEC-122 批5-8)"""
    return snapshot_holdings_eod()



_NAV_BASE = 100.0

#: positions[].nav_method 取值 —— 当日收益按哪个口径算的(`#882`)
NAV_METHOD_FLOW_AWARE = "flow_aware"
NAV_METHOD_LEGACY = "eod_weight_legacy"


@dataclass(frozen=True)
class DayBook:
    """一个账户一天的**起点账本**(`#882` · 本金流 / 成交感知 NAV 的输入 · 纯数据).

    金额只在函数内部换算成比例,不落库(哲学 4:阈值金额无关;账本层如实记本金 ⇒ 这里能倒推)。
    """

    #: 上一收盘时点的现金(当日本金流与当日成交之前)
    cash_start: float
    #: 上一收盘时点持股 {code: 股数}
    shares_start: dict[str, float]
    #: 当日收盘时点持股 {code: 股数}
    shares_end: dict[str, float]
    #: 当日成交 {code: [(带符号股数 · 买 + / 卖 −, 成交价)]}
    trades: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    #: 当日正向本金流合计(≥0 · 转入当天可用于交易 ⇒ 进分母)
    inflow: float = 0.0
    #: 当日负向本金流合计(≤0 · 视为日终转出 ⇒ 不缩分母 · 只回执)
    outflow: float = 0.0


def flow_aware_day_return(
    book: DayBook,
    prices: dict[str, tuple[float | None, float | None]],
) -> dict[str, Any] | None:
    """纯函数:起点账本 + {code: (当日收盘, 前收)} → 当日组合收益(%)与逐票拆解(`#882`).

    逐票盈亏 = 收盘持股 × 收盘 − 起点持股 × 前收 − 当日买入额 + 当日卖出额(= 持有段 + 卖出段 + 买入段,
    新买入天然按「成交价 → 收盘」计、当日清仓天然按「前收 → 卖出价」计);
    分母 = 起点权益(起点现金 + Σ 起点持股 × 前收)+ 当日转入。
    缺价:前收缺 ⇒ 用收盘(该段 0 收益);收盘缺(停牌)⇒ 用前收;两者都缺 ⇒ 用当日成交价,再缺 ⇒ 该票不计
    —— 都标 `degraded`(与旧口径「缺价按 0 收益 + degraded」一致)。
    账本自相矛盾(负持股)或分母 ≤0 ⇒ None(调用方退回旧口径,不硬算)。
    """
    codes = sorted(set(book.shares_start) | set(book.shares_end) | set(book.trades))
    degraded = False
    per_code: dict[str, dict[str, Any]] = {}
    v0_total = 0.0
    pnl_total = 0.0
    for code in codes:
        q0 = float(book.shares_start.get(code) or 0.0)
        q1 = float(book.shares_end.get(code) or 0.0)
        if q0 < -1e-9 or q1 < -1e-9:
            return None
        legs = book.trades.get(code) or []
        close, prev = prices.get(code, (None, None))
        trade_px = next((px for _, px in legs if px and px > 0), None)
        p_start = prev if prev else (close if close else trade_px)
        p_end = close if close else (prev if prev else trade_px)
        code_degraded = (q0 > 0 and not prev) or (q1 > 0 and not close)
        if (q0 > 0 and p_start is None) or (q1 > 0 and p_end is None):
            degraded = True
            per_code[code] = {"basis": "no_price", "pnl": 0.0, "v0": 0.0, "deployed": 0.0}
            continue
        degraded = degraded or code_degraded
        v0 = q0 * float(p_start or 0.0)
        v1 = q1 * float(p_end or 0.0)
        buys = sum(s * px for s, px in legs if s > 0)
        sells = sum(-s * px for s, px in legs if s < 0)
        pnl = v1 - v0 - buys + sells
        if q0 <= 0 and buys > 0:
            basis = "new_buy"
        elif q1 <= 0 and sells > 0:
            basis = "closed_today"
        elif legs:
            basis = "traded"
        else:
            basis = "carried"
        per_code[code] = {"basis": basis, "pnl": pnl, "v0": v0, "deployed": v0 + buys}
        v0_total += v0
        pnl_total += pnl
    denominator = float(book.cash_start) + v0_total + max(float(book.inflow), 0.0)
    if denominator <= 0:
        return None
    out_codes: dict[str, dict[str, Any]] = {}
    for code, c in per_code.items():
        deployed = c["deployed"]
        out_codes[code] = {
            "basis": c["basis"],
            "start_weight": round(c["v0"] / denominator, 6),
            "contribution_pct": round(c["pnl"] / denominator * 100, 4),
            # 该票自己的当日收益 = 盈亏 ÷ 当日在它身上的资金(起点市值 + 当日买入额)· 算不出 ⇒ None
            "daily_return_pct": (round(c["pnl"] / deployed * 100, 4) if deployed > 0 else None),
        }
    return {
        "day_return_pct": round(pnl_total / denominator * 100, 4),
        "start_gross": round(v0_total / denominator, 4),
        "per_code": out_codes,
        "degraded": degraded,
        "had_outflow": float(book.outflow) < 0,
        "had_inflow": float(book.inflow) > 0,
    }


def compute_nav_row(
    holdings: list[dict[str, Any]],
    returns: dict[str, float],
    prev_nav: float | None,
    prev_peak: float | None,
    *,
    day_book: DayBook | None = None,
    prices: dict[str, tuple[float | None, float | None]] | None = None,
) -> dict[str, Any]:
    """纯函数:active holdings + 当日各股收益% → 当日 NAV 行(可单测)

    returns: {code: daily_return_pct(%)} · 缺 key = 缺价(按 0 计 + degraded)
    prev_nav/prev_peak: 昨日行(无 → 基期 100 起步)
    day_book / prices(`#882`):给了且账本自洽 ⇒ 当日收益走 `flow_aware_day_return`(起点权重 · 成交价段);
    否则走旧口径(日终权重 × 当日涨跌)· positions[].nav_method 标明走的哪条。
    `position_size` / `gross_exposure` 仍是**日终**权重(敞口读数的既有语义不变)。
    """
    base_nav = prev_nav if prev_nav and prev_nav > 0 else _NAV_BASE
    base_peak = prev_peak if prev_peak and prev_peak > 0 else base_nav

    fa = flow_aware_day_return(day_book, prices or {}) if day_book is not None else None
    method = NAV_METHOD_FLOW_AWARE if fa is not None else NAV_METHOD_LEGACY
    per_code: dict[str, dict[str, Any]] = (fa or {}).get("per_code") or {}

    day_return_pct = 0.0
    gross = 0.0
    degraded = False
    positions: list[dict[str, Any]] = []
    for h in holdings:
        code = str(h["code"])
        size = float(h["position_size"]) if h.get("position_size") is not None else 0.0
        ret = returns.get(code)
        if ret is None:
            degraded = True
            ret_used = 0.0
        else:
            ret_used = ret
        day_return_pct += size * ret_used
        gross += size
        pos: dict[str, Any] = {
            "code": code,
            "position_size": size,
            "daily_return_pct": ret,
            "holding_horizon": h.get("holding_horizon"),
            "nav_method": method,
        }
        if fa is not None:
            pc = per_code.get(code) or {}
            pos["daily_return_pct"] = pc.get("daily_return_pct")
            pos["start_weight"] = pc.get("start_weight")
            pos["contribution_pct"] = pc.get("contribution_pct")
            pos["basis"] = pc.get("basis")
        positions.append(pos)
    if fa is not None:
        # 当日清仓的票不在 active 持仓里 —— 它那段「前收 → 卖出价」的盈亏也要看得见(旧口径整段丢了)
        held = {str(h["code"]) for h in holdings}
        for code, pc in sorted(per_code.items()):
            if code in held:
                continue
            positions.append(
                {
                    "code": code,
                    "position_size": 0.0,
                    "daily_return_pct": pc.get("daily_return_pct"),
                    "holding_horizon": None,
                    "nav_method": method,
                    "start_weight": pc.get("start_weight"),
                    "contribution_pct": pc.get("contribution_pct"),
                    "basis": pc.get("basis"),
                }
            )
        day_return_pct = float(fa["day_return_pct"])
        degraded = bool(fa["degraded"])

    nav = round(base_nav * (1 + day_return_pct / 100.0), 6)
    peak = round(max(base_peak, nav), 6)
    drawdown = round((nav / peak - 1) * 100, 4) if peak > 0 else 0.0
    return {
        "nav_index": nav,
        "daily_return_pct": round(day_return_pct, 4),
        "peak_index": peak,
        "drawdown_pct": drawdown,
        "gross_exposure": round(gross, 4),
        "position_count": len(positions),
        "positions": positions,
        "degraded": degraded,
    }


#: cost_basis_history 里「卖出」类动作的词(qty_pct 缺符号时兜底判方向)
_SELL_WORDS = ("trim", "clear", "sell", "reduce", "exit", "cover")
_BUY_WORDS = ("buy", "add")


def _entry_signed_trade(e: Any) -> tuple[_dt.date, float, float] | None:
    """cost_basis_history 一条 → (成交日, 带符号股数, 成交价) · 方向 / 股数 / 价缺 ⇒ None(不猜)."""
    if not isinstance(e, dict):
        return None
    try:
        d = _dt.date.fromisoformat(str(e.get("date"))[:10])
    except ValueError:
        return None
    action = str(e.get("action") or "").lower()
    qp = e.get("qty_pct")
    try:
        qpf = float(qp) if qp is not None else 0.0
    except (TypeError, ValueError):
        qpf = 0.0
    if qpf != 0:
        sign = 1 if qpf > 0 else -1
    else:  # qty_pct 缺 ⇒ 按动作词判方向(卖出词优先)
        sign = (
            -1
            if any(w in action for w in _SELL_WORDS)
            else (1 if any(w in action for w in _BUY_WORDS) else 0)
        )
    raw_shares: Any = e.get("quantity_shares")
    raw_price: Any = e.get("price")
    try:
        shares = abs(float(raw_shares))
        price = float(raw_price)
    except (TypeError, ValueError):
        return None
    if sign == 0 or shares <= 0 or price <= 0:
        return None
    return d, sign * shares, price


def load_day_book(conn: Any, account_id: str, target_date: _dt.date) -> tuple[DayBook | None, str]:
    """从账本倒推 target_date 的起点账本(`#882`)· 返回 `(DayBook | None, 说明)`.

    起点现金 = 现金(现在)− Σ 成交日 ≥ target_date 的成交现金 − Σ 本金流日 ≥ target_date 的本金流;
    收盘持股 = 未清仓行股数 − Σ 成交日 > target_date 的带符号股数;起点持股 = 收盘持股 − 当日带符号股数。
    (job 当晚跑时 target_date = 今天 ⇒ 只用到当日这一段;回算历史某天时同一公式把之后的成交 / 本金流退回去。)
    倒推不了 ⇒ None + 原因(cash 为空 / 成交日 ≥ target_date 的成交缺股数或价 / 空头行)。
    ⚠️ 成交现金按「股数 × 成交价」(与 record_execution 记 cash_ledger 同口径 · 不含费用);
       当日若做过 set_account_cash 对账,费用差会进起点现金(量级 ≈ 手续费 · 只影响分母)。
    """
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT cash FROM accounts WHERE account_id = %s", (account_id,))
        acc = cur.fetchone()
        cur.execute(
            """
            SELECT code, quantity_shares, closed_at, cost_basis_history, direction
            FROM holdings
            WHERE account_id = %s
              AND (closed_at IS NULL OR (closed_at AT TIME ZONE 'Asia/Shanghai')::date >= %s)
            """,
            (account_id, target_date),
        )
        rows = cur.fetchall()
        cur.execute(
            "SELECT flow_date, amount FROM capital_flows WHERE account_id = %s AND flow_date >= %s",
            (account_id, target_date),
        )
        flows = cur.fetchall()
    if not acc or acc.get("cash") is None:
        return None, "accounts.cash 为空(未录本金)"
    cash_now = float(acc["cash"])
    shares_end: dict[str, float] = {}
    trades_today: dict[str, list[tuple[float, float]]] = {}
    later_cash = 0.0
    today_cash = 0.0
    for r in rows:
        code = str(r["code"])
        if r.get("direction") not in (None, "long"):
            return None, f"{code} 非多头行(direction={r.get('direction')})"
        if r.get("closed_at") is None:
            if r.get("quantity_shares") is None:
                return None, f"{code} 未清仓行缺股数"
            shares_end[code] = shares_end.get(code, 0.0) + float(r["quantity_shares"])
        else:
            shares_end.setdefault(code, 0.0)
        for e in r.get("cost_basis_history") or []:
            if not isinstance(e, dict):
                continue
            # 🔴 台账 #1133(2026-11-11):元事件(冲正留痕 `phantom_purge` · 除权平移 `corporate_action`)不是成交 ——
            #   它们没有价 / 股数,原先落进下面「缺方向 / 股数 / 价」⇒ 冲正当天 / 除权当天整账户退回旧口径
            if _history_action(e) in _META_HISTORY_ACTIONS:
                continue
            try:
                ed = _dt.date.fromisoformat(str(e.get("date"))[:10])
            except ValueError:
                continue
            if ed < target_date:
                continue
            tr = _entry_signed_trade(e)
            if tr is None:
                return None, f"{code} {ed} 成交记录缺方向 / 股数 / 价(无法倒推起点持股)"
            _, signed, px = tr
            if ed > target_date:
                shares_end[code] = shares_end.get(code, 0.0) - signed
                later_cash += -signed * px
            else:
                trades_today.setdefault(code, []).append((signed, px))
                today_cash += -signed * px
    later_flow = sum(float(f["amount"]) for f in flows if f["flow_date"] > target_date)
    today_flows = [float(f["amount"]) for f in flows if f["flow_date"] == target_date]
    cash_end = cash_now - later_cash - later_flow
    cash_start = cash_end - today_cash - sum(today_flows)
    shares_start = {
        c: q - sum(s for s, _ in trades_today.get(c, [])) for c, q in shares_end.items()
    }
    for c, legs in trades_today.items():
        if c not in shares_start:
            shares_start[c] = -sum(s for s, _ in legs)
    book = DayBook(
        cash_start=cash_start,
        shares_start={c: q for c, q in shares_start.items() if abs(q) > 1e-9},
        shares_end={c: q for c, q in shares_end.items() if abs(q) > 1e-9},
        trades=trades_today,
        inflow=sum(a for a in today_flows if a > 0),
        outflow=sum(a for a in today_flows if a < 0),
    )
    return book, "ok"


def load_book_prices(
    conn: Any, codes: list[str], target_date: _dt.date
) -> dict[str, tuple[float | None, float | None]]:
    """{code: (target_date 收盘, 之前最近一个收盘)}(`daily_quotes` · 缺 ⇒ None)."""
    if not codes:
        return {}
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            WITH q AS (
                SELECT code, trade_date, close FROM daily_quotes WHERE code = ANY(%(codes)s)
                UNION ALL
                SELECT code, trade_date, close FROM etf_daily_quotes WHERE code = ANY(%(codes)s)
            )
            SELECT c.code,
                   (SELECT q.close FROM q
                     WHERE q.code = c.code AND q.trade_date = %(d)s) AS close,
                   (SELECT q.close FROM q
                     WHERE q.code = c.code AND q.trade_date < %(d)s AND q.close IS NOT NULL
                     ORDER BY q.trade_date DESC LIMIT 1) AS prev_close
            FROM unnest(%(codes)s::text[]) AS c(code)
            """,
            {"codes": codes, "d": target_date},
        )
        out: dict[str, tuple[float | None, float | None]] = {}
        for r in cur.fetchall():
            out[str(r["code"])] = (
                float(r["close"]) if r["close"] is not None else None,
                float(r["prev_close"]) if r["prev_close"] is not None else None,
            )
    return out


def snapshot_nav_eod(target_date: Any = None) -> dict[str, Any]:
    """读 holdings(active · 按账户)+ daily_quotes 今/昨 close → 每 is_system_managed 账户 upsert 1 行

    DEC-132 Phase 2 C2d(2026-06-15)· per-account 净值曲线(prev 行按 account_id 取)·
    position_size 走 list_active 派生 · 单位净值法 flow-immune(见上方 NAV 段注)· 返回 main 摘要 + accounts。
    """
    if target_date is None:
        target_date = today_cn()
    account_ids = list_system_managed_account_ids() or [MAIN_ACCOUNT]
    accounts_out: list[dict[str, Any]] = []
    main_row: dict[str, Any] | None = None
    for account_id in account_ids:
        holdings = list_active(account_id=account_id)  # 派生 position_size + holding_horizon
        with db_session() as conn:
            # 各持仓当日收益%(今 close vs 上一交易日 close · 同一 SQL 窗口函数取)
            returns: dict[str, float] = {}
            if holdings:
                codes = [h["code"] for h in holdings]
                with conn.execute(
                    """
                    WITH ranked AS (
                        SELECT code, trade_date, close,
                               LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close,
                               ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
                        FROM daily_quotes
                        WHERE code = ANY(%s) AND trade_date <= %s
                          AND trade_date >= %s::date - INTERVAL '14 days'
                    )
                    SELECT code, close, prev_close, trade_date
                    FROM ranked WHERE rn = 1 AND trade_date = %s
                    """,
                    (codes, target_date, target_date, target_date),
                ) as cur:
                    for r in cur.fetchall():
                        if r["close"] is not None and r["prev_close"]:
                            returns[str(r["code"])] = round(
                                (float(r["close"]) / float(r["prev_close"]) - 1) * 100, 4
                            )

            # 昨日 NAV 行(该账户最近一行 < target_date · DEC-132 per-account)
            with conn.execute(
                "SELECT nav_index, peak_index FROM nav_eod_snapshot "
                "WHERE account_id = %s AND snapshot_date < %s ORDER BY snapshot_date DESC LIMIT 1",
                (account_id, target_date),
            ) as cur:
                prev = cur.fetchone()
            prev_nav = float(prev["nav_index"]) if prev else None
            prev_peak = float(prev["peak_index"]) if prev else None

            # `#882` · 起点账本(本金流 / 成交感知)· 倒推不了 ⇒ 旧口径 + nav_method 标出来
            book: DayBook | None = None
            prices: dict[str, tuple[float | None, float | None]] = {}
            try:
                with conn.transaction():  # savepoint:读失败不毒化本连接后面的 INSERT
                    book, why = load_day_book(conn, account_id, target_date)
                    if book is not None:
                        prices = load_book_prices(
                            conn,
                            sorted(
                                set(book.shares_start) | set(book.shares_end) | set(book.trades)
                            ),
                            target_date,
                        )
                if book is None:
                    logger.info(
                        f"nav_eod_snapshot · {account_id} · 起点账本不可用 → 旧口径 · {why}"
                    )
            except Exception as e:  # noqa: BLE001 · 账本倒推失败不拖垮净值行(退旧口径并留痕)
                book = None
                logger.warning(
                    f"nav_eod_snapshot · {account_id} · 起点账本读取失败 → 旧口径 · "
                    f"{type(e).__name__}: {e!s:.150}"
                )

            row = compute_nav_row(
                holdings, returns, prev_nav, prev_peak, day_book=book, prices=prices
            )
            conn.execute(
                """
                INSERT INTO nav_eod_snapshot
                (account_id, snapshot_date, nav_index, daily_return_pct, peak_index, drawdown_pct,
                 gross_exposure, position_count, positions, degraded)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (account_id, snapshot_date) DO UPDATE SET
                    nav_index = EXCLUDED.nav_index,
                    daily_return_pct = EXCLUDED.daily_return_pct,
                    peak_index = EXCLUDED.peak_index,
                    drawdown_pct = EXCLUDED.drawdown_pct,
                    gross_exposure = EXCLUDED.gross_exposure,
                    position_count = EXCLUDED.position_count,
                    positions = EXCLUDED.positions,
                    degraded = EXCLUDED.degraded
                """,
                (
                    account_id,
                    target_date,
                    row["nav_index"],
                    row["daily_return_pct"],
                    row["peak_index"],
                    row["drawdown_pct"],
                    row["gross_exposure"],
                    row["position_count"],
                    Jsonb(row["positions"]),
                    row["degraded"],
                ),
            )
        if account_id == MAIN_ACCOUNT:
            main_row = row
        accounts_out.append(
            {
                "account_id": account_id,
                "nav_index": row["nav_index"],
                "drawdown_pct": row["drawdown_pct"],
            }
        )
        logger.info(
            f"nav_eod_snapshot · {account_id} · {target_date} · nav={row['nav_index']} "
            f"day_ret={row['daily_return_pct']}% dd={row['drawdown_pct']}% "
            f"n={row['position_count']} degraded={row['degraded']}"
        )
    base = main_row or {"nav_index": _NAV_BASE, "drawdown_pct": 0.0}
    return {
        "date": str(target_date),
        "nav_index": base["nav_index"],
        "drawdown_pct": base["drawdown_pct"],
        "accounts": accounts_out,
    }


@scheduled_job(
    trigger="cron",
    operation="nav_eod_snapshot",
    trading_day_only=True,
    hour=22,
    minute=52,  # holdings_eod_snapshot 22:50 后 stagger
    day_of_week="mon-fri",
)
def job_nav_eod_snapshot() -> dict[str, Any]:
    """每交易日 22:52 · 相对净值指数快照(DEC-128 L7 · 纯数据零告警)"""
    return snapshot_nav_eod()


__all__ = [
    "NAV_METHOD_FLOW_AWARE",
    "NAV_METHOD_LEGACY",
    "DayBook",
    "compute_nav_row",
    "compute_snapshot_rows",
    "flow_aware_day_return",
    "load_book_prices",
    "load_day_book",
    "job_holdings_eod_snapshot",
    "job_nav_eod_snapshot",
    "snapshot_holdings_eod",
    "snapshot_nav_eod",
]
