"""五类终稿网页的取数(全盘复盘 12-03 · 路 D · 只读 · 0-LLM).

`gather(task_id, day, slot)` ⇒ `{dash, ...各段读数, errors: {段: 原因}}`:
- `dash` = 只有作战台两场才有:`dash_endgame_data.build_endgame_dashboard` 的结果(自开只读会话)· 网页骨架只拿其中几样
  (指令账 · 到价 · 计数 · 亏钱闸 · 当日盈亏 · 持仓 · 截点);夜链 / 哨兵 / 周会的页面不读 `dash`,各自的读数在下面各段;
- 其余各段在一个 `SET TRANSACTION READ ONLY` 会话里读,每段一层保存点:一段读挂只让那一段缺位(`errors` 写一句 · 页尾列出 · 不当 0)。

🔴 不写库 · 不推卡 · 不读也不输出任何 confidence(红线 8 · 卡面禁显 confidence)。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from src.core.logging import get_logger

logger = get_logger("feishu")

_CN = timezone(timedelta(hours=8))

_ATR_QFQ_SQL = (
    "SELECT high, low, close FROM daily_quotes_qfq WHERE code = %s AND trade_date < %s "
    "ORDER BY trade_date DESC LIMIT 25"
)
_ATR_ETF_SQL = (
    "SELECT high, low, close FROM etf_daily_quotes WHERE code = %s AND trade_date < %s "
    "ORDER BY trade_date DESC LIMIT 25"
)


def _dash_builder(task_id: str) -> Callable[..., Any] | None:
    """只有作战台那一页读 `dash`(`final_pages_kinds.page_endgame`)⇒ 只给它取;别的任务不取(读了没人用,读挂还会报到页尾)."""
    if task_id == "endgame_plan":
        from src.feishu.dash_endgame_data import build_endgame_dashboard

        return build_endgame_dashboard
    return None


def _try(conn: Any, data: dict[str, Any], key: str, label: str, fn: Callable[[], Any]) -> Any:
    try:
        with conn.transaction():
            v = fn()
        data[key] = v
        return v
    except Exception as e:  # noqa: BLE001 · 一段读挂只少一段
        data.setdefault("errors", {})[label] = f"{type(e).__name__}: {e!s:.120}"
        data[key] = None
        return None


def atr_of(conn: Any, codes: list[str], d: date) -> dict[str, float | None]:
    from src.analytics.volatility import atr_pct
    from src.core.board_rules import quote_table

    out: dict[str, float | None] = {}
    for c in codes:
        sql = _ATR_QFQ_SQL if quote_table(c) == "daily_quotes" else _ATR_ETF_SQL
        with conn.cursor() as cur:
            cur.execute(sql, (c, d))
            rows = cur.fetchall()
        bars = [
            {"high": r[0], "low": r[1], "close": r[2]} if not isinstance(r, Mapping) else dict(r)
            for r in rows
        ]
        out[c] = atr_pct(bars)
    return out


def baskets_of(conn: Any, codes: list[str], d: date) -> dict[str, dict[str, Any]]:
    """每只持仓的篮子(当前周期 · 冻结时的对象)与最近一天的篮子日读数(状态 · 票对篮子)."""
    from src.fetch.holding_basket import basket_daily_latest, latest_basket

    out: dict[str, dict[str, Any]] = {}
    for c in codes:
        b = latest_basket(conn, c)
        if b is None:
            out[c] = {"basket": None, "daily": None}
            continue
        out[c] = {"basket": dict(b), "daily": basket_daily_latest(conn, int(b["basket_id"]), d)}
    return out


def _cutoff_of(dash: Mapping[str, Any] | None, d: date) -> datetime:
    from src.desk_panel.waiting import parse_ts

    t = parse_ts((dash or {}).get("as_of")) if dash else None
    return t if isinstance(t, datetime) else datetime.combine(d, time(15, 0), tzinfo=_CN)


def _gather_endgame(conn: Any, data: dict[str, Any], d: date) -> None:
    from src.analytics.mainline_degree import market_mainline_degree
    from src.feishu.night_base_map import boards_view, holding_exits, names_of

    dash = data.get("dash") or {}
    desk = dash.get("desk") or {}
    codes = sorted(
        {str(x.get("code")) for x in desk.get("directives") or [] if x.get("code")}
        | {str(h.get("code")) for h in dash.get("holdings") or [] if h.get("code")}
    )
    cut = _cutoff_of(dash, d)
    _try(conn, data, "names", "票名", lambda: names_of(conn, codes))
    _try(conn, data, "exits", "两种止损", lambda: holding_exits(conn, codes, today=d))
    _try(conn, data, "atr", "日波幅", lambda: atr_of(conn, codes, d))
    _try(conn, data, "baskets", "篮子", lambda: baskets_of(conn, codes, d))
    _try(conn, data, "degree", "主线度", lambda: market_mainline_degree(conn, cut))
    _try(conn, data, "boards", "两张榜", lambda: boards_view(conn, cut, n=3))
    _try(conn, data, "ruler", "第一把尺", lambda: _ruler_closed_on(conn, d))


def _ruler_closed_on(conn: Any, d: date) -> list[dict[str, Any]]:
    from src.fetch.trade_ruler import latest_rows

    out = []
    for r in latest_rows(conn, as_of=d):
        if r.get("row_kind") != "closed":
            continue
        ca = r.get("closed_at") or r.get("as_of_date")
        cd = ca.date() if isinstance(ca, datetime) else ca
        if cd == d:
            out.append(r)
    return out


def _service_date(conn: Any, court_day: date) -> date:
    from src.fetch.desk_face_cards import read_plan_by_court_day

    plan = read_plan_by_court_day(conn, court_day)
    if plan and plan.get("plan_date"):
        pd_ = plan["plan_date"]
        return pd_ if isinstance(pd_, date) else date.fromisoformat(str(pd_))
    from src.db.env_gear_store import next_trading_day_db

    return next_trading_day_db(conn, court_day)


def _market_night(conn: Any, data: dict[str, Any], service: date) -> None:
    from src.analytics import env_gear as eg
    from src.analytics.mainline_degree import market_mainline_degree, multiweek
    from src.db.env_gear_store import latest_daily
    from src.feishu.night_base_map import close_as_of

    cut = close_as_of(conn, service) or datetime.combine(service, time(9, 0), tzinfo=_CN)
    _try(conn, data, "degree", "主线度", lambda: market_mainline_degree(conn, cut))
    _try(conn, data, "multiweek", "多周市道", lambda: multiweek(conn, cut.date()))
    env = _try(conn, data, "env", "环境档", lambda: latest_daily(conn, for_trade_date=service))
    if env:
        try:
            data["env_two_counts"] = eg.two_counts(env.get("readings") or None)
        except Exception as e:  # noqa: BLE001
            data.setdefault("errors", {})["两种计数"] = f"{type(e).__name__}: {e!s:.80}"


def _gather_night(conn: Any, data: dict[str, Any], court_day: date) -> None:
    from src.feishu.night_base_map import (
        held_codes,
        holding_exits,
        line_cards,
        names_of,
        playbook_lines,
    )

    service = _try(conn, data, "service_date", "服务日", lambda: _service_date(conn, court_day))
    if service is None:
        return
    _market_night(conn, data, service)
    _try(conn, data, "line_cards", "线卡", lambda: line_cards(conn, service))
    _try(conn, data, "playbook", "打法表", lambda: playbook_lines(conn, service))
    held = _try(conn, data, "held", "持仓", lambda: held_codes(conn)) or []
    _try(conn, data, "exits", "持仓剧本", lambda: holding_exits(conn, held, today=service))
    _try(conn, data, "baskets", "篮子", lambda: baskets_of(conn, held, service))
    _try(conn, data, "names", "票名", lambda: names_of(conn, held))


def _gather_sentinel(conn: Any, data: dict[str, Any], d: date) -> None:
    from src.feishu.night_base_map import (
        fact_rows,
        held_codes,
        holding_exits,
        names_of,
        playbook_revisions,
    )
    from src.fetch.desk_face_cards import read_overnight_detail

    _try(conn, data, "facts", "隔夜事实", lambda: fact_rows(conn, d))
    _try(conn, data, "overnight", "外盘", lambda: read_overnight_detail(conn, d))
    _try(
        conn,
        data,
        "revisions",
        "打法表改动",
        lambda: playbook_revisions(conn, d, writers=["overnight_sentinel"]),
    )
    held = _try(conn, data, "held", "持仓", lambda: held_codes(conn)) or []
    _try(conn, data, "exits", "持仓剧本", lambda: holding_exits(conn, held, today=d))
    _try(conn, data, "names", "票名", lambda: names_of(conn, held))


_SQL_EQ_WEEK = (
    "SELECT trade_date, equity::float8 AS equity FROM account_equity_daily WHERE account_id = 'main' AND trade_date <= %s "
    "ORDER BY trade_date DESC LIMIT %s"
)
_SQL_BENCH_WEEK = (
    "SELECT trade_date, close::float8 AS close FROM benchmark_quotes WHERE code = '000852' AND trade_date <= %s "
    "ORDER BY trade_date DESC LIMIT %s"
)
#: 周会两条线回看几个交易日(一周 5 天 + 起点那一天)
WEEK_POINTS = 6


def week_lines(conn: Any, d: date) -> list[tuple[str, float | None, float | None]]:
    """权益与中证1000 自起点的累计涨跌(百分数 · 缺的那天印「—」不补 0)."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_EQ_WEEK, (d, WEEK_POINTS))
        eq = {r["trade_date"]: r["equity"] for r in cur.fetchall()}
        cur.execute(_SQL_BENCH_WEEK, (d, WEEK_POINTS))
        bq = {r["trade_date"]: r["close"] for r in cur.fetchall()}
    days = sorted(set(eq) | set(bq))[-WEEK_POINTS:]
    if not days:
        return []
    e0 = next((eq[x] for x in days if eq.get(x)), None)
    b0 = next((bq[x] for x in days if bq.get(x)), None)
    return [
        (
            f"{x:%m-%d}",
            (eq[x] / e0 - 1.0) * 100.0 if (eq.get(x) and e0) else None,
            (bq[x] / b0 - 1.0) * 100.0 if (bq.get(x) and b0) else None,
        )
        for x in days
    ]


def _gather_weekly(conn: Any, data: dict[str, Any], d: date) -> None:
    from src.fetch.scorecards_cards import read_scorecards

    _try(
        conn,
        data,
        "ruler",
        "第一把尺",
        lambda: read_scorecards(conn, d, block="ruler")["blocks"].get("ruler"),
    )
    _try(
        conn,
        data,
        "rewrite",
        "改写对错",
        lambda: read_scorecards(conn, d, block="rewrite", window_td=5)["blocks"].get("rewrite"),
    )
    _try(conn, data, "week_lines", "权益与中证1000", lambda: week_lines(conn, d))


def gather(task_id: str, day: str, slot: str = "") -> dict[str, Any]:
    """一份终稿网页要的库里读数(全程 best-effort · 读挂只少那一段 · 原因进 `errors`)."""
    data: dict[str, Any] = {"errors": {}}
    try:
        d = date.fromisoformat(day)
    except ValueError:
        data["errors"]["日期"] = f"文件名日期认不出:{day}"
        return data
    b = _dash_builder(task_id)
    if b is not None:
        try:
            data["dash"] = b(d, slot=slot)
        except Exception as e:  # noqa: BLE001 · 看板读挂 ⇒ 骨架照出(原文那一路)
            data["errors"]["看板读数"] = f"{type(e).__name__}: {e!s:.160}"
            logger.error(
                f"final_pages · {task_id} {day} 看板读数失败 · {type(e).__name__}: {e!s:.160}"
            )
    extra = {
        "endgame_plan": _gather_endgame,
        "mainline_review": _gather_night,
        "daily_council": _gather_night,
        "overnight_sentinel": _gather_sentinel,
        "weekly_review": _gather_weekly,
    }.get(task_id)
    if extra is None:
        return data
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            extra(conn, data, d)
    except Exception as e:  # noqa: BLE001
        data["errors"]["库连接"] = f"{type(e).__name__}: {e!s:.160}"
        logger.error(f"final_pages · {task_id} {day} 取数会话失败 · {type(e).__name__}: {e!s:.160}")
    return data


__all__ = ["atr_of", "baskets_of", "gather"]
