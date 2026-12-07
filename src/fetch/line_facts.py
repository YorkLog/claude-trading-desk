"""「线 × 时刻」事实层(重大修复 W2a · W0-SPEC §1.4 · DEC-338)—— 每拍对每一条线出一行 `line_tick_5min` · 0-LLM · 只出读数.

## 它是什么

执行官盘中要每一拍看得见:此刻钱在哪条线、线走到哪一步。本模块对**每一条线**(昨夜主线页上的线 ∪ 当天盘中成簇的线 ·
不由夜里的名单定)出一行读数。构建函数 `build_line_ticks(conn, trade_date, as_of)` 是**截至某一刻的纯函数**(W0-SPEC §0 第 2 条):
只读库里时间戳 ≤ `as_of` 的行(快照表 `tick_ts` · 盘中表 `created_at` · 主线页 / 裁定 `created_at`),函数体内不调行情口、不读墙钟、
不自己取连接、不读进程缓存 —— 同一个 `(trade_date, as_of)` 在生产库与回放库上算出同一行。

## 线与成员(一票一源 · 一个取法)

- 线键只经 `src.db.line_key.canonical_line_key`(规范键 = 主线页 `cluster_key` · 盘中簇经现成缝合尺缝到页上 · 缝不上 = 新线)。
- 一票归哪条线:当天有作战台 / 研判场裁定(写入 ≤ `as_of`)⇒ 裁定;否则在最近一张涨停池快照里 ⇒ 快照的 `cluster_of`
  (含今天的盘中原因 · `intraday_limit_watch` 一票一源同一把尺);否则 ⇒ `home_line.homes_asof`(昨夜那份说法 + 读到 `as_of` 的快讯 / 公告)。
- 成员面 = 昨夜页上出现过的票 ∪ 近 `MEMBER_LOOKBACK_TD` 个交易日涨停 / 炸板过的票 ∪ 当前涨停池快照的票 ∪ 持仓 ∪ 执行官点名 ——
  只有这些票能认出线(近 10 日没有说法、主驱动也不明的票 `homes_asof` 本来就认成无线)。

## 每列怎么算 · 缺了写什么(表列 = W0-SPEC §1.4 · 缺失语义五值 · 「0 家」与「数不出」是两个值)

| 列 | 算法 | 缺 |
|---|---|---|
| 家数五列 | 最近一张涨停池快照(`created_at ≤ as_of`)里本线成员的封 U / 炸 Z;回封 = 封着 ∧(开板次数 ≥1 ∨ 今天更早的快照里炸过);近 15 分钟新增 = 此刻封着而 ≥15 分钟前那张里没封;线内跌停 = 逐票快照里现价 ≤ 跌停价 | 快照缺或距 `as_of` 超过 `SNAP_STALE_MIN` 个连续竞价分钟 ⇒ NULL + not_collected(**不写 0**)· 确实 0 家 ⇒ 0 |
| 成员涨幅中位 / 上涨占比 | 逐票快照最近一拍 | 成员里快照没有行的占比 > `MISSING_MAJORITY` ⇒ NULL + not_collected |
| 龙头 · 状态 | 今天封过板的成员里板数最高、同板首封最早;状态 sealed / broken / resealed / open | 今天没人封过 ⇒ NULL + unknown |
| ETF 三列 | 映射表(`config/etf_line_map.yaml`)· 两个读数取宽基脉搏最近一拍摘要里的那只(现成算法 `broad_pulse.line_etf_flow`) | 线没有映射 ETF ⇒ not_applicable · 摘要里没有这只 / 过期 ⇒ not_collected |
| 竞价三列 | 竞价行才有 · 算法 = `line_auction_confirm.line_stats`(**不出确认结论**) | 有报价成员 < `MIN_MEMBERS` ⇒ not_collected · 常规行 ⇒ not_applicable |
| 线状态 | 四类判法 = `line_state.line_classes` 原样;两拍 = 相隔 ≥ `SNAP_PAIR_MIN_GAP_SEC` 秒的两张涨停池快照;线内跌停计入 L 类;态 = `line_state.judge_state`(DEC-341 一把尺 · 旧名 `live_blocked` 已删 · 派工单 R4) | 此刻快照数不出而昨夜无态 ⇒ unknown(快核按未知态拒买) |

⚠️ 本模块永不产生判断、永不下单(红线 8):线状态是机器判据的读数,买不买归执行官。
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.db.market_snapshot import as_cn, snapshot_asof, tick_of
from src.fetch.home_line import HOME_EVIDENCE_LOOKBACK_TD
from src.fetch.ifind_realtime import _LIMIT_EPS

logger = get_logger("fetch")

TABLE = "line_tick_5min"

# ── 判据(五件登记 `scripts/seed_constant_registry.py` · 沿用现成常量的写明出处、不另起)──
# 沿用的那几个:出处在本包文件集里或稳定模块里 ⇒ 直接 import(MEMBER_LOOKBACK_TD · LIMIT_EPS);出处在别的包正在改的文件里
# (desk_floors 归 W4 · minute_watch / line_pulse / tactic_events 归 W2b)⇒ 写同值、不 import(对方删改不该连坐这里),
# 同值由 `tests/unit/test_w2a_dictionaries.py::test_reused_constants_equal_their_source` 钉。
#: 涨停池快照 / 逐票快照多久算过期(连续竞价分钟)· 沿用 `src/db/desk_floors.py:228` `LINE_SNAPSHOT_STALE_MIN`(两拍 + 余量)
SNAP_STALE_MIN = 12
#: 线状态两拍的最小间隔(秒)· 沿用 `src/fetch/minute_watch.py:1423` `SNAP_PAIR_MIN_GAP_SEC`
SNAP_PAIR_MIN_GAP_SEC = 270
#: 「近 15 分钟新增封板」的窗(分钟)· 沿用 `src/fetch/line_pulse.py:72` `PULSE_WINDOW_MIN`
NEW_SEAL_WINDOW_MIN = 15
#: 成员面回看几个交易日的涨停 / 炸板票 · 沿用 `src/fetch/home_line.py` `HOME_EVIDENCE_LOOKBACK_TD`(认线说法同窗)
MEMBER_LOOKBACK_TD = HOME_EVIDENCE_LOOKBACK_TD
#: 成员在快照里没有行的占比超过它 ⇒ 中位 / 占比写空(W0-SPEC §1.4「>一半」· 新判据 · 五件 `line_facts.MISSING_MAJORITY`)
MISSING_MAJORITY = 0.5
#: 同刻累计量比回看几个交易日(W0-SPEC §1.4 · 「近 20 日同刻」· 新判据 · 五件 `line_facts.SAME_TIME_LOOKBACK_TD`)
SAME_TIME_LOOKBACK_TD = 20
#: 时段剖面口径的日均量回看(沿用 `tactic_events.AVG_VOL_LOOKBACK_TD` = 5)
PROFILE_AVG_TD = 5
#: 两条口径的标记(`line_tick_5min.amount_ratio_basis` · `line_member_tick.cum_vol_ratio_basis`)
BASIS_SAME_TIME = "same_time_20d"
BASIS_PROFILE = "profile"
#: 跌停 / 涨停贴价容差(元)· 与 `ifind_realtime._LIMIT_EPS` 同值
LIMIT_EPS = _LIMIT_EPS
#: 连续竞价开始(竞价行 = `as_of` 早于它)
AUCTION_END = time(9, 30)

_CN_TZ_OFFSET = timedelta(hours=8)

# 缺失语义(`src/db/handoff_registry.py:43-57` 五值 · 只用其中四个 —— true_zero 不进读数格)
NOT_COLLECTED = "not_collected"
NOT_APPLICABLE = "not_applicable"
UNKNOWN = "unknown"
NO_EVENT = "no_event"

#: 表里可缺的列(构建时逐列核:值为 NULL 必须在 cell_missing 里有缺失语义)
NULLABLE_COLUMNS: tuple[str, ...] = (
    "cluster_id",
    "line_name",
    "n_members",
    "n_members_ruled",
    "n_members_inferred",
    "n_sealed",
    "n_broken",
    "n_resealed",
    "n_new_sealed_15m",
    "n_limit_down",
    "member_pct_median",
    "member_up_share",
    "amount_ratio_same_time",
    "amount_ratio_basis",
    "leader_code",
    "leader_state",
    "etf_code",
    "etf_rel_strength",
    "etf_amount_ratio_5m",
    "auction_n_limit_up",
    "auction_n_gap_ge5",
    "auction_median_gap_pct",
)
#: 🔴 DEC-341 · 包 B1 新列(三类对象 · 机器初判 ‖ 生效状态 · 当天成立过 · 读数扩面)
_B1_COLUMNS: tuple[str, ...] = (
    "object_kind",
    "machine_state",
    "machine_basis",
    "state",
    "state_source",
    "state_ruling_id",
    "established_at",
    "members_empty",
    "max_board",
    "prev_max_board",
    "sealed_share",
    "amount_yi",
    "peak10_ratio",
    "member_absorb_share",
    "member_no_new_low_share",
    "member_pullback_median",
    "catalyst_level",
    "catalyst_fresh",
    "catalyst_date",
    "ladder",
    "ladder_shape",
    "leader_price",
    "front_vs_core_pp",
    "board_up_share",
    "seesaw_spread",
)
#: 🔴 全盘复盘 12-03 · 路 A 新列(迁移 0355 · A1 宽度 · B1 两张榜)—— 与 NULLABLE_COLUMNS 分开(读数字典登记由主会话并入)
R1203_COLUMNS: tuple[str, ...] = (
    "width",
    "n_active",
    "over_share",
    "eq5_pct",
    "eq20_pct",
    "amount_share",
    "front_streak",
    "rank_board",
    "board_rank",
    "width_basis",
)
COLUMNS: tuple[str, ...] = (
    "trade_date",
    "line_key",
    "tick_ts",
    "tick_kind",
    *NULLABLE_COLUMNS,
    "state_classes",
    "line_state",
    "cell_missing",
    "source",
    *_B1_COLUMNS,
    *R1203_COLUMNS,
)
_JSON_COLS = frozenset({"state_classes", "cell_missing", "machine_basis", "ladder", "width_basis"})
#: 这几列空值就写 NULL(不是空 jsonb)
_JSON_NULLABLE = frozenset({"ladder", "width_basis"})


# ═════════════════════════════ 小工具(纯函数)═════════════════════════════


def naive_cn(ts: datetime) -> datetime:
    """北京时刻去掉时区(`intraday_analysis.created_at` 是不带时区的北京时刻)."""
    return as_cn(ts).replace(tzinfo=None)


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _i(v: Any) -> int | None:
    x = _f(v)
    return int(x) if x is not None else None


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def session_minutes(a: datetime, b: datetime) -> float:
    """(a, b] 里落在连续竞价里的分钟数(`trading_session` 唯一一处时段知识)."""
    from src.mcp_shared.trading_session import session_minutes_between

    return session_minutes_between(as_cn(a), as_cn(b))


def is_fresh(ts: datetime | None, as_of: datetime, stale_min: float = SNAP_STALE_MIN) -> bool:
    """`ts` 这一拍到 `as_of` 还算新鲜(连续竞价分钟 ≤ `stale_min` · 午休不计)· 没有这一拍 ⇒ False."""
    if ts is None or as_cn(ts) > as_cn(as_of):
        return False
    return session_minutes(ts, as_of) <= stale_min


def is_auction_tick(as_of: datetime) -> bool:
    return as_cn(as_of).time() < AUCTION_END


def median_or_none(xs: Sequence[float]) -> float | None:
    return round(float(statistics.median(xs)), 4) if xs else None


# ═════════════════════════════ 读库(截至 as_of)═════════════════════════════

_SQL_PREV_TD = "SELECT previous_trading_day AS p FROM trade_calendar WHERE trade_date = %(d)s"
_SQL_RECENT_TDS = (
    "SELECT trade_date FROM trade_calendar WHERE trade_date < %(d)s AND is_trading_day "
    "ORDER BY trade_date DESC LIMIT %(n)s"
)

_SQL_LIMIT_SNAPS = """
SELECT id, created_at, data_layer->'snapshot' AS snap, data_layer->'clusters' AS clusters
FROM intraday_analysis
WHERE task_id = 'intraday_limit_watch' AND date = %(d)s AND created_at <= %(t)s
ORDER BY created_at DESC LIMIT 1
"""
_SQL_LIMIT_SNAP_BEFORE = """
SELECT id, created_at, data_layer->'snapshot' AS snap
FROM intraday_analysis
WHERE task_id = 'intraday_limit_watch' AND date = %(d)s AND created_at <= %(t)s
ORDER BY created_at DESC LIMIT 1
"""
#: 今天每张快照里每只票的板上态(炸过没有 · 回封时刻 · 龙头的板数与首封)· 只取 ≤ as_of 的快照
_SQL_LIMIT_HISTORY = """
SELECT ia.created_at, e.key AS code, e.value->>'st' AS st, e.value->>'boards' AS boards,
       e.value->>'first_time' AS first_time, e.value->>'open_times' AS open_times
FROM intraday_analysis ia
CROSS JOIN LATERAL jsonb_each(
    CASE WHEN jsonb_typeof(ia.data_layer->'snapshot'->'codes') = 'object'
         THEN ia.data_layer->'snapshot'->'codes' ELSE '{}'::jsonb END) e
WHERE ia.task_id = 'intraday_limit_watch' AND ia.date = %(d)s AND ia.created_at <= %(t)s
ORDER BY ia.created_at
"""
_SQL_LIMIT_CODES_WINDOW = """
SELECT DISTINCT code FROM limit_list_daily
WHERE trade_date = ANY(%(days)s) AND limit_status IN ('U', 'Z')
"""
_SQL_PREV_UPS = """
SELECT code, stock_name FROM limit_list_daily WHERE trade_date = %(d)s AND limit_status = 'U'
"""
_SQL_HOLDINGS_ASOF = """
SELECT code, name, quantity_shares, cost_price FROM holdings
WHERE COALESCE(cycle_opened_at, first_added_at) <= %(t)s
  AND (closed_at IS NULL OR closed_at > %(t)s)
  AND COALESCE(direction, 'long') = 'long'
"""
_SQL_NAMED_ASOF = """
SELECT code, by_task, note FROM desk_watch_names WHERE trade_date = %(d)s AND created_at <= %(t)s
"""
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
#: 读数作业每拍摘要里的环境档实时读数(昨停溢价均值 / 横截面 sd · 线状态 M 类的全市场基准)
_SQL_ENV_LIVE = """
SELECT created_at, analysis_layer->'env_live'->'readings' AS rd FROM intraday_analysis
WHERE task_id = 'intraday_readings_job' AND category = 'summary' AND date = %(d)s AND created_at <= %(t)s
ORDER BY created_at DESC LIMIT 1
"""
#: 宽基脉搏每拍摘要里的线 ETF 读数(`broad_pulse.line_etf_flow` 现成算法的落库结果)
_SQL_BROAD_PULSE = """
SELECT created_at, data_layer->'line_etf'->'per' AS per FROM intraday_analysis
WHERE task_id = 'broad_pulse' AND category = 'summary' AND date = %(d)s AND created_at <= %(t)s
ORDER BY created_at DESC LIMIT 1
"""


def prev_trading_day(conn: Any, d: date) -> date | None:
    """d 的上一交易日(库里的交易日历 · 回放库同一张表)· 取不到 ⇒ 时段日历 · 再取不到 ⇒ None."""
    got = _rows(conn, _SQL_PREV_TD, {"d": d})
    p = (got[0] if got else {}).get("p")
    if isinstance(p, date):
        return p
    from src.mcp_shared.trading_session import prev_trading_day as _ptd

    return _ptd(d)


def recent_trading_days(conn: Any, d: date, n: int) -> list[date]:
    """d 之前最近 n 个交易日(新 → 旧 · 库里的交易日历)."""
    return [r["trade_date"] for r in _rows(conn, _SQL_RECENT_TDS, {"d": d, "n": n})]


def holdings_asof(conn: Any, as_of: datetime) -> dict[str, dict[str, Any]]:
    """截至 `as_of` 还开着的多头持仓 {码: 行}(开仓时刻 ≤ as_of 且没在 as_of 之前平掉)."""
    return {str(r["code"]): r for r in _rows(conn, _SQL_HOLDINGS_ASOF, {"t": as_cn(as_of)})}


def named_asof(conn: Any, trade_date: date, as_of: datetime) -> dict[str, dict[str, Any]]:
    """执行官当天点名要盯的票(`desk_watch_names` · 写入 ≤ as_of)."""
    return {
        str(r["code"]): r
        for r in _rows(conn, _SQL_NAMED_ASOF, {"d": trade_date, "t": as_cn(as_of)})
    }


def _limit_snapshot(conn: Any, d: date, t: datetime) -> dict[str, Any] | None:
    got = _rows(conn, _SQL_LIMIT_SNAPS, {"d": d, "t": naive_cn(t)})
    if not got:
        return None
    r = got[0]
    raw = r.get("snap")
    snap: dict[str, Any] = raw if isinstance(raw, dict) else {}
    return {
        "at": as_cn(r["created_at"]),
        "codes": dict(snap.get("codes") or {}),
        "cluster_of": {str(k): str(v) for k, v in (snap.get("cluster_of") or {}).items() if v},
        "assign_basis": {str(k): str(v) for k, v in (snap.get("assign_basis") or {}).items()},
        "temp_clusters": list(snap.get("temp_clusters") or []),
        "clusters": list(r.get("clusters") or []),
    }


def _limit_snapshot_before(conn: Any, d: date, t: datetime) -> dict[str, Any] | None:
    got = _rows(conn, _SQL_LIMIT_SNAP_BEFORE, {"d": d, "t": naive_cn(t)})
    if not got:
        return None
    raw = got[0].get("snap")
    snap: dict[str, Any] = raw if isinstance(raw, dict) else {}
    return {"at": as_cn(got[0]["created_at"]), "codes": dict(snap.get("codes") or {})}


def limit_history(conn: Any, d: date, t: datetime) -> dict[str, list[tuple[Any, ...]]]:
    """{码: [(快照时刻, st, 板数, 首封时间, 开板次数), …](旧 → 新)} · 只含今天 ≤ t 的快照 · 开板次数缺 = None."""
    out: dict[str, list[tuple[Any, ...]]] = {}
    for r in _rows(conn, _SQL_LIMIT_HISTORY, {"d": d, "t": naive_cn(t)}):
        out.setdefault(str(r["code"]), []).append(
            (  # 第 5 项 = 开板次数(回修 8)· 读方按下标取
                as_cn(r["created_at"]),
                str(r.get("st") or ""),
                _i(r.get("boards")) or 0,
                r.get("first_time") or None,
                _i(r.get("open_times")),
            )
        )
    return out


# ═════════════════════════════ 成员(一票一源)═════════════════════════════


def build_membership(
    *,
    page_rows: Sequence[Mapping[str, Any]],
    universe: Iterable[str],
    homes: Mapping[str, Any],
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, Any]], dict[str, str]]:
    """成员认定(纯函数)⇒ (lines {规范键: {码: 'ruled' | 'inferred'}}, line_meta {规范键: {cluster_id, line_name}}, home_of {码: 规范键}).

    🔴 回修 2:一票归哪条线**只看 `homes`**(= `home_line.homes_asof` 那一拍的结果 · 当天裁定 / 涨停池快照 / 昨夜那份都已在里面)——
    本函数不再自己读快照、不再自己排优先级(原先这里一套、`homes_asof` 一套,两套并存会让快核与表认出不同的线)。
    页上的线即使今天没有成员也出行;`homes` 里的键已是规范键(页上键 · 当天盘中簇经缝合 · 裁定的键)。"""
    from src.fetch.home_line import BASIS_RULED

    meta: dict[str, dict[str, Any]] = {}
    for r in page_rows:
        ck = str(r.get("cluster_key") or "")
        if ck:
            meta.setdefault(
                ck,
                {
                    "cluster_id": _i(r.get("cluster_id")),
                    "line_name": str(r.get("cluster_name") or ck),
                },
            )
    lines: dict[str, dict[str, str]] = {k: {} for k in meta}
    home_of: dict[str, str] = {}
    for c in sorted({str(x) for x in universe if x}):
        h = homes.get(c)
        key = getattr(h, "cluster_key", None) if h is not None else None
        if not key or str(key).startswith("board:"):
            # 🔴 全盘复盘 12-03 · B2:主驱动兜底归板块的票属于板块对象(全部成分 · `board_objects`),不是一条原因词线
            continue
        basis = "ruled" if getattr(h, "basis", None) == BASIS_RULED else "inferred"
        if key not in meta:
            nm = str(getattr(h, "cluster_name", None) or key.split(":", 1)[-1])
            meta[key] = {"cluster_id": _i(getattr(h, "cluster_id", None)), "line_name": nm}
        lines.setdefault(key, {})[c] = basis
        home_of[c] = key
    return lines, meta, home_of


# ═════════════════════════════ 每列(纯函数)═════════════════════════════


def limit_counts(
    members: Iterable[str],
    snap_codes: Mapping[str, Mapping[str, Any]],
    history: Mapping[str, Sequence[tuple[Any, ...]]],
    snap_at: datetime,
) -> dict[str, int]:
    """本线成员在一张涨停池快照里的 封 / 炸 / 回封 家数(纯函数 · 回封 = 封着 ∧(开板次数 ≥1 ∨ 更早的快照里炸过))."""
    n_u = n_z = n_re = 0
    for c in members:
        v = snap_codes.get(c) or {}
        st = str(v.get("st") or "")
        if st == "U":
            n_u += 1
            ot = _i(v.get("open_times"))
            was_z = any(r[1] == "Z" and r[0] < snap_at for r in history.get(c) or ())
            if (ot is not None and ot >= 1) or was_z:
                n_re += 1
        elif st == "Z":
            n_z += 1
    return {"n_sealed": n_u, "n_broken": n_z, "n_resealed": n_re}


def leader_of_line(
    members: Iterable[str],
    snap_codes: Mapping[str, Mapping[str, Any]] | None,
    history: Mapping[str, Sequence[tuple[Any, ...]]],
) -> tuple[str | None, str | None]:
    """当天龙头(今天封过板的成员里板数最高 · 同板首封最早 · 再同按码)与它此刻的状态(纯函数).

    状态:快照里封着且炸过 ⇒ resealed;封着 ⇒ sealed;炸着 ⇒ broken;已不在涨停池 ⇒ open · `snap_codes=None`(快照不新鲜)⇒ 状态 None。"""
    best: tuple[int, str, str] | None = None
    for c in members:
        recs = [r for r in history.get(c) or () if r[1] == "U"]
        if not recs:
            continue
        boards = max(r[2] for r in recs)
        first = min((str(r[3]) for r in recs if r[3]), default="99:99:99")
        cand = (-boards, first, c)
        if best is None or cand < best:
            best = cand
    if best is None:
        return None, None
    code = best[2]
    if snap_codes is None:
        return code, None
    v = snap_codes.get(code) or {}
    st = str(v.get("st") or "")
    if st == "U":
        ot = _i(v.get("open_times"))
        was_z = any(r[1] == "Z" for r in history.get(code) or ())
        return code, ("resealed" if (ot is not None and ot >= 1) or was_z else "sealed")
    if st == "Z":
        return code, "broken"
    return code, "open"


def valid_limit_up(q: Mapping[str, Any]) -> float | None:
    """这只票今天有没有涨停板 ⇒ 涨停价 · 没有 ⇒ None(回修 8 · 纯函数):涨停价空 / ≤0 / 明显不是价格
    (有昨收时须 昨收 < 涨停价 ≤ 昨收 × 1.31 —— 最宽的 30% 板加取整余量;无涨跌幅限制的日子源可能给 0 或乱值)⇒ 当「没有涨停板」。"""
    up, pc = _f(q.get("limit_up")), _f(q.get("pre_close"))
    if up is None or up <= 0:
        return None
    if pc is not None and pc > 0 and not (pc < up <= pc * 1.31):
        return None
    return up


def valid_limit_down(q: Mapping[str, Any]) -> float | None:
    """跌停价(同 `valid_limit_up` 的口径 · 有昨收时须 昨收 × 0.69 ≤ 跌停价 < 昨收)· 没有 ⇒ None."""
    dn, pc = _f(q.get("limit_down")), _f(q.get("pre_close"))
    if dn is None or dn <= 0:
        return None
    if pc is not None and pc > 0 and not (pc * 0.69 <= dn < pc):
        return None
    return dn


def limit_down_count(members: Iterable[str], quotes: Mapping[str, Mapping[str, Any]]) -> int | None:
    """本线成员此刻跌停家数(逐票快照 · 现价 ≤ 跌停价 · 停牌算「看得见、没跌停」)· 数不出 ⇒ None(回修 3 · 不写 0).

    数得出的成员 = 快照里有行且(停牌 ∨ 现价 > 0 ∧ 跌停价有值 > 0);成员里数不出的占比 > `MISSING_MAJORITY`
    (与涨幅中位同一条规则)或这条线一个成员都没有 ⇒ None(调用方写 NULL + not_collected)。"""
    mem = [str(c) for c in members]
    if not mem:
        return None
    n = seen = 0
    for c in mem:
        q = quotes.get(c)
        if not q:
            continue
        if q.get("trade_status") not in (None, "", "交易"):
            seen += 1
            continue
        px, dn = _f(q.get("price")), valid_limit_down(q)
        if px is None or px <= 0 or dn is None:
            continue
        seen += 1
        if px <= dn + LIMIT_EPS:
            n += 1
    if len(mem) - seen > MISSING_MAJORITY * len(mem):
        return None
    return n


def pct_readings(
    members: Sequence[str], quotes: Mapping[str, Mapping[str, Any]]
) -> tuple[float | None, float | None, str | None]:
    """(成员涨幅中位, 上涨占比 0~100, 缺失语义)· 成员里快照没有行(或没涨幅)的占比 > `MISSING_MAJORITY` ⇒ 两格都空."""
    if not members:
        return None, None, NOT_COLLECTED
    pcts = [
        p for p in (_f((quotes.get(c) or {}).get("pct_change")) for c in members) if p is not None
    ]
    if len(members) - len(pcts) > MISSING_MAJORITY * len(members):
        return None, None, NOT_COLLECTED
    up = round(100.0 * sum(1 for p in pcts if p > 0) / len(pcts), 4) if pcts else None
    return median_or_none(pcts), up, None


def line_day_at(
    members: set[str],
    snap_codes: Mapping[str, Mapping[str, Any]],
    *,
    n_limit_down: int | None,
    big_loss: int | None,
    premium_neg: bool | None,
    halted_codes: frozenset[str] = frozenset(),
) -> Any:
    """一张涨停池快照上本线的 `LineDay`(四类判法的输入 · 字段同夜里 `build_line_days`)· `halted_codes` = 此刻停牌的票(H 类剔昨日高度用)."""
    from src.fetch.line_state import LineDay

    mine = [snap_codes.get(c) or {} for c in members if c in snap_codes]
    ups = [v for v in mine if v.get("st") == "U"]
    return LineDay(
        n_up=len(ups),
        max_board=max((_i(v.get("boards")) or 0 for v in ups), default=0),
        n_blow=sum(1 for v in mine if v.get("st") == "Z"),
        n_limit_down=n_limit_down,
        big_loss=big_loss,
        premium_neg=premium_neg,
        boards=tuple(
            sorted(
                (c, _i((snap_codes.get(c) or {}).get("boards")) or 0)
                for c in members
                if (snap_codes.get(c) or {}).get("st") == "U"
            )
        ),
        halted_codes=halted_codes,
    )


def halted_now(prev: Any, quotes: Mapping[str, Mapping[str, Any]] | None) -> frozenset[str]:
    """昨日线读数里那几只(昨日涨停 · 昨日停牌挂着高度)此刻是否停牌(纯函数 · 台账 #1250 C · H 类剔昨日高度用).

    快照里有行且 `trade_status` 不是交易 ⇒ 停牌。快照里没这只 / 整张快照不可用 ⇒ 不新造信息:昨日停牌挂着高度的那几只
    照旧当停牌(复牌要看得见才算),昨日涨停的照旧算进昨日高度(与改前同)。
    """
    if prev is None:
        return frozenset()
    held = {str(c) for c, _b in getattr(prev, "halted_heights", ())}
    ups = {str(c) for c, _b in getattr(prev, "boards", ())}
    out = set()
    for c in held | ups:
        q = (quotes or {}).get(c)
        if q is None:
            if c in held:
                out.add(c)
        elif q.get("trade_status") not in (None, "", "交易"):
            out.add(c)
    return frozenset(out)


def peak_sealed(members: set[str], history: Mapping[str, Sequence[tuple[Any, ...]]]) -> int | None:
    """今天到此刻本线封板家数的峰值(每张快照数一次 · 成员按此刻的归属)· 一张快照都没有 ⇒ None."""
    per: dict[datetime, int] = {}
    for c, recs in history.items():
        for rec in recs:
            t, st = rec[0], rec[1]
            per.setdefault(t, 0)
            if c in members and st == "U":
                per[t] += 1
    return max(per.values()) if per else None


def m_class_inputs(
    yday_up_codes: Sequence[tuple[str, str]],
    quotes: Mapping[str, Mapping[str, Any]],
    market_mean: float | None,
    market_sd: float | None,
) -> tuple[int | None, bool | None]:
    """M 类(昨停股今日亏钱)两个读数:大面只数(≤ −半个板幅)· 溢价显著转负(`line_state.premium_significant_negative`)."""
    from src.db.ignition import board_limit_pct_from_code
    from src.fetch.line_state import premium_significant_negative

    pcts: list[float] = []
    bl = 0
    for code, name in yday_up_codes:
        v = _f((quotes.get(code) or {}).get("pct_change"))
        if v is None:
            continue
        pcts.append(v)
        bp = board_limit_pct_from_code(code, name or "")
        if bp is None:
            continue
        bl += 1 if v <= -(bp * 100.0 / 2.0) else 0
    if not pcts:
        return None, None
    return bl, premium_significant_negative(pcts, market_mean, market_sd)


def etf_for_line(line_key: str, etf_map: Mapping[str, Mapping[str, Any]]) -> str | None:
    """线 → 映射表里的行业 ETF(映射到这条线的多只取规模最大的 · 同规模取码小的)· 没有 ⇒ None."""
    cands = [
        (-(_f((e or {}).get("scale_yi")) or 0.0), str(code))
        for code, e in (etf_map or {}).items()
        if line_key in [str(x) for x in (e or {}).get("lines") or []]
    ]
    return min(cands)[1] if cands else None


def _load_etf_map() -> dict[str, dict[str, Any]]:
    """宽线 ETF 映射表(静态配置 `config/etf_line_map.yaml` · 读不到 ⇒ 空 · 线全按 not_applicable)."""
    try:
        from src.core.etf_line_map import etf_map

        return dict(etf_map())
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"line_facts · ETF 映射表读不到 ⇒ 线 ETF 列全空 · {type(e).__name__}: {e!s:.80}"
        )
        return {}


# ═════════════════════════════ 构建 ═════════════════════════════


# ═════════════════════════════ 应急档(W2a 组 7 · W0-SPEC §1.1 第 4 条)═════════════════════════════

#: 应急档清空那一格时写进 cell_missing 的说明键(值 = {列: 一句} · 不是缺失语义 · 读方按「_」开头的键跳过)
WHY_KEY = "_why"
EMERGENCY_NO_DATA = "应急口无此数"


def emergency_no_columns(prefix: str, columns: Iterable[str]) -> list[str]:
    """读数字典里 `<prefix>.<列>` 标了 `emergency: "no"` 的列(行情走应急口那一拍没有这个数)· 字典读不到 ⇒ [](不猜)."""
    try:
        from src.core.reading_dictionary import reading
    except Exception:  # noqa: BLE001 · 字典读口不在 ⇒ 不清空(只记)
        return []
    out: list[str] = []
    for col in columns:
        try:
            e = reading(f"{prefix}.{col}")
        except Exception:  # noqa: BLE001 · 字典读坏 ⇒ 这一列不清空
            e = None
        if e is not None and str(e.get("emergency") or "") == "no":
            out.append(col)
    return out


def apply_emergency(
    row: dict[str, Any],
    prefix: str,
    columns: Iterable[str],
    *,
    enum_unknown: Mapping[str, Any] | None = None,
) -> list[str]:
    """这一拍行情走应急口 ⇒ 字典里 `emergency: no` 的列写 NULL(闭集列写 unknown)+ cell_missing not_collected「应急口无此数」·
    不拿旧值顶(就地改 `row` · 返清掉的列)。`row["source"]` 不是应急口来源 ⇒ 不动。"""
    from src.db.market_snapshot import is_emergency_source

    if not is_emergency_source(row.get("source")):
        return []
    cols = emergency_no_columns(prefix, columns)
    miss = row.setdefault("cell_missing", {})
    why = dict(miss.get(WHY_KEY) or {})
    for col in cols:
        row[col] = (enum_unknown or {}).get(col)
        miss[col] = NOT_COLLECTED
        why[col] = EMERGENCY_NO_DATA
    if why:
        miss[WHY_KEY] = why
    return cols


# ═════════════════════════════ 同刻累计量比(W2a 组 6)═════════════════════════════

#: 回修 10:按各日同一时分的确切拍点(北京时分截到分钟 · `tick_of` 同口径)走主键 (trade_date, tick_ts, code),
#: 不再逐日整表按「时分」过滤(一天 48 拍 × 全市场 · 20 天要扫几百万行)
_SQL_SAME_TIME = """
SELECT trade_date, code, volume, amount FROM market_snapshot_5min
WHERE trade_date = ANY(%(days)s) AND tick_ts = ANY(%(ticks)s) AND code = ANY(%(codes)s)
  AND tick_kind = 'regular'
"""
_SQL_AVG_DAILY = """
SELECT code, avg(volume) AS v, avg(amount) AS a, count(*) AS n FROM (
  SELECT code, volume, amount, row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
  FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date < %(d)s AND volume > 0
) x WHERE rn <= %(n)s GROUP BY code
"""


def cum_share(tick: datetime) -> float:
    """09:30 那根(开盘集合竞价)起到 `tick` 的全天成交期望占比(`tactic_events` 时段剖面 · 现成口径)."""
    from src.fetch.broad_pulse import window_labels
    from src.fetch.tactic_events import minute_share

    return minute_share("09:30") + sum(
        minute_share(lb) for lb in window_labels(time(9, 30), as_cn(tick).time())
    )


def same_time_inputs(
    conn: Any, trade_date: date, tick: datetime | None, codes: Iterable[str]
) -> dict[str, Any]:
    """同刻累计量比的两份底(只读 < trade_date 的行 · 不看当天之后)⇒ {days, hist, avg, hm, market_days}.

    `days` = trade_date 之前最近 `SAME_TIME_LOOKBACK_TD` 个交易日;`hist` = {码: {日: (量, 额)}}(那些天同一时刻 ·
    `tick` 的北京时分 · 那一拍的累计量额);`avg` = {码: (近 5 日日均量, 日均额)};`market_days` = 那一刻有拍的日子。"""
    cs = sorted({str(c) for c in codes if c})
    out: dict[str, Any] = {"days": [], "hist": {}, "avg": {}, "hm": None, "market_days": set()}
    if not cs or tick is None:
        return out
    days = recent_trading_days(conn, trade_date, SAME_TIME_LOOKBACK_TD)
    hm = as_cn(tick).time().replace(second=0, microsecond=0)
    out.update(days=days, hm=hm)
    if days:
        ticks = [tick_of(datetime.combine(dd, hm)) for dd in days]  # 无时区 ⇒ 按北京认
        for r in _rows(conn, _SQL_SAME_TIME, {"codes": cs, "days": days, "ticks": ticks}):
            out["hist"].setdefault(str(r["code"]), {})[r["trade_date"]] = (
                _f(r.get("volume")),
                _f(r.get("amount")),
            )
            out["market_days"].add(r["trade_date"])
    for r in _rows(conn, _SQL_AVG_DAILY, {"codes": cs, "d": trade_date, "n": PROFILE_AVG_TD}):
        out["avg"][str(r["code"])] = (_f(r.get("v")), _f(r.get("a")))
    return out


def stock_same_time_ratio(
    code: str, quote: Mapping[str, Any] | None, st: Mapping[str, Any], tick: datetime | None
) -> tuple[float | None, str | None]:
    """本票当日累计量 ÷ 本票近 20 日同刻累计量均值 ⇒ (比, 口径)(纯函数).

    这只票近 20 个交易日每天同刻都有拍 ⇒ `same_time_20d`;不足 ⇒ 时段剖面口径(累计量 ÷(近 5 日日均量 ×
    开盘至此刻的期望占比 · `tactic_events.VOLUME_PROFILE`))`profile` · 都算不出 ⇒ (None, None)。"""
    v = _f((quote or {}).get("volume"))
    if v is None or tick is None:
        return None, None
    days = list(st.get("days") or [])
    h = (st.get("hist") or {}).get(code) or {}
    vols = [h[dd][0] for dd in days if dd in h and h[dd][0] is not None]
    if len(days) >= SAME_TIME_LOOKBACK_TD and len(vols) >= SAME_TIME_LOOKBACK_TD:
        m = sum(vols) / len(vols)
        return (round(v / m, 4), BASIS_SAME_TIME) if m > 0 else (None, None)
    avg_v = ((st.get("avg") or {}).get(code) or (None, None))[0]
    share = cum_share(tick)
    if avg_v and avg_v > 0 and share > 0:
        return round(v / (avg_v * share), 4), BASIS_PROFILE
    return None, None


def line_same_time_ratio(
    members: Iterable[str],
    quotes: Mapping[str, Mapping[str, Any]],
    st: Mapping[str, Any],
    tick: datetime | None,
) -> tuple[float | None, str | None]:
    """成员当日累计成交额之和 ÷ 近 20 日同刻累计额之和的均值 ⇒ (比, 口径)(纯函数).

    🔴 回修 5:**分子分母同一批成员** —— 只算「今天有额 ∧ 有底」的成员(`same_time_20d`:近 20 个交易日这一刻每天都有拍;
    `profile`:近 5 日日均额有值),缺底的成员不当 0 进分母;有底的成员不到今天有额成员的一半 ⇒ (None, None)(调用方写 NULL + not_collected)。
    口径:快照表近 20 个交易日每天都有这一刻的拍 ⇒ `same_time_20d`;不足 ⇒ 时段剖面口径
    (Σ 累计额 ÷ Σ(近 5 日日均额 × 期望占比))`profile`。"""
    mem = [str(c) for c in members if _f((quotes.get(c) or {}).get("amount")) is not None]
    if not mem or tick is None:
        return None, None
    days = list(st.get("days") or [])
    mdays = set(st.get("market_days") or ())
    if len(days) >= SAME_TIME_LOOKBACK_TD and all(dd in mdays for dd in days):
        hist = st.get("hist") or {}
        batch = [
            c
            for c in mem
            if all(((hist.get(c) or {}).get(dd) or (None, None))[1] is not None for dd in days)
        ]
        if 2 * len(batch) < len(mem):
            return None, None
        today = sum(_f(quotes[c].get("amount")) or 0.0 for c in batch)
        sums = [sum(float((hist[c][dd])[1] or 0.0) for c in batch) for dd in days]
        m = sum(sums) / len(sums)
        return (round(today / m, 4), BASIS_SAME_TIME) if m > 0 else (None, None)
    avg = st.get("avg") or {}
    batch = [c for c in mem if ((avg.get(c) or (None, None))[1] or 0.0) > 0]
    if 2 * len(batch) < len(mem):
        return None, None
    share = cum_share(tick)
    base = sum(float(avg[c][1]) for c in batch) * share
    if base > 0:
        today = sum(_f(quotes[c].get("amount")) or 0.0 for c in batch)
        return round(today / base, 4), BASIS_PROFILE
    return None, None


_SQL_PLAYBOOK_POOLS = """
SELECT body->'pools' AS pools FROM playbook_versions
 WHERE plan_date = %(d)s AND written_at <= %(t)s
 ORDER BY version DESC LIMIT 1
"""
_SQL_HINTS = """
SELECT target_kind, target_key FROM user_hints WHERE trade_date = %(d)s AND recorded_at <= %(t)s ORDER BY id
"""
#: 候选池 / 提示里的对象类别 ⇒ 线表对象类别
_TARGET_KIND = {"line": "reason", "cluster": "cluster", "board": "board"}


def _object_key(kind: str, key: str) -> str:
    """候选池 / 提示的对象 ⇒ 线表对象键(已带前缀原样 · 板块 ⇒ `board:<名>` · 线 ⇒ `reason:<词>` · 簇 ⇒ `cluster:<码>`)."""
    pre = {"reason": "reason:", "cluster": "cluster:", "board": "board:"}[kind]
    return key if key.startswith(pre) else f"{pre}{key}"


# rule:readings.line_confirm_expand
def playbook_pool_asof(conn: Any, d: date, t: datetime) -> dict[str, Any]:
    """打法表当日最新版(写入 ≤ t)三本账的候选池 ⇒ {codes: set, objects: [(键, 类别)]}(读不到 ⇒ 空 · D3)."""
    got = _safe_rows(conn, _SQL_PLAYBOOK_POOLS, {"d": d, "t": as_cn(t)}) or []
    pools = (got[0].get("pools") if got else None) or {}
    codes: set[str] = set()
    objs: dict[str, str] = {}
    if isinstance(pools, dict):
        for items in pools.values():
            for it in items if isinstance(items, list) else []:
                if not isinstance(it, dict):
                    continue
                key, kind = str(it.get("key") or "").strip(), str(it.get("kind") or "")
                if not key:
                    continue
                if kind == "stock" or (key.isdigit() and len(key) == 6):
                    codes.add(key)
                elif kind in _TARGET_KIND:
                    objs.setdefault(_object_key(_TARGET_KIND[kind], key), _TARGET_KIND[kind])
    return {"codes": codes, "objects": sorted(objs.items())}


def user_hints_asof(conn: Any, d: date, t: datetime) -> list[dict[str, Any]]:
    """用户当日的提示(写入 ≤ t · D3)⇒ [{object_key, kind, codes}](票 ⇒ codes · 对象 ⇒ 对象键 · 读不到 ⇒ [])."""
    out: list[dict[str, Any]] = []
    for r in _safe_rows(conn, _SQL_HINTS, {"d": d, "t": as_cn(t)}) or []:
        tk, key = str(r.get("target_kind") or ""), str(r.get("target_key") or "").strip()
        if not key:
            continue
        if tk == "stock":
            out.append({"object_key": None, "kind": "stock", "codes": [key]})
        elif tk in _TARGET_KIND:
            k = _TARGET_KIND[tk]
            out.append({"object_key": _object_key(k, key), "kind": k, "codes": []})
    return out


def load_context(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """一拍要读的全部输入(只读 ≤ as_of 的行)· 成员表构建同一份(`member_facts` 传进来,不重读)."""
    from src.fetch.home_line import homes_asof, page_rows_asof, row_codes

    t = as_cn(as_of)
    page_rows = page_rows_asof(conn, t)
    prev_day = prev_trading_day(conn, trade_date)
    snap = _limit_snapshot(conn, trade_date, t)
    history = limit_history(conn, trade_date, t)
    holdings = holdings_asof(conn, t)
    named = named_asof(conn, trade_date, t)
    days = recent_trading_days(conn, trade_date, MEMBER_LOOKBACK_TD)
    recent_limit = (
        {str(r["code"]) for r in _rows(conn, _SQL_LIMIT_CODES_WINDOW, {"days": days})}
        if days
        else set()
    )
    universe: set[str] = set(recent_limit) | set(holdings) | set(named)
    # 🔴 全盘复盘 12-03 · D3:打法表三本账候选池(当日最新版)· 用户提示(当日 · 写入 ≤ as_of)进成员面与盯盘面
    pool = playbook_pool_asof(conn, trade_date, t)
    hints = user_hints_asof(conn, trade_date, t)
    universe |= set(pool["codes"]) | {c for h in hints for c in h.get("codes") or []}
    for r in page_rows:
        universe |= row_codes(r)
    if snap:
        universe |= set(snap["codes"]) | set(snap["cluster_of"])
    # 回修 2:归属唯一取法 = homes_asof(那一拍的结果 · 含当天裁定与涨停池快照)· 成员表与线表都只读它
    homes = homes_asof(conn, universe, t, rows=page_rows)
    lines, meta, home_of = build_membership(page_rows=page_rows, universe=universe, homes=homes)
    kind = "auction" if is_auction_tick(t) else "regular"
    msnap = snapshot_asof(conn, trade_date, t, tick_kind=kind)
    same_time = same_time_inputs(conn, trade_date, msnap.get("tick_ts"), universe)
    return {
        "trade_date": trade_date,
        "as_of": t,
        "tick_ts": tick_of(t),
        "tick_kind": kind,
        "prev_day": prev_day,
        "page_rows": page_rows,
        "snap": snap,
        "history": history,
        "holdings": holdings,
        "named": named,
        "universe": universe,
        "homes": homes,
        "lines": lines,
        "line_meta": meta,
        "home_of": home_of,
        "msnap": msnap,
        "same_time": same_time,
        "candidates": sorted(pool["codes"]),
        "candidate_objects": pool["objects"],
        "hints": hints,
    }


def night_line_states(conn: Any, ctx: Mapping[str, Any]) -> dict[str, Any]:
    """线状态的夜里一半(昨夜的态 · 昨日各线读数 · 昨日涨停股归属)· 夜里那把尺 `load_split_states(as_of=)`.

    公开名(W4d 回修二 · 原给快核开盘头几分钟取夜里那一半 · 那个读方 `desk_floors._night_half_state` 已随死件删 · 派工单 R4);旧名 `_line_state_inputs` 留作别名。"""
    from src.fetch.direction_phase_leg_guard import load_split_states

    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            _rows_, _q, st = load_split_states(cur, ctx["trade_date"], None, as_of=ctx["as_of"])
    except Exception as e:  # noqa: BLE001 · 夜里那一半读不到 ⇒ 这一拍所有线 unknown(回修 1 · 不当昨夜无态)
        why = f"{type(e).__name__}: {e!s:.100}"
        logger.warning(f"line_facts · 昨夜线状态读不到 ⇒ 这一拍所有线 unknown · {why}")
        return {
            "ok": False,
            "error": why,
            "night": {},
            "prev": {},
            "homes": {},
            "homes_night": {},
            "memos": {},
            "data_day": None,
        }
    d0 = st.get("data_day")
    night: dict[str, str] = {}
    for k in st.get("distribute") or {}:
        night[str(k)] = "distribute"
    for k in st.get("pending") or {}:
        night.setdefault(str(k), "pending")
    return {
        "ok": True,
        "night": night,
        "prev": dict((st.get("line_days") or {}).get(d0) or {}),
        "homes": dict(st.get("homes") or {}),
        # 🔴 DEC-341 · 包 B1:昨日读数的归属(夜里那份 · M 类「昨日涨停票归哪条线」与昨日线读数同一个口径)· 收盘那一拍的防抖记忆
        "homes_night": dict(st.get("homes_night") or st.get("homes") or {}),
        "memos": dict(st.get("memos") or {}),
        "data_day": d0,
    }


_line_state_inputs = night_line_states  # 旧名(W2a 内部调用与旧引用照用)


def _env_premium(conn: Any, d: date, t: datetime) -> tuple[float | None, float | None]:
    """全市场昨停溢价均值与横截面 sd(读数作业每拍摘要 · ≤ t 最近一拍 · 过期 ⇒ 缺)."""
    from src.analytics import env_gear as eg

    got = _rows(conn, _SQL_ENV_LIVE, {"d": d, "t": naive_cn(t)})
    if not got or not is_fresh(got[0]["created_at"], t):
        return None, None
    raw = got[0].get("rd")
    rd: dict[str, Any] = raw if isinstance(raw, dict) else {}
    return _f(rd.get(eg.K_PREMIUM)), _f(rd.get(eg.K_PREMIUM_SD))


def _broad_pulse_etf(conn: Any, d: date, t: datetime) -> dict[str, dict[str, Any]] | None:
    got = _rows(conn, _SQL_BROAD_PULSE, {"d": d, "t": naive_cn(t)})
    if not got or not is_fresh(got[0]["created_at"], t):
        return None
    per = got[0].get("per")
    return dict(per) if isinstance(per, dict) else {}


def _auction_quotes(
    msnap: Mapping[str, Any], names: Mapping[str, str]
) -> dict[str, dict[str, Any]]:
    """竞价那一拍的逐票行 ⇒ `line_auction_confirm.line_stats` 要的形状(统一键 · 涨跌幅叫 change_pct)."""
    out: dict[str, dict[str, Any]] = {}
    for c, r in (msnap.get("rows") or {}).items():
        out[c] = {
            "price": r.get("price"),
            "pre_close": r.get("pre_close"),
            "change_pct": r.get("pct_change"),
            "limit_up": r.get("limit_up"),
            "name": names.get(c, ""),
        }
    return out


#: 昨夜线状态那一半读不到时写进 `_why` 的说明
NIGHT_STATE_UNREADABLE = "昨夜线状态读不到 ⇒ 这一拍不判(按未知拒买)"


def compute_line_rows(conn: Any, ctx: Mapping[str, Any]) -> list[dict[str, Any]]:
    """每一条线一行(读 `ctx` + 少量补读)· 不写库 · 只要行(要昨夜那一半读没读到 ⇒ `compute_line_rows_ex`)."""
    return compute_line_rows_ex(conn, ctx)[0]


# ═════════════════ 🔴 DEC-341 · 包 B1 · 三类对象 · 机器初判一把尺 · 读数扩面 ═════════════════

#: 新列(线表 · 0347)· 与 NULLABLE_COLUMNS 分开(旧行没有 · 守底的缺失语义照补)
OBJECT_COLUMNS: tuple[str, ...] = (
    "object_kind",
    "machine_state",
    "machine_basis",
    "state",
    "state_source",
    "state_ruling_id",
    "established_at",
    "members_empty",
)
EXTRA_NULLABLE: tuple[str, ...] = (
    "max_board",
    "prev_max_board",
    "sealed_share",
    "amount_yi",
    "peak10_ratio",
    "member_absorb_share",
    "member_no_new_low_share",
    "member_pullback_median",
    "catalyst_level",
    "catalyst_fresh",
    "catalyst_date",
    "ladder",
    "ladder_shape",
    "leader_price",
    "front_vs_core_pp",
    "board_up_share",
    "seesaw_spread",
)
#: 线级催化回看几个交易日(B 类 · 与 E1 票卡 `CATALYST_LOOKBACK_DAYS` 同量级 · 一周)
CATALYST_LOOKBACK_TD = 5
#: 同一天几只成员同时有快讯 / 研报类催化才算「产业级」(B 类起步值)
CATALYST_INDUSTRY_MIN = 3
#: 近几个交易日的日峰值当「近 10 日峰值」(规则原文「相对自己近 10 日峰值」)
PEAK_LOOKBACK_TD = 10
#: 中军:没封过板的成员里成交额前几只(与 `member_facts.ROLE_CORE_N` 同值 · 那边归成员表 · 这里只算线级同角色强弱)
CORE_N = 3
#: 机器初判 ⇒ 旧列 `line_state` 的闭集(旧读方照读)
_OLD_STATE: dict[str, str] = {
    "normal": "ok",
    "reaccumulate": "ok",
    "pending_split": "pending_split",
    "distribution": "distribute_confirmed",
    "unknown": "unknown",
}

_SQL_ESTABLISHED_TODAY = """
SELECT line_key, object_kind, min(tick_ts) AS first_at, max(line_name) AS line_name, max(cluster_id) AS cluster_id
  FROM line_tick_5min WHERE trade_date = %(d)s AND tick_ts < %(t)s GROUP BY line_key, object_kind
"""
_SQL_PREV_MEMO = """
SELECT DISTINCT ON (line_key) line_key, machine_state, machine_basis, tick_ts FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND tick_ts < %(t)s AND machine_state IS NOT NULL
 ORDER BY line_key, tick_ts DESC
"""
_SQL_PEAK10 = """
SELECT line_key, max(n_sealed) AS ns, max(member_up_share) AS us FROM line_tick_5min
 WHERE trade_date = ANY(%(days)s) AND tick_kind = 'regular' GROUP BY line_key
"""
_SQL_PREV_MEMBER_FORMS = """
SELECT code, form_absorb, form_no_new_low, drawdown_from_high_pct FROM line_member_tick
 WHERE trade_date = %(d)s AND tick_ts = (SELECT max(tick_ts) FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts < %(t)s)
"""
_SQL_PREV_DAY_LIMITS = """
SELECT code, stock_name, limit_status, limit_times FROM limit_list_daily
 WHERE trade_date = %(d)s AND code = ANY(%(codes)s) AND limit_status IN ('U', 'Z', 'D')
"""
_SQL_CATALYST_FACTS = """
SELECT code, trade_date AS day, kind, strength FROM catalyst_facts
 WHERE code = ANY(%(codes)s) AND trade_date = ANY(%(days)s) AND strength IN ('强', '中')
   AND kind IN ('政策', '快讯', '公告', '研报') AND created_at <= %(t)s
"""
_SQL_HARD_POS = """
SELECT code, event_date AS day FROM hard_facts
 WHERE code = ANY(%(codes)s) AND event_date = ANY(%(days)s) AND polarity = 'positive' AND created_at <= %(t)s
"""


def _safe_rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """读一张辅助表(保存点 · 读失败 ⇒ None · 不毒化整拍事务)."""
    try:
        with conn.transaction():
            return _rows(conn, sql, params)
    except Exception as e:  # noqa: BLE001 · 辅助读数缺 ⇒ 对应格写缺位
        logger.warning(f"line_facts · 辅助读数读不到 · {type(e).__name__}: {e!s:.100}")
        return None


def ladder_of(boards: Sequence[int]) -> tuple[dict[str, int], str]:
    """梯队一格(纯函数):此刻封着的票的连板数 ⇒ ({连板数: 家数}, complete / gapped / single_tier / none)."""
    if not boards:
        return {}, "none"
    cnt: dict[int, int] = {}
    for b in boards:
        cnt[int(b)] = cnt.get(int(b), 0) + 1
    lv = sorted(cnt)
    if len(lv) == 1:
        shape = "single_tier"
    elif all(x in cnt for x in range(1, max(lv) + 1)):
        shape = "complete"
    else:
        shape = "gapped"
    return {str(k): cnt[k] for k in lv}, shape


def catalyst_of(
    facts: Sequence[Mapping[str, Any]], days_desc: Sequence[date]
) -> tuple[str, str, date | None]:
    """线级催化(纯函数):成员近几天的催化 ⇒ (级别, 新鲜度, 最近日期).

    级别:政策 ⇒ macro;同一天 ≥ `CATALYST_INDUSTRY_MIN` 只成员带快讯 / 研报类 ⇒ industry;公告 / 正面硬事实 ⇒ company;没有 ⇒ none。
    新鲜度:回看窗里只有一天有催化 ⇒ first;两天以上 ⇒ reconfirm。"""
    if not facts:
        return "none", "none", None
    by_day: dict[date, list[Mapping[str, Any]]] = {}
    for f in facts:
        by_day.setdefault(f["day"], []).append(f)
    level = "company"
    for _d, fs in by_day.items():
        if any(f.get("kind") == "政策" for f in fs):
            level = "macro"
            break
        if (
            len({f["code"] for f in fs if f.get("kind") in ("快讯", "研报")})
            >= CATALYST_INDUSTRY_MIN
        ):
            level = "industry"
    last = max(by_day)
    fresh = "first" if len(by_day) == 1 else "reconfirm"
    _ = days_desc
    return level, fresh, last


def prev_lineday_of(
    rows: Sequence[Mapping[str, Any]], members: set[str], halted: frozenset[str] = frozenset()
) -> Any:
    """上一交易日涨跌停池里本对象成员的 `LineDay`(板块对象用 · 纯函数)· 成员一只都没上池 ⇒ 0 封 0 炸."""
    from src.fetch.line_state import LineDay

    mine = [r for r in rows if str(r["code"]) in members]
    ups = [r for r in mine if r.get("limit_status") == "U"]
    return LineDay(
        n_up=len(ups),
        max_board=max((int(r.get("limit_times") or 1) for r in ups), default=0),
        n_blow=sum(1 for r in mine if r.get("limit_status") == "Z"),
        n_limit_down=sum(1 for r in mine if r.get("limit_status") == "D"),
        boards=tuple(sorted((str(r["code"]), int(r.get("limit_times") or 1)) for r in ups)),
        halted_codes=halted,
    )


def merge_linedays(days: Sequence[Any]) -> Any:
    """几条成员线的 `LineDay` 合成簇的一天(纯函数 · 家数相加 · 高度取最高 · 缺的类按缺)."""
    from src.fetch.line_state import LineDay

    ds = [x for x in days if x is not None]
    if not ds:
        return None

    def _sum(attr: str) -> int | None:
        vals = [getattr(x, attr) for x in ds]
        return None if any(v is None for v in vals) else int(sum(vals))

    return LineDay(
        n_up=sum(x.n_up for x in ds),
        max_board=max(x.max_board for x in ds),
        n_blow=_sum("n_blow"),
        n_limit_down=_sum("n_limit_down"),
        big_loss=_sum("big_loss"),
        premium_neg=None,
        boards=tuple(sorted(b for x in ds for b in x.boards)),
        halted_heights=tuple(sorted(h for x in ds for h in x.halted_heights)),
        halted_codes=frozenset().union(*(x.halted_codes for x in ds)),
    )


def object_set(conn: Any, ctx: Mapping[str, Any]) -> dict[str, Any]:
    """这一拍要出行的对象(纯读 · 整拍事务里不联网)⇒ {objects: [(键, 类别, {码: 归属口径}, meta)], established: {键: 时刻},
    clusters, boards, cluster_of_line}.

    - 原因词线 = `ctx['lines']` ∪ 当天成立过的(B3:当天成立过的线当天每一拍都有行 · 成员掉到 0 也留行并标成员已空)
    - 题材簇 = 有效簇(`theme_cluster.valid_clusters`)· 成员 = 成员线的成员 ∪ 核心池(没删掉的)
    - 板块 = S0 板块强度榜前 `BOARD_CARD_TOP_N` ∪ 当天成立过的(`board_objects.board_objects`)"""
    from src.db import theme_cluster as tc
    from src.fetch.board_objects import board_objects

    d: date = ctx["trade_date"]
    t: datetime = ctx["as_of"]
    est_rows = _safe_rows(conn, _SQL_ESTABLISHED_TODAY, {"d": d, "t": ctx["tick_ts"]}) or []
    established = {str(r["line_key"]): r["first_at"] for r in est_rows}
    lines = {k: dict(v) for k, v in ctx["lines"].items()}
    meta = {k: dict(v) for k, v in ctx["line_meta"].items()}
    for r in est_rows:
        k = str(r["line_key"])
        if r.get("object_kind") == "reason" and k not in lines:
            lines[k] = {}
            meta.setdefault(
                k, {"cluster_id": r.get("cluster_id"), "line_name": r.get("line_name") or k}
            )
    objects: list[tuple[str, str, dict[str, str], dict[str, Any]]] = [
        (k, "reason", lines[k], meta.get(k) or {}) for k in sorted(lines)
    ]
    try:
        with conn.transaction():
            clusters = tc.valid_clusters(conn, t)
            pools = {c["cluster_code"]: tc.pool_of(conn, c["cluster_code"], t) for c in clusters}
    except Exception as e:  # noqa: BLE001 · 簇读不到 ⇒ 这一拍没有簇对象(成员线照出)
        logger.warning(f"line_facts · 有效簇读不到 · {type(e).__name__}: {e!s:.100}")
        clusters, pools = [], {}
    col: dict[str, str] = {}
    for c in clusters:
        mb: dict[str, str] = {}
        for lk in c["member_lines"]:
            col.setdefault(lk, c["cluster_key"])
            mb.update(lines.get(lk) or {})
        for p in pools.get(c["cluster_code"], []):
            mb.setdefault(str(p["code"]), "ruled" if p.get("source") == "model" else "inferred")
        objects.append(
            (
                c["cluster_key"],
                "cluster",
                mb,
                {"cluster_id": None, "line_name": c["name"], "cluster": c},
            )
        )
    try:
        with conn.transaction():
            boards = board_objects(conn, ctx)
    except Exception as e:  # noqa: BLE001 · 板块对象读不到 ⇒ 这一拍没有板块对象
        logger.warning(f"line_facts · 板块对象读不到 · {type(e).__name__}: {e!s:.100}")
        boards = {}
    for k in sorted(boards):
        b = boards[k]
        objects.append(
            (
                k,
                "board",
                dict.fromkeys(sorted(b["members"]), "inferred"),
                {"cluster_id": None, "line_name": b["name"], "board": b},
            )
        )
    return {
        "objects": objects,
        "established": established,
        "clusters": clusters,
        "pools": pools,
        "boards": boards,
        "cluster_of_line": col,
    }


def effective_state(machine: str, ruling: Mapping[str, Any] | None) -> tuple[str, str, int | None]:
    """生效状态(纯函数 · 与 `desk_floors.object_state` 同一个规则):有效裁定 ⇒ (裁定值, model, id);否则 ⇒ (机器初判, machine, None)."""
    if ruling:
        return (
            str(ruling["state"]),
            "model",
            int(ruling["id"]) if ruling.get("id") is not None else None,
        )
    return machine, "machine", None


def map_line_state(state: str) -> str:
    """生效状态 ⇒ 旧列 `line_state` 的闭集(ok / pending_split / distribute_confirmed / unknown · 旧读方照读)."""
    return _OLD_STATE.get(str(state), "unknown")


def _safe_price_bars(
    conn: Any, codes: Sequence[str], days: Sequence[date]
) -> dict[str, dict[date, dict[str, Any]]]:
    """价类要的成员前复权日线(保存点 · 读失败 ⇒ {} · 价类记缺不当不成立)."""
    from src.analytics.object_price import load_bars

    try:
        with conn.transaction():
            return load_bars(conn, codes, days)
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 这一拍价类全缺
        logger.warning(f"line_facts · 价类日线读不到 · {type(e).__name__}: {e!s:.100}")
        return {}


def object_price_day(
    row: Mapping[str, Any],
    members: Iterable[str],
    days: Sequence[date],
    bars: Mapping[str, Mapping[date, Mapping[str, Any]]],
    up_hist: Sequence[float],
    today: date,
    quotes: Mapping[str, Mapping[str, Any]],
) -> Any:
    """一个对象这一拍的 `PriceDay`(纯函数 · 中位 / 上涨占比取本行已算好的 · 等权指数以 20 个交易日前为 100 · 末根 = 此刻快照)."""
    from src.analytics import object_price as op

    if not days:
        return op.price_day(
            med_pct=_f(row.get("member_pct_median")),
            up_share=_f(row.get("member_up_share")),
            floor=op.up_floor_of(list(up_hist)),
            stats=None,
        )
    base = days[-op.EQ_BASE_TD] if len(days) >= op.EQ_BASE_TD else days[0]
    idx = op.eq_index_bars(bars, days, members, base_day=base, today=today, today_quotes=quotes)
    return op.price_day(
        med_pct=_f(row.get("member_pct_median")),
        up_share=_f(row.get("member_up_share")),
        floor=op.up_floor_of(list(up_hist)),
        stats=op.index_stats(idx),
    )


# rule:phase.line_state
# rule:desk.line_count_two_snaps(家数五列与线状态取相隔 ≥ SNAP_PAIR_MIN_GAP_SEC 的两张快照 · 缺 / 过期 ⇒ NULL + not_collected)
# rule:auction.line_confirm_table(竞价行三列 · 算法 line_auction_confirm.line_stats · 成员不足 ⇒ not_collected)
# rule:board.first_class_object
def compute_line_rows_ex(
    conn: Any, ctx: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """每个对象一行(原因词线 · 题材簇 · 板块)+ 这一拍的构建说明 {night_state_ok, night_state_error, objects}(读 `ctx` + 少量补读)· 不写库.

    🔴 回修 1:常规拍里夜里那一半读不到 ⇒ **所有线** 机器初判 `unknown`(不当昨夜无态)。
    🔴 DEC-341 · 包 B1:状态 = `line_state.judge_state` 一把尺(盘中一拍 · 防抖记忆接上一拍的 `machine_basis` · 当天第一拍接昨夜
    那一把尺的结论)· 门槛走滚动口径 · 早盘高度按同一时刻比;生效状态 = 有效模型裁定 ⇒ 裁定 · 否则机器初判(旧列 `line_state` 照翻)。"""
    from src.analytics import object_price as op
    from src.analytics.line_scale import accum_factor
    from src.analytics.rolling_thresholds import height_judged, line_state_thresholds
    from src.db.line_state_ruling import effective_rulings
    from src.fetch.line_auction_confirm import MIN_MEMBERS, line_stats
    from src.fetch.line_state import (
        BEAT_TICK,
        CLASS_ORDER,
        judge_state,
        memo_from_basis,
        prev_height,
        rule_set_for,
    )

    d: date = ctx["trade_date"]
    t: datetime = ctx["as_of"]
    kind: str = ctx["tick_kind"]
    snap = ctx["snap"]
    history = ctx["history"]
    msnap = ctx["msnap"]
    quotes: dict[str, dict[str, Any]] = msnap.get("rows") or {}
    snap_fresh = bool(snap) and is_fresh(snap["at"], t)
    m_fresh = bool(quotes) and is_fresh(msnap.get("tick_ts"), t)
    source = str(msnap.get("source") or "no_market_snapshot")
    s1 = s15 = None
    if snap_fresh:
        s1 = _limit_snapshot_before(conn, d, snap["at"] - timedelta(seconds=SNAP_PAIR_MIN_GAP_SEC))
        if s1 is not None and not is_fresh(s1["at"], snap["at"]):
            s1 = None
        s15 = _limit_snapshot_before(conn, d, snap["at"] - timedelta(minutes=NEW_SEAL_WINDOW_MIN))
        if s15 is not None and not is_fresh(
            s15["at"], snap["at"], NEW_SEAL_WINDOW_MIN + SNAP_STALE_MIN
        ):
            s15 = None
    q1: dict[str, dict[str, Any]] = {}
    if s1 is not None:
        m1 = snapshot_asof(conn, d, s1["at"], tick_kind="regular")
        q1 = m1["rows"] if is_fresh(m1.get("tick_ts"), s1["at"]) else {}
    ls = (
        _line_state_inputs(conn, ctx)
        if kind == "regular"
        else {"night": {}, "prev": {}, "homes": {}, "data_day": None, "memos": {}}
    )
    mean0, sd0 = _env_premium(conn, d, t) if kind == "regular" else (None, None)
    yups: dict[str, list[tuple[str, str]]] = {}
    homes_night = ls.get("homes_night") or ls.get("homes") or {}
    if ls.get("data_day") is not None:
        for r in _rows(conn, _SQL_PREV_UPS, {"d": ls["data_day"]}):
            h = homes_night.get(str(r["code"]))
            ck = getattr(h, "cluster_key", None)
            if ck:
                yups.setdefault(str(ck), []).append(
                    (str(r["code"]), str(r.get("stock_name") or ""))
                )
    etf_map = _load_etf_map()
    etf_now = _broad_pulse_etf(conn, d, t) if kind == "regular" else None
    names: dict[str, str] = {}
    if kind == "auction":
        names = {
            str(r["code"]): str(r.get("name") or "")
            for r in _rows(conn, _SQL_NAMES, {"codes": sorted(ctx["universe"])})
        }
    aq = _auction_quotes(msnap, names) if kind == "auction" else {}

    objs = object_set(conn, ctx)
    keys = [o[0] for o in objs["objects"]]
    thresholds = line_state_thresholds(conn, t) if kind == "regular" else {}
    hj, hj_basis = height_judged(conn, t) if kind == "regular" else (False, {})
    from src.fetch.market_mainline_daily import alias_key

    memos: dict[str, Any] = {}
    for r in _safe_rows(conn, _SQL_PREV_MEMO, {"d": d, "t": ctx["tick_ts"]}) or []:
        memos[str(r["line_key"])] = memo_from_basis(r.get("machine_basis"), r.get("machine_state"))
    prev_day = ctx.get("prev_day")
    if prev_day is not None:  # 簇 / 板块没有夜里那一半 ⇒ 接上一交易日最后一拍
        for r in (
            _safe_rows(
                conn,
                _SQL_PREV_MEMO,
                {"d": prev_day, "t": datetime.combine(prev_day, time(23, 59), tzinfo=t.tzinfo)},
            )
            or []
        ):
            k = str(r["line_key"])
            if k not in memos and not k.startswith("reason:"):
                memos[k] = memo_from_basis(r.get("machine_basis"), r.get("machine_state"))
    for k, m in (ls.get("memos") or {}).items():
        memos.setdefault(str(k), m)
        # 🔴 全盘复盘 12-03 · B6 / M001:改名的线(「某字辈」⇒「炒字概念(某)」)旧键上的防抖记忆接到新键
        memos.setdefault(alias_key(k), m)
    days10 = recent_trading_days(conn, d, PEAK_LOOKBACK_TD)
    peak10: dict[str, dict[str, Any]] = {}
    for r in (_safe_rows(conn, _SQL_PEAK10, {"days": days10}) or []) if days10 else []:
        k = alias_key(r["line_key"])  # 改名的线旧键的近 10 日峰值接到新键(取两者大的)
        old = peak10.get(k)
        if old is None or (_f(r.get("ns")) or 0) > (_f(old.get("ns")) or 0):
            peak10[k] = r
    pforms = {
        str(r["code"]): r
        for r in (_safe_rows(conn, _SQL_PREV_MEMBER_FORMS, {"d": d, "t": ctx["tick_ts"]}) or [])
    }
    all_members = sorted({c for o in objs["objects"] for c in o[2]})
    pdl = (
        _safe_rows(conn, _SQL_PREV_DAY_LIMITS, {"d": prev_day, "codes": all_members}) or []
        if prev_day is not None and all_members
        else []
    )
    cat_days = [d, *recent_trading_days(conn, d, CATALYST_LOOKBACK_TD - 1)]
    cats = (
        (
            _safe_rows(conn, _SQL_CATALYST_FACTS, {"codes": all_members, "days": cat_days, "t": t})
            or []
        )
        + (_safe_rows(conn, _SQL_HARD_POS, {"codes": all_members, "days": cat_days, "t": t}) or [])
        if all_members
        else []
    )
    cats_by_code: dict[str, list[dict[str, Any]]] = {}
    for f in cats:
        cats_by_code.setdefault(str(f["code"]), []).append({**f, "kind": f.get("kind") or "公告"})
    rulings = effective_rulings(conn, keys, t) if keys else {}
    # 🔴 全盘复盘 12-03 · B3「价」一类的输入:成员等权指数(近 30 个交易日前复权日线 + 此刻快照)· 对象自己同一时刻上涨占比的下尾
    price_days: list[date] = []
    price_bars: dict[str, dict[date, dict[str, Any]]] = {}
    up_hist: dict[str, list[float]] = {}
    mkt_amount = sum(_f(q.get("amount")) or 0.0 for q in quotes.values()) if m_fresh else 0.0
    if kind == "regular" and m_fresh:
        price_days = sorted(recent_trading_days(conn, d, op.EQ_WINDOW_TD - 1))
        price_bars = _safe_price_bars(conn, all_members, price_days)
        up_hist = op.up_share_history(
            conn, keys, recent_trading_days(conn, d, op.UP_FLOOR_LOOKBACK_TD), op.hm_of(t)
        )

    out: list[dict[str, Any]] = []
    for lk, okind, mem_basis, meta in objs["objects"]:
        members = set(mem_basis)
        miss: dict[str, str] = {}
        est = objs["established"].get(lk)
        row: dict[str, Any] = {
            "trade_date": d,
            "line_key": lk,
            "tick_ts": ctx["tick_ts"],
            "tick_kind": kind,
            "object_kind": okind,
            "cluster_id": meta.get("cluster_id"),
            "line_name": meta.get("line_name"),
            "n_members": len(members),
            "n_members_ruled": sum(1 for b in mem_basis.values() if b == "ruled"),
            "n_members_inferred": sum(1 for b in mem_basis.values() if b != "ruled"),
            "source": source,
            "established_at": est or ctx["tick_ts"],
            "members_empty": not members,
        }
        if row["cluster_id"] is None:
            miss["cluster_id"] = NOT_APPLICABLE
        if snap_fresh:
            row.update(limit_counts(members, snap["codes"], history, snap["at"]))
            if s15 is not None:
                was = {c for c, v in s15["codes"].items() if (v or {}).get("st") == "U"}
                row["n_new_sealed_15m"] = sum(
                    1
                    for c in members
                    if (snap["codes"].get(c) or {}).get("st") == "U" and c not in was
                )
            else:
                row["n_new_sealed_15m"] = None
                miss["n_new_sealed_15m"] = NOT_COLLECTED
        else:
            for c in ("n_sealed", "n_broken", "n_resealed", "n_new_sealed_15m"):
                row[c] = None
                miss[c] = NOT_COLLECTED
        row["n_limit_down"] = limit_down_count(members, quotes) if m_fresh else None
        if row["n_limit_down"] is None:
            miss["n_limit_down"] = NOT_COLLECTED
        med, up, pm = (
            pct_readings(sorted(members), quotes) if m_fresh else (None, None, NOT_COLLECTED)
        )
        row["member_pct_median"], row["member_up_share"] = med, up
        if pm:
            miss["member_pct_median"] = miss["member_up_share"] = pm
        if m_fresh:
            ar, basis = line_same_time_ratio(
                members, quotes, ctx.get("same_time") or {}, msnap.get("tick_ts")
            )
        else:
            ar, basis = None, None
        row["amount_ratio_same_time"], row["amount_ratio_basis"] = ar, basis
        if ar is None:
            miss["amount_ratio_same_time"] = miss["amount_ratio_basis"] = NOT_COLLECTED
        lc, lst = leader_of_line(members, snap["codes"] if snap_fresh else None, history)
        row["leader_code"], row["leader_state"] = lc, lst
        if lc is None:
            miss["leader_code"] = miss["leader_state"] = UNKNOWN
        elif lst is None:
            miss["leader_state"] = NOT_COLLECTED
        etf = etf_for_object(okind, lk, meta, etf_map)
        row["etf_code"] = etf
        if etf is None:
            row["etf_rel_strength"] = row["etf_amount_ratio_5m"] = None
            miss["etf_code"] = miss["etf_rel_strength"] = miss["etf_amount_ratio_5m"] = (
                NOT_APPLICABLE
            )
        else:
            per = (etf_now or {}).get(etf) if etf_now is not None else None
            row["etf_rel_strength"] = _f((per or {}).get("rel_pp"))
            row["etf_amount_ratio_5m"] = _f((per or {}).get("ratio"))
            for col in ("etf_rel_strength", "etf_amount_ratio_5m"):
                if row[col] is None:
                    miss[col] = NOT_COLLECTED
        if kind == "auction":
            stt = line_stats(members, aq)
            if stt["n_members"] < MIN_MEMBERS:
                for col in ("auction_n_limit_up", "auction_n_gap_ge5", "auction_median_gap_pct"):
                    row[col] = None
                    miss[col] = NOT_COLLECTED
            else:
                row["auction_n_limit_up"] = stt["n_auction_limit_up"]
                row["auction_n_gap_ge5"] = stt["n_gap_ge5"]
                row["auction_median_gap_pct"] = stt["median_gap_pct"]
                if row["auction_median_gap_pct"] is None:
                    miss["auction_median_gap_pct"] = NOT_COLLECTED
        else:
            for col in ("auction_n_limit_up", "auction_n_gap_ge5", "auction_median_gap_pct"):
                row[col] = None
                miss[col] = NOT_APPLICABLE
        # ── 上一交易日这个对象的线读数(原因词线 = 夜里那把尺的昨日读数 · 簇 = 成员线合并 · 板块 = 昨日涨跌停池里的成员)──
        if okind == "reason":
            prev_ld = (ls.get("prev") or {}).get(lk)
            yu = yups.get(lk) or []
        elif okind == "cluster":
            mls = (meta.get("cluster") or {}).get("member_lines") or []
            prev_ld = merge_linedays([(ls.get("prev") or {}).get(x) for x in mls])
            yu = [y for x in mls for y in yups.get(x) or []]
        else:
            prev_ld = prev_lineday_of(pdl, members) if prev_day is not None else None
            yu = [
                (str(r["code"]), str(r.get("stock_name") or ""))
                for r in pdl
                if r.get("limit_status") == "U" and str(r["code"]) in members
            ]
        # ── 机器初判(一把尺 · 盘中一拍)──
        classes_now: dict[str, str] = {}
        verdict = None
        if kind == "regular":
            ld0 = None
            peak = None
            if snap_fresh:
                bl0, pn0 = m_class_inputs(yu, quotes, mean0, sd0) if m_fresh else (None, None)
                peak = peak_sealed(members, history)
                ld0 = line_day_at(
                    members,
                    snap["codes"],
                    n_limit_down=row["n_limit_down"],
                    big_loss=bl0,
                    premium_neg=pn0,
                    halted_codes=halted_now(prev_ld, quotes if m_fresh else None),
                )
                row["max_board"] = ld0.max_board if ld0.n_up > 0 else 0
                row["prev_max_board"] = (
                    prev_height(ld0, prev_ld)[0] if prev_ld is not None else None
                )
                ld0 = replace(
                    ld0,
                    price=object_price_day(
                        row, members, price_days, price_bars, up_hist.get(lk) or [], d, quotes
                    )
                    if m_fresh
                    else None,
                )
            had_limit = any(r[1] in ("U", "Z") for c in members for r in history.get(c) or ())
            rs = rule_set_for(ld0, kind=okind, had_limit=had_limit)
            memo = memos.get(lk)
            if ld0 is not None and s1 is not None and (memo is None or memo.day != d.isoformat()):
                # 当天线表还没有上一拍(第一拍 / 漏了一拍)⇒ 用相隔 ≥270 秒的上一张涨停池快照补那一拍(同一把尺 · 两拍规矩不打折)
                mean1, sd1 = _env_premium(conn, d, s1["at"])
                bl1, pn1 = m_class_inputs(yu, q1, mean1, sd1) if q1 else (None, None)
                ld1 = line_day_at(
                    members,
                    s1["codes"],
                    n_limit_down=limit_down_count(members, q1) if q1 else None,
                    big_loss=bl1,
                    premium_neg=pn1,
                    halted_codes=halted_now(prev_ld, q1 or None),
                )
                memo = judge_state(
                    ld1,
                    prev_ld,
                    memo=memo,
                    beat=BEAT_TICK,
                    at=as_cn(s1["at"]).strftime("%H:%M"),
                    day=d.isoformat(),
                    prev_scale=accum_factor(s1["at"].time()),
                    peak_up=peak,
                    height_judged=hj,
                    thresholds=thresholds,
                    rule_set=rs,
                ).memo
            verdict = judge_state(
                ld0,
                prev_ld,
                memo=memo,
                beat=BEAT_TICK,
                at=as_cn(t).strftime("%H:%M"),
                day=d.isoformat(),
                prev_scale=accum_factor(snap["at"].time()) if snap_fresh else 1.0,
                peak_up=peak,
                height_judged=hj,
                thresholds=thresholds,
                rule_set=rs,
            )
            classes_now = dict(verdict.classes)
            mstate = "unknown" if not ls.get("ok", True) and okind == "reason" else verdict.state
            mb = verdict.basis()
            mb["height_judged"] = hj_basis
            row["machine_state"], row["machine_basis"] = mstate, mb
        else:
            row["machine_state"], row["machine_basis"] = None, {}
        row["state_classes"] = [
            {"class": k, "reading": classes_now[k]} for k in CLASS_ORDER if k in classes_now
        ]
        st, src_, rid = effective_state(row["machine_state"] or "unknown", rulings.get(lk))
        row["state"] = st if kind == "regular" or src_ == "model" else None
        row["state_source"] = src_ if row["state"] is not None else None
        row["state_ruling_id"] = rid
        row["line_state"] = map_line_state(st) if kind == "regular" else "unknown"
        # ── 读数扩面(两张榜 · 回踩 / 止跌 / 承接 · 催化与梯队 · 可写读数)──
        extra_readings(
            row,
            okind,
            members,
            meta,
            quotes=quotes if m_fresh else {},
            snap=snap if snap_fresh else None,
            history=history,
            peak10=peak10.get(lk),
            pforms=pforms,
            cats=cats_by_code,
            cat_days=cat_days,
            boards=objs["boards"],
            miss=miss,
        )
        # 🔴 全盘复盘 12-03 · A1 / B1:宽度(过线家数 · 含涨停)· 活跃成员 · 过线占比 · 成交额占比 · 5 / 20 日等权涨幅 · 本榜类别
        width_readings(
            row,
            okind,
            members,
            quotes=quotes if m_fresh else {},
            market_amount=mkt_amount,
            bars=price_bars,
            days=price_days,
            miss=miss,
        )
        row["cell_missing"] = {
            k: miss[k]
            for k in (*NULLABLE_COLUMNS, *EXTRA_NULLABLE, *R1203_COLUMNS)
            if k in miss and row.get(k) is None
        }
        if kind == "regular" and not ls.get("ok", True) and okind == "reason":
            row["cell_missing"]["line_state"] = UNKNOWN
            row["cell_missing"][WHY_KEY] = {
                **dict(row["cell_missing"].get(WHY_KEY) or {}),
                "line_state": f"{NIGHT_STATE_UNREADABLE} · {ls.get('error')}",
            }
        for col in (*NULLABLE_COLUMNS, *EXTRA_NULLABLE):
            if row.get(col) is None and col not in row["cell_missing"]:
                row["cell_missing"][col] = UNKNOWN  # 守底:任何空格都必须带缺失语义
        apply_emergency(
            row,
            "line",
            (*NULLABLE_COLUMNS, "state_classes", "line_state"),
            enum_unknown={"line_state": "unknown", "state_classes": []},
        )
        out.append(row)
    seesaw_fill(conn, d, out)
    if kind == "regular":
        # 🔴 B1:两张榜每拍一次算出(本榜名次落库 · 多个读方读同一版)· 已连续在前列的天数(收盘口径 · 不含今天)
        streaks = front_streaks(conn, d, [r["line_key"] for r in out])
        for r in out:
            r["front_streak"] = streaks.get(str(r["line_key"]), 0)
        from src.analytics.rolling_thresholds import current as _cur

        assign_board_ranks(
            out,
            min_active=_min_active(conn, t),
            entry=_cur("rank.strength_entry_pct", 0.0, conn=conn, as_of=t),
        )
        for r in out:
            if r.get("board_rank") is None:
                r.setdefault("cell_missing", {})["board_rank"] = NOT_APPLICABLE
    info = {
        "night_state_ok": bool(ls.get("ok", True)) if kind == "regular" else None,
        "night_state_error": ls.get("error"),
        "objects": {k: sum(1 for o in objs["objects"] if o[1] == k) for k in OBJECT_KINDS},
        "height_judged": hj_basis,
        "members_by_object": {o[0]: sorted(o[2]) for o in objs["objects"]},
        "object_kinds": {o[0]: o[1] for o in objs["objects"]},
        "pool_roles": {
            c["cluster_key"]: [
                (str(p["code"]), str(p["role"]), str(p["source"]))
                for p in objs["pools"].get(c["cluster_code"], [])
            ]
            for c in objs["clusters"]
        },
        "board_front": {k: list(b.get("front") or []) for k, b in objs["boards"].items()},
    }
    return out, info


def attach_objects(conn: Any, ctx: dict[str, Any]) -> None:
    """成员表单独建(没经过线表这一拍)时把对象面补进 ctx(`object_members` · `object_kinds` · `pool_roles`)."""
    objs = object_set(conn, ctx)
    ctx["object_members"] = {o[0]: sorted(o[2]) for o in objs["objects"]}
    ctx["object_kinds"] = {o[0]: o[1] for o in objs["objects"]}
    ctx["pool_roles"] = {
        c["cluster_key"]: [
            (str(p["code"]), str(p["role"]), str(p["source"]))
            for p in objs["pools"].get(c["cluster_code"], [])
        ]
        for c in objs["clusters"]
    }
    ctx["board_front"] = {k: list(b.get("front") or []) for k, b in objs["boards"].items()}


def etf_for_object(
    okind: str, key: str, meta: Mapping[str, Any], etf_map: Mapping[str, Mapping[str, Any]]
) -> str | None:
    """对象 → 映射表里的行业 ETF(原因词线按线键 · 簇按成员线第一条有映射的 · 板块按映射表 `ths_boards` 里有它的 · 多只取规模最大)."""
    if okind == "reason":
        return etf_for_line(key, etf_map)
    if okind == "cluster":
        for lk in (meta.get("cluster") or {}).get("member_lines") or []:
            e = etf_for_line(lk, etf_map)
            if e:
                return e
        return None
    code = str((meta.get("board") or {}).get("code") or "")
    cands = [
        (-(_f((e or {}).get("scale_yi")) or 0.0), str(c))
        for c, e in (etf_map or {}).items()
        if code and code in [str(x) for x in (e or {}).get("ths_boards") or []]
    ]
    return min(cands)[1] if cands else None


def extra_readings(
    row: dict[str, Any],
    okind: str,
    members: set[str],
    meta: Mapping[str, Any],
    *,
    quotes: Mapping[str, Mapping[str, Any]],
    snap: Mapping[str, Any] | None,
    history: Mapping[str, Sequence[tuple[Any, ...]]],
    peak10: Mapping[str, Any] | None,
    pforms: Mapping[str, Mapping[str, Any]],
    cats: Mapping[str, list[dict[str, Any]]],
    cat_days: Sequence[date],
    boards: Mapping[str, Mapping[str, Any]],
    miss: dict[str, str],
) -> None:
    """一行的扩面读数(纯函数 · 就地写 `row` · 缺的写缺失语义)."""
    n_mem = len(members)
    ns = row.get("n_sealed")
    row["sealed_share"] = round(100.0 * ns / n_mem, 4) if ns is not None and n_mem else None
    if row["sealed_share"] is None:
        miss["sealed_share"] = NOT_COLLECTED if n_mem else NOT_APPLICABLE
    amts = [_f((quotes.get(c) or {}).get("amount")) for c in members]
    got = [a for a in amts if a is not None]
    row["amount_yi"] = round(sum(got) / 1e8, 4) if got and len(got) * 2 >= n_mem else None
    if row["amount_yi"] is None:
        miss["amount_yi"] = NOT_COLLECTED
    if okind == "board":
        base, now_v = _f((peak10 or {}).get("us")), _f(row.get("member_up_share"))
    else:
        base, now_v = _f((peak10 or {}).get("ns")), (float(ns) if ns is not None else None)
    row["peak10_ratio"] = round(now_v / base, 4) if base and now_v is not None else None
    if row["peak10_ratio"] is None:
        miss["peak10_ratio"] = NOT_COLLECTED
    fs = [pforms[c] for c in members if c in pforms]
    if fs:
        ab = [f for f in fs if f.get("form_absorb") in ("yes", "no")]
        nl = [f for f in fs if f.get("form_no_new_low") in ("yes", "no")]
        row["member_absorb_share"] = (
            round(100.0 * sum(f["form_absorb"] == "yes" for f in ab) / len(ab), 4) if ab else None
        )
        row["member_no_new_low_share"] = (
            round(100.0 * sum(f["form_no_new_low"] == "yes" for f in nl) / len(nl), 4)
            if nl
            else None
        )
        dd = [_f(f.get("drawdown_from_high_pct")) for f in fs]
        row["member_pullback_median"] = median_or_none([x for x in dd if x is not None])
    for col in ("member_absorb_share", "member_no_new_low_share", "member_pullback_median"):
        row.setdefault(col, None)
        if row[col] is None:
            miss[col] = NOT_COLLECTED
    lv, fr, cd = catalyst_of([f for c in members for f in cats.get(c, [])], cat_days)
    row["catalyst_level"], row["catalyst_fresh"], row["catalyst_date"] = lv, fr, cd
    if cd is None:
        miss["catalyst_date"] = NO_EVENT
    if snap is not None:
        bds = [
            int((snap["codes"].get(c) or {}).get("boards") or 1)
            for c in members
            if (snap["codes"].get(c) or {}).get("st") == "U"
        ]
        row["ladder"], row["ladder_shape"] = ladder_of(bds)
    else:
        row["ladder"], row["ladder_shape"] = None, None
        miss["ladder"] = miss["ladder_shape"] = NOT_COLLECTED
    lc = row.get("leader_code")
    row["leader_price"] = _f((quotes.get(lc) or {}).get("price")) if lc else None
    if row["leader_price"] is None:
        miss["leader_price"] = UNKNOWN if lc is None else NOT_COLLECTED
    sealed_today = {c for c in members if any(r[1] == "U" for r in history.get(c) or ())}
    front = [_f((quotes.get(c) or {}).get("pct_change")) for c in sealed_today]
    rest = sorted(
        (c for c in members - sealed_today if (quotes.get(c) or {}).get("amount") is not None),
        key=lambda c: -(_f(quotes[c].get("amount")) or 0.0),
    )[:CORE_N]
    core = [_f((quotes.get(c) or {}).get("pct_change")) for c in rest]
    fm = median_or_none([x for x in front if x is not None])
    cm = median_or_none([x for x in core if x is not None])
    row["front_vs_core_pp"] = round(fm - cm, 4) if fm is not None and cm is not None else None
    if row["front_vs_core_pp"] is None:
        miss["front_vs_core_pp"] = NOT_COLLECTED
    if okind == "board":
        b = meta.get("board") or {}
        us = _f(b.get("up_share"))
        row["board_up_share"] = round(us * 100.0, 4) if us is not None and us <= 1.0 else us
    else:
        best, best_n = None, 0
        for _k, b in boards.items():
            n = len(members & set(b.get("members") or ()))
            if n > best_n and b.get("up_share") is not None:
                best, best_n = b, n
        us = _f((best or {}).get("up_share"))
        row["board_up_share"] = round(us * 100.0, 4) if us is not None and us <= 1.0 else us
    if row["board_up_share"] is None:
        miss["board_up_share"] = NOT_APPLICABLE if okind != "board" else NOT_COLLECTED
    row.setdefault("seesaw_spread", None)


#: B1 · 强度榜入榜的活跃成员下限(当日有成交且涨幅 > 0 · 行为表 B1 ① · B 类起步值 3 · 滚动键 `rank.strength_min_active` 下限夹 3)
STRENGTH_MIN_ACTIVE = 3
#: B1 · 「已连续在前列」= 收盘那一拍本榜前几名(与 `BOARD_TOP_N` 同值)· 回看几个交易日
FRONT_TOP_N = 5
FRONT_LOOKBACK_TD = 10
#: A1 · 成员涨幅缺多少比例以上 ⇒ 宽度 unknown(行为表 A1「读不到数」· 起步值 30%)
WIDTH_MISSING_MAX = 0.30
#: 两张榜的类别(不跨类比):线 / 簇一张(theme)· 板块一张(board)
RANK_BOARDS: tuple[str, ...] = ("theme", "board")


def rank_board_of(okind: str | None) -> str:
    """对象类别 ⇒ 上哪张榜(纯函数 · 板块一张 · 其余 = 线 / 簇)."""
    return "board" if okind == "board" else "theme"


# rule:market.mainline_degree
def width_readings(
    row: dict[str, Any],
    okind: str,
    members: set[str],
    *,
    quotes: Mapping[str, Mapping[str, Any]],
    market_amount: float,
    bars: Mapping[str, Mapping[date, Mapping[str, Any]]],
    days: Sequence[date],
    miss: dict[str, str],
) -> None:
    """A1 / B1 的线表列(纯函数 · 就地写 `row`):宽度 = 成员里当日涨幅过线的家数(含涨停 · 10cm ≥5% · 20cm / 30cm ≥8%)·
    停牌不计过线也不计分母 · 今天没有有效涨停价的(新股上市头几天 / 快照缺这一格)记读不到 · 成员涨幅缺 > `WIDTH_MISSING_MAX` ⇒
    宽度 / 活跃数写空(unknown · 不当 0)。"""
    from src.fetch.cross_day_readings import OVER_LINE_PCT_10CM, OVER_LINE_PCT_20CM, over_line_pct

    row["rank_board"] = rank_board_of(okind)
    n = len(members)
    valid: list[str] = []
    n_missing = width = active = 0
    amt = 0.0
    for c in sorted(members):
        q = quotes.get(c)
        if not q:
            n_missing += 1
            continue
        if q.get("trade_status") not in (None, "", "交易"):
            continue
        pct = _f(q.get("pct_change"))
        if pct is None:
            n_missing += 1
            continue
        if valid_limit_up(q) is None:
            # 今天没有有效涨停价(新股上市头几天 · 或快照这一格缺)⇒ 不判过线 · 记读不到(不当「没过线」· 缺多了宽度写 unknown)
            n_missing += 1
            continue
        valid.append(c)
        if pct >= over_line_pct(c) - 1e-9:
            width += 1
        vol = _f(q.get("volume"))
        if vol and vol > 0 and pct > 0:
            active += 1
        amt += _f(q.get("amount")) or 0.0
    bad = n == 0 or n_missing > WIDTH_MISSING_MAX * n
    row["width"] = None if bad else width
    row["n_active"] = None if bad else active
    row["over_share"] = round(width / len(valid), 4) if not bad and valid else None
    row["amount_share"] = (
        round(100.0 * amt / market_amount, 4) if market_amount > 0 and valid else None
    )
    row["width_basis"] = {
        "pct_10cm": OVER_LINE_PCT_10CM,
        "pct_20cm": OVER_LINE_PCT_20CM,
        "basis": "起步值",
        "n_valid": len(valid),
        "n_missing": n_missing,
    }
    for k, lag in (("eq5_pct", 5), ("eq20_pct", 20)):
        rets: list[float] = []
        if len(days) >= lag:
            base_day = days[-lag]
            for c in valid:
                b0 = _f(((bars.get(c) or {}).get(base_day) or {}).get("close"))
                px = _f((quotes.get(c) or {}).get("price"))
                if b0 and px:
                    rets.append((px / b0 - 1.0) * 100.0)
        row[k] = round(sum(rets) / len(rets), 4) if len(rets) >= 3 else None
    for col in ("width", "n_active", "over_share", "amount_share", "eq5_pct", "eq20_pct"):
        if row.get(col) is None:
            miss[col] = (
                UNKNOWN if bad and col in ("width", "n_active", "over_share") else NOT_COLLECTED
            )


_SQL_FRONT_HIST = """
SELECT DISTINCT ON (trade_date, line_key) trade_date, line_key, board_rank FROM line_tick_5min
 WHERE trade_date = ANY(%(days)s) AND line_key = ANY(%(keys)s) AND tick_kind = 'regular'
 ORDER BY trade_date, line_key, tick_ts DESC
"""


def streak_of(ranks_new_to_old: Sequence[int | None], top: int = FRONT_TOP_N) -> int:
    """已连续在前列的天数(纯函数 · 新 → 旧 · 名次 ≤ top 才算 · 第一天不在就是 0)."""
    n = 0
    for r in ranks_new_to_old:
        if r is None or r > top:
            break
        n += 1
    return n


def front_streaks(conn: Any, d: date, keys: Sequence[str]) -> dict[str, int]:
    """每个对象已连续在本榜前 `FRONT_TOP_N` 的交易日数(收盘那一拍 · 不含今天 · 读不到 ⇒ 0 并按缺处理)."""
    days = recent_trading_days(conn, d, FRONT_LOOKBACK_TD)
    if not days or not keys:
        return {}
    got = _safe_rows(conn, _SQL_FRONT_HIST, {"days": days, "keys": sorted(set(keys))}) or []
    by: dict[str, dict[date, int | None]] = {}
    for r in got:
        by.setdefault(str(r["line_key"]), {})[r["trade_date"]] = _i(r.get("board_rank"))
    return {k: streak_of([v.get(dd) for dd in days]) for k, v in by.items()}


def _min_active(conn: Any, as_of: datetime) -> float:
    from src.analytics.rolling_thresholds import current

    return current("rank.strength_min_active", float(STRENGTH_MIN_ACTIVE), conn=conn, as_of=as_of)


def strength_key(r: Mapping[str, Any]) -> tuple[Any, ...]:
    """强度榜排序键(纯函数 · 规则 `rank.two_boards` 原文的键 · 不跨类比):
    线 / 簇 = 封板占比 → 成员涨幅中位 → 上涨占比 → 相对近 10 日峰值;板块 = 成员涨幅中位 → 上涨占比 → 相对近 10 日峰值;
    读不到的键排在有数的后面(不当 0)· 并列按对象键字母序(稳定)。🔴 「有封板的一律排前」已删(规则原文没有这一步 · 回执)。"""

    def _k(col: str) -> tuple[int, float]:
        v = _f(r.get(col))
        return (0, -v) if v is not None else (1, 0.0)

    head = () if rank_board_of(r.get("object_kind")) == "board" else _k("sealed_share")
    return (
        *head,
        *_k("member_pct_median"),
        *_k("member_up_share"),
        *_k("peak10_ratio"),
        str(r.get("line_key") or ""),
    )


def strength_candidate(r: Mapping[str, Any], *, entry: float, min_active: float) -> bool:
    """强度榜入榜(纯函数):活跃成员 ≥ 下限(读不到 ⇒ 不拦、排在有数的后面并标「读数缺」· `active_order`)∧
    (成员涨幅中位 ≥ 入榜线 ∨ 有封板)."""
    na = _f(r.get("n_active"))
    if na is not None and na < min_active:
        return False
    md = _f(r.get("member_pct_median"))
    return (md is not None and md >= entry) or (_f(r.get("sealed_share")) or 0.0) > 0.0


def active_order(r: Mapping[str, Any]) -> int:
    """活跃成员读得到的排在读不到的前面(纯函数 · 0 / 1)."""
    return 0 if _f(r.get("n_active")) is not None else 1


def assign_board_ranks(
    rows: list[dict[str, Any]], *, min_active: float, entry: float = 0.0
) -> None:
    """这一拍两张榜各自的强度名次(就地写 `board_rank` · 不入榜 = None · 线 / 簇与板块各排各的)."""
    for rb in RANK_BOARDS:
        cand = [
            r
            for r in rows
            if rank_board_of(r.get("object_kind")) == rb
            and strength_candidate(r, entry=entry, min_active=min_active)
        ]
        for i, r in enumerate(
            sorted(cand, key=lambda x: (active_order(x), *strength_key(x))), start=1
        ):
            r["board_rank"] = i
    for r in rows:
        r.setdefault("board_rank", None)


def seesaw_fill(conn: Any, d: date, rows: list[dict[str, Any]]) -> None:
    """对象所在跷跷板对里此刻与对面的强弱差(成员涨幅中位之差 · 同一拍)· 没有对 / 对面这一拍没行 ⇒ 空(就地写)."""
    from src.fetch.seesaw_pairs import latest_pairs

    pairs = []
    try:
        with conn.transaction():
            pairs = latest_pairs(conn, d)
    except Exception:  # noqa: BLE001 · 跷跷板表读不到 ⇒ 这一格缺
        pairs = []
    med = {r["line_key"]: _f(r.get("member_pct_median")) for r in rows}
    for r in rows:
        k = r["line_key"]
        spreads: list[float] = []
        for p in pairs:
            if p.get("direction") != "opposite":
                continue
            other = p["b_key"] if p["a_key"] == k else (p["a_key"] if p["b_key"] == k else None)
            mk, mo = med.get(k), med.get(other) if other is not None else None
            if mk is None or mo is None:
                continue
            spreads.append(mk - mo)
        r["seesaw_spread"] = round(sorted(spreads, key=abs)[-1], 4) if spreads else None
        if r["seesaw_spread"] is None:
            r.setdefault("cell_missing", {})["seesaw_spread"] = NOT_APPLICABLE


_SQL_UPSERT = (
    f"INSERT INTO {TABLE} ({', '.join(COLUMNS)}, built_at) VALUES ("
    + ", ".join(f"%({c})s" for c in COLUMNS)
    + ", now()) ON CONFLICT (trade_date, line_key, tick_ts) DO UPDATE SET "
    + ", ".join(
        f"{c} = EXCLUDED.{c}" for c in COLUMNS if c not in ("trade_date", "line_key", "tick_ts")
    )
    + ", built_at = now()"
)


def upsert_line_ticks(conn: Any, rows: Sequence[Mapping[str, Any]]) -> int:
    """幂等写 `line_tick_5min`(同一拍同一线覆盖)· 返行数 · 不 commit."""
    if not rows:
        return 0
    params = []
    for r in rows:
        p = {c: r.get(c) for c in COLUMNS}
        p["object_kind"] = p.get("object_kind") or "reason"
        p["members_empty"] = bool(p.get("members_empty"))
        for c in _JSON_COLS:
            if p[c] is None and c in _JSON_NULLABLE:
                continue
            p[c] = json.dumps(
                p[c] if p[c] is not None else ([] if c == "state_classes" else {}),
                ensure_ascii=False,
                default=str,
            )
        params.append(p)
    with conn.cursor() as cur:
        cur.executemany(_SQL_UPSERT, params)
    return len(params)


def summarize(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """回放摘要「此刻各线一行」(SUMMARY_KEYS['lines'])· 只留读数列."""
    keep = (
        "line_key",
        "line_name",
        "n_members",
        "n_sealed",
        "n_broken",
        "n_resealed",
        "n_new_sealed_15m",
        "n_limit_down",
        "member_pct_median",
        "leader_code",
        "leader_state",
        "line_state",
    )
    return [{k: r.get(k) for k in keep} for r in rows]


# rule:judge.machine_initial_model_final
def rejudge_scan(
    conn: Any, ctx: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], info: Mapping[str, Any]
) -> int:
    """这一拍的重判触发(对象封板归零 · 对象龙头跌停 · 成员新硬事实)⇒ 落事实行条数(保存点 · 读写失败只记日志 · 不拖垮整拍)."""
    from src.db.line_state_ruling import scan_rejudge_triggers

    quotes = (ctx.get("msnap") or {}).get("rows") or {}
    lld: dict[str, bool] = {}
    for r in rows:
        lc = r.get("leader_code")
        q = quotes.get(lc) if lc else None
        if q:
            px, dn = _f(q.get("price")), valid_limit_down(q)
            lld[str(r["line_key"])] = px is not None and dn is not None and px <= dn + LIMIT_EPS
    try:
        with conn.transaction():
            got = scan_rejudge_triggers(
                conn,
                ctx["trade_date"],
                ctx["as_of"],
                rows,
                members=info.get("members_by_object") or {},
                leader_limit_down=lld,
            )
    except Exception as e:  # noqa: BLE001 · 重判扫描失败 ⇒ 这一拍不落事实(下一拍再扫 · 幂等)
        logger.warning(f"line_facts · 重判触发扫描失败 · {type(e).__name__}: {e!s:.120}")
        return 0
    return len(got)


def build_line_ticks(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    *,
    persist: bool = True,
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """截至 `as_of` 这一拍的「线 × 时刻」(W0-SPEC §1.4)⇒ {tick_ts, tick_kind, rows, lines, written, inputs}.

    常规拍(`as_of` ≥ 09:30)与竞价行(`as_of` < 09:30 · 读 `tick_kind='auction'` 那一份逐票快照)同一个函数。
    `persist=True` ⇒ 写自己的表(同一拍覆盖 · 回放库上写的是回放库)· `ctx` = `load_context` 的结果(读数作业成员表同用一份)。"""
    c = ctx if ctx is not None else load_context(conn, trade_date, as_of)
    rows, info = compute_line_rows_ex(conn, c)
    if isinstance(c, dict):  # 成员表同一份 ctx:对象面不重算
        c["object_members"] = info.get("members_by_object") or {}
        c["object_kinds"] = info.get("object_kinds") or {}
        c["pool_roles"] = info.get("pool_roles") or {}
        c["board_front"] = info.get("board_front") or {}
    written = upsert_line_ticks(conn, rows) if persist else 0
    if persist and c["tick_kind"] == "regular":
        info["rejudge_facts"] = rejudge_scan(conn, c, rows, info)
        # 🔴 全盘复盘 12-03 · A1:这一拍的主线度(只作读数 · 保存点 · 失败只记日志不拖垮线表)
        from src.analytics.mainline_degree import tick_hook

        info["mainline_tier"] = tick_hook(conn, c, rows)
    return {
        "tick_ts": c["tick_ts"],
        "tick_kind": c["tick_kind"],
        "rows": rows,
        "lines": summarize(rows),
        "written": written,
        "inputs": {
            "page_day": (c["page_rows"][0]["trade_date"] if c["page_rows"] else None),
            "limit_snapshot_at": (c["snap"]["at"] if c["snap"] else None),
            "market_tick": c["msnap"].get("tick_ts"),
            "market_source": c["msnap"].get("source"),
            "n_universe": len(c["universe"]),
            **info,
        },
    }


# ═════════════════════════════ 当下最强的若干条线(唯一取法 · W0-SPEC §1.4 表下末条)═════════════════════════════

#: 盯盘面取当下最强的几条线(W0-SPEC §1.4 · 设计稿 §14.9 第 ① 条写明是建议值不是算出来的 · 五件 `line_facts.STRONGEST_SURFACE_N`)
STRONGEST_SURFACE_N = 10

_SQL_LATEST_LINE_TICK = (
    f"SELECT max(tick_ts) AS t FROM {TABLE} WHERE trade_date = %(d)s AND tick_ts <= %(t)s"
)
#: 🔴 DEC-341:线表里另有簇 / 板块对象的行 ⇒ 「当下最强的若干条线」只排原因词线(读方行为同改前 · 三类对象排名走两张榜)
_SQL_LINE_TICK_ROWS = (
    f"SELECT line_key, line_name, cluster_id, tick_ts, tick_kind, n_sealed, member_pct_median, n_members, "
    f"line_state, object_kind, sealed_share, member_up_share, peak10_ratio, n_active, width, board_rank "
    f"FROM {TABLE} WHERE trade_date = %(d)s AND tick_ts = %(tick)s AND object_kind = 'reason'"
)


def rank_lines(
    rows: Sequence[Mapping[str, Any]], *, min_active: float = STRENGTH_MIN_ACTIVE
) -> list[dict[str, Any]]:
    """当下最强的线(纯函数 · 唯一排序 · 🔴 全盘复盘 12-03 · B1:与强度榜同一个排序键 `strength_key`)——
    活跃成员 ≥ 下限的在前(单票线照出线卡、排在后面)· 再按强度榜的键 · 读不到的排后 · 再按线键。"""

    def _k(r: Mapping[str, Any]) -> tuple[Any, ...]:
        na = _f(r.get("n_active"))
        return (0 if na is not None and na >= min_active else 1, *strength_key(r))

    out = []
    for i, r in enumerate(sorted(rows, key=_k), start=1):
        out.append({**dict(r), "rank": i})
    return out


def strongest_lines(
    conn: Any, trade_date: date, as_of: datetime, n: int = STRONGEST_SURFACE_N
) -> list[dict[str, Any]]:
    """当下最强的 n 条线(读 `line_tick_5min` 当天截至 `as_of` 最近一拍 · 排序 = `rank_lines`)· 当天还没有拍 ⇒ [].

    盯盘面(n=10)· 尾盘窗(n=5)· 机会账(n=5)· 面板都调它,不各排各的。返回每条 {line_key, line_name, cluster_id, tick_ts,
    n_sealed, member_pct_median, n_members, line_state, rank}。"""
    got = _rows(conn, _SQL_LATEST_LINE_TICK, {"d": trade_date, "t": as_cn(as_of)})
    tick = (got[0] if got else {}).get("t")
    if tick is None:
        return []
    rows = _rows(conn, _SQL_LINE_TICK_ROWS, {"d": trade_date, "tick": tick})
    return rank_lines(rows, min_active=_min_active(conn, as_of))[: max(0, int(n))]


# ═════════════════ 🔴 DEC-341 · 两张榜(派工单 B1 组 B7 · 规则 `rank.two_boards`)═════════════════

#: 线表里的三类对象(`line_tick_5min.object_kind`)
OBJECT_KINDS: tuple[str, ...] = ("reason", "cluster", "board")
#: 成员少于它的小对象只排强度榜(规则原文「成员 <5 的小簇只在强度榜上排」· A 类写死的方法句 · 不滚动)
CAPACITY_MIN_MEMBERS = 5
#: 两张榜缺省各取几名(出手时点 / 尾盘窗的名单 · B 类起步值)
BOARD_TOP_N = 5


_SQL_BOARD_ROWS = (
    f"SELECT line_key, object_kind, line_name, tick_ts, n_members, n_sealed, sealed_share, member_pct_median, "
    f"member_up_share, peak10_ratio, amount_yi, machine_state, state, state_source, width, n_active, front_streak, "
    f"board_rank, rank_board FROM {TABLE} "
    "WHERE trade_date = %(d)s AND tick_kind = 'regular' AND tick_ts = %(tick)s"
)
_SQL_LATEST_REGULAR = f"SELECT max(tick_ts) AS t FROM {TABLE} WHERE trade_date = %(d)s AND tick_kind = 'regular' AND tick_ts <= %(t)s"


def board_objects_rows(conn: Any, as_of: datetime) -> tuple[Any, list[dict[str, Any]], str | None]:
    """两张榜的候选对象(线表截至 `as_of` 最近一拍常规拍)⇒ (那一拍, 行, 缺位原因):有效簇 ∪ 板块 ∪ 没入簇的原因词线
    (成员线已入有效簇的原因词线不单列 · 簇代它上榜)."""
    from src.db import theme_cluster as tc

    t = as_cn(as_of)
    d = t.date()
    got = _rows(conn, _SQL_LATEST_REGULAR, {"d": d, "t": t})
    tick = (got[0] if got else {}).get("t")
    if tick is None:
        return None, [], "当天截至此刻还没有一拍常规线表"
    rows = _rows(conn, _SQL_BOARD_ROWS, {"d": d, "tick": tick})
    in_cluster = set(tc.clusters_by_line(conn, t))
    return (
        tick,
        [r for r in rows if not (r["object_kind"] == "reason" and r["line_key"] in in_cluster)],
        None,
    )


def _blocked(conn: Any, key: str, as_of: datetime) -> tuple[bool, str | None, dict[str, Any]]:
    """此刻买入会不会被硬拦(状态 = 模型裁定或没被改写的机器初判「派发确认」· 唯一入口 `desk_floors.object_state`)."""
    from src.db.desk_floors import object_state

    o = object_state(conn, key, as_of)
    return (
        o["state"] == "distribution",
        (o.get("detail") if o["state"] == "distribution" else None),
        o,
    )


def _board(
    conn: Any, as_of: datetime, n: int, kind: str, rank_board: str | None = None
) -> dict[str, Any]:
    """两张榜(强度 / 容量)· 🔴 全盘复盘 12-03 · B1:线 / 簇一张、板块一张各排各的(不跨类比)· `rank_board=None` ⇒ 两类各取前 n 拼在一起
    (线 / 簇在前 · 每行带 `rank_board` · 名次按类各自从 1 起);强度榜加活跃成员下限 · 排序键 = `strength_key`(与盯盘面 / `rank_lines` 同一把尺)。"""
    from src.analytics.rolling_thresholds import current

    tick, rows, why = board_objects_rows(conn, as_of)
    if tick is None:
        return {"tick_ts": None, "rows": [], "blocked": [], "why": why}
    if kind == "strength":
        entry = current("rank.strength_entry_pct", 0.0, conn=conn, as_of=as_of)
        min_act = _min_active(conn, as_of)
        cand = [r for r in rows if strength_candidate(r, entry=entry, min_active=min_act)]

        def key(r: Mapping[str, Any]) -> tuple[Any, ...]:
            return (active_order(r), *strength_key(r))

        thr: dict[str, float] = {
            "rank.strength_entry_pct": entry,
            "rank.strength_min_active": min_act,
        }
    else:
        entry = current("rank.capacity_entry_sealed", 1.0, conn=conn, as_of=as_of)
        cand = [
            r
            for r in rows
            if int(r.get("n_members") or 0) >= CAPACITY_MIN_MEMBERS
            and r.get("n_sealed") is not None
            and int(r["n_sealed"]) >= entry
        ]

        def key(r: Mapping[str, Any]) -> tuple[Any, ...]:
            return (
                -int(r.get("n_sealed") or 0),
                -(_f(r.get("amount_yi")) or 0.0),
                -int(r.get("n_members") or 0),
                str(r["line_key"]),
            )

        thr = {"rank.capacity_entry_sealed": entry}
    out: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    classes = RANK_BOARDS if rank_board is None else (rank_board,)
    for rb in classes:
        ranked = sorted((r for r in cand if rank_board_of(r.get("object_kind")) == rb), key=key)
        got = 0
        for r in ranked:
            if got >= max(0, int(n)):
                break
            b, bwhy, o = _blocked(conn, str(r["line_key"]), as_of)
            row = {
                "object_key": r["line_key"],
                "object_kind": r["object_kind"],
                "rank_board": rb,
                "name": r.get("line_name"),
                "sealed_share": _f(r.get("sealed_share")),
                "member_pct_median": _f(r.get("member_pct_median")),
                "member_up_share": _f(r.get("member_up_share")),
                "peak10_ratio": _f(r.get("peak10_ratio")),
                "n_members": r.get("n_members"),
                "n_sealed": r.get("n_sealed"),
                "amount_yi": _f(r.get("amount_yi")),
                # 读数列(照印 · 不排序 · A1 回放结论:宽度没复现成可用来排序的关系)
                "width": r.get("width"),
                "n_limit_up": r.get("n_sealed"),
                "n_active": r.get("n_active"),
                "front_streak": r.get("front_streak"),
                "readings_missing": ["n_active"] if _f(r.get("n_active")) is None else [],
                "state": o["state"],
                "state_source": "model" if o.get("source") == "model" else "machine",
                "machine_state": o.get("machine_state"),
                "blocked": b,
                "blocked_why": bwhy,
            }
            if b:
                blocked.append({**row, "rank": None})
            else:
                got += 1
                out.append({**row, "rank": got})
    return {"tick_ts": tick, "rows": out, "blocked": blocked, "thresholds": thr}


# rule:rank.two_boards
def strength_board(
    conn: Any, as_of: datetime, n: int = BOARD_TOP_N, rank_board: str | None = None
) -> dict[str, Any]:
    """强度榜 ⇒ `{tick_ts, rows: [每类前 n 个没被拦的], blocked: [被拦的 · 不占名额], thresholds, why?}`.

    对象 = 有效的簇 ∪ 板块对象 ∪ 没入簇的原因词线(线表截至 `as_of` 最近一拍 · 入了有效簇的成员线不单列);线 / 簇与板块两类各排各的
    (`rank_board` = 'theme' / 'board' 只取一类);入榜要活跃成员 ≥ `rank.strength_min_active`(起步 3);排序键 = `strength_key`
    (线 / 簇:封板占比 → 成员涨幅中位 → 上涨占比 → 近 10 日峰值;板块:成员涨幅中位 → 上涨占比 → 近 10 日峰值)·
    宽度 / 涨停家数 / 连续在前列天数照印为读数列;`blocked` = 此刻买入会被硬拦(经 `desk_floors.object_state`)。"""
    return _board(conn, as_of, n, "strength", rank_board)


# rule:rank.two_boards
def capacity_board(
    conn: Any, as_of: datetime, n: int = BOARD_TOP_N, rank_board: str | None = None
) -> dict[str, Any]:
    """容量榜 ⇒ 同 `strength_board` 的形状;排序读数 = 封板家数 · 成交额(`amount_yi`)· 成员数;成员 < `CAPACITY_MIN_MEMBERS` 的对象不上这张榜."""
    return _board(conn, as_of, n, "capacity", rank_board)


__all__ = [
    "BOARD_TOP_N",
    "CAPACITY_MIN_MEMBERS",
    "OBJECT_KINDS",
    "capacity_board",
    "strength_board",
    "AUCTION_END",
    "EMERGENCY_NO_DATA",
    "WHY_KEY",
    "apply_emergency",
    "emergency_no_columns",
    "BASIS_PROFILE",
    "BASIS_SAME_TIME",
    "SAME_TIME_LOOKBACK_TD",
    "cum_share",
    "line_same_time_ratio",
    "same_time_inputs",
    "stock_same_time_ratio",
    "STRONGEST_SURFACE_N",
    "rank_lines",
    "strongest_lines",
    "COLUMNS",
    "LIMIT_EPS",
    "MEMBER_LOOKBACK_TD",
    "MISSING_MAJORITY",
    "NEW_SEAL_WINDOW_MIN",
    "NULLABLE_COLUMNS",
    "SNAP_PAIR_MIN_GAP_SEC",
    "SNAP_STALE_MIN",
    "build_line_ticks",
    "build_membership",
    "compute_line_rows",
    "compute_line_rows_ex",
    "etf_for_line",
    "holdings_asof",
    "is_fresh",
    "leader_of_line",
    "limit_counts",
    "limit_down_count",
    "valid_limit_down",
    "valid_limit_up",
    "limit_history",
    "line_day_at",
    "load_context",
    "map_line_state",
    "object_set",
    "attach_objects",
    "ladder_of",
    "catalyst_of",
    "merge_linedays",
    "prev_lineday_of",
    "effective_state",
    "extra_readings",
    "m_class_inputs",
    "named_asof",
    "peak_sealed",
    "pct_readings",
    "prev_trading_day",
    "recent_trading_days",
    "upsert_line_ticks",
]


def replay_build(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """回放登记用(`scripts/replay/builders.py` · `w2a.lines`):同 `build_line_ticks`,只回摘要键 `lines` 与计数(不回整表行)."""
    res = build_line_ticks(conn, trade_date, as_of)
    return {
        "lines": res["lines"],
        "tick_ts": res["tick_ts"],
        "tick_kind": res["tick_kind"],
        "written": res["written"],
        "inputs": res["inputs"],
    }
