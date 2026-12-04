"""跑 `PREREG-2026-08-18-csi500-1030-remaining-day.md` —— 判据在那份里,**本脚本不改判据**.

主假设 A1 = 中证500;沪深300 / 科创50 / 创业板 = **同族对照**(A2 一致性),不是补充证据。
A3 = 前后半样本稳定性。三条**并列**,各自出裁定(PREREG §1 明写不是 AND 前提)。

⚠️ 只读 · 零写库。数据全在 `intraday_bars_daily`(220~225 个交易日)。
⚠️ `000016 上证50` 不入本轮:其**分钟线**仍缺(日线已于 2026-08-18 回补,但那是 `benchmark_quotes`)。
"""

from __future__ import annotations

import math
import sys
from typing import Any

sys.path.insert(0, ".")

# (ETF, 指数) · 主假设在前
PAIRS: list[tuple[str, str, str]] = [
    ("中证500", "510500", "000905.SH"),  # ← A1 主假设
    ("沪深300", "510300", "000300.SH"),
    ("科创50", "588000", "000688.SH"),
    ("创业板", "159915", "399006.SZ"),
]

CUT = "10:30"
ALPHA = 0.05 / 12  # PREREG §6:本轮 6 + 上一轮探索 8 → 按 12 计(主假设是挑出来的)
MIN_INC_R2 = 0.02  # PREREG §1 A1:增量 R² ≥ 2.0%


def _corr(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 3:
        return float("nan")
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    if sxx <= 0 or syy <= 0:
        return float("nan")
    return sum((a - mx) * (b - my) for a, b in zip(xs, ys, strict=True)) / math.sqrt(sxx * syy)


def _partial(y: list[float], x: list[float], zs: list[list[float]]) -> float:
    """偏相关 ρ(y, x | zs) —— 逐个 z 做 Gram-Schmidt 残差化(PREREG §5 只认偏相关/增量R²)."""
    yr, xr = y[:], x[:]
    for z in zs:
        yr = _residual(yr, z)
        xr = _residual(xr, z)
    return _corr(yr, xr)


def _residual(y: list[float], x: list[float]) -> list[float]:
    n = len(y)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx <= 0:
        return y[:]
    b = sum((a - mx) * (c - my) for a, c in zip(x, y, strict=True)) / sxx
    a0 = my - b * mx
    return [c - (a0 + b * a) for a, c in zip(x, y, strict=True)]


def _r2(y: list[float], xs: list[list[float]]) -> float:
    """嵌套回归 R²(逐步残差化近似 · 够用于 2% 这个量级的增量判断)."""
    n = len(y)
    my = sum(y) / n
    sst = sum((c - my) ** 2 for c in y)
    if sst <= 0:
        return 0.0
    r = y[:]
    for x in xs:
        r = _residual(r, x)
    return 1.0 - sum(c * c for c in r) / sst


def _p(r: float, n: int, k: int = 0) -> float:
    if n - k < 5 or not (-1 < r < 1):
        return float("nan")
    z = 0.5 * math.log((1 + r) / (1 - r)) * math.sqrt(n - k - 3)
    return math.erfc(abs(z) / math.sqrt(2))


_SQL = """
SELECT trade_date, code, bar_time, close, volume
FROM intraday_bars_daily
WHERE code = ANY(%(codes)s)
ORDER BY code, trade_date, bar_time
"""


def load() -> dict[str, dict[Any, list[tuple[str, float, float]]]]:
    from psycopg.rows import dict_row

    from src.db.pool import db_session

    codes = [c for _, a, b in PAIRS for c in (a, b)]
    out: dict[str, dict[Any, list[tuple[str, float, float]]]] = {}
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL, {"codes": codes})
        for r in cur.fetchall():
            bt = str(r["bar_time"])[-8:-3] if len(str(r["bar_time"])) > 5 else str(r["bar_time"])
            out.setdefault(str(r["code"]), {}).setdefault(r["trade_date"], []).append(
                (bt, float(r["close"] or 0), float(r["volume"] or 0))
            )
    return out


def series(
    bars: dict[Any, list[tuple[str, float, float]]],
) -> dict[Any, tuple[float, float, float]]:
    """每日 → (开盘, 10:30 收, 收盘) · 统一起点 + 完整序列(§3.5:禁两点法口径差)."""
    out = {}
    for d, rows in bars.items():
        rows = sorted(rows)
        if len(rows) < 30:
            continue
        cut = [r for r in rows if r[0] <= CUT]
        if not cut:
            continue
        out[d] = (rows[0][1], cut[-1][1], rows[-1][1])
    return out


def main() -> int:
    data = load()
    print(f"α(Bonferroni/12) = {ALPHA:.5f} · 增量R² 门 = {MIN_INC_R2:.1%}\n")
    print(f"{'标的':<9}{'n':>5}{'偏相关ρ':>10}{'p':>10}{'增量R²':>9}{'裁定':>26}")
    verdicts = {}
    for name, etf, idx in PAIRS:
        se, si = series(data.get(etf, {})), series(data.get(idx, {}))
        days = sorted(set(se) & set(si))
        rs, rest, base_ret, vol_ratio = [], [], [], []
        vols = []
        for d in days:
            eo, ec, _ = se[d]
            io, ic, icl = si[d]
            if min(eo, ec, io, ic, icl) <= 0:
                continue
            # 相对强度 = ETF 上午涨幅 − 指数上午涨幅(统一起点 = 当日首根 bar)
            rs.append((ec - eo) / eo * 100 - (ic - io) / io * 100)
            rest.append((icl - ic) / ic * 100)  # 10:30 → 收盘 的剩余收益
            base_ret.append((ic - io) / io * 100)  # 基线① 上午指数涨幅
            vols.append(sum(v for t, _, v in sorted(data[idx][d]) if t <= CUT))
        if len(rs) < 30:
            print(f"{name:<9}{len(rs):>5}   样本不足")
            continue
        mv = sum(vols) / len(vols)
        vol_ratio = [v / mv if mv > 0 else 1.0 for v in vols]  # 基线② 成交额同比(相对均值)
        zs = [base_ret, vol_ratio]
        pr = _partial(rest, rs, zs)
        n = len(rs)
        pv = _p(pr, n, k=len(zs))
        inc = _r2(rest, [*zs, rs]) - _r2(rest, zs)
        sig = pv < ALPHA
        if sig and pr > 0 and inc >= MIN_INC_R2:
            v = "SUPPORTED(待A2)"
        elif sig and pr < 0 and inc >= MIN_INC_R2:
            v = "SUPPORTED_REVERSED"
        else:
            v = "NOT_SUPPORTED(测不出)"
        # A3 稳定性:前后半分,两半 ρ 同号 ⇒ 稳定(PREREG §1 A3 · 并列不是前提)
        h = n // 2
        r_a = _partial(rest[:h], rs[:h], [z[:h] for z in zs])
        r_b = _partial(rest[h:], rs[h:], [z[h:] for z in zs])
        stable = (r_a > 0) == (r_b > 0)
        verdicts[name] = (pr, pv, inc, v, r_a, r_b, stable)
        print(
            f"{name:<9}{n:>5}{pr:>10.4f}{pv:>10.5f}{inc:>9.2%}{v:>24}"
            f"  A3 {r_a:+.3f}/{r_b:+.3f} {'稳' if stable else '🔴反号'}"
        )

    # A2 一致性:其余三条与主假设同号数 ≥ 2/3
    if "中证500" in verdicts:
        main_r = verdicts["中证500"][0]
        others = [verdicts[k][0] for k in verdicts if k != "中证500"]
        same = sum(1 for r in others if (r > 0) == (main_r > 0))
        print(f"\nA2 一致性:同号 {same}/{len(others)}(门 ≥2/3)")
        a1 = verdicts["中证500"][3].startswith("SUPPORTED(")
        a2_ok = same >= 2
        a3_ok = verdicts["中证500"][6]
        print(f"A3 稳定性(主假设):{'✅ 两半同号' if a3_ok else '🔴 两半反号'}")
        print(f"\n{'=' * 62}")
        if a1 and a2_ok:
            print("🟢 PREREG §7 裁定 = **SUPPORTED**(A1 达标 ∧ A2 一致性通过)")
        elif a1 and not a2_ok:
            print("🔴 PREREG §7 裁定 = **INCONCLUSIVE · 疑似选择偏差**(A1 显著但 A2 不通过)")
        else:
            print("⚪ PREREG §7 裁定 = **NOT_SUPPORTED(测不出)**")
    return 0


if __name__ == "__main__":
    sys.exit(main())
