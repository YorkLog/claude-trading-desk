"""模型指出「这个数取错了」的登记(派工单 D 补 3 · 柱 0「模型不改事实,只能指出并登记」· 规则 `judge.machine_initial_model_final`).

`desk_act(op='fact_dispute', task_id, target={kind, key}, dispute={key, machine_value, model_value, source, note?})` → `fact_disputes`:
哪个对象 · 哪个读数键 · 机器给的值 · 模型认为的值与出处。**不改数**;进日报(`of_day` 给日报 / 记分读)。
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.time_utils import _CN_TZ  # noqa: PLC2701

#: 对象种类(卡的四种 + 簇 / 板块)
OBJECT_KINDS: tuple[str, ...] = ("account", "market", "line", "stock", "cluster", "board")
#: 出处最短字数
SOURCE_MIN_CHARS = 4
#: 能登记的任务(盘中两场 · 夜链研判场 / 庭 / 哨兵)
WRITERS: frozenset[str] = frozenset(
    {"endgame_plan_am", "endgame_plan", "mainline_review", "daily_council", "overnight_sentinel"}
)


class FactDisputeError(ValueError):
    """登记拒收(点名哪一格)."""


_OBJ_KEY_RE: dict[str, re.Pattern[str]] = {
    "account": re.compile(r"^_$"),
    "market": re.compile(r"^_$"),
    "stock": re.compile(r"^\d{6}$"),
    "line": re.compile(r"^reason:\S+"),
    "cluster": re.compile(r"^cluster:\S+"),
    "board": re.compile(r"^board:\S+"),
}


def _j(x: Any) -> Jsonb:
    return Jsonb(json.loads(json.dumps(x, ensure_ascii=False, default=str)))


# rule:judge.machine_initial_model_final
def record(
    conn: Any, *, task_id: str, target: Any, dispute: Any, now: datetime | None = None
) -> dict[str, Any]:
    """登记一条 ⇒ `{dispute_id, trade_date, object:{kind,key}, reading_key, machine_value, model_value, source}` · 提交 · 不改任何数."""
    from src.core import reading_dictionary as rd
    from src.core.time_utils import now_cn

    if task_id not in WRITERS:
        raise FactDisputeError(f"「这个数取错了」由 {sorted(WRITERS)} 登记(收到 {task_id!r})")
    if not isinstance(target, dict) or target.get("kind") not in OBJECT_KINDS:
        raise FactDisputeError(
            f"target 要写 {{kind ∈ {list(OBJECT_KINDS)}, key}}(账户卡 / 市场卡 key 写 '_')"
        )
    kind = str(target["kind"])
    key = str(target.get("key") or "").strip() or ("_" if kind in ("account", "market") else "")
    if kind == "stock" and key.isdigit():
        key = key.zfill(6)
    if not _OBJ_KEY_RE[kind].match(key):
        raise FactDisputeError(f"target.key 写法不对(对象 {kind} · 收到 {target.get('key')!r})")
    if not isinstance(dispute, dict):
        raise FactDisputeError(
            "dispute 要写 {key 读数键, machine_value, model_value, source 你的出处, note?}"
        )
    rk = str(dispute.get("key") or "").strip()
    if rd.reading(rk) is None:
        from src.db.playbook import unknown_key_msg

        raise FactDisputeError(unknown_key_msg("dispute.key", rk))
    if "machine_value" not in dispute or "model_value" not in dispute:
        raise FactDisputeError("dispute 要写 machine_value(机器给的值)与 model_value(你认为的值)")
    src = str(dispute.get("source") or "").strip()
    if len(src) < SOURCE_MIN_CHARS:
        raise FactDisputeError(
            f"dispute.source 写你的出处(≥{SOURCE_MIN_CHARS} 字 · 工具名 / 公告号 / 页面 · 日期)"
        )
    n = now or now_cn()
    n = n if n.tzinfo else n.replace(tzinfo=_CN_TZ)
    note = str(dispute.get("note") or "").strip()[:500] or None
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "INSERT INTO fact_disputes (trade_date, task_id, object_kind, object_key, reading_key, machine_value, model_value, "
            "source, note, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                n.date(),
                task_id,
                kind,
                key,
                rk,
                _j(dispute.get("machine_value")),
                _j(dispute.get("model_value")),
                src[:300],
                note,
                n,
            ),
        )
        did = int((cur.fetchone() or {})["id"])
    conn.commit()
    return {
        "dispute_id": did,
        "trade_date": n.date().isoformat(),
        "object": {"kind": kind, "key": key},
        "reading_key": rk,
        "machine_value": dispute.get("machine_value"),
        "model_value": dispute.get("model_value"),
        "source": src[:300],
        "note": "只登记、不改数 · 进日报",
    }


def of_day(conn: Any, d: date) -> list[dict[str, Any]]:
    """这一天的登记 ⇒ `[{dispute_id, task_id, object:{kind,key}, reading_key, machine_value, model_value, source, note, created_at}]`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM fact_disputes WHERE trade_date = %s ORDER BY id", (d,))
        return [
            {
                "dispute_id": int(r["id"]),
                "task_id": r["task_id"],
                "object": {"kind": r["object_kind"], "key": r["object_key"]},
                "reading_key": r["reading_key"],
                "machine_value": r.get("machine_value"),
                "model_value": r.get("model_value"),
                "source": r["source"],
                "note": r.get("note"),
                "created_at": r.get("created_at"),
            }
            for r in cur.fetchall()
        ]


__all__ = ["OBJECT_KINDS", "SOURCE_MIN_CHARS", "WRITERS", "FactDisputeError", "of_day", "record"]
