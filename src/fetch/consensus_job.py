"""一致看多形态日表 job(DEC-289 W6 · 0-LLM · 20:05 + 22:05 重算 · 只印读数不进闸)

判据与形态定义在 `src/analytics/consensus.py`(纯函数 · 单一真相);本模块只做:取数 → 拼读数 → 组装 → 幂等写
`stock_consensus_daily`(迁移 0308)· 历史回补(`scripts/backfill_consensus.py`)与夜里**同一条计算路径**。

## 宇宙(两条口径,交集是「在场」层)

- 夜里:`chip_persona.select_persona_universe` ∪ `game_state.load_universe`(候选面 · 持仓 · 方向 key_stocks · 主线页成员 ·
  活腿 · 未终结预案 · 当日资格单 · 当晚预裁候选面)∪ 当日涨跌停池 ∪ **近 `IN_PLAY_LOOKBACK_TD` 个交易日收盘封过涨停的票**
- 回补:当日涨跌停池 ∪ 在场层 ∪ 当日 `chip_persona_daily` 行 ∪ 当日 `stock_game_state_daily` 行(这些是能从 PG 复原的历史宇宙)
- 两边都只落**当日真成交**的票(停牌日 `daily_quotes` 也有行 · OHLC 0 或 = 昨收 · 量空 ⇒ 不落行)

## 读数只用长历史原始表(W7 才有历史可校准)

| 读数 | 表 | 覆盖(现查 @2026-10-16 13:3x 北京) |
|---|---|---|
| 换手 / 流通市值 | `daily_basic_daily` | 2024-01-02 起 |
| 封板态 / 开板 / 封单 | `limit_list_daily` | 2024-01-02 起 |
| 价量 / 均价(成交额 ÷ 成交量) | `daily_quotes` | 2024-01-02 起 |
| 游资席位 | `hot_money_detail_ts`(2023-01 起)∪ `hot_money_detail`(iFinD · 2026-06-05 起 · 同席同日 iFinD 优先) | |
| 机构 / 外资席位 | `lhb_inst`(2026-06-05 起)· 大宗 `block_trade_history`(2026-04-20 起) | 窗起点早于 `lhb_inst` 覆盖 ⇒ 机构 / 外资净额 = None(不是 0) |
| 融资 | `margin_detail_daily` | 2024-08-13 起 · 非两融标的 = None |
| 散户接盘度四件 | 融资买入占比(同上)· 户数 `shareholders_history`(2025-03 起)· 人气榜 `hot_rank_daily` ths(2026-06-16 起 · 榜长 5,000)· 热搜 `hot_keywords_daily`(2026-09-30 起) | 缺件如实 · 计分函数 = `game_state.retail_absorb`(同一归一)· 🔴 唯一不同:人气件先按榜长缩放(见下) |

🔴 **人气件刻度(与 `stock_game_state_daily.retail_absorb_score` 的唯一差别 · 10-16 现查)**:官方归一「5 日名次上升 ±50 格 ⇒ 0 / 1」
是按百名榜写的,而 `hot_rank_daily` ths 榜长自 06-16 起恒 5,000 —— 10-09 → 10-15 全榜 5 日名次变动中位 |Δ| = 300 格、
**89% 的票 |Δ| ≥ 50 ⇒ 这一件对绝大多数票是 0 / 1 抛硬币**,接盘度 5 日跳升 ≥30 分位点在混池回放里命中 23%(09-15~10-15 · 20,009 行)。
本表先把名次差换成「榜长的几成」再交同一个归一函数(`analytics.consensus.hot_rank_scaled_delta` · 半个榜 ⇒ 饱和,保留原意「半个榜 = 满格」);
官方那一列是总控 / 写口在读的(C7 / C8 · 游资出口日 L-2 的 `retail_absorb_delta`),**本模块不动它** —— 已写进回执「要总控做」。
| ⓔ 主线派发确认 | `market_mainline_daily`(2026-09-15 起)经 `direction_phase_leg_guard.load_split_states` | 当日无主线行 ⇒ ⓔ = None |

🔴 身份窗口径与 `game_state` 一致:「20 日」= [D 往前第 20 个交易日, D] 闭区间(21 个交易日)· 「5 日」同理;
`game_state` 的被动盘(ETF 篮子)这里**不算**(历史复原不了)⇒ 回补与夜里同口径;`game_state.buyer_20d` 原值并排落在
`form_basis` 的 `gs_b20`(有行才落)。

## 时刻(现查 `docs/generated/JOBS.md` @2026-10-15 23:11 生成件)

上游:涨停池 16:05(+ 19:35 / 19:45 重试)· 龙虎榜 19:00 · 游资 19:40 · 融资 19:40 · 热搜 19:52 · 博弈 19:57 · 主线终版 20:02 ·
画像 20:03 ⇒ **本 job 20:05** ⇒ 证据包 20:08 读(`render_consensus_lines`)。主线终版只早 3 分钟、画像与本 job 并行:
ⓔ 读不到当日主线行时如实 None;**22:05 重算一遍**(22:00 博弈重算之后 · 研判场终稿后 pack_refresh 重建证据包读到的是这一遍)。
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.analytics import consensus as cs
from src.core.logging import get_logger
from src.core.reading_calibers import MIN_PLAUSIBLE_HOLDERS
from src.core.time_utils import today_cn
from src.db.lhb_pg import (
    INST_SEAT,
    WINDOW_LOOKBACK_TD,
    counted_lhb_rows,
    dedupe_seat_rows,
    seat_identity,
    seat_key,
)
from src.db.pool import db_session
from src.fetch.game_state import identity_gap_note, lhb_identity_nets, retail_absorb
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 一次回补算多少个交易日(取数窗 = 这些天 + 回看)
BACKFILL_CHUNK_TD = 20
#: 回看(市场交易日):常态换手窗 + 1(前一日读数也要常态)+ 1
BAR_LOOKBACK_TD = cs.TURN_BASELINE_LOOKBACK_TD + 2
#: 身份 / 融资回看:20 日窗 + 前一日 + 5 日跳升(融资买入占比要 5 日前那天的 20 日窗)
FLOW_LOOKBACK_TD = cs.IDENTITY_WINDOW_LONG_TD + cs.RETAIL_JUMP_TD + 2

_IDENT_KEYS = ("inst", "hotmoney", "foreign", "margin_retail")


# ════════════════════════════════════════════════════════════════
# 日历 · 覆盖起点
# ════════════════════════════════════════════════════════════════


def market_days(conn: Any, d_from: date, d_to: date) -> list[date]:
    """[d_from, d_to] 的市场交易日(按 `daily_quotes` 的日期 · 与 game_state 同源)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT trade_date AS d FROM daily_quotes WHERE trade_date BETWEEN %s AND %s ORDER BY 1",
            (d_from, d_to),
        )
        return [r["d"] for r in cur.fetchall()]


def days_back(conn: Any, d: date, n: int) -> date:
    """d 往前第 n 个交易日(不够取最早)."""
    # 🔴 下界必须有界:不带下界的 DISTINCT 会扫 d 之前全部行情(回补到 2026 年每天 ~360 万行 · 10-16 实测单日 13 s)
    lo = d - timedelta(days=int(n * 2) + 30)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT trade_date AS d FROM daily_quotes WHERE trade_date BETWEEN %s AND %s "
            "ORDER BY 1 DESC LIMIT %s",
            (lo, d, n + 1),
        )
        rows = cur.fetchall()
    return rows[-1]["d"] if rows else d - timedelta(days=int(n * 1.5) + 1)


def resolve_trade_date(conn: Any, d: date) -> date:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT MAX(trade_date) AS d FROM daily_quotes WHERE trade_date <= %s", (d,))
        row = cur.fetchone()
    return row["d"] if row and row["d"] else d


def table_exists(conn: Any, table: str) -> bool:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT to_regclass(%s) AS t", (f"public.{table}",))
        row = cur.fetchone()
    return bool(row and row["t"])


@dataclass(frozen=True)
class Coverage:
    """各源覆盖起点(窗起点早于它 ⇒ 该身份净额 = None,不当 0)."""

    lhb_inst: date | None
    margin: date | None


def load_coverage(conn: Any) -> Coverage:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT (SELECT MIN(trade_date) FROM lhb_inst) AS lhb, (SELECT MIN(trade_date) FROM margin_detail_daily) AS mg"
        )
        r = cur.fetchone() or {}
    return Coverage(lhb_inst=r.get("lhb"), margin=r.get("mg"))


# ════════════════════════════════════════════════════════════════
# 宇宙
# ════════════════════════════════════════════════════════════════


def in_play_codes(conn: Any, d: date) -> dict[str, str]:
    """当日涨跌停池 ∪ 近 IN_PLAY_LOOKBACK_TD 个交易日收盘封过涨停的票(历史可复原)."""
    start = days_back(conn, d, cs.IN_PLAY_LOOKBACK_TD - 1)
    out: dict[str, str] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code, limit_status FROM limit_list_daily WHERE trade_date = %s", (d,))
        for r in cur.fetchall():
            out.setdefault(str(r["code"]), f"limit_pool:{r['limit_status']}")
        cur.execute(
            "SELECT DISTINCT code FROM limit_list_daily WHERE trade_date BETWEEN %s AND %s AND limit_status = 'U'",
            (start, d),
        )
        for r in cur.fetchall():
            out.setdefault(str(r["code"]), "in_play")
    return out


def historical_universe(conn: Any, d: date) -> dict[str, str]:
    """回补宇宙:在场层 ∪ 当日画像行 ∪ 当日博弈行."""
    uni = in_play_codes(conn, d)
    with conn.cursor(row_factory=dict_row) as cur:
        for sql, src in (
            ("SELECT code FROM chip_persona_daily WHERE trade_date = %s", "persona"),
            ("SELECT code FROM stock_game_state_daily WHERE trade_date = %s", "game_state"),
        ):
            cur.execute(sql, (d,))
            for r in cur.fetchall():
                uni.setdefault(str(r["code"])[:6], src)
    return uni


@contextmanager
def _dict_rows(conn: Any) -> Iterator[Any]:
    """借用连接时临时切 dict_row(`select_persona_universe` / `load_universe` 按 r["code"] 取值 · MCP 侧连接可能是 tuple)."""
    prev = conn.row_factory
    conn.row_factory = dict_row
    try:
        yield conn
    finally:
        conn.row_factory = prev


def nightly_universe(conn: Any, d: date) -> dict[str, str]:
    """夜里宇宙:画像宇宙 ∪ 博弈宇宙(候选面 / 持仓 / 方向 / 主线 / 活腿 / 预案 / 资格单 / 预裁面)∪ 在场层.

    任一源读失败只少这一源(savepoint 隔离 · 不毁宇宙 · 留痕)。
    """
    uni: dict[str, str] = {}
    try:
        from src.fetch.chip_persona import select_persona_universe

        with conn.transaction(), _dict_rows(conn) as c:
            for u in select_persona_universe(c):
                if u.get("code"):
                    uni.setdefault(str(u["code"])[:6], "persona_universe")
    except Exception as e:  # noqa: BLE001 · 一源失败只少一源
        logger.warning(f"consensus · 画像宇宙读取失败 · {type(e).__name__}: {e!s:.120}")
    try:
        from src.fetch.game_state import load_universe

        with conn.transaction(), _dict_rows(conn) as c:
            for code, src in load_universe(c, d).items():
                uni.setdefault(code, src)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"consensus · 博弈宇宙读取失败 · {type(e).__name__}: {e!s:.120}")
    for code, src in in_play_codes(conn, d).items():
        uni.setdefault(code, src)
    return uni


# ════════════════════════════════════════════════════════════════
# 取数(一个时间块 · 一次按 code = ANY 取齐)
# ════════════════════════════════════════════════════════════════


@dataclass
class ChunkData:
    days: list[date]  # 市场交易日(含回看)升序
    bars: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # 只含真成交日 · 升序
    #: 龙虎榜原始席位行(含 reason · 未判算数 · 未去重)· 读用 `lhb_counted`
    lhb: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))
    #: 判「哪几张榜算数」用的交易日(含覆盖期回看 · `lhb_pg.counted_lhb_keys`)
    lhb_days: list[date] = field(default_factory=list)
    lhb_memo: dict[tuple[str, date], tuple[list[dict[str, Any]], set[tuple[date, str]]]] = field(
        default_factory=dict
    )
    hm: dict[str, dict[tuple[date, str], tuple[str, float | None]]] = field(
        default_factory=lambda: defaultdict(dict)
    )
    block: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))
    margin: dict[str, dict[date, tuple[float, float]]] = field(
        default_factory=lambda: defaultdict(dict)
    )
    amount: dict[str, dict[date, float]] = field(default_factory=lambda: defaultdict(dict))
    hot_rank: dict[str, dict[date, int]] = field(default_factory=lambda: defaultdict(dict))
    hot_rank_n: dict[date, int] = field(default_factory=dict)  # 当日人气榜长度(max 名次)
    holders: dict[str, list[tuple[date, float]]] = field(default_factory=lambda: defaultdict(list))
    keywords: dict[str, dict[date, float]] = field(default_factory=lambda: defaultdict(dict))
    gs_buyer: dict[tuple[str, date], str] = field(default_factory=dict)

    def idx(self, d: date) -> int | None:
        try:
            return self.days.index(d)
        except ValueError:
            return None

    def back(self, d: date, n: int) -> date | None:
        i = self.idx(d)
        if i is None or i - n < 0:
            return None
        return self.days[i - n]


def _f(v: Any) -> float | None:
    return cs._f(v)


def load_chunk(conn: Any, codes: list[str], target_from: date, target_to: date) -> ChunkData:
    bar_from = days_back(conn, target_from, BAR_LOOKBACK_TD)
    flow_from = days_back(conn, target_from, FLOW_LOOKBACK_TD)
    data = ChunkData(days=market_days(conn, bar_from, target_to))
    if not codes:
        return data
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT q.code, q.trade_date, q.open, q.high, q.low, q.close, q.volume, q.amount, "
            "b.turnover_rate AS turnover, b.float_share, b.circ_mv_yi, l.limit_status AS lim, l.open_times, l.fd_amount, l.float_mv "
            "FROM daily_quotes q "
            "LEFT JOIN daily_basic_daily b ON b.code = q.code AND b.trade_date = q.trade_date "
            "LEFT JOIN limit_list_daily l ON l.code = q.code AND l.trade_date = q.trade_date "
            "WHERE q.code = ANY(%s) AND q.trade_date BETWEEN %s AND %s ORDER BY q.code, q.trade_date",
            (codes, bar_from, target_to),
        )
        bars: dict[str, list[dict[str, Any]]] = defaultdict(list)
        last_float: dict[str, float] = {}
        for r in cur.fetchall():
            row = dict(r)
            c = str(row["code"])
            if row.get("amount") is not None:
                data.amount[c][row["trade_date"]] = float(row["amount"] or 0)
            fs = _f(row.get("float_share"))
            if fs and fs > 0:
                last_float[c] = fs
            # 🔴 估值表当日缺(10-16 iFinD 配额烧穿:`daily_basic_daily` 周五缺到周一 06:30)⇒ 换手 = 成交量 ÷ 最近一次流通股本 × 100
            #    (与 iFinD 换手同式:605058 10-15 21,909,172 ÷ 142,929,012 = 15.329% vs 表内 15.3287)· 标 turnover_src=derived
            row["turnover_src"] = "basic" if row.get("turnover") is not None else None
            if row.get("turnover") is None and c in last_float and _f(row.get("volume")):
                row["turnover"] = round(float(row["volume"]) / last_float[c] * 100.0, 4)
                row["turnover_src"] = "derived"
            if cs.is_traded(row):
                bars[c].append(row)
        data.bars = dict(bars)
        # 🔴 2026-11-23(台账 #1250 ①):原始行照存(含 reason · 起点再往前 `WINDOW_LOOKBACK_TD` 天看覆盖期)· 哪几张榜算数
        #    在用到那一天时按 as-of 判(`lhb_counted` · 重叠链「只算最新一张」逐日回算不前视)· 与 `game_state` 同一判法
        lhb_from = days_back(conn, target_from, FLOW_LOOKBACK_TD + WINDOW_LOOKBACK_TD)
        data.lhb_days = market_days(conn, lhb_from, target_to)
        cur.execute(
            "SELECT code, trade_date, exalter, buy, sell, net_buy, reason FROM lhb_inst "
            "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s ORDER BY trade_date",
            (codes, lhb_from, target_to),
        )
        for r in cur.fetchall():
            data.lhb[str(r["code"])].append(dict(r))
        cur.execute(
            "SELECT code, trade_date, hm_name, hm_orgs, net_amount, 0 AS pri FROM hot_money_detail "
            "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s "
            "UNION ALL SELECT code, trade_date, hm_name, hm_orgs, net_amount, 1 AS pri FROM hot_money_detail_ts "
            "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s ORDER BY pri",
            (codes, flow_from, target_to, codes, flow_from, target_to),
        )
        for r in cur.fetchall():
            k = (r["trade_date"], seat_key(r["hm_orgs"]))
            data.hm[str(r["code"])].setdefault(k, (str(r["hm_name"] or ""), _f(r["net_amount"])))
        cur.execute(
            "SELECT code, trade_date, deal_amount, buyer_dept, seller_dept FROM block_trade_history "
            "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s",
            (codes, flow_from, target_to),
        )
        for r in cur.fetchall():
            data.block[str(r["code"])].append(dict(r))
        cur.execute(
            "SELECT code, trade_date, rzmre, rzche FROM margin_detail_daily "
            "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s",
            (codes, flow_from, target_to),
        )
        for r in cur.fetchall():
            data.margin[str(r["code"])][r["trade_date"]] = (
                _f(r["rzmre"]) or 0.0,
                _f(r["rzche"]) or 0.0,
            )
        cur.execute(
            "SELECT LEFT(ts_code, 6) AS code, trade_date, hot_rank FROM hot_rank_daily "
            "WHERE market = 'ths' AND trade_date BETWEEN %s AND %s AND LEFT(ts_code, 6) = ANY(%s)",
            (flow_from, target_to, codes),
        )
        for r in cur.fetchall():
            if r["hot_rank"] is not None:
                data.hot_rank[str(r["code"])][r["trade_date"]] = int(r["hot_rank"])
        cur.execute(
            "SELECT trade_date, MAX(hot_rank) AS n FROM hot_rank_daily "
            "WHERE market = 'ths' AND trade_date BETWEEN %s AND %s GROUP BY trade_date",
            (flow_from, target_to),
        )
        for r in cur.fetchall():
            if r["n"]:
                data.hot_rank_n[r["trade_date"]] = int(r["n"])
        cur.execute(
            "SELECT code, snapshot_date, shareholders_count FROM shareholders_history "
            # 2026-10-31 · 名册口径的户数(< 200)不是户数 ⇒ 不进 `holders_delta_pct`(`reading_calibers.MIN_PLAUSIBLE_HOLDERS`)
            f"WHERE code = ANY(%s) AND snapshot_date <= %s AND shareholders_count >= {MIN_PLAUSIBLE_HOLDERS} "
            "ORDER BY code, snapshot_date",
            (codes, target_to),
        )
        for r in cur.fetchall():
            data.holders[str(r["code"])].append(
                (r["snapshot_date"], float(r["shareholders_count"]))
            )
        cur.execute(
            "SELECT code, trade_date, SUM(hot) AS heat FROM hot_keywords_daily "
            "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s GROUP BY code, trade_date",
            (codes, flow_from, target_to),
        )
        for r in cur.fetchall():
            data.keywords[str(r["code"])][r["trade_date"]] = float(r["heat"] or 0)
        cur.execute(
            "SELECT code, trade_date, buyer_20d FROM stock_game_state_daily "
            "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s",
            (codes, target_from, target_to),
        )
        for r in cur.fetchall():
            if r["buyer_20d"]:
                data.gs_buyer[(str(r["code"]), r["trade_date"])] = str(r["buyer_20d"])
    return data


# ════════════════════════════════════════════════════════════════
# 拼读数(纯 · 给定 ChunkData)
# ════════════════════════════════════════════════════════════════


def _bar_index(bars: list[dict[str, Any]], d: date) -> int | None:
    for i in range(len(bars) - 1, -1, -1):
        if bars[i]["trade_date"] == d:
            return i
        if bars[i]["trade_date"] < d:
            return None
    return None


def readings_at(data: ChunkData, code: str, d: date) -> dict[str, Any] | None:
    """本票 d 日读数(d 当日无成交 ⇒ None)· 常态与前 5 日换手只看 d 之前的成交日."""
    bars = data.bars.get(code) or []
    i = _bar_index(bars, d)
    if i is None:
        return None
    floor_d = data.back(d, cs.TURN_BASELINE_LOOKBACK_TD) or (data.days[0] if data.days else d)
    hist = [b for b in bars[:i] if b["trade_date"] >= floor_d]
    base, base_n = cs.turnover_baseline(hist)
    prev5 = [float(b["turnover"]) for b in bars[max(0, i - 5) : i] if b.get("turnover") is not None]
    prev_close = _f(bars[i - 1]["close"]) if i >= 1 else None
    r = cs.day_readings(bars[i], prev_close, base, prev5, code)
    r["_base_n"] = base_n
    r["_has_turnover"] = bars[i].get("turnover") is not None
    r["_turnover_src"] = bars[i].get("turnover_src")
    r["_has_limit_row"] = bars[i].get("lim") is not None
    r["_prev_traded"] = i >= 1
    return r


def lhb_counted(
    data: ChunkData, code: str, d: date
) -> tuple[list[dict[str, Any]], set[tuple[date, str]]]:
    """截至 d 这只票算数的龙虎榜席位行(已去重)+ 只在不算数的榜上的席位键 {(日, 席位)}(派系表不许拿它们补).

    哪几张榜算数只经 `lhb_pg.counted_lhb_rows`(台账 #1250 ① · 同一天的买卖额只算一次)· 按 as-of = d 判
    (重叠链「只算最新一张」⇒ 回补一块里逐日算,d 之后的三日榜不许影响 d 这一天)。
    """
    key = (code, d)
    got = data.lhb_memo.get(key)
    if got is None:
        kept, dropped = counted_lhb_rows(data.lhb.get(code, []), data.lhb_days, as_of=d)
        got = (dedupe_seat_rows(kept), {(dd, sk) for (_c, dd, sk) in dropped})
        data.lhb_memo[key] = got
    return got


def window_nets(
    data: ChunkData,
    code: str,
    w_start: date,
    d: date,
    cov: Coverage,
    gaps: list[tuple[Any, str, str]] | None = None,
) -> dict[str, float | None]:
    """[w_start, d] 四路身份净额(元)· 规则与 `game_state.compute_stock_rows` ③ 同(被动盘不算)·
    派系表有、明细没有的席位(游资 / 外资)追加进 `gaps`(给了才填 · 金额不拿派系表兜底 · 台账 #1250 第三轮)."""
    counted, dropped = lhb_counted(data, code, d)
    lhb = [r for r in counted if w_start <= r["trade_date"] <= d]
    hm_seat = {
        k: v for k, v in data.hm.get(code, {}).items() if w_start <= k[0] <= d and k not in dropped
    }
    blk = [r for r in data.block.get(code, []) if w_start <= r["trade_date"] <= d]
    has = bool(lhb) or bool(blk)  # 只有派系表行 ⇒ 金额判不了(None · 不是 0 · 缺位另记)
    inst_known = cov.lhb_inst is not None and w_start >= cov.lhb_inst
    inst = sum(_f(r["net_buy"]) or 0.0 for r in lhb if str(r.get("exalter") or "") == INST_SEAT)
    inst += sum(
        (_f(r["deal_amount"]) or 0.0) * (1 if str(r.get("buyer_dept") or "") == INST_SEAT else 0)
        - (_f(r["deal_amount"]) or 0.0) * (1 if str(r.get("seller_dept") or "") == INST_SEAT else 0)
        for r in blk
    )
    foreign, hot = lhb_identity_nets(lhb, hm_seat, gaps)
    mg = {k: v for k, v in data.margin.get(code, {}).items() if w_start <= k <= d}
    margin_known = bool(mg) and cov.margin is not None and w_start >= cov.margin
    return {
        "inst": inst if (has and inst_known) else None,
        "hotmoney": hot if has else None,
        "foreign": foreign if (lhb and inst_known) else None,
        "margin_retail": (sum(b - r for b, r in mg.values()) if margin_known else None),
    }


def seat_nets_on(data: ChunkData, code: str, d: date) -> dict[str, tuple[float, str | None]]:
    """d 日龙虎榜各席位 {席位: (净额元, 身份)}(只取算数的榜单行 · 派系表只认人、不补金额 · 台账 #1250)· 未上榜 ⇒ {}.

    身份按 `lhb_pg.seat_identity`(机构专用 / 股通 / 派系名 · 2026-11-06 起不看问财营业部类型)· 与 `game_state` 认人同一把尺。
    """
    counted, dropped = lhb_counted(data, code, d)
    hm_day = {
        sk: v
        for (dd, sk), v in data.hm.get(code, {}).items()
        if dd == d and (dd, sk) not in dropped
    }
    net: dict[str, float] = defaultdict(float)
    who: dict[str, str | None] = {}
    for r in counted:
        if r["trade_date"] != d:
            continue
        sk = seat_key(r.get("exalter"))
        net[sk] += _f(r.get("net_buy")) or 0.0
        # rule:data.lhb_seat_identity_by_faction
        who.setdefault(sk, seat_identity(r.get("exalter"), (hm_day.get(sk) or ("",))[0]))
    # 🔴 2026-11-23(台账 #1250 第三轮):派系表只认人 —— 榜单没对上的席位不再拿派系表净额补(缺位 · 不计)
    return {sk: (net[sk], who.get(sk)) for sk in net}


def seat_flip(data: ChunkData, code: str, prev_d: date | None, d: date) -> tuple[float | None, str]:
    """ⓐ 第二支:前一交易日**强手**(机构 / 游资)净买席位今天的合计净额 · 返 (净额 | None, 说明).

    量化 / 拉萨散户 / 普通营业部不是强手,它们次日卖不算「强手身份翻转」。
    """
    if prev_d is None:
        return None, "无前一交易日"
    strong = set(cs.STRONG_IDENTITIES)
    prev = seat_nets_on(data, code, prev_d)
    buyers = {s for s, (v, w) in prev.items() if v > 0 and w in strong}
    if not buyers:
        return None, "昨日龙虎榜无强手净买席位"
    today = seat_nets_on(data, code, d)
    if not today:
        return None, "今日未上龙虎榜(席位次日不可见)"
    overlap = buyers & set(today)
    if not overlap:
        return 0.0, "昨日强手净买席位今日未现身榜单"
    return sum(today[s][0] for s in overlap), f"昨日强手净买席位 {len(overlap)} 个今日在榜"


#: 散户接盘度四件 → 签名字母(同签名 = 同一把尺 · 分位池按签名分开 · 见 RetailPool)
RETAIL_SIG_LETTERS: dict[str, str] = {
    "holders_delta_pct": "h",
    "margin_buy_share": "m",
    "hot_rank_delta": "r",
    "hot_keyword_heat": "k",
}


def retail_score(data: ChunkData, code: str, d: date) -> tuple[float | None, str]:
    """散户接盘度(0~100 · 计分 = `game_state.retail_absorb` 同一归一)· 返 (分, 签名 = 有数的件字母 h/m/r/k · 空 = 全缺)."""
    w20 = data.back(d, cs.IDENTITY_WINDOW_LONG_TD)
    mbs: float | None = None
    if w20 is not None:
        mg = {k: v for k, v in data.margin.get(code, {}).items() if w20 <= k <= d}
        amt = sum(v for k, v in data.amount.get(code, {}).items() if w20 <= k <= d)
        if mg and amt > 0:
            mbs = round(sum(b for b, _r in mg.values()) / amt, 4)
    hs = [h for h in data.holders.get(code, []) if h[0] <= d]
    holders_delta = round((hs[-1][1] / hs[-2][1] - 1.0) * 100.0, 3) if len(hs) >= 2 else None
    hr = data.hot_rank.get(code, {})
    d5 = data.back(d, cs.RETAIL_JUMP_TD)
    r_today = hr.get(d)
    r_prev = hr.get(d5) if d5 else None
    # 🔴 人气件按榜长缩放(`hot_rank_scaled_delta`)· 官方 `game_state` 用「±50 格饱和」而榜长 5,000 ⇒ 89% 的票恒饱和 0 / 1
    hot_delta = cs.hot_rank_scaled_delta(r_today, r_prev, data.hot_rank_n.get(d))
    kw = data.keywords.get(code, {}).get(d)
    parts_in = {
        "holders_delta_pct": holders_delta,
        "margin_buy_share": mbs,
        "hot_rank_delta": hot_delta,
        "hot_keyword_heat": kw,
    }
    score, _parts = retail_absorb(parts_in)
    sig = "".join(RETAIL_SIG_LETTERS[k] for k, v in parts_in.items() if v is not None)
    return score, sig


# ════════════════════════════════════════════════════════════════
# ⓔ 主线派发确认(接口 · 总控换缝合口径时只换这一个函数)
# ════════════════════════════════════════════════════════════════


def fail_e_members(conn: Any, d: date, codes: Any = None) -> tuple[bool, dict[str, str]]:
    """d 日派发确认(🔴 DEC-312 线状态连续两天 ≥2 类)的线成员 ⇒ (当日主线表有行, {code: 依据句}).

    🔗 接缝:现用 `direction_phase_leg_guard.load_split_states`(DEC-312 线状态 · DEC-306 归属线);`codes` = 当天要算的票
    (不在主线页行里、按涨停原因 / 主驱动归到某条线的也要拿到 ⓔ);
    总控 W2 缝合主线落地后,换成「缝合 cluster_id 的派发确认成员」—— 签名不变,本模块与回补脚本不用动。
    主线表最近一日 ≠ d(上游没跑完 / 历史日早于 09-15)⇒ (False, {}) ⇒ ⓔ = None(不拿旧日子顶)。
    """
    try:
        from src.fetch.direction_phase_leg_guard import load_split_states

        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            rows, _q, states = load_split_states(cur, d, codes)
    except Exception as e:  # noqa: BLE001 · 读失败 ⇒ ⓔ 判不了,不毁整批
        logger.warning(f"consensus · ⓔ 主线派发读取失败 {d} · {type(e).__name__}: {e!s:.120}")
        return False, {}
    if not rows or max(r["trade_date"] for r in rows) != d:
        return False, {}
    out: dict[str, str] = {}
    for _ck, (members, why, _cid) in (states.get("distribute") or {}).items():
        for c in members:
            out.setdefault(str(c), why)
    return True, out


# ════════════════════════════════════════════════════════════════
# 散户接盘度分位池(近 RETAIL_POOL_TD 个交易日全宇宙)
# ════════════════════════════════════════════════════════════════


class RetailPool:
    """池 = 本轮已算的日子(内存)∪ 表里已有的日子 · 同一天只取一处(内存优先)· 每项 (签名, 分).

    🔴 **按签名分池**(同一把尺量):接盘度是「有数的那几件」取均 —— 一只票今天进了人气榜(多出 r 件)、5 日前不在榜,
    两天的分不是同一个量;拿同一个池量两端会把「件数变了」读成「接盘度跳了」(10-16 只读回放:混池时 ⓒ 命中 21%)。
    ⇒ 今日分在「今日签名」的池里取分位,5 日前的分在「5 日前签名」的池里取分位,跳升 = 两个相对位置之差。
    """

    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self.mem: dict[date, list[tuple[str, float]]] = {}
        self.table: dict[date, list[tuple[str, float]]] = {}
        self._loaded: tuple[date, date] | None = None
        self._warned = False

    def prefetch(self, d_from: date, d_to: date) -> None:
        """一次把 [d_from, d_to] 的表内行读进来(回补每块一次 · 夜里一次)· 已覆盖就不重读."""
        if self._loaded and self._loaded[0] <= d_from and self._loaded[1] >= d_to:
            return
        tab: dict[date, list[tuple[str, float]]] = defaultdict(list)
        try:
            with self.conn.transaction(), self.conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT trade_date, retail_absorb, inputs_presence->>'retail_sig' AS sig "
                    "FROM stock_consensus_daily "
                    "WHERE trade_date BETWEEN %s AND %s AND retail_absorb IS NOT NULL",
                    (d_from, d_to),
                )
                for r in cur.fetchall():
                    tab[r["trade_date"]].append((str(r["sig"] or ""), float(r["retail_absorb"])))
        except Exception as e:  # noqa: BLE001 · 表未建(0308 未跑)/ 读失败 ⇒ 池只剩本轮内存(干跑回放用得上)
            if not self._warned:
                logger.warning(f"consensus · 分位池读表失败 · {type(e).__name__}: {e!s:.100}")
                self._warned = True
        self.table = dict(tab)
        self._loaded = (d_from, d_to)

    def pools(self, days: Sequence[date]) -> dict[str, list[float]]:
        """{签名: 分列表}(窗内全部日子)."""
        out: dict[str, list[float]] = defaultdict(list)
        if not days:
            return {}
        self.prefetch(min(days), max(days))
        for d in days:
            for sig, v in self.mem[d] if d in self.mem else self.table.get(d, []):
                out[sig].append(v)
        return dict(out)

    def add(self, d: date, items: Iterable[tuple[str, float | None]]) -> None:
        self.mem[d] = [(sig, float(v)) for sig, v in items if v is not None]


# ════════════════════════════════════════════════════════════════
# 一天
# ════════════════════════════════════════════════════════════════


def compute_day(
    d: date,
    universe: dict[str, str],
    data: ChunkData,
    cov: Coverage,
    pool: RetailPool,
    mainline: tuple[bool, dict[str, str]],
) -> list[dict[str, Any]]:
    """一天全宇宙 ⇒ `stock_consensus_daily` 行(当日无成交的票不落行)."""
    w20 = data.back(d, cs.IDENTITY_WINDOW_LONG_TD)
    w5 = data.back(d, cs.IDENTITY_WINDOW_SHORT_TD)
    i_d = data.idx(d)
    prev_d = data.days[i_d - 1] if (i_d is not None and i_d >= 1) else None
    pw20 = data.back(prev_d, cs.IDENTITY_WINDOW_LONG_TD) if prev_d else None
    pw5 = data.back(prev_d, cs.IDENTITY_WINDOW_SHORT_TD) if prev_d else None
    d5 = data.back(d, cs.RETAIL_JUMP_TD)
    pool_days = data.days[max(0, i_d - cs.RETAIL_POOL_TD) : i_d] if i_d is not None else []
    pools = {
        sig: sorted(v) for sig, v in pool.pools(pool_days).items()
    }  # 每签名排一次 · 下面二分取分位
    ml_known, ml_members = mainline
    rows: list[dict[str, Any]] = []
    for code, src in sorted(universe.items()):
        r = readings_at(data, code, d)
        if r is None:
            continue
        id_gaps: list[tuple[Any, str, str]] = []
        nets20 = (
            window_nets(data, code, w20, d, cov, id_gaps) if w20 else dict.fromkeys(_IDENT_KEYS)
        )
        nets5 = window_nets(data, code, w5, d, cov) if w5 else dict.fromkeys(_IDENT_KEYS)
        idv = cs.identity_view(nets20, nets5)
        prev_idv = None
        if prev_d and pw20 and pw5:
            prev_idv = cs.identity_view(
                window_nets(data, code, pw20, prev_d, cov),
                window_nets(data, code, pw5, prev_d, cov),
            )
        flip_net, flip_why = seat_flip(data, code, prev_d, d)
        bars = data.bars.get(code) or []
        i = _bar_index(bars, d)
        prev_r = readings_at(data, code, bars[i - 1]["trade_date"]) if (i and i >= 1) else None
        score, sig = retail_score(data, code, d)
        score_prev, sig_prev = retail_score(data, code, d5) if d5 else (None, "")
        jump = cs.retail_jump_by_sig(
            pools.get(sig, []), score, pools.get(sig_prev, []), score_prev, presorted=True
        )
        signals = [
            cs.fail_a(prev_idv, nets5, flip_net, flip_why),
            cs.fail_b(r),
            cs.fail_c(jump),
            cs.fail_d(prev_r, r),
            cs.fail_e(ml_known, ml_members.get(code)),
        ]
        presence = {
            "universe_src": src,
            "turnover": bool(r.get("_has_turnover")),
            "turnover_src": r.get("_turnover_src"),
            "baseline_n": r.get("_base_n"),
            "limit_row": bool(r.get("_has_limit_row")),
            "seal": r.get("seal") is not None,
            "identity_20d": {k: nets20.get(k) is not None for k in _IDENT_KEYS},
            "lhb_inst_covered": bool(cov.lhb_inst and w20 and w20 >= cov.lhb_inst),
            "retail_sig": sig,
            "retail_sig_5d_ago": sig_prev,
            "retail_pool_n": [len(pools.get(sig, [])), len(pools.get(sig_prev, []))],
            "mainline": ml_known,
            "prev_traded": bool(r.get("_prev_traded")),
            "passive": "not_computed",
        }
        row = cs.assemble_row(d, code, r, idv, signals, score, jump, presence)
        gs = data.gs_buyer.get((code, d))
        if gs:
            row["form_basis"].append({"k": "gs_b20", "v": gs})
        if id_gaps:
            # 台账 #1250 第三轮:派系表有、龙虎榜明细无的游资 / 外资席位(20 日窗 · 金额不拿派系表兜底)
            row["form_basis"].append({"k": "id_gap_20d", "v": identity_gap_note(id_gaps)})
        rows.append(row)
    pool.add(
        d, [(str(x["inputs_presence"].get("retail_sig") or ""), x["retail_absorb"]) for x in rows]
    )
    return rows


_UPSERT = """
INSERT INTO stock_consensus_daily
  (trade_date, code, form, form_basis, fail_signals, fail_hits, retail_absorb, retail_absorb_5d_jump,
   inputs_presence, computed_at)
VALUES (%(trade_date)s, %(code)s, %(form)s, %(form_basis)s, %(fail_signals)s, %(fail_hits)s,
        %(retail_absorb)s, %(retail_absorb_5d_jump)s, %(inputs_presence)s, now())
ON CONFLICT (trade_date, code) DO UPDATE SET
  form = EXCLUDED.form, form_basis = EXCLUDED.form_basis, fail_signals = EXCLUDED.fail_signals,
  fail_hits = EXCLUDED.fail_hits, retail_absorb = EXCLUDED.retail_absorb,
  retail_absorb_5d_jump = EXCLUDED.retail_absorb_5d_jump, inputs_presence = EXCLUDED.inputs_presence,
  computed_at = now()
"""


def _jsonable(v: Any) -> Any:
    return json.loads(json.dumps(v, default=str))


def upsert_rows(conn: Any, rows: list[dict[str, Any]]) -> int:
    """幂等写(主键 (trade_date, code))· 调用方包 savepoint."""
    if not rows:
        return 0
    params = [
        {
            **r,
            "form_basis": Jsonb(_jsonable(r["form_basis"])),
            "fail_signals": Jsonb(_jsonable(r["fail_signals"])),
            "inputs_presence": Jsonb(_jsonable(r["inputs_presence"])),
        }
        for r in rows
    ]
    with conn.cursor() as cur:
        cur.executemany(_UPSERT, params)
    return len(rows)


# ════════════════════════════════════════════════════════════════
# 编排:一段日子(夜里 = 一天 · 回补 = 分块)
# ════════════════════════════════════════════════════════════════


def compute_range(
    conn: Any,
    days: list[date],
    universe_fn: Callable[[Any, date], dict[str, str]],
    *,
    dry_run: bool = False,
    chunk_td: int = BACKFILL_CHUNK_TD,
    log: Callable[[str], None] | None = None,
    sink: list[dict[str, Any]] | None = None,
    commit_each_chunk: bool = False,
) -> dict[str, Any]:
    """按块算 + 逐天 savepoint 写 · 一天坏不毁整批(错误进回执)· `sink` 非空 ⇒ 算出的行也追加进去(干跑看单票用).

    `commit_each_chunk`(历史回填用):每块写完即提交 —— 2026-10-16 实证:2024-02 ~ 2026-10 全段一个事务,
    写到 07 月 D 盘满(`DiskFull` 在 `load_chunk` 抛出,不在逐天 savepoint 里)⇒ 整段回滚、白写约 1.1 GB 死元组。
    """
    cov = load_coverage(conn)
    pool = RetailPool(conn)
    forms: Counter[str] = Counter()
    hits: Counter[str] = Counter()
    written = computed = 0
    errors: list[str] = []
    per_day: dict[str, int] = {}
    for k in range(0, len(days), max(1, chunk_td)):
        chunk = days[k : k + chunk_td]
        unis = {d: universe_fn(conn, d) for d in chunk}
        codes = sorted({c for u in unis.values() for c in u})
        data = load_chunk(conn, codes, chunk[0], chunk[-1])
        i0 = data.idx(chunk[0])
        if i0 is not None:  # 分位池:本块要用到的 [首日 − RETAIL_POOL_TD, 末日] 一次读齐
            pool.prefetch(data.days[max(0, i0 - cs.RETAIL_POOL_TD)], chunk[-1])
        for d in chunk:
            try:
                ml = fail_e_members(conn, d, sorted(unis[d]))
                rows = compute_day(d, unis[d], data, cov, pool, ml)
            except Exception as e:  # noqa: BLE001 · 一天算坏只丢这一天
                errors.append(f"{d} compute {type(e).__name__}: {e!s:.160}")
                logger.exception(f"consensus · {d} 计算失败")
                continue
            computed += len(rows)
            per_day[d.isoformat()] = len(rows)
            if sink is not None:
                sink.extend(rows)
            for r in rows:
                forms[r["form"]] += 1
                hits[str(min(r["fail_hits"], 2)) + ("+" if r["fail_hits"] >= 2 else "")] += 1
            if not dry_run:
                try:
                    with conn.transaction():
                        written += upsert_rows(conn, rows)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{d} upsert {type(e).__name__}: {e!s:.160}")
                    logger.exception(f"consensus · {d} 写库失败")
            if log:
                log(
                    f"{d} universe={len(unis[d])} rows={len(rows)} forms={dict(Counter(r['form'] for r in rows))}"
                )
        if commit_each_chunk and not dry_run:
            conn.commit()
    res: dict[str, Any] = {
        "days": len(days),
        "from": days[0].isoformat() if days else None,
        "to": days[-1].isoformat() if days else None,
        "computed": computed,
        "written": written,
        "dry_run": dry_run,
        "forms": dict(forms),
        "fail_hits": dict(hits),
        "per_day": per_day if len(per_day) <= 5 else {"n_days": len(per_day)},
    }
    if errors:
        res["errors"] = errors[:20]
        res["error"] = f"stock_consensus · {len(errors)} 处失败 · 首条 {errors[0]}"
    return res


def run_consensus(
    d: date | None = None, *, dry_run: bool = False, sink: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """夜里一天(最近交易日 ≤ d)· 宇宙 = 夜里口径."""
    with db_session() as conn:
        td = resolve_trade_date(conn, d or today_cn())
        if not dry_run and not table_exists(conn, "stock_consensus_daily"):
            res0 = {
                "trade_date": td.isoformat(),
                "error": "stock_consensus · 表未建(迁移 0308 未跑)· 本班不写",
            }
            logger.error(f"stock_consensus · {res0}")
            return res0
        res = compute_range(conn, [td], nightly_universe, dry_run=dry_run, sink=sink)
        if dry_run:
            conn.rollback()
        else:
            conn.commit()
    res["trade_date"] = res.get("from")
    if res.get("computed") == 0 and not res.get("error"):
        res["error"] = f"stock_consensus · {res.get('trade_date')} 宇宙非空却零行(当日行情缺?)"
    logger.info(f"stock_consensus · {res}")
    return res


@scheduled_job(
    trigger="cron", operation="stock_consensus_daily", hour=20, minute=5, trading_day_only=True
)
def job_stock_consensus() -> dict[str, Any]:
    """北京 20:05 · 一致看多形态 + 失效信号(主线终版 20:02 · 博弈 19:57 之后 · 证据包 20:08 之前 · 0-LLM)."""
    return run_consensus()


@scheduled_job(
    trigger="cron", operation="stock_consensus_recompute", hour=22, minute=5, trading_day_only=True
)
def job_stock_consensus_recompute() -> dict[str, Any]:
    """北京 22:05 · 重算当日(22:00 博弈重算之后 · 补 20:05 时晚到的主线 / 龙虎榜 / 融资 · 研判场终稿后 pack_refresh 读这一遍)."""
    return run_consensus()


# ════════════════════════════════════════════════════════════════
# 读方:渲染(给总控接证据包 / 就绪包 / 快审包)
# ════════════════════════════════════════════════════════════════


def read_rows(conn: Any, trade_date: date, codes: Sequence[str]) -> dict[str, dict[str, Any]]:
    """当日行 · `trade_date` 不是交易日(周日开庭 · `#1084`)才退到最近一个数据日 —— 交易日当晚 job 没跑就是无行,不拿昨天顶."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM stock_consensus_daily WHERE code = ANY(%s) AND trade_date = "
            # 生产 `trade_calendar` 只存交易日:没有这一行 = 不是交易日
            "CASE WHEN EXISTS (SELECT 1 FROM trade_calendar WHERE trade_date = %s AND is_trading_day) THEN %s "
            "ELSE (SELECT max(trade_date) FROM stock_consensus_daily WHERE trade_date <= %s) END",
            (list(codes), trade_date, trade_date, trade_date),
        )
        return {str(r["code"]): dict(r) for r in cur.fetchall()}


def render_consensus_lines(
    conn: Any, trade_date: date, codes: Sequence[str], *, with_calibration: bool = True
) -> list[str]:
    """codes(按传入顺序)⇒ 每只一句「一致看多形态 · 依据读数 · 失效信号」+ 同形态校准徽章(W7 · 有才印).

    无行 ⇒ 一句「无行」如实说(不在宇宙 / 当日无成交 / job 没跑),不跳过。conn 任意 row factory(内部游标级 dict_row)。
    """
    codes = [str(c) for c in codes]
    if not codes:
        return []
    rows = read_rows(conn, trade_date, codes)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,))
        names = {str(r["code"]): str(r["name"] or "") for r in cur.fetchall()}
    badge_fn: Callable[..., str] | None = None
    if with_calibration:
        try:
            from src.fetch.forward_calibration_job import render_calibration_badge

            badge_fn = render_calibration_badge
        except Exception:  # noqa: BLE001 · 校准表读不到只少徽章
            badge_fn = None
    out: list[str] = []
    _days = sorted({r["trade_date"] for r in rows.values() if r.get("trade_date") != trade_date})
    if _days:
        out.append(f"(今天不是交易日 · 下面一致看多读数的数据日 = {_days[-1]})")
    badges: dict[str, str] = {}
    for c in codes:
        row = rows.get(c)
        if not row:
            out.append(
                f"{c} {names.get(c, '')} · 一致看多:{trade_date} 无行(不在宇宙 / 当日无成交 / job 未跑)"
            )
            continue
        badge = None
        if badge_fn is not None:
            form = str(row.get("form"))
            if form not in badges:
                try:
                    badges[form] = badge_fn(conn, trade_date, "consensus_form", form)
                except Exception:  # noqa: BLE001
                    badges[form] = ""
            badge = badges[form] or None
        out.append(cs.render_line(row, names.get(c), badge))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="一致看多形态日表 · 手跑(夜里口径)")
    ap.add_argument("--date", type=date.fromisoformat, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--codes", default="", help="逗号分隔 · 额外打印这些票的一句话与 ⓐ~ⓔ(干跑也能看)"
    )
    a = ap.parse_args(argv)
    sink: list[dict[str, Any]] = []
    res = run_consensus(a.date, dry_run=a.dry_run, sink=sink)
    print(json.dumps(res, ensure_ascii=False, default=str, indent=1))
    want = [c.strip() for c in a.codes.split(",") if c.strip()]
    for r in sink:
        if r["code"] in want:
            print(cs.render_line(r))
            for sg in r["fail_signals"]:
                print(f"    {sg['k']} {sg['hit']} {sg['why']}")
    missing = set(want) - {r["code"] for r in sink}
    if missing:
        print(f"无行(不在宇宙 / 当日无成交):{sorted(missing)}")
    return 1 if res.get("error") else 0


__all__ = [
    "BACKFILL_CHUNK_TD",
    "ChunkData",
    "Coverage",
    "RetailPool",
    "compute_day",
    "compute_range",
    "fail_e_members",
    "historical_universe",
    "in_play_codes",
    "load_chunk",
    "nightly_universe",
    "readings_at",
    "render_consensus_lines",
    "retail_score",
    "run_consensus",
    "seat_flip",
    "upsert_rows",
    "window_nets",
]


if __name__ == "__main__":
    raise SystemExit(main())
