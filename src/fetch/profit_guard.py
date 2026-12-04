"""浮盈保护 · 只抬结构止损 · 盘中刷新 + 19:05 收盘补一次 · 0 LLM(DEC-278 ④ 定参 · 12-03 B-8 ⑤ #1407 改形)

⚠️ DEC-278 ④ 钦定(2026-10-09 · 激活线 / ATR 倍数 / 成本地板 / 盘中高点定参)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-278-checkup-officer-1009-intraday-exec-cap-buy-only-2026-10-09.md 与
docs/audits/INTRADAY-REPORT-2026-10-09.md §8(回测表)· docs/audits/SELL-SIDE-REVIEW-2026-10-09.md §3 / §5

## 治什么

XXXXXX 顶部盘中 475(N)时唯一上行可执行卖腿是 525(N 上方 · 峰后才定);贴近顶部的保护位只是
观察档、每天只在 19:05 算一次、峰值取不到盘中针;XXXXXX 07-01 顶部(N 盘中)时 0 条卖腿。
⇒ 「小涨后回落」在机械层没有任何可执行载体,裁决只能等峰后第 N 天的庭。

## 规则(一句话 · 现行)

本持仓周期浮盈峰值(**盘中真实高点**)≥ 成本 ×(1 + `PROFIT_GUARD_ACTIVATE_PCT`)⇒ 保护位 = `max(峰值 ×(1 − k × ATR20%), 成本)`,
**把这只票执行官写的结构止损腿(`conditional_exit`)往上抬到它**(只升不降 · `_lift_structure_stop`)—— 不另成一条生效止损
(一仓的生效止损只有结构止损 + 灾难止损两条 · `stop.two_kinds`)。盘中 5 分钟全量扫描用 1 分钟 K 线刷新(`trigger_scan`),
19:05 再按日线补一次(次日 09:27 竞价即可核)。

🪦 原 R1「卖一半」腿(DEC-278 ④ · executable · 机器建单 · 残仓保护位让位 · 迁移撤腿 / 上移 / 改标签那一族)12-03 B-8 ⑤ 起
不再挂(每拍撤本周期还挂着的旧 R1 腿 · `LIFT_ONLY_REASON`),那一族函数与 `PROFIT_GUARD_SPLIT` DEC-342 死件确认删(12-03 ·
推翻 DEC-278 ④「卖一半」那一半 · 定参那一半照用)。腿名 / 武装身份常量 `PROFIT_GUARD_LEG` / `ARMED_BY` 留着认旧行。

## 参数(全历史回测 · 报告 §8 · S1 真实持仓 + S2e 庭可执行买腿 n=48)

| 选择 | 依据(配对差 · W40) |
|---|---|
| 激活线 3% | 3% / k2.0 = +2.54pp(t3.1)vs 5% / k2.0 = +1.91 · 5% / k1.5(上午建议值)= +1.11 |
| k = 2.0 | 1.0 / 1.5 被噪声洗出(噪声触发率 28% / 23% → 19%)|
| 峰值 = 盘中高点 · 触发 = 盘中 | 换成收盘峰 + 收盘触发(≈ 原 19:05 口径)只剩 +0.85 |
| 成本地板 on | 回测 BE(激活后只守成本)已拿到大部分效应(+2.05)⇒ 钱来自「涨过就不许亏回成本」|

## 不回退的既有口径

- **DEC-274 B / 修复项 7「水下不套地板」**:只在**价格仍在保护位上方**时抬;周期内已经跌穿过(含部署前)⇒ 不抬
  (那一刻已经过去,抬上去 = 开盘就卖在水下 —— 正是 DEC-213 §6 否掉的「线在价上 ⇒ 每扫必响」形态)。
- 没有活的结构止损腿 ⇒ 不另建(只出读数 `no_structure_leg`);现价读不到 ⇒ 不抬、读数写在那条腿上(`lift_skipped`)。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db import trigger_ledger as tl_db

logger = get_logger("fetch")

#: 🔴 激活线(浮盈峰值相对成本)· 回测 §8:3% 优于 5% / 8%(判据五件见 `scripts/seed_constant_registry.py`)
PROFIT_GUARD_ACTIVATE_PCT = 0.03
#: 🔴 保护位距峰值的 ATR20 倍数 · 回测 §8:2.0 优于 1.0 / 1.5(噪声触发率 28% / 23% → 19%)
PROFIT_GUARD_ATR_K = 2.0
#: 腿名 / 武装身份 / 出场结构角色(三者同名 · 读方按 `mechanical_checks.exit_structure.role` 认)
PROFIT_GUARD_LEG = "profit_guard"
ARMED_BY = "profit_guard"
_CN = timezone(timedelta(hours=8))


def compute_profit_guard(
    peak: float | None,
    cost: float | None,
    atr_pct: float | None,
    *,
    activate_pct: float = PROFIT_GUARD_ACTIVATE_PCT,
    k: float = PROFIT_GUARD_ATR_K,
) -> float | None:
    """保护位 · 未激活 / 缺输入 ⇒ None · 纯函数.

    `atr_pct` 是百分数(5.7 = 5.7%,与 `position_guard._fetch_atr_pct` 同口径);取不到 ⇒ 只剩成本地板。
    """
    if peak is None or cost is None or cost <= 0 or peak <= 0:
        return None
    if peak < cost * (1.0 + activate_pct):
        return None
    trail = peak * (1.0 - k * atr_pct / 100.0) if atr_pct is not None and atr_pct > 0 else None
    return round(max(trail if trail is not None else cost, cost), 4)


@dataclass
class PeakPath:
    """本周期逐日路径(只含入场日之后、今天之前的已收盘日)+ 峰值."""

    peak: float | None = None
    #: (日期, 当日最高, 当日最低, 当日开始前的峰值) —— 「部署前 / 停机期间是否已经跌穿过」用
    days: list[tuple[date, float, float, float | None]] = field(default_factory=list)
    source: str = ""


def _entry_dt(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        dt = raw
    else:
        try:
            dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(_CN).replace(tzinfo=None)
    return dt


def _bar_high_after(bars: list[dict[str, Any]], since: datetime | None) -> float | None:
    since_s = since.strftime("%Y-%m-%d %H:%M:%S") if since is not None else ""
    vals: list[float] = []
    for b in bars or []:
        if since_s and str(b.get("datetime") or "") <= since_s:
            continue
        raw = b.get("high")
        if raw is None:
            continue
        try:
            v = float(raw)
        except (TypeError, ValueError):
            continue
        if v > 0:
            vals.append(v)
    return max(vals) if vals else None


def cycle_peak_path(
    conn: psycopg.Connection[Any],
    code: str,
    *,
    entry: datetime,
    today: date,
    window_from: date | None = None,
    today_bars: list[dict[str, Any]] | None = None,
    live: float | None = None,
) -> PeakPath:
    """本持仓周期的浮盈峰值(盘中真实高点)· 无状态重算.

    - 入场日:只认**成交时刻之后**的 1 分钟高点(`intraday_bars_daily`);时刻未知(00:00 落账)/ 无分钟线 ⇒ 只认当日收盘
      (保守:成交前的高点不是这笔仓的浮盈)。
    - 入场日之后的已收盘日:日线最高(= 当日盘中真实高点)。
    - 今天(盘中):`today_bars` 的 1 分钟高点(入场在今天 ⇒ 只看成交之后);没有 bar ⇒ 现价;收盘后由日线覆盖。
    - `window_from`(持有期内除权日)⇒ 只看该日起(之前的价与成本不同基)。
    """
    entry_day = entry.date()
    timed = entry.time() != time(0, 0)
    lo = max(entry_day, window_from) if window_from else entry_day
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date, high::float AS h, low::float AS l, close::float AS c FROM daily_quotes "
            "WHERE code = %s AND trade_date >= %s AND trade_date <= %s AND high IS NOT NULL ORDER BY trade_date",
            (code, lo, today),
        )
        rows = [dict(r) for r in cur.fetchall()]
    path = PeakPath()
    peak: float | None = None
    src: list[str] = []
    peak_src: str | None = None

    def _bump(v: float, label: str) -> None:
        nonlocal peak, peak_src
        if peak is None or v > peak:
            peak_src = label
        peak = max(peak or 0.0, v)

    for r in rows:
        d = r["trade_date"]
        if d == entry_day:
            h = None
            if timed:
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT max(high)::float AS h FROM intraday_bars_daily WHERE code = %s AND trade_date = %s "
                        "AND granularity = '1min' AND bar_time > %s",
                        (code, d, entry.time()),
                    )
                    h = (cur.fetchone() or {}).get("h")
            if h is None and d == today and today_bars:
                h = _bar_high_after(today_bars, entry if timed else None)
            lab = "入场日成交后分钟高" if h is not None else "入场日收盘"
            src.append(lab)
            h = h if h is not None else r["c"]
            _bump(float(h), lab)
            continue
        if d == today and today_bars is not None:
            break  # 盘中:今天走 bar,不读(可能是昨夜残留 / 不完整的)日线
        path.days.append((d, float(r["h"]), float(r["l"]), peak))
        _bump(float(r["h"]), f"{d:%m-%d} 日线高点")
    if today >= lo and today != entry_day:
        if today_bars:
            h = _bar_high_after(today_bars, None)
            if h is not None:
                _bump(h, "今日分钟高")
                src.append("今日分钟高")
        elif live is not None and not any(r["trade_date"] == today for r in rows):
            _bump(float(live), "今日现价")
            src.append("今日现价")
    elif today == entry_day and today_bars:
        h = _bar_high_after(today_bars, entry if timed else None)
        if h is not None:
            _bump(h, "今日成交后分钟高")
            src.append("今日成交后分钟高")
    path.peak = round(peak, 4) if peak else None
    path.source = peak_src or "+".join(dict.fromkeys(src)) or "日线高点"
    return path


def breached_before_today(
    path: PeakPath, cost: float, atr_pct: float | None, *, activate_pct: float, k: float
) -> date | None:
    """入场日之后、今天之前,若按本规则这条腿**本该已经响过** ⇒ 返那一天(部署前 / 停机期间错过的,不补挂)."""
    for d, _h, low, peak_before in path.days:
        stop = compute_profit_guard(peak_before, cost, atr_pct, activate_pct=activate_pct, k=k)
        if stop is not None and low <= stop:
            return d
    return None


_HOLDINGS_SQL = """
SELECT h.code, h.account_id, h.cost_price::float AS cost, h.quantity_shares::float AS shares,
       h.current_price::float AS live, h.direction,
       COALESCE(h.cycle_opened_at, h.first_added_at) AS cycle_open, h.last_buy_date
FROM holdings h
WHERE h.closed_at IS NULL AND h.account_id = ANY(%(accts)s)
  AND COALESCE(h.quantity_shares, 0) > 0 AND COALESCE(h.direction, 'long') = 'long'
"""


def refresh_profit_guards(
    conn: psycopg.Connection[Any],
    *,
    today_bars: dict[str, list[dict[str, Any]]] | None = None,
    prices: dict[str, float] | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """逐只持仓:激活 ⇒ 首挂 / 只升不降地上移 R1 腿 · 返如实回执(不抛 · 单票失败隔离).

    `today_bars` 为 None ⇒ 收盘后口径(今天也读日线)· 盘中扫描传 `{code: [1 分钟 bar]}`(可缺码 ⇒ 退回现价)。
    """
    from src.db.accounts import list_system_managed_account_ids
    from src.fetch.position_guard import _ex_cost_ratio, _fetch_atr_pct, _latest_ex_date

    today = today or today_cn()
    out: dict[str, Any] = {
        "date": today.isoformat(),
        "armed": [],
        "raised": [],
        "kept": [],
        "not_active": [],
        "skipped": [],
    }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_HOLDINGS_SQL, {"accts": list(list_system_managed_account_ids())})
        holdings = [dict(r) for r in cur.fetchall()]
    for h in holdings:
        code = str(h["code"])
        try:
            with conn.transaction():
                res = _refresh_one(
                    conn,
                    h,
                    today=today,
                    bars=(today_bars or {}).get(code) if today_bars is not None else None,
                    intraday=today_bars is not None,
                    live=(prices or {}).get(code) or h.get("live"),
                    ex_helpers=(_latest_ex_date, _ex_cost_ratio, _fetch_atr_pct),
                )
        except Exception as e:  # noqa: BLE001 · 单票失败隔离 · 不拖垮扫描
            # 🔴 2026-10-11 全量复审 ⑩:warning 不进 errors.db ⇒ 某只持仓的 R1 静默没挂 / 没上移、18:20 日报看不见 ⇒ 升 error
            logger.error(
                f"profit_guard · {code} 刷新失败(本轮跳过)· {type(e).__name__}: {e!s:.160}"
            )
            res = ("skipped", {"code": code, "why": f"error:{type(e).__name__}"})
        out[res[0]].append(res[1])
    if out["armed"] or out["raised"]:
        logger.info(
            f"profit_guard · armed={[x['code'] for x in out['armed']]} raised={[x['code'] for x in out['raised']]}"
        )
    return out


def _refresh_one(
    conn: psycopg.Connection[Any],
    h: dict[str, Any],
    *,
    today: date,
    bars: list[dict[str, Any]] | None,
    intraday: bool,
    live: float | None,
    ex_helpers: tuple[Any, Any, Any],
) -> tuple[str, dict[str, Any]]:
    code = str(h["code"])
    cost = h.get("cost")
    entry = _entry_dt(h.get("cycle_open"))
    if cost is None or cost <= 0 or entry is None:
        return "skipped", {"code": code, "why": "no_cost_or_cycle_open"}
    latest_ex_date, ex_cost_ratio, fetch_atr_pct = ex_helpers
    ex_iso = latest_ex_date(conn, code, today.isoformat())
    window_from: date | None = None
    cost_cmp = float(cost)
    if ex_iso is not None and entry.date().isoformat() < ex_iso <= today.isoformat():
        ratio = ex_cost_ratio(conn, code, entry.date().isoformat(), today.isoformat())
        if ratio is None:
            return "skipped", {"code": code, "why": f"held_through_ex_{ex_iso}_no_ratio"}
        cost_cmp = float(cost) * ratio
        window_from = date.fromisoformat(ex_iso)
    path = cycle_peak_path(
        conn,
        code,
        entry=entry,
        today=today,
        window_from=window_from,
        today_bars=(bars or []) if intraday else None,
        live=live,
    )
    atr = fetch_atr_pct(conn, code)
    stop = compute_profit_guard(path.peak, cost_cmp, atr)
    if stop is None:
        return "not_active", {"code": code, "peak": path.peak, "cost": round(cost_cmp, 4)}
    # 🔴 全盘复盘 12-03 B-8 ⑤(#1407):浮盈保护只把**结构止损**往上抬,不另成一条生效止损(不再挂 R1 卖一半腿)
    return _lift_structure_stop(
        conn, code=code, stop=stop, path=path, cost_cmp=cost_cmp, atr=atr, live=live
    )


#: 🔴 B-8 ⑤:这只票此刻活着的结构止损腿(成交钩子挂的 `conditional_exit` · 次一交易日生效的也算 —— 抬价不碍生效日)
_STRUCT_LEG_SQL = """
SELECT trigger_id, value::float AS value, stop_price::float AS stop_price FROM trigger_ledger
WHERE code = %(c)s AND leg = 'conditional_exit' AND status IN ('armed', 'pending_arm')
ORDER BY value DESC NULLS LAST, trigger_id DESC
"""
#: 本周期还挂着的旧 R1 卖一半腿(B-8 ⑤ 起不再另成一条生效止损 ⇒ 撤)
_OLD_R1_LIVE_SQL = """
SELECT trigger_id FROM trigger_ledger
WHERE code = %(c)s AND armed_by = %(ab)s AND status IN ('armed', 'pending_arm')
"""
#: 浮盈保护这一拍读不到现价 ⇒ 不抬 · 读数一句(评审 money S4)
LIFT_PRICE_UNKNOWN = "现价缺 · 本拍未抬"
#: 撤旧 R1 腿的理由(≥20 字 · 审计认它)
LIFT_ONLY_REASON = (
    "浮盈保护改为只抬结构止损(全盘复盘 12-03 B-8 ⑤ · #1407)· 不另成一条生效止损 ⇒ 旧 R1 卖一半腿撤"
)


# rule:stop.two_kinds
def _lift_structure_stop(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    stop: float,
    path: PeakPath,
    cost_cmp: float,
    atr: float | None,
    live: float | None,
) -> tuple[str, dict[str, Any]]:
    """浮盈保护位 `stop` ⇒ 把这只票的结构止损腿往上抬到它(只升不降 · B-8 ⑤ · #1407)⇒ (raised / kept / skipped, 回执).

    - 旧 R1 卖一半腿(本周期还挂着)⇒ 撤(`LIFT_ONLY_REASON`)—— 一仓的生效止损只有执行官写的那条结构止损(+ 灾难止损)
    - 没有活的结构止损腿 ⇒ 不另建(`no_structure_leg` · 只出读数)
    - 保护位 ≤ 结构止损 ⇒ 不动(`kept`)
    - 此刻价已在保护位下方 / 周期内已经跌穿过 ⇒ 不抬(抬上去 = 立刻到价 · 「水下不套地板」同一条 · DEC-274 B)
    - 改价走 `trigger_ledger.update_armed_field`(审计进 confirm)· 同腿 `stop_price` 原等于旧价的一并改 · mc 记 `lifted_by_profit_guard`
    """
    import json as _json

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_OLD_R1_LIVE_SQL, {"c": code, "ab": ARMED_BY})
        old_r1 = [int(r["trigger_id"]) for r in cur.fetchall()]
        cur.execute(_STRUCT_LEG_SQL, {"c": code})
        legs = [dict(r) for r in cur.fetchall()]
    for tid in old_r1:
        tl_db.disarm(conn, trigger_id=tid, reason=LIFT_ONLY_REASON)
    base = {"code": code, "stop": round(stop, 4), "peak": path.peak, "retired_r1": old_r1}
    if not legs:
        return "skipped", {**base, "why": "no_structure_leg"}
    top = legs[0]
    tid, old = int(top["trigger_id"]), float(top["value"] or 0.0)
    if stop <= old + 1e-9:
        return "kept", {**base, "trigger_id": tid, "value": old}
    if live is None:
        # 🔴 评审 money S4(12-04 主会话裁定):现价读不到 ⇒ 不抬(此刻价可能已在保护位下方 · 抬上去 = 立刻到价)· 不静默 ——
        #   读数写在这条结构止损腿上(`mechanical_checks.lift_skipped` · 卡面 / 面板读腿时可见)· 下一拍再抬
        import json as _json

        with conn.cursor() as cur:
            cur.execute(
                "UPDATE trigger_ledger SET mechanical_checks = jsonb_set(COALESCE(mechanical_checks, '{}'::jsonb), "
                "'{lift_skipped}', %(v)s::jsonb, true) WHERE trigger_id = %(tid)s",
                {
                    "tid": tid,
                    "v": _json.dumps(
                        {
                            "why": LIFT_PRICE_UNKNOWN,
                            "candidate": round(float(stop), 3),
                            "peak": path.peak,
                        },
                        ensure_ascii=False,
                    ),
                },
            )
        return "skipped", {
            **base,
            "trigger_id": tid,
            "why": "price_unknown",
            "note": LIFT_PRICE_UNKNOWN,
        }
    if float(live) <= stop + 1e-9:
        return "skipped", {**base, "trigger_id": tid, "why": "price_below_guard_now"}
    missed = breached_before_today(
        path, cost_cmp, atr, activate_pct=PROFIT_GUARD_ACTIVATE_PCT, k=PROFIT_GUARD_ATR_K
    )
    if missed is not None:
        return "skipped", {**base, "trigger_id": tid, "why": f"missed_breach_{missed.isoformat()}"}
    new = round(float(stop), 3)
    tl_db.update_armed_field(
        conn,
        trigger_id=tid,
        reason=(
            f"浮盈保护抬结构止损 {old} → {new}(峰值 {path.peak} · {path.source} · 保护位 = max(峰值 ×(1 − "
            f"{PROFIT_GUARD_ATR_K:g} × ATR20 {atr}%), 成本 {round(cost_cmp, 4)})· 只升不降 · B-8 ⑤ · #1407)"
        ),
        new_value=new,
    )
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE trigger_ledger SET stop_price = CASE WHEN stop_price IS NULL OR stop_price = %(old)s "
            "THEN %(new)s ELSE stop_price END, mechanical_checks = jsonb_set(COALESCE(mechanical_checks, "
            "'{}'::jsonb), '{lifted_by_profit_guard}', %(tr)s::jsonb, true) WHERE trigger_id = %(tid)s",
            {
                "old": old,
                "new": new,
                "tid": tid,
                "tr": _json.dumps(
                    {"from": old, "to": new, "peak": path.peak, "source": path.source},
                    ensure_ascii=False,
                ),
            },
        )
    return "raised", {**base, "trigger_id": tid, "from": old, "to": new}


def run_profit_guard_eod() -> dict[str, Any]:
    """19:05 收盘后口径补一次(今天读日线高点)· 让当天激活的腿在次日 09:27 竞价就能核."""
    from src.db.pool import db_session

    with db_session() as conn:
        res = refresh_profit_guards(conn, today_bars=None, today=today_cn())
    logger.info(
        f"profit_guard_eod · armed={[x['code'] for x in res['armed']]} raised={[x['code'] for x in res['raised']]} "
        f"kept={[x['code'] for x in res['kept']]} not_active={[x['code'] for x in res['not_active']]} "
        f"skipped={[(x['code'], x.get('why')) for x in res['skipped']]} at {now_cn():%H:%M}"
    )
    return res
