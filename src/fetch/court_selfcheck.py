"""庭自评页 · 夜里结算这把尺(证据包一节 · 0-LLM · 只读 · 读数不是闸).

## 🔴 W8 第 8 组换尺(重大修复 · DEC-338 · 设计稿 §14.6 H2 · 2026-11-23)

旧页的总体 = 庭对候选票的 买 / 观察 / 否(庭前机械预裁行 × 同夜庭裁 · 比「否 / 观察」组 5 日超额是否好于「买」组)。夜里不再出买单、
庭不再对候选票裁买(`court.buy_verdict` 退场)⇒ 买 / 观察 / 否分布与那句「反向」一起退。换成**夜里写给白天的判断,次日对上了没有**:
- 线卡(研判场)的「怎样算强 `strong_if` / 怎样算坏 `weak_if`」与票卡(庭)的「论点死线 `dead_line`」逐条对次日
  (`card_judgement.settlement` · 写方 `night_settlement.settle` 交易日 20:25)⇒ 成立 / 不成立 / 判不出 各几条,判不出照写判不出、不当不成立;
- 延续档校准:昨夜判强(线卡 `attack=true`)的线,今天进没进主线页前十(`night_settlement.attack_continuation`);
- 最近一个结算日逐条列(哪张卡 · 哪一句 · 成立没有 · 那一拍的值)。
只念读数:不出「该不该」、不改任何规则与阈值(DEC-226)。

🔴 留给接缝清扫的名字(文件集外还在 import · W8 回执):`summarize` / `fetch_rows` / `reversal_line`(`night_chain_status.check_selfchecks` ·
`final_dashboard_data.build_selfcheck`)· `_FACE_RULED` / `_FACE_UNRULED`(`final_dashboard_data`)。`summarize` 照旧返回 `nights` / `groups`
两个键(`groups` 恒空 —— 买 / 观察 / 否分布已退),`reversal_line` 恒返 None。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701

logger = get_logger("fetch")

#: 窗口 = 最近几个有判断栏的服务日(≤ 本页数据日)
COURT_SELFCHECK_NIGHTS = 10
COURT_SELFCHECK_HEAD = (
    "## 🪞 庭自评 · 夜里结算(近 10 个服务日 · 线卡 / 票卡的判断逐条对次日 · 延续档校准)"
)
RESULTS: tuple[str, ...] = ("met", "not_met", "unknown")
RESULT_CN = {"met": "成立", "not_met": "不成立", "unknown": "判不出"}
CONDS: tuple[str, ...] = ("strong_if", "weak_if", "dead_line")
COND_CN = {"strong_if": "怎样算强", "weak_if": "怎样算坏", "dead_line": "论点死线"}
KIND_CN = {"line": "线卡(研判场)", "stock": "票卡(庭)"}
#: 最近一个结算日逐条列几条(读数按全部算 · 只截展示)
DETAIL_CAP = 30

_SQL = """
WITH days AS (
  SELECT DISTINCT service_date AS d FROM card_judgement WHERE service_date <= %(t)s
   ORDER BY 1 DESC LIMIT %(n)s
)
SELECT service_date AS d, kind, object_key, by_task, fields, settlement, settled_at
  FROM card_judgement WHERE service_date IN (SELECT d FROM days)
 ORDER BY service_date, kind, object_key
"""


def summarize(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """纯函数:判断栏行 ⇒ {nights, court_nights, groups(恒空 · 旧键), by_kind: {卡: {条件: {met, not_met, unknown}}}, cards_n, unsettled_n}."""
    nights: set[Any] = set()
    by_kind: dict[str, dict[str, dict[str, int]]] = {}
    cards = unsettled = 0
    for r in rows:
        cards += 1
        nights.add(r.get("d"))
        st = r.get("settlement")
        if not isinstance(st, Mapping) or not st:
            unsettled += 1
            continue
        kind = str(r.get("kind") or "?")
        for c in CONDS:
            for e in st.get(c) or []:
                res = str(e.get("result")) if isinstance(e, Mapping) else "unknown"
                cell = by_kind.setdefault(kind, {}).setdefault(c, dict.fromkeys(RESULTS, 0))
                cell[res if res in cell else "unknown"] += 1
    ns = sorted(n for n in nights if n is not None)
    return {
        "nights": ns,
        "court_nights": [n.isoformat() if hasattr(n, "isoformat") else str(n) for n in ns],
        "groups": {},
        "by_kind": by_kind,
        "cards_n": cards,
        "unsettled_n": unsettled,
    }


def reversal_line(summary: Mapping[str, Any]) -> str | None:
    """🪦 恒 None(W8):原比「庭裁过的 否 / 观察」与「买」—— 庭不再对候选票裁买,这句随之退;夜里结算只念读数,不出「反向」."""
    del summary
    return None


def detail_lines(rows: Iterable[Mapping[str, Any]], cap: int = DETAIL_CAP) -> list[str]:
    """纯函数:最近一个结算日逐条列 —— 卡 · 哪一句 · 成立 / 不成立 / 判不出 · 那一拍的值或判不出的原因."""
    out: list[str] = []
    for r in rows:
        st = r.get("settlement")
        if not isinstance(st, Mapping) or not st:
            out.append(
                f"- {KIND_CN.get(str(r.get('kind')), r.get('kind'))} `{r.get('object_key')}`:还没结算"
            )
            continue
        for c in CONDS:
            for e in st.get(c) or []:
                if not isinstance(e, Mapping):
                    continue
                res = RESULT_CN.get(str(e.get("result")), str(e.get("result")))
                tail = (
                    f"值 {e.get('value')} @{str(e.get('tick') or '')[11:16]}"
                    if e.get("value") is not None
                    else str(e.get("why") or "")
                )
                out.append(
                    f"- {KIND_CN.get(str(r.get('kind')), r.get('kind'))} `{r.get('object_key')}` · {COND_CN[c]}「{e.get('text')}」⇒ **{res}**"
                    + (f"({tail})" if tail else "")
                )
    if len(out) > cap:
        return [*out[:cap], f"- …… 另 {len(out) - cap} 条(读数按全部算 · 只截展示)"]
    return out


def render_lines(
    summary: Mapping[str, Any],
    continuation: list[dict[str, Any]] | None = None,
    detail: list[str] | None = None,
) -> list[str]:
    """纯渲染(`continuation` = 逐服务日 {d, n_attack, n_in_top10} · None = 没取 / 取不到 ⇒ 不印那一节)."""
    span = summary.get("court_nights") or []
    lines = [
        COURT_SELFCHECK_HEAD,
        f"- 窗 = 最近 {len(span)} 个服务日"
        + (f"({span[0]} ~ {span[-1]})" if span else "")
        + f" · 判断栏 {summary.get('cards_n', 0)} 张(还没结算 {summary.get('unsettled_n', 0)} 张)"
        " · 结算 = 次日收盘后机器逐条对线表 / 成员表(交易日 20:25)· 判不出 = 那一拍没有 / 那一格数不出,**不是不成立**",
        "- 🔴 **读法**:「怎样算强」多数判不出 = 写的条件引了次日结算不了的拍 / 键;「怎样算坏」成立而白天照买 = 看执行官那条指令引的读数;"
        "庭对候选票的 买 / 观察 / 否分布随夜里买单退场(DEC-338),不再比「反向」。读数不是闸,机器不改阈值。",
        "",
        "| 卡 | 条件 | 成立 | 不成立 | 判不出 |",
        "|---|---|---|---|---|",
    ]
    bk = summary.get("by_kind") or {}
    if not bk:
        lines.append("| — | 窗内没有结算过的判断栏 | — | — | — |")
    for kind in ("line", "stock", *sorted(k for k in bk if k not in ("line", "stock"))):
        for c in CONDS:
            cell = (bk.get(kind) or {}).get(c)
            if cell:
                lines.append(
                    f"| {KIND_CN.get(kind, kind)} | {COND_CN[c]} | {cell['met']} | {cell['not_met']} | {cell['unknown']} |"
                )
    if continuation is not None:
        lines += ["", "**延续档校准**(昨夜判强 `attack=true` 的线,今天进没进主线页前十):"]
        if not continuation:
            lines.append("- 窗内没有服务日")
        for x in continuation:
            if x.get("why"):
                lines.append(f"- {x['d']}:读不到({x['why']})")
            elif not x.get("n_attack"):
                lines.append(f"- {x['d']}:昨夜没有判强的线(夜链没跑 / 没写 attack)")
            else:
                lines.append(f"- {x['d']}:判强 {x['n_attack']} 条 · 进前十 {x['n_in_top10']} 条")
    if detail:
        lines += ["", f"**最近一个服务日 {span[-1] if span else '—'} 逐条**:", *detail]
    lines.append("")
    return lines


def fetch_rows(conn: Any, t: date) -> list[dict[str, Any]]:
    """近 N 个服务日的判断栏行(读失败照抛 · 由调用方决定怎么说)· 证据包页与看板共用."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL, {"t": t, "n": COURT_SELFCHECK_NIGHTS})
        return [dict(r) for r in cur.fetchall()]


def fetch_continuation(conn: Any, days: list[date]) -> list[dict[str, Any]]:
    """逐服务日的延续档读数(`night_settlement.attack_continuation` · 截至那天收盘后)· 一天读失败只少那一天."""
    from src.fetch.night_settlement import attack_continuation

    out: list[dict[str, Any]] = []
    for d in days:
        try:
            with conn.transaction():
                ac = attack_continuation(conn, d, datetime.combine(d, time(23, 59), tzinfo=_CN_TZ))
            out.append(
                {"d": d.isoformat(), "n_attack": ac["n_attack"], "n_in_top10": ac["n_in_top10"]}
            )
        except Exception as e:  # noqa: BLE001
            out.append({"d": d.isoformat(), "why": f"{type(e).__name__}"})
    return out


def render_court_selfcheck(conn: Any, t: date) -> list[str]:
    """取数 + 渲染 · 读失败拉红,不静默成「没有记录」."""
    try:
        rows = fetch_rows(conn, t)
    except Exception as e:  # noqa: BLE001 · 本页读失败不反噬整包
        logger.warning(f"court_selfcheck · 读失败 · {type(e).__name__}: {e!s:.120}")
        return [
            COURT_SELFCHECK_HEAD,
            f"- 🔴 读失败({type(e).__name__})⇒ 本页没算成(**不是「全都对上了」**)· 直查 `card_judgement.settlement`",
            "",
        ]
    if not rows:
        return [
            COURT_SELFCHECK_HEAD,
            "- 窗内还没有判断栏(夜里研判场 / 庭没写线卡 · 票卡 · 或上线头几天)⇒ 还没有记录(不是「全都对上了」)",
            "",
        ]
    summary = summarize(rows)
    by_day: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_day[r["d"]].append(r)
    latest = max(by_day)
    cont: list[dict[str, Any]] | None
    try:
        cont = fetch_continuation(conn, sorted(by_day))
    except Exception as e:  # noqa: BLE001 · 补充一节 · 取不到不毁整页(不印那一节)
        logger.warning(f"court_selfcheck · 延续档读失败 · {type(e).__name__}: {e!s:.120}")
        cont = None
    return render_lines(summary, cont, detail_lines(by_day[latest]))


__all__ = [
    "COURT_SELFCHECK_HEAD",
    "COURT_SELFCHECK_NIGHTS",
    "detail_lines",
    "fetch_continuation",
    "fetch_rows",
    "render_court_selfcheck",
    "render_lines",
    "reversal_line",
    "summarize",
]
