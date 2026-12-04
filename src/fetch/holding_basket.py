"""持仓的所属对象 = 买入那一拍冻结的成员篮子(全盘复盘 12-03 · 批 1 路 A · 行为表 B4 / C4 · 0-LLM · 只出读数).

## 它治的病

持仓「它的线转弱了没有」原来靠簇 id 跨日延续或当晚的归属线去读 —— 簇 id 跨日不稳(跨概念继承误链 21 ~ 26% · 禁区 DEC-242)、
板块成分表没有历史(M031 底稿 §0.2)⇒ 成交之后对象的成员换了一批,读到的已不是买的那一组票。本模块在**首笔买入成交那一拍**
把五行第 ① 行所认对象的**全部成员名单**冻结成一行 `holding_basket`,之后每晚在这只篮子上算同一套读数与状态
(`holding_basket_daily` · 只追加),盘中按 5 分钟全市场快照算篮子中位与上涨占比(`basket_tick` · 不新取分钟线 · M145)。

## 冻结(`freeze_basket` · 写方 = 成交钩子 `desk_fill.fill_row` 买入记账成功那一处)

| 第 ① 行对象 | 成员 | `member_source` | `rule_set` |
|---|---|---|---|
| `reason:` 原因词线 / `cluster:` 题材簇 | 成员表 `line_member_tick` 成交时刻之前最近一拍这个对象的全部成员 | `line_member_tick` | `limit_and_price` |
| `board:` 板块 | 那一刻的全部成分(成分表没有历史 ⇒ 当时存) | `board_constituents` | `price_only` |
| `event:` 单票事件 | 这只票所属行业板块的全部成分 | `industry_board` | `price_only` |
| 宽基(`BETA_REBOUND_ETFS`)| 空 · 只并排中证1000 | `bench_only` | `none` |

退路(行为表 B4「读不到数」):成员表那一拍没有这个对象 ⇒ 当天 `line_facts` 现算的成员(`line_facts_now`)⇒ 仍没有 ⇒
这只票主驱动板块的成分(`fallback_driver_board`)⇒ 都没有 ⇒ `bench_only`。同一持仓周期只冻一次(唯一键 `account_id + code + cycle_seq`)。

⚠️ 本模块永不产生判断、永不下单(红线 8):篮子状态是机器初判的读数;拿与走的规矩在批 2 路 B。
"""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.db.market_snapshot import as_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TABLE = "holding_basket"
DAILY_TABLE = "holding_basket_daily"

#: 篮子的对象类别(迁移 0355 CHECK 同一份 · 单测钉)
OBJECT_KINDS: tuple[str, ...] = ("cluster", "line", "board", "event", "broad")
#: 成员来源(迁移 0355 CHECK 同一份)
MEMBER_SOURCES: tuple[str, ...] = (
    "line_member_tick",
    "board_constituents",
    "industry_board",
    "line_facts_now",
    "fallback_driver_board",
    "bench_only",
)
#: 规矩:五类(H · B · L · M · 价)/ 只看价 / 不出状态
RULE_SETS: tuple[str, ...] = ("limit_and_price", "price_only", "none")
#: 篮子有效成员少于它 ⇒ 状态 unknown(依据「篮子成员不足」· 行为表 B4 边界 · 与线成员 <3 同一个数)
BASKET_MIN_VALID = 3
#: 盘中「落后中位且跨两拍没收回」的拍数(行为表 §0 桩 `behind_ticks ≥ 2` · C4)
BEHIND_TICKS_WAKE = 2
#: 篮子等权指数的基点(冻结那天收盘 = 100)
EQ_INDEX_BASE = 100.0


_SQL_DIRECTIVE = """
SELECT dd.code, COALESCE(d.account_id, 'main') AS acct, dd.basis_readings, dd.book, dd.action
  FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id
 WHERE dd.decision_id = %(did)s::uuid
"""
_SQL_CYCLE = (
    "SELECT cycle_seq FROM holdings WHERE code = %(c)s AND account_id = %(a)s AND closed_at IS NULL"
)
_SQL_BASKET_OF = (
    "SELECT * FROM holding_basket WHERE account_id = %(a)s AND code = %(c)s AND cycle_seq = %(s)s"
)
_SQL_INSERT = """
INSERT INTO holding_basket (account_id, code, cycle_seq, decision_id, frozen_at, object_key, object_kind,
                            members, member_source, rule_set, member_tick_ts, basis)
VALUES (%(a)s, %(c)s, %(s)s, %(did)s, %(at)s, %(ok)s, %(kind)s, %(mem)s, %(src)s, %(rs)s, %(mt)s, %(basis)s::jsonb)
ON CONFLICT (account_id, code, cycle_seq) DO NOTHING
RETURNING basket_id
"""
#: 线 / 簇:成交时刻之前最近一拍(当天或上一交易日 · 竞价成交取上一交易日收盘那版 · 午休成交取 11:30 那拍)
_SQL_MEMBER_TICK = """
SELECT max(tick_ts) AS t FROM line_member_tick
 WHERE trade_date = ANY(%(days)s) AND tick_ts < %(at)s AND {col} = %(key)s
"""
_SQL_MEMBER_CODES = "SELECT DISTINCT code FROM line_member_tick WHERE tick_ts = %(t)s AND trade_date = %(d)s AND {col} = %(key)s"
_SQL_BOARD_CODE = (
    "SELECT ts_code AS code FROM ths_concept_index WHERE name = %(n)s ORDER BY ts_code LIMIT 1"
)
_SQL_CONSTITUENTS = "SELECT DISTINCT code FROM ths_concept_member WHERE concept_code = %(b)s"
_SQL_INDUSTRY_BOARD = """
SELECT i.ts_code AS code, i.name, (SELECT count(*) FROM ths_concept_member mm WHERE mm.concept_code = i.ts_code) AS n
  FROM ths_concept_member m JOIN ths_concept_index i ON i.ts_code = m.concept_code
 WHERE m.code = %(c)s AND i.type = 'I'
"""
_SQL_DRIVER = """
SELECT driver_code, driver_name, trade_date FROM stock_main_driver_daily
 WHERE code = %(c)s AND trade_date <= %(d)s AND has_driver ORDER BY trade_date DESC LIMIT 1
"""
#: 事件篮子取所属行业板块:成分 ≥ 它的里面最小(最细)的那个(与 S0 板块对象「成分 ≥10」同一个数)
INDUSTRY_MIN_MEMBERS = 10


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _one(conn: Any, sql: str, params: Mapping[str, Any]) -> dict[str, Any] | None:
    got = _rows(conn, sql, params)
    return got[0] if got else None


def _f(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _js(v: Any) -> dict[str, Any]:
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        try:
            got = json.loads(v)
        except ValueError:
            return {}
        return got if isinstance(got, dict) else {}
    return {}


def object_kind_of(key: str | None, code: str) -> str:
    """第 ① 行对象键 ⇒ 篮子对象类别(纯函数):宽基 ⇒ broad · `reason:` ⇒ line · `cluster:` ⇒ cluster · `board:` ⇒ board ·
    `event:` ⇒ event · 空 / 认不出 ⇒ broad(只并排中证1000 · 不出状态)."""
    from src.core.board_rules import BETA_REBOUND_ETFS

    if str(code) in BETA_REBOUND_ETFS:
        return "broad"
    k = str(key or "")
    for pre, kind in (
        ("reason:", "line"),
        ("cluster:", "cluster"),
        ("board:", "board"),
        ("event:", "event"),
    ):
        if k.startswith(pre):
            return kind
    return "broad"


def rule_set_of(kind: str, source: str) -> str:
    """篮子的规矩(纯函数 · 行为表 B4):线 / 簇且成员来自成员表或当天现算 ⇒ 五类;板块 / 事件 / 主驱动板块兜底 ⇒ 只看价;宽基 / 只有基准 ⇒ 不出状态."""
    if source == "bench_only" or kind == "broad":
        return "none"
    if kind in ("line", "cluster") and source in ("line_member_tick", "line_facts_now"):
        return "limit_and_price"
    return "price_only"


def _member_tick_codes(
    conn: Any, *, key: str, kind: str, at: datetime
) -> tuple[list[str], datetime | None]:
    from src.fetch.line_facts import naive_cn  # noqa: F401 · 同一时区口径
    from src.mcp_shared.trading_session import prev_trading_day

    d = as_cn(at).date()
    pd_ = prev_trading_day(d)
    days = [x for x in (d, pd_) if x is not None]
    col = "cluster_key" if kind == "cluster" else "line_key"
    t = (
        _one(conn, _SQL_MEMBER_TICK.format(col=col), {"days": days, "at": as_cn(at), "key": key})
        or {}
    ).get("t")
    if t is None:
        return [], None
    tt = as_cn(t)
    codes = [
        str(r["code"])
        for r in _rows(
            conn, _SQL_MEMBER_CODES.format(col=col), {"t": tt, "d": tt.date(), "key": key}
        )
    ]
    return sorted(set(codes)), tt


def _line_facts_now(conn: Any, *, key: str, at: datetime) -> list[str]:
    """成员表那一拍没有这个对象 ⇒ 当天 `line_facts` 现算的成员(对象面 · 只读)."""
    from src.fetch.line_facts import load_context, object_set

    try:
        with conn.transaction():
            ctx = load_context(conn, as_cn(at).date(), as_cn(at))
            objs = object_set(conn, ctx)
    except Exception as e:  # noqa: BLE001 · 现算失败 ⇒ 下一级退路(主驱动板块)
        logger.warning(f"holding_basket · line_facts 现算失败 · {type(e).__name__}: {e!s:.100}")
        return []
    for k, _kind, mem, _meta in objs["objects"]:
        if k == key:
            return sorted(str(c) for c in mem)
    return []


def _constituents(conn: Any, board_code: str | None) -> list[str]:
    if not board_code:
        return []
    return sorted({str(r["code"]) for r in _rows(conn, _SQL_CONSTITUENTS, {"b": board_code})})


def industry_board_of(conn: Any, code: str) -> dict[str, Any] | None:
    """这只票所属行业板块(同花顺行业 · 成分 ≥ `INDUSTRY_MIN_MEMBERS` 里最细的那个 · 同大小按码)· 没有 ⇒ None."""
    rows = [
        r
        for r in _rows(conn, _SQL_INDUSTRY_BOARD, {"c": str(code)})
        if int(r["n"] or 0) >= INDUSTRY_MIN_MEMBERS
    ]
    if not rows:
        return None
    return sorted(rows, key=lambda r: (int(r["n"]), str(r["code"])))[0]


def basket_members_for(
    conn: Any, *, code: str, object_key: str | None, at: datetime
) -> tuple[list[str], str, str, dict[str, Any]]:
    """按第 ① 行对象取冻结成员 ⇒ (成员, object_kind, member_source, 依据)(只读 · 退路见模块头)."""
    kind = object_kind_of(object_key, code)
    basis: dict[str, Any] = {"object_key": object_key, "steps": []}
    if kind == "broad":
        basis["steps"].append("宽基 / 第 ① 行没有对象 ⇒ 只并排中证1000")
        return [], kind, "bench_only", basis
    key = str(object_key)
    #: 成员太少(除本票外不足 `BASKET_MIN_VALID` 只)的线 / 簇篮子不拿来比:落后叫醒与状态都要 ≥3 只有效成员,
    #: 小篮子冻下去就一直「成员不足」、只剩灾难止损兜底(12-04 收尾核查 B 组 002548 全程一次没叫)⇒ 先试主驱动板块,
    #: 主驱动板块也没有才退回这个小篮子(总比只并排中证1000 强)
    small: tuple[list[str], str, str, dict[str, Any]] | None = None
    if kind in ("line", "cluster"):
        mem, tt = _member_tick_codes(conn, key=key, kind=kind, at=at)
        if mem:
            basis["member_tick_ts"] = tt.isoformat() if tt else None
            basis["steps"].append(
                f"成员表 {tt:%m-%d %H:%M} 那一拍 {len(mem)} 只" if tt else "成员表"
            )
            if _enough(mem, code):
                return mem, kind, "line_member_tick", basis
            small = (mem, kind, "line_member_tick", dict(basis, steps=list(basis["steps"])))
            basis["steps"].append(f"成员太少(除本票外不足 {BASKET_MIN_VALID} 只)⇒ 先试主驱动板块")
        else:
            basis["steps"].append("成员表成交之前没有这个对象 ⇒ 当天 line_facts 现算")
            mem = _line_facts_now(conn, key=key, at=at)
            if mem:
                if _enough(mem, code):
                    return mem, kind, "line_facts_now", basis
                small = (mem, kind, "line_facts_now", dict(basis, steps=list(basis["steps"])))
                basis["steps"].append(
                    f"现算成员太少(除本票外不足 {BASKET_MIN_VALID} 只)⇒ 先试主驱动板块"
                )
    elif kind == "board":
        name = key.split(":", 1)[1]
        bc = (_one(conn, _SQL_BOARD_CODE, {"n": name}) or {}).get("code")
        mem = _constituents(conn, bc)
        basis["board_code"] = bc
        if mem:
            basis["steps"].append(f"板块 {name}({bc})那一刻全部成分 {len(mem)} 只")
            return mem, kind, "board_constituents", basis
        basis["steps"].append(f"板块 {name} 成分读不到")
    elif kind == "event":
        ib = industry_board_of(conn, code)
        if ib:
            mem = _constituents(conn, str(ib["code"]))
            basis.update(industry_board=ib["code"], industry_name=ib["name"])
            if mem:
                basis["steps"].append(
                    f"单票事件 ⇒ 所属行业板块 {ib['name']}({ib['code']})全部成分 {len(mem)} 只"
                )
                return mem, kind, "industry_board", basis
        basis["steps"].append("所属行业板块读不到")
    drv = _one(conn, _SQL_DRIVER, {"c": str(code), "d": as_cn(at).date()}) or {}
    mem = _constituents(conn, drv.get("driver_code"))
    if mem:
        basis.update(driver_code=drv["driver_code"], driver_name=drv.get("driver_name"))
        basis["steps"].append(
            f"退到主驱动板块 {drv.get('driver_name')}({drv['driver_code']})成分 {len(mem)} 只"
        )
        return mem, kind, "fallback_driver_board", basis
    if small is not None:
        small[3]["steps"].append(
            f"主驱动板块也没有 ⇒ 照用这个小篮子({len(small[0])} 只 · 状态与落后叫醒会印成员不足)"
        )
        return small
    basis["steps"].append("主驱动板块也没有 ⇒ 只并排中证1000")
    return [], kind, "bench_only", basis


def _enough(mem: list[str], code: str) -> bool:
    """冻结成员除本票外够不够 `BASKET_MIN_VALID` 只(纯函数)."""
    return len([c for c in mem if c != str(code)]) >= BASKET_MIN_VALID


# rule:holding.basket
def freeze_basket(conn: Any, *, decision_id: str, now: datetime) -> dict[str, Any]:
    """首笔买入成交 ⇒ 冻结这一持仓周期的成员篮子(幂等 · 同一周期已冻 ⇒ 原样返回不重冻)⇒ {basket_id, status, ...}.

    status:`frozen` 新冻 · `exists` 这一周期已有篮子(加仓 / 同日二次成交钩子重入)· `skipped` 不是买单 / 读不到持仓周期。
    不 commit(调用方在成交那个事务里调 · 失败由调用方的保存点兜住、不影响记账)。"""
    dr = _one(conn, _SQL_DIRECTIVE, {"did": str(decision_id)})
    if dr is None or str(dr.get("action") or "").lower() not in ("buy", "add"):
        return {"basket_id": None, "status": "skipped", "why": "不是买单 / 读不到指令"}
    code, acct = str(dr["code"]), str(dr.get("acct") or "main")
    cyc = _one(conn, _SQL_CYCLE, {"c": code, "a": acct})
    if cyc is None or cyc.get("cycle_seq") is None:
        return {"basket_id": None, "status": "skipped", "why": "读不到在场持仓的周期序号"}
    seq = int(cyc["cycle_seq"])
    got = _one(conn, _SQL_BASKET_OF, {"a": acct, "c": code, "s": seq})
    if got is not None:
        return {"basket_id": int(got["basket_id"]), "status": "exists", "cycle_seq": seq}
    five = _js(dr.get("basis_readings"))
    key = str((five.get("line") or {}).get("line_key") or "").strip() or None
    mem, kind, src, basis = basket_members_for(conn, code=code, object_key=key, at=now)
    rs = rule_set_of(kind, src)
    basis["book"] = dr.get("book")
    mt = basis.get("member_tick_ts")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_INSERT,
            {
                "a": acct,
                "c": code,
                "s": seq,
                "did": str(decision_id),
                "at": as_cn(now),
                "ok": key,
                "kind": kind,
                "mem": mem,
                "src": src,
                "rs": rs,
                "mt": mt,
                "basis": json.dumps(basis, ensure_ascii=False, default=str),
            },
        )
        r = cur.fetchone()
    if r is None:  # 并发:另一入口同一周期刚冻过
        got = _one(conn, _SQL_BASKET_OF, {"a": acct, "c": code, "s": seq})
        return {
            "basket_id": int(got["basket_id"]) if got else None,
            "status": "exists",
            "cycle_seq": seq,
        }
    return {
        "basket_id": int(r["basket_id"]),
        "status": "frozen",
        "cycle_seq": seq,
        "object_kind": kind,
        "member_source": src,
        "rule_set": rs,
        "n_members": len(mem),
    }


def freeze_basket_safe(conn: Any, *, decision_id: str, now: datetime) -> dict[str, Any]:
    """成交钩子用的一处调用(`desk_fill.fill_row` 买入记账成功之后):保存点里冻结 · 任何失败只记日志、不影响那笔成交的记账."""
    try:
        with conn.transaction():
            return freeze_basket(conn, decision_id=decision_id, now=now)
    except Exception as e:  # noqa: BLE001 · 冻结失败不拖垮成交(篮子缺 ⇒ 夜里读口印「篮子缺」· 补建脚本可补)
        logger.warning(
            f"holding_basket · {str(decision_id)[:8]} 冻结篮子失败 · {type(e).__name__}: {e!s:.160}"
        )
        return {"basket_id": None, "status": "error", "why": f"{type(e).__name__}: {e!s:.160}"}


def basket_of_cycle(
    conn: Any, code: str, cycle_seq: int, *, account_id: str = "main"
) -> dict[str, Any] | None:
    """这只票指定持仓周期的篮子行(没冻过 ⇒ None)· 账户卡按持仓行自带的周期号取(截至 as_of 在持的那一轮)."""
    return _one(conn, _SQL_BASKET_OF, {"a": account_id, "c": str(code), "s": int(cycle_seq)})


def latest_basket(conn: Any, code: str, *, account_id: str = "main") -> dict[str, Any] | None:
    """这只票当前持仓周期的篮子行(没有在场持仓 / 没冻过 ⇒ None)."""
    cyc = _one(conn, _SQL_CYCLE, {"c": str(code), "a": account_id})
    if cyc is None:
        return None
    return basket_of_cycle(conn, code, int(cyc["cycle_seq"]), account_id=account_id)


_SQL_BASKET = "SELECT * FROM holding_basket WHERE basket_id = %(b)s"
_SQL_SNAP_SERIES = """
SELECT code, tick_ts, price::float8 AS price, pct_change::float8 AS pct, trade_status FROM market_snapshot_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND tick_ts <= %(t)s AND code = ANY(%(codes)s)
 ORDER BY tick_ts
"""


def lag_streak(gaps: Sequence[float | None]) -> int:
    """票 − 篮子中位(旧 → 新)⇒ 最近连续落后(< 0)的拍数(纯函数 · 读不到的那拍断开 · 收回到中位之上归 0)."""
    n = 0
    for g in reversed(list(gaps)):
        if g is None or g >= 0:
            break
        n += 1
    return n


def tick_readings(
    member_pcts: Mapping[str, float | None], stock_pct: float | None
) -> dict[str, Any]:
    """一拍的篮子读数(纯函数)⇒ {median_pct, up_share, eq_pct, n_valid, stock_pct, stock_minus_median}."""
    from src.analytics.object_price import pct_stats

    xs = [v for v in member_pcts.values() if v is not None]
    med, up, n = pct_stats(xs)
    eq = round(sum(xs) / len(xs), 4) if xs else None
    gap = round(stock_pct - med, 4) if stock_pct is not None and med is not None else None
    return {
        "median_pct": med,
        "up_share": up,
        "eq_pct": eq,
        "n_valid": n,
        "stock_pct": stock_pct,
        "stock_minus_median": gap,
    }


# rule:holding.basket
def basket_tick(conn: Any, basket_id: int, at: datetime) -> dict[str, Any]:
    """盘中一拍的篮子读数(读 5 分钟全市场快照 `market_snapshot_5min` 当天 ≤ at · 不新取分钟线 · M145)⇒
    `{median_pct, up_share, eq_pct, stock_pct, stock_minus_median, behind_ticks, n_valid, tick_ts, why}`.

    `behind_ticks` = 票此刻落后篮子成员中位、且从哪一拍起一直没收回的连续拍数(≥ `BEHIND_TICKS_WAKE` = 跨两拍没收回);
    成员停牌那一拍不计入;有效成员 < `BASKET_MIN_VALID` ⇒ 中位 / 占比照印、`why` 写「篮子成员不足」。"""
    empty: dict[str, Any] = {
        "median_pct": None,
        "up_share": None,
        "eq_pct": None,
        "stock_pct": None,
        "stock_minus_median": None,
        "behind_ticks": None,
        "n_valid": 0,
        "tick_ts": None,
        "why": "",
    }
    b = _one(conn, _SQL_BASKET, {"b": int(basket_id)})
    if b is None:
        return {**empty, "why": "篮子不存在"}
    mem = [str(c) for c in (b.get("members") or [])]
    code = str(b["code"])
    if not mem:
        return {**empty, "why": "篮子没有成员(宽基 / 只并排中证1000)"}
    d = as_cn(at).date()
    by_tick: dict[datetime, dict[str, dict[str, Any]]] = {}
    for r in _rows(conn, _SQL_SNAP_SERIES, {"d": d, "t": as_cn(at), "codes": sorted({*mem, code})}):
        by_tick.setdefault(as_cn(r["tick_ts"]), {})[str(r["code"])] = r
    if not by_tick:
        return {**empty, "why": "当天截至此刻没有快照"}
    gaps: list[float | None] = []
    last: dict[str, Any] = {}
    for t in sorted(by_tick):
        rows = by_tick[t]

        def _pct(c: str, _rows: dict[str, dict[str, Any]] = rows) -> float | None:
            r = _rows.get(c)
            if not r or r.get("trade_status") not in (None, "", "交易"):
                return None
            return _f(r.get("pct"))

        rd = tick_readings({c: _pct(c) for c in mem}, _pct(code))
        gaps.append(rd["stock_minus_median"] if rd["n_valid"] >= BASKET_MIN_VALID else None)
        last = {**rd, "tick_ts": t}
    why = "" if last["n_valid"] >= BASKET_MIN_VALID else "篮子成员不足"
    return {**last, "behind_ticks": lag_streak(gaps), "why": why}


_SQL_OPEN_BASKETS = """
SELECT b.* FROM holding_basket b
  JOIN holdings h ON h.account_id = b.account_id AND h.code = b.code AND h.cycle_seq = b.cycle_seq
 WHERE (b.frozen_at AT TIME ZONE 'Asia/Shanghai')::date <= %(d)s
   AND (h.closed_at IS NULL OR (h.closed_at AT TIME ZONE 'Asia/Shanghai')::date >= %(d)s)
 ORDER BY b.basket_id
"""
_SQL_LIMITS = """
SELECT code, stock_name, limit_status, limit_times FROM limit_list_daily
 WHERE trade_date = %(d)s AND limit_status IN ('U', 'Z', 'D') AND (%(codes)s::text[] IS NULL OR code = ANY(%(codes)s))
"""
_SQL_PREV_DAILY = """
SELECT DISTINCT ON (trade_date) trade_date, up_share::float8 AS up_share, state, state_basis, weak_vs_basket_days
  FROM holding_basket_daily WHERE basket_id = %(b)s AND trade_date < %(d)s
 ORDER BY trade_date DESC, computed_at DESC, id DESC
 LIMIT %(n)s
"""
_SQL_BENCH = """
SELECT trade_date, close::float8 AS close FROM benchmark_quotes
 WHERE code = %(c)s AND trade_date <= %(d)s ORDER BY trade_date DESC LIMIT 2
"""
_SQL_INSERT_DAILY = """
INSERT INTO holding_basket_daily (basket_id, trade_date, n_members, n_valid, eq_pct, eq_index, member_median_pct,
       up_share, classes, state, state_basis, stock_pct, stock_minus_eq, weak_vs_basket_days, bench_pct, cell_missing)
VALUES (%(b)s, %(d)s, %(nm)s, %(nv)s, %(eq)s, %(ei)s, %(med)s, %(up)s, %(cls)s::jsonb, %(st)s, %(sb)s::jsonb,
        %(sp)s, %(gap)s, %(weak)s, %(bench)s, %(miss)s::jsonb)
RETURNING id
"""
_SQL_DAILY_LATEST = """
SELECT * FROM holding_basket_daily WHERE basket_id = %(b)s AND (%(d)s::date IS NULL OR trade_date = %(d)s)
   AND (%(u)s::date IS NULL OR trade_date <= %(u)s) AND (%(t)s::timestamptz IS NULL OR computed_at <= %(t)s)
 ORDER BY trade_date DESC, computed_at DESC, id DESC LIMIT 1
"""
#: 中证1000(benchmark_quotes 码 · 第一把尺并排的基准 · 设计稿第 0 层定稿)
BENCH_CODE = "000852"


def _day_pct(bars: Mapping[date, Mapping[str, Any]], d: date, pd_: date | None) -> float | None:
    if pd_ is None:
        return None
    c1 = _f((bars.get(d) or {}).get("close"))
    c0 = _f((bars.get(pd_) or {}).get("close"))
    if c1 is None or c0 is None or c0 <= 0:
        return None
    return round((c1 / c0 - 1.0) * 100.0, 4)


def limit_lineday(
    rows: Sequence[Mapping[str, Any]],
    members: set[str],
    *,
    prev_ups: Sequence[tuple[str, str]] = (),
    pct_today: Mapping[str, float | None] | None = None,
    market_mean: float | None = None,
    market_sd: float | None = None,
    price: Any = None,
) -> Any:
    """篮子成员一天的 `LineDay`(纯函数):H · B · L 用成员自己的涨停 / 炸板 / 跌停;M 用成员里昨日涨停的票今天的表现
    (大面 ≤ −半个板幅 · 溢价显著转负对全市场);`price` = 价类输入(`object_price.price_day`)。"""
    from src.db.ignition import board_limit_pct_from_code
    from src.fetch.line_state import LineDay, premium_significant_negative

    mine = [r for r in rows if str(r["code"]) in members]
    ups = [r for r in mine if r.get("limit_status") == "U"]
    big: int | None = None
    prem: bool | None = None
    if pct_today is not None and prev_ups:
        pcts: list[float] = []
        bl = 0
        for c, nm in prev_ups:
            v = pct_today.get(c)
            if v is None:
                continue
            pcts.append(v)
            bp = board_limit_pct_from_code(c, nm or "")
            if bp is not None and v <= -(bp * 100.0 / 2.0):
                bl += 1
        if pcts:
            big = bl
            prem = premium_significant_negative(pcts, market_mean, market_sd)
    return LineDay(
        n_up=len(ups),
        max_board=max((int(r.get("limit_times") or 1) for r in ups), default=0),
        n_blow=sum(1 for r in mine if r.get("limit_status") == "Z"),
        n_limit_down=sum(1 for r in mine if r.get("limit_status") == "D"),
        big_loss=big,
        premium_neg=prem,
        boards=tuple(sorted((str(r["code"]), int(r.get("limit_times") or 1)) for r in ups)),
        price=price,
    )


# 规则 phase.line_state 的执行点(待主会话登 enforced_at · 经 `line_state.judge_day` = 同一个 judge_state)
# rule:phase.line_state
def daily_state(
    today: Any,
    prev: Any,
    *,
    rule_set: str,
    memo: Any = None,
    day: str,
    n_valid: int,
    thresholds: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """篮子一天的五类读数与状态(纯函数 · **与线 / 簇 / 板块同一个 `line_state.judge_state`** · 一天 = 一拍)⇒
    {state, classes, values, why, memo, rule_set}。`rule_set='none'` ⇒ 不出状态(unknown)· 有效成员 < `BASKET_MIN_VALID` ⇒ unknown;
    `limit_and_price` 而当天成员 0 涨停 0 炸板 ⇒ 当天按只看价那一套(行为表 B4「板块篮子与当天成员 0 涨停的篮子」)。"""
    from src.fetch import line_state as ls

    if rule_set == "none":
        return {
            "state": "unknown",
            "classes": {},
            "values": {},
            "why": "宽基篮子不出状态(只并排中证1000)",
            "memo": memo,
            "rule_set": rule_set,
        }
    if n_valid < BASKET_MIN_VALID:
        return {
            "state": "unknown",
            "classes": {},
            "values": {},
            "why": f"篮子成员不足(有效 {n_valid} 只 < {BASKET_MIN_VALID})",
            "memo": memo,
            "rule_set": rule_set,
        }
    rs = ls.rule_set_for(today) if rule_set == ls.RULE_LIMIT_AND_PRICE else rule_set
    v = ls.judge_day(today, prev, memo=memo, day=day, thresholds=thresholds, rule_set=rs)
    return {
        "state": v.state,
        "classes": dict(v.classes),
        "values": dict(v.values),
        "why": v.why,
        "memo": v.memo,
        "basis": v.basis(),
        "rule_set": rs,
    }


def classes_cells(verdict: Mapping[str, Any]) -> dict[str, Any]:
    """五类真假与依据句 {H|B|L|M|P: {hit: true/false/null, reading}}(纯函数 · 缺 = null · 不当不成立)."""
    from src.fetch.line_state import CLASS_ORDER

    cls = dict(verdict.get("classes") or {})
    miss = set((verdict.get("values") or {}).get("missing") or [])
    out: dict[str, Any] = {}
    for k in CLASS_ORDER:
        if k in cls:
            out[k] = {"hit": True, "reading": cls[k]}
        elif k in miss:
            out[k] = {"hit": None, "reading": "缺"}
        else:
            out[k] = {"hit": False, "reading": ""}
    return out


def _market_premium(
    conn: Any, d: date, pd_: date | None
) -> tuple[list[tuple[str, str]], float | None, float | None, dict[str, float | None]]:
    """全市场昨日涨停票今天的涨幅 ⇒ (昨停 [(码, 名)], 均值, 横截面 sd, {码: 今日涨幅})(M 类的全市场基准)."""
    from src.analytics.object_price import load_bars

    if pd_ is None:
        return [], None, None, {}
    ups = [
        (str(r["code"]), str(r.get("stock_name") or ""))
        for r in _rows(conn, _SQL_LIMITS, {"d": pd_, "codes": None})
        if r.get("limit_status") == "U"
    ]
    if not ups:
        return [], None, None, {}
    bars = load_bars(conn, [c for c, _n in ups], [pd_, d])
    pct = {c: _day_pct(bars.get(c) or {}, d, pd_) for c, _n in ups}
    xs = [v for v in pct.values() if v is not None]
    if len(xs) < 2:
        return ups, None, None, pct
    m = sum(xs) / len(xs)
    sd = statistics.stdev(xs)
    return ups, m, sd, pct


def _bench_pct(conn: Any, d: date) -> float | None:
    got = _rows(conn, _SQL_BENCH, {"c": BENCH_CODE, "d": d})
    if len(got) < 2 or got[0]["trade_date"] != d:
        return None
    c1, c0 = _f(got[0]["close"]), _f(got[1]["close"])
    return round((c1 / c0 - 1.0) * 100.0, 4) if c1 and c0 else None


def basket_day_row(
    conn: Any,
    b: Mapping[str, Any],
    d: date,
    *,
    days: Sequence[date],
    market: tuple[list[tuple[str, str]], float | None, float | None, dict[str, float | None]],
    limits_today: Sequence[Mapping[str, Any]],
    limits_prev: Sequence[Mapping[str, Any]],
    bench_pct: float | None,
    thresholds: Mapping[str, float] | None,
) -> dict[str, Any]:
    """一只篮子一天的日读数行(读 `daily_quotes_qfq` · 上一版日读数 · 不写)."""
    from src.analytics import object_price as op
    from src.fetch.line_state import memo_from_basis

    mem = sorted({str(c) for c in (b.get("members") or [])})
    code = str(b["code"])
    pd_ = days[-2] if len(days) >= 2 else None
    frozen_day = as_cn(b["frozen_at"]).date()
    load_days = sorted({*days, frozen_day})
    bars = op.load_bars(conn, [*mem, code], load_days)
    miss: dict[str, str] = {}
    pct_today = {c: _day_pct(bars.get(c) or {}, d, pd_) for c in mem}
    valid = {c: v for c, v in pct_today.items() if v is not None}
    med, up, n_valid = op.pct_stats(valid.values())
    eq = round(sum(valid.values()) / len(valid), 4) if valid else None
    idx = op.eq_index_bars(bars, days, mem, base_day=frozen_day)
    stats = op.index_stats(idx)
    hist = _rows(
        conn, _SQL_PREV_DAILY, {"b": int(b["basket_id"]), "d": d, "n": op.UP_FLOOR_LOOKBACK_TD}
    )
    floor = op.up_floor_of([h.get("up_share") for h in hist])
    price = op.price_day(med_pct=med, up_share=up, floor=floor, stats=stats)
    mset = set(mem)
    prev_ups = [
        (str(r["code"]), str(r.get("stock_name") or ""))
        for r in limits_prev
        if r.get("limit_status") == "U" and str(r["code"]) in mset
    ]
    ups_all, mmean, msd, _mp = market
    today_ld = limit_lineday(
        limits_today,
        mset,
        prev_ups=prev_ups,
        pct_today=pct_today,
        market_mean=mmean,
        market_sd=msd,
        price=price,
    )
    prev_ld = limit_lineday(limits_prev, mset)
    last = hist[0] if hist else None
    memo = memo_from_basis(
        (last or {}).get("state_basis") if last else None,
        (last or {}).get("state") if last else None,
    )
    v = daily_state(
        today_ld,
        prev_ld,
        rule_set=str(b["rule_set"]),
        memo=memo,
        day=d.isoformat(),
        n_valid=n_valid,
        thresholds=thresholds,
    )
    sp = _day_pct(bars.get(code) or {}, d, pd_)
    gap = round(sp - eq, 4) if sp is not None and eq is not None else None
    if sp is None:
        miss["stock_pct"] = "not_collected"
        weak: int | None = None
    else:
        prev_weak = int((last or {}).get("weak_vs_basket_days") or 0) if last else 0
        weak = (
            (prev_weak + 1) if (gap is not None and gap < 0) else (0 if gap is not None else None)
        )
    if eq is None:
        miss["eq_pct"] = "not_collected"
    if stats.get("eq_index") is None:
        miss["eq_index"] = "not_collected"
    basis = dict(v.get("basis") or {})
    basis.update(rule_set=v["rule_set"], why=v["why"], up_floor=floor[0], up_floor_basis=floor[1])
    return {
        "b": int(b["basket_id"]),
        "d": d,
        "nm": len(mem),
        "nv": n_valid,
        "eq": eq,
        "ei": stats.get("eq_index"),
        "med": med,
        "up": up,
        "cls": json.dumps(classes_cells(v), ensure_ascii=False, default=str),
        "st": v["state"],
        "sb": json.dumps(basis, ensure_ascii=False, default=str),
        "sp": sp,
        "gap": gap,
        "weak": weak,
        "bench": bench_pct,
        "miss": json.dumps(miss, ensure_ascii=False),
    }


def build_basket_daily(conn: Any, d: date) -> dict[str, Any]:
    """收盘后每个在持篮子算一行 `holding_basket_daily`(只追加 · 同日重跑另起一行 · 读口取最新)⇒ 回执
    {n_baskets, written, unknown, errors}。一只篮子算失败 ⇒ 那只这一晚不写(回执记一行 · 别的照算)。不 commit。"""
    from src.analytics.object_price import EQ_WINDOW_TD, trading_days_upto
    from src.analytics.rolling_thresholds import line_state_thresholds

    out: dict[str, Any] = {"n_baskets": 0, "written": 0, "unknown": 0, "errors": {}}
    baskets = _rows(conn, _SQL_OPEN_BASKETS, {"d": d})
    out["n_baskets"] = len(baskets)
    if not baskets:
        return out
    days = trading_days_upto(conn, d, EQ_WINDOW_TD)
    if not days or days[-1] != d:
        out["errors"]["calendar"] = f"{d} 不是交易日或日历缺"
        return out
    pd_ = days[-2] if len(days) >= 2 else None
    market = _market_premium(conn, d, pd_)
    all_mem = sorted({str(c) for b in baskets for c in (b.get("members") or [])})
    lt = _rows(conn, _SQL_LIMITS, {"d": d, "codes": all_mem})
    lp = _rows(conn, _SQL_LIMITS, {"d": pd_, "codes": all_mem}) if pd_ else []
    bench = _bench_pct(conn, d)
    thr = line_state_thresholds(conn, d)
    for b in baskets:
        try:
            with conn.transaction():
                row = basket_day_row(
                    conn,
                    b,
                    d,
                    days=days,
                    market=market,
                    limits_today=lt,
                    limits_prev=lp,
                    bench_pct=bench,
                    thresholds=thr,
                )
                with conn.cursor() as cur:
                    cur.execute(_SQL_INSERT_DAILY, row)
            out["written"] += 1
            out["unknown"] += 1 if row["st"] == "unknown" else 0
        except Exception as e:  # noqa: BLE001 · 一只失败不连坐(回执如实记)
            out["errors"][str(b["basket_id"])] = f"{type(e).__name__}: {e!s:.160}"
            logger.warning(
                f"holding_basket · 篮子 {b['basket_id']} 日读数失败 · {out['errors'][str(b['basket_id'])]}"
            )
    return out


def basket_daily_latest(
    conn: Any,
    basket_id: int,
    d: date | None = None,
    *,
    upto: date | None = None,
    as_of: datetime | None = None,
) -> dict[str, Any] | None:
    """篮子某天(缺省 = 最近一天)最新一版日读数(同日多版取 computed_at 最新)· 没有 ⇒ None.

    `upto` = 只认这一天及以前的(账户卡此刻版:截至今天的最近一晚)· `as_of` = 只认那一刻之前算出来的版本(回看「当时那一版」);
    两个都不给 = 原口径(引用核对 `cited_readings.extra_truth` 读的就是这个)."""
    return _one(conn, _SQL_DAILY_LATEST, {"b": int(basket_id), "d": d, "u": upto, "t": as_of})


def job_basket_daily(d: date | None = None) -> dict[str, Any]:
    """夜作业入口(收盘后 · 主会话登调度器):取今天(北京)· 开连接 · 算 · 提交."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    day = d or today_cn()
    with db_session() as conn:
        res = build_basket_daily(conn, day)
        conn.commit()
    return res


@scheduled_job(
    trigger="cron",
    operation="holding_basket_daily",  # 字面量:job_registration_drift 静态扫 operation= 字面
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=20,
    minute=20,
)
def job_holding_basket_daily() -> dict[str, Any]:
    """20:20 交易日 · 持仓篮子每晚一行(五类读数与状态 · 票对篮子差 · 连续弱于篮子天数 · 上游收盘行情 / 涨跌停 / 宽基当日)."""
    try:
        return job_basket_daily()
    except Exception as e:  # noqa: BLE001 · 硬崩转软失败告警,不拖垮调度器
        logger.exception("holding_basket_daily · 20:20 失败")
        return {"status": "error", "error": f"{type(e).__name__}: {str(e)[:180]}"}


# ═════════════════════ 现持仓补建(一次性 · 开闸前 · 设计稿 8.4 ③)═════════════════════

_SQL_FILL_AT = """
SELECT dd.fill_status_at FROM desk_directives dd WHERE dd.decision_id = %(did)s::uuid
"""


def backfill_basket(
    conn: Any, *, decision_id: str, at: datetime | None = None, dry_run: bool = True
) -> dict[str, Any]:
    """按那笔首笔买入成交那一拍的成员表补建篮子(只读成员表 · 写一行篮子 · 幂等)· `dry_run=True` 只预演(回滚 · 不写)。
    `at` 缺省 = 指令的成交时刻(`desk_directives.fill_status_at`)。例:XXXXXX 某股 11-30 11:13:44 成交 ⇒ 11:10 那一拍 `reason:机器人` 的成员。"""
    from psycopg import Rollback

    t = at
    if t is None:
        got = _one(conn, _SQL_FILL_AT, {"did": str(decision_id)})
        t = (got or {}).get("fill_status_at")
    if t is None:
        return {"status": "skipped", "why": "读不到成交时刻"}
    with conn.transaction() as tx:
        res = freeze_basket(conn, decision_id=str(decision_id), now=as_cn(t))
        if res.get("basket_id") is not None:
            b = _one(conn, _SQL_BASKET, {"b": int(res["basket_id"])}) or {}
            res["members_n"] = len(b.get("members") or [])
            res["member_tick_ts"] = str(b.get("member_tick_ts"))
        res["dry_run"] = dry_run
        if dry_run:
            raise Rollback(tx)  # 只预演 · 不写(回到保存点 · 后面照常)
    return res


def _cli() -> None:
    """`uv run python -m src.fetch.holding_basket --backfill <决策 id> [--apply]`(缺省只预演)."""
    import argparse

    from src.db.pool import db_session

    ap = argparse.ArgumentParser(description="现持仓补建篮子(一次性 · 开闸前)")
    ap.add_argument("--backfill", required=True, help="首笔买入的决策 id")
    ap.add_argument("--apply", action="store_true", help="真写(缺省只预演)")
    a = ap.parse_args()
    with db_session() as conn:
        res = backfill_basket(conn, decision_id=a.backfill, dry_run=not a.apply)
        if a.apply:
            conn.commit()
    print(json.dumps(res, ensure_ascii=False, default=str))


__all__ = [
    "BASKET_MIN_VALID",
    "BEHIND_TICKS_WAKE",
    "EQ_INDEX_BASE",
    "MEMBER_SOURCES",
    "OBJECT_KINDS",
    "RULE_SETS",
    "basket_daily_latest",
    "basket_members_for",
    "basket_of_cycle",
    "backfill_basket",
    "basket_day_row",
    "basket_tick",
    "build_basket_daily",
    "classes_cells",
    "industry_board_of",
    "job_basket_daily",
    "job_holding_basket_daily",
    "lag_streak",
    "limit_lineday",
    "object_kind_of",
    "rule_set_of",
    "tick_readings",
    "daily_state",
    "freeze_basket",
    "freeze_basket_safe",
    "latest_basket",
]


if __name__ == "__main__":
    _cli()
