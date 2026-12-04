"""「在视野里没人答」名单(派工单 E2 · E2-1.5 · 主稿 K9 · 规则 `score.opportunity_ledger` · DEC-341).

## 它是什么

机会账当天的名单(七类 · `opportunity_ledger_daily`)里,**执行官那一栏一格都没有**的票:没买、没放过、没被拦
(`desk_outcome = 'unseen'`,且这只票挂在任何对象下的任何一行都是 unseen —— 线级放过点到了它所在的线也算答过)。
每只写:进名单的类 · 挂在哪些对象下 · 当天涨幅 · 为什么算没人答。

- 15:10 机会账那一版先出(`version='close'` · 涨幅取最后一拍快照)· 20:40 补算之后按日线收盘重出(`version='refill'`)。
- 进当晚研判场的开场材料(证据包「在视野里没人答」页 · 研判场规格 ⑯ 逐只一句:明天进哪个池 / 不做及原因);
  本模块只出名单与页,不判、不排序以外的任何加工(按当天涨幅降序 · 全部照印 · 不截断)。
- 读数不是闸:不改任何规则 / 档位 / 仓位,不进叫醒条件。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

VERSIONS: tuple[str, ...] = ("close", "refill")
VERSION_ZH: dict[str, str] = {
    "close": "15:10 收盘那一版 · 涨幅按最后一拍快照",
    "refill": "20:40 补算版 · 涨幅按日线收盘",
}


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


# rule:score.opportunity_ledger
def unanswered_codes(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """机会账一天的行 ⇒ 没人答的票(纯函数):这只票每一行都是 unseen ⇒ {code: {classes, keys, sealed_close}}.

    只要有一行是 bought / passed / blocked(线级放过点到它所在的线 · 被拦 · 买了)就不算没人答。"""
    by: dict[str, dict[str, Any]] = {}
    for r in rows:
        c = str(r.get("code") or "")
        if not c:
            continue
        g = by.setdefault(c, {"classes": [], "keys": [], "outcomes": set(), "sealed_close": None})
        cls = str(r.get("source_class") or "core_pool")
        if cls not in g["classes"]:
            g["classes"].append(cls)
        k = str(r.get("line_key") or "")
        if k and k not in g["keys"]:
            g["keys"].append(k)
        g["outcomes"].add(str(r.get("desk_outcome") or "unseen"))
        if r.get("sealed_close") is not None:
            g["sealed_close"] = bool(r["sealed_close"])
    return {
        c: {"classes": g["classes"], "keys": g["keys"], "sealed_close": g["sealed_close"]}
        for c, g in by.items()
        # 🔴 全盘复盘 12-03 C-2(M121):无人值守(unattended · 那一场执行官不在场)不是「没人答」—— 全是 unattended 的票不进名单;
        #    有一行是在场那一场的 unseen ⇒ 仍算没人答
        if "unseen" in g["outcomes"] and g["outcomes"] <= {"unseen", "unattended"}
    }


def why_text(classes: list[str], keys: list[str]) -> str:
    """为什么算没人答(纯函数 · 一句)."""
    from src.fetch.opportunity_ledger_classes import SOURCE_CLASS_ZH

    cls = " / ".join(SOURCE_CLASS_ZH.get(c, c) for c in classes) or "?"
    ks = " / ".join(keys[:4]) + (f" 等 {len(keys)} 个对象" if len(keys) > 4 else "")
    return (
        f"在机会账名单里({cls} · 挂在 {ks or '?'})· 当天没有买入成交 · 放过账没点到它也没点到它挂的对象 · "
        "快核 / 写口两张拒单表没有它"
    )


def _pct_map(
    cur: Any, d: date, codes: list[str], version: str
) -> dict[str, tuple[float | None, str]]:
    """当天涨幅(百分数):补算版按日线(收盘 × 复权 ÷ 前一交易日收盘 × 复权)· 收盘那一版或日线缺 ⇒ 最后一拍快照的涨幅."""
    out: dict[str, tuple[float | None, str]] = {}
    if not codes:
        return out
    if version == "refill":
        for r in _all(
            cur,
            "SELECT q.code, q.close, q.adj_factor, p.close AS pclose, p.adj_factor AS padj FROM daily_quotes q "
            "JOIN LATERAL (SELECT close, adj_factor FROM daily_quotes x WHERE x.code = q.code AND x.trade_date < q.trade_date "
            "ORDER BY x.trade_date DESC LIMIT 1) p ON true WHERE q.trade_date = %s AND q.code = ANY(%s)",
            (d, codes),
        ):
            c0, a0, c1, a1 = (_f(r.get(k)) for k in ("close", "adj_factor", "pclose", "padj"))
            if c0 and c1:
                ratio = (a0 or 1.0) / (a1 or 1.0) if (a0 and a1) else 1.0
                out[str(r["code"])] = (round((c0 * ratio / c1 - 1.0) * 100, 4), "close")
    rest = [c for c in codes if c not in out]
    if rest:
        for r in _all(
            cur,
            "SELECT DISTINCT ON (code) code, pct_change FROM market_snapshot_5min WHERE trade_date = %s AND code = ANY(%s) "
            "AND pct_change IS NOT NULL ORDER BY code, tick_ts DESC",
            (d, rest),
        ):
            v = _f(r.get("pct_change"))
            out[str(r["code"])] = (None if v is None else round(v, 4), "snapshot")
    return out


# rule:score.opportunity_ledger
# rule:lookback.append_only
def rebuild_for_day(conn: Any, d: date, as_of: datetime, *, version: str) -> dict[str, Any]:
    """按机会账那一天的行重出名单(整天替换 · 不提交)· 返 {n, version}."""
    if version not in VERSIONS:
        raise ValueError(f"version 只收 {VERSIONS} · 收到 {version!r}")
    with conn.cursor(row_factory=dict_row) as cur:
        rows = _all(
            cur,
            "SELECT line_key, code, source_class, desk_outcome, sealed_close FROM opportunity_ledger_daily WHERE trade_date = %s",
            (d,),
        )
        un = unanswered_codes(rows)
        codes = sorted(un)
        names = (
            {
                str(r["code"]): r.get("name")
                for r in _all(cur, "SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,))
            }
            if codes
            else {}
        )
        pcts = _pct_map(cur, d, codes, version)
        cur.execute("DELETE FROM unanswered_in_view_daily WHERE trade_date = %s", (d,))
        for c in codes:
            g = un[c]
            pct, basis = pcts.get(c, (None, "none"))
            cur.execute(
                "INSERT INTO unanswered_in_view_daily (trade_date, code, name, source_classes, object_keys, pct_chg, pct_basis, "
                "sealed_close, why, version, built_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    d,
                    c,
                    names.get(c),
                    g["classes"],
                    g["keys"],
                    pct,
                    basis,
                    g["sealed_close"],
                    why_text(g["classes"], g["keys"]),
                    version,
                    as_of,
                ),
            )
    # 🔴 全盘复盘 12-03 C-3:每晚整窗重算照旧整天替换(读方不动),这一版整批**追加**进版本库(内容没变不追加 · 读口 rows_asof)
    from src.db.ledger_versions import append_versions, snapshot_table_rows

    append_versions(
        conn,
        "unanswered_in_view_daily",
        d,
        [
            (
                "*",
                sorted(
                    (
                        {k: v for k, v in r.items() if k != "built_at"}
                        for r in snapshot_table_rows(
                            conn, "unanswered_in_view_daily", "trade_date", d
                        )
                    ),
                    key=lambda r: str(r.get("code")),
                ),
            )
        ],
        source=f"unanswered_in_view:{version}",
    )
    return {"n": len(codes), "version": version}


def read_day(conn: Any, d: date) -> list[dict[str, Any]]:
    """那一天的名单(按当天涨幅降序 · 涨幅缺的排最后)."""
    with conn.cursor(row_factory=dict_row) as cur:
        return _all(
            cur,
            "SELECT code, name, source_classes, object_keys, pct_chg, pct_basis, sealed_close, why, version, built_at "
            "FROM unanswered_in_view_daily WHERE trade_date = %s ORDER BY pct_chg DESC NULLS LAST, code",
            (d,),
        )


def page_lines(d: date, rows: Sequence[Mapping[str, Any]], *, built: bool) -> list[str]:
    """证据包「在视野里没人答」页(纯函数 · 全部照印 · 不截断)."""
    from src.fetch.opportunity_ledger_classes import SOURCE_CLASS_ZH

    head = f"## 👀 在视野里没人答({d} · 机会账名单里执行官那一栏一格都没有的票)"
    if not built:
        return [
            head,
            "",
            f"- {d} 机会账七类还没有建表记录(机会账作业没跑 / 表还没有)⇒ 名单出不了 · 不是「没有没人答的票」",
            "",
        ]
    if not rows:
        return [head, "", "- 0 只:名单里每只票执行官都答过(买了 / 放过 / 被拦)", ""]
    ver = str(rows[0].get("version") or "")
    out = [
        head,
        "",
        f"> 共 {len(rows)} 只 · {VERSION_ZH.get(ver, ver)} · 研判场逐只一句(明天进哪个池 / 不做及原因)· 读数不是闸",
        "",
    ]
    for r in rows:
        pct = r.get("pct_chg")
        pct_s = "涨幅 —" if pct is None else f"涨幅 {float(pct):+.2f}%"
        sealed = {True: " · 收盘封板", False: " · 收盘没封", None: ""}[r.get("sealed_close")]
        cls = " / ".join(SOURCE_CLASS_ZH.get(c, c) for c in (r.get("source_classes") or []))
        keys = " / ".join(r.get("object_keys") or [])
        out.append(f"- {r['code']} {r.get('name') or ''} · {pct_s}{sealed} · {cls} · 对象 {keys}")
        out.append(f"  - 为什么算没人答:{r.get('why')}")
    out.append("")
    return out


def render_page(conn: Any, d: date) -> list[str]:
    """读表出页(那一天七类连建表记录都没有 ⇒ 如实说出不了)."""
    from src.fetch.opportunity_ledger_classes import read_status

    with conn.cursor(row_factory=dict_row) as cur:
        built = bool(read_status(cur, d))
    return page_lines(d, read_day(conn, d), built=built)


__all__ = [
    "VERSIONS",
    "page_lines",
    "read_day",
    "rebuild_for_day",
    "render_page",
    "unanswered_codes",
    "why_text",
]
