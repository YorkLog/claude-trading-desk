"""簇相位改写登记账 `cluster_phase_override`(DEC-239 D4 4.3 · 2026-09-25 · 迁移 0266)

## 它治的病

研判场市场主线席六格 ① 允许「不同意机器的 `phase_reading`,写依据」,但改写只留在终稿散文里,没有机械面读它 ⇒
周会「簇级段位记分」(DEC-237 ③ 接进来的)念不出「改写 n / 改写后 t5」。本模块 = 写口(带三道拒收)+ 读口(成员 T+1 / T+5 中位现算)。

## 边界(DEC-277 ② · 2026-10-09 用户拍板(略)· 取代 DEC-239 D4 4.3「只登记不改判据」)

- 改写**进当夜预裁**(`court_prerank.apply_phase_overrides` · 研判场收工后 `evidence_pack_refresh` 重跑预裁):排序键与机械段位默认
  (庭写口簇级软棘轮的基准)按改写相位;机器读数并排留在预裁行。夜闸 `direction_phase_leg_guard` / 两槽撤腿只认线状态
  (DEC-312)、不读相位 ⇒ 不受影响。记分照旧(周会「改写 n / 改写后 t5」)。
- 写口三道拒收:`cluster_id` 必须在该日主线表里(抄 `cluster_key` 与 `machine_phase`);`override_phase` ≠ 机器读数且 ∈ 五态 + unknown;
  `new_readings` ≥1 条非空文本(**页上没有的新增读数** —— 与 DEC-229 ⑤ 段位软棘轮同一条纪律:举不出新读数就维持机器读数)。
- 幂等键 `(trade_date, cluster_id, source_task)`:同席同簇同日再写 = 覆盖(留最新)。
"""

from __future__ import annotations

import statistics
from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Json

from src.db.pool import db_session

PHASES: tuple[str, ...] = ("launch", "ferment", "diverge", "climax", "ebb", "unknown")
MAX_READINGS = 8
MAX_READING_CHARS = 200


def validate_override(
    *, machine_phase: str, override_phase: str, new_readings: list[Any] | None
) -> list[str]:
    """纯校验(单测)· 返规范化后的新增读数列表;不合规抛 ValueError."""
    if override_phase not in PHASES:
        raise ValueError(f"override_phase 必须 ∈ {PHASES},收到 {override_phase!r}")
    if machine_phase not in PHASES:
        raise ValueError(f"主线表该簇的 phase_reading 不在五态里({machine_phase!r})· 不登记")
    if override_phase == machine_phase:
        raise ValueError(
            f"override_phase 与机器读数相同({machine_phase})—— 同意机器读数不用登记,只登记改写"
        )
    readings = [str(x).strip() for x in (new_readings or []) if str(x or "").strip()]
    if not readings:
        raise ValueError(
            "new_readings 必须 ≥1 条页上没有的新增读数(举不出新读数 ⇒ 维持机器读数,不许改写 · DEC-229 ⑤ 同规)"
        )
    if len(readings) > MAX_READINGS:
        raise ValueError(f"new_readings 最多 {MAX_READINGS} 条")
    return [r[:MAX_READING_CHARS] for r in readings]


def record_cluster_phase_override(
    *,
    trade_date: date_type,
    cluster_id: int,
    override_phase: str,
    new_readings: list[Any] | None,
    basis: str | None = None,
    source_task: str = "mainline_review",
) -> dict[str, Any]:
    """登记一次改写 · 返落库行(含从主线表抄的 cluster_key / machine_phase)."""
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT cluster_key, cluster_name, phase_reading FROM market_mainline_daily "
            "WHERE trade_date = %(d)s AND cluster_id = %(cid)s LIMIT 1",
            {"d": trade_date, "cid": int(cluster_id)},
        )
        row = cur.fetchone()
        if not row:
            raise ValueError(
                f"cluster_id={cluster_id} 不在 {trade_date} 的主线表里 —— 抄证据包「市场主线页」/ "
                "`query_intraday(task_id='market_mainline_daily')` 行的 `cluster_id`,不是 rank 也不是概念码"
            )
        machine = str(row["phase_reading"] or "")
        readings = validate_override(
            machine_phase=machine, override_phase=override_phase, new_readings=new_readings
        )
        cur.execute(
            """
            INSERT INTO cluster_phase_override
              (trade_date, cluster_id, cluster_key, machine_phase, override_phase, new_readings, basis, source_task)
            VALUES (%(d)s, %(cid)s, %(ck)s, %(mp)s, %(op)s, %(nr)s, %(basis)s, %(st)s)
            ON CONFLICT (trade_date, cluster_id, source_task) DO UPDATE SET
              machine_phase = EXCLUDED.machine_phase, override_phase = EXCLUDED.override_phase,
              new_readings = EXCLUDED.new_readings, basis = EXCLUDED.basis, created_at = now()
            RETURNING id, trade_date, cluster_id, cluster_key, machine_phase, override_phase, new_readings, basis, source_task
            """,
            {
                "d": trade_date,
                "cid": int(cluster_id),
                "ck": str(row["cluster_key"]),
                "mp": machine,
                "op": override_phase,
                "nr": Json(readings),
                "basis": (basis or "")[:1000] or None,
                "st": source_task,
            },
        )
        out = dict(cur.fetchone() or {})
        conn.commit()
    out["cluster_name"] = row.get("cluster_name")
    out["trade_date"] = str(out.get("trade_date"))
    return out


_SQL_MEMBER_FWD = """
WITH base AS (
  SELECT code, close FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date = %(d)s AND close > 0
), fwd AS (
  SELECT code, close, row_number() OVER (PARTITION BY code ORDER BY trade_date) AS rn
  FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date > %(d)s
)
SELECT b.code,
       (f1.close / b.close - 1.0) * 100.0 AS t1,
       (f5.close / b.close - 1.0) * 100.0 AS t5
FROM base b
LEFT JOIN fwd f1 ON f1.code = b.code AND f1.rn = 1
LEFT JOIN fwd f5 ON f5.code = b.code AND f5.rn = 5
"""


def _codes(v: Any) -> list[str]:
    out: list[str] = []
    for e in v or []:
        c = e.get("code") if isinstance(e, dict) else e
        if c:
            out.append(str(c))
    return out


def _median(xs: list[Any]) -> float | None:
    vals = [float(x) for x in xs if x is not None]
    return round(statistics.median(vals), 2) if vals else None


def query_cluster_phase_overrides(*, days_back: int = 7, limit: int = 200) -> list[dict[str, Any]]:
    """近 N 日改写行 + 该簇当日**归属本线**的成员(hit ∪ surge ∩ 归属 · DEC-306 评审 L4 · 挂名剔掉)的 T+1 / T+5 中位
    (现算 · 未满印 None 不填 0)· 归属读失败的页日按名单并在行上标 `home_note`."""
    days_back = max(1, min(int(days_back), 120))
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT o.id, o.trade_date, o.cluster_id, o.cluster_key, o.machine_phase, o.override_phase,
                   o.new_readings, o.basis, o.source_task, o.created_at,
                   m.cluster_name, m.cluster_key AS page_cluster_key, m.hit_codes, m.surge_codes, m.n_up
            FROM cluster_phase_override o
            LEFT JOIN market_mainline_daily m ON m.trade_date = o.trade_date AND m.cluster_id = o.cluster_id
            WHERE o.trade_date >= CURRENT_DATE - %(n)s
            ORDER BY o.trade_date DESC, o.cluster_id
            LIMIT %(lim)s
            """,
            {"n": days_back, "lim": max(1, min(int(limit), 1000))},
        )
        rows = [dict(r) for r in cur.fetchall()]
        from src.fetch.home_line import LINE_ROW_COLUMNS, load_line_members_or_listed

        homes_by_day: dict[Any, tuple[dict[str, set[str]], str | None]] = {}
        for day in sorted({r["trade_date"] for r in rows}):
            cur.execute(
                f"SELECT trade_date, {LINE_ROW_COLUMNS} FROM market_mainline_daily WHERE trade_date = %(d)s",
                {"d": day},
            )
            page = [dict(x) for x in cur.fetchall()]
            homes_by_day[day] = (
                load_line_members_or_listed(cur, page, day, who="cluster_phase_override")
                if page
                else ({}, None)
            )
        for r in rows:
            on_page = r.get("page_cluster_key") is not None
            listed = set(_codes(r.pop("hit_codes", None)) + _codes(r.pop("surge_codes", None)))
            hm, why = homes_by_day.get(r["trade_date"], ({}, None))
            ck = str(r.pop("page_cluster_key", None) or "")
            codes = sorted(listed & hm[ck]) if ck in hm else sorted(listed)
            r["home_note"] = why
            r["member_t1_median"] = r["member_t5_median"] = None
            r["n_t1"] = r["n_t5"] = 0
            if not on_page:
                # 🔴 `#1080` ②(2026-11-02):写口当时核过本簇在页上;之后主线页按新规则重算、本簇不在页上了(10-29 #740 / #678)
                #    ⇒ 成员名单读不回来,印 None 不印 0(0 读起来像「改写的簇没有成员」)
                r["n_members"] = None
                r["home_note"] = "主线页该日已重算、本簇不在页上(写口当时在)· 成员读不回来"
                r["trade_date"] = str(r["trade_date"])
                r["created_at"] = str(r.get("created_at"))
                continue
            r["n_members"] = len(codes)
            if codes:
                cur.execute(_SQL_MEMBER_FWD, {"codes": codes, "d": r["trade_date"]})
                fwd = [dict(x) for x in cur.fetchall()]
                r["member_t1_median"] = _median([x["t1"] for x in fwd])
                r["member_t5_median"] = _median([x["t5"] for x in fwd])
                r["n_t1"] = sum(1 for x in fwd if x["t1"] is not None)
                r["n_t5"] = sum(1 for x in fwd if x["t5"] is not None)
            r["trade_date"] = str(r["trade_date"])
            r["created_at"] = str(r.get("created_at"))
    return rows


__all__ = [
    "PHASES",
    "query_cluster_phase_overrides",
    "record_cluster_phase_override",
    "validate_override",
]
