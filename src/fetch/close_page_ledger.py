"""收盘一页第一屏 · 机会账七类(派工单 E2 · E2-1.4 · 规则 `score.opportunity_ledger` · DEC-341).

收盘一页(`desk_face_cards.close_page_payload` · 15:10)的第一屏从这里出:七类名单各几只(没建的类照印「未建 · 等哪一张表」,不印成 0)·
执行官那一栏四格(按票数 · 一只票同一天一个答案)· 买了的那几格收益 · 在视野里没人答几只 · 四条朴素基线。

- **「到收盘」那一格 15:10 出不了数**(收盘价 15:30 才落库)⇒ 印「待补」(不印「—」也不印 0);20:40 补算班补齐之后**重推一版**
  (`repush_close_page` · 卡键 `close_page:<日>:refill` · 标题标「20:40 补齐版」)。别的格没到日子印「待补」,真缺(停牌 · 没数)印「—」。
- 未扣费,是上界;名单是收盘后口径,不当盘中可知。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 「待补」= 这几种缺(前向收益表的可补原因 · `forward_returns.REFILLABLE_GAPS`)· 其余缺印「—」
PENDING_MARK = "待补"
REFILL_CARD_SUFFIX = "refill"
#: 执行官那一栏按票合并时取哪一个(一只票挂在几个对象下 · 有一处答过就算答过)
_OUTCOME_ORDER: tuple[str, ...] = ("bought", "blocked", "passed", "unseen", "unattended")


def _refillable() -> tuple[str, ...]:
    from src.db.forward_returns import REFILLABLE_GAPS

    return tuple(REFILLABLE_GAPS)


def stock_outcome(outcomes: list[str]) -> str:
    """一只票当天执行官那一栏(纯函数):挂在几个对象下 ⇒ 买了 > 被拦 > 放过 > 没看见 > 无人值守(有一处答过就算答过 ·
    有一处是在场那一场的「没看见」⇒ 没看见 · 全是缺席那一场的 ⇒ 无人值守 · 全盘复盘 12-03 C-2)."""
    for o in _OUTCOME_ORDER:
        if o in outcomes:
            return o
    return "unseen"


def mean_cell(rows: Sequence[Mapping[str, Any]], col: str) -> tuple[float | None, int, int]:
    """一组行某一格的均值(纯函数)⇒ (均值 | None, 有数几行, 待补几行) · 待补 = 缺且原因可补(没到日子 / 收盘行没落)."""
    pend = _refillable()
    vals: list[float] = []
    n_pending = 0
    for r in rows:
        v = r.get(col)
        if v is not None:
            vals.append(float(v))
            continue
        cm = r.get("cell_missing") if isinstance(r.get("cell_missing"), Mapping) else {}
        why = (cm or {}).get("_why") if isinstance((cm or {}).get("_why"), Mapping) else {}
        if str((why or {}).get(col) or "") in pend:
            n_pending += 1
    return ((sum(vals) / len(vals)) if vals else None, len(vals), n_pending)


def cell_text(m: tuple[float | None, int, int]) -> str:
    """均值 ⇒ 百分数两位(n 有数几行)· 没数而有待补 ⇒「待补」· 有数也有待补 ⇒ 后缀「· 待补 k」· 都没有 ⇒「—」."""
    v, n, pend = m
    if v is None:
        return PENDING_MARK if pend else "—"
    return f"{v * 100:+.2f}%(n {n})" + (f" · {PENDING_MARK} {pend}" if pend else "")


# rule:score.opportunity_ledger
def ledger_summary(conn: Any, d: date) -> dict[str, Any] | None:
    """当天机会账汇总(读 · 只念读数)· 那一天一行都没有且七类没有建表记录 ⇒ None(卡上写「今天机会账还没出」· 不画成 0).

    返 {n_objects, n_stocks, n_moments, none_moment, outcomes{键: 票数}, classes{类: {status, n_stocks, n_rows, why}},
        bought_rows[…], baselines{…}, unanswered_n | None}。"""
    from psycopg.rows import dict_row

    from src.fetch.desk_face_cards import (
        OPPORTUNITY_BASELINE_ZH,
        OPPORTUNITY_OUTCOME_ZH,
        OPPORTUNITY_RET_ZH,
    )
    from src.fetch.evidence_pack_render import _savepoint
    from src.fetch.opportunity_ledger_classes import read_status

    with _savepoint(conn), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT line_key, code, moment, source_class, desk_outcome, ret_to_close, ret_to_o1, ret_to_c1, ret_to_c3, "
            "cell_missing FROM opportunity_ledger_daily WHERE trade_date = %s",
            (d,),
        )
        rows = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT line_key, baseline, applicable, ret_to_close, ret_to_o1, ret_to_c1, ret_to_c3 "
            "FROM opportunity_baseline_daily WHERE trade_date = %s",
            (d,),
        )
        bases = [dict(r) for r in cur.fetchall()]
        status = read_status(cur, d)
        cur.execute(
            "SELECT count(*) AS n FROM unanswered_in_view_daily WHERE trade_date = %s", (d,)
        )
        un_row = cur.fetchone()
    if not rows and not bases and not status:
        return None
    per_code: dict[str, list[str]] = {}
    for r in rows:
        per_code.setdefault(str(r["code"]), []).append(str(r.get("desk_outcome") or "unseen"))
    outcomes = dict.fromkeys(OPPORTUNITY_OUTCOME_ZH, 0)
    for os_ in per_code.values():
        o = stock_outcome(os_)
        outcomes[o] = outcomes.get(o, 0) + 1
    classes: dict[str, dict[str, Any]] = {}
    for r in rows:
        k = str(r.get("source_class") or "core_pool")
        g = classes.setdefault(k, {"codes": set(), "n_rows": 0})
        g["codes"].add(str(r["code"]))
        g["n_rows"] += 1
    cls_out: dict[str, dict[str, Any]] = {}
    from src.fetch.opportunity_ledger_classes import SOURCE_CLASSES

    for k in SOURCE_CLASSES:
        st = status.get(k) or {}
        g = classes.get(k) or {"codes": set(), "n_rows": 0}
        cls_out[k] = {
            "status": st.get("status") or ("built" if g["n_rows"] else None),
            "why": st.get("why"),
            "n_stocks": len(g["codes"]),
            "n_rows": g["n_rows"],
        }
    out_b: dict[str, dict[str, Any]] = {}
    for name in OPPORTUNITY_BASELINE_ZH:
        mine = [b for b in bases if b.get("baseline") == name]
        app = [b for b in mine if b.get("applicable") is not False]
        out_b[name] = {
            "n_lines": len(mine),
            "applicable": len(app),
            "not_applicable": len(mine) - len(app),
            "rets": {c: mean_cell(app, c) for c, _z in OPPORTUNITY_RET_ZH},
        }
    bought = [r for r in rows if r.get("desk_outcome") == "bought" and r.get("moment") != "none"]
    # 一只票买了 ⇒ 收益取它「实际买入」那一行(成交价)· 没有那一类的行(旧口径日子)⇒ 取它挂着的每一行
    bought_fill = [r for r in bought if r.get("source_class") == "bought"]
    if bought_fill:
        have = {str(r["code"]) for r in bought_fill}
        bought = bought_fill + [r for r in bought if str(r["code"]) not in have]
    return {
        "n_objects": len({str(r["line_key"]) for r in rows} | {str(b["line_key"]) for b in bases}),
        "n_stocks": len(per_code),
        "n_moments": sum(1 for r in rows if r.get("moment") != "none"),
        "none_moment": sum(1 for r in rows if r.get("moment") == "none"),
        "outcomes": outcomes,
        "classes": cls_out,
        "bought_ret": {c: mean_cell(bought, c) for c, _z in OPPORTUNITY_RET_ZH},
        # 被拦买点的之后表现(主稿 §8.0 批 2「被拦买点的次日表现」· 只取买得到的那一刻 · 一只票挂几个对象各算一行)
        "blocked_ret": {
            c: mean_cell(
                [
                    r
                    for r in rows
                    if r.get("desk_outcome") == "blocked" and r.get("moment") != "none"
                ],
                c,
            )
            for c, _z in OPPORTUNITY_RET_ZH
        },
        "baselines": out_b,
        "unanswered_n": int((un_row or {}).get("n") or 0) if status else None,
        "unexplained": _unexplained(conn, d),
        "passes_by_book": _passes_by_book(conn, d),
    }


# rule:score.opportunity_ledger
def _passes_by_book(conn: Any, d: date) -> dict[str, Any]:
    """「放过」那几格按哪本账分(派工单 E2 收尾 · 放过账 `book` 列 · 实现在 `scorecards_job.passes_by_book`)."""
    from src.fetch.scorecards_job import passes_by_book

    return passes_by_book(conn, d)


def _unexplained(conn: Any, d: date) -> str:
    """补 7:「未解释」那一格(包 B2 必答台账 · 读不到 ⇒「未建」 · 实现在 `scorecards_cards.unexplained_line`)."""
    from datetime import datetime, time

    from src.core.time_utils import _CN_TZ, now_cn  # noqa: PLC2701
    from src.fetch.scorecards_cards import unexplained_line

    return unexplained_line(
        conn, d, min(now_cn(), datetime.combine(d, time(23, 59), tzinfo=_CN_TZ))
    )


def class_line(classes: Mapping[str, Mapping[str, Any]]) -> str:
    """名单七类一行(纯函数):建了的印票数 · 0 行印 0 · 没建印「未建」+ 原因短句 · 那天还没有这一类的建表记录印「—」."""
    from src.fetch.opportunity_ledger_classes import SOURCE_CLASS_ZH, SOURCE_CLASSES

    parts: list[str] = []
    for k in SOURCE_CLASSES:
        c = classes.get(k) or {}
        st = c.get("status")
        z = SOURCE_CLASS_ZH.get(k, k)
        if st == "built":
            parts.append(f"{z} {c.get('n_stocks', 0)} 只")
        elif st == "empty":
            parts.append(f"{z} 0 只")
        elif st == "skipped":
            parts.append(f"{z} 没建(输入读不到)")
        elif st == "not_built_yet":
            parts.append(f"{z} 未建")
        else:
            parts.append(f"{z} —")
    return "　· 名单七类:" + " · ".join(parts)


# rule:score.opportunity_ledger
def ledger_lines(summary: dict[str, Any] | None, *, err: str | None = None) -> list[str]:
    """收盘一页第一屏(纯函数):机会账七类 · 执行官四格 · 买了的那几格 · 在视野里没人答 · 四条基线 · 注."""
    from src.fetch.desk_face_cards import (
        OPPORTUNITY_BASELINE_ZH,
        OPPORTUNITY_OUTCOME_ZH,
        OPPORTUNITY_RET_ZH,
    )
    from src.fetch.opportunity_ledger import UNCHARGED_NOTE

    if err:
        return [f"① 机会账:读取失败({err})—— 不是 0 次,现查 opportunity_ledger_daily"]
    if summary is None:
        return [
            "① 机会账:今天机会账还没出(15:10 机会账作业没落行 / 还在算 · 20:40 补算班会再补)· 庭页复盘块晚上再看"
        ]
    oc = summary.get("outcomes") or {}
    head = (
        f"① 机会账(七类名单 · 收盘后口径):{summary.get('n_objects', 0)} 个对象 · {summary.get('n_stocks', 0)} 只票 · 执行官 "
        + " · ".join(f"{z} {oc.get(k, 0)}" for k, z in OPPORTUNITY_OUTCOME_ZH.items())
        + (f" · 全天买不到 {summary['none_moment']} 只次" if summary.get("none_moment") else "")
    )
    br = summary.get("bought_ret") or {}
    rets_hdr = " / ".join(z for _c, z in OPPORTUNITY_RET_ZH)
    lines = [
        head,
        class_line(summary.get("classes") or {}),
        f"　· 买了的那几格({rets_hdr}):"
        + " / ".join(cell_text(br.get(c) or (None, 0, 0)) for c, _z in OPPORTUNITY_RET_ZH),
    ]
    if oc.get("blocked"):
        bl = summary.get("blocked_ret") or {}
        lines.append(
            f"　· 被拦的那几格({rets_hdr}):"
            + " / ".join(cell_text(bl.get(c) or (None, 0, 0)) for c, _z in OPPORTUNITY_RET_ZH)
        )
    if summary.get("passes_by_book") is not None:
        from src.fetch.scorecards_job import passes_line

        lines.append("　· " + passes_line(summary["passes_by_book"]))
    if summary.get("unexplained"):
        lines.append("　· " + str(summary["unexplained"]))
    un = summary.get("unanswered_n")
    lines.append(
        "　· 在视野里没人答:"
        + ("名单还没出" if un is None else f"{un} 只(名单进证据包 · 当晚研判场逐只一句)")
    )
    for name, z in OPPORTUNITY_BASELINE_ZH.items():
        b = (summary.get("baselines") or {}).get(name) or {}
        if not b.get("n_lines"):
            lines.append(f"　· 基线 {z}:那天没有这条基线的行")
            continue
        rets = b.get("rets") or {}
        lines.append(
            f"　· 基线 {z}({b.get('applicable', 0)} 条线"
            + (f" · 不适用 {b['not_applicable']} 条" if b.get("not_applicable") else "")
            + "):"
            + " / ".join(cell_text(rets.get(c) or (None, 0, 0)) for c, _z in OPPORTUNITY_RET_ZH)
        )
    lines.append(
        f"　· 注:{UNCHARGED_NOTE} · 「待补」= 收盘价 / 之后几天还没落库(20:40 补算后重推一版)· 「—」= 真缺(缺 ≠ 0)· "
        "名单是收盘后口径,不当盘中可知"
    )
    return lines


# rule:score.opportunity_ledger
def repush_close_page(d: date, *, push: bool = True) -> dict[str, Any]:
    """20:40 补算之后重推一版收盘一页(卡键 `close_page:<日>:refill` · 标题标「20:40 补齐版」)."""
    from src.db.pool import db_session
    from src.fetch.desk_face_cards import CLOSE_KEY, close_page_payload

    out: dict[str, Any] = {"date": d.isoformat()}
    with db_session() as conn:
        payload = close_page_payload(conn, d)
    payload = payload.model_copy(update={"title": f"{payload.title} · 20:40 补齐版"})
    out["lines"] = len(payload.info_lines)
    if push:
        from src.feishu.alerts import send_card_with_history

        out["pushed"] = send_card_with_history(
            payload, f"{CLOSE_KEY}:{d.isoformat()}:{REFILL_CARD_SUFFIX}"
        )
    return out


__all__ = [
    "PENDING_MARK",
    "REFILL_CARD_SUFFIX",
    "cell_text",
    "class_line",
    "ledger_lines",
    "ledger_summary",
    "mean_cell",
    "repush_close_page",
    "stock_outcome",
]
