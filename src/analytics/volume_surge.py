"""盘中放量(用户口径 · DEC-229 ④ · `#666`)的**单一算式** —— 回测脚本与 T1 job 共用这一份

## 判据(用户 2026-09-16 深夜原话)
「一只票在底部箱体震荡一段时间后,盘中突然放量,当日累计成交额短时间内(比如一上午)就超过了
前 20 个交易日的日均成交额 —— 也就是全天成交预计翻倍以上 —— 这才是明确的拉升信号」。

- `cum_amt_ratio(t) = 当日 09:30→t 累计成交额 ÷ 前 20 个交易日全天日均成交额`(分母不含当日 · `daily_quotes.amount` · 元)
- **阈值按时段**(回测 `docs/audits/evidence/2026-09-16-volume-surge-backtest-cum-amount.md` 表 A / B):
  早盘(≤11:30)累计 ≥ **1.0×** ⇒ 全天 ≥2× 的兑现率 52%;午后累计 ≥1.0× 兑现率只有 29%,
  要 ≥ **1.5×** 才到 67% ⇒ 午后阈值 1.5,不然「预计翻倍」这句就不成立。
- **前提分桶**全按**昨日为止**的日线(不看当日):
  `pos60` = (昨收 − 60 日最低) ÷ (60 日最高 − 60 日最低) · `range20` = 前 20 日最高 ÷ 最低 − 1
  箱底 = pos60 ≤ 0.35 ∧ range20 ≤ 0.20 · 底部宽幅 = pos60 ≤ 0.35 ∧ range20 > 0.20 · 中位 = pos60 ∈ (0.35, 0.70] · 高位 = pos60 > 0.70

## 为什么单独成模块
回测脚本(`scripts/research/backtest_volume_surge.py`)定义事件,T1 job(`src/fetch/volume_surge_watch.py`)
按同一定义扫盘中 —— 两处各写一份算式必漂(铁律 40.3 #4:「这个数是不是别处的结构自己就能答」)。
改阈值 / 分桶只改这里;回测件与卡面赔率句随之重跑 / 重写。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date as date_type
from datetime import time
from typing import Any

import numpy as np
import pandas as pd
from psycopg.rows import dict_row

__all__ = [
    "AVG_DAYS",
    "BOX_BUCKETS",
    "BOX_POS60_MAX",
    "BOX_RANGE20_MAX",
    "SURGE_RATIO_AFTERNOON",
    "SURGE_RATIO_MORNING",
    "T_MORNING",
    "SurgeContext",
    "box_bucket",
    "daily_context",
    "is_surge",
    "load_surge_contexts",
    "surge_threshold",
]

AVG_DAYS = 20
BOX_POS60_MAX = 0.35
BOX_RANGE20_MAX = 0.20
BOX_BUCKETS = ("箱底", "底部宽幅", "中位", "高位")
T_MORNING = time(11, 30)
#: 早盘(≤11:30)累计成交额 ÷ 前 20 日日均 的阈值 · 回测:≥1.0 ⇒ 全天≥2× 兑现 52%
SURGE_RATIO_MORNING = 1.0
#: 午后阈值 · 回测:午后 ≥1.0 兑现只 29%,≥1.5 才 67%
SURGE_RATIO_AFTERNOON = 1.5
#: pos60 至少要多少根日线才算(不足 = 「未算」,不猜)
_POS60_MIN_BARS = 40


def box_bucket(pos60: float | None, range20: float | None) -> str:
    """底部箱体前提分桶(纯函数 · 全按昨日为止的日线)· 缺数返「未算」."""
    if pos60 is None or range20 is None or pd.isna(pos60) or pd.isna(range20):
        return "未算"
    if pos60 <= BOX_POS60_MAX:
        return "箱底" if range20 <= BOX_RANGE20_MAX else "底部宽幅"
    if pos60 <= 0.70:
        return "中位"
    return "高位"


def surge_threshold(t: time) -> float:
    """按时段取阈值:早盘 1.0 / 午后 1.5(理由见模块头)."""
    return SURGE_RATIO_MORNING if t <= T_MORNING else SURGE_RATIO_AFTERNOON


def is_surge(
    cum_amount_yuan: float | None, avg20_amount_yuan: float | None, t: time
) -> tuple[bool, float | None]:
    """判据(纯函数 · 单测):返 (命中, 比值)· 分子 / 分母缺或 ≤0 ⇒ (False, None)(未就绪 ≠ 没放量)."""
    try:
        num = float(cum_amount_yuan) if cum_amount_yuan is not None else None
        den = float(avg20_amount_yuan) if avg20_amount_yuan is not None else None
    except (TypeError, ValueError):
        return False, None
    if num is None or den is None or num <= 0 or den <= 0:
        return False, None
    ratio = num / den
    return ratio >= surge_threshold(t), ratio


def daily_context(daily: pd.DataFrame, *, avg_days: int = AVG_DAYS) -> pd.DataFrame:
    """把一只票的日线(列 trade_date / high / low / close / amount · 升序)翻成每天的前提读数.

    全部 `shift(1)` = 只用昨日为止的信息;另带事后结果列(t1 / t5 / t10 · day_amt_ratio)给回测用。
    `avg_days` = 分母窗(默认 `AVG_DAYS`=20 · 生产口径);回测拿它做对照(1 = 只比前一日 · 5 = 前一周),
    列名仍叫 `avg20_amt` —— 读方(job / 回测)只认这个名,改名 = 两处同改。
    """
    d = daily.sort_values("trade_date").reset_index(drop=True).copy()
    d["prev_close"] = d["close"].shift(1)
    d["avg20_amt"] = d["amount"].shift(1).rolling(avg_days, min_periods=avg_days).mean()
    d["high60"] = d["high"].shift(1).rolling(60, min_periods=_POS60_MIN_BARS).max()
    d["low60"] = d["low"].shift(1).rolling(60, min_periods=_POS60_MIN_BARS).min()
    span = d["high60"] - d["low60"]
    d["pos60"] = np.where(span > 0, (d["prev_close"] - d["low60"]) / span, np.nan)
    d["high20"] = d["high"].shift(1).rolling(20, min_periods=20).max()
    d["low20"] = d["low"].shift(1).rolling(20, min_periods=20).min()
    d["range20"] = np.where(d["low20"] > 0, d["high20"] / d["low20"] - 1.0, np.nan)
    d["pre20_pct"] = (d["prev_close"] / d["close"].shift(21) - 1.0) * 100.0
    d["box"] = [box_bucket(p, r) for p, r in zip(d["pos60"], d["range20"], strict=True)]
    d["t1"] = d["close"].shift(-1)
    d["t5"] = d["close"].shift(-5)
    d["t10"] = d["close"].shift(-10)
    d["day_amt_ratio"] = np.where(d["avg20_amt"] > 0, d["amount"] / d["avg20_amt"], np.nan)
    for h in ("t1", "t5", "t10"):
        d[f"c_{h}"] = (d[h] / d["close"] - 1.0) * 100.0
    return d


@dataclass(frozen=True)
class SurgeContext:
    """一只票在某个交易日**盘中**用的前提读数(全部来自昨日为止的日线)."""

    code: str
    as_of: date_type  # 最后一根用到的日线日期(= 上一交易日)
    avg20_amt: float | None  # 元
    pos60: float | None
    range20: float | None
    pre20_pct: float | None
    box: str
    #: 前一交易日全天成交额(元)· 卡面并印「vs 昨日 ×k」**只是读数不是判据**(2026-09-18 回测:
    #: 以前一日为分母 箱底 T+10 +0.20% / 51% < 同桶基线 +0.48% / 53%,差于 20 日分母的 +0.95% / 54% ⇒ 分母仍取 20 日)
    prev_amt: float | None = None


_SQL_DAILY_TAIL = """
SELECT code, trade_date, high, low, close, amount
FROM (
    SELECT code, trade_date, high, low, close, amount,
           row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_quotes
    WHERE code = ANY(%(codes)s) AND trade_date < %(d)s AND close IS NOT NULL
) t
WHERE rn <= 61
ORDER BY code, trade_date
"""


def load_surge_contexts(conn: Any, codes: list[str], today: date_type) -> dict[str, SurgeContext]:
    """批量取每只票**今天之前**最后 61 根日线,算分母与前提分桶(一次 SQL · 与回测 `daily_context` 同一算式).

    分母不足 20 根 ⇒ `avg20_amt=None`(job 侧不判,如实少一列);pos60 不足 40 根 ⇒ box='未算'。
    """
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_DAILY_TAIL, {"codes": sorted(set(codes)), "d": today})
        rows = [dict(r) for r in cur.fetchall()]
    if not rows:
        return {}
    df = pd.DataFrame(rows)
    for c in ("high", "low", "close", "amount"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    out: dict[str, SurgeContext] = {}
    for code, g in df.groupby("code", sort=False):
        g = g.sort_values("trade_date").reset_index(drop=True)
        n = len(g)
        avg20 = float(g["amount"].tail(AVG_DAYS).mean()) if n >= AVG_DAYS else None
        if avg20 is not None and not (avg20 > 0):
            avg20 = None
        prev_amt: float | None = None
        if n >= 1:
            _p = g["amount"].iloc[-1]
            prev_amt = float(_p) if pd.notna(_p) and float(_p) > 0 else None
        pos60 = range20 = pre20 = None
        if n >= _POS60_MIN_BARS:
            w = g.tail(60)
            hi, lo = float(w["high"].max()), float(w["low"].min())
            last = float(g["close"].iloc[-1])
            pos60 = (last - lo) / (hi - lo) if hi > lo else None
        if n >= 20:
            w20 = g.tail(20)
            lo20 = float(w20["low"].min())
            range20 = float(w20["high"].max()) / lo20 - 1.0 if lo20 > 0 else None
        if n >= 21:
            base = float(g["close"].iloc[-21])
            pre20 = (float(g["close"].iloc[-1]) / base - 1.0) * 100.0 if base > 0 else None
        out[str(code)] = SurgeContext(
            code=str(code),
            as_of=g["trade_date"].iloc[-1],
            avg20_amt=avg20,
            pos60=pos60,
            range20=range20,
            pre20_pct=pre20,
            box=box_bucket(pos60, range20),
            prev_amt=prev_amt,
        )
    return out
