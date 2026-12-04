"""候选面入口「强概念 · 大涨不封板」+ 预裁行市值 / 弹性读数(设计稿 DESIGN-2026-10-20 M4-5 · 0-LLM · 只读).

## 为什么有这个入口

候选面主体靠「涨停聚簇」找票(主线页 · 点火榜 · 簇上桌 · 簇外高标),**结构上看不见当天大涨但没封板的票** ——
创业板 / 科创板要涨 20% 才封板,涨 8~15% 的强票进不了涨停池;主板放量大涨 5~9% 没封板的同理。
2026-10-16 → 10-19 半导体类涨幅前 25 名里 17 只从没进过预裁(设计稿 §1.4);10-19 本入口口径选出的 8 只里 5 只当晚不在候选面。

## 口径(判据五件 ② · 常量登记 `seed_constant_registry`)

- 强概念 = 同花顺概念指数(`ths_concept_daily` · 字典 `ths_concept_index`)最近 `BOARD_WINDOW_TD` 个交易日复合涨幅前
  `BOARD_TOP_K` 个,成员数在 `BOARD_MEMBERS_RANGE` 内(太小 = 一两家公司的概念 · 太大 = 「融资融券」类泛概念)
- 大涨不封板 = 数据日涨幅 ≥ 板幅 × `MOVER_LIMIT_SHARE` 且 < 板幅 × `SEALED_SHARE`(封板的涨停池已收)· 板幅按
  `src/db/ignition.board_limit_pct_from_code`(全系统板幅单一真相 · 按生效日期判 ST)
- 每个概念最多 `MOVER_PER_BOARD` 只、总数最多 `MOVERS_MAX` 只;入选时一只票按它所在最强的那个概念占名额(只管选票 · 票归哪条线另由一票一源认 · `home_line` · DEC-306)

## 它不是什么

- 不是买入资格,也不进排序键:上桌后按预裁排序键照常排(不在主线页 ⇒ 角色档最末),庭裁不裁是庭的事;
  `court_face_check` 把它当**许可面**(庭裁它不判「越出候选面」),不进必答面
- 市值 / 弹性读数只印不排序(设计稿 M4-5:「读数 · 先不进排序键」):弱市里资金抱团热点题材里的小中市值弹性票(§1.5)
  是要庭看到的事实,不是机器替庭定的偏好
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

FACE_SOURCE_BOARD_MOVERS = "board_movers"
#: 强概念的回看窗(交易日 · 复合涨幅)
BOARD_WINDOW_TD = 2
#: 取前几个强概念
BOARD_TOP_K = 8
#: 概念成员数区间(闭区间)
BOARD_MEMBERS_RANGE: tuple[int, int] = (15, 300)
#: 大涨门槛 = 板幅 × 本值(主板 5% · 创业板科创板 10% · 北交所 15%)
MOVER_LIMIT_SHARE = 0.5
#: 涨幅 ≥ 板幅 × 本值 ⇒ 视为封板 / 贴板(涨停池已收,不重复上桌)
SEALED_SHARE = 0.97
#: 每个概念最多几只 · 总数上限
MOVER_PER_BOARD = 3
MOVERS_MAX = 20

#: 🔴 带参 SQL 不许出现百分号字面量(铁律 38③)
_SQL_MOVERS = """
WITH days AS (
  SELECT DISTINCT trade_date AS d FROM ths_concept_daily
   WHERE trade_date <= %(d)s AND trade_date >= %(d)s::date - 20 ORDER BY 1 DESC LIMIT %(w)s
), r AS (
  SELECT ts_code, exp(sum(ln(1 + pct_change / 100.0))) - 1 AS r2 FROM ths_concept_daily
   WHERE trade_date IN (SELECT d FROM days) AND pct_change > -100
   GROUP BY ts_code HAVING count(*) = %(w)s
), top AS (
  SELECT i.ts_code, i.name, i.count, r.r2 FROM r JOIN ths_concept_index i USING (ts_code)
   WHERE i.count BETWEEN %(lo)s AND %(hi)s ORDER BY r.r2 DESC LIMIT %(k)s
), q AS (
  SELECT q.code, q.close,
         (SELECT p.close FROM daily_quotes p WHERE p.code = q.code AND p.trade_date < q.trade_date
           ORDER BY p.trade_date DESC LIMIT 1) AS pc
    FROM daily_quotes q
   WHERE q.trade_date = %(d)s AND q.volume > 0
     AND q.code IN (SELECT m.code FROM ths_concept_member m WHERE m.concept_code IN (SELECT ts_code FROM top))
)
SELECT t.ts_code AS concept_code, t.name AS concept_name, t.r2 AS board_r, q.code, q.close / q.pc - 1 AS day_r,
       s.name AS stock_name
  FROM top t JOIN ths_concept_member m ON m.concept_code = t.ts_code
  JOIN q ON q.code = m.code LEFT JOIN stocks s ON s.code = q.code
 WHERE q.pc > 0 AND q.close > 0
"""

#: 强概念本身(`_SQL_MOVERS` 的 top 段 · 认线用 · DEC-306:强势票所在板块当天没聚出涨停簇,它也有线可归)
_SQL_STRONG = """
WITH days AS (
  SELECT DISTINCT trade_date AS d FROM ths_concept_daily
   WHERE trade_date <= %(d)s AND trade_date >= %(d)s::date - 20 ORDER BY 1 DESC LIMIT %(w)s
), r AS (
  SELECT ts_code, exp(sum(ln(1 + pct_change / 100.0))) - 1 AS r2 FROM ths_concept_daily
   WHERE trade_date IN (SELECT d FROM days) AND pct_change > -100
   GROUP BY ts_code HAVING count(*) = %(w)s
)
SELECT i.ts_code, i.name, r.r2 FROM r JOIN ths_concept_index i USING (ts_code)
 WHERE i.count BETWEEN %(lo)s AND %(hi)s ORDER BY r.r2 DESC LIMIT %(k)s
"""


def strong_concept_rows(cur: Any, data_day: date_type) -> list[dict[str, Any]]:
    """当天强概念 → `home_line` 读的线行形态(簇码 = 概念码 · 没有龙头 / 簇 id · `strong_concept` 标)· 读失败照抛."""
    from src.fetch.home_line import _fetch

    lo, hi = BOARD_MEMBERS_RANGE
    rows = _fetch(
        cur,
        _SQL_STRONG,
        {"d": data_day, "w": BOARD_WINDOW_TD, "lo": lo, "hi": hi, "k": BOARD_TOP_K},
    )
    return [
        {
            "cluster_key": str(r["ts_code"]),
            "cluster_id": None,
            "cluster_name": str(r["name"] or r["ts_code"]),
            "labels": [],
            "n_up": 0,
            "strong_concept": True,
            "board_r": float(r["r2"]) if r.get("r2") is not None else None,
        }
        for r in rows
    ]


#: 流通市值(≤ 数据日最近一行)
_SQL_CIRC_MV = """
SELECT DISTINCT ON (code) code, circ_mv_yi FROM daily_basic_daily
 WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - 10 AND circ_mv_yi > 0
 ORDER BY code, trade_date DESC
"""
#: 对主驱动线的弹性(≤ 数据日最近一行 · 只覆盖持仓 / 候选宇宙 · 缺 ⇒ 不印)
_SQL_BETA = """
SELECT DISTINCT ON (code) code, driver_name, beta, rho FROM stock_main_driver_daily
 WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - 10 AND has_driver
 ORDER BY code, trade_date DESC
"""


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def pick_movers(rows: Iterable[Mapping[str, Any]], limit_of: Any) -> list[dict[str, Any]]:
    """纯函数:候选行 ⇒ 入选清单(每票只记最强概念 · 每概念 ≤ MOVER_PER_BOARD · 总数 ≤ MOVERS_MAX · 按涨幅占板幅降序).

    `limit_of(code, name) -> 板幅小数 | None`(认不出板幅 ⇒ 跳过 · 不猜)。
    """
    best: dict[str, dict[str, Any]] = {}
    for r in rows:
        code = str(r.get("code") or "")
        day_r, board_r = _f(r.get("day_r")), _f(r.get("board_r"))
        lim = limit_of(code, str(r.get("stock_name") or ""))
        if not code or day_r is None or board_r is None or not lim or lim <= 0:
            continue
        if day_r < lim * MOVER_LIMIT_SHARE or day_r >= lim * SEALED_SHARE:
            continue
        cur = best.get(code)
        if cur is None or board_r > cur["board_r"]:
            best[code] = {
                "code": code,
                "concept_code": str(r.get("concept_code") or ""),
                "concept_name": str(r.get("concept_name") or ""),
                "board_r": board_r,
                "day_r": day_r,
                "limit_pct": lim,
                "share_of_limit": day_r / lim,
            }
    per_board: dict[str, int] = {}
    out: list[dict[str, Any]] = []
    for m in sorted(best.values(), key=lambda x: (-x["board_r"], -x["share_of_limit"], x["code"])):
        if per_board.get(m["concept_code"], 0) >= MOVER_PER_BOARD:
            continue
        per_board[m["concept_code"]] = per_board.get(m["concept_code"], 0) + 1
        out.append(m)
    out.sort(key=lambda x: (-x["share_of_limit"], x["code"]))
    return out[:MOVERS_MAX]


def load_board_movers(conn: Any, data_day: date_type) -> list[dict[str, Any]]:
    """取数 + 选(读失败照抛 · 调用方记「读不到 ≠ 空」)."""
    from src.db.ignition import board_limit_pct_from_code

    lo, hi = BOARD_MEMBERS_RANGE
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_MOVERS,
            {"d": data_day, "w": BOARD_WINDOW_TD, "lo": lo, "hi": hi, "k": BOARD_TOP_K},
        )
        rows = [dict(r) for r in cur.fetchall()]
    return pick_movers(rows, lambda c, n: board_limit_pct_from_code(c, n, on=data_day))


def mover_line(m: Mapping[str, Any] | None) -> str | None:
    """预裁行上一句:哪个强概念 · 2 日涨幅 · 本票当日涨幅 / 板幅(纯函数)."""
    if not m:
        return None
    return (
        f"强概念「{m.get('concept_name') or '?'}」{BOARD_WINDOW_TD} 日 {100 * float(m['board_r']):+.1f}%"
        f" · 本票当日 {100 * float(m['day_r']):+.1f}%(板幅 {100 * float(m['limit_pct']):.0f}% 的 {100 * float(m['share_of_limit']):.0f}% · 未封板)"
    )


def size_readings(
    conn: Any, data_day: date_type, codes: list[str], peers_of: Mapping[str, list[str]]
) -> dict[str, dict[str, Any]]:
    """{code: {circ_mv_yi, mv_rank, mv_n, peer_kind, driver_name, beta, rho}}(读不到的键为 None · 不猜).

    `peers_of[code]` = 同簇的候选码(含自己);空 ⇒ 用今晚整个候选面比。名次从小到大(1 = 最小)。
    """
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_CIRC_MV, {"codes": codes, "d": data_day})
        mv = {str(r["code"]): _f(r["circ_mv_yi"]) for r in cur.fetchall()}
        cur.execute(_SQL_BETA, {"codes": codes, "d": data_day})
        beta = {str(r["code"]): dict(r) for r in cur.fetchall()}
    return {c: _size_one(c, mv, beta, peers_of.get(c) or [], codes) for c in codes}


def _size_one(
    code: str,
    mv: Mapping[str, float | None],
    beta: Mapping[str, Mapping[str, Any]],
    peers: list[str],
    face: list[str],
) -> dict[str, Any]:
    own = mv.get(code)
    use_cluster = len([p for p in peers if mv.get(p)]) >= 3
    pool = [mv[p] for p in (peers if use_cluster else face) if mv.get(p)]
    rank = (
        1 + sum(1 for x in pool if x is not None and own is not None and x < own) if own else None
    )
    b = beta.get(code) or {}
    return {
        "circ_mv_yi": own,
        "mv_rank": rank,
        "mv_n": len(pool) if own else None,
        "peer_kind": "同簇" if use_cluster else "候选面",
        "driver_name": b.get("driver_name"),
        "beta": _f(b.get("beta")),
        "rho": _f(b.get("rho")),
    }


def size_line(s: Mapping[str, Any] | None) -> str:
    """「流通 42 亿 · 同簇 2/9(小→大)· 对主驱动「PCB」β 1.6」· 缺的印 —(纯函数)."""
    if not s or s.get("circ_mv_yi") is None:
        return "流通市值 —"
    out = f"流通 {float(s['circ_mv_yi']):.0f} 亿 · {s.get('peer_kind')} {s.get('mv_rank')}/{s.get('mv_n')}(小→大)"
    if s.get("beta") is not None:
        out += f" · 对主驱动「{s.get('driver_name') or '?'}」β {float(s['beta']):.2f}"
        if s.get("rho") is not None:
            out += f"(ρ {float(s['rho']):.2f} · ρ 低时 β 不可信)"
    return out


__all__ = [
    "BOARD_MEMBERS_RANGE",
    "BOARD_TOP_K",
    "BOARD_WINDOW_TD",
    "FACE_SOURCE_BOARD_MOVERS",
    "MOVERS_MAX",
    "MOVER_LIMIT_SHARE",
    "MOVER_PER_BOARD",
    "SEALED_SHARE",
    "load_board_movers",
    "mover_line",
    "pick_movers",
    "size_line",
    "size_readings",
]
