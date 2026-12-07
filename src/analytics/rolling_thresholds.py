"""滚动门槛(派工单 B1 组 B9 · 规则 `meta.rolling_thresholds` · W0-SPEC §0 第 3 条「写死方法,不写死结论」)

## 它是什么

进状态判定 / 进榜 / 进提议的门槛 = 相对自身近期分布的滚动口径:每个键登记「取哪条读数的近期分布 · 短窗 20 日 · 长窗 120 日 ·
取哪个分位」,每晚作业 `rolling_thresholds` 给每个键取**当天的样本**(取样函数 `sampler(conn, d) -> {bucket: [样本…]}`)存进
`rolling_threshold_daily.method.samples`,再把近 20 / 120 个计算日的样本并起来取分位 ⇒ 现值。读方只调 `current(key, default)`。
**样本不足退回长窗、再不足退回 `default`**(调用方写死的起步值 · 口径 `basis='default'`)。
按时刻分桶的键(`bucket=True` · 例:早盘高度断层按同一时刻比 · 补 5)每个 HH:MM 桶一行。
🔴 **程序底线的数不进这张表**(单只上限 · 只数 · 停手线 · T+1 · 涨跌停 · 走不掉类硬旗 —— A 类不参与滚动)。

## 读法

- `current(key, default, *, conn=None, as_of=None, bucket=None) -> float`:取 `calc_date < as_of 的北京日` 最近一行(今天盘中用昨晚算的 ·
  夜里作业用前一晚的 · 不读今天自己);没有连接 / 没有行 / 键没登记 ⇒ `default`(不抛 · 读失败走保存点不毒化外层事务)。
- `describe(key, …) -> {key, value, pctile, short, long, n_short, n_long, basis, bucket, default, method, calc_date}`。
- 登记位:`REGISTRY`(键 → `ThresholdSpec`)· 第 4 轮的键(亏钱闸 · 该强不强 · 形态参数 · 恐慌格)用 `register(spec)` 接(`RESERVED_KEYS`)。
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

_CN = timezone(timedelta(hours=8))

#: 短窗 / 长窗(计算日 · 一个交易日一行)
SHORT_TD = 20
LONG_TD = 120
#: 作业名
JOB_ID = "rolling_thresholds"
#: 早盘高度断层:同一时刻「收盘时到了昨日高度的线里,此刻已经到了的占比」达到它才判 H(补 5 · B 类起步值 ·
#:   默认样本 = 累积系数曲线 `line_scale.ACCUM_CURVE` ⇒ 约 10:15 之后才判 · 有了线表历史改按实测)
HEIGHT_JUDGE_MIN_SHARE = 0.6


Sampler = Callable[[Any, date], dict[str, list[float]]]


@dataclass(frozen=True)
class ThresholdSpec:
    """一个滚动门槛键的方法(登记即生效 · 方法写进回执与常数登记表).

    - `reading`:取哪条读数的分布(人话 + 出处)
    - `pctile`:取哪个分位(0~1)· `side`:'low' 门槛在下尾(读数 ≤ 门槛算成立)/ 'high' 在上尾
    - `min_short` / `min_long`:短窗 / 长窗各至少几个样本才用(不足退长窗 · 再不足退默认)
    - `bucket`:是否按时刻分桶(HH:MM)· `integer`:门槛向上取整(家数类)· `floor` / `cap`:夹住(防滚动走到荒谬值)
    - `sampler`:当天取样 `(conn, d) -> {bucket: [样本…]}`(不分桶的键用 `''` 一个桶 · None = 第 4 轮接 · 只占位)
    - `why`:为什么取这个分位
    """

    key: str
    reading: str
    pctile: float
    side: str
    why: str
    min_short: int = 30
    min_long: int = 60
    bucket: bool = False
    integer: bool = False
    floor: float | None = None
    cap: float | None = None
    sampler: Sampler | None = field(default=None, compare=False)
    #: 这个键自己的短窗 / 长窗(计算日 · 缺省 = 模块的 SHORT_TD / LONG_TD · 亏钱闸按同一时刻 · 短窗 20 日够 15 个样本先用、否则 60 日 · `_LOSS_WIN`)
    short_td: int | None = None
    long_td: int | None = None
    #: 家数 / 拍数类上尾键(读数 ≥ 门槛算成立)按「超过它的样本占比」取门槛:最小的整数 k 使 占比(样本 ≥ k)≤ 1 − pctile
    #: (派工单 E2-4 · 离散读数直接取分位再向上取整会让亮灯频率比分位高好几倍 —— 11-26 14:05 大面 P93 = 2 而 ≥2 占 15%)
    exceed_share: bool = False


#: 登记表(键 → 方法)· 本轮真算的三组:线状态四类门槛 + 早盘高度 · 簇提议三样门槛 · 榜的入榜门槛
REGISTRY: dict[str, ThresholdSpec] = {}
#: 第 4 轮接的键(登记位 · `current` 一律回 default)
RESERVED_KEYS: tuple[str, ...] = (
    "env.loss_gate.*",
    "holding.underperform_gap_pp",
    "form.*",
    "panic_grid.*",
)


def register(spec: ThresholdSpec) -> None:
    """登记一个键(同键重复登记 ⇒ ValueError · 第 4 轮的键照这个接)."""
    if spec.key in REGISTRY:
        raise ValueError(f"滚动门槛键 {spec.key!r} 已登记")
    if not 0.0 <= float(spec.pctile) <= 1.0 or spec.side not in ("low", "high"):
        raise ValueError(f"{spec.key}:pctile ∈ [0, 1] · side ∈ low / high")
    REGISTRY[spec.key] = spec


# ═════════════════════ 纯函数 ═════════════════════


def quantile(xs: list[float], q: float) -> float | None:
    """线性插值分位(纯函数 · 空 / 全非有限数 ⇒ None)."""
    v = sorted(float(x) for x in xs if x is not None and math.isfinite(float(x)))
    if not v:
        return None
    q = min(1.0, max(0.0, float(q)))
    pos = q * (len(v) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


# rule:meta.rolling_thresholds
def exceed_k(xs: list[float], q: float) -> float | None:
    """最小的整数 k 使 占比(样本 ≥ k)≤ 1 − q(纯函数 · 家数类上尾门槛 · 空 ⇒ None)."""
    v = sorted(float(x) for x in xs if x is not None and math.isfinite(float(x)))
    if not v:
        return None
    room = 1.0 - min(1.0, max(0.0, float(q)))
    n = len(v)
    k = math.floor(v[0])
    top = math.ceil(v[-1]) + 1
    while k <= top:
        if sum(1 for x in v if x >= k - 1e-9) / n <= room + 1e-12:
            return float(k)
        k += 1
    return float(top)


def pct_rank(xs: list[float], x: float | None) -> float | None:
    """x 在样本里的分位(≤ x 的占比 · 纯函数 · 空 / x 缺 ⇒ None)."""
    v = [float(y) for y in xs if y is not None and math.isfinite(float(y))]
    if not v or x is None:
        return None
    return sum(1 for y in v if y <= float(x) + 1e-12) / len(v)


def _clamp(spec: ThresholdSpec, x: float) -> float:
    if spec.integer:
        x = float(math.ceil(x - 1e-9))
    if spec.floor is not None:
        x = max(float(spec.floor), x)
    if spec.cap is not None:
        x = min(float(spec.cap), x)
    return x


def pick(
    spec: ThresholdSpec, short: list[float], long: list[float], default: float
) -> dict[str, Any]:
    """短窗 / 长窗样本 ⇒ `{value, short_value, long_value, n_short, n_long, basis}`(纯函数).

    短窗够 `min_short` ⇒ 短窗分位;否则长窗够 `min_long` ⇒ 长窗分位;都不够 ⇒ `default`。生效值取整 / 夹住;两窗原值照印。"""
    q_of = exceed_k if spec.exceed_share else quantile
    qs, ql = q_of(short, spec.pctile), q_of(long, spec.pctile)
    ns, nl = len([x for x in short if x is not None]), len([x for x in long if x is not None])
    if qs is not None and ns >= spec.min_short:
        val, basis = _clamp(spec, qs), "short"
    elif ql is not None and nl >= spec.min_long:
        val, basis = _clamp(spec, ql), "long"
    else:
        val, basis = float(default), "default"
    return {
        "value": val,
        "short_value": qs,
        "long_value": ql,
        "n_short": ns,
        "n_long": nl,
        "basis": basis,
    }


def time_bucket(t: datetime | time) -> str:
    """时刻 ⇒ 分桶 HH:MM(5 分钟一桶 · 向下取整 · 午休并到 11:30 · 开盘前并到 09:30)."""
    tt = t.time() if isinstance(t, datetime) else t
    m = tt.hour * 60 + tt.minute
    if m < 9 * 60 + 30:
        m = 9 * 60 + 30
    elif 11 * 60 + 30 < m < 13 * 60:
        m = 11 * 60 + 30
    m -= m % 5
    return f"{m // 60:02d}:{m % 60:02d}"


# ═════════════════════ 读口 ═════════════════════

_SQL_CURRENT = (
    "SELECT key, calc_date, bucket, value, pctile, short_value, long_value, n_short, n_long, basis, "
    "default_value, method FROM rolling_threshold_daily WHERE key = %s AND bucket = %s AND calc_date < %s "
    "ORDER BY calc_date DESC LIMIT 1"
)


def _day_of(as_of: datetime | date | None) -> date:
    if as_of is None:
        from src.core.time_utils import today_cn

        return today_cn() + timedelta(days=1)
    if isinstance(as_of, datetime):
        t = as_of if as_of.tzinfo is not None else as_of.replace(tzinfo=_CN)
        return t.astimezone(_CN).date()
    return as_of


def _row(
    conn: Any, key: str, as_of: datetime | date | None, bucket: str | None
) -> dict[str, Any] | None:
    if conn is None or key not in REGISTRY:
        return None
    d = _day_of(as_of)
    b = bucket or ""
    try:
        if hasattr(conn, "transaction") and hasattr(conn, "cursor"):
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(_SQL_CURRENT, (key, b, d))
                r = cur.fetchone()
        else:  # 调用方给的是游标(夜里那把尺 · dict_row)
            conn.execute(_SQL_CURRENT, (key, b, d))
            r = conn.fetchone()
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 默认值(不毒化外层事务 · 如实记日志)
        logger.warning(
            f"rolling_thresholds · {key} 读不到 ⇒ 用默认值 · {type(e).__name__}: {e!s:.80}"
        )
        return None
    return dict(r) if r else None


# rule:meta.rolling_thresholds
def current(
    key: str,
    default: float,
    *,
    conn: Any = None,
    as_of: datetime | date | None = None,
    bucket: str | None = None,
) -> float:
    """这个键此刻的门槛值(见模块说明)· 任何读不到 ⇒ `default`."""
    r = _row(conn, key, as_of, bucket)
    if not r or r.get("value") is None:
        return float(default)
    return float(r["value"])


def describe(
    key: str,
    *,
    conn: Any = None,
    as_of: datetime | date | None = None,
    bucket: str | None = None,
    default: float | None = None,
) -> dict[str, Any]:
    """这个键的现值与口径 ⇒ `{key, value, pctile, short, long, n_short, n_long, basis, bucket, default, method, calc_date}`."""
    spec = REGISTRY.get(key)
    r = _row(conn, key, as_of, bucket) or {}
    meth = dict(r.get("method") or {})
    meth.pop("samples", None)
    return {
        "key": key,
        "value": float(r["value"])
        if r.get("value") is not None
        else (None if default is None else float(default)),
        "pctile": spec.pctile if spec else None,
        "short": r.get("short_value"),
        "long": r.get("long_value"),
        "n_short": r.get("n_short", 0),
        "n_long": r.get("n_long", 0),
        "basis": r.get("basis") or "default",
        "bucket": bucket or "",
        "default": r.get("default_value", default),
        "method": meth or (_method_of(spec) if spec else {}),
        "calc_date": str(r["calc_date"]) if r.get("calc_date") else None,
    }


def _method_of(spec: ThresholdSpec) -> dict[str, Any]:
    return {
        "reading": spec.reading,
        "pctile": spec.pctile,
        "side": spec.side,
        "short_td": spec.short_td or SHORT_TD,
        "long_td": spec.long_td or LONG_TD,
        "min_short": spec.min_short,
        "min_long": spec.min_long,
        "integer": spec.integer,
        "exceed_share": spec.exceed_share,
        "floor": spec.floor,
        "cap": spec.cap,
        "why": spec.why,
    }


# ═════════════════════ 便捷:线状态四类一次取齐 ═════════════════════


#: 线状态四类的默认值(= `line_state` 模块常量 · 这里只引用)
def line_state_thresholds(conn: Any, as_of: datetime | date | None) -> dict[str, float]:
    """线状态四类门槛的现值 ⇒ `line_state.line_classes(thresholds=)` 认的四个键(读不到 ⇒ 模块常量)."""
    from src.fetch import line_state as ls

    defaults = ls.class_thresholds(None)
    return {
        k: current(ls.THRESHOLD_KEYS[k], defaults[k], conn=conn, as_of=as_of)
        for k in ls.THRESHOLD_KEYS
    }


def height_judged(conn: Any, at: datetime) -> tuple[bool, dict[str, Any]]:
    """此刻判不判 H 高度断层(补 5 · 按同一时刻比)⇒ (判不判, 依据 {share, need, bucket, basis}).

    share = `line_state.height_reach_share@<桶>` 的现值(收盘时到了昨日高度的线里,这个时刻已经到了的占比 · 中位);
    读不到 ⇒ 累积系数曲线(`line_scale.accum_factor`)当默认样本。share ≥ `HEIGHT_JUDGE_MIN_SHARE` 才判。"""
    from src.analytics.line_scale import accum_factor

    b = time_bucket(at)
    d = describe(
        "line_state.height_reach_share",
        conn=conn,
        as_of=at,
        bucket=b,
        default=accum_factor(at.time() if isinstance(at, datetime) else at),
    )
    share = float(d["value"]) if d.get("value") is not None else 1.0
    return share >= HEIGHT_JUDGE_MIN_SHARE, {
        "share": round(share, 4),
        "need": HEIGHT_JUDGE_MIN_SHARE,
        "bucket": b,
        "basis": d.get("basis"),
    }


# ═════════════════════ 取样函数(每晚一天的样本)═════════════════════

_SQL_PAGE_PAIR = """
SELECT t.cluster_key, t.n_up, t.n_blowup, p.n_up AS prev_n_up
  FROM market_mainline_daily t
  LEFT JOIN market_mainline_daily p ON p.cluster_key = t.cluster_key AND p.trade_date = (
       SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date < %(d)s)
 WHERE t.trade_date = %(d)s
"""

_SQL_LAST_TICKS = """
SELECT DISTINCT ON (line_key) line_key, n_limit_down, machine_basis
  FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND object_kind = 'reason'
 ORDER BY line_key, tick_ts DESC
"""

_SQL_HEIGHT_TICKS = """
SELECT line_key, tick_ts, max_board, prev_max_board
  FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND object_kind = 'reason'
   AND prev_max_board IS NOT NULL AND prev_max_board >= 2
 ORDER BY line_key, tick_ts
"""

_SQL_CLOSE_OBJECTS = """
SELECT DISTINCT ON (line_key) line_key, member_pct_median, n_sealed
  FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular'
 ORDER BY line_key, tick_ts DESC
"""


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _f(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def sample_shrink(conn: Any, d: date) -> dict[str, list[float]]:
    """B 广度:主线页当天各线封板 ÷ 上一页同线封板(上一页 ≥ `LINE_BREADTH_MIN_PREV` 家)."""
    from src.fetch.line_state import LINE_BREADTH_MIN_PREV

    out = []
    for r in _rows(conn, _SQL_PAGE_PAIR, {"d": d}):
        p = r.get("prev_n_up")
        if p is not None and int(p) >= LINE_BREADTH_MIN_PREV:
            out.append(float(r.get("n_up") or 0) / float(p))
    return {"": out}


def sample_blowup(conn: Any, d: date) -> dict[str, list[float]]:
    """L 炸板率:主线页当天各线 炸 ÷(封 + 炸)(分母 ≥ `LINE_BLOWUP_MIN_DENOM`)."""
    from src.fetch.line_state import LINE_BLOWUP_MIN_DENOM

    out = []
    for r in _rows(conn, _SQL_PAGE_PAIR, {"d": d}):
        u, z = int(r.get("n_up") or 0), int(r.get("n_blowup") or 0)
        if u + z >= LINE_BLOWUP_MIN_DENOM:
            out.append(z / (u + z))
    return {"": out}


def sample_limit_down(conn: Any, d: date) -> dict[str, list[float]]:
    """L 线内跌停:线表当天最后一拍各原因词线的跌停家数(数得出的)."""
    return {
        "": [
            float(r["n_limit_down"])
            for r in _rows(conn, _SQL_LAST_TICKS, {"d": d})
            if r.get("n_limit_down") is not None
        ]
    }


def sample_big_loss(conn: Any, d: date) -> dict[str, list[float]]:
    """M 大面:线表当天最后一拍各线机器初判依据里的「昨停今日大面」只数."""
    out = []
    for r in _rows(conn, _SQL_LAST_TICKS, {"d": d}):
        b = r.get("machine_basis") or {}
        v = _f(((b.get("values") or {}).get("M") or {}).get("big_loss"))
        if v is not None:
            out.append(v)
    return {"": out}


def sample_height_reach(conn: Any, d: date) -> dict[str, list[float]]:
    """早盘高度(补 5):收盘那拍最高板 ≥ 昨日高度(≥2 板)的线里,每个时刻桶已经到了的占比(一天每桶一个样本)."""
    by_line: dict[str, list[tuple[datetime, int, int]]] = {}
    for r in _rows(conn, _SQL_HEIGHT_TICKS, {"d": d}):
        by_line.setdefault(str(r["line_key"]), []).append(
            (r["tick_ts"], int(r.get("max_board") or 0), int(r["prev_max_board"]))
        )
    reached = {k: v for k, v in by_line.items() if v and v[-1][1] >= v[-1][2]}
    if not reached:
        return {}
    first: dict[str, str] = {}
    for k, v in reached.items():
        for ts, mb, pb in v:
            if mb >= pb:
                first[k] = time_bucket(ts.astimezone(_CN))
                break
    buckets = sorted(
        {time_bucket(ts.astimezone(_CN)) for v in by_line.values() for ts, _a, _b in v}
    )
    return {
        b: [sum(1 for k in reached if first.get(k, "99:99") <= b) / len(reached)] for b in buckets
    }


def sample_strength_entry(conn: Any, d: date) -> dict[str, list[float]]:
    """强度榜入榜:线表当天最后一拍各对象的成员涨幅中位."""
    return {
        "": [
            float(r["member_pct_median"])
            for r in _rows(conn, _SQL_CLOSE_OBJECTS, {"d": d})
            if r.get("member_pct_median") is not None
        ]
    }


def sample_capacity_entry(conn: Any, d: date) -> dict[str, list[float]]:
    """容量榜入榜:线表当天最后一拍封板 >0 的对象的封板家数."""
    return {
        "": [
            float(r["n_sealed"])
            for r in _rows(conn, _SQL_CLOSE_OBJECTS, {"d": d})
            if r.get("n_sealed") is not None and int(r["n_sealed"]) > 0
        ]
    }


def _pair_sampler(field_name: str) -> Sampler:
    def _s(conn: Any, d: date) -> dict[str, list[float]]:
        from src.fetch.cluster_proposals import candidate_lines, pair_evidence

        pairs = pair_evidence(conn, d, candidate_lines(conn, d))
        return {"": [float(p[field_name]) for p in pairs if p.get(field_name) is not None]}

    return _s


for _spec in (
    ThresholdSpec(
        "line_state.shrink_frac",
        "主线页当天各线封板 ÷ 上一页同线封板(上一页 ≥3 家)· 线 × 日",
        0.20,
        "low",
        "收缩到近期线日里最低的两成以下才算「广度收缩过半」那一类(人话「缩一半」在弱市里天天成立 · 按分布认)",
        floor=0.3,
        cap=0.7,
    ),
    ThresholdSpec(
        "line_state.blowup_rate_min",
        "主线页当天各线 炸 ÷(封 + 炸)(分母 ≥5)· 线 × 日",
        0.75,
        "high",
        "炸板率高过近期线日的四分之三才算亏钱效应(与全市场环境档 40% 起步值同量级 · 随行情冷热移动)",
        floor=0.25,
        cap=0.6,
    ),
    ThresholdSpec(
        "line_state.limit_down_min",
        "线表当天最后一拍各原因词线的线内跌停家数 · 线 × 日",
        0.90,
        "high",
        "跌停家数高过近期九成线日才算(地板 2 = 「两只以上不是个股事故」的方法句)",
        integer=True,
        floor=2,
        cap=5,
        min_short=40,
        min_long=80,
    ),
    ThresholdSpec(
        "line_state.big_loss_min",
        "线表当天最后一拍各线机器初判依据里的昨停今日大面只数 · 线 × 日",
        0.90,
        "high",
        "大面只数高过近期九成线日才算(地板 2 同上)",
        integer=True,
        floor=2,
        cap=5,
        min_short=40,
        min_long=80,
    ),
    ThresholdSpec(
        "line_state.height_reach_share",
        "收盘时到了昨日高度(≥2 板)的线里,同一时刻桶已经到了的占比 · 日 × 桶",
        0.50,
        "high",
        "高度断层按同一时刻比(补 5):这个时刻一般有多少线已经到了昨日高度 —— 取近期中位;太早的时刻还没到就不判 H",
        bucket=True,
        min_short=10,
        min_long=20,
        floor=0.0,
        cap=1.0,
    ),
    ThresholdSpec(
        "cluster.cooccur_min",
        "当晚候选原因词线两两的原因词共现(共现票 ÷ 较小一条线成员数)· 对 × 日",
        0.90,
        "high",
        "共现高过近期九成线对才提议(大多数线对不相干 · 上尾才是同一件事)",
        floor=0.2,
        cap=1.0,
        min_short=100,
        min_long=300,
    ),
    ThresholdSpec(
        "cluster.overlap_min",
        "当晚候选原因词线两两的成员 Jaccard · 对 × 日",
        0.90,
        "high",
        "成员重合高过近期九成线对",
        floor=0.1,
        cap=1.0,
        min_short=100,
        min_long=300,
    ),
    ThresholdSpec(
        "cluster.corr20_min",
        "当晚候选原因词线两两成员篮子近 20 日日收益相关 · 对 × 日",
        0.75,
        "high",
        "同涨跌紧过近期四分之三线对(A 股普涨普跌时全体相关都高 ⇒ 按分布认 · 不写死 0.6)",
        floor=0.5,
        cap=0.95,
        min_short=100,
        min_long=300,
    ),
    ThresholdSpec(
        "rank.strength_entry_pct",
        "线表当天最后一拍各对象成员涨幅中位 · 对象 × 日",
        0.60,
        "high",
        "强度榜只收比近期六成对象强的(弱日不硬凑「最强」)",
        floor=-1.0,
        cap=5.0,
        min_short=200,
        min_long=600,
    ),
    ThresholdSpec(
        "rank.capacity_entry_sealed",
        "线表当天最后一拍封板 >0 的对象的封板家数 · 对象 × 日",
        0.50,
        "high",
        "容量榜只收封板家数不低于近期中位的对象",
        integer=True,
        floor=1,
        cap=10,
        min_short=100,
        min_long=300,
    ),
):
    register(_spec)

_SAMPLERS: dict[str, Sampler] = {
    "line_state.shrink_frac": sample_shrink,
    "line_state.blowup_rate_min": sample_blowup,
    "line_state.limit_down_min": sample_limit_down,
    "line_state.big_loss_min": sample_big_loss,
    "line_state.height_reach_share": sample_height_reach,
    "cluster.cooccur_min": _pair_sampler("cooccur"),
    "cluster.overlap_min": _pair_sampler("overlap"),
    "cluster.corr20_min": _pair_sampler("corr20"),
    "rank.strength_entry_pct": sample_strength_entry,
    "rank.capacity_entry_sealed": sample_capacity_entry,
}
#: 各键缺省值(没有任何样本那一晚写进 `default_value` · 读方各自另有同值常量)
DEFAULTS: dict[str, float] = {
    "line_state.shrink_frac": 0.5,
    "line_state.blowup_rate_min": 0.40,
    "line_state.limit_down_min": 2.0,
    "line_state.big_loss_min": 2.0,
    "line_state.height_reach_share": HEIGHT_JUDGE_MIN_SHARE,
    "cluster.cooccur_min": 0.3,
    "cluster.overlap_min": 0.2,
    "cluster.corr20_min": 0.6,
    "rank.strength_entry_pct": 0.0,
    "rank.capacity_entry_sealed": 1.0,
}


# ═════════════════════ 第 4 轮的键(派工单 E2-4 · 亏钱闸 · 该强不强 · 形态参数 · 恐慌格)═════════════════════
#
# 分位怎么定(一条方法 · 每个键同一句):**分位 = 原写死值在它那条读数的历史里亮灯的频率**(上尾键取 1 − 频率)——
# 换成滚动之后,长期亮灯频率与原写死值一样,只是门槛跟着近期分布走(弱市里「跌停 40 家」天天亮 · 强市里一次不亮的毛病没了)。
# 频率出处(生产库只读口 2026-11-27 现查):亏钱闸 = `env_gear_daily` / 收盘读数 702 日 · 该强不强 = 线成员表 11-24 ~ 11-26 ·
# 形态 = `tactic_events` 常量注释里的回放分位(n=157,914 窗)· 恐慌格 = 中证 1000 日收益与 IM 隐波日变 z 2024-01 起 700 日。

#: 亏钱闸六个门槛(五个信号 · 「高位亏钱」一票两读数)⇒ env_gear 的信号键
LOSS_GATE_KEYS: dict[str, str] = {
    "limit_down": "env.loss_gate.limit_down",
    "premium_neg": "env.loss_gate.premium_neg",
    "big_loss": "env.loss_gate.big_loss",
    "high_today": "env.loss_gate.high_today",
    "blowup_high": "env.loss_gate.blowup_high",
    "breadth_low": "env.loss_gate.breadth_low",
}
#: 亏钱闸那几项的读数键(= `env_gear.K_*` · 这里写字面值不 import,免环)
_LOSS_READING: dict[str, str] = {
    "env.loss_gate.limit_down": "跌停家数",
    "env.loss_gate.premium_neg": "昨停溢价",
    "env.loss_gate.big_loss": "高位大面数",
    "env.loss_gate.high_today": "昨高位今日%",
    "env.loss_gate.blowup_high": "炸板率",
    "env.loss_gate.breadth_low": "上涨占比",
}
#: 夜里那一桶(收盘读数 · `env_gear_daily.readings`)
CLOSE_BUCKET = "close"
#: 形态取样:主板票里代码末位为它的(约十分之一 · 一天约 300 只 × 15 个不重叠的 15 分钟窗)
FORM_SAMPLE_LAST_DIGIT = "0"
#: 形态窗(分钟)= `tactic_events.WYCKOFF_WINDOW_MIN`(这里写字面值 · 用例钉相等)
FORM_WINDOW_MIN = 15
#: 该强不强的弱势幅度取样只取这些分钟的拍(15 分钟一拍 · 一天 16 拍 · 防一天几万个样本)
UNDERPERFORM_GAP_SAMPLE_STEP_MIN = 15

_SQL_ENV_LIVE = """
SELECT id, data_layer->>'ts' AS ts, analysis_layer->'env_live'->'readings' AS r
  FROM intraday_analysis
 WHERE date = %(d)s AND task_id = 'intraday_readings_job' AND analysis_layer ? 'env_live'
 ORDER BY id
"""


def _loss_sampler(key: str) -> Sampler:
    """亏钱闸一项:盘中每拍 `env_live.readings` 按时刻桶(同一桶取最后一行)+ 收盘那一桶(`env_gear_daily.readings`)."""
    rk = _LOSS_READING[key]

    def _s(conn: Any, d: date) -> dict[str, list[float]]:
        out: dict[str, list[float]] = {}
        last: dict[str, float | None] = {}
        for r in _rows(conn, _SQL_ENV_LIVE, {"d": d}):
            try:
                ts = datetime.fromisoformat(str(r.get("ts")))
            except ValueError:
                continue
            ts = ts if ts.tzinfo else ts.replace(tzinfo=_CN)
            last[time_bucket(ts.astimezone(_CN))] = _f((r.get("r") or {}).get(rk))
        for b, v in last.items():
            if v is not None:
                out[b] = [v]
        # 🔴 全盘复盘 12-03 续做:收盘那一桶是拿来算新门槛的样本 ⇒ 要「最准的数」= 这一天机器锚的最新重算版(B 类读口)·
        #    不读本表(本表 0357 起是当时服务的那一版 · 补数后的重算只进版本库)
        from src.db.env_gear_store import recomputed_latest

        env = recomputed_latest(conn, d)
        if env:
            v = _f((env.get("readings") or {}).get(rk))
            if v is not None:
                out[CLOSE_BUCKET] = [v]
        return out

    return _s


_SQL_MEMBERS_DAY = """
SELECT m.tick_ts, m.line_key, m.code, m.role, m.pct_change, l.member_pct_median
  FROM line_member_tick m
  JOIN line_tick_5min l ON l.trade_date = m.trade_date AND l.tick_ts = m.tick_ts AND l.line_key = m.line_key
 WHERE m.trade_date = %(d)s AND l.tick_kind = 'regular' AND l.object_kind = 'reason'
 ORDER BY m.line_key, m.tick_ts
"""


def _member_ticks(conn: Any, d: date) -> dict[str, dict[datetime, list[dict[str, Any]]]]:
    by: dict[str, dict[datetime, list[dict[str, Any]]]] = {}
    for r in _rows(conn, _SQL_MEMBERS_DAY, {"d": d}):
        by.setdefault(str(r["line_key"]), {}).setdefault(r["tick_ts"], []).append(r)
    return by


def sample_underperform_gap(conn: Any, d: date) -> dict[str, list[float]]:
    """该强不强 · 幅度:线在涨(成员中位 > 0)的拍里,每只成员「同伴中位 − 本票涨幅」(百分点 · 同伴口径 = `holding_readings.peer_stats`)· 15 分钟一拍."""
    from src.analytics.holding_readings import peer_stats

    out: list[float] = []
    for ticks in _member_ticks(conn, d).values():
        for ts, ms in ticks.items():
            t = ts.astimezone(_CN)
            if (t.hour * 60 + t.minute) % UNDERPERFORM_GAP_SAMPLE_STEP_MIN:
                continue
            lm = _f(ms[0].get("member_pct_median"))
            if lm is None or lm <= 0:
                continue
            for m in ms:
                p = _f(m.get("pct_change"))
                med, _basis, _n = peer_stats(ms, str(m["code"]), m.get("role"))
                if p is not None and med is not None:
                    out.append(round(med - p, 4))
    return {"": out}


def sample_underperform_ticks(conn: Any, d: date) -> dict[str, list[float]]:
    """该强不强 · 拍数:同一线同一票当天「线在涨 ∧ 弱于同伴 ≥ 幅度门槛」连续成立的每一段有几拍(一段一个样本 · 判法 = `holding_readings.judge_tick`)."""
    from src.analytics.holding_readings import UNDERPERFORM_GAP_PCT, peer_stats

    gap = current("holding.underperform_gap_pp", UNDERPERFORM_GAP_PCT, conn=conn, as_of=d)
    out: list[float] = []
    for ticks in _member_ticks(conn, d).values():
        streak: dict[str, int] = {}
        for _ts, ms in sorted(ticks.items()):
            lm = _f(ms[0].get("member_pct_median"))
            seen = set()
            for m in ms:
                code = str(m["code"])
                seen.add(code)
                p = _f(m.get("pct_change"))
                med, _b, _n = peer_stats(ms, code, m.get("role"))
                weak = (
                    lm is not None
                    and lm > 0
                    and p is not None
                    and med is not None
                    and (p - med) <= -gap + 1e-9
                )
                if weak:
                    streak[code] = streak.get(code, 0) + 1
                elif streak.get(code):
                    out.append(float(streak.pop(code)))
            for code in [c for c in streak if c not in seen]:
                out.append(float(streak.pop(code)))
        out.extend(float(v) for v in streak.values() if v)
    return {"": out}


_SQL_SNAP_FORM = """
SELECT code, tick_ts, price, volume FROM market_snapshot_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND right(code, 1) = %(dig)s
   AND left(code, 2) IN ('60', '00') AND price > 0 AND volume IS NOT NULL
 ORDER BY code, tick_ts
"""
_SQL_AVG_VOL = """
SELECT code, avg(volume)::float8 AS v, count(*) AS n FROM (
  SELECT code, volume, row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date < %(d)s AND volume > 0
) t WHERE rn <= 5 GROUP BY code
"""


def form_windows(conn: Any, d: date) -> list[tuple[float, float]]:
    """形态取样:主板约十分之一的票、不重叠的 15 分钟窗 ⇒ [(窗口时段校正量比, 窗口涨跌 %)].

    量比口径 = `tactic_events.rvol`(窗口量 ÷(近 5 日日均量 × 窗口各分钟期望占比之和)· 近 5 日 <3 天 ⇒ 不算);
    窗口量 / 涨跌 = 全市场 5 分钟快照两拍之差(快照与日线同一量纲 · 生产 11-25 14:55 现查五只比 0.90 ~ 0.98)。"""
    from src.fetch.tactic_events import minute_share

    snaps: dict[str, dict[datetime, tuple[float, float]]] = {}
    for r in _rows(conn, _SQL_SNAP_FORM, {"d": d, "dig": FORM_SAMPLE_LAST_DIGIT}):
        p, v = _f(r.get("price")), _f(r.get("volume"))
        if p is None or v is None:
            continue
        snaps.setdefault(str(r["code"]), {})[r["tick_ts"]] = (p, v)
    if not snaps:
        return []
    avg = {
        str(r["code"]): float(r["v"])
        for r in _rows(conn, _SQL_AVG_VOL, {"codes": sorted(snaps), "d": d})
        if r.get("v") and int(r.get("n") or 0) >= 3
    }
    out: list[tuple[float, float]] = []
    step = timedelta(minutes=FORM_WINDOW_MIN)
    for code, ser in snaps.items():
        av = avg.get(code)
        if not av:
            continue
        for ts, (p, v) in ser.items():
            t = ts.astimezone(_CN)
            if (t.hour * 60 + t.minute) % FORM_WINDOW_MIN:
                continue
            prev = ser.get(ts - step)
            if prev is None or prev[0] <= 0 or v < prev[1]:
                continue
            share = sum(
                minute_share((t - timedelta(minutes=i)).strftime("%H:%M"))
                for i in range(FORM_WINDOW_MIN)
            )
            if share <= 0:
                continue
            out.append(((v - prev[1]) / (av * share), (p / prev[0] - 1.0) * 100.0))
    return out


def _form_sampler(which: str) -> Sampler:
    def _s(conn: Any, d: date) -> dict[str, list[float]]:
        w = form_windows(conn, d)
        if which == "rvol":
            return {"": [round(rv, 4) for rv, _r in w]}
        if which == "abs_ret":
            return {"": [round(abs(r), 4) for _rv, r in w]}
        return {"": [round(-r, 4) for _rv, r in w]}  # drop:窗口跌幅(正数)

    return _s


_SQL_IDX_RET = """
SELECT trade_date, close::float8 AS c FROM benchmark_quotes
 WHERE code = '000852' AND trade_date <= %(d)s ORDER BY trade_date DESC LIMIT 2
"""
_SQL_IV_Z = "SELECT iv_chg_z FROM index_option_iv_daily WHERE variety = 'IM' AND trade_date = %(d)s"


def sample_panic_drop(conn: Any, d: date) -> dict[str, list[float]]:
    """恐慌格 · 指数跌幅:中证 1000 当日收益(%)· 一天一个样本(当日行没到 ⇒ 无样本 · 同 `money_structure.index_cells`)."""
    k = _rows(conn, _SQL_IDX_RET, {"d": d})
    if len(k) < 2 or k[0]["trade_date"] != d or not k[1].get("c"):
        return {"": []}
    return {"": [round((float(k[0]["c"]) / float(k[1]["c"]) - 1.0) * 100.0, 4)]}


def sample_panic_iv(conn: Any, d: date) -> dict[str, list[float]]:
    """恐慌格 · 隐波日变 z:IM 当日 `iv_chg_z` · 一天一个样本."""
    return {
        "": [
            float(r["iv_chg_z"])
            for r in _rows(conn, _SQL_IV_Z, {"d": d})
            if _f(r.get("iv_chg_z")) is not None
        ]
    }


_LOSS_WIN: dict[str, Any] = {
    "short_td": 20,
    "long_td": 60,
    "min_short": 15,
    "min_long": 40,
    "bucket": True,
}
_FORM_WIN: dict[str, Any] = {"min_short": 10000, "min_long": 30000}
_PANIC_WIN: dict[str, Any] = {"short_td": 120, "long_td": 250, "min_short": 100, "min_long": 200}

for _spec in (
    ThresholdSpec(
        "env.loss_gate.limit_down",
        "全市场跌停家数 · 盘中每拍(同一时刻桶)/ 收盘(close 桶)· 日 × 桶",
        0.88,
        "high",
        "原「跌停 ≥40」在 702 个收盘日里亮 12% ⇒ 上尾 12%;同一时刻比(早盘跌停少、尾盘多 · 不拿收盘的线量早盘)",
        integer=True,
        exceed_share=True,
        floor=1,
        **_LOSS_WIN,
    ),
    ThresholdSpec(
        "env.loss_gate.premium_neg",
        "昨日涨停票今日平均涨幅(%)· 日 × 桶",
        0.15,
        "low",
        "原「昨停溢价 <0」亮 15% ⇒ 下尾 15%(热市里溢价 +1% 也算亏钱 · 冷市里 −0.5% 才算)",
        **_LOSS_WIN,
    ),
    ThresholdSpec(
        "env.loss_gate.big_loss",
        "昨日 ≥3 板票今日跌到 ≤ −半个板幅的只数 · 日 × 桶",
        0.93,
        "high",
        "原「大面 ≥4」亮 7%(用户 2026-10-30 重标时定的频率 5% 同量级)⇒ 上尾 7%",
        integer=True,
        exceed_share=True,
        floor=1,
        **_LOSS_WIN,
    ),
    ThresholdSpec(
        "env.loss_gate.high_today",
        "昨日 ≥3 板票今日涨幅均值(%)· 日 × 桶",
        0.023,
        "low",
        "原「昨高位均 ≤ −5%」亮 2.3% ⇒ 下尾 2.3%(近 20 日样本里约等于最低那一天)",
        **_LOSS_WIN,
    ),
    ThresholdSpec(
        "env.loss_gate.blowup_high",
        "全市场炸板率 炸 ÷(封 + 炸)· 日 × 桶",
        0.90,
        "high",
        "原「炸板率 ≥40%」亮 10% ⇒ 上尾 10%",
        floor=0.0,
        cap=1.0,
        **_LOSS_WIN,
    ),
    ThresholdSpec(
        "env.loss_gate.breadth_low",
        "全市场上涨家数占比 · 日 × 桶",
        0.16,
        "low",
        "原「上涨占比 <20%」亮 16% ⇒ 下尾 16%",
        floor=0.0,
        cap=1.0,
        **_LOSS_WIN,
    ),
    ThresholdSpec(
        "holding.underperform_gap_pp",
        "线在涨的拍里成员「同伴中位 − 本票涨幅」(百分点 · 15 分钟一拍)· 成员 × 拍",
        0.75,
        "high",
        "原「弱于同伴 2 个点」在线成员表 11-24 ~ 11-26 里占 25%(P75 = 2.05)⇒ 上尾 25%",
        min_short=5000,
        min_long=15000,
        floor=0.5,
    ),
    ThresholdSpec(
        "holding.underperform_ticks",
        "线在涨 ∧ 弱于同伴 ≥ 幅度门槛连续成立的每一段的拍数 · 段",
        0.53,
        "high",
        "原「连续 3 拍」= 弱势段里走到第 3 拍的占 46%(11-24 ~ 11-26 · 549 段)⇒ 取超过占比 ≤ 47% 的最小整数",
        integer=True,
        exceed_share=True,
        floor=2,
        min_short=300,
        min_long=900,
    ),
    ThresholdSpec(
        "form.effort_rvol_min",
        "主板约十分之一的票不重叠 15 分钟窗的时段校正量比 · 窗",
        0.95,
        "high",
        "原 2.0 = 回放 15 分钟窗量比 P95(2.12)⇒ P95",
        **_FORM_WIN,
    ),
    ThresholdSpec(
        "form.quiet_rvol_max",
        "同上 · 窗口时段校正量比",
        0.30,
        "low",
        "原 0.55 = 回放量比 P30 ⇒ P30",
        **_FORM_WIN,
    ),
    ThresholdSpec(
        "form.result_flat_pct",
        "同上 · |窗口涨跌|(%)",
        0.50,
        "low",
        "原 0.3% = 回放 |15 分钟涨跌| P50(0.26%)⇒ P50",
        **_FORM_WIN,
    ),
    ThresholdSpec(
        "form.pullback_min_pct",
        "同上 · 窗口跌幅(% · 跌为正)",
        0.90,
        "high",
        "原 0.6% = 回放 15 分钟涨跌 P10(−0.63%)⇒ 跌幅 P90",
        **_FORM_WIN,
    ),
    ThresholdSpec(
        "panic_grid.index_drop_pct",
        "中证 1000 当日收益(%)· 日",
        0.11,
        "low",
        "原「跌 ≥2%」2024-01 起 701 日亮 11% ⇒ 下尾 11% · 恐慌是少见事件 ⇒ 窗取 120 / 250 日",
        **_PANIC_WIN,
    ),
    ThresholdSpec(
        "panic_grid.iv_chg_z_min",
        "IM 近月平值隐波日变 z · 日",
        0.93,
        "high",
        "原「z ≥1.5」2024-01 起 700 日亮 7% ⇒ 上尾 7%",
        **_PANIC_WIN,
    ),
):
    register(_spec)

_SAMPLERS.update(
    {
        **{k: _loss_sampler(k) for k in LOSS_GATE_KEYS.values()},
        "holding.underperform_gap_pp": sample_underperform_gap,
        "holding.underperform_ticks": sample_underperform_ticks,
        "form.effort_rvol_min": _form_sampler("rvol"),
        "form.quiet_rvol_max": _form_sampler("rvol"),
        "form.result_flat_pct": _form_sampler("abs_ret"),
        "form.pullback_min_pct": _form_sampler("drop"),
        "panic_grid.index_drop_pct": sample_panic_drop,
        "panic_grid.iv_chg_z_min": sample_panic_iv,
    }
)
#: 原写死值(= 各读方模块常量 · 用例 `test_e2_rolling_defaults_match_constants` 钉相等)
DEFAULTS.update(
    {
        "env.loss_gate.limit_down": 40.0,  # env_gear.LIMIT_DOWN_MIN
        "env.loss_gate.premium_neg": 0.0,  # env_gear.PREMIUM_NEG_MAX
        "env.loss_gate.big_loss": 4.0,  # env_gear.BIG_LOSS_MIN
        "env.loss_gate.high_today": -5.0,  # env_gear.LEADER_DROP_MAX
        "env.loss_gate.blowup_high": 0.40,  # env_gear.BLOWUP_LOSS_MIN
        "env.loss_gate.breadth_low": 0.20,  # env_gear.UP_RATIO_MAX
        "holding.underperform_gap_pp": 2.0,  # holding_readings.UNDERPERFORM_GAP_PCT
        "holding.underperform_ticks": 3.0,  # holding_readings.UNDERPERFORM_TICKS
        "form.effort_rvol_min": 2.0,  # tactic_events.EFFORT_RVOL_MIN
        "form.quiet_rvol_max": 0.55,  # tactic_events.QUIET_RVOL_MAX
        "form.result_flat_pct": 0.3,  # tactic_events.RESULT_FLAT_PCT
        "form.pullback_min_pct": 0.6,  # tactic_events.PULLBACK_MIN_PCT
        "panic_grid.index_drop_pct": -2.0,  # money_structure.PANIC_INDEX_DROP_PCT
        "panic_grid.iv_chg_z_min": 1.5,  # money_structure.PANIC_IV_CHG_Z_MIN
    }
)
# 包 B2 的跷跷板大翻转门槛(登记原文 `receipts/WO-B2-registrations/constants-2.md` · 取样函数住 B2 的 `object_wakes` ·
# 函数体内导入:`object_wakes.flip_threshold` 懒导入本模块的 `current` ⇒ 顶部导入会成环)
register(
    ThresholdSpec(
        "seesaw.flip_change_pp",
        "当晚跷跷板表里每一对 · 当天相邻两个常规拍两边都有成员涨幅中位时强弱差一拍变化的绝对值(百分点)· 对 × 拍",
        0.95,
        "high",
        "换了符号且一拍挪进近期对拍的最上 5% 才算大翻转(必答);小翻转天天有 · 只进定时一页",
        floor=0.5,
        cap=5.0,
        min_short=200,
        min_long=600,
    )
)


def _sample_flip_change(conn: Any, d: date) -> dict[str, list[float]]:
    from src.fetch.object_wakes import sample_flip_change

    return sample_flip_change(conn, d)


_SAMPLERS["seesaw.flip_change_pp"] = _sample_flip_change
DEFAULTS["seesaw.flip_change_pp"] = 1.5  # object_wakes.SEESAW_FLIP_CHANGE_PP

# 全盘复盘 12-03 · 路 A(登记原文 `docs/audits/review-1203/receipts/WO-A.md` §登记原文 ④ · 取样函数住各自模块 · 函数体内导入防成环)
_SQL_ACTIVE_CLOSE = """
SELECT n_active FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND object_kind IN ('reason', 'cluster') AND n_active IS NOT NULL
   AND tick_ts = (SELECT max(tick_ts) FROM line_tick_5min WHERE trade_date = %(d)s AND tick_kind = 'regular')
"""


def _sample_min_active(conn: Any, d: date) -> dict[str, list[float]]:
    return {"": [float(r["n_active"]) for r in _rows(conn, _SQL_ACTIVE_CLOSE, {"d": d})]}


def _sample_mainline_width(conn: Any, d: date) -> dict[str, list[float]]:
    from src.analytics.mainline_degree import sample_widest_width

    return sample_widest_width(conn, d)


for _spec in (
    ThresholdSpec(
        "rank.strength_min_active",
        "收盘那一拍线 / 簇对象的活跃成员数(当日有成交且涨幅 > 0)· 对象",
        0.48,
        "low",
        "强度榜成员下限(B1 · M092):原口径「活跃 ≥3」在 11-24 ~ 12-03 的线表里约 48% 的线 / 簇拍不到(按上涨占比 × 成员数估)"
        " ⇒ 取 P48;下限夹 3(单票线永远不进强度榜)",
        integer=True,
        floor=3,
        cap=10,
        min_short=200,
        min_long=600,
    ),
    ThresholdSpec(
        "market.mainline_width_wide",
        "收盘那一拍全市场最宽题材对象的宽度(过线家数)· 日",
        0.80,
        "high",
        "A1 主线度「有宽主线」:最宽宽度在它自己近 60 个交易日每日最宽宽度分布的上尾 P80(回放每日最宽宽度三年 p80 15 / 16 / 20)",
        integer=True,
        floor=1,
        short_td=60,
        long_td=120,
        min_short=20,
        min_long=40,
    ),
    ThresholdSpec(
        "market.mainline_width_rotating",
        "同上 · 日",
        0.50,
        "high",
        "A1 主线度「有线不持续」:最宽宽度 ≥ 近 60 个交易日分布的中位 P50(回放三年中位 8 / 10 / 11)",
        integer=True,
        floor=1,
        short_td=60,
        long_td=120,
        min_short=20,
        min_long=40,
    ),
):
    register(_spec)


# rule:stop.floor_atr
def _sample_stop_fallback(conn: Any, d: date) -> dict[str, list[float]]:
    """ATR 读不到时的止损宽度兜底(用户 12-04(略)):当天全市场每只票 k × ATR20(%)的**中位**一个样本
    (k = `volatility.STOP_FLOOR_ATR_K` · ATR 口径同夜里跨日读数作业:前复权日线 · `atr_pct`)· 一天一个数,滚动窗再取中位."""
    from statistics import median

    from src.analytics.object_price import trading_days_upto
    from src.analytics.volatility import STOP_FLOOR_ATR_K, atr_pct
    from src.fetch.cross_day_readings import _SQL_CODES_DAY, WINDOW_TD, _bars_by_code

    days = trading_days_upto(conn, d, WINDOW_TD)
    if not days or days[-1] != d:
        return {"": []}
    codes = sorted(str(r["code"]) for r in _rows(conn, _SQL_CODES_DAY, {"d": d}))
    if not codes:
        return {"": []}
    bars = _bars_by_code(conn, codes, days)
    widths: list[float] = []
    for c in codes:
        bs = list(bars.get(c) or [])
        if not bs or bs[-1].get("trade_date") != d:
            continue
        a = atr_pct(list(reversed(bs)))
        if a:
            widths.append(STOP_FLOOR_ATR_K * a)
    return {"": [round(median(widths), 4)] if len(widths) >= 100 else []}


register(
    ThresholdSpec(
        "stop.atr_fallback_pct",
        "当天全市场每只票 k × ATR20(%)的中位(一天一个样本 · k = STOP_FLOOR_ATR_K)",
        0.50,
        "high",
        "ATR 读不到时的止损宽度兜底:原写死 8% 比全市场常态窄(12-03 全市场 2 × ATR20 中位 9.9% · 在买的票 13.8%)⇒ 股数偏多;"
        " 用户 12-04(略)⇒ 近 20 个交易日每日中位再取中位 · 下限夹 8(`volatility.STOP_FLOOR_FALLBACK_PCT`)",
        floor=8.0,
        short_td=20,
        long_td=60,
        min_short=10,
        min_long=20,
    )
)

_SAMPLERS.update(
    {
        "stop.atr_fallback_pct": _sample_stop_fallback,
        "rank.strength_min_active": _sample_min_active,
        "market.mainline_width_wide": _sample_mainline_width,
        "market.mainline_width_rotating": _sample_mainline_width,
    }
)
DEFAULTS.update(
    {
        "stop.atr_fallback_pct": 8.0,  # volatility.STOP_FLOOR_FALLBACK_PCT
        "rank.strength_min_active": 3.0,  # line_facts.STRENGTH_MIN_ACTIVE
        "market.mainline_width_wide": 15.0,  # mainline_degree.WIDTH_WIDE_START
        "market.mainline_width_rotating": 8.0,  # mainline_degree.WIDTH_ROTATING_START
    }
)

# 全盘复盘 12-03 · 路 B · B-5 ⑥ 承接 / ⑩ 趋势回踩的缩量比(取样函数住 `minute_forms` · 函数体内导入:`minute_forms` 懒导入本模块的
# `current` ⇒ 顶部导入会成环)· 读方 `minute_forms.run_minute_forms`(读不到 ⇒ 起步值 `minute_forms.ABSORB_SHRINK_RATIO`)
register(
    ThresholdSpec(
        "form.absorb_shrink_ratio",
        "当天分钟盯盘里每只票「开盘后第一次回踩」那一段的回踩成交额增量均值 ÷ 上冲段增量均值(站回过的才算)· 票 × 日",
        0.70,
        "low",
        "起步值 0.6 = 11-30 09:31~10:30 生产分钟快照复算 358 个第一次回踩的比值 P70(< 0.6 占 69.6% · P50 0.472 · P75 0.659)"
        " ⇒ 下尾 70%(比值 ≤ 门槛算缩量)",
        floor=0.3,
        cap=0.9,
        min_short=300,
        min_long=900,
    )
)


def _sample_absorb_ratio(conn: Any, d: date) -> dict[str, list[float]]:
    from src.fetch.minute_forms import sample_absorb_ratio

    return sample_absorb_ratio(conn, d)


_SAMPLERS["form.absorb_shrink_ratio"] = _sample_absorb_ratio
DEFAULTS["form.absorb_shrink_ratio"] = 0.6  # minute_forms.ABSORB_SHRINK_RATIO

# 全盘复盘 12-03 · 主会话定(设计稿第 5 层 5.4「滚动口径」):次日预期表「不及」= 票弱于篮子成员中位超过这个幅度;
# 持仓转弱叫醒(`holding_readings` 落后篮子跨两拍 · 连续弱于篮子)读的是同一个键 · 同一个读口 `current_with_basis`
# (读方 `expect_settlement` · `holding_readings` · 读不到 ⇒ 起步值 `expect_settlement.EXPECT_MISS_GAP_PP`)
_SQL_MEMBERS_CLOSE = """
WITH last AS (
  SELECT line_key, max(tick_ts) AS ts FROM line_tick_5min
   WHERE trade_date = %(d)s AND tick_kind = 'regular' GROUP BY line_key
)
SELECT m.pct_change::float8 AS p, l.member_pct_median::float8 AS med
  FROM last x
  JOIN line_tick_5min l ON l.trade_date = %(d)s AND l.tick_kind = 'regular' AND l.line_key = x.line_key AND l.tick_ts = x.ts
  JOIN line_member_tick m ON m.trade_date = l.trade_date AND m.tick_ts = l.tick_ts AND m.line_key = l.line_key
 WHERE m.pct_change IS NOT NULL AND l.member_pct_median IS NOT NULL
"""


def expect_miss_samples(rows: Iterable[Mapping[str, Any]]) -> list[float]:
    """收盘拍 (票涨幅 p, 所属对象成员涨幅中位 med) ⇒ 弱于中位几个点 = med − p(纯函数 · 读数缺的行不算).

    取样口径 = 「票当日涨幅 − 对象成员中位」的**下尾**;存成它的相反数(正数 = 弱于中位多少个百分点),与读方
    「弱于篮子中位 ≥ 门槛」同号 ⇒ 门槛按上尾分位取(pctile 0.78 = 涨幅 − 中位的下尾 22%)。"""
    out: list[float] = []
    for r in rows:
        p, med = _f(r.get("p")), _f(r.get("med"))
        if p is not None and med is not None:
            out.append(round(med - p, 4))
    return out


def sample_expect_miss_gap(conn: Any, d: date) -> dict[str, list[float]]:
    """「不及」幅度:当天每个对象收盘那一拍成员表里每只票(成员 × 对象各一个样本)的「弱于对象成员中位几个点」."""
    return {"": expect_miss_samples(_rows(conn, _SQL_MEMBERS_CLOSE, {"d": d}))}


register(
    ThresholdSpec(
        "holding.expect_miss_gap_pp",
        "收盘那一拍成员表里每只票当日涨幅 − 所属对象成员涨幅中位(取相反数 = 弱于中位几个百分点)· 成员 × 对象 × 日",
        0.78,
        "high",
        "起步值 2pp(行为表 B-9 · 与该强不强 `holding.underperform_gap_pp` 同量级)在 11-24 ~ 12-03 八个交易日收盘拍"
        "(原因词线 · n=2,987 · 生产只读 @12-04)里「涨幅 − 中位 ≤ −2」占 22.3%(P20 −2.29 · P22 −2.05 · P25 −1.74)"
        " ⇒ 取弱幅的上尾 22%(= 涨幅 − 中位的下尾 22%)· 下限夹 0.5(同 `holding.underperform_gap_pp`)"
        " · ⚠️ 量尺差(收口评审 B6 · 12-04):取样 = 收盘拍原因词线成员,读方含竞价 / 10:00 / 盘中拍(次日预期表三个结算点按篮子成员中位 ·"
        " 转弱叫醒按分钟盯盘 5 分钟线跨两拍)· 收盘拍离散度大于竞价与盘中拍 ⇒ 按收盘分布取的门槛对读方偏宽;起步 2pp 不变 ⇒ 今天零行为变化,"
        "滚动值动起来之后才显出 · 周会念读数并排印「现值 · 取样拍」;取样日数攒够再考虑分拍口径",
        floor=0.5,
        min_short=3000,
        min_long=9000,
    )
)
_SAMPLERS["holding.expect_miss_gap_pp"] = sample_expect_miss_gap
DEFAULTS["holding.expect_miss_gap_pp"] = 2.0  # expect_settlement.EXPECT_MISS_GAP_PP

#: 第 4 轮全部接上 ⇒ 不再有只占位的键
RESERVED_KEYS = ()

#: 门槛口径(读方印「门槛出处」用)· short / long = 滚动现值 · default = 滚动行在但样本不够(值 = 原写死值)· unread = 读不到(没连接 / 没行 / 没登记)
ROLLING_BASES: tuple[str, ...] = ("short", "long")


# rule:meta.rolling_thresholds
def current_with_basis(
    key: str,
    default: float,
    *,
    conn: Any = None,
    as_of: datetime | date | None = None,
    bucket: str | None = None,
) -> tuple[float, str]:
    """同 `current`,另回口径 ⇒ (值, short / long / default / unread)· 读不到 ⇒ (default, 'unread')."""
    r = _row(conn, key, as_of, bucket)
    if not r or r.get("value") is None:
        return float(default), "unread"
    return float(r["value"]), str(r.get("basis") or "default")


def basis_zh(bases: Mapping[str, str]) -> str:
    """一组门槛的出处一句(纯函数):全滚动 ⇒「滚动」· 全写死 ⇒「写死值(样本不够 / 读不到)」· 混着 ⇒ 逐项."""
    vals = list(bases.values())
    if vals and all(b in ROLLING_BASES for b in vals):
        return "滚动"
    if vals and all(b not in ROLLING_BASES for b in vals):
        why = sorted({"样本不够" if b == "default" else "读不到" for b in vals})
        return "写死值(" + " / ".join(why) + ")"
    return (
        "部分滚动("
        + " · ".join(f"{k} {'滚动' if b in ROLLING_BASES else '写死'}" for k, b in bases.items())
        + ")"
    )


# rule:meta.rolling_thresholds
def loss_threshold_entry(conn: Any, d: date, *, bucket: str = CLOSE_BUCKET) -> dict[str, Any]:
    """夜里环境档一天的亏钱闸门槛 ⇒ `{六个信号键: 值, '_basis': {键: 口径}, '_source': 一句}`(`env_gear.evaluate` 只认六个信号键 · 其余键忽略)·
    读的是 calc_date < d 的那一行(不读当天自己)· 读不到 ⇒ 原写死值并标 unread."""
    out: dict[str, Any] = {}
    bases: dict[str, str] = {}
    for sig, key in LOSS_GATE_KEYS.items():
        out[sig], bases[sig] = current_with_basis(
            key, DEFAULTS[key], conn=conn, as_of=d, bucket=bucket
        )
    out["_basis"] = bases
    out["_source"] = basis_zh(bases)
    return out


# rule:meta.rolling_thresholds
def loss_thresholds(
    conn: Any, at: datetime | date | None, *, bucket: str | None = None
) -> dict[str, float]:
    """亏钱闸六个门槛此刻的值 ⇒ `env_gear.evaluate(thresholds=)` 认的键(盘中 bucket = 这一拍的时刻桶 · 夜里 `CLOSE_BUCKET`)·
    读不到 ⇒ 原写死值(`current` 的 default)."""
    b = bucket
    if b is None and isinstance(at, datetime):
        b = time_bucket(at.astimezone(_CN) if at.tzinfo else at)
    return {
        sig: current(key, DEFAULTS[key], conn=conn, as_of=at, bucket=b or CLOSE_BUCKET)
        for sig, key in LOSS_GATE_KEYS.items()
    }


_SQL_HISTORY = """
SELECT calc_date, value, basis, method->'samples' AS samples FROM rolling_threshold_daily
 WHERE key = %(k)s AND bucket = %(b)s AND calc_date <= %(d)s
 ORDER BY calc_date DESC LIMIT %(n)s
"""


# rule:meta.rolling_thresholds
def side_by_side(conn: Any, key: str, d: date, *, bucket: str = "") -> dict[str, Any]:
    """滚动门槛并排一行(补 4 · 派工单 E2-4 第 2 条)⇒ {key, bucket, value, basis, pctile, orig, orig_pctile, short, long,
    short_long_gap, n_short, n_long, last_change, big_gap}:现值 · 所在分位 · 短窗长窗差 · 原写死值(及它在当前窗口里的分位)· 上次变动.

    `big_gap` = 原写死值在当前生效窗口里的分位与登记分位差 ≥ 0.25(只是读数 · 回执点名用)。"""
    spec = REGISTRY[key]
    hist = _rows(
        conn, _SQL_HISTORY, {"k": key, "b": bucket, "d": d, "n": (spec.long_td or LONG_TD)}
    )
    orig = DEFAULTS.get(key)
    out: dict[str, Any] = {"key": key, "bucket": bucket, "orig": orig, "pctile": spec.pctile}
    if not hist:
        return {**out, "value": None, "basis": None, "last_change": None, "big_gap": None}
    cur_row = hist[0]
    s_td = spec.short_td or SHORT_TD
    samples = [[float(x) for x in (h.get("samples") or [])] for h in hist]
    short = [x for s in samples[:s_td] for x in s]
    long = [x for s in samples for x in s]
    r = describe(key, conn=conn, as_of=d + timedelta(days=1), bucket=bucket, default=orig)
    window = short if r.get("basis") == "short" else long
    op = pct_rank(window, orig)
    last_change = None
    for newer, older in zip(hist, hist[1:], strict=False):
        nv, ov = newer.get("value"), older.get("value")
        if nv is not None and ov is not None and abs(float(nv) - float(ov)) > 1e-9:
            last_change = {"on": str(newer["calc_date"]), "from": float(ov), "to": float(nv)}
            break
    sv, lv = r.get("short"), r.get("long")
    return {
        **out,
        "value": float(cur_row["value"]) if cur_row.get("value") is not None else None,
        "basis": cur_row.get("basis"),
        "calc_date": str(cur_row["calc_date"]),
        "orig_pctile": None if op is None else round(op, 3),
        "short": sv,
        "long": lv,
        "short_long_gap": None if sv is None or lv is None else round(float(sv) - float(lv), 4),
        "n_short": r.get("n_short"),
        "n_long": r.get("n_long"),
        "last_change": last_change,
        "big_gap": None if op is None else abs(op - spec.pctile) >= 0.25,
    }


_SQL_PAST_SAMPLES = """
SELECT calc_date, method->'samples' AS samples FROM rolling_threshold_daily
 WHERE key = %(k)s AND bucket = %(b)s AND calc_date < %(d)s
 ORDER BY calc_date DESC LIMIT %(n)s
"""

_SQL_UPSERT = """
INSERT INTO rolling_threshold_daily
  (key, calc_date, bucket, value, pctile, short_value, long_value, n_short, n_long, basis, default_value, method, built_at)
VALUES (%(key)s, %(d)s, %(bucket)s, %(value)s, %(pctile)s, %(sv)s, %(lv)s, %(ns)s, %(nl)s, %(basis)s, %(dv)s, %(method)s, now())
ON CONFLICT (key, calc_date, bucket) DO UPDATE SET
  value = EXCLUDED.value, pctile = EXCLUDED.pctile, short_value = EXCLUDED.short_value,
  long_value = EXCLUDED.long_value, n_short = EXCLUDED.n_short, n_long = EXCLUDED.n_long,
  basis = EXCLUDED.basis, default_value = EXCLUDED.default_value, method = EXCLUDED.method, built_at = now()
"""


def run_rolling_thresholds(
    conn: Any, d: date, *, keys: list[str] | None = None, accum_default: bool = True
) -> dict[str, Any]:
    """给登记表里有取样函数的键算当天样本 + 现值,落 `rolling_threshold_daily`(同日同键同桶整行覆盖)⇒ 回执.

    一个键取样失败 ⇒ 那个键这一晚不写(回执 `errors` 记一行 · 别的键照算 · 读方照用上一晚)。不 commit。"""
    from src.analytics.line_scale import accum_factor

    out: dict[str, Any] = {"calc_date": d.isoformat(), "keys": {}, "errors": {}}
    for key in keys or sorted(_SAMPLERS):
        spec = REGISTRY.get(key)
        fn = _SAMPLERS.get(key)
        if spec is None or fn is None:
            continue
        try:
            with conn.transaction():
                today = fn(conn, d) or {}
                if spec.bucket and not today:
                    today = {}
                rows = 0
                for b in sorted(set(today) | ({""} if not spec.bucket else set())):
                    samples = [float(x) for x in today.get(b, []) if _f(x) is not None]
                    s_td, l_td = spec.short_td or SHORT_TD, spec.long_td or LONG_TD
                    past = _rows(conn, _SQL_PAST_SAMPLES, {"k": key, "b": b, "d": d, "n": l_td - 1})
                    hist = [[float(x) for x in (r.get("samples") or [])] for r in past]
                    short = samples + [x for h in hist[: s_td - 1] for x in h]
                    long = samples + [x for h in hist for x in h]
                    dflt = DEFAULTS.get(key, 0.0)
                    if spec.bucket and accum_default and key == "line_state.height_reach_share":
                        hh, mm = (int(x) for x in b.split(":"))
                        dflt = accum_factor(time(hh, mm))
                    res = pick(spec, short, long, dflt)
                    method = {**_method_of(spec), "samples": samples}
                    with conn.cursor() as cur:
                        cur.execute(
                            _SQL_UPSERT,
                            {
                                "key": key,
                                "d": d,
                                "bucket": b,
                                "value": res["value"],
                                "pctile": spec.pctile,
                                "sv": res["short_value"],
                                "lv": res["long_value"],
                                "ns": res["n_short"],
                                "nl": res["n_long"],
                                "basis": res["basis"],
                                "dv": dflt,
                                "method": json.dumps(method, ensure_ascii=False),
                            },
                        )
                    rows += 1
                out["keys"][key] = rows
        except Exception as e:  # noqa: BLE001 · 一个键失败不连坐别的键(回执如实记)
            out["errors"][key] = f"{type(e).__name__}: {e!s:.160}"
            logger.warning(f"rolling_thresholds · {key} 取样失败 · {out['errors'][key]}")
    return out


def job_body(d: date | None = None) -> dict[str, Any]:
    """作业层:取今天(北京)· 开连接 · 算 · 提交."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    day = d or today_cn()
    with db_session() as conn:
        res = run_rolling_thresholds(conn, day)
        conn.commit()
    return res


__all__ = [
    "DEFAULTS",
    "HEIGHT_JUDGE_MIN_SHARE",
    "JOB_ID",
    "LONG_TD",
    "REGISTRY",
    "RESERVED_KEYS",
    "SHORT_TD",
    "ThresholdSpec",
    "current",
    "describe",
    "height_judged",
    "job_body",
    "line_state_thresholds",
    "pick",
    "quantile",
    "register",
    "run_rolling_thresholds",
    "sample_big_loss",
    "sample_blowup",
    "sample_capacity_entry",
    "sample_height_reach",
    "sample_limit_down",
    "sample_shrink",
    "sample_strength_entry",
    "time_bucket",
]
