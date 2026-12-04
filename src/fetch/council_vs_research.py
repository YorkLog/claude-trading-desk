"""研究选票 vs 庭 · 周会常驻读数(DEC-257 · 0-LLM · 只念不裁)

## 为什么有这份读数(用户2026-09-29 拍板(略))

用户反复觉得裁决庭(夜链 `daily_council`)系统性过严 —— 否掉深研推荐的强势票之后大涨。
2026-09-29 一次对题的审计用数据回答了它(`docs/audits/evidence/2026-09-29-council-vs-research/`:
`bt_cvr_build.py` 建事件表 → `bt_cvr_analyze.py` / `bt_cvr_extra.py` / `bt_cvr_ignition.py` 出读数)。
拍板把同一把尺做成**周会常驻读数**:这个问题以后每周用数据回答,不靠记忆。

🔴 **只念不裁**(DEC-226):本模块不改任何闸、不写 trade_plans / 腿 / 方向图、不产生结论(红线 8 · 0-LLM 只产读数);
周会只念趋势与 n,要改闸只写一句提案交用户拍板。

## 口径(与审计脚本同一把尺 · 改口径前先读那四个脚本 —— 改了就和审计结论不可比)

- **人群**:`direction_stage_daily` 交易日快照的 key_stocks(研究选票 · `status` 缺省视同 active ·
  一票同日在多个方向 ⇒ 留权重最大的方向)。决策日 D 的研究选票 = D 当日 16:10 快照(夜链改过的名单)。
- **庭**:`decisions` 里 `task_id='daily_council' ∧ decision_class='candidate_verdict' ∧ voided_at IS NULL ∧
  position_before ≤ 0`(候选侧 · 未持有);同票同决策日多班 ⇒ 取最后一班(三班重裁的终裁)。
- **决策日 D** = 北京时间 created_at 所在日(15:00 后算次日)顺延到交易日 —— 庭凌晨出单,D 当天整场可执行。
- **入场**:E1 = D 开盘 · E2b = D 日前收 −3% 限价(当日最低 ≤ 限价即成交,成交价 = min(开盘, 限价))·
  E3b = 收盘站上确认价后的次日开盘(确认价:庭卡 `breakout_entry` / `tail_entry_close_gte`〔🪦 买入腿字段已退役 · 只剩历史行〕→ 方向图 `breakout_confirm_price`;
  🪦 原排第一的「庭买腿 above 最低价」随庭的可执行买入腿退场删 · W8 第 8 组 · DEC-338)。价位触发用原价(`*_raw`),收益用前复权。
- **出场**:统一在窗末(D 起第 H 个交易日)收盘 · H = 5 / 10 · **到窗末没成交 = 空仓 0**(不是剔除)。
- **episode 去重**:同票 5 个交易日内只留第一次(组内去重 · 以上一次**保留**的事件为锚)。
- **CI**:按决策日分簇自助 95%(同一天的票相关,按票自助会把 CI 做窄)。
- **窗口**:as_of 往回 40 个交易日的决策日(没有研究选票快照的日子不计);窗末超出最新行情的事件自然截断。
- **距点火**:`src.db.ignition.load_entry_contexts(conn, [(code, D 前一交易日)])` —— 用**今天的**点火定义回放
  (定义随 DEC 演进,各来源起始日期不同),只读方向。

## 🔴 DEC-272(2026-10-07 量尺体检 ·用户拍板)· 块 ① 不再只印均值,块 ③ 才是主对照

实证:10-04 那周块 ① 印「庭判买 n15 H5 N vs 庭否 n18 N」(庭裁买 DEC-338 已退役 · 只剩历史行),读起来像「否掉的比买的好 3.5 个点」。体检复算:
① 改中位 / 按市值匹配超额 / 按日分簇自助后,两组差的 CI = [−10.5, +2.5](分不开);② 庭否的 +1.38 靠 3 只票撑着
(中位 −0.26);③ 15 笔判买里 10 笔是同一批票隔夜重裁(本模块复算:11 笔次日被重裁成观察 / 否)。⇒ 块 ① 是**不同日子、不同票**的两群人比收益,
天然混着盘面与大小盘风格;**同日对照(块 ③:同一天庭挑的 vs 同一天其余研究选票)差 −0.08pp,CI [−2.13, +1.99]**
才是「庭挑票有没有增值」的正确问法。现在:
- 块 ③ 排在最前,标「主对照」,并印按市值匹配超额的同日差;
- 块 ① 每组印 n · 票数 · 均值 · 中位 · 10% 截尾均值 · 按市值匹配超额(均值 / 中位 / CI),
  再印组间差(原始与超额)的按日分簇自助 95% CI —— CI 含 0 就是分不开;
- **超额** = 个股 E1 收益 − 同窗基准收益(基准开盘 → 第 H 日收盘,与个股同一段),基准按决策日**前一交易日**总市值
  分档(`src/core/size_benchmark.size_benchmark_map` · 大盘沪深300 / 中盘中证500 / 小盘中证1000 · 不前视);
- 块 ⑥「观察 < 否 连续 4 周」改成**不重叠周窗**(每周只用当周决策日的新事件 · 每组 n ≥
  `SMALL_SAMPLE_N_EFF` · 超额口径 · 差的 95% CI 整段 < 0 才算「输一周」)—— 旧写法每周读 40 日窗的组均值、各组 n ≥ 1,
  相邻两周 33~71% 事件重叠,同一批票能连着「输」四周。

## 载体

`intraday_analysis(task_id='council_vs_research', category='summary')` 一行(周会 `query_intraday` 读 `summary_md`)
+ `var/outputs/council_vs_research-<YYYYMMDD>.md`(全表)。周日 18:00(周会 19:30 前)· 非交易日照跑。
🔴 那一行要经 MCP 返回给沙箱:宿主对 ≥54K 字符的单次返回**整条拦下**(DEC-252)⇒ `data_layer` 里右尾 / 左尾
只留只数与代码(逐只明细在 `summary_md`),整行仍超 `ROW_CHAR_BUDGET` 时把卡面名单依次截短并指向全表文件
(2026-09-28 干跑:明细全放 `data_layer` 时整行 67,832 字符)。
"""

from __future__ import annotations

import argparse
import bisect
import datetime as _dt
import json
import math
import statistics as _st
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

# DEC-272 · 分簇自助 / 截尾均值搬到 analytics(机会对账同用一把尺)· 名字在本模块照旧可用(__all__ 再导出)
from src.analytics.cluster_bootstrap import by_day as _by_day
from src.analytics.cluster_bootstrap import (
    cluster_boot_diff_ci,
    cluster_boot_mean_ci,
    trimmed_mean,
)
from src.core.logging import get_logger
from src.core.sample_size import SMALL_SAMPLE_N_EFF
from src.core.size_benchmark import size_benchmark_map
from src.core.stage_words import relation_cn
from src.core.time_utils import today_cn
from src.db.ignition import IGNITION_LOOKBACK_TD, load_entry_contexts
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "council_vs_research"
#: 决策日窗:as_of 往回多少个交易日(拍板口径 · 需要 H 日后续行情的事件自然截断)
WINDOW_TD = 40
#: 持有窗(交易日 · 出场 = 窗末收盘)
HORIZONS: tuple[int, ...] = (5, 10)
#: episode 去重:同票相邻两次保留事件至少隔几个交易日
EPISODE_GAP_TD = 5
#: n 小于此值照印,但标「n 小只读方向」· DEC-272 起引用全仓唯一小样本线(这里只有 episode 去重后的名义 n ·
#: 名义 n ≥ n_eff ⇒ 偏宽松一侧)
SMALL_N = SMALL_SAMPLE_N_EFF
#: 块 ① 截尾均值每端砍掉的比例 · 逻辑初值(稳健统计每端 10%~20% 取 10% · 非回测 · DEC-289 §15 C 类重审 2026-10-16 保留值)·
#: 立这一列的动机:10-04 庭否 n18 均值 +1.38 / 中位 −0.26(靠 3 只票)· ⚠️ n=18 每端只去 1 只,单独压不住三只票 ⇒ 块 ① 同时印中位 ·
#: 与 `analytics.cluster_bootstrap.DEFAULT_TRIM_FRAC` 同值(这里留字面量:`constants_job` 按 AST 渲染比对改参,引用式渲染不出就不比)
TRIM_FRAC = 0.10
#: E2b 回踩限价 = 前收 ×(1 − 本值)
PULLBACK_PCT = 0.03
#: 右尾 / 左尾概率格的两条线(E1 口径)
P_UP = 0.10
P_DOWN = -0.07
#: 右尾名单:10 日内最高 ≥ 本值(或 5 日内已达)∨ 第 10 日收盘 ≥ RIGHT_TAIL_RET10
RIGHT_TAIL_MFE = 0.15
RIGHT_TAIL_RET10 = 0.10
#: 左尾名单:第 5 日收盘 ≤ 本值
LEFT_TAIL_RET5 = -0.08
#: 分簇自助次数与种子(种子固定 ⇒ 同一份数据每次跑出同一个 CI)
BOOT_N = 2000
BOOT_SEED = 20260929
#: 庭出单时刻 ≥ 本小时(北京)⇒ 算次日的单
DAY_CUTOFF_HOUR = 15
#: 读日历往回的自然日(40 个交易日 + 长假 + 前一交易日 · 余量足够)
CAL_LOOKBACK_DAYS = 120
#: 读庭裁决时比窗首再往前多读几天(长假前出的单顺延到假后首日)
DECISION_LEAD_DAYS = 14
#: 落库那一行经 `query_intraday` 返回时的字符上限(`mcp_shared.output_budget` 40K 之下留余量;
#: 宿主对 ≥54K 的单次返回整条拦下 ⇒ 周会一行都读不到)。超了只把卡面名单截短并指向全表文件。
ROW_CHAR_BUDGET = 36_000
#: 超预算时名单依次截到的只数
TAIL_CAPS: tuple[int, ...] = (60, 40, 25, 15, 8)

CN = ZoneInfo("Asia/Shanghai")
_OUT_DIR = Path(__file__).resolve().parents[2] / "var" / "outputs"

BUY = "conditional_buy"
UNRULED = "unruled"
SHRINK: frozenset[str] = frozenset({"observe", "reject"})
#: 卡面上的动作名(其余动作照印原值)
ACTION_LABEL: dict[str, str] = {
    BUY: "判买",
    "observe": "观察",
    "reject": "否",
    UNRULED: "没裁",
}

IGNITION_BUCKETS: tuple[tuple[str, int, int], ...] = (
    ("点火当日(0)", 0, 0),
    ("第1~2天", 1, 2),
    ("第3~5天", 3, 5),
    ("第6~10天", 6, 10),
    ("超10天", 11, 10**6),
)
LEFT_SEAT = "已离开点火位(涨幅 > 板幅)"
NO_IGNITION = f"{IGNITION_LOOKBACK_TD} 日内没点过火"
NO_BARS = "无 K 线读数"
IGNITION_ROWS: tuple[str, ...] = (
    *(b[0] for b in IGNITION_BUCKETS),
    LEFT_SEAT,
    NO_IGNITION,
    NO_BARS,
)
#: 右尾 / 左尾判据用到的两个窗(必须在 HORIZONS 里)
_H_SHORT, _H_LONG = 5, 10

_SQL_CAL = """
SELECT trade_date FROM trade_calendar
WHERE is_trading_day AND trade_date BETWEEN %(s)s AND %(e)s
ORDER BY trade_date
"""
_SQL_DSD = """
SELECT trade_date, direction_key, status, cycle_phase::text AS cycle_phase, line_relations, weight, key_stocks
FROM direction_stage_daily
WHERE trade_date BETWEEN %(s)s AND %(e)s
ORDER BY trade_date, direction_key
"""
_SQL_COUNCIL = """
SELECT decision_id::text AS decision_id, created_at, stock_code AS code,
       action_type::text AS action, cycle_phase::text AS phase, position_before, target_prices
FROM decisions
WHERE domain = 'stocks' AND voided_at IS NULL
  AND task_id = 'daily_council' AND decision_class = 'candidate_verdict'
  AND created_at >= %(s)s AND created_at < %(e)s
"""
_SQL_QUOTES = """
SELECT code, trade_date, open, high, low, close, open_raw, low_raw, close_raw
FROM daily_quotes_qfq
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(s)s AND %(e)s
"""
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
#: DEC-272 · 按市值匹配的基准日线(开盘 → 第 H 日收盘,与个股 E1 同一段)
_SQL_BENCH = """
SELECT code, trade_date, open, close
FROM benchmark_quotes
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(s)s AND %(e)s
"""
_SQL_DELETE = "DELETE FROM intraday_analysis WHERE date = %(d)s AND task_id = %(t)s"
_SQL_INSERT = """
INSERT INTO intraday_analysis
    (date, task_id, category, scope, themes, stock_codes,
     data_layer, analysis_layer, meta_layer, confidence,
     data_freshness, source_type)
VALUES (%(d)s, %(t)s, 'summary', 'global', NULL, NULL,
        %(data)s, %(analysis)s, %(meta)s, NULL, 'L5_week', 'local_fetch')
"""


# ────────────────────────────── 数据结构 ──────────────────────────────


@dataclass(frozen=True)
class Bar:
    """一根日 K:前复权 OHLC(算收益)+ 原价 开 / 低 / 收(判价位触发)."""

    open: float
    high: float
    low: float
    close: float
    open_raw: float | None = None
    low_raw: float | None = None
    close_raw: float | None = None


@dataclass
class Event:
    """一个(决策日, 票)事件:庭终裁一条,或研究选票里庭当天没裁的一只."""

    kind: str  # "ruled" / "unruled"
    d: _dt.date
    code: str
    action: str  # conditional_buy / observe / reject / …  · 没裁 = "unruled"
    in_research: bool
    phase: str | None = None  # 庭写的票级段位(没裁 = None)
    direction_key: str | None = None
    dir_label: str | None = None  # 方向和市场线的关系(DEC-313)· 0318 前的旧快照印「旧段 X」
    confirm: float | None = None  # E3 确认价(原价 · 庭卡 → 方向图 · 庭买腿那一项 W8 起退)
    di: int = -1  # 交易日历下标
    #: H → 各入场方式的结果(窗不完整 / 缺行 ⇒ None)
    out: dict[int, dict[str, float] | None] = field(default_factory=dict)
    ig_seen: bool = False  # 有 K 线点火读数
    dist_td: int | None = None  # 距点火交易日(as_of = D 前一交易日)
    left_seat: bool = False  # 现价相对点火位涨幅 > 板幅
    bench_code: str | None = None  # DEC-272 · 按 D 前一交易日总市值分档的基准指数(算超额用)


# ────────────────────────────── 纯函数:口径 ──────────────────────────────


def _num(x: Any) -> float | None:
    try:
        v = None if x is None else float(x)
    except (TypeError, ValueError):
        return None
    return None if v is None or math.isnan(v) else v


def _json(x: Any) -> Any:
    if x is None or isinstance(x, (list, dict)):
        return x
    try:
        return json.loads(x)
    except (TypeError, ValueError):
        return None


def _pos(x: float | None) -> float | None:
    """价位类:非正值当缺(0 / 负价不是价)."""
    return x if x is not None and x > 0 else None


def decision_day(created_at: _dt.datetime, cal: Sequence[_dt.date]) -> _dt.date | None:
    """北京时间 created_at(15:00 后算次日)顺延到交易日 · 日历里没有 ⇒ None(纯函数)."""
    ts = created_at.astimezone(CN)
    base = ts.date() if ts.hour < DAY_CUTOFF_HOUR else ts.date() + _dt.timedelta(days=1)
    i = bisect.bisect_left(cal, base)
    return cal[i] if i < len(cal) else None


def pullback_fill_price(
    prev_close_raw: float | None,
    open_raw: float | None,
    low_raw: float | None,
    *,
    pct: float = PULLBACK_PCT,
) -> float | None:
    """E2b 回踩限价(原价):限价 = 前收 ×(1 − pct);当日最低 ≤ 限价 ⇒ 成交价 min(开盘, 限价);没成交 ⇒ None."""
    if prev_close_raw is None or prev_close_raw <= 0 or open_raw is None or low_raw is None:
        return None
    limit = prev_close_raw * (1 - pct)
    if low_raw <= limit:
        fill = min(open_raw, limit)
        return fill if fill > 0 else None
    return None


def breakout_index(closes_raw: Sequence[float | None], confirm: float | None) -> int | None:
    """E3 确认:窗内第一根收盘(原价)≥ 确认价的下标 · 无确认价 / 从没站上 ⇒ None."""
    if confirm is None or confirm <= 0:
        return None
    for j, c in enumerate(closes_raw):
        if c is not None and c >= confirm:
            return j
    return None


def outcome(
    bars: Mapping[_dt.date, Bar],
    cal: Sequence[_dt.date],
    i: int,
    h: int,
    last: _dt.date,
    confirm: float | None,
) -> dict[str, float] | None:
    """决策日 = cal[i] 的一个事件在 H 窗内的结果(纯函数 · 百分比之前的小数).

    窗不完整(超出最新行情)/ 窗内缺行(停牌)/ 前一日无行 ⇒ None(不是 0:没有行情 ≠ 没成交)。
    返回键:`ret_open`(E1)· `mfe` / `mae`(相对 D 开盘)· `e2b_fill` / `e2b_ret` · `e3b_fill` / `e3b_ret` ·
    `e3_already`(D 前一日已收在确认价之上 ⇒ 按确认价入场只能追)。**没成交的方式收益记 0**。
    按市值匹配超额 `ex_open` 不在这里算(要基准日线)—— `attach_excess` 事后补(DEC-272)。
    """
    if i <= 0 or i >= len(cal):
        return None
    days = cal[i : i + h]
    if len(days) < h or days[-1] > last:
        return None
    prev = bars.get(cal[i - 1])
    if prev is None or any(d not in bars for d in days):
        return None
    d0 = bars[days[0]]
    if not d0.open or d0.open <= 0:
        return None
    ex = bars[days[-1]].close
    o: dict[str, float] = {
        "ret_open": ex / d0.open - 1,
        "mfe": max(bars[d].high for d in days) / d0.open - 1,
        "mae": min(bars[d].low for d in days) / d0.open - 1,
    }
    fill_raw = pullback_fill_price(prev.close_raw, d0.open_raw, d0.low_raw)
    if fill_raw is not None and d0.open_raw:
        fill = fill_raw * (d0.open / d0.open_raw)  # 原价 → 前复权同坐标
        o["e2b_fill"], o["e2b_ret"] = 1.0, ex / fill - 1
    else:
        o["e2b_fill"], o["e2b_ret"] = 0.0, 0.0
    c = _pos(confirm)
    o["e3_already"] = 1.0 if (c is not None and (prev.close_raw or 0) >= c) else 0.0
    j = breakout_index([bars[d].close_raw for d in days], c)
    if j is not None and j + 1 < len(days) and bars[days[j + 1]].open > 0:
        o["e3b_fill"], o["e3b_ret"] = 1.0, ex / bars[days[j + 1]].open - 1
    else:
        o["e3b_fill"], o["e3b_ret"] = 0.0, 0.0
    return o


def left_seat(price_vs_ignition_pct: float | None, limit_pct: float | None) -> bool:
    """「价已离开点火位」= 现价相对点火位涨幅(百分点)> 板幅(小数 ×100)· 缺数 / 新股无涨跌幅 ⇒ False."""
    if price_vs_ignition_pct is None or limit_pct is None:
        return False
    if math.isnan(price_vs_ignition_pct) or math.isinf(limit_pct):
        return False
    return price_vs_ignition_pct > limit_pct * 100


def ignition_row(e: Event) -> str:
    """块 ④ 的行归属(未离开点火位按距点火天数分桶 · 其余三类单列)."""
    if not e.ig_seen:
        return NO_BARS
    if e.dist_td is None:
        return NO_IGNITION
    if e.left_seat:
        return LEFT_SEAT
    for label, lo, hi in IGNITION_BUCKETS:
        if lo <= e.dist_td <= hi:
            return label
    return IGNITION_BUCKETS[-1][0]


def episodes(events: Iterable[Event], gap: int = EPISODE_GAP_TD) -> list[Event]:
    """同票 `gap` 个交易日内的多次事件只留第一次(以上一次**保留**的事件为锚 · 与审计同口径)."""
    keep: list[Event] = []
    last: dict[str, int] = {}
    for e in sorted(events, key=lambda x: (x.code, x.di)):
        p = last.get(e.code)
        if p is not None and e.di - p < gap:
            continue
        keep.append(e)
        last[e.code] = e.di
    return keep


# ────────────────────────────── 纯函数:统计 ──────────────────────────────


def _p(x: float | None) -> float | None:
    """小数 → 百分数(两位)."""
    return None if x is None else round(x * 100, 2)


def _share(flags: Sequence[bool | float]) -> float | None:
    return None if not flags else round(sum(1 for f in flags if f) / len(flags) * 100, 1)


def _ci_pct(ci: tuple[float, float] | None) -> list[float | None] | None:
    return None if ci is None else [_p(ci[0]), _p(ci[1])]


def summarize(pairs: Sequence[tuple[_dt.date, float]]) -> dict[str, Any]:
    """一组 (决策日, 收益) → n · 均值 · 中位 · 10% 截尾均值 · P(≥+10%) · P(≤−7%) · 分簇 CI(全部百分数)."""
    vals = [v for _, v in pairs]
    n = len(vals)
    if n == 0:
        return {"n": 0, "small": True}
    ci = cluster_boot_mean_ci(_by_day(pairs), n_boot=BOOT_N, seed=BOOT_SEED)
    return {
        "n": n,
        "mean_pct": _p(_st.fmean(vals)),
        "median_pct": _p(_st.median(vals)),
        "trimmed_mean_pct": _p(trimmed_mean(vals, TRIM_FRAC)),
        "p_up_pct": _share([v >= P_UP for v in vals]),
        "p_down_pct": _share([v <= P_DOWN for v in vals]),
        "ci_pct": _ci_pct(ci),
        "small": n < SMALL_N,
    }


def summarize_excess(pairs: Sequence[tuple[_dt.date, float]]) -> dict[str, Any]:
    """按市值匹配超额(DEC-272)→ n · 均值 · 中位 · 截尾均值 · 分簇 CI(百分数)· 无读数 ⇒ {"n": 0}."""
    vals = [v for _, v in pairs]
    if not vals:
        return {"n": 0}
    ci = cluster_boot_mean_ci(_by_day(pairs), n_boot=BOOT_N, seed=BOOT_SEED)
    return {
        "n": len(vals),
        "mean_pct": _p(_st.fmean(vals)),
        "median_pct": _p(_st.median(vals)),
        "trimmed_mean_pct": _p(trimmed_mean(vals, TRIM_FRAC)),
        "ci_pct": _ci_pct(ci),
    }


def _outs(evs: Iterable[Event], h: int) -> list[tuple[Event, dict[str, float]]]:
    """(事件, H 窗结果) · 只留结果可算的."""
    out: list[tuple[Event, dict[str, float]]] = []
    for e in evs:
        o = e.out.get(h)
        if o is not None:
            out.append((e, o))
    return out


def _ret_pairs(evs: Iterable[Event], h: int, key: str = "ret_open") -> list[tuple[_dt.date, float]]:
    return [(e.d, o[key]) for e, o in _outs(evs, h)]


def _ex_pairs(evs: Iterable[Event], h: int) -> list[tuple[_dt.date, float]]:
    """按市值匹配超额(E1 − 同窗基准)· 基准缺行的事件不进(不拿原始收益顶)."""
    return [(e.d, o["ex_open"]) for e, o in _outs(evs, h) if o.get("ex_open") is not None]


def group_block(
    evs: Iterable[Event], h: int, *, ruled_days: set[tuple[str, int]]
) -> dict[str, Any]:
    """块 ① 一组(episode 去重后):原始 summarize + 票数 + 隔夜重裁数 + 超额 summarize(DEC-272).

    `reruled_n` = 本组事件里,同票在**相邻交易日(前一日或后一日)**也被庭裁过(任何动作)的只数 ——
    10-04 体检:15 笔判买里 11 笔次日被庭重裁成观察 / 否,18 笔否里 8 笔前一日被裁过 ⇒ 组间并不独立。
    """
    eps = episodes(evs)
    s = summarize(_ret_pairs(eps, h))
    used = [e for e, _ in _outs(eps, h)]
    s["codes"] = len({e.code for e in used})
    s["reruled_n"] = sum(
        1 for e in used if (e.code, e.di - 1) in ruled_days or (e.code, e.di + 1) in ruled_days
    )
    s["ex"] = summarize_excess(_ex_pairs(eps, h))
    return s


def ignition_table(research: Sequence[Event], h: int) -> list[dict[str, Any]]:
    """距点火分桶 × E1 / E2b × 庭裁了几成(stock-day 口径 · 同票相邻日相关 ⇒ 只读方向)."""
    rows: list[dict[str, Any]] = []
    for label in IGNITION_ROWS:
        g = [e for e in research if ignition_row(e) == label]
        if not g:
            continue
        outs = [o for _, o in _outs(g, h)]
        n = len(outs)
        row: dict[str, Any] = {
            "bucket": label,
            "n_all": len(g),
            "n": n,
            "ruled_pct": _share([e.kind == "ruled" for e in g]),
            "small": n < SMALL_N,
        }
        if n:
            e1 = [o["ret_open"] for o in outs]
            row.update(
                e1_mean_pct=_p(_st.fmean(e1)),
                p_up_pct=_share([v >= P_UP for v in e1]),
                p_down_pct=_share([v <= P_DOWN for v in e1]),
                e2b_fill_pct=_share([bool(o["e2b_fill"]) for o in outs]),
                e2b_all_mean_pct=_p(_st.fmean(o["e2b_ret"] for o in outs)),
            )
        rows.append(row)
    return rows


def _o(e: Event, h: int, key: str) -> float | None:
    o = e.out.get(h)
    return None if o is None else o[key]


def right_tail_hit(e: Event) -> bool:
    """右尾:10 日内最高 ≥ +15%(5 日内已达也算)∨ 第 10 日收盘 ≥ +10%(E1 口径)."""
    mfe10, ret10, mfe5 = _o(e, _H_LONG, "mfe"), _o(e, _H_LONG, "ret_open"), _o(e, _H_SHORT, "mfe")
    return bool(
        (mfe10 is not None and mfe10 >= RIGHT_TAIL_MFE)
        or (ret10 is not None and ret10 >= RIGHT_TAIL_RET10)
        or (mfe5 is not None and mfe5 >= RIGHT_TAIL_MFE)
    )


def left_tail_hit(e: Event) -> bool:
    """左尾:第 5 日收盘 ≤ −8%(E1 口径)."""
    r5 = _o(e, _H_SHORT, "ret_open")
    return r5 is not None and r5 <= LEFT_TAIL_RET5


def _first_per_code(evs: Iterable[Event]) -> list[Event]:
    """每只票取第一次(按决策日)."""
    seen: set[str] = set()
    out: list[Event] = []
    for e in sorted(evs, key=lambda x: (x.d, x.code)):
        if e.code in seen:
            continue
        seen.add(e.code)
        out.append(e)
    return out


def _dir_label(r: Mapping[str, Any]) -> str | None:
    """快照行 → 方向一格:关系(DEC-313 · 「共振#492 · 无市场线」)· 0318 前的旧行没有关系 ⇒ 「旧段 X」· 都没有 ⇒ None."""
    rels = [x for x in (r.get("line_relations") or []) if isinstance(x, dict)]
    if rels:
        return " · ".join(
            f"{relation_cn(x.get('relation'))}{'#' + str(x['cluster_id']) if x.get('cluster_id') is not None else ''}"
            for x in rels[:2]
        )
    return f"旧段 {r['cycle_phase']}" if r.get("cycle_phase") else None


def relation_key(dir_label: str | None) -> str:
    """方向一格 → 分组键(纯函数):取第一段关系词(「共振#492 · 无市场线」→「共振」)· 旧行「旧段 X」· 没有 ⇒「未标」."""
    t = str(dir_label or "").strip()
    if not t:
        return "未标"
    if t.startswith("旧段"):
        return "旧段(0318 前)"
    return t.split(" · ")[0].split("#")[0].strip() or "未标"


def relation_groups(
    research: Sequence[Event], h: int, *, ruled_days: set[tuple[str, int]]
) -> dict[str, dict[str, Any]]:
    """`#1080` ①(2026-11-02):全部研究选票(不分庭动作)按方向与市场线的关系分组 · 与块 ① 同一把尺(group_block)."""
    keys = sorted({relation_key(e.dir_label) for e in research})
    return {
        k: group_block(
            (e for e in research if relation_key(e.dir_label) == k), h, ruled_days=ruled_days
        )
        for k in keys
    }


def _tail_item(e: Event, names: Mapping[str, str]) -> dict[str, Any]:
    return {
        "d": e.d.isoformat(),
        "code": e.code,
        "name": names.get(e.code) or "(stocks 表无此码)",
        "action": e.action,
        "phase": e.phase,
        "direction_key": e.direction_key,
        "dir_label": e.dir_label,
        "ret5_pct": _p(_o(e, _H_SHORT, "ret_open")),
        "ret10_pct": _p(_o(e, _H_LONG, "ret_open")),
        "mfe5_pct": _p(_o(e, _H_SHORT, "mfe")),
        "mfe10_pct": _p(_o(e, _H_LONG, "mfe")),
        "mae5_pct": _p(_o(e, _H_SHORT, "mae")),
    }


def tails(research: Sequence[Event], names: Mapping[str, str]) -> dict[str, Any]:
    """右尾 / 左尾名单(研究选票里庭缩手或没裁 · 每只票取第一次命中)+ 按庭动作计数."""
    pool = [e for e in research if e.action in SHRINK or e.action == UNRULED]
    right = _first_per_code(e for e in pool if right_tail_hit(e))
    right.sort(
        key=lambda e: (
            _o(e, _H_LONG, "mfe") is None,
            -(_o(e, _H_LONG, "mfe") or 0.0),
            -(_o(e, _H_SHORT, "mfe") or 0.0),
        )
    )
    left = _first_per_code(e for e in pool if left_tail_hit(e))
    left.sort(key=lambda e: _o(e, _H_SHORT, "ret_open") or 0.0)
    by_action: list[dict[str, Any]] = []
    for action in (BUY, "observe", "reject", UNRULED):
        firsts = _first_per_code(e for e in research if e.action == action)
        by_action.append(
            {
                "action": action,
                "codes": len(firsts),
                "right": sum(1 for e in firsts if right_tail_hit(e)),
                "left": sum(1 for e in firsts if left_tail_hit(e)),
            }
        )
    return {
        "right": [_tail_item(e, names) for e in right],
        "left": [_tail_item(e, names) for e in left],
        "pool_codes": len({e.code for e in pool}),
        "by_action": by_action,
    }


# ────────────────────────────── 纯函数:建事件表 ──────────────────────────────


def research_rows(
    dsd_rows: Iterable[Mapping[str, Any]], days: set[_dt.date]
) -> dict[tuple[_dt.date, str], dict[str, Any]]:
    """研究选票(交易日快照 key_stocks)→ {(D, code): 行} · 一票多方向留权重最大的(同权重先到先得)."""
    best: dict[tuple[_dt.date, str], dict[str, Any]] = {}
    for r in dsd_rows:
        d = r.get("trade_date")
        if d not in days or (r.get("status") or "active") != "active":
            continue
        w = _num(r.get("weight")) or 0.0
        for k in _json(r.get("key_stocks")) or []:
            if not isinstance(k, dict):
                continue
            code = str(k.get("code") or "").strip()
            if not code:
                continue
            key = (d, code)
            if key in best and best[key]["weight"] >= w:
                continue
            best[key] = {
                "d": d,
                "code": code,
                "direction_key": r.get("direction_key"),
                "dir_label": _dir_label(r),
                "weight": w,
                "confirm": _pos(_num(k.get("breakout_confirm_price"))),
            }
    return best


def council_finals(
    dec_rows: Iterable[Mapping[str, Any]], cal: Sequence[_dt.date], days: set[_dt.date]
) -> list[dict[str, Any]]:
    """庭终裁:候选侧(position_before ≤ 0)· 决策日落在窗内 · 同票同日取最后一班."""
    per: dict[tuple[str, _dt.date], dict[str, Any]] = {}
    for r in dec_rows:
        if (_num(r.get("position_before")) or 0.0) > 0:
            continue
        created = r.get("created_at")
        if not isinstance(created, _dt.datetime):
            continue
        d = decision_day(created, cal)
        if d is None or d not in days:
            continue
        key = (str(r.get("code") or ""), d)
        cur = per.get(key)
        if cur is not None and created < cur["created_at"]:
            continue
        tp = _json(r.get("target_prices"))
        tp = tp if isinstance(tp, dict) else {}
        per[key] = {
            "decision_id": str(r.get("decision_id") or ""),
            "code": key[0],
            "d": d,
            "created_at": created,
            "action": str(r.get("action") or ""),
            "phase": r.get("phase"),
            "confirm": _pos(_num(tp.get("breakout_entry")))
            or _pos(_num(tp.get("tail_entry_close_gte"))),
        }
    return list(per.values())


def build_events(
    *,
    cal: Sequence[_dt.date],
    days: set[_dt.date],
    dsd_rows: Iterable[Mapping[str, Any]],
    dec_rows: Iterable[Mapping[str, Any]],
) -> list[Event]:
    """庭终裁事件(标它在不在当日研究选票里)+ 研究选票里庭没裁的票日(纯函数).

    确认价 = 庭卡 `breakout_entry` / `tail_entry_close_gte` → 方向图 `breakout_confirm_price`(🪦 W8:庭买腿 above 那一项退)。"""
    u = research_rows(dsd_rows, days)
    cal_idx = {d: i for i, d in enumerate(cal)}
    events: list[Event] = []
    ruled: set[tuple[_dt.date, str]] = set()
    for f in council_finals(dec_rows, cal, days):
        r = u.get((f["d"], f["code"]))
        confirm = f["confirm"] or (r["confirm"] if r else None)
        events.append(
            Event(
                kind="ruled",
                d=f["d"],
                code=f["code"],
                action=f["action"],
                in_research=r is not None,
                phase=f["phase"],
                direction_key=r["direction_key"] if r else None,
                dir_label=r["dir_label"] if r else None,
                confirm=confirm,
                di=cal_idx[f["d"]],
            )
        )
        ruled.add((f["d"], f["code"]))
    for key, r in u.items():
        if key in ruled:
            continue
        events.append(
            Event(
                kind="unruled",
                d=r["d"],
                code=r["code"],
                action=UNRULED,
                in_research=True,
                direction_key=r["direction_key"],
                dir_label=r["dir_label"],
                confirm=r["confirm"],
                di=cal_idx[r["d"]],
            )
        )
    return events


def attach_outcomes(
    events: Iterable[Event],
    px: Mapping[str, Mapping[_dt.date, Bar]],
    cal: Sequence[_dt.date],
    last: _dt.date | None,
) -> None:
    """给每个事件填 H5 / H10 结果(就地 · 无行情 ⇒ None)."""
    for e in events:
        bars = px.get(e.code) or {}
        for h in HORIZONS:
            e.out[h] = outcome(bars, cal, e.di, h, last, e.confirm) if last else None


def attach_excess(
    events: Iterable[Event],
    bench_codes: Mapping[tuple[str, int], str],
    bpx: Mapping[str, Mapping[_dt.date, tuple[float | None, float | None]]],
    cal: Sequence[_dt.date],
) -> None:
    """DEC-272 · 给已有 H 窗结果的事件补 `ex_open` = E1 收益 − 同窗基准收益(就地 · 纯函数).

    同窗 = 基准 D 开盘 → 第 H 个交易日收盘(与个股 E1 同一段);基准 = `bench_codes[(code, di)]`
    (按 D 前一交易日总市值分档)。基准缺开盘 / 收盘行 ⇒ 不写 `ex_open`(不拿 0 顶,也不拿原始收益顶)。
    """
    for e in events:
        code = bench_codes.get((e.code, e.di))
        e.bench_code = code
        bars = bpx.get(code or "") or {}
        for h, o in e.out.items():
            if o is None or e.di < 0 or e.di + h - 1 >= len(cal):
                continue
            first = bars.get(cal[e.di])
            last_bar = bars.get(cal[e.di + h - 1])
            b_open = first[0] if first else None
            b_close = last_bar[1] if last_bar else None
            if b_open and b_open > 0 and b_close is not None:
                o["ex_open"] = o["ret_open"] - (b_close / b_open - 1)


def attach_ignition(
    events: Iterable[Event],
    ctx: Mapping[tuple[str, _dt.date], tuple[int | None, float | None, float | None]],
    cal: Sequence[_dt.date],
) -> None:
    """点火读数(as_of = D 前一交易日)→ 事件 · ctx 值 = (距点火交易日, 现价相对点火位 %, 板幅小数)."""
    for e in events:
        if e.di <= 0:
            continue
        c = ctx.get((e.code, cal[e.di - 1]))
        if c is None:
            continue
        e.ig_seen = True
        e.dist_td = c[0]
        e.left_seat = left_seat(c[1], c[2])


# ────────────────────────────── 汇总 ──────────────────────────────


def compute_readings(
    events: Sequence[Event],
    *,
    as_of: _dt.date,
    cal: Sequence[_dt.date],
    window: Sequence[_dt.date],
    days: Sequence[_dt.date],
    last_quote: _dt.date | None,
    names: Mapping[str, str],
    ignition_error: str | None = None,
    excess_error: str | None = None,
) -> dict[str, Any]:
    """六块读数(JSON 可序列化 · 百分数)· 纯函数 · 超额读数随事件的 `ex_open` 走(DEC-272)."""
    research = [e for e in events if e.in_research]
    ruled = [e for e in events if e.kind == "ruled"]
    # DEC-272 · 「隔夜重裁」判据用全部庭终裁(含不在研究选票里的)
    ruled_days = {(e.code, e.di) for e in ruled}
    actions: dict[str, int] = {}
    for e in research:
        if e.kind == "ruled":
            actions[e.action] = actions.get(e.action, 0) + 1
    known = {BUY, *SHRINK}
    cal_idx = {d: i for i, d in enumerate(cal)}
    h_last: dict[str, str | None] = {}
    for h in HORIZONS:
        i = cal_idx.get(last_quote) if last_quote else None
        hd = cal[i - h + 1] if i is not None and i - h + 1 >= 0 else None
        h_last[f"H{h}"] = hd.isoformat() if hd else None

    ignition: dict[str, list[dict[str, Any]]] = {}
    relations: dict[str, dict[str, dict[str, Any]]] = {}
    for h in HORIZONS:
        hk = f"H{h}"
        ignition[hk] = ignition_table(research, h)
        relations[hk] = relation_groups(research, h, ruled_days=ruled_days)
    return {
        "as_of": as_of.isoformat(),
        "window": {
            "td": WINDOW_TD,
            "first": window[0].isoformat() if window else None,
            "last": window[-1].isoformat() if window else None,
            "days_with_snapshot": len(days),
            "first_snapshot_day": days[0].isoformat() if days else None,
            "days_without_snapshot": len(window) - len(days),
            "last_quote": last_quote.isoformat() if last_quote else None,
            "last_decision_day_with_outcome": h_last,
        },
        "population": {
            # 研究票日 = 庭终裁在研究选票内的 + 研究选票里庭没裁的(每个 (D, 票) 恰好一行)
            "research_stock_days": len(research),
            "research_codes": len({e.code for e in research}),
            "council_final": len(ruled),
            "council_in_research": sum(1 for e in ruled if e.in_research),
            "council_outside_research": sum(1 for e in ruled if not e.in_research),
            "actions_in_research": dict(sorted(actions.items())),
            "other_actions_in_research": {k: v for k, v in actions.items() if k not in known},
        },
        "relations": relations,
        "excess": {
            # DEC-272 · 超额读数覆盖面(研究票日里有基准读数的只数 · 读失败 ⇒ error 非空,超额列全 —)
            "with_bench": sum(1 for e in research if e.bench_code),
            "research_stock_days": len(research),
            "error": excess_error,
        },
        "ignition": {
            "coverage": {
                "research_stock_days": len(research),
                "with_bars": sum(1 for e in research if e.ig_seen),
                "error": ignition_error,
            },
            **ignition,
        },
        "tails": tails(research, names),
        "empty": not research,
    }


# ────────────────────────────── 渲染 ──────────────────────────────


def _cell(x: Any) -> str:
    return "—" if x is None or x == "" else str(x)


def _fp(x: float | None, digits: int = 2) -> str:
    return "—" if x is None else f"{x:+.{digits}f}%"


def _fs(x: float | None) -> str:
    return "—" if x is None else f"{x:.1f}%"


def _ci(ci: Sequence[float | None] | None, unit: str = "") -> str:
    if not ci or ci[0] is None or ci[1] is None:
        return "[CI 不可算]"
    return f"[{ci[0]:+.2f}{unit}, {ci[1]:+.2f}{unit}]"


def _small(n: int) -> str:
    if n == 0:
        return "无样本"
    return "n 小只读方向" if n < SMALL_N else ""


def _act(a: str) -> str:
    return ACTION_LABEL.get(a, a)


def _win(r: dict[str, Any]) -> str:
    """每块都写的窗口一句(决策日范围 + 两个 H 各自能算到哪一天)."""
    w = r["window"]
    h_last = w["last_decision_day_with_outcome"]
    return (
        f"决策日 {_cell(w['first_snapshot_day'])} ~ {_cell(w['last'])}"
        f"(H5 可算到 {_cell(h_last.get('H5'))} · H10 可算到 {_cell(h_last.get('H10'))})"
    )


def _ex_cell(ex: dict[str, Any] | None) -> str:
    if not ex or not ex.get("n"):
        return "—"
    return (
        f"{_fp(ex.get('mean_pct'))} {_ci(ex.get('ci_pct'))} · 中位 {_fp(ex.get('median_pct'))}"
        f" · 截尾 {_fp(ex.get('trimmed_mean_pct'))}(n={ex['n']})"
    )


def _render_relations(r: dict[str, Any]) -> list[str]:
    """块 ①b · 全研究选票按方向关系分组(`#1080` ① · 不分庭动作 · 只念 n 与方向)."""
    rel = r.get("relations") or {}
    lines = [
        "## ①b 全研究选票按方向关系分组(先手 / 共振 / 跟随补涨 / 脱节 / 独立行情 / 无市场线 · 不分庭动作)",
        "",
        "人群 = 窗内全部研究选票(庭买 / 观察 / 否 / 没裁都在)· 关系取当日快照方向的第一段 · 与块 ① 同一把尺。"
        f"n<{SMALL_N} 只读方向。",
        "",
    ]
    if not any(rel.get(f"H{h}") for h in HORIZONS):
        return [*lines, "本周无样本。", ""]
    lines += [
        "| 关系 | 窗 | n · 票数 | 均值 [95% CI] | 中位 | 超额均值 [95% CI] · 中位 · 截尾 | P(≥+10%) | P(≤−7%) | 读法 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for h in HORIZONS:
        for k, s in (rel.get(f"H{h}") or {}).items():
            if not s.get("n"):
                lines.append(f"| {k} | H{h} | 0 | — | — | — | — | — | 无样本 |")
                continue
            lines.append(
                f"| {k} | H{h} | {s['n']} · {s.get('codes', '—')} | {_fp(s['mean_pct'])} {_ci(s['ci_pct'])} | "
                f"{_fp(s['median_pct'])} | {_ex_cell(s.get('ex'))} | {_fs(s['p_up_pct'])} | {_fs(s['p_down_pct'])} | "
                f"{_small(s['n'])} |"
            )
    return [*lines, ""]


def _render_ignition(r: dict[str, Any]) -> list[str]:
    cov = r["ignition"]["coverage"]
    lines = [
        "## ④ 距点火分桶 × 收益 × 庭裁了几成",
        "",
        f"人群 = 研究选票 · {_win(r)} · stock-day 口径(同票相邻日相关 ⇒ 只读方向)· "
        "距点火 = `src.db.ignition` 现行定义,as_of = 决策日前一交易日(用今天的定义回放历史)· "
        f"有 K 线读数 {cov['with_bars']} / {cov['research_stock_days']} 票日 · "
        "「庭裁了」= 该桶票日里庭当天有终裁的占比(不分 H)。",
        "",
    ]
    if cov.get("error"):
        lines += [f"⚠️ 点火读数读取失败,本块只剩「无 K 线读数」一行:{cov['error']}", ""]
    if not any(row["n"] for h in HORIZONS for row in r["ignition"][f"H{h}"]):
        return [*lines, "本周无样本。", ""]
    lines += [
        "| 距点火 | 窗 | n | E1 均值 | P(≥+10%) | P(≤−7%) | E2b 成交率 · 摊全体 | 庭裁了 | 备注 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for h in HORIZONS:
        for row in r["ignition"][f"H{h}"]:
            if row["n"] == 0:
                lines.append(
                    f"| {row['bucket']} | H{h} | 0 | — | — | — | — | {_fs(row['ruled_pct'])} | 无样本 |"
                )
                continue
            lines.append(
                f"| {row['bucket']} | H{h} | {row['n']} | {_fp(row['e1_mean_pct'])} | {_fs(row['p_up_pct'])} | "
                f"{_fs(row['p_down_pct'])} | {_fs(row['e2b_fill_pct'])} · {_fp(row['e2b_all_mean_pct'])} | "
                f"{_fs(row['ruled_pct'])} | {_small(row['n'])} |"
            )
    return [*lines, ""]


def _capped(items: list[dict[str, Any]], cap: int | None) -> tuple[list[dict[str, Any]], int]:
    """(卡面印的行, 截掉的只数) · cap=None ⇒ 全印."""
    if cap is None or len(items) <= cap:
        return items, 0
    return items[:cap], len(items) - cap


def _render_tails(
    r: dict[str, Any], *, tail_cap: int | None = None, full_file: str | None = None
) -> list[str]:
    t = r["tails"]
    cut_note = f"全表见 `{full_file}`" if full_file else "全表见同日 `var/outputs` 文件"
    right, right_cut = _capped(t["right"], tail_cap)
    left, left_cut = _capped(t["left"], tail_cap)
    lines = [
        "## ⑤ 右尾 / 左尾名单(研究选票里庭缩手或没裁 · 每只票取第一次)",
        "",
        f"人群 = 研究选票里庭缩手(观察 / 否)或没裁的票 · {_win(r)} · 去重后共 {t['pool_codes']} 只 · "
        "名称取自 PG `stocks.name` · E1 口径(决策日开盘买)。",
        "",
        f"### 右尾:之后 10 日内最高 ≥ +15%(5 日内已达也算)或第 10 日收盘 ≥ +10% · {len(t['right'])} 只",
        "",
    ]
    if right:
        lines += [
            "| 决策日 | 代码 | 名称 | 庭 | 票段 | 方向 | 方向关系 | 5 日 | 10 日 | 10 日最高 |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for x in right:
            lines.append(
                f"| {x['d']} | {x['code']} | {x['name']} | {_act(x['action'])} | {_cell(x['phase'])} | "
                f"{_cell(x['direction_key'])} | {_cell(x['dir_label'])} | {_fp(x['ret5_pct'])} | "
                f"{_fp(x['ret10_pct'])} | {_fp(x['mfe10_pct'])} |"
            )
        if right_cut:
            lines.append(
                f"\n…其余 {right_cut} 只(卡面按 10 日最高截到前 {len(right)} 只 · {cut_note})"
            )
    else:
        lines.append("本周无样本。")
    lines += ["", f"### 左尾:第 5 日收盘 ≤ −8% · {len(t['left'])} 只", ""]
    if left:
        lines += [
            "| 决策日 | 代码 | 名称 | 庭 | 票段 | 方向关系 | 5 日 | 5 日最低 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for x in left:
            lines.append(
                f"| {x['d']} | {x['code']} | {x['name']} | {_act(x['action'])} | {_cell(x['phase'])} | "
                f"{_cell(x['dir_label'])} | {_fp(x['ret5_pct'])} | {_fp(x['mae5_pct'])} |"
            )
        if left_cut:
            lines.append(
                f"\n…其余 {left_cut} 只(卡面按 5 日跌幅截到前 {len(left)} 只 · {cut_note})"
            )
    else:
        lines.append("本周无样本。")
    lines += [
        "",
        "按庭动作计数(研究选票 · 每只票取该动作下第一次 · 同一判据):"
        + " · ".join(
            f"{_act(a['action'])} 票数 {a['codes']} 右尾 {a['right']} 左尾 {a['left']}"
            for a in t["by_action"]
        ),
        "",
    ]
    return lines


def render_md(
    r: dict[str, Any], *, tail_cap: int | None = None, full_file: str | None = None
) -> str:
    """周会读的一页(只摆读数 · 不给结论 · 不改闸)· `tail_cap` 只在落库那一行超预算时用(文件永远全表)."""
    w, p = r["window"], r["population"]
    acts = " · ".join(f"{_act(k)} {v}" for k, v in p["actions_in_research"].items()) or "无"
    lines = [
        f"# 研究选票 vs 庭 · 周会常驻读数(DEC-257 · as_of {r['as_of']})",
        "",
        "> 🔴 只念不裁(DEC-226):念趋势与 n,不裁 SUPPORTED / NOT_SUPPORTED,不改任何闸;要改闸只写一句提案交用户拍板。",
        "",
        f"- 决策日窗:近 {w['td']} 个交易日 {_cell(w['first'])} ~ {_cell(w['last'])} · 有研究选票快照 {w['days_with_snapshot']} 天"
        f"(首日 {_cell(w['first_snapshot_day'])})· 无快照 {w['days_without_snapshot']} 天不计",
        f"- 行情截至 {_cell(w['last_quote'])} · 可算 H5 的决策日 ≤ {_cell(w['last_decision_day_with_outcome'].get('H5'))} · "
        f"H10 ≤ {_cell(w['last_decision_day_with_outcome'].get('H10'))}(更晚的事件自然截断)",
        f"- 人群:研究票日 {p['research_stock_days']}({p['research_codes']} 只票)· 庭终裁 {p['council_final']} 条"
        f"(在当日研究选票内 {p['council_in_research']} · 不在 {p['council_outside_research']})· "
        f"研究选票内庭的动作:{acts}",
        "- 口径:庭 = `daily_council` `candidate_verdict` 未作废 · 未持有 · 同票同日取最后一班;决策日 = 北京时间出单(15:00 后算次日)"
        "顺延到交易日;收益前复权、价位触发用原价",
    ]
    if p["other_actions_in_research"]:
        lines.append(f"- 其他动作:{p['other_actions_in_research']}(只计入 ④ 的「庭裁了」)")
    # 超额读数覆盖面(原印在块 ① 头上 · 块 ① 删后挪到这里,读失败照样出声)
    ex_meta = r.get("excess") or {}
    lines.append(
        f"- ⚠️ 超额读数读取失败({ex_meta['error']})—— 超额列全 —,原始列照出。"
        if ex_meta.get("error")
        else f"- 超额:有基准读数 {ex_meta.get('with_bench', 0)} / {ex_meta.get('research_stock_days', 0)} 研究票日。"
    )
    lines.append("")
    if r["empty"]:
        lines += [
            "本周无样本:窗内没有研究选票快照(`direction_stage_daily`)—— 各块读数全部空。",
            "若本周确有夜链,这一行本身就是缺陷线索(快照 16:10 没跑 / 表空)。",
            "",
        ]
        for title in (
            "## ①b 全研究选票按方向关系分组",
            "## ④ 距点火分桶",
            "## ⑤ 右尾 / 左尾名单",
        ):
            lines += [title, "", "本周无样本。", ""]
        return "\n".join(lines)
    # 🪦 块 ① ② ③ ⑥(按庭判买 / 观察 / 否分组)DEC-338 最后一轮清扫删 —— 庭不再对候选票裁买 / 观察 / 否
    lines += _render_relations(r)
    lines += _render_ignition(r)
    lines += _render_tails(r, tail_cap=tail_cap, full_file=full_file)
    return "\n".join(lines)


def compact_readings(r: dict[str, Any]) -> dict[str, Any]:
    """落 `data_layer` 的那一份:名单只留只数与代码(逐只明细在 `summary_md` 与文件里 · 否则整行超返回预算).

    🔴 DEC-272(2026-10-07):块 ④(距点火分桶)的逐行表只留在 `summary_md` / 文件里(给人读的描述表,没有代码读方),
    `data_layer` 里换成一句指针。块 ① ② ③ ⑥ DEC-338 最后一轮清扫删。
    """
    t = r["tails"]
    ig = r.get("ignition") or {}
    return {
        **r,
        "ignition": {
            "coverage": ig.get("coverage"),
            "detail": "块 ④ 逐桶表 → analysis_layer.summary_md ④ / var/outputs 文件(DEC-272 · 行预算)",
        },
        "tails": {
            "right_n": len(t["right"]),
            "left_n": len(t["left"]),
            "right_codes": [x["code"] for x in t["right"]],
            "left_codes": [x["code"] for x in t["left"]],
            "pool_codes": t["pool_codes"],
            "by_action": t["by_action"],
            "detail": "逐只明细 → analysis_layer.summary_md ⑤ / var/outputs 文件",
        },
    }


def row_chars(data_layer: dict[str, Any], summary_md: str, meta: dict[str, Any]) -> int:
    """落库那一行经 `query_intraday` 返回的估算字符量(与 `mcp_shared.output_budget._size` 同口径 · 加列头余量)."""
    body = {
        "data_layer": data_layer,
        "analysis_layer": {"summary_md": summary_md},
        "meta_layer": meta,
    }
    return len(json.dumps(body, ensure_ascii=False, indent=2, default=str)) + 600


def fit_row_md(
    r: dict[str, Any], data_layer: dict[str, Any], meta: dict[str, Any], full_file: str
) -> tuple[str, int | None]:
    """落库那一行用的 markdown:放得下就全表;放不下就把 ⑤ 名单依次截短(指向全表文件)· 返 (md, 截到几只)."""
    md = render_md(r)
    if row_chars(data_layer, md, meta) <= ROW_CHAR_BUDGET:
        return md, None
    for cap in TAIL_CAPS:
        md = render_md(r, tail_cap=cap, full_file=full_file)
        if row_chars(data_layer, md, meta) <= ROW_CHAR_BUDGET:
            return md, cap
    return md, TAIL_CAPS[-1]


# ────────────────────────────── 读库 ──────────────────────────────


def _load_ignition(
    conn: Any, pairs: Sequence[tuple[str, _dt.date]]
) -> dict[tuple[str, _dt.date], tuple[int | None, float | None, float | None]]:
    """`load_entry_contexts` → {(code, as_of): (距点火, 现价相对点火位 %, 板幅)}."""
    ctx = load_entry_contexts(conn, list(pairs))
    return {k: (c.dist_ignition_td, c.price_vs_ignition_pct, c.limit_pct) for k, c in ctx.items()}


def _load_excess(
    conn: Any, research: Sequence[Event], cal: Sequence[_dt.date], as_of: _dt.date
) -> tuple[
    dict[tuple[str, int], str], dict[str, dict[_dt.date, tuple[float | None, float | None]]]
]:
    """DEC-272 · (每个事件的基准代码, 基准日线) · 分档按 D **前一交易日**总市值(E1 在 D 开盘入场 ⇒ 不用 D 收盘的市值)."""
    by_prev: dict[_dt.date, list[Event]] = {}
    for e in research:
        if e.di > 0:
            by_prev.setdefault(cal[e.di - 1], []).append(e)
    bench_codes: dict[tuple[str, int], str] = {}
    for on, evs in sorted(by_prev.items()):
        m = size_benchmark_map(conn, sorted({e.code for e in evs}), on)
        for e in evs:
            if e.code in m:
                bench_codes[(e.code, e.di)] = m[e.code]
    bpx: dict[str, dict[_dt.date, tuple[float | None, float | None]]] = {}
    need = sorted(set(bench_codes.values()))
    if need:
        first_i = min(di for _, di in bench_codes)
        for r in conn.execute(
            _SQL_BENCH, {"codes": need, "s": cal[first_i], "e": as_of}
        ).fetchall():
            bpx.setdefault(str(r["code"]), {})[r["trade_date"]] = (
                _num(r["open"]),
                _num(r["close"]),
            )
    return bench_codes, bpx


def compute_from_db(conn: Any, as_of: _dt.date) -> dict[str, Any]:
    """只读取数 + 算各块读数(调用方负责开只读事务)."""
    cal = [
        r["trade_date"]
        for r in conn.execute(
            _SQL_CAL, {"s": as_of - _dt.timedelta(days=CAL_LOOKBACK_DAYS), "e": as_of}
        ).fetchall()
    ]
    window = cal[-WINDOW_TD:]
    if not window:
        return compute_readings(
            [], as_of=as_of, cal=cal, window=[], days=[], last_quote=None, names={}
        )
    dsd = [dict(r) for r in conn.execute(_SQL_DSD, {"s": window[0], "e": window[-1]}).fetchall()]
    snap = {r["trade_date"] for r in dsd}
    days = [d for d in window if d in snap]
    dec = [
        dict(r)
        for r in conn.execute(
            _SQL_COUNCIL,
            {
                "s": window[0] - _dt.timedelta(days=DECISION_LEAD_DAYS),
                "e": as_of + _dt.timedelta(days=1),
            },
        ).fetchall()
    ]
    events = build_events(cal=cal, days=set(days), dsd_rows=dsd, dec_rows=dec)
    research = [e for e in events if e.in_research]
    codes = sorted({e.code for e in research})
    px: dict[str, dict[_dt.date, Bar]] = {}
    names: dict[str, str] = {}
    last_quote: _dt.date | None = None
    if codes:
        first_i = min(e.di for e in research)
        q_from = cal[max(0, first_i - 1)]
        for r in conn.execute(_SQL_QUOTES, {"codes": codes, "s": q_from, "e": as_of}).fetchall():
            o, hi, lo, cl = (_num(r[k]) for k in ("open", "high", "low", "close"))
            if o is None or hi is None or lo is None or cl is None:
                continue
            px.setdefault(str(r["code"]), {})[r["trade_date"]] = Bar(
                o, hi, lo, cl, _num(r["open_raw"]), _num(r["low_raw"]), _num(r["close_raw"])
            )
            if last_quote is None or r["trade_date"] > last_quote:
                last_quote = r["trade_date"]
        names = {
            str(r["code"]): str(r["name"] or "")
            for r in conn.execute(_SQL_NAMES, {"codes": codes}).fetchall()
        }
    attach_outcomes(research, px, cal, last_quote)
    ignition_error: str | None = None
    pairs = sorted({(e.code, cal[e.di - 1]) for e in research if e.di > 0})
    if pairs:
        try:
            # SAVEPOINT:点火读失败只丢块 ④,外层只读事务不进 aborted 态
            with conn.transaction():
                attach_ignition(research, _load_ignition(conn, pairs), cal)
        except Exception as e:  # noqa: BLE001 · 块 ④ 降级一行说明,其余四块照出
            ignition_error = f"{type(e).__name__}: {e!s:.200}"
            logger.error(f"{TASK_ID} · 点火读数失败(块 ④ 降级)· {ignition_error}")
    # DEC-272 · 按市值匹配超额(SAVEPOINT:读失败只让超额列空着,原始读数照出)
    excess_error: str | None = None
    if research and last_quote:
        try:
            with conn.transaction():
                bench_codes, bpx = _load_excess(conn, research, cal, as_of)
            attach_excess(research, bench_codes, bpx, cal)
        except Exception as e:  # noqa: BLE001 · 超额降级一行说明,其余读数照出
            excess_error = f"{type(e).__name__}: {e!s:.200}"
            logger.error(f"{TASK_ID} · 超额基准读取失败(超额列降级)· {excess_error}")
    return compute_readings(
        events,
        as_of=as_of,
        cal=cal,
        window=window,
        days=days,
        last_quote=last_quote,
        names=names,
        ignition_error=ignition_error,
        excess_error=excess_error,
    )


# ────────────────────────────── 落库与入口 ──────────────────────────────


def _meta() -> dict[str, Any]:
    return {
        "version": "dec272_v2",
        "dec": "DEC-257 · 保留庭 + 周会常驻并排记分 · 只念不裁(DEC-226)· DEC-272 量尺体检(③ 主对照 · ① 中位 / 截尾 / 超额 / 组间差 CI · ⑥ 不重叠周窗)",
        "spec": (
            "人群 = direction_stage_daily 交易日快照 key_stocks · 庭 = daily_council candidate_verdict 未作废未持有"
            " · 同票同日取最后一班 · E1 / E2b(前收 −3% 限价)/ E3b(站上确认价次日开盘)· 窗末收盘出场 · 没成交记 0"
            " · episode 5 交易日 · 按决策日分簇自助 95% CI · 超额 = E1 − 同窗按市值匹配基准(D 前一交易日总市值分档)"
        ),
        "window_td": WINDOW_TD,
        "horizons": list(HORIZONS),
        "small_n": SMALL_N,
        "trim_frac": TRIM_FRAC,
        "boot": {"n": BOOT_N, "seed": BOOT_SEED},
        "audit_ref": "docs/audits/evidence/2026-09-29-council-vs-research/",
    }


def run_council_vs_research(
    as_of: _dt.date | None = None, *, persist: bool = True
) -> dict[str, Any]:
    """算一次五块读数;`persist=True` 落一行 `intraday_analysis` + 写 `var/outputs` 文件,`False` 只算不写.

    取数在**只读事务**里(`SET TRANSACTION READ ONLY`);写库是另一个会话(DELETE 同日同 task 再 INSERT · 幂等)。
    """
    d = as_of or today_cn()
    with db_session() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        readings = compute_from_db(conn, d)
    md = render_md(readings)  # 文件永远是全表
    rel_file = f"var/outputs/{TASK_ID}-{d:%Y%m%d}.md"
    data_layer = compact_readings(readings)
    meta = _meta()
    row_md, tail_cap = fit_row_md(readings, data_layer, meta, rel_file)
    meta["row_tail_cap"] = tail_cap
    out_file: str | None = None
    if persist:
        try:  # 先写文件:行里的截短指针指向它
            _OUT_DIR.mkdir(parents=True, exist_ok=True)
            path = _OUT_DIR / f"{TASK_ID}-{d:%Y%m%d}.md"
            path.write_text(md, encoding="utf-8")
            out_file = str(path)
        except OSError as e:
            logger.warning(
                f"{TASK_ID} · 文件写失败(库里那行照落 · 不阻塞)· {type(e).__name__}: {e}"
            )
        with db_session() as conn:
            conn.execute(_SQL_DELETE, {"d": d, "t": TASK_ID})
            conn.execute(
                _SQL_INSERT,
                {
                    "d": d,
                    "t": TASK_ID,
                    "data": Jsonb(data_layer),
                    "analysis": Jsonb({"summary_md": row_md}),
                    "meta": Jsonb(meta),
                },
            )
    res: dict[str, Any] = {
        "as_of": d.isoformat(),
        "persisted": persist,
        "file": out_file,
        "research_stock_days": readings["population"]["research_stock_days"],
        "council_in_research": readings["population"]["council_in_research"],
        "right_tail_n": len(readings["tails"]["right"]),
        "left_tail_n": len(readings["tails"]["left"]),
        "row_chars": row_chars(data_layer, row_md, meta),
        "row_tail_cap": tail_cap,
        "empty": readings["empty"],
    }
    err = readings["ignition"]["coverage"].get("error")
    if err:
        res["ignition_failed"] = True
        res["error"] = f"块 ④ 点火读数失败 · {err}"
    if not persist:
        res["summary_md"] = md
    return res


@scheduled_job(
    trigger="cron",
    operation="council_vs_research",
    trading_day_only=False,
    day_of_week="sun",
    hour="18",
    minute="0",
    misfire_grace_time=3600,
)
def job_council_vs_research() -> dict[str, Any]:
    """周日 18:00 · 研究选票 vs 庭 周会常驻读数(DEC-257 · 周会 19:30 前 · 0-LLM · 只念不裁)."""
    try:
        return run_council_vs_research()
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"{TASK_ID} · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="研究选票 vs 庭 · 周会常驻读数(DEC-257)")
    ap.add_argument("--date", type=_dt.date.fromisoformat, help="as_of(北京 · 默认今天)")
    ap.add_argument(
        "--dry-run", action="store_true", help="只读算一次,打印 markdown,不写库不写文件"
    )
    a = ap.parse_args(argv)
    res = run_council_vs_research(a.date, persist=not a.dry_run)
    if a.dry_run:
        print(res.pop("summary_md"))
    print(json.dumps(res, ensure_ascii=False))
    return 0


__all__ = [
    "ACTION_LABEL",
    "BOOT_N",
    "BOOT_SEED",
    "EPISODE_GAP_TD",
    "HORIZONS",
    "IGNITION_BUCKETS",
    "ROW_CHAR_BUDGET",
    "SMALL_N",
    "TAIL_CAPS",
    "TASK_ID",
    "TRIM_FRAC",
    "WINDOW_TD",
    "Bar",
    "Event",
    "attach_excess",
    "attach_ignition",
    "attach_outcomes",
    "breakout_index",
    "build_events",
    "cluster_boot_diff_ci",
    "cluster_boot_mean_ci",
    "compact_readings",
    "compute_from_db",
    "compute_readings",
    "decision_day",
    "episodes",
    "fit_row_md",
    "group_block",
    "ignition_row",
    "ignition_table",
    "job_council_vs_research",
    "left_seat",
    "left_tail_hit",
    "outcome",
    "pullback_fill_price",
    "render_md",
    "right_tail_hit",
    "row_chars",
    "run_council_vs_research",
    "summarize",
    "summarize_excess",
    "tails",
]


if __name__ == "__main__":
    raise SystemExit(main())
