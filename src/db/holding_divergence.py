"""人机分歧态(DEC-236 · 2026-09-24用户拍板 A)· 论点共享记忆 + 分歧终态 · 0 LLM

## 治的病(回执 `RECEIPT-2026-09-24-cowork-week-report-audit.md` §2.4 / §7 ③)

XXXXXX:庭裁减到 5% 已 22 天,卖腿 `#2314` 响 14 次零成交;用户09-22 / 09-23 两笔加仓,作战台把他的理由
记进了 `decisions` 成交行,而庭、哨兵、两槽、周会读的共享记忆是 `holding_thesis` ⇒「作战台记得,别的任务看不到」;
09-24 庭看到两笔加仓只写「持仓事实不是新证据 · 建议侧不打折」,没回应论点。系统把 DEC-171「决议必达终态」
执行成每晚重挂同一条卖腿,人把 Authority Level B 执行成「不执行也不撤销」—— 双方都合规,合起来没有终态。
**缺的不是判断,是「人不认同庭裁」这个状态的席位。**

## 三件(单一真相在这里)

1. **论点进共享记忆**:`record_decision` 凡 `source ∈ HUMAN_SOURCES` ∧ stocks ∧ 该票有 active 论点 ⇒
   `append_user_note` 把 reasons / thesis 追加成 `thesis_text` 末尾的「🧑用户论点(日期 · id8 · action)」段
   (滚动保留最近 `MAX_NOTES` 条 · 每条 ≤ `NOTE_MAX_CHARS` 字 · 同 decision 幂等)。不改 kill 条款。
2. **分歧态**:庭段 A「人机分歧」必答格三选一之「不接受」⇒ `open_divergence`(`holding_thesis.divergence.state='open'`);
   open 时 `record_trade_plan` 对本仓卖出侧(`origin='position_court'`)**拒收**,`divergence_release ∈ {kill_hit, user_agreed}`
   才放行并同时 `close_divergence`。不再每晚重挂同一条卖腿;kill 硬命中实锤或用户显式认同才恢复。
3. **显形不响铃**:`LEDGER_CHECKS['hm_divergence_open']`(queue=False · 19:15 账本体检 / 日报)+ `list_holding_theses.divergence`;
   周会人机分歧记分卡念谁对(`human_machine_divergence` 人侧含 `execution` 类行 · DEC-232 视图不动)。
"""

from __future__ import annotations

import contextlib
import re
from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import now_cn

logger = get_logger("db")

NOTE_HEADER = "🧑用户论点"
#: 滚动保留的论点段数(再多就是把 thesis_text 变成聊天记录)
MAX_NOTES = 3
#: 单段上限(reasons 拼接后截断 · 全文在 decisions 行,这里是共享记忆的摘录)
NOTE_MAX_CHARS = 400
#: 分歧态放行的两个合法理由(写口只认这两个字面)
DIVERGENCE_RELEASES: tuple[str, ...] = ("kill_hit", "user_agreed")

_NOTE_RE = re.compile(r"\n\n🧑用户论点\((?P<meta>[^)]*)\):[^\n]*")


def format_user_note(
    *,
    decision_id: str,
    decision_date: date_type | str,
    action: str,
    reasons: list[str] | None,
    thesis: str | None,
) -> str:
    """一段论点(纯函数)· 单行 · 以 `\\n\\n` 开头(块分隔)· 空理由返空串."""
    body = " / ".join(str(r).strip() for r in (reasons or []) if str(r).strip())
    if not body and thesis:
        body = str(thesis).strip()
    body = re.sub(r"\s+", " ", body)
    if not body:
        return ""
    if len(body) > NOTE_MAX_CHARS:
        body = body[: NOTE_MAX_CHARS - 1] + "…"
    d = (
        decision_date.isoformat()
        if hasattr(decision_date, "isoformat")
        else str(decision_date)[:10]
    )
    return f"\n\n{NOTE_HEADER}({d} · {str(decision_id)[:8]} · {action}):{body}"


def splice_note(thesis_text: str, note: str) -> tuple[str, bool]:
    """把一段论点接到 thesis_text 末尾(纯函数)· 返 (新文本, 是否真加了).

    幂等:同 id8 已在 ⇒ 不加;滚动:已有 ≥ MAX_NOTES 段 ⇒ 去掉最早的一段。
    """
    if not note:
        return thesis_text, False
    m = re.search(r"·\s([0-9a-f]{8})\s·", note)
    id8 = m.group(1) if m else None
    if id8 and f"· {id8} ·" in thesis_text:
        return thesis_text, False
    text = thesis_text.rstrip()
    existing = list(_NOTE_RE.finditer(text))
    while len(existing) >= MAX_NOTES:
        first = existing[0]
        text = text[: first.start()] + text[first.end() :]
        existing = list(_NOTE_RE.finditer(text))
    return text + note, True


def append_user_note(
    conn: Any,
    *,
    code: str,
    account_id: str,
    decision_id: str,
    decision_date: date_type | str,
    action: str,
    reasons: list[str] | None,
    thesis: str | None = None,
) -> dict[str, Any]:
    """把人侧一条判断 / 成交的理由追加进该仓 active 论点(IO)· 无 active 论点 ⇒ 不加(不造论点行).

    ⚠️ 调用方在 `insert_decision` 提交之后调;本函数自己 commit(raw conn 也可)。写失败只 warning。
    """
    note = format_user_note(
        decision_id=decision_id,
        decision_date=decision_date,
        action=action,
        reasons=reasons,
        thesis=thesis,
    )
    if not note:
        return {"appended": False, "reason": "no_reasons"}
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT thesis_text FROM holding_thesis WHERE code=%s AND account_id=%s AND status='active'",
                (code, account_id),
            )
            row = cur.fetchone()
            if not row:
                return {"appended": False, "reason": "no_active_thesis"}
            new_text, added = splice_note(str(row["thesis_text"] or ""), note)
            if not added:
                return {"appended": False, "reason": "already_present"}
            cur.execute(
                "UPDATE holding_thesis SET thesis_text=%s, updated_at=now() WHERE code=%s AND account_id=%s AND status='active'",
                (new_text, code, account_id),
            )
        conn.commit()
        return {"appended": True, "chars": len(note)}
    except Exception as e:  # noqa: BLE001 · 共享记忆写失败不反噬决策落库
        logger.warning(
            f"holding_divergence · append_user_note({code}) 失败 · {type(e).__name__}: {e!s:.150}"
        )
        with contextlib.suppress(Exception):
            conn.rollback()
        return {"appended": False, "reason": f"{type(e).__name__}: {e!s:.120}"}


def is_open(div: dict[str, Any] | None) -> bool:
    """分歧态是否开着(纯函数)."""
    return bool(div) and str((div or {}).get("state") or "") == "open"


def read_divergence(conn: Any, code: str, account_id: str = "main") -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT divergence FROM holding_thesis WHERE code=%s AND account_id=%s AND status='active'",
            (code, account_id),
        )
        row = cur.fetchone()
    if not row or not row.get("divergence"):
        return None
    return dict(row["divergence"])


def open_divergence(
    conn: Any,
    *,
    code: str,
    account_id: str,
    reason: str,
    opened_by: str,
    user_decision_id: str | None = None,
    court_decision_id: str | None = None,
) -> dict[str, Any]:
    """开分歧态(庭段 A「不接受」终态 /用户显式不认同)· 需 active 论点 · 已 open 幂等(不覆盖 opened_at)."""
    text = (reason or "").strip()
    if len(text) < 10:
        raise ValueError("分歧态 reason ≥10 字(要说得出用户论点是什么、庭为什么不接受)")
    cur_div = read_divergence(conn, code, account_id)
    if is_open(cur_div):
        return {**(cur_div or {}), "noop": True}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT 1 FROM holding_thesis WHERE code=%s AND account_id=%s AND status='active'",
            (code, account_id),
        )
        if not cur.fetchone():
            raise ValueError(
                f"{code} 无 active 持仓论点 · 分歧态挂在论点上,先 upsert_holding_thesis"
            )
        div = {
            "state": "open",
            "opened_at": now_cn().isoformat(),
            "reason": text[:600],
            "opened_by": opened_by,
            "user_decision_id": user_decision_id,
            "court_decision_id": court_decision_id,
            "closed_at": None,
            "release": None,
            "closed_by": None,
        }
        cur.execute(
            "UPDATE holding_thesis SET divergence=%s, updated_at=now() WHERE code=%s AND account_id=%s AND status='active'",
            (Jsonb(div), code, account_id),
        )
    conn.commit()
    return div


def close_divergence(
    conn: Any, *, code: str, account_id: str, release: str, reason: str, closed_by: str
) -> dict[str, Any]:
    """关分歧态 · `release` 只认 `DIVERGENCE_RELEASES`(kill 实锤 /用户认同)· 未开 ⇒ noop."""
    if release not in DIVERGENCE_RELEASES:
        raise ValueError(f"divergence_release 必须 ∈ {DIVERGENCE_RELEASES} · 收到 {release!r}")
    cur_div = read_divergence(conn, code, account_id)
    if not is_open(cur_div):
        return {"state": "closed", "noop": True}
    div = {
        **(cur_div or {}),
        "state": "closed",
        "closed_at": now_cn().isoformat(),
        "release": release,
        "closed_by": closed_by,
        "close_reason": (reason or "")[:600],
    }
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE holding_thesis SET divergence=%s, updated_at=now() WHERE code=%s AND account_id=%s AND status='active'",
            (Jsonb(div), code, account_id),
        )
    conn.commit()
    return div


#: `LEDGER_CHECKS['hm_divergence_open']` 的判据 SQL(queue=False · 显形不响铃)· 列名 code / details 与其余项同形
HM_DIVERGENCE_OPEN_SQL = """
        SELECT ht.code AS code,
               '人机分歧态 open 第 ' ||
               GREATEST(1, (CURRENT_DATE - (ht.divergence->>'opened_at')::timestamptz::date)) || ' 天 · ' ||
               left(COALESCE(ht.divergence->>'reason', ''), 120) AS details
        FROM holding_thesis ht
        WHERE ht.status = 'active'
          AND ht.divergence->>'state' = 'open'
"""

__all__ = [
    "DIVERGENCE_RELEASES",
    "HM_DIVERGENCE_OPEN_SQL",
    "MAX_NOTES",
    "NOTE_HEADER",
    "NOTE_MAX_CHARS",
    "append_user_note",
    "close_divergence",
    "format_user_note",
    "is_open",
    "open_divergence",
    "read_divergence",
    "splice_note",
]
