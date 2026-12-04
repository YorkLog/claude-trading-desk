"""主线页「簇读数 × 角色」次日开盘入场读数 + 高潮龙头通道记分(DEC-253 · 周会读数 · 0-LLM)

## 为什么要这张表(AUDIT-2026-09-27 §3.3 ·用户2026-09-27 拍板)

- **P3 真开高潮龙头通道**:证据只有 n=13(龙头 · climax 次日开盘入场 t1 +2.93% / 85%)⇒ 通道**单独记分**;
  样本够 `CHANNEL_MIN_N` 后 t5 超额中位 ≤ 0 ⇒ 周会报红(只报不关 · 人在环中);DEC-289 P6 起通道 = 默认先验 · 庭可按推翻协议推翻,本读数是它的校准面。
- **启动 / 发酵段龙头**次日开盘买为负(t3 −4.13% / t1 −3.90% · n 9~19)而机械默认仍 early_markup ⇒
  拍板(略)。两件事同一把尺,放同一张表。

## 口径(与审计复核同一把尺 · 可为假)

数据日 d 收盘后决策 ⇒ **d+1 开盘入场**;**开盘即在涨停价(≥ 涨停价 × 0.998 · 与竞价扳机「一字板买不进」同一条线)⇒
买不进,剔除并计数**;→ d+k 收盘(k = 1 / 3 / 5)· 前复权(`adj_factor`)· 超额 = 减**同口径**全 A 中位
(全 A 同样次日开盘入场、同样剔除开盘涨停)。重叠窗、单一行情周期 ⇒ **只读方向与 n,不据此标定阈值**。

## 人群

- A · `market_mainline_daily` 近 `LOOKBACK_DAYS` 自然日 · rank ≤ `CLIMAX_LEADER_MAX_CLUSTER_RANK` ·
  角色 = 龙头(`leader_code` = 概念龙头)/ 成员(hit ∪ surge 去龙头 · 每簇每日成员等权平均成一个观测)× `phase_reading`
- A′ · 🔴 **同波龙头**(DEC-257 ⑧ 方案 2 · 2026-09-29):系统认的「龙头」(预裁「龙头」档 / 高潮通道)已是同波龙头,
  只记概念龙头 = 量的不是做的 ⇒ 并排记。来源 = 概念簇行 `hit_codes[].wave_rank` 非空(每票每日只记一次,挂它排名最前的
  概念簇的读数)+ 摘要行 `data_layer.wave_leaders` 里不在主线页任何一行的(读数格记 `无簇`)。2026-09-29 之后写的行才带
  同波读数键,更早的日子这两格自然为空 —— 不拿概念龙头冒充。
- B · 通道(机械人群)= 预裁行 `channel='climax_leader'`(不论庭裁没裁 · 这才是「开通道」的真实分母);
  庭对这些票落的裁决按动作计数(`update_log.dec243_prerank_ref.channel`)。

## 载体

`intraday_analysis(task_id='mainline_entry_score', category='summary')` 一行(周会 `query_intraday(task_id='mainline_entry_score')` 读)·
回执 `var/outputs/mainline_entry_score-<日>.json`。周日 18:50(10-04 起周会 19:30 前)· 非交易日照跑。
🔴 红线 8:0-LLM · 只算读数 · 不写 trade_plans · 不武装腿 · 不关通道(关不关是用户的事)。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import statistics as _st
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.ignition import board_limit_pct_from_code
from src.db.pool import db_session
from src.fetch.court_prerank import (
    CLIMAX_LEADER_CHANNEL,
    CLIMAX_LEADER_CHANNEL_OPEN,
    CLIMAX_LEADER_MAX_CLUSTER_RANK,
    CLIMAX_LEADER_SHADOW,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "mainline_entry_score"
HORIZONS: tuple[int, ...] = (1, 3, 5)
#: 回看的自然日(主线表 09-15 起才有行 · 窗口宽一点无害,读不到的日子自然不进)
LOOKBACK_DAYS = 60
#: 通道记分的红灯门槛:t5 有值 ≥ 本值后才判(n 太小不判 · 与拍板一致)
CHANNEL_MIN_N = 30
#: 开盘价距涨停价在这一比例内 = 开盘封板买不进(与 `plan_triggers.eval_auction_leg` 的 0.998 同一条线)
LIMIT_OPEN_FRAC = 0.998
_OUT_DIR = Path(__file__).resolve().parents[2] / "var" / "outputs"

_SQL_MAINLINE = """
SELECT trade_date, rank, cluster_key, phase_reading, leader_code, hit_codes, surge_codes
FROM market_mainline_daily
WHERE trade_date >= %(s)s AND rank <= %(r)s
ORDER BY trade_date, rank
"""
#: 摘要行里的同波龙头全量(每个数据日取最新一班 · 簇外同波龙头只在这里有)
_SQL_WAVE_SUMMARY = """
SELECT DISTINCT ON (date) date, data_layer->'wave_leaders' AS w
FROM intraday_analysis
WHERE task_id = 'market_mainline_daily' AND date >= %(s)s
ORDER BY date, id DESC
"""
_SQL_QUOTES = """
SELECT code, trade_date, open, close, adj_factor
FROM daily_quotes
WHERE trade_date BETWEEN %(s)s AND %(e)s AND close IS NOT NULL AND close > 0
"""
_SQL_NAMES = "SELECT code, name FROM stocks"
_SQL_CHANNEL_ROWS = """
SELECT d.stock_code AS code, (e->>'data_date')::date AS data_date
FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
WHERE d.task_id = 'court_prerank' AND d.source = 'mechanical' AND d.voided_at IS NULL
  AND e->>'audit' = 'dec243_prerank' AND e->>'channel' IN (%(ch)s, %(sh)s) AND (e->>'data_date')::date >= %(s)s
"""
#: 🔴 #1006 ③(2026-10-25 周会):逐张庭裁(票 · 动作 · 落库时刻)⇒ 对上通道预裁行,分「庭买了 / 没买」两组念
_SQL_CHANNEL_RULING_ROWS = """
SELECT d.stock_code AS code, d.action_type::text AS action, e->>'at' AS at
FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
WHERE d.task_id = 'daily_council' AND d.voided_at IS NULL
  AND e->>'audit' = 'dec243_prerank_ref' AND e->>'channel' IN (%(ch)s, %(sh)s) AND d.decision_date >= %(s)s
"""
#: 庭买了 = 这些动作(与周会「下注」口径一致)
CHANNEL_BUY_ACTIONS: frozenset[str] = frozenset(
    {"buy", "conditional_buy", "add", "add_50", "add_100"}
)
_SQL_CHANNEL_RULINGS = """
SELECT d.action_type::text AS action, count(*) AS n
FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
WHERE d.task_id = 'daily_council' AND d.voided_at IS NULL
  AND e->>'audit' = 'dec243_prerank_ref' AND e->>'channel' IN (%(ch)s, %(sh)s) AND d.decision_date >= %(s)s
GROUP BY 1
"""


# ────────────────────────────── 纯函数 ──────────────────────────────


def _codes(v: Any) -> list[str]:
    out: list[str] = []
    for h in v or []:
        c = h if isinstance(h, str) else (h.get("code") if isinstance(h, dict) else None)
        if c:
            out.append(str(c))
    return out


def entry_returns(
    px: dict[tuple[str, _dt.date], tuple[float, float, float]],
    days: list[_dt.date],
    code: str,
    d: _dt.date,
    limit_frac: float | None,
) -> tuple[dict[int, float], str]:
    """d 收盘后决策 ⇒ d+1 开盘入场 → d+k 收盘的复权收益 · 返 ({k: ret}, 状态)(纯函数).

    `px[(code, day)] = (open_raw, close_raw, adj_factor)`。状态:`ok` / `no_next`(d 之后没交易日)/
    `no_px`(缺行)/ `limit_up_open`(开盘即在涨停价 · 买不进 · 不计收益)。缺未来某一日只少那一个 k。
    """
    if d not in days:
        return {}, "no_px"
    i = days.index(d)
    if i + 1 >= len(days):
        return {}, "no_next"
    p0, p1 = px.get((code, d)), px.get((code, days[i + 1]))
    if not p0 or not p1:
        return {}, "no_px"
    if limit_frac:
        limit_up = round(p0[1] * (1 + limit_frac), 2)
        if p1[0] >= limit_up * LIMIT_OPEN_FRAC:
            return {}, "limit_up_open"
    entry = p1[0] * p1[2]
    out: dict[int, float] = {}
    for k in HORIZONS:
        if i + k < len(days):
            pk = px.get((code, days[i + k]))
            if pk:
                out[k] = pk[1] * pk[2] / entry - 1
    return out, "ok"


def summarize(vals: list[float]) -> dict[str, Any]:
    """{n, median, mean, win}(百分数 · 两位)· 空 ⇒ n=0 其余 None."""
    if not vals:
        return {"n": 0, "median": None, "mean": None, "win": None}
    return {
        "n": len(vals),
        "median": round(_st.median(vals) * 100, 2),
        "mean": round(_st.mean(vals) * 100, 2),
        "win": round(sum(1 for v in vals if v > 0) / len(vals) * 100, 1),
    }


#: 高潮龙头通道关时的一句口径(2026-10-18 · DEC-289 P6 起「关」= 机器不自动放行,不是不许下注 ——
#: 庭可按推翻协议下注;原「判据照算不下注 · 维持关闭」是 DEC-272 ⑦ 时代的说法)
P6_NOTE = "DEC-272 ⑦ · DEC-298 起读数照印、庭必答(不再默认否决)"


def channel_verdict(t5_excess: list[float]) -> dict[str, Any]:
    """通道红灯(DEC-253 P3):t5 有值 ≥ `CHANNEL_MIN_N` ∧ t5 超额中位 ≤ 0 ⇒ red(提请关闭 · 只报不关)."""
    s = summarize(t5_excess)
    if s["n"] < CHANNEL_MIN_N:
        return {**s, "red": False, "why": f"t5 样本 {s['n']} < {CHANNEL_MIN_N} · 不判(继续记分)"}
    red = s["median"] is not None and s["median"] <= 0
    if not CLIMAX_LEADER_CHANNEL_OPEN:
        # DEC-272 ⑦(2026-10-07)通道已关:记的是影子人群(判据照算、不默认 early_markup)⇒ 读法反过来 ——
        # 中位 >0 才是值得提请重开的信号(翻案门:还要同口径 CI 不含 0)
        why = (
            f"机器不自动放行({P6_NOTE})· 影子人群 t5 超额中位 {s['median']:+.2f}% > 0(n={s['n']})⇒ 可提请用户复核重开机器放行(翻案门须 CI 不含 0)"
            if not red
            else f"机器不自动放行({P6_NOTE})· 影子人群 t5 超额中位 {s['median']:+.2f}% ≤ 0(n={s['n']})⇒ 维持不自动放行"
        )
        return {**s, "red": False, "why": why}
    why = (
        f"t5 超额中位 {s['median']:+.2f}% ≤ 0(n={s['n']})⇒ 🔴 提请用户关闭高潮龙头通道"
        if red
        else f"t5 超额中位 {s['median']:+.2f}% > 0(n={s['n']})⇒ 通道维持"
    )
    return {**s, "red": red, "why": why}


# ────────────────────────────── 读库与汇总 ──────────────────────────────


def _attach_home_members(conn: Any, ml: list[dict[str, Any]], since: _dt.date) -> int:
    """🔴 DEC-306 一票一源(评审 L4):每个页日用**整页**(不只前 N 行 · 归属要在当天所有线里认)算归属本线的成员,挂回 `ml` 行
    (`HOME_MEMBERS_ROW_KEY`)· 返归属读失败的页日数(那几天按名单 · 如实)."""
    from src.fetch.home_line import (
        HOME_MEMBERS_ROW_KEY,
        LINE_ROW_COLUMNS,
        load_line_members_or_listed,
    )

    full: dict[_dt.date, list[dict[str, Any]]] = {}
    for r in conn.execute(
        f"SELECT trade_date, {LINE_ROW_COLUMNS} FROM market_mainline_daily WHERE trade_date >= %(s)s",
        {"s": since},
    ).fetchall():
        full.setdefault(r["trade_date"], []).append(dict(r))
    members: dict[_dt.date, dict[str, set[str]]] = {}
    failed = 0
    for d, rows in full.items():
        members[d], why = load_line_members_or_listed(conn, rows, d, who=TASK_ID)
        failed += 1 if why else 0
    for r in ml:
        got = members.get(r["trade_date"])
        if got is not None:
            r[HOME_MEMBERS_ROW_KEY] = got.get(str(r.get("cluster_key") or ""), set())
    return failed


def _load(conn: Any, since: _dt.date, until: _dt.date) -> dict[str, Any]:
    ml = [
        dict(r)
        for r in conn.execute(
            _SQL_MAINLINE, {"s": since, "r": CLIMAX_LEADER_MAX_CLUSTER_RANK}
        ).fetchall()
    ]
    home_failed_days = _attach_home_members(conn, ml, since)
    ch = [
        dict(r)
        for r in conn.execute(
            _SQL_CHANNEL_ROWS, {"ch": CLIMAX_LEADER_CHANNEL, "sh": CLIMAX_LEADER_SHADOW, "s": since}
        ).fetchall()
    ]
    rulings = {
        str(r["action"]): int(r["n"])
        for r in conn.execute(
            _SQL_CHANNEL_RULINGS,
            {"ch": CLIMAX_LEADER_CHANNEL, "sh": CLIMAX_LEADER_SHADOW, "s": since},
        ).fetchall()
    }
    ruling_rows = [
        dict(r)
        for r in conn.execute(
            _SQL_CHANNEL_RULING_ROWS,
            {"ch": CLIMAX_LEADER_CHANNEL, "sh": CLIMAX_LEADER_SHADOW, "s": since},
        ).fetchall()
    ]
    px: dict[tuple[str, _dt.date], tuple[float, float, float]] = {}
    for r in conn.execute(_SQL_QUOTES, {"s": since, "e": until}).fetchall():
        px[(str(r["code"]), r["trade_date"])] = (
            float(r["open"] or r["close"]),
            float(r["close"]),
            float(r["adj_factor"] or 1),
        )
    names = {str(r["code"]): str(r["name"] or "") for r in conn.execute(_SQL_NAMES).fetchall()}
    wave_outside: list[dict[str, Any]] = []
    for r in conn.execute(_SQL_WAVE_SUMMARY, {"s": since}).fetchall():
        w = r["w"] if isinstance(r["w"], list) else []
        for x in w:
            if isinstance(x, dict) and x.get("leader_code") and x.get("concept_rank") is None:
                wave_outside.append({"trade_date": r["date"], "code": str(x["leader_code"])})
    return {
        "mainline": ml,
        "channel": ch,
        "rulings": rulings,
        "ruling_rows": ruling_rows,
        "px": px,
        "names": names,
        "wave_outside": wave_outside,
        "home_failed_days": home_failed_days,
    }


def match_ruling(
    code: str,
    data_date: _dt.date,
    ruling_rows: list[dict[str, Any]],
    next_td: _dt.date | None,
) -> str | None:
    """通道预裁行(票 · 数据日)对上那一夜的庭裁动作(纯函数)· 没裁 ⇒ None.

    那一夜 = 数据日 15:00 之后 ~ 下一交易日 09:30 之前(北京 · 按落库时刻判,不靠 `decision_date` —— 它会被跨午夜刷新)。
    同一夜多张取最后一张(庭改判后的终态)。
    """
    bj = _dt.timezone(_dt.timedelta(hours=8))
    lo = _dt.datetime.combine(data_date, _dt.time(15, 0), tzinfo=bj)
    hi = _dt.datetime.combine(
        next_td or (data_date + _dt.timedelta(days=4)), _dt.time(9, 30), tzinfo=bj
    )
    best: tuple[_dt.datetime, str] | None = None
    for r in ruling_rows:
        if str(r.get("code")) != code:
            continue
        try:
            at = _dt.datetime.fromisoformat(str(r.get("at")))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=bj)
        if lo <= at < hi and (best is None or at > best[0]):
            best = (at, str(r.get("action") or ""))
    return best[1] if best else None


def build_score(data: dict[str, Any]) -> dict[str, Any]:
    """读数本体(纯计算 · 输入 = `_load` 的结果)."""
    px = data["px"]
    names = data["names"]
    days = sorted({d for _, d in px})
    codes_all = sorted({c for c, _ in px})
    lim = {c: board_limit_pct_from_code(c, names.get(c, "")) for c in codes_all}
    # 全 A 同口径基准:每个 (d, k) 的中位
    base: dict[tuple[_dt.date, int], float] = {}
    for d in days:
        day_k: dict[int, list[float]] = {k: [] for k in HORIZONS}
        for c in codes_all:
            rets, st = entry_returns(px, days, c, d, lim.get(c))
            if st == "ok":
                for k, v in rets.items():
                    day_k[k].append(v)
        for k, vals in day_k.items():
            if vals:
                base[(d, k)] = _st.median(vals)

    def excess(code: str, d: _dt.date) -> tuple[dict[int, float], str]:
        rets, st = entry_returns(px, days, code, d, lim.get(code))
        return {k: v - base[(d, k)] for k, v in rets.items() if (d, k) in base}, st

    cells: dict[str, dict[int, list[float]]] = {}
    unfilled: dict[str, int] = {}

    def add(key: str, code: str, d: _dt.date) -> None:
        ex, st = excess(code, d)
        if st == "limit_up_open":
            unfilled[key] = unfilled.get(key, 0) + 1
        for k, v in ex.items():
            cells.setdefault(key, {}).setdefault(k, []).append(v)

    from src.fetch.home_line import HOME_MEMBERS_ROW_KEY

    def _home(r: Mapping[str, Any]) -> set[str] | None:
        got = r.get(HOME_MEMBERS_ROW_KEY)
        return set(got) if got is not None else None

    # A′ 同波龙头:每票每日只记一次 · 🔴 DEC-306(评审 L4)先记在它**归属**的那条线(读那条线的相位)· 归属线不在前 N 行 /
    # 归属没算(旧口径)⇒ 退回第一次碰到的行(行按 日 → rank 排 ⇒ 名次最前的簇)
    wave_seen: set[tuple[str, _dt.date]] = set()
    for pass_home in (True, False):
        for r in data["mainline"]:
            d, ph = r["trade_date"], str(r.get("phase_reading") or "none")
            hm = _home(r)
            for h in r.get("hit_codes") or []:
                if isinstance(h, dict) and h.get("code") and h.get("wave_rank") is not None:
                    c = str(h["code"])
                    if pass_home and (hm is None or c not in hm):
                        continue
                    if (c, d) not in wave_seen:
                        wave_seen.add((c, d))
                        add(f"同波龙头·{ph}", c, d)
    for w in data.get("wave_outside") or []:
        c, d = str(w["code"]), w["trade_date"]
        if (c, d) not in wave_seen:
            wave_seen.add((c, d))
            add("同波龙头·无簇", c, d)
    leader_member_only = 0
    for r in data["mainline"]:
        d, ph = r["trade_date"], str(r.get("phase_reading") or "none")
        hm = _home(r)
        leader = str(r.get("leader_code") or "")
        if leader and hm is not None and leader not in hm:
            # 旧行(DEC-306 前)的概念龙头不归这条线(挂名)⇒ 不当这条线的龙头记(10-23 600178 领机器人簇那一类)
            leader_member_only += 1
            leader = ""
        if leader:
            ex, st = excess(leader, d)
            key = f"龙头·{ph}"
            if st == "limit_up_open":
                unfilled[key] = unfilled.get(key, 0) + 1
            for k, v in ex.items():
                cells.setdefault(key, {}).setdefault(k, []).append(v)
        listed = set(_codes(r.get("hit_codes")) + _codes(r.get("surge_codes")))
        members = sorted(
            (listed & hm if hm is not None else listed) - {leader}
        )  # 只认归属本线的成员
        per_k: dict[int, list[float]] = {}
        for c in members:
            ex, st = excess(c, d)
            if st == "limit_up_open":
                unfilled[f"成员·{ph}"] = unfilled.get(f"成员·{ph}", 0) + 1
            for k, v in ex.items():
                per_k.setdefault(k, []).append(v)
        for k, vals in per_k.items():  # 每簇每日成员等权成一个观测
            cells.setdefault(f"成员·{ph}", {}).setdefault(k, []).append(_st.mean(vals))
    table = {
        key: {f"t{k}": summarize(per.get(k, [])) for k in HORIZONS}
        for key, per in sorted(cells.items())
    }
    ch_ex: dict[int, list[float]] = {k: [] for k in HORIZONS}
    by_court: dict[str, dict[int, list[float]]] = {
        g: {k: [] for k in HORIZONS} for g in ("bought", "not_bought")
    }
    # 🔴 台账 #1134 ③(2026-11-11 · 周会 11-08 D2「庭买了的」组连续两周 n0):唯一一张庭买(002724 海洋王 · 数据日 10-21 cb)
    #   次日 10-22 开盘即涨停(11.21 = 10.19 × 1.1)⇒ 按本尺「买不进 · 剔除」t1/t3/t5 全空 —— 尺子没错,
    #   但卡面只印 `—` 读不出「是没有票」还是「票在、开盘买不进」。⇒ 每组并排印 张数 · 开盘涨停买不进 · 缺行情。
    by_court_meta: dict[str, dict[str, Any]] = {
        g: {"rows": 0, "limit_up_open": 0, "no_px": 0, "codes": []} for g in by_court
    }
    ch_rows: list[dict[str, Any]] = []
    ch_unfilled = 0
    for r in data["channel"]:
        code, d = str(r["code"]), r["data_date"]
        ex, st = excess(code, d)
        if st == "limit_up_open":
            ch_unfilled += 1
        for k, v in ex.items():
            ch_ex[k].append(v)
        nxt = next((x for x in days if x > d), None)
        act = match_ruling(code, d, data.get("ruling_rows") or [], nxt)
        grp = "bought" if act in CHANNEL_BUY_ACTIONS else "not_bought"
        for k, v in ex.items():
            by_court[grp][k].append(v)
        meta = by_court_meta[grp]
        meta["rows"] += 1
        if st == "limit_up_open":
            meta["limit_up_open"] += 1
        elif st in ("no_px", "no_next"):
            meta["no_px"] += 1
        if grp == "bought":
            meta["codes"].append(f"{d.isoformat()[5:]} {code} {st}")
        ch_rows.append(
            {
                "code": code,
                "name": names.get(code, ""),
                "data_date": d.isoformat(),
                "court": act or "未裁",
                **{
                    f"t{k}": round(ex[k] * 100, 2) if k in ex else None for k in HORIZONS
                },  # 百分数(与 summarize 同口径)
            }
        )
    return {
        "cells": table,
        "unfilled": unfilled,
        # DEC-306 评审 L4:挂名龙头不记的行数 · 归属读失败按名单的页日数
        "leader_member_only": leader_member_only,
        "home_failed_days": int(data.get("home_failed_days") or 0),
        "channel": {
            "rows_n": len(data["channel"]),
            "limit_up_open_n": ch_unfilled,
            **{f"t{k}": summarize(ch_ex[k]) for k in HORIZONS},
            "verdict": channel_verdict(ch_ex[5]),
            "court_rulings": data["rulings"],
            # #1006 ③ 庭买了的与没买的分开念(DEC-298 起高潮龙头庭照样可买 · 周会 spec「分开念」)
            "by_court": {
                g: {f"t{k}": summarize(by_court[g][k]) for k in HORIZONS} for g in by_court
            },
            # 台账 #1134 ③ · 每组张数与剔除原因(n=0 时读得出为什么)
            "by_court_meta": by_court_meta,
            "rows": ch_rows,
        },
        "data_days": [days[0].isoformat(), days[-1].isoformat()] if days else None,
    }


def court_group_counts(meta: Mapping[str, Any] | None) -> str:
    """「庭买了 / 没买」一组的张数前缀(纯函数 · 台账 #1134 ③):张数 · 开盘涨停买不进 · 缺行情 · 买了的逐张."""
    if not meta:
        return ""
    s = f"{int(meta.get('rows') or 0)} 张"
    if meta.get("limit_up_open"):
        s += f" · 次日开盘涨停买不进 {int(meta['limit_up_open'])}"
    if meta.get("no_px"):
        s += f" · 缺行情 / 未到日 {int(meta['no_px'])}"
    codes = list(meta.get("codes") or [])
    if codes:
        s += f"({' / '.join(codes[:6])})"
    return s + " ⇒ "


def render_md(score: dict[str, Any]) -> str:
    """周会读的一页(只摆读数 · 不给规则)."""

    def cell(s: dict[str, Any]) -> str:
        return "—" if not s["n"] else f"{s['median']:+.2f}% / {s['win']:.0f}%({s['n']})"

    lines = [
        "### 主线页次日开盘入场读数(DEC-253 · 超额中位 / 胜率(n)· 减同口径全 A 中位 · 开盘涨停剔除)",
        "",
        "- `龙头` = 这条线的龙头(DEC-306 起 = 归属龙头 · 派发 / 断板读它)· `同波龙头` = 预裁「龙头」档与高潮通道认的那只(DEC-257 ⑧ · 2026-09-29 起才有 · "
        "`无簇` = 不在主线页任何一行 · 与成员格可能重叠)",
        f"- `成员` = 归属本线的票(一票一源 · 挂名剔掉)· 旧行龙头不归本线不记 {score.get('leader_member_only', 0)} 行"
        + (
            f" · ⚠️ 归属读失败按名单 {score['home_failed_days']} 个页日"
            if score.get("home_failed_days")
            else ""
        ),
        "",
        "| 角色·簇读数 | t1 | t3 | t5 | 开盘涨停剔除 |",
        "|---|---|---|---|---|",
    ]
    for key, per in score["cells"].items():
        lines.append(
            f"| {key} | {cell(per['t1'])} | {cell(per['t3'])} | {cell(per['t5'])} | {score['unfilled'].get(key, 0)} |"
        )
    ch = score["channel"]
    v = ch["verdict"]
    lines += [
        "",
        (
            f"### 🔥 高潮龙头通道记分(DEC-253 P3 · n≥{CHANNEL_MIN_N} 后 t5 超额中位 ≤0 ⇒ 提请关闭 · 只报不关)"
            if CLIMAX_LEADER_CHANNEL_OPEN
            else f"### 🧯 高潮龙头通道 · 机器不自动放行 · 影子记分({P6_NOTE} · 判据照算 · n≥{CHANNEL_MIN_N} 后 t5 超额中位 >0 ⇒ 可提请重开机器放行)"
        ),
        "",
        f"- 通道票(机械人群){ch['rows_n']} 只次 · 开盘涨停买不进 {ch['limit_up_open_n']} · "
        f"t1 {cell(ch['t1'])} · t3 {cell(ch['t3'])} · t5 {cell(ch['t5'])}",
        f"- 庭对通道票的裁决:{ch['court_rulings'] or '0'}",
        *(
            f"- 庭{'买了' if g == 'bought' else '没买'}的:"
            f"{court_group_counts((ch.get('by_court_meta') or {}).get(g))}"
            f"t1 {cell(per['t1'])} · t3 {cell(per['t3'])} · t5 {cell(per['t5'])}"
            for g, per in (ch.get("by_court") or {}).items()
        ),
        *(
            [
                "- 逐行(数据日 · 票 · 庭裁 · t1 / t5 超额):"
                + " · ".join(
                    f"{x['data_date'][5:]} {x['code']} {x['name']} {x['court']} "
                    f"{'—' if x['t1'] is None else format(x['t1'], '+.2f')} / {'—' if x['t5'] is None else format(x['t5'], '+.2f')}"
                    for x in (ch.get("rows") or [])[:20]
                )
            ]
            if ch.get("rows")
            else []
        ),
        f"- 判读:{'🔴 ' if v['red'] else ''}{v['why']}",
        "- ⚠️ 重叠窗 · 单一行情周期 ⇒ 只读方向与 n,不据此标定阈值。",
    ]
    return "\n".join(lines)


def meta_spec(channel_open: bool | None = None) -> str:
    """`meta_layer.spec` 一句口径(纯函数)· 跟通道开关走 —— 与 `channel_verdict` / 卡面标题同一个开关(单一真相).

    🔴 #881 ①(2026-10-12 · 周会 10-11 登记):此前写死「通道 n≥30 t5 中位 ≤0 报红」—— DEC-272 ⑦(10-07)关通道后,
    `summary_md` 已改念「影子记分 · 中位 >0 ⇒ 可提请重开」,而 meta 仍是开通道时的报红口径 ⇒ 同一行两句相反的读法。
    """
    is_open = CLIMAX_LEADER_CHANNEL_OPEN if channel_open is None else channel_open
    base = "次日开盘入场 · 开盘涨停剔除 · 减同口径全 A 中位"
    if is_open:
        return f"{base} · 通道 n≥{CHANNEL_MIN_N} t5 中位 ≤0 报红(提请关闭 · 只报不关)"
    return (
        f"{base} · 机器不自动放行({P6_NOTE})· 影子记分 n≥{CHANNEL_MIN_N} t5 中位 >0 ⇒ 可提请重开机器放行"
        "(翻案门须同口径 CI 不含 0 · 只报不开)"
    )


def run_score(as_of: _dt.date | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """算一次、落一行 `intraday_analysis` + 回执(dry_run 只算)."""
    d = as_of or today_cn()
    since = d - _dt.timedelta(days=LOOKBACK_DAYS)
    with db_session() as conn:
        score = build_score(_load(conn, since, d))
        md = render_md(score)
        if not dry_run:
            conn.execute(
                "DELETE FROM intraday_analysis WHERE date = %s AND task_id = %s", (d, TASK_ID)
            )
            conn.execute(
                """
                INSERT INTO intraday_analysis
                    (date, task_id, category, scope, themes, stock_codes,
                     data_layer, analysis_layer, meta_layer, confidence,
                     data_freshness, source_type)
                VALUES (%(d)s, %(t)s, 'summary', 'global', NULL, NULL,
                        %(data)s, %(analysis)s, %(meta)s, 10, 'L1', 'local_fetch')
                """,
                {
                    "d": d,
                    "t": TASK_ID,
                    "data": Jsonb(json.loads(json.dumps(score, default=str))),
                    "analysis": Jsonb({"summary_md": md}),
                    "meta": Jsonb(
                        {
                            "version": "dec253_v1",
                            "spec": meta_spec(),
                            "channel_open": bool(CLIMAX_LEADER_CHANNEL_OPEN),
                            "lookback_days": LOOKBACK_DAYS,
                        }
                    ),
                },
            )
    rec = {"as_of": d.isoformat(), "dry_run": dry_run, **score, "summary_md": md}
    try:
        _OUT_DIR.mkdir(parents=True, exist_ok=True)
        (_OUT_DIR / f"{TASK_ID}-{d.isoformat()}.json").write_text(
            json.dumps(rec, ensure_ascii=False, default=str, indent=1), encoding="utf-8"
        )
    except OSError as e:
        logger.warning(f"{TASK_ID} · 回执写失败(不阻塞)· {type(e).__name__}: {e}")
    return {
        "as_of": d.isoformat(),
        "cells_n": len(score["cells"]),
        "channel_rows_n": score["channel"]["rows_n"],
        "channel_red": score["channel"]["verdict"]["red"],
    }


@scheduled_job(
    trigger="cron",
    operation="mainline_entry_score",  # 字面量(守卫按源码文本解析 · = TASK_ID)
    trading_day_only=False,
    day_of_week="sun",
    hour=18,
    minute=50,
    misfire_grace_time=3600,
)
def job_mainline_entry_score() -> dict[str, Any]:
    """周日 18:50 · 主线页次日开盘入场读数 + 高潮龙头通道记分(DEC-253 · 周会 19:30 前)."""
    try:
        return run_score()
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"{TASK_ID} · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="主线页次日开盘入场读数 + 高潮龙头通道记分(DEC-253)")
    ap.add_argument("--date", type=_dt.date.fromisoformat)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    print(json.dumps(run_score(a.date, dry_run=a.dry_run), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
