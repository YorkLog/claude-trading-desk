"""主驱动板块夜里 job(DEC-289 W1 · 2026-10-16 · 0-LLM · 只写读数)

判据与读法全在 `src/analytics/main_driver.py` 模块头;本模块只做三件事:选宇宙 → 调 `compute_main_drivers` → 按主键 UPSERT
`stock_main_driver_daily`(迁移 0308 · 接缝契约)。

## 宇宙(五层并集 · 逐层失败只降级该层并留痕,不让宇宙塌成空)

1. `chip_persona.select_persona_universe` —— 证据包同一份覆盖集(持仓 ∪ armed ∪ 主线 key_stocks ∪ 市场主线成员 / 强候选 ∪ 候选池)
2. 活持仓(`holdings.closed_at IS NULL` · 宇宙截断时持仓也不许掉)
3. 当晚候选面 = 最近一个庭日的庭前机械预裁行(`decisions` · `task_id='court_prerank'` · `source='mechanical'` · 未作废 ·
   `idempotency_key` 前缀 `court_prerank:<庭日>:`)∪ 最近一版作战计划的持仓剧本(`battle_plan_daily.holdings_scripts`)
   (🪦 W5j · 2026-11-23:作战清单 `items` 那一路摘掉 —— 夜里不再出买单)。⚠️ 20:05 那班读到的是**昨夜**的候选面(今夜预裁 20:10 才跑)⇒ 21:15 再跑一班把今夜 20:10 / 21:10
   两班预裁的新码补上;01:10 与研判场收工事件驱动那几班预裁新增的码由读口现算兜底(`load_main_drivers(compute_missing=True)`)。
4. 当日涨停池成员(`limit_list_daily` U)

## 时刻(接缝)

- **20:05 交易日**(`main_driver_daily`):上游 = 15:30 `ifind_eod`(`daily_quotes`)· 17:10 `fetch_ifind_boards`
  (`ths_concept_member` / `ths_concept_daily`)· 16:05 ~ 19:45 涨停池(`limit_list_daily` 主写 + 19:45 回落)· 20:02 主线表 final
  (宇宙第一层读它)。下游 = 20:08 证据包(总控接 `render_main_driver_lines` / `render_exposure_lines`)。实测耗时见回执。
- **21:15 开庭夜**(`main_driver_daily_late` · 含周日):整宇宙重算 ∪ 今夜预裁(20:10 / 21:10)新码;非开庭夜跳过。
  trade_date = 截至庭日最近的交易日(周日夜 = 周五)。
- 幂等:同一 trade_date 重跑按主键覆盖,值只随上游变。

## 软失败(registry `_detect_soft_fail` · 返回 dict 带 `error` 键 ⇒ 飞书 job_soft_fail)

- 当日 `daily_quotes` 行 < `T_DAY_MIN_QUOTE_ROWS` 或当日 `ths_concept_daily` 行 < `BOARD_DAY_MIN_ROWS` ⇒ **照算照写**
  (行里 `n_days` / `inputs_presence` 如实少一天)并带 `error`,21:15 那班会在上游补齐后重算覆盖。
- 写库按批 savepoint(`UPSERT_BATCH`),一批失败退到逐行 savepoint,坏行计数进回执,不毁整批。
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Mapping, Sequence
from datetime import date as date_type
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.analytics.main_driver import (
    MAIN_DRIVER_WINDOW_TD,
    MainDriverResult,
    compute_main_drivers,
)
from src.core.logging import get_logger
from src.core.time_utils import court_day, is_council_night, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

OPERATION = "main_driver_daily"
OPERATION_LATE = "main_driver_daily_late"
#: 一批 UPSERT 的行数(一批一个 savepoint)
UPSERT_BATCH = 200
#: 当日 `daily_quotes` 行少于此 ⇒ 上游未齐(与 `evidence_pack.T_DAY_MIN_QUOTE_ROWS` 同值同义 · 3000)
T_DAY_MIN_QUOTE_ROWS = 3000
#: 当日 `ths_concept_daily` 行少于此 ⇒ 板块日线未齐(2026-06 起每日 735 行 = 行业 347 + 概念 388 · 取不到一半即报)
BOARD_DAY_MIN_ROWS = 300
#: 候选面回看(自然日):最近一个庭日的预裁行在这个窗内找
FACE_LOOKBACK_DAYS = 10

PRERANK_TASK_ID = "court_prerank"
PRERANK_SOURCE = "mechanical"

_SQL_UPSERT = """
INSERT INTO stock_main_driver_daily (
    trade_date, code, has_driver, source, driver_code, driver_name, driver_kind,
    rho, beta, n_days, window_td, runner_up, inputs_presence, computed_at
) VALUES (
    %(trade_date)s, %(code)s, %(has_driver)s, %(source)s, %(driver_code)s, %(driver_name)s, %(driver_kind)s,
    %(rho)s, %(beta)s, %(n_days)s, %(window_td)s, %(runner_up)s, %(inputs_presence)s, now()
)
ON CONFLICT (trade_date, code) DO UPDATE SET
    has_driver = EXCLUDED.has_driver,
    source = EXCLUDED.source,
    driver_code = EXCLUDED.driver_code,
    driver_name = EXCLUDED.driver_name,
    driver_kind = EXCLUDED.driver_kind,
    rho = EXCLUDED.rho,
    beta = EXCLUDED.beta,
    n_days = EXCLUDED.n_days,
    window_td = EXCLUDED.window_td,
    runner_up = EXCLUDED.runner_up,
    inputs_presence = EXCLUDED.inputs_presence,
    computed_at = now()
"""
_SQL_LAST_TRADING_DAY = """
SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s
"""
#: 回补用:某交易日里 `computed_at` 早于某时刻的那批行的码(上游补齐之前算的 · 2026-11-16 · 11-13 板块只有 12 行时算的那 259 行)
_SQL_STALE_CODES = "SELECT code FROM stock_main_driver_daily WHERE trade_date = %(d)s AND computed_at < %(ts)s ORDER BY code"
_SQL_QUOTE_ROWS = "SELECT count(*) AS n FROM daily_quotes WHERE trade_date = %(d)s"
_SQL_BOARD_ROWS = "SELECT count(*) AS n FROM ths_concept_daily WHERE trade_date = %(d)s"
_SQL_HOLDINGS = "SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL"
_SQL_LIMIT_POOL = (
    "SELECT code FROM limit_list_daily WHERE trade_date = %(d)s AND limit_status = 'U'"
)
#: 🔴 全盘复盘 12-03 · B2 ①:全市场跨日强势票(非 ST · 上市 ≥20 个交易日 · 20 日相对中证1000 前 10% ∨ 20 / 60 日新高 ∨ 5 日涨幅前 10%)
#:   读当晚 `stock_cross_day_daily`(跨日读数夜作业须先跑完 · 调度依赖见回执 ⑦)
CROSS_DAY_TOP_SHARE = 0.10
_SQL_CROSS_DAY_STRONG = """
WITH x AS (
  SELECT DISTINCT ON (c.code) c.code, c.rs20_bench, c.ret5_pct, c.new_high20, c.new_high60
    FROM stock_cross_day_daily c
   WHERE c.trade_date = %(d)s AND c.ret20_pct IS NOT NULL
   ORDER BY c.code, c.computed_at DESC, c.id DESC
), r AS (
  SELECT x.*, percent_rank() OVER (ORDER BY rs20_bench DESC NULLS LAST) AS pr_rs20,
         percent_rank() OVER (ORDER BY ret5_pct DESC NULLS LAST) AS pr_r5
    FROM x
)
SELECT r.code FROM r JOIN stocks s ON s.code = r.code
 WHERE COALESCE(s.name, '') NOT LIKE '%%ST%%'
   AND (r.pr_rs20 < %(top)s OR r.pr_r5 < %(top)s OR r.new_high20 OR r.new_high60)
 ORDER BY r.code
"""
_SQL_FACE_DAY = """
SELECT max(split_part(idempotency_key, ':', 2)) AS cd
FROM decisions
WHERE task_id = %(task)s AND source = %(src)s AND voided_at IS NULL
  AND decision_date >= %(d)s::date - %(back)s::int
"""
_SQL_FACE_CODES = """
SELECT DISTINCT stock_code AS code
FROM decisions
WHERE task_id = %(task)s AND source = %(src)s AND voided_at IS NULL
  AND decision_date >= %(d)s::date - %(back)s::int
  AND idempotency_key LIKE %(prefix)s
"""
#: 作战计划一层 = 最近一版的持仓剧本(🪦 W5j · 2026-11-23:清单 `items` 那一路删)
_SQL_PLAN_CODES = """
WITH p AS (
    SELECT holdings_scripts FROM battle_plan_daily
    WHERE court_day <= %(d)s ORDER BY court_day DESC, version DESC LIMIT 1
)
SELECT DISTINCT x->>'code' AS code
FROM p, LATERAL (
    SELECT jsonb_array_elements(COALESCE(p.holdings_scripts, '[]'::jsonb)) AS x
) j
WHERE x->>'code' IS NOT NULL
"""


def _codes(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[str]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params or {})
        return [str(r["code"]) for r in cur.fetchall() if r.get("code")]


def _scalar(conn: Any, sql: str, params: dict[str, Any]) -> Any:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        return next(iter(row.values())) if row else None


def _layer(conn: Any, name: str, fn: Any, notes: dict[str, Any]) -> list[str]:
    """一层宇宙:savepoint 包住,失败只降级该层并留痕(psycopg 事务内一错全错 ⇒ 必须 savepoint)."""
    try:
        with conn.transaction():
            out = [str(c) for c in fn() if c]
        notes[name] = len(out)
        return out
    except Exception as e:  # noqa: BLE001 · 一层缺了只是少算一批票,不阻断其余层
        notes[name] = f"失败 {type(e).__name__}: {str(e)[:120]}"
        logger.warning(f"main_driver · 宇宙层 {name} 读取失败 · {type(e).__name__}: {e!s:.120}")
        return []


def select_main_driver_universe(
    conn: Any, trade_date: date_type, *, asof: date_type | None = None
) -> tuple[list[str], dict[str, Any]]:
    """五层并集(去重保序:持仓 → persona → 候选面 → 作战计划 → 涨停池)· 返 (码表, 各层计数 / 失败原因)."""
    notes: dict[str, Any] = {}
    asof_d = asof or trade_date

    def _persona() -> list[str]:
        from src.fetch.chip_persona import select_persona_universe

        # select_persona_universe 要 dict_row 连接(它用 conn.execute(...) + r["code"])
        return [str(r["code"]) for r in select_persona_universe(conn)]

    def _face() -> list[str]:
        params = {
            "task": PRERANK_TASK_ID,
            "src": PRERANK_SOURCE,
            "d": asof_d,
            "back": FACE_LOOKBACK_DAYS,
        }
        cd = _scalar(conn, _SQL_FACE_DAY, params)
        if not cd:
            return []
        notes["face_court_day"] = cd
        return _codes(conn, _SQL_FACE_CODES, {**params, "prefix": f"{PRERANK_TASK_ID}:{cd}:%"})

    layers = [
        _layer(conn, "holdings", lambda: _codes(conn, _SQL_HOLDINGS), notes),
        _layer(conn, "persona", _persona, notes),
        _layer(conn, "court_face", _face, notes),
        _layer(conn, "battle_plan", lambda: _codes(conn, _SQL_PLAN_CODES, {"d": asof_d}), notes),
        _layer(conn, "limit_pool", lambda: _codes(conn, _SQL_LIMIT_POOL, {"d": trade_date}), notes),
        _layer(
            conn,
            "cross_day_strong",
            lambda: _codes(
                conn, _SQL_CROSS_DAY_STRONG, {"d": trade_date, "top": CROSS_DAY_TOP_SHARE}
            ),
            notes,
        ),
    ]
    others = {c for layer in layers[:-1] for c in layer}
    notes["_cross_day_codes"] = [c for c in layers[-1] if c not in others]  # 只因跨日强势才进来的
    seen: dict[str, None] = {}
    for layer in layers:
        for c in layer:
            seen.setdefault(c, None)
    notes["universe"] = len(seen)
    return list(seen), notes


def _row_params(res: MainDriverResult) -> dict[str, Any]:
    row = res.to_row()
    row["runner_up"] = Jsonb(row["runner_up"])
    row["inputs_presence"] = Jsonb(row["inputs_presence"])
    return row


def upsert_main_drivers(conn: Any, results: Sequence[MainDriverResult]) -> dict[str, Any]:
    """按主键 UPSERT(一批一个 savepoint;一批失败退到逐行 savepoint · 坏行计数)."""
    written = 0
    bad: list[str] = []
    for i in range(0, len(results), UPSERT_BATCH):
        batch = list(results[i : i + UPSERT_BATCH])
        try:
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany(_SQL_UPSERT, [_row_params(r) for r in batch])
            written += len(batch)
            continue
        except Exception as e:  # noqa: BLE001 · 批失败 ⇒ 逐行找坏行,不毁整批
            logger.warning(f"main_driver · 批写失败退逐行 · {type(e).__name__}: {e!s:.120}")
        for r in batch:
            try:
                with conn.transaction(), conn.cursor() as cur:
                    cur.execute(_SQL_UPSERT, _row_params(r))
                written += 1
            except Exception as e:  # noqa: BLE001
                bad.append(f"{r.code}: {type(e).__name__}: {str(e)[:80]}")
    return {"written": written, "bad": bad}


def mark_cover_reasons(
    conn: Any, td: date_type, universe: Sequence[str], strong: set[str]
) -> dict[str, int]:
    """覆盖面的来历落 `cover_reason`(B2 ① · 迁移 0355):只因跨日强势才进来的 ⇒ cross_day_strong · 其余 ⇒ candidate(保存点 · 失败只记)."""
    only_strong = sorted(strong)
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "UPDATE stock_main_driver_daily SET cover_reason = CASE WHEN code = ANY(%(s)s) "
                "THEN 'cross_day_strong' ELSE 'candidate' END WHERE trade_date = %(d)s AND code = ANY(%(u)s)",
                {"s": only_strong, "d": td, "u": list(universe)},
            )
    except Exception as e:  # noqa: BLE001 · 来历列写不上不影响主驱动本体
        logger.warning(f"main_driver · cover_reason 写不上 · {type(e).__name__}: {e!s:.100}")
        return {}
    return {"cross_day_strong": len(only_strong), "universe": len(universe)}


def resolve_trade_date(conn: Any, asof: date_type) -> date_type | None:
    """截至 asof 最近的交易日(`trade_calendar`)."""
    d = _scalar(conn, _SQL_LAST_TRADING_DAY, {"d": asof})
    return d if isinstance(d, date_type) else None


def run_main_driver_job(
    trade_date: date_type | None = None,
    *,
    asof: date_type | None = None,
    codes: Sequence[str] | None = None,
    stale_before: datetime | None = None,
    dry_run: bool = False,
    conn: Any = None,
) -> dict[str, Any]:
    """选宇宙 → 算 → 写(`dry_run` 只算不写)· `codes` 给定 ⇒ 只算这些(回放 / 回补用).

    `stale_before` 给定(且没给 `codes`)⇒ 宇宙 = 该交易日里 `computed_at` 早于这个时刻的已有行的码(上游补齐前算的那批 · 只重算它们,
    不动别的行也不扩宇宙);用于「上游当时只有 12 行板块就照算照写了」之后按补齐后的数据重算。

    `conn` 给定 ⇒ 用它(调用方管事务 · 测试 / 回补);否则自取 `db_session()`,`dry_run` 时整个事务库层只读
    (`SET TRANSACTION READ ONLY` · 手跑回放对生产也写不进一行,不靠代码自觉)。
    """
    if conn is not None:
        return _run(
            conn, trade_date, asof=asof, codes=codes, stale_before=stale_before, dry_run=dry_run
        )
    with db_session() as c:
        if dry_run:
            c.execute("SET TRANSACTION READ ONLY")
        return _run(
            c, trade_date, asof=asof, codes=codes, stale_before=stale_before, dry_run=dry_run
        )


def _run(
    conn: Any,
    trade_date: date_type | None,
    *,
    asof: date_type | None,
    codes: Sequence[str] | None,
    dry_run: bool,
    stale_before: datetime | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    asof_d = asof or trade_date or today_cn()
    td = trade_date or resolve_trade_date(conn, asof_d)
    if td is None:
        return {"status": "error", "error": f"trade_calendar 截至 {asof_d} 无交易日(日历未灌)"}
    rec: dict[str, Any] = {"trade_date": td.isoformat(), "window_td": MAIN_DRIVER_WINDOW_TD}
    if codes is None and stale_before is not None:
        universe = _codes(conn, _SQL_STALE_CODES, {"d": td, "ts": stale_before})
        rec["stale_before"] = stale_before.isoformat()
    elif codes is None:
        universe, notes = select_main_driver_universe(conn, td, asof=asof_d)
        rec["universe_layers"] = notes
    else:
        universe = list(dict.fromkeys(str(c) for c in codes if c))
    quote_rows = int(_scalar(conn, _SQL_QUOTE_ROWS, {"d": td}) or 0)
    board_rows = int(_scalar(conn, _SQL_BOARD_ROWS, {"d": td}) or 0)
    rec.update({"quote_rows": quote_rows, "board_rows": board_rows, "codes": len(universe)})
    results = compute_main_drivers(conn, td, universe)
    rec["has_driver"] = sum(1 for r in results if r.has_driver)
    rec["by_source"] = {
        s: sum(1 for r in results if r.source == s) for s in ("limit_reason", "corr", "none")
    }
    if dry_run:
        rec["status"] = "dry_run"
        rec["sample"] = [
            {k: v for k, v in r.to_row().items() if k not in ("inputs_presence",)}
            for r in results[:5]
        ]
    else:
        w = upsert_main_drivers(conn, results)
        rec.update({"written": w["written"], "bad_rows": len(w["bad"])})
        rec["cover"] = mark_cover_reasons(
            conn,
            td,
            universe,
            set((rec.get("universe_layers") or {}).pop("_cross_day_codes", []) or []),
        )
        if w["bad"]:
            rec["bad_sample"] = w["bad"][:5]
        rec["status"] = "ok"
    problems: list[str] = []
    if quote_rows < T_DAY_MIN_QUOTE_ROWS:
        problems.append(f"daily_quotes {td} 只有 {quote_rows} 行(< {T_DAY_MIN_QUOTE_ROWS})")
    if board_rows < BOARD_DAY_MIN_ROWS:
        problems.append(f"ths_concept_daily {td} 只有 {board_rows} 行(< {BOARD_DAY_MIN_ROWS})")
    if rec.get("bad_rows"):
        problems.append(f"{rec['bad_rows']} 行写入失败")
    if universe and not results:
        problems.append("宇宙非空而一行没算出")
    if problems:
        done = "已照算(dry-run 未写)" if dry_run else "已照算照写"
        rec["error"] = (
            "上游 / 写入不齐 · "
            + " · ".join(problems)
            + f" · {done},下一个开庭夜 21:15 那班重算覆盖(周五夜不开庭 ⇒ 周日 21:15)"
        )
    rec["took_s"] = round(time.monotonic() - t0, 2)
    logger.info(f"main_driver · {json.dumps(rec, ensure_ascii=False, default=str)[:400]}")
    return rec


@scheduled_job(
    trigger="cron",
    operation="main_driver_daily",  # 字面量:job_registration_drift 静态扫 operation= 字面
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=20,
    minute=5,
)
def job_main_driver_daily() -> dict[str, Any]:
    """20:05 交易日 · 主驱动板块(主线表 final 20:02 之后 · 证据包 20:08 之前)."""
    try:
        return run_main_driver_job(today_cn())
    except Exception as e:  # noqa: BLE001 · 硬崩转软失败告警,不拖垮调度器
        logger.exception("main_driver · 20:05 失败")
        return {"status": "error", "error": f"{type(e).__name__}: {str(e)[:180]}"}


@scheduled_job(
    trigger="cron",
    operation="main_driver_daily_late",
    trading_day_only=False,  # 周日夜也开庭 · 由 is_council_night 判
    hour=21,
    minute=15,
)
def job_main_driver_daily_late() -> dict[str, Any]:
    """21:15 开庭夜 · 整宇宙重算 ∪ 今夜预裁(20:10 / 21:10)新码 · trade_date = 截至庭日最近交易日."""
    d = court_day()
    if not is_council_night(d):
        return {"status": "skip", "why": f"非开庭夜(庭日 {d} · DEC-240)"}
    try:
        return run_main_driver_job(None, asof=d)
    except Exception as e:  # noqa: BLE001
        logger.exception("main_driver · 21:15 失败")
        return {"status": "error", "error": f"{type(e).__name__}: {str(e)[:180]}"}


# ═══════════════ 运维日报一行(给总控接进 18:20 `ops_digest` · 本模块不碰 ops_digest) ═══════════════

_SQL_DIGEST_LATEST = (
    "SELECT max(trade_date) AS d FROM stock_main_driver_daily WHERE trade_date <= %(d)s"
)
_SQL_DIGEST_STATS = """
SELECT count(*) AS n,
       count(*) FILTER (WHERE has_driver) AS has,
       count(*) FILTER (WHERE source = 'limit_reason') AS lr,
       count(*) FILTER (WHERE (inputs_presence->>'candidates_scored')::int = 0) AS no_scored,
       max(computed_at) AS computed_at
FROM stock_main_driver_daily WHERE trade_date = %(d)s
"""
_SQL_PREV_TRADING_DAY = """
SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date < %(d)s
"""


def read_main_driver_digest(conn: Any, day: date_type) -> dict[str, Any]:
    """18:20 运维日报读数:最近一班哪天 · 写了几行 · 有驱动 / 涨停原因定 / 无可算候选 · 该有的上一交易日那班在不在.

    `day` = 日报日;18:20 在当日 20:05 之前 ⇒ 应有的最近一班 = 上一个交易日(`expected`)。表未建 ⇒ `table_missing`。
    """
    out: dict[str, Any] = {"table_missing": False}
    if not _scalar(conn, "SELECT to_regclass('public.stock_main_driver_daily') AS t", {}):
        return {**out, "table_missing": True}
    out["expected"] = _scalar(conn, _SQL_PREV_TRADING_DAY, {"d": day})
    latest = _scalar(conn, _SQL_DIGEST_LATEST, {"d": day})
    out["latest"] = latest
    if latest is None:
        return out
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_DIGEST_STATS, {"d": latest})
        out.update(dict(cur.fetchone() or {}))
    return out


def main_driver_digest_lines(x: Mapping[str, Any] | None) -> list[str]:
    """【主驱动板块 · 20:05】一行(读失败 / 表未建 / 该有的班没来都如实说,不印成「全正常」)."""
    head = "──────────\n【主驱动板块 · 20:05】"
    if x is None:
        return [head + "⚠️ 读取失败 —— 不等于「这班跑了」"]
    if x.get("table_missing"):
        return [head + "⚠️ 表 `stock_main_driver_daily` 未建(迁移 0308 未跑)—— 读口在现算兜底"]
    latest, exp = x.get("latest"), x.get("expected")
    if latest is None:
        return [head + "⚠️ 表里一行都没有(job 从没写成过)"]
    n = int(x.get("n") or 0)
    has = int(x.get("has") or 0)
    share = f"{has * 100 / n:.0f}%" if n else "—"
    late = f" · ⚠️ 应有 {exp} 那班没来" if exp and latest < exp else ""
    return [
        head
        + f"最近一班 {latest} · {n} 只 · 有驱动 {has}({share})"
        + f" · 涨停原因定 {int(x.get('lr') or 0)} · 无可算候选 {int(x.get('no_scored') or 0)}{late}"
    ]


def _cli() -> None:
    ap = argparse.ArgumentParser(description="主驱动板块 · 手跑 / 回放(--dry-run 只算不写)")
    ap.add_argument("--date", help="trade_date YYYY-MM-DD(缺省 = 截至今天最近交易日)")
    ap.add_argument("--codes", help="逗号分隔只算这些(缺省 = 五层宇宙)")
    ap.add_argument(
        "--stale-before",
        help="只重算该日 computed_at 早于此刻的已有行(带时区的 ISO 时刻 · 例 2026-11-15T00:00:00+08:00)· 与 --codes 二选一",
    )
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    d = date_type.fromisoformat(a.date) if a.date else None
    codes = [c.strip() for c in a.codes.split(",")] if a.codes else None
    stale = datetime.fromisoformat(a.stale_before) if a.stale_before else None
    if stale is not None and stale.tzinfo is None:
        ap.error(
            "--stale-before 必须带时区(例 2026-11-15T00:00:00+08:00)· 无时区会按库会话时区猜 ⇒ 拒"
        )
    if stale is not None and d is None:
        ap.error("--stale-before 必须同时给 --date(回补的是哪一天)")
    rec = run_main_driver_job(d, codes=codes, stale_before=stale, dry_run=a.dry_run)
    print(json.dumps(rec, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    _cli()


__all__ = [
    "OPERATION",
    "OPERATION_LATE",
    "job_main_driver_daily",
    "job_main_driver_daily_late",
    "main_driver_digest_lines",
    "read_main_driver_digest",
    "resolve_trade_date",
    "run_main_driver_job",
    "select_main_driver_universe",
    "upsert_main_drivers",
]
