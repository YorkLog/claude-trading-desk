"""夜里结算(重大修复 W3 第 5 组 · W0-SPEC §1.6 末 · 设计稿 §14.6 H2 · 表 `card_judgement.settlement` · DEC-338).

## 它是什么

夜里写给白天的判断栏(`card_judgement`)里的机器可判条件 —— 线卡 `strong_if` / `weak_if`、票卡复核点 `review_point`(改名前叫 `dead_line`)—— 在服务日收盘后
逐条对当天的 `line_tick_5min` / `line_member_tick` 判 **成立 `met` / 不成立 `not_met` / 判不出 `unknown`**,写回 `settlement`。
另出三个读数进次日市场卡(`put_market_readings` · 由夜版卡构建时调):
① 延续读数:昨夜判强(`attack=true`)的线今天进没进主线页前十;② 底图覆盖率:今天最强的线(与机会账同一口径)昨夜有没有线卡、
线内角色(夜里写的龙头)认没认对;③ 盘中归属对收盘归属的一致率(成员表每一拍的 `line_key` 对主线页收盘归属)。

**只念读数**:不产买卖判断、不改任何规则与阈值、不往台账登到期裁定;判不出照写判不出,不当不成立。

## 判法(纯函数 `evaluate`)

- 写了时刻 `@HH:MM` ⇒ 取不晚于那一刻的最近一拍(`09:25` = 竞价那一拍 · 票的竞价那一拍取全市场快照的竞价行,只有涨幅一格);那一拍离指定时刻超过这个键在读数字典里的保鲜分钟数
  (只数连续竞价时段)⇒ 判不出(那一拍没跑);那一拍那一格是空 ⇒ 判不出。
- 没写时刻 ∧ 数值 / 形态标记 = 当天任一拍成立即成立:有一拍成立 ⇒ 成立(记最早那一拍);没有一拍成立 ∧ 当天每一拍(以表里当天出现过的拍为准)都有数 ⇒
  不成立;没有一拍成立 ∧ 有拍缺数或缺行 ⇒ 判不出。
- 没写时刻 ∧ **状态型**(值是状态词 / 代码 / 角色 · 字典单位 `n/a`)= 按**收盘那一拍**判(取当天最后一次读到数的那一拍;它离收盘那一拍
  超过保鲜 ⇒ 判不出),结果另带 `first_met_at`(当天第一次成立的时刻)· `met_ticks` / `n_ticks`(成立了几拍 / 共几拍)· `basis='close_tick'`
  (台账 #1325:状态不是「发生过」的事 · 开盘十分钟成立过的状态不算当天成立)。
"""

from __future__ import annotations

import json
import operator
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

MET, NOT_MET, UNKNOWN = "met", "not_met", "unknown"
#: 状态型读数的单位(值是状态词 / 代码 / 角色 · 读数字典 `unit`)—— 没写时刻的条件按收盘那一拍判(台账 #1325);
#: 数值与形态标记(`bool` · 出没出过这个形态)仍按「当天任一拍成立即成立」
STATE_UNITS: frozenset[str] = frozenset({"n/a"})
#: 结算结果里的口径标记:按收盘那一拍判的状态型条件
BASIS_CLOSE_TICK = "close_tick"
#: 主线页前几名算「进了前十」(与夜版线卡同一个数 · 只此一处 `object_cards.NIGHT_LINE_PAGE_ROWS`)
from src.fetch.object_cards import NIGHT_LINE_PAGE_ROWS as TOP_PAGE_ROWS  # noqa: E402

#: 那一拍离指定时刻多远算「那一拍没跑」:取不到字典保鲜分钟数时用它(5 分钟一拍 + 余量 · 与 `desk_floors.LINE_SNAPSHOT_STALE_MIN` 同值)
DEFAULT_TICK_FRESH_MIN = 12
_OPS: dict[str, Callable[[Any, Any], bool]] = {
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "==": operator.eq,
    "!=": operator.ne,
}


def _cn(x: datetime) -> datetime:
    return x.replace(tzinfo=_CN_TZ) if x.tzinfo is None else x.astimezone(_CN_TZ)


def _val(raw: Any, unit: str) -> Any:
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        raw = float(raw)
    if unit == "bool" and isinstance(raw, str):
        low = raw.strip().lower()
        return True if low == "yes" else False if low == "no" else None
    if isinstance(raw, str) and unit not in ("n/a", "time_of_day"):
        try:
            return float(raw)
        except ValueError:
            return None
    return raw


def _cmp(v: Any, op: str, want: Any) -> bool | None:
    try:
        if isinstance(v, str) and isinstance(want, str):
            return _OPS[op](v.strip().lower(), want.strip().lower())
        return _OPS[op](v, want)
    except TypeError:
        return None


def evaluate(
    cond: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    grid: Sequence[datetime],
    d: date,
) -> dict[str, Any]:
    """一条编好的条件对一天的行判(纯函数)· rows = 这个对象当天的行(带 tick_ts · 可带 tick_kind)· grid = 当天出现过的常规拍."""
    from src.core import reading_dictionary as rd
    from src.mcp_shared.trading_session import session_minutes_between

    col, unit, op, want = str(cond["column"]), str(cond.get("unit")), str(cond["op"]), cond["value"]
    fresh = rd.fresh_minutes(str(cond["key"])) or DEFAULT_TICK_FRESH_MIN
    at = cond.get("at")
    base = {"text": cond.get("text"), "key": cond.get("key")}
    if at:
        hh, mm = (int(x) for x in str(at).split(":"))
        at_dt = datetime.combine(d, time(hh, mm), tzinfo=_CN_TZ)
        if str(at) == "09:25":
            cand = [r for r in rows if str(r.get("tick_kind") or "regular") == "auction"] or [
                r for r in rows if _cn(r["tick_ts"]) <= at_dt + timedelta(seconds=59)
            ]
        else:
            cand = [
                r
                for r in rows
                if str(r.get("tick_kind") or "regular") == "regular"
                and _cn(r["tick_ts"]) <= at_dt + timedelta(seconds=59)
            ]
        if not cand:
            return {
                **base,
                "result": UNKNOWN,
                "why": f"{at} 之前没有这一条的拍(数据缺 ⇒ 判不出,不是不成立)",
            }
        r = max(cand, key=lambda x: _cn(x["tick_ts"]))
        ts = _cn(r["tick_ts"])
        if str(at) != "09:25" and session_minutes_between(ts, at_dt) > fresh:
            return {
                **base,
                "result": UNKNOWN,
                "tick": ts.isoformat(),
                "why": f"离 {at} 最近的一拍是 {ts:%H:%M}(超过保鲜 {fresh} 分钟 ⇒ 那一拍没跑)",
            }
        v = _val(r.get(col), unit)
        if v is None:
            return {
                **base,
                "result": UNKNOWN,
                "tick": ts.isoformat(),
                "why": "那一拍这一格数不出(缺 ⇒ 判不出)",
            }
        ok = _cmp(v, op, want)
        if ok is None:
            return {
                **base,
                "result": UNKNOWN,
                "tick": ts.isoformat(),
                "value": v,
                "why": "值与条件比不了",
            }
        return {**base, "result": MET if ok else NOT_MET, "tick": ts.isoformat(), "value": v}
    reg = {_cn(r["tick_ts"]): r for r in rows if str(r.get("tick_kind") or "regular") == "regular"}
    if not reg:
        return {**base, "result": UNKNOWN, "why": "当天没有这一条的行(数据缺 ⇒ 判不出)"}
    if unit in STATE_UNITS:
        return _evaluate_state_at_close(base, reg, grid, col, unit, op, want, fresh)
    gaps = 0
    for ts in sorted(set(grid) | set(reg)):
        hit = reg.get(ts)
        v = _val(hit.get(col), unit) if hit is not None else None
        if v is None:
            gaps += 1
            continue
        ok = _cmp(v, op, want)
        if ok is None:
            gaps += 1
            continue
        if ok:
            return {**base, "result": MET, "tick": ts.isoformat(), "value": v}
    if gaps:
        return {
            **base,
            "result": UNKNOWN,
            "why": f"没有一拍成立,但有 {gaps} 拍缺数 / 缺行(判不出,不是不成立)",
        }
    return {**base, "result": NOT_MET, "n_ticks": len(reg)}


def _evaluate_state_at_close(
    base: Mapping[str, Any],
    reg: Mapping[datetime, Mapping[str, Any]],
    grid: Sequence[datetime],
    col: str,
    unit: str,
    op: str,
    want: Any,
    fresh: int,
) -> dict[str, Any]:
    """状态型条件(值是状态词 / 代码 / 角色)没写时刻 ⇒ 按**收盘那一拍**判(台账 #1325).

    「线状态 == 待分流」「龙头 == 某票」这类话说的是一个状态,不是一件发生过的事:按「当天任一拍成立就算成立」判,
    开盘十分钟当过龙头、之后被改归别的线的票也记成成立(11-24 PCB 线「龙头 == 002579」:只在 09:31 ~ 09:40 成立),
    同一条线的「算强」「算坏」同一天都成立、看不出先后。结果里另带当天**第一次成立的时刻**与成立了几拍,先后看得见。
    """
    from src.mcp_shared.trading_session import session_minutes_between

    ticks = sorted(set(grid) | set(reg))
    seen: list[tuple[datetime, bool]] = []
    for ts in ticks:
        hit = reg.get(ts)
        v = _val(hit.get(col), unit) if hit is not None else None
        ok = _cmp(v, op, want) if v is not None else None
        if ok is not None:
            seen.append((ts, ok))
    extra: dict[str, Any] = {"basis": BASIS_CLOSE_TICK, "n_ticks": len(ticks)}
    met = [ts for ts, ok in seen if ok]
    if met:
        extra["first_met_at"] = met[0].isoformat()
        extra["met_ticks"] = len(met)
    if not seen:
        return {**base, **extra, "result": UNKNOWN, "why": "当天每一拍这一格都数不出(缺 ⇒ 判不出)"}
    last_ts, last_ok = seen[-1]
    if session_minutes_between(last_ts, ticks[-1]) > fresh:
        return {
            **base,
            **extra,
            "result": UNKNOWN,
            "tick": last_ts.isoformat(),
            "why": f"最后一次读到数是 {last_ts:%H:%M},离收盘那一拍 {ticks[-1]:%H:%M} 超过保鲜 {fresh} 分钟(判不出,不是不成立)",
        }
    hit = reg[last_ts]
    return {
        **base,
        **extra,
        "result": MET if last_ok else NOT_MET,
        "tick": last_ts.isoformat(),
        "value": _val(hit.get(col), unit),
    }


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


# rule:court.hard_fact_and_thesis
def settle(conn: Any, service_date: date, as_of: datetime) -> dict[str, Any]:
    """服务日那一天的全部判断栏逐条结算(截至 as_of 的纯函数 · 写回 settlement · 不提交)· 返 {n, by_result}."""
    from src.db.card_judgement import list_judgements

    d = service_date
    js = list_judgements(conn, service_date=d, as_of=as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        grid = [
            _cn(r["tick_ts"])
            for r in _all(
                cur,
                "SELECT DISTINCT tick_ts FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' AND tick_ts <= %s",
                (d, as_of),
            )
        ]
        mgrid = [
            _cn(r["tick_ts"])
            for r in _all(
                cur,
                "SELECT DISTINCT tick_ts FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s",
                (d, as_of),
            )
        ]
        line_keys = sorted(
            {str(j["object_key"]) for j in js if j["kind"] == "line"}
            | {
                str(j["fields"].get("line_key"))
                for j in js
                if j["kind"] == "stock" and j["fields"].get("line_key")
            }
        )
        codes = sorted({str(j["object_key"]) for j in js if j["kind"] == "stock"})
        lrows: dict[str, list[dict[str, Any]]] = {}
        for r in _all(
            cur,
            "SELECT * FROM line_tick_5min WHERE trade_date = %s AND tick_ts <= %s AND line_key = ANY(%s) ORDER BY tick_ts",
            (d, as_of, line_keys),
        ):
            lrows.setdefault(str(r["line_key"]), []).append(r)
        mrows: dict[str, list[dict[str, Any]]] = {}
        for r in _all(
            cur,
            "SELECT * FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s AND code = ANY(%s) ORDER BY tick_ts",
            (d, as_of, codes),
        ):
            mrows.setdefault(str(r["code"]), []).append(r)
        # 台账 #1349:成员表没有竞价那一拍(每天第一拍 09:31)⇒ 票的条件写 `@09:25` 时拿全市场快照的竞价行顶上
        #   (只有竞价行里有的列判得出 · `card_judgement.STOCK_AUCTION_COLS` · 与持仓次日预期表的结算同一取法)
        if codes:
            for r in _all(
                cur,
                "SELECT DISTINCT ON (code) code, tick_ts, 'auction' AS tick_kind, pct_change "
                "FROM market_snapshot_5min WHERE trade_date = %s AND code = ANY(%s) AND tick_kind = 'auction' "
                "ORDER BY code, tick_ts DESC",
                (d, codes),
            ):
                mrows.setdefault(str(r["code"]), []).insert(0, r)
    by_result: dict[str, int] = {MET: 0, NOT_MET: 0, UNKNOWN: 0}
    for j in js:
        f = j["fields"] or {}
        out: dict[str, Any] = {
            "data_date": d.isoformat(),
            "settled_as_of": as_of.isoformat(timespec="seconds"),
        }
        # rule:night.review_point · 票卡复核点(改名前叫 dead_line「论点死线」)· 旧行只有 dead_line 的照读
        names = ("strong_if", "weak_if") if j["kind"] == "line" else ("review_point",)
        for name in names:
            res = []
            conds = (
                f.get(name)
                if name != "review_point"
                else (f.get("review_point") or f.get("dead_line"))
            )
            for c in conds or []:
                if j["kind"] == "line" or str(c.get("key", "")).startswith("line."):
                    lk = (
                        str(j["object_key"])
                        if j["kind"] == "line"
                        else str(f.get("line_key") or "")
                    )
                    rows = lrows.get(lk, [])
                    g = grid
                else:
                    rows = mrows.get(str(j["object_key"]), [])
                    g = mgrid  # 票的拍以成员表当天出现过的拍为准(盯盘面才有成员行)
                e = evaluate(c, rows, g, d)
                by_result[e["result"]] = by_result.get(e["result"], 0) + 1
                res.append(e)
            out[name] = res
        if j["kind"] == "stock":
            # 读口两个键都出(先加后删):改名前的读方(周会读数 · 庭自评 · 终稿卡)读 dead_line,同一份
            out["dead_line"] = out.get("review_point") or []
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE card_judgement SET settlement = %s::jsonb, settled_at = %s "
                "WHERE service_date = %s AND kind = %s AND object_key = %s",
                (
                    json.dumps(out, ensure_ascii=False, default=str),
                    as_of,
                    d,
                    j["kind"],
                    j["object_key"],
                ),
            )
    return {"service_date": d.isoformat(), "n": len(js), "by_result": by_result}


# ── 三个读数(进次日市场卡)────────────────────────────────────────────


def attack_continuation(conn: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """昨夜判强(线卡 attack=true · 服务 d)的线,今天(d)进没进主线页前十 · {n_attack, n_in_top10, lines}."""
    from src.db.card_judgement import list_judgements

    att = [
        j
        for j in list_judgements(conn, service_date=d, kind="line", as_of=as_of)
        if (j["fields"] or {}).get("attack") is True
    ]
    with conn.cursor(row_factory=dict_row) as cur:
        ranks = {
            str(r["cluster_key"]): int(r["rank"])
            for r in _all(
                cur,
                "SELECT cluster_key, rank FROM market_mainline_daily WHERE trade_date = %s AND created_at <= %s",
                (d, as_of),
            )
        }
    lines = [
        {"line_key": j["object_key"], "page_rank": ranks.get(str(j["object_key"]))} for j in att
    ]
    n_in = sum(1 for x in lines if x["page_rank"] is not None and x["page_rank"] <= TOP_PAGE_ROWS)
    return {"n_attack": len(att), "n_in_top10": n_in, "page_rows": len(ranks), "lines": lines}


def base_map_coverage(conn: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """今天最强的线(机会账同一口径)昨夜有没有线卡 · 夜里写的龙头对不对(对收盘那一拍的龙头)."""
    from src.db.card_judgement import list_judgements
    from src.fetch.opportunity_ledger import _ticks, strongest_set

    with conn.cursor(row_factory=dict_row) as cur:
        ticks = _ticks(cur, d, as_of)
    lines, _ranks = strongest_set(conn, d, ticks)
    with conn.cursor(row_factory=dict_row) as cur:
        have = {
            str(r["object_key"])
            for r in _all(
                cur,
                "SELECT object_key FROM object_card_night WHERE service_date = %s AND kind = 'line' AND built_at <= %s",
                (d, as_of),
            )
        }
        lead = {
            str(r["line_key"]): r.get("leader_code")
            for r in _all(
                cur,
                "SELECT DISTINCT ON (line_key) line_key, leader_code FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' "
                "AND tick_ts <= %s AND line_key = ANY(%s) ORDER BY line_key, tick_ts DESC",
                (d, as_of, lines),
            )
        }
    judged = {
        str(j["object_key"]): j["fields"] or {}
        for j in list_judgements(conn, service_date=d, kind="line", as_of=as_of)
    }
    rows = []
    n_role, n_hit = 0, 0
    for k in lines:
        roles = judged.get(k, {}).get("roles") or []
        night_leaders = [
            str(r["code"]) for r in roles if isinstance(r, Mapping) and r.get("role") == "leader"
        ]
        actual = lead.get(k)
        hit = None
        if night_leaders and actual:
            n_role += 1
            hit = str(actual) in night_leaders
            n_hit += int(hit)
        rows.append(
            {
                "line_key": k,
                "had_card": k in have,
                "night_leaders": night_leaders,
                "close_leader": actual,
                "leader_hit": hit,
            }
        )
    return {
        "n_strongest": len(lines),
        "n_covered": sum(1 for r in rows if r["had_card"]),
        "n_role_judged": n_role,
        "n_role_hit": n_hit,
        "lines": rows,
    }


# rule:desk.home_line_override
def home_consistency(conn: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """盘中归属(成员表每一拍的 line_key)对收盘归属(主线页 · 一票一源 · `emergent_candidates.code_to_line`)的一致率."""
    from src.fetch.emergent_candidates import code_to_line

    with conn.cursor(row_factory=dict_row) as cur:
        page = _all(
            cur,
            "SELECT * FROM market_mainline_daily WHERE trade_date = %s AND created_at <= %s",
            (d, as_of),
        )
        home = code_to_line(page)
        pairs = _all(
            cur,
            "SELECT code, line_key FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s AND line_key IS NOT NULL",
            (d, as_of),
        )
    comp = [(str(p["code"]), str(p["line_key"])) for p in pairs if str(p["code"]) in home]
    n_match = sum(1 for c, k in comp if home[c] == k)
    return {
        "n_pairs": len(comp),
        "n_match": n_match,
        "n_codes": len({c for c, _k in comp}),
        "n_page_codes": len(home),
    }


def put_market_readings(b: Any, conn: Any, d: date, as_of: datetime) -> None:
    """三个读数 ⇒ 次日市场卡的四格(延续 · 底图覆盖 · 角色认对 · 归属一致)· 分母为 0 ⇒ not_applicable(不是 0)."""

    def _rate(n: int, m: int) -> float | None:
        return round(n / m, 4) if m else None

    try:
        ac = attack_continuation(conn, d, as_of)
        b.put(
            "market.attack_continuation",
            _rate(ac["n_in_top10"], ac["n_attack"]),
            data_date=d,
            source="card_judgement(attack) × market_mainline_daily",
            missing=None if ac["n_attack"] else "not_applicable",
            basis=f"{ac['n_in_top10']} / {ac['n_attack']} 条",
            note=None if ac["n_attack"] else "昨夜没有判强的线(夜链没跑 / 没写 attack)",
        )
    except Exception as e:  # noqa: BLE001 · 一个读数失败只少这一格
        b.put(
            "market.attack_continuation",
            None,
            data_date=d,
            source="night_settlement",
            missing="unknown",
            note=f"读失败 {type(e).__name__}",
        )
    try:
        bm = base_map_coverage(conn, d, as_of)
        b.put(
            "market.base_map_coverage",
            _rate(bm["n_covered"], bm["n_strongest"]),
            data_date=d,
            source="strongest_lines × object_card_night",
            missing=None if bm["n_strongest"] else "not_applicable",
            basis=f"{bm['n_covered']} / {bm['n_strongest']} 条",
        )
        b.put(
            "market.base_map_role_hit",
            _rate(bm["n_role_hit"], bm["n_role_judged"]),
            data_date=d,
            source="card_judgement(roles) × line_tick_5min.leader_code",
            missing=None if bm["n_role_judged"] else "not_applicable",
            basis=f"{bm['n_role_hit']} / {bm['n_role_judged']} 条",
        )
    except Exception as e:  # noqa: BLE001 · W2 的 strongest_lines 不在 / 读失败 ⇒ 这两格判不出
        for k in ("market.base_map_coverage", "market.base_map_role_hit"):
            b.put(
                k,
                None,
                data_date=d,
                source="night_settlement",
                missing="unknown",
                note=f"读失败 {type(e).__name__}",
            )
    try:
        hc = home_consistency(conn, d, as_of)
        b.put(
            "market.home_consistency",
            _rate(hc["n_match"], hc["n_pairs"]),
            data_date=d,
            source="line_member_tick.line_key × market_mainline_daily(收盘归属)",
            missing=None if hc["n_pairs"] else "not_applicable",
            basis=f"{hc['n_match']} / {hc['n_pairs']} 拍 · {hc['n_codes']} 只",
        )
    except Exception as e:  # noqa: BLE001
        b.put(
            "market.home_consistency",
            None,
            data_date=d,
            source="night_settlement",
            missing="unknown",
            note=f"读失败 {type(e).__name__}",
        )


# ── 打法表对账(派工单 D 组 D2 · 补 4 · 同一个作业)─────────────────────


# rule:playbook.path_plan
def settle_playbooks(conn: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """打法表当天各版的路径预案 / 换表条件对账 + 逐行对错(`playbook.settle_day`)· 另重结上一交易日(持有风格那一行要今天的昨停溢价).

    只出读数:不据它改任何闸、任何档位。一天读坏只少那一天(保存点 · 不拖垮判断栏结算)。
    """
    from src.db.playbook import settle_day
    from src.mcp_shared.trading_session import prev_trading_day

    out: dict[str, Any] = {}
    for day in [d, prev_trading_day(d)]:
        if day is None:
            continue
        try:
            with conn.transaction():
                out[day.isoformat()] = settle_day(conn, day, as_of)
        except Exception as e:  # noqa: BLE001 · 一天读坏只少那一天(日志 + 回执)
            logger.warning(
                f"night_settlement · 打法表对账 {day} 失败 · {type(e).__name__}: {e!s:.120}"
            )
            out[day.isoformat()] = {"error": f"{type(e).__name__}: {e!s:.120}"}
    return out


# ── 作业层 ───────────────────────────────────────────────────────────


@scheduled_job(
    trigger="cron",
    operation="night_settlement",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=20,
    minute=25,
)
def job_night_settlement() -> dict[str, Any]:
    """交易日 20:25(主线页终值 20:02 之后)· 结算服务今天的判断栏(只念读数)."""
    from src.core.time_utils import now_cn, today_cn
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    d = today_cn()
    with db_session() as conn:
        out = settle(conn, d, now_cn())
        conn.commit()
        out["playbook"] = settle_playbooks(conn, d, now_cn())
        conn.commit()
    note_receipt(
        rows_written=int(out["n"]),
        covers_date=d,
        source="card_judgement × line_tick_5min × line_member_tick",
    )
    return out


__all__ = [
    "MET",
    "NOT_MET",
    "UNKNOWN",
    "attack_continuation",
    "base_map_coverage",
    "evaluate",
    "home_consistency",
    "put_market_readings",
    "settle",
    "settle_playbooks",
]
