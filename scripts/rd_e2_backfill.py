"""派工单 E2-6 · 上线前历史补算(可重入 · 主会话上线那一步跑 · 0-LLM).

对 `--from`(默认 2026-11-24)起的已落库数据,按生产里每晚的先后逐个交易日重放一遍:

1. 滚动门槛热身:每个键往前多取一段(亏钱闸 60 个交易日 · 恐慌格 250 个 · 其余 20 个)跑 `rolling_thresholds.run_rolling_thresholds`
   (每晚只取那一天的样本 · 现值用当天之前的样本 —— 与 20:30 那一班同一个函数);
2. 每个交易日 d:机会账整天重建(`opportunity_ledger.build` · as_of = d 的 20:40)· 之前 REFILL_TD 天补收益格(`build_or_refill`);
3. 记分:尺子底账与三本账回看 REFILL_TD 天(三本账不拍持仓快照 · 持仓表只有现值)· 尺子记分卡 · 记分卡 ① ② ④ · 滚动并排 · 标签尺
   (as_of = d 的 23:59 ⇒ 只用那天之前到期的前向收益)。
4. 补 10 · 三件历史回放(只作背景读数)写到 `--out`(默认 docs/audits/redesign/evidence/e2-replays/):
   近 60 日「状态 → 次日哪类票为正」· 历史恐慌日收盘后各候选篮子 · 状态 × 打法 60 ~ 120 日分布。

新表为空的日子如实标「那天还没有这张表」(表不存在 / 当天 0 行 ⇒ 回执 `empty_tables` 列出)。同日重跑整天覆盖 ⇒ 可重入。

用法:`uv run python scripts/rd_e2_backfill.py [--from 2026-11-24] [--to 2026-11-26] [--skip-rolling] [--skip-replays] [--dry-run]`
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from psycopg.rows import dict_row  # noqa: E402

from src.core.time_utils import _CN_TZ, today_cn  # noqa: E402, PLC2701

#: 各键的热身(交易日)
WARM_TD: dict[str, int] = {"env.loss_gate.": 60, "panic_grid.": 250}
WARM_DEFAULT_TD = 20
#: 回放窗(交易日)
REPLAY_STATE_TD = 60
REPLAY_PLAYBOOK_TD = 120
#: 新表(为空的日子如实标)
NEW_TABLES: tuple[str, ...] = (
    "opportunity_ledger_daily",
    "book_ledger_daily",
    "ruler_event_daily",
    "scorecard_cells_daily",
    "ruling_judgement_daily",
    "rolling_threshold_daily",
    "line_member_tick",
    "line_state_ruling",
    "playbook_versions",
    "seesaw_pairs_daily",
)


def _at(d: date, hh: int, mm: int) -> datetime:
    return datetime.combine(d, time(hh, mm), tzinfo=_CN_TZ)


def trading_days(cur: Any, lo: date, hi: date) -> list[date]:
    cur.execute(
        "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date BETWEEN %s AND %s ORDER BY trade_date",
        (lo, hi),
    )
    return [r["trade_date"] for r in cur.fetchall()]


def back_td(cur: Any, d: date, n: int) -> date:
    cur.execute(
        "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date < %s ORDER BY trade_date DESC LIMIT %s",
        (d, n),
    )
    rs = [r["trade_date"] for r in cur.fetchall()]
    return rs[-1] if rs else d


def empty_tables(cur: Any, d: date) -> list[str]:
    """那天还没有这张表(表不存在 / 当天 0 行)."""
    out = []
    for t in NEW_TABLES:
        cur.execute("SELECT to_regclass(%s) AS r", (t,))
        if (cur.fetchone() or {}).get("r") is None:
            out.append(f"{t}(表不存在)")
            continue
        col = {
            "scorecard_cells_daily": "calc_date",
            "rolling_threshold_daily": "calc_date",
            "playbook_versions": "plan_date",
            "ruling_judgement_daily": "trade_date",
        }.get(t, "trade_date")
        cur.execute(f"SELECT EXISTS (SELECT 1 FROM {t} WHERE {col} = %s) AS x", (d,))  # noqa: S608 · 表名来自上面的常量
        if not (cur.fetchone() or {}).get("x"):
            out.append(t)
    return out


def warm_rolling(conn: Any, d_from: date, d_to: date) -> dict[str, Any]:
    from src.analytics import rolling_thresholds as rt

    with conn.cursor(row_factory=dict_row) as cur:
        starts = {
            k: back_td(
                cur,
                d_from,
                next((n for p, n in WARM_TD.items() if k.startswith(p)), WARM_DEFAULT_TD),
            )
            for k in rt.REGISTRY
        }
        days = trading_days(cur, min(starts.values()), d_to)
    out: dict[str, Any] = {"days": len(days), "errors": {}}
    for d in days:
        keys = [k for k, s in starts.items() if d >= s]
        r = rt.run_rolling_thresholds(conn, d, keys=keys)
        conn.commit()
        if r.get("errors"):
            out["errors"][d.isoformat()] = r["errors"]
    return out


def replay_day(conn: Any, d: date, *, refill_td: int) -> dict[str, Any]:
    from src.fetch import opportunity_ledger as ol
    from src.fetch import scorecards_job as sj
    from src.fetch.scorecards_cards import build_cards

    out: dict[str, Any] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        out["empty_tables"] = empty_tables(cur, d)
        back = [x for x in trading_days(cur, back_td(cur, d, refill_td), d) if x < d]
    steps: list[tuple[str, Any]] = [("ledger", lambda: ol.build(conn, d, _at(d, 20, 40)))]
    steps += [
        (f"refill:{x}", lambda x=x: ol.build_or_refill(conn, x, _at(d, 20, 40))) for x in back
    ]
    as_of = _at(d, 23, 59)
    for x in [*back, d]:
        steps.append((f"rulers:{x}", lambda x=x: sj.build_ruler_events(conn, x, as_of)))
        steps.append(
            (f"books:{x}", lambda x=x: sj.build_book_ledger(conn, x, as_of, snapshot=False))
        )
    steps.append(("scorecard", lambda: sj.build_ruler_scorecard(conn, d)))
    steps.append(("cards", lambda: build_cards(conn, d, as_of)))
    for name, fn in steps:
        try:
            out[name] = fn()
            conn.commit()
        except Exception as e:  # noqa: BLE001 · 一步失败如实记 · 别的照跑
            conn.rollback()
            out[name] = {"error": f"{type(e).__name__}: {e!s:.200}"}
    return out


# ── 补 10 · 三件历史回放(只作背景读数 · 不定规则)──────────────────────────────


def replay_state_next_day(cur: Any, d_to: date) -> list[dict[str, Any]]:
    """近 60 日逐日:当天的状态(前一晚 market_state_daily)→ 当天涨停池 / 当天涨 ≥5% 非涨停 / 全部 三类票次日收为正的占比."""
    days = trading_days(cur, back_td(cur, d_to, REPLAY_STATE_TD), d_to)
    out = []
    for d, nd in zip(days, days[1:], strict=False):
        cur.execute(
            "SELECT machine_label, ruling->>'label' AS ruled FROM market_state_daily WHERE trade_date < %s ORDER BY trade_date DESC LIMIT 1",
            (d,),
        )
        st = cur.fetchone() or {}
        cur.execute(
            "SELECT a.code, (a.code IN (SELECT code FROM limit_list_daily WHERE trade_date = %s)) AS lu, "
            "a.close / NULLIF(p.close, 0) * COALESCE(a.adj_factor / NULLIF(p.adj_factor, 0), 1) - 1 AS r0, "
            "b.close / NULLIF(a.close, 0) * COALESCE(b.adj_factor / NULLIF(a.adj_factor, 0), 1) - 1 AS r1 "
            "FROM daily_quotes a JOIN daily_quotes b ON b.code = a.code AND b.trade_date = %s "
            "JOIN daily_quotes p ON p.code = a.code AND p.trade_date = (SELECT max(trade_date) FROM daily_quotes WHERE trade_date < %s) "
            "WHERE a.trade_date = %s",
            (d, nd, d, d),
        )
        rows = cur.fetchall()
        groups = {
            "limit_up_pool": [r for r in rows if r["lu"]],
            "up5_not_sealed": [
                r for r in rows if not r["lu"] and r["r0"] is not None and float(r["r0"]) >= 0.05
            ],
            "all": rows,
        }
        out.append(
            {
                "trade_date": str(d),
                "state": st.get("ruled") or st.get("machine_label"),
                **{
                    k: {
                        "n": len(g),
                        "up_share_c1": round(
                            sum(1 for r in g if r["r1"] is not None and float(r["r1"]) > 0)
                            / len(g),
                            4,
                        )
                        if g
                        else None,
                    }
                    for k, g in groups.items()
                },
            }
        )
    return out


def replay_panic_days(cur: Any) -> list[dict[str, Any]]:
    """历史恐慌日(中证 1000 跌 ≤ 门槛 ∧ IM 隐波日变 z ≥ 门槛 · 门槛用原写死值)收盘后各候选篮子次日收:三只宽基 · 当天涨停池 · 全市场."""
    from src.core.board_rules import BETA_REBOUND_ETFS
    from src.fetch.money_structure import PANIC_INDEX_DROP_PCT, PANIC_IV_CHG_Z_MIN

    cur.execute(
        "WITH k AS (SELECT trade_date, close / lag(close) OVER (ORDER BY trade_date) * 100 - 100 AS ret FROM benchmark_quotes WHERE code = '000852') "
        "SELECT k.trade_date, k.ret, z.iv_chg_z FROM k JOIN index_option_iv_daily z ON z.trade_date = k.trade_date AND z.variety = 'IM' "
        "WHERE k.ret <= %s AND z.iv_chg_z >= %s ORDER BY k.trade_date",
        (PANIC_INDEX_DROP_PCT, PANIC_IV_CHG_Z_MIN),
    )
    out = []
    for p in cur.fetchall():
        d = p["trade_date"]
        cur.execute(
            "SELECT min(trade_date) AS nd FROM trade_calendar WHERE is_trading_day AND trade_date > %s",
            (d,),
        )
        nd = (cur.fetchone() or {}).get("nd")
        if nd is None:
            continue
        baskets: dict[str, Any] = {}
        for name, sql, args in (
            (
                "broad_etf",
                "SELECT a.code, b.close / NULLIF(a.close, 0) - 1 AS r1 FROM etf_quote_daily a JOIN etf_quote_daily b ON b.code = a.code "
                "AND b.trade_date = %s WHERE a.trade_date = %s AND a.code = ANY(%s)",
                (nd, d, list(BETA_REBOUND_ETFS)),
            ),
            (
                "limit_up_pool",
                "SELECT a.code, b.close / NULLIF(a.close, 0) * COALESCE(b.adj_factor / NULLIF(a.adj_factor, 0), 1) - 1 AS r1 "
                "FROM daily_quotes a JOIN daily_quotes b ON b.code = a.code AND b.trade_date = %s WHERE a.trade_date = %s "
                "AND a.code IN (SELECT code FROM limit_list_daily WHERE trade_date = %s)",
                (nd, d, d),
            ),
            (
                "all",
                "SELECT a.code, b.close / NULLIF(a.close, 0) * COALESCE(b.adj_factor / NULLIF(a.adj_factor, 0), 1) - 1 AS r1 "
                "FROM daily_quotes a JOIN daily_quotes b ON b.code = a.code AND b.trade_date = %s WHERE a.trade_date = %s",
                (nd, d),
            ),
        ):
            try:
                cur.execute(sql, args)
                xs = [float(r["r1"]) for r in cur.fetchall() if r["r1"] is not None]
            except Exception as e:  # noqa: BLE001 · 某一篮子读不到如实记
                cur.connection.rollback()
                baskets[name] = {"error": type(e).__name__}
                continue
            xs.sort()
            baskets[name] = {
                "n": len(xs),
                "median": xs[len(xs) // 2] if xs else None,
                "up_share": round(sum(1 for x in xs if x > 0) / len(xs), 4) if xs else None,
            }
        out.append(
            {
                "trade_date": str(d),
                "ret_1000": float(p["ret"]),
                "iv_chg_z": float(p["iv_chg_z"]),
                "next": str(nd),
                **baskets,
            }
        )
    return out


def replay_state_playbook(cur: Any, d_to: date) -> list[dict[str, Any]]:
    """状态 × 打法(入场类别)近 120 日:每格笔数与次日收中位(买入侧成交 · 价 = 成交价 · 次日收 = 次日收盘 ÷ 成交价)."""
    lo = back_td(cur, d_to, REPLAY_PLAYBOOK_TD)
    cur.execute(
        "SELECT dd.trade_date, dd.code, dd.fill_price, dd.price_trace->>'entry_class' AS ec FROM desk_directives dd "
        "WHERE dd.trade_date BETWEEN %s AND %s AND dd.fill_status = 'filled' AND dd.action IN ('buy', 'add', 'add_50', 'add_100', 'conditional_buy')",
        (lo, d_to),
    )
    buys = cur.fetchall()
    cells: dict[tuple[str, str], list[float]] = {}
    for b in buys:
        cur.execute(
            "SELECT machine_label, ruling->>'label' AS ruled FROM market_state_daily WHERE trade_date < %s ORDER BY trade_date DESC LIMIT 1",
            (b["trade_date"],),
        )
        st = cur.fetchone() or {}
        cur.execute(
            "SELECT close FROM daily_quotes WHERE code = %s AND trade_date = (SELECT min(trade_date) FROM trade_calendar "
            "WHERE is_trading_day AND trade_date > %s)",
            (b["code"], b["trade_date"]),
        )
        c1 = (cur.fetchone() or {}).get("close")
        if c1 is None or not b["fill_price"]:
            continue
        key = (
            str(st.get("ruled") or st.get("machine_label") or "unclassified"),
            str(b["ec"] or "unknown"),
        )
        cells.setdefault(key, []).append(float(c1) / float(b["fill_price"]) - 1)
    return [
        {"state": s, "entry_class": e, "n": len(v), "c1_median": sorted(v)[len(v) // 2]}
        for (s, e), v in sorted(cells.items())
    ]


def main() -> int:
    from src.db.pool import db_session
    from src.fetch.scorecards_job import REFILL_TD

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="d_from", default="2026-11-24")
    ap.add_argument("--to", dest="d_to", default=None)
    ap.add_argument("--skip-rolling", action="store_true")
    ap.add_argument("--skip-replays", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="只列要重放的交易日与空表 · 不写")
    ap.add_argument("--out", default="docs/audits/redesign/evidence/e2-replays")
    a = ap.parse_args()
    d_from = date.fromisoformat(a.d_from)
    d_to = date.fromisoformat(a.d_to) if a.d_to else today_cn() - timedelta(days=0)
    receipt: dict[str, Any] = {"from": str(d_from), "to": str(d_to), "days": {}}
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            days = trading_days(cur, d_from, d_to)
            if a.dry_run:
                print(
                    json.dumps(
                        {str(d): empty_tables(cur, d) for d in days}, ensure_ascii=False, indent=1
                    )
                )
                return 0
        if not a.skip_rolling:
            receipt["rolling"] = warm_rolling(conn, d_from, d_to)
        for d in days:
            receipt["days"][str(d)] = replay_day(conn, d, refill_td=REFILL_TD)
            print(
                f"{d} · "
                + json.dumps(
                    {
                        k: v
                        for k, v in receipt["days"][str(d)].items()
                        if k in ("empty_tables", "cards")
                    },
                    ensure_ascii=False,
                    default=str,
                )[:400]
            )
        if not a.skip_replays:
            outdir = Path(a.out)
            outdir.mkdir(parents=True, exist_ok=True)
            with conn.cursor(row_factory=dict_row) as cur:
                for name, fn in (
                    ("state_next_day_60d", lambda: replay_state_next_day(cur, d_to)),
                    ("panic_day_baskets", lambda: replay_panic_days(cur)),
                    ("state_x_playbook_120d", lambda: replay_state_playbook(cur, d_to)),
                ):
                    data: Any
                    try:
                        data = fn()
                    except Exception as e:  # noqa: BLE001 · 一件回放失败如实记
                        conn.rollback()
                        data = {"error": f"{type(e).__name__}: {e!s:.200}"}
                    (outdir / f"{name}.json").write_text(
                        json.dumps(data, ensure_ascii=False, indent=1, default=str),
                        encoding="utf-8",
                        newline="\n",
                    )
                    receipt[f"replay:{name}"] = len(data) if isinstance(data, list) else data
    print(
        json.dumps(
            {k: v for k, v in receipt.items() if k != "days"},
            ensure_ascii=False,
            default=str,
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
