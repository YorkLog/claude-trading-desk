"""读数用没用账(重大修复 W3 第 6 组 · 设计稿 §14.6 F11 · 表 `reading_usage_ledger` · 迁移 0341 · DEC-338).

## 它治什么

旧的「用没用」账(`design_usage_ledger` · 整链 1.10)数的是十个设计元素,全挂在 DEC-338 退役的对象上(确认表过门 · 冒头槽 · 冒头叫醒 ·
新爆线先验 …)⇒ 停写、作业退役(`enabled=False` · 在册可回滚 · 表留作历史)。新账数的是**读数字典里的读数**有没有人在用:
每晚把当天指令账里所引读数的核对结果与放过账里带的读数汇成一行一键:

| 列 | 数什么 |
|---|---|
| `n_support` / `n_against` | 被引作支持 / 反对的次数(指令账 `price_trace.cited` 的 `stance` · 缺 ⇒ 查 `basis_readings` 里同键那一条)|
| `n_mismatch` | 所引与事实不符的次数(`cited` 里 `ok=false`;写口拒单留痕 `desk_quick_check_rejections` 里 key ∈ `MISMATCH_KEYS` 的那几条)|
| `n_gap` | 被写成缺位的次数(`basis_readings.gaps[].missing`)|
| `detail` | `n_cited`(出现次数合计 · 含放过账)· `by_source`(directive / pass / rejection)· `not_in_dictionary` |

读函数 `unused_readings(conn, as_of, weeks)` = 近 N 周没人引过的读数(字典里有、账里一次都没出现)⇒ 死件候选(只提议 · 铁律 53)。

## 接缝(W4 写这几个键 · 本模块只读)

- 指令账 `desk_directives.price_trace.cited` = `[{key, cited, truth, as_of, diff, ok, stance?}]`(W0-SPEC §1.7「所引读数的核对结果」);
  **这个键没有(旧指令)⇒ 跳过不报错**(只记 `skipped_no_cited`)。
- `basis_readings`(五行)里每条读数 `{key, v, as_of, stance}` · `gaps: [{missing, instead}]`。
- 放过账 `desk_pass_ledger.readings` = `[{key, v, as_of, stance?}]`;拒单留痕 `reasons[].key ∈ MISMATCH_KEYS` 时 `facts.cited` 同 `cited` 形状。
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 写口因「所引读数与事实不符」拒单时留痕用的底线键(W4 · 认得的写法都收)
MISMATCH_KEYS: frozenset[str] = frozenset({"cited_mismatch", "reading_mismatch"})
#: 「近 N 周没人引过」缺省 N(判据五件见种子 `reading_usage.UNUSED_WEEKS`)
UNUSED_WEEKS = 4
STANCES: frozenset[str] = frozenset({"support", "against"})


def _js(x: Any) -> Any:
    if isinstance(x, str):
        try:
            return json.loads(x)
        except (TypeError, ValueError):
            return None
    return x


def _readings_of(basis: Any) -> list[Mapping[str, Any]]:
    """五行里全部带键的读数(line / stock 两行的 readings · counter.reading)."""
    b = _js(basis)
    if not isinstance(b, Mapping):
        return []
    out: list[Mapping[str, Any]] = []
    for part in ("line", "stock"):
        for r in ((b.get(part) or {}) if isinstance(b.get(part), Mapping) else {}).get(
            "readings"
        ) or []:
            if isinstance(r, Mapping) and r.get("key"):
                out.append(r)
    ctr = b.get("counter")
    if (
        isinstance(ctr, Mapping)
        and isinstance(ctr.get("reading"), Mapping)
        and ctr["reading"].get("key")
    ):
        out.append({**ctr["reading"], "stance": ctr["reading"].get("stance") or "against"})
    return out


class _Acc:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    def _row(self, key: str) -> dict[str, Any]:
        return self.rows.setdefault(
            key,
            {
                "n_support": 0,
                "n_against": 0,
                "n_mismatch": 0,
                "n_gap": 0,
                "detail": {"n_cited": 0, "by_source": {}},
            },
        )

    def cite(self, key: str, source: str, *, stance: Any = None, mismatch: bool = False) -> None:
        r = self._row(key)
        r["detail"]["n_cited"] += 1
        bs = r["detail"]["by_source"]
        bs[source] = bs.get(source, 0) + 1
        if stance == "support":
            r["n_support"] += 1
        elif stance == "against":
            r["n_against"] += 1
        if mismatch:
            r["n_mismatch"] += 1

    def gap(self, key: str) -> None:
        self._row(key)["n_gap"] += 1


def tally(
    directives: Iterable[Mapping[str, Any]],
    passes: Iterable[Mapping[str, Any]],
    rejections: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """三本账 ⇒ {读数键: 计数}(纯函数)· 返 (rows, meta{skipped_no_cited, directives, passes, rejections})."""
    acc = _Acc()
    meta = {"skipped_no_cited": 0, "directives": 0, "passes": 0, "rejections": 0}
    for d in directives:
        meta["directives"] += 1
        pt = _js(d.get("price_trace"))
        stance_by_key = {
            str(r["key"]): r.get("stance") for r in _readings_of(d.get("basis_readings"))
        }
        cited = pt.get("cited") if isinstance(pt, Mapping) else None
        if not isinstance(cited, list):
            meta["skipped_no_cited"] += 1
        else:
            for c in cited:
                if not isinstance(c, Mapping) or not c.get("key"):
                    continue
                k = str(c["key"])
                st = c.get("stance") if c.get("stance") in STANCES else stance_by_key.get(k)
                acc.cite(
                    k,
                    "directive",
                    stance=st if st in STANCES else None,
                    mismatch=c.get("ok") is False,
                )
        b = _js(d.get("basis_readings"))
        for g in (b.get("gaps") or []) if isinstance(b, Mapping) else []:
            if isinstance(g, Mapping) and g.get("missing"):
                acc.gap(str(g["missing"]))
    for p in passes:
        meta["passes"] += 1
        for r in _js(p.get("readings")) or []:
            if isinstance(r, Mapping) and r.get("key"):
                acc.cite(
                    str(r["key"]),
                    "pass",
                    stance=r.get("stance") if r.get("stance") in STANCES else None,
                )
    for rj in rejections:
        reasons = _js(rj.get("reasons")) or []
        if not any(isinstance(x, Mapping) and x.get("key") in MISMATCH_KEYS for x in reasons):
            continue
        meta["rejections"] += 1
        facts = _js(rj.get("facts")) or {}
        for c in (facts.get("cited") or []) if isinstance(facts, Mapping) else []:
            if isinstance(c, Mapping) and c.get("key") and c.get("ok") is not True:
                acc.cite(
                    str(c["key"]),
                    "rejection",
                    stance=c.get("stance") if c.get("stance") in STANCES else None,
                    mismatch=True,
                )
    return acc.rows, meta


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


# rule:meta.reading_usage_ledger
def build(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """一天的读数用没用账(截至 as_of 的纯函数 · 同一天先删后建 · 不提交)."""
    from src.core import reading_dictionary as rd

    d = trade_date
    with conn.cursor(row_factory=dict_row) as cur:
        dirs = _all(
            cur,
            "SELECT decision_id::text AS decision_id, price_trace, basis_readings FROM desk_directives "
            "WHERE trade_date = %s AND created_at <= %s",
            (d, as_of),
        )
        passes = _all(
            cur,
            "SELECT id, readings FROM desk_pass_ledger WHERE trade_date = %s AND created_at <= %s",
            (d, as_of),
        )
        rejs = _all(
            cur,
            "SELECT id, reasons, facts FROM desk_quick_check_rejections WHERE trade_date = %s AND created_at <= %s",
            (d, as_of),
        )
    rows, meta = tally(dirs, passes, rejs)
    known = rd.keys()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM reading_usage_ledger WHERE trade_date = %s", (d,))
        for k, r in sorted(rows.items()):
            det = dict(r["detail"])
            if k not in known:
                det["not_in_dictionary"] = True
            cur.execute(
                "INSERT INTO reading_usage_ledger (trade_date, reading_key, n_support, n_against, n_mismatch, n_gap, detail) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)",
                (
                    d,
                    k,
                    r["n_support"],
                    r["n_against"],
                    r["n_mismatch"],
                    r["n_gap"],
                    json.dumps(det, ensure_ascii=False),
                ),
            )
    return {"trade_date": d.isoformat(), "keys": len(rows), **meta}


# rule:meta.reading_usage_ledger
def unused_readings(conn: Any, as_of: date | datetime, weeks: int = UNUSED_WEEKS) -> list[str]:
    """近 `weeks` 周没人引过的读数(字典里有 · 账里一次都没出现 —— 支持 / 反对 / 不符 / 缺位 / 放过账都算出现)· 按键排."""
    from src.core import reading_dictionary as rd

    end = as_of.date() if isinstance(as_of, datetime) else as_of
    start = end - timedelta(days=7 * int(weeks))
    with conn.cursor(row_factory=dict_row) as cur:
        used = {
            str(r["reading_key"])
            for r in _all(
                cur,
                "SELECT reading_key FROM reading_usage_ledger WHERE trade_date > %s AND trade_date <= %s "
                "AND (n_support + n_against + n_mismatch + n_gap > 0 OR COALESCE((detail->>'n_cited')::int, 0) > 0)",
                (start, end),
            )
        }
    every_key = rd.keys()  # 字典读口的函数(返回 frozenset),不是 dict.keys()
    return sorted(k for k in every_key if k not in used)


@scheduled_job(
    trigger="cron",
    operation="reading_usage_ledger",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=18,
    minute=15,
)
def job_reading_usage_ledger() -> dict[str, Any]:
    """交易日 18:15(接替退役的 `design_usage_ledger` 那一班)· 当天的读数用没用账."""
    from src.core.time_utils import now_cn, today_cn
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    d = today_cn()
    with db_session() as conn:
        out = build(conn, d, now_cn())
        conn.commit()
    note_receipt(
        rows_written=int(out["keys"]),
        covers_date=d,
        source="desk_directives.price_trace.cited · desk_pass_ledger · desk_quick_check_rejections",
    )
    return out


__all__ = ["MISMATCH_KEYS", "UNUSED_WEEKS", "build", "tally", "unused_readings"]
