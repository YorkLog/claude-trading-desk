"""融券三读数(B5-5 · 2026-09-08 · PLAN-2026-09-08 §4 R6-h)

## 它治的是什么

`margin_detail_daily` 在库 **209 万行 / 4,942 只票 / 2024-08-13 起**,**零消费方**。
而更要命的不是「没人读」,是**读的时候用错了判据**:

> 融券判据**一律用绝对值,从没用过分位**。

实证(2026-09-04 首次现算):
* XXXXXX 融券余额 ÷ 流通市值 = **N** → 近半年 **N 分位**
* XXXXXX = **N** → 近半年 **N 分位**

⇒ 两个数的**绝对值相差不到 0.01 个百分点**,看上去都是「可忽略」;
而**分位相差 80 个百分点** —— 一个是近半年最挤的那一档,另一个是最松的那一档。
系统此前 13 次读数、13 次结论相同,等于这条腿从来没说过话。

## 🔴 制度断点必须分段(否则把制度变化算成行为变化)

**2026-01-19 起融资保证金比例由 80% 改为不低于 100%**。
跨该日算分位 = 拿两种制度下的余额混在一个分布里比 ——
那个分位数字看起来完全正常,而它衡量的东西在中途换过。
⇒ `as_of ≥ 断点` 时窗口起点取 `max(as_of - window, 断点)`;
`as_of < 断点` 时窗口终点截到断点前一日。

## 三个读数

| # | 读数 | 口径 | 它回答什么 |
|:-:|---|---|---|
| 1 | `short_balance_ratio` | 融券余额 `rqye` ÷ 流通市值 | 空头**存量**有多挤(带分段分位) |
| 2 | `short_sell_share` | 融券卖出量 `rqmcl` ÷ 当日成交量 | 空头**当日流量**占了多少成交 |
| 3 | `short_balance_chg_5d` | `rqye` 5 日变化率 | 空头在**加还是撤** |

## ⚠️ 一个不能省的告诫(写进读数本身)

**融券上升不必然是看空**:券商做市、ETF 套利、可转债对冲都会推高融券余额,
而这三者都是**中性行为**。⇒ 本模块只出读数与分位,**不出方向结论、不出闸**;
把它读成「有人在做空」需要另外的证据(如同期融资余额、大宗、席位)。
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import timedelta
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

#: 融资保证金比例由 80% 改为不低于 100% 的生效日 —— 分位必须按它分段
MARGIN_RULE_BREAK = date_type(2026, 1, 19)

#: 分位窗口(自然日)· 半年 ≈ 120 个交易日,足够稳定又不至于跨太多制度
DEFAULT_WINDOW_DAYS = 180


def percentile_window(
    as_of: date_type, window_days: int = DEFAULT_WINDOW_DAYS
) -> tuple[date_type, date_type]:
    """返回 `(窗口起, 窗口止)` —— **不跨 2026-01-19 制度断点**。

    这不是洁癖:跨断点算分位,等于把「制度变了」算成「行为变了」,
    而那个分位数字看起来完全正常。
    """
    if as_of >= MARGIN_RULE_BREAK:
        return max(as_of - timedelta(days=window_days), MARGIN_RULE_BREAK), as_of
    end = min(as_of, MARGIN_RULE_BREAK - timedelta(days=1))
    return end - timedelta(days=window_days), end


_SQL = """
WITH win AS (
  SELECT m.trade_date,
         m.rqye,
         b.circ_mv_yi,
         CASE WHEN b.circ_mv_yi > 0
              THEN m.rqye / (b.circ_mv_yi * 100000000.0) * 100.0
         END AS ratio_pct
  FROM margin_detail_daily m
  JOIN daily_basic_daily b ON b.code = m.code AND b.trade_date = m.trade_date
  WHERE m.code = %(code)s
    AND m.trade_date BETWEEN %(w0)s AND %(w1)s
    AND m.rqye IS NOT NULL
),
cur AS (SELECT * FROM win WHERE trade_date = %(as_of)s)
SELECT (SELECT ratio_pct FROM cur)                                   AS ratio_pct,
       (SELECT count(*) FROM win WHERE ratio_pct IS NOT NULL)        AS n_window,
       (SELECT count(*) FROM win w, cur c
         WHERE w.ratio_pct IS NOT NULL AND c.ratio_pct IS NOT NULL
           AND w.ratio_pct < c.ratio_pct)                            AS n_below
"""

_SQL_FLOW = """
SELECT m.rqmcl, q.volume,
       CASE WHEN q.volume > 0 THEN m.rqmcl / q.volume * 100.0 END AS sell_share_pct
FROM margin_detail_daily m
JOIN daily_quotes q ON q.code = m.code AND q.trade_date = m.trade_date
WHERE m.code = %(code)s AND m.trade_date = %(as_of)s
"""

_SQL_CHG = """
WITH s AS (
  SELECT trade_date, rqye FROM margin_detail_daily
  WHERE code = %(code)s AND trade_date <= %(as_of)s AND rqye IS NOT NULL
  ORDER BY trade_date DESC LIMIT 6
)
SELECT (SELECT rqye FROM s ORDER BY trade_date DESC LIMIT 1)  AS now_rqye,
       (SELECT rqye FROM s ORDER BY trade_date ASC  LIMIT 1)  AS ago_rqye,
       (SELECT count(*) FROM s)                               AS n
"""


def short_readings(
    code: str, as_of: date_type, window_days: int = DEFAULT_WINDOW_DAYS
) -> dict[str, Any]:
    """三个融券读数 + 分段分位。

    **拿不到一律返 `None`,绝不返 0** —— 「融券余额 0」与「这只票没有融券数据」
    在任何下游读数上都会被读成同一件事(「没人在做空」),而它们含义相反。
    """
    w0, w1 = percentile_window(as_of, window_days)
    out: dict[str, Any] = {
        "code": code,
        "as_of": as_of.isoformat(),
        "window": [w0.isoformat(), w1.isoformat()],
        "regime_segment": "post_2026_01_19" if as_of >= MARGIN_RULE_BREAK else "pre_2026_01_19",
        "short_balance_ratio_pct": None,
        "short_balance_pctile": None,
        "pctile_sample_n": 0,
        "short_sell_share_pct": None,
        "short_balance_chg_5d_pct": None,
        "caveat": "融券上升不必然是看空:做市/ETF 套利/转债对冲同样推高余额(中性行为)",
    }
    try:
        with db_session() as conn:
            r = conn.execute(_SQL, {"code": code, "w0": w0, "w1": w1, "as_of": as_of}).fetchone()
            if r and r["ratio_pct"] is not None:
                out["short_balance_ratio_pct"] = float(r["ratio_pct"])
                n = int(r["n_window"] or 0)
                out["pctile_sample_n"] = n
                # 样本 < 20 不给分位:一个 5 个样本算出来的「80 分位」是噪声
                if n >= 20:
                    out["short_balance_pctile"] = round(
                        float(r["n_below"] or 0) / max(n - 1, 1) * 100.0, 1
                    )
            f = conn.execute(_SQL_FLOW, {"code": code, "as_of": as_of}).fetchone()
            if f and f["sell_share_pct"] is not None:
                out["short_sell_share_pct"] = float(f["sell_share_pct"])
            c = conn.execute(_SQL_CHG, {"code": code, "as_of": as_of}).fetchone()
            if c and int(c["n"] or 0) >= 2 and c["ago_rqye"] and float(c["ago_rqye"]) > 0:
                out["short_balance_chg_5d_pct"] = round(
                    (float(c["now_rqye"]) / float(c["ago_rqye"]) - 1.0) * 100.0, 2
                )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"margin_short_readings {code}@{as_of} 失败 · {type(e).__name__}: {e!s:.120}"
        )
    return out
