"""主线度(全盘复盘 12-03 · 批 1 路 A · 行为表 A1 · 0-LLM · 同步读数 · 盘中逐拍 + 收盘).

## 它是什么

全市场一拍出:最宽那条题材对象(簇 · 没入簇的原因词线)的**宽度**(线表 `width` · 成员里当日涨幅过线的家数 · 含涨停 · 10cm ≥5% ·
20cm / 30cm ≥8%)· 它占全市场「涨幅过线票」的比例 · 前三条 · 前三的名次留存(今天的前三昨天收盘在不在前五)· 最宽那条已连续在
前三几天(收盘口径 · 跨日按线身份 `cluster_key`);板块另算「板块趋势度」(跨日强势 ∧ 当日过线占比在上尾),两者不混比。

三档(机器读数 · 印在市场卡第一行 · **不当开关、不进排序、不当打法表行轴** —— 主会话 12-03 系统对象回放:宽度没有复现成可用来
排序的关系 · `docs/audits/review-1203/evidence/a1_width_*.md`):`wide` 有宽主线 = 最宽宽度 ≥ 滚动上尾(`market.mainline_width_wide`
· 起步值 15)∧ 已连续 ≥2 天在前三,或板块趋势度成立;`rotating` 有线不持续 = 最宽宽度 ≥ 滚动中位(`market.mainline_width_rotating`
· 起步值 8)但不满足 `wide`;`none` 无主线 = 其余;`unknown` = 宽度读不到。

⚠️ 本模块永不产生判断、永不下单(红线 8)。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

TABLE = "market_mainline_degree"

#: 三档闭集(迁移 0355 CHECK 同一份)
TIERS: tuple[str, ...] = ("wide", "rotating", "none", "unknown")
#: 三档门槛起步值(滚动分布不足 ⇒ 用它并印「起步值」· 回放每日最宽宽度三年中位 8 / 10 / 11 · p80 15 / 16 / 20)
WIDTH_WIDE_START = 15
WIDTH_ROTATING_START = 8
#: 「有宽主线」要已连续在前三几天(行为表 A1 · B 类起步值)
WIDE_STREAK_MIN = 2
#: 名次留存:今天的前三里,昨天收盘在前几名的算留存(行为表 A1「昨天收盘在不在前五」)
RETENTION_PREV_TOP = 5
#: 宽概念护栏(主线页「成员 >250 不排」同一个数 · `market_mainline_daily.MAX_CLUSTER_MEMBERS`)
MAX_MEMBERS = 250
#: 竞价拍不判档 · 14:57 之后的拍按收盘口径
AUCTION_END = time(9, 30)
#: 连续在前三的回看(交易日)
STREAK_LOOKBACK_TD = 20


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


# ═════════════════════ 纯函数 ═════════════════════


def guarded(row: Mapping[str, Any]) -> bool:
    """护栏(纯函数 · 行为表 A1):成员 > 250 的宽概念 · 属性概念(按名字)不进排名."""
    from src.fetch.market_mainline_daily import is_attribute_concept

    n = int(row.get("n_members") or 0)
    name = str(row.get("line_name") or row.get("line_key") or "").split(":", 1)[-1]
    return n > MAX_MEMBERS or is_attribute_concept(name)


def rank_by_width(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """题材对象按宽度排(纯函数 · 宽度读不到的不排 · 同宽按涨停家数 · 再按键)."""
    ok = [dict(r) for r in rows if r.get("width") is not None and not guarded(r)]
    ok.sort(key=lambda r: (-int(r["width"]), -int(r.get("n_sealed") or 0), str(r["line_key"])))
    for i, r in enumerate(ok, start=1):
        r["rank"] = i
    return ok


def tier_of(
    widest_width: int | None,
    streak_top3: int | None,
    *,
    thr_wide: float,
    thr_rotating: float,
    board_trend: Sequence[Mapping[str, Any]] = (),
) -> tuple[str, str]:
    """三档(纯函数 · 机器读数 · 不是开关)⇒ (档, 理由)."""
    if widest_width is None:
        if board_trend:
            return "wide", "板块趋势(题材宽度读不到)"
        return "unknown", "最宽题材对象的宽度读不到"
    if widest_width >= thr_wide and (streak_top3 or 0) >= WIDE_STREAK_MIN:
        return "wide", f"最宽 {widest_width} 家 ≥ {thr_wide:g} 且已连续 {streak_top3} 天在前三"
    if board_trend:
        names = " / ".join(str(b.get("name") or b.get("board_key")) for b in board_trend[:3])
        return "wide", f"板块趋势({names})"
    if widest_width >= thr_rotating:
        why = f"最宽 {widest_width} 家 ≥ {thr_rotating:g}" + (
            f"(未到 {thr_wide:g})"
            if widest_width < thr_wide
            else f" 但连续在前三只 {streak_top3 or 0} 天"
        )
        return "rotating", why
    return "none", f"最宽 {widest_width} 家 < {thr_rotating:g}"


def streak_of(key: str, prior_top3: Sequence[Sequence[str]]) -> int:
    """已连续在前三几天(纯函数 · 今天在前三算 1 天 · 再往前逐个交易日收盘前三里有它就加一 · `prior_top3` 新 → 旧)."""
    n = 1
    for keys in prior_top3:
        if key in keys:
            n += 1
        else:
            break
    return n


def retention_of(top3: Sequence[str], prev_top5: Sequence[str] | None) -> float | None:
    """名次留存(纯函数):今天的前三里昨天收盘在前五的占比 · 昨天没有收盘行 ⇒ None."""
    if prev_top5 is None or not top3:
        return None
    return round(sum(1 for k in top3 if k in set(prev_top5)) / len(top3), 4)


def market_over_count(quotes: Mapping[str, Mapping[str, Any]]) -> int | None:
    """全市场当日涨幅过线的票数(纯函数 · 停牌不计 · 今天没有涨跌停价的新股不计 · 快照空 ⇒ None)."""
    from src.fetch.cross_day_readings import over_line_pct
    from src.fetch.line_facts import valid_limit_up

    if not quotes:
        return None
    n = 0
    for c, q in quotes.items():
        if q.get("trade_status") not in (None, "", "交易"):
            continue
        pct = _f(q.get("pct_change"))
        if pct is None or (valid_limit_up(q) is None and _f(q.get("pre_close"))):
            continue
        if pct >= over_line_pct(str(c)) - 1e-9:
            n += 1
    return n


# rule:market.mainline_degree
def degree_from(
    theme_rows: Sequence[Mapping[str, Any]],
    *,
    n_over_market: int | None,
    prior_top3: Sequence[Sequence[str]],
    prev_top5: Sequence[str] | None,
    board_trend: Sequence[Mapping[str, Any]],
    thr_wide: float,
    thr_rotating: float,
    thr_basis: str,
) -> dict[str, Any]:
    """一拍的主线度(纯函数)⇒ 落库形状 {tier, tier_reason, widest, top3, retention, board_trend, thresholds_used, n_over_market, cell_missing}."""
    ranked = rank_by_width(theme_rows)
    unknown_wide = [
        r
        for r in theme_rows
        if r.get("width") is None
        and not guarded(r)
        and int(r.get("n_members") or 0) >= (int(ranked[0]["width"]) if ranked else 1)
    ]
    miss: dict[str, str] = {}
    widest: dict[str, Any] = {}
    w: int | None = None
    streak: int | None = None
    if ranked and not unknown_wide:
        top = ranked[0]
        w = int(top["width"])
        streak = streak_of(str(top["line_key"]), prior_top3)
        widest = {
            "key": top["line_key"],
            "name": top.get("line_name"),
            "width": w,
            "n_limit_up": top.get("n_sealed"),
            "n_members": top.get("n_members"),
            "share": round(w / n_over_market, 4) if n_over_market else None,
            "streak_top3": streak,
            "top5_keys": [str(r["line_key"]) for r in ranked[:RETENTION_PREV_TOP]],
        }
    else:
        miss["widest"] = "unknown"
        if unknown_wide:
            widest = {"unknown_keys": [str(r["line_key"]) for r in unknown_wide[:5]]}
    top3 = [
        {
            "key": r["line_key"],
            "name": r.get("line_name"),
            "width": r["width"],
            "n_limit_up": r.get("n_sealed"),
            "rank": r["rank"],
        }
        for r in ranked[:3]
    ]
    tier, why = tier_of(
        w, streak, thr_wide=thr_wide, thr_rotating=thr_rotating, board_trend=board_trend
    )
    if thr_basis == "default":
        why += " · 起步值"
    ret = retention_of([str(x["key"]) for x in top3], prev_top5)
    if ret is None:
        miss["retention"] = "not_collected"
    return {
        "tier": tier,
        "tier_reason": why,
        "widest": widest,
        "top3": top3,
        "retention": ret,
        "board_trend": list(board_trend),
        "thresholds_used": {
            "width_wide": thr_wide,
            "width_rotating": thr_rotating,
            "basis": "起步值" if thr_basis == "default" else thr_basis,
            "wide_streak_min": WIDE_STREAK_MIN,
        },
        "n_over_market": n_over_market,
        "cell_missing": miss,
    }


# ═════════════════════ 读库 ═════════════════════

_SQL_PRIOR_CLOSE = """
SELECT DISTINCT ON (trade_date) trade_date, widest, top3 FROM market_mainline_degree
 WHERE trade_date = ANY(%(days)s) AND kind = 'close'
 ORDER BY trade_date, computed_at DESC, id DESC
"""
_SQL_UPSERT_TICK = """
INSERT INTO market_mainline_degree (trade_date, tick_ts, kind, tier, tier_reason, widest, top3, retention,
       board_trend, thresholds_used, n_over_market, cell_missing)
VALUES (%(d)s, %(t)s, %(kind)s, %(tier)s, %(why)s, %(widest)s::jsonb, %(top3)s::jsonb, %(ret)s,
        %(bt)s::jsonb, %(thr)s::jsonb, %(nover)s, %(miss)s::jsonb)
"""
_SQL_LATEST = """
SELECT * FROM market_mainline_degree WHERE trade_date = %(d)s AND kind = %(k)s
 ORDER BY computed_at DESC, tick_ts DESC, id DESC LIMIT 1
"""


def prior_closes(conn: Any, d: date) -> tuple[list[list[str]], list[str] | None]:
    """之前各交易日收盘那一版的前三(新 → 旧)· 上一交易日收盘前五(读不到 ⇒ ([], None))."""
    from src.fetch.line_facts import recent_trading_days

    days = recent_trading_days(conn, d, STREAK_LOOKBACK_TD)
    if not days:
        return [], None
    got = {r["trade_date"]: r for r in _rows(conn, _SQL_PRIOR_CLOSE, {"days": days})}
    prior: list[list[str]] = []
    for dd in days:
        r = got.get(dd)
        if r is None:
            break
        prior.append([str(x.get("key")) for x in (r.get("top3") or [])])
    p = got.get(days[0])
    prev5 = list((p.get("widest") or {}).get("top5_keys") or []) if p else None
    return prior, prev5


def thresholds(conn: Any, at: datetime | date) -> tuple[float, float, str]:
    """三档门槛的现值与口径(滚动 `market.mainline_width_*` · 读不到 / 样本不足 ⇒ 起步值)."""
    from src.analytics.rolling_thresholds import describe

    dw = describe("market.mainline_width_wide", conn=conn, as_of=at, default=WIDTH_WIDE_START)
    dr = describe(
        "market.mainline_width_rotating", conn=conn, as_of=at, default=WIDTH_ROTATING_START
    )
    w = _f(dw.get("value"))
    r = _f(dr.get("value"))
    basis = str(dw.get("basis") or "default")
    return (
        w if w is not None else float(WIDTH_WIDE_START),
        r if r is not None else float(WIDTH_ROTATING_START),
        basis,
    )


def board_trend_now(
    conn: Any, d: date, board_rows: Sequence[Mapping[str, Any]], *, night: date | None
) -> list[dict[str, Any]]:
    """板块趋势度(行为表 A1):跨日强势(`night` 那一晚 · `board_objects.cross_day_strong`)∧ 当日过线占比 ≥ 那一晚全部板块
    过线占比的 p80(起步值)⇒ 成立的板块 [{board_key, name, rs5, rs20, over_share}];`board_rows` = 线表这一拍的板块行(给当日过线占比)."""
    from src.fetch.board_objects import cross_day_strong
    from src.fetch.cross_day_readings import BOARD_TREND_OVER_PCTILE, quantile

    if night is None:
        return []
    strong = cross_day_strong(conn, night)
    if not strong:
        return []
    allv = [
        float(r["over_share"])
        for r in _rows(
            conn,
            "SELECT DISTINCT ON (board_code) over_share FROM board_cross_day_daily WHERE trade_date = %(d)s "
            "AND over_share IS NOT NULL ORDER BY board_code, computed_at DESC, id DESC",
            {"d": night},
        )
    ]
    hi = quantile(allv, BOARD_TREND_OVER_PCTILE)
    now = {str(r["line_key"]): _f(r.get("over_share")) for r in board_rows}
    out: list[dict[str, Any]] = []
    for b in strong:
        o = now.get(str(b["board_key"])) if d != night else b.get("over_share")
        if o is not None and hi is not None and o >= hi:
            out.append({**b, "over_share_now": o, "over_hi": hi})
    return out


# rule:market.mainline_degree
def compute_degree(
    conn: Any, at: datetime, rows: Sequence[Mapping[str, Any]], *, quotes: Mapping[str, Any]
) -> dict[str, Any]:
    """线表这一拍的行 ⇒ 主线度(题材对象 = 簇 ∪ 没入簇的原因词线 · 板块另算趋势度)."""
    from src.db import theme_cluster as tc
    from src.fetch.line_facts import prev_trading_day

    d = at.date()
    try:
        with conn.transaction():
            in_cluster = set(tc.clusters_by_line(conn, at))
    except Exception:  # noqa: BLE001 · 簇读不到 ⇒ 原因词线全算(簇行照算 · 可能重复计一条线)
        in_cluster = set()
    theme = [
        r
        for r in rows
        if (r.get("object_kind") or "reason") in ("reason", "cluster")
        and not (r.get("object_kind") == "reason" and r.get("line_key") in in_cluster)
    ]
    boards = [r for r in rows if r.get("object_kind") == "board"]
    prior, prev5 = prior_closes(conn, d)
    thr_w, thr_r, basis = thresholds(conn, at)
    night = prev_trading_day(conn, d)
    bt = board_trend_now(conn, d, boards, night=night)
    return degree_from(
        theme,
        n_over_market=market_over_count(quotes),
        prior_top3=prior,
        prev_top5=prev5,
        board_trend=bt,
        thr_wide=thr_w,
        thr_rotating=thr_r,
        thr_basis=basis,
    )


def persist(conn: Any, d: date, tick_ts: datetime, res: Mapping[str, Any], *, kind: str) -> None:
    """落库:盘中拍(同一拍重跑覆盖)· 收盘行(只追加 · 同日重算另起一行)."""
    if kind == "tick":
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM market_mainline_degree WHERE trade_date = %s AND tick_ts = %s AND kind = 'tick'",
                (d, tick_ts),
            )
    with conn.cursor() as cur:
        cur.execute(
            _SQL_UPSERT_TICK,
            {
                "d": d,
                "t": tick_ts,
                "kind": kind,
                "tier": res["tier"],
                "why": res.get("tier_reason"),
                "widest": json.dumps(res.get("widest") or {}, ensure_ascii=False, default=str),
                "top3": json.dumps(res.get("top3") or [], ensure_ascii=False, default=str),
                "ret": res.get("retention"),
                "bt": json.dumps(res.get("board_trend") or [], ensure_ascii=False, default=str),
                "thr": json.dumps(res.get("thresholds_used") or {}, ensure_ascii=False),
                "nover": res.get("n_over_market"),
                "miss": json.dumps(res.get("cell_missing") or {}, ensure_ascii=False),
            },
        )


def tick_hook(conn: Any, ctx: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> str | None:
    """线表那一拍写完之后算这一拍的主线度(保存点 · 失败只记日志、不拖垮线表 · 竞价拍不判档)⇒ 档 / None."""
    if ctx.get("tick_kind") != "regular":
        return None
    try:
        with conn.transaction():
            res = compute_degree(
                conn, ctx["as_of"], rows, quotes=(ctx.get("msnap") or {}).get("rows") or {}
            )
            persist(conn, ctx["trade_date"], ctx["tick_ts"], res, kind="tick")
    except Exception as e:  # noqa: BLE001 · 这一拍不落行、下一拍照算(行为表 A1「失败补」)
        logger.warning(f"mainline_degree · 这一拍算失败 · {type(e).__name__}: {e!s:.120}")
        return None
    return str(res["tier"])


_SQL_LAST_TICK_ROWS = """
SELECT * FROM line_tick_5min WHERE trade_date = %(d)s AND tick_kind = 'regular'
   AND tick_ts = (SELECT max(tick_ts) FROM line_tick_5min WHERE trade_date = %(d)s AND tick_kind = 'regular')
"""


def build_close(conn: Any, d: date) -> dict[str, Any]:
    """收盘行(只追加):当天最后一个常规拍的线表 + 当晚板块跨日强度(当天的过线占比)⇒ 回执. 不 commit."""
    from src.db.market_snapshot import snapshot_asof
    from src.fetch.board_objects import cross_day_strong
    from src.fetch.cross_day_readings import BOARD_TREND_OVER_PCTILE, quantile

    rows = _rows(conn, _SQL_LAST_TICK_ROWS, {"d": d})
    if not rows:
        return {"status": "no_ticks", "trade_date": d.isoformat()}
    tick_ts = rows[0]["tick_ts"]
    snap = snapshot_asof(conn, d, tick_ts, tick_kind="regular")
    res = compute_degree(conn, tick_ts, rows, quotes=snap.get("rows") or {})
    # 收盘口径的板块趋势度:当晚的跨日强度表(当天的过线占比)
    strong = cross_day_strong(conn, d)
    if strong:
        allv = [float(b["over_share"]) for b in strong if b.get("over_share") is not None]
        hi = quantile(
            [
                float(r["over_share"])
                for r in _rows(
                    conn,
                    "SELECT DISTINCT ON (board_code) over_share FROM board_cross_day_daily WHERE trade_date = %(d)s "
                    "AND over_share IS NOT NULL ORDER BY board_code, computed_at DESC, id DESC",
                    {"d": d},
                )
            ],
            BOARD_TREND_OVER_PCTILE,
        )
        _ = allv
        bt = [
            b
            for b in strong
            if b.get("over_share") is not None and hi is not None and b["over_share"] >= hi
        ]
        if bt and res["tier"] in ("rotating", "none", "unknown"):
            res["tier"] = "wide"
            res["tier_reason"] = "板块趋势(" + " / ".join(str(b["name"]) for b in bt[:3]) + ")"
        res["board_trend"] = bt
    persist(conn, d, tick_ts, res, kind="close")
    return {"status": "ok", "trade_date": d.isoformat(), "tier": res["tier"]}


def job_mainline_close(d: date | None = None) -> dict[str, Any]:
    """夜作业入口(收盘后 · 板块跨日强度那一班之后 · 主会话登调度器)."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    day = d or today_cn()
    with db_session() as conn:
        res = build_close(conn, day)
        conn.commit()
    return res


def market_mainline_degree(conn: Any, at: datetime) -> dict[str, Any]:
    """截至 `at` 的主线度(读口 · 行为表 §0 桩)⇒ `{tier, widest: {key, width, n_up, streak_top3}, top3, retention, board_trend,
    thresholds_used, as_of}`:14:57 之后 / 收盘后 ⇒ 当天最新收盘行(没有 ⇒ 最后一拍);盘中 ⇒ 截至 `at` 最后一拍;竞价拍 ⇒ 上一交易日收盘那版(标「昨收」)。"""
    from src.fetch.line_facts import prev_trading_day

    d = at.date()
    if at.time() < AUCTION_END:
        p = prev_trading_day(conn, d)
        got = latest_degree(conn, p, kind="close") if p is not None else None
        if got:
            got["as_of_note"] = "昨收"
    elif at.time() >= time(14, 57):
        got = latest_degree(conn, d, kind="close") or _tick_at(conn, d, at)
    else:
        got = _tick_at(conn, d, at)
    if not got:
        return {
            "tier": "unknown",
            "tier_reason": "截至此刻没有主线度读数",
            "widest": {},
            "top3": [],
            "retention": None,
            "board_trend": [],
            "thresholds_used": {},
            "as_of": at,
        }
    return degree_view(got)


def degree_view(got: Mapping[str, Any]) -> dict[str, Any]:
    """`market_mainline_degree` 表一行 ⇒ 读口外形(纯函数 · `market_mainline_degree` 与市场对象卡〔收尾 A ①〕同一外形 ·
    写口 `cited_readings.extra_truth` 按这个外形取真值)."""
    w = dict(got.get("widest") or {})
    return {
        "tier": got["tier"],
        "tier_reason": got.get("tier_reason"),
        "widest": {
            "key": w.get("key"),
            "name": w.get("name"),
            "width": w.get("width"),
            "n_up": w.get("n_limit_up"),
            "streak_top3": w.get("streak_top3"),
            "share": w.get("share"),
        },
        "top3": got.get("top3") or [],
        "retention": _f(got.get("retention")),
        "board_trend": got.get("board_trend") or [],
        "thresholds_used": got.get("thresholds_used") or {},
        "as_of": got.get("tick_ts"),
        "kind": got.get("kind"),
        "as_of_note": got.get("as_of_note"),
    }


def _tick_at(conn: Any, d: date, at: datetime) -> dict[str, Any] | None:
    got = _rows(
        conn,
        "SELECT * FROM market_mainline_degree WHERE trade_date = %(d)s AND kind = 'tick' AND tick_ts <= %(t)s "
        "ORDER BY tick_ts DESC LIMIT 1",
        {"d": d, "t": at},
    )
    return got[0] if got else None


def latest_degree(conn: Any, d: date, *, kind: str = "close") -> dict[str, Any] | None:
    """某天最新一版主线度(收盘行取最新 computed_at · 盘中行取最后一拍)· 没有 ⇒ None."""
    got = _rows(conn, _SQL_LATEST, {"d": d, "k": kind})
    return got[0] if got else None


_SQL_WIDEST_CLOSE = """
SELECT DISTINCT ON (trade_date) (widest->>'width')::float8 AS w FROM market_mainline_degree
 WHERE trade_date = %(d)s AND kind = 'close' AND widest ? 'width'
 ORDER BY trade_date, computed_at DESC, id DESC
"""


def sample_widest_width(conn: Any, d: date) -> dict[str, list[float]]:
    """滚动门槛取样(`rolling_thresholds` · `market.mainline_width_*`):当天收盘那一版的「最宽题材对象宽度」一个样本."""
    got = [
        float(r["w"]) for r in _rows(conn, _SQL_WIDEST_CLOSE, {"d": d}) if r.get("w") is not None
    ]
    return {"": got}


# ═════════════════════ A3 · 多周市道(滞后 · 背景 · 不当开关)═════════════════════

#: 多周市道复用十维维度 1 的四键(全景页已算 · 不重算)
MULTIWEEK_DIM_KEYS: tuple[str, ...] = (
    "hs300_20d_pct",
    "hs300_vs_ma60_pct",
    "above_ma20_share",
    "new_high60_share_5d",
)
MULTIWEEK_NOTE = "滞后 · 背景 · 不当开关"
_SQL_BENCH_N = """
SELECT trade_date, close::float8 AS close FROM benchmark_quotes
 WHERE code = '000852' AND trade_date <= %(d)s ORDER BY trade_date DESC LIMIT 61
"""
_SQL_EW_ALL = """
SELECT avg(ret20_pct)::float8 AS r20, count(*) AS n FROM (
  SELECT DISTINCT ON (code) ret20_pct FROM stock_cross_day_daily
   WHERE trade_date = %(d)s AND ret20_pct IS NOT NULL ORDER BY code, computed_at DESC, id DESC
) x
"""


def multiweek(conn: Any, d: date) -> dict[str, Any]:
    """市场卡第三行(A3 · 滞后 · 只作背景):中证1000 20 / 60 日涨跌 · 全 A 等权 20 日(夜里全市场跨日读数的等权均值)/ 60 日 ·
    十维维度 1 四键(`market_dims.latest` · 与 `market_dims_daily` 同日同键逐位相等)⇒ {readings: {键: 值}, data_date, missing, note}."""
    from src.fetch.cross_day_readings import ret_n
    from src.fetch.market_dims import latest

    out: dict[str, Any] = {"readings": {}, "missing": {}, "note": MULTIWEEK_NOTE}
    dims = latest(conn, d)
    out["data_date"] = dims.get("data_date")
    for k in MULTIWEEK_DIM_KEYS:
        row = (dims.get("by_key") or {}).get(k) or {}
        v = row.get("value")
        out["readings"][f"market.{k}"] = float(v) if v is not None else None
        if v is None:
            out["missing"][f"market.{k}"] = "not_collected"
    closes = [float(r["close"]) for r in reversed(_rows(conn, _SQL_BENCH_N, {"d": d}))]
    out["readings"]["market.zz1000_20d_pct"] = ret_n(closes, 20)
    out["readings"]["market.zz1000_60d_pct"] = ret_n(closes, 60)
    ew = _rows(conn, _SQL_EW_ALL, {"d": d})
    r20 = _f((ew[0] if ew else {}).get("r20"))
    out["readings"]["market.ew_all_20d_pct"] = round(r20, 4) if r20 is not None else None
    out["readings"]["market.ew_all_60d_pct"] = None
    out["missing"]["market.ew_all_60d_pct"] = (
        "not_collected"  # 全 A 等权没有现成日序列 · 60 日这半标缺(行为表 A3 边界)
    )
    if r20 is None:
        out["missing"]["market.ew_all_20d_pct"] = "not_collected"
    for k in ("market.zz1000_20d_pct", "market.zz1000_60d_pct"):
        if out["readings"][k] is None:
            out["missing"][k] = "not_collected"
    return out


__all__ = [
    "TABLE",
    "TIERS",
    "WIDTH_ROTATING_START",
    "WIDTH_WIDE_START",
    "build_close",
    "compute_degree",
    "degree_from",
    "degree_view",
    "job_mainline_close",
    "latest_degree",
    "market_mainline_degree",
    "market_over_count",
    "multiweek",
    "rank_by_width",
    "retention_of",
    "sample_widest_width",
    "streak_of",
    "tick_hook",
    "tier_of",
]
