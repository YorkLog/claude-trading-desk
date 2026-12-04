"""方向资金温度(DEC-270 · 3.1-C ① · 2026-10-04)· 0-LLM · 盘中每 5 分钟随读数表一轮.

## 病(讨论稿 `DISCUSSION-2026-10-04-intraday-and-style-switch.md` §1 · 盘点 #2)

iFinD 问财全市场资金流快照每 5 分钟拉一次(一次约 5,549 行 · 主力 / 特大 / 中 / 小单),**取到即丢** ——
只留读数表三类票(日 6~23 只);而两槽 spec 第 4 步要的「映射板块 30 分钟资金」,源 09-17 已删,那一格一直是空的。

## 做什么(同一次调用 · 不加配额)

按组聚合主力净额(`main_net` = 特大 + 大 · 元 → 亿):
- 每条 active 方向的 **研究面**(`key_stocks` ∪ 链图)与 **映射板块**(`parallel_sectors` 概念成员 · `radar_only` 不算)
  —— 成员口径与证据包点火榜同一个读口(`direction_ignition.load_direction_members`);
- **昨日市场主线**前 `TOP_CLUSTERS` 簇(`market_mainline_daily` 最近一个 < 今日的交易日 · 涨停成员 ∪ 簇内强候选);
- **全市场**。
每组:有读数只数 / 主力净额合计 / 净流入只数占比。当日逐轮追加进 `intraday_analysis(task_id='direction_flow_5min')` 一行
(删后插 · `analysis_layer.series`),两槽就绪包印「方向资金温度」段:现值 + 近 `WINDOW_MIN` 分钟变化。

## 读法

主力净额是**当日累计**;「近 30 分钟 Δ」= 现值 − 30 分钟前那一轮的值(两轮都在才算)。⚠️ 问财的「主力」是按单笔金额分档,
不是按账户身份 —— 游资大单、量化拆单都可能落在任一档;它回答「大单在买还是在卖」,不回答「谁在买」(谁在买看博弈表)。

## 🔴 红线 8

只聚合读数:不产判断、不武装、不推卡;读失败只少这一段(调用方 try 包住 · 不拖垮读数表那一轮)。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.fetch.home_line import (
    HOME_MEMBERS_ROW_KEY,
    LINE_ROW_COLUMNS,
    load_line_members_or_listed,
)

logger = get_logger("fetch")

TASK_ID = "direction_flow_5min"
#: 「近 N 分钟变化」的 N(两槽 spec 第 4 步原文「30 分钟资金」)
WINDOW_MIN = 30
#: 昨日市场主线取前几簇
TOP_CLUSTERS = 10

#: 整页都读(归属要在当天所有线里认 · DEC-306 评审 L4)· 前 `TOP_CLUSTERS` 簇在 Python 里截
_SQL_CLUSTERS = f"""
SELECT trade_date, {LINE_ROW_COLUMNS}
FROM market_mainline_daily
WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date < %(d)s)
ORDER BY rank
"""
_SQL_ROW = (
    "SELECT analysis_layer FROM intraday_analysis WHERE date = %(d)s AND task_id = %(t)s "
    "ORDER BY id DESC LIMIT 1"
)
_SQL_DEL = "DELETE FROM intraday_analysis WHERE date = %(d)s AND task_id = %(t)s"
_SQL_INS = """
INSERT INTO intraday_analysis
    (date, task_id, category, scope, themes, stock_codes,
     data_layer, analysis_layer, meta_layer, confidence, data_freshness, source_type)
VALUES (%(d)s, %(t)s, 'capital_flow', 'sector', NULL, NULL,
        %(data)s, %(analysis)s, %(meta)s, NULL, 'L1', 'local_fetch')
"""

_CLUSTER_CACHE: dict[date, list[dict[str, Any]]] = {}


def _codes_of(v: Any) -> set[str]:
    out: set[str] = set()
    for e in v or []:
        if isinstance(e, dict) and e.get("code"):
            out.add(str(e["code"]))
        elif isinstance(e, str) and e:
            out.add(e)
    return out


def load_cluster_rows(conn: Any, d: date) -> list[dict[str, Any]]:
    """昨日市场主线前 `TOP_CLUSTERS` 簇(每日一次 · 进程内缓存 · 读失败返 [] 并打 warning)·
    每行挂上**归属本线**的成员(`HOME_MEMBERS_ROW_KEY` · 一票一源 · 归属读失败 ⇒ 不挂 · 按名单)."""
    if d in _CLUSTER_CACHE:
        return _CLUSTER_CACHE[d]
    rows: list[dict[str, Any]] = []
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_CLUSTERS, {"d": d})
            page = [dict(r) for r in cur.fetchall()]
        if page:
            hm, why = load_line_members_or_listed(conn, page, page[0]["trade_date"], who=TASK_ID)
            for r in page:
                if why is None:
                    r[HOME_MEMBERS_ROW_KEY] = hm.get(str(r.get("cluster_key") or ""), set())
        rows = [r for r in page if int(r.get("rank") or 10**6) <= TOP_CLUSTERS]
    except Exception as e:  # noqa: BLE001 · 只少「昨日主线」这一类
        logger.warning(f"direction_flow · 主线簇读取失败 · {type(e).__name__}: {e!s:.100}")
        return rows
    _CLUSTER_CACHE.clear()
    _CLUSTER_CACHE[d] = rows
    return rows


def build_groups(dms: list[Any], cluster_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """聚合分组(纯函数)· 方向:研究面(key_stocks ∪ 链图)+ 映射板块(概念成员)· 簇:(涨停成员 ∪ 簇内强候选)∩ 归属本线
    (行上有 `HOME_MEMBERS_ROW_KEY` 才截 · 缺 = 旧口径名单).

    `dms` = `direction_ignition.load_direction_members` 的返回(每项 `.key` / `.name` / `.members` {code: 来源集});
    读数表那一轮已经读过它,这里直接复用,不另读。
    """
    groups: list[dict[str, Any]] = []
    for dm in dms or []:
        research = {c for c, src in dm.members.items() if set(src) & {"key_stocks", "chain"}}
        mapped = {
            c for c, src in dm.members.items() if any(str(s).startswith("concept:") for s in src)
        }
        groups.append(
            {"key": f"dir:{dm.key}", "name": dm.name, "kind": "research", "codes": research}
        )
        if mapped:
            groups.append(
                {"key": f"map:{dm.key}", "name": dm.name, "kind": "mapped", "codes": mapped}
            )
    for r in cluster_rows or []:
        rank = int(r.get("rank") or 0)
        listed = _codes_of(r.get("hit_codes")) | _codes_of(r.get("surge_codes"))
        hm = r.get(HOME_MEMBERS_ROW_KEY)
        groups.append(
            {
                "key": f"cl:{rank}",
                "name": f"#{rank} {r.get('cluster_name') or '?'}",
                "kind": "cluster",
                "codes": listed & set(hm) if hm is not None else listed,
            }
        )
    return groups


def aggregate(snaps: list[dict[str, Any]], groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按组聚合主力净额(纯函数)· 无读数的票不进分母 · 组内一只都没读到 ⇒ 净额 None(不写 0)."""
    net_by_code: dict[str, float] = {}
    for s in snaps:
        v = s.get("main_net")
        if v is not None:
            net_by_code[str(s.get("code"))] = float(v)

    def _one(key: str, name: str, kind: str, codes: set[str] | None) -> dict[str, Any]:
        vals = (
            list(net_by_code.values())
            if codes is None
            else [net_by_code[c] for c in codes if c in net_by_code]
        )
        return {
            "key": key,
            "name": name,
            "kind": kind,
            "n_members": len(net_by_code) if codes is None else len(codes),
            "n_hit": len(vals),
            "net_yi": round(sum(vals) / 1e8, 3) if vals else None,
            "pos_share": round(sum(1 for v in vals if v > 0) / len(vals), 3) if vals else None,
        }

    out = [_one("market", "全市场", "market", None)]
    out += [_one(g["key"], g["name"], g["kind"], set(g["codes"])) for g in groups]
    return out


def merge_round(prev: dict[str, Any] | None, ts: str, agg: list[dict[str, Any]]) -> dict[str, Any]:
    """把本轮并进当日 analysis_layer(纯函数)· 同一 ts 重跑覆盖而不是重复追加."""
    series = [s for s in (prev or {}).get("series") or [] if s.get("ts") != ts]
    series.append({"ts": ts, "nets": {a["key"]: a["net_yi"] for a in agg}})
    series.sort(key=lambda s: str(s.get("ts")))
    return {"latest_ts": series[-1]["ts"], "latest": agg, "series": series}


def delta_over(
    series: list[dict[str, Any]], key: str, window_min: int = WINDOW_MIN
) -> float | None:
    """最新一轮 − 不晚于「最新 − window_min 分钟」的最近一轮(纯函数)· 任一端缺 ⇒ None."""
    if not series:
        return None
    last = series[-1]
    try:
        t_last = datetime.fromisoformat(str(last["ts"]))
    except (KeyError, ValueError):
        return None
    cut = t_last - timedelta(minutes=window_min)
    base = None
    for s in series[:-1]:
        try:
            if datetime.fromisoformat(str(s["ts"])) <= cut:
                base = s
        except (KeyError, ValueError):
            continue
    if base is None:
        return None
    a, b = (last.get("nets") or {}).get(key), (base.get("nets") or {}).get(key)
    if a is None or b is None:
        return None
    return round(float(a) - float(b), 3)


def record_round(
    conn: Any, d: date, ts: str, snaps: list[dict[str, Any]], dms: list[Any]
) -> dict[str, Any]:
    """一轮:分组 → 聚合 → 并进当日行(savepoint 内删后插)· 返 {groups, snap_rows, rounds}."""
    groups = build_groups(dms, load_cluster_rows(conn, d))
    agg = aggregate(snaps, groups)
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_ROW, {"d": d, "t": TASK_ID})
        r = cur.fetchone()
        merged = merge_round((r or {}).get("analysis_layer"), ts, agg)
        cur.execute(_SQL_DEL, {"d": d, "t": TASK_ID})
        cur.execute(
            _SQL_INS,
            {
                "d": d,
                "t": TASK_ID,
                "data": json.dumps({"snap_rows": len(snaps)}, ensure_ascii=False),
                "analysis": json.dumps(merged, ensure_ascii=False, default=str),
                "meta": json.dumps(
                    {"window_min": WINDOW_MIN, "top_clusters": TOP_CLUSTERS, "unit": "亿元"},
                    ensure_ascii=False,
                ),
            },
        )
    return {"groups": len(groups), "snap_rows": len(snaps), "rounds": len(merged["series"])}


def latest_row(conn: Any, d: date) -> dict[str, Any] | None:
    """当日行的 analysis_layer(读口 · 就绪包用)· 无行 ⇒ None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_ROW, {"d": d, "t": TASK_ID})
        r = cur.fetchone()
    return dict(r["analysis_layer"]) if r and r.get("analysis_layer") else None


def _yi(v: Any, signed: bool = True) -> str:
    if v is None:
        return "—"
    return f"{float(v):+.2f}" if signed else f"{float(v):.2f}"


def _cell(a: dict[str, Any], series: list[dict[str, Any]]) -> str:
    dlt = delta_over(series, a["key"])
    pos = a.get("pos_share")
    return (
        f"{a.get('n_hit')}/{a.get('n_members')} 只 {_yi(a.get('net_yi'))} 亿"
        f"(近 {WINDOW_MIN} 分钟 {_yi(dlt)})· 净流入 {f'{float(pos) * 100:.0f}%' if pos is not None else '—'}"
    )


def temperature_lines(row: dict[str, Any] | None) -> list[str]:
    """就绪包「方向资金温度」段(纯函数)· 无行如实一行(不是「今天没资金」)."""
    head = (
        f"## 方向资金温度(iFinD 问财全市场快照 · 主力净额 = 特大 + 大 · 当日累计 · 亿 · 近 {WINDOW_MIN} 分钟 Δ · "
        "只是读数,回答「大单在买还是在卖」不回答「谁在买」)"
    )
    if not row or not row.get("latest"):
        return [
            head,
            "(本日无行:读数表 5 分钟 job 未跑 / 快照取数失败 / 源自报隔日 —— 不是「方向没资金」)",
        ]
    series = row.get("series") or []
    latest = {a["key"]: a for a in row.get("latest") or []}
    out = [head, f"- 快照时刻 {str(row.get('latest_ts'))[11:16]} · 当日 {len(series)} 轮"]
    mk = latest.get("market")
    if mk:
        out.append(f"- 全市场:{_cell(mk, series)}")
    dirs = [a for a in row.get("latest") or [] if a.get("kind") == "research"]
    if dirs:
        out.append(
            "- **active 方向**(研究面 = key_stocks ∪ 链图 | 映射板块 = parallel_sectors 概念成员):"
        )
        for a in dirs:
            m = latest.get("map:" + a["key"][4:])
            out.append(
                f"  - {a['name']}:研究面 {_cell(a, series)}"
                + (f" | 映射板块 {_cell(m, series)}" if m else " | 映射板块 —(无映射)")
            )
    cls = [a for a in row.get("latest") or [] if a.get("kind") == "cluster"]
    if cls:
        out.append("- **昨日市场主线**(涨停成员 ∪ 簇内强候选):")
        for a in cls:
            out.append(f"  - {a['name']}:{_cell(a, series)}")
    return out


__all__ = [
    "TASK_ID",
    "TOP_CLUSTERS",
    "WINDOW_MIN",
    "aggregate",
    "delta_over",
    "build_groups",
    "latest_row",
    "load_cluster_rows",
    "merge_round",
    "record_round",
    "temperature_lines",
]
