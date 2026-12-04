"""路径基率(派工单 E1 · DEC-341 · 规则 `playbook.path_plan` · 只作背景)

## 它回答什么(市场逻辑一句话)

「明天这样开(高开 / 平开 / 低开 × 量能 × 情绪 × 今天的形状),历史上当天常怎么走」—— 冲高回落的概率 · 收盘低于开盘的概率 ·
回吐幅度的分位 · 日内高点与低点常出现的时段 · 尾盘走强的概率;个股侧「首板次日的开盘与全天分布」复用标准基率工具
(`src.db.form_base_rate` · 规则 `reading.base_rate_standard_tool` · 不另算一套)。

## 谁读 · 怎么读

研判场全景席写「明日路径预案」读证据包「路径基率」页;执行官 09:26 竞价出来后修表读 `for_open(conn, d, open_bucket)`。
**群体基率只作背景**(DEC-316):不单独构成买或不买,只管「买在哪一刻」的掂量。

## 口径(写死的计算方法 · A 类)

- 样本 = 截到 calc_date(含)为止近 `LOOKBACK_TD` 个交易日的指数日线(不偷看未来);独立单位 = 交易日,n = 天数。
- 怎么开 `open_bucket`:开盘 ÷ 前收 − 1(百分数):> +1 `gap_up_big` · +0.3 ~ +1 `gap_up` · −0.3 ~ +0.3 `flat` · −1 ~ −0.3 `gap_down` · < −1 `gap_down_big`。
- 量能 `vol_bucket`:**前一日**成交额 ÷ 再前 20 日均:≥ 1.1 `high` · ≤ 0.9 `low` · 其余 `mid`(开盘前已知的量)。
- 情绪 `mood_bucket`:**前一日**情绪五相(`sentiment_phase_daily` · 2024-01 起有)· 没有 = `na`。
- 昨天的形状 `prev_shape`:前一日涨跌 ≥ +1 `up_big` · 0 ~ +1 `up` · −1 ~ 0 `down` · < −1 `down_big`。
- 冲高回落 = 最高较开盘 ≥ `FADE_RISE_MIN_PCT` ∧ 收盘较最高回吐 ≥ `FADE_GIVEBACK_MIN_PCT`;回吐 = (1 − 收盘 ÷ 最高) × 100。
- 日内高低点时段与尾盘走强:库里指数没有分钟线 ⇒ 用跟踪它的宽基 ETF 1 分钟线做代理(`MINUTE_PROXY` · 有分钟线的那几天才算 · n 另印)。
- 分组太细样本不够(< `MIN_GROUP_N`)自动往上并档:四维 → 并掉形状 → 再并情绪 → 再并量能(只剩怎么开),并到哪一层、n 多少照印。

## 不能判什么

指数的路径基率说的是「这种开法的日子指数常怎么走」,不说个股、不说该不该买;n 小就印 n 小。
"""

from __future__ import annotations

import datetime as _dt
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, time
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 指数(库里有日线)· 中证1000 · 沪深300 · 创业板指 · 中证2000
INDEXES: dict[str, str] = {
    "000852": "中证1000",
    "000300": "沪深300",
    "399006": "创业板指",
    "932000": "中证2000",
}
#: 分钟线代理(跟踪该指数的宽基 ETF · 库里指数本身没有分钟线)
MINUTE_PROXY: dict[str, str] = {"000852": "512100", "000300": "510300", "399006": "159915"}
#: 样本回看(交易日 · 约三年)
LOOKBACK_TD = 750
#: 一组至少多少天才不并档
MIN_GROUP_N = 20
#: 怎么开的分档边界(百分数)
GAP_BIG_PCT = 1.0
GAP_FLAT_PCT = 0.3
#: 量能分档(前一日成交额 ÷ 再前 20 日均)
VOL_HIGH_RATIO = 1.1
VOL_LOW_RATIO = 0.9
VOL_BASE_TD = 20
#: 昨天形状分档(前一日涨跌 · 百分数)
SHAPE_BIG_PCT = 1.0
#: 冲高回落的两个门槛(百分数)
FADE_RISE_MIN_PCT = 0.5
FADE_GIVEBACK_MIN_PCT = 1.0
#: 尾盘走强:14:30 那一分钟收盘 → 当天最后一分钟收盘 ≥ 它(百分数)
TAIL_FROM = time(14, 30)
TAIL_STRONG_MIN_PCT = 0.2
#: 日内时段(高低点落在哪一段)
SLOTS: tuple[tuple[str, time, time], ...] = (
    ("09:30-10:00", time(9, 30), time(10, 0)),
    ("10:00-10:30", time(10, 0), time(10, 30)),
    ("10:30-11:30", time(10, 30), time(11, 31)),
    ("13:00-14:00", time(13, 0), time(14, 0)),
    ("14:00-14:30", time(14, 0), time(14, 30)),
    ("14:30-15:00", time(14, 30), time(15, 1)),
)
OPEN_BUCKETS: tuple[str, ...] = ("gap_up_big", "gap_up", "flat", "gap_down", "gap_down_big")
OPEN_CN: dict[str, str] = {
    "gap_up_big": "高开超 1%",
    "gap_up": "小高开 0.3~1%",
    "flat": "平开 ±0.3%",
    "gap_down": "小低开 0.3~1%",
    "gap_down_big": "低开超 1%",
}
#: 并档层级:0 四维 · 1 并形状 · 2 再并情绪 · 3 再并量能
LEVEL_DIMS: tuple[tuple[str, ...], ...] = (
    ("open", "vol", "mood", "shape"),
    ("open", "vol", "mood"),
    ("open", "vol"),
    ("open",),
)
#: 无条件频率的两个窗(近 20 / 120 日 · `meta.rolling_thresholds` 并排)
FREQ_WINDOWS: tuple[int, ...] = (20, 120)


# ── 纯函数 ──────────────────────────────────────────────────────────


def open_bucket(gap_pct: float | None) -> str | None:
    if gap_pct is None or gap_pct != gap_pct:
        return None
    if gap_pct > GAP_BIG_PCT:
        return "gap_up_big"
    if gap_pct > GAP_FLAT_PCT:
        return "gap_up"
    if gap_pct >= -GAP_FLAT_PCT:
        return "flat"
    if gap_pct >= -GAP_BIG_PCT:
        return "gap_down"
    return "gap_down_big"


def vol_bucket(ratio: float | None) -> str:
    if ratio is None or ratio != ratio:
        return "na"
    if ratio >= VOL_HIGH_RATIO:
        return "high"
    if ratio <= VOL_LOW_RATIO:
        return "low"
    return "mid"


def shape_bucket(ret_pct: float | None) -> str:
    if ret_pct is None or ret_pct != ret_pct:
        return "na"
    if ret_pct >= SHAPE_BIG_PCT:
        return "up_big"
    if ret_pct >= 0:
        return "up"
    if ret_pct >= -SHAPE_BIG_PCT:
        return "down"
    return "down_big"


def group_key(dims: Mapping[str, str | None], level: int) -> str:
    keep = LEVEL_DIMS[level]
    return "|".join(
        f"{k}={dims.get(k) if k in keep else '*'}" for k in ("open", "vol", "mood", "shape")
    )


def day_features(
    bars: Sequence[Mapping[str, Any]], moods: Mapping[date, str]
) -> list[dict[str, Any]]:
    """日线(旧到新)→ 每个样本日一行:当天怎么开 + 开盘前已知的量能 / 情绪 / 昨天形状 + 当天路径读数(纯函数)."""
    rows = sorted((b for b in bars if b.get("close") and b.get("open")), key=lambda b: b["d"])
    out: list[dict[str, Any]] = []
    for i in range(2, len(rows)):
        cur, prev, prev2 = rows[i], rows[i - 1], rows[i - 2]
        o, h, c, pc = cur["open"], cur.get("high"), cur["close"], prev["close"]
        if not (o and pc and h) or h < max(o, c) - 1e-9:
            continue
        base = [
            float(a) for r in rows[max(0, i - 1 - VOL_BASE_TD) : i - 1] if (a := r.get("amount"))
        ]
        ratio = (
            (prev["amount"] / (sum(base) / len(base)))
            if prev.get("amount") and len(base) >= VOL_BASE_TD // 2
            else None
        )
        gap = (o / pc - 1) * 100
        rise = (h / o - 1) * 100
        give = (1 - c / h) * 100
        out.append(
            {
                "d": cur["d"],
                "open": open_bucket(gap),
                "vol": vol_bucket(ratio),
                "mood": moods.get(prev["d"], "na"),
                "shape": shape_bucket(
                    (prev["close"] / prev2["close"] - 1) * 100 if prev2.get("close") else None
                ),
                "gap_pct": gap,
                "fade": rise >= FADE_RISE_MIN_PCT and give >= FADE_GIVEBACK_MIN_PCT,
                "close_below_open": c < o,
                "giveback_pct": give,
                "o2c_pct": (c / o - 1) * 100,
            }
        )
    return out


def _q(vals: Sequence[float], p: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 4)


def minute_path(bars: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """一天的 1 分钟线 → 高点 / 低点所在时段 · 尾盘走强(纯函数 · 不够一个时段的数 ⇒ None)."""
    pts = sorted(
        (b for b in bars if b.get("close") is not None and b.get("t")), key=lambda b: b["t"]
    )
    if len(pts) < 30:
        return None
    hi = max(pts, key=lambda b: b.get("high") or b["close"])
    lo = min(pts, key=lambda b: b.get("low") or b["close"])

    def slot(t: time) -> str | None:
        return next((n for n, a, b in SLOTS if a <= t < b), None)

    before = [b for b in pts if b["t"] <= TAIL_FROM]
    tail = None
    if before:
        a, z = before[-1]["close"], pts[-1]["close"]
        if a:
            tail = (z / a - 1) * 100 >= TAIL_STRONG_MIN_PCT
    return {"high_slot": slot(hi["t"]), "low_slot": slot(lo["t"]), "tail_strong": tail}


def group_stats(
    feats: Sequence[Mapping[str, Any]], minutes: Mapping[date, Mapping[str, Any]]
) -> dict[str, Any]:
    """一组样本日 → 分布(纯函数 · 空组 ⇒ n=0 其余 None)."""
    n = len(feats)
    if not n:
        return {"n": 0}
    give = [f["giveback_pct"] for f in feats]
    o2c = [f["o2c_pct"] for f in feats]
    mins = [minutes[f["d"]] for f in feats if f["d"] in minutes]
    hs = Counter(m["high_slot"] for m in mins if m.get("high_slot"))
    ls = Counter(m["low_slot"] for m in mins if m.get("low_slot"))
    tails = [m["tail_strong"] for m in mins if m.get("tail_strong") is not None]
    return {
        "n": n,
        "fade_p": round(sum(1 for f in feats if f["fade"]) / n, 4),
        "close_below_open_p": round(sum(1 for f in feats if f["close_below_open"]) / n, 4),
        "giveback_p25": _q(give, 0.25),
        "giveback_p50": _q(give, 0.5),
        "giveback_p75": _q(give, 0.75),
        "o2c_p50": round(statistics.median(o2c), 4),
        "n_minute": len(mins),
        "high_slot": {k: round(v / len(mins), 4) for k, v in hs.most_common()} if mins else None,
        "low_slot": {k: round(v / len(mins), 4) for k, v in ls.most_common()} if mins else None,
        "tail_strong_p": round(sum(tails) / len(tails), 4) if tails else None,
    }


def build_groups(
    feats: Sequence[Mapping[str, Any]], minutes: Mapping[date, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """全部层级的全部组(纯函数)+ 近 20 / 120 日的无条件频率两行."""
    out: list[dict[str, Any]] = []
    for level in range(len(LEVEL_DIMS)):
        groups: dict[str, list[Mapping[str, Any]]] = {}
        for f in feats:
            if f.get("open") is None:
                continue
            groups.setdefault(group_key(f, level), []).append(f)
        for gk, fs in groups.items():
            dims = dict(part.split("=") for part in gk.split("|"))
            out.append(
                {
                    "group_key": gk,
                    "level": level,
                    "open_bucket": dims["open"],
                    "vol_bucket": None if dims["vol"] == "*" else dims["vol"],
                    "mood_bucket": None if dims["mood"] == "*" else dims["mood"],
                    "prev_shape": None if dims["shape"] == "*" else dims["shape"],
                    "stats": group_stats(fs, minutes),
                }
            )
    ordered = sorted(feats, key=lambda f: f["d"])
    for w in FREQ_WINDOWS:
        fs = ordered[-w:]
        out.append(
            {
                "group_key": f"window={w}",
                "level": 9,
                "open_bucket": None,
                "vol_bucket": None,
                "mood_bucket": None,
                "prev_shape": None,
                "stats": {**group_stats(fs, minutes), "window_td": w},
            }
        )
    return out


def pick_group(
    groups: Sequence[Mapping[str, Any]], dims: Mapping[str, str | None]
) -> dict[str, Any] | None:
    """明天的条件 → 最细且 n ≥ MIN_GROUP_N 的那一组(纯函数 · 都不够取「只按怎么开」那组 · 并档原因写进 merged)."""
    by = {g["group_key"]: g for g in groups}
    tried: list[str] = []
    for level in range(len(LEVEL_DIMS)):
        gk = group_key(dims, level)
        g = by.get(gk)
        n = int((g or {}).get("stats", {}).get("n") or 0)
        if g and n >= MIN_GROUP_N:
            return {**g, "merged": tried}
        tried.append(f"{gk} n={n}")
    g = by.get(group_key(dims, len(LEVEL_DIMS) - 1))
    return {**g, "merged": tried, "small_sample": True} if g else None


# ── 读库 ────────────────────────────────────────────────────────────


def _f(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _bars(conn: Any, code: str, d: date) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT trade_date AS d, open, high, low, close, amount FROM benchmark_quotes "
        "WHERE code = %s AND trade_date <= %s AND close IS NOT NULL ORDER BY trade_date DESC LIMIT %s",
        (code, d, LOOKBACK_TD + VOL_BASE_TD + 3),
    ).fetchall()
    return [
        {"d": r["d"], **{k: _f(r[k]) for k in ("open", "high", "low", "close", "amount")}}
        for r in reversed(rows)
    ]


def _moods(conn: Any, lo: date, d: date) -> dict[date, str]:
    rows = conn.execute(
        "SELECT date AS d, phase FROM sentiment_phase_daily WHERE date BETWEEN %s AND %s "
        "AND phase IS NOT NULL ORDER BY date, (slot = 'verified')",
        (lo, d),
    ).fetchall()
    out: dict[date, str] = {}
    for r in rows:
        out[r["d"]] = str(r["phase"])
    return out


def _minutes(conn: Any, etf: str, lo: date, d: date) -> dict[date, dict[str, Any]]:
    rows = conn.execute(
        "SELECT trade_date AS d, bar_time AS t, high, low, close FROM intraday_bars_daily "
        "WHERE code = %s AND granularity = '1min' AND trade_date BETWEEN %s AND %s ORDER BY trade_date, bar_time",
        (etf, lo, d),
    ).fetchall()
    days: dict[date, list[dict[str, Any]]] = {}
    for r in rows:
        days.setdefault(r["d"], []).append(
            {"t": r["t"], "high": _f(r["high"]), "low": _f(r["low"]), "close": _f(r["close"])}
        )
    out: dict[date, dict[str, Any]] = {}
    for x, bs in days.items():
        m = minute_path(bs)
        if m:
            out[x] = m
    return out


# rule:playbook.path_plan
def compute_index(conn: Any, code: str, d: date) -> list[dict[str, Any]]:
    bars = _bars(conn, code, d)
    if len(bars) < VOL_BASE_TD + 5:
        return []
    lo = bars[0]["d"]
    feats = [f for f in day_features(bars, _moods(conn, lo, d)) if f["d"] <= d][-LOOKBACK_TD:]
    proxy = MINUTE_PROXY.get(code)
    minutes = _minutes(conn, proxy, lo, d) if proxy else {}
    out = []
    for g in build_groups(feats, minutes):
        g["stats"]["proxy"] = proxy
        out.append(
            {
                **g,
                "calc_date": d,
                "subject": f"index:{code}",
                "n": int(g["stats"].get("n") or 0),
                "window_from": feats[0]["d"] if feats else None,
                "window_to": d,
                "source": f"benchmark_quotes({code}) ∪ sentiment_phase_daily ∪ intraday_bars_daily({proxy or '无代理'})",
            }
        )
    return out


#: 个股侧:标准基率工具的条件(复用 `form_base_rate` · 不另算一套)
STOCK_CONDS: dict[str, dict[str, Any]] = {
    "stock:first_board_next:10cm": {"board": "10cm", "prev_boards": 0, "sealed": True},
    "stock:first_board_next:20cm": {"board": "20cm", "prev_boards": 0, "sealed": True},
}
#: 标准工具覆盖不了的(写缺什么 · 交主会话加条件 · 不自己写 SQL 补)
STOCK_UNCOVERED: dict[str, str] = {
    "stock:breakout_pullback": "标准基率工具 query_form_base_rate 没有「突破」这一条件(只有板数 · 涨幅带 · 缺口 · 收盘位置 · 形态 · 事件)⇒ 突破后回踩的概率与幅度判不了 · 交主会话给 form_base_rate 加条件(规则 reading.base_rate_standard_tool · 不另算一套)",
}


# rule:reading.base_rate_standard_tool
def compute_stock(conn: Any, d: date) -> list[dict[str, Any]]:
    from src.db.form_base_rate import FormCond, form_base_rate

    out: list[dict[str, Any]] = []
    for subject, cond in STOCK_CONDS.items():
        try:
            with conn.transaction():
                res = form_base_rate(conn, FormCond(**cond))
            stats = {
                k: res.get(k)
                for k in (
                    "label",
                    "caliber",
                    "next_open",
                    "next_high",
                    "next_low",
                    "next_close",
                    "t3",
                    "t5",
                    "lines",
                )
            }
            n = int((res.get("next_close") or {}).get("n_days") or 0)
        except Exception as e:  # noqa: BLE001 · 单条隔离
            stats = {"missing": "unknown", "note": f"{type(e).__name__}: {e!s:.160}"}
            n = 0
        out.append(
            {
                "calc_date": d,
                "subject": subject,
                "group_key": "*",
                "level": 0,
                "open_bucket": None,
                "vol_bucket": None,
                "mood_bucket": None,
                "prev_shape": None,
                "n": n,
                "stats": stats,
                "window_from": None,
                "window_to": d,
                "source": "fn:src.db.form_base_rate.form_base_rate(标准基率工具 · 独立单位 = 信号日)",
            }
        )
    for subject, why in STOCK_UNCOVERED.items():
        out.append(
            {
                "calc_date": d,
                "subject": subject,
                "group_key": "*",
                "level": 0,
                "open_bucket": None,
                "vol_bucket": None,
                "mood_bucket": None,
                "prev_shape": None,
                "n": 0,
                "stats": {"missing": "not_collected", "note": why},
                "window_from": None,
                "window_to": d,
                "source": "—",
            }
        )
    return out


_SQL_INSERT = """
INSERT INTO path_base_rate_daily (calc_date, subject, group_key, open_bucket, vol_bucket, mood_bucket, prev_shape,
    level, n, stats, window_from, window_to, source, built_at)
VALUES (%(calc_date)s, %(subject)s, %(group_key)s, %(open_bucket)s, %(vol_bucket)s, %(mood_bucket)s, %(prev_shape)s,
    %(level)s, %(n)s, %(stats)s::jsonb, %(window_from)s, %(window_to)s, %(source)s, now())
"""


def write(conn: Any, d: date, rows: Sequence[Mapping[str, Any]], *, subjects: Sequence[str]) -> int:
    import json

    conn.execute(
        "DELETE FROM path_base_rate_daily WHERE calc_date = %s AND subject = ANY(%s)",
        (d, list(subjects)),
    )
    for r in rows:
        conn.execute(
            _SQL_INSERT, {**r, "stats": json.dumps(r["stats"], ensure_ascii=False, default=str)}
        )
    return len(rows)


def run_path_base_rate(d: date | None = None, *, with_stock: bool = True) -> dict[str, Any]:
    from src.db.pool import db_session

    d = d or today_cn()
    out: dict[str, Any] = {"date": str(d), "subjects": {}}
    with db_session() as conn:
        for code in INDEXES:
            rows = compute_index(conn, code, d)
            write(conn, d, rows, subjects=[f"index:{code}"])
            out["subjects"][f"index:{code}"] = len(rows)
        if with_stock:
            srows = compute_stock(conn, d)
            write(conn, d, srows, subjects=sorted({r["subject"] for r in srows}))
            out["subjects"]["stock"] = len(srows)
        conn.commit()
    return out


@scheduled_job(
    trigger="cron",
    operation="path_base_rate",
    trading_day_only=True,
    hour=21,
    minute=25,
    day_of_week="mon-fri",
)
def job_path_base_rate() -> dict[str, Any]:
    """交易日 21:25 · 路径基率(指数四只 + 个股侧标准工具两条 · 0-LLM · 只作背景)."""
    from src.db.job_receipts import note_receipt

    out = run_path_base_rate()
    n = sum(int(v) for v in out["subjects"].values())
    note_receipt(
        rows_written=n,
        covers_date=_dt.date.fromisoformat(out["date"]),
        degraded=any(int(v) == 0 for k, v in out["subjects"].items() if k.startswith("index:")),
        source="path_base_rate_daily ← benchmark_quotes · sentiment_phase_daily · intraday_bars_daily · form_base_rate",
    )
    return out


# ── 读函数 · 证据包页 ────────────────────────────────────────────────


def tomorrow_dims(conn: Any, code: str, d: date) -> dict[str, str | None]:
    """d 收盘后已知的「明天的条件」(量能 = d 的成交额 ÷ 前 20 日均 · 情绪 = d 的五相 · 形状 = d 的涨跌)."""
    bars = _bars(conn, code, d)[-(VOL_BASE_TD + 3) :]
    if len(bars) < 2 or bars[-1]["d"] != d:
        return {"vol": "na", "mood": "na", "shape": "na"}
    cur, prev = bars[-1], bars[-2]
    base = [b["amount"] for b in bars[-1 - VOL_BASE_TD : -1] if b.get("amount")]
    ratio = (
        cur["amount"] / (sum(base) / len(base))
        if cur.get("amount") and len(base) >= VOL_BASE_TD // 2
        else None
    )
    moods = _moods(conn, d, d)
    return {
        "vol": vol_bucket(ratio),
        "mood": moods.get(d, "na"),
        "shape": shape_bucket(
            (cur["close"] / prev["close"] - 1) * 100 if prev.get("close") else None
        ),
    }


# rule:playbook.path_plan
def for_open(conn: Any, d: date, open_bucket_: str, *, code: str = "000852") -> dict[str, Any]:
    """执行官 09:26 修表用:截至 d(昨收那天)算好的那一份里,明天按 `open_bucket_` 开时的分布(读函数).

    返 {calc_date, subject, open_bucket, dims(明天已知的量能 / 情绪 / 形状), group(选中的那一组 · 带 merged 并档记录),
        open_only(只按怎么开那一组), windows(近 20 / 120 日无条件频率), missing}。
    """
    if open_bucket_ not in OPEN_BUCKETS:
        raise ValueError(f"open_bucket ∈ {OPEN_BUCKETS} · 收到 {open_bucket_!r}")
    r = conn.execute(
        "SELECT max(calc_date) AS c FROM path_base_rate_daily WHERE subject = %s AND calc_date <= %s",
        (f"index:{code}", d),
    ).fetchone()
    cd = r["c"] if r else None
    base = {"subject": f"index:{code}", "open_bucket": open_bucket_, "calc_date": cd}
    if cd is None:
        return {**base, "missing": "not_collected", "group": None, "open_only": None, "windows": {}}
    rows = [
        dict(x)
        for x in conn.execute(
            "SELECT group_key, level, open_bucket, vol_bucket, mood_bucket, prev_shape, n, stats "
            "FROM path_base_rate_daily WHERE calc_date = %s AND subject = %s",
            (cd, f"index:{code}"),
        ).fetchall()
    ]
    dims = {"open": open_bucket_, **tomorrow_dims(conn, code, cd)}
    groups = [g for g in rows if g["level"] < 9]
    open_only = next(
        (g for g in groups if g["group_key"] == group_key(dims, len(LEVEL_DIMS) - 1)), None
    )
    return {
        **base,
        "dims": dims,
        "group": pick_group(groups, dims),
        "open_only": open_only,
        "windows": {g["group_key"]: g["stats"] for g in rows if g["level"] == 9},
        "missing": None,
    }


def _pct(v: Any) -> str:
    return "—" if v is None else f"{float(v) * 100:.0f}%"


def _line(name: str, g: Mapping[str, Any] | None) -> str:
    if not g:
        return f"- {name}:这一档没有样本"
    s = g.get("stats") or {}
    mins = (
        f" · 分钟代理 n{s.get('n_minute')}:高点常在 {next(iter(s.get('high_slot') or {}), '—')} · 低点常在 {next(iter(s.get('low_slot') or {}), '—')} · 尾盘走强 {_pct(s.get('tail_strong_p'))}"
        if s.get("n_minute")
        else " · 分钟代理无"
    )
    merged = f" · 并档 {len(g.get('merged') or [])} 层" if g.get("merged") else ""
    small = " · 样本不足(n<20)" if g.get("small_sample") else ""
    return (
        f"- {name}〔{g.get('group_key')}〕n={s.get('n')}{merged}{small}:冲高回落 {_pct(s.get('fade_p'))} · 收盘低于开盘 {_pct(s.get('close_below_open_p'))} · "
        f"收盘较最高回吐 p25/p50/p75 {s.get('giveback_p25')}/{s.get('giveback_p50')}/{s.get('giveback_p75')}% · 开盘到收盘中位 {s.get('o2c_p50')}%{mins}"
    )


# rule:reading.base_rate_background_only
def render_page(conn: Any, d: date) -> list[str]:
    """证据包「路径基率」页:明天各种开法对应的分布(研判场写明日路径预案读 · 背景 · 不作单票买卖理由)."""
    # 群体基率行首标背景(DEC-316 · 原语 · 执行点已登 `reading.base_rate_background_only`)
    from src.core.veto_class import BASE_RATE_BACKGROUND_TAG

    out = [
        "## 🛤 路径基率(DEC-341 · 机器 · 规则 `playbook.path_plan` · 截到今天为止 · 群体基率只作背景)",
        f"- {BASE_RATE_BACKGROUND_TAG}读法:明天按哪种开法开,这种日子指数常怎么走 —— 只管「买在哪一刻」的掂量;"
        f"冲高回落 = 最高较开盘 ≥{FADE_RISE_MIN_PCT}% 且收盘较最高回吐 ≥{FADE_GIVEBACK_MIN_PCT}%;样本不够 {MIN_GROUP_N} 天自动并档并印 n",
    ]
    for code, name in INDEXES.items():
        res = for_open(conn, d, "flat", code=code)
        if res.get("missing"):
            out.append(f"### {name}({code}):截到 {d} 没有行(作业 path_base_rate 没跑)")
            continue
        dims = res["dims"]
        out.append(
            f"### {name}({code})· 算到 {res['calc_date']} · 明天已知:量能 {dims['vol']} · 情绪 {dims['mood']} · 今天形状 {dims['shape']}"
        )
        w = res.get("windows") or {}
        if w:
            out.append(
                "- 无条件(近 20 ‖ 120 日):"
                + " ‖ ".join(
                    f"收盘低于开盘 {_pct((w.get(f'window={n}') or {}).get('close_below_open_p'))} · 冲高回落 {_pct((w.get(f'window={n}') or {}).get('fade_p'))}(n{(w.get(f'window={n}') or {}).get('n')})"
                    for n in FREQ_WINDOWS
                )
            )
        for ob in OPEN_BUCKETS:
            out.append(_line(OPEN_CN[ob], for_open(conn, d, ob, code=code).get("group")))
    srows = conn.execute(
        "SELECT subject, n, stats FROM path_base_rate_daily WHERE calc_date = "
        "(SELECT max(calc_date) FROM path_base_rate_daily WHERE calc_date <= %s AND starts_with(subject, 'stock:')) "
        "AND starts_with(subject, 'stock:') ORDER BY subject",
        (d,),
    ).fetchall()
    out.append("### 个股侧(标准基率工具 `query_form_base_rate` · 原样抄它的行)")
    for r in srows:
        st = r["stats"] or {}
        if st.get("missing"):
            out.append(f"- {r['subject']}:判不了 · {st.get('note')}")
        else:
            out.extend(f"- {ln}" for ln in (st.get("lines") or []))
    out.append("")
    return out


def render_page_standalone(d: date) -> list[str]:
    from src.db.pool import db_session

    try:
        with db_session() as conn:
            return render_page(conn, d)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"路径基率页 · 读失败 · {type(e).__name__}: {e!s:.120}")
        return [f"## 🛤 路径基率:读取失败({type(e).__name__})· 不等于没有路径规律", ""]


__all__ = [
    "INDEXES",
    "MIN_GROUP_N",
    "OPEN_BUCKETS",
    "build_groups",
    "compute_index",
    "day_features",
    "for_open",
    "group_stats",
    "job_path_base_rate",
    "minute_path",
    "open_bucket",
    "pick_group",
    "render_page",
    "render_page_standalone",
    "run_path_base_rate",
]
