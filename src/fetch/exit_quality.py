"""出场质量常驻量尺(DEC-213 §1.4 · PLAN-2026-09-02 4.10 · 0-LLM 本地 job · 红线 8 合规)

## 它治什么(lane-L2 F-08)

**卖出质量从来没有度量面。** AUDIT-2026-08-21 算过一次「距峰回吐 8.2%」,算完就没了 ——
没有表、没有 job、没有读方,下一轮想看只能再手算一次,而两次手算的口径不保证一样。
于是「我们卖得好不好」这句话在系统里**不可回答**,4.3 那套出场结构改完也无从验证。

⇒ 每交易日 16:10(`payoff_ledger` 16:05 之后)对**每个持仓周期**落一行快照:
开仓中 `cycle_state='open'`(每日一行)· 清仓归档 `cycle_state='closed'`(终态一行 + tN 回填)。

## 🔴 基线与判据(DEC-213 §1.4 · 铁律 42.1「不许跑后改判据」)

- **基线**:n=20 个可算周期 · **距峰回吐 均 12.7% / 中位 9.6% / sd 9.1**(`l2_q5.py` 2026-09-02)
- **MDE**:两样本比较 ≈ **5.6pp**;目标「中位 9.6 → <5」处于**可检出边缘**
  ⇒ 周会只念趋势与 n、不裁(DEC-226 · 原「必须累积 ≥20 个新周期再判」的到期裁定已取消)
- 🔴 **本判据无法区分**(铁律 42.2 · 落笔时就写死,不许事后补):
  ① **峰值来自极端一日插针的周期** —— 故 `mfe_high` 与 `mfe_close` **两者并列都算**,
     而 `capture_ratio` / `giveback_pct` 的主口径取 **close 峰**(插针不算「到过」);
     high 口径的同名值放 `meta.*_by_high`,两个数永远并排可查。
  ② **持仓期 <3 日的周期** —— 峰谷都还没形成,回吐率是噪声(`meta.short_cycle=true` 标记)。

## 口径(每一条都写死在这里,读方不许另算)

| 列 | 口径 |
|---|---|
| `entry_vwap` / `exit_vwap` | 该周期 `cost_basis_history` 的买/卖**加权成交均价**(缺股数的条目不参与,见 `measurable`) |
| `mfe_high` / `mfe_close` | (窗口内最高价 / 最高收盘 − `entry_vwap`) / `entry_vwap` × 100 |
| `mae` | (窗口内最低价 − `entry_vwap`) / `entry_vwap` × 100(负数) |
| `capture_ratio` | (出场价 − `entry_vwap`) / (**close 峰** − `entry_vwap`)· open 行以现价代出场 |
| `giveback_pct` | (**close 峰** − 出场价) / close 峰 × 100 = 距峰回吐 |
| `days_mfe_to_exit` | 峰值日 → 出场日的**交易日**数(`daily_quotes_qfq` 行数,不是自然日) |
| `post_exit_t5/10/20` | 出场日之后 5/10/20 个交易日该票涨幅 % =「卖早了」的度量(closed 行) |
| `target_touched` | 窗口内最高价 ≥ `realize_target`(单键 · DEC-213 §1.2 · **兑现价按锁价日 qfq_ratio 换到前复权基再比** · `#715`)· `unrealized_at_target` = 首触当日仍持有的比例 |
| `origin` | 该周期**建仓 entry** 的来源加权(`system`/`owner`/`mixed`/`unlinked`)· 判据 = `v_holding_origin`(DEC-215 §1.4),本模块走它的 Python 镜像 `holdings.classify_origin_from_entries`,**不另写一套** |
| `measurable` | `ledger_gap_n > 0` 或**均价算不出** ⇒ `false` + `unmeasurable_reason`(账本缺口 ⇒ 均价不可信) |
| `price_basis` | 默认 `qfq`;`daily_quotes_qfq` 该票该窗口**因子缺**(视图回落原价)⇒ `raw` + `meta.qfq_gap` |

## 🔴 两条口径订正(2026-09-03 · PLAN 6.9 · W6-B · **改这里前先读这一段**)

**① 买入侧判据从 action 白名单换成数值补集。** 原 `_BUY_ACTIONS = ("buy","add","add_50","add_100")`
经 `_history_action` 去前缀后得不到 `conditional_buy` ⇒ 生产里 **6 笔** `execution:conditional_buy`
(有股数、有 decision_id 的真实买入)**被静默漏出 `entry_vwap`**,而 `entry_vwap` 是本模块所有
比率的分母 ⇒ `capture_ratio` / `giveback_pct` 跟着错,且**错的方向看起来正常**。
现走 `holdings.is_opening_entry`(`qty_pct < 0` 是唯一被排除的那一类),新增买入 action 词不会再漏。

**② `origin` 与 `v_holding_origin` 统一成一套判据。** 原 `classify_origin` 与视图差三处:
ⓐ 人工侧只认 `user_dialogue`/`live_trading`,**漏掉 `project_dialogue`/`artifact_recorder`**
(库里 `project_dialogue` 有 3 行,会被判成 `system`)· ⓑ 完全不看 `parent_decision_id` 指向的那条 ·
ⓒ 不区分 `unlinked`(无决策返 None)。**两把尺子比没有尺子更坏** ⇒ 现在只调
`holdings.classify_origin_from_entries`,判据的唯一真相是 0216 的视图。
🔴 还有一处**输入面**的改动:原来按「同一只票 + 时间窗」去 `decisions` 捞 source
(捞到的可能根本不是这个周期成交所引的那条),现在**逐条按 entry 自己的 `decision_id`** 取。

## 三个读方(改口径要三处同批 · 铁律 40.2)

- 证据包持仓段每仓一行「距 MFE −x% · 已回吐 y% · 距目标 z%」(`evidence_pack` · 本工单)
- 周会表⑥(`weekly_review` spec · W4-B)
- `SYSTEM_SELF_CHECKS` 一行(总控)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb as Json

from src.analytics.winrate_verdict import (
    EXIT_QUALITY_NEW_CYCLE_SINCE as _EXIT_QUALITY_NEW_CYCLE_SINCE,
)
from src.analytics.winrate_verdict import (
    permanent_exclusion_reason,
)
from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ, today_cn  # noqa: PLC2701
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 持仓期短于这么多交易日 ⇒ 峰谷还没形成,回吐率是噪声(DEC-213 §1.4 无法区分 ②)
SHORT_CYCLE_TD = 3
#: closed 行的 tN 回填窗(交易日)
POST_EXIT_TN = (5, 10, 20)
#: closed 行回填的回看天数(自然日 · 覆盖 t20 ≈ 28 交易日 + 余量)
CLOSED_BACKFILL_DAYS = 60
#: 「新周期」起点(`#337` 触发条件 `closed_on >= 2026-09-04` 同一口径)· 只用于 `unmeasurable_reason` 措辞分两句,
#: **不进任何判据**:`pending_work #370` 裁定 H(用户2026-09-07)—— 此前关闭的历史周期卖出流水不回补。
#: 🔴 **单一真相 = 读方** `analytics.winrate_verdict.EXIT_QUALITY_NEW_CYCLE_SINCE`(周会计门口径)· 这里只引用不复制
#:    (两处各写一份 = 镜像对必漂 · 铁律 40.3 #1)。
NEW_CYCLE_SINCE = _EXIT_QUALITY_NEW_CYCLE_SINCE

#: 建仓侧判据**不在本模块**:走 `holdings.is_opening_entry`(数值补集 · 见上方订正 ①)。
#: 🔴 不许在这里重新引入一份买入 action 白名单。
_META_ACTIONS = (
    "phantom_purge",
    "corporate_action",
)  # corporate_action = 除权平移元事件(exright_shift · 2026-10-04)


# ══════════════════════ 纯函数层(可脱库单测 · 判据不进 SQL)══════════════════════


@dataclass(frozen=True)
class Vwap:
    """一侧成交的加权均价 + 股数 + 「算得准吗」."""

    vwap: float | None
    shares: float
    complete: bool
    """False = 有条目缺股数或缺价 ⇒ 均价不可信(进 `unmeasurable_reason`)"""


def _side_vwap(entries: list[dict[str, Any]], *, buy: bool) -> Vwap:
    """一侧(买/卖)的成交加权均价 · 纯函数.

    🔴 **缺一条就标不完整**,不静默跳过:`entry_vwap` 是本模块所有比率的分母,
    用一个「漏了两笔的均价」算出来的 capture_ratio 看着完全正常 —— 那正是
    `recompute_shares_after_purge` 当初栽过的形状(把知道的数抹成不知道 vs 给一个错的数,
    后者更贵)。⇒ 不完整就如实说不完整,由调用方标 `measurable=false`。
    """
    from src.db.holdings import _history_action, is_opening_entry

    total_amt = 0.0
    total_sh = 0.0
    complete = True
    seen = 0
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        action = _history_action(e)
        if action in _META_ACTIONS:
            continue
        # 🔴 数值补集(订正 ①)· 原为 action 白名单,漏掉 `execution:conditional_buy`
        if is_opening_entry(e) != buy:
            continue
        seen += 1
        sh, px = e.get("quantity_shares"), e.get("price")
        if sh is None or px is None:
            complete = False
            continue
        try:
            s, p = abs(float(sh)), float(px)
        except (TypeError, ValueError):
            complete = False
            continue
        if s <= 0 or p <= 0:
            complete = False
            continue
        total_amt += s * p
        total_sh += s
    if seen == 0:
        return Vwap(None, 0.0, True)  # 这一侧本来就没有成交(open 行的卖侧)= 完整地为空
    if total_sh <= 0:
        return Vwap(None, 0.0, False)
    return Vwap(round(total_amt / total_sh, 4), total_sh, complete)


def _pct(numer: float | None, denom: float | None) -> float | None:
    if numer is None or denom is None or denom == 0:
        return None
    return round(numer / denom * 100.0, 4)


def compute_exit_metrics(
    *,
    entry_vwap: float | None,
    exit_price: float | None,
    peak_close: float | None,
    peak_high: float | None,
    trough_low: float | None,
) -> dict[str, float | None]:
    """capture / giveback / mfe / mae 五件套 · **纯函数**(判据单一真相).

    主口径取 **close 峰**(DEC-213 §1.4:插针不算「到过」);high 口径同名值由调用方
    放进 `meta.*_by_high` —— 两个数永远并排,谁都不许只报一个。
    """
    out: dict[str, float | None] = {
        "mfe_high": _pct(
            (peak_high - entry_vwap) if peak_high is not None and entry_vwap else None, entry_vwap
        ),
        "mfe_close": _pct(
            (peak_close - entry_vwap) if peak_close is not None and entry_vwap else None, entry_vwap
        ),
        "mae": _pct(
            (trough_low - entry_vwap) if trough_low is not None and entry_vwap else None, entry_vwap
        ),
        "capture_ratio": None,
        "giveback_pct": None,
    }
    if entry_vwap and peak_close is not None and exit_price is not None:
        upside = peak_close - entry_vwap
        # 🔴 峰值没超过成本(周期从没赚过)⇒ capture 的分母 ≤0,比率无意义 ⇒ 留 None。
        #    给它一个数(比如 0 或负值)会让「从没赚过」和「赚了没落袋」在统计里混成一档。
        if upside > 0:
            out["capture_ratio"] = round((exit_price - entry_vwap) / upside, 4)
        if peak_close > 0:
            out["giveback_pct"] = round((peak_close - exit_price) / peak_close * 100.0, 4)
    return out


#: 🔴 全盘复盘 12-03 C-2(M030):MFE / MAE 的窗 = 买入成交之后 · 卖出成交之前 —— 买入那天只取成交时刻之后的分钟价(那天收盘算)·
#: 卖出那天只取成交时刻之前的分钟价(那天收盘在卖出之后 ⇒ 不进收盘峰)· 中间整天用日线;分钟线缺 ⇒ 那一天只认成交价本身(不拿全天高低冒充)·
#: 成交时刻读不到(指令账没有这笔)⇒ 退回原口径(全天)并标 legacy。分钟价是原价 ⇒ × 当日 qfq_ratio 换到日线同一个前复权基。
MFE_MAE_BASIS: tuple[str, ...] = ("fill_minute", "fill_price_only", "legacy")
_DAYS_QFQ_SQL = """
SELECT trade_date, high, low, close, qfq_ratio FROM daily_quotes_qfq
WHERE code = %(code)s AND trade_date >= %(since)s::date AND trade_date <= %(until)s::date ORDER BY trade_date
"""
_MINUTE_HL_SQL = """
SELECT max(high) AS hi, min(low) AS lo, count(*) AS n FROM intraday_bars_daily
WHERE code = %(code)s AND trade_date = %(d)s AND granularity = '1min' AND bar_time {op} %(t)s
"""
_FILL_AT_SQL = """
SELECT decision_id::text AS decision_id, filled_at, fill_price FROM desk_directives
WHERE decision_id = ANY(%(ids)s::uuid[]) AND filled_at IS NOT NULL
"""


# rule:weekly.core_rulers
def window_extremes(
    days: list[dict[str, Any]],
    *,
    first_day: Any,
    last_day: Any,
    buy_side: tuple[float | None, float | None, int] | None,
    sell_side: tuple[float | None, float | None, int] | None,
    buy_px: float | None,
    sell_px: float | None,
    closed: bool,
) -> dict[str, Any]:
    """MFE / MAE 窗内极值(纯函数 · C-2 · M030)⇒ {peak_high, peak_close, trough_low, peak_close_day, trough_day, basis}.

    `days` = 日线前复权行(trade_date · high · low · close · qfq_ratio)· `buy_side` / `sell_side` = 买入那天成交之后 / 卖出那天成交之前
    的分钟高低(原价)与根数 · 为 None ⇒ 成交时刻不知道(退全天口径 · legacy)。"""
    hi: list[tuple[float, Any]] = []
    lo: list[tuple[float, Any]] = []
    closes: list[tuple[float, Any]] = []
    basis = "fill_minute"
    for r in days:
        d = r["trade_date"]
        ratio = _f(r.get("qfq_ratio")) or 1.0
        h, low, c = _f(r.get("high")), _f(r.get("low")), _f(r.get("close"))
        if d == first_day and buy_side is not None:
            mh, ml, n = buy_side
            if n and mh is not None and ml is not None:
                h, low = mh * ratio, ml * ratio
            elif buy_px:
                h = low = buy_px * ratio
                basis = "fill_price_only"
            else:
                basis = "legacy"
        if closed and d == last_day and sell_side is not None:
            mh, ml, n = sell_side
            c = None  # 卖出那天收盘在卖出之后 ⇒ 不进收盘峰
            if n and mh is not None and ml is not None:
                h, low = mh * ratio, ml * ratio
            elif sell_px:
                h = low = sell_px * ratio
                basis = "fill_price_only" if basis == "fill_minute" else basis
            else:
                basis = "legacy"
        if buy_side is None or (closed and sell_side is None):
            basis = "legacy"
        if h is not None:
            hi.append((h, d))
        if low is not None:
            lo.append((low, d))
        if c is not None:
            closes.append((c, d))
    ph = max(hi, key=lambda x: x[0]) if hi else (None, None)
    pc = max(closes, key=lambda x: x[0]) if closes else (None, None)
    tl = min(lo, key=lambda x: x[0]) if lo else (None, None)
    return {
        "peak_high": ph[0],
        "peak_close": pc[0],
        "trough_low": tl[0],
        "peak_close_day": pc[1],
        "trough_day": tl[1],
        "peak_high_day": ph[1],
        "basis": basis,
    }


def _fill_moments(conn: Any, entries: list[dict[str, Any]]) -> dict[str, Any]:
    """首笔买入与最后一笔卖出的成交时刻与价(指令账 `desk_directives.filled_at` · 按 entry 自己的 decision_id)."""
    from src.db.holdings import is_opening_entry

    ids = [str(e["decision_id"]) for e in entries if e.get("decision_id")]
    fills: dict[str, dict[str, Any]] = {}
    if ids:
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(_FILL_AT_SQL, {"ids": ids})
                fills = {str(r["decision_id"]): dict(r) for r in cur.fetchall()}
        except Exception:  # noqa: BLE001 · 指令账读不到 ⇒ 成交时刻不知道(退原口径)
            fills = {}
    buys = [e for e in entries if is_opening_entry(e)]
    sells = [e for e in entries if not is_opening_entry(e)]
    fb = fills.get(str((buys[0] if buys else {}).get("decision_id") or ""))
    fs = fills.get(str((sells[-1] if sells else {}).get("decision_id") or ""))
    return {
        "buy_at": (fb or {}).get("filled_at"),
        "buy_px": _f((buys[0] if buys else {}).get("price")),
        "sell_at": (fs or {}).get("filled_at"),
        "sell_px": _f((sells[-1] if sells else {}).get("price")),
    }


def _minute_hl(
    conn: Any, code: str, d: Any, at: Any, *, after: bool
) -> tuple[float | None, float | None, int]:
    t = at.astimezone(_CN_TZ).time() if getattr(at, "tzinfo", None) else at.time()
    # 🔴 评审建议 2(12-03):1 分钟线标签在**收盘端**(bar_time 10:20 = 10:19–10:20)⇒ 买入侧取 `bar_time > 成交时刻`
    #    (覆盖成交那一刻的那一根起 · 正好在整分成交〔机器代成交常落在 hh:mm:00〕时排掉买前那一根);卖出侧 `<=` 照旧(都在卖前)
    row = (
        _one(conn, _MINUTE_HL_SQL.format(op=">" if after else "<="), {"code": code, "d": d, "t": t})
        or {}
    )
    return _f(row.get("hi")), _f(row.get("lo")), int(row.get("n") or 0)


def _ruler_basket(
    conn: Any, account_id: str, code: str, cycle_seq: int, as_of: Any, *, closed: bool = False
) -> dict[str, Any]:
    """第一把尺同一周期截到 as_of 的最新一行(篮子期内最大 · 票收益)· 读不到 ⇒ {}.

    🔴 评审建议 1(12-03):本作业 16:10 跑、第一把尺 18:05 才写 ⇒ 已了结的周期只认尺子的**终行**(`closed`),读不到 ⇒ 这一格空
    (次日重发近期已了结周期时自愈)—— 不退前一晚的在持行(浮盈 · 篮子最大到前一晚)冒充了结那天的数;在持周期读最近一晚的在持行
    (尺子自己的一对数 · 截到前一晚)。"""
    kinds = ["closed"] if closed else ["open"]
    try:
        with conn.transaction():
            r = _one(
                conn,
                "SELECT ret_pct, basket_max_pct, as_of_date, row_kind FROM trade_ruler_daily WHERE cycle_key = %(k)s "
                "AND row_kind = ANY(%(kinds)s) AND status = 'ok' AND as_of_date <= %(d)s "
                "ORDER BY as_of_date DESC, computed_at DESC LIMIT 1",
                {"k": f"{account_id}:{code}:{cycle_seq}", "d": as_of, "kinds": kinds},
            )
    except Exception:  # noqa: BLE001 · 第一把尺表没建 ⇒ 篮子版那一格空
        return {}
    return r or {}


def classify_origin(
    entries: list[dict[str, Any]] | None,
    decision_meta: dict[str, tuple[str | None, str | None]],
) -> str | None:
    """该周期的 `origin` —— **薄壳**,判据全在 `holdings.classify_origin_from_entries`(订正 ②).

    `decision_meta` = `{decision_id: (source, parent_source)}`(由 `_decision_meta` 一次查完)。
    无建仓 entry ⇒ 返 `None`(该周期连「归不了因」都谈不上,列留空)。

    🔴 **不要在这里补判据** —— 补一句就是第二把尺子。要改口径改 0216 的视图,
    Python 镜像与它的相等由 `test_dec215_origin_readers.py` 的守卫钉住。
    """
    from src.db.holdings import classify_origin_from_entries

    res = classify_origin_from_entries(entries, decision_meta=decision_meta)
    origin = res.get("origin")
    return str(origin) if origin else None


# ══════════════════════ IO 层 ══════════════════════

#: 窗口内的复权行情极值(**前复权** `daily_quotes_qfq` · DEC-212 §1.6 量尺)
_WINDOW_SQL = """
SELECT max(high) AS peak_high,
       max(close) AS peak_close,
       min(low) AS trough_low,
       count(*) AS bars,
       count(*) FILTER (WHERE adj_factor IS NULL) AS bars_no_factor
FROM daily_quotes_qfq
WHERE code = %(code)s AND trade_date >= %(since)s::date AND trade_date <= %(until)s::date
"""

#: 峰值日 / 谷值日(按 close 峰取 —— 与 capture/giveback 的主口径同源)
_PEAK_DAY_SQL = """
SELECT trade_date, close, high, low FROM daily_quotes_qfq
WHERE code = %(code)s AND trade_date >= %(since)s::date AND trade_date <= %(until)s::date
ORDER BY {order} DESC, trade_date ASC LIMIT 1
"""

#: 首次触及兑现价的交易日(按最高价 · 兑现价已换算成前复权口径,见 `_TARGET_RATIO_SQL`)
_TARGET_TOUCH_SQL = """
SELECT min(trade_date) AS touched_on FROM daily_quotes_qfq
WHERE code = %(code)s AND trade_date >= %(since)s::date AND trade_date <= %(until)s::date
  AND high >= %(target)s
"""

_TARGET_RATIO_SQL = """
SELECT qfq_ratio FROM daily_quotes_qfq
WHERE code = %(code)s AND trade_date <= %(on)s::date AND qfq_ratio IS NOT NULL
ORDER BY trade_date DESC LIMIT 1
"""

#: 出场日之后第 N 个交易日的涨幅(相对出场日收盘)
_POST_EXIT_SQL = """
WITH base AS (
    SELECT close FROM daily_quotes_qfq
    WHERE code = %(code)s AND trade_date <= %(exit_day)s::date
    ORDER BY trade_date DESC LIMIT 1
), fwd AS (
    SELECT close, ROW_NUMBER() OVER (ORDER BY trade_date) AS rn
    FROM daily_quotes_qfq
    WHERE code = %(code)s AND trade_date > %(exit_day)s::date
    ORDER BY trade_date LIMIT %(n)s
)
SELECT (SELECT close FROM base) AS base_close,
       (SELECT close FROM fwd WHERE rn = %(n)s) AS fwd_close
"""

#: 峰值日 → 出场日的交易日数
_DAYS_BETWEEN_SQL = """
SELECT count(*) AS n FROM daily_quotes_qfq
WHERE code = %(code)s AND trade_date > %(a)s::date AND trade_date <= %(b)s::date
"""

#: origin 判定输入 —— **逐条按 entry 自己的 `decision_id` 取**(自身 source + parent 指向那条的 source)。
#: 🔴 原来按「同一只票 + 时间窗 + action IN (buy, conditional_buy)」去捞,捞到的可能根本不是
#:    这个周期成交所引的那条决策;而 `parent` 那一半原来完全没取 ⇒ 「照系统裁决执行的」判不出来。
_DECISION_META_SQL = """
SELECT d.decision_id::text AS decision_id,
       d.source::text      AS source,
       p.source::text      AS parent_source
FROM decisions d
LEFT JOIN decisions p ON p.decision_id = d.parent_decision_id
WHERE d.decision_id = ANY(%(ids)s::uuid[])
"""

_ENTRY_TARGET_SQL = """
SELECT (d.target_prices->>'realize_target')::numeric AS realize_target,
       (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date AS locked_on
FROM decisions d
WHERE d.decision_id = ANY(%(ids)s::uuid[])
  AND d.voided_at IS NULL
  AND (d.target_prices->>'realize_target') ~ '^[0-9.]+$'
ORDER BY d.decision_date ASC, d.created_at ASC
LIMIT 1
"""
_CYCLE_TARGET_SQL = """
SELECT (d.target_prices->>'realize_target')::numeric AS realize_target,
       (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date AS locked_on
FROM decisions d
WHERE d.domain = 'stocks' AND d.stock_code = %(code)s
  AND COALESCE(d.account_id, 'main') = %(acct)s
  AND d.voided_at IS NULL
  AND (d.target_prices->>'realize_target') ~ '^[0-9.]+$'
  AND (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date >= %(since)s::date
  AND (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date <= %(until)s::date
ORDER BY d.decision_date ASC, d.created_at ASC
LIMIT 1
"""

_UPSERT_SQL = """
INSERT INTO exit_quality_daily (
    as_of, account_id, code, cycle_seq, cycle_state, opened_on, closed_on,
    entry_vwap, exit_vwap, mfe_high, mfe_close, mfe_on, mae, mae_on,
    capture_ratio, giveback_pct, days_mfe_to_exit,
    post_exit_t5, post_exit_t10, post_exit_t20,
    realize_target, target_touched, target_touched_on, unrealized_at_target,
    origin, measurable, unmeasurable_reason, price_basis, meta,
    capture_vs_basket, basket_max_pct, mfe_mae_basis
) VALUES (
    %(as_of)s, %(account_id)s, %(code)s, %(cycle_seq)s, %(cycle_state)s, %(opened_on)s,
    %(closed_on)s, %(entry_vwap)s, %(exit_vwap)s, %(mfe_high)s, %(mfe_close)s, %(mfe_on)s,
    %(mae)s, %(mae_on)s, %(capture_ratio)s, %(giveback_pct)s, %(days_mfe_to_exit)s,
    %(post_exit_t5)s, %(post_exit_t10)s, %(post_exit_t20)s,
    %(realize_target)s, %(target_touched)s, %(target_touched_on)s, %(unrealized_at_target)s,
    %(origin)s, %(measurable)s, %(unmeasurable_reason)s, %(price_basis)s, %(meta)s,
    %(capture_vs_basket)s, %(basket_max_pct)s, %(mfe_mae_basis)s
)
ON CONFLICT (account_id, code, cycle_seq, as_of) DO UPDATE SET
    cycle_state = EXCLUDED.cycle_state,
    closed_on = EXCLUDED.closed_on,
    entry_vwap = EXCLUDED.entry_vwap, exit_vwap = EXCLUDED.exit_vwap,
    mfe_high = EXCLUDED.mfe_high, mfe_close = EXCLUDED.mfe_close, mfe_on = EXCLUDED.mfe_on,
    mae = EXCLUDED.mae, mae_on = EXCLUDED.mae_on,
    capture_ratio = EXCLUDED.capture_ratio, giveback_pct = EXCLUDED.giveback_pct,
    days_mfe_to_exit = EXCLUDED.days_mfe_to_exit,
    post_exit_t5 = EXCLUDED.post_exit_t5, post_exit_t10 = EXCLUDED.post_exit_t10,
    post_exit_t20 = EXCLUDED.post_exit_t20,
    realize_target = EXCLUDED.realize_target, target_touched = EXCLUDED.target_touched,
    target_touched_on = EXCLUDED.target_touched_on,
    unrealized_at_target = EXCLUDED.unrealized_at_target,
    origin = EXCLUDED.origin, measurable = EXCLUDED.measurable,
    unmeasurable_reason = EXCLUDED.unmeasurable_reason,
    price_basis = EXCLUDED.price_basis, meta = EXCLUDED.meta,
    capture_vs_basket = EXCLUDED.capture_vs_basket, basket_max_pct = EXCLUDED.basket_max_pct,
    mfe_mae_basis = EXCLUDED.mfe_mae_basis
"""


def _one(conn: Any, sql: str, params: dict[str, Any]) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row else None


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _iso(v: Any) -> str | None:
    if v is None:
        return None
    return v.isoformat() if hasattr(v, "isoformat") else str(v)[:10]


def _build_row(
    conn: Any,
    *,
    as_of: date_type,
    account_id: str,
    code: str,
    cycle_seq: int,
    cycle_state: str,
    opened_on: Any,
    closed_on: Any,
    entries: list[dict[str, Any]],
    ledger_gap_n: int,
    live_price: float | None,
    held_shares: float | None,
) -> dict[str, Any]:
    """一个周期 → 一行 `exit_quality_daily` 参数字典(判据全在纯函数层,这里只组装)."""
    since = _iso(opened_on) or as_of.isoformat()
    until = _iso(closed_on) or as_of.isoformat()
    buy = _side_vwap(entries, buy=True)
    sell = _side_vwap(entries, buy=False)
    win = _one(conn, _WINDOW_SQL, {"code": code, "since": since, "until": until}) or {}
    bars = int(win.get("bars") or 0)
    no_factor = int(win.get("bars_no_factor") or 0)
    # 🔴 DEC-212 §1.6 · 因子缺 ⇒ 视图回落原价 ⇒ 本行的价格口径其实是 `raw`,如实标出来。
    #    **禁 COALESCE 回原价还说自己是 qfq** —— 那是把「不知道」写成「知道」。
    price_basis = "raw" if bars and no_factor else "qfq"

    exit_price = sell.vwap if cycle_state == "closed" else live_price
    # 🔴 全盘复盘 12-03 C-2(M030):窗 = 买入成交之后 · 卖出成交之前(买入那天买前的低点 · 卖出那天卖后的低点都不算)
    fm = _fill_moments(conn, entries)
    with conn.cursor(row_factory=dict_row) as _cur:
        _cur.execute(_DAYS_QFQ_SQL, {"code": code, "since": since, "until": until})
        qdays = [dict(r) for r in _cur.fetchall()]
    first_day = qdays[0]["trade_date"] if qdays else None
    last_day = qdays[-1]["trade_date"] if qdays else None
    closed = cycle_state == "closed"
    buy_side = (
        _minute_hl(conn, code, first_day, fm["buy_at"], after=True)
        if fm["buy_at"] is not None and first_day is not None
        else None
    )
    sell_side = (
        _minute_hl(conn, code, last_day, fm["sell_at"], after=False)
        if closed and fm["sell_at"] is not None and last_day is not None
        else None
    )
    ext = window_extremes(
        qdays,
        first_day=first_day,
        last_day=last_day,
        buy_side=buy_side,
        sell_side=sell_side,
        buy_px=fm["buy_px"],
        sell_px=fm["sell_px"],
        closed=closed,
    )
    if ext["basis"] == "legacy":
        ext.update(
            peak_close=_f(win.get("peak_close")),
            peak_high=_f(win.get("peak_high")),
            trough_low=_f(win.get("trough_low")),
        )
    metrics = compute_exit_metrics(
        entry_vwap=buy.vwap,
        exit_price=exit_price,
        peak_close=ext["peak_close"],
        peak_high=ext["peak_high"],
        trough_low=ext["trough_low"],
    )
    if ext["basis"] == "legacy":
        peak_row = _one(
            conn,
            _PEAK_DAY_SQL.format(order="close"),
            {"code": code, "since": since, "until": until},
        )
        trough_row = _one(
            conn,
            _PEAK_DAY_SQL.replace("DESC, trade_date ASC", "ASC, trade_date ASC").format(
                order="low"
            ),
            {"code": code, "since": since, "until": until},
        )
        mfe_on = peak_row.get("trade_date") if peak_row else None
        mae_on = trough_row.get("trade_date") if trough_row else None
    else:
        mfe_on, mae_on = ext["peak_close_day"], ext["trough_day"]
    rb = _ruler_basket(conn, account_id, code, cycle_seq, as_of, closed=closed)
    b_max = _f(rb.get("basket_max_pct"))
    capture_vs_basket = (
        round(float(rb["ret_pct"]) / b_max, 4)
        if b_max is not None and b_max > 0 and rb.get("ret_pct") is not None
        else None
    )

    days_mfe_to_exit = None
    if mfe_on is not None:
        d = _one(conn, _DAYS_BETWEEN_SQL, {"code": code, "a": _iso(mfe_on), "b": until})
        days_mfe_to_exit = int(d.get("n") or 0) if d else None

    target = _cycle_realize_target(
        conn, code=code, account_id=account_id, since=since, until=until, entries=entries
    )
    realize_target = _f((target or {}).get("realize_target"))
    target_touched: bool | None = None
    touched_on = None
    unrealized_at_target: float | None = None
    target_qfq: float | None = None
    target_ratio: float | None = None
    if realize_target is not None:
        # 「到过」只从锁价之后算(ISO 日期串可直接比大小)
        locked_on = _iso((target or {}).get("locked_on"))
        touch_since = max(since, locked_on) if locked_on else since
        # 兑现价换到前复权基(锁价日的 qfq_ratio)· 无因子 ⇒ 比 1(与 price_basis='raw' 同一口径,如实标)
        ratio_row = _one(conn, _TARGET_RATIO_SQL, {"code": code, "on": touch_since}) or {}
        target_ratio = _f(ratio_row.get("qfq_ratio"))
        target_qfq = realize_target * (target_ratio if target_ratio else 1.0)
        t = _one(
            conn,
            _TARGET_TOUCH_SQL,
            {"code": code, "since": touch_since, "until": until, "target": target_qfq},
        )
        touched_on = (t or {}).get("touched_on")
        target_touched = touched_on is not None
        if target_touched:
            # 首触当日**仍未兑现的比例** = 那天还持有多少 ÷ 该周期买入总股数。
            # ⚠️ 用 `cost_basis_history` 逐条重放,不用「现在还剩多少」—— 后者会把
            #    首触之后才发生的减仓算进来,读数会系统性偏低(看着像「兑现得很及时」)。
            unrealized_at_target = _held_fraction_on(entries, _iso(touched_on), buy.shares)

    decision_meta = _decision_meta(conn, entries)

    measurable = True
    reasons: list[str] = []
    if ledger_gap_n > 0:
        measurable = False
        reasons.append(f"ledger_gap_n={ledger_gap_n}(账本缺口 ⇒ 成交均价不可信)")
    if not buy.complete:
        measurable = False
        reasons.append("买入侧有条目缺股数/缺价 ⇒ entry_vwap 不可信")
    if cycle_state == "closed" and not sell.complete:
        measurable = False
        reasons.append("卖出侧有条目缺股数/缺价 ⇒ exit_vwap 不可信")
    if buy.vwap is None:
        measurable = False
        reasons.append("该周期算不出 entry_vwap(无可用买入流水)")
    if cycle_state == "closed" and sell.vwap is None:
        measurable = False
        _closed = (_iso(closed_on) or "")[:10]  # closed_at 可能是 timestamptz ⇒ 只比日期部分
        if _closed and _closed < NEW_CYCLE_SINCE.isoformat():
            reasons.append(
                "DEC-173 前入账形态的历史周期 · cost_basis_history 无任何卖出流水(卖出在 cash_ledger)· "
                "按 #370 裁定 H 不回补 · 不计入新周期门槛 ⇒ exit_vwap / capture / giveback 算不出"
            )
        else:
            reasons.append(
                "新周期已平仓却无任何卖出流水(#370 裁定 H 后新周期必须可测 ⇒ 入账缺陷:卖出应经 record_execution "
                "sell 侧进 cost_basis_history)⇒ exit_vwap / capture / giveback 算不出"
            )

    meta: dict[str, Any] = {
        "short_cycle": bars < SHORT_CYCLE_TD,
        "bars": bars,
        "peak_high_on": _iso(
            (
                _one(
                    conn,
                    _PEAK_DAY_SQL.format(order="high"),
                    {"code": code, "since": since, "until": until},
                )
                or {}
            ).get("trade_date")
        ),
        "held_shares_now": held_shares,
        "live_price": live_price,
        # C-2:MFE / MAE 窗的起止(成交时刻 · 读不到 ⇒ 空 · 口径见 mfe_mae_basis)· 篮子版拿到几成的出处
        "fill_window": {
            "buy_at": _iso(fm["buy_at"]),
            "sell_at": _iso(fm["sell_at"]) if closed else None,
            "buy_minutes": (buy_side or (None, None, 0))[2],
            "sell_minutes": (sell_side or (None, None, 0))[2],
        },
        "basket_capture_from": (
            {"as_of": _iso(rb.get("as_of_date")), "row_kind": rb.get("row_kind")} if rb else None
        ),
    }
    # high 口径的同名值并排放着(DEC-213 §1.4 无法区分 ① —— 两个数永远都在)
    high_metrics = compute_exit_metrics(
        entry_vwap=buy.vwap,
        exit_price=exit_price,
        peak_close=_f(win.get("peak_high")),
        peak_high=_f(win.get("peak_high")),
        trough_low=_f(win.get("trough_low")),
    )
    meta["capture_ratio_by_high"] = high_metrics["capture_ratio"]
    meta["giveback_pct_by_high"] = high_metrics["giveback_pct"]
    if price_basis == "raw":
        meta["qfq_gap"] = f"{no_factor}/{bars} 根缺 adj_factor ⇒ 视图回落原价(DEC-212 §1.6)"
    if target_qfq is not None:
        # `#715` · 兑现价的同基换算留痕:ratio=1 ⇒ 锁价后无除权(或无因子)
        meta["target_qfq"] = round(target_qfq, 4)
        meta["target_qfq_ratio"] = round(target_ratio, 6) if target_ratio else None

    return {
        "as_of": as_of,
        "account_id": account_id,
        "code": code,
        "cycle_seq": cycle_seq,
        "cycle_state": cycle_state,
        "opened_on": _iso(opened_on),
        "closed_on": _iso(closed_on),
        "entry_vwap": buy.vwap,
        "exit_vwap": sell.vwap if cycle_state == "closed" else None,
        "mfe_high": metrics["mfe_high"],
        "mfe_close": metrics["mfe_close"],
        "mfe_on": mfe_on,
        "mae": metrics["mae"],
        "mae_on": mae_on,
        "capture_ratio": metrics["capture_ratio"],
        "giveback_pct": metrics["giveback_pct"],
        "days_mfe_to_exit": days_mfe_to_exit,
        "post_exit_t5": None,
        "post_exit_t10": None,
        "post_exit_t20": None,
        "realize_target": realize_target,
        "target_touched": target_touched,
        "target_touched_on": touched_on,
        "unrealized_at_target": unrealized_at_target,
        "origin": classify_origin(entries, decision_meta),
        "measurable": measurable,
        "unmeasurable_reason": " · ".join(
            reasons
            + (
                [f"永久剔除:{why}"]
                if reasons and (why := permanent_exclusion_reason(account_id, code, cycle_seq))
                else []
            )
        )
        if reasons
        else None,
        "price_basis": price_basis,
        "capture_vs_basket": capture_vs_basket,
        "basket_max_pct": b_max,
        "mfe_mae_basis": ext["basis"],
        "meta": Json(meta),
    }


def _cycle_realize_target(
    conn: Any,
    *,
    code: str,
    account_id: str,
    since: str,
    until: str,
    entries: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """本周期锁定的兑现单键 + 锁价日 · 两档取法见 `_ENTRY_TARGET_SQL` 上方注释 · 没有返 None(不猜)."""
    from src.db.holdings import is_opening_entry

    opening_ids = sorted(
        {
            str(e["decision_id"])
            for e in (entries or [])
            if isinstance(e, dict) and e.get("decision_id") and is_opening_entry(e)
        }
    )
    if opening_ids:
        row = _one(conn, _ENTRY_TARGET_SQL, {"ids": opening_ids})
        if row and row.get("realize_target") is not None:
            return row
    return _one(
        conn,
        _CYCLE_TARGET_SQL,
        {"code": code, "acct": account_id, "since": since, "until": until},
    )


def _decision_meta(
    conn: Any, entries: list[dict[str, Any]]
) -> dict[str, tuple[str | None, str | None]]:
    """{decision_id: (source, parent_source)} · **一次查完**(逐条查会把 16:10 那批 job 拖垮).

    查不到的 id 不进字典 ⇒ `classify_origin_from_entries` 把它算进 `unlinked`
    (归不了因就说归不了因,不静默塞进 owner)。
    """
    ids = sorted(
        {
            str(e["decision_id"])
            for e in (entries or [])
            if isinstance(e, dict) and e.get("decision_id")
        }
    )
    if not ids:
        return {}
    out: dict[str, tuple[str | None, str | None]] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_DECISION_META_SQL, {"ids": ids})
        for r in cur.fetchall():
            out[str(r["decision_id"])] = (r.get("source"), r.get("parent_source"))
    return out


def _held_fraction_on(
    entries: list[dict[str, Any]], day_iso: str | None, total_bought: float
) -> float | None:
    """`day_iso` 收盘时**仍持有**的比例(÷ 该周期买入总股数)· 纯函数 · 算不出返 None."""
    from src.db.holdings import _history_action, is_opening_entry

    if not day_iso or total_bought <= 0:
        return None
    held = 0.0
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        action = _history_action(e)
        if action in _META_ACTIONS:
            continue
        if str(e.get("date") or "")[:10] > day_iso:
            continue
        sh = e.get("quantity_shares")
        if sh is None:
            return None  # 有一笔不知道股数 ⇒ 这个比例算不出(如实,不猜)
        try:
            s = abs(float(sh))
        except (TypeError, ValueError):
            return None
        # 数值补集(订正 ①)· 白名单漏 `conditional_buy` 会把买入当减仓减掉
        held += s if is_opening_entry(e) else -s
    return round(max(0.0, held) / total_bought, 4)


#: 表里的比值 / 百分数列都是 numeric(8,4)(绝对值上限 9999.9999 · 迁移 0170 起);
#: 分母极小(收盘峰刚好高过成本一分钱)时 `capture_ratio` 能算出上万,写不进列 ⇒ 这里封顶并留痕。
#: 为什么封顶而不放宽列:上万倍的兑现率没有读法,它只说明「分母接近 0」,封顶值加 `meta.clamped` 已把这件事说清。
_N84_COLS: tuple[str, ...] = (
    "mfe_high",
    "mfe_close",
    "mae",
    "capture_ratio",
    "giveback_pct",
    "post_exit_t5",
    "post_exit_t10",
    "post_exit_t20",
    "unrealized_at_target",
)
_N84_MAX = 9999.9999


def fit_numeric_cols(row: dict[str, Any]) -> list[str]:
    """把 numeric(8,4) 的列夹到列能装下的范围里,返回被夹的列名(纯函数 · 原地改 `row`).

    `row["meta"]` 是 `Jsonb` 包装(已定稿),所以被夹的列名由调用方记进日志与回执,不回写 meta。
    """
    clamped: list[str] = []
    for col in _N84_COLS:
        v = row.get(col)
        if v is None:
            continue
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if f != f or f in (float("inf"), float("-inf")):  # NaN / 无穷 ⇒ 当缺位
            row[col] = None
            clamped.append(col)
        elif abs(f) > _N84_MAX:
            row[col] = _N84_MAX if f > 0 else -_N84_MAX
            clamped.append(col)
    return clamped


def _upsert_row(conn: Any, row: dict[str, Any]) -> list[str]:
    """写一行(自带保存点):这一行写不进只回滚这一行,不毒掉整批事务(台账 #1350)."""
    clamped = fit_numeric_cols(row)
    with conn.transaction(), conn.cursor() as wcur:
        wcur.execute(_UPSERT_SQL, row)
    return clamped


def run_exit_quality(conn: Any, as_of: date_type | None = None) -> dict[str, Any]:
    """主入口:开仓中每仓一行(open)+ 近期归档周期一行(closed)+ closed 行 tN 回填.

    ⚠️ **显式收 conn**(不走 `@transactional`)· 与 `close_trigger.run_plan_sweep` 同范式:
    集成测试要能注入 `china_invest_test` 直连(铁律 26 同构),而装饰器版本不接受 conn 入参。
    调用方负责 commit —— `job_exit_quality` 走 `db_session()`(退出即 commit)。
    """
    day = as_of or today_cn()
    out = {
        "open_rows": 0,
        "closed_rows": 0,
        "tn_backfilled": 0,
        "unmeasurable": 0,
        "errors": 0,
        "clamped": 0,
    }

    # ── ① 开仓中:每仓每日一行 ──
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT account_id, code, COALESCE(cycle_seq, 1) AS cycle_seq,
                   COALESCE(cycle_opened_at, first_added_at) AS opened_on,
                   COALESCE(ledger_gap_n, 0) AS ledger_gap_n,
                   cost_basis_history, current_price, quantity_shares
            FROM holdings WHERE closed_at IS NULL
            """
        )
        open_rows = [dict(r) for r in cur.fetchall()]
    for h in open_rows:
        try:
            with conn.transaction():  # 保存点:算这一行时的查询出错也只回滚这一行
                row = _build_row(
                    conn,
                    as_of=day,
                    account_id=str(h["account_id"]),
                    code=str(h["code"]),
                    cycle_seq=int(h["cycle_seq"]),
                    cycle_state="open",
                    opened_on=h.get("opened_on"),
                    closed_on=None,
                    entries=list(h.get("cost_basis_history") or []),
                    ledger_gap_n=int(h.get("ledger_gap_n") or 0),
                    live_price=_f(h.get("current_price")),
                    held_shares=_f(h.get("quantity_shares")),
                )
            out["clamped"] += len(_upsert_row(conn, row))
            out["open_rows"] += 1
            out["unmeasurable"] += 0 if row["measurable"] else 1
        except Exception as e:  # noqa: BLE001 · 单仓失败不拖垮整批,但必须计数(红线 9)
            out["errors"] += 1
            logger.warning(f"exit_quality · {h.get('code')} open 行失败 · {type(e).__name__}: {e}")

    # ── ② 近期归档周期:一行终态 ──
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT account_id, code, cycle_seq, opened_at AS opened_on, closed_at,
                   COALESCE(ledger_gap_n, 0) AS ledger_gap_n, cost_basis_history
            FROM holding_cycles
            WHERE closed_at >= %(since)s::date
            ORDER BY closed_at
            """,
            {"since": day - _days(CLOSED_BACKFILL_DAYS)},
        )
        closed = [dict(r) for r in cur.fetchall()]
    for c in closed:
        try:
            with conn.transaction():  # 保存点(同上)
                row = _build_row(
                    conn,
                    as_of=day,
                    account_id=str(c["account_id"]),
                    code=str(c["code"]),
                    cycle_seq=int(c["cycle_seq"]),
                    cycle_state="closed",
                    opened_on=c.get("opened_on"),
                    closed_on=c.get("closed_at"),
                    entries=list(c.get("cost_basis_history") or []),
                    ledger_gap_n=int(c.get("ledger_gap_n") or 0),
                    live_price=None,
                    held_shares=0.0,
                )
            exit_day = _iso(c.get("closed_at"))
            with conn.transaction():  # 保存点(同上)
                for n in POST_EXIT_TN:
                    r = _one(
                        conn, _POST_EXIT_SQL, {"code": c["code"], "exit_day": exit_day, "n": n}
                    )
                    base, fwd = _f((r or {}).get("base_close")), _f((r or {}).get("fwd_close"))
                    if base and fwd:
                        row[f"post_exit_t{n}"] = round((fwd / base - 1.0) * 100.0, 4)
                        out["tn_backfilled"] += 1
            out["clamped"] += len(_upsert_row(conn, row))
            out["closed_rows"] += 1
            out["unmeasurable"] += 0 if row["measurable"] else 1
        except Exception as e:  # noqa: BLE001 · 同上
            out["errors"] += 1
            logger.warning(
                f"exit_quality · {c.get('code')} closed 行失败 · {type(e).__name__}: {e}"
            )
    logger.info(
        f"exit_quality · {day} · open {out['open_rows']} / closed {out['closed_rows']} · "
        f"tN 回填 {out['tn_backfilled']} · 不可度量 {out['unmeasurable']} · 失败 {out['errors']}"
        f" · 比值封顶 {out['clamped']} 格"
        f" · 🔴 基线 n=20 距峰回吐均 12.7/sd 9.1 ⇒ MDE≈5.6pp ⇒ **≥20 个新周期再判**(铁律 42.1)"
    )
    return out


SELL_BATCH_POST_TN = (5, 10, 20)

_BATCH_SOURCE_SQL = """
SELECT code, COALESCE(cycle_opened_at, first_added_at)::date AS opened_on, cycle_seq, cost_basis_history,
       'open' AS cycle_state
FROM holdings WHERE closed_at IS NULL AND cost_basis_history IS NOT NULL
UNION ALL
SELECT code, opened_at::date AS opened_on, cycle_seq, cost_basis_history, 'closed' AS cycle_state
FROM holding_cycles WHERE cost_basis_history IS NOT NULL
"""

_BATCH_FWD_SQL = """
SELECT close FROM daily_quotes_qfq
WHERE code = %(code)s AND trade_date > %(d)s::date
ORDER BY trade_date LIMIT %(n)s
"""


def sell_batch_rows(
    conn: Any, *, days_back: int = 365, as_of: date_type | None = None
) -> list[dict[str, Any]]:
    """每一笔卖出一行(按批次出场尺 · 读时现算不落表)· 卖出日在 `as_of − days_back` 之后的才算."""
    from datetime import timedelta

    from src.db.holdings import is_opening_entry

    today = as_of or today_cn()
    since = today - timedelta(days=int(days_back))
    out: list[dict[str, Any]] = []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_BATCH_SOURCE_SQL)
        cycles = [dict(r) for r in cur.fetchall()]
        for cyc in cycles:
            code = str(cyc["code"])
            opened_on = cyc.get("opened_on")
            for e in cyc.get("cost_basis_history") or []:
                if not isinstance(e, dict) or is_opening_entry(e):
                    continue
                price = _f(e.get("price"))
                try:
                    d = date_type.fromisoformat(str(e.get("date"))[:10])
                except ValueError:
                    continue
                if price is None or price <= 0 or d < since or d > today:
                    continue
                ratio = _one(conn, _TARGET_RATIO_SQL, {"code": code, "on": d}) or {}
                qr = _f(ratio.get("qfq_ratio")) or 1.0
                sell_q = price * qr
                # 🔴 评审建议 3(12-03):批次尺的峰值只取**卖出之前**的收盘(开仓日 → 卖出日前一天)—— 卖出那天的收盘在卖出之后
                #    (上午卖、收盘创新高 ⇒ 回吐被夸大)· 与周期尺 `window_extremes` 同一条(卖出日收盘不进收盘峰 · 行为表 C-2 M030)·
                #    `reflections._BATCH_GIVEBACK_SCALAR` 是同一把尺(同批改)
                win = (
                    _one(
                        conn,
                        _WINDOW_SQL,
                        {"code": code, "since": opened_on or d, "until": d - timedelta(days=1)},
                    )
                    or {}
                )
                peak = _f(win.get("peak_close"))
                row: dict[str, Any] = {
                    "code": code,
                    "sell_date": d.isoformat(),
                    "sell_price": price,
                    "action": str(e.get("action") or ""),
                    "cycle_state": cyc.get("cycle_state"),
                    "cycle_seq": cyc.get("cycle_seq"),
                    "cycle_opened_on": _iso(opened_on),
                    "peak_close_qfq": peak,
                    "giveback_pct": (
                        round((peak - sell_q) / peak * 100.0, 4) if peak and peak > 0 else None
                    ),
                }
                for n in SELL_BATCH_POST_TN:
                    cur.execute(_BATCH_FWD_SQL, {"code": code, "d": d, "n": n})
                    fwd = cur.fetchall()
                    fc = _f(dict(fwd[-1]).get("close")) if len(fwd) == n else None
                    row[f"post_exit_t{n}"] = round((fc / sell_q - 1.0) * 100.0, 4) if fc else None
                out.append(row)
    out.sort(key=lambda r: (r["sell_date"], r["code"]), reverse=True)
    return out


def summarize_sell_batches(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """按批次尺的读数(纯函数):n · 回吐中位 / 均值 · 卖后 tN 中位与「卖后还涨」占比 —— 只报读数不判."""
    import statistics

    def _med(xs: list[float]) -> float | None:
        return round(statistics.median(xs), 2) if xs else None

    gb = [float(r["giveback_pct"]) for r in rows if r.get("giveback_pct") is not None]
    out: dict[str, Any] = {
        "n": len(rows),
        "giveback_n": len(gb),
        "giveback_median": _med(gb),
        "giveback_mean": round(sum(gb) / len(gb), 2) if gb else None,
    }
    for n in SELL_BATCH_POST_TN:
        xs = [float(r[f"post_exit_t{n}"]) for r in rows if r.get(f"post_exit_t{n}") is not None]
        out[f"post_exit_t{n}_n"] = len(xs)
        out[f"post_exit_t{n}_median"] = _med(xs)
        out[f"post_exit_t{n}_up_share"] = (
            round(sum(1 for x in xs if x > 0) / len(xs), 3) if xs else None
        )
    return out


def _days(n: int) -> Any:
    from datetime import timedelta

    return timedelta(days=n)


#: 证据包持仓段的一行(读方之一 · 文案单一生成口 —— 三处读方不许各拼一份)
EVIDENCE_LINE_KEYS = ("giveback_pct", "mfe_close", "realize_target", "capture_ratio")


def render_exit_quality_line(row: dict[str, Any], live_price: float | None = None) -> str:
    """证据包持仓段的「距 MFE −x% · 已回吐 y% · 距目标 z%」一行(DEC-213 §1.4 读方①).

    取不到的项如实写「—」**不省略**:省略之后读的人分不出「没回吐」和「没算出来」。
    """
    if not row:
        return "出场质量:本仓今日无快照(exit_quality 未跑 / 该仓今日新建)"
    parts: list[str] = []
    gb = _f(row.get("giveback_pct"))
    parts.append(f"已回吐 {gb:.1f}%" if gb is not None else "已回吐 —")
    mfe = _f(row.get("mfe_close"))
    parts.append(f"曾到过 +{mfe:.1f}%(收盘口径)" if mfe is not None else "曾到过 —")
    tgt, lp = _f(row.get("realize_target")), _f(live_price)
    if tgt and lp:
        parts.append(f"距兑现价 {tgt} 还差 {(tgt / lp - 1) * 100:+.1f}%")
    elif tgt:
        parts.append(f"兑现价 {tgt}(现价缺)")
    else:
        parts.append("兑现价 —(未锁定 · 交 S1 补建)")
    cap = _f(row.get("capture_ratio"))
    if cap is not None:
        parts.append(f"capture {cap:.2f}")
    if not row.get("measurable", True):
        parts.append(f"⚠️ 不可度量:{row.get('unmeasurable_reason') or '未记原因'}")
    return "出场质量:" + " · ".join(parts)


def latest_exit_quality_rows(conn: Any, *, as_of: date_type | None = None) -> dict[str, dict]:
    """{(code): 最新一行 open 快照} · 证据包读方用(缺行返空 dict,不造行).

    🔴 2026-10-12(第 ① 场监控):先取每票**最新一行(不分态)**再留 open —— 原写法先滤 open 再取最新,
    已清仓的票(XXXXXX 10-09 closed 行在,10-08 open 行仍是「最新 open」)会以「持仓」身份
    印进证据包「持仓出场质量」段,庭读到一只已不存在的持仓。
    """
    day = as_of or today_cn()
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT * FROM (
                SELECT DISTINCT ON (account_id, code) account_id, code, as_of, cycle_state,
                       giveback_pct, mfe_close, capture_ratio, realize_target, target_touched,
                       measurable, unmeasurable_reason
                FROM exit_quality_daily
                WHERE as_of <= %(d)s
                ORDER BY account_id, code, as_of DESC, cycle_seq DESC
            ) latest
            WHERE cycle_state = 'open'
            """,
            {"d": day},
        )
        return {str(r["code"]): dict(r) for r in cur.fetchall()}


@scheduled_job(
    trigger="cron",
    operation="exit_quality",
    trading_day_only=True,
    hour=16,
    minute=10,  # payoff_ledger 16:05 之后(同源口径同窗数据 · DEC-213 §1.4)
    day_of_week="mon-fri",
)
def job_exit_quality() -> dict[str, Any]:
    """每交易日 16:10 · 出场质量快照(DEC-213 §1.4 · 常驻量尺)."""
    from src.db.job_receipts import note_receipt  # noqa: PLC0415 · 与别的作业同写法:体内自报回执

    with db_session() as conn:
        out = run_exit_quality(conn)
    rows = int(out["open_rows"]) + int(out["closed_rows"])
    # 台账 #1350:有行失败 / 一行没写成 ⇒ 回执不许再是「成功 · 行数空」—— 如实报行数与降级
    note_receipt(
        rows_written=rows,
        covers_date=today_cn(),
        degraded=bool(out["errors"]) or None,
        errors=int(out["errors"]),
        clamped=int(out["clamped"]),
    )
    return out


__all__ = [
    "EVIDENCE_LINE_KEYS",
    "POST_EXIT_TN",
    "SHORT_CYCLE_TD",
    "classify_origin",
    "compute_exit_metrics",
    "job_exit_quality",
    "latest_exit_quality_rows",
    "render_exit_quality_line",
    "run_exit_quality",
]
