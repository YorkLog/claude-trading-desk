"""pending_work#143 探针 · 卡面胜率区间若改按「有效独立样本数」判,**真实**翻转清单.

## 为什么必须是探针而不是外推

`pending_work#143` 的触发条件写死了:「拍板前**先看一次真实翻转清单**(跑 scripts 侧探针,
**不要凭 2x/3x/5x 外推**)」。原登记里的「28 / 42 / 55 格」正是按轨道折算比例外推出来的,
而折算比例本身来自另一个维度(holding_horizon)的三个点 —— 拿它去推 198 格是把
**一个维度的观测当成了全表的规律**。

## 判据

现行:`insufficient = matured_n < MIN_SAMPLE(5)` —— 数的是**行数**。
候选:`insufficient = n_eff  < MIN_SAMPLE(5)` —— 数的是**有效独立样本数**
(两级折减:LdP 时间唯一性治标签窗重叠 + 聚簇设计效应治同日共同因子)。

⚠️ **本脚本只报不改**(用户 2026-08-16:「权重和阈值的修复一定要对现在最新的系统设计
有帮助再修复,有负反馈或者不一致的要慎重决定」)。翻转清单出来之后由用户定夺。

用法:`uv run python scripts/probe_strata_effective_sample.py`
"""

from __future__ import annotations

import sys
from collections import defaultdict
from datetime import date as date_type
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.analytics.sample_uniqueness import Label, effective_sample_size  # noqa: E402
from src.core.time_utils import today_cn  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch.winrate_strata import (  # noqa: E402
    _FETCH_SQL,
    _TN_ALPHA_COL,
    MIN_SAMPLE,
    _alpha_is_win,
    _stratum_values_for_row,
    row_win_direction,
)

#: 各轨标签窗长(交易日)· 与 `intel_jobs._TRACK_LABEL_BARS` 同源语义
_TRACK_BARS = {"t1": 1, "swing": 5, "core": 20}
_TN_BARS = {"t1": 1, "t5": 5, "t20": 20}


def _bar_index(conn: Any) -> dict[date_type, int]:
    """交易日 → 序号(标签窗要按交易日算,不能按自然日)."""
    with conn.execute(
        "SELECT DISTINCT trade_date FROM daily_quotes "
        "WHERE trade_date >= CURRENT_DATE - 400 ORDER BY trade_date"
    ) as cur:
        days = [r["trade_date"] for r in cur.fetchall()]
    return {d: i for i, d in enumerate(days)}


def main() -> None:
    with db_session() as conn:
        bars = _bar_index(conn)
        with conn.execute(_FETCH_SQL, {"lookback": 365}) as cur:
            rows = [dict(r) for r in cur.fetchall()]

    if not bars:
        print("拿不到交易日历 ⇒ 无法算标签窗 · 诚实退出(不编造)")
        return

    # 复刻 compute_strata 的分桶,但每格多留 (决策日, 票, win) 三元组
    cells: dict[tuple[str, str, str], list[tuple[date_type, str, float]]] = defaultdict(list)
    for row in rows:
        direction = row_win_direction(row)
        if direction is None:
            continue
        _raw = row.get("decision_date")
        d: date_type | None = _raw.date() if isinstance(_raw, datetime) else _raw
        if d is None:
            continue  # 缺决策日 ⇒ 算不出标签窗,跳过该行(不猜)
        code = str(row.get("stock_code") or "?")
        for dim, val in _stratum_values_for_row(row).items():
            if val is None:
                continue
            for tn, col in _TN_ALPHA_COL.items():
                alpha = row.get(col)
                if alpha is None:
                    continue  # 只统计已成熟行(与 compute_strata 的 matured 同口径)
                cells[(dim, str(val), tn)].append(
                    (d, code, 1.0 if _alpha_is_win(float(alpha), direction) else 0.0)
                )

    flips: list[tuple[str, str, str, int, float]] = []
    kept: list[tuple[str, str, str, int, float]] = []
    total_cells = 0
    for (dim, val, tn), entries in sorted(cells.items()):
        matured_n = len(entries)
        if matured_n == 0:
            continue
        total_cells += 1
        span = _TN_BARS.get(tn, 1)
        labels = [
            Label(key=code, start=bars[d], end=bars[d] + span - 1, cluster=str(d), outcome=w)
            for d, code, w in entries
            if d in bars
        ]
        if not labels:
            continue
        ess = effective_sample_size(labels)
        n_eff = ess.n_eff
        was_ok = matured_n >= MIN_SAMPLE
        now_ok = n_eff >= MIN_SAMPLE
        if was_ok and not now_ok:
            flips.append((dim, val, tn, matured_n, n_eff))
        elif was_ok:
            kept.append((dim, val, tn, matured_n, n_eff))

    print(f"探针日 {today_cn()} · 判据 MIN_SAMPLE={MIN_SAMPLE}")
    print(f"有成熟样本的格子:{total_cells} · 现行判「有数」:{len(flips) + len(kept)}")
    print(f"🔴 改按有效独立样本数后翻成「样本不足」:**{len(flips)} 格**", end="")
    denom = len(flips) + len(kept)
    print(f"({len(flips) / denom:.1%})" if denom else "")
    print()
    if flips:
        print(f"{'维度':22s} {'层值':26s} {'窗':5s} {'名义n':>6s} {'有效n':>7s}")
        print("-" * 74)
        for dim, val, tn, n, ne in sorted(flips, key=lambda x: x[4]):
            print(f"{dim:22s} {val[:24]:26s} {tn:5s} {n:>6d} {ne:>7.2f}")
    print()
    print("留存(仍算有数)最接近门槛的 8 格 —— 下次样本波动最先翻的就是它们:")
    for dim, val, tn, n, ne in sorted(kept, key=lambda x: x[4])[:8]:
        print(f"  {dim:22s} {val[:24]:26s} {tn:5s} 名义 {n:>4d} → 有效 {ne:.2f}")


if __name__ == "__main__":
    main()
