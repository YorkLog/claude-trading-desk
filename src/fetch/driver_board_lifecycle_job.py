"""主驱动板块双轴生命周期 · 夜里 job(DEC-292 · 2026-10-16)· 0-LLM · 只出读数.

## 为什么有这一班

DEC-289 W5 的环节谱把双轴生命周期算在**研究分组**(方向图的环节)上,而用到「这一组在不在退潮」的决策
全在**交易分组**上 —— 推翻协议门槛「主驱动板块 / 缝合主线不在退潮」(DEC-289 P6)、持仓法庭「主驱动板块
弱且票破关键位 ⇒ 必出终态」(设计稿 §11 S3 · 本 DEC 补上)。本班用**同一套纯函数**(`analytics.segment_lifecycle`
· 判据五件不复制)把状态算在**每个可当主驱动的同花顺板块**上:概念 + 行业 · 剔 `main_driver.EXCLUDED_THEME_CLASSES`
属性类 · 面板窗内有日线(与 W1 主驱动候选同口径 ⇒ 任何一只票的主驱动都有行)。

## 时刻与接缝

| 上游 | 时刻 | 读什么 |
|---|---|---|
| `fetch_daily_quotes_eod` | 15:30(17:20 / 19:20 兜底)| `daily_quotes` 收盘 × `adj_factor` · 成交额 |
| `fetch_ifind_limit_pool` | 16:05 ~ 19:45 | `limit_list_daily` U / D / Z |
| `fetch_ifind_boards` | 17:10 | `ths_concept_member` 成分 · `ths_concept_daily` 板块日线 |
| `fetch_ifind_capflow` | 19:30 | 主力净额 |
| `evening_backfill` | 19:47 | 当天过期表补跑(间隔型依赖 · `job_dependencies`)|

**本班 20:03 写完**(约一分钟)⇒ **证据包 20:08** 主驱动行读(`render_main_driver_lines`)· 庭 / 持仓法庭 ·
执行官快审 · `record_decision` 推翻留痕读 `src/db/board_lifecycle.py`。成员 < `SMALL_N` 的板块不出行(与环节谱同理)。
行情未就绪 / 表未建 ⇒ 软失败(返 `error`)不写;资金没落 ⇒ 照写、趋势少一票。

    uv run python -m src.fetch.driver_board_lifecycle_job --date 2026-10-16 --dry-run   # 只读算一遍 + 印分布
    uv run python -m src.fetch.driver_board_lifecycle_job --date 2026-10-16             # 落库
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from datetime import date
from typing import Any

from psycopg.types.json import Jsonb

from src.analytics.main_driver import (
    DRIVER_SYNONYM_MAX_MEMBERS,
    EXCLUDED_THEME_CLASSES,
)
from src.analytics.segment_lifecycle import (
    SMALL_N,
    Segment,
    board_weak,
    compute_rows,
)
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.fetch.segment_lifecycle_job import (
    _SQL_DAYS,
    _SQL_QUOTES_N,
    PANEL_DAYS,
    QUOTES_READY_MIN,
    _load_index,
    _real,
    _rows,
    load_panel,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "driver_board_lifecycle"
TABLE = "driver_board_lifecycle_daily"
#: 段键:compute_rows 按 direction_key 分组排名(本班不用排名 · 一个固定键)
_DIRECTION_KEY = "driver_board"

# ── SQL(🔴 字符串里不写百分号 · 铁律 38 ③)──────────────────────────────
_SQL_TABLE = "SELECT to_regclass('public.driver_board_lifecycle_daily') AS t"
#: 候选板块 = 主驱动候选同口径(`main_driver._SQL_MEMBERS` 的板块侧):概念 N + 行业 I · 剔属性类 · 窗内有日线
_SQL_BOARD_MEMBERS = """
SELECT i.ts_code, i.name, i.type, m.code
FROM ths_concept_index i
JOIN ths_concept_member m ON m.concept_code = i.ts_code
JOIN stocks s ON s.code = m.code
WHERE NOT (COALESCE(i.theme_class, '') = ANY(%(excl)s))
  AND EXISTS (SELECT 1 FROM ths_concept_daily d
              WHERE d.ts_code = i.ts_code AND d.trade_date BETWEEN %(s)s AND %(e)s)
"""
_SQL_DELETE_STALE = """
DELETE FROM driver_board_lifecycle_daily
WHERE trade_date = %(d)s AND NOT (board_code = ANY(%(keys)s::text[]))
"""
_SQL_UPSERT = """
INSERT INTO driver_board_lifecycle_daily
    (trade_date, board_code, board_name, board_kind, member_n, wide,
     emotion_state, trend_state, display_state, state_pending, weak,
     emotion_readings, trend_readings, flow_readings, pct_5d, flow_5d_yi, inputs_presence, computed_at)
VALUES
    (%(trade_date)s, %(board_code)s, %(board_name)s, %(board_kind)s, %(member_n)s, %(wide)s,
     %(emotion_state)s, %(trend_state)s, %(display_state)s, %(state_pending)s, %(weak)s,
     %(emotion_readings)s, %(trend_readings)s, %(flow_readings)s, %(pct_5d)s, %(flow_5d_yi)s,
     %(inputs_presence)s, now())
ON CONFLICT (trade_date, board_code) DO UPDATE SET
    board_name = EXCLUDED.board_name, board_kind = EXCLUDED.board_kind,
    member_n = EXCLUDED.member_n, wide = EXCLUDED.wide,
    emotion_state = EXCLUDED.emotion_state, trend_state = EXCLUDED.trend_state,
    display_state = EXCLUDED.display_state, state_pending = EXCLUDED.state_pending,
    weak = EXCLUDED.weak, emotion_readings = EXCLUDED.emotion_readings,
    trend_readings = EXCLUDED.trend_readings, flow_readings = EXCLUDED.flow_readings,
    pct_5d = EXCLUDED.pct_5d, flow_5d_yi = EXCLUDED.flow_5d_yi,
    inputs_presence = EXCLUDED.inputs_presence, computed_at = now()
"""


def load_boards(conn: Any, days: list[date]) -> tuple[list[Segment], dict[str, str], int]:
    """候选板块 → `Segment`(成员 = 当前成分 ∩ `stocks`)· 返 (segments, kind_by_code, 小板块剔除数)."""
    members: dict[str, set[str]] = defaultdict(set)
    meta: dict[str, tuple[str, str]] = {}
    for r in _rows(
        conn,
        _SQL_BOARD_MEMBERS,
        {"excl": sorted(EXCLUDED_THEME_CLASSES), "s": days[0], "e": days[-1]},
    ):
        bc = str(r["ts_code"])
        members[bc].add(str(r["code"]))
        meta[bc] = (str(r["name"] or bc), "industry" if str(r["type"] or "") == "I" else "concept")
    segs: list[Segment] = []
    small = 0
    for bc in sorted(members):
        mem = members[bc]
        if len(mem) < SMALL_N:
            small += 1
            continue
        name, _kind = meta[bc]
        segs.append(
            Segment(
                direction_key=_DIRECTION_KEY,
                direction_name="主驱动板块",
                segment_key=bc,
                segment_name=name,
                concept_code=bc,
                radar_only=False,
                synthetic=False,
                members=frozenset(mem),
                member_sources={"concept": len(mem)},
            )
        )
    return segs, {bc: k for bc, (_n, k) in meta.items()}, small


def to_board_row(r: dict[str, Any], kind: str) -> dict[str, Any]:
    """compute_rows 的一行 → 本表一行(纯函数)· `weak` / `wide` 在这里定(单一真相 `board_weak`)."""
    n = int(r["member_n"])
    ip = dict(r.get("inputs_presence") or {})
    ip.pop("members", None)
    return {
        "trade_date": r["trade_date"],
        "board_code": r["segment_key"],
        "board_name": r["segment_name"],
        "board_kind": kind,
        "member_n": n,
        "wide": n > DRIVER_SYNONYM_MAX_MEMBERS,
        "emotion_state": r["emotion_state"],
        "trend_state": r["trend_state"],
        "display_state": r["display_state"],
        "state_pending": r.get("state_pending"),
        "weak": board_weak(r["trend_state"], r["emotion_state"], r["display_state"]),
        "emotion_readings": r.get("emotion_readings") or {},
        "trend_readings": r.get("trend_readings") or {},
        "flow_readings": r.get("flow_readings") or {},
        "pct_5d": r.get("pct_5d"),
        "flow_5d_yi": r.get("flow_5d_yi"),
        "inputs_presence": ip,
    }


def compute_board_lifecycle(conn: Any, d: date) -> dict[str, Any]:
    """一天的板块行(只读 · 不落库)· 返 {rows, …} 或 {error}(软失败语义)."""
    t0 = time.monotonic()
    days_desc = [r["trade_date"] for r in _rows(conn, _SQL_DAYS, {"d": d, "n": PANEL_DAYS})]
    if not days_desc or days_desc[0] != d:
        return {
            "status": "not_trading_day",
            "as_of": str(d),
            "error": f"trade_calendar 无 {d} 这个交易日(非交易日或日历缺)· 本班不写",
        }
    days = sorted(days_desc)
    qn = int((_rows(conn, _SQL_QUOTES_N, {"d": d}) or [{"n": 0}])[0]["n"] or 0)
    if qn < QUOTES_READY_MIN:
        return {
            "status": "quotes_not_ready",
            "as_of": str(d),
            "error": f"当日 daily_quotes 仅 {qn} 行(< {QUOTES_READY_MIN})· 收盘行情未就绪,本班不写",
        }
    segs, kinds, small = load_boards(conn, days)
    universe = sorted({c for s in segs for c in s.members})
    misses: list[str] = []
    panel = load_panel(conn, universe, days, misses)
    _load_index(conn, panel, [s.segment_key for s in segs], misses)
    raw = compute_rows(segs, panel, d)
    rows = [to_board_row(r, kinds.get(str(r["segment_key"]), "concept")) for r in raw]
    return {
        "status": "ok",
        "as_of": str(d),
        "rows": rows,
        "misses": misses,
        "n_boards": len(segs),
        "small_boards_skipped": small,
        "universe": len(universe),
        "quotes_n": qn,
        "compute_s": round(time.monotonic() - t0, 1),
    }


def _db_row(r: dict[str, Any]) -> dict[str, Any]:
    out = dict(r)
    for k in ("emotion_readings", "trend_readings", "flow_readings", "inputs_presence"):
        out[k] = Jsonb(r.get(k) or {})
    return out


def persist(conn: Any, d: date, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """先删当天不在本次结果里的行,再逐行 UPSERT(每行一个保存点)· 返 {written, deleted, row_errors}."""
    real = _real(conn)
    with real.cursor() as cur:
        cur.execute(_SQL_DELETE_STALE, {"d": d, "keys": [r["board_code"] for r in rows]})
        deleted = cur.rowcount
    written = 0
    errors: list[str] = []
    for r in rows:
        try:
            with real.transaction(), real.cursor() as cur:
                cur.execute(_SQL_UPSERT, _db_row(r))
            written += 1
        except Exception as e:  # noqa: BLE001 · 一行坏只少这一行
            errors.append(f"{r.get('board_code')}: {type(e).__name__}: {e!s:.120}")
            logger.warning(f"{TASK_ID} · 行写失败 {errors[-1]}")
    return {"written": written, "deleted": deleted, "row_errors": errors}


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "n_rows": len(rows),
        "weak": sum(1 for r in rows if r["weak"]),
        "wide": sum(1 for r in rows if r["wide"]),
        "pending": sum(1 for r in rows if r.get("state_pending")),
        "display": dict(Counter(r["display_state"] for r in rows).most_common(8)),
    }


def run_driver_board_lifecycle(
    as_of: date | None = None, *, dry_run: bool = False
) -> dict[str, Any]:
    """一次(幂等)· `dry_run` ⇒ 只读事务算一遍不写 · 表未建 / 行情未就绪 ⇒ 返 `error`(调度器记软失败)."""
    d = as_of or today_cn()
    with db_session() as conn:
        if dry_run:
            conn.execute("SET TRANSACTION READ ONLY")
        has_table = bool((_rows(conn, _SQL_TABLE) or [{}])[0].get("t"))
        if not has_table and not dry_run:
            logger.warning(f"{TASK_ID} · 表 {TABLE} 未建(0309 未跑)· 本班不写")
            return {
                "status": "table_missing",
                "as_of": str(d),
                "error": f"{TABLE} 未建(迁移 0309 未跑)",
            }
        res = compute_board_lifecycle(conn, d)
        if res.get("status") != "ok":
            logger.warning(f"{TASK_ID} · {res}")
            return res
        stats: dict[str, Any] = {k: v for k, v in res.items() if k != "rows"} | _summary(
            res["rows"]
        )
        if dry_run:
            conn.rollback()
            stats["dry_run"] = True
            stats["table_exists"] = has_table
            stats["_rows"] = res["rows"]
            return stats
        if not res["rows"]:
            stats["error"] = "0 行(候选板块无成分或成员当日全无行情)· 本班不写"
            logger.warning(f"{TASK_ID} · {stats['error']}")
            return stats
        w = persist(conn, d, res["rows"])
        conn.commit()
    stats.update(w)
    if w["row_errors"] and not w["written"]:
        stats["error"] = f"{len(w['row_errors'])} 行全部写失败 · 首条 {w['row_errors'][0]}"
    logger.info(f"{TASK_ID}: { {k: v for k, v in stats.items() if k != '_rows'} }")
    return stats


@scheduled_job(
    trigger="cron",
    operation="driver_board_lifecycle_daily",
    trading_day_only=True,
    hour=20,
    minute=3,
    day_of_week="mon-fri",
)
def job_driver_board_lifecycle() -> dict[str, Any]:
    """交易日 20:03 · 主驱动板块双轴生命周期(证据包 20:08 之前 · 晚间补跑 19:47 之后)· 0-LLM · 幂等 · 只出读数."""
    return run_driver_board_lifecycle()


if __name__ == "__main__":  # pragma: no cover · 手跑入口
    import argparse
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    _ap = argparse.ArgumentParser(description=f"{TABLE} · 按日 UPSERT(幂等)")
    _ap.add_argument("--date", default=None, help="数据日 YYYY-MM-DD(缺省今天)")
    _ap.add_argument("--dry-run", action="store_true", help="只读事务算一遍不写")
    _a = _ap.parse_args()
    _d = date.fromisoformat(_a.date) if _a.date else None
    _res = run_driver_board_lifecycle(_d, dry_run=_a.dry_run)
    _res.pop("_rows", None)
    print(_res)
