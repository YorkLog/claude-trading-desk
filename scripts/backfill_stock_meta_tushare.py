"""两类存量元数据回写(DEC-321 · 2026-10-31 · W3 项 8 · 零 iFinD · 默认 dry-run)

## ① 已退市股的 `stocks.delist_date`(审计 T2:22 只为空)

来源 tushare `stock_basic(list_status='D')` 的 `delist_date`;只补**库里为空**的行,不覆盖已有值。
回答什么:幸存者偏差剔除(退市日之后不该再出现在任何候选 / 回测宇宙)—— 审计 T6「幸存者未剔退市」的前置事实。
谁读:现在 **暂无读方**(`stocks.delist_date` 无代码引用 · 补齐只是事实落库;要接「宇宙剔退市」是另一个设计,由用户拍板后再接)。

## ② 2025Q1 财报公告日(审计 T2:5,207 / 5,271 行公告日落在 2026 年 · 平安银行 2026-04-25 实为 2025-04)

来源 tushare `fina_indicator_vip(period='20250331')` 的 `ann_date`(全市场一次 · 分页)。只改 `report_period='2025Q1'` ∧ 现公告日 ≥ 2026-01-01 的行
(2025Q1 的真实公告日不可能晚于 2025 年内 ⇒ 判据即「时点错位」本身)。
回答什么:point-in-time 估值 / 回测的「某日已披露哪期」——一年以前的历史分位与回测会用错期。
谁读:`valuation_local`(公告日 ≤ 该日取最新已披露期)· `tushare_eod_fill.latest_profit`(动态 PE)· 2025-04 ~ 2026-04 的时点分位;
**现行日更不受影响**(只影响一年以前的历史),不改任何阈值。

## 用法

    uv run python scripts/backfill_stock_meta_tushare.py --what delist            # dry-run:列要补的码与日期
    uv run python scripts/backfill_stock_meta_tushare.py --what ann2025q1         # dry-run:列要改的行数与样例
    uv run python scripts/backfill_stock_meta_tushare.py --what delist --apply
    uv run python scripts/backfill_stock_meta_tushare.py --what ann2025q1 --apply
退出码:0 完成 · 1 取数为空。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.db.pool import db_session  # noqa: E402


def _ymd(s: Any) -> dt.date | None:
    t = str(s or "")
    return dt.date(int(t[:4]), int(t[4:6]), int(t[6:8])) if len(t) == 8 and t.isdigit() else None


def delist_updates(records: list[dict[str, Any]], have_null: set[str]) -> list[tuple[dt.date, str]]:
    """纯函数:tushare 退市行 → (退市日, 6 位码) · 只收库里 delist_date 为空的码."""
    out: list[tuple[dt.date, str]] = []
    for r in records:
        code = str(r.get("ts_code") or "").split(".")[0]
        d = _ymd(r.get("delist_date"))
        if code in have_null and d is not None:
            out.append((d, code))
    return out


def ann_updates(records: list[dict[str, Any]], wrong: set[str]) -> list[tuple[dt.date, str]]:
    """纯函数:fina_indicator_vip 行 → (真公告日, 码) · 只收库里公告日错位(≥ 2026-01-01)的码 · 同码取最早的 ann_date(首次披露)."""
    best: dict[str, dt.date] = {}
    for r in records:
        code = str(r.get("ts_code") or "").split(".")[0]
        d = _ymd(r.get("ann_date"))
        if (
            code in wrong
            and d is not None
            and d < dt.date(2026, 1, 1)
            and (code not in best or d < best[code])
        ):
            best[code] = d
    return [(d, c) for c, d in best.items()]


def run_delist(*, apply: bool) -> dict[str, Any]:
    from src.fetch.tushare_supplement import _ensure_pro

    df = _ensure_pro().stock_basic(list_status="D", fields="ts_code,name,list_date,delist_date")
    recs = df.to_dict("records") if df is not None and len(df) else []
    with db_session() as conn:
        have_null = {
            str(r["code"])
            for r in conn.execute("SELECT code FROM stocks WHERE delist_date IS NULL").fetchall()
        }
        ups = delist_updates(recs, have_null)
        if apply and ups:
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany(
                    "UPDATE stocks SET delist_date = %s WHERE code = %s AND delist_date IS NULL",
                    ups,
                )
    return {
        "tushare_delisted": len(recs),
        "db_null_delist_date": len(have_null),
        "to_update": len(ups),
        "sample": [(d.isoformat(), c) for d, c in ups[:8]],
        "applied": apply,
    }


def run_ann2025q1(*, apply: bool) -> dict[str, Any]:
    from src.fetch.tushare_supplement import _ensure_pro

    pro = _ensure_pro()
    recs: list[dict[str, Any]] = []
    off = 0
    while True:
        df = pro.fina_indicator_vip(
            period="20250331", fields="ts_code,ann_date,end_date", limit=5000, offset=off
        )
        part = df.to_dict("records") if df is not None and len(df) else []
        recs.extend(part)
        if len(part) < 5000:
            break
        off += 5000
    with db_session() as conn:
        wrong = {
            str(r["code"])
            for r in conn.execute(
                "SELECT code FROM financial_statements WHERE report_period = '2025Q1' AND announcement_date >= '2026-01-01'"
            ).fetchall()
        }
        ups = ann_updates(recs, wrong)
        if apply and ups:
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany(
                    "UPDATE financial_statements SET announcement_date = %s "
                    "WHERE code = %s AND report_period = '2025Q1' AND announcement_date >= '2026-01-01'",
                    ups,
                )
    return {
        "tushare_rows": len(recs),
        "db_wrong_rows": len(wrong),
        "to_update": len(ups),
        "sample": [(d.isoformat(), c) for d, c in ups[:8]],
        "applied": apply,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="存量元数据回写(delist_date / 2025Q1 公告日)")
    ap.add_argument("--what", choices=["delist", "ann2025q1"], required=True)
    ap.add_argument("--apply", action="store_true", help="写库(默认 dry-run)")
    a = ap.parse_args(argv)
    res = run_delist(apply=a.apply) if a.what == "delist" else run_ann2025q1(apply=a.apply)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("tushare_delisted") or res.get("tushare_rows") else 1


if __name__ == "__main__":
    raise SystemExit(main())
