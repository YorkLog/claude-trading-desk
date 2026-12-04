"""止损可执行性 / 出场流动性(B5-4 · 2026-09-08 · PLAN-2026-09-08 §4 R6)

## 它补的是「以损定仓」里没人核过的那一半

DEC-193 P3 起仓位 = **风险预算 ÷ 止损宽度** —— 止损宽度越窄,仓位越大。
而**从来没有任何东西核过「那个仓位真要止损时,砸不砸得动」**:
一只日均成交 2 亿的票上放 3,000 万,止损那一下的滑价会把预设的「损」直接打穿,
于是**以损定仓算出来的那个损是假的**,而账面上一切正常。

⇒ 本模块只出**读数**,不改仓位、不出闸(§0.2:读数面直接上线)。

## 四维(全部日频可算 · 不依赖盘中十档)

| 维 | 口径 | 它回答什么 |
|---|---|---|
| `adv20_yi` | 近 20 交易日日均成交额(亿) | 这只票一天能吞多少钱 |
| `participation_pct` | 拟卖金额 ÷ ADV20 × 100 | 你占它一天成交的百分之几 |
| `est_impact_pct` | **模型估计**(见下)| 砸出去大概滑多少 |
| `days_to_exit` | 拟卖金额 ÷(ADV20 × 10%) | 按 10% 参与率要几天才走得完 |

外加**可选第五维** `bid_support_min`(下方承接能扛几分钟的抛压)——
它来自盘中十档(`intraday_readings_5min.bid_support`),**盘中才有**,取不到写 None。

## 🔴 `est_impact_pct` 是**模型估计**,不是实测值(这一句必须留在读数里)

用的是业界标准平方根律(Almgren / Kissell 族):

    impact ≈ k × σ_daily × sqrt(participation)

`σ_daily` = 近 20 日收益率标准差(该票自身,不是市场)· `k` 取 **1.0**(无量纲常数,
不同市场实证在 N~N 之间;**本仓没有做过 A 股实证** ⇒ 取 N 并如实标)。

⚠️ **它的用途是量级判断,不是精确报价** —— 「0.3% 还是 3%」有意义,
「0.31% 还是 0.34%」没有意义。读数面按**档**印,不印小数点后两位当结论。

⚠️ **不设阈值不出闸**:什么参与率算「砸不动」取决于当天的盘口与紧迫度,
写死一个数会变成又一条没人敢信的常态红。
"""

from __future__ import annotations

import math
from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

IMPACT_K = 1.0

#: 「按多大参与率走」—— 10% 是机构执行的常用上限(再高就明显推动价格)
EXIT_PARTICIPATION = 0.10

_SQL = """
WITH q AS (
    SELECT trade_date, amount, close,
           ROW_NUMBER() OVER (ORDER BY trade_date DESC) AS rn
    FROM daily_quotes
    WHERE code = %(code)s AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '60 days'
),
w AS (SELECT * FROM q WHERE rn <= 21),
ret AS (
    SELECT (close / LAG(close) OVER (ORDER BY trade_date) - 1.0) AS r
    FROM w
)
SELECT (SELECT avg(amount) FROM w WHERE rn <= 20)          AS adv20,
       (SELECT count(*)    FROM w WHERE rn <= 20)          AS n20,
       (SELECT stddev_samp(r) FROM ret WHERE r IS NOT NULL) AS sigma_daily,
       (SELECT count(*) FROM ret WHERE r IS NOT NULL)       AS n_ret,
       (SELECT close FROM w WHERE rn = 1)                   AS last_close
"""

_SQL_BOOK = """
SELECT bid_support, ask_pressure, ts
FROM intraday_readings_5min
WHERE code = %(code)s AND trade_date = %(d)s AND bid_support IS NOT NULL
ORDER BY ts DESC LIMIT 1
"""


def estimate_impact_pct(sigma_daily: float | None, participation: float | None) -> float | None:
    """平方根律冲击成本估计(%)· 任一输入缺 ⇒ None(**不返 0**)。

    `0%` 的读法是「砸出去零滑价」—— 那是一个很强的正面结论,
    而真相是「算不出来」(本轮全域在治的机器①)。
    """
    if sigma_daily is None or participation is None or participation <= 0:
        return None
    return IMPACT_K * sigma_daily * 100.0 * math.sqrt(participation)


def impact_band(pct: float | None) -> str:
    """按**档**读,不按小数点读 —— 模型估计只在量级上有意义。"""
    if pct is None:
        return "unknown"
    if pct < 0.3:
        return "negligible"
    if pct < 1.0:
        return "moderate"
    if pct < 3.0:
        return "heavy"
    return "prohibitive"


def exit_liquidity(code: str, as_of: date_type, notional_yuan: float | None) -> dict[str, Any]:
    """出场流动性四维 + 可选盘口第五维。

    `notional_yuan` = 拟卖金额(元)· 传 None ⇒ 只返市场侧三维(ADV / σ / 最新价),
    参与率与冲击成本为 None(**没有仓位就没有「砸不砸得动」这个问题**)。
    """
    out: dict[str, Any] = {
        "code": code,
        "as_of": as_of.isoformat(),
        "notional_yuan": notional_yuan,
        "adv20_yi": None,
        "adv20_sample_n": 0,
        "sigma_daily_pct": None,
        "participation_pct": None,
        "est_impact_pct": None,
        "est_impact_band": "unknown",
        "days_to_exit": None,
        "bid_support_min": None,
        "impact_model": (
            f"平方根律 impact ≈ k×σ_daily×sqrt(participation) · k={IMPACT_K}"
            f"(**本仓未做 A 股实证 · 量级判断用,不是报价**)"
        ),
    }
    try:
        with db_session() as conn:
            r = conn.execute(_SQL, {"code": code, "d": as_of}).fetchone()
            b = conn.execute(_SQL_BOOK, {"code": code, "d": as_of}).fetchone()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"exit_liquidity {code}@{as_of} 失败 · {type(e).__name__}: {e!s:.120}")
        return out

    if not r:
        return out
    adv = float(r["adv20"]) if r["adv20"] is not None else None
    n20 = int(r["n20"] or 0)
    out["adv20_sample_n"] = n20
    # 样本 < 10 不给 ADV:一只停牌半个月的票算出来的「日均成交」是噪声
    if adv is not None and n20 >= 10:
        out["adv20_yi"] = adv / 1e8
    sigma = float(r["sigma_daily"]) if r["sigma_daily"] is not None else None
    if sigma is not None and int(r["n_ret"] or 0) >= 10:
        out["sigma_daily_pct"] = sigma * 100.0

    if notional_yuan and adv and adv > 0 and n20 >= 10:
        part = float(notional_yuan) / adv
        out["participation_pct"] = part * 100.0
        out["est_impact_pct"] = estimate_impact_pct(sigma, part)
        out["est_impact_band"] = impact_band(out["est_impact_pct"])
        out["days_to_exit"] = round(part / EXIT_PARTICIPATION, 2)

    if b and b["bid_support"] is not None:
        out["bid_support_min"] = float(b["bid_support"])
    return out


def line(d: dict[str, Any]) -> str:
    """一行文案 · 缺项跳过(全缺 ⇒ `出场流动性缺位`,不是空串)。"""
    bits: list[str] = []
    if d.get("adv20_yi") is not None:
        bits.append(f"ADV20 {d['adv20_yi']:.2f}亿")
    if d.get("participation_pct") is not None:
        bits.append(f"参与率{d['participation_pct']:.1f}%")
    if d.get("est_impact_pct") is not None:
        bits.append(f"冲击~{d['est_impact_pct']:.2f}%[{d['est_impact_band']}·模型估计]")
    if d.get("days_to_exit") is not None:
        bits.append(f"按10%参与需{d['days_to_exit']}日走完")
    if d.get("bid_support_min") is not None:
        bits.append(f"下方承接{d['bid_support_min']:.0f}分钟")
    return " · ".join(bits) if bits else "出场流动性缺位"
