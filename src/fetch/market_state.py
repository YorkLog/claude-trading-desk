"""市场两层状态 `market_state_daily`(整链 1.3 · DEC-331 · 2026-11-09 · 0-LLM)+ 当晚结算(整链 1.6)+ 研判场同意 / 反驳写口本体.

## 它答什么、不答什么

**答「这一段(周 / 月级)是谁的钱在主导」**,两层并排:指数层(价值减成长 · 科技相对沪深300 · 宽基 ETF 申赎 = 国家队代理)
与短线层(成交额 1 年分位与 20/60 · 中证2000 相对沪深300 · 涨停池市值中位 / 自身 120 日均 · 情绪五相 · 昨停溢价)。
🔴 **说的是这一段,不是明天**:标签不择时(`market_panorama` 16 个读数对后 20 日大盘无一稳定)、不碰仓位(仓位只归环境档)、
不碰买不买,也不定盘中盯谁(盯盘面由当下最强的线定 · `watch_surface.load_surface`)—— 它是背景(规则 `state.two_layer`)。
🪦 DEC-338 起不再产冒头预案名额(`emergent_slots`)与盘中计划外线盯盘宽度(`watch_breadth`):两列停算停写(迁移 0343 放开非空 · 历史值不动)。

## 判据(机器标签 · 按顺序 · 第一个成立的即是)

| 标签 | 判据 |
|---|---|
| `ice` 冰点 | 那天环境档收盘快闸命中(`env_gear_daily.quick_gate_close` · 与 `env_gear.evaluate` 同一个函数) |
| `repair` 修复 | 前 `REPAIR_LOOKBACK_TD` 个交易日内有冰点 ∧ 今天不是冰点 ∧ 昨停溢价 > 0 |
| `inst_herd` 机构抱团 | 科技−沪深300 20 日 ≥ `INST_TECH_EXCESS_MIN` ∧ 中证2000−沪深300 20 日 ≤ `INST_SMALL_EXCESS_MAX` ∧ 成交额 1 年分位 ≥ `INST_AMOUNT_PCTILE_MIN` |
| `broad_bull` 增量普涨 | 成交额 1 年分位 ≥ `BULL_AMOUNT_PCTILE_MIN` ∧ 成交额 20/60 ≥ `BULL_AMOUNT_RATIO_MIN` |
| `defense` 低位防御 | 国证价值−国证成长 20 日 ≥ `DEF_VALUE_EXCESS_MIN` ∧ 沪深300 20 日 ≤ `DEF_HS300_20D_MAX` |
| `small_shrink` 缩量炒小票 | 成交额 1 年分位 ≤ `SMALL_AMOUNT_PCTILE_MAX` ∧(中证2000−沪深300 20 日 ≥ `SMALL_SMALLCAP_EXCESS_MIN` ∨ 涨停池市值中位 ≤ 自身 120 日均 × `SMALL_MV_RATIO_MAX`) |
| `rotation` 存量轮动 | 其余 |

- ① 定义见上表;② 口径:全部是当天收盘已有的读数(`market_panorama_daily` 摘要行 · `benchmark_quotes` 399371 / 399370 · `limit_list_daily` U 票 `total_mv` 中位),
  20 日 / 120 日窗只往回看(point-in-time);成交额 1 年分位缺(2024 H1)按 0.5 处理并写进 `basis`。
- ③ 初值来源:`market-money-regime.md` §3.0 ~ §3.1(2026-11-09 · 688 日按月分布与用户叙事三段一致:2026-04~06 INST 40 天 · 2026-08~09 SMALL 23 天 ·
  2026-10~11 DEF 18 天;2024-07~08 SMALL 24 · 2024-10~11 BULL 33)· 🔴 阈值是看分布拍的,有循环论证风险(笔记 §3.4 原话),上线后看结算
  (状态句同意 / 反驳 × 实际)才知道认得准不准。
- ④ 修正触发:日级连续段中位 2~3 天(笔记 §3.3)⇒ 平滑后的 `smoothed_label` 一周内翻 ≥3 次 ⇒ 复审窗长;研判场连续 5 晚反驳同一标签 ⇒ 复审那条阈值。
- ⑤ 变更日志:`constant_registry`(`market_state.*` · `scripts/register_constant_change.py`)。

## 平滑与生效标签

- `smoothed_label` = 近 `SMOOTH_WINDOW_TD` 个交易日(含当天)机器标签的众数(并列取最近出现的)· `days_in_label` = 平滑标签连续几天没变。
- 生效标签(`slot_label` · 写口回执 `label_used` / 作业回执同名键):当天机器标签 ∈ {冰点, 修复}(日级事件)⇒ 用当天的;否则用平滑标签;
  研判场反驳并给了标签 ⇒ 用研判场的(只落 `ruling`,机器标签原样留在 `ruling.machine`)。
- 🪦 `EMERGENT_SLOTS` / `WATCH_BREADTH` 两张档位表与 `slots_for` 没有调用方,DEC-338 最后一轮清扫连登记表原语 / 执行点一起删。

## 当晚结算(`settle_previous` · 整链 1.6 · 并进全景席 ③「上一夜主攻结算」的读数 · DEC-313 一处结算)

上一页日研判场写的线判断(`line_leader_ruling.line_view` + `line_view_falsifier`)按今天主线页**字面**求值 → `line_view_settle`;
上一页日的冒头候选按今天名次 → `emergent_candidates_daily.settle`(进前三 = 查准)。只记读数,不改任何阈值(DEC-226)。

⚠️ DEC-331 钦定(2026-11-09 · 用户 19:1x 确认 v2(略))· 重大变更需用户当场拍板
"""

from __future__ import annotations

import json
import statistics
import time as _time
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

LABELS: dict[str, str] = {
    "inst_herd": "机构抱团",
    "broad_bull": "增量普涨",
    "rotation": "存量轮动",
    "small_shrink": "缩量炒小票",
    "defense": "低位防御",
    "ice": "冰点",
    "repair": "修复",
}
# 🪦 冒头预案名额 / 盯盘宽度两张档位表(`EMERGENT_SLOTS` / `WATCH_BREADTH`)DEC-338 最后一轮清扫删(两列停算停写 · 没有调用方)
DAY_EVENT_LABELS = frozenset({"ice", "repair"})

#: 🪦 全盘复盘 12-03 · A4 / M123:两套「冰点」只留环境档那一套 —— 冰点 = 那天环境档收盘快闸命中(`env_gear_daily.quick_gate_close` ·
#:   亏钱信号 ≥3 · 滚动门槛 · `env_gear.evaluate` 同一个函数);原写死值 ICE_LIMIT_DOWN_MIN = 40 / ICE_UP_RATIO_MAX = 0.20 已删
#:   (无读方 · 常数种子同批退役 · DEC-342 批 1 登记回填)
REPAIR_LOOKBACK_TD = 3
INST_TECH_EXCESS_MIN = 0.05
INST_SMALL_EXCESS_MAX = 0.02
INST_AMOUNT_PCTILE_MIN = 0.5
BULL_AMOUNT_PCTILE_MIN = 0.75
BULL_AMOUNT_RATIO_MIN = 1.05
DEF_VALUE_EXCESS_MIN = 0.05
DEF_HS300_20D_MAX = 0.0
SMALL_AMOUNT_PCTILE_MAX = 0.35
SMALL_SMALLCAP_EXCESS_MIN = 0.02
SMALL_MV_RATIO_MAX = 0.85
SMOOTH_WINDOW_TD = 10
MV_MEAN_WINDOW_TD = 120
#: 规则版本串(落 `ruler` · 改任何判据 ⇒ 改这里)
RULER = "market_state v1 · 2026-11-09 · DEC-331 · 判据见 src/fetch/market_state.py 模块头"
#: 研判场写口可写的场次(夜里 · 对话)
RULING_SOURCES = ("mainline_review", "adhoc")
RULING_STANCES = ("agree", "disagree")
_SESSION = ((8, 30), (15, 0))


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def classify(
    r: Mapping[str, Any], *, ice_recent: bool = False, is_ice: bool | None = None
) -> tuple[str, list[str]]:
    """一个交易日的机器标签 + 依据(纯函数 · `r` = 合并后的读数 · 键见 `merge_readings`).

    🔴 全盘复盘 12-03 · A4 / M123:冰点 = `is_ice`(那天环境档收盘快闸命中 · 同日两处判冰点一致)· None = 环境档那天读不到 ⇒ 冰点判不了
    (依据写明 · 不退回写死的「跌停 ≥40 ∧ 上涨 <20%」)。"""
    basis: list[str] = []
    ld, up = _f(r.get("limit_down_n")), _f(r.get("up_ratio"))
    prem = _f(r.get("premium_yesterday"))
    pct = _f(r.get("amount_pctile_1y"))
    if pct is None:
        pct = 0.5
        basis.append("成交额 1 年分位缺 ⇒ 按 0.5")
    ratio = _f(r.get("amount_ratio_20_60"))
    tech = _f(r.get("tech_minus_hs300_20d"))
    small = _f(r.get("zz2000_minus_hs300_20d"))
    value = _f(r.get("value_minus_growth_20d"))
    hs = _f(r.get("hs300_20d"))
    mv_ratio = _f(r.get("limit_pool_mv_vs_120d"))
    if is_ice is True:
        return "ice", basis + [
            "环境档收盘快闸命中(亏钱信号 ≥3 · 滚动门槛 · 与环境档冰点同一口径)"
            + (f" · 跌停 {ld:.0f} · 上涨占比 {up:.0%}" if ld is not None and up is not None else "")
        ]
    if is_ice is None:
        basis.append("环境档那天的收盘快闸读不到 ⇒ 冰点判不了")
    if ice_recent and prem is not None and prem > 0:
        return "repair", basis + [
            f"前 {REPAIR_LOOKBACK_TD} 个交易日内有冰点 ∧ 今天不是 ∧ 昨停溢价 {prem:+.2f} > 0"
        ]
    if (
        tech is not None
        and small is not None
        and tech >= INST_TECH_EXCESS_MIN
        and small <= INST_SMALL_EXCESS_MAX
        and pct >= INST_AMOUNT_PCTILE_MIN
    ):
        return "inst_herd", basis + [
            f"科技−沪深300 20 日 {tech * 100:+.1f}pp ≥ {INST_TECH_EXCESS_MIN * 100:.0f} ∧ 中证2000−沪深300 {small * 100:+.1f}pp ≤ "
            f"{INST_SMALL_EXCESS_MAX * 100:.0f} ∧ 成交额 1 年分位 {pct:.2f}"
        ]
    if ratio is not None and pct >= BULL_AMOUNT_PCTILE_MIN and ratio >= BULL_AMOUNT_RATIO_MIN:
        return "broad_bull", basis + [
            f"成交额 1 年分位 {pct:.2f} ≥ {BULL_AMOUNT_PCTILE_MIN} ∧ 20/60 {ratio:.2f} ≥ {BULL_AMOUNT_RATIO_MIN}"
        ]
    if (
        value is not None
        and hs is not None
        and value >= DEF_VALUE_EXCESS_MIN
        and hs <= DEF_HS300_20D_MAX
    ):
        return "defense", basis + [
            f"国证价值−国证成长 20 日 {value * 100:+.1f}pp ≥ {DEF_VALUE_EXCESS_MIN * 100:.0f} ∧ 沪深300 20 日 {hs * 100:+.1f}% ≤ 0"
        ]
    if pct <= SMALL_AMOUNT_PCTILE_MAX and (
        (small is not None and small >= SMALL_SMALLCAP_EXCESS_MIN)
        or (mv_ratio is not None and mv_ratio <= SMALL_MV_RATIO_MAX)
    ):
        why = []
        if small is not None and small >= SMALL_SMALLCAP_EXCESS_MIN:
            why.append(
                f"中证2000−沪深300 {small * 100:+.1f}pp ≥ {SMALL_SMALLCAP_EXCESS_MIN * 100:.0f}"
            )
        if mv_ratio is not None and mv_ratio <= SMALL_MV_RATIO_MAX:
            why.append(f"涨停池市值中位 = 自身 120 日均 × {mv_ratio:.2f} ≤ {SMALL_MV_RATIO_MAX}")
        return "small_shrink", basis + [
            f"成交额 1 年分位 {pct:.2f} ≤ {SMALL_AMOUNT_PCTILE_MAX} ∧ " + " ∨ ".join(why)
        ]
    return "rotation", basis + ["前六种都不成立 ⇒ 存量轮动"]


def smooth(labels_oldest_first: Sequence[str], window: int = SMOOTH_WINDOW_TD) -> str | None:
    """近 `window` 个(含最后一个)标签的众数 · 并列取最近出现的那个(纯函数)."""
    tail = [x for x in labels_oldest_first[-window:] if x]
    if not tail:
        return None
    cnt = Counter(tail)
    top = max(cnt.values())
    for lab in reversed(tail):
        if cnt[lab] == top:
            return lab
    return tail[-1]


# rule:state.two_layer
def slot_label(machine: str, smoothed: str | None, ruled: str | None = None) -> str:
    """当下生效的标签(纯函数):研判场反驳给的 > 当天冰点 / 修复 > 平滑 > 当天 · 只进回执 `label_used`(DEC-338 起不再拿它算名额)."""
    if ruled in LABELS:
        return str(ruled)
    if machine in DAY_EVENT_LABELS:
        return machine
    return smoothed or machine


def label_text(label: str | None) -> str:
    if not label:
        return "—"
    t = LABELS.get(label, label)
    return f"{t}(状态标签 · 不是五相)" if label in DAY_EVENT_LABELS else t


# ── 读库 ────────────────────────────────────────────────────────────────

_SQL_PANORAMA = """
SELECT DISTINCT ON (date) date, data_layer->'readings' AS r FROM intraday_analysis
WHERE task_id = 'market_panorama_daily' AND date <= %(d)s AND date >= %(start)s
ORDER BY date, id DESC
"""
_SQL_BENCH = """
SELECT code, trade_date, close::float8 AS close FROM benchmark_quotes
WHERE code IN ('399371', '399370') AND trade_date <= %(d)s AND trade_date >= %(start)s ORDER BY trade_date
"""
_SQL_MV = """
SELECT trade_date, percentile_cont(0.5) WITHIN GROUP (ORDER BY total_mv) AS mv
FROM limit_list_daily WHERE limit_status = 'U' AND total_mv > 0 AND trade_date <= %(d)s AND trade_date >= %(start)s
GROUP BY trade_date ORDER BY trade_date
"""
_SQL_PHASE = """
SELECT DISTINCT ON (date) date, phase FROM sentiment_phase_daily WHERE date <= %(d)s AND date >= %(start)s
ORDER BY date, computed_at DESC
"""


def _ret(series: list[tuple[Any, float]], i: int, n: int) -> float | None:
    if i - n < 0:
        return None
    a, b = series[i - n][1], series[i][1]
    return (b / a - 1.0) if a else None


def merge_readings(
    panorama: Mapping[Any, Mapping[str, Any]],
    bench: Mapping[str, list[tuple[Any, float]]],
    mv: list[tuple[Any, float]],
    phase: Mapping[Any, str],
) -> dict[Any, dict[str, Any]]:
    """各源按日合成一张读数表(纯函数 · 键 = 交易日)· 只给有全景摘要行的日子."""
    v_idx = {d: i for i, (d, _c) in enumerate(bench.get("399371") or [])}
    g_idx = {d: i for i, (d, _c) in enumerate(bench.get("399370") or [])}
    mv_idx = {d: i for i, (d, _v) in enumerate(mv)}
    out: dict[Any, dict[str, Any]] = {}
    for d, r in sorted(panorama.items()):
        r = r or {}
        vg = None
        if d in v_idx and d in g_idx:
            rv = _ret(bench["399371"], v_idx[d], 20)
            rg = _ret(bench["399370"], g_idx[d], 20)
            vg = (rv - rg) if (rv is not None and rg is not None) else None
        mv_med = mv_ratio = None
        if d in mv_idx:
            i = mv_idx[d]
            mv_med = mv[i][1]
            win = [x[1] for x in mv[max(0, i - MV_MEAN_WINDOW_TD) : i] if x[1]]
            if len(win) >= 20 and mv_med:
                mv_ratio = mv_med / statistics.fmean(win)
        out[d] = {
            "amount_pctile_1y": _f(r.get("成交额1年分位")),
            "amount_ratio_20_60": _f(r.get("成交额20/60")),
            "amount_yi": _f(r.get("成交额_亿")),
            "tech_minus_hs300_20d": _f(r.get("科技−沪深300_20日")),
            "zz2000_minus_hs300_20d": _f(r.get("中证2000−沪深300_20日")),
            "hs300_20d": _f(r.get("沪深300_20日")),
            "value_minus_growth_20d": vg,
            "broad_etf_net_20d_yi": _f(r.get("宽基ETF20日净申购_亿")),
            "margin_20d_chg_pct": _f(r.get("融资余额20日变化%")),
            "limit_up_n": _f(r.get("涨停家数")),
            "limit_down_n": _f(r.get("跌停家数")),
            "up_ratio": _f(r.get("上涨占比")),
            "premium_yesterday": _f(r.get("昨停溢价")),
            "limit_pool_mv_median_yi": (round(mv_med / 1e8, 1) if mv_med else None),
            "limit_pool_mv_vs_120d": (round(mv_ratio, 3) if mv_ratio else None),
            "sentiment_phase": phase.get(d),
        }
    return out


def label_series(
    merged: Mapping[Any, Mapping[str, Any]], ice_by_day: Mapping[Any, bool] | None = None
) -> list[tuple[Any, str, list[str]]]:
    """按日 → (日, 标签, 依据)· 修复看前几天有没有冰点(纯函数)· `ice_by_day` = 环境档每天收盘快闸命中没有(A4 · 缺的那天 ⇒ None)."""
    out: list[tuple[Any, str, list[str]]] = []
    for d in sorted(merged):
        recent = [lab for _d, lab, _b in out[-REPAIR_LOOKBACK_TD:]]
        ice = (ice_by_day or {}).get(d)
        lab, basis = classify(merged[d], ice_recent="ice" in recent, is_ice=ice)
        out.append((d, lab, basis))
    return out


_SQL_ICE_DAYS = """
SELECT DISTINCT ON (as_of_date) as_of_date, quick_gate_close FROM env_gear_daily
 WHERE as_of_date >= %(start)s AND as_of_date <= %(d)s
 ORDER BY as_of_date, computed_at DESC
"""


# rule:state.two_layer
def compute_state(conn: Any, d: date) -> dict[str, Any] | None:
    """数据日 `d` 的一行(不写库)· 全景摘要行缺 ⇒ None."""
    start = d - timedelta(days=420)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PANORAMA, {"d": d, "start": d - timedelta(days=200)})
        pano = {r["date"]: (r["r"] or {}) for r in cur.fetchall()}
        if d not in pano:
            return None
        cur.execute(_SQL_BENCH, {"d": d, "start": start})
        bench: dict[str, list[tuple[Any, float]]] = {}
        for r in cur.fetchall():
            bench.setdefault(str(r["code"]), []).append((r["trade_date"], float(r["close"] or 0)))
        cur.execute(_SQL_MV, {"d": d, "start": start})
        mv = [(r["trade_date"], float(r["mv"] or 0)) for r in cur.fetchall()]
        cur.execute(_SQL_PHASE, {"d": d, "start": d - timedelta(days=200)})
        phase = {r["date"]: r["phase"] for r in cur.fetchall()}
        cur.execute(_SQL_ICE_DAYS, {"d": d, "start": d - timedelta(days=200)})
        ice_by_day = {
            r["as_of_date"]: bool(r["quick_gate_close"])
            for r in cur.fetchall()
            if r.get("quick_gate_close") is not None
        }
    merged = merge_readings(pano, bench, mv, phase)
    series = label_series(merged, ice_by_day)
    labs = [lab for _d, lab, _b in series]
    smoothed_series = [smooth(labs[: i + 1]) for i in range(len(labs))]
    machine, basis = series[-1][1], series[-1][2]
    sm = smoothed_series[-1]
    days_in = 0
    for s in reversed(smoothed_series):
        if s == sm:
            days_in += 1
        else:
            break
    r = merged[d]
    index_layer = {
        k: r.get(k)
        for k in (
            "value_minus_growth_20d",
            "tech_minus_hs300_20d",
            "hs300_20d",
            "broad_etf_net_20d_yi",
            "margin_20d_chg_pct",
        )
    }
    short_layer = {
        k: r.get(k)
        for k in (
            "amount_pctile_1y",
            "amount_ratio_20_60",
            "amount_yi",
            "zz2000_minus_hs300_20d",
            "limit_pool_mv_median_yi",
            "limit_pool_mv_vs_120d",
            "sentiment_phase",
            "premium_yesterday",
            "limit_up_n",
            "limit_down_n",
            "up_ratio",
        )
    }
    recent = [{"date": str(x[0]), "label": x[1]} for x in series[-SMOOTH_WINDOW_TD:]]
    return {
        "trade_date": d,
        "index_layer": index_layer,
        "short_layer": short_layer,
        "machine_label": machine,
        "smoothed_label": sm,
        "days_in_label": days_in,
        "basis": basis
        + [f"近 {len(recent)} 日机器标签:" + " ".join(LABELS[x["label"]] for x in recent)],
        "recent": recent,
    }


#: 🪦 `emergent_slots` / `watch_breadth` 两列 DEC-338 起不写(迁移 0343 放开非空):新行留 NULL,重跑不碰旧行的历史值
_SQL_UPSERT = """
INSERT INTO market_state_daily (trade_date, index_layer, short_layer, machine_label, smoothed_label, days_in_label,
    ruler, basis, updated_at)
VALUES (%(d)s, %(il)s, %(sl)s, %(ml)s, %(sm)s, %(di)s, %(ru)s, %(ba)s, now())
ON CONFLICT (trade_date) DO UPDATE SET index_layer = EXCLUDED.index_layer, short_layer = EXCLUDED.short_layer,
    machine_label = EXCLUDED.machine_label, smoothed_label = EXCLUDED.smoothed_label, days_in_label = EXCLUDED.days_in_label,
    ruler = EXCLUDED.ruler, basis = EXCLUDED.basis, updated_at = now()
"""


def write_state(conn: Any, st: Mapping[str, Any]) -> dict[str, Any]:
    """写一行(重跑不清研判场的 ruling)· 返 {label_used: 当下生效的标签(反驳过的按研判场标签)}."""
    d = st["trade_date"]
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT ruling FROM market_state_daily WHERE trade_date = %s", (d,))
        prev = cur.fetchone() or {}
    ruling = prev.get("ruling") if isinstance(prev.get("ruling"), dict) else None
    ruled = (ruling or {}).get("label") if (ruling or {}).get("stance") == "disagree" else None
    lab = slot_label(str(st["machine_label"]), st.get("smoothed_label"), ruled)
    conn.execute(
        _SQL_UPSERT,
        {
            "d": d,
            "il": json.dumps(st.get("index_layer") or {}, ensure_ascii=False, default=str),
            "sl": json.dumps(st.get("short_layer") or {}, ensure_ascii=False, default=str),
            "ml": st["machine_label"],
            "sm": st.get("smoothed_label"),
            "di": st.get("days_in_label"),
            "ru": RULER,
            "ba": json.dumps(st.get("basis") or [], ensure_ascii=False),
        },
    )
    return {"label_used": lab}


def latest_state(cur: Any, d: date) -> dict[str, Any] | None:
    """≤ d 最近一行(dict_row 游标 · 表缺 / 读失败抛给调用方)."""
    cur.execute(
        "SELECT * FROM market_state_daily WHERE trade_date <= %s ORDER BY trade_date DESC LIMIT 1",
        (d,),
    )
    r = cur.fetchone()
    return dict(r) if r else None


# ── 结算(整链 1.6)──────────────────────────────────────────────────────

LINE_VIEW_METRICS = ("n_up", "rank", "max_board")
LINE_VIEW_OPS = ("<", "<=", ">", ">=")
#: 次日不在主线页时各读数取的值(rank 当它排在页外 = 99)
OFF_PAGE_VALUES = {"n_up": 0, "rank": 99, "max_board": 0}


def eval_falsifier(fz: Mapping[str, Any], nxt: Mapping[str, Any] | None) -> tuple[bool | None, Any]:
    """线判断证伪按次日主线页**字面**求值(纯函数)· 返 (是否触发, 读到的值)· 形状不对 ⇒ (None, None)."""
    m, op, v = str(fz.get("metric") or ""), str(fz.get("op") or ""), _f(fz.get("value"))
    if m not in LINE_VIEW_METRICS or op not in LINE_VIEW_OPS or v is None:
        return None, None
    got = (
        OFF_PAGE_VALUES[m]
        if not nxt
        else (nxt.get(m) if nxt.get(m) is not None else OFF_PAGE_VALUES[m])
    )
    x = _f(got)
    if x is None:
        return None, got
    hit = {"<": x < v, "<=": x <= v, ">": x > v, ">=": x >= v}[op]
    return hit, got


#: 主线页终值班起跑时刻(`market_mainline_daily_final` 20:02 · 20:00 情绪 verified 槽之后)· 页日当天早于此刻建的页 = 16:20 首班
#: 🔴 2026-11-11 同分钟依赖审计:本 job 20:04 只比终值班晚 120 s,而结算一次写定不重算 ⇒ 终值页没落时按 16:20 首班页结算、
#:    之后永不改(读到旧的不报错 · 铁律 43.1)⇒ 结算只认终值页(页日 20:00 后建的,或后面已有新一天的页 = 不会再被终值班重写)
FINAL_PAGE_FROM = time(20, 0)
#: 结算前等终值页落库的上限(秒)· 终值班实测 12~16 s(11-09 / 11-10 日志)· 20:04 + 90 s 仍早于 20:08 建包
SETTLE_WAIT_S = 90
SETTLE_POLL_S = 10
#: 补结算回看(自然日)· 某晚终值页没落 / 本 job 没跑 ⇒ 之后任一次运行把还空着的页日按它的次一页补上
SETTLE_SWEEP_DAYS = 20


#: 结算 JSON `settled_on` 的两个值:按终值页结算 / 终值班当晚没跑、下一页已出 ⇒ 按现页(非终值)兜底结算
SETTLED_ON_FINAL = "final"
SETTLED_ON_SUPERSEDED = "superseded_page"


def final_page_kind(cur: Any, n: date) -> str | None:
    """页日 `n` 的主线页能不能拿来结算(纯读)· `final` = 建于 `n` 当天 20:00 之后(终值班 / 夜里归属重建);
    `superseded_page` = 不是终值页但回看窗内已有新一天的页(兜终值班整晚没跑:这一页不会再被重写,按现页结算、不让它永远空着);
    None = 还在等终值页.
    """
    cur.execute(
        "SELECT min(created_at) AS c0, "
        "EXISTS (SELECT 1 FROM market_mainline_daily WHERE trade_date > %s AND trade_date <= %s) AS later "
        "FROM market_mainline_daily WHERE trade_date = %s",
        (n, n + timedelta(days=SETTLE_SWEEP_DAYS), n),
    )
    r = dict(cur.fetchone() or {})
    c0 = r.get("c0")
    if c0 is not None:
        tz = now_cn().tzinfo
        if c0.astimezone(tz) >= datetime.combine(n, FINAL_PAGE_FROM, tzinfo=tz):
            return SETTLED_ON_FINAL
    return SETTLED_ON_SUPERSEDED if r.get("later") else None


def final_page_ready(cur: Any, n: date) -> bool:
    """`final_page_kind` 非 None ⇒ 可以结算."""
    return final_page_kind(cur, n) is not None


def wait_final_page(conn: Any, n: date, *, wait_s: float = SETTLE_WAIT_S) -> bool:
    """等页日 `n` 的终值页落库(每 `SETTLE_POLL_S` 秒重读一次 · 每次读都是新快照)· 到上限仍没落 ⇒ False."""
    deadline = _time.monotonic() + wait_s
    while True:
        with conn.cursor(row_factory=dict_row) as cur:
            ok = final_page_ready(cur, n)
        conn.commit()
        if ok or _time.monotonic() >= deadline:
            return ok
        _time.sleep(SETTLE_POLL_S)


def _settle_day(cur: Any, p: date, n: date, settled_on: str = SETTLED_ON_FINAL) -> tuple[int, int]:
    """用页日 `n` 的主线页结算页日 `p` 还空着的线判断与冒头候选 · 返 (线判断条数, 冒头条数)."""
    cur.execute(
        "SELECT cluster_key, rank, n_up, max_board FROM market_mainline_daily WHERE trade_date = %s",
        (n,),
    )
    nxt = {str(r["cluster_key"]): dict(r) for r in cur.fetchall()}
    n_views = n_em = 0
    cur.execute(
        "SELECT id, cluster_key, line_view, line_view_falsifier FROM line_leader_ruling "
        "WHERE trade_date = %s AND line_view IS NOT NULL AND line_view_settle IS NULL",
        (p,),
    )
    for r in cur.fetchall():
        row = nxt.get(str(r["cluster_key"]))
        fz = r["line_view_falsifier"] if isinstance(r["line_view_falsifier"], dict) else {}
        hit, got = eval_falsifier(fz, row)
        cur.execute(
            "UPDATE line_leader_ruling SET line_view_settle = %s WHERE id = %s",
            (
                json.dumps(
                    {
                        "next_day": str(n),
                        "settled_on": settled_on,
                        "next_rank": (row or {}).get("rank"),
                        "next_n_up": (row or {}).get("n_up"),
                        "next_max_board": (row or {}).get("max_board"),
                        "falsified": hit,
                        "read_value": got,
                        "at": now_cn().isoformat(timespec="seconds"),
                    },
                    ensure_ascii=False,
                    default=str,
                ),
                r["id"],
            ),
        )
        n_views += 1
    cur.execute(
        "SELECT line_key FROM emergent_candidates_daily WHERE trade_date = %s AND settle IS NULL",
        (p,),
    )
    for r in cur.fetchall():
        row = nxt.get(str(r["line_key"]))
        rk = (row or {}).get("rank")
        cur.execute(
            "UPDATE emergent_candidates_daily SET settle = %s WHERE trade_date = %s AND line_key = %s",
            (
                json.dumps(
                    {
                        "next_day": str(n),
                        "settled_on": settled_on,
                        "next_rank": rk,
                        "next_n_up": (row or {}).get("n_up"),
                        "top3": bool(rk is not None and int(rk) <= 3),
                    },
                    ensure_ascii=False,
                ),
                p,
                r["line_key"],
            ),
        )
        n_em += 1
    return n_views, n_em


def settle_previous(conn: Any, d: date) -> dict[str, Any]:
    """按次一页日的**终值**主线页结算还空着的线判断与冒头候选(幂等:已结算的不重算).

    结算面 = 回看 `SETTLE_SWEEP_DAYS` 内、早于 `d` 且还有空结算行的页日 p;每个 p 用它的次一页日 n(≤ `d`)结算,
    n 不能结算(`final_page_kind` 为 None)⇒ 这一 p 留空进 `waiting`,下一次运行再补 —— 不按 16:20 首班页写定。
    `settled_day` = 本次结算的最近一个页日(没有可结算的 ⇒ 上一页日 · 与原口径一致)。
    """
    out: dict[str, Any] = {"line_views": 0, "emergent": 0, "settled_days": [], "waiting": []}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS p FROM market_mainline_daily WHERE trade_date < %s", (d,)
        )
        p_last = (cur.fetchone() or {}).get("p")
        if p_last is None:
            return out
        cur.execute(
            "SELECT trade_date AS p FROM line_leader_ruling WHERE trade_date < %s AND trade_date >= %s "
            "AND line_view IS NOT NULL AND line_view_settle IS NULL "
            "UNION SELECT trade_date FROM emergent_candidates_daily WHERE trade_date < %s AND trade_date >= %s "
            "AND settle IS NULL ORDER BY 1",
            (d, d - timedelta(days=SETTLE_SWEEP_DAYS), d, d - timedelta(days=SETTLE_SWEEP_DAYS)),
        )
        pending = [r["p"] for r in cur.fetchall()]
        for p in pending:
            cur.execute(
                "SELECT min(trade_date) AS n FROM market_mainline_daily WHERE trade_date > %s AND trade_date <= %s",
                (p, d),
            )
            n = (cur.fetchone() or {}).get("n")
            if n is None:
                continue
            kind = final_page_kind(cur, n)
            if kind is None:
                out["waiting"].append({"page_day": str(p), "next_day": str(n)})
                continue
            v, e = _settle_day(cur, p, n, kind)
            if kind == SETTLED_ON_SUPERSEDED:
                out.setdefault("superseded", []).append(str(p))
            out["line_views"] += v
            out["emergent"] += e
            out["settled_days"].append(str(p))
    out["settled_day"] = out["settled_days"][-1] if out["settled_days"] else str(p_last)
    return out


def run_market_state(as_of: date | None = None) -> dict[str, Any]:
    """一次落库(幂等)· 全景摘要行缺 ⇒ skip;结算失败不影响状态行(保存点)."""
    d0 = as_of or today_cn()
    with db_session() as conn:
        row = conn.execute(
            "SELECT max(date) AS d FROM intraday_analysis WHERE task_id = 'market_panorama_daily' AND date <= %s",
            (d0,),
        ).fetchone()
        d = (dict(row) if row else {}).get("d")
        if d is None:
            return {"status": "skip", "why": "没有市场全景摘要行"}
        st = compute_state(conn, d)
        if st is None:
            return {"status": "skip", "why": f"{d} 全景摘要行缺"}
        used = write_state(conn, st)
        conn.commit()
        # 结算只认终值页:终值班 20:02 与本 job 20:04 只隔 120 s ⇒ 先等页日 d 的终值页落库(上限 90 s · 没落 ⇒ 该日留空下次补)
        final_ready = wait_final_page(conn, d)
        try:
            with conn.transaction():
                settled = settle_previous(conn, d)
            conn.commit()
            settled["final_page_ready"] = final_ready
        except Exception as e:  # noqa: BLE001 · 结算失败只少一段读数 · 状态行已提交
            settled = {"error": f"{type(e).__name__}: {e!s:.160}"}
            logger.warning(f"market_state · 结算失败 · {settled['error']}")
    return {
        "status": "ok",
        "trade_date": str(d),
        "machine_label": st["machine_label"],
        "smoothed_label": st["smoothed_label"],
        "days_in_label": st["days_in_label"],
        **used,
        "settled": settled,
    }


@scheduled_job(
    trigger="cron",
    operation="market_state",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=20,
    minute=4,
)
def job_market_state() -> dict[str, Any]:
    """交易日 20:04 · 市场两层状态(全景 20:01 后 · 证据包 20:08 前)+ 上一夜线判断 / 冒头候选结算(整链 1.3 / 1.6)."""
    try:
        return run_market_state()
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"market_state · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


# ── 研判场同意 / 反驳(写口本体 · MCP record_market_state_ruling)────────────


def in_session(now: datetime) -> bool:
    (h0, m0), (h1, m1) = _SESSION
    return (h0, m0) <= (now.hour, now.minute) < (h1, m1)


def validate_ruling(
    stance: str, label: str | None, reasons: Any, falsifier: str | None, machine: str
) -> tuple[list[str], str]:
    """研判场状态句的形状核(纯函数)· 不合规抛 ValueError · 返 (理由, 证伪)."""
    from src.db.line_ruling import _SOURCE_TAG_RE  # noqa: PLC2701 · 同一把来源标尺

    if stance not in RULING_STANCES:
        raise ValueError(f"stance 必须 ∈ {RULING_STANCES}(同意 / 反驳机器标签)· 收到 {stance!r}")
    rs = [str(x).strip() for x in (reasons or []) if str(x or "").strip()]
    if not rs:
        raise ValueError("reasons ≥1 条带来源标的读数(同意也要说凭什么 · 五件套:理由同一行带来源)")
    bad = [x for x in rs if not _SOURCE_TAG_RE.search(x)]
    if bad:
        raise ValueError(
            f"每条理由同一行带来源标(〔MCP:…〕〔证据包〕〔走势〕…)· 缺标的:{bad[0][:60]}"
        )
    if stance == "disagree":
        if label not in LABELS:
            raise ValueError(f"反驳必须给你认的标签 label ∈ {sorted(LABELS)}")
        if label == machine:
            raise ValueError(f"反驳给的标签 {label} 就是机器标签 —— 同意就写 stance='agree'")
        if not any(ch.isdigit() for x in rs for ch in x):
            raise ValueError("反驳要带读数(至少一条理由里有数字)")
    fz = str(falsifier or "").strip()
    if len(fz) < 6:
        raise ValueError(
            "falsifier 写一句机器可判的证伪(哪条读数出现就说明这句状态判错了)· 至少 6 字"
        )
    return rs[:6], fz[:300]


def record_ruling(
    *,
    trade_date: date,
    stance: str,
    label: str | None,
    reasons: list[Any],
    falsifier: str,
    note: str | None = None,
    source_task: str = "mainline_review",
    now: datetime | None = None,
) -> dict[str, Any]:
    """研判场对机器状态标签同意 / 反驳 ⇒ 只落 `market_state_daily.ruling`(机器标签原样留在 `ruling.machine`)。

    🪦 DEC-338 起不再按研判场标签改写冒头名额 / 盯盘宽度两列(两列停算停写 · 迁移 0343);状态句只作背景。"""
    if source_task not in RULING_SOURCES:
        raise ValueError(f"source_task 必须 ∈ {RULING_SOURCES}(夜里的研判场 / 对话)")
    if in_session(now or now_cn()):
        raise ValueError("交易时段(08:30 ~ 15:00)不收状态裁定 —— 盘中不改状态句;今晚研判场裁")
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        st = latest_state(cur, today_cn())
        if st is None:
            raise ValueError("market_state_daily 还没有行(20:04 作业没跑)⇒ 没有机器标签可裁")
        if st["trade_date"] != trade_date:
            raise ValueError(
                f"trade_date={trade_date} 不对 —— 只能裁最新一行(数据日 {st['trade_date']})"
            )
        machine = str(st["machine_label"])
        smoothed = st.get("smoothed_label")
        rs, fz = validate_ruling(stance, label, reasons, falsifier, str(smoothed or machine))
        m_lab = slot_label(machine, smoothed)
        ruled = label if stance == "disagree" else None
        lab = slot_label(machine, smoothed, ruled)
        ruling = {
            "stance": stance,
            "label": ruled,
            "reasons": rs,
            "falsifier": fz,
            "note": (str(note).strip()[:300] if note else None),
            "source_task": source_task,
            "at": (now or now_cn()).isoformat(timespec="seconds"),
            "machine": {"machine_label": machine, "smoothed_label": smoothed},
        }
        cur.execute(
            "UPDATE market_state_daily SET ruling = %s, updated_at = now() WHERE trade_date = %s",
            (json.dumps(ruling, ensure_ascii=False), trade_date),
        )
        conn.commit()
    return {
        "trade_date": str(trade_date),
        "stance": stance,
        "machine_label": machine,
        "smoothed_label": smoothed,
        "label_used": lab,
        "effect": (
            f"反驳:研判场认「{LABELS.get(lab, lab)}」(机器认「{LABELS.get(m_lab, m_lab)}」· 原样留在 ruling.machine)"
            if stance == "disagree"
            else f"同意机器标签「{LABELS.get(lab, lab)}」"
        )
        + " · 状态只作背景:不碰仓位与买不买,盘中盯谁也不由它定(DEC-338 起不再产冒头名额与盯盘宽度)",
    }


__all__ = [
    "LABELS",
    "RULER",
    "classify",
    "compute_state",
    "eval_falsifier",
    "job_market_state",
    "label_series",
    "label_text",
    "latest_state",
    "merge_readings",
    "record_ruling",
    "run_market_state",
    "settle_previous",
    "slot_label",
    "smooth",
    "validate_ruling",
    "write_state",
]
