"""全市场逐票快照落库(重大修复 W2a 组 1 · W0-SPEC §1.3 · DEC-338)—— 写一拍 · 截至某一刻读一拍.

## 为什么

读数作业每拍取全 A 约 5,560 只的统一键快照(`ifind_realtime.market_snapshot`),此前只活在进程内存里、用完即丢
(`inventory/B1` §1)⇒ 盘中构建函数做不成「截至某一刻」的纯函数,三天回放也做不了。本模块把那一份原样落表
`market_snapshot_5min`(迁移 0341),构建层只经 `snapshot_asof` 读。

## 写(`persist_snapshot`)

- 写方只有两处:读数作业拿到快照那一刻整批写(`tick_kind='regular'`)· 竞价全景 09:25:40 那一份(`tick_kind='auction'` · W2b 调)。
  **不另调行情口**(不多花行情额度)。
- 主键 `(trade_date, tick_ts, code)` ⇒ 同一拍重写是覆盖(`ON CONFLICT DO UPDATE`),不出重复行。
- `tick_ts` = 北京时刻截到分钟(带时区)。
- 列 = 快照统一键(`src/fetch/ifind_realtime.py:89-134`):统一键里涨跌幅叫 `change_pct`,落表列名 `pct_change`;
  **成交量是「股」**(`normalize` 已把个股 / 北交所的「手」×100;应急口新浪先 ÷100 成手再经 `normalize` ×100,同为股)· 成交额「元」。
- `source` 逐行写真实来源:行带 `source`(`ifind` / 应急口来源常量 `quote_emergency.SOURCE_*`)就用行的,行没带才用调用方给的整拍来源
  —— 应急口那一拍不写死成 iFinD。
- 应急口 `rt_min` 行(`SOURCE_RT_MIN`)的开高低是「当下这一分钟」的(`quote_emergency.rt_min_to_rq_row`),不是当日的
  ⇒ 这三列写 NULL(数不出写空,不拿一分钟的高点冒充日内高点)。
- 源自报的数据日(`trade_date` 'YYYY-MM-DD')不是这一拍的交易日 ⇒ 这一行不写(盘前读到上一交易日的行情不当今天的拍);
  源没报日期 ⇒ 照写。跳过的行数在返回里如实给。

## 读(`snapshot_asof` · 纯读)

只读 `tick_ts ≤ as_of` 的拍:`as_of` 之后落的拍读不到。返回最近一拍的逐票行 + 这一拍的来源分布。

⚠️ 不做的:不设清理(约每天 28 万行 · 有意的 · W0-SPEC §1.3);不判单位换算以外的任何事;不产判断(红线 8)。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")

_CN_TZ = timezone(timedelta(hours=8))

TABLE = "market_snapshot_5min"
TICK_KINDS = ("auction", "regular")
#: 表列(除主键与 tick_kind / source)· 顺序即 INSERT 顺序
VALUE_COLUMNS: tuple[str, ...] = (
    "price",
    "pre_close",
    "open",
    "high",
    "low",
    "pct_change",
    "volume",
    "amount",
    "turnover",
    "vol_ratio",
    "limit_up",
    "limit_down",
)
#: 表列 → 快照统一键(`ifind_realtime.normalize`)· 只有涨跌幅改名
UNIFIED_KEY: dict[str, str] = {c: c for c in VALUE_COLUMNS} | {"pct_change": "change_pct"}
_MINUTE_LEVEL_COLS = frozenset({"open", "high", "low"})


def _rt_min_source() -> str:
    """应急口「当下这一分钟」行的来源名(开高低不是当日的 ⇒ 不落)· 常量只在 `quote_emergency` 一处."""
    from src.fetch.quote_emergency import SOURCE_RT_MIN

    return SOURCE_RT_MIN


def emergency_sources() -> frozenset[str]:
    """应急口的全部来源名(`src/fetch/quote_emergency.py:68-72` · 不重抄)."""
    from src.fetch import quote_emergency as qe

    return frozenset({qe.SOURCE_SINA, qe.SOURCE_RT_MIN, qe.SOURCE_HK, qe.SOURCE_SYNTH_BOARD})


def is_emergency_source(source: str | None) -> bool:
    """这个来源是不是应急口(纯函数 · 空 ⇒ False)."""
    return bool(source) and str(source) in emergency_sources()


_ALL_COLS = ("trade_date", "tick_ts", "code", "tick_kind", *VALUE_COLUMNS, "trade_status", "source")
_SQL_UPSERT = (
    f"INSERT INTO {TABLE} ({', '.join(_ALL_COLS)}) VALUES ({', '.join(['%s'] * len(_ALL_COLS))}) "
    "ON CONFLICT (trade_date, tick_ts, code) DO UPDATE SET "
    + ", ".join(
        f"{c} = EXCLUDED.{c}" for c in ("tick_kind", *VALUE_COLUMNS, "trade_status", "source")
    )
)


def tick_of(ts: datetime) -> datetime:
    """一拍的 `tick_ts`:北京时刻截到分钟 · 带时区(无时区 ⇒ 按北京认 · 纯函数)."""
    t = ts.replace(tzinfo=_CN_TZ) if ts.tzinfo is None else ts.astimezone(_CN_TZ)
    return t.replace(second=0, microsecond=0)


def as_cn(ts: datetime) -> datetime:
    """任意时刻 → 北京带时区(无时区 ⇒ 按北京认 · 纯函数)."""
    return ts.replace(tzinfo=_CN_TZ) if ts.tzinfo is None else ts.astimezone(_CN_TZ)


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _code6(c: Any) -> str:
    s = str(c or "").strip()
    return s.split(".")[0] if "." in s else s


def snapshot_rows(
    rows: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    *,
    trade_date: date,
    tick_ts: datetime,
    tick_kind: str,
    source: str,
) -> tuple[list[tuple[Any, ...]], dict[str, int]]:
    """统一键快照 → 待写的行元组 + 计数(纯函数)· 见模块头「写」.

    `rows` = `{码: 统一键 dict}`(`market_snapshot()` 的返回)或统一键 dict 的序列(行里带 `code`)。
    计数:`kept` 写的 · `skipped_date` 源自报日期不是这一拍交易日 · `skipped_code` 码认不出 · `minute_ohl` 应急一分钟行置空开高低。
    """
    if tick_kind not in TICK_KINDS:
        raise ValueError(f"tick_kind 只许 {TICK_KINDS} · 收到 {tick_kind!r}")
    if not str(source or "").strip():
        raise ValueError("source 必填(整拍来源 · 行没带来源时用它)")
    tts = tick_of(tick_ts)
    want_day = trade_date.isoformat()
    items: Iterable[tuple[Any, Mapping[str, Any]]] = (
        rows.items() if isinstance(rows, Mapping) else ((r.get("code"), r) for r in rows)
    )
    out: list[tuple[Any, ...]] = []
    stats = {"kept": 0, "skipped_date": 0, "skipped_code": 0, "minute_ohl": 0}
    rt_min = _rt_min_source()
    for k, q in items:
        code = _code6((q or {}).get("code") or k)
        if not code.isdigit() or len(code) != 6:
            stats["skipped_code"] += 1
            continue
        rep = str((q or {}).get("trade_date") or "").strip()
        if rep and rep != want_day:
            stats["skipped_date"] += 1
            continue
        row_src = str((q or {}).get("source") or "").strip() or str(source)
        vals: list[Any] = []
        for col in VALUE_COLUMNS:
            v = _num((q or {}).get(UNIFIED_KEY[col]))
            if row_src == rt_min and col in _MINUTE_LEVEL_COLS:
                v = None
            vals.append(v)
        if row_src == rt_min:
            stats["minute_ohl"] += 1
        status = str((q or {}).get("trade_status") or "").strip() or None
        out.append((trade_date, tts, code, tick_kind, *vals, status, row_src))
        stats["kept"] += 1
    return out, stats


def persist_snapshot(
    conn: Any,
    rows: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    *,
    trade_date: date,
    tick_ts: datetime,
    tick_kind: str,
    source: str,
) -> int:
    """一拍整批写 `market_snapshot_5min`(同一拍重写 = 覆盖 · 不出重复行)· 返写入行数 · 不 commit(调用方提交).

    失败照抛(调用方包保存点 · 读数作业里写库失败不拖垮读数 · 见 `intraday_readings_job.persist_tick_snapshot`)。"""
    tuples, stats = snapshot_rows(
        rows, trade_date=trade_date, tick_ts=tick_ts, tick_kind=tick_kind, source=source
    )
    if stats["skipped_date"]:
        logger.warning(
            f"market_snapshot · {trade_date} {tick_of(tick_ts):%H:%M} 有 {stats['skipped_date']} 行源自报日期不是今天 ⇒ 不写"
        )
    if not tuples:
        return 0
    with conn.cursor() as cur:
        cur.executemany(_SQL_UPSERT, tuples)
    return len(tuples)


def dominant_source(rows: Mapping[str, Mapping[str, Any]] | None) -> str | None:
    """一拍里行数最多的来源(纯函数 · 空 ⇒ None)· 整拍来源给回执与 `persist_snapshot` 的缺省用."""
    cnt = Counter(str((q or {}).get("source") or "") for q in (rows or {}).values())
    cnt.pop("", None)
    return cnt.most_common(1)[0][0] if cnt else None


def _float_row(r: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for c in VALUE_COLUMNS:
        v = r.get(c)
        out[c] = float(v) if isinstance(v, (Decimal, int, float)) and not isinstance(v, bool) else v
    out["trade_status"] = r.get("trade_status")
    out["source"] = r.get("source")
    return out


_SQL_LATEST_TICK = (
    f"SELECT tick_ts, tick_kind FROM {TABLE} WHERE trade_date = %(d)s AND tick_ts <= %(t)s "
    "AND (%(kind)s::text IS NULL OR tick_kind = %(kind)s::text) ORDER BY tick_ts DESC LIMIT 1"
)
_SQL_TICK_ROWS = (
    f"SELECT code, {', '.join(VALUE_COLUMNS)}, trade_status, source FROM {TABLE} "
    "WHERE trade_date = %(d)s AND tick_ts = %(tick)s "
    "AND (%(codes)s::text[] IS NULL OR code = ANY(%(codes)s::text[]))"
)
_SQL_TICKS = (
    f"SELECT DISTINCT tick_ts, tick_kind FROM {TABLE} WHERE trade_date = %(d)s AND tick_ts <= %(t)s "
    "ORDER BY tick_ts"
)


def snapshot_at(
    conn: Any, trade_date: date, tick_ts: datetime, codes: Iterable[str] | None = None
) -> dict[str, dict[str, Any]]:
    """某一拍的逐票行 {码: 列}(纯读 · 拍不存在 ⇒ {})."""
    cs = None if codes is None else sorted({str(c) for c in codes if c})
    if cs is not None and not cs:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_TICK_ROWS, {"d": trade_date, "tick": tick_of(tick_ts), "codes": cs})
        return {str(r["code"]): _float_row(r) for r in cur.fetchall()}


def snapshot_ticks(conn: Any, trade_date: date, as_of: datetime) -> list[tuple[datetime, str]]:
    """当天截至 `as_of` 落过的拍(升序 · (tick_ts, tick_kind))· 纯读."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_TICKS, {"d": trade_date, "t": as_cn(as_of)})
        return [(as_cn(r["tick_ts"]), str(r["tick_kind"])) for r in cur.fetchall()]


def snapshot_asof(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    codes: Iterable[str] | None = None,
    *,
    tick_kind: str | None = None,
) -> dict[str, Any]:
    """截至 `as_of` 最近一拍(`tick_ts ≤ as_of`)· 返 {tick_ts, tick_kind, source, sources, rows}(纯读).

    一拍都没有 ⇒ `tick_ts=None` · `rows={}`(调用方据此写 not_collected,不当 0)。`codes` 给了只取这些票。
    `source` = 这一拍行数最多的来源(应急口那一拍是应急口的名字)· `sources` = {来源: 行数}。"""
    if tick_kind is not None and tick_kind not in TICK_KINDS:
        raise ValueError(f"tick_kind 只许 {TICK_KINDS}")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LATEST_TICK, {"d": trade_date, "t": as_cn(as_of), "kind": tick_kind})
        head = cur.fetchone()
    if not head:
        return {"tick_ts": None, "tick_kind": None, "source": None, "sources": {}, "rows": {}}
    tts = as_cn(head["tick_ts"])
    rows = snapshot_at(conn, trade_date, tts, codes)
    cnt = Counter(str(r.get("source") or "") for r in rows.values())
    cnt.pop("", None)
    return {
        "tick_ts": tts,
        "tick_kind": str(head["tick_kind"]),
        "source": cnt.most_common(1)[0][0] if cnt else None,
        "sources": dict(cnt),
        "rows": rows,
    }


#: 连续竞价开市时刻(同刻累计量比的「同刻」按这一刻起算 · 只此一处给本模块用)
SESSION_OPEN = time(9, 30)


__all__ = [
    "SESSION_OPEN",
    "TABLE",
    "TICK_KINDS",
    "UNIFIED_KEY",
    "VALUE_COLUMNS",
    "as_cn",
    "dominant_source",
    "emergency_sources",
    "is_emergency_source",
    "persist_snapshot",
    "snapshot_asof",
    "snapshot_at",
    "snapshot_rows",
    "snapshot_ticks",
    "tick_of",
]
