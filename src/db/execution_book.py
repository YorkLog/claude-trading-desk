"""成交记账核心(唯一一条记账路径 · DEC-332 §5.1 · 2026-11-11 从 MCP `record_execution` 抽出 · 行为不变).

## 为什么抽出来

执行官直接成交期(2026-11-12 起 · 用户 11-11 拍板(略))有三个入口要记同一种成交:

| 入口 | 来源 `fill_source` | 谁调 |
|---|---|---|
| MCP `record_execution`(应急更正 · 将来券商回报) | `user_report` | 人 / 作战台补录 |
| 执行官发指令过快核后**即时**成交(`record_decision` 作战台路径) | `auto` | `src/db/desk_fill.fill_one` |
| 挂单扫 `desk_auto_fill`(交易时段每分钟) | `auto` | `src/fetch/desk_auto_fill.py` → `desk_fill` |

三处各写一份必漂(批2 A-2「只有一条写路挂了钩子」· 10-04 / 10-09 同病五次)⇒ 记账只在这里写一次。
原 MCP 工具内联的主体**逐行搬到** `book_execution`(同事务部分 · 不提交)与 `finish_execution`(提交后的预案连线 /
论点 seed);MCP 工具只剩连库 · 校验 · 把 `ExecutionBookError` 包成 DEC-008 三字段。

🔴 两处与原版不同(都是为第二个入口必须加的,对单入口行为不变):
① 读决策行加 `FOR UPDATE` —— 挂单扫与即时成交可能同一秒碰同一张指令,不锁行时两边都看不到对方的执行条目 ⇒ 记两遍;
② 读决策行用 `tuple_row` 游标 —— 原版只在 MCP 直连(tuple 行)下跑,作业走连接池(dict 行)⇒ 按下标取会炸(铁律 26 对偶条款)。
另:执行条目 `dec128_execution` 多一个键 `fill_source`;决策是作战台指令时同事务把 `desk_directives` 的成交四列写上。

辅助函数(`_resolve_sell_fill` / `_apply_sell_fill` / `_auto_cash_on_trade` / `_equity_before_fill` …)仍住在
`src.mcp_servers.record_decision`(另有 `record_decision` 成交事实路与 `_dispatch_reduce_fill` 在用 · 测试按那个模块名打补丁)·
这里**按模块属性**调它们(调用时取 · 打补丁照样生效),不复制。
"""

from __future__ import annotations

from typing import Any

from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn

logger = get_logger("db")

#: 成交来源(与迁移 0331 CHECK `ck_desk_directives_fill_source` 同一份 · 测试钉相等)
FILL_SOURCES: tuple[str, ...] = ("auto", "user_report")
FILL_SOURCE_AUTO = "auto"
FILL_SOURCE_REPORT = "user_report"


class ExecutionBookError(ValueError):
    """记账拒收(带 DEC-008 的 operation 标签 · MCP 层原样包成 MCPServerError)."""

    def __init__(self, operation: str, root_cause: str) -> None:
        super().__init__(root_cause)
        self.operation = operation
        self.root_cause = root_cause


def _rd() -> Any:
    from src.mcp_servers import record_decision as rd

    return rd


def validate_fill_input(fill_price: float, quantity_pct: float | None) -> None:
    """入参硬校验(与原 MCP 工具同文案)."""
    if fill_price is None or fill_price <= 0:
        raise ExecutionBookError(
            "validate_execution_input", f"fill_price 必须 > 0 · 收到 {fill_price}"
        )
    if quantity_pct is not None and not (0 < quantity_pct <= 1.0):
        raise ExecutionBookError(
            "validate_execution_input",
            f"quantity_pct 必须 (0,1] 小数(8%=0.08 NOT 8.0)· 收到 {quantity_pct}",
        )


def mark_directive_filled(
    conn: Any,
    *,
    decision_id: str,
    fill_price: float,
    executed_at: str | None,
    fill_source: str,
    via: str | None = None,
) -> bool:
    """决策是作战台指令 ⇒ 同事务把 `desk_directives` 成交四列写上(不是指令 ⇒ 0 行 · 不报错)· 列没迁(0331 未跑)⇒ False + warning."""
    try:
        with conn.transaction():  # savepoint:列缺失不毒化成交主事务(铁律 35 错位窗)
            cur = conn.execute(
                "UPDATE desk_directives SET fill_status = 'filled', "
                "filled_at = COALESCE(%s::timestamptz, now()), fill_price = %s, fill_source = %s, "
                "fill_status_at = now(), "
                "fill_detail = COALESCE(fill_detail, '{}'::jsonb) || jsonb_build_object('filled_by', %s::text, 'via', %s::text) "
                "WHERE decision_id = %s::uuid",
                (executed_at, float(fill_price), fill_source, fill_source, via, decision_id),
            )
            return bool(cur.rowcount)
    except Exception as e:  # noqa: BLE001 · 指令账四列写不进不拖垮成交入账(账本真值优先)
        logger.warning(
            f"execution_book · desk_directives 成交列写入失败(0331 未迁?)· {decision_id[:8]} · {type(e).__name__}: {e!s:.120}"
        )
        return False


#: 写口合成的止损子句认法(`desk_act._seed_thesis_fields`:「收盘跌破止损 X」· condition close < X):同价(±0.5%)的价格型下穿子句
_STOP_CLAUSE_TOL = 0.005


# rule:desk.stop_one_effective
def restate_stop_clauses(
    clauses: list[dict[str, Any]], price: Any, basis: str | None
) -> list[dict[str, Any]]:
    """证伪句与腿同口径(纯函数 · 派工单 C 组 C2.5):把止损那一条子句改写成结构止损腿的口径.

    认「止损子句」= 价格型(close / price / close_price)下穿(< / <=)且值与结构止损同价(±0.5%)的子句;
    文本改成 `trigger_ledger.stop_clause_text`(「收盘在 X 之下」/「跌破 X 后 15 分钟没收回」/「盘中触及 X」),
    条件改成同口径的 `stop_clause_condition`(`hold_min` 记在条件里 · 原条件留 `condition_was`)。别的子句原样。
    """
    from src.db.trigger_ledger import stop_clause_condition, stop_clause_text

    try:
        px = float(price)
    except (TypeError, ValueError):
        return list(clauses or [])
    out: list[dict[str, Any]] = []
    for c in clauses or []:
        if not isinstance(c, dict):
            out.append(c)
            continue
        _raw = c.get("condition")
        cond: dict[str, Any] = _raw if isinstance(_raw, dict) else {}
        try:
            v = float(cond.get("value"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            out.append(c)
            continue
        if (
            str(cond.get("metric") or "") in ("close", "price", "close_price")
            and str(cond.get("op") or "") in ("<", "<=")
            and px > 0
            and abs(v - px) / px <= _STOP_CLAUSE_TOL
        ):
            out.append(
                {
                    **c,
                    "text": stop_clause_text(px, basis),
                    "condition": stop_clause_condition(px, basis),
                    "condition_was": dict(cond),
                    "stop_basis": basis,
                }
            )
        else:
            out.append(c)
    return out


# rule:exec.desk_auto_fill
# rule:holding.protection_rolls_daily
def book_execution(
    conn: Any,
    *,
    decision_id: str,
    fill_price: float,
    quantity_pct: float | None = None,
    quantity_shares: int | None = None,
    executed_at: str | None = None,
    note: str | None = None,
    fill_source: str = FILL_SOURCE_REPORT,
    via: str | None = None,
) -> dict[str, Any]:
    """成交记账的同事务部分(**不提交** · 调用方 commit 后再调 `finish_execution`).

    返回 `{"booked": False, "out": {...}}`(幂等 no-op:已回报过 / 落库时已入账 · 调用方原样回执)
    或 `{"booked": True, ...}`(提交后交 `finish_execution`)。拒收抛 `ExecutionBookError`;PG 错误原样抛。
    """
    if fill_source not in FILL_SOURCES:
        raise ExecutionBookError(
            "validate_execution_input", f"fill_source 必须 ∈ {FILL_SOURCES} · 收到 {fill_source!r}"
        )
    validate_fill_input(fill_price, quantity_pct)
    rd = _rd()
    # 🔴 2026-11-12 全面审计(walk-3 F4):先锁账户行、再锁决策行(各入口同一锁序 · 不互锁)—— MCP 即时成交与调度器挂单扫
    #    可能同秒各读同一份现金各判「买得起」⇒ 记出负现金;锁住后第二笔等第一笔提交再读(`desk_fill.fill_row` 同一锁序)
    with conn.cursor(row_factory=tuple_row) as cur:
        cur.execute(
            "SELECT COALESCE(account_id, 'main') FROM decisions WHERE decision_id = %s::uuid",
            (decision_id,),
        )
        _acct_row = cur.fetchone()
        locked_cash: Any = None
        if _acct_row is not None:
            cur.execute(
                "SELECT cash FROM accounts WHERE account_id = %s FOR UPDATE", (str(_acct_row[0]),)
            )
            _c = cur.fetchone()
            locked_cash = _c[0] if _c else None
    with conn.cursor(row_factory=tuple_row) as cur:
        cur.execute(
            "SELECT stock_code, action_type::text, domain, "
            "COALESCE(account_id, 'main') AS account_id, "  # DEC-132 Phase 1 · 执行回写到推荐所属账户
            "source_chain->>'quantity_pct' AS dec_qty, "
            "source_chain->>'price' AS dec_price, "
            "update_log, "  # DEC-158 E3② · 幂等检测(已 dispatch 过不二次累加)
            "thesis_statement, "  # DEC-218 D0 步 10 · 成交时 seed holding_thesis 的论点一句
            "position_before, target_position_pct, "  # 2026-09-16 · 卖出侧两口径折股数
            "decision_class, actually_executed, voided_at "  # 2026-10-16 · 成交事实行防重
            "FROM decisions WHERE decision_id = %s::uuid FOR UPDATE",  # DEC-332 · 两个自动入口同秒碰同一张 ⇒ 锁行
            (decision_id,),
        )
        row = cur.fetchone()
    if row is None:
        raise ExecutionBookError(
            "record_execution",
            f"decision_id={decision_id} 不存在 · 用 query_decisions 查推荐决策的 decision_id 再回报",
        )
    stock_code, pg_action, domain, exec_acct, dec_qty, dec_price = (
        row[0],
        str(row[1]),
        row[2],
        str(row[3] or "main"),
        row[4],
        row[5],
    )
    # ⭐ DEC-158 E3② · 幂等:同 decision 已回报过执行 → 拒二次 dispatch
    prior_log = row[6] or []
    thesis_stmt = row[7]
    dec_pos_before = row[8]
    dec_target = row[9]
    # 🔴 DEC-218 D0 步 10 · 下注单上的可证伪子句 → 买入成交后 seed `holding_thesis.kill_conditions`(提交后 · 见 finish_execution)
    falsification_clauses: list[dict[str, Any]] = []
    for _e in prior_log if isinstance(prior_log, list) else []:
        if isinstance(_e, dict) and _e.get("audit") == "dec218_falsification_clauses":
            falsification_clauses = list(_e.get("clauses") or [])
    # 🔴 2026-09-16:被 void_execution 冲正过的执行条目带 `voided_at`,不算「已回报」
    if any(
        isinstance(e, dict) and e.get("audit") == "dec128_execution" and e.get("voided_at") is None
        for e in (prior_log if isinstance(prior_log, list) else [])
    ):
        return {
            "booked": False,
            "out": {
                "decision_id": decision_id,
                "status": "duplicate_execution_ignored",
                "note": (
                    "E3②(DEC-158):该决策已有执行回报(update_log dec128_execution)· "
                    "本次不再改 holdings/cash(幂等 no-op)· 若为纠错请走 void_execution 冲正后重报"
                ),
            },
        }
    # 🔴 2026-10-16:落库时已标 actually_executed 的成交事实行 ⇒ 当时已入账,再报只回 no-op(冲正过的照常放行)
    if row[11] is True and row[12] is None:
        return {
            "booked": False,
            "out": {
                "decision_id": decision_id,
                "status": "already_booked_at_record",
                "note": (
                    f"该决策落库时已标已执行(decision_class={row[10]} · actually_executed=true),"
                    "持仓 / 现金 / 出场腿当时已入账 · 本次不再改 holdings/cash(no-op)· "
                    "录错请 void_execution 冲正后用同一 decision_id 重报"
                ),
            },
        }
    # 🔴 DEC-332 · 机器入口(即时成交 / 挂单扫)不碰已作废的指令:挂单扫读到在途后、锁行前执行官撤回 / 改挂 ⇒ 这里才看得见
    #    (人工回报照旧放行 —— `void_execution` 冲正后同一 decision_id 重报要走得通)
    if fill_source == FILL_SOURCE_AUTO and row[12] is not None:
        return {
            "booked": False,
            "out": {
                "decision_id": decision_id,
                "status": "voided_skip",
                "note": "指令已作废(撤回 / 改挂取代)· 机器不记成交",
            },
        }
    if domain != "stocks":
        raise ExecutionBookError(
            "record_execution", f"record_execution 仅 stocks domain · 决策 domain={domain}"
        )
    sell_fill: dict[str, Any] | None = None
    if stock_code and str(pg_action) in rd._SELL_FILL_ACTIONS:
        _held_now = rd._read_held_shares(conn, str(stock_code), exec_acct)
        try:
            sell_fill = rd._resolve_sell_fill(
                pg_action=str(pg_action),
                quantity_shares=quantity_shares,
                quantity_pct=quantity_pct,
                held=float(_held_now) if _held_now is not None else None,
                dec_qty=float(dec_qty) if dec_qty else None,
                position_before=(float(dec_pos_before) if dec_pos_before is not None else None),
                target_position_pct=float(dec_target) if dec_target is not None else None,
            )
        except ValueError as e:
            raise ExecutionBookError("validate_execution_input", str(e)) from e
    # 🔴 PLAN 1.7 / DEC-210 · 买入侧成交回报必带真股数
    try:
        if sell_fill is None:
            rd._require_fill_shares(
                action=str(pg_action), quantity_shares=quantity_shares, where="record_execution"
            )
    except ValueError as e:
        raise ExecutionBookError("validate_execution_input", str(e)) from e
    qty = quantity_pct if quantity_pct is not None else (float(dec_qty) if dec_qty else None)
    if (
        sell_fill is None
        and str(pg_action) in rd._PG_BUY_SIDE_ACTION_TYPES
        and not qty
        and quantity_shares
    ):
        _eq = rd._equity_before_fill(conn, exec_acct)
        if not _eq or _eq <= 0:
            raise ExecutionBookError(
                "validate_execution_input",
                f"买入成交 {quantity_shares} 股无法折算仓位比例:账户 {exec_acct} "
                "读不到成交前权益(现金 + 持仓市值)· 未入账(已回滚)· "
                "先 set_account_cash 校准现金再重报,或显式传 quantity_pct",
            )
        qty = round(float(quantity_shares) * float(fill_price) / _eq, 6)
    # 🔴 walk-3 F4:机器入口的买入在锁住的现金上复核一次(判据读现金到这里之间另一笔可能刚扣过)· 不够 ⇒ 拒收(挂单扫接成「记账拒收 · 挂着」)
    if (
        fill_source == FILL_SOURCE_AUTO
        and sell_fill is None
        and str(pg_action) in rd._PG_BUY_SIDE_ACTION_TYPES
        and quantity_shares
        and locked_cash is not None
        and float(quantity_shares) * float(fill_price) > float(locked_cash) + 0.5
    ):
        raise ExecutionBookError(
            "record_execution",
            f"现金不够:买 {int(quantity_shares):,} 股 × {float(fill_price):g} = "
            f"{float(quantity_shares) * float(fill_price):,.0f} > 账户现金 {float(locked_cash):,.0f}"
            "(另一笔同秒刚扣过 · 账本现金不记负 · 下一拍按新现金重判)",
        )
    fill_shares_for_log: float | int | None = quantity_shares
    if sell_fill is not None:
        if sell_fill.get("reduce_frac") is not None:
            qty = round(float(sell_fill["reduce_frac"]), 6)
        elif sell_fill.get("close"):
            qty = 1.0
        fill_shares_for_log = sell_fill.get("sold_shares")
    slippage_pct: float | None = None
    if dec_price:
        try:
            ref = float(dec_price)
            if ref > 0:
                slippage_pct = round((fill_price / ref - 1) * 100, 2)
        except (TypeError, ValueError):
            slippage_pct = None
    exec_entry = {
        "audit": "dec128_execution",
        "fill_price": fill_price,
        "quantity_pct": qty,
        "quantity_shares": fill_shares_for_log,
        "executed_at": executed_at or now_cn().isoformat(timespec="seconds"),
        "slippage_pct": slippage_pct,
        "note": note,
        "recorded_at": now_cn().isoformat(timespec="seconds"),
        "fill_source": fill_source,  # DEC-332 · 机器按行情记 / 人工回报
    }
    conn.execute(
        "UPDATE decisions SET actually_executed = TRUE, "
        "voided_at = NULL, void_reason = NULL, "
        "update_log = COALESCE(update_log, '[]'::jsonb) || %s "
        "WHERE decision_id = %s::uuid",
        (Jsonb([exec_entry]), decision_id),
    )
    holdings_synced = False
    fill_info: dict[str, Any] = {}
    from src.db import candidate_pool as _cp
    from src.db import holdings as _holdings

    if stock_code:
        if pg_action in ("buy", "conditional_buy") and qty:
            _holdings._upsert_raw(
                conn,
                code=stock_code,
                cost_price=fill_price,
                position_size=qty,
                history_event={
                    "date": today_cn().isoformat(),
                    "action": f"execution:{pg_action}",
                    "qty_pct": qty,
                    "quantity_shares": quantity_shares,
                    "price": fill_price,
                    "decision_id": decision_id,
                },
                holding_horizon=None,
                quantity_shares=quantity_shares,
                account_id=exec_acct,
            )
            _cp._remove_raw(conn, stock_code)
            holdings_synced = True
            _cash_res = rd._auto_cash_on_trade(
                conn,
                account_id=exec_acct,
                decision_id=decision_id,
                code=stock_code,
                action=str(pg_action),
                price=fill_price,
                input_shares=quantity_shares,
                strict=fill_source == FILL_SOURCE_AUTO,
            )
            if isinstance(_cash_res, dict) and _cash_res.get("error"):
                fill_info["cash_ledger_error"] = _cash_res["error"]
        elif sell_fill is not None:
            fill_info = rd._apply_sell_fill(
                conn,
                code=str(stock_code),
                acct=exec_acct,
                decision_id=decision_id,
                pg_action=str(pg_action),
                fill_price=float(fill_price),
                resolved=sell_fill,
                strict=fill_source == FILL_SOURCE_AUTO,
            )
            holdings_synced = True
            # 🔴 派工单 C 组 C4(台账 #1308 · 规则 `holding.protection_rolls_daily`「仓了结即关腿」):这笔卖出把股数卖光 ⇒
            #    同一事务关掉这只票名下全部还活着的卖出腿(含观察档保护腿 · 孤儿腿路径上的)· 原因 `position_closed`
            from src.db.trigger_ledger import close_legs_on_position_closed

            _closed_legs = close_legs_on_position_closed(conn, code=str(stock_code))
            if _closed_legs:
                fill_info["legs_closed_on_clear"] = [
                    {"trigger_id": r["trigger_id"], "leg": r.get("leg"), "how": r.get("how")}
                    for r in _closed_legs
                ]
        if pg_action in ("sell", "clear", "reduce_30", "reduce_50"):
            try:
                from src.db.holding_thesis import mark_one_shot_satisfied

                mark_one_shot_satisfied(
                    conn,
                    code=stock_code,
                    account_id=exec_acct,
                    decision_id=str(decision_id),
                    fill_price=float(fill_price),
                )
            except Exception as _e:  # noqa: BLE001 · 状态位失败不拖垮成交入账
                logger.warning(
                    f"record_execution · thesis 一次性条款打勾失败(不影响成交入账)· "
                    f"{stock_code} {type(_e).__name__}: {_e!s:.120}"
                )
    # 🔴 DEC-213 §1.1 / PLAN 4.3 · 买入成交 ⇒ 同事务落卖出侧出场结构(失败不吞 ⇒ 成交不落库)
    exit_structure: dict[str, Any] = {}
    if stock_code and str(pg_action) in rd._FILL_BUY_ACTIONS:
        from src.mcp_servers.trade_plan_tools import build_exit_structure_on_fill

        exit_structure = build_exit_structure_on_fill(
            conn,
            decision_id=str(decision_id),
            code=str(stock_code),
            account_id=exec_acct,
            fill_price=float(fill_price),
        )
        logger.info(
            f"exit_structure_on_fill · record_execution · {stock_code} · "
            f"{exit_structure.get('exit_structure')} · "
            f"plan={exit_structure.get('plan_id')} · "
            f"legs={exit_structure.get('legs_built')}"
        )
        # 派工单 C 组 C2.5:证伪句与腿同口径 —— 成交时种的论点行,止损那一条子句按结构止损腿的口径重写
        _ss = exit_structure.get("structure_stop") if isinstance(exit_structure, dict) else None
        if _ss and falsification_clauses:
            falsification_clauses = restate_stop_clauses(
                falsification_clauses, _ss.get("price"), _ss.get("basis")
            )
    # DEC-332 · 是作战台指令 ⇒ 指令账成交四列(同事务 · 列缺失只 warning)
    directive_marked = mark_directive_filled(
        conn,
        decision_id=str(decision_id),
        fill_price=float(fill_price),
        executed_at=executed_at,
        fill_source=fill_source,
        via=via,
    )
    return {
        "booked": True,
        "decision_id": decision_id,
        "stock_code": stock_code,
        "pg_action": str(pg_action),
        "exec_acct": exec_acct,
        "fill_price": float(fill_price),
        "qty": qty,
        "slippage_pct": slippage_pct,
        "holdings_synced": holdings_synced,
        "fill_info": fill_info,
        "exit_structure": exit_structure,
        "falsification_clauses": falsification_clauses,
        "thesis_stmt": thesis_stmt,
        "fill_source": fill_source,
        "directive_marked": directive_marked,
    }


def finish_execution(booked: dict[str, Any]) -> dict[str, Any]:
    """提交之后:预案连线 + 论点 seed + 回执(与原 MCP 工具同形 · 失败只进回执不冒泡)."""
    if not booked.get("booked"):
        return dict(booked.get("out") or {})
    rd = _rd()
    decision_id = str(booked["decision_id"])
    stock_code = booked.get("stock_code")
    pg_action = str(booked.get("pg_action"))
    logger.info(
        f"record_execution · decision={decision_id} fill={booked.get('fill_price')} qty={booked.get('qty')} "
        f"slippage={booked.get('slippage_pct')}% holdings_synced={booked.get('holdings_synced')} "
        f"source={booked.get('fill_source')}"
    )
    # ⚠️ DEC-171 批2④ / 批2 A-2 · trade_plans 联动(两条写路共用 `_link_fill_to_plan`)
    link = rd._link_fill_to_plan(
        code=str(stock_code),
        side_group=rd._FILL_SIDE_GROUP.get(pg_action, "buy"),
        decision_id=decision_id,
        fill_price=float(booked["fill_price"]) if booked.get("fill_price") else None,
    )
    thesis_seed: dict[str, Any] | None = None
    clauses = booked.get("falsification_clauses") or []
    if stock_code and pg_action in rd._FILL_BUY_ACTIONS and clauses:
        try:
            from src.db import holding_thesis as _ht

            thesis_seed = _ht.seed_thesis_from_clauses(
                code=str(stock_code),
                account_id=str(booked.get("exec_acct") or "main"),
                decision_id=decision_id,
                thesis_text=str(booked.get("thesis_stmt") or ""),
                clauses=clauses,
            )
        except Exception as _e:  # noqa: BLE001 · seed 失败不拖垮成交回执
            thesis_seed = {"seeded": False, "error": f"{type(_e).__name__}: {_e!s:.150}"}
            logger.warning(
                f"record_execution · holding_thesis seed 失败(不影响成交入账)· "
                f"{stock_code} {type(_e).__name__}: {_e!s:.120}"
            )
    out: dict[str, Any] = {
        "decision_id": decision_id,
        "status": "execution_recorded",
        "holdings_synced": booked.get("holdings_synced", False),
        **(booked.get("fill_info") or {}),
        "slippage_pct": booked.get("slippage_pct"),
        "trade_plans_executed": link.get("trade_plans_executed", 0),
        **{k: v for k, v in link.items() if k != "trade_plans_executed"},
    }
    exit_structure = booked.get("exit_structure") or {}
    if exit_structure:
        out["exit_structure"] = exit_structure.get("exit_structure")
        out["exit_plan_id"] = exit_structure.get("plan_id")
        for n in exit_structure.get("advisory_notes") or []:
            out.setdefault("advisories", []).append(str(n))
    if thesis_seed is not None:
        out["holding_thesis_seed"] = thesis_seed
    if out.get("cash_ledger_error"):
        # walk-3 F5:人工入口现金流水没写成 ⇒ 回执如实写(机器入口这种情况已整笔回滚 · 到不了这里)
        out["cash_ledger_ok"] = False
        out.setdefault("advisories", []).append(f"⚠️ {out['cash_ledger_error']}")
    if booked.get("fill_source") == FILL_SOURCE_AUTO:
        out["fill_source"] = FILL_SOURCE_AUTO
    return out


__all__ = [
    "ExecutionBookError",
    "FILL_SOURCES",
    "FILL_SOURCE_AUTO",
    "FILL_SOURCE_REPORT",
    "book_execution",
    "finish_execution",
    "mark_directive_filled",
    "validate_fill_input",
]
