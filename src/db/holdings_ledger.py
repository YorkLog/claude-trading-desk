"""持仓账本三口径**重放**(DEC-173 · 单一真相 · 2026-11-11 台账 #1126 从回填脚本搬进库)

## 它是什么

按 `cost_basis_history`(买卖都带真股数)**重放**加权平均成本(WAC),算出三口径:
  total_invested = Σ(买入价×股数) · total_recovered = Σ(卖出价×股数)
  realized_pnl   = Σ((卖出价 − 卖出当时 WAC) × 卖出股数)

原住 `scripts/dec173_backfill_holdings_ledger.py::_replay`(手跑脚本)。🔴 台账 #1126(2026-11-11):
`void_execution` 冲正后只标 `ledger_gap_n += 1` + CRITICAL「请重跑脚本」⇒ **靠人记得手跑**(铁律 43.2:
答案是「人记得」就换载体)—— XXXXXX 11-06 冲正后 5 天没人跑,持仓读口这只票 `pnl_pct_net` 一直为空。
现在冲正写口**同一事务当场**调 `replay_active_raw` 重放这一只票;脚本改从这里导入(同一把尺)。

## 三条诚实纪律(与 ISSUE-D 病根对称 · 原脚本原样)

1. **不反推不凑数**:任一笔缺股数或缺价 → 计 `ledger_gap_n`,不按比例估算。
2. **股数守恒自检**:重放终态股数必须 == `holdings.quantity_shares`(差 ≤1 股)· 对不上 ⇒ 不写重放值,如实记缺口。
3. **元事件不是成交**:`phantom_purge`(冲正留痕)/ `corporate_action`(除权平移 · 旧条目已换到新坐标)跳过。
   ⚠️ 2026-11-11 前脚本只跳 `phantom_purge` ⇒ 有除权平移的仓重放会被误记一笔缺口(`corporate_action` 认不出)。

记账口径:价×量加减 · 手续费 / 印花税 / 分红 / 滑点一律忽略(用户2026-08-08 授权简化 · 非精确账)。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")

BUY_ACTIONS = ("buy", "add", "add_50", "add_100", "conditional_buy", "short_sell")
SELL_ACTIONS = ("sell", "clear", "trim", "reduce_30", "reduce_50", "cover_short", "cover_partial")
#: 不是成交的元事件(与 `holdings._META_HISTORY_ACTIONS` 同一组 · 读方一律跳过)
META_ACTIONS = ("phantom_purge", "corporate_action")
#: 股数守恒容差(股)· 原脚本同值
SHARE_DRIFT_TOL = 1.0


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def replay_entries(
    hist: list[dict[str, Any]], cash_by_did: Mapping[str, float] | None = None
) -> dict[str, Any]:
    """按 `cost_basis_history` 顺序重放 WAC · 返三口径 + 缺口 + 终态股数 + 逐笔明细(纯函数).

    `cash_by_did`:{decision_id: |cash_ledger.delta|} —— 只给「卖出缺股数但有价」的旧条目反算股数用
    (cash_ledger delta ÷ 成交价 · FIX_PLAN 同法);当前写口的卖出条目都带股数,传空即可。
    合成清仓笔(`_synth=True` · 回填脚本从 cash_ledger 补的)照原脚本处理。
    """
    cash = cash_by_did or {}
    shares = 0.0
    wac = 0.0
    invested = 0.0
    recovered = 0.0
    realized = 0.0
    gap = 0
    trace: list[str] = []
    for e in hist:
        if not isinstance(e, dict):
            continue
        act = str(e.get("action") or "")
        act_base = act.split(":")[-1]  # 'execution:sell' → 'sell'
        price = _f(e.get("price"))
        did = str(e.get("decision_id") or "")
        if act_base in META_ACTIONS:
            continue
        if e.get("_synth"):
            # 合成清仓笔:金额来自 cash_ledger(硬事实)· 股数 = 当前剩余 · 隐含价 = 金额÷股数
            amt = _f(e.get("amount")) or 0.0
            if shares <= 0 or amt <= 0:
                gap += 1
                trace.append(f"  ⚠️ {e.get('date')} {act} 无剩余持仓可对应 → gap")
                continue
            px = amt / shares
            recovered += amt
            realized += (px - wac) * shares
            trace.append(
                f"  − {e.get('date')} {act:<22} {shares:>8,.0f} @ {px:>9.3f}(隐含)→ 持 0 "
                f"已实现 {(px - wac) * shares:>+12,.0f}"
            )
            shares = 0.0
            continue
        if act_base in BUY_ACTIONS:
            qs = _f(e.get("quantity_shares"))
            if price is None or price <= 0 or qs is None or qs <= 0:
                gap += 1
                trace.append(f"  ⚠️ {e.get('date')} {act} 缺股数/价 → gap(不反推)")
                continue
            invested += price * qs
            wac = (wac * shares + price * qs) / (shares + qs) if shares + qs > 0 else price
            shares += qs
            trace.append(
                f"  + {e.get('date')} {act:<12} {qs:>8,.0f} @ {price:>9.3f} → 持 {shares:>9,.0f} WAC {wac:>9.3f}"
            )
        elif act_base not in SELL_ACTIONS:
            # 既非买也非卖也非元事件 = 认不出的 legacy 事件(05-12 回填期 `seed` 等无结构行)
            # → 计缺口(不静默跳过 · 否则 inv=rec=0 gap=0 长得像「这票没交易过」)
            gap += 1
            trace.append(f"  ⚠️ {e.get('date')} action={act!r} 认不出 → gap(legacy 无结构)")
            continue
        else:
            qs = _f(e.get("quantity_shares"))
            if qs is None and price and price > 0 and did in cash:
                qs = round(cash[did] / price)  # cash_ledger delta ÷ 成交价(FIX_PLAN 同法)
            if price is None or price <= 0 or qs is None or qs <= 0:
                gap += 1
                trace.append(f"  ⚠️ {e.get('date')} {act} 缺股数/价 → gap(不反推)")
                continue
            qs = min(qs, shares) if shares > 0 else qs
            recovered += price * qs
            realized += (price - wac) * qs
            shares -= qs
            trace.append(
                f"  − {e.get('date')} {act:<12} {qs:>8,.0f} @ {price:>9.3f} → 持 {shares:>9,.0f} "
                f"已实现 {(price - wac) * qs:>+12,.0f}"
            )
    return {
        "total_invested": round(invested, 2),
        "total_recovered": round(recovered, 2),
        "realized_pnl": round(realized, 2),
        "ledger_gap_n": gap,
        "end_shares": round(shares, 4),
        "end_wac": round(wac, 4),
        "trace": trace,
    }


def replay_verdict(res: Mapping[str, Any], expect_shares: float | None) -> tuple[bool, str]:
    """重放结果能不能写回(纯函数):缺口 0 ∧ 股数守恒(|终态 − 表内| ≤ 容差)才算干净."""
    if int(res.get("ledger_gap_n") or 0) > 0:
        return False, f"重放仍有 {res.get('ledger_gap_n')} 笔缺股数 / 价 / 认不出(不反推)"
    if expect_shares is None:
        return False, "表内股数为空 ⇒ 守恒无从核对"
    drift = float(res.get("end_shares") or 0.0) - float(expect_shares)
    if abs(drift) > SHARE_DRIFT_TOL:
        return (
            False,
            f"股数守恒不成立:重放终态 {res.get('end_shares')} vs 表内 {expect_shares}(差 {drift:+g})",
        )
    return True, "ok"


def replay_active_raw(conn: Any, *, code: str, account_id: str) -> dict[str, Any]:
    """冲正写口当场重放一只**在场**持仓的三口径(同一事务 · 不 commit · 台账 #1126).

    干净(缺口 0 ∧ 股数守恒)⇒ 三口径写重放值、`ledger_gap_n = 0`;
    不干净 ⇒ **三口径一格不动**、`ledger_gap_n += 1`(= 改前行为 · 诚实缺省),原因进回执。
    在场行不存在(冲正后已无持仓)⇒ 返 `{"replayed": False, "reason": "no_active_row"}`,不写。
    """
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT quantity_shares, cost_basis_history, direction FROM holdings "
            "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, account_id),
        )
        row = cur.fetchone()
    if row is None:
        return {"replayed": False, "clean": False, "reason": "no_active_row"}
    hist = list(row.get("cost_basis_history") or [])
    sell_dids = [
        str(e.get("decision_id"))
        for e in hist
        if isinstance(e, dict)
        and e.get("decision_id")
        and e.get("quantity_shares") is None
        and str(e.get("action") or "").split(":")[-1] in SELL_ACTIONS
    ]
    cash: dict[str, float] = {}
    if sell_dids:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT decision_id::text AS did, delta FROM cash_ledger "
                "WHERE decision_id::text = ANY(%s) AND delta IS NOT NULL",
                (sell_dids,),
            )
            cash = {str(r["did"]): abs(float(r["delta"])) for r in cur.fetchall()}
    res = replay_entries(hist, cash)
    clean, why = replay_verdict(res, _f(row.get("quantity_shares")))
    if clean and str(row.get("direction") or "long") != "long":
        # 独立评审 ④:重放只按多头算已实现(卖价 − WAC);空头平仓符号相反(`_ledger_apply_sell`)⇒ 不写重放值
        clean, why = False, f"direction={row.get('direction')} · 重放只认多头 ⇒ 不写重放值"
    if clean:
        conn.execute(
            "UPDATE holdings SET total_invested = %s, total_recovered = %s, realized_pnl = %s, "
            "ledger_gap_n = 0 WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (res["total_invested"], res["total_recovered"], res["realized_pnl"], code, account_id),
        )
    else:
        conn.execute(
            "UPDATE holdings SET ledger_gap_n = ledger_gap_n + 1 "
            "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, account_id),
        )
        logger.critical(
            f"holdings_ledger · {code} 冲正后当场重放不干净({why})⇒ 三口径不动、ledger_gap_n += 1 · "
            "pnl_pct_net 返 None(诚实缺省 · DEC-173)· 逐笔明细见回执 trace"
        )
    return {
        "replayed": True,
        "clean": clean,
        "reason": why,
        "total_invested": res["total_invested"],
        "total_recovered": res["total_recovered"],
        "realized_pnl": res["realized_pnl"],
        "end_shares": res["end_shares"],
        "trace": res["trace"],
    }


__all__ = [
    "BUY_ACTIONS",
    "META_ACTIONS",
    "SELL_ACTIONS",
    "replay_active_raw",
    "replay_entries",
    "replay_verdict",
]
