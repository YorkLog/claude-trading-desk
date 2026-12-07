"""环境档回看(DEC-283 R1 · 蓝图 §11.1)· 只读 · 0-LLM · 判据五件 ③「初值来源」的复现脚本.

回答两件事,**不算收益**(用户 2026-10-11:不拿本系统旧回测下结论;这里只看规则稳不稳、合不合常识):
1. 12 个信号各自在全市场历史上多常出现(阈值是否落在合理分位)
2. 两个速度的档位规则(慢档 = 近 5 日信号均值 · 快闸 = 当天信号数)各档频率、日切换率、平均连续天数

读数全部取自 `src.fetch.market_panorama.compute_frame`(市场全景模块 · 绝对收盘口径的昨停溢价 ——
注意不是 DEC-272 ② 的「簇 − 全市场」口径;夜里版与盘中版施工时必须共用同一个信号函数)。

用法:
    uv run python scripts/env_gear_replay.py                       # 默认 2024-01-02 ~ 最近交易日
    uv run python scripts/env_gear_replay.py --start 2024-01-02 --end 2026-10-09

2026-10-11 首跑(668 个交易日 · 2024-01-02 ~ 2026-10-09):
    正常 63.6% · 防守 23.5% · 进攻 9.4% · 空仓 3.4% · 档位日切换率 25.3% · 快闸 9.7%
    (只看当天信号的单速版本:日切换率 60.3% —— 这就是要两个速度的原因)
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.analytics import (
    env_gear as eg,  # noqa: E402 · 判据单一真相(DEC-283 · 夜里 / 盘中 / 回放共用)
)
from src.fetch.market_panorama import compute_frame  # noqa: E402

#: 档位码 → 回放打印用中文名(与 eg.GEAR_LABELS 同源)
_LAB = eg.GEAR_LABELS


def signals(feat: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """逐日调 `env_gear.evaluate`(与夜里 / 盘中同一个函数)· 读数缺 ⇒ False(不计入命中数 · 同 evaluate 的 None)."""
    loss_rows: list[dict[str, bool]] = []
    win_rows: list[dict[str, bool]] = []
    for _, row in feat.iterrows():
        r = eg.evaluate({k: row.get(k) for k in eg.READING_KEYS})
        loss_rows.append({s.label: bool(r.loss_hits[s.key]) for s in eg.LOSS_SIGNALS})
        win_rows.append({s.label: bool(r.win_hits[s.key]) for s in eg.WIN_SIGNALS})
    return pd.DataFrame(loss_rows, index=feat.index), pd.DataFrame(win_rows, index=feat.index)


def slow_gear(loss_n: pd.Series, win_n: pd.Series) -> pd.Series:
    """慢档(近 5 日均值 · `env_gear.slow_gear_from_means`)· 窗口未满(前 2 天)按「正常」打印(与首跑口径一致)."""
    l5 = loss_n.rolling(eg.SLOW_WINDOW, min_periods=eg.SLOW_MIN_PERIODS).mean()
    w5 = win_n.rolling(eg.SLOW_WINDOW, min_periods=eg.SLOW_MIN_PERIODS).mean()
    out = []
    for a, b in zip(l5, w5, strict=True):
        g = eg.slow_gear_from_means(
            None if pd.isna(a) else float(a), None if pd.isna(b) else float(b)
        )
        out.append(_LAB[g or "normal"])
    return pd.Series(out, index=loss_n.index)


def single_speed_gear(loss_n: pd.Series, win_n: pd.Series) -> pd.Series:
    """对照组:只看当天信号(说明为什么要两个速度)."""

    def one(a: int, b: int) -> str:
        if a >= 3:
            return "空仓"
        if a == 2:
            return "防守"
        if a == 0 and b >= 3:
            return "进攻"
        return "正常"

    return pd.Series([one(a, b) for a, b in zip(loss_n, win_n, strict=True)], index=loss_n.index)


def describe(g: pd.Series, label: str) -> None:
    runs = (g != g.shift()).cumsum()
    rl = g.groupby(runs).agg(["first", "size"])
    print(f"== {label}")
    print("  频率:", {k: round(v, 3) for k, v in g.value_counts(normalize=True).items()})
    print("  日切换率:", round(float((g != g.shift()).mean()), 3))
    print(
        "  平均连续天数:", {k: round(v, 1) for k, v in rl.groupby("first")["size"].mean().items()}
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", default="2024-01-02")
    ap.add_argument(
        "--end", default=None, help="默认 = 今天(compute_frame 只取到有数据的最近交易日)"
    )
    a = ap.parse_args()
    start = date.fromisoformat(a.start)
    end = date.fromisoformat(a.end) if a.end else date.today()

    feat, _ = compute_frame(start, end)
    feat = feat.loc[(feat.index >= start) & (feat.index <= end)].dropna(subset=["涨停家数"])
    print(f"交易日 n={len(feat)} · {feat.index.min()} ~ {feat.index.max()}")

    loss, win = signals(feat)
    print("各信号触发频率(占交易日):")
    print(pd.concat([loss.mean(), win.mean()]).round(3).to_string())

    ln, wn = loss.sum(axis=1), win.sum(axis=1)
    describe(single_speed_gear(ln, wn), "单速对照(只看当天)")
    describe(slow_gear(ln, wn), "慢档(近 5 日均值)")
    print("快闸触发频率:", round(float((ln >= eg.QUICK_GATE_LOSS_MIN).mean()), 3))


if __name__ == "__main__":
    main()
