"""数据完整性审计 · `intraday_bars_daily` 分钟线 vs `daily_quotes` 日线全量对账(2026-08-15).

触发:用户「有没有可能是我的数据整理有问题呢?检查一下我们的原始数据?…金额 方向 成交量
每日差额对比 以及数据源正确与否的抽查」。

⚠️ 本表**从未被对过账** —— DEC-176 的 147 万样本跑在日线上(其 line 237/425 自述
「daily_quotes 求不出」「待 intraday_bars_daily 积累约半年后重测」),
所以 F1 是第一个真正消费这张表的分析,而它的正确性此前无人验证。

纪律 2「全量核不抽查」:本脚本核**全部** (code, trade_date),不采样。
"""

from __future__ import annotations

import json
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

# 容差:价格 1 分钱;量/额 千分之一(分钟线四舍五入累积)
PX_TOL = 0.011
RATIO_TOL = 0.001

_SQL_RECON = """
WITH m AS (
    SELECT code, trade_date,
           (ARRAY_AGG(open  ORDER BY bar_time))[1]      AS m_open_first,
           (ARRAY_AGG(close ORDER BY bar_time))[1]      AS m_close_first,
           (ARRAY_AGG(close ORDER BY bar_time DESC))[1] AS m_close_last,
           MAX(high) AS m_high, MIN(low) AS m_low,
           SUM(volume) AS m_vol, SUM(amount) AS m_amt,
           COUNT(*) AS n_bars, COUNT(DISTINCT bar_time) AS n_distinct_bt
    FROM intraday_bars_daily
    -- 🔴 0155:只对个股对账。`daily_quotes` 是**个股表** —— 指数与 ETF 在里面
    --    分别是 0 行(现查:5 只 ETF 全 0)⇒ 不加这道过滤,灌 ETF 之后本脚本会把
    --    「ETF 没有日线」报成一批 `no_daily_row` 假红,而假红是训练人忽略告警最快的方式。
    --    ⚠️ 这不是把问题藏起来:ETF/指数的分钟线该跟**它们自己的日线源**对账,
    --    那条对账链目前不存在(etf_quote_daily 只配了 4 只)—— 如实的能力边界。
    WHERE granularity = '1min' AND instrument_kind = 'stock'
    GROUP BY code, trade_date
)
SELECT m.*, d.open AS d_open, d.high AS d_high, d.low AS d_low, d.close AS d_close,
       d.volume AS d_vol, d.amount AS d_amt
FROM m LEFT JOIN daily_quotes d ON d.code = m.code AND d.trade_date = m.trade_date
"""


def _f(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def run() -> dict[str, Any]:
    with db_session() as conn:
        rows = [dict(r) for r in conn.execute(_SQL_RECON).fetchall()]
    logger.info(f"对账 {len(rows)} 个 (code, trade_date)")

    stat: dict[str, Any] = {
        "n_pairs": len(rows),
        "no_daily_row": 0,
        "dup_bar_time": 0,
        "bar_count": {},
        "close_mismatch": 0,
        "open_vs_first_open_mismatch": 0,
        "open_vs_first_close_mismatch": 0,
        "high_mismatch": 0,
        "low_mismatch": 0,
        "vol_ratio_off": 0,
        "amt_ratio_off": 0,
        "samples": {},
    }

    def _keep(key: str, rec: dict[str, Any]) -> None:
        stat["samples"].setdefault(key, [])
        if len(stat["samples"][key]) < 5:
            stat["samples"][key].append(rec)

    for r in rows:
        n = int(r["n_bars"])
        stat["bar_count"][n] = stat["bar_count"].get(n, 0) + 1
        if n != int(r["n_distinct_bt"]):
            stat["dup_bar_time"] += 1
            _keep("dup_bar_time", {"code": r["code"], "d": str(r["trade_date"]), "n": n})
        if r["d_close"] is None:
            stat["no_daily_row"] += 1
            _keep("no_daily_row", {"code": r["code"], "d": str(r["trade_date"])})
            continue
        mc, dc = _f(r["m_close_last"]), _f(r["d_close"])
        mo_o, mo_c, do = _f(r["m_open_first"]), _f(r["m_close_first"]), _f(r["d_open"])
        mh, dh = _f(r["m_high"]), _f(r["d_high"])
        ml, dl = _f(r["m_low"]), _f(r["d_low"])
        if mc is not None and dc is not None and abs(mc - dc) > PX_TOL:
            stat["close_mismatch"] += 1
            _keep("close", {"code": r["code"], "d": str(r["trade_date"]), "m": mc, "q": dc})
        # 🔴 核心:日线 open 对得上「首 bar 的 open」还是「首 bar 的 close」?
        if mo_o is not None and do is not None and abs(mo_o - do) > PX_TOL:
            stat["open_vs_first_open_mismatch"] += 1
            _keep(
                "open_first_open",
                {"code": r["code"], "d": str(r["trade_date"]), "m": mo_o, "q": do},
            )
        if mo_c is not None and do is not None and abs(mo_c - do) > PX_TOL:
            stat["open_vs_first_close_mismatch"] += 1
        if mh is not None and dh is not None and abs(mh - dh) > PX_TOL:
            stat["high_mismatch"] += 1
            _keep("high", {"code": r["code"], "d": str(r["trade_date"]), "m": mh, "q": dh})
        if ml is not None and dl is not None and abs(ml - dl) > PX_TOL:
            stat["low_mismatch"] += 1
            _keep("low", {"code": r["code"], "d": str(r["trade_date"]), "m": ml, "q": dl})
        mv, dv = _f(r["m_vol"]), _f(r["d_vol"])
        if mv is not None and dv:
            ratio = mv / dv
            if abs(ratio - 1.0) > RATIO_TOL:
                stat["vol_ratio_off"] += 1
                _keep(
                    "vol", {"code": r["code"], "d": str(r["trade_date"]), "ratio": round(ratio, 5)}
                )
        ma, da = _f(r["m_amt"]), _f(r["d_amt"])
        if ma is not None and da:
            ratio = ma / da
            if abs(ratio - 1.0) > RATIO_TOL:
                stat["amt_ratio_off"] += 1
                _keep(
                    "amt", {"code": r["code"], "d": str(r["trade_date"]), "ratio": round(ratio, 5)}
                )
    return stat


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2, default=str))
