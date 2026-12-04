"""影子做T · 20 个交易日回看(两本账 · 以回合为单位 · DEC-218 追加拍板 ⑩-3 / ⑩-4 · 阶段 3 第 0 批).

## 判据(写在文件头 · 报告只引用不复制 · ⑩-4 事前写死)

- **机器账**(`shadow_t_signals`):一个回合 = 卖出卡 → 接回卡;净收益 = `sell_fill / rebuy_fill − 1 − FRICTION`
  (假设成交 = 卡后 2 分钟价 `hypo_fill_px`;未接回的回合按 14:55 价 `close_1455` 代接回并标 `unclosed`;
  卖出价缺 = 无法记分,单独计数不猜)。事件腿(`event_blowup`):`fill / close_1455 − 1 − FRICTION`(对照持有到收盘 · 与评估脚本 D 同口径)。
  突破禁做卡只报「若当时卖出会怎样」= `trigger_px / close_1455 − 1`(信息 · 不进判据)。
- **人账**(`holdings.cost_basis_history` 真实成交 + `decisions.update_log` `dec128_execution` 的 `executed_at`):
  同日同票 卖(sell / reduce / trim)→ 买(buy / add)配成人回合;净收益同式;未接回按当日收盘代;
  **响应率** = 机器卖出卡后同日有人真卖 / 机器卖出卡数;**延迟** = 人成交时刻 − 卡推送时刻(分钟 · 中位)。
- **判据**:`HOLDING_DAYS_MIN`(60 持仓日 = 有持仓读数行的 (code, date) 数)∧ 回合净收益 **均值 > 0 且 t ≥ 2** ⇒「升格候选」
  (夜庭可挂的 executable 读数腿 · 由 DEC 拍板,脚本只出结论);n 持仓日不够 ⇒(略)**不降线**;其余「不升格」。分组只报不判。
- **执行优化(⑩-1 ②)**:每笔人成交 vs 成交时刻 VWAP(读数表 ≤ 成交时刻最新行 `vwap` · 缺则日线均价 `amount/volume` 并标口径):
  卖 = `fill / vwap − 1`,买 = `vwap / fill − 1`(正 = 优于均价)。⚠️ `query_execution_shortfall` 读口随 D9 影子仓退役(6-B)已不存在,本处直接算。

- **执行官账**(DEC-288 · 2026-10-14 起 · 研究件 `RESULT-2026-10-14-desk-t-indicators.md` §4):`decisions.t_isolated=true` 的执行官做T 指令,
  同票同日按时间配「开腿 → 收口」(先卖后买 = 倒T · 先买后卖 = 正T);**假设成交 = 指令时刻 + 2 分钟**的价(读 `minute_watch` 分钟快照 ·
  缺则读数表 ≤ 该时刻最新行 · 再缺用指令参考价并标口径)—— 与机器账同规则,隔离掉用户的执行;未收口按 14:55 代收并标 `unclosed`。
  🔴 **统计按交易日聚类**(一天一个数 · 同日多只同向回合不是独立样本:T2 事件级 t 10.5 → 聚类 t 1.1);
  并排四格按「票 × 交易日」对齐:两边都做 / 只机器做 / 只执行官做 / 方向相反;执行官超额 = 每日(执行官回合净收益和 − 机器回合净收益和)。
  触发类读 `reasons` 首句「触发类 <X>」(A1 炸板 / A2 高开走弱 / A3 T1 / A4 S 型 / Z1 T2 / Z2 5 日深跌 / 裁量)作分组键。

用法:`uv run python scripts/review_shadow_t.py [--days 20] [--end YYYY-MM-DD] [--out var/outputs/shadow_t_review-latest.md]`
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FRICTION = 0.0011
HOLDING_DAYS_MIN = 60
T_MIN = 2.0
_SELL_ACTIONS = ("sell", "reduce", "trim", "reduce_30", "reduce_50", "clear")
_BUY_ACTIONS = ("buy", "add", "conditional_buy")


def base_action(action: Any) -> str:
    """去掉 `execution:` 这类来源前缀,只留动作本名(`execution:clear` → `clear` · 无前缀原样 · 空 → "")."""
    return str(action or "").split(":")[-1]


def _now_cn_iso() -> str:
    """报告头的生成时刻用北京时间(本机墙钟是本地 · 10-18 周会 #969:原 `datetime.now()` 印成 21:40 = 北京 18:40)."""
    from src.core.time_utils import now_cn

    return now_cn().replace(tzinfo=None).isoformat(timespec="seconds")


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def stats(vals: list[float]) -> dict[str, float]:
    n = len(vals)
    if n == 0:
        return {
            "n": 0,
            "mean_bp": float("nan"),
            "median_bp": float("nan"),
            "win": float("nan"),
            "t": float("nan"),
        }
    mean = sum(vals) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1)) if n > 1 else 0.0
    srt = sorted(vals)
    med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2
    t = mean / (sd / math.sqrt(n)) if sd > 0 else float("nan")
    return {
        "n": n,
        "mean_bp": mean * 1e4,
        "median_bp": med * 1e4,
        "win": sum(1 for x in vals if x > 0) / n,
        "t": t,
    }


def verdict(st: dict[str, float], *, holding_days: int) -> str:
    """⑩-4:n 持仓日不够 ⇒ 延期不降线;均值 > 0 ∧ t ≥ 2 ⇒ 升格候选;其余不升格."""
    if holding_days < HOLDING_DAYS_MIN:
        return f"延期(持仓日 {holding_days} < {HOLDING_DAYS_MIN} · 不降线 · 判据原样再等)"
    if st["n"] == 0 or math.isnan(st["t"]):
        return "不升格(无可记分回合)"
    if st["mean_bp"] > 0 and st["t"] >= T_MIN:
        return f"升格候选(均值 {st['mean_bp']:+.1f}bp · t {st['t']:.2f} · 交 DEC 拍板)"
    return f"不升格(均值 {st['mean_bp']:+.1f}bp · t {st['t']:.2f})"


def pair_rounds(
    sigs: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """信号行 → (回合列表, 事件腿列表, 卖出价缺失数)· 纯函数.

    回合键 = (code, trade_date, round_no);未接回按 `close_1455` 代接回并标 `closed=False`。
    """
    by_key: dict[tuple[str, _dt.date, int], dict[str, Any]] = {}
    # W6(DEC-249)· 两条时点腿各自配对:T1 = 卖 → 接回(与 S 回合同向)· T2 = 买 → 卖底仓(反向)
    t_by_key: dict[tuple[str, str, _dt.date], dict[str, Any]] = {}
    events: list[dict[str, Any]] = []
    unfillable = 0
    for s in sigs:
        kind = s.get("signal_kind")
        key = (str(s["code"]), s["trade_date"], int(s.get("round_no") or 0))
        if kind == "sell_high":
            by_key.setdefault(key, {})["sell"] = s
        elif kind == "rebuy_low":
            by_key.setdefault(key, {})["rebuy"] = s
        elif kind in ("t1_sell", "t1_rebuy", "t2_buy", "t2_sell"):
            leg = kind[:2].upper()
            slot = "open" if kind in ("t1_sell", "t2_buy") else "close"
            t_by_key.setdefault((leg, str(s["code"]), s["trade_date"]), {})[slot] = s
        elif kind == "event_blowup":
            fill, close = _f(s.get("hypo_fill_px")), _f(s.get("close_1455"))
            if fill and close:
                events.append({**s, "net": fill / close - 1.0 - FRICTION})
            else:
                unfillable += 1
    rounds: list[dict[str, Any]] = []
    for (code, d, rn), cell in sorted(
        by_key.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2])
    ):
        sell = cell.get("sell")
        if sell is None:
            continue
        sell_px = _f(sell.get("hypo_fill_px"))
        if not sell_px:
            unfillable += 1
            continue
        rebuy = cell.get("rebuy")
        rebuy_px = _f(rebuy.get("hypo_fill_px")) if rebuy else None
        closed = rebuy_px is not None
        if rebuy_px is None:
            rebuy_px = _f(sell.get("close_1455"))
        if not rebuy_px:
            unfillable += 1
            continue
        rounds.append(
            {
                "code": code,
                "trade_date": d,
                "round_no": rn,
                "leg": "S",
                "regime": sell.get("regime"),
                "sell_px": sell_px,
                "rebuy_px": rebuy_px,
                "closed": closed,
                "net": sell_px / rebuy_px - 1.0 - FRICTION,
                "card_sent_at": sell.get("card_sent_at"),
                "sell_ts": sell.get("ts"),
            }
        )
    for (leg, code, d), cell in sorted(
        t_by_key.items(), key=lambda kv: (kv[0][2], kv[0][1], kv[0][0])
    ):
        opn = cell.get("open")
        if opn is None:
            continue
        open_px = _f(opn.get("hypo_fill_px"))
        if not open_px:
            unfillable += 1
            continue
        cls = cell.get("close")
        close_px = _f(cls.get("hypo_fill_px")) if cls else None
        closed = close_px is not None
        if close_px is None:
            close_px = _f(opn.get("close_1455"))
        if not close_px:
            unfillable += 1
            continue
        # T1 卖后接回:开腿价 / 收口价;T2 买后卖:收口价 / 开腿价
        net = (open_px / close_px - 1.0 if leg == "T1" else close_px / open_px - 1.0) - FRICTION
        rounds.append(
            {
                "code": code,
                "trade_date": d,
                "round_no": 0,
                "leg": leg,
                "regime": opn.get("regime"),
                "sell_px": open_px if leg == "T1" else close_px,
                "rebuy_px": close_px if leg == "T1" else open_px,
                "closed": closed,
                "net": net,
                "card_sent_at": opn.get("card_sent_at"),
                "sell_ts": opn.get("ts"),
            }
        )
    return rounds, events, unfillable


def human_rounds(
    fills: list[dict[str, Any]], closes: dict[tuple[str, _dt.date], float]
) -> list[dict[str, Any]]:
    """人账:同日同票 卖 → 买 配对(按时间序)· 未接回按当日收盘代 · 纯函数.

    fills: [{code, date, action, price, executed_at}]
    """
    out: list[dict[str, Any]] = []
    by_day: dict[tuple[str, _dt.date], list[dict[str, Any]]] = {}
    for f in fills:
        by_day.setdefault((str(f["code"]), f["date"]), []).append(f)
    for (code, d), items in sorted(by_day.items()):
        items.sort(key=lambda x: x.get("executed_at") or _dt.datetime.min.replace(tzinfo=_dt.UTC))
        open_sell: dict[str, Any] | None = None
        for it in items:
            act = str(it.get("action") or "")
            px = _f(it.get("price"))
            if px is None:
                continue
            if act in _SELL_ACTIONS and open_sell is None:
                open_sell = it
            elif act in _BUY_ACTIONS and open_sell is not None:
                out.append(
                    {
                        "code": code,
                        "trade_date": d,
                        "sell_px": _f(open_sell["price"]),
                        "rebuy_px": px,
                        "closed": True,
                        "net": float(open_sell["price"]) / px - 1.0 - FRICTION,
                        "sell_at": open_sell.get("executed_at"),
                    }
                )
                open_sell = None
        if open_sell is not None:
            close = closes.get((code, d))
            if close:
                out.append(
                    {
                        "code": code,
                        "trade_date": d,
                        "sell_px": _f(open_sell["price"]),
                        "rebuy_px": close,
                        "closed": False,
                        "net": float(open_sell["price"]) / close - 1.0 - FRICTION,
                        "sell_at": open_sell.get("executed_at"),
                    }
                )
    return out


def response_metrics(rounds: list[dict[str, Any]], human: list[dict[str, Any]]) -> dict[str, Any]:
    """响应率与延迟:机器卖出卡后同日同票有人真卖 / 机器卖出卡数;延迟 = 人卖出时刻 − 卡推送时刻(分钟)."""
    n_cards = len(rounds)
    hits = 0
    delays: list[float] = []
    hum_by = {(h["code"], h["trade_date"]): h for h in human}
    for r in rounds:
        h = hum_by.get((r["code"], r["trade_date"]))
        if h is None:
            continue
        hits += 1
        sent, at = r.get("card_sent_at"), h.get("sell_at")
        if sent is not None and at is not None:
            with contextlib.suppress(TypeError):
                delays.append((at - sent).total_seconds() / 60.0)
    med = sorted(delays)[len(delays) // 2] if delays else float("nan")
    return {
        "cards": n_cards,
        "responded": hits,
        "rate": (hits / n_cards) if n_cards else float("nan"),
        "delay_med_min": med,
        "delays_n": len(delays),
    }


def execution_quality(
    fills: list[dict[str, Any]],
    vwap_at: dict[tuple[str, _dt.date], list[tuple[_dt.datetime, float]]],
    daily_vwap: dict[tuple[str, _dt.date], float],
) -> list[dict[str, Any]]:
    """每笔人成交 vs 成交时刻 VWAP(读数表最新行 ≤ 成交时刻;缺则日线均价并标口径)· 正 = 优于均价."""
    out = []
    for f in fills:
        px = _f(f.get("price"))
        if not px:
            continue
        key = (str(f["code"]), f["date"])
        at = f.get("executed_at")
        vwap: float | None = None
        rule = "missing"
        series = vwap_at.get(key) or []
        if at is not None and series:
            cand = [v for ts, v in series if ts <= at]
            if cand:
                vwap, rule = cand[-1], "readings_vwap_at_fill"
        if vwap is None and daily_vwap.get(key):
            vwap, rule = daily_vwap[key], "daily_amount_over_volume"
        if not vwap:
            out.append({**f, "shortfall_bp": float("nan"), "rule": rule})
            continue
        act = base_action(f.get("action"))
        sf = (px / vwap - 1.0) if act in _SELL_ACTIONS else (vwap / px - 1.0)
        out.append({**f, "shortfall_bp": sf * 1e4, "rule": rule, "vwap": vwap})
    return out


# ══ 取数 ═══════════════════════════════════════════════════════════════════


_TRIGGER_CLASSES = ("A1", "A2", "A3", "A4", "Z1", "Z2")


def trigger_class(reasons: Any) -> str:
    """`reasons` 首句里的触发类(研究件 §3.7 写法)· 读不出 ⇒「裁量」(纯函数)."""
    first = str((reasons or [""])[0] if isinstance(reasons, list | tuple) else reasons or "")
    for c in _TRIGGER_CLASSES:
        if c in first:
            return c
    return "裁量"


def desk_t_rounds(directives: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """执行官做T 指令 → 回合(纯函数)· 同票同日按时间:第一条 = 开腿,反方向的下一条 = 收口;未收口用 `close_1455`.

    每条指令需带 `code` / `trade_date` / `ts` / `side`(sell|buy)/ `fill`(假设成交价);价缺的回合 `net=None`(不猜)。
    """
    by: dict[tuple[str, _dt.date], list[dict[str, Any]]] = {}
    for d in sorted(directives, key=lambda x: x["ts"]):
        by.setdefault((str(d["code"]), d["trade_date"]), []).append(d)
    out: list[dict[str, Any]] = []
    for (code, day), legs in by.items():
        i = 0
        while i < len(legs):
            open_leg = legs[i]
            close_leg = next((x for x in legs[i + 1 :] if x["side"] != open_leg["side"]), None)
            o = _f(open_leg.get("fill"))
            c = _f((close_leg or {}).get("fill"))
            closed = c is not None
            if c is None:
                c = _f(open_leg.get("close_1455"))
            kind = "倒T" if open_leg["side"] == "sell" else "正T"
            net = None
            if o and c:
                net = (o / c if kind == "倒T" else c / o) - 1.0 - FRICTION
            out.append(
                {
                    "code": code,
                    "trade_date": day,
                    "kind": kind,
                    "trigger": trigger_class(open_leg.get("reasons")),
                    "open_ts": open_leg["ts"],
                    "closed": closed,
                    "net": net,
                    "fill_rule": open_leg.get("fill_rule"),
                }
            )
            i = legs.index(close_leg) + 1 if close_leg else len(legs)
    return out


def day_cluster_stats(rows: list[dict[str, Any]]) -> dict[str, float]:
    """按交易日聚类:一天一个数(当日回合净收益之和)再算均值与 t(纯函数 · 研究件 §4.3)."""
    by_day: dict[_dt.date, float] = {}
    for r in rows:
        if r.get("net") is not None:
            by_day[r["trade_date"]] = by_day.get(r["trade_date"], 0.0) + float(r["net"])
    return stats(list(by_day.values()))


def side_by_side(desk: list[dict[str, Any]], machine: list[dict[str, Any]]) -> dict[str, Any]:
    """「票 × 交易日」四格(纯函数):两边都做(同向)/ 只机器做 / 只执行官做 / 方向相反 + 每日执行官超额."""

    def direction(r: dict[str, Any], is_machine: bool) -> str:
        if is_machine:
            return "正T" if str(r.get("leg") or "S") == "T2" else "倒T"
        return str(r["kind"])

    d_by: dict[tuple[str, _dt.date], set[str]] = {}
    m_by: dict[tuple[str, _dt.date], set[str]] = {}
    for r in desk:
        d_by.setdefault((str(r["code"]), r["trade_date"]), set()).add(direction(r, False))
    for r in machine:
        m_by.setdefault((str(r["code"]), r["trade_date"]), set()).add(direction(r, True))
    cells = {"both": 0, "machine_only": 0, "desk_only": 0, "opposite": 0}
    for k in set(d_by) | set(m_by):
        dd, mm = d_by.get(k), m_by.get(k)
        if dd and mm:
            cells["both" if dd & mm else "opposite"] += 1
        elif mm:
            cells["machine_only"] += 1
        else:
            cells["desk_only"] += 1
    excess: dict[_dt.date, float] = {}
    for r in desk:
        if r.get("net") is not None:
            excess[r["trade_date"]] = excess.get(r["trade_date"], 0.0) + float(r["net"])
    for r in machine:
        if r.get("net") is not None and r["trade_date"] in excess:
            excess[r["trade_date"]] -= float(r["net"])
    return {"cells": cells, "excess": stats(list(excess.values()))}


def _load(conn: Any, start: _dt.date, end: _dt.date) -> dict[str, Any]:
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM shadow_t_signals WHERE trade_date BETWEEN %s AND %s ORDER BY id",
            (start, end),
        )
        sigs = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT count(DISTINCT (code, trade_date)) AS n FROM intraday_readings_5min WHERE trade_date BETWEEN %s AND %s AND 'holding' = ANY(buckets)",
            (start, end),
        )
        holding_days = int((cur.fetchone() or {}).get("n") or 0)
        cur.execute("SELECT code, cost_basis_history FROM holdings")
        fills: list[dict[str, Any]] = []
        for r in cur.fetchall():
            for e in r.get("cost_basis_history") or []:
                # 元事件(冲正留痕 phantom_purge · 除权平移 corporate_action)不是成交(台账 #1133)
                if str(e.get("action") or "").split(":")[-1] in (
                    "phantom_purge",
                    "corporate_action",
                ):
                    continue
                try:
                    d = _dt.date.fromisoformat(str(e.get("date"))[:10])
                except ValueError:
                    continue
                if start <= d <= end:
                    fills.append(
                        {
                            "code": str(r["code"]),
                            "date": d,
                            "action": e.get("action"),
                            "price": _f(e.get("price")),
                            "decision_id": e.get("decision_id"),
                            "executed_at": None,
                        }
                    )
        ids = [f["decision_id"] for f in fills if f.get("decision_id")]
        if ids:
            cur.execute(
                "SELECT decision_id::text AS id, (SELECT t.e->>'executed_at' "
                "FROM jsonb_array_elements(update_log) WITH ORDINALITY AS t(e, ord) "
                "WHERE t.e->>'audit'='dec128_execution' AND t.e->>'voided_at' IS NULL "
                "ORDER BY t.ord DESC LIMIT 1) AS at FROM decisions WHERE decision_id::text = ANY(%s)",
                (ids,),
            )
            at_by = {r["id"]: r["at"] for r in cur.fetchall()}
            for f in fills:
                raw = at_by.get(str(f.get("decision_id")))
                if raw:
                    with contextlib.suppress(ValueError):
                        f["executed_at"] = _dt.datetime.fromisoformat(raw)
        codes = sorted({f["code"] for f in fills} | {str(s["code"]) for s in sigs})
        closes: dict[tuple[str, _dt.date], float] = {}
        daily_vwap: dict[tuple[str, _dt.date], float] = {}
        if codes:
            cur.execute(
                "SELECT code, trade_date, close, amount, volume FROM daily_quotes WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s",
                (codes, start, end),
            )
            for r in cur.fetchall():
                k = (str(r["code"]), r["trade_date"])
                if _f(r.get("close")):
                    closes[k] = float(r["close"])
                a, v = _f(r.get("amount")), _f(r.get("volume"))
                if a and v:
                    daily_vwap[k] = a / v
            cur.execute(
                "SELECT code, trade_date, ts, vwap FROM intraday_readings_5min WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s AND vwap IS NOT NULL ORDER BY ts",
                (codes, start, end),
            )
            vwap_at: dict[tuple[str, _dt.date], list[tuple[_dt.datetime, float]]] = {}
            for r in cur.fetchall():
                vwap_at.setdefault((str(r["code"]), r["trade_date"]), []).append(
                    (r["ts"], float(r["vwap"]))
                )
        else:
            vwap_at = {}
    desk_dirs = _load_desk_directives(conn, start, end)
    return {
        "sigs": sigs,
        "desk_directives": desk_dirs,
        "holding_days": holding_days,
        "fills": fills,
        "closes": closes,
        "daily_vwap": daily_vwap,
        "vwap_at": vwap_at,
    }


_SQL_DESK_T = """
SELECT d.decision_id::text AS id, d.stock_code AS code, d.action_type::text AS action, d.created_at AS ts,
       (d.created_at AT TIME ZONE 'Asia/Shanghai')::date AS trade_date, d.reasons,
       (d.source_chain->>'price')::numeric AS ref_px, dd.user_response
FROM decisions d LEFT JOIN desk_directives dd ON dd.decision_id = d.decision_id
WHERE d.t_isolated IS TRUE AND d.voided_at IS NULL  -- #1017 评审 L5:撤回 / 改挂掉的做T 腿不当发过的指令评估
  AND (d.created_at AT TIME ZONE 'Asia/Shanghai')::date BETWEEN %s AND %s
ORDER BY d.created_at
"""
_SQL_PX_MINUTE = (
    "SELECT (data_layer->'per_code'->%s->>'price')::numeric AS px FROM intraday_analysis "
    "WHERE task_id = 'minute_watch' AND category = 'summary' AND date = %s "
    "AND (data_layer->>'at')::timestamptz <= %s AND data_layer->'per_code' ? %s "
    "ORDER BY id DESC LIMIT 1"
)
_SQL_PX_READINGS = (
    "SELECT price FROM intraday_readings_5min WHERE code = %s AND trade_date = %s AND ts <= %s "
    "AND price IS NOT NULL ORDER BY ts DESC LIMIT 1"
)
_BJ = _dt.timezone(_dt.timedelta(hours=8))


def _px_at(conn: Any, code: str, day: _dt.date, at: _dt.datetime) -> tuple[float | None, str]:
    """某时刻的价:分钟快照 → 读数表 ≤ 该时刻最新行 → None(调用方再退到参考价)."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PX_MINUTE, (code, day, at, code))
        r = cur.fetchone()
        if r and _f(r.get("px")):
            return float(r["px"]), "minute_watch"
        cur.execute(_SQL_PX_READINGS, (code, day, at))
        r = cur.fetchone()
        if r and _f(r.get("price")):
            return float(r["price"]), "readings_5min"
    return None, "none"


def _load_desk_directives(conn: Any, start: _dt.date, end: _dt.date) -> list[dict[str, Any]]:
    """执行官做T 指令(`t_isolated=true`)+ 假设成交价(+2 分钟)+ 当日 14:55 价."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_DESK_T, (start, end))
        rows = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for r in rows:
        if r["action"] in _SELL_ACTIONS:
            side = "sell"
        elif r["action"] in _BUY_ACTIONS:
            side = "buy"
        else:
            continue
        fill, rule = _px_at(conn, r["code"], r["trade_date"], r["ts"] + _dt.timedelta(minutes=2))
        if fill is None and _f(r.get("ref_px")):
            fill, rule = float(r["ref_px"]), "ref_px(指令参考价)"
        at_1455 = _dt.datetime.combine(r["trade_date"], _dt.time(14, 55), tzinfo=_BJ)
        c1455, _ = _px_at(conn, r["code"], r["trade_date"], at_1455)
        out.append({**r, "side": side, "fill": fill, "fill_rule": rule, "close_1455": c1455})
    return out


def _fmt(st: dict[str, float]) -> str:
    if st["n"] == 0:
        return "n=0"
    return f"n={st['n']} · 均值 {st['mean_bp']:+.1f}bp · 中位 {st['median_bp']:+.1f}bp · 胜率 {st['win']:.1%} · t={st['t']:.2f}"


def desk_section(
    directives: list[dict[str, Any]], machine_rounds: list[dict[str, Any]]
) -> list[str]:
    """执行官账一节(纯函数 · 指令为空也印一句,不印空表)."""
    if not directives:
        return [
            "- 本窗口内没有执行官做T 指令(`decisions.t_isolated=true`)—— DEC-288 起才有;"
            "n 按交易日攒,约 60 个有做T 的交易日才读得出 +30bp(研究件 §4.3)。"
        ]
    desk = desk_t_rounds(directives)
    st = day_cluster_stats(desk)
    sbs = side_by_side(desk, machine_rounds)
    c = sbs["cells"]
    lines = [
        f"- **执行官回合** {len(desk)} 个(已收口 {sum(1 for r in desk if r['closed'])})· 按交易日聚类:{_fmt(st)}",
        f"- **并排四格(票 × 交易日)**:两边都做 {c['both']} · 只机器做 {c['machine_only']} · "
        f"只执行官做 {c['desk_only']} · 方向相反 {c['opposite']}",
        f"- **执行官超额(每日 执行官 − 机器)**:{_fmt(sbs['excess'])}",
        "",
        "| 组(触发类 × 正倒)| n 日 | 均值 bp | t |",
        "|---|---:|---:|---:|",
    ]
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in desk:
        groups.setdefault(f"{r['trigger']} × {r['kind']}", []).append(r)
    for g, rows in sorted(groups.items()):
        s2 = day_cluster_stats(rows)
        lines.append(f"| {g} | {s2['n']} | {s2['mean_bp']:+.1f} | {s2['t']:.2f} |")
    return lines


def render_report(data: dict[str, Any], *, start: _dt.date, end: _dt.date) -> str:
    sigs = data["sigs"]
    rounds, events, unfillable = pair_rounds(sigs)
    human = human_rounds(data["fills"], data["closes"])
    resp = response_metrics(rounds, human)
    eq = execution_quality(data["fills"], data["vwap_at"], data["daily_vwap"])
    hd = data["holding_days"]
    st_rounds = stats([r["net"] for r in rounds])
    st_closed = stats([r["net"] for r in rounds if r["closed"]])
    st_events = stats([e["net"] for e in events])
    st_human = stats([h["net"] for h in human])
    breakout = [s for s in sigs if s.get("signal_kind") == "breakout_no_t"]
    avoided = [
        (_f(s.get("trigger_px")) or 0) / (_f(s.get("close_1455")) or 1) - 1.0
        for s in breakout
        if _f(s.get("close_1455"))
    ]
    lines = [
        f"# RESULT · 影子做T 回看 · {start} ~ {end} · 生成 {_now_cn_iso()}(北京)",
        "",
        "> 判据见 `scripts/review_shadow_t.py` 文件头(唯一全文 · 本报告只引用)。两本账以**回合**为单位;分组只报不判。",
        "",
        "## 结论",
        "",
        f"- 持仓日 n = **{hd}**(判据线 {HOLDING_DAYS_MIN})· 信号 {len(sigs)} 条 · 回合 {len(rounds)}(已接回 {sum(1 for r in rounds if r['closed'])})· 事件腿 {len(events)} · 卖出价缺失 {unfillable}",
        f"- **机器账 · 回合(卖出接回)**:{_fmt(st_rounds)} ⇒ **{verdict(st_rounds, holding_days=hd)}**",
        f"  - 只看已接回回合:{_fmt(st_closed)}",
        f"- **机器账 · 事件腿(炸板兑现 vs 持有到 14:55)**:{_fmt(st_events)} ⇒ **{verdict(st_events, holding_days=hd)}**",
        f"- **人账 · 真实回合**:{_fmt(st_human)}(未接回按当日收盘代)",
        f"- **人的响应**:机器卖出卡 {resp['cards']} 张 · 同日真卖 {resp['responded']} 次 · 响应率 {resp['rate'] if isinstance(resp['rate'], float) and not math.isnan(resp['rate']) else 'n/a'} · 延迟中位 {resp['delay_med_min']:.0f} 分钟(n={resp['delays_n']})"
        if resp["delays_n"]
        else f"- **人的响应**:机器卖出卡 {resp['cards']} 张 · 同日真卖 {resp['responded']} 次 · 延迟样本 0",
        f"- **突破禁做卡** {len(breakout)} 张:若当时卖出的平均结果 {stats(avoided)['mean_bp']:+.1f}bp(n={len(avoided)} · 负 = 禁做对了)"
        if avoided
        else f"- **突破禁做卡** {len(breakout)} 张(无 14:55 对照价)",
        "",
        "## 执行官账(DEC-288 · 执行官做T 指令 vs 机器规则 · 同一把尺 · 按交易日聚类)",
        "",
        *desk_section(data.get("desk_directives") or [], rounds),
        "",
        "## 执行优化(每笔人成交 vs 成交时刻 VWAP · 正 = 优于均价)",
        "",
        "| 日期 | 票 | 动作 | 成交价 | VWAP | 执行差 bp | 口径 |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for e in eq:
        sf = e.get("shortfall_bp")
        lines.append(
            f"| {e['date']} | {e['code']} | {e.get('action')} | {e.get('price')} | {e.get('vwap', '—') if e.get('vwap') is None else f'{e["vwap"]:.3f}'} | {'—' if sf is None or math.isnan(sf) else f'{sf:+.1f}'} | {e.get('rule')} |"
        )
    ok = [
        e["shortfall_bp"]
        for e in eq
        if e.get("shortfall_bp") is not None and not math.isnan(e["shortfall_bp"])
    ]
    lines += [
        "",
        f"合计:{_fmt(stats([x / 1e4 for x in ok]))}",
        "",
        "## 分组(只报不判)",
        "",
        "| 组 | n | 均值 bp | 中位 bp | 胜率 | t |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    groups: dict[str, list[float]] = {}
    for r in rounds:
        # W6(DEC-249)· regime × 腿(拍板 8 的记分口径 · 只报不判)
        groups.setdefault(f"{r.get('regime') or '未知势'} × {r.get('leg') or 'S'}", []).append(
            r["net"]
        )
        groups.setdefault(f"票 {r['code']}", []).append(r["net"])
        ts = r.get("sell_ts")
        hh = ts.astimezone(_dt.timezone(_dt.timedelta(hours=8))).hour if ts is not None else None
        groups.setdefault("上午卖出" if (hh is not None and hh < 12) else "下午卖出", []).append(
            r["net"]
        )
        groups.setdefault("已接回" if r["closed"] else "尾盘代接回", []).append(r["net"])
    for g, vals in groups.items():
        s = stats(vals)
        lines.append(
            f"| {g} | {s['n']} | {s['mean_bp']:+.1f} | {s['median_bp']:+.1f} | {s['win']:.1%} | {s['t']:.2f} |"
        )
    lines += [
        "",
        "## 本判据无法区分的情况(铁律 42.2)",
        "",
        "- 持仓票只有 3 只时 n 大概率不够 ⇒ 结论只能是「延期」不是「无效」(⑩ 原话)。",
        "- 人账样本受用户在场率影响:响应率低不等于卡错,延迟长不等于卡晚 —— 两者是磨合读数,不进判据。",
        "- 假设成交 = 卡后 2 分钟 1 分钟收盘价,不含滑点分布;回合越多摩擦按倍数扣,期望为零的腿回合越多亏得越确定。",
        "- 突破禁做卡的「若当时卖出」是反事实,只能说明禁做没有明显错,不能证明它对。",
        "",
        "## 信号明细",
        "",
        "| 影子编号 | 时刻 | 类 | 回合 | 触发价 | 假设成交 | 14:55 | 推卡 |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for s in sigs:
        ts = s.get("ts")
        hh = (
            ts.astimezone(_dt.timezone(_dt.timedelta(hours=8))).strftime("%m-%d %H:%M")
            if ts is not None
            else "?"
        )
        lines.append(
            f"| {s.get('shadow_id')} | {hh} | {s.get('signal_kind')} | {s.get('round_no')} | {s.get('trigger_px')} | {s.get('hypo_fill_px') or '—'} | {s.get('close_1455') or '—'} | {'✅' if s.get('card_sent_at') else '—'} |"
        )
    return "\n".join(lines) + "\n"


def run(days: int, end: _dt.date, out_path: Path) -> dict[str, Any]:
    from psycopg.rows import dict_row

    from src.db.pool import db_session

    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date <= %s ORDER BY trade_date DESC LIMIT %s",
                (end, days),
            )
            dates = [r["trade_date"] for r in cur.fetchall()]
        start = min(dates) if dates else end - _dt.timedelta(days=days * 2)
        data = _load(conn, start, end)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_report(data, start=start, end=end), encoding="utf-8")
    print(f"wrote {out_path} · signals={len(data['sigs'])} · holding_days={data['holding_days']}")
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=20)
    ap.add_argument("--end", default=_dt.date.today().isoformat())
    ap.add_argument("--out", default="var/outputs/shadow_t_review-latest.md")
    args = ap.parse_args()
    run(args.days, _dt.date.fromisoformat(args.end), ROOT / args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
