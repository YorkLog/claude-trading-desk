"""闸门 19(减仓破位确认腿 · `record_decision._gate_reduce_structure_break_confirm`)回放探针 —— 2026-09-26 第 6 批段四.

问的是一件事:**卖出侧腿 fired 那天,收盘是不是已经「连续 2 日破位」?两桶(确认 / 未确认)之后 t1 / t3 / t5 各是多少。**
闸门 19 的判据 = `action ∈ {trim, reduce_30}` ∧ `evidence_tag='structure_break'` 时要求近 2 个交易日收盘都在保护位之下
(DEC-212 §1.2 / DEC-210 E-2);它落库以来留痕 0 次、拒过 0 次(SELF_CHECKS「闸门 19」行 2026-09-25 现查)—— 没有读数,
只能拿**同一把尺**去量已经发生的卖出侧腿:`trigger_ledger` 里 `arm_side='sell' ∧ trigger_type='below' ∧ status='fired'`
(保护位 / 论点证伪 / 庭裁下行腿都在),按 fired 当日与前一日收盘(原价 `close_raw` · 与保护位同坐标)相对腿的 `value` 分三桶:
  · `confirmed_2d`:两日收盘都 < value(闸门 19 会放行的形状)
  · `one_day`:只当日收盘 < value(闸门 19 会拦的形状 —— 「单日穿越是价格噪声」这句假设在这里被量)
  · `intraday_only`:盘中 fired 但当日收盘 ≥ value
再算 fired 日收盘之后 t1 / t3 / t5(前复权 `close` 比值 · 只作桶间比较):**卖出侧腿之后价格若继续跌,腿是对的**(win = t < 0)。

读法(只读方向 · n<20 不下结论 · DEC-233 Q4 缺陷期样本):若 `one_day` 桶之后 t3 / t5 明显 ≥ 0 而 `confirmed_2d` 桶 < 0,
闸门 19「等第二根」的假设成立;反过来则该把这条读数交周会提案。本探针不改闸、不写库、0-LLM。

用法:
    uv run python scripts/gate19_break_replay.py --days 45
"""

from __future__ import annotations

import argparse
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 仓库根引导(uv run python scripts/…)

_SQL_FIRED = """
SELECT t.trigger_id, t.code, t.value::float AS value, (t.fired_at AT TIME ZONE 'Asia/Shanghai')::date AS d,
       t.fired_price::float AS fired_price, t.armed_by, t.tier
  FROM trigger_ledger t
 WHERE t.arm_side = 'sell' AND t.trigger_type = 'below' AND t.status = 'fired'
   AND t.value IS NOT NULL AND t.fired_at >= now() - (%(days)s || ' days')::interval
 ORDER BY t.fired_at
"""
_SQL_CLOSES = """
SELECT trade_date, close_raw::float AS close_raw, close::float AS close
  FROM daily_quotes_qfq
 WHERE code = %(c)s AND trade_date BETWEEN %(a)s AND %(b)s
 ORDER BY trade_date
"""
_SQL_WAIVERS = """
SELECT count(*) AS n FROM decisions
 WHERE created_at >= now() - (%(days)s || ' days')::interval AND gate_waivers ? 'gate19_break_2d'
"""


def classify_break(closes_upto: list[float | None], value: float) -> str:
    """`closes_upto` = fired 日及之前的原价收盘(升序 · 最后一根 = fired 当日)· 与保护位 value 比 · 三桶(纯函数)."""
    if not closes_upto or closes_upto[-1] is None:
        return "no_close"
    today_below = closes_upto[-1] < value
    if not today_below:
        return "intraday_only"
    prev = closes_upto[-2] if len(closes_upto) >= 2 else None
    if prev is not None and prev < value:
        return "confirmed_2d"
    return "one_day"


def forward_returns(series: list[tuple[date, float | None]], d: date) -> dict[str, float | None]:
    """从 d 的收盘(前复权)到 +1 / +3 / +5 个交易行的涨跌 %(纯函数)· d 不在序列或后面不够 ⇒ None."""
    idx = next((i for i, (td, _c) in enumerate(series) if td == d), None)
    out: dict[str, float | None] = {"t1": None, "t3": None, "t5": None}
    if idx is None or series[idx][1] in (None, 0):
        return out
    base = float(series[idx][1] or 0.0)
    for k, n in (("t1", 1), ("t3", 3), ("t5", 5)):
        j = idx + n
        if j < len(series) and base > 0:
            c = series[j][1]
            if c is not None:
                out[k] = (float(c) / base - 1.0) * 100.0
    return out


def _stat(xs: list[float]) -> str:
    if not xs:
        return "n=0"
    win = sum(1 for x in xs if x < 0) / len(xs) * 100.0
    return f"n={len(xs)} 均值 {statistics.mean(xs):+.2f}% 中位 {statistics.median(xs):+.2f}% 跌(腿对)占比 {win:.0f}%"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=45)
    args = ap.parse_args()

    from src.db.pool import db_session

    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL_FIRED, {"days": str(args.days)})
        legs = [dict(r) for r in cur.fetchall()]
        cur.execute(_SQL_WAIVERS, {"days": str(args.days)})
        wrow = cur.fetchone()
        waivers = int(wrow["n"]) if wrow else 0
        rows: list[dict[str, Any]] = []
        for leg in legs:
            d: date = leg["d"]
            cur.execute(
                _SQL_CLOSES,
                {"c": leg["code"], "a": d - timedelta(days=15), "b": d + timedelta(days=12)},
            )
            ser = [(r["trade_date"], r["close"]) for r in cur.fetchall()]
            cur.execute(_SQL_CLOSES, {"c": leg["code"], "a": d - timedelta(days=15), "b": d})
            raw_upto = [r["close_raw"] for r in cur.fetchall()]
            bucket = classify_break(raw_upto, float(leg["value"]))
            fwd = forward_returns(ser, d)
            rows.append({**leg, "bucket": bucket, **fwd})

    print(
        f"闸门 19 回放探针 · 近 {args.days} 天 fired 卖出侧腿 {len(rows)} 条 · 同期 gate19_break_2d 留痕 {waivers} 次(0 = 闸没拦也没放行留痕)"
    )
    print(
        "桶 = fired 日(与前一日)原价收盘 vs 腿 value · 之后 t1/t3/t5 = 前复权收盘比值 · 只读方向(n<20 不下结论)"
    )
    by: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        for k in ("t1", "t3", "t5"):
            if r[k] is not None:
                by[r["bucket"]][k].append(r[k])
    for b in ("confirmed_2d", "one_day", "intraday_only", "no_close"):
        if b not in by:
            continue
        print(f"  [{b:14s}] " + " · ".join(f"{k} {_stat(by[b][k])}" for k in ("t1", "t3", "t5")))
    print("按 armed_by:")
    byab: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["t3"] is not None:
            byab[str(r["armed_by"])][r["bucket"]].append(r["t3"])
    for ab, d2 in sorted(byab.items()):
        print(f"  {ab}: " + " · ".join(f"{b} t3 {_stat(v)}" for b, v in sorted(d2.items())))
    small = [b for b in by if sum(len(v) for v in by[b].values()) // 3 < 20]
    if small:
        print(f"⚠️ n<20 桶:{small} —— 只读方向,不据此改闸门 19(改判据一律周会提案 · DEC-226)")
    for r in rows[-8:]:
        print(
            f"    {r['d']} {r['code']} value {r['value']:.2f} fired {r['fired_price'] or 0:.2f} {r['armed_by']}/{r['tier']} "
            f"⇒ {r['bucket']} t1 {r['t1'] if r['t1'] is None else round(r['t1'], 2)} t3 {r['t3'] if r['t3'] is None else round(r['t3'], 2)} t5 {r['t5'] if r['t5'] is None else round(r['t5'], 2)}"
        )


if __name__ == "__main__":
    main()
