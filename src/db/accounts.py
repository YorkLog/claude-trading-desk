"""账户本金账本 PG 访问层(DEC-132 Phase 2 · capital-aware 真值地基)

模块定位:capital_flows(本金存取账本)+ accounts.cash(账户权益现金底)的读写单一入口
+ 「市值 ÷ 账户权益」读时派生 position_size 的纯函数。

⚠️ DEC-132 Phase 2 钦定(2026-06-15 · 用户拍板 D1/D5 · Q1/Q2 口径)
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-132-capital-aware-multi-account-ledger-2026-06-15.md §3/§4

## 设计口径(用户 2026-06-15 拍板)

- **账户权益(position_size 分母)= accounts.cash(可用现金)+ Σ(quantity_shares × current_price)**
  · ⚠️ DEC-157(2026-07-01 · 用户拍板 · 推翻下方原(略))· 现金三源维护:
    ① 本金存取(capital_flows · 银行转入转出)② **成交自动增减(_apply_trade_cash_delta_raw · 真实成交
    买-卖+ · 忽略费用 · 幂等 by decision_id · DEC-157 治占比长期 fallback 误导减仓)** ③ EOD 对账
    (set_account_cash · 周期对券商真值 true-up 吸收费用漂移 · 不再每天必问)
  · 单票占比正常 ≤1.0 · >1.0 现在只可能是数据问题(账户全现金 · 杠杆已随 DEC-214 C-3b 移除;DEC-132 §4.2 当时允许杠杆下 >1)
- **position_size 列保留为 NOT NULL fallback**(dispatch 继续写意图比例 quantity_pct)·
  只有当某行 quantity_shares 非空且账户 cash 非空时 · 读时派生真占比覆盖之(basis='derived')·
  否则用列里 fallback(basis='fallback')· 真股数录入前行为零变化 = 最低风险向后兼容。
- **capital-aware 激活开关 = accounts.cash IS NOT NULL**:cash 为 NULL(当前生产态)→ 全账户 fallback
  · 行为与 Phase 1.5 完全一致 · 用户首次 record_capital_flow / set_account_cash 后才进派生态。

## 边界(本批不做 · 显式记录防 silent drift)

- **空头(direction='short')不进派生**:short 的权益账务(融券提款进现金 + notional 随价涨为负债)
  口径更复杂 · 本批 short 行一律 fallback(沿用 short_notional 单独口径)· 待用户有空头实盘需求再设计。
- record_capital_flow / set_account_cash 不主动建议用户加减本金(红线 · feedback_funding_addition_is_user_decision)。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any, cast

import psycopg

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session, transactional

logger = get_logger("db")

# 主账户常量(0078 种子 · is_system_managed=true)
MAIN_ACCOUNT = "main"


# ────────────────────────────────────────────────────────────
# 1 · 纯函数(无 DB · 可单测)· 账户权益 + position_size 读时派生
# ────────────────────────────────────────────────────────────


def _num(v: Any) -> float | None:
    """Decimal / int / float / None → float | None(派生用比例 · float 足够)."""
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def compute_account_equity(
    cash: Decimal | float | None,
    holdings_rows: list[dict[str, Any]],
) -> float | None:
    """账户权益 = 可用现金 + Σ(quantity_shares × current_price)(仅 long 计市值)。

    用户 2026-06-15 拍板 Q1:分母 = 现金 + 持仓市值(非(略))。

    返回:
    - cash 为 None → None(账户未 capital-aware · 不派生)
    - cash 非 None → float 权益(现金 + 可计市值的 long 持仓)
      · 缺 shares / 缺 current_price / short 的行不计入市值(沿 fallback · 见模块边界)
    """
    if cash is None:
        return None
    equity = float(cash)
    for r in holdings_rows:
        if (r.get("direction") or "long") == "short":
            continue  # 空头不进权益市值(边界 · 见模块 docstring)
        qs = _num(r.get("quantity_shares"))
        px = _num(r.get("current_price"))
        if qs is not None and px is not None and qs > 0 and px > 0:
            equity += qs * px
    return equity


def apply_derived_position_size(
    rows: list[dict[str, Any]],
    cash_by_account: Mapping[str, Decimal | float | None],
) -> list[dict[str, Any]]:
    """按账户把 position_size 升级为读时派生真占比(市值 ÷ 账户权益)。

    DEC-132 Phase 2 D1(用户 Q1/Q2 拍板)· 不可变:返回新 dict list(不改入参)。

    入参:
    - rows:持仓行 list[dict] · 每行需含 account_id / direction / quantity_shares /
      current_price / position_size(fallback 意图比例)
    - cash_by_account:{account_id: cash 或 None} · 某账户 cash 为 None → 该账户全 fallback

    每行返回新增 `position_size_basis` ∈ {'derived','fallback'}:
    - 'derived':该行 long 且有真股数 + 现价 + 账户 cash 非空 + 权益>0 →
      position_size = round(market_value / equity, 6)(>1.0 = 数据问题 · 杠杆已随 DEC-214 C-3b 移除)
    - 'fallback':其余(cash 为 None / 缺股数现价 / short)→ position_size 保持列里 quantity_pct 意图值
    """
    # 按 account 分组(默认 main)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        grouped[str(r.get("account_id") or MAIN_ACCOUNT)].append(r)

    out: list[dict[str, Any]] = []
    for acct, acct_rows in grouped.items():
        cash = cash_by_account.get(acct)
        equity = compute_account_equity(cash, acct_rows)
        for r in acct_rows:
            new_row = dict(r)
            derived: float | None = None
            if equity is not None and equity > 0 and (r.get("direction") or "long") != "short":
                qs = _num(r.get("quantity_shares"))
                px = _num(r.get("current_price"))
                if qs is not None and px is not None and qs > 0 and px > 0:
                    derived = round(qs * px / equity, 6)
            if derived is not None:
                new_row["position_size"] = derived
                new_row["position_size_basis"] = "derived"
            else:
                new_row["position_size_basis"] = "fallback"
            out.append(new_row)
    return out


# ────────────────────────────────────────────────────────────
# 2 · DB 读(失败优雅兜底 · 不抛 · 沿 holdings.py 范式)
# ────────────────────────────────────────────────────────────


def get_account_cash(account_id: str = MAIN_ACCOUNT) -> Decimal | None:
    """读账户可用现金底 · 不存在的账户 / cash 为 NULL → None(= 未 capital-aware)."""
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT cash FROM accounts WHERE account_id = %s",
                (account_id,),
            ) as cur,
        ):
            row = cur.fetchone()
        if row is None:
            return None
        return cast("Decimal | None", row.get("cash"))
    except Exception as e:  # noqa: BLE001 · PG 失败兜底(读侧不抛)
        logger.warning(f"accounts.get_account_cash({account_id}) failed · {type(e).__name__}: {e}")
        return None


def get_accounts_cash_map() -> dict[str, Decimal | None]:
    """全账户 cash map · {account_id: cash 或 None}· 供跨账户派生(list_active(None))用."""
    try:
        with (
            db_session() as conn,
            conn.execute("SELECT account_id, cash FROM accounts") as cur,
        ):
            return {str(r["account_id"]): r.get("cash") for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"accounts.get_accounts_cash_map failed · {type(e).__name__}: {e}")
        return {}


def list_system_managed_account_ids() -> list[str]:
    """is_system_managed=true 的账户 id 列表(NAV/止损监控只作用于这些 · D3)。

    ⚠️ 2026-06-16(DEC-132 §19)起 D6 学习闭环纯度改按 source='scheduled_task' 不再用账户:
    本函数只服务 ①持仓监控/止损(position_risk_watch)②per-account NAV(holdings_snapshot)·
    ③校准喂养已由 winrate_strata/intel_jobs 的 source 过滤接管(招商等手动仓在 main 也被排除)。
    """
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT account_id FROM accounts WHERE is_system_managed = true ORDER BY account_id"
            ) as cur,
        ):
            return [str(r["account_id"]) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"accounts.list_system_managed_account_ids failed · {type(e).__name__}: {e}")
        return []


# ────────────────────────────────────────────────────────────
# 3 · DB 写(@transactional · 失败抛 TransactionError · 写侧要响)
# ────────────────────────────────────────────────────────────


def _to_money(amount: Decimal | int | float | str) -> Decimal:
    """金额归一为 Decimal(防 float 误差 · 经 str 转换保真)."""
    if isinstance(amount, Decimal):
        return amount
    return Decimal(str(amount))


def _record_capital_flow_raw(
    conn: psycopg.Connection[Any],
    *,
    account_id: str,
    flow_date: date,
    amount: Decimal,
    note: str | None,
) -> int:
    """裸版本 · 接受外部 conn · 不 commit(供其它原子事务复用)。

    原子:INSERT capital_flows(如实账本)+ UPDATE accounts.cash = COALESCE(cash,0)+amount。
    首次对 cash=NULL 账户存入 → cash 从 NULL 变真值 = capital-aware 激活时刻。
    返回新 flow_id。
    """
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO capital_flows (account_id, flow_date, amount, note) "
            "VALUES (%s, %s, %s, %s) RETURNING flow_id",
            (account_id, flow_date, amount, note),
        )
        row = cur.fetchone()
        # row-factory-agnostic:pool 走 dict_row(db_session)· MCP 走 raw tuple(psycopg.connect)
        flow_id = int(row["flow_id"] if isinstance(row, dict) else row[0])  # type: ignore[index]
        # accounts.cash 同步(本金存取改变可用现金 · COALESCE 处理 NULL→激活)
        cur.execute(
            "UPDATE accounts SET cash = COALESCE(cash, 0) + %s WHERE account_id = %s",
            (amount, account_id),
        )
    return flow_id


@transactional(operation="accounts_record_capital_flow")
def record_capital_flow(
    conn: psycopg.Connection[Any],
    *,
    account_id: str = MAIN_ACCOUNT,
    amount: Decimal | int | float | str,
    flow_date: date | None = None,
    note: str | None = None,
) -> int:
    """如实记录一笔本金存取 + 同步 accounts.cash(原子)。

    DEC-132 Phase 2(2026-06-15)· 账本记事实:
    - amount > 0 = 存入本金 · amount < 0 = 取出本金(numeric 元 · 经 Decimal 保真)
    - 同步 accounts.cash += amount(NAV capital-flow-aware 的本金流真值来源)
    - flow_date 缺省 = 北京今日(today_cn)

    返回新 flow_id。account_id 须已在 accounts 表(FK)· 否则 ForeignKeyViolation。
    """
    return _record_capital_flow_raw(
        conn,
        account_id=account_id,
        flow_date=flow_date or today_cn(),
        amount=_to_money(amount),
        note=note,
    )


def _set_account_cash_raw(
    conn: psycopg.Connection[Any],
    *,
    account_id: str,
    cash: Decimal,
) -> None:
    """裸版本 · 接受外部 conn · 不 commit(供 MCP 工具用自身 raw 连接复用)。"""
    conn.execute(
        "UPDATE accounts SET cash = %s WHERE account_id = %s",
        (cash, account_id),
    )


@transactional(operation="accounts_set_cash")
def set_account_cash(
    conn: psycopg.Connection[Any],
    *,
    account_id: str = MAIN_ACCOUNT,
    cash: Decimal | int | float | str,
) -> None:
    """对券商真值 true-up 设账户可用现金(权威绝对值快照 · 覆盖非增减)。

    ⚠️ DEC-157(2026-07-01 · 用户拍板 · 推翻 DEC-132 Q1(略)):成交现由
    _apply_trade_cash_delta_raw 自动增减 cash(买-卖+ · 忽略费用)· 本函数降级为**周期性对券商真值
    true-up**——吸收累积的费用漂移(cash 因忽略印花税/佣金会略高于券商真值)· eod_log **不再每天必问**
    可用资金(用户拍板(略)· 仅用户主动报券商真值时才 SET)。

    ⭐ DEC-158 E3④(2026-07-04):true-up 写审计行进 cash_ledger(旧值→新值快照 · reason
    前缀 true_up · decision_id NULL)—— 治「set 覆盖后旧值无痕 · 漂移量不可审计」。
    """
    set_account_cash_with_audit_raw(conn, account_id=account_id, cash=_to_money(cash))


def set_account_cash_with_audit_raw(
    conn: psycopg.Connection[Any],
    *,
    account_id: str,
    cash: Decimal,
) -> None:
    """DEC-158 E3④ · true-up + 审计行(裸版本 · MCP 工具与 @transactional 双入口共用)."""
    with conn.cursor() as cur:
        cur.execute("SELECT cash FROM accounts WHERE account_id = %s", (account_id,))
        row = cur.fetchone()
        old_cash = (row["cash"] if isinstance(row, dict) else row[0]) if row is not None else None
    _set_account_cash_raw(conn, account_id=account_id, cash=cash)
    delta = cash - old_cash if old_cash is not None else cash
    conn.execute(
        "INSERT INTO cash_ledger (account_id, decision_id, code, delta, reason) "
        "VALUES (%s, NULL, NULL, %s, %s)",
        (
            account_id,
            delta,
            f"true_up:{old_cash if old_cash is not None else 'NULL'}→{cash}"
            f"@{today_cn().isoformat()}",
        ),
    )


def _apply_trade_cash_delta_raw(
    conn: psycopg.Connection[Any],
    *,
    account_id: str,
    decision_id: Any,
    code: str | None,
    delta: Decimal | int | float | str,
    reason: str | None,
) -> bool:
    """DEC-157(2026-07-01)· 成交驱动 cash 增减(幂等 · 只碰成交不碰 capital_flows 本金存取)。

    推翻 DEC-132「不在每笔下单自动扣减」(用户 2026-07-01 拍板):真实成交(买 delta<0 / 卖 delta>0)
    自动增减 accounts.cash · 忽略印花税/佣金(set_account_cash 周期 true-up 吸收漂移)。

    幂等:INSERT cash_ledger(decision_id UNIQUE)ON CONFLICT DO NOTHING → 仅真插入才 UPDATE cash
    (同一 decision 重复回报[dispatch + record_execution 双入口]不重复扣)。
    cash 为 NULL(未 capital-aware)→ 不动(返 False · 无基线不能凭空扣成负)· 待 set_account_cash 激活。
    不进 capital_flows(NAV flow-immune 只剔本金存取 · 成交是权益内部重分类不改权益 · 不算 flow 事件)。
    返回 True=本次真扣了 cash / False=跳过(cash NULL 或已记过账)。接受外部 conn · 不 commit(供成交原子事务复用)。
    """
    amount = _to_money(delta)
    with conn.cursor() as cur:
        cur.execute("SELECT cash FROM accounts WHERE account_id = %s", (account_id,))
        row = cur.fetchone()
        if row is None:
            return False
        cash = row["cash"] if isinstance(row, dict) else row[0]
        if cash is None:
            return False  # 未 capital-aware · 无基线 · 不自动记账(待 set_account_cash)
        cur.execute(
            "INSERT INTO cash_ledger (account_id, decision_id, code, delta, reason) "
            "VALUES (%s, %s::uuid, %s, %s, %s) ON CONFLICT (decision_id) DO NOTHING",
            (account_id, str(decision_id), code, amount, reason),
        )
        if cur.rowcount != 1:
            return False  # 已记过账(幂等命中)· 不重复扣
        cur.execute(
            "UPDATE accounts SET cash = cash + %s WHERE account_id = %s",
            (amount, account_id),
        )
    return True


def apply_cash_reversal_raw(
    conn: psycopg.Connection[Any],
    *,
    account_id: str,
    marker: str,
    code: str | None,
    delta: Decimal | int | float | str,
) -> bool:
    """DEC-158 E1④/E3① · 冲正/回补行(decision_id=NULL · reason=marker 幂等)· 接受外部 conn.

    cash_ledger.decision_id UNIQUE 已被原成交行占用 → 冲正行走 decision_id=NULL +
    reason 全串唯一 marker(如 'void:<decision_id>')幂等:同 marker 已存在 → 不重复冲。
    cash 为 NULL(未 capital-aware)→ 不动(返 False · 与 _apply_trade_cash_delta_raw 同语义)。
    """
    amount = _to_money(delta)
    with conn.cursor() as cur:
        cur.execute("SELECT cash FROM accounts WHERE account_id = %s", (account_id,))
        row = cur.fetchone()
        if row is None:
            return False
        cash = row["cash"] if isinstance(row, dict) else row[0]
        if cash is None:
            return False
        cur.execute("SELECT 1 FROM cash_ledger WHERE reason = %s LIMIT 1", (marker,))
        if cur.fetchone() is not None:
            return False  # 幂等命中 · 同 marker 已冲过
        cur.execute(
            "INSERT INTO cash_ledger (account_id, decision_id, code, delta, reason) "
            "VALUES (%s, NULL, %s, %s, %s)",
            (account_id, code, amount, marker),
        )
        cur.execute(
            "UPDATE accounts SET cash = cash + %s WHERE account_id = %s",
            (amount, account_id),
        )
    return True


def list_cash_ledger(
    account_id: str = MAIN_ACCOUNT, *, days_back: int = 30, limit: int = 100
) -> list[dict[str, Any]]:
    """DEC-158 E3⑤ · cash_ledger 读侧(holdings_read query_cash_ledger 用 · LLM 对账「这笔扣没扣钱」)."""
    sql = (
        "SELECT ledger_id, account_id, decision_id, code, delta, reason, created_at "
        "FROM cash_ledger WHERE account_id = %(acct)s "
        "AND created_at >= now() - make_interval(days => %(days)s) "
        "ORDER BY created_at DESC, ledger_id DESC LIMIT %(limit)s"
    )
    with (
        db_session() as conn,
        conn.execute(
            sql,
            {
                "acct": account_id,
                "days": max(1, int(days_back)),
                "limit": max(1, min(int(limit), 500)),
            },
        ) as cur,
    ):
        out = []
        for r in cur.fetchall():
            d = dict(r)
            d["delta"] = _num(d.get("delta"))
            if d.get("created_at") is not None:
                d["created_at"] = d["created_at"].isoformat()
            if d.get("decision_id") is not None:
                d["decision_id"] = str(d["decision_id"])
            out.append(d)
        return out


_SQL_EQUITY_HOLDINGS = (
    "SELECT direction, quantity_shares, "
    "COALESCE(current_price, cost_price) AS current_price FROM holdings "
    "WHERE account_id = %s AND closed_at IS NULL"
)


def account_equity(account_id: str = MAIN_ACCOUNT, *, conn: Any = None) -> float | None:
    """账户权益便捷查询 = cash + Σ(long 持仓市值)· cash 为 None → None。

    自包含 SELECT(direction/quantity_shares/current_price)+ compute_account_equity 纯函数 ·
    不经 holdings.list_active(避免与 C2b 读层耦合 · quantity_shares 列 0079 已加)。

    `conn` 给了(台账 #1174 D4 · `battle_plan_snapshot` 传它自己那条)⇒ 现金与持仓都在这条连接上读,一个保存点包住
    (读挂只回滚这一段、不毒化调用方的事务)· **不另开会话**(面板 / 读口外层已持一条,嵌套开会话会把小连接池耗尽);
    不给 ⇒ 照旧各自开会话(别的调用方行为不变)。
    """
    if conn is not None:
        return _account_equity_on(conn, account_id)
    cash = get_account_cash(account_id)
    if cash is None:
        return None
    try:
        with (
            db_session() as conn,
            conn.execute(_SQL_EQUITY_HOLDINGS, (account_id,)) as cur,
        ):
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读侧兜底
        logger.warning(f"accounts.account_equity({account_id}) failed · {type(e).__name__}: {e}")
        return None
    return compute_account_equity(cash, rows)


def _account_equity_on(conn: Any, account_id: str) -> float | None:
    """`account_equity` 在调用方给的连接上读(现金 + 持仓同一个保存点 · 读挂 ⇒ None 并回滚到保存点)."""
    from psycopg.rows import dict_row

    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT cash FROM accounts WHERE account_id = %s", (account_id,))
            row = cur.fetchone()
            cash = row.get("cash") if row else None
            if cash is None:
                return None
            cur.execute(_SQL_EQUITY_HOLDINGS, (account_id,))
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读侧兜底
        logger.warning(
            f"accounts.account_equity({account_id} · 调用方连接) failed · {type(e).__name__}: {e}"
        )
        return None
    return compute_account_equity(cash, rows)


__all__ = [
    "MAIN_ACCOUNT",
    "_apply_trade_cash_delta_raw",  # DEC-157 · 成交驱动 cash 记账(record_decision dispatch/execution 复用)
    "account_equity",
    "apply_derived_position_size",
    "compute_account_equity",
    "get_account_cash",
    "get_accounts_cash_map",
    "list_system_managed_account_ids",
    "record_capital_flow",
    "set_account_cash",
]
