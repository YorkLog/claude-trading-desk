"""题材簇的机器提议(派工单 B1 组 B5 第 1 条 · 0-LLM · 收盘后每晚 · 规则 `cluster.theme_cluster`)

哪几条原因词线是同一件事 —— 机器只提议,认不认归研判场(`theme_cluster.record_cluster_ruling`)。依据三样并排印(不合成一个分):

1. **原因词共现**:近 `COOCCUR_LOOKBACK_TD` 个交易日同一只票的涨停原因里同时带两条线的原因词 · 共现票数 ÷ 较小一条线成员数
2. **成员重合度**(🔴 全盘复盘 12-03 · B5 / M093:改按**归属之前**的原料):两条线的涨停 / 炸板原因**原文**里(近 `COOCCUR_LOOKBACK_TD`
   个数据日)同时出现两条线词的票数 ÷ 两条线原文票数的较小者(市场自己说的「为什么动」)· 不再用一票一源归属之后的成员(两者几乎
   不相交 · 1,596 对最大 0.071)· 不用概念成分交集(挂名 · 禁区 DEC-306)
3. **近 20 日同涨跌**:两条线成员篮子(等权)日收益的相关(`CORR_WINDOW_TD` 日)

三样各自过门槛(滚动口径 `rolling_thresholds` 的 `cluster.cooccur_min` / `cluster.overlap_min` / `cluster.corr20_min`),
两两三样都过的线连成组(连通分量 · 一组至多 `MAX_LINES_PER_PROPOSAL` 条)· 组内三样取各对最小值写表 `theme_cluster_proposal_daily`。
同晚也给有效簇重算机器初归的核心池(`theme_cluster.refresh_machine_pool`)。
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 原因词共现与成员面回看几个交易日(B 类)
COOCCUR_LOOKBACK_TD = 5
#: 同涨跌相关的窗(交易日 · 规则原文「近 20 日」)
CORR_WINDOW_TD = 20
#: 一个提议最多几条线(再多 = 泛词把不相干的线连起来了 · 只留连接最多的几条)
MAX_LINES_PER_PROPOSAL = 6
#: 三样门槛的默认值(滚动口径样本不足时 · 与 `rolling_thresholds.DEFAULTS` 同值)
DEFAULT_COOCCUR_MIN = 0.3
DEFAULT_OVERLAP_MIN = 0.2
DEFAULT_CORR20_MIN = 0.6
#: 作业名
JOB_ID = "cluster_proposals"

_CN = timezone(timedelta(hours=8))

_SQL_PAGE = """
SELECT trade_date, cluster_key, cluster_name, n_up, hit_codes, first_boards, second_boards, high_boards, surge_codes,
       blowup_codes, leader_code
  FROM market_mainline_daily WHERE trade_date = ANY(%(days)s) ORDER BY trade_date DESC, rank
"""
_SQL_DAYS = (
    "SELECT trade_date FROM trade_calendar WHERE trade_date <= %(d)s AND is_trading_day "
    "ORDER BY trade_date DESC LIMIT %(n)s"
)
_SQL_REASONS = """
SELECT code, trade_date, reason FROM limit_list_daily
 WHERE trade_date = ANY(%(days)s) AND limit_status IN ('U', 'Z') AND reason IS NOT NULL
"""
_SQL_CLOSES = """
SELECT code, trade_date, close FROM daily_quotes
 WHERE code = ANY(%(codes)s) AND trade_date = ANY(%(days)s) ORDER BY code, trade_date
"""


def _all(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def _days(conn: Any, d: date, n: int) -> list[date]:
    return [r["trade_date"] for r in _all(conn, _SQL_DAYS, {"d": d, "n": n})]


def word_of(line_key: str) -> str:
    """`reason:<词>` ⇒ 词(纯函数)."""
    return str(line_key).split(":", 1)[1] if ":" in str(line_key) else str(line_key)


def candidate_lines(conn: Any, d: date) -> list[str]:
    """当晚候选的原因词线 = 数据日 `d` 那一页主线页上的全部 `reason:` 线(宽概念 >250 · 属性概念照护栏拦)."""
    from src.fetch.home_line import row_codes

    rows = _all(conn, _SQL_PAGE, {"days": [d]})
    return [
        str(r["cluster_key"])
        for r in rows
        if str(r.get("cluster_key") or "").startswith("reason:")
        and not guarded_line(str(r["cluster_key"]), len(row_codes(r)))
    ]


def members_by_line(conn: Any, d: date, lines: Sequence[str]) -> dict[str, set[str]]:
    """近 `COOCCUR_LOOKBACK_TD` 个交易日主线页上每条线出现过的票(成员面 · 归属按页)."""
    from src.fetch.home_line import row_codes

    days = _days(conn, d, COOCCUR_LOOKBACK_TD)
    want = set(lines)
    out: dict[str, set[str]] = {k: set() for k in lines}
    for r in _all(conn, _SQL_PAGE, {"days": days}):
        k = str(r.get("cluster_key") or "")
        if k in want:
            out[k] |= row_codes(r)
    return out


def raw_overlap(
    reasons: Sequence[Mapping[str, Any]], wa: str, wb: str
) -> tuple[float | None, int, int]:
    """成员重合度(纯函数 · B5):原因原文里两个词都出现的票数 ÷ 两条线原文票数的较小者 ⇒ (重合度, 原文票数 a, b)·
    任一条线原文 0 票 ⇒ None(不当 0)."""
    if not wa or not wb:
        return None, 0, 0
    ca = {str(r["code"]) for r in reasons if wa in str(r.get("reason") or "")}
    cb = {str(r["code"]) for r in reasons if wb in str(r.get("reason") or "")}
    both = {
        str(r["code"])
        for r in reasons
        if wa in str(r.get("reason") or "") and wb in str(r.get("reason") or "")
    }
    m = min(len(ca), len(cb))
    if m <= 0:
        return None, len(ca), len(cb)
    return round(len(both) / m, 4), len(ca), len(cb)


def guarded_line(key: str, n_members: int) -> bool:
    """护栏照带(纯函数):成员 > 250 的宽概念 · 属性概念按名字拦(主线页同一把尺)."""
    from src.fetch.market_mainline_daily import MAX_CLUSTER_MEMBERS, is_attribute_concept

    return n_members > MAX_CLUSTER_MEMBERS or is_attribute_concept(word_of(key))


def jaccard(a: set[str], b: set[str]) -> float | None:
    """两个成员面的 Jaccard(纯函数 · 都空 ⇒ None)."""
    u = a | b
    return round(len(a & b) / len(u), 4) if u else None


def cooccur_of(
    reasons: Sequence[Mapping[str, Any]], wa: str, wb: str, na: int, nb: int
) -> float | None:
    """原因词共现(纯函数):原因里两个词都出现的票数 ÷ 较小一条线成员数(封顶 1)· 成员面空 / 词空 ⇒ None."""
    m = min(na, nb)
    if m <= 0 or not wa or not wb:
        return None
    hits = {
        str(r["code"])
        for r in reasons
        if wa in str(r.get("reason") or "") and wb in str(r.get("reason") or "")
    }
    return round(min(1.0, len(hits) / m), 4)


def basket_returns(
    closes: Mapping[str, Sequence[tuple[date, float]]], codes: set[str], days: Sequence[date]
) -> list[float | None]:
    """成员篮子等权日收益(纯函数 · 按 `days` 升序 · 一天里有收益的成员 <2 只 ⇒ None)."""
    by = {c: dict(v) for c, v in closes.items() if c in codes}
    out: list[float | None] = []
    for i in range(1, len(days)):
        d0, d1 = days[i - 1], days[i]
        rs = [px[d1] / px[d0] - 1.0 for px in by.values() if px.get(d0) and px.get(d1)]
        out.append(sum(rs) / len(rs) if len(rs) >= 2 else None)
    return out


def corr_of(a: Sequence[float | None], b: Sequence[float | None]) -> tuple[float | None, int]:
    """两串收益的相关(纯函数 · 两边都有的日子 · <5 个配对 / 方差为 0 ⇒ None)."""
    pairs = [(x, y) for x, y in zip(a, b, strict=False) if x is not None and y is not None]
    n = len(pairs)
    if n < 5:
        return None, n
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    vx = sum((x - mx) ** 2 for x, _ in pairs)
    vy = sum((y - my) ** 2 for _, y in pairs)
    if vx <= 0 or vy <= 0:
        return None, n
    return round(sum((x - mx) * (y - my) for x, y in pairs) / math.sqrt(vx * vy), 4), n


def pair_evidence(conn: Any, d: date, line_keys: list[str]) -> list[dict[str, Any]]:
    """两两线的三样依据 ⇒ `[{a, b, cooccur, overlap, corr20, n20, n_a, n_b}]`(a < b)."""
    keys = sorted(dict.fromkeys(k for k in line_keys if k))
    if len(keys) < 2:
        return []
    mem = members_by_line(conn, d, keys)
    reasons = _all(conn, _SQL_REASONS, {"days": _days(conn, d, COOCCUR_LOOKBACK_TD)})
    cdays = sorted(_days(conn, d, CORR_WINDOW_TD + 1))
    allc = sorted({c for v in mem.values() for c in v})
    closes: dict[str, list[tuple[date, float]]] = {}
    for r in _all(conn, _SQL_CLOSES, {"codes": allc, "days": cdays}) if allc else []:
        if r.get("close") is not None:
            closes.setdefault(str(r["code"]), []).append((r["trade_date"], float(r["close"])))
    rets = {k: basket_returns(closes, mem[k], cdays) for k in keys}
    out: list[dict[str, Any]] = []
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            c20, n20 = corr_of(rets[a], rets[b])
            ov, ra, rb = raw_overlap(reasons, word_of(a), word_of(b))
            out.append(
                {
                    "a": a,
                    "b": b,
                    "cooccur": cooccur_of(
                        reasons, word_of(a), word_of(b), len(mem[a]), len(mem[b])
                    ),
                    "overlap": ov,
                    "overlap_basis": "raw_reason",
                    "raw_n_a": ra,
                    "raw_n_b": rb,
                    "corr20": c20,
                    "n20": n20,
                    "n_a": len(mem[a]),
                    "n_b": len(mem[b]),
                }
            )
    return out


def group_pairs(pairs: list[dict[str, Any]], thresholds: dict[str, float]) -> list[dict[str, Any]]:
    """三样都过门槛的对连成组(纯函数)⇒ `[{member_lines, cooccur, overlap, corr20, pairs}]`(组内两两取最小 ·
    一组至多 `MAX_LINES_PER_PROPOSAL` 条:超了留连接最多的几条)."""
    ok = [
        p
        for p in pairs
        if all(
            p.get(k) is not None and float(p[k]) >= float(thresholds[k])
            for k in ("cooccur", "overlap", "corr20")
        )
    ]
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for p in ok:
        ra, rb = find(p["a"]), find(p["b"])
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    groups: dict[str, set[str]] = {}
    for p in ok:
        groups.setdefault(find(p["a"]), set()).update((p["a"], p["b"]))
    out = []
    for g in groups.values():
        deg = {x: sum(1 for p in ok if x in (p["a"], p["b"]) and {p["a"], p["b"]} <= g) for x in g}
        keep = set(sorted(g, key=lambda x: (-deg[x], x))[:MAX_LINES_PER_PROPOSAL])
        ps = [p for p in ok if {p["a"], p["b"]} <= keep]
        if len(keep) < 2 or not ps:
            continue
        out.append(
            {
                "member_lines": sorted(keep),
                "cooccur": min(float(p["cooccur"]) for p in ps),
                "overlap": min(float(p["overlap"]) for p in ps),
                "corr20": min(float(p["corr20"]) for p in ps),
                "pairs": ps,
            }
        )
    return sorted(out, key=lambda g: (-len(g["member_lines"]), g["member_lines"]))


def thresholds_at(conn: Any, d: date) -> dict[str, Any]:
    """当晚三样门槛(滚动口径现值 · 读到 d 为止算的那一行)⇒ {cooccur, overlap, corr20, basis:{键: 口径}}."""
    from src.analytics.rolling_thresholds import describe

    out: dict[str, Any] = {"basis": {}}
    for k, key, dflt in (
        ("cooccur", "cluster.cooccur_min", DEFAULT_COOCCUR_MIN),
        ("overlap", "cluster.overlap_min", DEFAULT_OVERLAP_MIN),
        ("corr20", "cluster.corr20_min", DEFAULT_CORR20_MIN),
    ):
        dsc = describe(key, conn=conn, as_of=d, default=dflt)
        out[k] = float(dsc["value"] if dsc.get("value") is not None else dflt)
        out["basis"][k] = {"key": key, "basis": dsc.get("basis"), "calc_date": dsc.get("calc_date")}
    return out


# rule:cluster.theme_cluster
def propose(conn: Any, d: date) -> list[dict[str, Any]]:
    """数据日 `d` 的提议(不写库)⇒ `[{proposal_code, name, member_lines, n_codes, cooccur, overlap, corr20, pairs, thresholds}]`."""
    lines = candidate_lines(conn, d)
    pairs = pair_evidence(conn, d, lines)
    th = thresholds_at(conn, d)
    page = {str(r["cluster_key"]): r for r in _all(conn, _SQL_PAGE, {"days": [d]})}
    mem = members_by_line(conn, d, lines) if lines else {}
    out = []
    groups = group_pairs(pairs, {k: th[k] for k in ("cooccur", "overlap", "corr20")})
    for i, g in enumerate(groups, start=1):
        top = max(g["member_lines"], key=lambda k: (int((page.get(k) or {}).get("n_up") or 0), k))
        out.append(
            {
                "proposal_code": f"P{d:%Y%m%d}-{i}",
                "name": str((page.get(top) or {}).get("cluster_name") or word_of(top)),
                "member_lines": g["member_lines"],
                "n_codes": len(set().union(*(mem.get(k, set()) for k in g["member_lines"]))),
                "cooccur": g["cooccur"],
                "overlap": g["overlap"],
                "corr20": g["corr20"],
                "pairs": g["pairs"],
                "thresholds": th,
            }
        )
    return out


_SQL_INSERT = """
INSERT INTO theme_cluster_proposal_daily
  (trade_date, proposal_code, name, member_lines, n_codes, cooccur, overlap, corr20, pairs, thresholds, built_at)
VALUES (%(d)s, %(pc)s, %(n)s, %(l)s, %(nc)s, %(co)s, %(ov)s, %(c20)s, %(pairs)s, %(th)s, now())
"""


# rule:cluster.theme_cluster
def run_cluster_proposals(conn: Any, d: date) -> dict[str, Any]:
    """落 `theme_cluster_proposal_daily`(同日整日重写 · 幂等)+ 有效簇重算机器初归核心池 ⇒ 回执 {proposals, pools, thresholds}. 不 commit."""
    from src.db import theme_cluster as tc

    props = propose(conn, d)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM theme_cluster_proposal_daily WHERE trade_date = %s", (d,))
        for p in props:
            cur.execute(
                _SQL_INSERT,
                {
                    "d": d,
                    "pc": p["proposal_code"],
                    "n": p["name"],
                    "l": p["member_lines"],
                    "nc": p["n_codes"],
                    "co": p["cooccur"],
                    "ov": p["overlap"],
                    "c20": p["corr20"],
                    "pairs": json.dumps(p["pairs"], ensure_ascii=False),
                    "th": json.dumps(p["thresholds"], ensure_ascii=False, default=str),
                },
            )
    at = datetime.combine(d, time(20, 0), tzinfo=_CN)
    pools: dict[str, int] = {}
    for c in tc.valid_clusters(conn, at):
        try:
            with conn.transaction():
                pools[c["cluster_code"]] = len(
                    tc.refresh_machine_pool(conn, c["cluster_code"], d, as_of=at)
                )
        except Exception as e:  # noqa: BLE001 · 一个簇的池算不出不连坐别的簇(回执如实记)
            pools[c["cluster_code"]] = -1
            logger.warning(
                f"cluster_proposals · {c['cluster_code']} 核心池重算失败 · {type(e).__name__}: {e!s:.120}"
            )
    th = props[0]["thresholds"] if props else thresholds_at(conn, d)
    gates = gate_counts(pair_evidence(conn, d, candidate_lines(conn, d)), th)
    return {
        "trade_date": d.isoformat(),
        "proposals": [{k: p[k] for k in ("proposal_code", "name", "member_lines")} for p in props],
        "pools": pools,
        "thresholds": th,
        **gates,
        "written": len(props),
        "status_line": status_line(gates, len(props)),
    }


def gate_counts(pairs: Sequence[Mapping[str, Any]], th: Mapping[str, Any]) -> dict[str, Any]:
    """回执读数(纯函数 · B5 / M050):候选对数 · 过各门的对数 · 三门都过的对数."""
    passed = {
        k: sum(1 for p in pairs if p.get(k) is not None and float(p[k]) >= float(th[k]))
        for k in ("cooccur", "overlap", "corr20")
    }
    all3 = sum(
        1
        for p in pairs
        if all(
            p.get(k) is not None and float(p[k]) >= float(th[k])
            for k in ("cooccur", "overlap", "corr20")
        )
    )
    return {"n_pairs": len(pairs), "passed": passed, "passed_all": all3}


#: 三样的人话名(回执状态行)
GATE_CN = {"cooccur": "原因词共现", "overlap": "原文重合度", "corr20": "近 20 日同涨跌"}


def status_line(gates: Mapping[str, Any], written: int) -> str:
    """回执状态行(纯函数):写了几行;0 行 ⇒ 不写「成功」,写「0 提议 · 最紧的一样是 X」(过门的对数最少的那一样)."""
    n = int(gates.get("n_pairs") or 0)
    ps = dict(gates.get("passed") or {})
    if written > 0:
        return f"{written} 提议 · 候选 {n} 对 · 三门都过 {gates.get('passed_all')} 对"
    if not ps or n == 0:
        return f"0 提议 · 候选 {n} 对(当晚主线页原因词线不足两条)"
    tight = min(ps, key=lambda k: (ps[k], k))
    return (
        f"0 提议 · 最紧的一样是 {GATE_CN.get(tight, tight)}(候选 {n} 对 · 过门 "
        + " · ".join(f"{GATE_CN.get(k, k)} {v}" for k, v in ps.items())
        + ")"
    )


@scheduled_job(
    trigger="cron",
    operation="cluster_proposals",  # 字面量:作业漏登检查器按源码静态认 operation(= JOB_ID)
    trading_day_only=True,
    hour=20,
    minute=10,
    day_of_week="mon-fri",
    misfire_grace_time=1800,
)
def job_cluster_proposals() -> dict[str, Any]:
    """交易日 20:10 · 题材簇机器提议 + 有效簇核心池重算(0-LLM · 主线页晚版 20:02 之后 · 幂等)."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    with db_session() as conn:
        res = run_cluster_proposals(conn, today_cn())
        conn.commit()
    return res


__all__ = [
    "COOCCUR_LOOKBACK_TD",
    "CORR_WINDOW_TD",
    "DEFAULT_CORR20_MIN",
    "DEFAULT_COOCCUR_MIN",
    "DEFAULT_OVERLAP_MIN",
    "JOB_ID",
    "MAX_LINES_PER_PROPOSAL",
    "basket_returns",
    "candidate_lines",
    "cooccur_of",
    "corr_of",
    "group_pairs",
    "gate_counts",
    "guarded_line",
    "jaccard",
    "raw_overlap",
    "status_line",
    "job_cluster_proposals",
    "members_by_line",
    "pair_evidence",
    "propose",
    "run_cluster_proposals",
    "thresholds_at",
    "word_of",
]
