"""期望集合基线采集器(v6 切换 · RM2 治法第一步 · 组E 2026-08-27)

⚠️ DEC(v6 切换)· 00-PLAN §1:E 组开工第一件事,**周五删任务前必须采完,晚了永远补不回**。

做什么:
    对 PG public schema 全部业务表,按「行类」统计基线窗(缺省 = 今天之前最近 10 个完整交易日 ·
    10-13 F7 起;原 v6 切换时是旧链最后 7 个完整日)的逐日新增行数,落盘
    `config/expected_set_baseline.json`,作为切换后首三晚 0-LLM 期望集合
    对账 job 的基线输入(判据:基线里交易日恒有的行类,切换后交易日归零即报)。

行类(row class)定义:
    表 + 可选分类键值。分类键只给少量核心产出表配(CLASS_COLS),防基数爆炸;
    其余表按表级统计。有分类键的表同时产一行 `__ALL__` 合计,方便对账 job 直读。

时间轴口径(写死,对账 job 必须用同一套 —— 两边一致则系统性偏差抵消):
    - 会话 `SET TIME ZONE 'Asia/Shanghai'`,分桶一律 `(col)::date`(北京日)。
    - 时间列优先序:写入时间(created_at 族)优先于业务日期(trade_date 族)。
      理由:对账问的是「管线今天活着吗」——回填任务往历史 trade_date 写行,
      按业务日期分桶会把「今天在产出」记到过去,漏报断供;按写入时间不会。
      没有写入时间列的表才退到业务日期(EOD 数据表多属此类,它们本就按业务日产)。

自检(铁律 38⑤ 能变红):
    四张核心产出表在窗内必须非全零、窗内交易日必须 ≥3,否则 exit 2 且**不写文件**
    ——防止窗口判错/时间列判错时静默产出一份空基线覆盖真基线。

纯读 · 幂等可重跑(重跑 = 覆盖,collected_at 更新)。
用法:uv run python scripts/collect_expected_set_baseline.py [--last-td 10 | --start YYYY-MM-DD --end YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from psycopg import sql

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.db.pool import db_session  # noqa: E402
from src.fetch.night_chain_status import (  # noqa: E402 · 读方只认带链标记的基线 · 判据同一份
    BASELINE_CHAIN,
    EXPECTED_SET_MIN_BASELINE_TD,
    EXPECTED_SET_MIN_PRESENCE,
    expected_row_classes,
    row_class_key,
)

OUT_PATH = Path(__file__).resolve().parent.parent / "config" / "expected_set_baseline.json"

# 排除:内部机制表 / 显式备份表(不参与产出对账)
EXCLUDE_TABLES = {"alembic_version", "apscheduler_jobs"}
EXCLUDE_SUBSTR = ("_bak_",)

# 时间轴列优先序(第一个存在于该表的列胜出;写入时间族在前,业务日期族兜底)
TIME_COL_PRIORITY = [
    "created_at",
    "detected_at",
    "armed_at",
    "recorded_at",
    "archived_at",
    "inserted_at",
    "decision_date",
    "trade_date",
    "as_of",
    "snapshot_date",
    "date",
    "cal_date",
    "week_start",
    "report_date",
    "ann_date",
    "updated_at",
]

# 分类键(仅核心产出表 · 一表一列 · 防基数爆炸)
CLASS_COLS: dict[str, str] = {
    "intraday_analysis": "task_id",
    "decisions": "task_id",
    "alert_history": "template",
    "trigger_ledger": "armed_by",
    "dossier_queue": "reason",
    "coverage_dossier": "dossier_type",
    "trade_plans": "origin",
    # 🔴 DEC-203(2026-08-29):`track` 已停写(0178 DROP)—— 分类键换 `t_max_state`
    #    (bounded/unbounded/none/unknown)。它是**跨纪元可比**的:轨会随哲学层变更消失,
    #    而「几何撑不撑得起窗口」这个四态是由 RR 与已拍板线反解出来的,换代不改语义。
    "shortlist_daily": "t_max_state",
    "event_inbox": "event_type",
}

# 空基线自检:这四张核心产出表窗内必须非全零(否则采集器自身有错,拒绝落盘)
CORE_TABLES_MUST_BE_NONZERO = [
    "intraday_analysis",
    "decisions",
    "alert_history",
    "evidence_pack_daily",
]

STATEMENT_TIMEOUT_MS = 60_000


def _discover_tables(conn: Any) -> list[str]:
    rows = conn.execute(
        """
        SELECT c.relname FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
        ORDER BY c.relname
        """
    ).fetchall()
    out = []
    for r in rows:
        t = r["relname"]
        if t in EXCLUDE_TABLES or any(s in t for s in EXCLUDE_SUBSTR):
            continue
        out.append(t)
    return out


def _columns_of(conn: Any, table: str) -> dict[str, str]:
    rows = conn.execute(
        """
        SELECT column_name, data_type FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        """,
        (table,),
    ).fetchall()
    return {r["column_name"]: r["data_type"] for r in rows}


_TIME_TYPES = {
    "timestamp with time zone",
    "timestamp without time zone",
    "date",
}


def _pick_time_col(cols: dict[str, str]) -> str | None:
    for cand in TIME_COL_PRIORITY:
        if cand in cols and cols[cand] in _TIME_TYPES:
            return cand
    return None


def _trading_days(conn: Any, start: date, end: date) -> list[str]:
    rows = conn.execute(
        "SELECT trade_date FROM trade_calendar WHERE trade_date BETWEEN %s AND %s ORDER BY trade_date",
        (start, end),
    ).fetchall()
    return [r["trade_date"].isoformat() for r in rows]


def bucket_col_for(table: str, time_col: str, cols: Any) -> str:
    """这张表按哪一列分日:对账那边登记了数据日 / 服务日列的表用那一列,其余用写入时间列(台账 #1298).

    夜链在庭日次日凌晨才写 ⇒ 按写入时间分日,周五庭日的行落在周六(不是交易日)、周一又没有行 ⇒ 出现率被压到
    「每天必有」线边上;采集与对账必须同一口径(`night_chain_status.DATA_DAY_ROW_CLASSES` / `SERVICE_DAY_ROW_CLASSES`)。
    """
    from src.fetch.night_chain_status import DATA_DAY_ROW_CLASSES, SERVICE_DAY_ROW_CLASSES

    reg = SERVICE_DAY_ROW_CLASSES.get(table) or DATA_DAY_ROW_CLASSES.get(table)
    return reg[0] if reg and reg[0] in cols else time_col


def _collect_table(
    conn: Any,
    table: str,
    time_col: str,
    class_col: str | None,
    start: date,
    end_excl: date,
    bucket_col: str | None = None,
) -> list[dict[str, Any]]:
    """一张表的行类统计。返回行类 dict 列表(有分类键时含 __ALL__ 合计行)。`bucket_col` = 分日用的列(缺省 = 写入时间列)。"""
    tbl = sql.Identifier(table)
    tcol = sql.Identifier(bucket_col or time_col)
    if class_col:
        q = sql.SQL(
            "SELECT ({t})::date AS d, ({c})::text AS cls, count(*) AS n FROM {tbl} "
            "WHERE {t} >= %s AND {t} < %s GROUP BY 1, 2"
        ).format(t=tcol, c=sql.Identifier(class_col), tbl=tbl)
    else:
        q = sql.SQL(
            "SELECT ({t})::date AS d, NULL::text AS cls, count(*) AS n FROM {tbl} "
            "WHERE {t} >= %s AND {t} < %s GROUP BY 1"
        ).format(t=tcol, tbl=tbl)
    rows = conn.execute(q, (start, end_excl)).fetchall()

    by_class: dict[str | None, dict[str, int]] = {}
    for r in rows:
        cls = r["cls"]
        d = r["d"].isoformat()
        by_class.setdefault(cls, {})[d] = int(r["n"])

    out: list[dict[str, Any]] = []
    if class_col:
        all_daily: dict[str, int] = {}
        for cls, daily in sorted(by_class.items(), key=lambda kv: str(kv[0])):
            for d, n in daily.items():
                all_daily[d] = all_daily.get(d, 0) + n
            out.append(_row_class(table, time_col, class_col, cls, daily))
        out.append(_row_class(table, time_col, class_col, "__ALL__", all_daily))
    else:
        daily = by_class.get(None, {})
        out.append(_row_class(table, time_col, None, None, daily))
    return out


def _row_class(
    table: str, time_col: str, class_col: str | None, class_val: str | None, daily: dict[str, int]
) -> dict[str, Any]:
    return {
        "table": table,
        "time_col": time_col,
        "class_col": class_col,
        "class_val": class_val,
        "daily": dict(sorted(daily.items())),
        "total": sum(daily.values()),
        "active_days": len(daily),
    }


def _collect_evidence_sections(conn: Any, start: date, end_excl: date) -> list[dict[str, Any]]:
    """证据包 section manifest 级基线(INTERFACES §6.5 条款3 · 主持 08-27 增派)。

    粒度 = 顶层段.子键(如 seg2_capital.accumulation_90d = DEC 近月功能行)。
    双口径:present = 键存在的包数(键消失 ⇒ 渲染器结构回归);
           nonnull = 值非 JSON null 的包数(归零 ⇒ 供血断)。
    对账判据(job 侧):基线 present 率高的子键,切换后 present 归零 = urgent,
    nonnull 归零 = 报(缺维供血)。
    """
    rows = conn.execute(
        """
        SELECT (e.created_at)::date AS d,
               seg.key || '.' || sub.key AS section,
               count(*) AS present,
               count(*) FILTER (WHERE jsonb_typeof(seg.value -> sub.key) <> 'null') AS nonnull
        FROM evidence_pack_daily e,
             LATERAL jsonb_each(e.pack) AS seg(key, value),
             LATERAL jsonb_object_keys(seg.value) AS sub(key)
        WHERE e.created_at >= %s AND e.created_at < %s
          AND jsonb_typeof(e.pack) = 'object'
          AND jsonb_typeof(seg.value) = 'object'
        GROUP BY 1, 2
        """,
        (start, end_excl),
    ).fetchall()
    by_sec: dict[str, dict[str, dict[str, int]]] = {}
    for r in rows:
        d = r["d"].isoformat()
        sec = by_sec.setdefault(r["section"], {"present": {}, "nonnull": {}})
        sec["present"][d] = int(r["present"])
        sec["nonnull"][d] = int(r["nonnull"])
    out = []
    for section, data in sorted(by_sec.items()):
        out.append(
            {
                "section": section,
                "present_daily": dict(sorted(data["present"].items())),
                "nonnull_daily": dict(sorted(data["nonnull"].items())),
                "present_total": sum(data["present"].values()),
                "nonnull_total": sum(data["nonnull"].values()),
            }
        )
    return out


def _default_window(conn: Any, n_td: int) -> tuple[date, date]:
    """默认窗 = 今天之前最近 n_td 个完整交易日(今天还没写完,不进窗)."""
    rows = conn.execute(
        "SELECT trade_date FROM trade_calendar WHERE trade_date < CURRENT_DATE "
        "ORDER BY trade_date DESC LIMIT %s",
        (n_td,),
    ).fetchall()
    days = sorted(r["trade_date"] for r in rows)
    return days[0], days[-1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None, help="缺省 = 今天之前最近 N 个完整交易日的首日")
    ap.add_argument("--end", default=None, help="含端 · 缺省 = 上一个交易日")
    ap.add_argument(
        "--last-td",
        type=int,
        default=EXPECTED_SET_MIN_BASELINE_TD,
        help=f"缺省窗的交易日数(≥ {EXPECTED_SET_MIN_BASELINE_TD} · 读方少于它不对账)",
    )
    ap.add_argument("--out", default=str(OUT_PATH))
    args = ap.parse_args()

    with db_session() as conn:
        conn.execute("SET TIME ZONE 'Asia/Shanghai'")
        conn.execute(
            sql.SQL("SET statement_timeout = {}").format(sql.Literal(STATEMENT_TIMEOUT_MS))
        )
        if args.start and args.end:
            start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
        else:
            start, end = _default_window(conn, args.last_td)
        args.start, args.end = start.isoformat(), end.isoformat()
        end_excl = end + timedelta(days=1)

        trading = _trading_days(conn, start, end)
        tables = _discover_tables(conn)
        row_classes: list[dict[str, Any]] = []
        skipped: dict[str, str] = {}

        for t in tables:
            cols = _columns_of(conn, t)
            time_col = _pick_time_col(cols)
            if not time_col:
                skipped[t] = "no_time_axis"
                continue
            class_col = CLASS_COLS.get(t)
            if class_col and class_col not in cols:
                skipped[t] = f"class_col_missing:{class_col}"
                class_col = None
            try:
                row_classes.extend(
                    _collect_table(
                        conn,
                        t,
                        time_col,
                        class_col,
                        start,
                        end_excl,
                        bucket_col=bucket_col_for(t, time_col, cols),
                    )
                )
            except Exception as exc:  # noqa: BLE001 - 单表失败不阻塞整体,如实登记
                conn.rollback()
                skipped[t] = f"query_error:{type(exc).__name__}:{exc}"[:300]

        evidence_sections = _collect_evidence_sections(conn, start, end_excl)

    # ---- 自检(能变红):空基线拒绝落盘 ----
    problems: list[str] = []
    if len(trading) < EXPECTED_SET_MIN_BASELINE_TD:
        problems.append(
            f"窗内交易日仅 {len(trading)} 天(< {EXPECTED_SET_MIN_BASELINE_TD})——读方不对账这么短的基线"
            "(出现率判不出谁每天必有)· 放宽 --start 或用缺省窗"
        )
    for core in CORE_TABLES_MUST_BE_NONZERO:
        tot = sum(rc["total"] for rc in row_classes if rc["table"] == core)
        if tot == 0:
            problems.append(f"核心产出表 {core} 窗内行数为 0 ——时间列判错或窗口错,基线不可信")
    if len(evidence_sections) < 20:
        problems.append(
            f"证据包 section manifest 仅 {len(evidence_sections)} 条(<20)——JSONB 遍历有错,基线不可信"
        )
    if problems:
        print("[FAIL] 基线自检不过,拒绝落盘:")
        for p in problems:
            print("  -", p)
        return 2

    nonzero = [rc for rc in row_classes if rc["total"] > 0]
    zero_in_window = sorted(
        {
            rc["table"]
            for rc in row_classes
            if rc["total"] == 0 and rc["class_val"] in (None, "__ALL__")
        }
    )
    baseline = {
        "schema_ver": 2,
        "chain": BASELINE_CHAIN,  # DEC-218 D4:night_chain_status 只对带此标记的基线对账(旧链快照不带)
        "collected_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "window": {"start": args.start, "end": args.end},
        "trading_days_in_window": trading,
        "bucket_rule": "SET TIME ZONE 'Asia/Shanghai'; (time_col)::date — 对账 job 必须用同一套",
        "note": "近窗交易日逐日产出集合 · 08:50 夜链状态卡期望集合对账基线(出现率判据见 night_chain_status)· 纯 PG 面(文件/卡外产物走 handoff_registry)",
        "row_classes": nonzero,
        "evidence_pack_sections": evidence_sections,
        "zero_in_window": zero_in_window,
        "skipped": dict(sorted(skipped.items())),
    }

    out_path = Path(args.out)
    # 🔴 手改留痕**随重采带过去**(2026-09-11 · `#378` 重采时 `test_removal_reason_is_recorded` 当场红):
    #   旧基线里的 `baseline_edits`(如 09-03 删 ifind_etf_fund_daily 那条 · PLAN 1.12 / DEC-210)是
    #   「为什么某一行不在」的账;重采是机器采样,那一行本来就不会再出现,但**账不能跟着消失** ——
    #   下一次有人问「这行是被删的还是本来就没有」,答案只在这里。每条补 `carried_at` 标它是带过来的。
    try:
        _prev = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        _prev = {}
    _edits = [dict(e) for e in (_prev.get("baseline_edits") or []) if isinstance(e, dict)]
    for e in _edits:
        e.setdefault("carried_at", baseline.get("collected_at"))
    if _edits:
        baseline["baseline_edits"] = _edits
    out_path.write_text(json.dumps(baseline, ensure_ascii=False, indent=1), encoding="utf-8")

    n_tables = len({rc["table"] for rc in nonzero})
    print(f"[OK] 基线已落盘 {out_path}")
    print(f"  窗口 {args.start}~{args.end} · 交易日 {len(trading)} 天 {trading}")
    print(f"  非零行类 {len(nonzero)}(含 __ALL__ 合计行)· 覆盖表 {n_tables}")
    print(f"  证据包 section manifest {len(evidence_sections)} 条(段.子键级 · INTERFACES §6.5-3)")
    print(f"  窗内零产出表 {len(zero_in_window)} · 跳过 {len(skipped)}")
    for t, why in sorted(skipped.items()):
        if not why.startswith("no_time_axis"):
            print(f"    [skip] {t}: {why}")
    # 重采后逐项过一眼(F7 · 10-13):哪些算「每天必有」里有缺写日(真断供 or 事件型 → 进 NOT_DAILY_ROW_CLASSES 写理由)
    targets, not_daily = expected_row_classes(baseline)
    print(
        f"  对账面 {len(targets)} 行类(出现率 ≥{EXPECTED_SET_MIN_PRESENCE:.0%})· 事件型跳过 {len(not_daily)}"
    )
    for rc in targets:
        miss = [d[5:] for d in trading if (rc["daily"].get(d) or 0) <= 0]
        if miss:
            print(f"    [有缺写日 · 核真断供还是事件型] {row_class_key(rc)} 缺 {miss}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
