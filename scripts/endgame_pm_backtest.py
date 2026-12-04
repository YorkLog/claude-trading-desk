"""pm 槽尾盘直入 · 回放探针(DEC-239 D5 pm 侧 · 2026-09-25)—— 「pm 尾盘直入这条假设在过去几个数据日有没有正 t1」.

交接件 `HANDOFF-2026-09-25-batch4-d5-d6-start.md` 段一:D5 拍板原文「pm 尾盘直入保留,按 DEC-237 ② 自 09-28 起
5 个交易日验收后再定去留」—— 5 个交易日横跨国庆(09-28 / 29 / 30 · 10-08 / 09),而用户的问题是
「系统设计本身有问题时,等来的读数也不一定对」。本探针是它的机器面回答:**先看假设,再看读数**。

pm 槽 §4 唯一有价位面的候选支 = 第五点火源 `mainline_member_surge`(DEC-237 ②:昨日主线页「簇内未涨停强候选」
∩ 今日价 ≥ MA20 ∧ 今日未涨停);封死的新首板 / 二板无价位,只在开板时才有腿。本探针对历史数据日按**同一判据**
重算第五类候选面(与 `t1_fast_lane.surge_candidate_ok` 同一把尺 · 收盘口径),再算「当日收盘买」的
t1o(次日竞价卖)/ t1 / t3 / t5(`daily_quotes` 未复权原价 · 只作桶间比较),按 红旗 / 机械段位(近似 `court_prerank`
的簇相位 → 段位映射)/ 簇名次 / 簇相位 / 昨停溢价 / 昨日涨幅档 / 今日涨幅档 / 距 MA20 档 / 昨收位置档 分桶,
再印几条**收窄面**(两三个分量的交集 · 只读方向 · 7 天 300 码日上任何交集都可能是过拟合,所以不据它改 spec,只把它
交给用户当选项);并排三组人群:资格单四类里**今日未涨停(有价位)**的票 · 主线页涨停成员(封板 · 次日溢价参照)·
全市场同日中位。

⚠️ 收盘价是 14:48 尾盘扳机价的代理:`intraday_bars_daily` 只覆盖竞价快照观察面(~265 码 · 与强候选交集个位数),
交集样本另印「日收 vs 14:45 分钟收」的差,用来判断代理会不会翻方向。

只读 · 0-LLM · 不写库 · 数字带日期 · **缺陷期样本只读方向(DEC-233 Q4)· n<20 只报方向**。

用法:
    uv run python scripts/endgame_pm_backtest.py --from 2026-09-15 --to 2026-09-23
"""

from __future__ import annotations

import argparse
import statistics
from collections import defaultdict
from datetime import date
from typing import Any

from src.db.pool import db_session
from src.db.redflag_gate import read_redflags_bulk, redflag_verdict
from src.db.t1_fast_lane import surge_candidate_ok

_SQL_DAYS = """
SELECT DISTINCT trade_date FROM market_mainline_daily
 WHERE trade_date BETWEEN %(a)s AND %(b)s ORDER BY trade_date
"""
# 昨日主线页 surge_codes(全部簇 · 一码多簇取名次最好的那条)
_SQL_SURGE_PREV = """
WITH prev AS (SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date < %(d)s)
SELECT m.trade_date AS prev_day, m.rank, m.cluster_name, m.phase_reading, m.premium_yesterday, m.streak_days,
       e AS member
  FROM market_mainline_daily m, prev, jsonb_array_elements(COALESCE(m.surge_codes, '[]'::jsonb)) e
 WHERE m.trade_date = prev.d
 ORDER BY m.rank
"""
# hit_codes 元素是 {code,name,boards} 对象(旧行可能是纯字符串)· 两种都认
_SQL_HIT_TODAY = """
SELECT DISTINCT COALESCE(e->>'code', e#>>'{}') AS code
  FROM market_mainline_daily m, jsonb_array_elements(COALESCE(m.hit_codes, '[]'::jsonb)) e
 WHERE m.trade_date = %(d)s
"""
_SQL_LIMIT_UP = "SELECT code FROM limit_list_daily WHERE trade_date = %(d)s AND limit_status = 'U'"
_SQL_MA20 = """
SELECT code, avg(close) AS ma20 FROM (
  SELECT code, close, row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
    FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date < %(d)s AND close IS NOT NULL
) x WHERE rn <= 20 GROUP BY code HAVING count(*) >= 15
"""
_SQL_FWD = """
WITH d AS (
  SELECT code, trade_date, open, close,
         LEAD(open, 1)  OVER (PARTITION BY code ORDER BY trade_date) AS o1,
         LEAD(close, 1) OVER (PARTITION BY code ORDER BY trade_date) AS c1,
         LEAD(close, 3) OVER (PARTITION BY code ORDER BY trade_date) AS c3,
         LEAD(close, 5) OVER (PARTITION BY code ORDER BY trade_date) AS c5,
         LAG(close, 1)  OVER (PARTITION BY code ORDER BY trade_date) AS c_prev
    FROM daily_quotes
   WHERE code = ANY(%(codes)s) AND trade_date >= %(d)s::date - 10 AND trade_date <= %(d)s::date + 20
)
SELECT code, open, close, c_prev, o1, c1, c3, c5 FROM d WHERE trade_date = %(d)s
"""
_SQL_MARKET = """
WITH d AS (
  SELECT code, trade_date, close,
         LEAD(open, 1)  OVER (PARTITION BY code ORDER BY trade_date) AS o1,
         LEAD(close, 1) OVER (PARTITION BY code ORDER BY trade_date) AS c1,
         LEAD(close, 3) OVER (PARTITION BY code ORDER BY trade_date) AS c3,
         LEAD(close, 5) OVER (PARTITION BY code ORDER BY trade_date) AS c5
    FROM daily_quotes
   WHERE trade_date >= %(d)s AND trade_date <= %(d)s::date + 20 AND code ~ '^[0369]'
)
SELECT
  percentile_cont(0.5) WITHIN GROUP (ORDER BY (o1 / close - 1) * 100) AS t1o,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY (c1 / close - 1) * 100) AS t1,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY (c3 / close - 1) * 100) AS t3,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY (c5 / close - 1) * 100) AS t5,
  count(*) AS n
FROM d WHERE trade_date = %(d)s AND close > 0
"""
_SQL_QUAL = """
SELECT code, ignition_kind, boards FROM t1_qualifier_daily
 WHERE trade_date = %(d)s AND qualified AND ignition_kind <> 'mainline_member_surge'
"""
_SQL_BAR_1445 = """
SELECT code, close FROM intraday_bars_daily
 WHERE trade_date = %(d)s AND instrument_kind = 'stock' AND granularity = '1min' AND bar_time = '14:45'
   AND code = ANY(%(codes)s)
"""

HORIZONS = ("t1o", "t1", "t3", "t5")
GROUP_ORDER = (
    "总",
    "红旗",
    "机械段位(近似)",
    "簇名次",
    "簇相位",
    "昨停溢价",
    "昨日涨幅",
    "今日涨幅",
    "距MA20",
    "昨收位置",
    "收窄面",
)


def _pct(a: Any, b: Any) -> float | None:
    try:
        return (float(b) / float(a) - 1.0) * 100.0 if a and b and float(a) > 0 else None
    except (TypeError, ValueError):
        return None


def _stat(xs: list[float]) -> str:
    if not xs:
        return "n=0"
    flag = "" if len(xs) >= 20 else " ⚠️方向"
    return (
        f"n={len(xs):>4} 中位 {statistics.median(xs):+6.2f} 均 {statistics.fmean(xs):+6.2f} "
        f"胜 {sum(1 for x in xs if x > 0) / len(xs):4.0%}{flag}"
    )


def _bucket(v: float | None, edges: list[tuple[float, str]], none: str = "无") -> str:
    if v is None:
        return none
    for edge, label in edges:
        if v < edge:
            return label
    return edges[-1][1] if edges else none


def _rank_bucket(r: int | None) -> str:
    if r is None:
        return "无"
    return "1~3" if r <= 3 else ("4~12" if r <= 12 else ">12")


def machine_phase_approx(phase: str | None, premium: float | None) -> str:
    """近似 `court_prerank` 的机械段位:簇 ebb 或昨停溢价 <0 ⇒ distribute;launch / ferment ⇒ early_markup;
    diverge / climax ⇒ unknown;无读数 ⇒ None。(龙头断板那条这里没算 · 只读方向)"""
    if phase is None:
        return "None"
    if phase == "ebb" or (premium is not None and premium < 0):
        return "distribute"
    if phase in ("launch", "ferment"):
        return "early_markup"
    if phase in ("diverge", "climax"):
        return "unknown"
    return "None"


def _f(v: Any) -> float | None:
    return None if v is None else float(v)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="a", required=True)
    ap.add_argument("--to", dest="b", required=True)
    args = ap.parse_args()
    a, b = date.fromisoformat(args.a), date.fromisoformat(args.b)

    per: dict[str, dict[str, dict[str, list[float]]]] = {
        h: defaultdict(lambda: defaultdict(list)) for h in HORIZONS
    }
    proxy_diff: list[float] = []
    market_rows: list[dict[str, Any]] = []
    total_surge = total_qual = total_hit = 0

    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL_DAYS, {"a": a, "b": b})
        days = [r["trade_date"] for r in cur.fetchall()]
        print(
            f"数据日 {len(days)} 个:{[d.isoformat() for d in days]} · 入场 = 当日收盘(14:48 尾盘价代理)· "
            "收益 = 未复权原价相对 · 只作桶间比较 · 缺陷期样本只读方向(DEC-233 Q4)"
        )
        for d in days:
            cur.execute(_SQL_SURGE_PREV, {"d": d})
            raw = [dict(r) for r in cur.fetchall()]
            members: dict[str, dict[str, Any]] = {}
            for r in raw:
                e = r.get("member") or {}
                code = str(e.get("code") if isinstance(e, dict) else e or "")
                if code and code not in members:
                    members[code] = {
                        "rank": r["rank"],
                        "cluster": r["cluster_name"],
                        "phase": r["phase_reading"],
                        "premium": _f(r["premium_yesterday"]),
                        "prev_pct": _f(e.get("pct")) if isinstance(e, dict) else None,
                        "close_pos": _f(e.get("close_pos")) if isinstance(e, dict) else None,
                        "above_ma20": _f(e.get("above_ma20_pct")) if isinstance(e, dict) else None,
                    }
            cur.execute(_SQL_LIMIT_UP, {"d": d})
            limit_up = {str(r["code"]) for r in cur.fetchall()}
            cur.execute(_SQL_HIT_TODAY, {"d": d})
            hit_today = {str(r["code"]) for r in cur.fetchall() if r["code"]}
            cur.execute(_SQL_QUAL, {"d": d})
            qual = {str(r["code"]): dict(r) for r in cur.fetchall()}

            codes = sorted(set(members) | hit_today | set(qual))
            if not codes:
                print(f"  {d} · 候选面空")
                continue
            cur.execute(_SQL_MA20, {"codes": sorted(members) or ["_"], "d": d})
            ma20 = {str(r["code"]): float(r["ma20"]) for r in cur.fetchall()}
            cur.execute(_SQL_FWD, {"codes": codes, "d": d})
            fwd = {str(r["code"]): dict(r) for r in cur.fetchall()}
            cur.execute(_SQL_BAR_1445, {"codes": codes, "d": d})
            bar1445 = {str(r["code"]): float(r["close"]) for r in cur.fetchall()}
            cur.execute(_SQL_MARKET, {"d": d})
            mk = dict(cur.fetchone() or {})
            mk["d"] = d
            market_rows.append(mk)
            # 红旗(as_of ≤ 数据日 · 与预裁同一读口)· 只对第五类候选查
            try:
                rfs = read_redflags_bulk(conn, sorted(members) or [], today=d) if members else {}
            except Exception as e:  # noqa: BLE001
                print(f"  {d} · 红旗读取失败({type(e).__name__})· 本日红旗桶全记「未查」")
                rfs = {}

            n_surge = n_qual = n_hit = 0
            for code in codes:
                q = fwd.get(code)
                if not q or not q.get("close"):
                    continue
                rets = {
                    "t1o": _pct(q["close"], q["o1"]),
                    "t1": _pct(q["close"], q["c1"]),
                    "t3": _pct(q["close"], q["c3"]),
                    "t5": _pct(q["close"], q["c5"]),
                }
                today_pct = _pct(q["c_prev"], q["close"])
                groups: dict[str, str] = {}
                narrow: list[str] = []
                m = members.get(code)
                is_surge = bool(
                    m
                    and surge_candidate_ok(
                        price=float(q["close"]),
                        ma20=ma20.get(code),
                        limit_up_today=code in limit_up,
                    )
                )
                if is_surge and m is not None:
                    n_surge += 1
                    rf = rfs.get(code)
                    rv = redflag_verdict(rf) if rf is not None else None
                    clean = bool(rv and rv.ok)
                    groups["总"] = "第五类 pm 尾盘直入(收盘买)"
                    groups["红旗"] = (
                        "干净" if clean else ("否决/缺数据" if rv is not None else "未查")
                    )
                    mp = machine_phase_approx(m["phase"], m["premium"])
                    groups["机械段位(近似)"] = mp
                    groups["簇名次"] = _rank_bucket(m["rank"])
                    groups["簇相位"] = str(m["phase"])
                    groups["昨停溢价"] = _bucket(
                        m["premium"], [(0.0, "<0"), (5.0, "0~5"), (1e9, "≥5")]
                    )
                    groups["昨日涨幅"] = _bucket(
                        m["prev_pct"], [(7.0, "<7"), (10.0, "7~10"), (1e9, "≥10")]
                    )
                    groups["今日涨幅"] = _bucket(
                        today_pct,
                        [(-3.0, "≤-3"), (0.0, "-3~0"), (3.0, "0~3"), (7.0, "3~7"), (1e9, "≥7")],
                    )
                    groups["距MA20"] = _bucket(
                        m["above_ma20"], [(10.0, "<10"), (25.0, "10~25"), (1e9, "≥25")]
                    )
                    groups["昨收位置"] = _bucket(
                        m["close_pos"], [(0.6, "<0.6"), (0.8, "0.6~0.8"), (1.1, "≥0.8")]
                    )
                    # 收窄面(交集 · 只读方向)
                    hi_pos = m["close_pos"] is not None and m["close_pos"] >= 0.8
                    prem_ok = m["premium"] is None or m["premium"] >= 0
                    prem_hi = m["premium"] is None or m["premium"] >= 5
                    if clean and mp == "early_markup":
                        narrow.append("A 红旗干净 ∧ 机械早段")
                    if clean and mp == "early_markup" and hi_pos:
                        narrow.append("B = A ∧ 昨收位置 ≥0.8")
                    if clean and m["phase"] in ("launch", "climax") and hi_pos and prem_ok:
                        narrow.append("C 干净 ∧ launch/climax ∧ 昨收 ≥0.8 ∧ 溢价 ≥0")
                    if clean and hi_pos and prem_hi and (m["prev_pct"] or 0) >= 7:
                        narrow.append("D 干净 ∧ 昨收 ≥0.8 ∧ 溢价 ≥5/无 ∧ 昨涨 ≥7")
                    if clean and today_pct is not None and -3 <= today_pct < 3 and hi_pos:
                        narrow.append("E 干净 ∧ 昨收 ≥0.8 ∧ 今涨 [-3,3)")
                    if code in bar1445:
                        pd = _pct(bar1445[code], q["close"])
                        if pd is not None:
                            proxy_diff.append(pd)
                elif code in qual and code not in limit_up:
                    n_qual += 1
                    groups["总"] = f"资格单四类 · 今日未涨停有价位({qual[code]['ignition_kind']})"
                elif code in hit_today:
                    n_hit += 1
                    groups["总"] = "主线页涨停成员(封板 · 次日溢价参照)"
                else:
                    continue
                for h in HORIZONS:
                    v = rets[h]
                    if v is None:
                        continue
                    for gk, gv in groups.items():
                        per[h][gk][gv].append(v)
                    for nk in narrow:
                        per[h]["收窄面"][nk].append(v)
            total_surge += n_surge
            total_qual += n_qual
            total_hit += n_hit
            t1s = f"{mk.get('t1'):+.2f}" if mk.get("t1") is not None else "—"
            print(
                f"  {d} · 昨日强候选 {len(members)} · 第五类合格 {n_surge} · 资格单未涨停 {n_qual} · "
                f"涨停成员 {n_hit} · 全市场中位 t1 {t1s}"
            )

    print(
        f"\n合计码日:第五类合格 {total_surge} · 资格单未涨停 {total_qual} · 主线页涨停成员 {total_hit}\n"
    )
    for h in HORIZONS:
        print(f"══ {h}({'次日竞价卖' if h == 't1o' else h}) ══")
        for gk in GROUP_ORDER:
            if gk not in per[h]:
                continue
            print(f"  [{gk}]")
            for gv, xs in sorted(per[h][gk].items(), key=lambda x: str(x[0])):
                print(f"    {gv:<44} {_stat(xs)}")
        mk_vals = [float(r[h]) for r in market_rows if r.get(h) is not None]
        if mk_vals:
            print(
                f"  [全市场同日中位 · 逐日]      {' '.join(f'{v:+.2f}' for v in mk_vals)} · 均 {statistics.fmean(mk_vals):+.2f}"
            )
    if proxy_diff:
        print(
            f"\n代理校准:第五类 ∩ 分钟 K 观察面 n={len(proxy_diff)} · 日收 vs 14:45 分钟收 差 "
            f"中位 {statistics.median(proxy_diff):+.2f}% · 绝对值最大 {max(abs(x) for x in proxy_diff):.2f}%"
        )
    else:
        print("\n代理校准:第五类与分钟 K 观察面无交集 · 收盘价代理未校准(如实)")
    print(
        "\n读法:第五类「总」桶 t1 / t1o 若中位 ≤0 且胜率 ≤50% ⇒ pm 尾盘直入这条假设在本窗口不成立(不等 5 日);"
        "「总」≈ 全市场中位 ⇒ 无 edge 但不亏;收窄面若明显正 ⇒ 去留之外还有第三条路(收窄候选面 · 7 天样本上的交集只读方向,"
        "不据它改 spec);n<20 只读方向。"
    )


if __name__ == "__main__":
    main()
