"""按市值匹配的超额收益基准(2026-10-07用户拍板 · DEC-272 · 量尺体检 #2).

## 治什么

系统记账的 alpha 一直是「个股 − 沪深300」(`benchmark_jobs.ALPHA_BENCHMARK_CODE`),而系统买的大多是中小盘。
2026-07 沪深300 −7.48% / 中证1000 −20.29%;08 月 +1.80% / +9.76% ⇒ 一只小盘票什么都没做,7 月 alpha 被算成约 −13 个点、
8 月约 +8 个点。换中证1000 复算分层胜率:庭 t5 胜率 53.9% → 46.1%、均值 +0.77 → −0.33;8 月买入侧 50.0% → 37.2%。
⇒ 系统一直按大盘指数给小盘票打分,结论里混着大小盘风格。

## 口径(单一真相 · 读方一律走本模块,不许各写一套档位)

每只票按**基准起点日**的总市值(`daily_basic_daily.total_mv_yi` · ≤ 起点日最近一行)分三档:
≥ `SIZE_LARGE_MIN_YI` ⇒ 沪深300 `000300` · ≥ `SIZE_MID_MIN_YI` ⇒ 中证500 `000905` · 其余 ⇒ 中证1000 `000852`;
读不到市值 ⇒ 中证1000(系统研究面的主体是中小盘 · 记 `basis='mv_missing'`)。旧的沪深300 列保留不覆盖。

判据五件(铁律 50):① 定义 = 上面三档 ② 口径 = 起点日总市值(亿)· 不前视 ③ 初值来源 = 拍板初值(A 股常用
大 / 中 / 小盘分界 · 沪深300 成分市值下沿约千亿、中证500 约 200 亿)④ 修正触发 = 指数成分市值区间漂移
使任一档内 >30% 的票落在该指数成分市值区间外 ⇒ 复审 ⑤ 变更日志 `constant_registry`。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

#: 大盘档下沿(总市值 · 亿)⇒ 沪深300
SIZE_LARGE_MIN_YI = 1000.0
#: 中盘档下沿(总市值 · 亿)⇒ 中证500;以下 ⇒ 中证1000
SIZE_MID_MIN_YI = 200.0

BENCH_LARGE = "000300"
BENCH_MID = "000905"
BENCH_SMALL = "000852"

_SQL_MV = """
SELECT DISTINCT ON (code) code, total_mv_yi
FROM daily_basic_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND total_mv_yi IS NOT NULL
ORDER BY code, trade_date DESC
"""


def size_benchmark_code(total_mv_yi: float | None) -> str:
    """总市值(亿)→ 基准指数代码(纯函数)· 读不到市值 ⇒ 中证1000."""
    if total_mv_yi is None:
        return BENCH_SMALL
    v = float(total_mv_yi)
    if v >= SIZE_LARGE_MIN_YI:
        return BENCH_LARGE
    if v >= SIZE_MID_MIN_YI:
        return BENCH_MID
    return BENCH_SMALL


def size_benchmark_map(conn: Any, codes: list[str], on: _dt.date) -> dict[str, str]:
    """一批票在 `on` 日(含)之前最近一行总市值 → 基准代码 · 缺行的票给中证1000(与纯函数同口径)."""
    uniq = sorted({str(c) for c in codes if c})
    if not uniq:
        return {}
    mv: dict[str, float] = {}
    with conn.cursor() as cur:
        cur.execute(_SQL_MV, {"codes": uniq, "d": on})
        for r in cur.fetchall():
            row = r if isinstance(r, dict) else {"code": r[0], "total_mv_yi": r[1]}
            if row.get("total_mv_yi") is not None:
                mv[str(row["code"])] = float(row["total_mv_yi"])
    return {c: size_benchmark_code(mv.get(c)) for c in uniq}


__all__ = [
    "BENCH_LARGE",
    "BENCH_MID",
    "BENCH_SMALL",
    "SIZE_LARGE_MIN_YI",
    "SIZE_MID_MIN_YI",
    "size_benchmark_code",
    "size_benchmark_map",
]
