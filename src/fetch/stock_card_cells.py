"""票卡补四格 + 开板次数 + 控线证据(派工单 E1 · DEC-341 · 主稿「票卡补四格」· 只印读数)

| 格(读数键)| 答什么 | 原料 |
|---|---|---|
| `stock.lhb` | 最近一次上榜日 · 买方席位性质(游资派系 / 机构专用 / 沪深股通 / 营业部)· 前五买入集中度(÷ 当日成交额)· 这些席位上榜后次日表现(派系周度画像) | `lhb_list` · `lhb_inst` · `hot_money_detail` · `trader_stats_weekly` |
| `stock.reg_distance` | 近 10 个交易日第几份异动 · 重点监控在不在 · 离严重异常波动各条线还差多少(口径没对准的标「近似」) | `reg_line_evidence`(有单)/ 现算(`reg_line.evaluate_stock`)· `exchange_alert_daily` |
| `stock.limit_character` | 这只票自己近一年的涨停次数 · 连板最高 · 炸板回封率 · 涨停次日开盘 / 收盘溢价中位(n 照印) | `limit_list_daily` ⋈ `daily_quotes` |
| `stock.seal_amount_yi` · `stock.seal_to_amount` · `stock.open_times` | 封单额 · 封单额 ÷ 当日成交额 · 当天开板次数(夜版 = 收盘涨停池 · 盘中版 = 最新一张涨停池快照) | 夜:`limit_list_daily` · 盘中:`intraday_analysis(intraday_limit_watch).snapshot` ⋈ `daily_basic_daily.circ_mv_yi` ⋈ `market_snapshot_5min` |
| `stock.reg_evidence` + `stock.reg_*` | 控线证据(有证据单的票才有):绑定线的当前值 · 上限价 · 明天上限价 · 下一个交易日腾出的空间 · 五条指纹 | `reg_line_evidence` |

每格读不到写缺什么(缺失语义五值 · 不写 0);n 小照印不藏。键与单位见 `KEY_UNITS`(主会话登读数字典)。
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 新读数键 → 单位(`handoff_registry.UNIT_DOMAIN` 词表)· 主会话登 `config/reading_dictionary.yaml`
KEY_UNITS: dict[str, str] = {
    "stock.lhb": "n/a",
    "stock.reg_distance": "n/a",
    "stock.limit_character": "n/a",
    "stock.seal_amount_yi": "yuan_yi",
    "stock.seal_to_amount": "pct_0_100",
    "stock.open_times": "count",
    "stock.reg_evidence": "n/a",
    "stock.reg_alignment": "n/a",
    "stock.reg_bind_line": "n/a",
    "stock.reg_bind_cur_pct": "pct_0_100",
    "stock.reg_bind_ratio": "ratio",
    "stock.reg_cap_today": "price_yuan",
    "stock.reg_cap_tomorrow": "price_yuan",
    "stock.reg_room_next_pct": "pct_0_100",
    "stock.reg_stick_days": "count",
    "stock.reg_stick_range": "ratio",
    "stock.reg_touch_reject_days": "count",
    "stock.reg_yield_days": "count",
    "stock.reg_lines_managed": "count",
    # ── 补做(主会话 11-26 晚 · 主稿 §6 L405 / L410 · 柱 6 L162 · 柱 8 L174)──
    "stock.events_hold": "n/a",
    "stock.identity_profile": "n/a",
    "stock.identity_intraday": "n/a",
    "stock.auction_amount_yi": "yuan_yi",
    "stock.auction_amt_ratio": "ratio",
    "stock.auction_gap_pct": "pct_0_100",
    "stock.catalyst_latest": "n/a",
    "stock.catalyst_td_ago": "days",
}
#: 龙虎榜回看(自然日)· 股性回看(自然日 ≈ 一年)
LHB_LOOKBACK_DAYS = 365
CHARACTER_LOOKBACK_DAYS = 365
#: 前几名买方席位
TOP_BUY_SEATS = 5
#: 监管距离:近几个交易日的异动
ALERT_LOOKBACK_TD = 10

Cell = dict[str, Any]


def _cell(
    key: str,
    v: Any,
    *,
    source: str,
    data_date: Any,
    missing: str | None = None,
    note: str | None = None,
) -> Cell:
    return {
        "v": v,
        "unit": KEY_UNITS[key],
        "source": source,
        "data_date": data_date,
        "missing": None if v is not None else (missing or "not_collected"),
        "note": note,
    }


def _f(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def seat_kind(exalter: str, hm_orgs: Mapping[str, str]) -> str:
    """席位性质(纯函数):机构专用 · 沪深股通 · 游资派系(hot_money_detail 的 hm_orgs 里认得出)· 其余营业部."""
    e = str(exalter or "")
    if e.startswith("机构专用"):
        return "institution"
    if "股通专用" in e:
        return "northbound"
    for org, hm in hm_orgs.items():
        if org and (org in e or e in org):
            return f"hot_money:{hm}"
    return "branch"


# ── ① 龙虎榜 ────────────────────────────────────────────────────────


def lhb_cell(conn: Any, code: str, d: date) -> Cell:
    src = "lhb_list ∪ lhb_inst ∪ hot_money_detail ∪ trader_stats_weekly"
    r = conn.execute(
        "SELECT max(trade_date) AS d, count(DISTINCT trade_date) AS n FROM lhb_list WHERE code = %s "
        "AND trade_date <= %s AND trade_date > %s",
        (code, d, d - timedelta(days=LHB_LOOKBACK_DAYS)),
    ).fetchone()
    last = r["d"] if r else None
    if last is None:
        return _cell(
            "stock.lhb",
            None,
            source=src,
            data_date=d,
            missing="no_event",
            note=f"近 {LHB_LOOKBACK_DAYS} 天无上榜",
        )
    amt = conn.execute(
        "SELECT max(amount) AS a FROM lhb_list WHERE code = %s AND trade_date = %s", (code, last)
    ).fetchone()["a"]
    seats = conn.execute(
        "SELECT DISTINCT ON (exalter, side) exalter, side, buy, sell, net_buy FROM lhb_inst "
        "WHERE code = %s AND trade_date = %s ORDER BY exalter, side, buy DESC NULLS LAST",
        (code, last),
    ).fetchall()
    hm = conn.execute(
        "SELECT hm_name, hm_orgs FROM hot_money_detail WHERE code = %s AND trade_date = %s",
        (code, last),
    ).fetchall()
    orgs: dict[str, str] = {}
    for h in hm:
        for org in str(h["hm_orgs"] or "").replace(",", ";").replace(",", ";").split(";"):
            if org.strip():
                orgs[org.strip()] = str(h["hm_name"])
    buys = sorted(
        (s for s in seats if s["side"] == "buy" and _f(s["buy"])), key=lambda s: -float(s["buy"])
    )
    top = buys[:TOP_BUY_SEATS]
    names = sorted(
        {
            k.split(":", 1)[1]
            for s in top
            if (k := seat_kind(s["exalter"], orgs)).startswith("hot_money:")
        }
    )
    stats = {
        str(x["hm_name"]): x
        for x in conn.execute(
            "SELECT DISTINCT ON (hm_name) hm_name, week_start, appearances, t1_premium, t3_premium, one_day_ratio "
            "FROM trader_stats_weekly WHERE hm_name = ANY(%s) AND week_start <= %s ORDER BY hm_name, week_start DESC",
            (names, last),
        ).fetchall()
    }
    out_seats = []
    for s in top:
        k = seat_kind(s["exalter"], orgs)
        row: dict[str, Any] = {
            "seat": s["exalter"],
            "kind": k,
            "buy_yi": round(float(s["buy"]) / 1e8, 4),
        }
        if k.startswith("hot_money:"):
            st = stats.get(k.split(":", 1)[1])
            row["history"] = (
                {
                    "week_start": st["week_start"].isoformat(),
                    "appearances": st["appearances"],
                    "t1_premium_pct": _f(st["t1_premium"]),
                    "t3_premium_pct": _f(st["t3_premium"]),
                    "one_day_ratio": _f(st["one_day_ratio"]),
                }
                if st
                else "缺(trader_stats_weekly 没有这个派系的画像)"
            )
        elif k == "institution":
            row["history"] = "机构专用席位没有逐席画像(不当否定)"
        else:
            row["history"] = "营业部 / 股通席位没有派系画像"
        out_seats.append(row)
    top_sum = sum(float(s["buy"]) for s in top)
    a = _f(amt)
    return _cell(
        "stock.lhb",
        {
            "last_date": last.isoformat(),
            "n_days_365": int(r["n"]),
            "top_buy_seats": out_seats,
            "top5_buy_yi": round(top_sum / 1e8, 4),
            "top5_buy_share_of_amount_pct": round(top_sum / a * 100, 2) if a else None,
            "kinds": sorted({x["kind"].split(":", 1)[0] for x in out_seats}),
        },
        source=src,
        data_date=last,
        note=None if seats else "上榜了但席位明细这天 0 行(lhb_inst 没采到)",
    )


# ── ③ 股性 ──────────────────────────────────────────────────────────


def character_from_rows(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """涨停池行(含次日开收)→ 股性读数(纯函数 · 没涨停过 ⇒ n=0 照印 · 不是缺)."""
    ups = [r for r in rows if r.get("limit_status") == "U"]
    zs = [r for r in rows if r.get("limit_status") == "Z"]
    reseal = [r for r in ups if (r.get("open_times") or 0) >= 1]
    o_prem = [
        (float(r["next_open"]) / float(r["close"]) - 1) * 100
        for r in ups
        if _f(r.get("next_open")) and _f(r.get("close"))
    ]
    c_prem = [
        (float(r["next_close"]) / float(r["close"]) - 1) * 100
        for r in ups
        if _f(r.get("next_close")) and _f(r.get("close"))
    ]
    touched = len(reseal) + len(zs)
    return {
        "n_limit_up": len(ups),
        "max_boards": max((int(r.get("limit_times") or 1) for r in ups), default=0),
        "reseal_rate": round(len(reseal) / touched, 4) if touched else None,
        "n_touched_open": touched,
        "next_open_premium_median_pct": round(statistics.median(o_prem), 2) if o_prem else None,
        "next_close_premium_median_pct": round(statistics.median(c_prem), 2) if c_prem else None,
        "n_next": len(c_prem),
    }


def character_cell(conn: Any, code: str, d: date) -> Cell:
    rows = conn.execute(
        """
        SELECT z.trade_date, z.limit_status, z.open_times, z.limit_times, q.close, n.open AS next_open, n.close AS next_close
        FROM limit_list_daily z
        LEFT JOIN daily_quotes q ON q.code = z.code AND q.trade_date = z.trade_date
        LEFT JOIN LATERAL (
            SELECT open, close FROM daily_quotes x WHERE x.code = z.code AND x.trade_date > z.trade_date
              AND x.trade_date <= %s ORDER BY x.trade_date LIMIT 1
        ) n ON true
        WHERE z.code = %s AND z.trade_date <= %s AND z.trade_date > %s
        """,
        (d, code, d, d - timedelta(days=CHARACTER_LOOKBACK_DAYS)),
    ).fetchall()
    any_pool = conn.execute(
        "SELECT 1 FROM limit_list_daily WHERE trade_date BETWEEN %s AND %s LIMIT 1",
        (d - timedelta(days=CHARACTER_LOOKBACK_DAYS), d),
    ).fetchone()
    if not any_pool:
        return _cell(
            "stock.limit_character",
            None,
            source="limit_list_daily",
            data_date=d,
            note="涨停池这一年 0 行(没采到 ≠ 没涨停过)",
        )
    ch = character_from_rows([dict(r) for r in rows])
    return _cell(
        "stock.limit_character",
        ch,
        source="limit_list_daily ⋈ daily_quotes(次日开收)",
        data_date=d,
        note=f"近一年 · 涨停 {ch['n_limit_up']} 次 · 次日溢价 n={ch['n_next']}"
        + (" · n 小" if ch["n_next"] < 10 else ""),
    )


# ── ④ 封单 · 开板次数 ──────────────────────────────────────────────


def seal_cells_night(conn: Any, code: str, d: date) -> dict[str, Cell]:
    r = conn.execute(
        "SELECT limit_status, fd_amount, amount, open_times FROM limit_list_daily WHERE code = %s AND trade_date = %s",
        (code, d),
    ).fetchone()
    pool = conn.execute(
        "SELECT 1 FROM limit_list_daily WHERE trade_date = %s LIMIT 1", (d,)
    ).fetchone()
    src = "limit_list_daily(收盘涨停池)"
    if not pool:
        miss = "收盘涨停池这天 0 行(没采到)"
        return {
            k: _cell(k, None, source=src, data_date=d, note=miss)
            for k in ("stock.seal_amount_yi", "stock.seal_to_amount", "stock.open_times")
        }
    if not r:
        note = "当天没摸过涨停(不在涨停 / 炸板 / 跌停池)"
        return {
            k: _cell(k, None, source=src, data_date=d, missing="not_applicable", note=note)
            for k in ("stock.seal_amount_yi", "stock.seal_to_amount", "stock.open_times")
        }
    out: dict[str, Cell] = {}
    sealed = r["limit_status"] == "U"
    fd, amt = _f(r["fd_amount"]), _f(r["amount"])
    na = f"收盘不是涨停封住(池里状态 {r['limit_status']})"
    out["stock.seal_amount_yi"] = (
        _cell(
            "stock.seal_amount_yi",
            round(fd / 1e8, 4) if fd is not None else None,
            source=src,
            data_date=d,
        )
        if sealed
        else _cell(
            "stock.seal_amount_yi", None, source=src, data_date=d, missing="not_applicable", note=na
        )
    )
    out["stock.seal_to_amount"] = (
        _cell(
            "stock.seal_to_amount",
            round(fd / amt * 100, 2) if fd is not None and amt else None,
            source=src,
            data_date=d,
        )
        if sealed
        else _cell(
            "stock.seal_to_amount", None, source=src, data_date=d, missing="not_applicable", note=na
        )
    )
    ot = r["open_times"]
    out["stock.open_times"] = _cell(
        "stock.open_times",
        int(ot) if ot is not None else None,
        source=src,
        data_date=d,
        note=None if ot is not None else "池里这一格空",
    )
    return out


def seal_cells_now(conn: Any, code: str, d: date, as_of: datetime) -> dict[str, Cell]:
    snap = conn.execute(
        "SELECT created_at, data_layer->'snapshot'->'codes'->%s AS c FROM intraday_analysis "
        "WHERE task_id = 'intraday_limit_watch' AND date = %s AND created_at <= %s ORDER BY created_at DESC LIMIT 1",
        (code, d, as_of),
    ).fetchone()
    src = "intraday_analysis(intraday_limit_watch).snapshot ⋈ daily_basic_daily.circ_mv_yi ⋈ market_snapshot_5min"
    keys = ("stock.seal_amount_yi", "stock.seal_to_amount", "stock.open_times")
    if not snap:
        return {
            k: _cell(k, None, source=src, data_date=d, note="今天还没有涨停池快照") for k in keys
        }
    c = snap["c"]
    if not c:
        return {
            k: _cell(
                k,
                None,
                source=src,
                data_date=d,
                missing="not_applicable",
                note="此刻不在涨停 / 炸板池",
            )
            for k in keys
        }
    out: dict[str, Cell] = {}
    ot = c.get("open_times")
    out["stock.open_times"] = _cell(
        "stock.open_times", int(ot) if ot is not None else None, source=src, data_date=d
    )
    if c.get("st") != "U":
        na = f"此刻没封住(池里状态 {c.get('st')})"
        out["stock.seal_amount_yi"] = _cell(
            "stock.seal_amount_yi", None, source=src, data_date=d, missing="not_applicable", note=na
        )
        out["stock.seal_to_amount"] = _cell(
            "stock.seal_to_amount", None, source=src, data_date=d, missing="not_applicable", note=na
        )
        return out
    ratio = _f(c.get("seal_ratio"))
    mv = conn.execute(
        "SELECT circ_mv_yi FROM daily_basic_daily WHERE code = %s AND trade_date < %s ORDER BY trade_date DESC LIMIT 1",
        (code, d),
    ).fetchone()
    mv_yi = _f(mv["circ_mv_yi"]) if mv else None
    seal_yi = round(ratio * mv_yi, 4) if ratio is not None and mv_yi else None
    out["stock.seal_amount_yi"] = _cell(
        "stock.seal_amount_yi",
        seal_yi,
        source=src,
        data_date=d,
        note="封单额 ≈ 快照封单比(÷ 流通市值)× 昨日流通市值"
        if seal_yi is not None
        else "封单比或昨日流通市值缺",
    )
    amt = conn.execute(
        "SELECT amount FROM market_snapshot_5min WHERE code = %s AND trade_date = %s AND tick_ts <= %s "
        "ORDER BY tick_ts DESC LIMIT 1",
        (code, d, as_of),
    ).fetchone()
    a = _f(amt["amount"]) if amt else None
    out["stock.seal_to_amount"] = _cell(
        "stock.seal_to_amount",
        round(seal_yi * 1e8 / a * 100, 2) if seal_yi is not None and a else None,
        source=src,
        data_date=d,
        note=None if a else "此刻成交额缺(逐票快照没这只)",
    )
    return out


# ── ② 监管距离 · ⑤ 控线证据 ────────────────────────────────────────


# rule:book.event
def reg_cells(conn: Any, code: str, d: date) -> dict[str, Cell]:
    from src.fetch import reg_line as rl

    out: dict[str, Cell] = {}
    src_ev = "reg_line_evidence"
    ev = rl.evidence(conn, d, code)
    if ev and ev["trade_date"] < d - timedelta(days=7):
        ev = None  # 太旧的单不当现在的
    lines: dict[str, Any] | None = None
    alignment = None
    basis = None
    if ev:
        lines, alignment, basis = (
            ev["lines"],
            ev["alignment"],
            f"{ev['trade_date']} {ev['edition']} 版证据单",
        )
    else:
        bk = rl.board_of(code)
        if bk is None:
            na = "北交所 / B 股 / 代码不认:监管线口径不适用"
            out["stock.reg_distance"] = _cell(
                "stock.reg_distance",
                None,
                source="reg_line",
                data_date=d,
                missing="not_applicable",
                note=na,
            )
            return out
        try:
            with conn.transaction():
                world = rl.load_world(conn, d, [code])
            e2 = rl.evaluate_stock(code, world, force=True)
        except Exception as e:  # noqa: BLE001
            e2 = {"missing": f"{type(e).__name__}: {e!s:.80}"}
        if not e2 or e2.get("missing"):
            out["stock.reg_distance"] = _cell(
                "stock.reg_distance",
                None,
                source="reg_line(现算)",
                data_date=d,
                missing="unknown",
                note=f"判不了 · {(e2 or {}).get('missing') or '日线不够 4 天'}",
            )
            return out
        lines, alignment, basis = (
            e2["lines"],
            e2["alignment"],
            "现算(这只票不在证据单里 · 没有一条线到 85%)",
        )
    alerts = conn.execute(
        "SELECT kind, count(*) AS n, max(period_end) AS pe FROM exchange_alert_daily WHERE code = %s AND trade_date <= %s "
        "AND trade_date >= (SELECT min(trade_date) FROM (SELECT trade_date FROM trade_calendar WHERE trade_date <= %s "
        "AND is_trading_day ORDER BY trade_date DESC LIMIT %s) z) GROUP BY kind",
        (code, d, d, ALERT_LOOKBACK_TD),
    ).fetchall()
    al = {str(a["kind"]): a for a in alerts}
    dist = {
        k: {
            "cur": ln.get("cur"),
            "line": ln.get("line"),
            "gap_pp": round(float(ln["line"]) - float(ln["cur"]), 2)
            if ln.get("cur") is not None and k != "cnt10"
            else None,
            "left": int(ln["line"]) - int(ln["cur"])
            if k == "cnt10" and ln.get("cur") is not None
            else None,
            "cap_today": ln.get("cap_today"),
        }
        for k, ln in (lines or {}).items()
    }
    out["stock.reg_distance"] = _cell(
        "stock.reg_distance",
        {
            "lines": dist,
            "shock_10td": int(al["shock"]["n"]) if "shock" in al else 0,
            "high_shock_10td": int(al["high_shock"]["n"]) if "high_shock" in al else 0,
            "under_watch": bool("alert" in al and al["alert"]["pe"] and al["alert"]["pe"] >= d),
            "alignment": alignment,
            "basis": basis,
        },
        source=f"{src_ev} ∪ exchange_alert_daily",
        data_date=d,
        note=("口径近似(这一板的分类指数没对准交易所公布值)" if alignment == "approx" else None),
    )
    if not ev:
        return out
    fp = ev["fingerprints"] or {}
    bind = fp.get("bind_line")
    bl = (ev["lines"] or {}).get(bind) or {}
    cal = bl.get("calendar") or []
    src = f"reg_line_evidence({ev['trade_date']} · {ev['edition']})"
    dd = ev["trade_date"]
    vals = {
        "stock.reg_alignment": ev["alignment"],
        "stock.reg_bind_line": bind,
        "stock.reg_bind_cur_pct": bl.get("cur"),
        "stock.reg_bind_ratio": bl.get("ratio"),
        "stock.reg_cap_today": bl.get("cap_today"),
        "stock.reg_cap_tomorrow": bl.get("cap_tomorrow"),
        "stock.reg_room_next_pct": cal[0].get("room_pct") if cal else None,
        "stock.reg_stick_days": (fp.get("stick") or {}).get("days"),
        "stock.reg_stick_range": (fp.get("stick") or {}).get("range"),
        "stock.reg_touch_reject_days": (fp.get("touch_reject") or {}).get("days"),
        "stock.reg_yield_days": (fp.get("yield_on_index_down") or {}).get("days"),
        "stock.reg_lines_managed": (fp.get("lines_managed") or {}).get("n"),
    }
    for k, v in vals.items():
        out[k] = _cell(
            k,
            v,
            source=src,
            data_date=dd,
            missing="unknown",
            note="近似 · 不作买入依据" if ev["alignment"] == "approx" else None,
        )
    out["stock.reg_evidence"] = _cell(
        "stock.reg_evidence",
        {
            "trade_date": dd.isoformat(),
            "edition": ev["edition"],
            "alignment": ev["alignment"],
            "near_lines": list(ev["near_lines"] or []),
            "bind_line": bind,
            "lines": ev["lines"],
            "fingerprints": fp,
            "who": ev["who"],
            "risks": [
                "越线后交易所重点监控 · 可能停牌核查(停牌期间出不来)",
                "贴线位置是最拥挤的位置",
                "九阳 11-18 摸线当天天地板 −10%(指纹出处)",
                "T+1:当天买的当天卖不了",
            ],
        },
        source=src,
        data_date=dd,
        note="近似 · 不作买入依据 · 只当线索" if ev["alignment"] == "approx" else None,
    )
    return out


# ── 补做 ① 持仓的长窗事件日历(主稿 §6 L410「5 日窗;持有期更长时不够」)────

#: 持仓事件日历往后看几个交易日:解禁表排到 2030 · 分红除权表排到下一批除权日 · 财报预约披露日只在交易所公布后才有
#: ⇒ 取 60 个交易日(约一个季度 · 覆盖下一期财报窗)· 更远的解禁在票卡上不念(研究层另读 `share_float_unlock`)
HOLD_EVENT_TD = 60
#: 股东大会:库里没有会期表 ⇒ 读近 30 天公告标题里的「股东大会 … 通知」(会期在正文 · 只列公告日)
AGM_NOTICE_LOOKBACK_DAYS = 30


def is_holding(conn: Any, code: str, as_of: datetime) -> bool:
    r = conn.execute(
        "SELECT 1 FROM holdings WHERE code = %s AND COALESCE(direction, 'long') = 'long' AND first_added_at <= %s "
        "AND (closed_at IS NULL OR closed_at > %s) LIMIT 1",
        (code, as_of, as_of),
    ).fetchone()
    return r is not None


def events_hold_cell(conn: Any, code: str, d: date, as_of: datetime) -> Cell:
    """持仓那只票未来 HOLD_EVENT_TD 个交易日会碰到的解禁 · 财报预约披露 · 分红除权 · 股东大会通知(非持仓 ⇒ 不适用)."""
    src = "share_float_unlock ∪ disclosure_date ∪ dividend_events ∪ company_announcement(股东大会通知)"
    if not is_holding(conn, code, as_of):
        return _cell(
            "stock.events_hold",
            None,
            source=src,
            data_date=d,
            missing="not_applicable",
            note="非持仓 · 长窗只给持仓算(其余票看 stock.events_5td)",
        )
    cal = conn.execute(
        "SELECT trade_date FROM trade_calendar WHERE trade_date > %s AND is_trading_day ORDER BY trade_date LIMIT %s",
        (d, HOLD_EVENT_TD),
    ).fetchall()
    if not cal:
        return _cell(
            "stock.events_hold", None, source=src, data_date=d, note="交易日历里没有之后的交易日"
        )
    hi = cal[-1]["trade_date"]
    items: list[dict[str, Any]] = []
    for r in conn.execute(
        "SELECT float_date, sum(float_share) AS sh, max(float_ratio) AS ratio, count(*) AS n FROM share_float_unlock "
        "WHERE code = %s AND float_date > %s AND float_date <= %s AND (ann_date IS NULL OR ann_date <= %s) "
        "GROUP BY float_date ORDER BY float_date",
        (code, d, hi, d),
    ).fetchall():
        items.append(
            {
                "kind": "unlock",
                "date": r["float_date"].isoformat(),
                "shares": _f(r["sh"]),
                "ratio": _f(r["ratio"]),
                "holders": int(r["n"]),
            }
        )
    for r in conn.execute(
        "SELECT DISTINCT pre_date, end_date FROM disclosure_date WHERE code = %s AND pre_date > %s AND pre_date <= %s",
        (code, d, hi),
    ).fetchall():
        items.append(
            {
                "kind": "earnings_date",
                "date": r["pre_date"].isoformat(),
                "period": str(r["end_date"]),
            }
        )
    for r in conn.execute(
        "SELECT ex_date, cash_div, stk_div, div_proc FROM dividend_events WHERE code = %s AND ex_date > %s AND ex_date <= %s",
        (code, d.strftime("%Y%m%d"), hi.strftime("%Y%m%d")),
    ).fetchall():
        ex = str(r["ex_date"])
        items.append(
            {
                "kind": "ex_dividend",
                "date": f"{ex[:4]}-{ex[4:6]}-{ex[6:8]}",
                "cash_div": _f(r["cash_div"]),
                "stk_div": _f(r["stk_div"]),
                "proc": r["div_proc"],
            }
        )
    for r in conn.execute(
        "SELECT ann_date, title FROM company_announcement WHERE code = %s AND ann_date BETWEEN %s AND %s "
        "AND position('股东大会' in title) > 0 AND position('通知' in title) > 0 ORDER BY ann_date DESC LIMIT 3",
        (code, d - timedelta(days=AGM_NOTICE_LOOKBACK_DAYS), d),
    ).fetchall():
        items.append(
            {
                "kind": "agm_notice",
                "date": None,
                "announced": r["ann_date"].isoformat(),
                "title": str(r["title"])[:60],
            }
        )
    items.sort(key=lambda x: x.get("date") or "9999")
    return _cell(
        "stock.events_hold",
        {
            "window": [cal[0]["trade_date"].isoformat(), hi.isoformat()],
            "window_td": HOLD_EVENT_TD,
            "items": items,
        },
        source=src,
        data_date=d,
        note=None
        if items
        else "窗口里没有点名这只票的已知事件(没有 ≠ 没事 · 财报预约披露日交易所公布后才进表 · 股东大会会期在公告正文)",
    )


# ── 补做 ② 资金身份 / 画像:昨收口径 + 盘中更新版(柱 8 L174)──────────────

#: 票卡上画像类格(夜里算 · 盘中不更新)· 盘中有更新版的几格指向 `stock.identity_intraday`
PROFILE_KEYS: tuple[str, ...] = (
    "stock.chips",
    "stock.holder_num",
    "stock.margin_balance",
    "stock.fund_z",
    "stock.direction_context",
    "stock.rr_geometry",
    "stock.identity_profile",
)
PROFILE_HAS_INTRADAY: frozenset[str] = frozenset(
    {"stock.chips", "stock.fund_z", "stock.identity_profile"}
)
_IDENTITY_TEXT_COLS = frozenset(
    {"buyer_20d", "seller_20d", "identity_net_yuan", "distribute_sig", "accumulate_sig"}
)


def mark_profile_basis(cells: dict[str, dict[str, Any]], *, now: bool) -> None:
    """给画像类格补口径(就地改 · 只补 basis 为空的 · 纯函数):夜版 = 收盘后口径;盘中版 = 昨收口径 · 盘中不更新(有盘中版的写指向)."""
    for k in PROFILE_KEYS:
        c = cells.get(k)
        if not c or c.get("basis"):
            continue
        dd = c.get("data_date")
        if now:
            tail = " · 盘中更新版见 stock.identity_intraday" if k in PROFILE_HAS_INTRADAY else ""
            c["basis"] = f"昨收口径(数据日 {dd})· 盘中不更新{tail}"
        else:
            c["basis"] = f"收盘后口径(数据日 {dd})· 次日盘中读 = 昨收口径"


def identity_profile_cell(conn: Any, code: str, d: date, *, now: bool) -> Cell:
    """资金身份 / 画像(stock_game_state_daily 截至 d 最近一行 · 收盘后算的)."""
    r = conn.execute(
        "SELECT trade_date, buyer_20d, seller_20d, identity_net_yuan, passive_flow_20d_yuan, retail_absorb_score, "
        "quant_participation, strong_cost_mid, px_vs_strong_cost_pct, chip_cost_mid, px_vs_chip_cost_pct, "
        "distribute_sig, accumulate_sig FROM stock_game_state_daily WHERE code = %s AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT 1",
        (code, d),
    ).fetchone()
    src = "stock_game_state_daily"
    if not r:
        return _cell(
            "stock.identity_profile",
            None,
            source=src,
            data_date=d,
            note="画像宇宙外(这只票没有资金身份行)",
        )
    dd = r["trade_date"]
    v = {k: (r[k] if k in _IDENTITY_TEXT_COLS else _f(r[k])) for k in r if k != "trade_date"}
    c = _cell(
        "stock.identity_profile", {"data_date": dd.isoformat(), **v}, source=src, data_date=dd
    )
    c["basis"] = (
        f"昨收口径(数据日 {dd})· 盘中不更新 · 盘中更新版见 stock.identity_intraday"
        if now
        else f"收盘后口径(数据日 {dd})· 次日盘中读 = 昨收口径"
    )
    return c


def identity_intraday_cell(conn: Any, code: str, d: date, as_of: datetime) -> Cell:
    """盘中更新版:今天的大单净额(问财 dde 当日累计 · 亿元)· 买卖比 · 此刻价对强手成本 / 筹码成本(成本用昨收那份)."""
    src = "intraday_readings_5min ∪ market_snapshot_5min ∪ stock_game_state_daily(成本)"
    ir = conn.execute(
        "SELECT ts, big_net_day, buy_sell_ratio, price FROM intraday_readings_5min WHERE code = %s AND trade_date = %s "
        "AND ts <= %s ORDER BY ts DESC LIMIT 1",
        (code, d, as_of),
    ).fetchone()
    snap = conn.execute(
        "SELECT tick_ts, price FROM market_snapshot_5min WHERE code = %s AND trade_date = %s AND tick_ts <= %s "
        "AND price IS NOT NULL ORDER BY tick_ts DESC LIMIT 1",
        (code, d, as_of),
    ).fetchone()
    cost = conn.execute(
        "SELECT trade_date, strong_cost_mid, chip_cost_mid FROM stock_game_state_daily WHERE code = %s AND trade_date < %s "
        "ORDER BY trade_date DESC LIMIT 1",
        (code, d),
    ).fetchone()
    if not ir and not snap:
        return _cell(
            "stock.identity_intraday",
            None,
            source=src,
            data_date=d,
            note="今天这只票既不在读数三类票里也没有逐票快照",
        )
    px = _f((snap or {}).get("price")) or _f((ir or {}).get("price"))

    def _vs(cost_px: Any) -> float | None:
        c0 = _f(cost_px)
        return round((px / c0 - 1) * 100, 2) if px and c0 else None

    at = ir["ts"] if ir else snap["tick_ts"]
    v = {
        "as_of": at.isoformat(),
        "big_net_day_yi": _f((ir or {}).get("big_net_day")),
        "buy_sell_ratio": _f((ir or {}).get("buy_sell_ratio")),
        "price": px,
        "px_vs_strong_cost_pct": _vs((cost or {}).get("strong_cost_mid")),
        "px_vs_chip_cost_pct": _vs((cost or {}).get("chip_cost_mid")),
        "cost_data_date": cost["trade_date"].isoformat() if cost else None,
    }
    note = None if ir else "不在读数三类票里 ⇒ 大单净额 / 买卖比盘中没有(只有价对成本)"
    c = _cell("stock.identity_intraday", v, source=src, data_date=d, note=note)
    c["basis"] = "盘中口径(此刻那一拍)· 成本用昨收那份"
    return c


# ── 补做 ③ 竞价量能(柱 6 L162「封单与竞价量能」)──────────────────────


def auction_cells(conn: Any, code: str, day: date) -> dict[str, Cell]:
    """那一天 09:25 竞价:竞价成交额 · 竞价额 ÷ 昨日成交额 · 竞价涨幅(`auction_snapshot_daily` · 09:26 存档)."""
    src = "auction_snapshot_daily(09:25 竞价存档)"
    keys = ("stock.auction_amount_yi", "stock.auction_amt_ratio", "stock.auction_gap_pct")
    r = conn.execute(
        "SELECT auction_amount, amt_ratio, gap_pct FROM auction_snapshot_daily WHERE code = %s AND trade_date = %s",
        (code, day),
    ).fetchone()
    if not r:
        any_row = conn.execute(
            "SELECT 1 FROM auction_snapshot_daily WHERE trade_date = %s LIMIT 1", (day,)
        ).fetchone()
        note = "存档里没有这只(停牌 / 竞价没成交)" if any_row else "这天竞价存档没落(09:26 作业)"
        return {k: _cell(k, None, source=src, data_date=day, note=note) for k in keys}
    amt = _f(r["auction_amount"])
    return {
        "stock.auction_amount_yi": _cell(
            "stock.auction_amount_yi",
            round(amt / 1e8, 4) if amt is not None else None,
            source=src,
            data_date=day,
        ),
        "stock.auction_amt_ratio": _cell(
            "stock.auction_amt_ratio",
            _f(r["amt_ratio"]),
            source=src,
            data_date=day,
            note="竞价成交额 ÷ 昨日全天成交额",
        ),
        "stock.auction_gap_pct": _cell(
            "stock.auction_gap_pct", _f(r["gap_pct"]), source=src, data_date=day
        ),
    }


# ── 补做 ④ 最近一条催化的级别与新鲜度(主稿 §6 L405)────────────────────

#: 往回看几个自然日找催化
CATALYST_LOOKBACK_DAYS = 60
#: catalyst_facts 只认这几类、这两档(龙虎榜是成交事实不是催化 · 「弱」是标题命中的泛词)
CATALYST_FACT_KINDS: tuple[str, ...] = ("公告", "快讯", "研报", "政策")
CATALYST_FACT_STRENGTHS: tuple[str, ...] = ("强", "中")


def catalyst_level(source: str, kind: str, strength: str | None, polarity: str | None) -> str:
    """硬 / 软(纯函数):硬事实表的正面催化类(重组 · 重大合同 · 业绩预告 · 控制权转让)与公告「强」= 硬;其余 = 软."""
    if source == "hard_facts":
        return "hard" if polarity == "positive" else "soft"
    if kind == "公告" and strength == "强":
        return "hard"
    return "soft"


# rule:book.event
def catalyst_cells(conn: Any, code: str, d: date) -> dict[str, Cell]:
    from src.db.hard_facts import CATALYST_KINDS

    src = "hard_facts(正面催化类)∪ catalyst_facts(公告 / 快讯 / 研报 / 政策 · 强 / 中)"
    lo = d - timedelta(days=CATALYST_LOOKBACK_DAYS)
    hf = conn.execute(
        "SELECT event_date AS dt, fact_kind, polarity, title, id FROM hard_facts WHERE code = %s AND fact_kind = ANY(%s) "
        "AND event_date BETWEEN %s AND %s ORDER BY event_date DESC, id DESC LIMIT 1",
        (code, list(CATALYST_KINDS), lo, d),
    ).fetchone()
    cf = conn.execute(
        "SELECT trade_date AS dt, kind, strength, title, id FROM catalyst_facts WHERE code = %s AND kind = ANY(%s) "
        "AND strength = ANY(%s) AND trade_date BETWEEN %s AND %s ORDER BY trade_date DESC, "
        "(strength = '强') DESC, id DESC LIMIT 1",
        (code, list(CATALYST_FACT_KINDS), list(CATALYST_FACT_STRENGTHS), lo, d),
    ).fetchone()
    cands: list[dict[str, Any]] = []
    if hf:
        cands.append(
            {
                "date": hf["dt"],
                "source": "hard_facts",
                "kind": hf["fact_kind"],
                "strength": None,
                "polarity": hf["polarity"],
                "title": hf["title"],
                "ref": hf["id"],
            }
        )
    if cf:
        cands.append(
            {
                "date": cf["dt"],
                "source": "catalyst_facts",
                "kind": cf["kind"],
                "strength": cf["strength"],
                "polarity": None,
                "title": cf["title"],
                "ref": cf["id"],
            }
        )
    if not cands:
        miss = f"近 {CATALYST_LOOKBACK_DAYS} 天没有催化行"
        return {
            k: _cell(k, None, source=src, data_date=d, missing="no_event", note=miss)
            for k in ("stock.catalyst_latest", "stock.catalyst_td_ago")
        }
    best = max(cands, key=lambda x: (x["date"], x["source"] == "hard_facts"))
    td = conn.execute(
        "SELECT count(*) AS n FROM trade_calendar WHERE is_trading_day AND trade_date > %s AND trade_date <= %s",
        (best["date"], d),
    ).fetchone()["n"]
    lvl = catalyst_level(best["source"], str(best["kind"]), best["strength"], best["polarity"])
    note = "哨兵落对象表 catalyst_disposals(包 D)并入后,哨兵裁过的级别与新鲜度(首次 / 再确认)优先于这里的机器级别"
    v = {k: (x.isoformat() if hasattr(x, "isoformat") else x) for k, x in best.items()}
    return {
        "stock.catalyst_latest": _cell(
            "stock.catalyst_latest",
            {**v, "level": lvl, "td_ago": int(td)},
            source=src,
            data_date=d,
            note=note,
        ),
        "stock.catalyst_td_ago": _cell(
            "stock.catalyst_td_ago",
            int(td),
            source=src,
            data_date=d,
            note=f"{lvl} · {best['kind']}",
        ),
    }


# ── 入口(对象卡组卡函数调这两个)──────────────────────────────────


class _DictRows:
    """台账 #1406(全盘复盘 12-03 · 路 D · D-4):本模块按字典取行(`r["d"]`),而 MCP 读口用的是 `psycopg.connect` 直连的
    元组行连接 ⇒ 每张盘中票卡「四格」都报 `TypeError: tuple indices must be integers or slices, not str`。两端一样读(铁律 26):
    `execute` 一律走 `dict_row` 游标;事务 / 游标照透传。"""

    def __init__(self, conn: Any) -> None:
        self._c = conn

    def execute(self, sql: Any, params: Any = None) -> Any:
        cur = self._c.cursor(row_factory=dict_row)
        cur.execute(sql, params)
        return cur

    def transaction(self) -> Any:
        return self._c.transaction()

    def cursor(self, *a: Any, **k: Any) -> Any:
        return self._c.cursor(*a, **k)


def dict_conn(conn: Any) -> Any:
    """任一连接 ⇒ 按字典取行的那一层(已经是 ⇒ 原样)."""
    return conn if isinstance(conn, _DictRows) else _DictRows(conn)


def night_cells(
    conn: Any, codes: Sequence[str], d: date | None, as_of: datetime
) -> dict[str, dict[str, Cell]]:
    """夜版票卡的新格(数据日 d · 每段读失败只缺那几格 · 写说明)· 元组行 / 字典行两种连接都收(#1406)."""
    conn = dict_conn(conn)
    out: dict[str, dict[str, Cell]] = {}
    if d is None:
        return out
    for c in codes:
        cells: dict[str, Cell] = {}
        for name, fn in (
            ("龙虎榜", lambda c=c: {"stock.lhb": lhb_cell(conn, c, d)}),
            ("股性", lambda c=c: {"stock.limit_character": character_cell(conn, c, d)}),
            ("封单", lambda c=c: seal_cells_night(conn, c, d)),
            ("监管距离", lambda c=c: reg_cells(conn, c, d)),
            (
                "持仓长窗事件",
                lambda c=c: {"stock.events_hold": events_hold_cell(conn, c, d, as_of)},
            ),
            (
                "资金身份",
                lambda c=c: {
                    "stock.identity_profile": identity_profile_cell(conn, c, d, now=False)
                },
            ),
            ("竞价量能", lambda c=c: auction_cells(conn, c, d)),
            ("催化", lambda c=c: catalyst_cells(conn, c, d)),
        ):
            try:
                with conn.transaction():
                    cells.update(fn())
            except Exception as e:  # noqa: BLE001 · 单格隔离
                logger.warning(f"票卡四格 · {c} {name} 失败 · {type(e).__name__}: {e!s:.120}")
        out[c] = cells
    return out


def now_cells(conn: Any, code: str, d: date, as_of: datetime) -> dict[str, Cell]:
    """盘中版票卡的新格:龙虎榜 / 股性 / 监管距离取截至昨天(盘中没有当天的榜)· 封单与开板次数取此刻 ·
    元组行 / 字典行两种连接都收(#1406)."""
    conn = dict_conn(conn)
    prev = conn.execute(
        "SELECT max(trade_date) AS d FROM trade_calendar WHERE trade_date < %s AND is_trading_day",
        (d,),
    ).fetchone()
    pd = prev["d"] if prev else None
    cells: dict[str, Cell] = {}
    parts: list[tuple[str, Any]] = [("封单", lambda: seal_cells_now(conn, code, d, as_of))]
    if pd:
        parts += [
            ("龙虎榜", lambda: {"stock.lhb": lhb_cell(conn, code, pd)}),
            ("股性", lambda: {"stock.limit_character": character_cell(conn, code, pd)}),
            ("监管距离", lambda: reg_cells(conn, code, d)),
            (
                "持仓长窗事件",
                lambda: {"stock.events_hold": events_hold_cell(conn, code, pd, as_of)},
            ),
            (
                "资金身份",
                lambda: {"stock.identity_profile": identity_profile_cell(conn, code, pd, now=True)},
            ),
            ("催化", lambda: catalyst_cells(conn, code, d)),
        ]
    parts += [
        (
            "资金身份盘中",
            lambda: {"stock.identity_intraday": identity_intraday_cell(conn, code, d, as_of)},
        ),
        ("竞价量能", lambda: auction_cells(conn, code, d)),
    ]
    for name, fn in parts:
        try:
            with conn.transaction():
                cells.update(fn())
        except Exception as e:  # noqa: BLE001
            logger.warning(f"票卡四格(盘中)· {code} {name} 失败 · {type(e).__name__}: {e!s:.120}")
    return cells


__all__ = [
    "KEY_UNITS",
    "PROFILE_KEYS",
    "auction_cells",
    "catalyst_cells",
    "catalyst_level",
    "events_hold_cell",
    "identity_intraday_cell",
    "identity_profile_cell",
    "mark_profile_basis",
    "character_cell",
    "character_from_rows",
    "lhb_cell",
    "night_cells",
    "now_cells",
    "reg_cells",
    "seal_cells_night",
    "seal_cells_now",
    "seat_kind",
]
