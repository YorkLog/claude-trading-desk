"""盘中读数两源对照(DEC-287 F-5 · B-1 M1 族治本 · 2026-10-13 用户拍板)—— 18:20 日报段 + 一次性对账脚本共用的判据.

病(M1 族 ≥12 例):供应商字段名 ≠ 语义 —— 委比反号 `#900` · 大单两套口径符号相反 `#917` · 竞价爆量全市场分位
`DEC-284` …… 每一例都是「一个源单独看完全自洽」,只有拿第二个源对一遍才露馅。
治:每个盘中读数配一个**同一事实的第二个源**,每天各算一遍,印三个数:交集 n · 同号率 · 量级中位比。

| 对 | 源 A | 源 B | 同一事实? |
|---|---|---|---|
| 大单 | S0 盘中主动大单净额(`intraday_readings_5min.big_net_day` 收盘前最后一档 · iFinD 固定分档实时累计) | iFinD 日终主力净额(`ifind_individual_capital_flow_daily.main_net_inflow` · 特大 + 大) | 方向应大体同号 · 量级不必相等(两套口径 · `#917`) |
| 个股主力 | iFinD 主力净额 | 东财主力净额(`capital_flow_dc_daily` · 同定义超大 + 大) | 同一定义 · 字典 parity 基线 相关 0.973 / 同号 91% |
| 大盘 | iFinD 大盘净额(`market_capital_flow_daily.net_amount_yi`) | 东财大盘净额(`market_flow_dc_daily` · 迁移 0262 · 此前零读方) | 同一事实 · 方向应一致 |

判据(纯函数 `parity_verdict` · 反向自测在 `scripts/audit_intraday_readings_two_source.py --selftest`):
- `reversed`(🔴):n ≥ 8 且同号率 ≤ 30% —— 一个源的符号多半反了(`#900` 委比反号的形状);
- `unit_gap`(🔴):量级中位比不在 [0.1, 10] —— 单位差一个量级(元 vs 万 vs 亿);
- `diverge`(⚠️):同号率 < 60%;
- `thin`:交集 < 8,只印数不判;`ok`:其余。
委比:iFinD 原生 `committee` 对「全量委买委卖自算」(0303 三列 · F-2 V1);列未上时如实印「0303 未迁」。
"""

from __future__ import annotations

import contextlib
import statistics
from datetime import date, timedelta
from typing import Any

from src.core.capital_flow import FLOW_READ_VENDORS_SQL  # 读方共享来源条件(DEC-254 单一真相)
from src.core.logging import get_logger

logger = get_logger("fetch")

MIN_N = 8
REVERSED_MAX = 0.30
DIVERGE_MAX = 0.60
RATIO_BAND = (0.1, 10.0)


def parity_stats(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    """两列同一事实的对照三数(纯函数):n · 同号率 · |A/B| 中位比(B=0 的对不进比值)."""
    clean = [(float(a), float(b)) for a, b in pairs if a is not None and b is not None]
    n = len(clean)
    nz = [(a, b) for a, b in clean if a != 0 and b != 0]
    same = sum(1 for a, b in nz if (a > 0) == (b > 0))
    ratios = [abs(a / b) for a, b in nz]
    return {
        "n": n,
        "same_sign": (same / len(nz)) if nz else None,
        "ratio_median": statistics.median(ratios) if ratios else None,
    }


def parity_verdict(st: dict[str, Any], *, direction_only: bool = False) -> str:
    """`direction_only`:两源本就是两套口径(量级不可比 · 如 S0 主动大单 vs 主力净额)⇒ 不判单位差."""
    if st["n"] < MIN_N or st["same_sign"] is None:
        return "thin"
    if st["same_sign"] <= REVERSED_MAX:
        return "reversed"
    rm = st.get("ratio_median")
    if not direction_only and rm is not None and not (RATIO_BAND[0] <= rm <= RATIO_BAND[1]):
        return "unit_gap"
    if st["same_sign"] < DIVERGE_MAX:
        return "diverge"
    return "ok"


_MARK = {
    "reversed": "🔴 疑似反号",
    "unit_gap": "🔴 疑似单位差",
    "diverge": "⚠️ 分歧大",
    "thin": "· 样本薄",
    "ok": "✅",
}


def _rows(conn: Any, sql: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    return [
        tuple(r.values()) if isinstance(r, dict) else tuple(r)
        for r in conn.execute(sql, params).fetchall()
    ]


#: 🔴 iFinD 个股资金流表读法走共享条件 `FLOW_READ_VENDORS_SQL`(iFinD + 断供日东财补位行 · DEC-254 守卫);
#:    但**两源对照里东财补位行就是第二源本身**(两边同一个数 ⇒ 同号 100% · 假绿)⇒ 带出 vendor 列,`collect` 里剔掉并计数。
_IFIND_FLOW = (
    "(SELECT code, trade_date, main_net_inflow, source_vendor AS vendor "
    f"FROM ifind_individual_capital_flow_daily WHERE trade_date = %s AND {FLOW_READ_VENDORS_SQL})"
)
#: 🔴 D.12 H3:A 源原为 `intraday_readings_5min.big_net_day` —— 写方口径是问财 dde大单净额 = 特大 + 大(与 `main_net_inflow`
#:    同口径 · 中位比 ≈0.96~0.99)⇒ 那是「自己对自己」。现换真正的第二套口径:S0 当日最后一轮的**主动大单**
#:    `lb − ls`(ths_rq activeBuyLargeAmt − activeSellLargeAmt · iFinD 固定分档 · 亿)× 1e8 归一到元,对 iFinD 主力净额(元)。
#:    两套口径本就可能反号(`#917`),这一对的价值就是把「反号有多常见」每天印出来。
_SQL_BIG = f"""
WITH s AS (
  SELECT analysis_layer->'codes' AS c FROM intraday_analysis
  WHERE task_id = 's0_readings_5min' AND date = %s ORDER BY id DESC LIMIT 1),
x AS (
  SELECT e.k AS code, ((e.v->>'lb')::numeric - (e.v->>'ls')::numeric) * 100000000 AS a
  FROM s, jsonb_each(s.c) AS e(k, v) WHERE e.v ? 'lb' AND e.v ? 'ls')
SELECT x.a AS a, f.main_net_inflow AS b, f.vendor AS vendor FROM x
JOIN {_IFIND_FLOW} f ON f.code = x.code
WHERE f.main_net_inflow IS NOT NULL
"""
_SQL_MAIN = f"""
SELECT i.main_net_inflow AS a, d.main_net_inflow AS b, i.vendor AS vendor FROM {_IFIND_FLOW} i
JOIN capital_flow_dc_daily d ON d.code = i.code AND d.trade_date = i.trade_date
WHERE i.main_net_inflow IS NOT NULL AND d.main_net_inflow IS NOT NULL
"""
#: 大盘:断供日 iFinD 表里的东财合成行(`dc_sum`)= 第二源本身 ⇒ 只比 iFinD 原生行
_SQL_MKT = """
SELECT i.net_amount_yi AS a, d.net_amount_yi AS b, i.source_vendor AS vendor FROM market_capital_flow_daily i
JOIN market_flow_dc_daily d ON d.trade_date = i.trade_date
WHERE i.trade_date > %s AND i.trade_date <= %s AND i.net_amount_yi IS NOT NULL AND d.net_amount_yi IS NOT NULL
  AND i.source_vendor = 'ifind'
"""

#: 两套口径、只比方向的对(量级比照印 · 不判单位差)· D.12 H3 起单位已归一(元)⇒ 空集,单位核恢复
DIRECTION_ONLY: frozenset[str] = frozenset()

_SQL_COMMITTEE = """
WITH last AS (
  SELECT DISTINCT ON (code) code, committee_native, total_bid_vol, total_ask_vol FROM intraday_readings_5min
  WHERE trade_date = %s AND committee_native IS NOT NULL ORDER BY code, ts DESC)
SELECT committee_native AS a,
       (total_bid_vol - total_ask_vol) / NULLIF(total_bid_vol + total_ask_vol, 0) * 100 AS b
FROM last WHERE total_bid_vol IS NOT NULL AND total_ask_vol IS NOT NULL
"""

PAIRS: tuple[tuple[str, str], ...] = (
    ("committee", "委比:iFinD 原生 vs 全量委买委卖自算(同一事实 · 反号 = #900 形态)"),
    ("big", "大单:S0 主动大单净额(lb−ls · 元)vs iFinD 主力净额(元 · 两套口径 · 反号常见 = #917)"),
    ("main", "个股主力:iFinD vs 东财(同定义)"),
    ("mkt", "大盘净额:iFinD vs 东财(近 10 日)"),
)


def collect(conn: Any, d: date) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    try:
        has_native = (
            conn.execute(
                "SELECT 1 FROM information_schema.columns WHERE table_name = 'intraday_readings_5min' "
                "AND column_name = 'committee_native'"
            ).fetchone()
            is not None
        )
    except Exception:  # noqa: BLE001
        has_native = False
    if not has_native:
        out["committee"] = {"n": 0, "verdict": "error", "error": "0303 未迁 · 原生委比列未上"}
    for key, sql, params in (
        *((("committee", _SQL_COMMITTEE, (d,)),) if has_native else ()),
        ("big", _SQL_BIG, (d, d)),
        ("main", _SQL_MAIN, (d,)),
        ("mkt", _SQL_MKT, (d - timedelta(days=14), d)),
    ):
        try:
            rows = _rows(conn, sql, params)
            fill = sum(
                1 for r in rows if len(r) > 2 and str(r[2]) in ("dc_fill", "dc_sum", "dc_bj")
            )
            st = parity_stats(
                [
                    (r[0], r[1])
                    for r in rows
                    if not (len(r) > 2 and str(r[2]) in ("dc_fill", "dc_sum", "dc_bj"))
                ]
            )
            st["fill_excluded"] = fill
            st["verdict"] = parity_verdict(st, direction_only=key in DIRECTION_ONLY)
        except Exception as e:  # noqa: BLE001 · 单对失败不毁整段
            logger.warning(f"two_source_parity · {key} 读取失败 · {type(e).__name__}: {e!s:.120}")
            with contextlib.suppress(Exception):
                conn.rollback()
            st = {
                "n": 0,
                "same_sign": None,
                "ratio_median": None,
                "verdict": "error",
                "error": type(e).__name__,
            }
        out[key] = st
    return out


def render(stats: dict[str, dict[str, Any]], d: date) -> list[str]:
    lines = [f"──────────\n【盘中读数两源对照 · {d}】(F-5 · 每对:交集 n · 同号率 · |A/B| 中位比)"]
    for key, label in PAIRS:
        st = stats.get(key) or {}
        if st.get("verdict") == "error":
            lines.append(f"　⚠️ {label}:本对没读成({st.get('error')})")
            continue
        ss = f"{st['same_sign']:.0%}" if st.get("same_sign") is not None else "—"
        rm = f"{st['ratio_median']:.3g}" if st.get("ratio_median") is not None else "—"
        lines.append(
            f"　{_MARK.get(st.get('verdict', ''), '?')} {label}:n {st.get('n', 0)} · 同号 {ss} · 中位比 {rm}"
            + (
                f" · 剔东财补位 {st['fill_excluded']} 行(断供日 · 补位行 = 第二源本身)"
                if st.get("fill_excluded")
                else ""
            )
        )
    lines.append(
        "　· 读法:iFinD 委比的分母是**全量委托**不是十档(2026-10-14 真调两数差 0.0004 个百分点)—— 拿十档量合计去对它会「看起来反号」(#900),那不是错"
    )
    return lines


def digest_lines(d: date) -> list[str]:
    from src.db.pool import db_session

    with db_session() as conn:
        return render(collect(conn, d), d)


__all__ = ["PAIRS", "collect", "digest_lines", "parity_stats", "parity_verdict", "render"]
