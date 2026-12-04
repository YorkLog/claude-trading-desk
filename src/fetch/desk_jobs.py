"""DEC-283 短线作战台的 0-LLM job(2026-10-11用户拍板)· 只算读数 / 推卡 / 记账 · 永不产判断、永不下单(红线 8).

| job | 时刻(北京) | 做什么 | 读方 |
|---|---|---|---|
| `desk_arrival_timeouts` | 交易日 09:15~15:10 每 15 秒 | 到价交执行官后 90 秒无裁定 ⇒ 直推原执行卡(卡头注明 · R9 兜底) |用户(飞书)· `desk_events`(唤醒) |
| `auction_panorama` | 交易日 09:25:40 | 竞价全景表:市场段(昨停竞价溢价 · 竞价跌停家数 · 亏钱闸)· 持仓与重点票「昨天收成什么 → 今天竞价」· 各线竞价强度(`line_tick_5min` 竞价行)· 竞价表 `auction_table`(W2b · DEC-338)· 恐慌仓补仓 `panic_topup`(昨天按恐慌格买了一半的宽基 · 包 B2) | 作战台(开盘例行)· `query_battle_plan` |
| `desk_wake_points` | 交易日 09:25 ~ 14:59 每分钟 :02 | 定时一页 `PAGE digest`(10:00 · 11:20 · 13:30 · 14:30)· 14:40 起恐慌格成立 ⇒ `panic_grid`(包 B2) | 作战台事件流 |
| `account_equity_eod` | 交易日 15:45(收盘行情 15:30 落库后) | 日终权益 = 现金 + Σ股数 × 收盘价 + 当日本金流 | 停手线(快核)· 18:20 日报 · 周会 |

⚠️ DEC-283 钦定(2026-10-11)· 重大变更需用户当场拍板
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import injected_clock, now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 超时扫描只在这段时间里跑(竞价窗起点 ~ 收盘后 10 分钟 · 尾盘 14:48 的待判要能在 14:50 前兜底推出)
TIMEOUT_SCAN_START = time(9, 15)
TIMEOUT_SCAN_END = time(15, 10)


# 🔴 ISSUE-1011E ④(2026-10-12):原为 `interval` 15 秒 ⇒ 全天 24 小时、周末也照触发(5,760 次 / 天),
#    窗外 / 非交易日虽然在函数里直接 return,调度器层每次仍记 4 行 INFO(APScheduler「Running / executed」+
#    registry 的 job_start / job_end 或 non-trading-day skip)⇒ 日志噪声。
#    改为秒级 cron:只在工作日 09:00~15:59 每 15 秒触发(1,680 次 / 天),窗口 09:15~15:10 的每一个 15 秒点照旧都跑;
#    窗外残余只剩 09:00~09:14 与 15:10~15:59 两段(cron 的时 / 分两个字段无法单写 09:15~15:10,函数内窗口判断保留),
#    节假日工作日由 `trading_day_only` 跳过。`misfire_grace_time` 用全局默认 300 秒(原 10 秒):
#    改成 cron 后它进入 `missed_fires` 点名面,10 秒宽限会让 15:45 后的一次正常重启也报「调度器空窗」;
#    `push_timeouts` 用的是执行时刻的现在时间、`coalesce` 只补一次 ⇒ 晚跑一次只会更早兜底,不会推旧卡。
@scheduled_job(
    trigger="cron",
    operation="desk_arrival_timeouts",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-15",
    minute="*",
    second="*/15",
    max_instances=1,
    coalesce=True,
)
def job_desk_arrival_timeouts(now: datetime | None = None) -> dict[str, Any]:
    """交易日 09:15~15:10 每 15 秒 · 到价先交执行官的待判行:90 秒无裁定 ⇒ 直推原执行卡(DEC-283 R9 · 按每次到价计时)."""
    n = now or now_cn()
    if not (TIMEOUT_SCAN_START <= n.time() <= TIMEOUT_SCAN_END):
        return {"skipped": "outside_window"}
    from src.core.arrival_router import push_timeouts

    return push_timeouts(n)


# ── 09:25 竞价全景 ────────────────────────────────────────────────────


def _pctile(x: float, xs: list[float]) -> float | None:
    if not xs:
        return None
    return round(sum(1 for v in xs if v <= x) / len(xs), 3)


#: 同类分位(昨日涨停票之间比)最少要几只同类才算 · 少于它 ⇒ 不出同类分位(判爆量退回全市场 · 卡上标明)
PEER_MIN_N = 10


def auction_rows(
    conn: Any,
    d: date,
    snap: dict[str, dict[str, Any]],
    codes: list[str],
    prev_limit_up_codes: set[str] | None = None,
) -> list[dict[str, Any]]:
    """持仓 ∪ 执行官点名 ∪ 恐慌腿逐票(调用方 `run_auction_panorama` 给码集):竞价涨幅 · 竞价额 / 昨日全天额 + 全市场横截面分位 + 本票历史分位(有 ≥20 个竞价存档日才算)
    + 🔴 同类分位(本票昨日涨停 ⇒ 只在今天全部「昨日涨停票」里排 · `#2026-10-12用户拍板`).

    为什么要同类分位:首板次日的票竞价额 / 昨日额天然高 —— 回放(2025-09-10~2026-10-09 · 可执行面昨日涨 ≥9.5% 的
    557 票日)93% 越过全市场前 10% 那条线(约 1.2%),而 2.3%~4.9% 那一档当日开盘→收盘均值 +1.33%(四档里第二好)
    ⇒ 拿全市场分位判「竞价爆量」对首板次日的票几乎恒真(10-12 300364 3.88% / 300821 4.68% 被判爆量放弃即此)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, amount::float8 AS amt FROM daily_quotes WHERE trade_date = "
            "(SELECT max(trade_date) FROM daily_quotes WHERE trade_date < %s)",
            (d,),
        )
        prev_amt = {str(r["code"]): float(r["amt"] or 0) for r in cur.fetchall()}
        cur.execute(
            "SELECT code, array_agg(amt_ratio::float8 ORDER BY trade_date) AS hist FROM auction_snapshot_daily "
            "WHERE code = ANY(%s) AND trade_date < %s AND trade_date >= %s::date - 400 "
            "AND amt_ratio IS NOT NULL GROUP BY code",
            (codes, d, d),
        )
        hist = {
            str(r["code"]): [float(x) for x in (r["hist"] or []) if x is not None]
            for r in cur.fetchall()
        }
    plu = prev_limit_up_codes or set()
    ratios: list[float] = []
    peer: list[float] = []
    for c, q in snap.items():
        a, pa = q.get("amount"), prev_amt.get(c)
        if a and pa:
            ratios.append(float(a) / pa)
            if c in plu:
                peer.append(float(a) / pa)
    ratios.sort()
    peer.sort()
    out = []
    for c in codes:
        q = snap.get(c) or {}
        a, pa = q.get("amount"), prev_amt.get(c)
        r = (float(a) / pa) if (a and pa) else None
        h = hist.get(c) or []
        _mkt = None if r is None else _pctile(r, ratios)
        _peer = (
            _pctile(r, peer) if (r is not None and c in plu and len(peer) >= PEER_MIN_N) else None
        )
        # 🔴 2026-10-14 夜(庭段 C `#939` ①):执行官 10-14 判「竞价爆量」读成了全市场分位(000530 / 301010
        #   都是 0.997),而 spec 写死口径是同类分位(实际 0.786 / 0.814 · 不算爆量)⇒ 机器直接给出「判爆量用的那一个」
        #   + 取的是哪一种,读方不再自己挑列(昨日涨停 ∧ 同类够 ⇒ peer;否则 market · 同类不足会写明)。
        #   回退顺序与执行官 spec `auction_miss` 行同一口径:同类 → 本票历史(≥20 个竞价存档日)→ 全市场(写明缺什么)。
        _own = None if (r is None or len(h) < 20) else _pctile(r, h)
        _burst: float | None
        if _peer is not None:
            _burst, _basis = _peer, "peer"
        elif _own is not None:
            _burst, _basis = (
                _own,
                "own" if c not in plu else f"own(同类仅 {len(peer)} 只 < {PEER_MIN_N})",
            )
        elif c in plu:
            _burst, _basis = (
                _mkt,
                f"market(同类仅 {len(peer)} 只 < {PEER_MIN_N} · 自身存档 {len(h)} 日 < 20 · {MARKET_FALLBACK_NOTE})",
            )
        else:
            _burst, _basis = _mkt, f"market(自身存档 {len(h)} 日 < 20 · {MARKET_FALLBACK_NOTE})"
        out.append(
            {
                "code": c,
                "auction_pct": q.get("change_pct"),
                "auction_price": q.get("price"),
                "auction_amount": a,
                "amount_ratio_vs_prev_day": None if r is None else round(r, 4),
                "ratio_pctile_market": _mkt,
                "ratio_pctile_own": _own,
                "own_hist_n": len(h),
                "prev_limit_up": c in plu,
                "ratio_pctile_peer": _peer,
                "peer_n": len(peer),
                "burst_pctile": _burst,
                "burst_pctile_basis": _basis,
            }
        )
    return out


#: 🔴 `pending_work #976` ③(2026-10-19):同类与自身都缺时退回全市场分位 —— 它不区分票自身的竞价量级(小盘天然低 · 大盘天然高),
#:   10-16 执行官拿 002812 的全市场分位 0.915 判 auction.miss 爆量,庭段 C 判疑似假阳性 ⇒ 值照给,口径句写明它不单独作爆量判据
MARKET_FALLBACK_NOTE = "⚠ 全市场口径偏松 · 不单独作爆量判据"


#: 定点事件(同一个游标 · `scripts/desk/desk_events.py` 读)· 答法按叫醒面名单 `line_pulse.answer_of`
#: 🪦 `panic_leg_due`(夜里恐慌腿到点)随恐慌腿改白天下退场(包 B2 · 派工单 B2-1.3)· 名字留给读旧日子的行
PANIC_EVENT = "panic_leg_due"
AUCTION_TABLE_EVENT = "auction_table"
#: 次日 09:25:40 · 昨天按恐慌格买了一半的宽基还持有 ⇒ 必答补不补(规则 `etf.beta_rebound` · 派工单 B2-5.3)
PANIC_TOPUP_EVENT = "panic_topup"
#: 14:40 起 · 恐慌格事实行成立 ⇒ 必答(写方 = 本模块 `desk_wake_points` · task_id='desk_wake' · 派工单 B2-5.2)
PANIC_GRID_EVENT = "panic_grid"
#: 🪦 恐慌仓到期叫醒 `panic_exit_due` 12-03 B-9 退役(改第 3 个交易日 14:30 的复核点 · 写函数 DEC-342 死件删)· 事件名、
#:   显示名、再叫说明收尾 A ⑥ 一并删(零读方 · 事件名留在 `line_pulse.RETIRED_EVENTS` 给读旧日子的行)
EVENT_LABEL: dict[str, str] = {
    AUCTION_TABLE_EVENT: "竞价表",
    PANIC_TOPUP_EVENT: "恐慌仓补仓",
    PANIC_GRID_EVENT: "恐慌格成立",
}
REARM_TEXT: dict[str, str] = {
    PANIC_TOPUP_EVENT: "09:30 仍未答再叫一次",
    PANIC_GRID_EVENT: "一天一次",
}

#: 竞价表里对象的类(规则 `auction.line_confirm_table`:簇 · 原因词线 · 板块都进竞价行 · 包 B1 迁移 0347)⇒ 簇 / 板块行标类,
#:   免得与它的成员线读成两条独立的线(原因词线不加标)
AUCTION_KIND_CN: dict[str, str] = {"reason": "", "cluster": "〔簇〕", "board": "〔板块〕"}
_SQL_PREV_CLOSES = """
SELECT code, trade_date, close::float8 AS close FROM (
  SELECT code, trade_date, close, row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
  FROM daily_quotes WHERE code = ANY(%s) AND trade_date < %s
) t WHERE rn <= 2 ORDER BY code, trade_date DESC
"""
_SQL_AUCTION_LINES = """
SELECT line_key, line_name, object_kind, n_members, auction_n_limit_up, auction_n_gap_ge5,
       auction_median_gap_pct::float8 AS auction_median_gap_pct, cell_missing, tick_ts
  FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'auction' AND tick_ts <= %s
 ORDER BY auction_n_limit_up DESC NULLS LAST, auction_n_gap_ge5 DESC NULLS LAST,
          auction_median_gap_pct DESC NULLS LAST, line_key
"""


def yesterday_state(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """每票最近两天收盘 → 昨天收成什么(纯函数):昨收 · 昨日涨幅(%)· 两天缺一 ⇒ 涨幅 None."""
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(str(r["code"]), []).append(r)
    out: dict[str, dict[str, Any]] = {}
    for c, rs in by.items():
        c1 = rs[0].get("close")
        c0 = rs[1].get("close") if len(rs) > 1 else None
        out[c] = {
            "prev_close": c1,
            "prev_pct": round((float(c1) / float(c0) - 1) * 100, 2) if c1 and c0 else None,
        }
    return out


def _persist_auction_snapshot(
    conn: Any, d: date, n: datetime, snap: dict[str, dict[str, Any]]
) -> str | None:
    """09:25:40 那一份全市场快照落 `market_snapshot_5min`(`tick_kind='auction'`)· 写方 = W2a 的 `persist_snapshot`.

    接缝(签名照 WO-W2a 第 1 组):`persist_snapshot(conn, rows, *, trade_date, tick_ts, tick_kind, source) -> int`,`rows` = 快照口原样
    (`ifind_realtime.market_snapshot()` 的 {code: 统一键行})· 模块还没合入 ⇒ 返缺位原因(全景照出 · 各线竞价强度那一段写缺)。"""
    try:
        from src.db.market_snapshot import (
            persist_snapshot,  # type: ignore[import-not-found,unused-ignore]
        )
    except ImportError:
        why = "market_snapshot.persist_snapshot 还没合入(W2a)⇒ 竞价快照没落库"
        logger.warning(f"auction_panorama · {why}")
        return why
    srcs = [str((q or {}).get("source") or "") for q in snap.values() if (q or {}).get("source")]
    source = max(set(srcs), key=srcs.count) if srcs else "ifind_realtime"
    persist_snapshot(
        conn,
        snap,
        trade_date=d,
        tick_ts=n.replace(second=0, microsecond=0),
        tick_kind="auction",
        source=source,
    )
    return None


# rule:auction.line_confirm_table(09:25:40 竞价那一拍的线表竞价行由这里触发构建)
def _build_auction_lines(conn: Any, d: date, n: datetime) -> str | None:
    """竞价行:调 W2a 的线事实构建(`line_facts.build_line_ticks(conn, trade_date, as_of)` · 含竞价行)· 没合入 ⇒ 缺位原因."""
    try:
        from src.fetch.line_facts import (
            build_line_ticks,  # type: ignore[import-not-found,unused-ignore]
        )
    except ImportError:
        why = "line_facts.build_line_ticks 还没合入(W2a)⇒ 各线竞价强度没出"
        logger.warning(f"auction_panorama · {why}")
        return why
    build_line_ticks(conn, d, n)
    return None


def run_auction_panorama(
    now: datetime | None = None, *, snap: dict[str, dict[str, Any]] | None = None
) -> dict[str, Any]:
    """09:25:40 竞价全景(见 `_run_auction_panorama`)· 失败照抛回作业(registry 软失败告警)."""
    # 🪦 包 B2(派工单 B2-1.3):原「全景失败 ⇒ 照样出夜里恐慌腿的到点事件」随 `panic_leg_due` 一起退场
    return _run_auction_panorama(now or now_cn(), snap=snap)


def _run_auction_panorama(
    n: datetime, *, snap: dict[str, dict[str, Any]] | None = None
) -> dict[str, Any]:
    """09:25:40 竞价全景(W2b · DEC-338):市场段 · 持仓与重点票「昨天收成什么 → 今天竞价」· 各线竞价强度(读 `line_tick_5min` 竞价行)·
    恐慌腿到点事件 · 竞价表事件。夜里的清单 / 梯队行不再出;09:26 线竞价确认表不再写(判法 `line_auction_confirm.judge` 留给竞价行用)。"""
    d = n.date()
    from src.db.env_gear_store import write_auction_summary
    from src.fetch.env_gear_live import auction_summary, prev_limit_up

    if snap is None:
        from src.fetch.ifind_realtime import market_snapshot

        snap = market_snapshot()
    notes: list[str] = []
    with db_session() as conn:
        hold = [
            str(r["code"])
            for r in conn.execute(
                "SELECT code FROM holdings WHERE account_id = 'main' AND closed_at IS NULL "
                "AND COALESCE(quantity_shares, 0) > 0"
            ).fetchall()
        ]
        named: list[str] = []
        try:
            with conn.transaction():
                named = [
                    str(r["code"])
                    for r in conn.execute(
                        "SELECT code FROM desk_watch_names WHERE trade_date = %s AND created_at <= %s ORDER BY code",
                        (d, n),
                    ).fetchall()
                ]
        except Exception as e:  # noqa: BLE001 · 点名表读不到 ⇒ 只少重点票这一段
            notes.append(f"重点票读不到({type(e).__name__})")
        # 包 B2(派工单 B2-5.3 · 规则 `etf.beta_rebound`):昨天按恐慌格买了一半、今天还持有的宽基 ⇒ 竞价读数 + `panic_topup`
        halves: list[dict[str, Any]] = []
        try:
            with conn.transaction():
                halves = panic_half_positions(conn, d)
        except Exception as e:  # noqa: BLE001 · 读不到只少恐慌仓这一段(全景照出 · 写明)
            notes.append(f"恐慌仓读不到({type(e).__name__}: {e!s:.80})")
        half_codes = [str(h["code"]) for h in halves]
        quote_snap = {**snap, **_extra_quotes(snap, half_codes, notes)}
        codes = sorted({*hold, *named, *half_codes})
        market = auction_summary(conn, d, snap)
        rows = auction_rows(conn, d, quote_snap, codes, set(prev_limit_up(conn, d)))
        by = {r["code"]: r for r in rows}
        prev = yesterday_state(
            [dict(r) for r in conn.execute(_SQL_PREV_CLOSES, (codes, d)).fetchall()]
            if codes
            else []
        )
        side = {c: {**(by.get(c) or {}), "yesterday": prev.get(c) or {}} for c in codes}
        write_auction_summary(conn, d, market, at=n)
        # 🔴 W2b:09:25:40 那一份快照落库(竞价行的原料)→ W2a 线事实出竞价行 → 本全景读竞价行(保存点隔离 · 失败只少这一段)
        steps: tuple[tuple[str, Any], ...] = (
            ("persist_snapshot", lambda: _persist_auction_snapshot(conn, d, n, snap)),
            ("build_line_ticks", lambda: _build_auction_lines(conn, d, n)),
        )
        for label, step in steps:
            try:
                with conn.transaction():
                    why = step()
                if why:
                    notes.append(why)
            except Exception as e:  # noqa: BLE001 · 失败只少这一段(竞价全景照出)
                notes.append(f"{label} 失败({type(e).__name__}: {e!s:.80})")
                logger.warning(f"auction_panorama · {label} 失败 · {type(e).__name__}: {e!s:.150}")
        lines_auction: list[dict[str, Any]] = []
        try:
            with conn.transaction():
                lines_auction = [
                    dict(r) for r in conn.execute(_SQL_AUCTION_LINES, (d, n)).fetchall()
                ]
        except Exception as e:  # noqa: BLE001
            notes.append(f"竞价行读不到({type(e).__name__})")
        conn.execute(
            "DELETE FROM intraday_analysis WHERE date = %s AND task_id = 'auction_panorama' AND category = 'summary'",
            (d,),
        )
        conn.execute(
            "INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer, "
            "analysis_layer, meta_layer, confidence, data_freshness, source_type) VALUES "
            "(%s, 'auction_panorama', 'summary', 'global', NULL, %s, %s, %s, %s, NULL, 'L1', 'local_fetch')",
            (
                d,
                # 🔴 2026-10-12 补缺用例抓到:`stock_codes` 是 jsonb,直接传 list ⇒ psycopg 适配成 PG 数组字面量
                json.dumps(codes, ensure_ascii=False),
                json.dumps(
                    {
                        "market": market,
                        "holdings": [side.get(c) for c in hold],
                        "focus": [side.get(c) for c in named if c not in hold],
                        "panic_half": [{**h, **(side.get(str(h["code"])) or {})} for h in halves],
                        "lines_auction": lines_auction,
                        "notes": notes,
                    },
                    ensure_ascii=False,
                    default=str,
                ),
                json.dumps(
                    {"snapshot_n": len(snap), "at": n.isoformat(timespec="seconds")},
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "dec": "DEC-283 S0 · DEC-338 W2b",
                        "semantics": "09:25 竞价全景 · 只印读数(竞价放量是警告不是确认 · 光大 OCVP)· 各线竞价强度只出三个数不出确认结论",
                    },
                    ensure_ascii=False,
                ),
            ),
        )
        events = _auction_events(conn, d, n, lines_auction, side, halves)
        conn.commit()
    return {
        "trade_date": str(d),
        "codes": len(codes),
        "snapshot_n": len(snap),
        "lines_auction": len(lines_auction),
        "panic_half": half_codes,
        "events": events,
        "notes": notes,
        **{
            k: market.get(k)
            for k in (
                "prev_limit_up_auction_premium_pct",
                "auction_limit_down_n",
                "ice_lock_active",
                "loss_gate_note",
            )
        },
    }


_SQL_PANORAMA_EVENTS = (
    "SELECT analysis_layer->>'event_type' AS et FROM intraday_analysis WHERE date = %s "
    "AND task_id = 'auction_panorama' AND category = 'anomaly'"
)


def _insert_panorama_event(
    conn: Any,
    d: date,
    n: datetime,
    ev: str,
    obj: dict[str, Any],
    summ: str,
    codes: list[str],
    data: dict[str, Any],
    *,
    task: str = "auction_panorama",
) -> int:
    """落一条定点事件行(竞价表 · 恐慌仓补仓 写方 = 竞价全景 · 恐慌格 写方 = `desk_wake`)· 答法按叫醒面名单 · 返行号."""
    from src.fetch.line_pulse import ANSWER_MUST, answer_of

    ans = answer_of(ev)
    row = conn.execute(
        "INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer, "
        "analysis_layer, meta_layer, confidence, data_freshness, source_type, created_at, written_at) VALUES "
        "(%s, %s, 'anomaly', 'global', NULL, %s, %s, %s, %s, NULL, 'L1', 'local_fetch', %s, "
        "COALESCE(%s::timestamptz, clock_timestamp())) RETURNING id",
        (
            d,
            task,
            json.dumps(codes),
            json.dumps(
                {**data, "at": n.isoformat(timespec="seconds")}, ensure_ascii=False, default=str
            ),
            json.dumps(
                {
                    "event_type": ev,
                    "state": ev,
                    "label": EVENT_LABEL.get(ev, ev),
                    "name": obj["name"],
                    "codes": codes,
                    "summary": summ,
                    "wake": {
                        "event": ev,
                        "object": obj,
                        "must_answer": ans == ANSWER_MUST,
                        "answer": ans,
                        "scope": [],
                        "rearm": REARM_TEXT.get(ev),
                    },
                    "semantics": "定点事件 · 只带读数 · 不是指令(DEC-338)",
                },
                ensure_ascii=False,
            ),
            json.dumps({"dec": "DEC-338 W2b · 包 B2"}),
            n,
            injected_clock(n),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
        ),
    ).fetchone()
    return int((row or {}).get("id") or 0)


# rule:auction.line_confirm_table(事件 auction_table · 开盘例行必读 · 不算叫醒)
def _auction_events(
    conn: Any,
    d: date,
    n: datetime,
    lines_auction: list[dict[str, Any]],
    side: dict[str, dict[str, Any]],
    halves: list[dict[str, Any]],
) -> list[str]:
    """竞价表(必读)与恐慌仓补仓(必答 · 昨天按恐慌格买了一半的宽基还持有才出)两条定点事件 · 同一天各一条(重跑不重复)."""
    have = {str(r["et"]) for r in conn.execute(_SQL_PANORAMA_EVENTS, (d,)).fetchall()}
    out: list[str] = []
    top = lines_auction[:8]
    if AUCTION_TABLE_EVENT not in have:
        _insert_panorama_event(
            conn,
            d,
            n,
            AUCTION_TABLE_EVENT,
            {"kind": "auction", "key": f"auction#{d:%Y%m%d}", "name": "各线竞价强度"},
            "各线竞价强度:"
            + (
                " ∣ ".join(
                    f"{AUCTION_KIND_CN.get(str(x.get('object_kind') or 'reason'), '')}{x.get('line_name') or x['line_key']}"
                    f" 竞价涨停 {_n(x.get('auction_n_limit_up'))}"
                    f" · 高开≥5% {_n(x.get('auction_n_gap_ge5'))} · 中位 {_n(x.get('auction_median_gap_pct'))}%"
                    for x in top
                )
                or "竞价行还没出(线事实构建没跑 / 没合入)"
            ),
            [],
            {"lines_auction": top},
        )
        out.append(AUCTION_TABLE_EVENT)
    # 🪦 包 B2:夜里恐慌腿的到点事件(`panic_leg_due`)不再出 —— `panic_legs` 写口已停收(包 C)、恐慌腿改白天尾盘下
    if halves and PANIC_TOPUP_EVENT not in have:
        rows = [{**h, **_topup_reading(side.get(str(h["code"])) or {})} for h in halves]
        codes = [str(h["code"]) for h in halves]
        _insert_panorama_event(
            conn,
            d,
            n,
            PANIC_TOPUP_EVENT,
            {
                "kind": "panic",
                "key": f"panic_topup#{d:%Y%m%d}",
                "name": "恐慌仓补仓",
                "codes": codes,
            },
            panic_topup_summary(rows),
            codes,
            {"panic": rows},
        )
        out.append(PANIC_TOPUP_EVENT)
    return out


# ── 恐慌日的宽基(逆向账 · 规则 `etf.beta_rebound` · 包 B2 派工单 B2-5)──────────────────

#: 🔴 全盘复盘 12-03 B-9(M018 · 与「持有不挂日历」一致):「最晚第 3 日走」改成买入后第 `PANIC_REVIEW_TD` 个交易日
#:   `PANIC_REVIEW_AT` 的**复核点**(四问 · 先交执行官裁 · 窗内没裁机器兜底卖持仓的三分之一 · 一手取整 · 不足一手不卖 ·
#:   同 `holding.realize_checkpoint` 现成的复核点那一套 · 只这一次 · 过了不再按日历叫)· 🪦 `panic_exit_due` 叫醒退场
PANIC_REVIEW_TD = 3
PANIC_REVIEW_AT = "14:30"
#: 复核点到价行的来处(`desk_arrival_pending.facts.origin` · 路径列闭集里没有它 ⇒ 路径记 intraday)
PANIC_REVIEW_ORIGIN = "panic_review"

#: 按恐慌格买进(`entry_class='panic_index_etf'` ∧ `book='contra'` ∧ 成交 · 撤回 / 冲正的不算)· 截至这一天(含)
_SQL_PANIC_BUYS = """
SELECT dd.code, dd.trade_date, dd.decision_id::text AS decision_id, dd.fill_price::float8 AS bought_price, dd.filled_at
  FROM desk_directives dd JOIN decisions x ON x.decision_id = dd.decision_id AND x.voided_at IS NULL
 WHERE dd.trade_date <= %(d)s AND dd.book = 'contra' AND dd.price_trace->>'entry_class' = 'panic_index_etf'
   AND dd.fill_status = 'filled' AND dd.action IN ('buy', 'add', 'add_50', 'add_100', 'conditional_buy')
 ORDER BY dd.trade_date, dd.filled_at, dd.code
"""
#: 此刻还开着的持仓(这一轮从哪天起 · `cycle_opened_at`)
_SQL_HELD = """
SELECT code, name, quantity_shares::float8 AS shares, cycle_opened_at FROM holdings
 WHERE account_id = 'main' AND closed_at IS NULL AND COALESCE(quantity_shares, 0) > 0 AND code = ANY(%(c)s)
"""


def _calendar(fn: Any, d: date) -> date:
    """内存日历取一步(这一年没加载 ⇒ 按需加载一次再取 · 仍取不到照抛 · 调用方自己接)."""
    from src.calendar import load_calendar_into_memory

    try:
        return fn(d)
    except Exception:  # noqa: BLE001 · 进程没走启动加载(MCP / 用例)⇒ 加载这两三年再取一次
        load_calendar_into_memory(sorted({d.year - 1, d.year, d.year + 1}))
        return fn(d)


def _prev_trading_day(d: date) -> date:
    """上一交易日(内存日历 · 取不到照抛)."""
    from src.calendar import prev_trading_day

    return _calendar(prev_trading_day, d)


def _nth_trading_day_after(d: date, n: int) -> date:
    """`d` 之后第 n 个交易日(内存日历 · 取不到照抛)."""
    from src.calendar import next_trading_day

    x = d
    for _ in range(int(n)):
        x = _calendar(next_trading_day, x)
    return x


def _td_between(a: date, b: date) -> int:
    """从 `a` 到 `b` 过了几个交易日(`a` 当天 = 0 · `b` 早于 `a` ⇒ 0 · 内存日历)."""
    from src.calendar import next_trading_day

    n, x = 0, a
    while x < b:
        x = _calendar(next_trading_day, x)
        n += 1
    return n


# rule:etf.beta_rebound
def panic_positions_open(conn: Any, d: date) -> list[dict[str, Any]]:
    """此刻还持有的、按恐慌格买的宽基仓(读函数 · 包 B2 第二段 · 账户卡 `account.panic_half` 读它)⇒
    `[{code, name, shares, bought_on, bought_price, decision_id, review_on, td_held, topup_due}]`:

    - `bought_on` = 这一轮持仓里(`holdings.cycle_opened_at` 之后)最早那笔恐慌买入的成交日;`bought_price` / `decision_id` 是那一笔的;
    - `review_on` = `bought_on` 之后第 `PANIC_REVIEW_TD` 个交易日(那天 `PANIC_REVIEW_AT` 是复核点 · 先交执行官裁 · 12-03 B-9 ·
      旧「到期走」的 `exit_by` 收尾 A ⑥ 删);
    - `td_held` = 从 `bought_on` 到 `d` 过了几个交易日;`topup_due` = 买入日是 `d` 的上一交易日(次日竞价补不补那一半)。
    日历取不到照抛(调用方自己接)。"""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PANIC_BUYS, {"d": d})
        buys = [dict(r) for r in cur.fetchall()]
        if not buys:
            return []
        cur.execute(_SQL_HELD, {"c": sorted({str(b["code"]) for b in buys})})
        held = {str(r["code"]): dict(r) for r in cur.fetchall()}
    if not held:
        return []
    from src.core.time_utils import _CN_TZ

    prev = _prev_trading_day(d)
    out: list[dict[str, Any]] = []
    for code in sorted(held):
        h = held[code]
        opened = h.get("cycle_opened_at")
        since = opened.astimezone(_CN_TZ).date() if isinstance(opened, datetime) else None
        mine = [
            b
            for b in buys
            if str(b["code"]) == code and (since is None or b["trade_date"] >= since)
        ]
        if not mine:
            continue
        first = mine[0]
        on = first["trade_date"]
        out.append(
            {
                "code": code,
                "name": h.get("name"),
                "shares": h.get("shares"),
                "bought_on": str(on),
                "bought_price": first.get("bought_price"),
                "decision_id": first.get("decision_id"),
                # 🔴 B-9:第 3 个交易日 14:30 的复核点(取代「到期走」· 旧键 `exit_by` 收尾 A ⑥ 删)
                "review_on": str(_nth_trading_day_after(on, PANIC_REVIEW_TD)),
                "td_held": _td_between(on, d),
                "topup_due": on == prev,
            }
        )
    return out


# rule:etf.beta_rebound
def panic_half_positions(conn: Any, d: date) -> list[dict[str, Any]]:
    """昨天按恐慌格买了一半、今天还持有的宽基(读函数 · 包 B2)⇒ `[{code, name, shares, bought_on, bought_price, decision_id}]`.

    「一半」按规格(A.3b · `etf.beta_rebound`:尾盘先买计划仓位的一半)认:这一轮持仓里最早那笔恐慌买入是上一交易日成交的
    就是半仓(`panic_positions_open(...).topup_due`)—— 补不补、补多少由执行官看高开幅度答(必答 · 不是机器补)。
    签名与返回键给账户卡 `account.panic_half` 用(主会话接)· 不改。"""
    keys = ("code", "name", "shares", "bought_on", "bought_price", "decision_id")
    return [{k: p[k] for k in keys} for p in panic_positions_open(conn, d) if p["topup_due"]]


def panic_review_lines(p: Mapping[str, Any]) -> list[str]:
    """恐慌宽基复核点卡面几行(纯函数 · 带买入日 · 持有几个交易日 · 复核日)."""
    return [
        f"恐慌宽基 {p.get('code')}{p.get('name') or ''} {p.get('bought_on') or '买入日缺'} 按恐慌格买入 "
        f"{_n(p.get('shares'))} 股 @{_n(p.get('bought_price'))} · 持有 {_n(p.get('td_held'))} 个交易日 · "
        f"买入后第 {PANIC_REVIEW_TD} 个交易日 {PANIC_REVIEW_AT} 复核(复核日 {p.get('review_on') or '缺'})",
        "这是复核点、不是到期走:反弹还在走、宽基还强 ⇒ 不卖(继续拿是一次新判断 · 带读数);反弹势头在衰 ⇒ 减三分之一到一半(比例你写)",
    ]


# rule:holding.realize_checkpoint
def write_panic_review_points(conn: Any, d: date, n: datetime) -> list[int]:
    """🔴 全盘复盘 12-03 B-9(M018):恐慌宽基买入后第 `PANIC_REVIEW_TD` 个交易日 `PANIC_REVIEW_AT` 起 ⇒ 每只一条**复核点**到价行
    (`arrival_router.defer_card` · 卖出侧 · `leg_kind='realize'` · `facts.category='review_point'` · `facts.exit_structure.role='realize'`)
    —— 先交执行官裁(四问);窗内没裁 ⇒ 机器兜底卖持仓的三分之一(`desk_fill.unruled_leg_shares` 复核点那一支 · 一手取整 · 不足一手不卖)。
    只在复核日那一天出一次(过了复核日不按日历再叫 · 持有不挂日历);同一只当天已出过 ⇒ 不重出。返到价行号。调用方提交。"""
    from src.core.arrival_router import REVIEW_POINT_LINE, defer_card
    from src.core.time_utils import _CN_TZ
    from src.feishu.cards import CardPayload

    if f"{n.astimezone(_CN_TZ):%H:%M}" < PANIC_REVIEW_AT:
        return []
    due = [p for p in panic_positions_open(conn, d) if str(p.get("review_on")) == str(d)]
    if not due:
        return []
    have = {
        str(r["code"])
        for r in conn.execute(
            "SELECT code FROM desk_arrival_pending WHERE trade_date = %s AND facts->>'origin' = %s",
            (d, PANIC_REVIEW_ORIGIN),
        ).fetchall()
    }
    out: list[int] = []
    for p in due:
        code = str(p["code"])
        if code in have:
            continue
        name = str(p.get("name") or code)
        lines = panic_review_lines(p)
        payload = CardPayload(
            template="H",
            urgency="urgent",
            title=f"🔔 复核点 · 恐慌宽基第 {PANIC_REVIEW_TD} 个交易日 · {name}({code})"[:200],
            info_lines=[*lines, REVIEW_POINT_LINE],
            guidance=[
                "卖 = record_decision(arrival_id=…)按读数写比例;不卖 = desk_act(op='arrival_verdict', verdict='hold', reason 带读数)",
                "窗内没裁 ⇒ 机器兜底卖持仓的三分之一(一手取整 · 不足一手不卖)· 规则 holding.realize_checkpoint · etf.beta_rebound",
            ],
            project_action_block="🔔 复核点(恐慌宽基 · 第 3 个交易日 14:30 · 取代「最晚第 3 日走」)",
            priority="urgent",
        )
        aid = defer_card(
            payload,
            f"{PANIC_REVIEW_ORIGIN}:{code}:{d}",
            path="intraday",
            code=code,
            side="sell",
            leg_kind="realize",
            facts={
                "category": "review_point",
                "origin": PANIC_REVIEW_ORIGIN,
                "exit_structure": {"role": "realize", "source": PANIC_REVIEW_ORIGIN},
                "panic": dict(p),
            },
            now=n,
            conn=conn,
        )
        if aid is not None:
            out.append(int(aid))
    return out


def _extra_quotes(
    snap: dict[str, dict[str, Any]], codes: list[str], notes: list[str]
) -> dict[str, dict[str, Any]]:
    """全 A 快照里没有的那几只(宽基 ETF 不在全 A 快照里)⇒ 补取它们的竞价行情 · 取不到 ⇒ 空并写明(事件照出 · 竞价读数写缺)."""
    miss = [c for c in codes if c not in snap]
    if not miss:
        return {}
    try:
        from src.fetch.ifind_realtime import quotes

        return dict(quotes(miss, "latest,preClose,changeRatio,amount,tradeStatus,tradeTime") or {})
    except Exception as e:  # noqa: BLE001 · 行情口不可用 ⇒ 竞价读数缺(恐慌仓补仓照叫)
        notes.append(f"恐慌仓竞价行情取不到({type(e).__name__}: {e!s:.60})")
        return {}


def _topup_reading(side: dict[str, Any]) -> dict[str, Any]:
    return {
        "auction_pct": side.get("auction_pct"),
        "auction_price": side.get("auction_price"),
        "prev_close": (side.get("yesterday") or {}).get("prev_close"),
    }


def panic_topup_summary(rows: list[dict[str, Any]]) -> str:
    """恐慌仓补仓那一句(纯函数):每只昨天买了多少、什么价、今天竞价高开几个点;读数缺 ⇒ 写缺."""
    bits = []
    for r in rows:
        pct = r.get("auction_pct")
        gap = "竞价缺" if pct is None else f"竞价 {float(pct):+.2f}%"
        bits.append(
            f"{r['code']}{r.get('name') or ''} 昨天({r.get('bought_on')})买 {_n(r.get('shares'))} 股"
            f" @{_n(r.get('bought_price'))} · {gap}"
        )
    return (
        "恐慌仓补仓:"
        + " ‖ ".join(bits)
        + " —— 竞价至 10:00 视高开幅度补另一半或不补(五行买入 · 逆向账)· 不补写读数(高开已把反抽吃掉大半可以不补)"
    )


def _panic_grid_fact(
    conn: Any, d: date, n: datetime
) -> tuple[int, datetime, dict[str, Any]] | None:
    """今天截至此刻最近那一行恐慌格事实(包 A `panic_grid_intraday` 写)⇒ (行号, 判定那一拍, data_layer) · 没有 ⇒ None."""
    from src.core.time_utils import _CN_TZ
    from src.fetch.panic_grid_intraday import TASK_ID as PANIC_GRID_TASK

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, created_at, data_layer FROM intraday_analysis WHERE date = %s AND task_id = %s "
            "AND category = 'summary' AND created_at <= %s ORDER BY created_at DESC, id DESC LIMIT 1",
            (d, PANIC_GRID_TASK, n.astimezone(_CN_TZ).replace(tzinfo=None)),
        )
        r = cur.fetchone()
    if not r or not isinstance(r.get("data_layer"), dict):
        return None
    return int(r["id"]), r["created_at"], dict(r["data_layer"])


def panic_grid_summary(fact: dict[str, Any]) -> str:
    """恐慌格成立那一句(纯函数 · 带指数跌幅 · 隐波日变 z · 来源)."""
    from src.core.board_rules import BETA_REBOUND_ETFS

    ret, z = fact.get("ret_1000"), fact.get("iv_chg_z")
    ret_txt = "缺" if ret is None else f"{float(ret):+.2f}%"
    z_txt = "缺" if z is None else f"{float(z):+.2f}"
    etfs = " / ".join(sorted(BETA_REBOUND_ETFS))
    return (
        f"恐慌格成立 @{str(fact.get('at') or '')[11:19]}:中证1000 {ret_txt}"
        f"(宽基脉搏 {str(fact.get('ret_at') or '')[11:16] or '时刻缺'})"
        f" · IM 隐波日变 z {z_txt}({fact.get('iv_source') or '来源缺'} · 读数日 {fact.get('iv_date') or '缺'})"
        f" —— 尾盘先买计划仓位的一半(逆向账 · {etfs} 三选一 · 五行 book=contra)或放过并写读数"
    )


# rule:etf.beta_rebound
def write_panic_grid_wake(conn: Any, d: date, n: datetime) -> int | None:
    """14:40 起:恐慌格事实行成立(`ok=true`)且今天还没叫过 ⇒ 落一条 `panic_grid` 必答事件行 · 返行号;
    不成立 / 还没有事实行 / 叫过 ⇒ None(事实行照留 · 调用方提交 · 派工单 B2-5.2)."""
    from src.core.board_rules import BETA_REBOUND_ETFS
    from src.core.time_utils import _CN_TZ
    from src.fetch.panic_grid_intraday import PANIC_GRID_AT

    if f"{n.astimezone(_CN_TZ):%H:%M}" < PANIC_GRID_AT:
        return None
    got = _panic_grid_fact(conn, d, n)
    if got is None:
        return None
    fact_id, fact_at, fact = got
    if not fact.get("ok"):
        return None
    if conn.execute(
        "SELECT 1 FROM intraday_analysis WHERE date = %s AND task_id = %s AND category = 'anomaly' "
        "AND analysis_layer->>'event_type' = %s LIMIT 1",
        (d, DESK_WAKE_TASK, PANIC_GRID_EVENT),
    ).fetchone():
        return None
    codes = sorted(BETA_REBOUND_ETFS)
    return _insert_panorama_event(
        conn,
        d,
        n,
        PANIC_GRID_EVENT,
        {"kind": "panic", "key": f"panic_grid#{d:%Y%m%d}", "name": "恐慌格", "codes": codes},
        panic_grid_summary(fact),
        codes,
        {"fact_id": fact_id, "fact_at": str(fact_at), **fact},
        task=DESK_WAKE_TASK,
    )


def _n(v: Any) -> str:
    return "缺" if v is None else str(v)


# ── 盘中定点叫醒(包 B2 · 定时一页 · 恐慌格)────────────────────────────────

#: 定点叫醒那一类事件行的写方 task(`line_pulse.MUST_ANSWER_TASKS` 里有它 · 事件流同一个游标读)
DESK_WAKE_TASK = "desk_wake"
#: 每分钟那一轮只在这段时间里干活(竞价全景之后 ~ 收盘集合竞价之后)
WAKE_POINTS_FROM = time(9, 25)
WAKE_POINTS_UNTIL = time(14, 59)


def run_desk_wake_points(now: datetime | None = None) -> dict[str, Any]:
    """一轮定点叫醒(作业层 · 本函数提交):到点的定时一页(`digest_page.emit_due`)· 主动出手时点(`initiative_wake.emit_due`)·
    14:40 起恐慌格成立 ⇒ `panic_grid`(`write_panic_grid_wake`)· 14:30 起恐慌宽基第 3 个交易日 ⇒ 复核点到价行(`write_panic_review_points`)·
    各段各自一层保存点(失败只少那一段 · 下一分钟再试)."""
    n = now or now_cn()
    if not (WAKE_POINTS_FROM <= n.time().replace(second=0, microsecond=0) <= WAKE_POINTS_UNTIL):
        return {"skipped": "outside_window"}
    d = n.date()
    out: dict[str, Any] = {"at": n.isoformat(timespec="seconds")}
    with db_session() as conn:
        try:
            from src.fetch.digest_page import emit_due

            with conn.transaction():
                out["digest"] = emit_due(conn, d, n)
            conn.commit()
        except Exception as e:  # noqa: BLE001 · 一页没出只少这一页(下一分钟在宽限内再试)
            logger.warning(f"desk_wake_points · 定时一页没出 · {type(e).__name__}: {e!s:.150}")
            out["digest_error"] = f"{type(e).__name__}: {e!s:.150}"
        # 包 B2 第二段(B2-4):主动出手时点 —— 在定时一页之后落(同一刻的那一页已在 ⇒ 两张榜指向它 · 内容并在一起)
        try:
            from src.fetch.initiative_wake import emit_due as emit_initiative

            with conn.transaction():
                out["initiative"] = emit_initiative(conn, d, n)
            conn.commit()
        except Exception as e:  # noqa: BLE001 · 这一时点没落 ⇒ 下一分钟在宽限内再试
            logger.warning(f"desk_wake_points · 主动出手时点没落 · {type(e).__name__}: {e!s:.150}")
            out["initiative_error"] = f"{type(e).__name__}: {e!s:.150}"
        try:
            with conn.transaction():
                out["panic_grid"] = write_panic_grid_wake(conn, d, n)
            conn.commit()
        except Exception as e:  # noqa: BLE001 · 恐慌格这一段没核成 ⇒ 下一分钟再核
            logger.warning(f"desk_wake_points · 恐慌格没核成 · {type(e).__name__}: {e!s:.150}")
            out["panic_grid_error"] = f"{type(e).__name__}: {e!s:.150}"
        # 🔴 全盘复盘 12-03 B-9(M018):恐慌宽基「最晚第 3 日走」改成第 3 个交易日 14:30 的复核点(先交执行官 · 没裁兜底卖三分之一)·
        #    🪦 `panic_exit_due` 叫醒那一族(写函数 · 到期句 · 时刻常量)DEC-342 死件确认删(12-03 · 普查第 11 项)
        try:
            with conn.transaction():
                out["panic_review"] = write_panic_review_points(conn, d, n)
            conn.commit()
        except Exception as e:  # noqa: BLE001 · 这一段没核成(含日历取不到)⇒ 下一分钟再核
            logger.warning(
                f"desk_wake_points · 恐慌宽基复核点没核成 · {type(e).__name__}: {e!s:.150}"
            )
            out["panic_review_error"] = f"{type(e).__name__}: {e!s:.150}"
    return out


@scheduled_job(
    trigger="cron",
    operation="desk_wake_points",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-14",
    minute="*",
    second=2,
    max_instances=1,
    coalesce=True,
)
def job_desk_wake_points() -> dict[str, Any]:
    """交易日 09:25 ~ 14:59 每分钟 :02 · 定点叫醒(定时一页 · 主动出手时点 · 14:40 起恐慌格 · 14:30 起恐慌仓到期)· 包 B2 · 0-LLM."""
    return run_desk_wake_points()


@scheduled_job(
    trigger="cron",
    operation="auction_panorama",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=9,
    minute=25,
    second=40,
    misfire_grace_time=60,
)
def job_auction_panorama() -> dict[str, Any]:
    """交易日 09:25:40 · 竞价全景表(DEC-283 S0 · 开盘例行的机器备料 · DEC-338 W2b)."""
    try:
        return run_auction_panorama()
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"auction_panorama · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


# ── 15:45 日终权益(停手线基准)───────────────────────────────────────


def run_account_equity(
    trade_date: date | None = None, *, account_id: str = "main"
) -> dict[str, Any]:
    """日终权益 = 现金(成交事务已扣)+ Σ股数 × 当日收盘价(缺收盘价退持仓表现价 · 标 priced_n)+ 当日本金流记一格.

    🔴 只对「当日收盘后、次日开盘前」有效:用的是**此刻**的现金与持仓 —— 收盘后不再有成交,所以等于当日收盘状态。
    历史日回补不可用本函数(那需要逐日回放成交)。
    """
    d = trade_date or today_cn()
    with db_session() as conn:
        cash_row = conn.execute(
            "SELECT cash FROM accounts WHERE account_id = %s", (account_id,)
        ).fetchone()
        cash = (
            float((cash_row or {}).get("cash") or 0)
            if cash_row and cash_row.get("cash") is not None
            else None
        )
        if cash is None:
            return {"error": f"accounts.{account_id}.cash 为空 · 日终权益算不出"}
        rows = conn.execute(
            "SELECT h.code, h.quantity_shares::float8 AS sh, COALESCE(q.close, e.close)::float8 AS close, "
            "COALESCE(h.current_price, h.cost_price)::float8 AS fallback FROM holdings h "
            "LEFT JOIN daily_quotes q ON q.code = h.code AND q.trade_date = %s "
            "LEFT JOIN etf_daily_quotes e ON e.code = h.code AND e.trade_date = %s "  # 恐慌腿 · DEC-323
            "WHERE h.account_id = %s AND h.closed_at IS NULL AND COALESCE(h.direction, 'long') = 'long'",
            (d, d, account_id),
        ).fetchall()
        flow = conn.execute(
            "SELECT COALESCE(sum(amount), 0)::float8 AS s FROM capital_flows WHERE account_id = %s AND flow_date = %s",
            (account_id, d),
        ).fetchone()
        # 补算往日那一行时(开盘前补录 · `run_account_equity_late_refresh`),日期晚于 d 的本金流已进现金,扣回去才是 d 收盘的现金
        later = conn.execute(
            "SELECT COALESCE(sum(amount), 0)::float8 AS s FROM capital_flows WHERE account_id = %s AND flow_date > %s",
            (account_id, d),
        ).fetchone()
        cash -= float((later or {}).get("s") or 0)
        detail = []
        mv = 0.0
        priced = 0
        for r in rows:
            sh = float(r["sh"] or 0)
            px = r["close"] if r["close"] is not None else r["fallback"]
            if r["close"] is not None:
                priced += 1
            v = sh * float(px or 0)
            mv += v
            detail.append(
                {
                    "code": r["code"],
                    "shares": sh,
                    "price": px,
                    "basis": "close" if r["close"] is not None else "holdings_price",
                    "mv": round(v, 2),
                }
            )
        eq = cash + mv
        conn.execute(
            """
            INSERT INTO account_equity_daily (trade_date, account_id, cash, market_value, equity, capital_flow,
                positions_n, priced_n, detail, source, computed_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'eod_close', now())
            ON CONFLICT (trade_date, account_id) DO UPDATE SET cash = EXCLUDED.cash, market_value = EXCLUDED.market_value,
                equity = EXCLUDED.equity, capital_flow = EXCLUDED.capital_flow, positions_n = EXCLUDED.positions_n,
                priced_n = EXCLUDED.priced_n, detail = EXCLUDED.detail, computed_at = now()
            """,
            (
                d,
                account_id,
                round(cash, 2),
                round(mv, 2),
                round(eq, 2),
                round(float((flow or {}).get("s") or 0), 2),
                len(rows),
                priced,
                json.dumps(detail, ensure_ascii=False),
            ),
        )
        conn.commit()
    out = {
        "trade_date": str(d),
        "equity": round(eq, 2),
        "cash": round(cash, 2),
        "market_value": round(mv, 2),
        "positions_n": len(rows),
        "priced_n": priced,
    }
    if priced < len(rows):
        out["error"] = f"{len(rows) - priced} 只持仓缺 {d} 收盘价 ⇒ 按持仓表现价估(停手线基准近似)"
    return out


@scheduled_job(
    trigger="cron",
    operation="account_equity_eod",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=15,
    minute=45,
    misfire_grace_time=7200,
)
def job_account_equity_eod() -> dict[str, Any]:
    """交易日 15:45 · 日终权益(DEC-283 停手线基准 · 15:30 收盘行情落库之后)."""
    return run_account_equity()



#: 下一交易日这一刻之后不再重算(集合竞价开始 · 之后可能有新成交,`run_account_equity` 只在收盘后、开盘前有效)
LATE_REFRESH_CUTOFF = time(9, 15)


def run_account_equity_late_refresh(*, account_id: str = "main") -> dict[str, Any]:
    """最新一行权益算完之后、下一交易日 09:15 之前有补录的成交 / 本金流 / 冲正 ⇒ 重算那一行;否则跳过."""
    from src.calendar import next_trading_day

    with db_session() as conn:
        row = conn.execute(
            "SELECT trade_date, computed_at FROM account_equity_daily WHERE account_id = %s "
            "ORDER BY trade_date DESC LIMIT 1",
            (account_id,),
        ).fetchone()
        if not row:
            return {"skipped_reason": "no_equity_row"}
        d, at = row["trade_date"], row["computed_at"]
        cutoff = datetime.combine(next_trading_day(d), LATE_REFRESH_CUTOFF, tzinfo=now_cn().tzinfo)
        if now_cn() >= cutoff:
            return {"skipped_reason": "next_session_started", "trade_date": str(d)}
        late = (
            conn.execute(
                "SELECT "
                " (SELECT count(*) FROM decisions WHERE decision_class = 'execution' AND account_id = %(a)s"
                "   AND (created_at > %(at)s OR voided_at > %(at)s))"
                # 🔴 2026-11-12 全面审计(walk-3 F6):直接成交期执行官指令的成交 / 冲正 / 重报落在指令决策自己身上
                #    (`decision_class='portfolio_action'` · 不另起 execution 行)⇒ 也数指令账成交状态在那一刻之后的变化
                " + (SELECT count(*) FROM desk_directives dd JOIN decisions dv ON dv.decision_id = dd.decision_id"
                "   WHERE COALESCE(dv.account_id, 'main') = %(a)s AND dd.fill_status IN ('filled', 'voided')"
                "   AND dd.fill_status_at > %(at)s) AS execs,"
                " (SELECT count(*) FROM capital_flows WHERE account_id = %(a)s AND created_at > %(at)s) AS flows",
                {"a": account_id, "at": at},
            ).fetchone()
            or {}
        )
    execs, flows = int(late.get("execs") or 0), int(late.get("flows") or 0)
    if not execs and not flows:
        return {"skipped_reason": "no_late_entries", "trade_date": str(d)}
    res = run_account_equity(d, account_id=account_id)
    logger.info(
        f"account_equity_late_refresh · {d} 那一行算完之后补录 成交 / 冲正 {execs} 笔 · 本金流 {flows} 笔 ⇒ 重算 · {res}"
    )
    return {"trade_date": str(d), "late_execs": execs, "late_flows": flows, **res}


@scheduled_job(
    trigger="cron",
    operation="account_equity_late_refresh",
    hour="0-9,16-23",
    minute="5,35",
    misfire_grace_time=600,
)
def job_account_equity_late_refresh() -> dict[str, Any]:
    """收盘后到下一交易日 09:15 每 30 分钟 · 有补录就重算最新一行权益(停手线基准 · 审计 F20)."""
    return run_account_equity_late_refresh()


__all__ = [
    "AUCTION_TABLE_EVENT",
    "PANIC_EVENT",
    "auction_rows",
    "job_account_equity_eod",
    "job_auction_panorama",
    "job_desk_arrival_timeouts",
    "run_account_equity",
    "run_auction_panorama",
]
