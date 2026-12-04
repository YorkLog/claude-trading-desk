"""敞口/净值时序读取(DEC-173 收尾批 · 2026-08-08)

## 为什么补这把读工具

`holdings_eod_snapshot`(每交易日 22:50 写 · 敞口加权浮盈时序)**零程序读方**。
唯一提到它的地方是 `dec071_reminders.py` —— 那是往告警卡片里写一句
「评估数据底座:`SELECT * FROM holdings_eod_snapshot ORDER BY snapshot_date`」,
而系统里**没有任何工具能跑这条 SELECT**。同 `fund_portfolio_quarterly` 一个病:
把「叫人做一件做不到的事」记成了「数据没人用」。

2026-06-17 全系统审计第 176 行已点名(「writer 22:50 daily · 0 MCP query ·
DEC-071 期中/期末评估卡指向它 · 缺读工具」),排进 E 组后未落地。

## 到期日(🪦 已撤)

原 DEC-165 激进期期中 / 期末评估卡指向本读口;2026-10-18 DEC-294 激进期整层退役、`dec071_reminders` 停用 ⇒
不再有那三张卡。本读口照旧是周会 / 庭读敞口与 NAV 时序的正式通道。

## 与 nav 的分工(别混)

- `nav_eod_snapshot` = **相对净值指数**(nav_index / peak / drawdown_pct)· 原激进期 auto-fallback 第③档
  「NAV 峰值回撤≥25%」读它(该触发器随 DEC-294 退役 · 回撤读数照旧印投资读数「对冲四条 ①」)· flow-immune(本金存取不污染)
- `holdings_eod_snapshot` = **敞口加权未实现浮盈**(gross_exposure / weighted_unrealized_pnl_pct)
  · 回答「仓位铺多开、浮盈浮亏多少」· **不含已实现**
两条曲线回答不同问题,本模块一次返回并排,省得消费方各查一次再对不齐日期。
"""

from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row

from src.db.pool import db_session

_SERIES_SQL = """
SELECT COALESCE(h.snapshot_date, n.snapshot_date) AS snapshot_date,
       h.position_count, h.gross_exposure, h.weighted_unrealized_pnl_pct,
       n.nav_index, n.daily_return_pct, n.peak_index, n.drawdown_pct, n.degraded
FROM holdings_eod_snapshot h
FULL OUTER JOIN nav_eod_snapshot n
  ON n.snapshot_date = h.snapshot_date AND n.account_id = h.account_id
WHERE COALESCE(h.account_id, n.account_id) = %(acct)s
  AND COALESCE(h.snapshot_date, n.snapshot_date) >= CURRENT_DATE - %(days)s
ORDER BY 1 DESC
LIMIT %(limit)s
"""


def query_exposure_series(
    *, account_id: str = "main", days_back: int = 120, limit: int = 400
) -> dict[str, Any]:
    """敞口加权浮盈 + 净值指数并排时序(snapshot_date DESC)· 附区间极值与缺口如实标注."""
    params = {
        "acct": account_id,
        "days": max(1, min(int(days_back), 1095)),
        "limit": max(1, min(int(limit), 2000)),
    }
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SERIES_SQL, params)
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return {
            "account_id": account_id,
            "rows": [],
            "summary": {},
            "notes": [
                f"账户 {account_id} 近 {params['days']} 天无快照行"
                "(非故障:holdings_eod_snapshot 22:50 / nav_eod_snapshot 22:52 每交易日写)"
            ],
        }
    pnl = [
        float(r["weighted_unrealized_pnl_pct"])
        for r in rows
        if r["weighted_unrealized_pnl_pct"] is not None
    ]
    dd = [float(r["drawdown_pct"]) for r in rows if r["drawdown_pct"] is not None]
    # ⚠️ 两张表各写各的 → 任一侧缺行都要如实点出来,不能让消费方以为曲线是连续的
    miss_h = sum(1 for r in rows if r["weighted_unrealized_pnl_pct"] is None)
    miss_n = sum(1 for r in rows if r["nav_index"] is None)
    summary = {
        "n_days": len(rows),
        "first_date": str(rows[-1]["snapshot_date"]),
        "last_date": str(rows[0]["snapshot_date"]),
        "pnl_pct_latest": pnl[0] if pnl else None,
        "pnl_pct_min": min(pnl) if pnl else None,
        "pnl_pct_max": max(pnl) if pnl else None,
        "nav_latest": float(rows[0]["nav_index"]) if rows[0]["nav_index"] is not None else None,
        "drawdown_pct_latest": dd[0] if dd else None,
        # ⚠️ drawdown_pct 落库为**负值**(-13.478 = 回撤 13.478%)⇒ 最差 = min 不是 max。
        # 首版写成 max,把真实最差 −14.95% 报成 −4.39% —— 这条数字是 4 auto-fallback
        # 第③档「峰值回撤≥25%」的对照面,报小了等于把风控警报往后推。
        "drawdown_pct_worst": min(dd) if dd else None,
        "drawdown_pct_worst_abs": round(abs(min(dd)), 4) if dd else None,
    }
    notes = [
        "`weighted_unrealized_pnl_pct` = 敞口加权**未实现**浮盈(不含已实现 · 不含费用与分红)",
        "`nav_index`/`drawdown_pct` = 相对净值指数(flow-immune · 本金存取不污染)· "
        "峰值回撤读数 = 投资读数「对冲四条 ①」同源(原激进期 auto-fallback 第③档已随 DEC-294 退役 · 只报数)",
    ]
    if miss_h or miss_n:
        notes.append(
            f"⚠️ 缺口如实:敞口侧缺 {miss_h} 天 / 净值侧缺 {miss_n} 天(两 job 各写各的,不是同一条曲线)"
        )
    return {"account_id": account_id, "rows": rows, "summary": summary, "notes": notes}


# ── DEC-332 §5.6 · 峰值回撤「自 2026-11-12 起」口径(旧序列留档不删)──────────────────────

_NAV_SINCE_SQL = """
SELECT snapshot_date, nav_index FROM nav_eod_snapshot
 WHERE account_id = %(acct)s AND nav_index IS NOT NULL
   AND snapshot_date >= (SELECT COALESCE(max(snapshot_date), %(since)s) FROM nav_eod_snapshot
                          WHERE account_id = %(acct)s AND snapshot_date < %(since)s)
 ORDER BY snapshot_date
"""


def drawdown_since_rows(rows: list[dict[str, Any]]) -> float | None:
    """纯函数:净值序列(含起点前最后一天作基准)⇒ 末值相对区间峰值的回撤(小数 · ≤0)· 少于一行 ⇒ None."""
    navs = [float(r["nav_index"]) for r in rows if r.get("nav_index") is not None]
    if not navs:
        return None
    peak = max(navs)
    return navs[-1] / peak - 1.0 if peak > 0 else None


def nav_drawdown_since(conn: Any, *, account_id: str = "main", since: Any = None) -> float | None:
    """净值自 `since`(默认 2026-11-12 · 第一个直接成交交易日)起的峰值回撤 —— 与旧序列 `nav_eod_snapshot.drawdown_pct`(上线以来)并排印.

    🔴 DEC-332 §N:现金改 N 万的入金按 capital-aware 不算收益(净值 flow-immune);直接成交期起「作战台现场执行的盈利情况」
    要从新起点量,旧序列的峰值属于人执行期,留档不删。基准 = `since` 前最后一个净值点(没有 ⇒ 从 `since` 当天起)。
    """
    from src.core.exec_era import AUTO_FILL_FIRST_TRADE_DAY

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _NAV_SINCE_SQL, {"acct": account_id, "since": since or AUTO_FILL_FIRST_TRADE_DAY}
        )
        return drawdown_since_rows([dict(r) for r in cur.fetchall()])
