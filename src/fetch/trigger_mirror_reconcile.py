"""触发器镜像对账 + 自愈 · 治 `pending_work#358`(40.2 镜像对之一).

## 病

`candidate_pool.armed_triggers`(JSONB)与 `trigger_ledger`(台账)是同一个事实的两处存储。
设计上**权威已经收口**了 —— `DEC-158 B6` 起镜像列降为只读、`trigger_ledger.sync_mirror`
是唯一写方。**但没有任何东西核对镜像是不是还等于台账**,于是它会**静默走样**。

🔴 **实证代价(`#358` 原文)**:交接件据 JSONB 快照写下「605179/002580 各挂一条**活的**
advisory 腿」,而台账里那两只的腿全是 `disarmed`/`fired` —— **一个错的事实被写进了交接件,
并险些据此产生一次不必要的生产写。**
🔴 **首跑实测 17 只在漂**:镜像写着 `status='armed'`,而台账里该码零条 armed。
读 `list_candidate_pool` 的 LLM 会看见一条**并不存在的活腿**。

## 为什么是「自愈」而不是「报警等人修」

台账是权威、`sync_mirror` 幂等、重建代价是一条 UPDATE ⇒ **drift 永远是机械可修的**。
一个只报不修的检查器会让这 17 行每天红一次,直到没人再看它(`DEC-196` 死法之二)。
⚠️ **但修完必须留痕并进日报** —— 「自动修好了」和「从来没坏过」在账面上长得一模一样,
而前者说明有个写入路径漏了 `sync_mirror`,那是要人去找的(本模块只治症状,不治它)。

## 🔴 判据只收**在池**的码(首版差点写宽)

首版判据是「镜像 armed 数 ≠ 台账 armed 数」,于是把 `XXXXXX` 报成 drift ——
而它**根本不在候选池**(它是持仓),镜像列自然是空的,台账有 3 条 armed 完全正常。
🔑 一个把「正确状态」报成缺陷的检查器,会让人学会忽略它(铁律 39.1 三问之一)。
"""

from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.db.pool import db_session
from src.db.trigger_ledger import sync_mirror
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 镜像 armed 数 vs 台账 armed 数 · **只看在池的码**(`removed_at IS NULL`)
_SQL_DRIFT = """
WITH mirror AS (
  SELECT cp.code,
         count(*) FILTER (WHERE t->>'status' = 'armed') AS m_armed
  FROM candidate_pool cp, jsonb_array_elements(cp.armed_triggers) t
  WHERE cp.removed_at IS NULL
    AND cp.armed_triggers IS NOT NULL
    AND jsonb_typeof(cp.armed_triggers) = 'array'
  GROUP BY 1),
pool AS (SELECT code FROM candidate_pool WHERE removed_at IS NULL),
ledger AS (
  SELECT code, count(*) FILTER (WHERE status = 'armed') AS l_armed
  FROM trigger_ledger GROUP BY 1)
SELECT p.code,
       COALESCE(m.m_armed, 0) AS m_armed,
       COALESCE(l.l_armed, 0) AS l_armed
FROM pool p
LEFT JOIN mirror m ON m.code = p.code
LEFT JOIN ledger l ON l.code = p.code
WHERE COALESCE(m.m_armed, 0) <> COALESCE(l.l_armed, 0)
ORDER BY p.code
"""


#: 这一次到底核了多少(分母)· 在池几只 · 其中几只有镜像腿 · 台账里在池的 armed 腿几条。
#: 日报把它印出来:「零 drift」连印 14 份一字不变,被连红连绿检查当成「对象可能已死」登了台账 #1321 ——
#: 一行不带分母的绿,看不出它今天核的是 51 只还是 0 只。
_SQL_SCOPE = """
SELECT
  (SELECT count(*) FROM candidate_pool WHERE removed_at IS NULL) AS pool,
  (SELECT count(*) FROM candidate_pool
    WHERE removed_at IS NULL AND armed_triggers IS NOT NULL
      AND jsonb_typeof(armed_triggers) = 'array'
      AND jsonb_array_length(armed_triggers) > 0) AS mirrored,
  (SELECT count(*) FROM trigger_ledger
    WHERE status = 'armed'
      AND code IN (SELECT code FROM candidate_pool WHERE removed_at IS NULL)) AS ledger_armed
"""


def scan_drift(conn: Any) -> list[dict[str, Any]]:
    """→ [{code, m_armed, l_armed}] · 纯读,零副作用。"""
    return [dict(r) for r in conn.execute(_SQL_DRIFT).fetchall()]


def scan_scope(conn: Any) -> dict[str, int]:
    """→ {pool, mirrored, ledger_armed} · 这一次核对的分母 · 纯读。"""
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(_SQL_SCOPE).fetchone()
    d = dict(row) if row is not None else {}
    return {k: int(d.get(k) or 0) for k in ("pool", "mirrored", "ledger_armed")}


def run_trigger_mirror_reconcile(*, dry_run: bool = False) -> dict[str, Any]:
    with db_session() as conn:
        drift = scan_drift(conn)
        healed: list[dict[str, Any]] = []
        for d in drift:
            if dry_run:
                healed.append({**d, "healed_to": None})
                continue
            n = sync_mirror(conn, str(d["code"]))
            healed.append({**d, "healed_to": n})
        # 修完复查一次 —— **不复查就不知道 `sync_mirror` 是不是真的把它修好了**
        left = [] if dry_run else scan_drift(conn)
        scope = scan_scope(conn)
    res = {
        "drift": len(drift),
        "healed": healed,
        "remaining": len(left),
        "dry_run": dry_run,
        "scope": scope,
    }
    if drift:
        logger.warning(f"trigger_mirror_reconcile · 镜像 drift {len(drift)} 只 · {res}")
    else:
        logger.info("trigger_mirror_reconcile · 零 drift")
    return res


def reconcile_lines(res: dict[str, Any] | None) -> list[str]:
    """18:20 运维日报的【触发器镜像】段 · **无命中也出一行**(沉默 = 这段不存在)。"""
    if res is None:
        return ["⚠️ 【触发器镜像】取数失败 ⇒ **本格判不出**(不等于「没漂」)"]
    sc = res.get("scope")
    if sc is not None and not sc.get("pool"):
        # 分母是 0 的「零 drift」不是绿:没有对象可核
        return ["⚠️ 【触发器镜像】在池 0 只 ⇒ **这一格没有对象可核**(不等于「没漂」)"]
    if not res["drift"]:
        tail = (
            f"(核了在池 {sc['pool']} 只 · 其中 {sc['mirrored']} 只有镜像腿 · "
            f"台账里在池的 armed 腿 {sc['ledger_armed']} 条)"
            if sc is not None
            else ""
        )
        return [f"【触发器镜像】`candidate_pool.armed_triggers` ↔ `trigger_ledger` 零 drift{tail}"]
    out = [
        f"🔴 【触发器镜像】{res['drift']} 只与台账不符,已按台账重建 "
        f"(权威 = `trigger_ledger` · 镜像只读)。"
        f"⚠️ **自愈成功不等于没问题** —— 有写入路径漏了 `sync_mirror`,那才是根因。"
    ]
    out += [
        f"  · `{h['code']}` 镜像 armed={h['m_armed']} → 台账 armed={h['l_armed']}"
        f"(重建 {h['healed_to']} 条)"
        for h in res["healed"][:15]
    ]
    if res["remaining"]:
        out.append(f"  · 🔴 重建后仍剩 {res['remaining']} 只不符 —— `sync_mirror` 修不动,须人查")
    return out


@scheduled_job(
    trigger="cron",
    operation="trigger_mirror_reconcile",
    trading_day_only=True,
    hour=18,
    minute=5,
)
def job_trigger_mirror_reconcile() -> dict[str, Any]:
    """每交易日 18:05 · 触发器镜像对账 + 自愈(在 18:20 日报之前)。"""
    return run_trigger_mirror_reconcile()


__all__ = [
    "job_trigger_mirror_reconcile",
    "reconcile_lines",
    "run_trigger_mirror_reconcile",
    "scan_drift",
    "scan_scope",
]
