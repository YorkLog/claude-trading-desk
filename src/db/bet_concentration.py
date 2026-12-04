"""在途买单集中度读数(写口回执用 · 只显形不拦 · 0 LLM)· 2026-10-04 全链演练 ·用户拍板(略)

## 病(演练庭 2026-10-03)

六张买单里四张(603127 / 603538 / 000739 / 688105 · 合计 48.1%)押在同一条创新药链、同一个主线簇 311,
庭自己在终稿里写「四张会同时证伪 · 只显形不设上限」—— 设计允许(DEC-204 §3 / DEC-206 · 方向级信封是「幽灵闸」),
但有三处盲区:
1. **证据包在庭前渲染**,集中度三行只数已持仓与已武装的腿 ⇒ 当晚新下的单一张都不在机器读数里,48.1% 是庭自己算的;
2. 落库的证伪对象各是各的「收盘跌破某价」⇒ 按证伪对象分组抓不到共同风险,共同风险在**同方向 / 同主线簇**;
3. 相关性读数只覆盖持仓之间(`evidence_pack_render._holdings_corr_line`),候选与候选、候选与持仓之间庭上没有读数。

## 做什么

`record_trade_plan` 写买入单时(同一事务 · 本单已落),机器当场算**含本单**的:同方向合计 · 同主线簇合计 ·
共用的非价格证伪(断板 / 簇家数)· 本票与其他在途买单和持仓的 60 日收益相关(≥ `CORR_FLAG`),写进回执。
**不拦、不减档、不改仓位**(建议侧不打折 · DEC-181 / DEC-206);庭在终稿集中度格显式回答。
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.db.trade_plans import TERMINAL_STATUS_SQL_IN

logger = get_logger("db")

#: 相关性点名线(60 日日收益 Pearson)· 与 `_holdings_corr_line` 的持仓两两相关同一量纲
CORR_FLAG = 0.6
CORR_WINDOW = 60
_SHARED_FALSIFIER_KINDS = ("leader_break", "cluster_count")


def falsifier_signature(f: Any) -> str | None:
    """可共用的证伪签名(断板 / 簇家数)· 价格类证伪是单票的,返 None(纯函数)."""
    if not isinstance(f, dict):
        return None
    kind = str(f.get("kind") or "")
    if kind == "leader_break" and f.get("leader_code"):
        return f"龙头 {f['leader_code']} 断板"
    if kind == "cluster_count" and f.get("cluster_key"):
        return f"簇 {f['cluster_key']} 涨停家数"
    return None


def pearson(a: list[float], b: list[float]) -> float | None:
    """两列等长收益的 Pearson 相关 · 不足 20 个点或方差为 0 ⇒ None(纯函数)."""
    n = min(len(a), len(b))
    if n < 20:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=False))
    return cov / math.sqrt(va * vb)


def build_readout(
    code: str,
    book: list[dict[str, Any]],
    clusters: dict[str, list[tuple[int, str]]],
    corr: dict[str, float],
) -> dict[str, Any]:
    """纯函数 · `book` = 在途买单(含本单)每行 {code, name, target_position_pct, direction_key, falsifier}。"""
    me = [r for r in book if str(r["code"]) == code]
    my_dirs = {str(r["direction_key"]) for r in me if r.get("direction_key")}
    my_clusters = {cid for cid, _ in clusters.get(code, [])}
    my_sigs = {s for r in me if (s := falsifier_signature(r.get("falsifier")))}

    def _w(r: dict[str, Any]) -> float:
        try:
            return float(r.get("target_position_pct") or 0.0)
        except (TypeError, ValueError):
            return 0.0

    by_dir: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_cluster: dict[int, list[dict[str, Any]]] = defaultdict(list)
    by_sig: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in book:
        c = str(r["code"])
        if r.get("direction_key") and str(r["direction_key"]) in my_dirs:
            by_dir[str(r["direction_key"])].append(r)
        for cid, _name in clusters.get(c, []):
            if cid in my_clusters:
                by_cluster[cid].append(r)
        s = falsifier_signature(r.get("falsifier"))
        if s and s in my_sigs:
            by_sig[s].append(r)

    def _group(rows: list[dict[str, Any]]) -> dict[str, Any]:
        uniq = {str(r["code"]): r for r in rows}
        return {
            "n": len(uniq),
            "sum_pct": round(sum(_w(r) for r in uniq.values()), 4),
            "codes": [
                f"{c} {uniq[c].get('name') or ''} {_w(uniq[c]) * 100:.1f}%".strip() for c in uniq
            ],
        }

    cname = {cid: name for c in clusters for cid, name in clusters[c]}
    out: dict[str, Any] = {
        "same_direction": {
            k: _group(v) for k, v in by_dir.items() if len({str(x["code"]) for x in v}) >= 2
        },
        "same_cluster": {
            f"{cid}「{cname.get(cid, '')}」": _group(v)
            for cid, v in by_cluster.items()
            if len({str(x["code"]) for x in v}) >= 2
        },
        "shared_falsifier": {
            k: _group(v) for k, v in by_sig.items() if len({str(x["code"]) for x in v}) >= 2
        },
        "correlated": {
            c: round(v, 2) for c, v in sorted(corr.items(), key=lambda kv: -kv[1]) if v >= CORR_FLAG
        },
    }
    # 同一风险组 = 与本单同方向 ∪ 同簇 ∪ 共用证伪的在途买单(去重)· 「证伪一次会同时打掉几张」的上界
    grp = [r for v in (*by_dir.values(), *by_cluster.values(), *by_sig.values()) for r in v]
    if len({str(r["code"]) for r in grp}) >= 2:
        out["risk_group"] = _group(grp)
    return out


def readout_note(code: str, ro: dict[str, Any]) -> str | None:
    """回执一句(无任何同组 / 高相关 ⇒ None)."""
    parts: list[str] = []
    if g0 := ro.get("risk_group"):
        parts.append(
            f"**同一风险组(同方向 ∪ 同簇 ∪ 共用证伪){g0['n']} 张合计 {g0['sum_pct'] * 100:.1f}%**"
        )
    for k, g in ro.get("same_direction", {}).items():
        parts.append(
            f"同方向 {k} {g['n']} 张合计 {g['sum_pct'] * 100:.1f}%({' / '.join(g['codes'])})"
        )
    for k, g in ro.get("same_cluster", {}).items():
        parts.append(f"同主线簇 {k} {g['n']} 张合计 {g['sum_pct'] * 100:.1f}%")
    for k, g in ro.get("shared_falsifier", {}).items():
        parts.append(f"共用证伪「{k}」{g['n']} 张合计 {g['sum_pct'] * 100:.1f}%(一次证伪同时打掉)")
    if ro.get("correlated"):
        parts.append(
            f"与在途 / 持仓 60 日收益相关 ≥{CORR_FLAG}:"
            + " · ".join(f"{c} {v:+.2f}" for c, v in ro["correlated"].items())
        )
    if not parts:
        return None
    return (
        f"🧮 **集中度(机器算 · 含本单 {code} · 只显形不拦)**:"
        + ";".join(parts)
        + " —— 仓位各自独立算,同一风险押了几份请在终稿集中度格显式回答(DEC-204/206 不设上限 · 2026-10-04 补盲区)"
    )


def _q(conn: Any, sql: str, params: Any = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _active_buy_book(conn: Any, trade_date: Any) -> list[dict[str, Any]]:
    return _q(
        conn,
        f"""
        SELECT tp.code, s.name, tp.target_position_pct, tp.falsifier, d.direction_key
        FROM trade_plans tp
        LEFT JOIN stocks s ON s.code = tp.code
        LEFT JOIN decisions d ON d.decision_id = tp.source_decision_id
        WHERE tp.side IN ('buy', 'add') AND tp.status NOT IN ({TERMINAL_STATUS_SQL_IN})
          AND tp.expiry >= %s
        """,
        (trade_date,),
    )


def _cluster_map(conn: Any, codes: list[str]) -> dict[str, list[tuple[int, str]]]:
    """{码: [(簇 id, 簇名)]} · 🔴 DEC-306 一票一源(评审 L4):一只票只算进它**归属**的那条线(`home_line.load_line_members`)——
    原来按「涨停 ∪ 炸板 ∪ 强候选」名单一只票能同时算进好几个概念簇,同主线簇合计会把挂名的票重复算;归属读失败 ⇒ 退回名单(如实 warning)."""
    from src.fetch.home_line import LINE_ROW_COLUMNS, load_line_members_or_listed

    rows = _q(
        conn,
        f"""
        SELECT trade_date, {LINE_ROW_COLUMNS} FROM market_mainline_daily
        WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily) AND cluster_id IS NOT NULL
        """,
    )
    if not rows:
        return {}
    members, _why = load_line_members_or_listed(
        conn, rows, rows[0]["trade_date"], who="bet_concentration"
    )
    want = set(codes)
    out: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for r in rows:
        for c in sorted(members.get(str(r.get("cluster_key") or ""), set()) & want):
            out[c].append((int(r["cluster_id"]), str(r.get("cluster_name") or "")))
    return out


def _returns(conn: Any, codes: list[str]) -> dict[str, list[float]]:
    rows = _q(
        conn,
        """
        SELECT code, close FROM (
            SELECT code, trade_date, close,
                   row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
            FROM daily_quotes_qfq WHERE code = ANY(%s) AND close IS NOT NULL
        ) t WHERE rn <= %s ORDER BY code, trade_date
        """,
        (codes, CORR_WINDOW + 1),
    )
    px: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        px[str(r["code"])].append(float(r["close"]))
    return {c: [p[i] / p[i - 1] - 1 for i in range(1, len(p)) if p[i - 1]] for c, p in px.items()}


def concentration_for_new_buy(
    conn: Any, *, code: str, trade_date: Any
) -> tuple[dict[str, Any], str | None]:
    """写口入口 · 全程 best-effort(任何失败返空读数 + None,绝不影响落单)."""
    try:
        # 🔴 保存点:读数 SQL 一旦报错,PG 会把整个事务标成 aborted ⇒ 连带本该落库的预案一起失败;
        #    包进子事务(savepoint),失败只回滚读数这一段
        with conn.transaction():
            book = _active_buy_book(conn, trade_date)
            held = [
                str(r["code"])
                for r in _q(conn, "SELECT code FROM holdings WHERE closed_at IS NULL")
            ]
            peers = sorted({str(r["code"]) for r in book} | set(held))
            clusters = _cluster_map(conn, peers)
            rets = _returns(conn, sorted(set(peers) | {code}))
        mine = rets.get(code) or []
        corr = {
            c: v for c in peers if c != code and (v := pearson(mine, rets.get(c) or [])) is not None
        }
        ro = build_readout(code, book, clusters, corr)
        return ro, readout_note(code, ro)
    except Exception as e:  # noqa: BLE001 · 读数失败不阻断写口
        logger.warning(
            f"bet_concentration · {code} 集中度读数失败(不阻断)· {type(e).__name__}: {e}"
        )
        return {}, None


__all__ = [
    "CORR_FLAG",
    "build_readout",
    "concentration_for_new_buy",
    "falsifier_signature",
    "pearson",
    "readout_note",
]
