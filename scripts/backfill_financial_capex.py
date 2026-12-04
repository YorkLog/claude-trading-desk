"""financial_statements.capex 历史回填(台账 #1127 · 迁移 0337)· 只补资本开支一列 · 复用写方取数口径

## 它做什么(一件事)

迁移 0337 给 `financial_statements` 加了 `capex`(资本开支 · 万元 · 报告期年初至今累计)。定时写方
(`tushare_supplement` 的 yaml 条目 `financial_statements_cashflow` · 每晚最近 2 个报告期)从部署当晚起同批写它;
**本脚本只把库里已有的更早报告期补上**。

## 面(dry-run 与真写由同一个函数 `plan_period` 算 · 真写只写这一份)

- **待补面** = `financial_statements` 已有行里 `capex IS NULL` 的 (code, report_period)(只补,不造行,不碰别的列)。
- **源** = 写方同一份 yaml(`financial_statements_cashflow`):接口 `cashflow_vip` 按报告期全市场取 · offset 分页 / 页大小 ·
  `dedup_latest`(同期多次披露取 `f_ann_date` 最新)· 字段 `field_map.capex` · 换算 `unit_conversions.capex`(元 → 万元)
  全部从 yaml 读,不在这里抄第二份。
- **写入面** = 待补面 ∩ 源里 capex 非空的行。源缺 / 空 ⇒ 不写(保持 NULL · 不当 0)。

## 为什么按报告期取、不逐只取

`cashflow_vip(period=)` 一次返全市场一期(约 5,500 ~ 6,900 行 · 页大小 5000 ⇒ 每期 2 次请求);
库里 15 个报告期 ⇒ **约 30 次请求**跑完。逐只取(`cashflow(ts_code=)`)要 `count(DISTINCT code)` ≈ 1.28 万次请求
(现查 @2026-11-12 · 含新三板 / B 股等源本来就没有的码)。取数口径与定时写方完全同一条路。

## 失败面

按期提交:**一期一条 UPDATE 语句 = 一个事务**,一期内失败整期回滚(不留半截);单期失败不阻塞其余期(铁律 32)。
幂等:只写 `capex IS NULL` 的行;中断 / 失败后原命令重跑即可(待补面只剩没补上的)。

## 用法

    uv run python scripts/backfill_financial_capex.py --dry-run              # 取数 + 报「会补多少只 × 多少期 × 多少行」,不写库
    uv run python scripts/backfill_financial_capex.py                        # 写库(按期提交)
    uv run python scripts/backfill_financial_capex.py --periods 2025Q4 2026Q2 [--dry-run]   # 只跑这几期(默认 = 库里现有全部报告期)

退出码:0 完成 · 1 有期取数失败 / 源返回里没有该字段 / 写库失败 · 2 参数错。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.fetch import tushare_supplement as ts  # noqa: E402

logger = get_logger("fetch")

#: 写方 yaml 条目名(单一真相:取数 / 字段 / 换算都从这一条读)
YAML_ENTRY = "financial_statements_cashflow"
TARGET_COL = "capex"
_RP_RE = re.compile(r"^(\d{4})Q([1-4])$")
_Q_END = {"1": "0331", "2": "0630", "3": "0930", "4": "1231"}


def period_to_ymd(report_period: str) -> str:
    """'2026Q2' → '20260630'(`tushare_supplement._end_date_to_quarter` 的逆)."""
    m = _RP_RE.match(report_period or "")
    if not m:
        raise ValueError(f"报告期形如 2026Q2,得到 {report_period!r}")
    return f"{m.group(1)}{_Q_END[m.group(2)]}"


def _cfg() -> dict[str, Any]:
    cfg = (ts._load_config().get("tables") or {}).get(YAML_ENTRY) or {}
    if TARGET_COL not in (cfg.get("field_map") or {}):
        raise RuntimeError(
            f"yaml {YAML_ENTRY}.field_map 没有 {TARGET_COL}(写方没接 · 先部署台账 #1127)"
        )
    return cfg


def pending_surface(conn: Any, periods: list[str] | None = None) -> dict[str, set[str]]:
    """待补面 {report_period: {code}} = 已有行里 capex IS NULL 的(只补不造行)."""
    sql = "SELECT report_period, code FROM financial_statements WHERE capex IS NULL"
    params: list[Any] = []
    if periods:
        sql += " AND report_period = ANY(%s)"
        params.append(list(periods))
    out: dict[str, set[str]] = {}
    for r in conn.execute(sql, params).fetchall():
        rp, code = (r["report_period"], r["code"]) if isinstance(r, dict) else (r[0], r[1])
        out.setdefault(str(rp), set()).add(str(code))
    return out


def fetch_period_capex(
    api_fn: Any, cfg: dict[str, Any], report_period: str
) -> tuple[dict[str, float | None], bool]:
    """取一期 · 返 ({code: capex 万元 或 None}, 源返回里有没有该字段).

    取数 / 分页 / 去重 / 代码与报告期归一 / 换算 与定时写方 `supplement_table` 同一组 helper + 同一份 yaml。
    """
    src_field = str(cfg["field_map"][TARGET_COL])
    mult = float((cfg.get("unit_conversions") or {}).get(TARGET_COL, 1.0))
    records = ts._fetch_period_rows(
        api_fn,
        str(cfg.get("date_param", "period")),
        period_to_ymd(report_period),
        bool(cfg.get("paginate", False)),
        int(cfg.get("page_size", 10000)),
        cfg.get("call_params") or {},
    )
    if cfg.get("dedup_latest_keys") and records:
        records = ts._dedup_latest(records, cfg["dedup_latest_keys"], cfg.get("dedup_latest_order"))
    field_present = any(src_field in rec for rec in records)
    code_src = str(cfg.get("code_source_col", "ts_code"))
    date_src = str(cfg.get("date_source_col", "end_date"))
    out: dict[str, float | None] = {}
    for rec in records:
        if rec.get(code_src) is None or rec.get(date_src) is None:
            continue
        if ts._end_date_to_quarter(rec[date_src]) != report_period:
            continue
        raw = ts._coerce_value(rec.get(src_field), "numeric")
        try:
            val = None if raw is None else float(raw) * mult
        except (TypeError, ValueError):
            val = None
        out[ts._to_raw_code(str(rec[code_src]))] = val
    return out, field_present


def plan_period(
    pending_codes: set[str], fetched: dict[str, float | None]
) -> list[tuple[str, float]]:
    """写入面(纯函数)= 待补面 ∩ 源 capex 非空 · 按代码排序 —— dry-run 报的与真写写的是这同一份."""
    return sorted((c, v) for c in pending_codes if (v := fetched.get(c)) is not None)


def apply_period(conn: Any, report_period: str, rows: list[tuple[str, float]]) -> int:
    """一期一条 UPDATE(一个事务 · 失败整期回滚)· 只写 capex IS NULL 的已有行 · 返实写行数."""
    if not rows:
        return 0
    with conn.transaction():
        cur = conn.execute(
            "UPDATE financial_statements t SET capex = v.capex "
            "FROM unnest(%s::text[], %s::numeric[]) AS v(code, capex) "
            "WHERE t.code = v.code AND t.report_period = %s AND t.capex IS NULL",
            ([c for c, _ in rows], [v for _, v in rows], report_period),
        )
        return int(cur.rowcount or 0)


def run(periods: list[str] | None = None, *, dry_run: bool, pro: Any = None) -> dict[str, Any]:
    """回填主体 · 返汇总(`planned` = 写入面 [(期, 码)] · dry-run 与真写同一份)."""
    cfg = _cfg()
    calls = {"n": 0}
    base_fn = getattr(pro if pro is not None else ts._ensure_pro(), str(cfg["tushare_api"]))

    def api_fn(**kw: Any) -> Any:
        calls["n"] += 1
        return base_fn(**kw)

    with db_session() as conn:
        surface = pending_surface(conn, periods)
    per_period: list[dict[str, Any]] = []
    planned: list[tuple[str, str]] = []
    rc = 0
    for rp in sorted(surface):
        pending = surface[rp]
        row: dict[str, Any] = {"period": rp, "pending": len(pending)}
        try:
            fetched, field_present = fetch_period_capex(api_fn, cfg, rp)
        except Exception as e:  # noqa: BLE001 · 单期失败不阻塞其余期(铁律 32)
            row.update(status="fetch_fail", reason=f"{type(e).__name__}: {e!s:.150}")
            per_period.append(row)
            rc = 1
            continue
        if fetched and not field_present:
            row.update(
                status="field_missing",
                reason=f"源返回里没有 {cfg['field_map'][TARGET_COL]} 列 ⇒ 不写",
            )
            per_period.append(row)
            rc = 1
            continue
        rows = plan_period(pending, fetched)
        row.update(
            source_rows=len(fetched),
            source_nonnull=sum(v is not None for v in fetched.values()),
            planned=len(rows),
        )
        if dry_run:
            row["status"] = "dry_run"
        else:
            try:
                with db_session() as conn:
                    row["written"] = apply_period(conn, rp, rows)
                row["status"] = "ok"
            except Exception as e:  # noqa: BLE001 · 整期回滚 · 不阻塞其余期
                row.update(status="write_fail", written=0, reason=f"{type(e).__name__}: {e!s:.150}")
                per_period.append(row)
                rc = 1
                continue
        planned.extend((rp, c) for c, _ in rows)
        per_period.append(row)
        logger.info(f"capex 回填 · {row}")
    return {
        "dry_run": dry_run,
        "requests": calls["n"],
        "periods_pending": len(surface),
        "rows_pending": sum(len(v) for v in surface.values()),
        "planned_codes": len({c for _, c in planned}),
        "planned_periods": len({p for p, _ in planned}),
        "planned_rows": len(planned),
        "written_rows": sum(int(r.get("written") or 0) for r in per_period),
        "per_period": per_period,
        "planned": planned,
        "rc": rc,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="financial_statements.capex 历史回填(台账 #1127 · 只补 capex)"
    )
    ap.add_argument("--dry-run", action="store_true", help="取数 + 报写入面,不写库")
    ap.add_argument(
        "--periods", nargs="+", help="只跑这几期(形如 2026Q2 · 默认 = 库里现有全部报告期)"
    )
    args = ap.parse_args(argv)
    if args.periods:
        try:
            for p in args.periods:
                period_to_ymd(p)
        except ValueError as e:
            print(f"参数错:{e}")
            return 2
    out = run(args.periods, dry_run=bool(args.dry_run))
    verb = "会补" if args.dry_run else "已补"
    print(
        f"{verb} {out['planned_codes']} 只 × {out['planned_periods']} 期 = {out['planned_rows']} 行"
        f"(待补面 {out['rows_pending']} 行 / {out['periods_pending']} 期 · 请求 {out['requests']} 次"
        + ("" if args.dry_run else f" · 实写 {out['written_rows']} 行")
        + ")"
    )
    print(
        json.dumps(
            {k: v for k, v in out.items() if k != "planned"}, ensure_ascii=False, default=str
        )
    )
    return int(out["rc"])


if __name__ == "__main__":
    raise SystemExit(main())
