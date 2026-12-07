"""作战台指令被写口闸拒掉的留痕(整体修复包 A · DEC-341 · 规则 `gates.rejections_logged` · W0-SPEC §4.0「被拦留痕」).

作战台两场(`endgame_plan_am` / `endgame_plan`)的指令在**快核之前**被任何写口闸拒掉(K6 父继承 · pydantic 闸门 · 连库那一层的
闸门:红旗 · 夜里买入 · 名字核 · 依据类 · 五行 · 归属 · 行业 ETF · 次日预期表 …)都落一行 `desk_gate_rejections`;快核与所引读数核
拒的照旧落 `desk_quick_check_rejections`(迁移 0304 · 两张表互不重复)。拒收本身照旧抛错 —— 留痕用**独立 autocommit 连接**提交
(外层事务随拒收回滚,主连接上的 INSERT 会一并消失 · 与快核拒单留痕同一个写法)。

读口 `rejections_of(conn, d)` 把两张表并成一列(按时刻排 · 每行带 `source` = `quick_check` 快核 / `write_gate` 写口),
`battle_plan.battle_plan_snapshot().rejections`(MCP `query_battle_plan`)读它。「机会账的被拦一格」读方归包 E。

闸的键(`gate_key_of`):拒收文案里有规则键(`闸门 etf.wide_line_leg`)⇒ 用规则键;旧编号闸(`闸门 21` / `闸门 DEC-287 D-1`)⇒
稳定短名 `gate_21` / `dec287_d1`;都没有 ⇒ 抛错那一层的 operation(`desk_prefill` · `validate_input` …)。
"""

from __future__ import annotations

import contextlib
import json
import re
import threading
from datetime import date
from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")

#: 快核 / 所引读数核拒的那两类文案开头 ⇒ 已落 `desk_quick_check_rejections`,写口闸这张表不重复落
QUICK_CHECK_PREFIXES: tuple[str, ...] = ("闸门 DEC-283 快核", "闸门 desk.cited_readings_checked")
#: 回执原文最长存多少字(全文在回执里 · 表里只为聚合与回看)
RECEIPT_MAX_CHARS = 2000

_RULE_KEY_RE = re.compile(r"闸门\s+`?([a-z][a-z_0-9]*\.[a-z][a-z_0-9]*)`?")
_DEC_GATE_RE = re.compile(r"闸门\s+DEC-(\d+)\s+([A-Z])-(\d+)")
_NUM_GATE_RE = re.compile(r"闸门\s+(\d+[a-z]?)")
#: 入参摘要只留这几键(够回看「那一张是什么单」· 不存全文)
_DIGEST_KEYS: tuple[str, ...] = (
    "action",
    "reason_class",
    "basis_kind",
    "price",
    "stop_loss_trigger",
    "quantity_shares",
    "playbook_ref",
    "parent_decision_id",
    "stop_basis",
)


#: 快核拒单表真落了行时回执里带的那一句(`record_decision._record_quick_check_rejection` 成功才拼)
QUICK_CHECK_TRACE_MARK = "留痕 desk_quick_check_rejections#"


# ══ 🔴 12-03 B-13(#1409 ③ · #1380)· 一次请求的全部缺项与错项 ══════════════════════════════════════════════
#
# 写口(买入五行 · 卖出依据 · 放过 · 条件)一次把全部缺项与错项一并拒回(每项 `{field 哪个字段, why 为什么, fix 正确写法一句}`),
# 不再拒一道改一道;拒绝那一行的 `desk_gate_rejections.items` 存同一份。拒收文案一路被外层包几层(「闸门 DEC-287 D-1 · …」·
# pydantic「5 闸门校验失败 · …」)才到留痕那一步 —— 抛错的那一刻把 `(拒收原文, items)` 记一笔(`note_items`),留痕时按
# 「回执里含这段原文」认回(`items_for`)· 进程内 · 有界 · 认到即取走。

#: 待认领的 `(拒收原文, items)` 最多留几笔(同一进程同一时刻只有一张单在拒 · 留余量)
_ITEMS_MAX = 32
_ITEMS: list[tuple[str, list[dict[str, str]]]] = []
_ITEMS_LOCK = threading.Lock()


def shape_item(field: str, why: str, fix: str | None = None) -> dict[str, str]:
    """一项缺项 / 错项(纯函数)⇒ `{field, why, fix}`(`fix` 没有 ⇒ 空串)."""
    return {
        "field": str(field or "").strip() or "?",
        "why": str(why or "").strip(),
        "fix": str(fix or "").strip(),
    }


def render_items(head: str, items: list[dict[str, str]], tail: str | None = None) -> str:
    """拒收文案(纯函数):`<head>(共 N 项 · 一次列全):<why> ⇒ 写法:<fix> · …` + 末尾 `tail`(如最小写法全文)."""
    parts = [it["why"] + (f" ⇒ 写法:{it['fix']}" if it.get("fix") else "") for it in items]
    out = f"{head}(共 {len(items)} 项 · 一次列全):" + " · ".join(parts)
    return out + (f" ‖ {tail}" if tail else "")


def note_items(message: str, items: list[dict[str, str]]) -> None:
    """抛错那一刻记一笔(供留痕认回)· 不抛错."""
    if not message or not items:
        return
    with _ITEMS_LOCK:
        _ITEMS.append((str(message), [dict(x) for x in items]))
        del _ITEMS[:-_ITEMS_MAX]


def items_for(receipt: str) -> list[dict[str, str]] | None:
    """回执里含哪一笔拒收原文 ⇒ 那一笔的 items(最近的优先 · 认到即取走)· 没有 ⇒ None."""
    r = str(receipt or "")
    with _ITEMS_LOCK:
        for i in range(len(_ITEMS) - 1, -1, -1):
            msg, items = _ITEMS[i]
            if msg in r:
                del _ITEMS[i]
                return items
    return None


# rule:gates.rejections_logged
def is_quick_check_receipt(text: str) -> bool:
    """这条拒收是不是**已经落进快核拒单表**的快核 / 所引读数核拒(是 ⇒ 写口闸拒单表不再重复记).

    认法 = 前缀 ∧ 回执里带留痕号:快核拒单表那一行没写成(连接抖动 · 只 warning)时回执里没有留痕号 ⇒ 这里返回 False ⇒
    由写口闸拒单表接住这一行(整体评审甲第 9 条 · 原来只认前缀 ⇒ 快核表写失败时两张表都没有这一行)."""
    t = str(text or "")
    return any(p in t for p in QUICK_CHECK_PREFIXES) and QUICK_CHECK_TRACE_MARK in t


# rule:gates.rejections_logged
def gate_key_of(text: str, operation: str | None = None) -> str:
    """拒收文案 ⇒ 闸的键(纯函数):规则键优先(最后出现的那一个 · 外层「闸门 21 · 闸门 <规则键>」取里层)⇒ `dec<号>_<字母><号>` ⇒
    `gate_<号>` ⇒ operation ⇒ `unknown`."""
    t = str(text or "")
    keys = _RULE_KEY_RE.findall(t)
    if keys:
        return keys[-1]
    m = _DEC_GATE_RE.search(t)
    if m:
        return f"dec{m.group(1)}_{m.group(2).lower()}{m.group(3)}"
    m = _NUM_GATE_RE.search(t)
    if m:
        return f"gate_{m.group(1)}"
    return str(operation or "").strip() or "unknown"


def args_digest(args: dict[str, Any]) -> dict[str, Any]:
    """入参摘要(纯函数):顶层几键 + 五行的对象键 / 入场类别 / 哪本账 · 用户坚持的原话前 40 字."""
    out: dict[str, Any] = {k: args.get(k) for k in _DIGEST_KEYS if args.get(k) is not None}
    br = args.get("basis_readings")
    if isinstance(br, dict):
        raw_line = br.get("line")
        line: dict[str, Any] = raw_line if isinstance(raw_line, dict) else {}
        for k, v in (
            ("line_key", line.get("line_key")),
            ("entry_class", br.get("entry_class")),
            ("book", br.get("book")),
            ("user_words", str(br.get("user_words") or "")[:40] or None),
        ):
            if v is not None:
                out[k] = v
    return out


# rule:gates.rejections_logged
def record_gate_rejection(
    conn_str: str,
    *,
    trade_date: date,
    task_id: str,
    code: str | None,
    action: str,
    side: str,
    receipt: str,
    operation: str | None,
    basis_kind: str | None,
    args: dict[str, Any],
    items: list[dict[str, str]] | None = None,
) -> int | None:
    """落一行 `desk_gate_rejections`(独立 autocommit 连接)· 返 id · 落失败 ⇒ None(只 warning · 不影响拒收).

    `items`(12-03 B-13)= 这一次的全部缺项与错项;没给 ⇒ 按回执认回抛错那一刻记下的那一笔(`items_for`)· 都没有 ⇒ 空."""
    import psycopg

    its = items if items is not None else items_for(receipt)
    try:
        with psycopg.connect(conn_str, autocommit=True) as rconn:
            row = rconn.execute(
                "INSERT INTO desk_gate_rejections (trade_date, task_id, code, action, side, gate_key, receipt, basis_kind, "
                "user_insist, operation, args_digest, items) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb) RETURNING id",
                (
                    trade_date,
                    task_id,
                    code,
                    action,
                    side,
                    gate_key_of(receipt, operation),
                    str(receipt)[:RECEIPT_MAX_CHARS],
                    basis_kind,
                    basis_kind == "user_insist",
                    operation,
                    json.dumps(args_digest(args), ensure_ascii=False, default=str),
                    None if not its else json.dumps(its, ensure_ascii=False),
                ),
            ).fetchone()
        return int(row[0]) if row else None
    except Exception as e:  # noqa: BLE001 · 留痕失败不影响拒收(表未迁 / PG 抖动 ⇒ 少一行留痕 · 如实 warning)
        logger.warning(
            f"desk_gate_rejections · 写口闸拒单留痕写入失败(不影响拒收)· {code} · {type(e).__name__}: {e!s:.120}"
        )
        return None


#: `desk_act` 非指令写口(放过 · 条件)被拒时落的闸键(规则键 · 与那一路的规则同名)
DESK_ACT_GATE_KEYS: dict[str, str] = {
    "pass": "desk.pass_must_record",
    "pass_batch": "desk.pass_must_record",
    "register_condition": "desk.registered_conditions",
    "cancel_condition": "desk.registered_conditions",
}


# rule:gates.rejections_logged
def record_desk_act_rejection(
    conn: Any,
    *,
    task_id: str,
    op: str,
    receipt: str,
    items: list[dict[str, str]] | None,
    args: dict[str, Any],
) -> int | None:
    """放过 / 条件写口被拒 ⇒ 落一行 `desk_gate_rejections`(12-03 B-13 · 同一连接:先回滚本次已写的、落这一行、提交)·
    `code` 留空、`side` 留空(不是买卖指令 · 机会账的「被拦」一格按票码数,放过被拒不算那只票被拦)· 票码与对象进 `args_digest`.
    落失败 ⇒ None(只 warning · 不影响拒收)."""
    from src.core.time_utils import now_cn

    digest = {
        k: args.get(k)
        for k in ("event_ref", "line_key", "codes", "condition_id", "target", "n_items")
        if args.get(k) not in (None, [], "")
    }
    try:
        conn.rollback()
        row = conn.execute(
            "INSERT INTO desk_gate_rejections (trade_date, task_id, code, action, side, gate_key, receipt, basis_kind, "
            "user_insist, operation, args_digest, items) "
            "VALUES (%s, %s, NULL, %s, NULL, %s, %s, NULL, false, %s, %s::jsonb, %s::jsonb) RETURNING id",
            (
                now_cn().date(),
                str(task_id or "?"),
                op,
                DESK_ACT_GATE_KEYS.get(op) or gate_key_of(receipt, f"desk_act:{op}"),
                str(receipt)[:RECEIPT_MAX_CHARS],
                f"desk_act:{op}",
                json.dumps(digest, ensure_ascii=False, default=str),
                None if not items else json.dumps(items, ensure_ascii=False),
            ),
        ).fetchone()
        conn.commit()
        if row is None:
            return None
        return int(row["id"] if isinstance(row, dict) else row[0])
    except Exception as e:  # noqa: BLE001 · 留痕失败不影响拒收
        logger.warning(
            f"desk_gate_rejections · desk_act:{op} 拒收留痕写入失败(不影响拒收)· {type(e).__name__}: {e!s:.120}"
        )
        with contextlib.suppress(Exception):
            conn.rollback()
        return None


_SQL_REJECTIONS = """
SELECT id, created_at, task_id, code, action, pct::float8 AS pct, reasons, 'quick_check' AS source,
       NULL::text AS gate_key, NULL::text AS side, NULL::text AS basis_kind, NULL::boolean AS user_insist,
       NULL::text AS receipt, NULL::jsonb AS items
  FROM desk_quick_check_rejections WHERE trade_date = %(d)s
UNION ALL
SELECT id, created_at, task_id, code, action, NULL::float8 AS pct,
       jsonb_build_array(jsonb_build_object('key', gate_key, 'msg', receipt)) AS reasons, 'write_gate' AS source,
       gate_key, side, basis_kind, user_insist, receipt, items
  FROM desk_gate_rejections WHERE trade_date = %(d)s
ORDER BY created_at, source, id
"""


# rule:gates.rejections_logged
def rejections_of(conn: Any, d: date) -> list[dict[str, Any]]:
    """当日被拦的指令(快核拒 ∪ 写口闸拒 · 按时刻排 · 每行带 `source`)· 写口闸那一行的 `reasons` 拼成快核同形
    `[{key: gate_key, msg: 回执}]`(读方按一个形状读)."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_REJECTIONS, {"d": d})
        return [dict(r) for r in cur.fetchall()]


__all__ = [
    "DESK_ACT_GATE_KEYS",
    "QUICK_CHECK_PREFIXES",
    "RECEIPT_MAX_CHARS",
    "args_digest",
    "gate_key_of",
    "is_quick_check_receipt",
    "items_for",
    "note_items",
    "record_desk_act_rejection",
    "record_gate_rejection",
    "rejections_of",
    "render_items",
    "shape_item",
]
