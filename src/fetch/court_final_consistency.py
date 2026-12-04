"""庭终稿 vs 落库:买入类裁决的段位 / 兑现依据,终稿里写的必须是库里存的那一个 · 0-LLM · 只读.

## 它补的是哪条缝

庭的判断有两个出口:写口落库(`decisions.cycle_phase` / `realize_basis`)给机器读 —— 写口闸、
执行官剧本、段 C 记分、周会分层胜率都按它走;终稿给用户读(首屏 / 结论 / 段 B 清单项 / 三张 html)。
两个出口由 LLM 分两次写,**中间没有任何东西核它们是不是同一个判断**。

2026-10-26 夜实证:002422 科伦药业写口传 `early_markup` · `theme_ignition` · 窗 3(依据「庭自写解判兑现」),
段 B 叙述件与终稿却写「cycle unknown(首反应日)· realize earnings_window(Q3 10-29)」;
002881 美格智能写口 `early_markup`,终稿结论行写「段 unknown」—— 叙述件照着中间草稿抄,机器与人读到两套段位。
回测近 12 晚终稿:可比 9 处,不一致 5 处,全在这一晚(其余 4 处一致 ⇒ 判据不误报)。

## 判据

对庭日 D 每只**买入类**裁决(`daily_council` · buy / conditional_buy · 未作废 · 同码取最新一行):
终稿里从这只票的 6 位码起、到下一个 6 位码为止的那一段文字(同一行内),出现
「段 / 段位 / cycle / cycle_phase + 四态之一」或「realize / realize_basis + 兑现依据枚举之一」,
写的值 ≠ 库里的值 ⇒ 不一致。没写段位 / 兑现依据的段落不判(只核写了的,不逼它写)。

## 本判据无法区分的情况(如实写)

- 片段按「码到下一个码」切:一句里先写本票、再顺带提一只别的票的段位 ⇒ 后者的词归后者,不会串;
  但「本票 … 与同线 X 一样段 unknown」这种把别票的段位写在别票码**之前**的句子会被算到本票头上。
- 只认英文枚举词;终稿用中文写「拉升早段 / 判不出」不核(那是转述,不是机器字段的抄写)。
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

#: 四态(与 `record_decision` 的 CyclePhase 字面量 / 0222 约束同一组)
PHASES: tuple[str, ...] = ("accumulate", "early_markup", "distribute", "unknown")
#: 兑现依据四选一(与 `record_decision.RealizeBasisLiteral` 同一组)
REALIZE_BASES: tuple[str, ...] = (
    "earnings_window",
    "chain_leadlag",
    "capital_accumulation",
    "theme_ignition",
)

_RE_CODE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_RE_PHASE = re.compile(r"(?:段位?|cycle(?:_phase)?)\s*[:：=]?\s*(" + "|".join(PHASES) + r")\b")
_RE_BASIS = re.compile(r"realize(?:_basis)?\s*[:：=]?\s*(" + "|".join(REALIZE_BASES) + r")\b")


def code_spans(text: str) -> list[tuple[str, str]]:
    """同一行内「6 位码 → 下一个 6 位码」切成片段 · 返 [(码, 片段)](纯函数)."""
    out: list[tuple[str, str]] = []
    for line in str(text or "").splitlines():
        pos = [(m.start(), m.group(1)) for m in _RE_CODE.finditer(line)]
        for i, (st, code) in enumerate(pos):
            en = pos[i + 1][0] if i + 1 < len(pos) else len(line)
            out.append((code, line[st:en]))
    return out


def mismatches(text: str, db_rows: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """终稿片段里写的段位 / 兑现依据 vs 库值 · 返不一致清单(纯函数 · 同一处只报一次)."""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for code, span in code_spans(text):
        row = db_rows.get(code)
        if not row:
            continue
        for field, rx in (("cycle_phase", _RE_PHASE), ("realize_basis", _RE_BASIS)):
            want = str(row.get(field) or "")
            for m in rx.finditer(span):
                got = m.group(1)
                key = (code, field, got, span[:60])
                if got == want or key in seen:
                    continue
                seen.add(key)
                out.append(
                    {
                        "code": code,
                        "field": field,
                        "final": got,
                        "db": want or "—",
                        "snippet": span.strip()[:100],
                    }
                )
    return out


def court_buy_rows(conn: Any, court_day: date) -> dict[str, dict[str, Any]]:
    """庭日 D 的买入类裁决(同码取最新 · 未作废)· 窗口 = D 18:00 起到 D+1 18:00(北京)."""
    from psycopg.rows import dict_row

    from src.db.battle_plan import court_window_start

    start = court_window_start(court_day)
    end = start + timedelta(days=1)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT ON (stock_code) stock_code, cycle_phase, realize_basis "
            "FROM decisions WHERE task_id = 'daily_council' AND domain = 'stocks' AND voided_at IS NULL "
            "AND action_type IN ('buy', 'conditional_buy') AND created_at >= %s AND created_at < %s "
            "ORDER BY stock_code, created_at DESC",
            (start, end),
        )
        return {str(r["stock_code"]): dict(r) for r in cur.fetchall()}


def postflight_final_vs_db(court_day: date, report: str) -> dict[str, Any]:
    """收尾检查入口 · 返 {status: ok / mismatch / skip, n_buys, mismatches}.

    🪦 2026-11-23 回修 N3:返回体不再带 `research_only`(作战清单停写后恒空 · 收尾检查那条分支已删)。
    """
    from src.db.pool import db_session

    with db_session() as conn:
        rows = court_buy_rows(conn, court_day)
    if not rows:
        return {"status": "skip", "n_buys": 0, "mismatches": [], "why": "庭日无买入类裁决"}
    bad = mismatches(report, rows)
    return {"status": "mismatch" if bad else "ok", "n_buys": len(rows), "mismatches": bad}


__all__ = [
    "PHASES",
    "REALIZE_BASES",
    "code_spans",
    "court_buy_rows",
    "mismatches",
    "postflight_final_vs_db",
]
