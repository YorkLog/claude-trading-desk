"""用户的盘中提示成为输入(派工单 D 组 D8 · W0-SPEC §2 K9 · 规则 `hint.user_as_input` · DEC-341).

他点一个板块或一只票(「XX 也在走强」「看一下 XX」)⇒ 执行官 `desk_act(op='user_hint', task_id, target={kind, key}, words, at?)`
记一笔(交易日 · 时刻 · 对象 · 原话 · 记的人 → `user_hints`),当场答分析,放进盯盘面与下一个主动出手时点的提名;次日记分。
不落买单、不是坚持(`user_insist` 是买入侧的事)。

写口闸核对器 `user_hint`(`book_basis.register_checker`):`ref` = 这只票或它所认对象今天的一条提示(提示的是板块 ⇒ 板块里的票都过)。
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.time_utils import _CN_TZ  # noqa: PLC2701

#: 对象种类
TARGET_KINDS: tuple[str, ...] = ("stock", "line", "cluster", "board")
#: 记提示的任务(作战台两场)
WRITERS: frozenset[str] = frozenset({"endgame_plan_am", "endgame_plan"})
WORDS_MIN_CHARS = 2


class UserHintError(ValueError):
    """提示拒收(点名哪一格)."""


_KEY_RE: dict[str, re.Pattern[str]] = {
    "stock": re.compile(r"^\d{6}$"),
    "line": re.compile(r"^reason:\S+"),
    "cluster": re.compile(r"^cluster:\S+"),
    "board": re.compile(r"^board:\S+"),
}
_HHMM_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d$")


def norm_target(target: Any) -> dict[str, str]:
    """对象 `{kind, key}` 形状核(纯函数)⇒ 规范化的对象 · 不对 ⇒ UserHintError."""
    if not isinstance(target, dict) or target.get("kind") not in TARGET_KINDS:
        raise UserHintError(
            f"target 要写 {{kind ∈ {list(TARGET_KINDS)}, key}}(他点的是哪只票 / 哪个对象)"
        )
    kind = str(target["kind"])
    key = str(target.get("key") or "").strip()
    if kind == "stock" and key.isdigit():
        key = key.zfill(6)
    if not _KEY_RE[kind].match(key):
        raise UserHintError(
            "target.key 写法:stock 6 位码 · line reason:<词> · cluster cluster:<簇码> · board board:<板块名>"
            f"(收到 {target.get('key')!r})"
        )
    return {"kind": kind, "key": key}


# rule:hint.user_as_input
def record(
    conn: Any,
    *,
    task_id: str,
    target: Any,
    words: str | None,
    at: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """记一笔 ⇒ `{hint_id, trade_date, at, target:{kind,key}, words}` · 提交."""
    from src.core.time_utils import now_cn

    if task_id not in WRITERS:
        raise UserHintError(
            f"用户提示由作战台两场记(task_id ∈ {sorted(WRITERS)} · 收到 {task_id!r})"
        )
    tgt = norm_target(target)
    w = str(words or "").strip()
    if len(w) < WORDS_MIN_CHARS:
        raise UserHintError("words 写他的原话")
    n = now or now_cn()
    n = n if n.tzinfo else n.replace(tzinfo=_CN_TZ)
    hm = str(at or "").strip() or n.strftime("%H:%M")
    if not _HHMM_RE.match(hm):
        raise UserHintError(f"at 写 'HH:MM'(他说的时刻 · 收到 {at!r})")
    hh, mm = (int(x) for x in hm.split(":"))
    hm = f"{hh:02d}:{mm:02d}"
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "INSERT INTO user_hints (trade_date, at_hm, task_id, target_kind, target_key, words, recorded_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (n.date(), hm, task_id, tgt["kind"], tgt["key"], w[:500], n),
        )
        hid = int((cur.fetchone() or {})["id"])
    conn.commit()
    return {
        "hint_id": hid,
        "trade_date": n.date().isoformat(),
        "at": hm,
        "target": tgt,
        "words": w[:500],
    }


def active_targets(conn: Any, trade_date: date) -> list[dict[str, Any]]:
    """今天的提示(给盯盘面 · 主动出手材料 · 记分)⇒ `[{hint_id, at, task_id, target:{kind,key}, words, recorded_at}]`(按时刻)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, at_hm, task_id, target_kind, target_key, words, recorded_at FROM user_hints "
            "WHERE trade_date = %s ORDER BY at_hm, id",
            (trade_date,),
        )
        return [
            {
                "hint_id": int(r["id"]),
                "at": r["at_hm"],
                "task_id": r["task_id"],
                "target": {"kind": r["target_kind"], "key": r["target_key"]},
                "words": r["words"],
                "recorded_at": r["recorded_at"],
            }
            for r in cur.fetchall()
        ]


def board_has(conn: Any, board_key: str, code: str) -> bool:
    """这只票是不是这块板块的成分(`ths_concept_index` 名 → 代码 · `ths_concept_member`)."""
    name = board_key.split(":", 1)[1].strip()
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT 1 FROM ths_concept_index i JOIN ths_concept_member m ON m.concept_code = i.ts_code "
            "WHERE i.name = %s AND m.code = %s LIMIT 1",
            (name, code),
        )
        return cur.fetchone() is not None


# rule:hint.user_as_input
def check_user_hint_ref(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """写口闸核对器 `user_hint` ⇒ (过没过, 一句, 明细).

    `ref` = 今天一条提示,且对象 = 这只票 · 或 = 它所认的对象(五行第 ① 行 `line_key`)· 或是板块而这只票是这块的成分。
    """
    try:
        ref = int(str(basis.get("ref")).split("#")[-1])
    except (TypeError, ValueError):
        return False, f"book_basis.ref 写提示记录号(user_hints.id · 收到 {basis.get('ref')!r})", {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM user_hints WHERE id = %s", (ref,))
        r = cur.fetchone()
    if r is None:
        return False, f"用户提示 #{ref} 不存在", {}
    det = {
        "hint_id": ref,
        "target": {"kind": r["target_kind"], "key": r["target_key"]},
        "at": r["at_hm"],
    }
    d = ctx.get("trade_date")
    if d is not None and r["trade_date"] != d:
        return False, f"用户提示 #{ref} 是 {r['trade_date']} 的,不是今天的", det
    c = str(code)
    lk = str(ctx.get("line_key") or "")
    if r["target_kind"] == "stock" and r["target_key"] == c:
        return True, f"用户 {r['at_hm']} 点的就是 {c}", det
    if lk and r["target_key"] == lk:
        return True, f"用户 {r['at_hm']} 点的 {lk} 是第 ① 行认的对象", det
    if r["target_kind"] == "board" and board_has(conn, str(r["target_key"]), c):
        return True, f"用户 {r['at_hm']} 点的板块 {r['target_key']} 里有 {c}", det
    return (
        False,
        f"用户提示 #{ref} 点的是 {r['target_key']},不是 {c}、不是它所认的对象、也不是它所在的板块",
        det,
    )


__all__ = [
    "TARGET_KINDS",
    "WORDS_MIN_CHARS",
    "WRITERS",
    "UserHintError",
    "active_targets",
    "board_has",
    "norm_target",
    "check_user_hint_ref",
    "record",
]
