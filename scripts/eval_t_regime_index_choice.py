"""做T 市场势闸 · 用哪个指数(2026-09-24 · 用户:(略)).

## 它回答什么
1. **相关性**:观察面每票每日 10:00 → 14:55 的走势,与七个指数同段走势的相关系数,按票所属板块分组 —— 哪个指数最能解释这只票的日内后半段;
2. **闸的效力**:两条时点基线(T1 弱势日早盘冲高卖 · T2 中性日早盘急跌买,判据同 `eval_intraday_path_structure.py`)在
   「市场势按哪个指数 10:00 涨跌 ±0.5% 判」下的净收益,按板块 × 指数交叉;另加一档 `auto` = 主板看沪深 300 · 创业板看创业板指 · 科创看科创 50 · 北交所看北证 50;
3. **D 腿在同一张表里**:D 腿 = 当日触及涨停后首次收盘跌到涨停价 × 0.995 以下 ⇒ +2 分钟卖,对照持有到 14:55(09-05 口径),按 10:00 市场势分组 ——
   看闸对 D 腿有没有同样的放大作用。
摩擦 11bp · 每票每日每腿首触发 · 判「正」= 均值 > 0 且 t ≥ 2。
用法:`uv run python scripts/eval_t_regime_index_choice.py [--codes N] [--out docs/audits/RESULT-2026-09-24-t-regime-index-choice.md]`
"""

from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "eval_base", ROOT / "scripts" / "eval_intraday_t_rules.py"
)
_base = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
assert _spec and _spec.loader
_spec.loader.exec_module(_base)  # type: ignore[union-attr]

FRICTION = 0.0011
T_1000 = 10 * 60
T_1002 = 10 * 60 + 2
T_1455 = 14 * 60 + 55
SURGE = 0.015
INDICES = {
    "000001.SH": "上证",
    "000300.SH": "沪深300",
    "000905.SH": "中证500",
    "000852.SH": "中证1000",
    "399006.SZ": "创业板指",
    "000688.SH": "科创50",
    "899050.BJ": "北证50",
}
AUTO = {"主板": "000300.SH", "创业板": "399006.SZ", "科创板": "000688.SH", "北交所": "899050.BJ"}


def _minute(t: Any) -> int:
    if isinstance(t, _dt.time):
        return t.hour * 60 + t.minute
    s = str(t)
    return int(s[0:2]) * 60 + int(s[3:5])


def _f(v: Any) -> float:
    return float(v) if v is not None else float("nan")


def _px(day: dict[int, float], m: int) -> float | None:
    for k in (m, m + 1, m + 2, m + 3):
        if k in day:
            return day[k]
    return None


def board_of(code: str) -> str:
    if code.startswith("30"):
        return "创业板"
    if code.startswith("68"):
        return "科创板"
    if code[0] in "489":
        return "北交所"
    return "主板"


def index_series(conn: Any) -> dict[str, dict[_dt.date, dict[str, float]]]:
    """{index: {day: {'r1000': 10:00 vs 前日 14:55, 'r_tail': 14:55 / 10:00 − 1}}}."""
    out: dict[str, dict[_dt.date, dict[str, float]]] = {}
    for code in INDICES:
        rows = conn.execute(
            "SELECT trade_date, bar_time, close FROM intraday_bars_daily WHERE code=%s AND granularity='1min' "
            "AND bar_time IN (%s, %s) ORDER BY trade_date, bar_time",
            (code, _dt.time(10, 0), _dt.time(14, 55)),
        ).fetchall()
        prev: float | None = None
        cur: dict[_dt.date, dict[str, float]] = {}
        p1000: dict[_dt.date, float] = {}
        for r in rows:
            m = _minute(r["bar_time"])
            c = _f(r["close"])
            d = r["trade_date"]
            if m == T_1000:
                p1000[d] = c
                if prev:
                    cur.setdefault(d, {})["r1000"] = c / prev - 1
            elif m == T_1455:
                if d in p1000:
                    cur.setdefault(d, {})["r_tail"] = c / p1000[d] - 1
                prev = c
        out[code] = cur
    return out


def label(r: float | None) -> str:
    if r is None:
        return "缺"
    return "强势" if r >= 0.005 else ("弱势" if r <= -0.005 else "中性")


def pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 30:
        return float("nan")
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=False))
    return sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else float("nan")


def run(codes_limit: int | None, out: Path) -> None:
    from src.db.pool import db_session

    t0 = time.time()
    corr_xy: dict[tuple[str, str], tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
    ev: dict[tuple[str, str, str, str], list[float]] = defaultdict(
        list
    )  # (leg, board, index_key, regime) → nets
    n_days = 0
    with db_session() as conn:
        idx = index_series(conn)
        codes = [
            r["code"]
            for r in conn.execute(
                "SELECT code FROM intraday_bars_daily WHERE granularity='1min' AND instrument_kind='stock' "
                "GROUP BY code HAVING count(DISTINCT trade_date) >= 200 ORDER BY code"
            ).fetchall()
        ]
        if codes_limit:
            codes = codes[:codes_limit]
        for ci, code in enumerate(codes, 1):
            bd = board_of(code)
            lim = _base.limit_pct(code)
            bars = conn.execute(
                "SELECT trade_date, bar_time, high, close FROM intraday_bars_daily "
                "WHERE code=%s AND granularity='1min' AND instrument_kind='stock' ORDER BY trade_date, bar_time",
                (code,),
            ).fetchall()
            by_day: dict[_dt.date, list[dict[str, Any]]] = defaultdict(list)
            for b in bars:
                by_day[b["trade_date"]].append(b)
            prev_close: float | None = None
            for d in sorted(by_day):
                rows = by_day[d]
                closes = {
                    _minute(r["bar_time"]): _f(r["close"]) for r in rows if r["close"] is not None
                }
                highs = {
                    _minute(r["bar_time"]): _f(r["high"]) for r in rows if r["high"] is not None
                }
                if len(rows) < 200 or not prev_close or prev_close <= 0:
                    prev_close = _f(rows[-1]["close"])
                    continue
                n_days += 1
                p1000, p1002, p1455 = _px(closes, T_1000), _px(closes, T_1002), closes.get(T_1455)
                if p1000 and p1002 and p1455:
                    # 相关性:票 10:00→14:55 vs 各指数同段
                    tail = p1455 / p1000 - 1
                    for icode in INDICES:
                        ir = idx[icode].get(d, {}).get("r_tail")
                        if ir is not None:
                            xs, ys = corr_xy[(bd, icode)]
                            xs.append(ir)
                            ys.append(tail)
                    r1000 = p1000 / prev_close - 1
                    regs = {icode: label(idx[icode].get(d, {}).get("r1000")) for icode in INDICES}
                    regs["auto"] = regs[AUTO[bd]]
                    if r1000 >= SURGE:
                        net = p1002 / p1455 - 1 - FRICTION
                        for k, rg in regs.items():
                            ev[("T1", bd, k, rg)].append(net)
                    elif r1000 <= -SURGE:
                        net = p1455 / p1002 - 1 - FRICTION
                        for k, rg in regs.items():
                            ev[("T2", bd, k, rg)].append(net)
                    # D 腿:触及涨停后首次收盘跌破涨停价×0.995 ⇒ +2 分钟卖 vs 持有到 14:55
                    lim_px = round(prev_close * (1 + lim) + 1e-9, 2)
                    touched = False
                    fired = None
                    ms = sorted(closes)
                    for _i, m in enumerate(ms):
                        if not touched:
                            if highs.get(m, float("nan")) >= lim_px - 1e-9:
                                touched = True
                        elif closes[m] < lim_px * 0.995:
                            act = _px(closes, m + 2)
                            if act and m + 2 <= T_1455:
                                fired = act
                            break
                    if fired and p1455:
                        net = fired / p1455 - 1 - FRICTION
                        for k, rg in regs.items():
                            ev[("D", bd, k, rg)].append(net)
                prev_close = _f(rows[-1]["close"])
            if ci % 100 == 0:
                print(f"  · {ci}/{len(codes)} · {time.time() - t0:.0f}s", flush=True)

    out_lines: list[str] = []
    out_lines.append("# RESULT · 做T 市场势闸用哪个指数 · 相关性 × 闸效力 × D 腿 · 2026-09-24\n")
    out_lines.append(
        f"> 判据见 `scripts/eval_t_regime_index_choice.py` 文件头。样本:{len(codes)} 只 · {n_days:,} 个票日 · 生成 {_dt.datetime.now().isoformat(timespec='seconds')} · 耗时 {time.time() - t0:.0f}s。\n"
    )
    out_lines.append("## 1 · 相关性:票 10:00→14:55 走势 vs 指数同段走势(Pearson · 按票所属板块)\n")
    boards = ["主板", "创业板", "科创板", "北交所"]
    out_lines.append("| 板块 | n 票日 | " + " | ".join(INDICES.values()) + " |")
    out_lines.append("|---|---:|" + "---:|" * len(INDICES))
    for bd in boards:
        cells = []
        n0 = 0
        for icode in INDICES:
            xs, ys = corr_xy[(bd, icode)]
            n0 = max(n0, len(xs))
            cells.append(f"{pearson(xs, ys):.3f}" if len(xs) >= 30 else "—")
        out_lines.append(f"| {bd} | {n0:,} | " + " | ".join(cells) + " |")
    out_lines.append("")
    keys = list(INDICES.keys()) + ["auto"]
    names = {**INDICES, "auto": "板块自适应"}
    for leg, cn, want in (
        ("T1", "T1 早盘冲高 ≥1.5% ⇒ 10:02 卖 · 14:55 接回", "弱势"),
        ("T2", "T2 早盘急跌 ≥1.5% ⇒ 10:02 买 · 14:55 卖底仓", "中性"),
        ("D", "D 腿:触及涨停后炸板 ⇒ +2 分钟卖 · 对照持有到 14:55", "弱势"),
    ):
        out_lines.append(
            f"## {cn} · 市场势按各指数 10:00 判 · 只看「{want}」那一档(其余档见附表)\n"
        )
        out_lines.append(
            "| 板块 | " + " | ".join(f"{names[k]} n / 均值bp / t" for k in keys) + " |"
        )
        out_lines.append("|---|" + "---|" * len(keys))
        for bd in boards + ["全部"]:
            cells = []
            for k in keys:
                v = (
                    ev[(leg, bd, k, want)]
                    if bd != "全部"
                    else [x for b in boards for x in ev[(leg, b, k, want)]]
                )
                st = _base._stats(v)
                cells.append(
                    f"{st['n']} / {st['mean_bp']:+.0f} / {st['t']:.1f}" if st["n"] else "0 / — / —"
                )
            out_lines.append(f"| {bd} | " + " | ".join(cells) + " |")
        out_lines.append("")
        out_lines.append(f"附表 · {leg} 三档全列(全部板块合并):\n")
        out_lines.append("| 指数 | 强势 n / 均值 / t | 弱势 n / 均值 / t | 中性 n / 均值 / t |")
        out_lines.append("|---|---|---|---|")
        for k in keys:
            cells = []
            for rg in ("强势", "弱势", "中性"):
                v = [x for b in boards for x in ev[(leg, b, k, rg)]]
                st = _base._stats(v)
                cells.append(
                    f"{st['n']} / {st['mean_bp']:+.0f} / {st['t']:.1f}" if st["n"] else "0 / — / —"
                )
            out_lines.append(f"| {names[k]} | " + " | ".join(cells) + " |")
        out_lines.append("")
    out_lines.append("## 口径限制\n")
    out_lines.append("- 观察面 509 只不是全市场;北交所与科创板样本少,t 值打折看。")
    out_lines.append(
        "- D 腿涨停价按板块幅度 10% / 20% / 30% 四舍五入到分,ST 不单独处理(观察面里极少)。"
    )
    out_lines.append(
        "- 相关性用 10:00 之后的同段走势,是「闸判完之后这只票跟不跟指数走」;不是全天收益相关。"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print("\n".join(out_lines[:60]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", type=int, default=None)
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "docs" / "audits" / "RESULT-2026-09-24-t-regime-index-choice.md",
    )
    a = ap.parse_args()
    run(a.codes, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
